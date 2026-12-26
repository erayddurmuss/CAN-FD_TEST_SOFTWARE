#include "bench_bridge.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static char reply[105];
static int can_accept, attempts;
static BenchFrame last;

static void write_line(void *ctx, const char *line, uint16_t length)
{
    (void)ctx;
    assert(length == 104 || length == 44);
    reply[length] = 0;
    memcpy(reply, line, length);
}
static bool rate(void *ctx, uint8_t mbps)
{
    (void)ctx;
    return mbps==2;
}
static int send(void *ctx, const BenchFrame *f)
{
    (void)ctx;
    last = *f;
    assert(f->id == BENCH_CMD_ID || (f->id & BENCH_DATA_FLAG));
    ++attempts;
    return can_accept;
}
static void feed(BenchBridge *b, const char *line)
{
    bridge_feed(b, line, (uint16_t)strlen(line), 123);
}
int main(void)
{
    BenchBridge b;
    BenchIO hw = {NULL, send, rate};
    const uint8_t uid[12] = {1};
    assert(bridge_init(&b, 1, uid, 1, hw, write_line, NULL, 0));
    feed(&b, "short\n");
    for (int i=0; i<512; ++i) feed(&b,"C");
    feed(&b, "\n");
    assert(b.bad_lines==2 && attempts==0);
    bench_tick(&b.node,0);
    assert(!strncmp(reply,"S01",3) && reply[103]=='\n');
    feed(&b,"Q12345678FFFF\n");
    assert(b.bad_lines == 3 && attempts == 0 && reply[0] == 'S');
    feed(&b,"Q1234");
    feed(&b,"56786F63\n");
    assert(!strcmp(reply,"G12345678010101010000000000000000000000DE7A\n"));
    assert(attempts == 0 && b.node.state == B_IDLE);
    b.node.state=B_RUNNING;
    b.node.run=123;
    can_accept=0;
    feed(&b, "C040000000000000100000000000000000000000093E5\n");
    assert(b.node.state==B_STOPPED && attempts==1 && b.busy==1);
    can_accept = 1;
    feed(&b, "C08000400000000017856341200FE115500000000D889\n"); /* unknown */
    feed(&b, "C07000400000000017856341200FE1155000000000CAF\n"); /* bad CRC */
    assert(b.bad_lines==5 && attempts==1);
    feed(&b, "C0700040000000001785634");
    feed(&b, "1200FE1155000000000CAE\n");
    assert(attempts==2 && last.id==BENCH_CMD_ID && last.len==20 && !last.brs);
    assert(last.data[0]==B_PAYLOAD && last.data[2]==4);
    feed(&b, "C02020128040401017856341203000000F4010000D778\n");
    assert(b.node.state==B_READY && b.node.pattern==4);
    feed(&b, "C03020128040401017856341203000000F4010000F1D2\n");
    bridge_tick(&b, 1123);
    const uint8_t payload[4] = {0, 0xfe, 0x11, 0x55};
    assert(attempts==5 && last.id==0x17800000 && last.brs && last.len==4);
    assert(!memcmp(last.data, payload, sizeof payload));
    puts("PASS bridge: framing, resynchronization, local stop and custom payload");
}
