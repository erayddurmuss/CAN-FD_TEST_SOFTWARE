"""Optional Cortex-M7 register smoke tests, run on an unstripped ARM GCC check ELF.

Peripheral registers live in RAM with scripted ready flags and FIFO responses.
This exercises compiled HAL + board code. It does not model CAN wiring or timing.
"""
from argparse import ArgumentParser
from pathlib import Path
from binascii import crc_hqx
import struct
import unittest

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_MCLASS, UC_MODE_THUMB, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M7)

RCC, PWR, TIM2_CNT = 0x58024400, 0x58024800, 0x40000024
FDCAN1, CAN_RAM = 0x4000A000, 0x4000AC00
UART4, GPIOC = 0x40004C00, 0x58020800
UART_READY = 0x600000  # TEACK & REACK
STACK_TOP = 0x20020000
SWD, TRACE = 0x38000000, 0x38008480


class BoardTests(unittest.TestCase):
    max_stack = 0

    def setUp(self):
        cpu = self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
        for base, size in [(0x08000000, 0x40000), (0x20000000, 0x20000), (0x1FF1E000, 0x2000),
                           (0x38000000, 0x10000), (0x40000000, 0x200000), (0x52000000, 0x100000),
                           (0x58000000, 0x100000), (0xE0000000, 0x200000), (0x5C000000, 0x100000)]:
            cpu.mem_map(base, size)
        with self.elf.open("rb") as f:
            elf = ELFFile(f)
            self.sym = {s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()}
            for segment in elf.iter_segments():
                if segment["p_type"] == "PT_LOAD":
                    cpu.mem_write(segment["p_vaddr"], segment.data())
        cpu.reg_write(UC_ARM_REG_SP, STACK_TOP)
        self.write(RCC, 5)
        self.write(0x1FF1E800, 0x12345678)
        cpu.hook_add(UC_HOOK_MEM_READ, self.clock_ready, begin=RCC, end=PWR + 32)
        cpu.hook_add(UC_HOOK_MEM_WRITE, self.stack, begin=STACK_TOP - 4096, end=STACK_TOP - 1)
        self.standby = []
        for port in [0x58020000, 0x58020400]:
            cpu.hook_add(UC_HOOK_MEM_WRITE, self.stb_write, begin=port + 0x18, end=port + 0x1B)
        self.call("main", self.sym["bench_board_poll"])
        self.step(0)
        self.assertEqual(self.state(), 0)  # No local inventory
        self.assertEqual(self.read(self.sym["SystemCoreClock"]), 64000000)

    def stb_write(self, cpu, access, addr, size, value, ctx):
        self.standby.append((addr, value, bool(self.read(RCC) & (1 << 16))))

    def read(self, addr):
        return struct.unpack("<I", self.cpu.mem_read(addr, 4))[0]

    def write(self, addr, value):
        self.cpu.mem_write(addr, struct.pack("<I", value & 0xFFFFFFFF))

    def stack(self, cpu, access, addr, size, value, ctx):
        BoardTests.max_stack = max(BoardTests.max_stack, STACK_TOP - addr)
        self.assertLessEqual(STACK_TOP - addr, 1024)

    def clock_ready(self, cpu, access, addr, size, value, ctx):
        x = self.read(addr)
        if addr == RCC:
            x &= ~0x0A020004  # mirror HSI, HSE and PLL1/2 enable as ready
            self.write(addr, x | ((x & 1) << 2) | ((x & 0x05010000) << 1))
        elif addr == RCC + 16:
            self.write(addr, (x & ~56) | ((x & 7) << 3))
        elif addr in (PWR + 4, PWR + 24):
            self.write(addr, x | 0x2000)

    def call(self, name, end=0x0800FFFE):
        self.cpu.reg_write(UC_ARM_REG_LR, end | 1)
        self.cpu.emu_start(self.sym[name] | 1, end & ~1, count=300000)
        self.assertEqual(self.cpu.reg_read(UC_ARM_REG_PC), end & ~1)

    def step(self, now):
        self.write(TIM2_CNT, now)
        self.call("bench_board_poll")

    def state(self):
        return self.cpu.mem_read(self.sym["bench_board_state"], 1)[0]

    def configure(self, route=1, gateway=False):
        if gateway:
            self.write(UART4 + 0x1C, UART_READY)
        self.cpu.mem_write(self.sym["bench_board_config"], bytes([1 if gateway else 2, route, gateway]))
        self.step(0)
        self.assertEqual(self.state(), 1)
        self.assertEqual(self.read(self.sym["SystemCoreClock"]), 200000000)
        self.route = route
        self.can = FDCAN1 + (route - 1) * 0x400
        bank = (route - 1) * 0x1400
        self.rx = CAN_RAM + bank
        self.tx = self.rx + 0xD80
        self.assertEqual(self.read(self.can + 0xA0), 0x300000 + bank)
        self.assertEqual(self.read(self.can + 0xC0), 0x08000D80 + bank)
        self.assertEqual(self.read(self.can + 0x1C), 0x1E007E1F)
        self.write(self.can + 0xC4, 8)  # TX FIFO space
        self.cpu.hook_add(UC_HOOK_MEM_WRITE, lambda *_: self.write(self.can + 0xA4, 0),
                          begin=self.can + 0xA8, end=self.can + 0xAB)

    def receive_command(self, payload, now):
        self.write(self.can + 0xA4, 1)
        self.write(self.rx, 0x40000060)
        self.write(self.rx + 4, 0x002B0000)
        self.cpu.mem_write(self.rx + 8, payload)
        self.step(now)

    def command(self, op, now, rate=2, run=42, pattern=1):
        frame = struct.pack("<8BIII", op, rate, 2, 1, 64, pattern, self.route, 1, run, 2, 500)
        self.receive_command(frame, now)

    @staticmethod
    def line(data):
        return data + b"%04X\n" % crc_hqx(data, 0xFFFF)

    def serial_rx(self, data):
        for byte in data:
            self.write(UART4 + 0x24, byte)
            self.write(UART4 + 0x1C, UART_READY | 0x20)
            self.call("UART4_IRQHandler")
        self.write(UART4 + 0x1C, UART_READY)

    def serial_tx(self):
        sent = bytearray()
        self.write(UART4 + 0x1C, UART_READY | 0x80)
        while self.read(UART4) & 0x80:
            self.call("UART4_IRQHandler")
            sent.append(self.read(UART4 + 0x28))
            self.assertLessEqual(len(sent), 8192)
        self.write(UART4 + 0x1C, UART_READY)
        return bytes(sent)

    def test_standby_before_hse_and_unassigned(self):
        lines = {0x58020018: 1 << 3, 0x58020418: 1 << 9}
        self.assertEqual({addr for addr, _, hse in self.standby if not hse}, set(lines))
        for addr, mask, _ in self.standby:
            self.assertEqual(mask, lines[addr])
        self.configure(route=2)
        self.assertEqual(self.standby[-1][:2], (0x58020018, 1 << 19))

    def test_gateway_counter_wrap(self):
        self.configure(gateway=True)
        self.serial_tx()
        for name in ("rx_put", "rx_take", "tx_put", "tx_take"):
            self.write(self.sym[name], 0xFFFFFFFA)
        query = self.line(b"Q91AB0004")
        self.serial_rx(query * 2)
        for now in [1, 2]:
            self.step(now)
            self.assertEqual(self.serial_tx(), self.line(b"G91AB000401010178563412" + b"0" * 16))
        self.assertEqual(self.read(self.sym["bench_uart_error"]), 0)

    def test_peers_leave_shared_pins_unused(self):
        self.configure(route=2)
        self.assertEqual(self.read(GPIOC) & (0xF << 20), 0)
        self.assertEqual(self.read(GPIOC + 0x24) & 0xFF00, 0)
        self.assertEqual(self.read(UART4), 0)
        self.assertEqual(self.read(RCC + 0xE8) & ((1 << 19) | (1 << 15)), 0)

    def test_gateway_uart4_query_and_forward(self):
        self.configure(route=2, gateway=True)
        self.assertEqual(self.read(0x08000000 + 68 * 4), self.sym["UART4_IRQHandler"] | 1)
        self.assertEqual(self.read(GPIOC) & (0xF << 20), 0xA << 20)
        self.assertEqual(self.read(GPIOC + 0x24) & 0xFF00, 0x8800)
        self.assertEqual(self.read(RCC + 0xE8) & ((1 << 19) | (1 << 15)), 1 << 19)
        self.assertEqual(self.read(UART4 + 0x0C), 868)
        self.assertEqual(self.read(UART4) & 0x2D, 0x2D)
        boot = self.serial_tx()
        self.assertTrue(boot.startswith(b"S01"))
        self.assertEqual(boot, self.line(boot[:99]))
        probe = self.line(b"QDEADBEEF")
        self.serial_rx(probe[:7])
        self.step(10)
        self.assertEqual(self.serial_tx(), b"")
        self.serial_rx(probe[7:])
        self.step(20)
        self.assertEqual(self.serial_tx(), self.line(b"GDEADBEEF01020178563412" + b"0" * 16))
        self.assertEqual(self.read(self.tx), 0)
        prepare = struct.pack("<8BIII", 2, 2, 1, 2, 64, 1, 2, 1, 42, 2, 500)
        line = self.line(b"C" + prepare.hex().upper().encode())
        self.serial_rx(b"C0B" + line[3:])
        self.step(30)
        self.assertEqual(self.read(self.tx), 0)
        self.write(self.can + 0xD8, 1)
        self.serial_rx(line)
        self.step(40)
        self.assertEqual(self.read(self.tx), 0x40000060)
        self.assertEqual(self.cpu.mem_read(self.tx + 8, 20), prepare)
        self.step(1000)
        self.assertTrue(self.serial_tx().startswith(b"S0101000202"))

    def identify_uart(self):
        self.serial_tx()
        self.serial_rx(self.line(b"QDEADBEEF"))
        self.step(5)
        self.assertTrue(self.serial_tx().startswith(b"GDEADBEEF"))

    def test_unused_uart_noise_is_ignored(self):
        # PC10/PC11 can float when only the ST-LINK is connected.
        self.configure(gateway=True)
        self.serial_tx()
        for now in range(1, 6):
            self.serial_rx(b"C0101")
            self.write(UART4 + 0x1C, UART_READY | 0x2E)
            self.call("UART4_IRQHandler")
            self.write(UART4 + 0x1C, UART_READY)
            self.step(now)
            self.assertEqual(self.state(), 1)
            self.assertEqual(self.read(self.sym["bench_uart_error"]), 0)
            self.assertEqual(self.read(UART4) & 0x20, 0x20)
        self.identify_uart()

    def test_gateway_uart_rx_fault(self):
        self.configure(gateway=True)
        self.identify_uart()
        self.serial_rx(self.line(b"Q00000001")[:6])
        self.write(UART4 + 0x1C, UART_READY | 0x2E)  # FE, NE, ORE, RXNE
        self.call("UART4_IRQHandler")
        self.assertEqual(self.read(self.sym["bench_uart_error"]), 0x0E)
        self.assertEqual(self.read(UART4) & 0x20, 0)
        self.step(123)
        self.assertEqual(self.state(), 4)
        self.assertTrue(self.serial_tx().startswith(b"S010506"))

    def test_gateway_uart_rx_full(self):
        self.configure(gateway=True)
        self.identify_uart()
        self.serial_rx(b"A" * 1025)
        self.step(1000)
        self.assertEqual(self.read(self.sym["bench_uart_error"]), 0x10)
        self.assertEqual(self.state(), 4)
        self.assertEqual(self.read(self.tx), 0)

    def test_gateway_uart_tx_full(self):
        self.configure(gateway=True)
        self.identify_uart()
        # Hold TX busy. One complete status report every 500 ms.
        for tick in range(1, 90):
            self.step(tick * 500000)
        self.assertEqual(self.read(self.sym["bench_uart_error"]), 0x20)
        self.assertEqual(self.state(), 4)
        output = self.serial_tx()
        self.assertEqual(len(output) % 104, 0)
        self.assertTrue(output[-104:].startswith(b"S010506"))
        for start in range(0, len(output), 104):
            self.assertEqual(output[start:start+104], self.line(output[start:start+99]))

    def test_gateway_uart_init_timeout(self):
        self.cpu.mem_write(self.sym["bench_board_config"], bytes([1, 1, 1]))
        def advance(*_):
            self.write(TIM2_CNT, self.read(TIM2_CNT) + 500)
        self.cpu.hook_add(UC_HOOK_MEM_READ, advance, begin=TIM2_CNT, end=TIM2_CNT+3)
        self.step(0)
        self.assertEqual(self.state(), 4)
        self.assertEqual(self.read(self.sym["bench_uart_error"]), 0x40)
        self.assertEqual(self.read(UART4), 0)

    # Debugger mailbox. Offsets match panel/stlink.js.
    def swd_open(self, session=0x1234):
        for offset in (0x40, 0x44, 0x48):
            self.write(SWD + offset, 0)
        self.step(1)
        self.assertEqual(self.read(SWD + 16), 0)
        self.write(SWD + 0x40, session)
        self.step(2)
        self.assertEqual(self.read(SWD + 16), session)

    def swd_send(self, line):
        line += bytes(-len(line) % 4)
        put = self.read(SWD + 0x48)
        for i, byte in enumerate(line):
            self.cpu.mem_write(SWD + 0x80 + (put + i) % 1024, bytes([byte]))
        self.write(SWD + 0x48, put + len(line))

    def swd_lines(self):
        take, put = self.read(SWD + 0x44), self.read(SWD + 20)
        data = bytes(self.cpu.mem_read(SWD + 0x480 + i % 32768, 1)[0] for i in range(take, put))
        self.write(SWD + 0x44, put)
        return data

    def test_swd_peer_has_no_session(self):
        self.configure()
        self.write(SWD + 0x40, 7)
        self.step(2)
        self.assertEqual(self.read(SWD + 16), 0)
        self.assertEqual(self.read(SWD + 8), 2 | 1 << 8)

    def test_swd_query_forward_and_trace(self):
        self.configure(route=2, gateway=True)
        self.swd_open()
        # UART4 and both shared pins are released.
        self.assertEqual(self.read(UART4), 0)
        self.assertEqual(self.read(GPIOC) & (0xF << 20), 0xF << 20)
        self.swd_send(self.line(b"QDEADBEEF"))
        self.step(3)
        self.assertEqual(self.swd_lines(), self.line(b"GDEADBEEF01020178563412" + b"0" * 16))
        self.assertEqual(self.read(SWD + 28), 0)
        self.write(self.can + 0xD8, 1)
        prepare = struct.pack("<8BIII", 2, 2, 1, 2, 64, 1, 2, 1, 42, 2, 500)
        self.swd_send(self.line(b"C" + prepare.hex().upper().encode()))
        self.step(40)
        self.assertEqual(self.cpu.mem_read(self.tx + 8, 20), prepare)
        self.assertEqual(self.read(SWD + 28), 1)
        self.assertEqual(self.read(TRACE + 4), 0x60)
        self.assertEqual(self.read(TRACE + 8), 20 | 1 << 9 | 1 << 10)
        self.assertEqual(self.cpu.mem_read(TRACE + 12, 64), prepare + bytes(44))
        self.step(1000)
        self.assertTrue(self.swd_lines().startswith(b"S0101000202"))
        # A test frame between two other boards is still visible to N01.
        self.write(self.can + 0xA4, 1)
        self.write(self.rx, 0x50000000 | 42 << 20)
        self.write(self.rx + 4, 0x003F0000)
        self.cpu.mem_write(self.rx + 8, bytes(range(64)))
        self.step(2000)
        self.assertEqual(self.read(SWD + 28), 2)
        self.assertEqual([self.read(TRACE + 76 + 4 * i) for i in range(3)],
                         [2000, 0x10000000 | 42 << 20, 64 | 1 << 8 | 1 << 10])
        self.assertEqual(self.cpu.mem_read(TRACE + 76 + 12, 64), bytes(range(64)))

    def test_swd_stalled_host_closes_without_fault(self):
        self.configure(gateway=True)
        self.swd_open()
        for tick in range(1, 340):
            self.step(tick * 500000)
        self.assertEqual(self.read(SWD + 16), 0)
        self.assertEqual(self.state(), 1)
        self.swd_open(99)
        self.swd_send(self.line(b"QDEADBEEF"))
        self.step(170000003)
        self.assertIn(b"GDEADBEEF", self.swd_lines())

    def test_swd_bad_positions(self):
        self.configure(gateway=True)
        self.swd_open()
        self.write(SWD + 0x48, 5000)
        self.step(3)
        self.assertEqual(self.read(SWD + 16), 0)
        self.assertEqual(self.state(), 1)

    def test_swd_ring_wrap(self):
        self.configure(gateway=True)
        self.swd_open()
        for i in range(900):
            self.swd_send(self.line(b"Q%08X" % i))
            self.step(10 + i)
            self.assertEqual(self.swd_lines()[:9], b"G%08X" % i)
        self.assertGreater(self.read(SWD + 20), 32768)

    def test_swd_reports_board_fault(self):
        self.configure(gateway=True)
        self.swd_open()
        self.write(self.can + 0x44, 128)
        self.step(3)
        self.step(4)
        self.assertEqual(self.read(SWD + 12) & 0xFF, 5)

    # Both connectors at once (route 0).
    def configure_dual(self, gateway):
        """Two controllers with separate outcomes. bus[r]: ok, open or off."""
        if gateway:
            self.write(UART4 + 0x1C, UART_READY)
        self.cpu.mem_write(self.sym["bench_board_config"], bytes([1 if gateway else 2, 0, gateway]))
        self.step(0)
        self.assertEqual(self.state(), 1)
        self.bus, self.sent = {1: "ok", 2: "ok"}, {1: [], 2: []}
        for route in (1, 2):
            can, ram = FDCAN1 + (route - 1) * 0x400, CAN_RAM + (route - 1) * 0x1400
            self.assertEqual(self.read(can + 0x1C), 0x1E007E1F)
            self.assertEqual(self.read(can + 0x18) & 1, 0)
            self.write(can + 0xC4, 8)

            def transmit(cpu, access, addr, size, value, ctx, route=route, can=can, ram=ram):
                if self.bus[route] == "ok":
                    self.write(can + 0xD8, value)
                    self.sent[route].append((self.read(TIM2_CNT), bytes(cpu.mem_read(ram + 0xD80, 72))))
                else:
                    self.write(can + 0xD8, 0)
                    self.write(can + 0xCC, value)

            def cancel(cpu, access, addr, size, value, ctx, can=can):
                self.write(can + 0xCC, self.read(can + 0xCC) & ~value)

            for offset, hook in [(0xD0, transmit), (0xD4, cancel),
                                 (0xA8, lambda *a, can=can: self.write(can + 0xA4, 0))]:
                self.cpu.hook_add(UC_HOOK_MEM_WRITE, hook, begin=can + offset, end=can + offset + 3)

    def dual_command(self, route, op, now, rate=2, run=42, count=100, src=1, interval=500):
        frame = struct.pack("<8BIII", op, rate, src, 3 - src, 64, 1, route, 1, run, count, interval)
        if self.read(SWD + 16):
            self.swd_send(self.line((b"C" if route == 1 else b"D") + frame.hex().upper().encode()))
        else:
            can, ram = FDCAN1 + (route - 1) * 0x400, CAN_RAM + (route - 1) * 0x1400
            self.write(can + 0xA4, 1)
            self.write(ram, 0x40000060)
            self.write(ram + 4, 0x002B0000)
            self.cpu.mem_write(ram + 8, frame)
        self.step(now)
        self.step(now + 1)

    def data(self, route):
        return [(at, f) for at, f in self.sent[route] if f[6] & 0x10]

    def states(self):
        """Last reported (state, error, rate, bus off) of N01 on each bus."""
        last = {}
        for line in self.swd_lines().split(b"\n"):
            if line[:3] in (b"S01", b"T01"):
                b = bytes.fromhex(line[3:17].decode())
                last[1 if line[:1] == b"S" else 2] = (b[0], b[1], b[2], b[6])
        return last

    def test_dual_query_and_startup(self):
        self.configure_dual(True)
        self.swd_open()
        self.assertEqual(self.read(SWD + 8), 1 | 1 << 16)
        self.assertEqual({v for _, v, _ in self.standby[-2:]}, {1 << 19, 1 << 25})
        self.swd_lines()
        self.swd_send(self.line(b"QDEADBEEF"))
        self.step(3)
        self.assertEqual(self.swd_lines(), self.line(b"GDEADBEEF01000178563412" + b"0" * 16))

    def test_dual_runs_two_rates_together(self):
        for gateway in (True, False):
            with self.subTest(gateway=gateway):
                self.setUp()
                self.configure_dual(gateway)
                if gateway:
                    self.swd_open()
                src = 1 if gateway else 2
                for op, t in ((2, 1000), (3, 2000)):
                    self.dual_command(1, op, t, 8, 42, 20, src)
                    self.dual_command(2, op, t + 10, 5, 77, 20, src)
                self.assertEqual(self.read(FDCAN1 + 12), 0x800611)
                self.assertEqual(self.read(FDCAN1 + 0x400 + 12), 0x800B22)
                for now in range(2050, 16000, 50):
                    self.step(now)
                for route, run in ((1, 42), (2, 77)):
                    ids = [struct.unpack("<I", f[:4])[0] for _, f in self.data(route)]
                    self.assertEqual(ids, [0x50000000 | run << 20 | i for i in range(20)])
                    times = [t for t, _ in self.data(route)]
                    self.assertTrue(all(b - a == 500 for a, b in zip(times, times[1:])))

    def test_dual_open_bus_never_delays_the_other(self):
        """Each TIM2 read takes 2 us here, so any wait shows up as poll time."""
        for dead in (2, 1):
            with self.subTest(dead=dead):
                self.setUp()
                self.configure_dual(True)
                self.swd_open()
                live = 3 - dead
                self.dual_command(live, 2, 1000, 5)
                self.dual_command(live, 3, 2000, 5)
                self.bus[dead] = "open"
                hook = self.cpu.hook_add(UC_HOOK_MEM_READ, lambda *_: self.write(
                    TIM2_CNT, self.read(TIM2_CNT) + 2), begin=TIM2_CNT, end=TIM2_CNT + 3)
                longest, now = 0, 3000
                frame = struct.pack("<8BIII", 1, 0, 0, 0, 0, 0, dead, 1, 0, 0, 0)
                line = self.line((b"D" if dead == 2 else b"C") + frame.hex().upper().encode())
                for i in range(900):
                    if i % 40 == 0:
                        self.swd_send(line)
                    self.step(now)
                    longest = max(longest, self.read(TIM2_CNT) - now)
                    now = max(self.read(TIM2_CNT), now + 50)
                self.cpu.hook_del(hook)
                self.assertLess(longest, 200)
                times = [t for t, _ in self.data(live)]
                self.assertGreater(len(times), 80)
                self.assertLess(max(b - a for a, b in zip(times, times[1:])), 800)
                self.assertEqual(self.sent[dead], [])
                self.assertEqual(self.states()[live][:2], (2, 0))

    def test_dual_bus_off_is_local_and_recovers(self):
        for gateway in (True, False):
            for dead in (2, 1):
                with self.subTest(dead=dead, gateway=gateway):
                    self.setUp()
                    self.configure_dual(gateway)
                    if gateway:
                        self.swd_open()
                    live, src = 3 - dead, 1 if gateway else 2
                    can = FDCAN1 + (dead - 1) * 0x400
                    cccr, restarts = can + 0x18, []

                    def control(cpu, access, addr, size, value, ctx):
                        if not value & 1:
                            restarts.append(self.read(TIM2_CNT))

                    self.cpu.hook_add(UC_HOOK_MEM_WRITE, control, begin=cccr, end=cccr + 3)
                    self.dual_command(live, 2, 1000, 5, 42, 10000, src)
                    self.dual_command(live, 3, 2000, 5, 42, 10000, src)
                    self.bus[dead] = "off"
                    self.write(can + 0x44, 0x80)
                    keep = 500000
                    for now in range(3000, 3300000, 500):
                        if now >= keep:
                            keep += 500000
                            self.dual_command(live, 5, now, 5, 42, 10000, src)
                        else:
                            self.step(now)
                    self.assertEqual(self.state(), 1)
                    self.assertGreater(len(self.data(live)), 6500)
                    self.assertGreaterEqual(len(restarts), 3)
                    self.assertGreaterEqual(min(b - a for a, b in zip(restarts, restarts[1:])), 1000000)
                    if gateway:
                        states = self.states()
                        self.assertEqual(states[live], (2, 0, 5, 0))
                        self.assertEqual(states[dead], (0, 0, 2, 1))
                    # The connector works again without a reset of the board.
                    self.bus[dead] = "ok"
                    self.write(can + 0x44, 0)
                    self.dual_command(dead, 2, 3400000, 5, 99, 5, src)
                    self.dual_command(dead, 3, 3400500, 5, 99, 5, src)
                    for now in range(3401000, 3406000, 100):
                        self.step(now)
                    self.assertEqual(len(self.data(dead)), 5)

    def test_dual_bus_off_during_test_fails_that_bus_only(self):
        self.configure_dual(True)
        self.swd_open()
        for route in (1, 2):
            self.dual_command(route, 2, 1000 * route, 5, 41 + route, 10000)
            self.dual_command(route, 3, 1000 * route + 500, 5, 41 + route, 10000)
        self.write(FDCAN1 + 0x400 + 0x44, 0x80)
        for now in range(3000, 600000, 500):
            self.step(now)
        states = self.states()
        self.assertEqual(states[1], (2, 0, 5, 0))
        self.assertEqual(states[2], (5, 5, 5, 1))
        self.assertEqual(self.state(), 1)
        # RESET is refused while off and clears the fault after recovery.
        self.write(FDCAN1 + 0x400 + 0x44, 0)
        self.dual_command(2, 6, 610000, 2, 0)
        for now in range(611000, 1200000, 1000):
            self.step(now)
        self.assertEqual(self.states()[2][:2], (0, 0))

    def test_dual_upload_fits_both_queues(self):
        self.configure_dual(True)
        self.swd_open()
        text = bytes(range(64))
        for route in (1, 2):
            letter = b"C" if route == 1 else b"D"
            for chunk in range(8):
                f = struct.pack("<8BI8s", 7, chunk, 64, 0, 0, 0, 0, 1, 40 + route, text[8*chunk:8*chunk+8])
                self.swd_send(self.line(letter + f.hex().upper().encode()))
            f = struct.pack("<8BIII", 2, 5, 1, 2, 64, 4, route, 1, 40 + route, 3, 500)
            self.swd_send(self.line(letter + f.hex().upper().encode()))
        for now in range(100, 6000, 100):
            self.step(now)
        for route in (1, 2):
            self.dual_command(route, 3, 6000 + route * 10, 5, 40 + route, 3)
        for now in range(6100, 9000, 100):
            self.step(now)
        for route in (1, 2):
            self.assertEqual([f[8:] for _, f in self.data(route)], [text] * 3)

    def test_dual_uart_carries_one_bus(self):
        self.configure_dual(True)
        self.identify_uart()
        for route, letter, other in ((2, b"D", b"S"), (1, b"C", b"T")):
            f = struct.pack("<8BIII", 1, 0, 0, 0, 0, 0, route, 1, 0, 0, 0)
            self.serial_rx(self.line(letter + f.hex().upper().encode()))
            for now in range(1000000 * route, 1000000 * route + 900000, 1000):
                self.step(now)
            lines = self.serial_tx().split(b"\n")
            self.assertTrue(any(l[:1] == bytes([letter[0] + 16]) for l in lines))
            self.assertFalse(any(l[:1] == other for l in lines[2:]))

    def test_switch_and_transfer(self):
        self.configure()
        for i, (rate, dbtp, offset) in enumerate([(2, 0x801E77, 32), (5, 0x800B22, 13), (8, 0x800611, 8)]):
            t = 50000 * i
            self.command(2, t + 1000, rate, i + 1)
            self.step(t + 15000)
            self.assertEqual(self.read(self.can + 12), dbtp)
            self.assertEqual(self.read(self.can + 0x48), offset << 8)
            self.assertEqual(self.cpu.mem_read(self.tx + 8, 4), bytes([1, 0, rate, 1]))
            self.command(3, t + 16000, rate, i + 1)
            self.step(t + 17000)
            self.assertEqual(self.read(self.tx), 0x50000000 | ((i + 1) << 20))
            self.assertEqual(self.read(self.tx + 4), 0x003F0000)
            self.assertEqual(self.cpu.mem_read(self.tx + 8, 64), b"\x55" * 64)
            self.write(self.can + 0xD8, 1)
            self.step(t + 17500)
            self.assertEqual(self.read(self.tx) & 0xFFFFF, 1)
            self.command(4, t + 20000, rate, i + 1)
            self.step(t + 34000)
            self.assertEqual(self.read(self.tx), 0x40000102)
            self.assertEqual(self.read(self.tx + 20), 2)
            self.assertEqual(self.cpu.mem_read(self.tx + 8, 4), bytes([4, 0, rate, 1]))

    def test_address_out_of_range_stays_off(self):
        self.cpu.mem_write(self.sym["bench_board_config"], bytes([41, 1, 0]))
        self.step(1000)
        self.assertEqual(self.state(), 2)
        self.assertEqual(self.read(self.sym["SystemCoreClock"]), 64000000)

    def test_same_rate_preserves_rx(self):
        self.configure()
        # Sentinel in a later RX element. HAL re-init would erase all 48 slots.
        self.write(self.rx + 72, 0x40000060)
        self.command(2, 1000)
        self.assertEqual(self.read(self.rx + 72), 0x40000060)

    def test_custom_payload(self):
        self.configure(2)
        data = bytes(range(64))
        for chunk in range(8):
            frame = struct.pack("<8BI8s", 7, chunk, 64, 0, 0, 0, 0, 1, 42,
                                data[8 * chunk:8 * chunk + 8])
            self.receive_command(frame, 1000 * chunk)
        self.command(2, 8000, rate=5, pattern=4)
        self.step(22000)
        self.assertEqual(self.cpu.mem_read(self.tx + 8, 4), bytes([1, 0, 5, 2]))
        self.command(3, 23000, rate=5, pattern=4)
        self.step(24000)
        self.assertEqual(self.cpu.mem_read(self.tx + 8, 64), data)

    def test_route_two_rejects_eight(self):
        self.configure(2)
        self.command(2, 1000, 8)
        self.step(15000)
        self.assertEqual(self.cpu.mem_read(self.tx + 8, 4), bytes([5, 2, 2, 2]))

    def test_bus_off(self):
        self.configure()
        self.write(self.can + 0x44, 128)
        self.step(1)
        self.assertEqual(self.state(), 5)

    def test_fifo_overrun(self):
        self.configure()
        self.write(self.can + 0x50, 8)
        self.step(1)
        self.assertEqual(self.state(), 4)

    def test_late_init_ack(self):
        self.configure()
        cccr = self.can + 0x18
        reads = 0

        def hold_init(*_):
            nonlocal reads
            reads += 1
            if 1 < reads <= 80:
                self.write(cccr, (self.read(cccr) & ~1) | int(reads == 80))

        hook = self.cpu.hook_add(UC_HOOK_MEM_READ, hold_init, begin=cccr, end=cccr+3)
        self.command(2, 1000, 5)
        self.cpu.hook_del(hook)
        self.step(15000)
        self.assertEqual(self.state(), 1)
        self.assertEqual(self.cpu.mem_read(self.tx + 8, 4), bytes([1, 0, 5, 1]))

    def setup_command_tx(self):
        self.configure()
        # Directly call the native send hook. No serial pins are needed.
        frame = 0x20010000
        self.cpu.mem_write(frame, struct.pack("<IBB", 0x60, 20, 0) + bytes(64))
        self.cpu.reg_write(UC_ARM_REG_R0, self.sym["channels"])
        self.cpu.reg_write(UC_ARM_REG_R1, frame)

    def test_gateway_timeout_across_timer_wrap(self):
        self.setup_command_tx()
        self.write(TIM2_CNT, 0xFFFFF000)

        def advance(*_):
            self.write(TIM2_CNT, self.read(TIM2_CNT) + 500)

        self.cpu.hook_add(UC_HOOK_MEM_READ, advance, begin=TIM2_CNT, end=TIM2_CNT+3)
        self.call("fd_send")
        self.assertEqual(self.cpu.reg_read(UC_ARM_REG_R0), 0xFFFFFFFF)
        self.assertEqual(self.read(self.can + 0xD4), 1)
        self.assertGreaterEqual(self.read(TIM2_CNT), 20000 - 4096)

    def test_gateway_tx_confirmation(self):
        self.setup_command_tx()
        ack = self.can + 0xD8
        reads = 0

        def late_ack(*_):
            nonlocal reads
            reads += 1
            if reads == 3:
                self.write(ack, 1)

        self.cpu.hook_add(UC_HOOK_MEM_READ, late_ack, begin=ack, end=ack+3)
        self.call("fd_send")
        self.assertEqual(self.cpu.reg_read(UC_ARM_REG_R0), 1)

    def test_unconfirmed_final_tx(self):
        self.configure()
        self.command(2, 1000)
        self.command(3, 16000)
        self.step(17000)
        self.write(self.can + 0xD8, 1)
        self.write(self.can + 0xC4, (1 << 16) | 8)
        self.step(17500)
        self.step(18000)
        self.step(118000)
        self.assertEqual(self.state(), 4)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    BoardTests.elf = parser.parse_args().elf
    result = unittest.main(argv=["board_emulation"], exit=False).result
    print(f"Peak observed stack writes: {BoardTests.max_stack} bytes")
    raise SystemExit(0 if result.wasSuccessful() else 1)
