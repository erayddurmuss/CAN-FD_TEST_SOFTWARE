#ifndef PERIODIC_H
#define PERIODIC_H
#include <stdint.h>
#include <stdbool.h>

enum PeriodicState {
    PERIODIC_BOOT, PERIODIC_ACTIVE, PERIODIC_CLOCK_ERROR,
    PERIODIC_IO_ERROR, PERIODIC_BUS_OFF, PERIODIC_TX_TIMEOUT
};

/* Result of the pulse test at start. The offset marks a valid entry. */
enum PeriodicPins {
    PINS_OK = 0x5401, /* RX follows TX */
    PINS_HELD,        /* RX low at rest */
    PINS_DEAD,        /* no answer: supply, selector or TX wiring */
    PINS_SLOW         /* bus returns too late: termination */
};

/* Inspect in a debugger. No UART, heartbeat or status frame is emitted. */
typedef struct {
    uint32_t state;
    uint32_t tx_enqueued, tx_confirmed, tx_failed, tx_skipped;
    uint32_t rx_total, rx_ok, rx_header_error, rx_payload_error, rx_overrun;
    uint32_t tec, rec, lec, dlec;
    uint32_t bus_offs, pins, release_us, stb_level;
} PeriodicStats;

extern volatile PeriodicStats periodic_stats;
extern const uint32_t periodic_settings[7];

bool periodic_clock_init(void);
void periodic_init(void);
void periodic_poll(void);
#endif
