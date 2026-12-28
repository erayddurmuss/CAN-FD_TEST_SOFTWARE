#ifndef PERIODIC_CONFIG_H
#define PERIODIC_CONFIG_H

/* Both controllers use the same traffic profile on separate connectors. */
#define PERIODIC_TX 1
#define PERIODIC_RX 2

#ifndef PERIODIC_ROLE
#define PERIODIC_ROLE PERIODIC_TX   /* PERIODIC_TX or PERIODIC_RX */
#endif
#ifndef PERIODIC_MBPS
#define PERIODIC_MBPS 5
#endif
#ifndef PERIODIC_HZ
#define PERIODIC_HZ 100             /* 1..1000 frames per second */
#endif
#ifndef PERIODIC_BYTES
#define PERIODIC_BYTES 64           /* 1..8, 12, 16, 20, 24, 32, 48, 64 */
#endif
#ifndef PERIODIC_ID
#define PERIODIC_ID 0x101           /* 11-bit standard ID */
#endif
#ifndef PERIODIC_PATTERN
#define PERIODIC_PATTERN 0x55       /* repeated in every payload byte */
#endif

#if PERIODIC_ROLE != PERIODIC_TX && PERIODIC_ROLE != PERIODIC_RX
#error "Set PERIODIC_ROLE to PERIODIC_TX or PERIODIC_RX"
#endif
#if PERIODIC_MBPS != 2 && PERIODIC_MBPS != 5
#error "Dual mode requires 2 or 5 Mbps"
#endif
#if PERIODIC_HZ < 1 || PERIODIC_HZ > 1000
#error "PERIODIC_HZ must be 1..1000"
#endif
#if PERIODIC_ID < 0 || PERIODIC_ID > 0x7FF
#error "PERIODIC_ID must be an 11-bit standard identifier"
#endif
#if PERIODIC_PATTERN < 0 || PERIODIC_PATTERN > 0xFF
#error "PERIODIC_PATTERN must fit one byte"
#endif
#if !((PERIODIC_BYTES >= 1 && PERIODIC_BYTES <= 8) || PERIODIC_BYTES == 12 || \
      PERIODIC_BYTES == 16 || PERIODIC_BYTES == 20 || PERIODIC_BYTES == 24 || \
      PERIODIC_BYTES == 32 || PERIODIC_BYTES == 48 || PERIODIC_BYTES == 64)
#error "Unsupported CAN FD payload length"
#endif
#endif
