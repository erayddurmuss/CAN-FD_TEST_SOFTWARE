"""Run both CAN buses of booted FDCAN1-2 HEX images in the same test.

The panel's coordinator and ST-LINK driver run unmodified, one coordinator per
bus. An unplugged bus gives no ACK and drives its controllers into Bus-Off, as
an open stub can. Electrical behaviour, arbitration and real recovery times
are not modelled.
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
const FakeStlink = require(process.argv[1]), part = process.argv[2], count = Number(process.argv[3]);
const inbox = []; let now = 0;
require('node:readline').createInterface({input:process.stdin}).on('line', l=>inbox.shift()(JSON.parse(l)));
const ask = m=>new Promise(d=>{inbox.push(d); console.log(JSON.stringify(m));}).then(r=>{now=r.now; return r;});
(async()=>{
  const port = new StlinkPort(new FakeStlink({waitEvery: 9,
    read: async (a,n)=>Uint8Array.from(Buffer.from((await ask({read:[a,n]})).data,'hex')),
    write: async (a,b)=>{await ask({write:[a,Buffer.from(b).toString('hex')]});}}));
  const frames = {1:[], 2:[]}; port.onFrame = f=>frames[f.route].push(f);
  await port.open();
  const writer = port.writable.getWriter(), reader = port.readable.getReader();
  const send = l=>writer.write(new TextEncoder().encode(l));
  const book = {seen:new Map(), addresses:new Map()};
  const bus = {1: new Coordinator(send,()=>{},()=>{},count,{book}),
               2: new Coordinator(send,()=>{},()=>{},count,{letter:'D',book})};
  let text='', gateway;
  (async()=>{ for(;;){ const {done,value}=await reader.read(); if(done) return;
    text+=new TextDecoder().decode(value); let k;
    while((k=text.indexOf('\\n'))>=0){ const l=text.slice(0,k); text=text.slice(k+1);
      if(l[0]==='G') gateway=gatewayResponse(l,'128A45C0'); else bus[l[0]==='T'?2:1].ingest(l); } } })();
  const wait = async ms=>{ const end=now+ms; while(now<end){ assert(!port.reason,port.reason); await pause(1);
    for(const r of [1,2]) bus[r].tick(now);} };
  const until = async (ok,what)=>{ const end=now+25000; while(!ok()){ assert(now<end,'timeout: '+what); await wait(5);} };
  const scan = async (...routes)=>{ for(const r of routes){ bus[r].nodes.clear(); bus[r].clear(); bus[r].phase='idle';
      bus[r].command(OP.RESET); bus[r].command(OP.SCAN,{route:r}); } await wait(900); };
  const ready = async (...routes)=>{ for(let i=0;i<5;++i){ await scan(...routes);
      if(routes.every(r=>!bus[r].check({route:r},true))) return; }
    assert.fail(routes.map(r=>r+': '+bus[r].check({route:r},true)).join()); };
  let together;
  const begin = (route,rate,src,dst,o={})=>{ frames[route].length=0;
    bus[route].start({route,rate,src,dst,len:64,pattern:3,count:10,interval:5000,...o}); };
  const finish = async (...routes)=>{ together=false;
    await until(()=>{ together ||= bus[1].phase==='running'&&bus[2].phase==='running';
      return routes.every(r=>bus[r].result); },'result');
    for(const r of routes){ const x=bus[r].result; assert.equal(x.issue,'',r+': '+x.issue);
      assert.equal(x.tx,x.count); assert.equal(x.rx,x.count);
      assert.equal(x.lost+x.corrupt+x.duplicate+x.off,0); } };
  const cable = (...c)=>ask({cable:c});
  const say = s=>console.error('PASS '+s);
  send(gatewayQuery('128A45C0')); await until(()=>gateway,'gateway'); assert.equal(gateway.route,0);
  await cable(1,2); await ready(1,2);

  if (part==='rates' || part==='boards') {
    const pairs = part==='boards' ? [[1,3],[3,5]] : [[1,3],[2,1],[3,2]];
    for (const [a,b] of part==='boards' ? [[8,5]] : [[2,2],[5,5],[8,5],[8,2],[2,5]])
      for (const [src,dst] of pairs) {
        await until(()=>!bus[1].check({route:1},true)&&!bus[2].check({route:2},true),'fresh');
        begin(1,a,src,dst); begin(2,b,src,dst); await finish(1,2); assert(together);
        if(part!=='boards') for(const [r,rate] of [[1,a],[2,b]])
          assert.equal(frames[r].filter(f=>f.brs).length+port.lost>=10,true);
        say(`FDCAN1 ${a} + FDCAN2 ${b} Mbit/s together, N${src} -> N${dst}, ${count} boards`);
      }
  }
  if (part==='sizes') for (const len of LENGTHS) {
    const payload=Array.from({length:len},(_,i)=>(i*37+len)&255);
    await until(()=>!bus[1].check({route:1},true)&&!bus[2].check({route:2},true),'fresh');
    begin(1,[2,5,8][len%3],1+len%3,1+(len+1)%3,{len,pattern:4,payload,count:4});
    begin(2,[2,5][len%2],1+(len+1)%3,1+len%3,{len,pattern:len%4,count:4});
    await finish(1,2); assert(together);
    for(const f of frames[1].filter(f=>f.brs)) assert.deepEqual([...f.data],payload);
    say(`${len} byte packets on both buses`);
  }
  if (part==='isolation') for (const [live,dead] of [[1,2],[2,1]]) {
    const rate = live===1?8:5;
    // Open connector and Bus-Off from the start, while the panel keeps asking it.
    await cable(live); await wait(2500); await scan(1,2);
    assert.match(bus[dead].check({route:dead}),/N02 yanıt vermiyor|Bus-off|Hat hatası/);
    assert.equal(bus[live].check({route:live},true),'');
    for (const [src,dst] of [[1,3],[3,2],[2,1]]) {
      await until(()=>!bus[live].check({route:live},true),'fresh');
      begin(live,rate,src,dst,{count:60});
      while(!bus[live].result) { bus[dead].command(OP.SCAN,{route:dead}); await wait(150); }
      await finish(live);
    }
    say(`FDCAN${dead} open and Bus-Off, FDCAN${live} ${rate} Mbit/s without loss`);
    // The cable comes back. No reset and no reflash.
    await cable(1,2); await ready(1,2);
    begin(1,5,1,2); begin(2,5,1,2); await finish(1,2);
    // Pulled in the middle of a test on both buses.
    await until(()=>!bus[1].check({route:1},true)&&!bus[2].check({route:2},true),'fresh');
    begin(live,rate,2,3,{count:1500}); begin(dead,2,2,3,{count:1500});
    await until(()=>bus[1].sample.tx>20&&bus[2].sample.tx>20,'both running');
    await cable(live); await until(()=>bus[dead].result,'failure');
    assert.notEqual(bus[dead].result.issue,''); assert.equal(bus[dead].result.lost,null);
    assert(bus[live].busy, 'the live bus must still be running');
    await finish(live); assert.equal(bus[live].result.rx,1500);
    say(`FDCAN${dead} pulled during the test: it reports a failure, FDCAN${live} delivers 1500 / 1500`);
    await cable(1,2); await ready(1,2);
    begin(1,8,3,1); begin(2,5,3,1); await finish(1,2);
    say(`FDCAN${dead} plugged in again, both work without a reset`);
    await ask({power:2}); await ready(1,2); begin(1,2,2,1); begin(2,2,2,1); await finish(1,2);
    say('N02 power-cycled, both work again');
  }
  assert.equal(bus[1].bad+bus[2].bad,0); assert.equal(FakeStlink.violation,undefined);
  await ask({end:true}); process.exit(0);
})().catch(e=>{console.error(e); process.exit(1);});
"""


class Wiring:
    """Two separate buses. plugged names those with cables on them.

    fault breaks FDCAN1. deaf: nobody hears a sender, which stays error
    passive. stuck: a transceiver holds RX low, so that no controller ever
    sends. mute: only the frames of N01 arrive."""
    plugged = ()
    fault = None

    def __init__(self):
        self.boards = []

    def attach(self, board):
        for route in (1, 2):
            self.port(board, route)

    @staticmethod
    def link(board):
        """A SCAN of N01 on FDCAN1, straight into the message RAM."""
        frame = (0x40000060).to_bytes(4, 'little') + (0x002B0000).to_bytes(4, 'little') + \
            bytes([1, 0, 0, 0, 0, 0, 1, 1]) + bytes(56)
        board.cpu.mem_write(0x4000AC00, frame)
        board.write(0x4000A0A4, 1)

    def port(self, board, route):
        can, ram = 0x4000A000 + (route-1) * 0x400, 0x4000AC00 + (route-1) * 0x1400
        board.write(can + 0xC4, 8)

        def transmit(*_):
            data = bytes(board.cpu.mem_read(ram + 0xD80, 72))
            if board.read(can + 0x18) & 1:  # INIT
                return
            if route not in self.plugged:
                board.write(can + 0xCC, 1)              # stays pending
                board.write(can + 0xD8, 0)
                board.write(can + 0x44, 0x80)           # Bus-Off
                board.write(can + 0x18, board.read(can + 0x18) | 1)
                return
            fault = self.fault if route == 1 else None
            if fault in ('deaf', 'stuck') or (fault == 'mute' and board is not self.boards[0]):
                board.write(can + 0xCC, 1)
                board.write(can + 0xD8, 0)
                board.write(can + 0x40, 0 if fault == 'stuck' else 128)
                return
            board.write(can + 0x40, 0)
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


class Pins:
    """GPIO levels as the ST-LINK reads them. The CPU model has none."""
    A, B, D = 0x58020000, 0x58020400, 0x58020C00

    def __init__(self):
        self.rx = {1: 'bus', 2: 'bus'}  # bus at rest, low or open
        self.stb = {1: 0, 2: 0}         # extra level forced from outside

    def read(self, board, address):
        port, offset = address & ~0x3FF, address & 0x3FF
        if offset not in (0x10, 0x14):
            return board.read(address)
        def output(at, pin):  # last write to BSRR
            return board.read(at + 0x18) >> pin & 1
        level = {self.B: output(self.B, 9) << 9, self.A: output(self.A, 3) << 3, self.D: 0}[port]
        if offset == 0x14:
            return level
        level |= {self.B: self.stb[1] << 9, self.A: self.stb[2] << 3, self.D: 0}[port]
        for route, at, pin in ((1, self.D, 0), (2, self.B, 12)):
            if at == port:
                pull = board.read(port + 0x0C) >> (2 * pin) & 3
                high = {'bus': 1, 'low': 0, 'open': int(pull != 2)}[self.rx[route]]
                level |= high << pin | 1 << (pin + 1)  # TX rests at 1
        return level

    def write(self, board, address, value):
        pin = {self.D + 0x0C: 0, self.B + 0x0C: 12}[address]
        assert not (board.read(address) ^ value) & ~(3 << (2 * pin)), 'pull of another pin changed'
        board.write(address, value)


class Network:
    def __init__(self, folder, count):
        self.folder, self.wiring = folder, Wiring()
        self.wiring.boards = [self.start(i) for i in range(1, count + 1)]

    def start(self, i):
        board = boot(self.folder / f'FDCAN1-2/N{i:02d}.hex', i, 0)
        self.wiring.attach(board)
        return board

    def step(self, now):
        boards = self.wiring.boards
        for board in (*boards, boards[0]):
            board.write(TIMER, now & 0xFFFFFFFF)
            board.call(board.poll)
        assert all(b.read(0x38000000 + 12) == 1 for b in boards), 'board latched a fault'


def main(folder, part):
    count = 40 if part == 'boards' else 3
    network, now = Network(folder, count), 0
    boards = network.wiring.boards
    source = '\n'.join((ROOT / f'panel/{n}.js').read_text(encoding='utf-8')
                       for n in ('controller', 'stlink')) + DRIVER
    with subprocess.Popen(['node', '-e', source, str(ROOT / 'tests/fake_stlink.js'), part, str(count)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as panel:
        for line in panel.stdout:
            request = json.loads(line)
            now += 2500 if part == 'boards' else 1000
            if 'cable' in request:
                network.wiring.plugged = request['cable']
            if 'power' in request:
                boards[request['power'] - 1] = network.start(request['power'])
            network.step(now)
            reply = {'now': now / 1000}
            if 'read' in request:
                reply['data'] = bytes(boards[0].cpu.mem_read(*request['read'])).hex()
            elif 'write' in request:
                address, data = request['write']
                boards[0].cpu.mem_write(address, bytes.fromhex(data))
            print(json.dumps(reply), file=panel.stdin, flush=True)
        panel.wait(timeout=5)
    assert panel.returncode == 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parts = ('rates', 'sizes', 'isolation', 'boards')
    parser.add_argument('--part', choices=parts)
    args = parser.parse_args()
    for part in (args.part,) if args.part else parts:
        main(args.folder, part)
