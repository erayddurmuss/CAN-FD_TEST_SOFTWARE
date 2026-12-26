#ifndef BENCH_H
#define BENCH_H
#include <stdint.h>
#include <stdbool.h>

#define BENCH_MAX 40u
#define BENCH_CMD_ID 0x60u
#define BENCH_STATUS_BASE 0x100u
#define BENCH_DATA_FLAG 0x10000000u
#define BENCH_MAX_COUNT 1000000u
#define BENCH_CMD_LEN 20u
#define BENCH_STATUS_LEN 48u
#define BENCH_LEASE_US 2500000u

enum BenchOp { B_SCAN=1, B_PREPARE=2, B_START=3, B_STOP=4, B_KEEP=5, B_RESET=6, B_PAYLOAD=7 };
enum BenchState { B_IDLE, B_READY, B_RUNNING, B_DONE, B_STOPPED, B_FAULT };
enum BenchError { B_OK, B_CONFIG, B_RATE, B_TIMEOUT, B_TRANSMIT, B_BUS_OFF, B_IO };

typedef struct {
    uint32_t id;
    uint8_t len;
    bool brs;
    uint8_t data[64];
} BenchFrame;

/* enqueue must copy the frame synchronously. No callback may reenter bench_*.
   1=accepted by TX queue, 0=backpressure, -1=hardware fault. */
typedef struct {
    void *ctx;
    int (*send)(void *, const BenchFrame *);
    bool (*set_rate)(void *, uint8_t mbps);
} BenchIO;

typedef struct {
    BenchIO io;
    uint8_t address, uid[12], route;
    uint8_t state, error, rate, tec, rec, bus_off;
    uint32_t tx, rx, duplicate, corrupt, elapsed_us;
    uint32_t run, count, interval_us;
    uint8_t src, dst, len, pattern;
    /* Private scheduling state. All times in microseconds modulo 2^32. */
    uint32_t next_status, last_keep, started, next_tx, next_seq;
    uint32_t last_update, recent_runs[4];
    uint32_t config_crc;
    /* Separate cache so unrelated STOP commands cannot evict accepted runs. */
    uint32_t cancelled_runs[4];
    uint8_t next_slot, cancel_slot;
    bool status_pending, status_scheduled;
    /* One staged upload. PREPARE seals these bytes until the run ends. */
    uint8_t custom[64], stage_len, stage_mask;
    uint32_t stage_run, stage_start;
} BenchNode;

/* Initialize hardware at 2 Mbps before init. Drive receive/tick in one
   context, at least once per requested interval. Poll health there too. */
bool bench_init(BenchNode *n, uint8_t address, const uint8_t uid[12], uint8_t route, BenchIO io, uint32_t now_us);
void bench_receive(BenchNode *n, const BenchFrame *frame, uint32_t now_us);
void bench_tick(BenchNode *n, uint32_t now_us);
void bench_health(BenchNode *n, uint8_t tec, uint8_t rec, bool bus_off);
void bench_status(const BenchNode *n, BenchFrame *frame);
#endif
