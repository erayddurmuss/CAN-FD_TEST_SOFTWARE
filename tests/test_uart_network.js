// Panel and compiled C network with independent full-duplex 8N1 line queues.
// Model wire serialization, 25 ms panel sampling and batched serial delivery.
// The virtual CAN bus has no arbitration, bit stuffing or electrical delays.
'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
require('../panel/firmware.js');
require('../panel/sim.js');
if (!globalThis.crypto) globalThis.crypto = require('node:crypto').webcrypto;
const { Coordinator, gatewayResponse, gatewayQuery, request, OP } = vm.runInThisContext(
  '(() => {\n' +
    fs.readFileSync(path.join(__dirname, '../panel/controller.js'), 'utf8') +
    '\nreturn {Coordinator,gatewayResponse,gatewayQuery,request,OP};})()',
);
let peakRx = 0,
  peakTx = 0,
  total = 0;
for (const route of [1, 2]) {
  for (let size = 2; size <= 40; size++) {
    const commands = [],
      statuses = [],
      frames = [];
    let now = 0,
      pc = 0,
      board = 0,
      gateway;
    const nonce = '123EF439';
    const queue = (end, line, buffer) => {
      const last = Math.max(now, end) + (line.length * 10000) / 115200;
      const pending = Math.ceil(((last - now) * 115200) / 10000);
      if (buffer === commands) peakRx = Math.max(peakRx, pending);
      else peakTx = Math.max(peakTx, pending);
      buffer.push([last, line]);
      return last;
    };
    const sim = new BenchSim(
      (line) => {
        board = queue(board, line, statuses);
      },
      route,
      size,
    );
    sim.onFrame = (f) => {
      if (f.brs) frames.push(f);
    };
    const coordinator = new Coordinator(
      (line) => {
        pc = queue(pc, line, commands);
      },
      () => {},
      () => {},
      size,
    );
    function step() {
      while (commands.length && commands[0][0] <= now) {
        const line = commands.shift()[1];
        assert(gateway || line[0] === 'Q');
        sim.send(line);
      }
      sim.step(1);
      now++;
      if (now % 40 === 0) {
        while (statuses.length && statuses[0][0] + 55 <= now) {
          const line = statuses.shift()[1];
          if (line.startsWith('G')) gateway = gatewayResponse(line, nonce);
          else if (gateway) coordinator.ingest(line);
        }
      }
      if (now % 25 === 0) coordinator.tick(now);
    }
    coordinator.send(gatewayQuery(nonce));
    for (let i = 0; i < 300; i++) step();
    assert.equal(gateway.id, 1);
    assert.equal(gateway.route, route);
    coordinator.send(request(OP.SCAN));
    for (let i = 0; i < 1050; i++) step();
    assert.equal(coordinator.nodes.size, size);
    assert.equal(coordinator.nodes.get(1).uid, gateway.uid);
    for (const rate of route === 1 ? [2, 5, 8] : [2, 5]) {
      const interval = [500, 733, 5000, 1000000][size % 4];
      const count = interval === 1000000 ? 3 : 150;
      const src = rate === 5 ? size : 1;
      const dst = src === size ? 1 : size;
      const payload = Array.from({ length: 64 }, (_, k) => (k * 29 + size + rate) & 255);
      frames.length = 0;
      coordinator.start({ route, src, dst, interval, count, len: 64, pattern: 4, rate, payload });
      for (let i = 0; i < 8000 && coordinator.busy; i++) step();
      const r = coordinator.result;
      assert.equal(coordinator.phase, 'complete', JSON.stringify({ size, rate, route, r }));
      assert.equal(coordinator.bad, 0);
      assert.equal(r.tx, count);
      assert.equal(r.rx, count);
      assert.equal(r.lost + r.duplicate + r.corrupt, 0);
      assert.equal(frames.length, count);
      for (const [i, f] of frames.entries()) {
        assert.deepEqual([...f.data], payload);
        assert.equal(f.src, src);
        assert.equal(f.dst, dst);
        if (i) assert.equal(f.us - frames[i - 1].us, interval);
      }
      total++;
    }
  }
}
assert.equal(total, 195);
assert(peakRx < 1024 && peakTx < 8192 - 128);
console.log(
  'PASS ' +
    total +
    ' sessions, every network size 2..40 at 115200 8N1, modeled UART queue peaks [bytes] PC->board ' +
    peakRx +
    ', board->PC ' +
    peakTx,
);
