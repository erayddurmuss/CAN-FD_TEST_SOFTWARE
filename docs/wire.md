# CAN FD bench v1
Little endian, all frames extended CAN FD (29 bit); nominal 500 kbit/s fixed, management BRS off.
One route selected physically for all (1=FDCAN1 TCAN1472, 2=FDCAN2 TCAN3413, 3=SPI3 TCAN1472, 4=SPI1 TCAN3413). IDs 1..40, gateway one of them.
- 0x60 command len20, broadcast to all. Offsets 0 op (1 scan, 2 prepare, 3 start, 4 stop, 5 keep, 6 reset to idle, 7 custom payload), 1 rate Mbps (2/5/8), 2 src, 3 dst, 4 payload length (1..8/12/16/20/24/32/48/64), 5 pattern (0 increment, 1 0x55, 2 0xAA, 3 PRBS, 4 custom), 6 route, 7 version=1, 8 uint32 run nonce nonzero, 12 u32 count 1..1000000, 16 u32 interval_us 500..1000000. Scan/reset ignore fields other than version/op. Stop accepts matching run or 0 for emergency. Only PREPARE applies new config, only START from READY for matching run. KEEP for matching run refreshes 2.5s lease while READY/RUNNING. Stop quiesces all, preserves counters. Reset clears fault/run, no active transmissions. All nodes go RUNNING. Source goes DONE after final enqueue, destination may miss data. Host sends stop after final drain. Refuse new prepare while running. Route check mandatory.
- 0x100+address status len48 sent periodically (500ms stagger by address), on scan, prepare, start, stop, reset, done/fault. Bytes 0 state (0 idle,1 ready,2 running,3 done,4 stopped,5 fault), 1 error (0 ok,1 config,2 rate,3 timeout,4 tx,5 busoff,6 io), 2 rate, 3 route, 4 TEC, 5 REC, 6 bus_off, 7 version=1, 8 run u32, 12 tx queued u32, 16 received valid unique u32, 20 duplicates u32, 24 corrupt u32, 28 elapsed_us u32, 32..43 UID96, 44..47 accepted configuration CRC-32 (little endian). Boot defaults 2Mbps.
- 0x10000000 | ((run & 255)<<20) | seq, seq zero based, BRS on. Single active source by design, routing by current prepare. Payload is entirely test pattern. Destination validates data, sequence and counts. Fault on bus off, stalled transmit or missing KEEP. Counters are per run.
- Serial adapter ASCII 115200 8N1. Browser sends C + 40 hex digits of command bytes + LF. Board sends S + 2 hex address digits + 96 hex digits of status bytes + LF. BOTH append 4 hex CRC16 CCITT-FALSE over exact preceding ASCII bytes before LF. Uppercase. No raw frame forwarding to PC. Commands forwarded to local node & bus, statuses to host only.

## UART4 discovery (Lab 3.0)

The host opens 115200 8N1, sends `Q` and eight uppercase hexadecimal digits of a fresh query ID, then four uppercase hexadecimal CRC-16/CCITT-FALSE digits and LF. The gateway answers locally, even without CAN traffic. It echoes the query ID after `G`, then two hex digits each for address, route and version (01), 24 hex digits of UID in status byte order, four CRC digits and LF. The CRC spans all preceding ASCII characters, excluding the four CRC digits and terminator. Request length is 14 and response length is 44 including LF.

Example pair with a synthetic UID, each terminated by LF.

```
Q123456786F63
G12345678010101010000000000000000000000DE7A
```

The host retries once after 1 s and closes the port after 3 s without a matching response. No bus command is sent by the panel until a valid response arrives. This is a compatibility check, not an access control mechanism. Only profiles 1 and 2 are accepted. Never connect a second host to the gateway. Use the matching v3 panel and firmware together.

## Two buses (Lab 3.3)

Images built with route 0 run FDCAN1 and FDCAN2 at the same time as two independent instances of this protocol. The two buses share the address and the UID and nothing else: node state, run, counters, data rate, command queue and recovery exist once per bus. Status frames carry the route of the bus they were sent on. CAN frames are identical to those of the single-route images.

On the host link the FDCAN1 bus uses `C` and `S` lines as before. The FDCAN2 bus uses `D` for commands and `T` for status, with the same contents and CRC rules. `G` reports route 0. UART4 at 115200 cannot carry the status of 40 boards twice, so it forwards only the bus addressed last. Use ST-LINK for both.

The gateway queues up to 8 commands per bus and confirms one per bus at a time without waiting in place. A command that gets no acknowledgement within 20 ms is reported as an I/O fault of that bus only. It never delays the other bus. Peers send nothing on a bus until they hear the gateway there.

A port error ends a running test with FAULT on its own bus and does not latch the board. The controller is restarted at most once per second. `bus_off` stays set until a frame gets through again. RESET then clears the fault without a reboot.

## ST-LINK mailbox (version 2, Lab 3.3)

The gateway also accepts the same `C`, `D` and `Q` lines and sends `S`, `T` and `G` through a RAM block at `0x38000000` (SRAM4), read and written by the debugger while the CPU runs. `Core/Inc/bench_swd.h` defines the layout and `panel/stlink.js` implements the host with WebUSB. Nothing is halted, reset or flashed.

The host clears `open`, `up_take` and `down_put`, then writes a fresh nonzero session number to `open` and waits for the same value in `ack`. All positions are byte or record counts modulo 2^32. The host pads commands with NUL bytes to whole words. A board reset, an invalid position or a reply ring left unread for about 2 s with 40 boards on both buses clears `ack`. A closed session number is never accepted again. Losing the host stops a test through the missing KEEP, as with UART4. Opening a session releases UART4 and PC10/PC11 until reset.

`trace` holds the last 256 CAN frames received or sent by the gateway on either bus, with TIM2 timestamps. Bit 10 of the info word marks FDCAN2. The reply ring has 32,768 bytes. The board overwrites old records without waiting. The host counts and displays skipped records. Trace loss does not affect the test counters. A record marked as sent means that the controller accepted the frame. For commands it also means that transmission was confirmed.

## Firmware rules

All boards run the same node engine. The platform supplies a provisioned unique address, 96-bit UID, physically selected route and a bus running at nominal 500 kbit/s with 2 Mbit/s data at boot. The gateway occupies one address. A scan requests status from already addressed nodes. It does not assign addresses or resolve CAN identifier collisions. Isolate the bench from unrelated CAN traffic. The CRC protects against accidental damage and does not authenticate commands.

Call `bench_receive`, `bench_health` and `bench_tick` serially in one context with a monotonic microsecond clock modulo 2^32. The platform should poll faster than the requested interval and deliver frames in FIFO order. The clock must continue through data rate changes. The engine compares short deadlines modulo rollover and saturates elapsed microseconds at UINT32_MAX. Supply callbacks that copy accepted frames before returning and never call back into the node. Rate callbacks execute synchronously in the PREPARE handler. They must quiesce pending traffic before reconfiguration, maintain the nominal rate, apply the selected data rate, and return true only after verification. A gateway must finish sending PREPARE to the bus before reconfiguring its own controller.

1. The panel waits for a healthy, unique address and UID at every expected slot. Commands SCAN, STOP, RESET and management status frames use BRS off for compatibility across data timings.
2. PREPARE needs a fresh nonzero run ID and identical configuration for the entire bus. Routes 2 and 4 reject 8 Mbit/s. A rejected setting latches FAULT and keeps the preceding run ID. A matching retry while READY leaves the hardware and lease unchanged. A different session cannot take over a READY or RUNNING node. The last four accepted run IDs remain reserved, including after RESET, until displaced by newer sessions or a reboot. The host should also avoid reusing a recent low byte and drain the data FIFO when changing runs.
3. Wait for every node in READY with matching run ID, rate, route and configuration CRC-32 before START. START, KEEP and non-emergency STOP use only the run field after version and opcode validation. A duplicate START never restarts a test. KEEP refreshes the deadline in READY and RUNNING. A gap of 2,500,000 µs latches FAULT even if a later KEEP arrives. A host should send KEEP roughly every 500 ms.
4. The single source schedules its first frame 1,000 µs after START. Every next deadline is measured from the last successful enqueue, without traffic bursts to make up missed deadlines. Zero from the enqueue callback means retry on a later tick. Persistent backpressure for 100 ms and negative return values fault the node. Bus-off also latches FAULT. Delivery and arbitration latency are independent of the requested period.
5. STOP prevents further enqueues. Already queued data can remain in the hardware until the adapter drains it. The source reports DONE after the last enqueue. The destination continues validating arriving data until STOP. Wait for FIFO drain, then send STOP and collect STOPPED from the entire group before calculating final loss. A failed node remains in FAULT until a RESET with bus-off cleared. RESET clears the counters and session but preserves the data rate. Run PREPARE again before transmitting.
6. Periodic status uses a 500 ms period. Significant state transitions and commands other than KEEP and PAYLOAD schedule a status after `(address - 1) * 12500` µs from the next tick. Events before that slot coalesce into one report of the latest state. A short run can go directly from READY to DONE in the panel. Fault status is only observable when the transport still works. Treat missing replies as failures.

## Session agreement

Every node computes CRC-32/ISO-HDLC once, after the PREPARE and rate checks pass. Start with the exact 20 PREPARE bytes, including opcode, version and little-endian fields. For pattern 4 only, append the payload bytes in their original order up to the declared length. Exclude padding, PAYLOAD headers, CAN IDs, ASCII encoding and the serial CRC. Use the reflected polynomial `0xEDB88320`, initial state and final XOR `0xFFFFFFFF` (check value `0xCBF43926` for ASCII `123456789`). This checksum detects configuration mismatches. It does not prove delivery of subsequent data frames.

| PREPARE bytes | Appended payload | Expected status bytes 44–47 |
| --- | --- | --- |
| `02050128400001017856341203000000F4010000` | None | `CB 21 BD 65` |
| `02020128040401017856341203000000F4010000` | `00 FE 11 55` | `5C D9 72 C6` |

The accepted checksum remains tied to the reported run through READY, RUNNING, DONE, STOPPED and FAULT. It is zero at boot and after a successful RESET. A failed PREPARE retains the previous accepted run and checksum. Hosts must compare the field against their own calculation, even if the calculated value is zero. Use the same firmware revision on every board.

For delayed commands, nodes also keep a separate four-entry history of cancelled run IDs. A named STOP received even before PREPARE blocks subsequent PAYLOAD and PREPARE for that ID. Cancelling or expiring an upload similarly retires the staged ID. A repeated cancellation does not advance the history. Neither accepted nor cancelled history survives reboot. Emergency STOP with ID zero only cancels already known work. It cannot blacklist a run never seen by the node. Start a new test with a fresh ID and wait for every acknowledgement.

## Custom bytes (pattern 4)

Before PREPARE, broadcast one PAYLOAD command for each eight-byte block of the requested payload. These commands share the normal CAN ID, serial envelope and CRC, but use the following 20-byte layout.

| Byte offset | Value |
| --- | --- |
| 0 | 7 (PAYLOAD) |
| 1 | Zero-based block index, less than `ceil(length / 8)` |
| 2 | Total payload length in bytes, one of the supported CAN FD lengths |
| 3–6 | Zero |
| 7 | 1 (protocol version) |
| 8–11 | Same nonzero little-endian run ID as the following PREPARE |
| 12–19 | Eight bytes in wire order. Right-pad the final short block with zeros. |

A node stages one upload at a time while idle, stopped or done. The first valid block starts a 2.5 s window. Blocks may arrive in any order. Exact repeats are harmless. Conflicting contents for an index, inconsistent declared lengths, invalid indices, nonzero padding or nonzero reserved fields latch a configuration fault. A different run cannot overwrite an upload in progress. PREPARE for a non-custom pattern during a staged upload is a configuration error. A matching STOP, emergency STOP, RESET or timeout discards the staging session. Use a fresh nonce for the next attempt.

After all blocks, send PREPARE with pattern 4 and the exact total length. Each node checks the run ID, length and complete block mask before any rate change. Missing data causes a configuration fault. READY is the confirmation for the whole payload. There is no per-block response. READY and RUNNING nodes ignore later uploads, and recently used run IDs cannot claim the staging buffer. The payload consumes the full requested data area, without padding or a sequence prefix in the transmitted test frame.

For example, serial request `C07000400000000017856341200FE1155000000000CAE` followed by LF stages `00 FE 11 55` for run `0x12345678`. A subsequent PREPARE must specify length 4 and pattern 4.

## Payload and counters

The sequence occupies the low 20 bits of the identifier. Only one source and one session may transmit at a time. The remaining ID bits carry a marker and a short session tag. There is no sender address in a data frame. Control traffic and foreign session tags do not contribute to test counters. The full requested length remains available for pattern data. For byte index `i` starting at zero the five patterns are

| Code | Byte value |
| --- | --- |
| 0 | `(seq + i) & 255` |
| 1 | `0x55` |
| 2 | `0xAA` |
| 3 | xorshift32 output, one state update per byte |
| 4 | Exact bytes supplied by PAYLOAD commands, repeated in each frame |

Pattern 3 seeds each frame with `run ^ ((seq + 1) * 0x9e3779b9)`, replacing zero with 1. Use unsigned 32-bit arithmetic throughout. For each byte apply `x ^= x << 13`, then `x ^= x >> 17`, then `x ^= x << 5`, then emit `x & 255`. Run `0x12345678`, sequence 0 begins with `BC 9D FE 2D`.

Only the destination counts test frames. For the active tag it validates BRS, length, sequence range and pattern. A mismatch increments corrupt. A valid frame older than the next expected sequence increments duplicate, which includes late arrivals. A gap advances to the next sequence and does not fill in previously missed frames. The FIFO ordering requirement is important for this reason. TX counts enqueue success. RX counts correctly received frames. Final `TX - RX` already includes all missing and invalid frames, so do not add corrupt again. Duplicate and corrupt counters saturate at UINT32_MAX so sustained errors cannot wrap back to zero. Corrupt counts application-level mismatches which reach the receiver. CAN CRC failures rejected by hardware and transmissions subsequently recovered by automatic retries are not measured by this counter. TEC and REC are sampled controller indicators.
