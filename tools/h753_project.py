"""Shared STM32H753VIT6 IAR source-list reader and GNU Intel HEX checks."""
from pathlib import Path
import struct
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
STARTUP = Path('Drivers/CMSIS/Device/ST/STM32H7xx/Source/Templates/gcc/startup_stm32h753xx.s')
FLASH = 0x08000000
STACK = 0x20020000


def project(ewp, board, extra_defines=()):
    """Share the IAR source list but use the GNU startup and linker script."""
    doc = ET.parse(ewp)

    def local(s):
        path = Path(s.replace('$PROJ_DIR$', str(ewp.parent)).replace('\\', '/')).resolve(strict=True)
        return path.relative_to(ROOT)

    sources = [local(f.text) for f in doc.findall('.//file/name') if f.text.endswith('.c')]
    options = {o.findtext('name'): [v.text for v in o.findall('state') if v.text]
               for o in doc.findall('.//option') if o.findtext('name') in ('CCDefines', 'CCIncludePath2')}
    defines = {'USE_HAL_DRIVER', 'STM32H753xx', 'USE_PWR_LDO_SUPPLY', *extra_defines}
    if not defines.issubset(options['CCDefines']) or sources.count(board) != 1:
        raise ValueError('Expected STM32H753 LDO project and board driver')
    sources.remove(board)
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
