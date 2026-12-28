#ifndef PERIODIC_CONFIG_H
#define PERIODIC_CONFIG_H

/* Rebuild both boards after changing bus settings or expected data.
 * Default: TX on FDCAN1, 2 Mbit/s, 100 Hz, 64 bytes of 0x55, ID 0x101.
 * The standalone IAR project reads these defaults. The GCC batch tool
 * supplies equivalent overrides for each image. */
#define PERIODIC_TX 1
#define PERIODIC_RX 2

#ifndef PERIODIC_ROLE
#define PERIODIC_ROLE PERIODIC_TX   /* PERIODIC_TX or PERIODIC_RX */
#endif
#ifndef PERIODIC_CHANNEL
#define PERIODIC_CHANNEL 1          /* 1: TCAN1472, 2: TCAN3413 */
#endif
#ifndef PERIODIC_MBPS
#define PERIODIC_MBPS 2             /* channel 1: 2/5/8, channel 2: 2/5 */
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
#if PERIODIC_CHANNEL != 1 && PERIODIC_CHANNEL != 2
#error "Select FDCAN1 or FDCAN2"
#endif
#if PERIODIC_MBPS != 2 && PERIODIC_MBPS != 5 && PERIODIC_MBPS != 8
#error "Use 2, 5 or 8 Mbps"
#endif
#if PERIODIC_CHANNEL == 2 && PERIODIC_MBPS == 8
#error "The TCAN3413 board profile is limited to 2 or 5 Mbps"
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
