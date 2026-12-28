#ifndef PERIODIC_SCHEDULE_H
#define PERIODIC_SCHEDULE_H
#include <stdint.h>

typedef struct {
    uint32_t last_us;
    uint32_t remainder;
} PeriodicSchedule;

/* TIM2 counts microseconds modulo 2^32. Accumulate fractional frames so
 * frequencies like 333 Hz never drift through period truncation. The
 * caller sends at most one frame, even if several deadlines were missed. */
static inline uint32_t periodic_due(PeriodicSchedule *s, uint32_t now, uint32_t hz)
{
    uint32_t elapsed = now - s->last_us;
    s->last_us = now;
    uint64_t scaled = (uint64_t)elapsed * hz + s->remainder;
    if (scaled < 1000000u) {
        s->remainder = (uint32_t)scaled;
        return 0;
    }
    uint32_t count = (uint32_t)(scaled / 1000000u);
    s->remainder = (uint32_t)(scaled - (uint64_t)count * 1000000u);
    return count;
}
#endif
