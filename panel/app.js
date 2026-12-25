'use strict';
const paths = {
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
  r.mode = sim ? 'Simülasyon' : 'Seri port';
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
  const cell = (v) =>
    '"' +
    String(v ?? '')
      .replace(/^[\s=+@-]/, "'$&")
      .replaceAll('"', '""') +
    '"';
  const a = document.createElement('a');
  a.download = 'CAN-FD-' + (rows.length === 1 ? rows[0].run : 'gecmis') + '.csv';
  a.href = URL.createObjectURL(
    new Blob(['\ufeff', values.map((r) => r.map(cell).join(';')).join('\r\n')], {
      type: 'text/csv;charset=utf-8',
    }),
  );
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
$('clear').onclick = () => $('log').replaceChildren();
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
    0,
  );
  $('setup').elements.rate.value = '2';
  $('count').value = 10000;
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
  if (e.target.id !== 'route') changeSettings();
};
$('route').onchange = () => {
  if (sim) setupSim();
  else changeSettings();
};
$('swap').onclick = () => {
  const a = $('src').value;
  $('src').value = $('dst').value;
  $('dst').value = a;
  changeSettings();
};
$('defaults').onclick = () => {
  defaults();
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
function scan() {
  if (bench.busy || abortedLink) return;
  scanUntil = bench.now + 800;
  issueCommand(OP.SCAN);
  paint();
}
$('scan').onclick = scan;
function setupSim() {
  abortedLink = false;
  bench = new Coordinator((line) => sim.send(line), log, record, size);
  sim = new BenchSim((line) => bench.ingest(line), num('route'), size);
  offline.forEach((i) => {
    if (i <= size) sim.online(i, false);
  });
  sim.loss(dropEvery);
  lastClock = performance.now();
  sim.step(510);
  bench.tick(510);
  log('Simülasyon · ' + ROUTES[num('route')] + ' · ' + size + ' sanal düğüm.');
  changeSettings();
  scan();
}

// Serial framing never processes a fragment as a complete status.
class SerialLink {
  constructor(port) {
    this.port = port;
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
  send(line) {
    const queuedAt = performance.now();
    this.writes = this.writes
      .then(async () => {
        if (this.closed) return;
        if (performance.now() - queuedAt > 1000) throw new Error('Komut zaman aşımı');
        const timer = setTimeout(() => serialLost(this), 1100);
        try {
          await this.writer.write(new TextEncoder().encode(line));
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
            manager.ingest(fragment);
            fragment = '';
          } else if (fragment.length < 106) fragment += ch;
        }
      }
    } catch {
      /* Handled as disconnect below. */
    } finally {
      this.reader.releaseLock();
      if (!this.closed) serialLost(this);
    }
  }
  async close() {
    this.closed = true;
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
function serialLost(link) {
  if (serial !== link) return;
  abortedLink = true;
  serial = null;
  bench.disconnected();
  log('Seri bağlantı kesildi. Otomatik simülasyona geçilmedi.', 'error');
  link.close();
  toast('Bağlantı kesildi. Yeniden bağlanın.');
  paint();
}
async function connect() {
  if (!navigator.serial) {
    modal(
      'Web Serial kullanılamıyor',
      '<p>Paneli bilgisayarınızda Chrome veya Edge ile açın. Güvenli bağlam ve seri port erişimi gerekir. Simülasyonu çevrimdışı kullanabilirsiniz.</p>',
    );
    return;
  }
  let link;
  try {
    connecting = true;
    paint();
    link = new SerialLink(await navigator.serial.requestPort());
    await link.open();
    serial = link;
    sim = null;
    abortedLink = false;
    dropEvery = 0;
    offline.clear();
    bench = new Coordinator((line) => link.send(line), log, record, size);
    lastClock = performance.now();
    link.listen(bench);
    log('Seri port açıldı · 115200 bit/s. Durum mesajları bekleniyor.');
    scan();
  } catch (e) {
    if (link) await link.close();
    if (e.name !== 'NotFoundError') {
      log('Seri port açılamadı. ' + e.message, 'error');
      toast('Seri port açılamadı.');
    }
  } finally {
    connecting = false;
    paint();
  }
}
$('port').onclick = async () => {
  if (!serial) return connect();
  const prior = serial;
  serial = null;
  abortedLink = true;
  connecting = true;
  paint();
  await prior.close();
  connecting = false;
  setupSim();
};
$('setup').onsubmit = (e) => {
  e.preventDefault();
  if (bench.busy) {
    bench.stop('', true);
    paint();
    return;
  }
  if (abortedLink || connecting) return;
  try {
    bench.start(config());
  } catch (err) {
    toast(err.message);
    log(err.message, 'warn');
  }
  paint();
};

function details(rows) {
  return '<dl>' + rows.map(([k, v]) => '<dt>' + k + '</dt><dd>' + v + '</dd>').join('') + '</dl>';
}
function nodeInfo(id) {
  const n = bench.visible(id),
    down = offline.has(id);
  modal(
    'Düğüm ' + pad(id),
    (n
      ? details([
          ['Durum', ERRORS[n.error] || STATES[n.state]],
          ['Profil', ROUTES[n.route]],
          ['Veri hızı', n.rate + ' Mbit/s'],
          ['TEC / REC', n.tec + ' / ' + n.rec],
          ['TX / RX', fmt(n.tx) + ' / ' + fmt(n.rx)],
          ['UID', n.uid.match(/.{8}/g).join(' ')],
        ])
      : '<p>Düğüm yanıt vermiyor.</p>') +
      (!bench.busy && n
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
      if (!down) bench.nodes.delete(id);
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
        : '<p>Tek bir ağ geçidi ve 1’den başlayarak ardışık adresler beklenir. Seri port sürücüsü ve fiziksel profil kartta hazırlanmış olmalı.</p>') +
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
      issueCommand(OP.RESET);
      bench.clear();
      bench.phase = 'idle';
      log('Tüm düğümlere sıfırlama komutu gönderildi.', 'warn');
    }
  };
};
$('help').onclick = () =>
  modal(
    'Kısa kılavuz',
    '<p><strong>1 · Ağı seçin</strong><br>Simülasyon 40 sanal kartla başlar. Ağ ayarlarından kart sayısını ve yapay paket kaybını değiştirebilirsiniz.</p>' +
      '<p><strong>2 · Uçları belirleyin</strong><br>Düğüm numarasına tıklayıp kaynak veya hedef seçin. Veri hızı tüm hatta uygulanır. Nominal hız 500 kbit/s olarak kalır.</p>' +
      '<p><strong>3 · Testi çalıştırın</strong><br>Tüm kartlar onay verince veri akışı başlar. Sekmeyi ön planda tutun. Sonuçları Geçmiş bölümünden CSV olarak indirin.</p>' +
      '<p><strong>Fiziksel bağlantı</strong><br>Seri port 115200 8N1 ağ geçidi bekler. UART/USB sürücüsü ayrıca bağlanmalıdır. SPI profilleri şu an sadece simülasyonda kullanılabilir. Panel donanım anahtarını değiştirmez.</p>',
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
  g.font = '11px Inter, sans-serif';
  g.fillStyle = '#8d9eb4';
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
  g.strokeStyle = '#293442';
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
  plot('tx', '#48e0c8', []);
  plot('rx', '#b6a0ff', [6, 5]);
  g.restore();
}
function paint() {
  if (!bench) return;
  const busy = bench.busy,
    c = config(),
    s = bench.sample,
    r = bench.result;
  const wired = !!serial;
  $('lab').className = wired ? 'wired' : '';
  $('lab').querySelector('span').textContent = sim ? 'Simülasyon' : wired ? 'Seri port' : 'Bağlantı yok';
  $('lab').querySelector('i').innerHTML = icon(sim ? 'flask' : 'plug');
  $('port').querySelector('span').textContent = wired ? 'Bağlantıyı kes' : 'Seri porta bağlan';
  $('port').title = $('port').textContent;
  $('port').setAttribute('aria-label', $('port').textContent);
  set(
    'footerMode',
    sim
      ? 'Sanal ağ · Fiziksel ölçüm yapılmıyor' + (dropEvery ? ' · Kayıp 1/' + dropEvery : '')
      : wired
        ? 'Seri port · 115200 bit/s · 8N1'
        : 'Seri port kapalı',
  );
  $('lab').disabled =
    $('defaults').disabled =
    $('port').disabled =
    $('fields').disabled =
      busy || connecting;
  $('past').disabled = busy;
  $('scan').disabled = busy || abortedLink || connecting || !!scanUntil;
  $('fast').disabled = c.route % 2 === 0;
  show('rateNote', $('fast').disabled);
  const count = bench.ids.filter((i) => bench.visible(i)).length;
  tag('online', count + ' / ' + size + ' aktif', count === size ? 'good' : 'warn');
  for (const i of bench.ids) {
    const n = bench.visible(i),
      b = $('node' + i);
    const style =
      'node' +
      (i === c.src ? ' source' : i === c.dst ? ' target' : '') +
      (!n ? ' off' : n.state === 5 ? ' fault' : '');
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
  const problems = abortedLink
    ? 'Ağ geçidi bağlı değil.'
    : !sim && c.route > 2
      ? 'MCP2518FD kart sürücüsü bekleniyor.'
      : validate(c, size) || bench.check(c, true);
  const alert = busy ? bench.issue : r?.issue || (!scanUntil ? problems : '');
  show('alert', !!alert);
  set('alert', alert || '');
  const estimate = c.count ? 1 + ((c.count - 1) * c.interval) / 1000 : 0;
  const pct = Math.min(1, s.tx / c.count || 0);
  $('progress').value = pct;
  set('estimate', busy || r ? 'İlerleme · %' + Math.floor(100 * pct) : 'Tahmini gönderim süresi');
  set('time', (busy || r ? timeLabel(bench.duration()) + ' / ' : '') + timeLabel(estimate));
  const start = $('start');
  start.disabled = connecting || bench.phase === 'stopping' || (!busy && (!!problems || !!scanUntil));
  start.classList.toggle('stop', busy);
  start.querySelector('span').textContent = busy
    ? bench.phase === 'stopping'
      ? 'Durduruluyor…'
      : 'Testi durdur'
    : 'Testi başlat';
  start.querySelector('i').innerHTML = icon(busy ? 'stop' : 'play');
  $('export').disabled = !r;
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
    const found = bench.ids.filter((i) => bench.visible(i)).length;
    log(
      'Ağ taraması tamamlandı · ' + found + ' / ' + size + ' düğüm çevrimiçi.',
      found === size ? 'ok' : 'warn',
    );
  }
  if (now - lastPaint > 160) {
    paint();
    lastPaint = now;
  }
}, 25);
