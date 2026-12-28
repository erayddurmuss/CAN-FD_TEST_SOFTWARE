'use strict';
const paths = {
  right: 'M9 5l7 7-7 7',
  left: 'M15 5l-7 7 7 7',
  shuffle: 'M3 6h3c5 0 7 12 12 12h3m-3-3 3 3-3 3M3 18h3c2 0 3-2 4-3m4-6c1-2 3-3 5-3h2m-3-3 3 3-3 3',
  timer: 'M12 6a8 8 0 1 0 .01 0M10 2h4m-2 0v4m6 2 2-2m-8 8 3-4',
  dice: 'M4 3h16l1 1v16l-1 1H4l-1-1V4zM8 8h.2m7.8 0h.2M12 12h.2M8 16h.2m7.8 0h.2',
  copy: 'M9 9h12v12H9zM5 15H3V3h12v2',
  table: 'M3 4h18v16H3zM3 9h18M3 14h18M9 9v11',
  search: 'M11 4a7 7 0 1 0 .01 0M16 16l5 5',
  pause: 'M8 5v14m8-14v14',

  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  history: 'M3 4v6h6M3 10a9 9 0 1 1 1 7M12 7v5l3 2',
  flask: 'M9 3h6m-5 0v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3M7 14h10',
  down: 'm6 9 6 6 6-6',
  plug: 'M8 3v5m8-5v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4M4 8h16',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2l-2 2v1m0 3v.1',
  network: 'M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4m-6 4v-4h12v4',
  scan: 'M21 4v6h-6m6 0a9 9 0 0 0-16-4M3 20v-6h6m-6 0a9 9 0 0 0 16 4',
  sliders:
    'M3 6h3m4 0h11M3 12h11m4 0h3M3 18h5m4 0h9M6 6a2 2 0 1 1 4 0 2 2 0 0 1-4 0m8 6a2 2 0 1 1 4 0 2 2 0 0 1-4 0M8 18a2 2 0 1 1 4 0 2 2 0 0 1-4 0',
  undo: 'M3 4v6h6M3 10a9 9 0 1 1 1 7',
  swap: 'M3 8h17l-4-4M21 16H4l4 4',
  pulse: 'M2 12h5l3-9 4 18 3-9h5',
  list: 'M3 5h18v14H3zM7 9h10M7 13h6',
  upRight: 'M5 19 19 5H8m11 0v11',
  downLeft: 'M19 5 5 19h11M5 19V8',
  play: 'M6 4v16l13-8z',
  stop: 'M5 5h14v14H5z',
  export: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  terminal: 'M4 6l6 6-6 6m8 0h8',
  trash: 'M3 6h18M9 3h6M6 6l1 15h10l1-15m-8 5v5m4-5v5',
  x: 'M6 6l12 12M6 18 18 6',
};
const $ = (id) => document.getElementById(id);
function icon(key) {
  return (
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' +
    paths[key] +
    '"' +
    (['play', 'stop'].includes(key) ? ' style="fill:currentColor"' : '') +
    ' /></svg>'
  );
}
for (const el of document.querySelectorAll('[data-icon]')) el.innerHTML = icon(el.dataset.icon);
const fmt = (n) => n.toLocaleString('tr-TR', { maximumFractionDigits: 2 });
const num = (id) => Number($(id).value);
const options = (id, items, selected) =>
  $(id).replaceChildren(...items.map(([k, s]) => new Option(s, k, k === selected, k === selected)));
const set = (id, s) => {
  if ($(id).textContent !== String(s)) $(id).textContent = s;
};
function tag(id, text, style = '') {
  set(id, text);
  $(id).className = 'tag ' + style;
}
function show(id, on) {
  $(id).hidden = !on;
}
function timeLabel(ms) {
  if (!Number.isFinite(ms) || ms < 0) return '—';
  return (
    (ms >= 3600000 ? pad(Math.floor(ms / 3600000)) + ':' : '') +
    pad(Math.floor(ms / 60000) % 60) +
    ':' +
    pad(Math.floor(ms / 1000) % 60) +
    ',' +
    (Math.floor(ms / 100) % 10)
  );
}
function log(msg, type = 'info') {
  const li = document.createElement('li');
  const time = document.createElement('time'),
    b = document.createElement('b');
  time.textContent = new Date().toLocaleTimeString('tr-TR');
  b.className = type;
  b.textContent = { info: 'BİLGİ', ok: 'TAMAM', warn: 'UYARI', error: 'HATA' }[type];
  li.append(time, b, document.createTextNode(msg));
  $('log').prepend(li);
  if ($('log').children.length > 100) $('log').lastChild.remove();
}
let toastTimer;
function toast(msg) {
  ($('dialog').open ? $('dialog') : document.body).append($('toast'));
  set('toast', msg);
  show('toast', true);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => show('toast', false), 3400);
}
function modal(title, html) {
  set('modalTitle', title);
  $('modalBody').innerHTML = html;
  $('dialog').showModal();
}
function closeModal() {
  $('dialog').close();
}
$('close').onclick = closeModal;
$('dialog').onclick = (e) => {
  if (e.target === $('dialog')) {
    const r = $('dialog').getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)
      closeModal();
  }
};

const monitor = new Monitor();
let bitPage = 0,
  hoverX = null;
let customText = '',
  customEdited = false;
const storageKey = 'canfd-lab.results.v1';
let results = [],
  size = 40,
  sim,
  bench,
  serial = null,
  connecting = false,
  dropEvery = 0;
let lastClock = performance.now(),
  lastPaint = 0,
  scanUntil = 0;
let lastSearch = 0;
let linkName = 'Seri port';
let offline = new Set(),
  abortedLink = false;
const phaseText = {
  idle: 'Beklemede',
  prepare: 'Hazırlanıyor',
  running: 'Çalışıyor',
  drain: 'Son paketler',
  stopping: 'Durduruluyor',
  complete: 'Tamamlandı',
  fault: 'Doğrulanamadı',
  stopped: 'Durduruldu',
};
try {
  const stored = JSON.parse(localStorage.getItem(storageKey) || '[]');
  if (Array.isArray(stored))
    results = stored
      .filter(
        (r) =>
          r &&
          Number.isInteger(r.run) &&
          Number.isFinite(r.tx) &&
          Number.isFinite(r.rx) &&
          ROUTES[r.route] &&
          typeof r.date === 'string',
      )
      .slice(0, 100);
} catch {
  set('historyInfo', 'Geçmiş bu oturum boyunca tutulacak.');
}
function record(r) {
  // Keep the final frames for review even as idle heartbeats continue.
  if ((sim || wireTrace()) && !monitor.snapshot) monitor.freeze(true, true);
  r.mode = sim ? 'Simülasyon' : linkName;
  r.lossEvery = sim ? dropEvery : 0;
  r.bad = bench.bad;
  results.unshift(r);
  results.length = Math.min(100, results.length);
  try {
    localStorage.setItem(storageKey, JSON.stringify(results));
  } catch {
    set('historyInfo', 'Geçmiş yalnızca bu oturum boyunca tutulacak.');
  }
  if (!$('historyView').hidden) renderHistory();
}
function csv(rows) {
  const values = [
    [
      'Zaman (UTC)',
      'Mod',
      'Oturum',
      'Düğüm sayısı',
      'Profil',
      'Kaynak',
      'Hedef',
      'Nominal kbit/s',
      'Veri Mbit/s',
      'Bayt',
      'Desen',
      'Özel veri HEX',
      'Ayar CRC32',
      'İstenen paket',
      'Aralık µs',
      'TX kuyruğu',
      'Geçerli RX',
      'Kayıp',
      'Kayıp %',
      'Tekrar',
      'Bozuk',
      'Maks. TEC',
      'Maks. REC',
      'Bus-off görüldü',
      'Kaynak süre µs',
      'Panel süre ms',
      'Sim. her N pakette kayıp',
      'Sonuç',
      'Uyarı',
    ],
  ];
  for (const r of rows)
    values.push([
      r.date,
      r.mode,
      r.run,
      r.size,
      ROUTES[r.route],
      r.src,
      r.dst,
      500,
      r.rate,
      r.len,
      PATTERNS[r.pattern],
      r.pattern === 4 && Array.isArray(r.payload) ? r.payload.map(hex).join(' ') : '',
      r.configCRC == null ? '' : r.configCRC.toString(16).padStart(8, '0').toUpperCase(),
      r.count,
      r.interval,
      r.tx,
      r.rx,
      r.lost,
      r.lost != null && r.tx ? ((100 * r.lost) / r.tx).toFixed(6).replace('.', ',') : '',
      r.duplicate,
      r.corrupt,
      r.tec,
      r.rec,
      r.off,
      r.txUS,
      r.ms,
      r.lossEvery,
      r.outcome,
      r.issue,
    ]);
  downloadCSV(values, 'CAN-FD-' + (rows.length === 1 ? rows[0].run : 'gecmis') + '.csv');
}
function downloadCSV(values, name) {
  const cell = (v) =>
    '"' +
    String(v ?? '')
      .replace(/^[\s=+@-]/, "'$&")
      .replaceAll('"', '""') +
    '"';
  downloadText('\ufeff' + values.map((r) => r.map(cell).join(';')).join('\r\n'), name);
}
function downloadText(content, name) {
  const a = document.createElement('a');
  a.download = name;
  a.href = URL.createObjectURL(new Blob([content], { type: 'text/csv;charset=utf-8' }));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function renderHistory() {
  $('historyRows').replaceChildren();
  show('empty', results.length === 0);
  $('exportAll').disabled = !results.length;
  for (const r of results) {
    const tr = $('historyRows').insertRow();
    for (const value of [
      new Date(r.date).toLocaleString('tr-TR'),
      r.mode,
      addr(r.src) + ' → ' + addr(r.dst),
      ROUTES[r.route],
      r.rate + ' Mbit/s',
      r.len + ' B',
      fmt(r.tx),
      fmt(r.rx),
      r.lost == null ? '—' : fmt(r.lost),
      r.outcome,
    ])
      tr.insertCell().textContent = value;
    const a = document.createElement('button');
    a.textContent = 'CSV indir';
    a.onclick = () => csv([r]);
    tr.insertCell().append(a);
  }
}
function tab(past) {
  show('dashboard', !past);
  show('historyView', past);
  $(past ? 'home' : 'past').removeAttribute('aria-current');
  $(past ? 'past' : 'home').setAttribute('aria-current', 'page');
  if (past) renderHistory();
  else paint();
}
$('past').onclick = () => tab(true);
$('home').onclick = () => tab(false);
$('export').onclick = () => csv([bench.result]);
$('exportAll').onclick = () => csv(results);
$('clear').onclick = () => {
  if (!$('log').hidden) $('log').replaceChildren();
  else {
    monitor.reset();
    drawMonitor(true);
  }
};
$('frames').onclick = () => showEvents(false);
$('events').onclick = () => showEvents(true);
$('freeze').onclick = () => {
  monitor.freeze(!monitor.snapshot);
  drawMonitor(true);
};
function pageTrace(step) {
  if (!monitor.snapshot) monitor.freeze(true);
  monitor.page += step;
  $('traceScroll').scrollTop = 0;
  drawMonitor(true);
}
$('previous').onclick = () => pageTrace(-1);
$('next').onclick = () => pageTrace(1);
$('traceScroll').onscroll = () => {
  if (!monitor.snapshot && $('traceScroll').scrollTop > 10) {
    monitor.freeze(true);
    drawMonitor(true);
  }
};
$('query').oninput = $('filter').onchange = () => {
  monitor.page = 0;
  $('traceScroll').scrollTop = 0;
  drawMonitor(true);
};
$('downloadTrace').onclick = () => {
  const kind = sim ? 'Simülasyon' : 'Seri geçit';
  const titles = ['Mod', ...Array.from(document.querySelectorAll('.trace th'), (th) => th.textContent)];
  downloadCSV(
    [
      titles,
      ...monitor
        .filtered()
        .reverse()
        .map((f) => [kind, ...frameValues(f)]),
    ],
    'CAN-FD-izleme.csv',
  );
};
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast('HEX verisi kopyalandı.');
  } catch {
    toast('Kopyalama izni kapalı. Metni seçip Ctrl+C kullanın.');
  }
}
$('copyBytes').onclick = () => copyText($('payload').value);
$('randomBytes').onclick = () => {
  $('pattern').value = 4;
  customText = dumpBytes(crypto.getRandomValues(new Uint8Array(num('len'))));
  customEdited = true;
  changeSettings();
};
$('shuffle').onclick = () => {
  const pool = bench.ids.filter((id) => healthy(bench.visible(id)));
  if (pool.length < 2) return;
  const take = () => pool.splice(Math.floor(Math.random() * pool.length), 1)[0];
  let src = take(),
    dst = take();
  if (src === num('src') && dst === num('dst')) [src, dst] = [dst, src];
  $('src').value = src;
  $('dst').value = dst;
  changeSettings();
};
function setScope(bits) {
  $('bits').setAttribute('aria-pressed', bits);
  $('packets').setAttribute('aria-pressed', !bits);
  show('bitHead', bits);
  show('bitFoot', bits);
  show('rateHead', !bits);
  show('rateFoot', !bits);
  $('graph').setAttribute('aria-label', bits ? 'Veri bitleri' : 'Paket akışı');
  hoverX = null;
  graph();
}
$('bits').onclick = () => setScope(true);
$('packets').onclick = () => setScope(false);
$('nextBytes').onclick = () => {
  bitPage++;
  graph();
};
$('prevBytes').onclick = () => {
  bitPage--;
  graph();
};
$('graph').onpointermove = (e) => {
  hoverX = e.offsetX;
  graph();
};
$('graph').onpointerleave = () => {
  hoverX = null;
  graph();
};

function config() {
  return {
    src: num('src'),
    dst: num('dst'),
    route: num('route'),
    rate: Number($('setup').elements.rate.value),
    count: num('count'),
    interval: num('interval'),
    len: num('len'),
    pattern: num('pattern'),
    payload: num('pattern') === 4 ? readHex(customText) : undefined,
  };
}
function grid(count) {
  const c = config();
  size = count;
  const ids = Array.from({ length: size }, (_, i) => [i + 1, 'Düğüm ' + pad(i + 1)]);
  const src = c.src && c.src <= size ? c.src : 1;
  options('src', ids, src);
  options('dst', ids, c.dst && c.dst <= size && c.dst !== src ? c.dst : src === size ? 1 : size);
  $('nodes').replaceChildren(
    ...ids.map(([id]) => {
      const b = document.createElement('button');
      b.id = 'node' + id;
      b.className = 'node off';
      b.innerHTML = '<b class="dot"></b>' + pad(id);
      b.onclick = () => nodeInfo(id);
      return b;
    }),
  );
}
function defaults() {
  options(
    'route',
    ROUTES.slice(1).map((s, i) => [i + 1, s]),
    1,
  );
  options(
    'len',
    LENGTHS.map((n) => [n, n + ' bayt']),
    64,
  );
  options(
    'pattern',
    PATTERNS.map((s, i) => [i, s]),
    4,
  );
  $('setup').elements.rate.value = '2';
  $('count').value = 10000;
  customEdited = false;
  bitPage = 0;
  customText = dumpBytes(seedBytes(num('len')));
  $('interval').value = 1000;
  $('src').value = 1;
  $('dst').value = size;
}
function changeSettings() {
  if (bench.busy) return;
  if (bench.result) {
    bench.clear();
    bench.phase = 'idle';
  }
  if (num('route') % 2 === 0 && $('fast').checked) $('setup').elements.rate.value = '5';
  paint();
}
$('setup').oninput = (e) => {
  if (e.target.id === 'payload') {
    customText = e.target.value;
    customEdited = true;
  }
  if (['len', 'pattern'].includes(e.target.id)) {
    bitPage = 0;
    if (!customEdited) customText = dumpBytes(seedBytes(num('len')));
  }
  if (e.target.id !== 'route') changeSettings();
};
$('payload').onblur = () => {
  const bytes = readHex(customText);
  if (num('pattern') === 4 && bytes && bytes.length <= 64) {
    customText = dumpBytes(bytes);
    $('payload').value = customText;
  }
};
$('payload').onscroll = () => {
  $('hexOffsets').scrollTop = $('payload').scrollTop;
};
$('route').onchange = () => {
  if (sim) setupSim();
  else {
    // The gateway moves to the chosen connector and looks for the boards there.
    changeSettings();
    bench.clear();
    bench.phase = 'idle';
    log('Kanal ' + ROUTES[num('route')] + ' olarak seçildi. Kabloyu bu konnektöre takın.');
    scan();
  }
};
$('swap').onclick = () => {
  const a = $('src').value;
  $('src').value = $('dst').value;
  $('dst').value = a;
  changeSettings();
};
$('defaults').onclick = () => {
  defaults();
  if (serial?.gateway) $('route').value = serial.gateway.route;
  if (sim) {
    offline.clear();
    dropEvery = 0;
    setupSim();
  } else changeSettings();
  log('Panel ayarları varsayılan değerlere döndü.');
};
function issueCommand(op) {
  bench.send(request(op));
}
function healthy(n) {
  return !!n && n.state !== 5 && !n.off && !n.error;
}
function scan() {
  if (bench.busy || abortedLink || (!sim && !serial?.gateway)) return;
  // A scan must not inherit a previous sweep. Keep UID collision history.
  bench.nodes.clear();
  scanUntil = bench.now + 900;
  bench.send(request(OP.SCAN, { route: num('route') }));
  paint();
}
$('scan').onclick = scan;
function setupSim() {
  abortedLink = false;
  bench = new Coordinator((line) => sim.send(line), log, record, size);
  sim = new BenchSim((line) => bench.ingest(line), num('route'), size);
  monitor.reset();
  sim.onFrame = (f) => monitor.add(f);
  $('filter').value = 'all';
  $('query').value = '';
  offline.forEach((i) => {
    if (i <= size) sim.online(i, false);
  });
  sim.loss(dropEvery);
  lastClock = performance.now();
  sim.step(510);
  bench.tick(510);
  log('Simülasyon · ' + ROUTES[num('route')] + ' · ' + size + ' sanal düğüm.');
  scan();
  changeSettings();
}

// Real CAN frames are available through the ST-LINK only.
function wireTrace() {
  return serial?.name === 'ST-LINK';
}
function wireFrame(link, f) {
  if (serial !== link || !link.gateway) return;
  const node = f.id > 0x100 && f.id <= 0x128 ? f.id - 0x100 : 0;
  const c = bench.cfg;
  // A test frame carries only a session tag. Its ends come from that session.
  const known = f.brs && c && ((f.id >>> 20) & 255) === (c.run & 255);
  monitor.add({
    us: f.us,
    id: f.id,
    brs: f.brs,
    data: f.data,
    src: f.sent ? link.gateway.id : known ? c.src : node,
    dst: known ? c.dst : 0,
    wire: true,
  });
}
// Serial framing never processes a fragment as a complete status.
class SerialLink {
  constructor(port, name = 'UART4') {
    this.port = port;
    this.name = name;
    this.closed = false;
    this.writes = Promise.resolve();
  }
  async open() {
    await this.port.open({
      baudRate: 115200,
      dataBits: 8,
      stopBits: 1,
      parity: 'none',
      bufferSize: 32768,
    });
    this.reader = this.port.readable.getReader();
    this.writer = this.port.writable.getWriter();
  }
  identify() {
    this.nonce = Array.from(crypto.getRandomValues(new Uint8Array(4)), hex).join('');
    this.deadline = performance.now() + 3000;
    const probe = gatewayQuery(this.nonce);
    this.send(probe);
    // Retry once if the first newline terminated an old fragment or the
    // gateway was still booting. Ordinary CAN commands are never retried here.
    this.retry = setTimeout(() => {
      if (!this.gateway && !this.closed) this.send(probe);
    }, 1000);
    this.timeout = setTimeout(() => {
      if (!this.gateway && !this.closed)
        serialLost(
          this,
          'Geçit yanıt vermedi. ' + this.name + ' bağlantısını ve yazılım sürümünü kontrol edin.',
        );
    }, 3000);
  }
  accept(line, manager) {
    if (this.closed || serial !== this) return;
    if (!this.gateway) {
      if (performance.now() >= this.deadline) return;
      const gateway = gatewayResponse(line, this.nonce);
      if (!gateway) return;
      clearTimeout(this.retry);
      clearTimeout(this.timeout);
      this.gateway = gateway;
      manager.addresses.set(gateway.id, gateway.uid);
      manager.seen.set(gateway.uid, gateway.id);
      $('route').value = gateway.route;
      setScope(false);
      log(addr(gateway.id) + ' geçidi doğrulandı · ' + ROUTES[gateway.route] + ' · ' + this.name, 'ok');
      scan();
      changeSettings();
      return;
    }
    if (line.startsWith('G') && gatewayResponse(line, this.nonce)) return;
    if (!wireTrace()) monitor.serial(line, Math.floor((performance.now() - this.epoch) * 1000));
    manager.ingest(line);
    // The gateway reports the connector it uses at the moment.
    const now = manager.nodes.get(this.gateway.id);
    if (now && now.route <= 2) this.gateway.route = now.route;
  }
  send(line) {
    if (!this.gateway && line[0] !== 'Q') return;
    const queuedAt = performance.now();
    this.writes = this.writes
      .then(async () => {
        if (this.closed) return;
        if (performance.now() - queuedAt > 1000) throw new Error('Komut zaman aşımı');
        const timer = setTimeout(() => serialLost(this), 1100);
        try {
          await this.writer.write(new TextEncoder().encode(line));
          if (serial === this && line[0] === 'C' && !wireTrace())
            monitor.serial(line, Math.floor((performance.now() - this.epoch) * 1000));
        } finally {
          clearTimeout(timer);
        }
      })
      .catch(() => {
        if (!this.closed) serialLost(this);
      });
  }
  async listen(manager) {
    const decoder = new TextDecoder();
    let fragment = '';
    try {
      while (!this.closed) {
        const { done, value } = await this.reader.read();
        if (done) break;
        for (const ch of decoder.decode(value, { stream: true })) {
          if (ch === '\n') {
            this.accept(fragment, manager);
            fragment = '';
          } else if (fragment.length < 106) fragment += ch;
        }
      }
    } catch {
      /* Handled as disconnect below. */
    } finally {
      this.reader.releaseLock();
      if (!this.closed) serialLost(this, this.port.reason);
    }
  }
  async close() {
    this.closed = true;
    clearTimeout(this.retry);
    clearTimeout(this.timeout);
    try {
      await this.reader?.cancel();
    } catch {}
    try {
      await this.writer?.abort();
    } catch {}
    this.writer?.releaseLock();
    try {
      await this.port.close();
    } catch {}
  }
}
function serialLost(link, reason = 'Seri bağlantı kesildi. Yeniden bağlanın.') {
  if (serial !== link) return;
  monitor.dirty = true;
  abortedLink = true;
  serial = null;
  bench.disconnected();
  scanUntil = 0;
  log(reason, 'error');
  link.close();
  toast(reason);
  paint();
}
async function connect(probe = false) {
  if (probe ? !navigator.usb : !navigator.serial) {
    modal(
      probe ? 'WebUSB kullanılamıyor' : 'Web Serial kullanılamıyor',
      '<p>Paneli bilgisayarınızda Chrome veya Edge ile açın. Güvenli bağlam ve ' +
        (probe ? 'USB' : 'seri port') +
        ' erişimi gerekir. Simülasyonu çevrimdışı kullanabilirsiniz.</p>',
    );
    return;
  }
  let link;
  try {
    connecting = true;
    paint();
    link = probe
      ? new SerialLink(
          new StlinkPort(await navigator.usb.requestDevice({ filters: STLINK_USB })),
          'ST-LINK',
        )
      : new SerialLink(await navigator.serial.requestPort());
    if (probe) link.port.onFrame = (f) => wireFrame(link, f);
    await link.open();
    monitor.reset();
    $('filter').value = 'all';
    $('query').value = '';
    link.epoch = performance.now();
    serial = link;
    linkName = probe ? 'ST-LINK' : 'Seri port';
    sim = null;
    abortedLink = false;
    dropEvery = 0;
    offline.clear();
    bench = new Coordinator((line) => link.send(line), log, record, size);
    lastClock = performance.now();
    link.listen(bench);
    scanUntil = 0;
    log(
      probe
        ? 'ST-LINK ' + link.port.probe.name + ' bağlandı. N01 geçidi sorgulanıyor.'
        : 'Seri port açıldı · 115200 bit/s. UART4 geçidi sorgulanıyor.',
    );
    link.identify();
  } catch (e) {
    if (link) await link.close();
    if (e.name !== 'NotFoundError') {
      if (probe) {
        // SecurityError and NetworkError mean another program or a missing driver.
        const taken = ['SecurityError', 'NetworkError', 'InvalidStateError'].includes(e.name);
        const text = taken
          ? 'ST-LINK açılamadı. STM32CubeProgrammer, CubeIDE veya IAR açıksa kapatın. Windows’ta ST-LINK USB sürücüsünü kurun.'
          : e.message;
        log(text + (taken ? ' (' + e.message + ')' : ''), 'error');
        modal('ST-LINK bağlantısı kurulamadı', '<p id="linkError"></p>');
        set('linkError', text);
      } else {
        log('Seri port açılamadı. ' + e.message, 'error');
        toast('Seri port açılamadı.');
      }
    }
  } finally {
    connecting = false;
    paint();
  }
}
$('swd').onclick = () => connect(true);
$('port').onclick = async () => {
  if (!serial) return connect();
  const prior = serial;
  serial = null;
  monitor.dirty = true;
  abortedLink = true;
  connecting = true;
  paint();
  await prior.close();
  connecting = false;
  bench.disconnected();
  log(prior.name + ' bağlantısı kapatıldı. Simülasyona dönmek için ağ ayarlarını açın.');
  paint();
};
$('setup').onsubmit = (e) => {
  e.preventDefault();
  if (
    bench.busy ||
    abortedLink ||
    connecting ||
    scanUntil ||
    (!sim && (!serial?.gateway || num('route') !== serial.gateway.route))
  )
    return;
  try {
    bench.start(config());
    if (monitor.endSnapshot) monitor.freeze(false);
    if (
      (sim || wireTrace()) &&
      monitor.firstTest &&
      !monitor.snapshot &&
      $('filter').value === 'all' &&
      !$('query').value
    ) {
      $('filter').value = 'data';
      monitor.dirty = true;
    }
    monitor.firstTest = false;
    monitor.runStart = monitor.total;
    monitor.dirty = true;
    setScope(false);
  } catch (err) {
    toast(err.message);
    log(err.message, 'warn');
  }
  paint();
};
$('stop').onclick = () => {
  bench.stop('', true);
  paint();
};

function details(rows) {
  return '<dl>' + rows.map(([k, v]) => '<dt>' + k + '</dt><dd>' + v + '</dd>').join('') + '</dl>';
}
// The host inventory is exported only after seeing one real, complete network.
// No UID is guessed or persisted, and simulator identities never enter the file.
function statusId(id) {
  return '0x' + (0x100 + id).toString(16).toUpperCase().padStart(3, '0');
}
function inventoryReady() {
  return (
    !!serial?.gateway &&
    !bench.busy &&
    !scanUntil &&
    !bench.check(config(), true) &&
    serial.gateway.id <= size &&
    bench.visible(serial.gateway.id)?.uid === serial.gateway.uid
  );
}
function refreshAddresses() {
  if (!$('dialog').open || !$('deviceRows')) return;
  const gateway = serial?.gateway?.id ?? 1;
  const valid = inventoryReady();
  $('getInventory').disabled = !valid;
  set(
    'addressHint',
    sim
      ? 'Sanal ağ · UID değerleri örnektir. Gerçek kart listesi için seri porta bağlanın.'
      : valid
        ? 'Tüm kartlar görüldü. UID listesini yerel envanter olarak indirebilirsiniz.'
        : bench.conflict || 'UID kaydı için geçidi bağlayın ve tüm adresleri doğrulayın.',
  );
  for (const id of bench.ids) {
    const n = bench.visible(id);
    const row = $('dev' + id);
    if (!row) return;
    const values = [
      addr(id),
      id === gateway ? 'Geçit' : 'Düğüm',
      statusId(id),
      n ? ROUTES[n.route].split(' · ')[0] : '—',
      n ? n.uid.match(/.{8}/g).join(' ') : '—',
      n ? ERRORS[n.error] || STATES[n.state] : 'Yok',
    ];
    values.forEach((v, k) => {
      if (row.cells[k].textContent !== v) row.cells[k].textContent = v;
    });
    row.className = healthy(n) ? '' : 'bad';
  }
}
$('addressBook').onclick = () => {
  modal(
    'Düğüm adresleri',
    '<p id="addressHint"></p><div class="scroll roster"><table><thead><tr>' +
      '<th>Adres</th><th>Rol</th><th>Durum ID</th><th>Kanal</th><th>STM32 UID · 96 bit</th><th>Durum</th>' +
      '</tr></thead><tbody id="deviceRows"></tbody></table></div>' +
      '<div class="row"><span class="small">Yönetim · 0x060</span><button class="btn right" id="getInventory" disabled>UID listesini indir</button></div>',
  );
  for (const id of bench.ids) {
    const tr = $('deviceRows').insertRow();
    tr.id = 'dev' + id;
    for (let i = 0; i < 6; i++) tr.insertCell();
  }
  $('getInventory').onclick = () => {
    if (!inventoryReady()) return;
    const lines = ['id,uid,route,gateway'];
    for (const id of bench.ids) {
      const n = bench.visible(id);
      lines.push([id, n.uid, n.route, Number(id === serial.gateway.id)].join(','));
    }
    downloadText(lines.join('\r\n') + '\r\n', 'inventory.csv');
  };
  refreshAddresses();
};

function nodeInfo(id) {
  const n = bench.visible(id),
    down = offline.has(id);
  modal(
    'Düğüm ' + pad(id),
    (n
      ? details([
          ['Rol', id === (serial?.gateway?.id ?? 1) ? 'Ağ geçidi' : 'Düğüm'],
          ['Durum kimliği', statusId(id)],
          ['Durum', ERRORS[n.error] || STATES[n.state]],
          ['Profil', ROUTES[n.route]],
          ['Veri hızı', n.rate + ' Mbit/s'],
          ['TEC / REC', n.tec + ' / ' + n.rec],
          ['TX / RX', fmt(n.tx) + ' / ' + fmt(n.rx)],
          ['UID', n.uid.match(/.{8}/g).join(' ')],
        ])
      : '<p>Düğüm yanıt vermiyor.</p>') +
      (!bench.busy && healthy(n)
        ? '<div class="pair"><button id="pickSrc" class="btn tx">Kaynak seç</button><button id="pickDst" class="btn rx">Hedef seç</button></div>'
        : '') +
      (sim
        ? '<button class="btn" id="toggleNode">' +
          (down ? 'Düğümü geri bağla' : 'Çevrimdışı yap') +
          '</button>'
        : ''),
  );
  for (const [btn, field, other] of [
    ['pickSrc', 'src', 'dst'],
    ['pickDst', 'dst', 'src'],
  ])
    if ($(btn))
      $(btn).onclick = () => {
        if (num(other) === id) $(other).value = num(field);
        $(field).value = id;
        closeModal();
        changeSettings();
      };
  if (sim)
    $('toggleNode').onclick = () => {
      if (down) offline.delete(id);
      else offline.add(id);
      sim.online(id, down);
      closeModal();
      log(addr(id) + (down ? ' yeniden bağlandı.' : ' bağlantısı kesildi.'), 'warn');
      if (!down) {
        bench.nodes.delete(id);
        if (id === 1) bench.nodes.clear();
      }
      paint();
    };
}
$('detail').onclick = () => {
  const s = bench.sample,
    c = bench.cfg || config(),
    r = bench.result;
  modal(
    'Test ayrıntıları',
    details([
      ['Yön', addr(c.src) + ' → ' + addr(c.dst)],
      ['Profil', ROUTES[c.route]],
      ['Nominal / veri', '500 kbit/s · ' + c.rate + ' Mbit/s'],
      ['Yük', c.len + ' bayt · ' + PATTERNS[c.pattern]],
      ['Tekrar / bozuk', fmt(s.duplicate) + ' / ' + fmt(s.corrupt)],
      ['Tepe TEC / REC', s.tec + ' / ' + s.rec],
      ['Bus-off gözlendi', s.off ? 'Evet' : 'Hayır'],
      ['Geçersiz seri satır', bench.bad],
      [
        'Kayıp oranı',
        r && r.tx && r.lost != null
          ? '%' + ((100 * r.lost) / r.tx).toLocaleString('tr-TR', { maximumFractionDigits: 5 })
          : '—',
      ],
      ['Kaynak süresi', s.txUS != null ? fmt(s.txUS) + ' µs' : '—'],
    ]) +
      '<p>TX, kaynağın kuyruğa aldığı paketleri gösterir. Kayıp, tüm düğümlerin duruş onayından sonra geçerli RX ile karşılaştırılarak hesaplanır. TEC ve REC örneklenmiş en yüksek değerlerdir.</p>',
  );
};
$('lab').onclick = () => {
  if (bench.busy) return;
  modal(
    sim ? 'Simülasyon ayarları' : 'Ağ ayarları',
    '<label>Beklenen düğüm sayısı<input id="size" type="number" min="2" max="40" value="' +
      size +
      '"></label>' +
      (sim
        ? '<label>Paket kaybı<select id="drops"></select></label><p>Sanal ağ ayarları uygulandığında tüm düğümler yeniden başlatılır. Fiziksel hat gecikmesi ve parazit modellenmez.</p>'
        : '<p>Adresler N01’den başlayarak artar. Hazır HEX paketinde geçit N01’dir. UART4 profili karttan okunur. Anahtar ve yazılım profilleri aynı olmalıdır.</p>') +
      '<button class="primary" id="applyLab">Uygula</button><button class="btn" id="resetNet">' +
      (abortedLink ? 'Simülasyona dön' : 'Ağı sıfırla') +
      '</button>',
  );
  if (sim)
    options(
      'drops',
      [
        [0, 'Kapalı'],
        [100, 'Her 100 paketten 1’i'],
        [20, 'Her 20 paketten 1’i'],
        [10, 'Her 10 paketten 1’i'],
        [2, 'Her 2 paketten 1’i'],
      ],
      dropEvery,
    );
  $('applyLab').onclick = () => {
    if (!$('size').reportValidity() || num('size') < 2) return;
    grid(num('size'));
    closeModal();
    if (sim) {
      dropEvery = num('drops');
      offline.clear();
      setupSim();
      if (dropEvery) log('Her ' + dropEvery + ' paketten biri düşürülecek.', 'warn');
    } else {
      bench.size = size;
      bench.ids = Array.from({ length: size }, (_, i) => i + 1);
      changeSettings();
      scan();
    }
  };
  $('resetNet').onclick = () => {
    closeModal();
    if (sim || abortedLink) {
      dropEvery = 0;
      offline.clear();
      setupSim();
    } else {
      if (!serial?.gateway) return;
      issueCommand(OP.RESET);
      bench.clear();
      bench.phase = 'idle';
      log('Tüm düğümlere sıfırlama komutu gönderildi.', 'warn');
      scan();
    }
  };
};
$('help').onclick = () =>
  modal(
    'Kısa kılavuz',
    '<p><strong>1 · Ağı seçin</strong><br>Simülasyon 40 sanal kartla başlar. Ağ ayarlarından kart sayısını ve yapay paket kaybını değiştirebilirsiniz.</p>' +
      '<p><strong>2 · Uçları belirleyin</strong><br>Düğüm numarasına tıklayıp kaynak veya hedef seçin. Veri hızı tüm hatta uygulanır. Nominal hız 500 kbit/s olarak kalır.</p>' +
      '<p><strong>3 · Özel veri</strong><br>Özel HEX deseninde baytları 01 AF 0C gibi girin. Boyutla eşleşmeyen veri gönderilmez. Bit grafiği yükün mantıksal önizlemesidir. Fiziksel sinyal veya bit doldurma gösterilmez.</p>' +
      '<p><strong>4 · Mesaj izleme</strong><br>Bir satıra tıklayarak tüm baytları açın. Görüntüyü dondurmak trafiği durdurmaz. Tampon en son 5.000 kaydı saklar. Test verisi ve Kayıplar filtreleri son testi gösterir. ST-LINK bağlantısında N01 kartının hatta gördüğü gerçek CAN çerçeveleri görünür. UART4 bağlantısında yalnızca geçit komut ve durum kayıtları vardır.</p>' +
      '<p><strong>5 · Testi çalıştırın</strong><br>Tüm kartlar onay verince veri akışı başlar. Sekmeyi ön planda tutun. Sonuçları Test geçmişi bölümünden CSV olarak indirin.</p>' +
      '<p><strong>Mesajın ulaştığını doğrulama</strong><br>TX kuyruğu kaynağın gönderime verdiği, Alınan RX ise hedef kartın sırasını ve tüm baytlarını doğruladığı paketleri sayar. TX ile RX eşit, kayıp 0 ise paketlerin tamamı hedefe doğru ulaşmıştır.</p>' +
      '<p><strong>ST-LINK bağlantısı</strong><br>ST-LINK/V2’yi N01 kartının programlama konnektörüne takın. SWCLK, SWDIO ve GND yeterlidir. Kart kendi beslemesiyle çalışmalıdır. STM32CubeProgrammer, CubeIDE ve IAR kapalı olmalıdır. İşlemci durdurulmaz.</p>' +
      '<p><strong>UART4 bağlantısı</strong><br>N01 üzerinde UART4, 115200 8N1. PC10 (TX) → adaptör RX, PC11 (RX) ← adaptör TX ve ortak GND. Yalnızca 3,3 V mantık kullanın. MCP2518FD MISO hattı yüksek empedansta veya ayrılmış olmalıdır. SPI profilleri şu an sadece simülasyonda kullanılabilir. Panel donanım anahtarını değiştirmez.</p>',
  );

function graph() {
  const canvas = $('graph'),
    w = canvas.clientWidth,
    h = canvas.clientHeight;
  if (!w || !h) return;
  const ratio = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) {
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
  }
  const g = canvas.getContext('2d');
  g.setTransform(ratio, 0, 0, ratio, 0, 0);
  g.clearRect(0, 0, w, h);
  show('cursorText', false);
  if ($('bits').getAttribute('aria-pressed') === 'true') {
    const c = bench.cfg || config();
    const bytes = preview(c);
    bitPage = Math.max(0, Math.min(bitPage, Math.ceil(c.len / 8) - 1));
    const offset = bitPage * 8;
    set('pageBytes', offset + 1 + '–' + Math.min(c.len, offset + 8) + ' / ' + c.len + ' B');
    $('prevBytes').disabled = !bitPage;
    $('nextBytes').disabled = offset + 8 >= c.len;
    set('period', fmt(1000 / c.rate) + ' ns/bit');
    set('bitCaption', 'Zaman [µs] · MSB önce');
    renderBits(g, w, h, c, bytes, offset, hoverX);
    return;
  }
  g.font = '11px Inter, sans-serif';
  g.fillStyle = '#4f647e';
  const points = [...bench.series.tx, ...bench.series.rx];
  const ymax = Math.max(1000, Math.ceil(Math.max(0, ...points.map((p) => p.rate)) / 400) * 400);
  const t0 = Math.max(0, Math.max(0, ...points.map((p) => p.ms)) - 30000);
  const left = 40,
    right = w - 12,
    bottom = h - 23;
  const X = (ms) => left + ((right - left) * (ms - t0)) / 30000,
    Y = (v) => bottom - (v * (bottom - 9)) / ymax;
  g.setLineDash([3, 4]);
  g.lineWidth = 1;
  g.strokeStyle = '#cad6e4';
  g.textAlign = 'right';
  for (let i = 0; i <= 4; i++) {
    const v = (i * ymax) / 4,
      y = Math.round(Y(v)) + 0.5;
    g.fillText(fmt(v), left - 10, y + 4);
    g.beginPath();
    g.moveTo(left, y);
    g.lineTo(right, y);
    g.stroke();
  }
  g.textAlign = 'center';
  for (let i = 0; i <= 30; i += w > 410 ? 5 : 10) {
    const x = X(t0 + i * 1000);
    g.fillText(Math.round(t0 / 1000 + i) + 's', x, h - 3);
    g.beginPath();
    g.moveTo(x, 9);
    g.lineTo(x, bottom);
    g.stroke();
  }
  g.save();
  g.beginPath();
  g.rect(left, 0, right - left, bottom + 2);
  g.clip();
  function plot(key, color, dash) {
    g.strokeStyle = color;
    g.lineWidth = 2;
    g.setLineDash(dash);
    g.beginPath();
    const values = bench.series[key].filter((p) => p.ms >= t0);
    if (!values.length) {
      g.moveTo(left, bottom);
      g.lineTo(right, bottom);
    } else {
      const shade = g.createLinearGradient(0, 0, 0, bottom);
      shade.addColorStop(0, color + '30');
      shade.addColorStop(1, color + '00');
      g.fillStyle = shade;
      const fill = new Path2D();
      const firstX = X(t0);
      g.moveTo(firstX, Y(values[0].rate));
      fill.moveTo(firstX, bottom);
      fill.lineTo(firstX, Y(values[0].rate));
      values.forEach((v) => {
        g.lineTo(X(v.ms), Y(v.rate));
        fill.lineTo(X(v.ms), Y(v.rate));
      });
      fill.lineTo(X(values.at(-1).ms), bottom);
      g.fill(fill);
    }
    g.stroke();
  }
  plot('tx', '#165add', []);
  plot('rx', '#e88116', [6, 5]);
  g.restore();
}
function paint() {
  if (!bench) return;
  const busy = bench.busy,
    c = config(),
    s = bench.sample,
    r = bench.result;
  const wired = !!serial;
  const probing = wired && !serial.gateway;
  $('route').disabled = !sim && !serial?.gateway;
  for (const o of $('route').options) o.disabled = !sim && o.value > 2;
  $('lab').className = wired ? 'wired' : '';
  $('lab').querySelector('span').textContent = sim
    ? 'Simülasyon'
    : probing
      ? 'Sorgulanıyor'
      : wired
        ? 'Geçit ' + addr(serial.gateway.id)
        : 'Bağlantı yok';
  $('lab').querySelector('i').innerHTML = icon(sim ? 'flask' : 'plug');
  $('port').querySelector('span').textContent = wired ? 'Bağlantıyı kes' : 'Seri porta bağlan';
  show('swd', !wired);
  $('port').title = $('port').textContent;
  $('port').setAttribute('aria-label', $('port').textContent);
  set(
    'footerMode',
    sim
      ? 'Sanal ağ · Fiziksel ölçüm yapılmıyor' + (dropEvery ? ' · Kayıp 1/' + dropEvery : '')
      : wired
        ? probing
          ? serial.name + ' geçidi aranıyor…'
          : serial.name +
            ' · ' +
            addr(serial.gateway.id) +
            (wireTrace() ? ' · ' + serial.port.probe.name + ' · SWD' : ' · 115200 bit/s · 8N1')
        : 'Seri port kapalı',
  );
  $('lab').disabled =
    $('defaults').disabled =
    $('port').disabled =
    $('swd').disabled =
    $('fields').disabled =
      busy || connecting;
  $('past').disabled = busy;
  $('lab').disabled = busy || connecting || probing;
  $('defaults').disabled = busy || connecting || probing;
  $('scan').disabled = busy || abortedLink || connecting || probing || !!scanUntil;
  $('fast').disabled = c.route % 2 === 0;
  show('rateNote', $('fast').disabled);
  const count = bench.ids.filter((i) => healthy(bench.visible(i))).length;
  $('shuffle').disabled = count < 2;
  set('channel', ROUTES[c.route]);
  const isCustom = c.pattern === 4;
  const display = preview(bench.cfg || c);
  $('payload').readOnly = !isCustom;
  const wanted = isCustom ? customText : dumpBytes(display);
  if ($('payload').value !== wanted) $('payload').value = wanted;
  set('hexOffsets', Array.from({ length: Math.ceil(c.len / 8) }, (_, i) => hex(i * 8)).join('\n'));
  $('payload').setAttribute('aria-invalid', isCustom && (!c.payload || c.len !== display.length));
  set(
    'hexHint',
    isCustom
      ? !c.payload
        ? 'Baytları 00–FF biçiminde girin'
        : 'Sabit veri · MSB önce'
      : c.pattern === 3 && !bench.cfg
        ? 'Örnek · Oturumda değişir'
        : 'İlk paketin önizlemesi',
  );
  set('hexCount', display.length + ' / ' + c.len + ' B');
  set('tec', s.tec + ' / ' + s.rec);
  set('busOff', s.off ? 'Evet' : r?.issue || !bench.cfg ? '—' : 'Hayır');
  $('busOff').className = s.off ? 'bad' : '';
  $('busOff').title = 'Örneklenen durum mesajlarına göre';

  tag('online', count + ' / ' + size + ' aktif', count === size ? 'good right' : 'warn right');
  for (const i of bench.ids) {
    const n = bench.visible(i),
      b = $('node' + i);
    const style =
      'node' +
      (i === c.src ? ' source' : i === c.dst ? ' target' : '') +
      (!n ? ' off' : !healthy(n) ? ' fault' : '');
    if (b.className !== style) b.className = style;
    const title =
      'Düğüm ' +
      pad(i) +
      (i === c.src ? ' · Kaynak' : i === c.dst ? ' · Hedef' : '') +
      ' · ' +
      (n ? (ERRORS[n.error] || STATES[n.state]) + ' · ' + n.rate + ' Mbit/s' : 'Çevrimdışı');
    if (b.title !== title) {
      b.title = title;
      b.setAttribute('aria-label', title);
    }
  }
  const hasErrors = r && (r.lost || r.corrupt || r.duplicate);
  tag(
    'phase',
    r ? r.outcome : phaseText[bench.phase],
    bench.phase === 'fault'
      ? 'bad'
      : hasErrors || bench.phase === 'stopped'
        ? 'warn'
        : busy || r
          ? 'good'
          : '',
  );
  for (const k of ['tx', 'rx', 'loss', 'speed']) {
    const val = {
      tx: fmt(s.tx),
      rx: fmt(s.rx),
      loss: r?.lost != null ? fmt(r.lost) : '—',
      speed:
        s.txUS && s.txUS < 0xffffffff
          ? ((s.tx * 8 * c.len) / s.txUS).toLocaleString('tr-TR', { maximumSignificantDigits: 3 })
          : '—',
    }[k];
    set(k, val);
    $(k).className = (val.length > 7 ? 'compact ' : '') + (k === 'loss' && r?.lost ? 'bad' : '');
  }
  const problems = probing
    ? serial.name + ' yanıtı bekleniyor.'
    : abortedLink
      ? 'Ağ geçidi bağlı değil. Yeniden bağlanın veya ağ ayarlarından simülasyona dönün.'
      : !sim && c.route !== serial?.gateway?.route
        ? 'Profil ağ geçidiyle eşleşmiyor.'
        : validate(c, size) || bench.check(c, true);
  const alert = busy ? bench.issue : r?.issue || (!scanUntil ? problems : '');
  show('alert', !!alert);
  set('alert', alert || '');
  const estimate = c.count ? 1 + ((c.count - 1) * c.interval) / 1000 : 0;
  const pct = Math.min(1, s.tx / c.count || 0);
  $('progress').value = pct;
  set('estimate', '%' + Math.floor(100 * pct));
  set('time', timeLabel(bench.duration()));
  set('expectedTime', timeLabel(estimate));
  $('start').disabled = busy || connecting || !!problems || !!scanUntil;
  $('stop').disabled = !busy || bench.phase === 'stopping';
  drawMonitor();
  $('export').disabled = !r;
  refreshAddresses();
  graph();
}

defaults();
grid(size);
setupSim();
window.addEventListener('resize', () => graph());
document.fonts.ready.then(graph);
window.addEventListener('pagehide', () => {
  if (bench.busy) bench.stop('Panel kapatıldı.');
});
setInterval(() => {
  const now = performance.now(),
    dt = Math.floor(now - lastClock);
  lastClock += dt;
  const passed = sim ? Math.min(dt, 3000) : dt;
  if (sim) sim.step(passed);
  bench.tick(bench.now + passed);
  if (scanUntil && bench.now >= scanUntil) {
    scanUntil = 0;
    const actual = serial?.gateway?.route;
    if (actual && num('route') !== actual) {
      $('route').value = actual;
      changeSettings();
      const text = 
        'N01 kanalı değiştirmedi. İki kanal için kartlara FDCAN1-2 klasöründeki HEX dosyalarını yükleyin.';
      log(text, 'warn');
      toast(text);
    }
    const found = bench.ids.filter((i) => healthy(bench.visible(i))).length;
    log(
      'Ağ taraması tamamlandı · ' + found + ' / ' + size + ' düğüm aktif.',
      found === size ? 'ok' : 'warn',
    );
  }
  // Boards appear by themselves after the cable or power has been moved.
  if (serial?.gateway && !bench.busy && !scanUntil && now - lastSearch > 2500) {
    lastSearch = now;
    if (bench.ids.some((i) => !bench.visible(i)))
      bench.send(request(OP.SCAN, { route: num('route') }));
  }
  if (now - lastPaint > 160) {
    paint();
    lastPaint = now;
  }
}, 25);
