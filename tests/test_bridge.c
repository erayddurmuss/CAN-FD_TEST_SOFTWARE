#include "bench_bridge.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static char reply[105];
static int can_accept, attempts;

static void write_line(void *ctx, const char *line, uint16_t length)
{
    (void)ctx;
    assert(length == 104);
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
    assert(f->id == BENCH_CMD_ID);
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
    b.node.state=B_RUNNING;
    b.node.run=123;
    can_accept=0;
    feed(&b, "C040000000000000100000000000000000000000093E5\n");
    assert(b.node.state==B_STOPPED && attempts==1 && b.busy==1);
    puts("PASS bridge: framing, resynchronization and local stop on failed CAN transmission");
}
