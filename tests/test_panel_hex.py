"""The released panel in Chromium against emulated boards running the released HEX.

Every USB transfer of the page goes through the strict ST-LINK/V2 model into
the memory of N01. Only the probe, the wires and the CAN controllers are fakes.
"""
import argparse
from pathlib import Path
import re
import shutil
import time
from playwright.sync_api import sync_playwright, expect

from test_both_channels import Network, Pins, ROOT


def main(folder, panel, part):
    network = Network(folder, 3)
    boards, start = network.wiring.boards, time.monotonic()
    probe = 0  # The board that carries the ST-LINK.
    pins = Pins()

    def step():
        network.step(int((time.monotonic() - start) * 1e6))

    def read(address, length):
        step()
        if address >= 0x58000000:
            return list(pins.read(boards[probe], address).to_bytes(4, 'little'))
        return list(boards[probe].cpu.mem_read(address, length))

    def write(address, data):
        step()
        if address >= 0x58000000:
            pins.write(boards[probe], address, int.from_bytes(bytes(data), 'little'))
        else:
            boards[probe].cpu.mem_write(address, bytes(data))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which('chromium'))
        page = browser.new_page(viewport={'width': 1440, 'height': 920})
        page.set_default_timeout(15000)
        expect.set_options(timeout=15000)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.expose_function('boardRead', read)
        page.expose_function('boardWrite', write)
        page.goto(panel.resolve().as_uri())
        page.add_script_tag(path=ROOT / 'tests/fake_stlink.js')
        page.evaluate("""() => {
          const usb = () => new FakeStlink({waitEvery: 13,
            read: async (a, n) => Uint8Array.from(await boardRead(a, n)),
            write: (a, b) => boardWrite(a, [...b])});
          Object.defineProperty(navigator, 'usb', {value: {requestDevice: async () => usb()}});
        }""")
        at = lambda name: page.locator('#' + name)

        def start_test(src, dst, rate1, rate2, size, count=40):
            at('src').select_option(str(src))
            at('dst').select_option(str(dst))
            for name, rate in (('rate', rate1), ('rate2', rate2)):
                if rate:
                    page.locator(f'[name="{name}"][value="{rate}"]').click(force=True)
            at('len').select_option(str(size))
            at('pattern').select_option('3')
            at('count').fill(str(count))
            at('interval').fill('10000')
            at('start').click()

        network.wiring.plugged = (1, 2)
        at('lab').click()
        at('size').fill('3')
        at('applyLab').click()
        at('swd').click()
        expect(at('footerMode')).to_contain_text('ST-LINK · N01')
        expect(at('route')).to_have_value('0')
        expect(at('online')).to_have_text('FDCAN1 3/3 · FDCAN2 3/3')
        if part == 'runs':
            for src, dst, a, b, size in [(1, 3, 8, 5, 64), (3, 2, 2, 5, 12), (2, 1, 5, 2, 1)]:
                start_test(src, dst, a, b, size)
                expect(at('phase')).to_have_text('Tamamlandı')
                for route in '12':
                    expect(at('phase' + route)).to_have_text('Tamamlandı')
                    expect(at('tx' + route)).to_have_text('40')
                    expect(at('rx' + route)).to_have_text('40')
                    expect(at('loss' + route)).to_have_text('0')
                print(f'PASS one click, FDCAN1 {a} + FDCAN2 {b} Mbit/s, N{src} -> N{dst}, {size} bytes, 40 / 40 twice')
            for route in '12':
                at('query').fill('FDCAN' + route)
                expect(at('traceRows').locator('tr.data').first).to_contain_text('FDCAN' + route)
            at('query').fill('')

            # FDCAN2 has no cable: both are selected, FDCAN1 is not disturbed.
            network.wiring.plugged = (1,)
            at('defaults').click()
            expect(at('online')).to_have_text(re.compile('FDCAN1 3/3 · FDCAN2 [01]/3'))
            expect(at('alert')).to_contain_text('FDCAN2')
            expect(at('busOff2')).to_have_text('Evet')
            start_test(1, 2, 8, 5, 64, 100)
            expect(at('phase')).to_have_text('Kısmen tamamlandı')
            expect(at('rx1')).to_have_text('100')
            expect(at('loss1')).to_have_text('0')
            expect(at('phase2')).to_have_text('Başlatılmadı')
            print('PASS FDCAN2 unplugged and Bus-Off, FDCAN1 100 / 100')
            network.wiring.plugged = (1, 2)
            at('scan').click()
            expect(at('online')).to_have_text('FDCAN1 3/3 · FDCAN2 3/3')

            # The cable is pulled while both are sending.
            start_test(1, 3, 5, 5, 64, 600)
            expect(at('phase2')).to_have_text('Çalışıyor')
            page.wait_for_timeout(1000)
            network.wiring.plugged = (1,)
            expect(at('phase2')).to_have_text('Doğrulanamadı')
            expect(at('phase1')).to_have_text('Çalışıyor')
            expect(at('phase1')).to_have_text('Tamamlandı')
            expect(at('rx1')).to_have_text('600')
            expect(at('phase')).to_have_text('Kısmen tamamlandı')
            network.wiring.plugged = (1, 2)
            page.wait_for_timeout(1500)
            at('scan').click()
            expect(at('online')).to_have_text('FDCAN1 3/3 · FDCAN2 3/3')
            start_test(2, 3, 8, 5, 48)
            expect(at('phase')).to_have_text('Tamamlandı')
            print('PASS FDCAN2 pulled while sending, FDCAN1 600 / 600, then both again after one scan')

            # One bus on purpose.
            for route, a, b in (('1', 8, None), ('2', None, 5)):
                at('route').select_option(route)
                expect(at('online')).to_have_text('3 / 3 aktif')
                start_test(1, 2, a, b, 32)
                expect(at('rx' + route)).to_have_text('40')
                expect(at('phase')).to_have_text('Tamamlandı')
                expect(at('lane' + ('2' if route == '1' else '1'))).to_be_hidden()
            print('PASS each bus alone')
        else:
            # The panel names the part to check. ST-LINK then moves to N02.
            for fault, plugged, rx, first, tested, second in [
                    ('deaf', (1, 2), 'bus', 'hiçbir kart duymuyor (TEC 128)', 'hiçbir kart onaylamıyor (TEC 128',
                     'N01’den hiçbir şey duymadı'),
                    ('stuck', (1, 2), 'low', 'hiç gönderemiyor (TEC 0)', 'hattı sürekli dolu gösteriyor',
                     'hattı sürekli dolu gösteriyor'),
                    ('stuck', (1, 2), 'open', 'hiç gönderemiyor (TEC 0)', 'alıcı ucu (PD0) boşta',
                     'alıcı ucu (PD0) boşta'),
                    ('stuck', (1, 2), 'bus', 'hiç gönderemiyor (TEC 0)', 'Sorun yazılımda olabilir',
                     'N01’den hiçbir şey duymadı'),
                    ('mute', (1, 2), 'bus', 'bir kart N01’i duyuyor', 'mesajı hatta onaylandı',
                     'N01’i duyuyor ama cevabını kimse'),
                    (None, (2,), 'bus', 'kendi gönderdiği sinyali okuyamıyor', 'Bus-Off', 'Bus-Off')]:
                at('route').select_option('1')
                network.wiring.fault, network.wiring.plugged, pins.rx[1] = fault, plugged, rx
                for i in range(3):  # power-cycled with the fault present
                    if i:
                        boards[i] = network.start(i + 1)
                boards[0].write(0x4000A0D8, 0)
                at('scan').click()
                expect(at('alert')).to_contain_text('yanıt vermiyor' if fault else 'Hat hatası')
                expect(at('alert')).to_contain_text(first)
                if fault:
                    expect(at('tec1')).to_have_text('128 / 0' if fault == 'deaf' else '0 / 0')
                else:
                    expect(at('busOff1')).to_have_text('Evet')
                at('probe').click()
                expect(at('probeText')).to_contain_text('Tanı kodu: 1-')
                expect(at('probeText')).to_contain_text(tested)
                expect(at('probeText')).not_to_contain_text('FDCAN2')
                assert not boards[0].read(0x58020C0C) & 3, 'pull left on'
                at('close').click()
                at('port').click()
                expect(at('footerMode')).to_contain_text('Seri port kapalı')
                expect(at('probe')).to_be_hidden()
                if not fault:
                    # N02 once heard N01 and now answers into its open cable.
                    network.wiring.plugged = (1, 2)
                    network.wiring.link(boards[1])
                    network.wiring.plugged = (2,)
                probe = 1
                at('swd').click()
                expect(at('linkError')).to_contain_text('ST-LINK N02 kartına bağlı')
                expect(at('linkError')).to_contain_text('N02 yazılımı ve kristali çalışıyor')
                expect(at('linkError')).to_contain_text(
                    'FDCAN1: ' + second if second[0] in 'NB' else second)
                at('close').click()
                probe = 0
                network.wiring.fault, network.wiring.plugged, pins.rx[1] = None, (1, 2), 'bus'
                boards[1] = network.start(2)
                at('swd').click()
                expect(at('online')).to_have_text('FDCAN1 3/3 · FDCAN2 3/3')
                print(f'PASS fault {fault or "open cable"}, RX {rx}: explained on N01 and on N02, repaired')
            at('probe').click()
            expect(at('probeText')).to_contain_text('FDCAN2: N01’in mesajı hatta onaylandı')
            at('close').click()
            pins.stb[1] = 1
            at('probe').click()
            expect(at('probeText')).to_contain_text('STB ucu 0’a inmiyor')
            at('close').click()
            pins.stb[1] = 0
            start_test(1, 2, 8, 5, 64)
            expect(at('phase')).to_have_text('Tamamlandı')
            print('PASS line test of a healthy board and of a held STB pin, then a run')
            # A board without a working crystal never opens its CAN port.
            at('port').click()
            probe, state = 1, boards[1].read(0x3800000C)
            assert state == 1
            real = boards[1].cpu.mem_read
            boards[1].cpu.mem_read = lambda a, n: (real(a, 12) + b'\x03\0\0\0' + real(a + 16, n - 16)
                                                   if a == 0x38000000 else real(a, n))
            at('swd').click()
            expect(at('linkError')).to_contain_text('N02 saat hatası. 20 MHz kristali')
            print('PASS crystal fault of N02 reported through ST-LINK')
        assert page.evaluate('FakeStlink.violation') is None, page.evaluate('FakeStlink.violation')
        assert not errors, errors
        browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--panel', type=Path, default=ROOT / 'CAN-FD-Lab-v3.html')
    parser.add_argument('--part', choices=('runs', 'faults'))
    args = parser.parse_args()
    for part in (args.part,) if args.part else ('runs', 'faults'):
        main(args.folder, args.panel, part)
