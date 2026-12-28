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

/* Only the gateway opens UART4. PC10/PC11 may be unconnected when the PC uses
 * the ST-LINK, so noise before the first identified UART host is discarded.
 * After that the first failure is latched until hardware reset. An ST-LINK
 * session releases both pins. Bits 0..3 follow USART_ISR (PE, FE, NE, ORE). */
enum BenchUartError {
    UART_RX_FULL = 0x10, UART_TX_FULL = 0x20, UART_INIT_ERROR = 0x40
};
extern volatile uint32_t bench_uart_error;
bool bench_uart_open(void);
void bench_uart_close(void);
bool bench_uart_failed(void); /* An identified UART host lost its link. */
void UART4_IRQHandler(void);
bool bench_board_serial_poll(void);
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
