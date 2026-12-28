/* Debugger mailbox for the gateway. Foreground only, no interrupts or pins.
 * An absent, stalled or unplugged ST-LINK can never block or fault the board. */
#include "bench_swd.h"
#include "bench_board.h"
#include "main.h"
#include <stddef.h>

#define LINK ((volatile SwdLink *)SWD_LINK_BASE)

_Static_assert(offsetof(SwdLink, open) == 0x40u, "host words moved");
_Static_assert(offsetof(SwdLink, down) == 0x80u, "command ring moved");
_Static_assert(offsetof(SwdLink, up) == 0x480u, "reply ring moved");
_Static_assert(offsetof(SwdLink, trace) == 0x8480u, "trace ring moved");
_Static_assert(sizeof(SwdTrace) == 76u, "trace record changed");
_Static_assert(sizeof(SwdLink) <= 0x10000u, "SRAM4 is 64 KiB");

/* Private copies. Host writes cannot corrupt the board's own positions. */
static uint32_t session, seen, up_put, down_take, trace_put;

static void close_session(void)
{
    session = 0;
    LINK->ack = 0;
}

void bench_swd_init(void)
{
    /* SRAM4 powers up with random content and ECC. Write every word once and
     * publish the marker last. An old host session ends with the reset. */
    volatile uint32_t *word = (volatile uint32_t *)SWD_LINK_BASE;
    for (uint32_t i = 0; i < sizeof(SwdLink) / 4u; ++i) word[i] = 0;
    session = seen = up_put = down_take = trace_put = 0;
    LINK->version = SWD_LINK_VERSION;
    __DMB();
    LINK->magic = SWD_LINK_MAGIC;
}

bool bench_swd_service(bool gateway)
{
    LINK->board = (uint32_t)bench_board_config.address | ((uint32_t)bench_board_config.route << 8) |
                  ((uint32_t)bench_board_config.gateway << 16);
    LINK->state = (uint32_t)bench_board_state | (bench_uart_error << 8);
    LINK->polls = LINK->polls + 1u;

    const uint32_t request = LINK->open;
    /* A closed session number never reopens. The host must pick a new one. */
    if (request == seen) return false;
    close_session();
    seen = request;
    /* The host clears its own positions before the request. */
    if (!request || !gateway || LINK->up_take || LINK->down_put) return false;
    up_put = down_take = trace_put = 0;
    LINK->up_put = LINK->down_take = LINK->trace_put = 0;
    __DMB();
    session = request;
    LINK->ack = request;
    return true;
}

bool bench_swd_active(void)
{
    return session != 0;
}

void bench_swd_write(const char *bytes, uint16_t len)
{
    /* A host that stopped reading loses the session. Other boards then stop
     * through the missing KEEP, exactly as with a removed cable. */
    if (up_put - LINK->up_take + len > SWD_UP_CAP) {
        close_session();
        return;
    }
    volatile uint8_t *ring = (volatile uint8_t *)LINK->up;
    for (unsigned i = 0; i < len; ++i) ring[(up_put + i) & (SWD_UP_CAP - 1u)] = (uint8_t)bytes[i];
    up_put += len;
    __DMB();
    LINK->up_put = up_put;
}

unsigned bench_swd_read(char *bytes, unsigned max)
{
    const uint32_t put = LINK->down_put;
    unsigned count = 0;
    __DMB();
    if (put - down_take > SWD_DOWN_CAP) {
        close_session();
        return 0;
    }
    const volatile uint8_t *ring = (const volatile uint8_t *)LINK->down;
    while (down_take != put && count < max) {
        char byte = (char)ring[down_take++ & (SWD_DOWN_CAP - 1u)];
        if (!byte) continue;
        bytes[count++] = byte;
        if (byte == '\n') break;
    }
    __DMB();
    LINK->down_take = down_take;
    return count;
}

void bench_swd_trace(const BenchFrame *frame, uint8_t route, bool sent, uint32_t now_us)
{
    if (!session) return;
    volatile SwdTrace *t = &LINK->trace[trace_put & (SWD_TRACE_CAP - 1u)];
    t->us = now_us;
    t->id = frame->id;
    t->info = (uint32_t)frame->len | ((uint32_t)frame->brs << 8) | ((uint32_t)sent << 9) |
              ((uint32_t)(route == 2u) << 10);
    for (unsigned i = 0; i < 16u; ++i) {
        uint32_t word = 0;
        for (unsigned k = 0; k < 4u; ++k)
            if (4u * i + k < frame->len) word |= (uint32_t)frame->data[4u * i + k] << (8u * k);
        t->data[i] = word;
    }
    ++trace_put;
    __DMB();
    LINK->trace_put = trace_put;
}
