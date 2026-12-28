#include "periodic_schedule.h"
#include <assert.h>
#include <stdio.h>

/* Compare against absolute 64-bit time, including long gaps and multiple
 * wraps across a sequence of samples. TIM2 is sampled at least once per wrap. */
int main(void)
{
    uint32_t seed = 87;
    for (uint32_t hz = 1; hz <= 1000; ++hz) {
        uint32_t t0 = UINT32_MAX - 123;
        PeriodicSchedule s = {t0, 0};
        uint64_t elapsed = 0, frames = 0;
        for (unsigned i = 0; i < 4000; ++i) {
            seed = seed * 1664525u + 1013904223u;
            elapsed += i % 97 ? seed % 3000u : seed;
            uint32_t now = t0 + (uint32_t)elapsed;
            frames += periodic_due(&s, now, hz);
            assert(frames == elapsed * hz / 1000000u);
            assert(periodic_due(&s, now, hz) == 0);
        }
    }
    puts("PASS periodic schedule: 1..1000 Hz, 4 million time steps, wrap and overrun");
}
