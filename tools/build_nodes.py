"""Build the periodic images of periodic/40-kart: 40 boards at 2, 5 and 8 Mbit/s.

--export writes them to one folder per rate, each complete with the scripts of
periodic/40-kart, and packs every folder as a ZIP file in the output folder.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from shutil import copyfile, which
from subprocess import check_output, run
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from build_periodic import verify
from h753_project import ROOT, project

SOURCE = 'periodic/40-kart/nodes.c'
FOLDERS = {2: '40-kart', 5: '40-kart-5mbps', 8: '40-kart-8mbps'}
SCRIPTS = ('yukle.sh', 'izle.sh', 'veri.sh', 'ayar.sh', 'ortak.sh')
README = '''# 40 kart · {mbps} Mbit/s

Her kart FDCAN1 ve FDCAN2'den aynı anda, kendi numarasıyla (N01 = `0x101` … N40 = `0x128`) saniyede 50 paket basar ve diğer kartları sayar. Hattaki **bütün kartlara bu klasörden** yükle.

| Komut | Ne yapar |
| --- | --- |
| `bash yukle.sh` | Kartlara sırayla yükler. Kartı tak, Enter'a bas, **TAMAM** yazınca sıradakine geç |
| `bash izle.sh` | **Kart listesi:** hangi karttan kaç paket geldi, toplam ve kayıp, örnekleme noktası, TDC |
| `bash veri.sh` | **Baytlar:** her karttan gelen son paketin 64 baytı. `bash veri.sh 2` yalnızca N02'yi gösterir |
| `bash ayar.sh dene` | Örnekleme noktalarını sırayla dener ve en iyisini önerir. `bash ayar.sh 70` elle değiştirir, `bash ayar.sh 0` geri alır |

Aynı anda yalnızca bir komut ST-LINK'i kullanabilir. Açık olanı Ctrl+C ile durdur. `ortak.sh` diğerlerinin parçasıdır, silme.

Bu klasörü `tools/build_nodes.py --export` üretir. Kaynak kod ve ayrıntılar: [40-kart](../40-kart).
'''


def export(images, output):
    for mbps, name in FOLDERS.items():
        folder, source = ROOT / 'periodic' / name, ROOT / 'periodic' / FOLDERS[2]
        folder.mkdir(exist_ok=True)
        for file in sorted((images / f'{mbps}mbps').glob('N*.hex')):
            copyfile(file, folder / file.name)
        if folder != source:
            for script in SCRIPTS:
                copyfile(source / script, folder / script)
            (folder / 'README.md').write_text(README.format(mbps=mbps), encoding='utf-8')
        with ZipFile(output / f'{name}.zip', 'w', ZIP_DEFLATED) as pack:
            for file in sorted(folder.iterdir()):
                if file.suffix in ('.hex', '.sh', '.md'):
                    pack.write(file, f'{name}/{file.name}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default='arm-none-eabi-gcc')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / '40-kart')
    parser.add_argument('--elf', action='store_true', help='retain ELF files for emulation')
    parser.add_argument('--export', action='store_true', help='update periodic/40-kart* and pack them')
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
    if args.export:
        export(args.output, args.output)
    print(f'PASS 120 images of about {images[0][0]} bytes, 2, 5 and 8 Mbit/s, N01 = 0x101 ... N40 = 0x128: {args.output}')


if __name__ == '__main__':
    main()
