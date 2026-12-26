#include "bench.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    int accept;
    bool rate_ok;
    unsigned rates, statuses, frames;
    BenchFrame last, status;
} FakeBus;

static int send_frame(void *ctx, const BenchFrame *f)
{
    FakeBus *bus = ctx;
    if (bus->accept != 1) return bus->accept;
    if (f->brs) {
        bus->frames++;
        bus->last = *f;
    } else {
        bus->statuses++;
        bus->status = *f;
    }
    return 1;
}

static bool set_rate(void *ctx, uint8_t rate)
{
    FakeBus *bus = ctx;
    assert(rate == 2 || rate == 5 || rate == 8);
    bus->rates++;
    return bus->rate_ok;
}

static BenchNode make_node(FakeBus *bus, uint8_t addr, uint8_t route, uint32_t now)
{
    BenchNode n;
    const uint8_t uid[12] = {42, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, addr};
    *bus = (FakeBus){.accept = 1, .rate_ok = true};
    BenchIO io = {bus, send_frame, set_rate};
    assert(bench_init(&n, addr, uid, route, io, now));
    return n;
}

static BenchFrame cmd(uint8_t op)
{
    /* 5 Mbps, node 1 => 40, 3 frames, 500 us, nonce 0x12345678. */
    BenchFrame f = {
        .id = BENCH_CMD_ID, .len = 20,
        .data = {op, 5, 1, 40, 64, 0, 1, 1, 0x78, 0x56, 0x34, 0x12,
                 3, 0, 0, 0, 0xf4, 1, 0, 0}
    };
    return f;
}

static void op(BenchNode *n, uint8_t code, uint32_t now)
{
    BenchFrame f = cmd(code);
    bench_receive(n, &f, now);
}

static void test_clock(void)
{
    FakeBus bus;
    uint32_t start = UINT32_MAX - 650u;
    BenchNode n = make_node(&bus, 1, 1, start);
    bench_tick(&n, start);
    assert(bus.statuses == 1 && bus.status.id == 0x101 && bus.status.len == 48);
    assert(bus.status.data[0] == B_IDLE && bus.status.data[2] == 2 &&
           bus.status.data[3] == 1 && bus.status.data[7] == 1);
    assert(!memcmp(bus.status.data + 32, n.uid, 12));
    op(&n, B_PREPARE, start);
    op(&n, B_PREPARE, start + 1);
    assert(n.state == B_READY && bus.rates == 1 && n.run == 0x12345678);
    op(&n, B_START, start + 2);
    bench_tick(&n, start + 1001);
    assert(n.tx == 0);
    bench_tick(&n, start + 1002);
    assert(n.tx == 1 && bus.last.id == 0x17800000 && bus.last.brs);
    op(&n, B_PREPARE, start + 1003);
    op(&n, B_START, start + 1004);
    assert(bus.rates == 1 && n.tx == 1 && n.started == start + 2);
    bench_tick(&n, start + 1501);
    assert(n.tx == 1);
    bench_tick(&n, start + 1502);
    assert(n.tx == 2 && bus.last.id == 0x17800001);
    bench_tick(&n, start + 2002);
    assert(n.state == B_DONE && n.elapsed_us == 2000 && n.tx == 3);
    assert(bus.status.data[0] == B_DONE && bus.status.data[12] == 3);
    assert(bus.status.data[28] == 0xd0 && bus.status.data[29] == 7);
    op(&n, B_STOP, start + 3000);
    op(&n, B_START, start + 3001);
    assert(n.state == B_STOPPED && n.tx == 3 && n.elapsed_us == 2000);
    op(&n, B_RESET, start + 3002);
    op(&n, B_PREPARE, start + 3003);
    op(&n, B_START, start + 3004);
    assert(n.state == B_IDLE && !n.tx && !n.run && bus.rates == 1);

    n = make_node(&bus, 40, 1, start);
    bench_tick(&n, start + 487499);
    assert(bus.statuses == 0);
    bench_tick(&n, start + 487500);
    bench_tick(&n, start + 987500);
    assert(bus.statuses == 2 && bus.status.id == 0x128);
    for (unsigned i = 10; i <= 15; i++) {
        op(&n, B_SCAN, start + i * 100000u);
        bench_tick(&n, start + i * 100000u);
    }
    assert(bus.statuses == 3); /* repeated scans may not starve higher IDs */
}

static BenchFrame chunk(uint8_t length, uint8_t index)
{
    BenchFrame f = cmd(B_PAYLOAD);
    f.data[1] = index;
    f.data[2] = length;
    memset(f.data + 3, 0, 4);
    memset(f.data + 12, 0, 8);
    for (unsigned i = 0; i < 8 && index * 8u + i < length; i++)
        f.data[12 + i] = (uint8_t)(37 * (index * 8u + i));
    return f;
}

static void test_payloads(void)
{
    static const uint8_t sizes[] = {1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};
    for (unsigned i = 0; i < sizeof sizes; i++) {
        for (unsigned j = 0; j < 5; j++) {
            FakeBus a,b,c;
            BenchNode src = make_node(&a, 1, 1, 0);
            BenchNode dst = make_node(&b, 40, 1, 0);
            BenchNode other = make_node(&c, 11, 1, 0);
            BenchFrame f = cmd(B_PREPARE);
            f.data[4] = sizes[i];
            f.data[5] = (uint8_t)j;
            if (j == 4) {
                /* Reverse chunk order and retry each chunk. */
                for (unsigned k = (sizes[i] + 7u) / 8u; k; k--) {
                    BenchFrame c = chunk(sizes[i], (uint8_t)(k - 1));
                    bench_receive(&src, &c, 0);
                    bench_receive(&src, &c, 0);
                    bench_receive(&dst, &c, 0);
                    bench_receive(&other, &c, 0);
                }
            }
            bench_receive(&src, &f, 0);
            bench_receive(&dst, &f, 0);
            bench_receive(&other, &f, 0);
            if (j == 4) {
                BenchFrame late = chunk(sizes[i], 0);
                late.data[12] ^= 0xff;
                bench_receive(&src, &late, 0); /* sealed in READY */
                bench_receive(&src, &f, 0);    /* idempotent PREPARE */
                assert(src.state == B_READY && a.rates == 1);
            }
            op(&src, B_START, 0);
            op(&dst, B_START, 0);
            op(&other, B_START, 0);
            for (unsigned k = 0; k < 3; k++) {
                unsigned now = 1000 + 500 * k;
                bench_tick(&src, now);
                assert(a.last.len == sizes[i]);
                if (j == 0) assert(a.last.data[sizes[i]-1] == sizes[i]-1 + k);
                if (j == 1) assert(a.last.data[0] == 0x55);
                if (j == 2) assert(a.last.data[0] == 0xAA);
                if (j == 3 && i == 14 && k == 0) {
                    const uint8_t sample[] = {0xbc, 0x9d, 0xfe, 0x2d};
                    assert(!memcmp(sample, a.last.data, sizeof sample));
                }
                if (j == 4) {
                    for (unsigned m = 0; m < sizes[i]; m++)
                        assert(a.last.data[m] == (uint8_t)(37 * m));
                    BenchFrame late = chunk(sizes[i], 0);
                    late.data[8]++;
                    late.data[12] ^= 0xff;
                    bench_receive(&dst, &late, now); /* sealed in RUNNING */
                }
                BenchFrame bad = a.last;
                bad.data[sizes[i] - 1] ^= 0x40;
                bench_receive(&dst, &bad, now);
                bench_receive(&dst, &a.last, now);
                bench_receive(&dst, &a.last, now);
                bench_receive(&other, &a.last, now);
            }
            assert(src.tx == 3 && dst.rx == 3 && dst.duplicate == 3 && dst.corrupt == 3);
            assert(!other.tx && !other.rx && !other.duplicate && !other.corrupt);
        }
    }
}

static void test_custom_rejections(void)
{
    FakeBus bus;
    BenchNode n = make_node(&bus, 1, 1, 0);
    BenchFrame f = cmd(B_PREPARE);
    f.data[4] = 12;
    f.data[5] = 4;
    BenchFrame c = chunk(12, 0);
    BenchFrame tail = chunk(12, 1);
    /* Invalid indices, length, padding and all reserved bytes. */
    const uint8_t rejects[][2] = {{1,2},{1,255},{2,0},{2,9},{2,65},
                                  {3,1},{4,1},{5,1},{6,1},{16,1},{19,1}};
    for (unsigned i = 0; i < sizeof rejects / sizeof rejects[0]; i++) {
        BenchFrame bad = tail;
        bad.data[rejects[i][0]] = rejects[i][1];
        bench_receive(&n, &bad, 0);
        assert(n.error == B_CONFIG && n.state == B_FAULT);
        op(&n, B_RESET, 0);
    }
    BenchFrame bad = c;
    memset(bad.data + 8, 0, 4);
    bench_receive(&n, &bad, 0);
    assert(n.error == B_CONFIG);
    op(&n, B_RESET, 0);

    /* Partial upload cannot be completed by a different run. */
    bench_receive(&n, &c, 0);
    bad = tail;
    bad.data[8]++;
    bench_receive(&n, &bad, 0);
    bench_receive(&n, &f, 0);
    assert(n.error == B_CONFIG && !bus.rates);
    op(&n, B_RESET, 0);

    /* A conflicting duplicate or inconsistent size faults immediately. */
    for (unsigned i = 0; i < 2; i++) {
        n = make_node(&bus, 1, 1, 0);
        bench_receive(&n, &c, 0);
        bad = c;
        if (i) bad.data[2] = 16;
        else bad.data[12] ^= 1;
        bench_receive(&n, &bad, 0);
        assert(n.error == B_CONFIG && n.state == B_FAULT);
        op(&n, B_RESET, 0);
    }

    for (unsigned i = 0; i < 6; i++) {
        n = make_node(&bus, 1, 1, 0);
        bench_receive(&n, &c, 0);
        bench_receive(&n, &tail, 0);
        assert(n.state == B_IDLE && !n.run);
        bad = f;
        switch (i) {
        case 0: bad.data[4] = 16; break; /* same chunk count, wrong length */
        case 1: bad.data[8]++; break;    /* wrong nonce */
        case 2: op(&n, B_RESET, 0); break;
        case 3: op(&n, B_STOP, 0); break;
        case 4: bench_tick(&n, BENCH_LEASE_US); break;
        case 5: {
            BenchFrame stop = cmd(B_STOP);
            memset(stop.data + 8, 0, 4);
            bench_receive(&n, &stop, 0);
            break;
        }
        }
        uint32_t now = i == 4 ? BENCH_LEASE_US : 1;
        if (i >= 2) { /* Even replaying the entire abandoned upload is ignored. */
            bench_receive(&n, &c, now);
            bench_receive(&n, &tail, now);
        }
        bench_receive(&n, &bad, now);
        op(&n, B_START, now);
        bench_tick(&n, now + 1000);
        assert(!bus.rates && !bus.frames);
        if (i < 2) assert(n.error == B_CONFIG);
        else assert(n.state == B_IDLE && !n.stage_run);
    }

    /* A delayed upload for an old accepted run must not claim the buffer. */
    n = make_node(&bus, 1, 1, 0);
    op(&n, B_PREPARE, 0);
    op(&n, B_RESET, 0);
    bench_receive(&n, &c, 0);
    bench_receive(&n, &tail, 0);
    bench_receive(&n, &f, 0);
    assert(n.state == B_IDLE && bus.rates == 1);
    c.data[8]++;
    tail.data[8]++;
    f.data[8]++;
    bench_receive(&n, &c, 0);
    bench_receive(&n, &tail, 0);
    bench_receive(&n, &f, 0);
    assert(n.state == B_READY && bus.rates == 2);
}

static void test_gaps(void)
{
    FakeBus bus;
    BenchNode n = make_node(&bus, 40, 1, 0);
    op(&n, B_PREPARE, 0);
    op(&n, B_START, 0);
    BenchFrame f = {.id=0x17900002, .brs=true, .len=64};
    for (unsigned i = 0; i < 64; i++) f.data[i] = (uint8_t)(2 + i);
    bench_receive(&n, &f, 10); /* wrong run tag */
    assert(!n.rx && !n.corrupt);
    f.id = 0x17800003;
    bench_receive(&n, &f, 11); /* out of range */
    f.id--;
    f.brs = false;
    bench_receive(&n, &f, 12);
    f.brs = true;
    f.len = 65;
    bench_receive(&n, &f, 13);
    assert(n.corrupt == 3 && !n.rx);
    f.len = 64;
    bench_receive(&n, &f, 14); /* seq 2 arrives, 0 and 1 were lost */
    f.id--;
    for (unsigned i = 0; i < 64; i++) f.data[i]--;
    bench_receive(&n, &f, 15); /* late seq 1 */
    assert(n.rx == 1 && n.duplicate == 1 && n.corrupt == 3);
    op(&n, B_STOP, 16);
    bench_receive(&n, &f, 17);
    assert(n.duplicate == 1);
}

static void test_rejections(void)
{
    FakeBus bus;
    BenchNode n = make_node(&bus, 1, 1, 0);
    uint8_t uid[12] = {0};
    BenchIO io = n.io;
    assert(!bench_init(&n, 0, uid, 1, io, 0));
    assert(!bench_init(&n, 41, uid, 1, io, 0));
    assert(!bench_init(&n, 1, uid, 5, io, 0));
    io.set_rate = NULL;
    assert(!bench_init(&n, 1, uid, 1, io, 0));

    BenchFrame f = cmd(B_PREPARE);
    f.len--;
    bench_receive(&n, &f, 0);
    f.len++;
    f.brs = true;
    bench_receive(&n, &f, 0);
    f.brs = false;
    f.data[7] = 0;
    bench_receive(&n, &f, 0);
    assert(n.state == B_IDLE && bus.rates == 0);

    const uint8_t rejects[][2] = {{1,3},{2,0},{3,41},{3,1},{4,0},{4,9},{4,63},
                                  {5,5},{6,2},{12,0},{15,1},{16,243},{19,1}};
    for (unsigned i = 0; i < sizeof rejects / sizeof rejects[0]; i++) {
        f = cmd(B_PREPARE);
        f.data[rejects[i][0]] = rejects[i][1];
        bench_receive(&n, &f, 0);
        assert(n.state == B_FAULT && bus.rates == 0);
        op(&n, B_RESET, 0);
    }
    f = cmd(B_PREPARE);
    memset(f.data + 8, 0, 4);
    bench_receive(&n, &f, 0);
    assert(n.error == B_CONFIG && bus.rates == 0);
    for (uint8_t route = 1; route <= 4; route++) {
        n = make_node(&bus, 1, route, 0);
        f = cmd(B_PREPARE);
        f.data[1] = 8;
        f.data[6] = route;
        bench_receive(&n, &f, 0);
        if (route & 1) assert(n.state == B_READY && n.rate == 8);
        else assert(n.error == B_RATE && bus.rates == 0);
    }
    n = make_node(&bus, 1, 1, 0);
    bus.rate_ok = false;
    op(&n, B_PREPARE, 0);
    assert(n.error == B_RATE && n.rate == 2);
}

static void test_stop_and_faults(void)
{
    FakeBus bus;
    BenchNode n = make_node(&bus, 1, 1, 0);
    op(&n, B_PREPARE, 0);
    BenchFrame f = cmd(B_START);
    f.data[8]++;
    bench_receive(&n, &f, 1);
    assert(n.state == B_READY);
    op(&n, B_START, 2);
    f.data[0] = B_PREPARE;
    bench_receive(&n, &f, 3);
    f.data[0] = B_STOP;
    bench_receive(&n, &f, 4);
    assert(n.state == B_RUNNING && n.run == 0x12345678);
    memset(f.data + 8, 0, 4);
    bench_receive(&n, &f, 5);
    bench_tick(&n, 10000);
    assert(n.state == B_STOPPED && n.tx == 0);

    n = make_node(&bus, 1, 1, 0);
    op(&n, B_PREPARE, 0);
    f = cmd(B_PREPARE);
    f.data[4] = 8;
    bench_receive(&n, &f, 1);
    assert(n.error == B_CONFIG && n.state == B_FAULT && bus.rates == 1);

    n = make_node(&bus, 1, 1, 0);
    op(&n, B_PREPARE, 0);
    op(&n, B_START, 0);
    bus.accept = 0;
    bench_tick(&n, 1000);
    bus.accept = 1;
    bench_tick(&n, 5000);
    assert(n.tx == 1 && n.next_tx == 5500);
    bus.accept = 0;
    bench_tick(&n, 5500);
    bench_tick(&n, 105500);
    assert(n.error == B_TRANSMIT && n.tx == 1);

    n = make_node(&bus, 1, 1, 0);
    op(&n, B_PREPARE, 0);
    op(&n, B_START, 0);
    bus.accept = -1;
    bench_tick(&n, 1000);
    assert(n.state == B_FAULT && n.error == B_IO && !n.tx);
    n = make_node(&bus, 1, 1, 0);
    op(&n, B_PREPARE, 0);
    op(&n, B_START, 0);
    bench_health(&n, 255, 5, true);
    op(&n, B_RESET, 1);
    bench_tick(&n, 1000);
    assert(n.error == B_BUS_OFF && n.state == B_FAULT && !n.tx);
    assert(bus.status.data[4] == 255 && bus.status.data[5] == 5 && bus.status.data[6]);
    bench_health(&n, 0, 0, false);
    op(&n, B_RESET, 1001);
    assert(n.state == B_IDLE && n.error == B_OK);
}

static void test_lease(void)
{
    FakeBus bus;
    uint32_t t = UINT32_MAX - 1230000u;
    BenchNode n = make_node(&bus, 1, 1, t);
    op(&n, B_PREPARE, t);
    op(&n, B_START, t + BENCH_LEASE_US);
    assert(n.error == B_TIMEOUT && !n.tx);
    n = make_node(&bus, 1, 1, t);
    op(&n, B_PREPARE, t);
    op(&n, B_KEEP, t + 2000000);
    op(&n, B_START, t + 3000000);
    assert(n.state == B_RUNNING);
    op(&n, B_KEEP, t + 3000000 + BENCH_LEASE_US);
    assert(n.state == B_FAULT && n.error == B_TIMEOUT && !n.tx);
    n = make_node(&bus, 40, 1, t);
    op(&n, B_PREPARE, t);
    op(&n, B_START, t);
    for (int i = 0; i < 2150; ++i) {
        t += 2000000;
        op(&n, B_KEEP, t);
    }
    assert(n.state == B_RUNNING && n.elapsed_us == UINT32_MAX);
}

static void test_config_and_replay(void)
{
    const uint8_t zero[] = {0,0,0,0}, golden[] = {0xcb,0x21,0xbd,0x65};
    FakeBus bus;
    BenchNode n = make_node(&bus, 1, 1, 0);
    BenchFrame f;
    bench_status(&n, &f);
    assert(!memcmp(f.data + 44, zero, 4));
    op(&n, B_PREPARE, 0);
    bench_status(&n, &f);
    assert(!memcmp(f.data + 44, golden, 4));
    op(&n, B_START, 1);
    op(&n, B_STOP, 2);
    bench_status(&n, &f);
    assert(!memcmp(f.data + 44, golden, 4));
    op(&n, B_RESET, 3);
    bench_status(&n, &f);
    assert(!memcmp(f.data + 44, zero, 4));

    /* A matching STOP that overtakes PREPARE must retire its nonce. Duplicate
     * cancellations must not evict the previously accepted run from memory. */
    for (unsigned i = 1; i < 9; i++) {
        f = cmd(B_STOP);
        f.data[8] += i;
        bench_receive(&n, &f, i + 3);
        bench_receive(&n, &f, i + 3);
    }
    for (unsigned i = 0; i < 9; i++) {
        if (i > 0 && i < 5) continue; /* only last four cancellations retained */
        f = cmd(B_PREPARE);
        f.data[8] += i;
        bench_receive(&n, &f, 20);
        f.data[0] = B_START;
        bench_receive(&n, &f, 20);
        bench_tick(&n, 20);
    }
    assert(n.state == B_IDLE && bus.rates == 1 && !bus.frames);

    /* A 12-byte upload excludes the final four padding bytes from the CRC.
     * The expected value comes from an independent zlib.crc32 calculation. */
    for (unsigned i = 0; i < 3; i++) {
        n = make_node(&bus, 1, 1, 0);
        f = chunk(12, 0);
        bench_receive(&n, &f, 0);
        f = chunk(12, 1);
        if (i == 1) f.data[15] ^= 1;
        bench_receive(&n, &f, 1);
        f = cmd(B_PREPARE);
        f.data[4] = 12;
        f.data[5] = (i == 2) ? 0 : 4;
        bench_receive(&n, &f, 2);
        if (i == 2) {
            assert(n.error == B_CONFIG && !bus.rates); /* no pattern downgrade */
        } else {
            assert(n.state == B_READY);
            assert((n.config_crc == 0x95d7d732u) == (i == 0));
        }
    }
}

/* Drop exactly one control message at one board. Model the host's READY
 * barrier, then exercise local protection when the host cannot reach a peer.
 * All 40 slots, including source, destination and observers, must be covered. */
static void test_missing_commands(void)
{
    const uint8_t missing[] = {B_PAYLOAD, B_PREPARE, B_START, B_KEEP, B_STOP};
    FakeBus buses[BENCH_MAX];
    BenchNode nodes[BENCH_MAX];
    for (unsigned mode = 0; mode < sizeof missing; mode++) {
        uint8_t drop = missing[mode];
        for (unsigned victim = 0; victim < BENCH_MAX; victim++) {
            uint32_t now = UINT32_MAX - 2000000u;
            BenchFrame upload = chunk(8, 0);
            BenchFrame prepare = cmd(B_PREPARE);
            prepare.data[4] = 8;
            prepare.data[5] = 4;
            prepare.data[12] = 6;
            prepare.data[16] = 0x40; /* one second between data frames */
            prepare.data[17] = 0x42;
            prepare.data[18] = 0x0f;
            unsigned ready = 0;
            for (unsigned i = 0; i < BENCH_MAX; i++) {
                BenchNode *n = &nodes[i];
                *n = make_node(&buses[i], (uint8_t)(i+1), 1, now);
                if (i != victim || drop != B_PAYLOAD) bench_receive(n, &upload, now);
                if (i != victim || drop != B_PREPARE) bench_receive(n, &prepare, now);
                if (n->state == B_READY) ready++;
            }
            if (drop == B_PAYLOAD || drop == B_PREPARE) {
                assert(ready == BENCH_MAX - 1);
                for (unsigned i = 0; i < BENCH_MAX; i++) {
                    op(&nodes[i], B_STOP, now);
                    /* A late copy of the missed message cannot arm a test. */
                    bench_receive(&nodes[i], &upload, now);
                    bench_receive(&nodes[i], &prepare, now);
                    op(&nodes[i], B_START, now);
                    bench_tick(&nodes[i], now + 1000);
                    assert(!buses[i].frames && nodes[i].state != B_RUNNING);
                }
                continue;
            }
            assert(ready == BENCH_MAX);
            for (unsigned i = 0; i < BENCH_MAX; i++) {
                assert(nodes[i].config_crc == nodes[0].config_crc);
                if (i != victim || drop != B_START) op(&nodes[i], B_START, now);
            }
            for (unsigned ms = 1; ms <= 2600; ms++) {
                now += 1000;
                for (unsigned i = 0; i < BENCH_MAX; i++) {
                    BenchNode *n = &nodes[i];
                    if (drop == B_STOP && ms == 5 && i != victim) op(n, B_STOP, now);
                    if (drop != B_STOP && ms % 500 == 0 && (i != victim || drop != B_KEEP))
                        op(n, B_KEEP, now);
                    unsigned before = buses[i].frames;
                    bench_tick(n, now);
                    if (buses[i].frames != before) {
                        assert(i == 0);
                        for (unsigned j = 1; j < BENCH_MAX; j++)
                            bench_receive(&nodes[j], &buses[i].last, now);
                    }
                }
            }
            if (drop == B_START) {
                assert(nodes[victim].state == B_READY);
                assert(nodes[0].tx == (victim == 0 ? 0u : 3u));
                assert(nodes[39].rx == (victim == 0 || victim == 39 ? 0u : 3u));
            } else {
                BenchNode *n = &nodes[victim];
                assert(n->state == B_FAULT && n->error == B_TIMEOUT);
                uint32_t tx = n->tx;
                op(n, B_KEEP, now);
                op(n, B_START, now);
                bench_tick(n, now + 1000000);
                assert(n->state == B_FAULT && n->tx == tx);
            }
        }
    }
}

static void test_million_frames(void)
{
    FakeBus a,b;
    uint32_t now = UINT32_MAX - 15500u;
    BenchNode src = make_node(&a, 1, 1, now), dst = make_node(&b, 40, 1, now);
    BenchFrame f = cmd(B_PREPARE);
    f.data[12] = 0x40; /* 1,000,000 packets */
    f.data[13] = 0x42;
    f.data[14] = 0x0f;
    f.data[16] = 0x19; /* 10,009 us interval */
    f.data[17] = 0x27;
    bench_receive(&src, &f, now);
    bench_receive(&dst, &f, now);
    op(&src, B_START, now);
    op(&dst, B_START, now);

    /* Deterministic loss, duplicates, malformed and foreign frames. Compare
     * against independent counters through multiple microsecond wraps. */
    uint32_t seed = 12345, lost = 0, corrupt = 0, dup = 0;
    for (uint32_t seq = 0; seq < BENCH_MAX_COUNT; seq++) {
        now += seq ? 10009u : 1000u;
        if (seq % 50 == 0) {
            op(&src, B_KEEP, now);
            op(&dst, B_KEEP, now);
        }
        bench_tick(&src, now);
        assert(src.tx == seq + 1 && a.last.id == (0x17800000u | seq));
        assert(a.last.data[63] == (uint8_t)(seq + 63));
        seed = seed * 1664525u + 1013904223u;
        unsigned action = seed >> 28;
        f = a.last;
        if (action == 0) {
            lost++;
        } else if (action == 1 || action == 2) {
            if (action == 1) f.data[seed & 63u] ^= 1;
            else f.len = 48;
            bench_receive(&dst, &f, now);
            corrupt++;
        } else {
            if (action == 3) {
                bench_receive(&dst, &f, now);
                dup++;
            }
            if (action == 4) {
                f.id ^= 1u << 20;
                bench_receive(&dst, &f, now);
            }
            bench_receive(&dst, &a.last, now);
        }
        bench_tick(&dst, now);
        assert(dst.rx == src.tx - lost - corrupt && dst.corrupt == corrupt && dst.duplicate == dup);
    }
    assert(src.state == B_DONE && dst.state == B_RUNNING);
    assert(src.elapsed_us == UINT32_MAX && dst.elapsed_us == UINT32_MAX);
    assert(lost && dup && corrupt && a.frames == BENCH_MAX_COUNT);
    dst.duplicate = dst.corrupt = UINT32_MAX;
    f = a.last;
    f.id = 0x17800000u;
    for (unsigned i = 0; i < 64; i++) f.data[i] = (uint8_t)i;
    bench_receive(&dst, &f, now);
    f.brs = false;
    bench_receive(&dst, &f, now);
    assert(dst.duplicate == UINT32_MAX && dst.corrupt == UINT32_MAX);
    op(&src, B_STOP, now);
    op(&dst, B_STOP, now);
    assert(src.state == B_STOPPED && dst.state == B_STOPPED);
}

int main(void)
{
    test_clock();
    test_payloads();
    test_custom_rejections();
    test_gaps();
    test_rejections();
    test_stop_and_faults();
    test_lease();
    test_config_and_replay();
    test_missing_commands();
    test_million_frames();
    puts("PASS node: 75 payload configurations, CRC-32, replay, 200 message-loss cases, 1,000,000 frames");
    return 0;
}
