"""Create a self-contained HTML panel, including the compiled C simulator."""
from pathlib import Path
import base64
import re
import sys

root = Path(__file__).resolve().parents[1]
panel = root / 'panel'
html = (panel / 'index.html').read_text()
css = (panel / 'style.css').read_text()
def font(match):
    data = base64.b64encode((panel / match.group(1)).read_bytes()).decode()
    return 'url(data:font/woff2;base64,' + data + ')'

css = re.sub(r'url\((fonts/[^)]+)\)', font, css)
css += '\n/* Inter\n' + (panel / 'fonts/OFL.txt').read_text() + '*/'
html = re.sub(r'<link rel="stylesheet" href="style.css"\s*/?>', lambda _: '<style>' + css + '</style>', html)
if '<style>' not in html or 'url(fonts/' in html:
    raise ValueError('Bundle is missing styles or an embedded font')
html = re.sub(r'<script src="([^"]+)"></script>',
              lambda m: '<script>\n'+(panel/m.group(1)).read_text()+'\n</script>',html)
dest = Path(sys.argv[1]) if len(sys.argv)>1 else root/'dist/CAN-FD-Lab.html'
dest.parent.mkdir(parents=True, exist_ok=True)
dest.write_text(html)
print(dest)
