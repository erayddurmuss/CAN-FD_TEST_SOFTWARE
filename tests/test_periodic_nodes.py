"""Run the images of tools/build_nodes.py --elf on two shared buses.

Every board boots its own HEX on a Cortex-M7 model with its own start time and
crystal error. The bus passes one frame at a time and the lowest identifier
wins. Registers are idealized: no wire timing or physical ACK. A frame with bit
rate switching reaches only boards with the same data timing, and one of them
with another timing destroys it for all. The memory each board shows is then
read by the scripts through a stand-in for STM32_Programmer_CLI.
"""
import argparse
import os
from pathlib import Path
from shutil import copytree
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M7

from test_periodic_firmware import Board, CAN, FLASH, GPIOA, GPIOB, GPIOD, PWR, RAM, RCC, STACK, TIMER
from h753_project import ROOT, read_hex
from build_nodes import FOLDERS, SCRIPTS as ALL_SCRIPTS

BOX, SCRIPTS = 0x38000000, ROOT / 'periodic/40-kart'
FRAME_US = {2: 340, 5: 195, 8: 150}  # 64 bytes
WORDS = 215
TIMING = {2: 0x00810E33, 5: 0x00800A33, 8: 0x00800611}  # DBTP at start
TDCO = {2: 30, 5: 11, 8: 7}
LOOP = 14  # transceiver delay in 12.5 ns
FIELDS = ('state sent acked failed skipped received bad overrun tec rec lec dlec '
          'bus_offs pins release_us stb_level').split()


class Node(Board):
    """dead names channels whose transceiver never answers."""

    def __init__(self, folder, number, start, ppm=0, dead=(), busy=False):
        with (folder / f'N{number:02}.elf').open('rb') as stream:
            self.sym = {s.name: s['st_value'] for s in ELFFile(stream).get_section_by_name('.symtab').iter_symbols()}
        self.path, self.number, self.start, self.ppm, self.dead, self.busy = \
            folder / f'N{number:02}.hex', number, start, ppm, dead, busy
        self.stb, self.requests, self.booting, self.reads = {}, {1: {}, 2: {}}, True, 0
        self.tec, self.cel = {1: 0, 2: 0}, {1: 0, 2: 0}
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
                index = value.bit_length() - 1
                assert addr == can + 0xD0 and value == 1 << index and index not in self.requests[route]
                config = self.read(can + 0xC0)
                assert config >> 24 == 0x42 and index < 2  # a queue of two
                ram = RAM + (config & 0xFFFC) + 72 * index
                self.requests[route][index] = bytes(cpu.mem_read(ram, 72))
                self.write(can + 0xD8, self.read(can + 0xD8) & ~value)
                self.queue(route)

            def release(cpu, access, addr, size, value, ctx, can=can):
                level = self.read(can + 0xA4)
                assert value == level >> 8 & 63
                self.write(can + 0xA4, ((value + 1) % 64) << 8 | (level & 127) - 1)

            def control(cpu, access, addr, size, value, ctx, route=route, can=can):
                if not value & 1:
                    self.write(can + 0x44, 0)  # recovery sequence complete
                    self.tec[route] = 0
                if value & 2:  # CCE clears requests and FIFO
                    self.requests[route].clear()
                    self.write(can + 0xD8, 0)
                    self.write(can + 0xA4, 0)
                    self.queue(route)

            def errors(cpu, access, addr, size, value, ctx, route=route, can=can):
                assert size == 4
                self.write(can + 0x40, min(self.tec[route], 255) | self.cel[route] << 16)
                self.cel[route] = 0

            cpu.hook_add(UC_HOOK_MEM_WRITE, drive, begin=port + 0x18, end=port + 0x1B)
            cpu.hook_add(UC_HOOK_MEM_READ, sample, begin=port + 0x10, end=port + 0x13)
            cpu.hook_add(UC_HOOK_MEM_READ, errors, begin=can + 0x40, end=can + 0x43)
            for offset, fn in ((0xD0, request), (0xA8, release), (0x18, control)):
                cpu.hook_add(UC_HOOK_MEM_WRITE, fn, begin=can + offset, end=can + offset + 3)
        cpu.emu_start(self.read(FLASH + 4) | 1, self.sym['periodic_poll'] & ~1, count=60000000)
        self.booting = False
        self.zero = self.read(TIMER + 0x24)

    def queue(self, route):
        """TXBRP and TXFQS. The free level always reads 0 in queue mode."""
        can, waiting = CAN + (route - 1) * 0x400, self.requests[route]
        self.write(can + 0xCC, sum(1 << i for i in waiting))
        self.write(can + 0xC4, 1 << 21 if len(waiting) == 2 else (0 in waiting) << 16)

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
        return struct.unpack(f'<{WORDS}I', self.cpu.mem_read(BOX, 4 * WORDS))

    def memory(self):
        """The areas that veri.sh reads, by address."""
        return {a: struct.unpack(f'<{n // 4}I', self.cpu.mem_read(a, n)) for a, n in
                ((BOX, 4 * WORDS), (0x4000AC00, 4624), (0x4000C000, 4624))}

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
    """step is the time between two looks of a board, noise(node, route) spoils its frames."""

    def __init__(self, nodes, mbps=2, step=None, noise=lambda node, route: False):
        self.nodes, self.now, self.noise = nodes, 0, noise
        self.frame = FRAME_US[mbps]
        self.step = step or self.frame // 2
        self.plugged = {1: set(nodes), 2: set(nodes)}
        self.wire = {1: None, 2: None}
        self.busy = {1: 0, 2: 0}
        self.log = {1: [], 2: []}

    def finish(self, route):
        node, index, raw = self.wire[route]
        self.wire[route] = None
        can = CAN + (route - 1) * 0x400
        if node.requests[route].get(index) != raw:
            return  # stopped in the middle of the frame
        peers = [n for n in self.plugged[route] if n is not node and route not in n.dead
                 and not n.read(can + 0x18) & 1 and n.start <= self.now]
        if not peers or node not in self.plugged[route]:
            node.tec[route] = max(node.tec[route], 128)  # nobody answers: error passive, stays pending
            node.write(can + 0x44, 0x1B)
            return
        fast = raw[6] & 0x10
        if fast and (self.noise(node, route) or any(n.read(can + 0x0C) != node.read(can + 0x0C) for n in peers)):
            for n in (node, *peers):
                n.cel[route] = min(n.cel[route] + 1, 255)
            node.tec[route] += 8
            node.write(can + 0x44, 0x707)
            if node.tec[route] > 255:
                self.off(node, can)
            return
        self.log[route].append(raw)
        for peer in peers:
            peer.deliver(route, raw)
        del node.requests[route][index]
        node.queue(route)
        node.write(can + 0xD8, node.read(can + 0xD8) | 1 << index)
        node.tec[route] = 0
        delay = (node.read(can + 0x48) >> 8) + LOOP if fast else 0
        node.write(can + 0x44, delay << 16 | 0x707)

    @staticmethod
    def off(node, can):
        node.write(can + 0x44, 0x80)
        node.write(can + 0x18, node.read(can + 0x18) | 1)

    def run(self, us):
        end = self.now + us
        while self.now < end:
            self.now += self.step
            for route in (1, 2):
                can = CAN + (route - 1) * 0x400
                if self.wire[route] and self.now >= self.busy[route]:
                    self.finish(route)
                if not self.wire[route]:
                    ready = [n for n in self.nodes if n.requests[route] and not n.read(can + 0x18) & 1
                             and n.start <= self.now]
                    for node in [n for n in ready if route in n.dead]:
                        self.off(node, can)  # cannot hear itself
                        ready.remove(node)
                    waiting = [(raw[:4][::-1], n.number, n, i) for n in ready for i, raw in n.requests[route].items()]
                    if waiting:
                        *_, node, index = min(waiting, key=lambda w: w[:2])
                        self.wire[route] = node, index, node.requests[route][index]
                        self.busy[route] = self.now + self.frame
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
  if [ "$3" = 16 ]; then  # the short look after a failed read
    [ -e failed ] && rm failed && echo "Error: No STM32 target found!" && exit 1
    head -1 ${n}_$2; exit 0
  fi
  [ -e unreadable_$n ] && echo "Error: No STM32 target found!" && echo $((n+1)) >n && touch failed && exit 1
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
        for file in (name, 'ortak.sh'):
            (tmp / file).write_text((SCRIPTS / file).read_text().replace('find / ', f'find {tmp} ').replace('sleep 1', 'sleep 0'))
        turns = str(len(dumps) - 1)
        argument = [turns] if name == 'izle.sh' else [only] if only else []
        done = subprocess.run(['bash', script, *argument], capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, TUR=turns, STYLE=style))
        assert done.returncode == 0 and not done.stderr, done.stderr
        return done.stdout


def settings(node, mbps):
    read = node.read
    assert node.words()[:4] == (0x3134504E, node.number, node.words()[2], 50)
    assert read(RCC + 0x28) & 0x3F3 == 0x42 and read(TIMER + 0x28) == 199
    for can, bank in ((CAN, 0), (CAN + 0x400, 0x1400)):
        assert read(can + 0x18) & 0x361 == 0x300, hex(read(can + 0x18))  # active, FD, BRS, automatic repeats
        assert read(can + 0x1C) == 0x06070E03                # 500 kbit/s
        assert read(can + 0x0C) == TIMING[mbps], hex(read(can + 0x0C))
        assert read(can + 0x48) == TDCO[mbps] << 8
        dbtp = read(can + 0x0C)
        quanta = 3 + (dbtp >> 8 & 31) + (dbtp >> 4 & 15)
        assert 80 // ((dbtp >> 16 & 31) + 1) / quanta == mbps
        assert read(RAM + bank) == 0x08810128                # accept 0x081..0x128 into FIFO 0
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


HEAD = {
    2: '''HIZ: veri 2 Mbit/s, nominal 500 kbit/s
VERİ FAZI   : örnekleme noktası %80,0  (Prescaler 2, Seg1 15, Seg2 4, SJW 4, 1 bit = 500 ns)
NOMİNAL FAZ : örnekleme noktası %80,0  (Prescaler 8, Seg1 15, Seg2 4, SJW 4)
TDC         : offset 30 = 375 ns = bitin %75'i
''',
    5: '''HIZ: veri 5 Mbit/s, nominal 500 kbit/s
VERİ FAZI   : örnekleme noktası %75,0  (Prescaler 1, Seg1 11, Seg2 4, SJW 4, 1 bit = 200 ns)
NOMİNAL FAZ : örnekleme noktası %80,0  (Prescaler 8, Seg1 15, Seg2 4, SJW 4)
TDC         : offset 11 = 137 ns = bitin %69'i
''',
    8: '''HIZ: veri 8 Mbit/s, nominal 500 kbit/s
VERİ FAZI   : örnekleme noktası %80,0  (Prescaler 1, Seg1 7, Seg2 2, SJW 2, 1 bit = 125 ns)
NOMİNAL FAZ : örnekleme noktası %80,0  (Prescaler 8, Seg1 15, Seg2 4, SJW 4)
TDC         : offset 7 = 87 ns = bitin %70'i
'''}


def network(folder, count, mbps):
    nodes = [Node(folder / f'{mbps}mbps', n, start=(n * 7919) % 20000, ppm=(n * 37) % 101 - 50) for n in range(1, count + 1)]
    for node in nodes:
        settings(node, mbps)
        for route in (1, 2):
            p = node.port(route)
            assert (p['state'], p['pins'], p['stb_level']) == (1, 0x5401, 0), p
    bus = Buses(nodes, mbps)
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
        assert HEAD[mbps] in text, text
        assert text.count('Çipin ölçülen gecikmesi: 175 ns') == 2 and text.count('hat hatası 0 (+0)') == 2, text
        for route in (1, 2):
            p, part = node.port(route), text[text.index(f'FDCAN{route} -'):]
            assert f"Toplam bastığı: {p['acked']}\n" in part and f"TOPLAM GELEN FRAME: {p['received']}   TOPLAM KAYIP: 0 (%0,00)\n" in part, part
            for peer in range(1, count + 1):
                if peer != node.number:
                    # 20 frames in 400 ms, or one more or less at the edges.
                    then, now = before[node.number - 1], node.words()
                    k = 4 + 96 * (route - 1) + 15 + peer
                    rate = int((now[k] - then[k]) * 1000 / (now[2] - then[2]) + .5)
                    assert f"N{peer:02} 0x{0x100 + peer:03X} {rate:3}/sn toplam {p['heard'][peer - 1]} " in part, (peer, part)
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
            rate = int(heading.split('saniyede ')[1].split()[0])
            assert heading == (f'ID 0x{identifier:03X} (N{identifier - 0x100:02})  64 bayt  saniyede {rate} paket  '
                               f'toplam {total}  kayıp 0') and 45 <= rate <= 55, heading
            # The newest frame of this board, byte for byte as it was on the bus.
            last = [raw for raw in bus.log[route] if raw[:4] == struct.pack('<I', identifier << 18)][-1]
            assert bytes(data) == last[8:] and data[4:] == b'\x55' * 60, identifier
    print('PASS veri.sh prints the newest 64 bytes of every identifier as they were sent')
    print(f'PASS {mbps} Mbit/s, {count} boards, both channels: 50 frames a second from each to all others, none lost')
    return text


def faults(folder):
    """N02 has a dead FDCAN1 transceiver. Then the FDCAN2 cable of N03 is pulled and returned."""
    folder /= '2mbps'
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
    assert 'KART OKUNDU AMA' in text and f'Ayrıntı: {WORDS}/0/0 Error: Data read failed' in text, text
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
    text = show(None, old, old, [0] * WORDS, [0x3034504E, 1] + [0] * (WORDS - 2), old, lonely)
    for part in ('KART OKUNAMADI', 'N01 bulundu', 'KART ÇALIŞMIYOR', '40-kart yazılımı yok', 'eski 40-kart yazılımı var', 'N03 bulundu'):
        assert part in text, (part, text)
    words[4] = words[100] = 2
    assert 'kristal hatası' in show(words, words)
    print('PASS izle.sh names an unreadable, stopped, foreign or changed board')


def a_frame(identifier, counter):
    return struct.pack('<III', identifier << 18, 0x3F << 16, counter) + b'\x55' * 60


def loader(images):
    """The folder of each rate is complete, and its yukle.sh loads its own images."""
    for mbps, name in FOLDERS.items():
        folder = ROOT / 'periodic' / name
        for script in ALL_SCRIPTS:
            assert (folder / script).read_bytes() == (SCRIPTS / script).read_bytes(), folder / script
        for n in range(1, 41):
            assert (folder / f'N{n:02}.hex').read_bytes() == (images / f'{mbps}mbps/N{n:02}.hex').read_bytes(), (name, n)
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            copytree(folder, tmp / name)
            cli = tmp / 'STM32_Programmer_CLI'
            cli.write_text(f'#!/bin/bash\necho "$PWD $*" >>{tmp}/log\n[ "$5" = -v ] && [ -f "$4" ] || exit 9\n'
                           f'if [ "$4" = N08.hex ] && [ ! -e {tmp}/once ]; then touch {tmp}/once; '
                           'echo "Error: No STM32 target found!"; exit 1; fi\necho "Download verified successfully"\n')
            cli.chmod(0o755)
            script = tmp / name / 'yukle.sh'
            script.write_text(script.read_text().replace('find / ', f'find {tmp} '))
            done = subprocess.run(['bash', script], input='\n\n08\n\n\n41\nx\n40\n', cwd='/',
                                  capture_output=True, text=True, timeout=30)
            used = [line.split() for line in (tmp / 'log').read_text().splitlines()]
            assert [u[4] for u in used] == [f'N{n:02}.hex' for n in (1, 2, 8, 8, 9, 40)], used
            assert {u[0] for u in used} == {str(tmp / name)} and f'PAKET: {name}.' in done.stdout
            assert done.returncode == 0 and not done.stderr.strip(), done.stderr
            assert done.stdout.count('TAMAM') == 5 and 'OLMADI: N08' in done.stdout and '40 kart bitti' in done.stdout
    print('PASS one complete folder per rate. yukle.sh: order, chosen number, retry after a failure')


LIVE = r"""#!/bin/bash
# Hands every call to live() below, which lets the boards run meanwhile.
cd "$(dirname "$0")"
echo "$*" >ask
cat answer
"""


def live(bus, node, *arguments, sure=1):
    """Run ayar.sh against the running boards, with the ST-LINK on this one."""
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        os.mkfifo(tmp / 'ask')
        os.mkfifo(tmp / 'answer')
        cli = tmp / 'STM32_Programmer_CLI'
        cli.write_text(LIVE)
        cli.chmod(0o755)
        for file in ('ayar.sh', 'ortak.sh'):
            (tmp / file).write_text((SCRIPTS / file).read_text().replace('find / ', f'find {tmp} ')
                                    .replace('sleep ', '"$P" sleep '))
        run = subprocess.Popen(['bash', tmp / 'ayar.sh', *arguments], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, env=dict(os.environ, SURE=str(sure)))
        ask = os.open(tmp / 'ask', os.O_RDONLY | os.O_NONBLOCK)
        calls = b''
        while True:
            try:
                calls += os.read(ask, 4096)
            except BlockingIOError:
                pass
            if b'\n' not in calls:
                if run.poll() is not None:
                    break
                time.sleep(.002)
                continue
            line, calls = calls.split(b'\n', 1)
            words = line.decode().split()
            text = ''
            if words[0] == 'sleep':
                bus.run(int(words[1]) * 1000000)
            else:
                bus.run(100000)
                assert words[:3] == ['-c', 'port=SWD', 'mode=HOTPLUG'], words
                if words[3] == '-w32':
                    address, value = (int(w, 16) for w in words[4:])
                    assert address == BOX + 0x310 and len(words) == 6
                    node.write(address, value)
                else:
                    assert words[3:] in (['-r32', '0x38000000', str(4 * WORDS)], ['-r32', '0x38000000', '16']), words
                    w = node.words()[:int(words[5]) // 4]
                    text = ''.join(f'0x{BOX + 4 * j:08X} : ' + ' '.join('%08X' % v for v in w[j:j + 4]) + '\n'
                                   for j in range(0, len(w), 4))
            (tmp / 'answer').write_text(text)
        os.close(ask)
        return run.returncode, run.stdout.read()


def timing(node, route=2):
    can = CAN + (route - 1) * 0x400
    dbtp = node.read(can + 0x0C)
    return (dbtp >> 8 & 31) + 1, (dbtp >> 4 & 15) + 1, node.read(can + 0x48) >> 8


def tuning(folder):
    """ayar.sh changes all boards while they run, whatever is on the bus."""
    folder /= '8mbps'
    # Above 80 % nothing gets through, at 60 % every third frame of N03 fails.
    count = {1: 0, 2: 0}

    def noise(node, route):
        before = timing(node, route)[0]
        count[route] += node.number == 3
        return before > 7 or before == 5 and node.number == 3 and count[route] % 3 == 0

    a, b, c = nodes = [Node(folder, n, start=n * 1000) for n in (1, 2, 3)]
    d = Node(folder, 4, start=0)
    bus = Buses(nodes, 8, step=500, noise=lambda *_: False)
    bus.run(300000)
    code, text = live(bus, b)
    assert code == 0 and HEAD[8] in text and 'denenebilecek örnekleme noktaları: 60 70 80 90' in text, text
    code, text = live(bus, b, '70')
    assert code == 0 and 'TAMAM. N02' in text and 'örnekleme noktası %70,0' in text, text
    assert "offset 6 = 75 ns = bitin %60'i" in text, text
    assert all(timing(n, r) == (6, 3, 6) for n in nodes for r in (1, 2))
    old = [n.port(r)['heard'] for n in nodes for r in (1, 2)]
    bus.run(1000000)
    for i, (n, r) in enumerate((n, r) for n in nodes for r in (1, 2)):
        p = n.port(r)
        assert [x - y for x, y in zip(p['heard'], old[i])][:3] == [0 if k == n.number else 50 for k in (1, 2, 3)], p
        assert not any(p['lost']) and not p['bus_offs'] and not p['failed'], p
    print('PASS ayar.sh 70: both channels of all boards follow, 50 frames a second, none lost')

    # A board that joins later. The board that gave the order is gone by then.
    b.start = 1 << 60
    for r in (1, 2):
        bus.plugged[r].discard(b)
        bus.plugged[r].add(d)
    d.start = bus.now
    bus.nodes = [a, c, d]
    assert timing(d) == (7, 2, 7)
    bus.run(1500000)
    assert timing(d) == (6, 3, 6) and timing(d, 1) == (6, 3, 6) and d.words()[197] == a.words()[197]
    before = d.port(2)['heard']
    bus.run(1000000)
    assert [x - y for x, y in zip(d.port(2)['heard'], before)][:4] == [50, 0, 50, 0] and not any(d.port(2)['lost'])
    print('PASS a board switched on later takes over the setting, also without the board that set it')

    code, text = live(bus, a, '75', '100')
    assert code == 0 and "offset 10 = 125 ns = bitin %100'i" in text and timing(d) == (7, 2, 10), text
    for wrong in (('40',), ('96',), ('x',), ('70', '19'), ('70', '151'), ('70', 'x')):
        code, text = live(bus, a, *wrong)
        assert code == 1 and 'arasında olmalı' in text, text
    was = a.words()[197]
    for junk in (0xA5002800, 0xA5000A0A, 0x12344600, 0xFFFFFFFF):
        a.write(BOX + 0x310, junk)
        bus.run(2000)
        assert a.words()[196:198] == (0, was)
    print('PASS wrong values change nothing')

    # Two parts of a network that were set apart end up with one setting.
    for r in (1, 2):
        bus.plugged[r] = {a, c}
    a.write(BOX + 0x310, 0xA5003C00)
    bus.run(300000)
    d.write(BOX + 0x310, 0xA5005000)
    bus.run(300000)
    assert timing(c)[0] == 5 and timing(d)[0] == 7
    for r in (1, 2):
        bus.plugged[r].add(d)
    bus.run(2000000)
    assert timing(a) == timing(c) == timing(d) and len({n.words()[197] for n in (a, c, d)}) == 1
    print('PASS boards with different settings agree again on one')

    bus.noise = noise
    code, text = live(bus, a, 'dene', sure=2)
    rows = {row.split()[1]: [int(x) for x in row.split()[2:]] for row in text.splitlines() if row.startswith('FDCAN2')}
    assert code == 0 and set(rows) == {'%60,0', '%70,0', '%80,0', '%90,0'}, text
    assert rows['%60,0'][3] > 10 and rows['%90,0'][1] == 0 and rows['%90,0'][3] > 10, text
    assert rows['%70,0'][1] >= 200 and rows['%70,0'][2:] == [0, 0], text
    assert '%90,0 ile veri gelmedi' in text and 'Eşit sonuç verenler: %70 %80' in text, text
    assert 'EN İYİ SONUÇ: %70. Kullanmak için: bash ayar.sh 70' in text, text
    assert all(timing(n) == (7, 2, 7) for n in (a, c, d)), text
    if os.environ.get('SHOW'):
        print(text)
    bus.noise = lambda node, route: False
    code, text = live(bus, a, 'dene')
    assert code == 0 and 'Eşit sonuç verenler: %60 %70 %80 %90' in text and 'EN İYİ SONUÇ: %70.' in text, text
    bus.noise = lambda node, route: True
    code, text = live(bus, a, 'dene')
    assert code == 0 and text.count('ile veri gelmedi') == 4 and 'Hiçbir ayarda veri gelmedi.' in text, text
    old = a.words()
    bus.run(500000)
    text = show(old, a.words())
    assert text.count('Bütün kartlara aynı hızın paketi yüklendi mi?') == 2, text
    print('PASS ayar.sh dene: finds the best setting, even after one that stops all traffic')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--part', choices=('network', 'faults', 'loader', 'tuning'))
    parser.add_argument('--boards', type=int, default=40)
    parser.add_argument('--mbps', type=int, choices=(2, 5, 8), help='network at this rate only')
    args = parser.parse_args()
    if args.part in (None, 'loader'):
        loader(args.folder)
    if args.part in (None, 'faults'):
        faults(args.folder)
    if args.part in (None, 'tuning'):
        tuning(args.folder)
    if args.part in (None, 'network'):
        for mbps in [args.mbps] if args.mbps else (2, 5, 8):
            text = network(args.folder, args.boards, mbps)
            if os.environ.get('SHOW'):
                print(text)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run this validation without -O')
    sys.exit(main())
