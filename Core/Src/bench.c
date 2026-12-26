/* Portable CAN FD bench protocol v1. See docs/wire.md for the byte layout. */
#include "bench.h"
#include <string.h>

#define HEARTBEAT_US 500000u
#define STALL_US 100000u
#define START_GUARD_US 1000u

static uint32_t load32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void store32(uint8_t *p, uint32_t value)
{
    for (unsigned i = 0; i < 4; i++) p[i] = (uint8_t)(value >> (i * 8));
}

/* CRC-32/ISO-HDLC of the exact accepted PREPARE and optional custom bytes.
 * Computed once per session; the panel checks each node before START. */
static uint32_t crc_update(uint32_t crc, const uint8_t *p, unsigned len)
{
    for (unsigned i = 0; i < len; ++i) {
        crc ^= p[i];
        for (unsigned k = 0; k < 8; ++k)
            crc = (crc >> 1) ^ ((crc & 1u) ? 0xedb88320u : 0u);
    }
    return crc;
}

/* Short deadlines remain comparable over the 32-bit timer rollover. */
static bool due(uint32_t now, uint32_t deadline)
{
    return now - deadline < 0x80000000u;
}

static bool address_ok(uint8_t address)
{
    return address > 0 && address <= BENCH_MAX;
}

static bool length_ok(uint8_t length)
{
    return (length >= 1 && length <= 8) || length == 12 || length == 16 ||
           length == 20 || length == 24 || length == 32 ||
           length == 48 || length == 64;
}

static uint32_t slot(const BenchNode *n)
{
    return (n->address - 1u) * (HEARTBEAT_US / BENCH_MAX);
}

bool bench_init(BenchNode *n, uint8_t address, const uint8_t uid[12], uint8_t route,
                BenchIO io, uint32_t now_us)
{
    if (!n || !uid || !address_ok(address) || route < 1 || route > 4 ||
        !io.send || !io.set_rate) return false;

    memset(n, 0, sizeof *n);
    n->address = address;
    memcpy(n->uid, uid, sizeof n->uid);
    n->route = route;
    n->rate = 2;
    n->io = io;
    n->next_status = now_us + slot(n);
    return true;
}

void bench_status(const BenchNode *n, BenchFrame *frame)
{
    uint8_t *p = frame->data;
    frame->id = BENCH_STATUS_BASE + n->address;
    frame->len = BENCH_STATUS_LEN;
    frame->brs = false;
    p[0] = n->state;
    p[1] = n->error;
    p[2] = n->rate;
    p[3] = n->route;
    p[4] = n->tec;
    p[5] = n->rec;
    p[6] = n->bus_off;
    p[7] = 1;
    store32(p + 8, n->run);
    store32(p + 12, n->tx);
    store32(p + 16, n->rx);
    store32(p + 20, n->duplicate);
    store32(p + 24, n->corrupt);
    store32(p + 28, n->elapsed_us);
    memcpy(p + 32, n->uid, sizeof n->uid);
    store32(p + 44, n->config_crc);
}

static void fault(BenchNode *n, uint8_t error)
{
    if (n->state == B_FAULT) return;
    n->state = B_FAULT;
    n->error = error;
    n->status_pending = true;
}

void bench_health(BenchNode *n, uint8_t tec, uint8_t rec, bool bus_off)
{
    n->tec = tec;
    n->rec = rec;
    n->bus_off = bus_off;
    if (bus_off) fault(n, B_BUS_OFF);
}

static bool recent_run(const BenchNode *n, uint32_t run)
{
    if (!run) return false;
    for (unsigned i = 0; i < 4; i++)
        if (run == n->recent_runs[i] || run == n->cancelled_runs[i]) return true;
    return false;
}

/* STOP may arrive before a delayed PREPARE. Also retire abandoned uploads,
 * otherwise replaying all chunks could re-arm a cancelled/expired run. */
static void cancel(BenchNode *n, uint32_t run)
{
    if (!run || recent_run(n, run)) return;
    n->cancelled_runs[n->cancel_slot] = run;
    n->cancel_slot = (n->cancel_slot + 1u) % 4u;
}

static void cancel_upload(BenchNode *n)
{
    cancel(n, n->stage_run);
    n->stage_run = 0;
}

/* Expire on RX as well as on tick. A late KEEP must not revive a run. */
static void advance(BenchNode *n, uint32_t now)
{
    if (n->stage_run && now - n->stage_start >= BENCH_LEASE_US)
        cancel_upload(n);
    if (n->state == B_RUNNING) {
        uint32_t delta = now - n->last_update;
        n->last_update = now;
        if (delta > UINT32_MAX - n->elapsed_us) n->elapsed_us = UINT32_MAX;
        else n->elapsed_us += delta;
    }
    if ((n->state == B_READY || n->state == B_RUNNING) &&
        now - n->last_keep >= BENCH_LEASE_US) fault(n, B_TIMEOUT);
}

static void clear_counts(BenchNode *n)
{
    n->tx = n->rx = n->duplicate = n->corrupt = 0;
    n->next_seq = n->elapsed_us = 0;
}

static unsigned chunks(uint8_t length)
{
    return (length + 7u) / 8u;
}

static void stage_payload(BenchNode *n, const uint8_t *p, uint32_t now)
{
    uint32_t run = load32(p + 8);
    unsigned index = p[1];
    uint8_t length = p[2];
    if (n->state == B_READY || n->state == B_RUNNING || n->state == B_FAULT ||
        recent_run(n, run)) return;
    /* A different upload cannot overwrite a partly assembled one. */
    if (n->stage_run && run != n->stage_run) return;
    if (!run || !length_ok(length) || index >= chunks(length) ||
        p[3] || p[4] || p[5] || p[6] || (n->stage_run && n->stage_len != length)) {
        fault(n, B_CONFIG);
        return;
    }
    unsigned offset = index * 8u;
    for (unsigned i = 0; i < 8; i++) {
        if (offset + i >= length && p[12 + i] != 0) {
            fault(n, B_CONFIG);
            return;
        }
    }
    if (!n->stage_run) {
        n->stage_run = run;
        n->stage_start = now;
        n->stage_len = length;
        n->stage_mask = 0;
    }
    uint8_t bit = (uint8_t)(1u << index);
    if (n->stage_mask & bit) {
        if (memcmp(n->custom + offset, p + 12, 8)) fault(n, B_CONFIG);
        return;
    }
    memcpy(n->custom + offset, p + 12, 8);
    n->stage_mask |= bit;
}

static void prepare(BenchNode *n, const uint8_t *p, uint32_t now)
{
    uint32_t run = load32(p + 8);
    uint32_t count = load32(p + 12);
    uint32_t interval = load32(p + 16);

    if (n->state == B_FAULT || n->state == B_RUNNING) return;
    if (run && run == n->run) {
        if (n->state == B_READY &&
            (n->rate != p[1] || n->src != p[2] || n->dst != p[3] ||
             n->len != p[4] || n->pattern != p[5] || n->route != p[6] ||
             n->count != count || n->interval_us != interval)) fault(n, B_CONFIG);
        return;
    }
    /* No preemption of a ready test, and no rearming recently stopped tests. */
    if (n->state == B_READY || recent_run(n, run)) return;
    if (!run || !address_ok(p[2]) || !address_ok(p[3]) || p[2] == p[3] ||
        !length_ok(p[4]) || p[5] > 4 || p[6] != n->route ||
        count == 0 || count > BENCH_MAX_COUNT ||
        interval < 500 || interval > 1000000) {
        fault(n, B_CONFIG);
        return;
    }
    if ((p[5] != 4 && n->stage_run) ||
        (p[5] == 4 && (n->stage_run != run || n->stage_len != p[4] ||
                       n->stage_mask != (1u << chunks(p[4])) - 1u))) {
        fault(n, B_CONFIG);
        return;
    }
    if ((p[1] != 2 && p[1] != 5 && p[1] != 8) ||
        (p[1] == 8 && (n->route == 2 || n->route == 4)) ||
        !n->io.set_rate(n->io.ctx, p[1])) {
        fault(n, B_RATE);
        return;
    }
    uint32_t crc = crc_update(UINT32_MAX, p, BENCH_CMD_LEN);
    if (p[5] == 4) crc = crc_update(crc, n->custom, p[4]);
    n->config_crc = crc ^ UINT32_MAX;
    clear_counts(n);
    n->stage_run = 0;
    n->run = run;
    n->recent_runs[n->next_slot] = run;
    n->next_slot = (n->next_slot + 1u) % 4u;
    n->rate = p[1];
    n->src = p[2];
    n->dst = p[3];
    n->len = p[4];
    n->pattern = p[5];
    n->count = count;
    n->interval_us = interval;
    n->last_keep = now;
    n->state = B_READY;
}

static void command(BenchNode *n, const uint8_t *p, uint32_t now)
{
    uint32_t run = load32(p + 8);
    switch (p[0]) {
    case B_SCAN:
        break;
    case B_PAYLOAD:
        stage_payload(n, p, now);
        return; /* No per-chunk ACK. All nodes confirm completeness at READY. */
    case B_PREPARE:
        prepare(n, p, now);
        break;
    case B_START:
        if (run != n->run || !run) return;
        if (n->state == B_READY) {
            n->started = n->last_keep = n->last_update = now;
            n->next_tx = now + START_GUARD_US;
            n->state = B_RUNNING;
        }
        break;
    case B_STOP:
        if (!run || run == n->stage_run) cancel_upload(n);
        cancel(n, run);
        if (run && run != n->run) return;
        if (n->state != B_FAULT && n->state != B_IDLE) n->state = B_STOPPED;
        break;
    case B_KEEP:
        if (run == n->run && (n->state == B_READY || n->state == B_RUNNING))
            n->last_keep = now;
        return;
    case B_RESET:
        if (!n->bus_off) {
            n->state = B_IDLE;
            n->error = B_OK;
            n->run = 0;
            n->config_crc = 0;
            cancel_upload(n);
            memset(n->custom, 0, sizeof n->custom);
            clear_counts(n);
        }
        break;
    default:
        return;
    }
    n->status_pending = true;
}

static void payload(const BenchNode *n, uint32_t seq, uint8_t *dst)
{
    if (n->pattern == 4) {
        memcpy(dst, n->custom, n->len);
        return;
    }
    uint32_t x = n->run ^ ((seq + 1u) * 0x9e3779b9u);
    if (!x) x = 1;
    for (unsigned i = 0; i < n->len; i++) {
        switch (n->pattern) {
        case 0: dst[i] = (uint8_t)(seq + i); break;
        case 1: dst[i] = 0x55; break;
        case 2: dst[i] = 0xaa; break;
        default:
            x ^= x << 13;
            x ^= x >> 17;
            x ^= x << 5;
            dst[i] = (uint8_t)x;
        }
    }
}

static uint32_t data_base(const BenchNode *n)
{
    return BENCH_DATA_FLAG | ((n->run & 255u) << 20);
}

void bench_receive(BenchNode *n, const BenchFrame *frame, uint32_t now_us)
{
    advance(n, now_us);
    if (frame->id == BENCH_CMD_ID) {
        if (!frame->brs && frame->len == BENCH_CMD_LEN && frame->data[7] == 1)
            command(n, frame->data, now_us);
        return;
    }
    if (n->state != B_RUNNING || n->address != n->dst ||
        (frame->id & 0xfff00000u) != data_base(n)) return;

    uint32_t seq = frame->id & 0xfffffu;
    if (!frame->brs || frame->len != n->len || seq >= n->count) {
        if (n->corrupt != UINT32_MAX) n->corrupt++;
        return;
    }
    uint8_t expected[64];
    payload(n, seq, expected);
    if (memcmp(expected, frame->data, n->len) != 0) {
        if (n->corrupt != UINT32_MAX) n->corrupt++;
    } else if (seq < n->next_seq) {
        if (n->duplicate != UINT32_MAX) n->duplicate++;
    } else {
        /* One transmitter, one ordered FIFO. Gaps contribute to TX - RX. */
        n->next_seq = seq + 1u;
        n->rx++;
    }
}

static void transmit(BenchNode *n, uint32_t now)
{
    BenchFrame f = {0};
    f.id = data_base(n) | n->tx;
    f.brs = true;
    f.len = n->len;
    payload(n, n->tx, f.data);
    int result = n->io.send(n->io.ctx, &f);
    if (result < 0) {
        fault(n, B_IO);
    } else if (result == 0) {
        if (now - n->next_tx >= STALL_US) fault(n, B_TRANSMIT);
    } else if (++n->tx == n->count) {
        n->state = B_DONE;
        n->status_pending = true;
    } else {
        /* No catch-up bursts after temporary backpressure. */
        n->next_tx = now + n->interval_us;
    }
}

void bench_tick(BenchNode *n, uint32_t now_us)
{
    advance(n, now_us);
    if (n->state == B_RUNNING && n->address == n->src && due(now_us, n->next_tx))
        transmit(n, now_us);
    if (n->status_pending) {
        /* Coalesce command responses, never postpone a scheduled response
           when another SCAN/command arrives before our reporting slot. */
        if (!n->status_scheduled) n->next_status = now_us + slot(n);
        n->status_scheduled = true;
        n->status_pending = false;
    }
    if (!due(now_us, n->next_status)) return;

    BenchFrame f = {0};
    bench_status(n, &f);
    int result = n->io.send(n->io.ctx, &f);
    if (result > 0) {
        n->status_scheduled = false;
        n->next_status = now_us + HEARTBEAT_US;
    } else if (result < 0 || now_us - n->next_status >= STALL_US) {
        fault(n, result < 0 ? B_IO : B_TRANSMIT);
        n->next_status = now_us + HEARTBEAT_US;
    }
}
