"""Exercise the panel coordinator against networks of booted Cortex-M7 images.

The UART ISR, HAL, gateway, peers and JS state machine run as built. Fake
peripherals supply the UART bytes and transfer CAN message RAM on TXBAR.
There is no electrical, interrupt-latency or bus-arbitration model.
"""
import argparse
import json
from pathlib import Path
import subprocess
from unicorn import UC_HOOK_MEM_WRITE

from test_firmware_boot import FLASH, UART, boot
from build_firmware import ROOT

# A tiny transport for the actual panel code. Do not synthesize commands or
# assess firmware replies using a second implementation of the wire protocol.
DRIVER = """
if (!globalThis.crypto) globalThis.crypto = require('node:crypto').webcrypto;
const assert = require('node:assert/strict');
const outbound = [], nonce = '128A45C0';
const count = Number(process.argv[1]);
const manager = new Coordinator(line => outbound.push(line), () => {}, () => {}, count);
const ready = new Set(), stopped = new Set();
let gateway;
require('node:readline').createInterface({input:process.stdin}).on('line', input=>{
  const {now, lines, start, query, scan} = JSON.parse(input);
  for (const line of lines) {
    if (line.startsWith('G')) {
      gateway = gatewayResponse(line,nonce);
      assert.equal(gateway.id,1);
    } else {
      manager.ingest(line);
      const status = statusLine(line);
      if (status.run === manager.cfg?.run) {
        if (status.state === 1) ready.add(status.id);
        if (status.state === 4) stopped.add(status.id);
      }
    }
  }
  assert.equal(manager.bad,0);
  manager.tick(now);
  if (query) outbound.push(gatewayQuery(nonce));
  if (scan) {
    assert.equal(gateway.route,scan);
    outbound.push(request(OP.SCAN));
  }
  if (start) {
    assert.equal(manager.nodes.get(1).uid, gateway.uid);
    assert.equal(manager.nodes.size, count);
    ready.clear();
    stopped.clear();
    manager.start(start);
  }
  if (manager.phase === 'running') assert.equal(ready.size,count);
  if (manager.phase === 'complete') assert.equal(stopped.size,count);
  console.log(JSON.stringify({commands:outbound.splice(0), result:manager.result}));
});
"""
TIMER = 0x40000024
ACK = 3 << 21


def connect_can(board, network, traffic):
    """Emulate immediate successful TX and one ordered RX FIFO."""
    ram = 0x4000AC00 + (board.can - 0x4000A000) // 0x400 * 0x1400
    board.write(board.can + 0xC4, 8)  # Txfqs, 8 free slots

    def transmit(cpu, access, addr, size, value, ctx):
        assert value == 1  # TX FIFO slot 0
        data = bytes(cpu.mem_read(ram + 0xD80, 72))
        board.write(board.can + 0xD8, 1)  # TXBTO, successful transmission
        for partner in network:
            if partner is board:
                continue
            if data[6] & 0x10:  # BRS requires matching data-phase timing on the entire bus
                assert board.read(board.can + 0x0C) == partner.read(partner.can + 0x0C)
            count = partner.read(partner.can + 0xA4)
            assert count < 48
            partner.cpu.mem_write(ram + count*72, data)
            partner.write(partner.can + 0xA4, count + 1)
        traffic.append((board, data))

    def acknowledge(*_):
        count = board.read(board.can + 0xA4)
        assert count > 0
        if count > 1:
            board.cpu.mem_write(ram, bytes(board.cpu.mem_read(ram+72, (count-1)*72)))
        board.write(board.can + 0xA4, count-1)

    for offset, fn in [(0xD0, transmit), (0xA8, acknowledge)]:
        board.cpu.hook_add(UC_HOOK_MEM_WRITE, fn, begin=board.can+offset, end=board.can+offset+3)


def exercise(folder, route, count):
    network = [boot(folder / f'FDCAN{route}/N{i:02d}.hex', i, route) for i in range(1, count+1)]
    gateway = network[0]
    traffic = []
    for board in network:
        connect_can(board, network, traffic)
    irq = gateway.read(FLASH + 4*68)
    now = 0

    def read_uart():
        data = bytearray()
        gateway.write(UART + 0x1C, ACK | 0x80)  # TXE
        while gateway.read(UART) & 0x80:
            gateway.call(irq)
            data.append(gateway.read(UART + 0x28))
            assert len(data) <= 8192
        return data.decode('ascii').splitlines(keepends=True)

    def poll():
        for board in (*network, gateway):
            board.write(TIMER, now * 1000)
            board.call(board.poll)

    def tick(**action):
        nonlocal now
        now += 25
        poll()
        request = {'now': now, 'lines': read_uart(), **action}
        print(json.dumps(request), file=panel.stdin, flush=True)
        reply = json.loads(panel.stdout.readline())
        for line in reply['commands']:
            gateway.write(UART + 0x1C, ACK | 0x20)  # RXNE
            for byte in line.encode('ascii'):
                gateway.write(UART + 0x24, byte)
                gateway.call(irq)
            poll()
        return reply['result']

    source = (ROOT / 'panel/controller.js').read_text(encoding='utf-8') + '\n' + DRIVER
    with subprocess.Popen(['node', '-e', source, str(count)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as panel:
        try:
            tick(query=True)
            tick(scan=route)
            for _ in range(21):  # every device has a slot in the 500 ms reporting window
                tick()
            pairs = [(1, 2), (2, 1)] if count == 2 else [(1, 40), (40, 1), (17, 32)]
            for rate in ([2, 5, 8] if route == 1 else [2, 5]):
                for src, dst in pairs:
                    traffic.clear()
                    payload = [(i * 31 + rate + src) % 256 for i in range(64)]
                    tick(start=dict(route=route, src=src, dst=dst, rate=rate, pattern=4, len=64,
                                    payload=payload, count=3, interval=25000))
                    for _ in range(150):
                        result = tick()
                        if result:
                            break
                    assert result and not result['issue'], result
                    assert result['tx'] == result['rx'] == 3
                    assert result['lost'] == result['corrupt'] == result['duplicate'] == 0
                    controls = [d[8] for _, d in traffic if int.from_bytes(d[:4], 'little') == 0x40000060]
                    assert controls[:10] == [7]*8 + [2, 3] and 5 in controls and controls[-1] == 4
                    frames = [(board, d) for board, d in traffic if d[6] & 0x10]
                    assert len(frames) == 3
                    for seq, (board, data) in enumerate(frames):
                        assert board is network[src-1]
                        assert data[8:] == bytes(payload)
                        expected = 0x50000000 | ((result['run'] & 255) << 20) | seq
                        assert int.from_bytes(data[:4], 'little') == expected
                    print(f'PASS FDCAN{route} {rate} Mbit/s N{src:02d} -> N{dst:02d}, '
                          f'3 x 64 bytes, {count} READY + STOPPED', flush=True)
        finally:
            panel.stdin.close()
            panel.wait(timeout=5)
    assert panel.returncode == 0


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run this validation without -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--full', action='store_true', help='boot all 40 images per profile')
    args = parser.parse_args()
    for route in [1, 2]:
        exercise(args.folder, route, 40 if args.full else 2)
