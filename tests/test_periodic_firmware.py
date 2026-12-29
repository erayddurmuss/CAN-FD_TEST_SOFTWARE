"""Run autonomous TX and RX Intel HEX pairs produced by build_periodic.py --elf.

Boot from flash, use ELF only for symbol locations, drive TIM2 in microseconds
and transfer FDCAN message RAM between two Cortex-M7 instances. Registers are
idealized. This does not model wire timing, arbitration or a physical ACK.
The pulse test at start meets modelled transceivers: good, dead, held low,
slow to release, and one whose STB line is inverted.
"""
import argparse
from collections import namedtuple
import csv
import hashlib
from pathlib import Path
import struct
import sys

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M7

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from h753_project import read_hex, FLASH, STACK

RCC, PWR, TIMER = 0x58024400, 0x58024800, 0x40000000
GPIOA, GPIOB, GPIOC, GPIOD = 0x58020000, 0x58020400, 0x58020800, 0x58020C00
CAN, RAM = 0x4000A000, 0x4000AC00
Stats = namedtuple('Stats', 'state tx_enqueued tx_confirmed tx_failed tx_skipped '
                   'rx_total rx_ok rx_header_error rx_payload_error rx_overrun tec rec lec dlec '
                   'bus_offs pins release_us stb_level')
PINS = {'good': 0x5401, 'held': 0x5402, 'dead': 0x5403, 'slow': 0x5404, 'inverted': 0x5401}
DLC = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)
# Reference H723ZG data timing (prescaler, SJW, Seg1, Seg2).
TIMING = {2: (2, 4, 15, 4), 5: (1, 4, 11, 4), 8: (1, 2, 7, 2)}
# The first 100 Hz deadline straddles a 32-bit TIM2 counter wrap.
START = 0xFFFFF000


class Board:
    def __init__(self, path, channel, mbps, tx, identifier, bus='good'):
        self.bus, self.pulses, self.late = bus, 0, 0
        self.port, self.rx = (GPIOD, 1) if channel == 1 else (GPIOB, 1 << 12)
        self.stb_port = GPIOB if channel == 1 else GPIOA
        with path.with_suffix('.elf').open('rb') as stream:
            table = ELFFile(stream).get_section_by_name('.symtab')
            self.sym = {s.name: s['st_value'] for s in table.iter_symbols()}
        self.path = path
        self.can = CAN + (channel-1)*0x400
        self.stb = {}
        self.frames = []
        self.cpu = cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
        for base, size in [(FLASH, 0x200000), (0x20000000, 0x20000), (0x40000000, 0x200000),
                           (0x51008000, 0x1000), (0x52000000, 0x200000), (0x58000000, 0x200000),
                           (0xE0000000, 0x200000), (0x5C000000, 0x100000)]:
            cpu.mem_map(base, size)
        cpu.mem_write(FLASH, bytes(read_hex(path)))
        cpu.mem_write(0x20000000, b'\xa5'*0x20000)
        assert self.read(FLASH) == STACK
        cpu.reg_write(UC_ARM_REG_SP, STACK)
        self.write(RCC, 5)
        self.write(TIMER + 0x24, START)
        cpu.hook_add(UC_HOOK_MEM_READ, self.clock_ready, begin=RCC, end=PWR + 32)
        for gpio in (GPIOA, GPIOB):
            cpu.hook_add(UC_HOOK_MEM_WRITE, self.set_stb, begin=gpio+0x18, end=gpio+0x1b)
        cpu.hook_add(UC_HOOK_MEM_WRITE, self.drive, begin=self.port+0x18, end=self.port+0x1b)
        cpu.hook_add(UC_HOOK_MEM_READ, self.sample, begin=self.port+0x10, end=self.port+0x13)
        self.write(self.port+0x10, 0 if bus == 'held' else self.rx)
        for base in (CAN, CAN+0x400):
            cpu.hook_add(UC_HOOK_MEM_WRITE, self.capture, begin=base+0xd0, end=base+0xd3)
        cpu.hook_add(UC_HOOK_MEM_WRITE, self.pop, begin=self.can+0xa8, end=self.can+0xab)
        self.run(self.read(FLASH+4), self.sym['periodic_poll'])
        self.assert_config(channel, mbps, tx, identifier)
        self.write(self.can+0xc4, 8)  # TXFQS, FIFO empty

    def read(self, addr):
        return struct.unpack('<I', self.cpu.mem_read(addr, 4))[0]

    def write(self, addr, value):
        self.cpu.mem_write(addr, struct.pack('<I', value & 0xffffffff))

    def clock_ready(self, cpu, access, addr, size, value, ctx):
        x = self.read(addr)
        if addr == RCC:
            self.write(addr, (x & ~0x0a020004) | ((x & 1) << 2) | ((x & 0x05010000) << 1))
        elif addr == RCC+16:
            self.write(addr, (x & ~56) | ((x & 7) << 3))
        elif addr in (PWR+4, PWR+24):
            self.write(addr, x | 0x2000)

    def set_stb(self, cpu, access, addr, size, value, ctx):
        gpio = addr-0x18
        bit = 1 << (3 if gpio == GPIOA else 9)
        if value & (bit | (bit << 16)):
            self.stb[gpio] = bool(value & bit)

    def drive(self, cpu, access, addr, size, value, ctx):
        tx = self.rx << 1  # The TX pin follows RX on both ports.
        if value & (tx << 16):
            assert self.read(self.port) >> (2 * (tx.bit_length()-1)) & 3 == 1  # output
            self.pulses += 1
            awake = self.stb[self.stb_port] == (self.bus == 'inverted')
            if awake and self.bus in ('good', 'slow', 'inverted'):
                self.write(self.port+0x10, 0)
        elif value & tx and self.bus != 'held':
            self.late = 5 if self.bus == 'slow' and not self.read(self.port+0x10) else 0
            if not self.late:
                self.write(self.port+0x10, self.rx)

    def sample(self, cpu, access, addr, size, value, ctx):
        if self.late:  # each look costs a microsecond
            self.write(TIMER+0x24, self.read(TIMER+0x24) + 1)
            self.late -= 1
            if not self.late:
                self.write(self.port+0x10, self.rx)

    def capture(self, cpu, access, addr, size, mask, ctx):
        assert addr == self.can+0xd0 and 0 < mask <= 0x80 and not mask & (mask-1)
        assert self.read(self.can+0xcc) == 0  # no backlog
        index = mask.bit_length()-1
        base = RAM + (self.read(self.can+0xc0) & 0xfffc)
        raw = bytes(cpu.mem_read(base+72*index, 72))
        self.frames.append((self.read(TIMER+0x24), raw))
        self.write(self.can+0xcc, mask)  # TXBRP
        self.write(self.can+0xd8, 0)
        self.write(self.can+0xdc, 0)
        self.write(self.can+0xc4, (((index+1) % 8) << 16) | 7)

    def complete(self, success):
        mask = self.read(self.can+0xcc)
        assert mask
        self.write(self.can+0xcc, 0)
        self.write(self.can+(0xd8 if success else 0xdc), mask)  # TXBTO or TXBCF
        self.write(self.can+0xc4, self.read(self.can+0xc4) + 1)

    def pop(self, cpu, access, addr, size, index, ctx):
        assert self.read(self.can+0xa4) == ((index << 8) | 1)
        self.write(self.can+0xa4, 0)

    def receive(self, raw, time):
        base = RAM + (self.read(self.can+0xa0) & 0xfffc)
        index = self.stats().rx_total % 32
        self.cpu.mem_write(base+72*index, raw)
        self.write(self.can+0xa4, (index << 8) | 1)
        self.poll(time)
        assert self.read(self.can+0xa4) == 0

    def run(self, start, stop):
        self.cpu.emu_start(start | 1, stop & ~1, count=3000000)
        pc = self.cpu.reg_read(UC_ARM_REG_PC)
        assert pc == stop & ~1, f'{self.path}: PC {pc:#x}, expected {stop:#x}'

    def poll(self, time):
        self.write(TIMER+0x24, START+time)
        end = FLASH+0x1ffffe
        self.cpu.reg_write(UC_ARM_REG_LR, end | 1)
        self.run(self.sym['periodic_poll'], end)

    def stats(self):
        buf = self.cpu.mem_read(self.sym['periodic_stats'], 4*len(Stats._fields))
        return Stats(*struct.unpack('<'+'I'*len(Stats._fields), buf))

    def assert_config(self, channel, mbps, tx, identifier):
        read = self.read
        assert self.stats().state == 1 and not self.frames
        assert read(self.sym['SystemCoreClock']) == 200000000
        # HSE crystal / 4 * 80 = 400 MHz, PLL1P / 2, PLL1Q / 5, wide VCO.
        assert read(RCC) & 0x07070000 == 0x03030000  # no bypass, PLL2 off
        assert read(RCC+0x28) & 0x3f3 == 0x42
        assert read(RCC+0x30) & 0x7f7fffff == 0x0104024f
        assert read(RCC+0x2c) & 0x3000e == 0x30008 and read(RCC+0x50) >> 28 & 3 == 1
        assert read(TIMER+0x28) == 199 and read(TIMER) & 1
        assert read(TIMER+0x2c) == 0xffffffff
        inverted = self.bus == 'inverted'
        awake, asleep = self.stb_port, GPIOA if channel == 1 else GPIOB
        assert self.stb == {awake: inverted, asleep: True}
        st = self.stats()
        assert (st.pins, st.stb_level) == (PINS[self.bus], int(inverted)), (self.bus, st)
        assert st.release_us >= 4 if self.bus == 'slow' else st.release_us == 0
        assert self.pulses == {'held': 0, 'dead': 16, 'inverted': 16}.get(self.bus, 8)
        assert read(GPIOD+0x20) & 0xff == 0x99 and read(GPIOB+0x24) >> 16 & 0xff == 0x99
        assert not read(0x40004c00) and not (read(GPIOC) & (15 << 20))  # UART4/SPI3
        can = self.can
        assert read(can+0x18) & 0x361 == 0x340  # active, normal, FD, BRS, DAR
        assert read(can+0x1c) == 0x06070e03
        prescaler, sjw, seg1, seg2 = TIMING[mbps]
        dbtp = ((prescaler-1) << 16) | ((seg1-1) << 8) | ((seg2-1) << 4) | (sjw-1)
        assert read(can+12) == dbtp | (int(tx) << 23)
        if tx:
            assert read(can+0x48) == (prescaler*seg1) << 8
        bank = (channel-1)*0x1400
        assert read(can+0x80) == 0x2b  # reject unmatched standard, extended and remote
        assert read(can+0x84) == 0x10000 + bank
        assert read(can+0xa0) == 0x200004 + bank
        assert read(can+0xc0) == 0x08000904 + bank
        if not tx:
            assert read(RAM+bank) == 0x880007ff | (identifier << 16)


def exercise(folder, channel, mbps, hz, length, identifier, pattern):
    prefix = folder / f'FDCAN{channel}' / f'{mbps}Mbps'
    tx = Board(prefix/'TX.hex', channel, mbps, True, identifier)
    rx = Board(prefix/'RX.hex', channel, mbps, False, identifier)
    expected = struct.pack('<II', identifier << 18, (0x30 | DLC.index(length)) << 16)
    expected += bytes([pattern])*length

    def deadline(index):
        return (index*1000000 + hz-1)//hz

    # Assert both sides of each deadline. Exercise all FIFO indexes, including
    # a timer rollover. TX confirmation is delivered after enqueue, not before.
    for i in range(1, hz+1):
        now = deadline(i)
        tx.poll(now-1)
        assert len(tx.frames) == i-1
        tx.poll(now)
        assert len(tx.frames) == i and tx.stats().tx_confirmed == i-1
        time, raw = tx.frames[-1]
        assert time == (START+now) & 0xffffffff
        assert raw[:len(expected)] == expected
        rx.receive(raw, now)
        tx.complete(True)
        tx.poll(now+1)
        assert tx.stats().tx_confirmed == rx.stats().rx_ok == i
    assert tx.stats().tx_enqueued == hz and tx.stats().tx_failed == tx.stats().tx_skipped == 0
    assert rx.stats().rx_total == hz and not rx.frames

    # Skip three deadlines without a catch-up burst. Cancel this frame, and
    # hold the next request unconfirmed beyond the allowed pending window.
    now = deadline(hz+4)
    tx.poll(now)
    tx.poll(now)
    assert len(tx.frames) == hz+1 and tx.stats().tx_skipped == 3
    tx.complete(False)
    tx.poll(now+1)
    assert tx.stats().tx_failed == 1 and tx.stats().tx_confirmed == hz
    now = deadline(hz+5)
    tx.poll(now)
    assert len(tx.frames) == hz+2
    tx.poll(now+99999)
    assert tx.stats().state == 1 and len(tx.frames) == hz+2
    tx.poll(now+100001)
    tx.poll(now+2000000)
    # The stuck request is dropped. The transceiver stays awake for a new try.
    awake = {GPIOA: channel == 1, GPIOB: channel == 2}
    assert tx.stats().state == 1 and len(tx.frames) == hz+2 and tx.stb == awake
    assert tx.read(tx.can+0xd4) and tx.stats().tx_failed == 2
    tx.write(tx.can+0xcc, 0)
    tx.write(tx.can+0xc4, 8)
    tx.poll(now+2000000 + 1000000//hz + 1)
    assert len(tx.frames) == hz+3
    tx.complete(True)
    tx.poll(now+2000000 + 1000000//hz + 2)
    assert tx.stats().tx_confirmed == hz+1

    # Bus-Off as the hardware reports it, twice. INIT is cleared after a pause
    # and sending starts again once the controller has recovered.
    now += 3000000
    for turn in (1, 2):
        sent = len(tx.frames)
        tx.write(tx.can+0x44, 128)
        tx.write(tx.can+0x18, tx.read(tx.can+0x18) | 1)
        tx.poll(now)
        assert tx.stats().state == 4 and tx.stats().bus_offs == turn and tx.stb == awake
        tx.poll(now+99999)
        assert tx.read(tx.can+0x18) & 1
        tx.poll(now+100001)
        assert not tx.read(tx.can+0x18) & 1 and tx.stats().state == 4
        tx.poll(now+200002)
        assert tx.stats().state == 4  # still counting idle sequences
        tx.write(tx.can+0x44, 0)
        tx.poll(now+300003)
        assert tx.stats().state == 1 and len(tx.frames) == sent
        tx.poll(now+300003 + 1000000//hz + 1)
        assert len(tx.frames) == sent+1
        tx.complete(True)
        now += 1000000

    # Deliberately inject bad frames directly in RX RAM, bypassing ID filters.
    for i, byte in enumerate([2, 3, 6, 6, 6]):
        damaged = bytearray(raw)
        damaged[byte] ^= (4, 64, 1, 16, 32)[i]  # identifier, XTD, DLC, BRS, FD
        rx.receive(bytes(damaged), 1000100+i)
    assert rx.stats().rx_header_error == 5
    damaged = bytearray(raw)
    damaged[7+length] ^= 1
    rx.receive(bytes(damaged), 1000200)
    assert rx.stats().rx_payload_error == 1 and rx.stats().rx_ok == hz
    rx.write(rx.can+0x40, (9 << 8) | 7)
    rx.write(rx.can+0x44, (4 << 8) | 3)
    rx.write(rx.can+0x50, 8)  # RX FIFO 0 message lost
    rx.poll(1000300)
    st = rx.stats()
    assert (st.tec, st.rec, st.lec, st.dlec, st.rx_overrun) == (7, 9, 3, 4, 1), st
    rx.write(rx.can+0x50, 0)
    rx.write(rx.can+0x44, 128)
    rx.poll(1000400)
    assert rx.stats().state == 4 and rx.stb == awake and not rx.frames
    rx.write(rx.can+0x44, 0)
    rx.poll(1100500)
    assert rx.stats().state == 1
    ok = rx.stats().rx_ok
    rx.receive(raw, 1100600)
    assert rx.stats().rx_ok == ok+1
    for bus in ('dead', 'held', 'slow', 'inverted'):
        Board(prefix/'TX.hex', channel, mbps, True, identifier, bus)
        Board(prefix/'RX.hex', channel, mbps, False, identifier, bus)
    print(f'PASS FDCAN{channel} {mbps} Mbit/s, {hz} Hz, {length} B, ID {identifier:#05x}, '
          f'{pattern:#04x}: {hz} TX/RX, rollover, late/cancelled/stuck TX, malformed RX, Bus-Off recovery, five transceivers')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    folder = parser.parse_args().folder
    pairs = {}
    with (folder/'manifest.csv').open(encoding='ascii', newline='') as stream:
        for item in csv.DictReader(stream):
            profile = tuple(int(item[k], 0) for k in ('channel', 'mbps', 'hz', 'bytes', 'id', 'pattern'))
            channel, mbps = profile[:2]
            assert channel in (1, 2) and mbps in (2, 5, 8) and (channel, mbps) != (2, 8)
            role = item['role']
            assert role in ('TX', 'RX') and role not in pairs.setdefault(profile, set())
            assert item['file'] == f'FDCAN{channel}/{mbps}Mbps/{role}.hex'
            assert hashlib.sha256((folder/item['file']).read_bytes()).hexdigest() == item['sha256']
            pairs[profile].add(role)
    assert pairs and all(v == {'TX', 'RX'} for v in pairs.values()), 'Build matching TX and RX with --elf'
    for profile in pairs:
        exercise(folder, *profile)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run this validation without -O')
    main()
