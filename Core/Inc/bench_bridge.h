#ifndef BENCH_BRIDGE_H
#define BENCH_BRIDGE_H
#include "bench.h"

/* Single-threaded. The serial sink must copy len bytes before returning.
 * hw.send must enqueue only (no synchronous RX or local echo).
 * hw.set_rate must finish or fail before returning. */
typedef void (*BenchWrite)(void *ctx, const char *bytes, uint16_t len);
typedef struct {
    BenchNode node;
    BenchIO hw;
    BenchWrite write;
    void *sink;
    char line[45];
    uint8_t used;
    uint32_t bad_lines, busy;
} BenchBridge;

bool bridge_init(BenchBridge *b, uint8_t address, const uint8_t uid[12],
                 uint8_t route, BenchIO hw, BenchWrite write, void *sink, uint32_t now_us);
void bridge_feed(BenchBridge *b, const char *bytes, uint16_t len, uint32_t now_us);
void bridge_receive(BenchBridge *b, const BenchFrame *frame, uint32_t now_us);
void bridge_tick(BenchBridge *b, uint32_t now_us);
#endif
