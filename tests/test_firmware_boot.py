"""Optional Cortex-M7 boot check. Supply a full build directory created with --elf.

The CPU reads only Intel HEX bytes at reset. ELF symbols locate checks.
Registers represent idealized clocks and peripherals, not a real CAN bus.
"""
import argparse
import csv
import hashlib
from pathlib import Path
import struct
from types import SimpleNamespace
import sys

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_MCLASS, UC_MODE_THUMB, UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M7

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from build_firmware import folder, read_hex, FLASH, STACK

RCC, PWR, UART = 0x58024400, 0x58024800, 0x40004C00
DTCM = 0x20000000


def boot(path, address, route):
    with path.with_suffix('.elf').open('rb') as stream:
        elf = ELFFile(stream)
        sym = {s.name: s['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols()}
    cpu = Uc(UC_ARCH_ARM, UC_MODE_MCLASS | UC_MODE_THUMB)
    cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M7)
    for base, size in [(FLASH, 0x200000), (DTCM, STACK-DTCM), (0x1FF1E000, 0x2000),
                       (0x38000000, 0x10000), (0x40000000, 0x200000), (0x51008000, 0x1000), (0x52000000, 0x200000),
                       (0x58000000, 0x200000), (0xE0000000, 0x200000), (0x5C000000, 0x100000)]:
        cpu.mem_map(base, size)

    def write(addr, value):
        cpu.mem_write(addr, struct.pack('<I', value))

    def read(addr):
        return struct.unpack('<I', cpu.mem_read(addr, 4))[0]

    def clock_ready(_, access, addr, size, value, ctx):
        x = read(addr)
        if addr == RCC:
            write(addr, (x & ~0x0A020004) | ((x & 1) << 2) | ((x & 0x05010000) << 1))
        elif addr == RCC + 16:
            write(addr, (x & ~56) | ((x & 7) << 3))
        elif addr in (PWR + 4, PWR + 24):
            write(addr, x | 0x2000)

    def until(start, stop):
        cpu.emu_start(start | 1, stop & ~1, count=300000)
        pc = cpu.reg_read(UC_ARM_REG_PC)
        if pc != stop & ~1:
            raise AssertionError(f'{path}: stopped at {pc:#x}, expected {stop:#x}')

    image = read_hex(path)
    cpu.mem_write(FLASH, bytes(image))
    cpu.mem_write(DTCM, b'\xa5' * (STACK - DTCM))  # detect missing .data copy / BSS clear
    cpu.reg_write(UC_ARM_REG_SP, read(FLASH))
    write(RCC, 5)
    write(UART + 0x1c, 3 << 21)  # TEACK, REACK
    write(0x1FF1E800, 0x12340000 + address)
    cpu.hook_add(UC_HOOK_MEM_READ, clock_ready, begin=RCC, end=PWR + 32)
    until(read(FLASH + 4), sym['main'])
    assert read(0xE000ED08) == FLASH and read(0xE000ED88) & 0xF00000 == 0xF00000
    assert not any(cpu.mem_read(sym['_sbss'], sym['_ebss'] - sym['_sbss']))
    assert cpu.mem_read(sym['bench_board_config'], 3) == bytes([address, route, int(address == 1)])
    until(sym['main'], sym['bench_board_poll'])
    def call(target):
        return_at = FLASH + 0x1ffffe
        cpu.reg_write(UC_ARM_REG_LR, return_at | 1)
        until(target, return_at)

    call(sym['bench_board_poll'])
    assert read(sym['SystemCoreClock']) == 200000000
    assert cpu.mem_read(sym['bench_board_state'], 1)[0] == 1
    assert bool(read(UART) & 1) == (address == 1)
    # The debugger mailbox tells the panel which board it is attached to.
    assert [read(0x38000000 + 4*i) for i in range(5)] == [
        0x4C444643, 1, address | route << 8 | int(address == 1) << 16, 1, 0]
    for r in [route] if route else [1, 2]:
        can = 0x4000A000 + (r-1) * 0x400
        assert read(can + 0x1C) == 0x1E007E1F
        assert read(can + 0x0C) == 0x801E77
        assert read(can + 0xA0) == 0x300000 + (r-1) * 0x1400
    loc = sym['_sidata'] - FLASH + sym['bench_board_config'] - sym['_sdata']
    image[loc:loc+3] = bytes(3)
    return SimpleNamespace(cpu=cpu, can=can, read=read, write=write, call=call,
                           poll=sym['bench_board_poll'], init=sym['bench_board_init'], code=image)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    root = parser.parse_args().folder
    with (root / 'manifest.csv').open(encoding='ascii', newline='') as stream:
        entries = list(csv.DictReader(stream))
    expected = {(r, i) for r in (0, 1, 2) for i in range(1, 41)}
    common = None
    for item in entries:
        route, address = int(item['route']), int(item['id'])
        expected.remove((route, address))
        assert int(item['gateway']) == int(address == 1)
        assert item['file'] == f'{folder(route)}/N{address:02d}.hex'
        path = root / item['file']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == item['sha256']
        board = boot(path, address, route)
        if common is None:
            common = board.code
        assert board.code == common, f'{path}: unexpected variation outside the 3 address/profile bytes'
    assert not expected
    print('PASS all 120 Intel HEX reset vectors to first poll, FPU, RAM, profiles and gateway selection')


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run this validation without -O')
    main()
