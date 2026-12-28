"""Run both ports on each Cortex-M7. Model controller events, not electrical effects."""
from collections import namedtuple
from pathlib import Path
import struct
import sys
from unicorn import UC_HOOK_MEM_WRITE
from test_periodic_firmware import Board, Stats, CAN, GPIOA, GPIOB, RAM, TIMING

BASE = (CAN, CAN+0x400)
STB = (GPIOB, GPIOA)
DualStats = namedtuple('DualStats', Stats._fields + ('bus_offs', 'timeouts', 'recoveries'))
FRAME = struct.pack('<II', 0x101 << 18, 0x3f << 16) + bytes([0x55])*64


class Dual(Board):
    def __init__(self, folder, rate, role):
        self.sent = [[], []]
        super().__init__(folder / f'{role}.hex', 1, rate, role == 'TX', 0x101)
        self.write(BASE[1]+0xc4, 8)
        self.cpu.hook_add(UC_HOOK_MEM_WRITE, self.pop, begin=BASE[1]+0xa8, end=BASE[1]+0xab)

    def stats(self, i):
        size = 4*len(DualStats._fields)
        data = self.cpu.mem_read(self.sym['periodic_stats'] + i*size, size)
        return DualStats(*struct.unpack('<'+'I'*len(DualStats._fields), data))

    def assert_config(self, channel, mbps, tx, identifier):
        assert not any(self.stb.values()) and self.read(self.sym['SystemCoreClock']) == 200000000
        pre, sjw, t1, t2 = TIMING[mbps]
        for i, base in enumerate(BASE):
            assert self.stats(i).state == 1 and not self.sent[i]
            assert self.read(base+0x18) & 0x361 == 0x340
            assert self.read(base+0x1c) == 0x06070e03
            assert self.read(base+12) == (tx<<23 | (pre-1)<<16 | (t1-1)<<8 | (t2-1)<<4 | (sjw-1))
            assert self.read(base+0xa0) == 0x200004 + i*0x1400
            assert self.read(base+0xc0) == 0x08000904 + i*0x1400
            if tx:
                assert self.read(base+0x48) == (pre*t1)<<8
            else:
                assert self.read(RAM+i*0x1400) == 0x880007ff | identifier<<16

    def capture(self, cpu, access, addr, size, mask, ctx):
        self.can = addr-0xd0
        super().capture(cpu, access, addr, size, mask, ctx)
        self.sent[BASE.index(self.can)].append(self.frames[-1][1])

    def pop(self, cpu, access, addr, size, index, ctx):
        self.can = addr-0xa8
        super().pop(cpu, access, addr, size, index, ctx)

    def deliver(self, i, time, receiver):
        assert self.sent[i].pop(0) == FRAME
        self.can = BASE[i]
        self.complete(receiver is not None)
        if receiver:
            idx = receiver.stats(i).rx_total % 32
            receiver.cpu.mem_write(RAM+i*0x1400+4+idx*72, FRAME)
            receiver.write(BASE[i]+0xa4, (idx<<8)|1)
            receiver.poll(time)
        else:
            self.write(self.can+0x44, 0x23)  # error passive, ACK error
            self.write(self.can+0x40, 128)
        self.poll(time+1)


def exercise(root, rate, bad):
    folder = root/'dual'/f'{rate}Mbps'
    tx, rx = (Dual(folder, rate, role) for role in ('TX','RX'))
    good = 1-bad
    base = BASE[bad]
    for n in range(1, 201):
        now = n*10000
        tx.poll(now-1)
        assert tx.sent == [[], []]
        tx.poll(now)
        tx.deliver(good, now, rx)
        tx.deliver(bad, now, rx if n > 100 else None)
        assert tx.stats(good).tx_confirmed == rx.stats(good).rx_ok == n
    assert tx.stats(bad).tx_failed == tx.stats(bad).tx_confirmed == rx.stats(bad).rx_ok == 100
    for dev in (tx, rx):
        dev.write(base+0x18, dev.read(base+0x18)|1)
        dev.write(base+0x44, 128)
        dev.poll(now+2)
        assert dev.stb[STB[bad]] and not dev.stb[STB[good]]
        assert dev.stats(bad).state == 4
    for n in range(201, 311):
        time = n*10000
        tx.poll(time)
        tx.deliver(good, time, rx)
        assert not tx.sent[bad]
        assert rx.stats(good).rx_ok == tx.stats(good).tx_confirmed == n
    for dev in (tx, rx):
        assert not dev.stb[STB[bad]] and not dev.read(base+0x18)&1
        assert dev.stats(bad).state == 6
        dev.write(base+0x44, 0)  # controller has observed sufficient idle
        dev.poll(time+2)
        assert dev.stats(bad).recoveries == 1 and dev.stats(bad).state == 1
    tx.poll(time+10002)
    tx.deliver(good,time+10002,rx)
    tx.deliver(bad,time+10002,rx)
    assert tx.stats(bad).tx_confirmed == rx.stats(bad).rx_ok == 101
    # Hold one request pending. Keep acknowledging its peer during timeout and retry.
    for n in range(312, 430):
        time = n*10000+2
        tx.poll(time)
        tx.deliver(good,time,rx)
        if n == 322:
            assert tx.stats(bad).state == 5 and tx.stb[STB[bad]]
            assert tx.read(base+0xd4) and tx.sent[bad].pop() == FRAME
            tx.write(base+0xcc, 0)
        if n > 322 and tx.sent[bad]:
            tx.deliver(bad,time,rx)
    assert tx.stats(bad).recoveries == 2 and tx.stats(bad).tx_confirmed > 101
    assert tx.stats(good).tx_confirmed == rx.stats(good).rx_ok == 429
    assert not tx.stats(good).tx_skipped and not tx.stats(good).tx_failed
    print(f'PASS {rate} Mbps fault on FDCAN{bad+1}: ACK loss, Bus-Off, timeout, recovery, 429 peer frames')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without -O')
    for speed in (2, 5):
        for index in (0, 1):
            exercise(Path(sys.argv[1]), speed, index)
