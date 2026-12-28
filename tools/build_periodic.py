"""Build and verify autonomous STM32H753VIT6 CAN FD TX/RX images without flashing."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import os
from pathlib import Path
from shutil import which
import struct
from subprocess import check_output, run
from tempfile import TemporaryDirectory

from h753_project import FLASH, ROOT, STACK, project, read_hex

CHANNELS = {1: (2, 5, 8), 2: (2, 5)}
ROLES = {'TX': 1, 'RX': 2}
LENGTHS = (*range(1, 9), 12, 16, 20, 24, 32, 48, 64)
FIELDS = ('channel', 'mbps', 'role', 'hz', 'bytes', 'id', 'pattern')


def verify(path, symbols, expected):
    """Check the deployed bytes at the linked symbol, not just compiler inputs."""
    data = read_hex(path)
    if (struct.unpack_from('<I', data)[0] != STACK or symbols['g_pfnVectors'] != FLASH
            or not FLASH <= symbols['main'] < FLASH + len(data)):
        raise ValueError(f'{path}: invalid boot layout')
    for index, name in [(1, 'Reset_Handler'), (15, 'SysTick_Handler')]:
        target, = struct.unpack_from('<I', data, 4 * index)
        if (not FLASH <= target < FLASH + len(data) or target != symbols[name] | 1
                or target == symbols['Default_Handler'] | 1):
            raise ValueError(f'{path}: invalid {name} vector')
    # Startup provides weak aliases for UART interrupts. No UART driver should
    # own a vector, and none of the Lab control protocol should be linked.
    if any(name.startswith(('bench_', 'bridge_', 'HAL_UART', 'HAL_USART')) or
           (name.startswith(('UART', 'USART', 'LPUART')) and name.endswith('_IRQHandler')
            and addr != symbols['Default_Handler']) for name, addr in symbols.items()):
        raise ValueError(f'{path}: unexpected gateway, serial or node code')
    offset = symbols['periodic_settings'] - FLASH
    if not 0 <= offset <= len(data) - 28 or struct.unpack_from('<7I', data, offset) != expected:
        raise ValueError(f'{path}: incorrect periodic settings in flash')
    return len(data)


def build(args, work):
    gcc = which(args.cc)
    if not gcc:
        raise FileNotFoundError(f'{args.cc} missing. Specify --cc /path/to/arm-none-eabi-gcc')
    prefix = str(Path(gcc).absolute().with_suffix('')).removesuffix('gcc')
    cc = [gcc, '-mcpu=cortex-m7', '-mthumb', '-mfpu=fpv5-d16', '-mfloat-abi=hard']
    folder = Path('periodic/dual' if args.dual else 'periodic')
    ewp = 'Dual_H753.ewp' if args.dual else 'Periodic_H753.ewp'
    board = folder / 'periodic.c'
    sources, flags = project(ROOT / folder / 'EWARM' / ewp, board, ['PERIODIC_FDCAN=1'])
    profiles = {3: (2, 5)} if args.dual else CHANNELS
    if any(s.name.startswith('bench') for s in sources):
        raise ValueError('Periodic target must not include gateway sources')
    flags += ['-DHSE_VALUE=20000000UL',
              '-Os', '-ffunction-sections', '-fdata-sections', '-fno-common']

    def compile_common(pair):
        index, source = pair
        obj = work / f'{index}_{source.stem}.o'
        run([*cc, *flags, '-c', source, '-o', obj], cwd=ROOT, check=True)
        return obj

    def startup(name):
        return check_output(cc + ['-print-file-name=' + name], text=True).strip()

    variants = [(channel, mbps, role)
                for channel, rates in profiles.items() if args.channel in (None, channel)
                for mbps in rates if args.mbps in (None, mbps)
                for role in ROLES if args.role in (None, role)]
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        common = list(pool.map(compile_common, enumerate(sources)))
        link = [*cc, '-nostartfiles', startup('crti.o'), *common]
        end = [startup('crtn.o'), '-T', 'tools/stm32h753vi.ld', '--specs=nano.specs',
               '-Wl,--undefined=periodic_settings,--gc-sections,--fatal-warnings,--build-id=none']

        def image(variant):
            channel, mbps, role = variant
            settings = (channel, mbps, ROLES[role], args.hz, args.bytes, args.id, args.pattern)
            defines = [f'-DPERIODIC_{k.upper()}={v}U' for k, v in zip(FIELDS, settings)
                       if not (args.dual and k == 'channel')]
            staging = work / ('dual' if args.dual else f'FDCAN{channel}') / f'{mbps}Mbps'
            staging.mkdir(parents=True, exist_ok=True)
            path = staging / f'{role}.hex'
            obj = staging / f'{role}.o'
            elf = staging / f'{role}.elf'
            run([*cc, *flags, *defines, '-Wall', '-Wextra', '-Werror', '-std=c11',
                 '-c', board, '-o', obj], cwd=ROOT, check=True)
            run([*link, obj, *end, '-o', elf], cwd=ROOT, check=True)
            run([prefix + 'objcopy', '--gap-fill', '0xff', '-O', 'ihex', elf, path], check=True)
            nm = check_output([prefix + 'nm', '--defined-only', elf], text=True)
            symbols = {col[2]: int(col[0], 16) for line in nm.splitlines() if len(col := line.split()) == 3}
            size = verify(path, symbols, settings)
            return (path.relative_to(work).as_posix(), channel, mbps, role, args.hz, args.bytes,
                    f'0x{args.id:03X}', f'0x{args.pattern:02X}', size, hashlib.sha256(path.read_bytes()).hexdigest())

        rows = list(pool.map(image, variants))
    if not rows or len({row[-1] for row in rows}) != len(rows):
        raise ValueError('Missing or identical periodic firmware variants')
    # Keep incomplete builds out of the destination. Write the manifest last.
    args.output.mkdir(exist_ok=True)
    for name, *_ in rows:
        dst = args.output / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        (work / name).rename(dst)
        if args.elf:
            (work / name).with_suffix('.elf').rename(dst.with_suffix('.elf'))
    with (args.output / 'manifest.csv').open('w', newline='', encoding='ascii') as stream:
        csv.writer(stream).writerows([('file', *FIELDS, 'flash_bytes', 'sha256'), *rows])
    print(f'PASS {len(rows)} periodic HEX images, vectors, settings and standalone linkage: {args.output}')


def number(value):
    return int(value, 16 if value.lower().startswith('0x') else 10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default='arm-none-eabi-gcc')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / 'periodic')
    parser.add_argument('--elf', action='store_true', help='retain ELF files for emulation')
    parser.add_argument('--dual', action='store_true', help='use both independent ports at 2 or 5 Mbps')
    parser.add_argument('--channel', type=int, choices=CHANNELS)
    parser.add_argument('--mbps', type=int, choices=(2, 5, 8))
    parser.add_argument('--role', type=str.upper, choices=ROLES)
    parser.add_argument('--hz', type=int, metavar='1..1000', default=100)
    parser.add_argument('--bytes', type=int, choices=LENGTHS, default=64)
    parser.add_argument('--id', type=number, default=0x101, help='11-bit CAN identifier (default 0x101)')
    parser.add_argument('--pattern', type=number, default=0x55, help='repeated byte (default 0x55)')
    args = parser.parse_args()
    if args.dual and (args.channel or args.mbps == 8):
        parser.error('Dual mode uses both channels at 2 or 5 Mbps')
    if args.channel and args.mbps and args.mbps not in CHANNELS[args.channel]:
        parser.error('8 Mbit/s is disabled on FDCAN2 (TCAN3413)')
    if not 1 <= args.hz <= 1000:
        parser.error('Require --hz 1..1000')
    if not 0 <= args.id <= 0x7ff or not 0 <= args.pattern <= 0xff:
        parser.error('Require --id 0..0x7FF and --pattern 0..0xFF')
    args.output = args.output.resolve()
    if args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
        parser.error('Use a new or empty output directory to avoid mixing firmware versions')
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        build(args, Path(tmp))


if __name__ == '__main__':
    main()
