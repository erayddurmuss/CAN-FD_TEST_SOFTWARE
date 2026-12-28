#ifndef BENCH_BRIDGE_H
#define BENCH_BRIDGE_H
#include "bench.h"

/* Single-threaded. The serial sink must copy len bytes before returning.
 * hw.send must enqueue only (no synchronous RX or local echo). For a command
 * it may return BRIDGE_QUEUED and report the outcome later by bridge_sent.
 * Two bridges can share one host link. Lane 1 uses C and S lines, lane 2
 * uses D and T lines. Lane 1 answers the query for both with route 0.
 * hw.set_rate must finish or fail before returning. */
#define BRIDGE_QUEUED 2
typedef void (*BenchWrite)(void *ctx, const char *bytes, uint16_t len);
typedef struct {
    BenchNode node;
    BenchIO hw;
    BenchWrite write;
    void *sink;
    char line[45];
    uint8_t used;
    uint8_t lane; /* 0 = the only bridge on this link, set after init */
    uint32_t bad_lines, busy;
} BenchBridge;

bool bridge_init(BenchBridge *b, uint8_t address, const uint8_t uid[12],
                 uint8_t route, BenchIO hw, BenchWrite write, void *sink, uint32_t now_us);
void bridge_feed(BenchBridge *b, const char *bytes, uint16_t len, uint32_t now_us);
/* Outcome of a queued command on the CAN bus, in the order of sending. */
void bridge_sent(BenchBridge *b, const BenchFrame *f, bool sent, uint32_t now_us);
void bridge_receive(BenchBridge *b, const BenchFrame *frame, uint32_t now_us);
void bridge_tick(BenchBridge *b, uint32_t now_us);
#endif
