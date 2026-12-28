'use strict';

// Accept continuous hex strings or separated groups of complete bytes.
function readHex(value) {
  const tokens = value.trim().split(/[\s,]+/);
  const out = [];
  for (const t of tokens) {
    const group = t.replace(/^0x/i, '');
    if (!/^(?:[0-9a-fA-F]{2})+$/.test(group)) return null;
    for (let i = 0; i < group.length; i += 2) out.push(parseInt(group.slice(i, i + 2), 16));
  }
  return out;
}
function dumpBytes(bytes) {
  const lines = [];
  for (let i = 0; i < bytes.length; i += 8) lines.push(Array.from(bytes.slice(i, i + 8), hex).join(' '));
  return lines.join('\n');
}
const example = [0xa5, 0x3c, 0xf0, 0x87, 0x5b, 0xd2, 0x69, 0x1e];
function seedBytes(len) {
  return Array.from({ length: len }, (_, i) => (example[i % 8] + Math.floor(i / 8) * 17) & 255);
}
function preview(c) {
  if (c.pattern === 4) return c.payload || [];
  if (c.pattern === 0) return Array.from({ length: c.len }, (_, i) => i);
  if (c.pattern === 1 || c.pattern === 2) return new Array(c.len).fill(c.pattern === 1 ? 0x55 : 0xaa);
  // First xorshift32 frame of the selected run. Prior to a run, use an example.
  let x = (c.run ?? 0x12345678) ^ 0x9e3779b9 || 1;
  return Array.from({ length: c.len }, () => {
    x ^= x << 13;
    x ^= x >>> 17;
    x ^= x << 5;
    return x & 255;
  });
}

class Monitor {
  constructor() {
    this.capacity = 5000;
    this.pageSize = 50;
    this.reset();
  }
  reset() {
    this.records = [];
    this.total = 0;
    this.snapshot = null;
    this.endSnapshot = false;
    this.firstTest = true;
    this.runStart = 0;
    this.page = 0;
    this.dirty = true;
  }
  add(frame) {
    frame.seq = this.total;
    frame.key = frame.dropped
      ? 'dropped'
      : frame.brs
        ? 'data'
        : frame.id === 0x60
          ? 'control'
          : 'status';
    this.records[this.total++ % this.capacity] = frame;
    if (!this.snapshot) this.dirty = true;
  }
  // Only board management data is available over the serial link.
  serial(line, us, route) {
    if (!'SCTD'.includes(line[0])) return;
    const rx = 'ST'.includes(line[0]);
    if (rx && !statusLine(line)) return;
    const src = rx ? parseInt(line.slice(1, 3), 16) : 0;
    const data = Uint8Array.from(line.slice(rx ? 3 : 1, rx ? 99 : 41).match(/../g), (b) =>
      parseInt(b, 16),
    );
    this.add({ us, src, dst: 0, id: rx ? 0x100 + src : 0x60, brs: false, data, host: true, route });
  }
  latest() {
    if (this.snapshot) return this.snapshot;
    const recent = [];
    for (let i = 0; i < this.records.length; i++)
      recent.push(this.records[(this.total - 1 - i) % this.capacity]);
    return recent;
  }
  filtered() {
    const key = $('filter').value;
    const query = $('query').value.trim().toUpperCase().replace(/^0X/, '');
    const start = this.snapshot ? this.snapshotStart : this.runStart;
    return this.latest().filter((f) => {
      // Keep separate test payloads out of the current run view and its CSV.
      if ((key === 'data' || key === 'dropped') && f.seq < start) return false;
      if (key !== 'all' && f.key !== key && !(key === 'data' && f.brs)) return false;
      if (!query) return true;
      if (/^FDCAN[12]$/.test(query)) return 'FDCAN' + f.route === query;
      return query.startsWith('N')
        ? [f.src, f.dst].some((i) => i && addr(i).includes(query))
        : frameId(f).includes(query);
    });
  }
  freeze(state, end = false) {
    if (state && !this.snapshot) this.snapshotStart = this.runStart;
    this.endSnapshot = end;
    this.snapshot = state ? this.latest() : null;
    this.page = 0;
    this.dirty = true;
  }
}
function frameId(f) {
  return f.id.toString(16).toUpperCase().padStart(8, '0');
}
function frameName(f) {
  if (f.dropped) return 'Kayıp';
  if (f.brs) return 'Test verisi';
  if (f.id !== 0x60) return 'Durum';
  return (
    ['', 'Tarama', 'Hazırlık', 'Başlat', 'Durdur', 'Devam', 'Sıfırla', 'Özel HEX'][f.data[0]] || 'Komut'
  );
}
function frameValues(f) {
  return [
    (f.us / 1e6).toFixed(6),
    frameId(f),
    frameName(f),
    f.src ? addr(f.src) : 'PC',
    f.dst ? addr(f.dst) : f.host ? (f.src ? 'PC' : 'Geçit') : f.id === 0x60 ? 'Tümü' : 'Geçit',
    f.brs ? 'Açık' : 'Kapalı',
    LENGTHS.indexOf(f.data.length) + 1,
    f.data.length,
    f.route ? ROUTES[f.route].split(' · ')[0] : '—',
    Array.from(f.data, hex).join(' '),
  ];
}
function inspectFrame(f) {
  const v = frameValues(f);
  const status = f.key === 'status';
  const info = [
    ['Zaman', v[0] + ' s'],
    [f.host ? 'Protokol ID' : 'CAN ID', '0x' + v[1]],
    ['Kanal', v[8]],
    ['Yön', v[3] + ' → ' + v[4]],
    ['Biçim', 'CAN FD · 29 bit · BRS ' + v[5]],
    ['DLC / Boyut', v[6] + ' / ' + v[7] + ' bayt'],
  ];
  if (f.brs) info.push(['Sıra (0’dan)', f.id & 0xfffff]);
  if (status)
    info.push(
      ['Durum', ERRORS[f.data[1]] || STATES[f.data[0]] || '—'],
      ['TEC / REC', f.data[4] + ' / ' + f.data[5]],
    );
  modal(
    v[2],
    details(info) +
      '<pre>' +
      dumpBytes(f.data) +
      '</pre><button id="copyFrame" class="btn">Veriyi kopyala</button><p>' +
      (f.host
        ? 'Geçit protokolü kaydı. Zaman damgası bilgisayara aittir.'
        : f.wire
          ? 'N01 kartının gerçek CAN hattında gördüğü çerçeve. Hedefe ulaştığını Alınan RX sayacı doğrular.'
          : 'Sanal hat kaydı. Gönderim kaydı tek başına teslim onayı sayılmaz.') +
      '</p>',
  );
  $('copyFrame').onclick = () => copyText(v[9]);
}
function showEvents(events) {
  $('events').setAttribute('aria-pressed', events);
  $('frames').setAttribute('aria-pressed', !events);
  show('log', events);
  show('traceTools', !events);
  show('traceScroll', !events);
  document.querySelector('.trace-footer').hidden = events;
  if (!events) drawMonitor(true);
}
function drawMonitor(force = false) {
  if ($('traceScroll').hidden || (!monitor.dirty && !force)) return;
  monitor.dirty = false;
  const frozen = !!monitor.snapshot;
  const idColumn = $('traceScroll').querySelector('thead th:nth-child(2)');
  const wire = wireTrace();
  const title = sim || wire ? 'CAN ID [hex]' : 'Protokol ID';
  if (idColumn.textContent !== title) idColumn.textContent = title;
  for (const option of $('filter').options) {
    if (option.value === 'data') option.disabled = !sim && !wire;
    if (option.value === 'dropped') option.disabled = !sim;
  }
  const list = monitor.filtered();
  monitor.page = Math.max(0, Math.min(monitor.page, Math.ceil(list.length / monitor.pageSize) - 1));
  const start = monitor.page * monitor.pageSize;
  const rows = list.slice(start, start + monitor.pageSize);
  if (!frozen && $('traceScroll').scrollTop > 10) $('traceScroll').scrollTop = 0;
  if (frozen !== $('freeze').classList.contains('selected') || force) {
    $('freeze').classList.toggle('selected', frozen);
    $('freeze').title = frozen ? 'Canlı izlemeye dön' : 'Görüntüyü dondur';
    $('freeze').setAttribute('aria-label', $('freeze').title);
    $('freeze').querySelector('i').innerHTML = icon(frozen ? 'play' : 'pause');
  }
  $('previous').disabled = !start;
  $('next').disabled = start + rows.length >= list.length;
  $('downloadTrace').disabled = !list.length;
  show('noRows', !rows.length);
  set(
    'traceMode',
    (monitor.endSnapshot ? 'Test sonu' : frozen ? 'Donduruldu' : 'Canlı') +
      (sim
        ? ' · Sanal hat'
        : wire
          ? ' · Gerçek CAN hattı' +
            (serial.port.lost ? ' · ' + fmt(serial.port.lost) + ' kayıt gösterilemedi' : '')
          : serial
            ? ' · Geçit mesajları'
            : ' · Bağlantı yok'),
  );
  set(
    'traceCount',
    list.length ? start + 1 + '–' + (start + rows.length) + ' / ' + fmt(list.length) : '0 mesaj',
  );
  // Retain the rows between paints for selection, focus and pointer stability.
  const body = $('traceRows');
  while (body.rows.length > rows.length) body.deleteRow(-1);
  rows.forEach((f, i) => {
    let row = body.rows[i];
    if (!row) {
      row = body.insertRow();
      row.tabIndex = 0;
      for (let k = 0; k < 10; k++) row.insertCell();
      row.onpointerdown = () => {
        row.picked = row.frame;
      };
      row.onclick = (e) => inspectFrame(e.detail && row.picked ? row.picked : row.frame);
      row.onkeydown = (e) => {
        if (e.key === 'Enter') inspectFrame(row.frame);
      };
    }
    if (row.frame === f) return;
    row.frame = f;
    row.className = f.key;
    const values = frameValues(f);
    for (let j = 0; j < values.length; j++) {
      const val = String(values[j]);
      if (row.cells[j].textContent !== val) row.cells[j].textContent = val;
    }
  });
}

function renderBits(g, w, h, c, bytes, offset, hover) {
  g.setLineDash([]);
  g.font = '11px ui-monospace,Consolas,monospace';
  g.textAlign = 'center';
  g.fillStyle = '#516982';
  if (!bytes.length || bytes.length !== c.len) {
    g.fillText('Geçerli bir HEX dizisi girin', w / 2, h / 2);
    return;
  }
  const count = Math.min(bytes.length - offset, 8);
  const x0 = 22,
    x1 = w - 18,
    top = 36,
    bottom = h - 31,
    dx = (x1 - x0) / (8 * count);
  const x = (i) => x0 + i * dx;
  const bit = (i) => (bytes[offset + (i >> 3)] >>> (7 - (i % 8))) & 1;
  const y = (i) => (bit(i) ? top : bottom);
  const grid = (a, b, c, d, color) => {
    g.strokeStyle = color;
    g.lineWidth = 1;
    g.beginPath();
    g.moveTo(a, b);
    g.lineTo(c, d);
    g.stroke();
  };
  g.fillText('1', 8, top + 4);
  g.fillText('0', 8, bottom + 4);
  for (let i = 0; i < count; i++) {
    const cx = x(i * 8);
    g.fillStyle = i % 2 ? '#f2f6fb' : '#f9fbff';
    g.fillRect(cx, 23, 8 * dx, h - 42);
    g.fillStyle = '#184c8e';
    g.fillText(hex(bytes[i + offset]), cx + 4 * dx, 13);
  }
  for (let i = 0; i <= count * 8; i++) {
    const xx = Math.round(x(i)) + 0.5;
    grid(xx, 22, xx, h - 18, i % 8 ? '#e7edf4' : '#c3d1e0');
    if (i % 8 === 0) {
      g.fillStyle = '#5c7087';
      g.fillText(String((i + offset * 8) / c.rate), xx, h - 4);
    }
  }
  for (let i = 0; i <= 4; i++) {
    const yy = Math.round(top + ((bottom - top) * i) / 4) + 0.5;
    grid(x0, yy, x1, yy, '#dbe5ef');
  }
  g.beginPath();
  g.moveTo(x0, y(0));
  g.lineWidth = 2;
  g.strokeStyle = '#155fee';
  g.lineJoin = 'round';
  for (let i = 0; i < count * 8; i++) {
    g.lineTo(x(i), y(i));
    g.lineTo(x(i + 1), y(i));
  }
  g.stroke();
  if (hover != null && hover >= x0 && hover < x1) {
    const i = Math.floor((hover - x0) / dx);
    g.fillStyle = '#1254c825';
    g.fillRect(x(i), 22, dx, h - 40);
    g.fillStyle = '#054cc8';
    g.beginPath();
    g.arc(x(i + 0.5), y(i), 3.2, 0, 2 * Math.PI);
    g.fill();
    const box = $('cursorText');
    box.textContent = 'B' + (offset + Math.floor(i / 8)) + ' · bit ' + (7 - (i % 8)) + ' = ' + bit(i);
    box.style.left = Math.min(w - 125, Math.max(0, hover - 55)) + 'px';
    box.hidden = false;
  }
}
