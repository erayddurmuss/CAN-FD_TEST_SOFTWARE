"""Build fixed-address STM32H753VIT6 Intel HEX images. No programmer access."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import os
from pathlib import Path
from shutil import which
import struct
from subprocess import run, check_output
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BOARD = Path('Core/Src/bench_board.c')
STARTUP = Path('Drivers/CMSIS/Device/ST/STM32H7xx/Source/Templates/gcc/startup_stm32h753xx.s')
FLASH = 0x08000000
STACK = 0x20020000


def project():
    """Share the IAR source list but use the GNU startup and linker script."""
    ewp, = (ROOT / 'EWARM').glob('*.ewp')
    doc = ET.parse(ewp)

    def local(s):
        path = Path(s.replace('$PROJ_DIR$', str(ewp.parent)).replace('\\', '/')).resolve(strict=True)
        return path.relative_to(ROOT)

    sources = [local(f.text) for f in doc.findall('.//file/name') if f.text.endswith('.c')]
    options = {o.findtext('name'): [v.text for v in o.findall('state') if v.text]
               for o in doc.findall('.//option') if o.findtext('name') in ('CCDefines', 'CCIncludePath2')}
    defines = {'USE_HAL_DRIVER', 'STM32H753xx', 'USE_PWR_LDO_SUPPLY'}
    if not defines.issubset(options['CCDefines']) or sources.count(BOARD) != 1:
        raise ValueError('Expected STM32H753 LDO project and board driver')
    sources.remove(BOARD)
    includes = ['-I' + str(local(i)) for i in options['CCIncludePath2']]
    return sources + [STARTUP], includes + ['-D' + d for d in sorted(defines)]


def read_hex(path):
    """Check the GNU objcopy Intel HEX subset and rebuild flash contents in order."""
    base = 0
    entry = None
    data = bytearray()
    done = False
    for line in path.read_text('ascii').splitlines():
        raw = bytes.fromhex(line[1:])
        if done or not line.startswith(':') or len(raw) < 5 or len(raw) != raw[0]+5 or sum(raw) & 255:
            raise ValueError(f'{path}: invalid record or checksum')
        count, lo, kind = struct.unpack_from('>BHB', raw)
        value = raw[4:-1]
        if kind == 4 and count == 2 and not lo:
            base = int.from_bytes(value, 'big') << 16
        elif kind == 0 and base + lo == FLASH + len(data) and count:
            data.extend(value)
        elif kind == 5 and count == 4 and not lo and entry is None:
            entry = int.from_bytes(value, 'big')
        elif kind == 1 and not lo and not count:
            done = True
        else:
            raise ValueError(f'{path}: unexpected record, gap or overlap')
    if not done or not 0x298 <= len(data) <= 0x200000 or entry != struct.unpack_from('<I', data, 4)[0]:
        raise ValueError(f'{path}: invalid flash size, EOF or entry point')
    return data


def verify(path, symbols, address, route):
    data = read_hex(path)
    sp, = struct.unpack_from('<I', data)
    if sp != STACK or symbols['g_pfnVectors'] != FLASH or not FLASH <= symbols['main'] < FLASH + len(data):
        raise ValueError(f'{path}: boot layout')
    for index, name in [(1, 'Reset_Handler'), (15, 'SysTick_Handler'), (68, 'UART4_IRQHandler')]:
        target, = struct.unpack_from('<I', data, 4 * index)
        if not FLASH <= target < FLASH + len(data) or target != symbols[name] | 1 or (
                target == symbols['Default_Handler'] | 1):
            raise ValueError(f'{path}: invalid {name} vector')
    offset = symbols['bench_board_config'] - symbols['_sdata']
    loc = symbols['_sidata'] - FLASH + offset
    if not 0 <= offset <= symbols['_edata'] - symbols['_sdata'] - 3 or (
            data[loc:loc+3] != bytes([address, route, int(address == 1)])):
        raise ValueError(f'{path}: unexpected address, route or gateway in flash initializer')
    return len(data)


def build(args, work):
    gcc = which(args.cc)
    if not gcc:
        raise FileNotFoundError(f'{args.cc} missing. Specify --cc /path/to/arm-none-eabi-gcc')
    prefix = str(Path(gcc).absolute().with_suffix('')).removesuffix('gcc')
    cc = [gcc, '-mcpu=cortex-m7', '-mthumb', '-mfpu=fpv5-d16', '-mfloat-abi=hard']
    sources, flags = project()
    flags += ['-DHSE_VALUE=20000000UL', '-DBENCH_USE_INVENTORY=0', '-Os',
              '-ffunction-sections', '-fdata-sections', '-fno-common']

    def compile_one(src, obj, extra=()):
        run([*cc, *flags, *extra, '-c', src, '-o', obj], cwd=ROOT, check=True)
        return obj

    def startup_object(name):
        return check_output(cc + ['-print-file-name=' + name], text=True).strip()

    def compile_common(src):
        return compile_one(src, work / (src.stem + '.o'))

    products = work / 'images'
    products.mkdir()
    variants = [(r, i) for r in args.route for i in args.address]
    for route in args.route:
        (products / f'FDCAN{route}').mkdir()
    if len({s.stem for s in sources}) != len(sources):
        raise ValueError('Object name collision in project source list')
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        common = list(pool.map(compile_common, sources))
        link = [*cc, '-nostartfiles', startup_object('crti.o'), *common]
        end = [startup_object('crtn.o'), '-T', 'tools/stm32h753vi.ld', '--specs=nano.specs',
               '-Wl,--gc-sections,--fatal-warnings,--build-id=none']

        def image(variant):
            route, address = variant
            path = products / f'FDCAN{route}/N{address:02d}.hex'
            stem = f'board_{route}_{address:02d}'
            elf = path.with_suffix('.elf') if args.elf else work / (stem + '.elf')
            board = compile_one(BOARD, work / (stem + '.o'),
                                [f'-DBENCH_FIXED_ADDRESS={address}', f'-DBENCH_FIXED_ROUTE={route}'])
            run([*link, board, *end, '-o', elf], cwd=ROOT, check=True)
            run([prefix + 'objcopy', '--gap-fill', '0xff', '-O', 'ihex', elf, path], check=True)
            nm = check_output([prefix + 'nm', '--defined-only', elf], text=True)
            symbols = {cols[2]: int(cols[0], 16) for row in nm.splitlines() if len(cols := row.split()) == 3}
            size = verify(path, symbols, address, route)
            return [path.relative_to(products).as_posix(), route, address, int(address == 1),
                    size, hashlib.sha256(path.read_bytes()).hexdigest()]

        rows = list(pool.map(image, variants))
    if len({r[-1] for r in rows}) != len(rows):
        raise ValueError('Identical images for different boards')
    with (products / 'manifest.csv').open('w', newline='', encoding='ascii') as stream:
        csv.writer(stream).writerows([['file', 'route', 'id', 'gateway', 'flash_bytes', 'sha256'], *rows])
    products.rename(args.output)
    print(f'PASS {len(rows)} fixed-address images, vectors, HEX, startup configuration: {args.output}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default='arm-none-eabi-gcc')
    parser.add_argument('--address', type=int, choices=range(1, 41), metavar='1..40')
    parser.add_argument('--route', type=int, choices=(1, 2))
    parser.add_argument('--elf', action='store_true', help='keep ELF files alongside HEX for emulation')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / 'firmware')
    args = parser.parse_args()
    args.address = [args.address] if args.address else range(1, 41)
    args.route = [args.route] if args.route else (1, 2)
    args.output = args.output.resolve()
    if args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
        parser.error('Use a new output directory to avoid mixing firmware versions.')
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=args.output.parent) as temp:
        build(args, Path(temp))


if __name__ == '__main__':
    main()
