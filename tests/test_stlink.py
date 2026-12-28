"""Run panel/stlink.js and the coordinator against emulated STM32H753 HEX images.

USB requests go through a strict ST-LINK/V2 model into the SRAM4 of N01. Every
memory transfer advances the boards' clock, as polling does on hardware.
There is no real probe, SWD signal, USB driver or CAN wiring in this test.
"""
import argparse
import json
from pathlib import Path
import subprocess

from test_firmware_boot import UART, boot
from test_firmware_link import TIMER, connect_can
from build_firmware import ROOT

DRIVER = """
if (!globalThis.crypto) globalThis.crypto = require('node:crypto').webcrypto;
const assert = require('node:assert/strict');
const FakeStlink = require(process.argv[1]);
const {count, route, tests, waitEvery, version} = JSON.parse(process.argv[2]);
const inbox = [];
require('node:readline').createInterface({input:process.stdin}).on('line', l=>inbox.shift()(JSON.parse(l)));
let now = 0;
const ask = (m)=>new Promise(done=>{inbox.push(done); console.log(JSON.stringify(m));})
  .then(r=>{now=r.now; return r;});
(async()=>{
  const usb = new FakeStlink({waitEvery, version,
    read: async (a,n)=>Uint8Array.from(Buffer.from((await ask({read:[a,n]})).data,'hex')),
    write: async (a,b)=>{await ask({write:[a,Buffer.from(b).toString('hex')]});}});
  const port = new StlinkPort(usb), frames = [];
  port.onFrame = f=>frames.push(f);
  await port.open();
  const writer = port.writable.getWriter(), reader = port.readable.getReader();
  const send = line=>writer.write(new TextEncoder().encode(line));
  const manager = new Coordinator(send,()=>{},()=>{},count);
  const nonce='128A45C0'; let gateway, text='';
  (async()=>{ for(;;){ const {done,value}=await reader.read(); if(done) return;
    text+=new TextDecoder().decode(value);
    let k; while((k=text.indexOf('\\n'))>=0){ const line=text.slice(0,k); text=text.slice(k+1);
      if(line[0]==='G') gateway=gatewayResponse(line,nonce); else manager.ingest(line); } } })();
  const until = async (ok,what)=>{ const end=now+20000;
    while(!ok()){ assert(!port.reason,port.reason); assert(now<end,'timeout: '+what);
      await pause(1); manager.tick(now);} };
  send(gatewayQuery(nonce)); await until(()=>gateway,'gateway');
  assert.equal(gateway.route,route);
  send(request(OP.SCAN)); await until(()=>manager.nodes.size===count,'scan');
  for (const t of tests) {
    const payload = Array.from({length:t.len},(_,i)=>(i*31+t.rate+t.src)&255);
    frames.length=0; port.lost=0;
    await until(()=>!manager.check({route}),'fresh status');
    manager.start({route,pattern:4,payload,...t});
    await until(()=>manager.result,'result');
    const r=manager.result;
    assert.equal(r.issue,''); assert.equal(r.tx,t.count); assert.equal(r.rx,t.count);
    assert.equal(r.lost+r.corrupt+r.duplicate,0); assert.equal(manager.bad,0);
    await until(()=>frames.filter(f=>f.brs).length+port.lost>=t.count,'trace');
    // Every single data frame on the emulated bus reached the panel's trace.
    const data=frames.filter(f=>f.brs); assert.equal(port.lost,0); assert.equal(data.length,t.count);
    data.forEach((f,i)=>{ assert.equal(f.id,(0x10000000|((r.run&255)<<20)|i)>>>0);
      assert.deepEqual([...f.data],payload); assert.equal(f.sent,t.src===1);
      assert(i===0||f.us>data[i-1].us); });
    const ops=frames.filter(f=>f.id===0x60).map(f=>f.data[0]);
    assert(ops.includes(2)&&ops.includes(3)&&ops.at(-1)===4);
    assert(frames.some(f=>f.id===0x102));
    console.error(`PASS ST-LINK FDCAN${route} ${t.rate} Mbit/s N${t.src} -> N${t.dst}, `+
      `${t.count} x ${t.len} bytes verified by target and seen in trace, ${count} boards`);
  }
  await ask({power:'reset'});
  const end=Date.now()+3000; while(!port.reason&&Date.now()<end) await pause(5);
  assert.match(port.reason,/yeniden başladı/);
  await port.close();
  assert.equal(FakeStlink.violation,undefined);
  await ask({end:true}); process.exit(0);
})().catch(e=>{console.error(e); process.exit(1);});
"""


def exercise(folder, route, count, tests, step_us, wait_every, version):
    network = [boot(folder / f'FDCAN{route}/N{i:02d}.hex', i, route) for i in range(1, count + 1)]
    gateway, traffic = network[0], []
    for board in network:
        connect_can(board, network, traffic)
    now = 0
    source = '\n'.join((ROOT / f'panel/{n}.js').read_text(encoding='utf-8')
                       for n in ('controller', 'stlink')) + DRIVER
    options = dict(count=count, route=route, tests=tests, waitEvery=wait_every, version=version)
    with subprocess.Popen(['node', '-e', source, str(ROOT / 'tests/fake_stlink.js'), json.dumps(options)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as panel:
        for line in panel.stdout:
            request = json.loads(line)
            now += step_us
            for board in (*network, gateway):
                board.write(TIMER, now & 0xFFFFFFFF)
                board.call(board.poll)
            reply = {'now': now / 1000}
            if 'read' in request:
                reply['data'] = bytes(gateway.cpu.mem_read(*request['read'])).hex()
            elif 'write' in request:
                address, data = request['write']
                gateway.cpu.mem_write(address, bytes.fromhex(data))
            elif 'power' in request:
                gateway.call(gateway.init)  # startup code clears the mailbox
            assert gateway.read(UART) == 0 or now < 200000
            print(json.dumps(reply), file=panel.stdin, flush=True)
        panel.wait(timeout=5)
    assert panel.returncode == 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--route', type=int, choices=(1, 2))
    args = parser.parse_args()
    for route in (1, 2) if args.route is None else (args.route,):
        test = lambda rate, src, dst, n=20, size=64, gap=5000: dict(
            rate=rate, src=src, dst=dst, count=n, len=size, interval=gap)
        rates = (2, 5, 8) if route == 1 else (2, 5)
        # J37 with occasional SWD WAIT replies, then an old J17 probe.
        exercise(args.folder, route, 2,
                 [test(r, *pair) for r in rates for pair in ((1, 2), (2, 1))], 1000, 7, 0x2947)
        exercise(args.folder, route, 2, [test(2, 1, 2, 600, 7, 1000)], 500, 0, 0x2447)
        # The user's sequence: N1 -> N3, then N3 -> N5 at another speed, 40 boards.
        exercise(args.folder, route, 40, [test(2, 1, 3, 5), test(rates[-1], 3, 5, 5)], 2500, 0, 0x2947)
