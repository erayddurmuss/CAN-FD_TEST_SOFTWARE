/* Functional CAN bus for the offline panel. No electrical, timing-margin or
 * arbitration model. The firmware owns commands, patterns and all counters. */
#include "bench_bridge.h"
#include <string.h>

#define EXPORT(name) __attribute__((export_name(#name)))

typedef struct {
    uint8_t sender;
    BenchFrame frame;
} Envelope;

static BenchBridge gateway;
static BenchNode peers[BENCH_MAX - 1];
static bool connected[BENCH_MAX + 1];
static uint8_t route, size;
static uint32_t now_us, loss_interval, data_count;

/* Each 500 us slice allows one status per node, one data frame and commands.
 * Buffer UART messages until the outer host call returns, so that neither C
 * nor JS can recursively enter the firmware from a send callback. */
static Envelope queue[2 * BENCH_MAX + 4];
static size_t queued;
static char input[64], output[16384];
static size_t used;
static bool overflow;

/* The logic analyzer taps the actual virtual bus, independent of the serial
 * gateway. The JS driver drains after each command and <=100 ms slice.
 * 200 data frames + 40 status frames fit without dropping measurements. */
static uint64_t uptime;
static uint8_t capture[256][80];
static unsigned captured;

EXPORT(trace) const uint8_t *sim_trace(void) { return &capture[0][0]; }
EXPORT(drain) unsigned sim_drain(void) {
    unsigned count = captured;
    captured = 0;
    return count;
}

static void observe(const BenchFrame *f, uint8_t sender, uint8_t dst, bool dropped) {
    if (captured >= 256) {
        overflow = true;
        return;
    }
    uint8_t *record = capture[captured++];
    memcpy(record, &uptime, 8);
    memcpy(record + 8, &f->id, 4);
    record[12] = sender;
    record[13] = dst;
    record[14] = f->len;
    record[15] = (uint8_t)(f->brs | (dropped << 1));
    memcpy(record + 16, f->data, f->len);
}

static BenchNode *node(unsigned addr) {
    return addr == 1 ? &gateway.node : &peers[addr - 2];
}

static void serial_write(void *ctx, const char *bytes, uint16_t len) {
    (void)ctx;
    if (used + len > sizeof output) {
        overflow = true;
        return;
    }
    memcpy(output + used, bytes, len);
    used += len;
}

static bool set_rate(void *ctx, uint8_t mbps) {
    (void)ctx;
    return mbps == 2 || mbps == 5 || mbps == 8;
}

static int enqueue(void *ctx, const BenchFrame *frame) {
    if (queued == sizeof queue / sizeof queue[0]) {
        overflow = true;
        return 0;
    }
    queue[queued].sender = ((BenchNode *)ctx)->address;
    queue[queued++].frame = *frame;
    return 1;
}

static void deliver(void) {
    for (size_t i = 0; i < queued; ++i) {
        const BenchFrame *frame = &queue[i].frame;
        uint8_t sender = queue[i].sender;
        bool data = (frame->id & BENCH_DATA_FLAG) != 0;
        bool dropped = data && loss_interval && ++data_count % loss_interval == 0;
        observe(frame, sender, data ? node(sender)->dst : 0, dropped);
        if (dropped) continue;
        for (unsigned dest = 1; dest <= size; ++dest) {
            if (!connected[dest] || dest == sender) continue;
            if (frame->brs && node(sender)->rate != node(dest)->rate) continue;
            if (dest == 1) bridge_receive(&gateway, frame, now_us);
            else bench_receive(node(dest), frame, now_us);
        }
    }
    queued = 0;
}

static bool boot(uint8_t addr) {
    const uint8_t uid[12] = {'C','A','N','F','D','S','I','M',0,0,0,addr};
    BenchIO io = {node(addr), enqueue, set_rate};
    if (addr == 1)
        return bridge_init(&gateway, addr, uid, route, io, serial_write, NULL, now_us);
    return bench_init(node(addr), addr, uid, route, io, now_us);
}

EXPORT(init) bool sim_init(unsigned path, unsigned count) {
    if (path < 1 || path > 4 || count < 1 || count > BENCH_MAX) return false;
    now_us = queued = used = loss_interval = data_count = 0;
    uptime = captured = 0;
    overflow = false;
    route = (uint8_t)path;
    size = (uint8_t)count;
    for (uint8_t addr = 1; addr <= size; ++addr) {
        if (!boot(addr)) return false;
        connected[addr] = true;
    }
    return true;
}

EXPORT(online) bool sim_online(unsigned addr, bool on) {
    if (!addr || addr > size) return false;
    if (on && !connected[addr] && !boot((uint8_t)addr)) return false;
    connected[addr] = on;
    return true;
}

EXPORT(loss) void sim_loss(uint32_t n) {
    loss_interval = n;
    data_count = 0;
}

EXPORT(errors) void sim_errors(unsigned addr, uint8_t tec, uint8_t rec, bool bus_off) {
    if (addr && addr <= size) bench_health(node(addr), tec, rec, bus_off);
}

EXPORT(input) char *sim_input(void) { return input; }
EXPORT(output) const char *sim_output(void) { return output; }

EXPORT(read) int sim_read(void) {
    int count = overflow ? -1 : (int)used;
    used = 0;
    overflow = false;
    return count;
}

EXPORT(send) void sim_send(unsigned len) {
    if (len > sizeof input || !connected[1]) return;
    bridge_feed(&gateway, input, (uint16_t)len, now_us);
    deliver();
}

EXPORT(step) void sim_step(uint32_t us) {
    while (us) {
        uint32_t advance = us < 500 ? us : 500;
        for (uint8_t addr = 1; addr <= size; ++addr) {
            if (!connected[addr]) continue;
            BenchNode *n = node(addr);
            if (n->state == B_RUNNING && n->src == addr) {
                /* Include exact frame deadlines, even for noninteger ms periods. */
                uint32_t delay = n->next_tx - now_us;
                if (delay && delay < advance) advance = delay;
            }
        }
        uptime += advance;
        now_us += advance;
        us -= advance;
        if (connected[1]) bridge_tick(&gateway, now_us);
        for (uint8_t addr = 2; addr <= size; ++addr)
            if (connected[addr]) bench_tick(node(addr), now_us);
        deliver();
    }
}
