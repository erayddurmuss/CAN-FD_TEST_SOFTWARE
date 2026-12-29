"""Build the periodic images of periodic/40-kart: 40 boards at 2, 5 and 8 Mbit/s."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from shutil import copyfile, which
from subprocess import check_output, run
from tempfile import TemporaryDirectory

from build_periodic import verify
from h753_project import ROOT, project

SOURCE = 'periodic/40-kart/nodes.c'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default='arm-none-eabi-gcc')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / '40-kart')
    parser.add_argument('--elf', action='store_true', help='retain ELF files for emulation')
    args = parser.parse_args()
    gcc = which(args.cc)
    if not gcc:
        parser.error(f'{args.cc} missing. Specify --cc /path/to/arm-none-eabi-gcc')
    prefix = str(Path(gcc).absolute().with_suffix('')).removesuffix('gcc')
    cc = [gcc, '-mcpu=cortex-m7', '-mthumb', '-mfpu=fpv5-d16', '-mfloat-abi=hard']
    sources, flags = project(ROOT / 'periodic/EWARM/Periodic_H753.ewp',
                             Path('periodic/periodic.c'), ['PERIODIC_FDCAN=1'])
    flags += ['-DHSE_VALUE=20000000UL', '-Os', '-ffunction-sections', '-fdata-sections', '-fno-common']
    args.output.mkdir(parents=True, exist_ok=True)

    def startup(name):
        return check_output(cc + ['-print-file-name=' + name], text=True).strip()

    with TemporaryDirectory() as tmp, ThreadPoolExecutor(os.cpu_count() or 1) as pool:
        work = Path(tmp)

        def compile_common(pair):
            obj = work / f'{pair[0]}_{pair[1].stem}.o'
            run([*cc, *flags, '-c', pair[1], '-o', obj], cwd=ROOT, check=True)
            return obj

        common = list(pool.map(compile_common, enumerate(sources)))

        def image(variant):
            mbps, node = variant
            path = work / f'{mbps}mbps' / f'N{node:02}.hex'
            obj, elf = path.with_suffix('.o'), path.with_suffix('.elf')
            run([*cc, *flags, f'-DNODE_NUMBER={node}', f'-DNODE_MBPS={mbps}', '-Wall', '-Wextra', '-Werror', '-std=c11',
                 '-c', SOURCE, '-o', obj], cwd=ROOT, check=True)
            run([*cc, '-nostartfiles', startup('crti.o'), *common, obj, startup('crtn.o'),
                 '-T', 'tools/stm32h753vi.ld', '--specs=nano.specs',
                 '-Wl,--undefined=periodic_settings,--gc-sections,--fatal-warnings,--build-id=none',
                 '-o', elf], cwd=ROOT, check=True)
            run([prefix + 'objcopy', '--gap-fill', '0xff', '-O', 'ihex', elf, path], check=True)
            nm = check_output([prefix + 'nm', '--defined-only', elf], text=True)
            symbols = {c[2]: int(c[0], 16) for line in nm.splitlines() if len(c := line.split()) == 3}
            size = verify(path, symbols, (3, mbps, 3, 50, 64, 0x100 + node, 0x55))
            for file in (path, elf) if args.elf else (path,):
                copyfile(file, args.output / path.parent.name / file.name)
            return size, path.read_bytes()

        for mbps in (2, 5, 8):
            (work / f'{mbps}mbps').mkdir()
            (args.output / f'{mbps}mbps').mkdir(exist_ok=True)
        images = list(pool.map(image, [(mbps, node) for mbps in (2, 5, 8) for node in range(1, 41)]))
    if len({data for _, data in images}) != 120:
        raise ValueError('Two boards have the same image')
    print(f'PASS 120 images of about {images[0][0]} bytes, 2, 5 and 8 Mbit/s, N01 = 0x101 ... N40 = 0x128: {args.output}')


if __name__ == '__main__':
    main()
