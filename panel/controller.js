// Protocol and test coordinator. The same state machine drives both links.
'use strict';
const ROUTES = [
  '',
  'FDCAN1 · TCAN1472',
  'FDCAN2 · TCAN3413',
  'SPI3 · MCP2518FD · TCAN1472',
  'SPI1 · MCP2518FD · TCAN3413',
];
const PATTERNS = ['Artan sayaç', 'Sabit 0x55', 'Sabit 0xAA', 'Sözde rastgele'];
const LENGTHS = [1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64];
const STATES = ['Boşta', 'Hazır', 'Çalışıyor', 'Gönderim bitti', 'Durdu', 'Hata'];
const ERRORS = [
  '',
  'Geçersiz ayar',
  'Hız ayarlanamadı',
  'Komut zaman aşımı',
  'Gönderim tıkandı',
  'Bus-off',
  'Donanım hatası',
];
const OP = { SCAN: 1, PREPARE: 2, START: 3, STOP: 4, KEEP: 5, RESET: 6 };
const pad = (n) => String(n).padStart(2, '0');
const addr = (i) => 'N' + pad(i);
const hex = (n) => n.toString(16).padStart(2, '0').toUpperCase();
function crc(s) {
  let c = 0xffff;
  for (const ch of s) {
    c ^= ch.charCodeAt(0) << 8;
    for (let i = 0; i < 8; i++) c = ((c << 1) ^ (c & 0x8000 ? 0x1021 : 0)) & 0xffff;
  }
  return c.toString(16).padStart(4, '0').toUpperCase();
}
function request(op, c = {}) {
  const data = new Uint8Array(20),
    view = new DataView(data.buffer);
  data.set([op, c.rate, c.src, c.dst, c.len, c.pattern, c.route, 1]);
  [c.run, c.count, c.interval].forEach((v, i) => view.setUint32(8 + 4 * i, v, true));
  const msg = 'C' + Array.from(data, hex).join('');
  return msg + crc(msg) + '\n';
}
function statusLine(line) {
  const s = line.replace(/\r?\n$/, '');
  if (!/^S[0-9A-F]{102}$/.test(s) || crc(s.slice(0, 99)) !== s.slice(99)) return null;
  const id = parseInt(s.slice(1, 3), 16);
  const d = Uint8Array.from(s.slice(3, 99).match(/../g), (v) => parseInt(v, 16));
  if (
    id < 1 ||
    id > 40 ||
    d[7] !== 1 ||
    !STATES[d[0]] ||
    d[1] >= ERRORS.length ||
    ![2, 5, 8].includes(d[2]) ||
    !ROUTES[d[3]] ||
    d[6] > 1
  )
    return null;
  const view = new DataView(d.buffer),
    u = (i) => view.getUint32(i, true);
  return {
    id,
    state: d[0],
    error: d[1],
    rate: d[2],
    route: d[3],
    tec: d[4],
    rec: d[5],
    off: d[6],
    run: u(8),
    tx: u(12),
    rx: u(16),
    duplicate: u(20),
    corrupt: u(24),
    us: u(28),
    uid: s.slice(67, 91),
  };
}

function validate(c, size) {
  if (!Number.isInteger(size) || size < 2 || size > 40) return 'Ağ boyutu 2 ile 40 arasında olmalı.';
  if (![c.src, c.dst].every((i) => Number.isInteger(i) && i >= 1 && i <= size) || c.src === c.dst)
    return 'Ağda iki farklı düğüm seçin.';
  if (
    ![1, 2, 3, 4].includes(c.route) ||
    ![2, 5, 8].includes(c.rate) ||
    (c.route % 2 === 0 && c.rate === 8)
  )
    return 'Bu donanım profili seçilen veri hızına kapalı.';
  if (!Number.isInteger(c.count) || c.count < 1 || c.count > 1000000)
    return 'Paket sayısı 1 ile 1.000.000 arasında olmalı.';
  if (!Number.isInteger(c.interval) || c.interval < 500 || c.interval > 1000000)
    return 'Aralık 500 ile 1.000.000 µs arasında olmalı.';
  if (!LENGTHS.includes(c.len) || ![0, 1, 2, 3].includes(c.pattern))
    return 'Yük boyu veya deseni geçersiz.';
  return '';
}

class Coordinator {
  constructor(send, log, save, size = 40) {
    this.send = send;
    this.log = log;
    this.save = save;
    this.size = size;
    this.ids = Array.from({ length: size }, (_, i) => i + 1);
    this.now = 0;
    this.nodes = new Map();
    this.phase = 'idle';
    this.bad = 0;
    this.seen = new Map();
    this.conflict = '';
    this.recent = [];
    this.clear();
  }
  get busy() {
    return !['idle', 'complete', 'stopped', 'fault'].includes(this.phase);
  }
  visible(i) {
    const n = this.nodes.get(i);
    return n && this.now - n.seen < 1700 ? n : null;
  }
  clear() {
    this.result = null;
    this.sample = { tx: 0, rx: 0, duplicate: 0, corrupt: 0, tec: 0, rec: 0, off: 0 };
    this.series = { tx: [], rx: [] };
    this.cfg = null;
    this.begin = this.end = null;
  }
  ingest(line) {
    const n = statusLine(line);
    if (!n) {
      if (++this.bad === 1)
        this.log('Geçersiz seri veri atlandı. CRC ve protokol sürümünü kontrol edin.', 'warn');
      return;
    }
    const old = this.nodes.get(n.id);
    if ((old && old.uid !== n.uid) || (this.seen.has(n.uid) && this.seen.get(n.uid) !== n.id))
      this.conflict = 'Kimlik çakışması. Adresleri düzeltip yeniden bağlanın.';
    this.seen.set(n.uid, n.id);
    n.seen = this.now;
    this.nodes.set(n.id, n);
    if (!this.busy || !this.cfg) return;
    const s = this.sample;
    s.tec = Math.max(n.tec, s.tec);
    s.rec = Math.max(n.rec, s.rec);
    s.off |= n.off;
    if (n.run !== this.cfg.run) return;
    if (n.id === this.cfg.src) {
      s.tx = n.tx;
      s.txUS = n.us;
    }
    if (n.id === this.cfg.dst) {
      s.rx = n.rx;
      s.duplicate = n.duplicate;
      s.corrupt = n.corrupt;
    }
    // Sample each endpoint on its own device time. Host status arrival times
    // are staggered by address and otherwise create false spikes in the graph.
    const key = n.id === this.cfg.src ? 'tx' : n.id === this.cfg.dst ? 'rx' : null;
    if (key && n.us > 0 && n.us < 0xffffffff && [2, 3, 4].includes(n.state)) {
      const points = this.series[key];
      const prev = points.at(-1) || { ms: 0, count: 0 };
      const ms = n.us / 1000;
      if (ms > prev.ms && (ms - prev.ms >= 100 || n.state !== 2)) {
        points.push({ ms, count: n[key], rate: ((n[key] - prev.count) * 1000) / (ms - prev.ms) });
        if (points.length > 70) points.shift();
      }
    }
  }
  check(c, starting = false) {
    if (this.conflict) return this.conflict;
    for (const [id] of this.nodes)
      if (id > this.size && this.visible(id))
        return 'Beklenmeyen düğüm ' + addr(id) + '. Ağ boyutunu kontrol edin.';
    for (const i of this.ids) {
      const n = this.visible(i);
      if (!n) return addr(i) + ' yanıt vermiyor.';
      if (n.error || n.off || n.state === 5)
        return addr(i) + ' · ' + (ERRORS[n.error] || 'Hat hatası') + '.';
      if (n.route !== c.route) return addr(i) + ' farklı bir donanım profilinde.';
      if (starting && [1, 2].includes(n.state)) return addr(i) + ' meşgul. Önce ağı sıfırlayın.';
    }
    return '';
  }
  start(c) {
    if (this.busy) return;
    const reason = validate(c, this.size) || this.check(c, true);
    if (reason) throw new Error(reason);
    let run;
    do {
      run = crypto.getRandomValues(new Uint32Array(1))[0];
    } while (
      !run ||
      this.recent.includes(run & 255) ||
      this.ids.some((i) => (this.nodes.get(i).run & 255) === (run & 255))
    );
    this.recent = [run & 255, ...this.recent.slice(0, 7)];
    this.clear();
    this.cfg = { ...c, run };
    this.startedAt = new Date().toISOString();
    this.phase = 'prepare';
    this.deadline = this.now + 2600;
    this.keep = this.now + 550;
    this.issue = '';
    this.aborted = false;
    this.lastProgress = this.now;
    this.log('Hat hazırlanıyor · ' + c.rate + ' Mbit/s · ' + addr(c.src) + ' → ' + addr(c.dst));
    this.send(request(OP.PREPARE, this.cfg));
  }
  stop(reason = '', manual = false) {
    if (!this.busy || this.phase === 'stopping') return;
    this.issue = reason;
    this.aborted = manual;
    this.phase = 'stopping';
    this.deadline = this.now + 2200;
    this.resent = false;
    this.send(request(OP.STOP, this.cfg));
    if (reason) this.log(reason, 'error');
    else if (manual) this.log('Durdurma istendi.', 'warn');
  }
  disconnected() {
    if (this.busy) {
      this.issue = 'Bağlantı kesildi. Sonuç doğrulanamadı.';
      this.finish(false);
    }
    this.nodes.clear();
  }
  finish(confirmed) {
    const s = this.sample,
      c = this.cfg;
    if (!confirmed && !this.issue) this.issue = 'Tüm duruş onayları alınamadı.';
    if (!this.issue && (s.rx > s.tx || (!this.aborted && s.tx !== c.count)))
      this.issue = 'Tutarsız sayaçlar. Sonuç doğrulanamadı.';
    this.phase = this.issue ? 'fault' : this.aborted ? 'stopped' : 'complete';
    const valid = confirmed && !this.issue;
    const lost = valid ? s.tx - s.rx : null;
    const outcome = !valid
      ? 'Doğrulanamadı'
      : this.aborted
        ? 'Durduruldu'
        : lost || s.duplicate || s.corrupt
          ? 'Kayıplı'
          : 'Tamamlandı';
    this.result = {
      ...c,
      ...s,
      lost,
      ms: this.duration(),
      size: this.size,
      outcome,
      issue: this.issue,
      date: this.startedAt,
    };
    this.save(this.result);
    this.log(
      outcome + (this.issue ? ' · ' + this.issue : ' · ' + s.rx + ' geçerli paket alındı.'),
      !valid ? 'error' : lost || s.duplicate || s.corrupt || this.aborted ? 'warn' : 'ok',
    );
  }
  duration() {
    if (this.result) return this.result.ms;
    return this.begin == null || !this.cfg || this.phase === 'prepare'
      ? 0
      : Math.max(0, (this.end ?? this.now) - this.begin);
  }
  tick(now) {
    this.now = now;
    if (!this.busy) return;
    const c = this.cfg,
      s = this.sample,
      group = this.ids.map((i) => this.visible(i));
    const same = (n) => n && n.run === c.run && n.rate === c.rate;
    const issue = this.check(c);
    if (this.phase === 'stopping') {
      if (issue && !this.issue) this.issue = issue;
      if (group.every((n) => same(n) && n.state === 4)) return this.finish(true);
      if (now >= this.deadline) return this.finish(false);
      if (now >= this.deadline - 1100 && !this.resent) {
        this.resent = true;
        this.send(request(OP.STOP, c));
      }
      return;
    }
    if (issue) return this.stop(issue);
    if (now >= this.keep) {
      this.keep = now + 550;
      this.send(request(OP.KEEP, c));
    }
    if (this.phase === 'prepare') {
      if (group.every((n) => same(n) && n.state === 1)) {
        this.begin = this.lastProgress = now;
        this.end = null;
        this.lastTx = 0;
        this.phase = 'running';
        this.log(this.size + ' düğüm hazır. Gönderim başlatıldı.', 'ok');
        this.send(request(OP.START, c));
      } else if (now >= this.deadline) this.stop('Hız değişimi onaylanmadı.');
      return;
    }
    if (group.some((n) => !same(n) || ![1, 2, 3].includes(n.state)))
      return this.stop('Düğüm durumu değişti.');
    if (now - this.begin > 1400 && group.some((n) => n.state === 1))
      return this.stop('Başlatma onayı eksik.');
    if (s.tx !== this.lastTx) {
      this.lastTx = s.tx;
      this.lastProgress = now;
    }
    if (now - this.lastProgress > 3600) return this.stop('Kaynak veri göndermiyor.');
    if (this.phase === 'running' && this.nodes.get(c.src).state === 3) {
      this.phase = 'drain';
      this.end = now;
    }
    if (this.phase === 'drain' && now - this.end >= 600) {
      if (group.some((n) => n.state === 1)) return this.stop('Başlatma onayı eksik.');
      this.stop();
    }
  }
}
