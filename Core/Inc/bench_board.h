#ifndef BENCH_BOARD_H
#define BENCH_BOARD_H

#include "bench.h"

/* Address zero keeps both FDCAN instances stopped. Provision route and gateway
 * first, then address. Changes after commissioning require a reset. */
typedef struct {
    uint8_t address;
    uint8_t route;
    uint8_t gateway;
} BenchBoardConfig;

enum BenchBoardState {
    BOARD_UNASSIGNED,
    BOARD_ACTIVE,
    BOARD_BAD_CONFIG,
    BOARD_CLOCK_ERROR,
    BOARD_PORT_ERROR,
    BOARD_BUS_OFF
};

extern volatile BenchBoardConfig bench_board_config;
extern volatile enum BenchBoardState bench_board_state;
void bench_board_init(void);
void bench_board_poll(void);

/* Serial adapters override the two weak functions and call bench_board_feed
 * with buffered bytes from poll, never from an IRQ. Copy outgoing bytes to a
 * nonblocking TX queue before returning. */
void bench_board_serial_poll(void);
void bench_board_serial_write(const char *bytes, uint16_t len);
void bench_board_feed(const char *bytes, uint16_t len);

/* An external controller must implement all callbacks. open_external must
 * start the selected controller at 500 kbit/s nominal, 2 Mbit/s data.
 * receive returns 1 for one frame, 0 for empty or -1 for a hardware error. */
typedef struct {
    BenchIO io;
    int (*receive)(void *ctx, BenchFrame *frame);
    bool (*health)(void *ctx, uint8_t *tec, uint8_t *rec, bool *bus_off);
    void (*abort_tx)(void *ctx);
} BenchPort;

bool bench_board_open_external(uint8_t route, BenchPort *port);

#endif
