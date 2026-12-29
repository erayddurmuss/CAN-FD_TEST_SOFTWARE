"""Run the 40 images of tools/build_nodes.py --elf on two shared buses.

Every board boots its own HEX on a Cortex-M7 model with its own start time and
crystal error. The bus passes one frame at a time and the lowest identifier
wins. Registers are idealized: no wire timing, bit errors or physical ACK. The
memory each board shows is then read by izle.sh and veri.sh through a stand-in
for STM32_Programmer_CLI.
"""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M7

from test_periodic_firmware import Board, CAN, FLASH, GPIOA, GPIOB, GPIOD, PWR, RAM, RCC, STACK, TIMER
from h753_project import ROOT, read_hex

BOX, SCRIPTS = 0x38000000, ROOT / 'periodic/40-kart'
FRAME_US, STEP_US = 340, 170
FIELDS = ('state sent acked failed skipped received bad overrun tec rec lec dlec '
          'bus_offs pins release_us stb_level').split()


class Node(Board):
    """dead names channels whose transceiver never answers."""

    def __init__(self, folder, number, start, ppm=0, dead=(), busy=False):
        with (folder / f'N{number:02}.elf').open('rb') as stream:
            self.sym = {s.name: s['st_value'] for s in ELFFile(stream).get_section_by_name('.symtab').iter_symbols()}
        self.path, self.number, self.start, self.ppm, self.dead, self.busy = \
            folder / f'N{number:02}.hex', number, start, ppm, dead, busy
        self.stb, self.requests, self.booting, self.reads = {}, {}, True, 0
        self.level = {1: 1, 2: 1}
        self.cpu = cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
        for base, size in [(FLASH, 0x200000), (0x20000000, 0x20000), (0x40000000, 0x200000),
                           (0x51008000, 0x1000), (0x52000000, 0x200000), (0x58000000, 0x200000),
                           (0xE0000000, 0x200000), (0x5C000000, 0x100000), (BOX, 0x10000)]:
            cpu.mem_map(base, size)
        cpu.mem_write(FLASH, bytes(read_hex(self.path)))
        cpu.mem_write(0x20000000, b'\xa5' * 0x20000)
        cpu.mem_write(BOX, b'\x5a' * 0x10000)
        cpu.reg_write(UC_ARM_REG_SP, STACK)
        self.write(RCC, 5)
        self.write(TIMER + 0x24, 0xFFFFF000)  # wraps soon
        cpu.hook_add(UC_HOOK_MEM_READ, self.clock_ready, begin=RCC, end=PWR + 32)
        cpu.hook_add(UC_HOOK_MEM_READ, self.tick, begin=TIMER + 0x24, end=TIMER + 0x27)
        for gpio in (GPIOA, GPIOB):
            cpu.hook_add(UC_HOOK_MEM_WRITE, self.set_stb, begin=gpio + 0x18, end=gpio + 0x1B)
        for route, port, pin in ((1, GPIOD, 0), (2, GPIOB, 12)):
            can = CAN + (route - 1) * 0x400

            def drive(cpu, access, addr, size, value, ctx, route=route, tx=1 << (pin + 1)):
                if value & (tx << 16):
                    awake = self.stb[GPIOB if route == 1 else GPIOA] is False
                    self.level[route] = 0 if awake and route not in self.dead else 1
                elif value & tx:
                    self.level[route] = 1

            def sample(cpu, access, addr, size, value, ctx, route=route, port=port, pin=pin):
                # A frame of 340 us in every 500, with a dominant bit in every four.
                now = self.read(TIMER + 0x24)
                talk = self.busy and now % 500 < 318 and now // 2 % 4 == 0 and route not in self.dead
                self.write(port + 0x10, (self.level[route] and not talk) << pin)

            def request(cpu, access, addr, size, value, ctx, route=route, can=can):
                assert addr == can + 0xD0 and value == 1 and not self.read(can + 0xCC)
                ram = RAM + (self.read(can + 0xC0) & 0xFFFC)
                self.requests[route] = bytes(cpu.mem_read(ram, 72))
                self.write(can + 0xCC, 1)
                self.write(can + 0xD8, 0)
                self.write(can + 0xC4, 1 << 21)  # full

            def release(cpu, access, addr, size, value, ctx, can=can):
                level = self.read(can + 0xA4)
                assert value == level >> 8 & 63
                self.write(can + 0xA4, ((value + 1) % 64) << 8 | (level & 127) - 1)

            def control(cpu, access, addr, size, value, ctx, can=can):
                if not value & 1:
                    self.write(can + 0x44, 0)  # recovery sequence complete

            cpu.hook_add(UC_HOOK_MEM_WRITE, drive, begin=port + 0x18, end=port + 0x1B)
            cpu.hook_add(UC_HOOK_MEM_READ, sample, begin=port + 0x10, end=port + 0x13)
            for offset, fn in ((0xD0, request), (0xA8, release), (0x18, control)):
                cpu.hook_add(UC_HOOK_MEM_WRITE, fn, begin=can + offset, end=can + offset + 3)
        cpu.emu_start(self.read(FLASH + 4) | 1, self.sym['periodic_poll'] & ~1, count=60000000)
        self.booting = False
        for can in (CAN, CAN + 0x400):
            self.write(can + 0xC4, 1)
        self.zero = self.read(TIMER + 0x24)

    def tick(self, cpu, access, addr, size, value, ctx):
        if self.booting:  # about four looks each microsecond
            self.reads += 1
            if self.reads % 4 == 0:
                self.write(TIMER + 0x24, self.read(TIMER + 0x24) + 1)

    def poll(self, now):
        self.write(TIMER + 0x24, self.zero + (now - self.start) * (1000000 + self.ppm) // 1000000)
        end = FLASH + 0x1FFFFE
        self.cpu.reg_write(UC_ARM_REG_LR, end | 1)
        self.cpu.emu_start(self.sym['periodic_poll'] | 1, end, count=300000)

    def words(self):
        return struct.unpack('<196I', self.cpu.mem_read(BOX, 784))

    def memory(self):
        """The areas that veri.sh reads, by address."""
        return {a: struct.unpack(f'<{n // 4}I', self.cpu.mem_read(a, n)) for a, n in
                ((BOX, 784), (0x4000AC00, 4624), (0x4000C000, 4624))}

    def port(self, route):
        w = self.words()[4 + 96 * (route - 1):][:96]
        return dict(zip(FIELDS, w), heard=w[16:56], lost=w[56:96])

    def deliver(self, route, raw):
        can = CAN + (route - 1) * 0x400
        level = self.read(can + 0xA4)
        fill, get = level & 127, level >> 8 & 63
        assert fill < 64, f'N{self.number:02} FIFO overflow'
        ram = RAM + (self.read(can + 0xA0) & 0xFFFC)
        self.cpu.mem_write(ram + 72 * ((get + fill) % 64), raw)
        self.write(can + 0xA4, get << 8 | fill + 1)


class Buses:
    def __init__(self, nodes):
        self.nodes, self.now = nodes, 0
        self.plugged = {1: set(nodes), 2: set(nodes)}
        self.wire = {1: None, 2: None}
        self.busy = {1: 0, 2: 0}
        self.log = {1: [], 2: []}

    def finish(self, route):
        node, raw = self.wire[route]
        self.wire[route] = None
        can = CAN + (route - 1) * 0x400
        peers = [n for n in self.plugged[route] if n is not node and route not in n.dead
                 and not n.read(can + 0x18) & 1]
        if not peers or node not in self.plugged[route]:
            node.write(can + 0x40, 128)  # nobody answers: error passive, stays pending
            node.write(can + 0x44, 0x1B)
            return
        self.log[route].append(raw)
        for peer in peers:
            peer.deliver(route, raw)
        del node.requests[route]
        node.write(can + 0xCC, 0)
        node.write(can + 0xD8, 1)
        node.write(can + 0xC4, 1)
        node.write(can + 0x40, 0)
        node.write(can + 0x44, 7)

    def run(self, us):
        end = self.now + us
        while self.now < end:
            self.now += STEP_US
            for route in (1, 2):
                can = CAN + (route - 1) * 0x400
                if self.wire[route] and self.now >= self.busy[route]:
                    self.finish(route)
                if not self.wire[route]:
                    ready = [n for n in self.nodes if route in n.requests and not n.read(can + 0x18) & 1
                             and n.start <= self.now]
                    for node in [n for n in ready if route in n.dead]:
                        node.write(can + 0x44, 0x80)  # cannot hear itself: Bus-Off
                        node.write(can + 0x18, node.read(can + 0x18) | 1)
                        ready.remove(node)
                    if ready:
                        first = min(ready, key=lambda n: n.requests[route][:4][::-1])
                        self.wire[route] = first, first.requests[route]
                        self.busy[route] = self.now + FRAME_US
            for node in self.nodes:
                if node.start <= self.now:
                    node.poll(self.now)


CLI = r"""#!/bin/bash
# Stands in for STM32_Programmer_CLI. STYLE: colour, single or noram.
[ "$1 $2 $3" = "-c port=SWD mode=HOTPLUG" ] || exit 9
shift 3; cd "$(dirname "$0")"
[ "$STYLE" = single ] && [ $# -gt 3 ] && echo "Error: Wrong command" && exit 1
n=$(cat n 2>/dev/null || echo 0)
while [ $# -gt 0 ]; do
  [ "$1" = -r32 ] || exit 9
  [ -e unreadable_$n ] && echo "Error: No STM32 target found!" && echo $((n+1)) >n && exit 1
  [ "$STYLE" = noram ] && [ $2 != 0x38000000 ] && echo "Error: Data read failed" && exit 1
  [ "$(cat ${n}_$2.size)" = "$3" ] || exit 9
  echo "  Address:      : $2"; echo "  Size          : $3 Bytes"; echo
  if [ "$STYLE" = colour ]; then sed 's/^/\x1b[0m\x1b[32m /; s/$/\x1b[0m/' ${n}_$2; else cat ${n}_$2; fi
  last=$2; shift 3
done
# The next dump follows once all areas of this one were read.
{ [ ! -e ${n}_0x4000C000 ] || [ $last = 0x4000C000 ]; } && echo $((n+1)) >n
exit 0
"""


def show(*dumps, name='izle.sh', only=None, style=''):
    """What a script prints for these consecutive reads."""
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for i, words in enumerate(dumps):
            if not words:
                (tmp / f'unreadable_{i}').touch()
                continue
            for start, area in (words if isinstance(words, dict) else {BOX: words}).items():
                (tmp / f'{i}_0x{start:08X}').write_text(''.join(
                    '0x%08X : ' % (start + 4 * j) + ' '.join('%08X' % w for w in area[j:j + 4]) + '\r\n'
                    for j in range(0, len(area), 4)))
                (tmp / f'{i}_0x{start:08X}.size').write_text(str(4 * len(area)))
        cli = tmp / 'STM32_Programmer_CLI'
        cli.write_text(CLI)
        cli.chmod(0o755)
        script = tmp / name
        script.write_text((SCRIPTS / name).read_text().replace('find / ', f'find {tmp} ').replace('sleep 1', 'sleep 0'))
        turns = str(len(dumps) - 1)
        argument = [turns] if name == 'izle.sh' else [only] if only else []
        done = subprocess.run(['bash', script, *argument], capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, TUR=turns, STYLE=style))
        assert done.returncode == 0 and not done.stderr, done.stderr
        return done.stdout


def settings(node):
    read = node.read
    assert node.words()[:4] == (0x3034504E, node.number, node.words()[2], 50)
    assert read(RCC + 0x28) & 0x3F3 == 0x42 and read(TIMER + 0x28) == 199
    for can, bank in ((CAN, 0), (CAN + 0x400, 0x1400)):
        assert read(can + 0x18) & 0x361 == 0x300, hex(read(can + 0x18))  # active, FD, BRS, automatic repeats
        assert read(can + 0x1C) == 0x06070E03                # 500 kbit/s
        assert read(can + 0x0C) == 0x00810E33                # 2 Mbit/s, delay compensation
        assert read(can + 0x48) == 30 << 8
        assert read(RAM + bank) == 0x09010128                # accept 0x101..0x128 into FIFO 0
        assert read(can + 0xA0) & 0x7FFFFF == 64 << 16 | bank + 4  # where veri.sh looks


def matrices(text):
    """{channel: {identifier: (heading, bytes)}} as printed by veri.sh."""
    found, channel, heading = {}, None, None
    for line in text.splitlines():
        if '- FDCAN' in line:
            channel = found.setdefault(int(line.split('FDCAN')[1][0]), {})
        elif line.startswith('ID 0x'):
            heading = int(line[3:8], 16)
            channel[heading] = line, bytearray()
        elif line[5:7] == ' :' and line[2:5].strip().isdigit():
            assert int(line[2:5]) == len(channel[heading][1])
            channel[heading][1].extend(bytes.fromhex(line[7:]))
    return found


def network(folder, count):
    nodes = [Node(folder, n, start=(n * 7919) % 20000, ppm=(n * 37) % 101 - 50) for n in range(1, count + 1)]
    for node in nodes:
        settings(node)
        for route in (1, 2):
            p = node.port(route)
            assert (p['state'], p['pins'], p['stb_level']) == (1, 0x5401, 0), p
    bus = Buses(nodes)
    bus.run(140000)
    before = [n.words() for n in nodes]
    bus.run(400000)
    for node in nodes:
        for route in (1, 2):
            p = node.port(route)
            assert p['sent'] - p['acked'] <= 1 and not p['failed'] and not p['bad'] and not p['overrun'], p
            assert not p['skipped'] and p['received'] == sum(p['heard']) and not any(p['lost']), p
            for peer in range(1, count + 1):
                rise = p['heard'][peer - 1] - before[node.number - 1][4 + 96 * (route - 1) + 15 + peer]
                assert (rise == 0 if peer == node.number else 19 <= rise <= 21), (node.number, peer, rise)
    for node in (nodes[0], nodes[count // 2], nodes[-1]):
        text = show(before[node.number - 1], node.words())
        assert f'N{node.number:02} KARTINA BAĞLISINIZ (gönderdiği ID: 0x{0x100 + node.number:03X})' in text
        assert text.count(f'VERİ GELEN KARTLAR ({count - 1})') == 2 and 'DİKKAT' not in text, text
        assert text.count('kayıp 0 ') == 2 * (count - 1) and 'Bozuk' not in text
        for route in (1, 2):
            p, part = node.port(route), text[text.index(f'FDCAN{route} -'):]
            assert f"Toplam bastığı: {p['acked']}\n" in part and f"TOPLAM GELEN FRAME: {p['received']}\n" in part, part
            for peer in range(1, count + 1):
                if peer != node.number:
                    assert f"N{peer:02} 0x{0x100 + peer:03X}  50/sn toplam {p['heard'][peer - 1]} " in part, (peer, part)
        assert text.count('CAN çipi çalışıyor.') == 2 and text.count('alan kart var') == 2
    node = nodes[count // 2]
    old = node.memory()
    bus.run(200000)
    seen = matrices(show(old, node.memory(), name='veri.sh'))
    for route in (1, 2):
        assert set(seen[route]) == {0x100 + n for n in range(1, count + 1) if n != node.number}
        heard = node.port(route)['heard']
        for identifier, (heading, data) in seen[route].items():
            total = heard[identifier - 0x101]
            assert f'(N{identifier - 0x100:02})  64 bayt  saniyede 50 paket  toplam {total}' in heading, heading
            # The newest frame of this board, byte for byte as it was on the bus.
            last = [raw for raw in bus.log[route] if raw[:4] == struct.pack('<I', identifier << 18)][-1]
            assert bytes(data) == last[8:] and data[4:] == b'\x55' * 60, identifier
    print('PASS veri.sh prints the newest 64 bytes of every identifier as they were sent')
    print(f'PASS {count} boards, both channels: 50 frames a second from each to all others, none lost')
    return text


def faults(folder):
    """N02 has a dead FDCAN1 transceiver. Then the FDCAN2 cable of N03 is pulled and returned."""
    a, b, c = nodes = [Node(folder, n, start=n * 1000, dead=(1,) if n == 2 else ()) for n in (1, 2, 3)]
    bus = Buses(nodes)
    bus.run(300000)
    old = b.words()
    bus.run(300000)
    one, two = b.port(1), b.port(2)
    assert one['pins'] == 0x5403 and one['bus_offs'] > 2 and one['acked'] == 0, one
    assert two['bus_offs'] == 0 and two['heard'][0] > 25 and two['heard'][2] > 25 and not any(two['lost'])
    text = show(old, b.words())
    one_text = text[text.index('FDCAN1'):]
    assert f"Bus-off {one['bus_offs']} (+{one['bus_offs'] - old[4 + 12]})" in one_text and one['bus_offs'] > old[4 + 12], text
    assert 'Bus-off 0 (+0), atlanan 0 (+0)' in text and "50'DEN AZ" not in text, text
    assert 'VERİ GELEN KARTLAR (2): N01 N03' in text and 'Hiç gelmeyen: N04-N40' in text
    assert 'CEVAP VERMİYOR' in one_text and 'Bus-off oluyor' in one_text and 'VERİ GELEN KART YOK' in one_text, text
    assert not any(a.port(1)['lost']) and a.port(1)['heard'][2] > 25
    old = b.memory()
    bus.run(200000)
    text = show(old, b.memory(), name='veri.sh', only='03')
    assert {r: list(ids) for r, ids in matrices(text).items()} == {2: [0x103], 1: []} and 'Veri gelmiyor' in text, text
    now = b.memory()
    for style in ('colour', 'single'):
        assert show(old, now, name='veri.sh', style=style) == show(old, now, name='veri.sh'), style
    text = show(old, now, name='veri.sh', style='noram')
    assert 'KART OKUNDU AMA' in text and 'Ayrıntı: 196/0/0 Error: Data read failed' in text, text
    text = show(None, None, name='veri.sh')
    assert 'KART OKUNAMADI' in text and 'Ayrıntı: 0/0/0 Error: No STM32 target found!' in text, text
    print('PASS veri.sh copes with colour codes and with one area per call, and names a failed read')
    print('PASS dead FDCAN1 transceiver on one board: FDCAN2 of that board and FDCAN1 of the others keep working')

    bus.plugged[2].discard(c)
    bus.run(400000)
    old, lonely, stale = a.words(), c.words(), c.memory()
    bus.run(400000)
    text = show(stale, c.memory(), name='veri.sh')
    assert text.count('ŞU AN GELMİYOR, son paketi') == 2 and text.count('saniyede 50 paket') == 1, text
    text = show(old, a.words())
    assert 'ÖNCE GELDİ, ŞİMDİ GELMİYOR: N03' in text and 'KARTLAR (1): N02' in text, text
    text = show(lonely, c.words())
    assert 'basmaya çalışıyor, alan kart YOK' in text and 'ÖNCE GELDİ, ŞİMDİ GELMİYOR: N01-N02' in text, text
    bus.plugged[2].add(c)
    bus.run(100000)
    old, bad = a.words(), c.port(2)
    bus.run(300000)
    assert 'VERİ GELEN KARTLAR (2): N02-N03' in show(old, a.words())
    assert c.port(2)['skipped'] == bad['skipped'] and c.port(2)['lost'][0] > 30  # what N03 missed
    print('PASS cable pulled and returned: seen, named and working again without a reset')

    # The same number twice, damaged bytes, a restarted sender.
    a.deliver(2, a_frame(0x101, 5))
    broken = bytearray(a_frame(0x103, 900))
    broken[40] ^= 1
    a.deliver(2, bytes(broken))
    a.poll(bus.now)
    assert a.port(2)['bad'] == 1 and a.port(2)['heard'][0] == 1
    text = show(old, a.words())
    assert 'Aynı numara iki kartta olabilir: N01' in text and 'Bozuk mesaj: 1' in text, text
    lost = a.port(2)['lost'][1]
    a.deliver(2, a_frame(0x102, 0))
    a.deliver(2, a_frame(0x102, 1))
    a.deliver(2, a_frame(0x102, 4))
    a.poll(bus.now)
    assert a.port(2)['lost'][1] == lost + 2
    slow, later = list(old), list(old)
    later[2] += 1000
    later[4 + 96 + 16 + 1] += 30
    later[4 + 96 + 16 + 2] += 50
    text = show(slow, later)
    assert "50'DEN AZ GELEN: N02 (30/sn)" in text and f'Kart {later[2] // 1000} saniyedir açık' in text, text
    print('PASS duplicate number, damaged frame, restarted sender and gaps are told apart')

    late = Node(folder, 40, start=0, busy=True)
    assert [late.port(r)['pins'] for r in (1, 2)] == [0x5401] * 2, [late.port(r) for r in (1, 2)]
    late = Node(folder, 40, start=0, busy=True, dead=(1,))
    assert [late.port(r)['pins'] for r in (1, 2)] == [0x5403, 0x5401]
    print('PASS transceiver test while other boards are talking')

    words = list(old)
    text = show(None, old, old, [0] * 196, old, lonely)
    for part in ('KART OKUNAMADI', 'N01 bulundu', 'KART ÇALIŞMIYOR', '40-kart yazılımı yok', 'N03 bulundu'):
        assert part in text, (part, text)
    words[4] = words[100] = 2
    assert 'kristal hatası' in show(words, words)
    print('PASS izle.sh names an unreadable, stopped, foreign or changed board')


def a_frame(identifier, counter):
    return struct.pack('<III', identifier << 18, 0x3F << 16, counter) + b'\x55' * 60


def loader():
    """yukle.sh against a stand-in that fails once."""
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        cli = tmp / 'STM32_Programmer_CLI'
        cli.write_text(f'#!/bin/bash\necho "$*" >>{tmp}/log\n[ "$5" = -v ] && [ -f "$4" ] || exit 9\n'
                       f'if [ "$4" = N08.hex ] && [ ! -e {tmp}/once ]; then touch {tmp}/once; '
                       'echo "Error: No STM32 target found!"; exit 1; fi\necho "Download verified successfully"\n')
        cli.chmod(0o755)
        for n in range(1, 41):
            (tmp / f'N{n:02}.hex').touch()
        (tmp / 'yukle.sh').write_text((SCRIPTS / 'yukle.sh').read_text().replace('find / ', f'find {tmp} '))
        done = subprocess.run(['bash', tmp / 'yukle.sh'], input='\n\n08\n\n\n41\nx\n40\n', cwd='/',
                              capture_output=True, text=True, timeout=30)
        used = [line.split()[3] for line in (tmp / 'log').read_text().splitlines()]
        assert used == ['N01.hex', 'N02.hex', 'N08.hex', 'N08.hex', 'N09.hex', 'N40.hex'], used
        assert done.returncode == 0 and not done.stderr.replace('(Başka kart için numarasını, çıkmak için q yazın): ', '').strip()
        assert done.stdout.count('TAMAM') == 5 and 'OLMADI: N08' in done.stdout and '40 kart bitti' in done.stdout
    print('PASS yukle.sh: order, chosen number, retry after a failure')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--part', choices=('network', 'faults', 'loader'))
    parser.add_argument('--boards', type=int, default=40)
    args = parser.parse_args()
    if args.part in (None, 'loader'):
        loader()
    if args.part in (None, 'faults'):
        faults(args.folder)
    if args.part in (None, 'network'):
        text = network(args.folder, args.boards)
        if os.environ.get('SHOW'):
            print(text)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run this validation without -O')
    sys.exit(main())
