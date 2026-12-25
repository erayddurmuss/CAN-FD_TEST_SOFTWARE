"""Test the packaged UI over loopback with Chromium, including a virtual serial cable."""
import csv
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def exercise(page):
    log = []
    page.on("pageerror", lambda exc: log.append(str(exc)))
    element = lambda name: page.locator('#' + name)
    expect(element('online')).to_have_text('40 / 40 aktif')
    element('node13').click()
    element('pickSrc').click()
    expect(element('src')).to_have_value('13')
    element('dst').select_option('3')
    page.locator('[name="rate"][value="8"]').click()
    element('len').select_option('48')
    element('count').fill('100')
    element('pattern').select_option('3')
    element('start').click()
    expect(element('phase')).to_have_text('Tamamlandı')
    expect(element('tx')).to_have_text('100')
    expect(element('rx')).to_have_text('100')
    expect(element('loss')).to_have_text('0')
    with page.expect_download() as pending:
        element('export').click()
    with open(pending.value.path(), encoding='utf-8-sig') as fd:
        row = list(csv.DictReader(fd, delimiter=';'))[0]
    assert [row[k] for k in ('Mod','Kaynak','Hedef','Bayt','Kayıp')] == ['Simülasyon','13','3','48','0']
    element('route').select_option('2')
    expect(element('fast')).to_be_disabled()
    expect(page.locator('[name="rate"][value="5"]')).to_be_checked()
    element('lab').click()
    element('drops').select_option('10')
    element('applyLab').click()
    element('start').click()
    expect(element('phase')).to_have_text('Kayıplı')
    expect(element('loss')).to_have_text('10')
    element('past').click()
    expect(page.locator('#historyRows tr')).to_have_count(2)
    element('home').click()
    element('node14').click()
    element('toggleNode').click()
    expect(element('start')).to_be_disabled()
    expect(element('online')).to_have_text('39 / 40 aktif')
    element('node14').click()
    element('toggleNode').click()
    expect(element('online')).to_have_text('40 / 40 aktif')
    element('count').fill('100000')
    element('start').click()
    expect(element('phase')).to_have_text('Çalışıyor')
    element('start').click()
    expect(element('phase')).to_have_text('Durduruldu')
    page.reload()
    element('past').click()
    expect(page.locator('#historyRows tr')).to_have_count(3)
    element('home').click()
    for width in [360, 390, 768, 900, 1366]:
        page.set_viewport_size({'width':width, 'height':864})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
    # Give Web Serial real byte streams, fragment the replies from another
    # isolated C network, and close the stream during a run.
    page.evaluate("""() => {
      let clock, rx, peer;
      const enc=new TextEncoder(), dec=new TextDecoder();
      const port={
        open:async options=>{
          if(options.baudRate!==115200) throw Error("baud rate");
          port.readable=new ReadableStream({start(controller){rx=controller;}});
          peer=new BenchSim(line=>{
            const bytes=enc.encode(line);
            rx.enqueue(bytes.slice(0,40)); rx.enqueue(bytes.slice(40));
          });
          port.writable=new WritableStream({write(bytes){peer.send(dec.decode(bytes));}});
          clock=setInterval(()=>peer.step(20),20);
          window.pullCable=()=>{clearInterval(clock);rx.close()};
        },
        close:async()=>clearInterval(clock)
      };
      Object.defineProperty(navigator,'serial',{value:{requestPort:async()=>port}});
    }""")
    element('port').click()
    expect(element('footerMode')).to_contain_text('115200')
    element('count').fill('5000')
    element('start').click()
    expect(element('phase')).to_have_text('Çalışıyor')
    page.evaluate('pullCable()')
    expect(element('phase')).to_have_text('Doğrulanamadı')
    expect(element('online')).to_have_text('0 / 40 aktif')
    expect(element('start')).to_be_disabled()
    assert not log, log
    print('PASS bundled panel: selection, reports, recovery, stop, loss, viewports, simulated serial disconnect')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        app = Path(tmp) / 'panel.html'
        subprocess.run([sys.executable, ROOT / 'tools/bundle.py', app], check=True)
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=tmp))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        browser = pw.chromium.launch(executable_path=shutil.which('chromium'))
        try:
            page = browser.new_page()
            page.set_default_timeout(6000)
            page.goto(f'http://127.0.0.1:{server.server_port}/panel.html')
            exercise(page)
        finally:
            browser.close()
            server.shutdown()
            server.server_close()
