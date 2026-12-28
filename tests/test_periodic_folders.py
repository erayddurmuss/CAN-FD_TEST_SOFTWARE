"""Check the standalone TX/RX folders, IAR project inputs and release images."""
import csv
import hashlib
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PERIODIC = ROOT / 'periodic'
RELEASE = PERIODIC / 'hex'
NODE_FILES = ('main.c', 'main.h', 'periodic.c', 'periodic.h',
              'periodic_schedule.h', 'periodic_config.h')
DEFAULTS = {'hz': 100, 'bytes': 64, 'id': 0x101, 'pattern': 0x55}


def check_project(node, role):
    iar = node.parent / 'EWARM'
    project = ET.parse(iar / f'{role}.ewp')
    debug = ET.parse(iar / f'{role}.ewd')
    assert project.findtext('configuration/name') == debug.findtext('configuration/name') == role, node

    def options(name):
        return [e.text for e in project.findall(f".//option[name='{name}']/state") if e.text]

    def resolve(value):
        path = value.replace('\\', '/')
        assert path.startswith('$PROJ_DIR$/'), (node, path)
        return (iar / path.split('/', 1)[1]).resolve(strict=True)

    assert options('ExePath') == [f'{role}/Exe'], node
    assert options('IlinkOutputFile') == [f'{role}.out'], node
    assert options('OOCOutputFile') == [f'{role}.hex'], node
    assert [resolve(p) for p in options('IlinkIcfFile')] == [ROOT / 'EWARM/stm32h753xx_flash.icf'], node
    defines = options('CCDefines')
    assert {'STM32H753xx', 'HSE_VALUE=20000000UL'} <= set(defines), node
    assert [d for d in defines if d.startswith('PERIODIC_')] == ['PERIODIC_FDCAN=1'], node
    includes = [resolve(p) for p in options('CCIncludePath2')]
    assert includes[:2] == [node, ROOT / 'Core/Inc'] and all(p.is_dir() for p in includes), node

    # Only startup, interrupts, MSP, system initialization and HAL may be shared.
    shared = {ROOT / 'EWARM/startup_stm32h753xx.s', ROOT / 'Core/Src/stm32h7xx_it.c',
              ROOT / 'Core/Src/stm32h7xx_hal_msp.c', ROOT / 'Core/Src/system_stm32h7xx.c'}
    files = [resolve(e.text) for e in project.findall('.//file/name')]
    hal = ROOT / 'Drivers/STM32H7xx_HAL_Driver/Src'
    required = shared | {node / name for name in NODE_FILES}
    assert required <= set(files), (node, required - set(files))
    assert len(files) == len(set(files)) and hal / 'stm32h7xx_hal_fdcan.c' in files, node
    for path in files:
        assert path.is_file() and (path in required or path.parent == hal), (node, path)


def check_node(node, role, mbps, manifest):
    check_project(node, role)
    header = (node / 'periodic_config.h').read_text(encoding='utf-8')
    config = dict(re.findall(r'^\s*#define[ \t]+PERIODIC_(\w+)[ \t]+(\w+)', header, re.M))
    assert config['ROLE'] == f'PERIODIC_{role}', node
    for key, value in dict(DEFAULTS, channel=1, mbps=mbps).items():
        assert int(config[key.upper()].rstrip('uUlL'), 0) == value, (node, key)

    channels = (1,) if mbps == 8 else (1, 2)
    assert set(node.glob('*.hex')) == {node / f'FDCAN{ch}.hex' for ch in channels}, node
    for channel in channels:
        name = f'FDCAN{channel}/{mbps}Mbps/{role}.hex'
        row = manifest.pop(name)
        assert row['role'] == role, name
        for key, value in dict(DEFAULTS, channel=channel, mbps=mbps).items():
            assert int(row[key], 0) == value, (name, key)
        data = (node / f'FDCAN{channel}.hex').read_bytes()
        assert data == (RELEASE / name).read_bytes(), (node, name)
        assert hashlib.sha256(data).hexdigest() == row['sha256'], name


def main():
    if not __debug__:
        raise SystemExit('Run this test with Python assertions enabled.')
    with (RELEASE / 'manifest.csv').open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    manifest = {row['file']: row for row in rows}
    assert len(manifest) == len(rows) == 10, 'Expected ten distinct release images'
    for mbps in (2, 5, 8):
        folder = PERIODIC / f'{mbps}Mbps'
        workspace = ET.parse(folder / 'EWARM/Project.eww')
        projects = [e.text.replace('\\', '/') for e in workspace.findall('project/path')]
        assert sorted(projects) == ['$WS_DIR$/RX.ewp', '$WS_DIR$/TX.ewp'], folder
        for role in ('TX', 'RX'):
            check_node(folder / f'{role.lower()}_node', role, mbps, manifest)
    assert not manifest, manifest.keys()
    print('Periodic folders OK: 3 workspaces, 6 node projects, 10 release images')


if __name__ == '__main__':
    main()
