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
const api = vm.runInNewContext(
  js + '\n({Coordinator, request, OP, crc, configChecksum, gatewayResponse, gatewayQuery})',
  {
    crypto: require('node:crypto').webcrypto,
  },
);
const { Coordinator, request, OP, crc } = api;
const cfg = {
  src: 1,
  dst: 40,
  rate: 2,
  interval: 1000,
  count: 5000,
  len: 64,
  route: 1,
  pattern: 0,
};

{
  const q = 'Q123456786F63\n',
    g = 'G12345678010101010000000000000000000000DE7A';
  assert.equal(api.gatewayQuery('12345678'), q);
  const good = api.gatewayResponse(g, '12345678');
  assert.equal(good.id, 1);
  assert.equal(good.route, 1);
  assert.equal(good.uid, '01' + '00'.repeat(11));
  assert.equal(api.gatewayResponse(g, '12345679'), null);
  for (let i = 0; i < g.length; i++)
    assert.equal(api.gatewayResponse(g.slice(0, i) + 'X' + g.slice(i + 1), '12345678'), null);
  for (const prefix of ['000101', '290101', '010301', '010102', '010201']) {
    const bad = g.slice(0, 9) + prefix + (prefix === '010201' ? '00'.repeat(12) : good.uid);
    assert.equal(api.gatewayResponse(bad + crc(bad), '12345678'), null);
  }
  const c = { ...cfg, rate: 5, count: 3, run: 0x12345678, interval: 500 };
  assert.equal(api.configChecksum(c), 0x65bd21cb);
  assert.equal(
    api.configChecksum({ ...c, rate: 2, len: 4, pattern: 4, payload: [0, 254, 17, 85] }),
    0xc672d95c,
  );
}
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
// A UART read can include several complete reports for the same address.
// One bad report must survive a later healthy report before the next tick.
function patch(line, change) {
  const bytes = Buffer.from(line.slice(3, 99), 'hex');
  change(bytes);
  const body = line.slice(0, 3) + bytes.toString('hex').toUpperCase();
  return body + crc(body) + '\n';
}

{
  const { mgr, lines } = setup();
  mgr.nodes.clear(); // Rescan discards old heartbeats, never UID history.
  mgr.ingest(patch(lines[0], (bytes) => (bytes[32] ^= 42)));
  assert(mgr.conflict);
  assert.throws(() => mgr.start(cfg), /Kimlik/);
}

// Deliberately alter a valid upload in transit and recalculate serial CRC.
// All boards agree with each other, but not with the requested bytes.
{
  const { mgr, advance, ops } = setup();
  const send = mgr.send;
  mgr.send = (line) => {
    if (line.startsWith('C0700')) {
      const body = line.slice(0, 25) + 'FF' + line.slice(27, 41);
      line = body + crc(body) + '\n';
    }
    send(line);
  };
  mgr.start({ ...cfg, pattern: 4, payload: Array(64).fill(0) });
  advance(4000);
  assert.equal(mgr.phase, 'fault');
  assert.match(mgr.issue, /CRC/);
  assert(!ops.includes(OP.START));
}
{
  const { mgr, advance } = setup();
  mgr.start(cfg);
  advance(1000);
  mgr.ingest('S0000');
  advance(3000);
  assert.equal(mgr.phase, 'fault');
  assert.equal(mgr.result.lost, null);
}
for (const modify of [
  (b) => (b[44] ^= 1), // inconsistent config checksum
  (b) => {
    b[0] = 5;
    b[1] = 5;
    b[6] = 1;
  }, // transient bus-off
  (b) => b.writeUInt32LE(1, 24), // would regress corrupt counter
  (b) => b.writeUInt32LE(1, 12), // TX at the receiver
  (b) => {
    b[2] = 5;
  }, // inconsistent profile
  (b) => b.writeUInt32LE(0, 8), // reboot mid-run
]) {
  const { mgr, lines, advance } = setup(2);
  mgr.start({ ...cfg, dst: 2, count: 1000 });
  advance(350);
  const latest = lines.findLast((l) => l.startsWith('S02'));
  mgr.ingest(patch(latest, modify));
  mgr.ingest(latest);
  advance(3000);
  assert.equal(mgr.phase, 'fault', String(modify));
  assert.equal(mgr.result.lost, null);
}

{
  // Serial-buffered reports from a previous test cannot update new test peaks.
  const { mgr, lines, advance } = setup(2);
  const c = { ...cfg, dst: 2, count: 25 };
  mgr.start(c);
  advance(2000);
  const previous = lines.findLast((l) => l.startsWith('S01'));
  mgr.start(c);
  mgr.ingest(
    patch(previous, (b) => {
      b[4] = 222;
      b[5] = 11;
    }),
  );
  advance(250);
  const lastSeen = mgr.nodes.get(1).seen;
  mgr.ingest(previous);
  assert.equal(mgr.nodes.get(1).seen, lastSeen);
  advance(2000);
  assert.equal(mgr.phase, 'complete');
  assert.equal(mgr.result.tec + mgr.result.rec, 0);
}

{
  // Do not accept late READY even if the last status becomes visible
  // between the final pre-deadline tick and the first post-deadline tick.
  const { mgr, advance, lines, ops } = setup(2);
  const idle = lines.findLast((l) => l.startsWith('S02'));
  const ingest = mgr.ingest.bind(mgr);
  let delayed;
  mgr.ingest = (line) => {
    if (line.startsWith('S02')) {
      delayed = line;
      ingest(idle);
    } else ingest(line);
  };
  mgr.start({ ...cfg, dst: 2, count: 1 });
  advance(2575);
  ingest(delayed);
  mgr.tick(mgr.now + 100);
  assert(!ops.includes(OP.START));
  assert.equal(mgr.phase, 'stopping');
}

{
  // 115200 8N1, independent RX/TX queues, delayed serial reads and writes.
  // Drop the last node's first RUNNING status in a single-frame test.
  // Its following heartbeat is still inside the START confirmation window.
  let now = 0,
    pcAvailable = 0,
    wireAvailable = 0,
    dropped = false;
  const toGateway = [],
    toPanel = [];
  const sim = new BenchSim((line) => {
    if (!dropped && line.startsWith('S2802')) {
      dropped = true;
      return;
    }
    wireAvailable = Math.max(now, wireAvailable) + (line.length * 10000) / 115200;
    toPanel.push([wireAvailable + 80, line]);
  });
  const mgr = new Coordinator(
    (line) => {
      pcAvailable = Math.max(now, pcAvailable) + (line.length * 10000) / 115200;
      toGateway.push([pcAvailable + 50, line]);
    },
    () => {},
    () => {},
  );
  for (; now < 5000; now++) {
    while (toGateway.length && toGateway[0][0] <= now) sim.send(toGateway.shift()[1]);
    sim.step(1);
    while (toPanel.length && toPanel[0][0] <= now) mgr.ingest(toPanel.shift()[1]);
    if (now % 25 === 0) mgr.tick(now);
    if (now === 800) mgr.start({ ...cfg, count: 1 });
  }
  assert(dropped);
  assert.equal(mgr.phase, 'complete');
  assert.equal(mgr.result.rx, 1);
}

{
  const { mgr, ops } = setup(2);
  const c = { ...cfg, pattern: 4, len: 2, dst: 2 };
  for (const payload of [undefined, 'AB', [42], [1, -1], [256, 0], [1.1, 2], [1, 2, 3], Array(2)]) {
    assert.throws(() => mgr.start({ ...c, payload }));
  }
  assert.deepEqual(ops, []);
}

for (const len of [1, 8, 12, 64]) {
  const { mgr, advance, ops } = setup();
  const payload = Array.from({ length: len }, (_, i) => (255 - i * 19) & 255);
  const original = payload.slice();
  const tx = [];
  const send = mgr.send;
  mgr.send = (line) => {
    tx.push(Buffer.from(line.slice(1, 41), 'hex'));
    send(line);
  };
  mgr.start({ ...cfg, pattern: 4, len, payload, count: 25 });
  payload[0] = 0;
  const chunks = Math.ceil(len / 8);
  assert.deepEqual(ops, [...Array(chunks).fill(OP.PAYLOAD), OP.PREPARE]);
  for (let i = 0; i < chunks; i++) {
    assert.deepEqual([...tx[i].subarray(0, 8)], [7, i, len, 0, 0, 0, 0, 1]);
    assert.equal(tx[i].readUInt32LE(8), mgr.cfg.run);
    const padded = original.slice(i * 8, 8 * (i + 1));
    while (padded.length < 8) padded.push(0);
    assert.deepEqual([...tx[i].subarray(12)], padded);
  }
  advance(3000);
  assert.equal(mgr.phase, 'complete');
  assert.equal(mgr.result.rx, 25);
  assert.deepEqual(mgr.result.payload, original);
}

{
  const { mgr, advance, ops } = setup();
  const send = mgr.send;
  mgr.send = (line) => {
    if (!line.startsWith('C0701')) send(line);
  };
  mgr.start({ ...cfg, pattern: 4, payload: Array(64).fill(0x22) });
  advance(5500);
  assert(!ops.includes(OP.START));
  assert.equal(mgr.phase, 'fault');
}

console.log(
  'PASS coordinator: rates, all-ready, stop, reset, fault latching, serial delays, stale data, custom payload',
);
