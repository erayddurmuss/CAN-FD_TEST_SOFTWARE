#ifndef BENCH_CONFIG_H
#define BENCH_CONFIG_H

/* Optional IAR overrides. A release HEX already has these settings compiled in.
 * Zero leaves the board silent until an inventory match or debugger assignment.
 * Use 1..40 exactly once on the same network. N01 is the only UART4 gateway.
 * Select the same route for every board: 1=FDCAN1, 2=FDCAN2, 0=both. With 0
 * the boards listen on both connectors and the panel selects the one in use. */
#ifndef BENCH_FIXED_ADDRESS
#define BENCH_FIXED_ADDRESS 0
#endif
#ifndef BENCH_FIXED_ROUTE
#define BENCH_FIXED_ROUTE 1
#endif

#if BENCH_FIXED_ADDRESS < 0 || BENCH_FIXED_ADDRESS > 40
#error "BENCH_FIXED_ADDRESS must be 0 (unassigned) or 1..40"
#endif
#if BENCH_FIXED_ROUTE < 0 || BENCH_FIXED_ROUTE > 2
#error "BENCH_FIXED_ROUTE must be 0 (both), 1 or 2"
#endif
#endif
