/* Host link for one of the nodes. No UART or USB dependencies. */
#include "bench_bridge.h"
#include <string.h>

static uint16_t checksum(const char *p, unsigned length)
{
    uint16_t crc = 0xffffu;
    for (unsigned i = 0; i < length; ++i) {
        crc ^= (uint16_t)((uint8_t)p[i] << 8);
        for (unsigned k = 0; k < 8; ++k)
            crc = (uint16_t)((crc << 1) ^ ((crc & 0x8000u) ? 0x1021u : 0u));
    }
    return crc;
}

static void hex(char *out, uint8_t value)
{
    const char digits[] = "0123456789ABCDEF";
    out[0] = digits[value >> 4];
    out[1] = digits[value & 15];
}

static int digit(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static void forward(BenchBridge *b, const BenchFrame *f)
{
    if (f->id <= BENCH_STATUS_BASE || f->id > BENCH_STATUS_BASE + BENCH_MAX ||
        f->brs || f->len != BENCH_STATUS_LEN || f->data[7] != 1u) return;
    char line[104];
    line[0] = 'S';
    hex(line + 1, (uint8_t)(f->id - BENCH_STATUS_BASE));
    for (unsigned i = 0; i < BENCH_STATUS_LEN; ++i)
        hex(line + 3 + i * 2, f->data[i]);
    uint16_t crc = checksum(line, 99);
    hex(line + 99, (uint8_t)(crc >> 8));
    hex(line + 101, (uint8_t)crc);
    line[103] = '\n';
    b->write(b->sink, line, sizeof line);
}

static int gateway_send(void *ctx, const BenchFrame *f)
{
    BenchBridge *b = ctx;
    /* The host is the only status consumer. Do not rely on CAN self-receive. */
    if (f->id == BENCH_STATUS_BASE + b->node.address) {
        forward(b, f);
        return 1;
    }
    return b->hw.send(b->hw.ctx, f);
}

static bool gateway_rate(void *ctx, uint8_t rate)
{
    BenchBridge *b = ctx;
    return b->hw.set_rate(b->hw.ctx, rate);
}

bool bridge_init(BenchBridge *b, uint8_t address, const uint8_t uid[12],
                 uint8_t route, BenchIO hw, BenchWrite write, void *sink, uint32_t now_us)
{
    if (!b || !write || !hw.send || !hw.set_rate) return false;
    memset(b, 0, sizeof *b);
    b->hw = hw;
    b->write = write;
    b->sink = sink;
    BenchIO io = {b, gateway_send, gateway_rate};
    return bench_init(&b->node, address, uid, route, io, now_us);
}

static bool decode(const char *line, BenchFrame *f)
{
    if (line[0] != 'C') return false;
    uint16_t crc = checksum(line, 41);
    char expected[4];
    hex(expected, (uint8_t)(crc >> 8));
    hex(expected + 2, (uint8_t)crc);
    if (memcmp(line + 41, expected, 4)) return false;
    f->id = BENCH_CMD_ID;
    f->len = BENCH_CMD_LEN;
    f->brs = false;
    for (unsigned i = 0; i < BENCH_CMD_LEN; ++i) {
        int hi = digit(line[1 + 2 * i]), lo = digit(line[2 + 2 * i]);
        if (hi < 0 || lo < 0) return false;
        f->data[i] = (uint8_t)(16 * hi + lo);
    }
    return f->data[7] == 1 && f->data[0] >= B_SCAN && f->data[0] <= B_PAYLOAD;
}

void bridge_feed(BenchBridge *b, const char *bytes, uint16_t len, uint32_t now_us)
{
    for (unsigned i = 0; i < len; ++i) {
        if (bytes[i] != '\n') {
            /* Poison an overlong line through its terminator. */
            if (b->used < sizeof b->line) b->line[b->used++] = bytes[i];
            else b->used = (uint8_t)(sizeof b->line + 1);
            continue;
        }
        BenchFrame f = {0};
        if (b->used != sizeof b->line || !decode(b->line, &f)) ++b->bad_lines;
        else {
            bool sent = b->hw.send(b->hw.ctx, &f) == 1;
            if (!sent) ++b->busy;
            /* A broken bus must not prevent a local emergency stop. */
            if (sent || f.data[0] == B_STOP || f.data[0] == B_RESET)
                bench_receive(&b->node, &f, now_us);
        }
        b->used = 0;
    }
}

void bridge_receive(BenchBridge *b, const BenchFrame *f, uint32_t now_us)
{
    if (f->id == BENCH_CMD_ID) return; /* Control belongs to this gateway. */
    forward(b, f);
    if (f->id & BENCH_DATA_FLAG) bench_receive(&b->node, f, now_us);
}

void bridge_tick(BenchBridge *b, uint32_t now_us)
{
    bench_tick(&b->node, now_us);
}
