/* Tiny freestanding subset for the WebAssembly build only. */
#include "string.h"

void *memset(void *dst, int value, size_t len) {
    unsigned char *d = dst;
    while (len--) *d++ = (unsigned char)value;
    return dst;
}

void *memcpy(void *dst, const void *src, size_t len) {
    unsigned char *d = dst;
    const unsigned char *s = src;
    while (len--) *d++ = *s++;
    return dst;
}

int memcmp(const void *a, const void *b, size_t len) {
    const unsigned char *x = a, *y = b;
    for (size_t i = 0; i < len; ++i)
        if (x[i] != y[i]) return (int)x[i] - (int)y[i];
    return 0;
}
