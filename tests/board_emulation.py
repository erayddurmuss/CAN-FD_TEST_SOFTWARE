"""Optional Cortex-M7 register smoke tests, run on an unstripped ARM GCC check ELF.

Peripheral registers live in RAM with scripted ready flags and FIFO responses.
This exercises compiled HAL + board code. It does not model CAN wiring or timing.
"""
from argparse import ArgumentParser
from pathlib import Path
import struct
import unittest

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_MCLASS, UC_MODE_THUMB, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M7)

RCC, PWR, TIM2_CNT = 0x58024400, 0x58024800, 0x40000024
FDCAN1, CAN_RAM = 0x4000A000, 0x4000AC00
STACK_TOP = 0x20020000


class BoardTests(unittest.TestCase):
    max_stack = 0

    def setUp(self):
        cpu = self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
        for base, size in [(0x08000000, 0x40000), (0x20000000, 0x20000), (0x1FF1E000, 0x2000),
                           (0x40000000, 0x200000), (0x52000000, 0x100000),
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
        self.call("main", self.sym["bench_board_poll"])
        self.step(0)
        self.assertEqual(self.state(), 0)  # No local inventory
        self.assertEqual(self.read(self.sym["SystemCoreClock"]), 64000000)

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

    def configure(self, route=1):
        self.cpu.mem_write(self.sym["bench_board_config"], bytes([2, route, 0]))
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
        self.cpu.reg_write(UC_ARM_REG_R0, self.sym["hfdcan1"])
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
