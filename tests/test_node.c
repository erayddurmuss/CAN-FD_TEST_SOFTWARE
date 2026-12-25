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

static void test_payloads(void)
{
    static const uint8_t sizes[] = {1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};
    for (unsigned i = 0; i < sizeof sizes; i++) {
        for (unsigned j = 0; j < 4; j++) {
            FakeBus a,b,c;
            BenchNode src = make_node(&a, 1, 1, 0);
            BenchNode dst = make_node(&b, 40, 1, 0);
            BenchNode other = make_node(&c, 11, 1, 0);
            BenchFrame f = cmd(B_PREPARE);
            f.data[4] = sizes[i];
            f.data[5] = (uint8_t)j;
            bench_receive(&src, &f, 0);
            bench_receive(&dst, &f, 0);
            bench_receive(&other, &f, 0);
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
                BenchFrame bad = a.last;
                bad.data[0] ^= 0x40;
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
                                  {5,4},{6,2},{12,0},{15,1},{16,243},{19,1}};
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

int main(void)
{
    test_clock();
    test_payloads();
    test_gaps();
    test_rejections();
    test_stop_and_faults();
    test_lease();
    puts("bench node tests passed (6 suites, 60 payload configurations)");
    return 0;
}
