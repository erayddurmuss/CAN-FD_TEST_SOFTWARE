#ifndef NODES_H
#define NODES_H
#include <stdint.h>

/* Every image differs only in NODE_NUMBER. */
#ifndef NODE_NUMBER
#define NODE_NUMBER 1       /* 1..40 */
#endif
#define NODE_COUNT 40u
#define NODE_BASE_ID 0x101u /* N01 = 0x101 ... N40 = 0x128 */
#define NODE_HZ 50u         /* per board and channel */
#define NODE_PATTERN 0x55u  /* bytes 4..63, after a 32-bit frame counter */

#if NODE_NUMBER < 1 || NODE_NUMBER > 40
#error "NODE_NUMBER must be 1..40"
#endif

/* izle.sh reads this block over ST-LINK while the CPU runs. SRAM4 is always
 * clocked and unused by the linker script. Words only. */
#define NODES_BASE  0x38000000u
#define NODES_MAGIC 0x3034504Eu /* "NP40" */

typedef struct {
    uint32_t state;                     /* enum PeriodicState */
    uint32_t sent, acked, failed, skipped;
    uint32_t received, bad, overrun;
    uint32_t tec, rec, lec, dlec, bus_offs;
    uint32_t pins, release_us, stb_level; /* see enum PeriodicPins */
    uint32_t heard[NODE_COUNT];         /* good frames from each board */
    uint32_t lost[NODE_COUNT];          /* gaps in its frame counter */
} NodePort;

typedef struct {
    uint32_t magic, node, uptime_ms, hz;
    NodePort port[2];
} NodeBox;
#endif
