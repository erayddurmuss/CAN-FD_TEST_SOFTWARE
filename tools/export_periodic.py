"""Reproduce the six editable speed/role examples from the common project."""
import argparse
from pathlib import Path
import re
from shutil import copyfile
from tempfile import TemporaryDirectory

from periodic_iar import write_workspace

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'periodic'


def standalone_main():
    """Select just the periodic startup and omit the unused SPI and PLL stubs."""
    text = (ROOT / 'Core/Src/main.c').read_text()
    text, count = re.subn(r'#if defined\(PERIODIC_FDCAN\) && PERIODIC_FDCAN\n(.*?)#else\n.*?#endif\n',
                          r'\1', text, flags=re.S)
    if count != 6 or 'bench_' in text:
        raise ValueError('Review the CubeMX startup before exporting the examples')
    text = text.replace('/* USER CODE END SysInit */', '/* USER CODE END Init */')
    for function, following in [('System Clock Configuration', 'FDCAN1'), ('SPI1', 'GPIO')]:
        start = text.index('/**\n  * @brief ' + function)
        end = text.index('/**\n  * @brief ' + following, start)
        text = text[:start] + text[end:]
    text = re.sub(r'^.*(?:SystemClock_Config|MX_SPI[13]_Init|SPI_HandleTypeDef hspi).*$\n', '', text, flags=re.M)
    return text.replace('  MX_FDCAN1_Init();', '  /* Configure the MSP pins. periodic_init then applies the FD + BRS timings. */\n  MX_FDCAN1_Init();')


def export(folder, rate):
    main = standalone_main()
    for role in ('TX', 'RX'):
        node = folder / (role.lower() + '_node')
        node.mkdir(parents=True, exist_ok=True)
        (node / 'main.c').write_text(main)
        (node / 'main.h').write_text((ROOT / 'Core/Inc/main.h').read_text())
        for name in ('periodic.c', 'periodic.h', 'periodic_schedule.h'):
            copyfile(SRC / name, node / name)
        config = (SRC / 'periodic_config.h').read_text()
        config = config.replace('PERIODIC_ROLE PERIODIC_TX', 'PERIODIC_ROLE PERIODIC_' + role)
        config = config.replace('PERIODIC_MBPS 8 ', f'PERIODIC_MBPS {rate} ')
        config = config.replace('Default: TX on FDCAN1 at', f'Default: {role} on FDCAN1, {rate} Mbit/s,')
        (node / 'periodic_config.h').write_text(config)
        for channel in ('FDCAN1', 'FDCAN2') if rate != 8 else ('FDCAN1',):
            copyfile(SRC / 'hex' / channel / folder.name / f'{role}.hex', node / f'{channel}.hex')
    write_workspace(folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='replace generated examples, including local edits')
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        for rate in (2, 5, 8):
            folder = Path(tmp) / f'{rate}Mbps'
            export(folder, rate)
            for file in folder.rglob('*'):
                if file.is_file():
                    dest = SRC / file.relative_to(tmp)
                    if args.write:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        copyfile(file, dest)
                    else:
                        read = Path.read_bytes if dest.suffix == '.hex' else Path.read_text
                        if not dest.exists() or read(file) != read(dest):
                            raise SystemExit(f'Example differs from shared project: {dest.relative_to(ROOT)}')
    print('PASS periodic source exports, IAR workspaces and HEX files')


if __name__ == '__main__':
    main()
