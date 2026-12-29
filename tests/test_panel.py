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
    expect(element('online')).to_have_text('FDCAN1 40/40 · FDCAN2 40/40')
    element('route').select_option('1')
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
    expect(element('tx1')).to_have_text('100')
    expect(element('rx1')).to_have_text('100')
    expect(element('loss1')).to_have_text('0')
    with page.expect_download() as pending:
        element('export').click()
    with open(pending.value.path(), encoding='utf-8-sig') as fd:
        row = list(csv.DictReader(fd, delimiter=';'))[0]
    assert [row[k] for k in ('Mod','Kaynak','Hedef','Bayt','Kayıp')] == ['Simülasyon','13','3','48','0']
    element('route').select_option('2')
    expect(element('rates1')).to_be_hidden()
    expect(page.locator('[name="rate2"]')).to_have_count(2)
    page.locator('[name="rate2"][value="5"]').click(force=True)
    element('lab').click()
    element('drops').select_option('10')
    element('applyLab').click()
    element('start').click()
    expect(element('phase')).to_have_text('Kayıplı')
    expect(element('loss2')).to_have_text('10')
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
    element('stop').click()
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
      let clock, rx, peer; window.writes=[];
      const enc=new TextEncoder(), dec=new TextDecoder();
      const port={
        open:async options=>{
          if(options.baudRate!==115200) throw Error("baud rate");
          port.readable=new ReadableStream({start(controller){rx=controller;}});
          peer=new BenchSim(line=>{
            const bytes=enc.encode(line);
            rx.enqueue(bytes.slice(0,40)); rx.enqueue(bytes.slice(40));
          },2);
          port.writable=new WritableStream({write(bytes){
            const line=dec.decode(bytes);
            window.writes.push(line);
            peer.send(line);
          }});
          clock=setInterval(()=>peer.step(20),20);
          window.pullCable=()=>{clearInterval(clock);rx.close()};
        },
        close:async()=>clearInterval(clock)
      };
      Object.defineProperty(navigator,'serial',{value:{requestPort:async()=>port}});
    }""")
    element('port').click()
    expect(element('footerMode')).to_contain_text('115200')
    expect(element('traceMode')).to_contain_text('Geçit mesajları')
    expect(page.locator('.trace th').nth(1)).to_have_text('Protokol ID')
    expect(element('route')).to_have_value('2')
    # This gateway has single-channel firmware and stays on its connector.
    for other in '0134':
        expect(page.locator(f'#route option[value="{other}"]')).to_be_disabled()
    expect(element('rates1')).to_be_hidden()
    expect(element('start')).to_be_enabled()
    assert page.evaluate("writes[0][0]==='Q' && writes[1].startsWith('C01')")
    element('addressBook').click()
    expect(page.locator('#deviceRows tr')).to_have_count(40)
    expect(element('dev1')).to_contain_text('Geçit')
    expect(element('dev40')).to_contain_text('0x128')
    with page.expect_download() as pending:
        element('getInventory').click()
    with open(pending.value.path(), encoding='utf-8-sig') as fd:
        inventory = list(csv.DictReader(fd))
    assert len(inventory) == len({r['uid'] for r in inventory}) == 40
    assert sum(int(r['gateway']) for r in inventory) == 1
    assert all(r['route'] == '2' for r in inventory)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, ROOT/'tools/inventory.py', pending.value.path(),
                        '-o', Path(tmp)/'bench_inventory.inc'], check=True)
    element('close').click()
    element('count').fill('12')
    element('start').click()
    expect(element('phase')).to_have_text('Tamamlandı')
    expect(element('rx2')).to_have_text('12')
    element('filter').select_option('control')
    expect(page.locator('#traceRows tr').filter(has_text='Özel HEX')).to_have_count(8)
    expect(page.locator('#filter option[value="data"]')).to_be_disabled()
    expect(page.locator('#filter option[value="dropped"]')).to_be_disabled()
    element('filter').select_option('all')
    expect(page.locator('#traceRows tr.data')).to_have_count(0)
    element('count').fill('5000')
    element('start').click()
    expect(element('phase')).to_have_text('Çalışıyor')
    page.evaluate('pullCable()')
    expect(element('phase')).to_have_text('Doğrulanamadı')
    expect(element('online')).to_have_text('0 / 40 aktif')
    expect(element('start')).to_be_disabled()
    assert not log, log
    print('PASS bundled panel: selection, reports, recovery, stop, loss, viewports, simulated serial disconnect')


def check_both(page):
    """Two buses in one test, and a bus without cables next to a good one."""
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    element = lambda name: page.locator('#' + name)
    expect(element('online')).to_have_text('FDCAN1 40/40 · FDCAN2 40/40')
    page.locator('[name="rate"][value="8"]').click(force=True)
    page.locator('[name="rate2"][value="5"]').click(force=True)
    element('src').select_option('7')
    element('dst').select_option('21')
    element('len').select_option('24')
    element('count').fill('150')
    element('start').click()
    expect(element('phase')).to_have_text('Tamamlandı')
    for route in '12':
        for name, value in [('phase', 'Tamamlandı'), ('tx', '150'), ('rx', '150'), ('loss', '0'), ('busOff', 'Hayır')]:
            expect(element(name + route)).to_have_text(value)
        element('query').fill('FDCAN' + route)
        expect(element('traceCount')).to_have_text('1–50 / 150')
    element('query').fill('')
    expect(element('traceCount')).to_have_text('1–50 / 300')
    with page.expect_download() as pending:
        element('export').click()
    with open(pending.value.path(), encoding='utf-8-sig') as fd:
        rows = list(csv.DictReader(fd, delimiter=';'))
    assert [(r['Kanal'][:6], r['Veri Mbit/s'], r['Bayt'], r['Geçerli RX']) for r in rows] == [
        ('FDCAN1', '8', '24', '150'), ('FDCAN2', '5', '24', '150')]
    # A cable that is missing from the start.
    for broken, good in ('21', '12'):
        element('lab').click()
        element('broken').select_option(broken)
        element('applyLab').click()
        expect(element('online')).to_contain_text(f'FDCAN{broken} 1/40')
        expect(element('alert')).to_contain_text(f'FDCAN{broken} · N02 yanıt vermiyor')
        expect(element('alert')).to_contain_text('yalnızca hazır olan kanal')
        element('start').click()
        expect(element('phase')).to_have_text('Kısmen tamamlandı')
        expect(element('rx' + good)).to_have_text('150')
        expect(element('phase' + broken)).to_have_text('Başlatılmadı')
        expect(element('tx' + broken)).to_have_text('0')
    element('lab').click()
    element('broken').select_option('0')
    element('applyLab').click()
    expect(element('online')).to_have_text('FDCAN1 40/40 · FDCAN2 40/40')
    # Bus-Off of one bus in the middle of the test.
    element('count').fill('3000')
    element('start').click()
    expect(element('phase2')).to_have_text('Çalışıyor')
    page.evaluate('lanes[1].sim.errors(7,255,0,true)')
    expect(element('phase2')).to_have_text('Doğrulanamadı')
    expect(element('busOff2')).to_have_text('Evet')
    expect(element('phase1')).to_have_text('Çalışıyor')
    expect(element('phase1')).to_have_text('Tamamlandı')
    expect(element('rx1')).to_have_text('3.000')
    expect(element('alert')).to_contain_text('FDCAN2 · N07')
    page.evaluate('lanes[1].sim.errors(7,0,0,false)')
    element('scan').click()
    expect(element('start')).to_be_enabled()
    element('count').fill('100000')
    element('start').click()
    expect(element('phase')).to_have_text('Çalışıyor')
    element('stop').click()
    expect(element('phase')).to_have_text('Durduruldu')
    # Bad settings lock both. No bus can run without a source.
    element('count').fill('10')
    element('pattern').select_option('4')
    element('payload').fill('ZZ')
    expect(element('start')).to_be_disabled()
    element('payload').fill(' '.join(['5A'] * 24))
    expect(element('start')).to_be_enabled()
    element('node1').click()
    expect(element('modalBody')).to_contain_text('FDCAN2 · TCAN3413')
    element('close').click()
    for width in [360, 390, 768, 900, 1100, 1366, 1920]:
        page.set_viewport_size({'width': width, 'height': 864})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
    assert not errors, errors
    print('PASS both buses in one test, missing cable and Bus-Off stay on their own bus')


def check_stlink(page):
    # A strict probe model in front of a mailbox served by the C network.
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    element = lambda name: page.locator('#' + name)
    page.add_script_tag(path=ROOT / 'tests/fake_stlink.js')
    page.evaluate('''() => {
      const mem=new Uint8Array(65536), v=new DataView(mem.buffer);
      const get=(a)=>v.getUint32(a,true), put=(a,x)=>v.setUint32(a,x>>>0,true);
      const enc=new TextEncoder();
      let session=0, upPut=0, take=0, traces=0, text='';
      // route 0 is the image for both connectors, 1 or 2 a single one.
      const board=window.board={gateway:1,state:1,magic:0x4c444643,frozen:false,route:0};
      const seal=body=>body+crc(body)+String.fromCharCode(10);
      const reply=line=>{ if(!session) return;
        for(const b of enc.encode(line)) mem[0x480+upPut++%32768]=b; put(20,upPut); };
      const peers={};
      for(const r of [1,2]) { peers[r]=new BenchSim(line=>{
          if(board.route&&board.route!==r) return;
          if(line[0]==='G') line=seal(line.slice(0,11)+'0'+board.route+line.slice(13,39));
          else if(!board.route&&r===2) line=seal('T'+line.slice(1,99));
          reply(line); },r);
        peers[r].onFrame=f=>{ if(!session||f.dropped||(board.route&&board.route!==r)) return;
          const at=0x8480+(traces++%256)*76; put(at,f.us); put(at+4,f.id);
          put(at+8,f.data.length|(f.brs?256:0)|(f.src===1||f.id===0x60?512:0)|(r===2?1024:0));
          mem.fill(0,at+12,at+76); mem.set(f.data,at+12); put(28,traces); }; }
      let seen=0;
      const service=()=>{
        put(0,board.magic); put(4,2); put(8,(board.gateway?1:5)|(board.route<<8)|(board.gateway<<16));
        put(12,board.state); if(!board.frozen) put(32,get(32)+1);
        const open=get(64);
        if(open!==seen){ seen=open; session=open; upPut=take=traces=0; put(20,0); put(24,0); put(28,0); put(16,session); }
        while(session&&take<get(72)){ const b=mem[0x80+take++%1024]; if(b) text+=String.fromCharCode(b);
          if(b===10){ if(text[0]==='D') peers[2].send(seal('C'+text.slice(1,41)));
            else peers[board.route||1].send(text);
            text=''; } }
        put(24,take);
      };
      setInterval(()=>{ if(!board.frozen) for(const r of [1,2]) peers[r].step(10); service(); },10);
      board.usb=()=>board.device=new FakeStlink({stuck:board.stuck&&!(board.stuck=false),reachable:()=>!board.off, waitEvery:11,
        read:async(a,n)=>{service(); if(a>=0x58000000) return new Uint8Array(n).fill(255);
          if(a<0x38000000||a>=0x40000000) return new Uint8Array(n); return mem.slice(a-0x38000000,a-0x38000000+n);},
        write:async(a,b)=>{mem.set(b,a-0x38000000);}});
      Object.defineProperty(navigator,'usb',{value:{requestDevice:async({filters})=>{
        if(!filters.some(f=>f.vendorId===0x483&&f.productId===0x3748)) throw Error('filter');
        if(board.busy) throw new DOMException('Access denied.','SecurityError');
        return board.usb(); }}});
    }''')

    def refused(change, text, undo):
        page.evaluate(change)
        element('swd').click()
        expect(element('modalBody')).to_contain_text(text, timeout=8000)
        element('close').click()
        page.evaluate(undo)

    refused('board.off=true', 'SWD ile ulaşılamadı', 'board.off=false')
    refused('board.busy=true', 'STM32CubeProgrammer', 'board.busy=false')
    if 'Linux' in page.evaluate('navigator.userAgent'):
        page.evaluate('board.busy=true')
        element('swd').click()
        rule = (ROOT / 'linux/70-stlink.rules').read_text().splitlines()[-1]
        expect(element('udev')).to_contain_text(rule)
        element('close').click()
        page.evaluate('board.busy=false')
    # A program that died during a transfer left the probe waiting.
    page.evaluate('board.stuck=true')
    element('swd').click()
    expect(element('footerMode')).to_contain_text('ST-LINK · N01')
    element('port').click()
    element('lab').click()
    element('resetNet').click()
    refused('board.gateway=0', 'N05 kartına bağlı', 'board.gateway=1')
    refused('board.gateway=0;board.state=3', 'N05 saat hatası', 'board.gateway=1;board.state=1')
    refused('board.magic=0', 'Güncel N01.hex', 'board.magic=0x4c444643')
    refused('board.state=5', 'Bus-Off', 'board.state=1')
    refused('board.frozen=true', 'işlemcisi çalışmıyor', 'board.frozen=false')
    # Failed attempts leave the simulation usable.
    expect(element('lab')).to_contain_text('Simülasyon')
    element('swd').click()
    expect(element('footerMode')).to_contain_text('ST-LINK · N01 · V2J37 · SWD')
    expect(element('route')).to_have_value('0')
    expect(element('online')).to_have_text('FDCAN1 40/40 · FDCAN2 40/40')
    expect(element('swd')).to_be_hidden()
    expect(page.locator('.trace th').nth(1)).to_have_text('CAN ID [hex]')
    expect(element('traceMode')).to_contain_text('Gerçek CAN hattı')
    for src, dst, rate, rate2 in [('1', '3', '2', '5'), ('3', '5', '8', '2')]:
        element('src').select_option(src)
        element('dst').select_option(dst)
        page.locator(f'[name="rate"][value="{rate}"]').click(force=True)
        page.locator(f'[name="rate2"][value="{rate2}"]').click(force=True)
        element('count').fill('30')
        element('interval').fill('2000')
        element('start').click()
        expect(element('phase')).to_have_text('Tamamlandı', timeout=9000)
        for route in '12':
            expect(element('rx' + route)).to_have_text('30')
            expect(element('loss' + route)).to_have_text('0')
        element('filter').select_option('data')
        expect(element('traceCount')).to_have_text('1–50 / 60')
        row = page.locator('#traceRows tr').first
        expect(row).to_contain_text('N0' + src)
        expect(row).to_contain_text('N0' + dst)
    # The same boards with one bus at a time.
    for route in '21':
        element('route').select_option(route)
        expect(element('online')).to_have_text('40 / 40 aktif')
        element('start').click()
        expect(element('phase')).to_have_text('Tamamlandı', timeout=9000)
        expect(element('rx' + route)).to_have_text('30')
    row.click()
    expect(element('modalBody')).to_contain_text('gerçek CAN hattında')
    element('close').click()
    element('past').click()
    expect(page.locator('#historyRows tr').first).to_contain_text('ST-LINK')
    element('home').click()
    element('port').click()
    expect(element('footerMode')).to_contain_text('Seri port kapalı')
    # A board with single-channel firmware offers only its own bus.
    page.evaluate('board.route=2')
    element('swd').click()
    expect(element('route')).to_have_value('2')
    expect(element('online')).to_have_text('40 / 40 aktif')
    expect(page.locator('#route option[value="0"]')).to_be_disabled()
    element('start').click()
    expect(element('phase')).to_have_text('Tamamlandı', timeout=9000)
    element('port').click()
    expect(element('footerMode')).to_contain_text('Seri port kapalı')
    page.evaluate('board.route=0')
    element('swd').click()
    expect(element('online')).to_have_text('FDCAN1 40/40 · FDCAN2 40/40')
    element('count').fill('5000')
    element('start').click()
    expect(element('phase')).to_have_text('Çalışıyor')
    page.evaluate('board.device.unplug()')
    expect(element('phase')).to_have_text('Doğrulanamadı')
    expect(element('start')).to_be_disabled()
    element('swd').click()
    expect(element('footerMode')).to_contain_text('ST-LINK · N01')
    assert page.evaluate('FakeStlink.violation') is None, page.evaluate('FakeStlink.violation')
    assert not errors, errors
    print('PASS ST-LINK: refusals explained, live bus trace, 2 and 8 Mbit/s runs, unplug and reconnect')


def check_unverified_port(page):
    # The device emits valid statuses but never echoes the current nonce.
    # A one-way serial path must not result in any CAN command.
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.evaluate("""() => {
      const sent=window.sent=[],enc=new TextEncoder(),dec=new TextDecoder();
      let timer,rx;
      const port={
        open:async()=>{
          port.readable=new ReadableStream({start(c){rx=c}});
          const other=new BenchSim(line=>rx.enqueue(enc.encode(line)));
          port.writable=new WritableStream({write(b){
            const q=dec.decode(b);
            sent.push(q);
            const wrong=q.slice(1,9)==='00000000'?'00000001':'00000000';
            other.send(gatewayQuery(wrong));
          }});
          timer=setInterval(()=>other.step(50),50);
        },
        close:async()=>clearInterval(timer)
      };
      Object.defineProperty(navigator,'serial',{value:{requestPort:async()=>port}});
    }""")
    page.locator('#port').click()
    expect(page.locator('#lab')).to_contain_text('Sorgulanıyor')
    expect(page.locator('#start')).to_be_disabled()
    expect(page.locator('#online')).to_have_text('0 / 40 aktif')
    expect(page.locator('#footerMode')).to_contain_text('Seri port kapalı',timeout=6000)
    expect(page.locator('#start')).to_be_disabled()
    sent=page.evaluate('window.sent')
    assert len(sent) in (1,2) and all(q.startswith('Q') for q in sent), sent
    assert not errors,errors
    print('PASS wrong UART4 nonce with valid status stream: controls locked, no CAN commands')


def check_instruments(page):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    element = lambda name: page.locator('#' + name)
    element('route').select_option('1')
    expect(element('start')).to_be_enabled()
    element('addressBook').click()
    expect(element('getInventory')).to_be_disabled()
    element('close').click()
    element('shuffle').click()
    src, dst = (element(i).input_value() for i in ['src', 'dst'])
    assert (src, dst) != ('1', '40') and src != dst
    element('nextBytes').click()
    expect(element('pageBytes')).to_have_text('9–16 / 64 B')
    element('len').select_option('8')
    element('randomBytes').click()
    expect(element('hexCount')).to_have_text('8 / 8 B')
    element('payload').fill('A5 0Q')
    expect(element('start')).to_be_disabled()
    element('payload').fill('DE AD')
    expect(element('start')).to_be_disabled()
    expected = 'DE AD BE EF 01 23 45 67'
    element('payload').fill('0xde, adbeef 01234567')
    element('count').fill('68')
    expect(element('payload')).to_have_value(expected)
    element('start').click()
    expect(element('packets')).to_have_attribute('aria-pressed', 'true')
    expect(element('phase')).to_have_text('Tamamlandı')
    expect(element('rx1')).to_have_text('68')
    expect(element('traceMode')).to_contain_text('Test sonu')
    expect(element('traceCount')).to_have_text('1–50 / 68')
    element('next').click()
    expect(page.locator('#traceRows tr')).to_have_count(18)
    element('previous').click()
    element('query').fill('N' + src.zfill(2))
    first = page.locator('#traceRows tr').first
    expect(first.locator('td').nth(9)).to_have_text(expected)
    first.click()
    expect(element('modalBody').locator('pre')).to_have_text(expected)
    element('close').click()
    with page.expect_download() as pending:
        element('downloadTrace').click()
    with open(pending.value.path(), encoding='utf-8-sig') as fd:
        rows = list(csv.DictReader(fd, delimiter=';'))
    assert len(rows) == 68
    for seq, row in enumerate(rows):
        assert int(row['CAN ID [hex]'], 16) & 0xFFFFF == seq
        assert row['Kaynak'] == 'N' + src.zfill(2) and row['Hedef'] == 'N' + dst.zfill(2)
        assert row['Veri [hex]'] == expected and row['DLC'] == '8' and row['BRS'] == 'Açık'
    with page.expect_download() as pending:
        element('export').click()
    with open(pending.value.path(), encoding='utf-8-sig') as fd:
        assert next(csv.DictReader(fd, delimiter=';'))['Özel veri HEX'] == expected
    # A second test must not inherit payload rows from the first one.
    element('count').fill('1')
    element('start').click()
    expect(element('phase')).to_have_text('Tamamlandı')
    expect(element('traceCount')).to_have_text('1–1 / 1')
    element('freeze').click()
    expect(element('traceMode')).to_contain_text('Canlı')
    element('freeze').click()
    expect(element('traceMode')).to_contain_text('Donduruldu')
    element('node1').click()
    element('toggleNode').click()
    element('scan').click()
    expect(element('scan')).to_be_enabled()
    expect(element('online')).to_have_text('0 / 40 aktif')
    expect(page.locator('#log li').first).to_contain_text('0 / 40 düğüm aktif')
    element('node1').click()
    element('toggleNode').click()
    expect(element('online')).to_have_text('40 / 40 aktif')
    page.evaluate('lanes[0].sim.errors(8,255,0,true)')
    expect(element('online')).to_have_text('39 / 40 aktif')
    expect(element('start')).to_be_disabled()
    expect(element('alert')).to_contain_text('N08 · Bus-off')
    assert not errors, errors
    print('PASS random pair, manual HEX, trace bytes, exports, rescan and Bus-Off indicators')


if __name__ == '__main__':
    # Name one or more of these to run only them.
    checks = {'single': exercise, 'instruments': check_instruments, 'unverified': check_unverified_port,
              'stlink': check_stlink, 'both': check_both}
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        app = Path(tmp) / 'panel.html'
        subprocess.run([sys.executable, ROOT / 'tools/bundle.py', app], check=True)
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=tmp))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        browser = pw.chromium.launch(executable_path=shutil.which('chromium'))
        try:
            for name, check in checks.items():
                if len(sys.argv) > 1 and name not in sys.argv[1:]:
                    continue
                page = browser.new_page(viewport={'width':1440,'height':920})
                page.set_default_timeout(9000)
                page.goto(f'http://127.0.0.1:{server.server_port}/panel.html')
                check(page)
            # The released panel is opened from disk. WebUSB must exist there.
            local = browser.new_page()
            local.goto(app.as_uri())
            assert local.evaluate('isSecureContext && navigator.usb.getDevices().then(d => d.length === 0)')
            print('PASS WebUSB is available to the panel opened as a local file')
        finally:
            browser.close()
            server.shutdown()
            server.server_close()
