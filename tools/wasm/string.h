#ifndef BENCH_WASM_STRING_H
#define BENCH_WASM_STRING_H
#include <stddef.h>

void *memset(void *dst, int value, size_t len);
void *memcpy(void *dst, const void *src, size_t len);
int memcmp(const void *a, const void *b, size_t len);
#endif
