#ifndef NODES_H
#define NODES_H
#include <stddef.h>
#include <stdint.h>

/* The images of one rate differ only in NODE_NUMBER. */
#ifndef NODE_NUMBER
#define NODE_NUMBER 1       /* 1..40 */
#endif
#ifndef NODE_MBPS
#define NODE_MBPS 2         /* 2, 5 or 8 */
#endif
#define NODE_COUNT 40u
#define NODE_BASE_ID 0x101u /* N01 = 0x101 ... N40 = 0x128 */
#define ORDER_BASE_ID 0x081u /* new timing for all boards, wins arbitration */
#define NODE_HZ 50u         /* per board and channel */
#define NODE_PATTERN 0x55u  /* bytes 4..63, after a 32-bit frame counter */

#if NODE_NUMBER < 1 || NODE_NUMBER > 40
#error "NODE_NUMBER must be 1..40"
#endif

/* The FDCAN clock is 80 MHz. A data bit has DATA_TQ quanta. DATA_BEFORE of
 * them precede the sample point unless ayar.sh asks for another one. */
#if NODE_MBPS == 2
#define DATA_PRESCALER 2u
#define DATA_TQ 20u
#define DATA_BEFORE 16u     /* 80 % */
#elif NODE_MBPS == 5
#define DATA_PRESCALER 1u
#define DATA_TQ 16u
#define DATA_BEFORE 12u     /* 75 % */
#elif NODE_MBPS == 8
#define DATA_PRESCALER 1u
#define DATA_TQ 10u
#define DATA_BEFORE 8u      /* 80 % */
#else
#error "NODE_MBPS must be 2, 5 or 8"
#endif

/* The scripts read this block over ST-LINK while the CPU runs. SRAM4 is always
 * clocked and unused by the linker script. Words only. */
#define NODES_BASE  0x38000000u
#define NODES_MAGIC 0x3134504Eu /* "NP41" */
#define REQUEST_KEY 0xA5u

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
    /* Written over ST-LINK: REQUEST_KEY << 24 | sample << 8 | offset, both in
     * percent of a data bit, 0 for the default. The board clears it, applies
     * it and passes it on to all others. */
    uint32_t request;
    /* Setting in force. order is 0 at start, else count << 16 | sample << 8 |
     * offset. The larger one wins, so all boards end up with the same. */
    uint32_t order, sample, offset;
    uint32_t counting_ms;               /* uptime when the counters began */
    uint32_t mbps;
    uint32_t nominal[4], data[4];       /* prescaler, seg1, seg2, SJW */
    uint32_t tdco;                      /* in 12.5 ns */
    uint32_t tdcv[2];                   /* loop delay as measured + tdco */
    uint32_t errors[2];                 /* protocol errors seen, from ECR.CEL */
} NodeBox;

/* The scripts use these places. */
_Static_assert(offsetof(NodeBox, request) == 0x310 && offsetof(NodeBox, counting_ms) == 800 &&
               offsetof(NodeBox, tdco) == 840 && sizeof(NodeBox) == 860, "see ortak.sh");
#endif
