"""Generate one two-project IAR workspace for each periodic CAN FD speed."""
from pathlib import Path
import xml.etree.ElementTree as ET

TEMPLATES = Path(__file__).resolve().parents[1] / 'periodic' / 'EWARM'
PROJECT = 'Periodic_H753'


def _write(root, path):
    ET.indent(root, space='  ')
    xml = ET.tostring(root, encoding='unicode', short_empty_elements=False)
    path.write_bytes(('<?xml version="1.0" encoding="UTF-8"?>\n' + xml + '\n').encode())


def write_workspace(folder: Path):
    """Use the TX and RX nodes' own sources and settings under a speed folder."""
    output = folder / 'EWARM'
    output.mkdir(parents=True, exist_ok=True)
    workspace = ET.parse(TEMPLATES / 'Project.eww').getroot()
    workspace.remove(workspace.find('project'))
    for index, role in enumerate(('TX', 'RX')):
        entry = ET.Element('project')
        ET.SubElement(entry, 'path').text = f'$WS_DIR$\\{role}.ewp'
        workspace.insert(index, entry)

        node = f'$PROJ_DIR$/../{role.lower()}_node'
        for ext in ('ewp', 'ewd'):
            root = ET.parse(TEMPLATES / f'{PROJECT}.{ext}').getroot()
            for element in root.iter():
                if not element.text:
                    continue
                # Rename the configuration, executable, HEX and build directories.
                value = element.text.replace(PROJECT, role)
                if value == '$PROJ_DIR$/../../Core/Src/main.c':
                    value = f'{node}/main.c'
                elif value.startswith('$PROJ_DIR$/../../'):
                    # Shared startup, linker, Core and Drivers are one level higher.
                    value = value.replace('$PROJ_DIR$/../../', '$PROJ_DIR$/../../../', 1)
                elif value.startswith('$PROJ_DIR$/..'):
                    # The first include and the periodic sources belong to this node.
                    value = value.replace('$PROJ_DIR$/..', node, 1)
                element.text = value
            if ext == 'ewp':
                core = root.find(".//group[name='Core']")
                ET.SubElement(ET.SubElement(core, 'file'), 'name').text = f'{node}/main.h'
            _write(root, output / f'{role}.{ext}')
    _write(workspace, output / 'Project.eww')
