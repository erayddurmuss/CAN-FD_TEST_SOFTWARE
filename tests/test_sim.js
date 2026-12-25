/* End-to-end: line CRC + gateway + WebAssembly firmware + 39 peers. */
'use strict';
const assert = require('node:assert/strict');
require('../panel/firmware.js');
require('../panel/sim.js');

function checksum(ascii) {
  let crc = 0xffff;
  for (const ch of ascii) {
    crc ^= ch.charCodeAt(0) << 8;
    for (let i = 0; i < 8; i++) {
      crc = ((crc << 1) ^ (crc & 0x8000 ? 0x1021 : 0)) & 0xffff;
    }
  }
  return crc.toString(16).toUpperCase().padStart(4, '0');
}
assert.equal(checksum('123456789'), '29B1');

function command(op, cfg) {
  const data = Buffer.alloc(20);
  data.set([op, cfg.rate, cfg.src, cfg.dst, cfg.len, cfg.pattern, cfg.route, 1]);
  data.writeUInt32LE(cfg.run, 8);
  data.writeUInt32LE(cfg.count, 12);
  data.writeUInt32LE(cfg.interval, 16);
  const msg = 'C' + data.toString('hex').toUpperCase();
  return msg + checksum(msg) + '\n';
}

function network(route = 1, count = 40) {
  const status = new Map();
  const sim = new BenchSim(
    (line) => {
      assert.match(line, /^S[0-9A-F]{102}\n$/);
      assert.equal(checksum(line.slice(0, 99)), line.slice(99, 103));
      const id = parseInt(line.slice(1, 3), 16);
      const p = Buffer.from(line.slice(3, 99), 'hex');
      assert.equal(p[7], 1);
      assert.equal(p[3], route);
      status.set(id, {
        uid: p.subarray(32, 44).toString('hex'),
        state: p[0],
        error: p[1],
        rate: p[2],
        tec: p[4],
        rec: p[5],
        busOff: p[6],
        run: p.readUInt32LE(8),
        tx: p.readUInt32LE(12),
        rx: p.readUInt32LE(16),
        duplicate: p.readUInt32LE(20),
        corrupt: p.readUInt32LE(24),
        elapsed: p.readUInt32LE(28),
      });
    },
    route,
    count,
  );
  return { sim, status };
}

const cfg = {
  route: 1,
  rate: 5,
  src: 1,
  dst: 40,
  run: 0xfedcba98,
  count: 100000,
  interval: 733,
  len: 64,
  pattern: 3,
};
const { sim, status } = network();
const cmd = (op) => sim.send(command(op, cfg));
cmd(1);
sim.step(600);
assert.equal(status.size, 40);
assert.equal(new Set([...status.values()].map((s) => s.uid)).size, 40);

// Reject damage and permit arbitrary serial fragmentation.
const prepare = command(2, cfg);
sim.send('X' + prepare.slice(1));
sim.send(prepare.slice(0, 40) + 'Z' + prepare.slice(41));
sim.step(600);
assert([...status.values()].every((s) => s.state === 0));
sim.send(prepare.slice(0, 9));
sim.send(prepare.slice(9));
sim.step(600);
assert([...status.values()].every((s) => s.state === 1 && s.run === cfg.run && s.rate === 5));
cmd(3);
for (let i = 0; i < 75; i++) {
  sim.step(1000);
  cmd(5);
}
assert.equal(status.get(1).state, 3);
assert.equal(status.get(1).tx, cfg.count);
assert.equal(status.get(1).elapsed, 1000 + (cfg.count - 1) * cfg.interval);
assert.equal(status.get(40).rx, cfg.count);
assert.equal(status.get(40).duplicate + status.get(40).corrupt, 0);
assert([...status.values()].slice(1, -1).every((s) => !s.rx && !s.tx));
cmd(4);
sim.step(600);
assert([...status.values()].every((s) => s.state === 4));

// Peer -> gateway. Only injected data drops, never the control plane.
Object.assign(cfg, { run: 12345, src: 37, dst: 1, len: 8, rate: 8, count: 1000 });
sim.loss(10);
cmd(2);
sim.step(600);
cmd(3);
sim.step(1500);
assert.equal(status.get(1).rx, 900);
assert.equal(status.get(37).tx, 1000);
cmd(4);
sim.step(600);

// Peer -> peer. A lost controller makes the source expire and stay stopped.
Object.assign(cfg, { run: 12346, src: 15, dst: 7, count: 100000, interval: 1000 });
sim.loss(0);
cmd(2);
sim.step(600);
cmd(3);
sim.step(1100);
sim.online(1, false);
status.clear();
cmd(5);
sim.step(3000);
assert.equal(status.size, 0);
sim.online(1, true);
cmd(1);
sim.step(600);
assert.equal(status.get(1).state, 0);
assert.equal(status.get(15).error, 3);
assert.equal(status.get(15).tx, 2499);
assert.equal(status.get(7).rx, 2499);
cmd(6);
sim.step(600);
assert([...status.values()].every((s) => s.state === 0));

// Health and recovery are separate operations.
sim.online(14, false);
status.clear();
sim.errors(7, 255, 5, true);
sim.step(600);
assert.equal(status.size, 39);
assert(!status.has(14));
assert.equal(status.get(7).tec, 255);
assert.equal(status.get(7).rec, 5);
assert.equal(status.get(7).busOff, 1);
assert.equal(status.get(7).error, 5);
sim.errors(7, 0, 0, false);
sim.online(14, true);
cmd(6);
sim.step(600);
assert.equal(status.size, 40);
assert([...status.values()].every((s) => s.state === 0));

// A second instance has isolated memory and its own hardware route.
for (const route of [2, 3, 4]) {
  const other = network(route, 2);
  other.sim.send(command(2, { ...cfg, src: 1, dst: 2, route, rate: 8 }));
  other.sim.step(600);
  assert.equal(other.status.size, 2);
  assert([...other.status.values()].every((s) => s.state === (route === 3 ? 1 : 5)));
}
cmd(1);
sim.step(600);
assert([...status.values()].every((s) => s.state === 0));
assert.throws(() => sim.online(41, true), RangeError);
// Capture timestamp, payload and simulated losses at the minimum interval.
// The returned byte arrays must remain valid when the WASM buffer is reused.
{
  const tap = network();
  const frames = [];
  tap.sim.onFrame = (f) => frames.push(f);
  const config = { ...cfg, src: 11, dst: 21, interval: 500, count: 400, pattern: 0, len: 12 };
  tap.sim.send(command(2, config));
  tap.sim.step(600);
  tap.sim.loss(5);
  tap.sim.send(command(3, config));
  tap.sim.step(700);
  const packets = frames.filter((f) => f.brs);
  assert.equal(packets.length, 400);
  assert.equal(tap.status.get(21).rx, 320);
  for (const [i, f] of packets.entries()) {
    assert.equal(f.us, 601000 + i * 500);
    assert.equal(f.src, 11);
    assert.equal(f.dst, 21);
    assert.equal(f.id & 0xfffff, i);
    assert.equal(f.dropped, (i + 1) % 5 === 0);
    assert.deepEqual(
      [...f.data],
      Array.from({ length: 12 }, (_, k) => (i + k) & 255),
    );
  }
}
console.log('PASS 40 nodes, 100000 frames, loss, gateway timeout, health, route guards');
