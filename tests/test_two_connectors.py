"""Move the cable between both connectors of booted FDCAN1-2 HEX images.

The panel's coordinator and ST-LINK driver run unmodified. An open connector
gives no ACK and drives the transmitter into Bus-Off, as an unterminated
stub can. Electrical behaviour and real recovery times are not modelled.
"""
import argparse
import json
from pathlib import Path
import subprocess
from unicorn import UC_HOOK_MEM_WRITE

from test_firmware_boot import boot
from test_firmware_link import TIMER
from build_firmware import ROOT

DRIVER = """
if (!globalThis.crypto) globalThis.crypto = require('node:crypto').webcrypto;
const assert = require('node:assert/strict');
const FakeStlink = require(process.argv[1]), count = 3;
const inbox = []; let now = 0;
require('node:readline').createInterface({input:process.stdin}).on('line', l=>inbox.shift()(JSON.parse(l)));
const ask = m=>new Promise(d=>{inbox.push(d); console.log(JSON.stringify(m));}).then(r=>{now=r.now; return r;});
(async()=>{
  const port = new StlinkPort(new FakeStlink({
    read: async (a,n)=>Uint8Array.from(Buffer.from((await ask({read:[a,n]})).data,'hex')),
    write: async (a,b)=>{await ask({write:[a,Buffer.from(b).toString('hex')]});}}));
  await port.open();
  const writer = port.writable.getWriter(), reader = port.readable.getReader();
  const m = new Coordinator(l=>writer.write(new TextEncoder().encode(l)),()=>{},()=>{},count);
  let text='';
  (async()=>{ for(;;){ const {done,value}=await reader.read(); if(done) return;
    text+=new TextDecoder().decode(value); let k;
    while((k=text.indexOf('\\n'))>=0){ m.ingest(text.slice(0,k)); text=text.slice(k+1); } } })();
  const wait = async ms=>{ const end=now+ms; while(now<end){ assert(!port.reason,port.reason); await pause(1); m.tick(now);} };
  const until = async (ok,what)=>{ const end=now+9000; while(!ok()){ assert(now<end,'timeout: '+what); await wait(5);} };
  const scan = async route=>{ m.nodes.clear(); m.clear(); m.phase='idle'; m.send(request(OP.SCAN,{route})); await wait(900); };
  const join = async route=>{ for(let i=0;i<4;++i){ await scan(route); if(!m.check({route},true)) return; }
    assert.fail('no network on route '+route+': '+m.check({route},true)); };
  const run = async (route,rate,src,dst)=>{
    m.start({route,rate,src,dst,len:64,pattern:3,count:10,interval:5000});
    await until(()=>m.result,'result');
    const r=m.result; assert.equal(r.issue,''); assert.equal(r.tx,10); assert.equal(r.rx,10);
    console.error(`PASS FDCAN${route} ${rate} Mbit/s N${src} -> N${dst}`); };
  const cable = c=>ask({cable:c});

  await cable(1); await join(1);
  for (const r of [2,5,8]) await run(1,r,1,3);
  await run(1,8,2,1);
  await cable(0); await wait(3000);
  await scan(1); assert.match(m.check({route:1}),/N02 yanıt/);
  await cable(2); await join(2);
  console.error('PASS live move to FDCAN2 after Bus-Off, no reset or reflash');
  for (const r of [2,5]) await run(2,r,3,1);
  assert.throws(()=>m.start({route:2,rate:8,src:1,dst:2,len:64,pattern:3,count:1,interval:5000}));
  // Pulled during a test. The result must be a failure, never a silent pass.
  m.start({route:2,rate:5,src:2,dst:3,len:64,pattern:3,count:500,interval:5000});
  await until(()=>m.sample.tx>10,'running'); await cable(0);
  await until(()=>m.result,'failure'); assert.notEqual(m.result.issue,'');
  await wait(3500);
  await cable(1); await join(1); await run(1,2,1,2);
  console.error('PASS cable pulled during a test, reported, next connector works');
  await ask({power:2}); await wait(300); await join(1); await run(1,5,2,3);
  await cable(0); await ask({power:3}); await cable(2); await join(2); await run(2,5,1,3);
  console.error('PASS boards power-cycled while moving the cable');
  assert.equal(m.bad,0); assert.equal(FakeStlink.violation,undefined);
  await ask({end:true}); process.exit(0);
})().catch(e=>{console.error(e); process.exit(1);});
"""


class Wiring:
    plugged = 0

    def __init__(self):
        self.boards = []

    def attach(self, board, index):
        for route in (1, 2):
            self.port(board, route, index)

    def port(self, board, route, index):
        can, ram = 0x4000A000 + (route-1) * 0x400, 0x4000AC00 + (route-1) * 0x1400
        board.write(can + 0xC4, 8)

        def transmit(*_):
            data = bytes(board.cpu.mem_read(ram + 0xD80, 72))
            if board.read(can + 0x18) & 1:  # INIT
                return
            if self.plugged != route:
                board.write(can + 0xCC, 1)              # stays pending
                board.write(can + 0xD8, 0)
                board.write(can + 0x44, 0x80)           # Bus-Off
                board.write(can + 0x18, board.read(can + 0x18) | 1)
                return
            board.write(can + 0xCC, 0)
            board.write(can + 0xD8, 1)
            for peer in self.boards:
                if peer is board or peer.read(can + 0x18) & 1:
                    continue
                if data[6] & 0x10:
                    assert board.read(can + 0x0C) == peer.read(can + 0x0C), 'data rate mismatch'
                n = peer.read(can + 0xA4)
                assert n < 48
                peer.cpu.mem_write(ram + n * 72, data)
                peer.write(can + 0xA4, n + 1)

        def acknowledge(*_):
            n = board.read(can + 0xA4)
            board.cpu.mem_write(ram, bytes(board.cpu.mem_read(ram + 72, 47 * 72)))
            board.write(can + 0xA4, n - 1)

        def control(cpu, access, addr, size, value, ctx):
            if not value & 1:
                board.write(can + 0x44, 0)  # recovery sequence complete

        for offset, fn in [(0xD0, transmit), (0xA8, acknowledge), (0x18, control),
                           (0xD4, lambda *_: board.write(can + 0xCC, 0))]:
            board.cpu.hook_add(UC_HOOK_MEM_WRITE, fn, begin=can + offset, end=can + offset + 3)


def main(folder):
    wiring = Wiring()

    def start(i):
        board = boot(folder / f'FDCAN1-2/N{i:02d}.hex', i, 0)
        wiring.attach(board, i)
        return board

    wiring.boards = [start(i) for i in (1, 2, 3)]
    now = 0
    source = '\n'.join((ROOT / f'panel/{n}.js').read_text(encoding='utf-8')
                       for n in ('controller', 'stlink')) + DRIVER
    with subprocess.Popen(['node', '-e', source, str(ROOT / 'tests/fake_stlink.js')],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as panel:
        for line in panel.stdout:
            request = json.loads(line)
            now += 1000
            if 'cable' in request:
                wiring.plugged = request['cable']
            if 'power' in request:
                wiring.boards[request['power'] - 1] = start(request['power'])
            for board in (*wiring.boards, wiring.boards[0]):
                board.write(TIMER, now)
                board.call(board.poll)
                assert board.read(0x38000000 + 12) == 1, 'board latched a fault'
            reply = {'now': now / 1000}
            if 'read' in request:
                reply['data'] = bytes(wiring.boards[0].cpu.mem_read(*request['read'])).hex()
            elif 'write' in request:
                address, data = request['write']
                wiring.boards[0].cpu.mem_write(address, bytes.fromhex(data))
            print(json.dumps(reply), file=panel.stdin, flush=True)
        panel.wait(timeout=5)
    assert panel.returncode == 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    main(parser.parse_args().folder)
