#ifndef BENCH_SWD_H
#define BENCH_SWD_H

#include "bench.h"

/* PC link through the ST-LINK's SWDIO/SWCLK, without any UART or SPI pin.
 * The debugger reads and writes this block in SRAM4 while the CPU runs.
 * SRAM4 is always clocked and not used by any linker script here. The layout
 * is shared with panel/stlink.js. All fields are aligned 32-bit words. */
#define SWD_LINK_BASE  0x38000000u
#define SWD_LINK_MAGIC 0x4C444643u /* "CFDL" */
#define SWD_LINK_VERSION 2u
#define SWD_DOWN_CAP 1024u  /* PC to board. NUL bytes pad lines to words. */
#define SWD_UP_CAP   32768u /* Board to PC, about 2 s of 40-card status on two buses. */
#define SWD_TRACE_CAP 256u

/* One frame seen on the CAN bus by this board. */
typedef struct {
    uint32_t us;   /* TIM2, wraps at 2^32 */
    uint32_t id;
    uint32_t info; /* length | BRS << 8 | sent by this board << 9 | FDCAN2 << 10 */
    uint32_t data[16];
} SwdTrace;

typedef struct {
    /* Written by the board. */
    uint32_t magic, version;
    uint32_t board;     /* address | route << 8 (0 = both) | gateway << 16 */
    uint32_t state;     /* bench_board_state | bench_uart_error << 8 */
    uint32_t ack;       /* host session accepted, 0 when closed */
    uint32_t up_put, down_take;
    uint32_t trace_put; /* records written. Old ones are overwritten. */
    uint32_t polls;     /* moves while the main loop runs */
    uint32_t reserved[7];
    /* Written by the debugger. */
    uint32_t open;      /* nonzero session number, 0 to close */
    uint32_t up_take, down_put;
    uint32_t reserved_host[13];
    uint32_t down[SWD_DOWN_CAP / 4u];
    uint32_t up[SWD_UP_CAP / 4u];
    SwdTrace trace[SWD_TRACE_CAP];
} SwdLink;

void bench_swd_init(void);
/* Publish state and follow the host's open/close request. Returns true once
 * when a new session has been accepted. */
bool bench_swd_service(bool gateway);
bool bench_swd_active(void);
void bench_swd_write(const char *bytes, uint16_t len);
/* Copies up to one command line. Returns the number of bytes. */
unsigned bench_swd_read(char *bytes, unsigned max);
void bench_swd_trace(const BenchFrame *frame, uint8_t route, bool sent, uint32_t now_us);

#endif
