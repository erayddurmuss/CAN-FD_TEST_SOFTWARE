/* Exhaustive directed pairs, including the gateway on either end.
 * Use a persistent network across sessions and rate changes. This is a
 * functional protocol test only; there is no physical layer model. */
'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
require('../panel/firmware.js');
require('../panel/sim.js');
const source = fs.readFileSync(path.join(__dirname, '../panel/controller.js'), 'utf8');
const { Coordinator, LENGTHS } = vm.runInThisContext(
  '(() => {\n' + source + '\nreturn {Coordinator,LENGTHS};})()',
  { filename: 'controller.js' },
);
if (!globalThis.crypto) globalThis.crypto = require('node:crypto').webcrypto;

for (const route of [1, 2]) {
  const sim = new BenchSim((line) => mgr.ingest(line), route, 40);
  const mgr = new Coordinator(
    (line) => sim.send(line),
    () => {},
    () => {},
    40,
  );
  let now = 0;
  function tick(ms) {
    sim.step(ms);
    now += ms;
    mgr.tick(now);
  }
  tick(600);
  const frames = [];
  sim.onFrame = (f) => {
    if (f.brs) frames.push(f);
  };
  let runs = 0;
  const rates = route === 1 ? [2, 5, 8] : [2, 5];
  for (let src = 1; src <= 40; src++) {
    for (let dst = 1; dst <= 40; dst++) {
      if (src === dst) continue;
      for (const rate of rates) {
        const len = LENGTHS[runs % LENGTHS.length];
        const payload = Array.from({ length: len }, (_, i) => (src + dst * 17 + i * 31 + rate) & 255);
        frames.length = 0;
        mgr.start({ src, dst, rate, route, len, payload, pattern: 4, count: 3, interval: 500 });
        for (let n = 0; n < 240 && mgr.busy; n++) tick(25);
        const label = 'route ' + route + ' ' + src + ' -> ' + dst + ' at ' + rate + ' Mbit/s';
        assert.equal(mgr.phase, 'complete', label + ' ' + mgr.issue);
        assert.equal(mgr.result.rx, 3, label);
        assert.equal(mgr.result.lost, 0, label);
        assert.equal(mgr.result.corrupt + mgr.result.duplicate, 0, label);
        assert.equal(frames.length, 3, label);
        for (const f of frames) {
          assert.equal(f.src, src, label);
          assert.equal(f.dst, dst, label);
          assert.deepEqual([...f.data], payload, label);
        }
        runs++;
      }
    }
  }
  assert.equal(runs, 40 * 39 * rates.length);
  console.log(
    'PASS FDCAN' +
      route +
      ': ' +
      runs +
      ' sessions, all 1560 directed pairs at ' +
      rates.join('/') +
      ' Mbit/s',
  );
}
