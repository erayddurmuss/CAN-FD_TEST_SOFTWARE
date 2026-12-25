/* The actual panel coordinator talks to the gateway in WebAssembly, without
 * DOM mocks, a real-time clock, or a second protocol implementation. */
'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
require('../panel/firmware.js');
require('../panel/sim.js');

const js = fs.readFileSync(path.join(__dirname, '../panel/controller.js'), 'utf8');
const api = vm.runInNewContext(js + '\n({Coordinator, request, OP, crc})', {
  crypto: require('node:crypto').webcrypto,
});
const { Coordinator, request, OP, crc } = api;
const cfg = { src: 1, dst: 40, rate: 2, interval: 1000, count: 5000, len: 64, route: 1, pattern: 0 };

function setup(size = 40, route = 1) {
  let now = 0;
  const history = [],
    lines = [],
    log = [],
    ops = [];
  const sim = new BenchSim(
    (line) => {
      lines.push(line);
      mgr.ingest(line);
    },
    route,
    size,
  );
  const mgr = new Coordinator(
    (line) => {
      ops.push(parseInt(line.slice(1, 3), 16));
      sim.send(line);
    },
    (msg) => log.push(msg),
    (r) => history.push(r),
    size,
  );
  function advance(ms) {
    while (ms > 0) {
      const dt = Math.min(ms, 25);
      sim.step(dt);
      now += dt;
      mgr.tick(now);
      ms -= dt;
    }
  }
  function reset() {
    sim.send(request(OP.RESET));
    advance(600);
    assert([...mgr.nodes.values()].every((n) => n.state === 0));
  }
  sim.send(request(OP.SCAN));
  advance(600);
  assert.equal(mgr.nodes.size, size);
  assert.equal(mgr.bad, 0);
  return { sim, mgr, advance, reset, history, lines, log, ops };
}

{
  const { mgr, sim, advance, history, reset } = setup();
  for (const params of [
    cfg,
    { ...cfg, src: 40, dst: 1, rate: 5, interval: 733, pattern: 3 },
    { ...cfg, src: 23, dst: 3, rate: 8, count: 1, len: 1, pattern: 2 },
  ]) {
    mgr.start(params);
    assert.equal(mgr.phase, 'prepare');
    advance(300);
    assert.equal(mgr.phase, 'prepare');
    advance(7500);
    assert.equal(mgr.phase, 'complete');
    assert.equal(mgr.result.rate, params.rate);
    assert.equal(mgr.result.tx, params.count);
    assert.equal(mgr.result.rx, params.count);
    assert.equal(mgr.result.lost, 0);
    assert.equal(mgr.result.issue, '');
    assert.equal(mgr.result.off, 0);
    assert([...mgr.nodes.values()].every((n) => n.rate === params.rate && n.state === 4));
  }
  assert.equal(history.length, 3);
  assert.equal(new Set(history.map((r) => r.run)).size, 3);
  sim.loss(10);
  mgr.start({ ...cfg, count: 1000 });
  advance(3500);
  assert.equal(mgr.result.lost, 100);
  assert.equal(mgr.result.rx, 900);
  assert.equal(mgr.result.outcome, 'Kayıplı');
  sim.loss(0);
  mgr.start(cfg);
  advance(2000);
  mgr.stop('', true);
  advance(600);
  assert.equal(mgr.phase, 'stopped');
  assert(mgr.result.tx > 0 && mgr.result.tx < cfg.count);
  assert.equal(mgr.result.tx, mgr.result.rx);
  assert.equal(mgr.result.lost, 0);
  reset();
  mgr.start(cfg);
  advance(1100);
  sim.errors(7, 230, 51, true);
  advance(3200);
  assert.equal(mgr.phase, 'fault');
  assert.equal(mgr.result.lost, null);
  assert.equal(mgr.result.off, 1);
  assert.equal(mgr.result.tec, 230);
  assert.equal(mgr.result.rec, 51);
  assert.throws(() => mgr.start(cfg));
  sim.errors(7, 0, 0, false);
  reset();
  mgr.start({ ...cfg, count: 1 });
  advance(3000);
  assert.equal(mgr.result.rx, 1);
  assert.equal(mgr.phase, 'complete');
}

{
  const { mgr, sim, advance, ops } = setup();
  sim.online(14, false);
  advance(1800);
  assert.equal(mgr.visible(14), null);
  assert.throws(() => mgr.start(cfg), /N14/);
  assert.equal(ops.length, 0);
  sim.online(14, true);
  advance(600);
  // Drop a node after discovery. No actor may transmit unapproved data.
  sim.online(40, false);
  mgr.start(cfg);
  advance(5000);
  assert(!ops.includes(OP.START));
  assert.equal(mgr.phase, 'fault');
  assert.equal(mgr.result.tx, 0);
  assert.equal(mgr.result.lost, null);
}

{
  const { mgr, sim, advance } = setup();
  mgr.start(cfg);
  advance(1600);
  sim.online(40, false);
  advance(5000);
  assert.equal(mgr.phase, 'fault');
  assert.equal(mgr.result.lost, null);
  assert(mgr.result.issue.includes('N40'));
}

{
  const { mgr, advance, history } = setup();
  mgr.start(cfg);
  advance(1600);
  mgr.disconnected();
  assert.equal(mgr.nodes.size, 0);
  assert.equal(mgr.phase, 'fault');
  assert.equal(mgr.result.lost, null);
  assert.equal(history.length, 1);
}

{
  const { mgr, lines, ops } = setup();
  for (const bad of [
    { len: 10 },
    { count: 0 },
    { src: 40 },
    { interval: 499 },
    { route: 2 },
    { rate: 4 },
  ]) {
    assert.throws(() => mgr.start({ ...cfg, ...bad }));
  }
  mgr.ingest('corrupt\n');
  assert.equal(mgr.bad, 1);
  const uidClash = 'S02' + lines[0].slice(3, 99);
  mgr.ingest(uidClash + crc(uidClash) + '\n');
  assert(mgr.conflict);
  assert.throws(() => mgr.start(cfg));
  assert.equal(ops.length, 0);
}

{
  const { mgr, advance } = setup(2, 2);
  const params = { ...cfg, dst: 2, route: 2, count: 100, rate: 8 };
  assert.throws(() => mgr.start(params));
  mgr.start({ ...params, rate: 5 });
  advance(3000);
  assert.equal(mgr.result.rx, 100);
  assert.equal(mgr.phase, 'complete');
}
console.log(
  'PASS coordinator: 2/5/8 Mbps, all-ready barrier, offline, stop, reset, loss, bus-off, ID conflict',
);
