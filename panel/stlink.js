// ST-LINK/V2 over WebUSB, presented as a byte stream like a serial port.
// Commands follow OpenOCD's stlink_usb.c and pystlink. The CPU is never halted
// or reset, and flash is never written. Memory layout: Core/Inc/bench_swd.h.
'use strict';
const STLINK_USB = [0x3748, 0x374b, 0x3752].map((productId) => ({ vendorId: 0x0483, productId }));
const SWD = {
  base: 0x38000000,
  magic: 0x4c444643,
  version: 2,
  host: 0x40,
  down: 0x80,
  downCap: 1024,
  up: 0x480,
  upCap: 32768,
  trace: 0x8480,
  traceCap: 256,
  traceSize: 76,
};
const pause = (ms) => new Promise((done) => setTimeout(done, ms));
function limit(promise, ms, text) {
  let timer;
  const late = new Promise((_, fail) => {
    timer = setTimeout(() => fail(new Error(text)), ms);
  });
  return Promise.race([promise, late]).finally(() => clearTimeout(timer));
}
const words = (...values) => new Uint8Array(new Uint32Array(values).buffer);

class StlinkProbe {
  constructor(device) {
    this.device = device;
  }
  async open() {
    try {
      await this.start();
    } catch (e) {
      // A program that was closed during a transfer can leave the probe waiting
      // for the rest of it. One USB reset clears that, as OpenOCD does.
      if (!e.usb) throw e;
      for (const step of ['reset', 'close'])
        try {
          await this.device[step]();
        } catch {}
      await this.start();
    }
  }
  async start() {
    const d = this.device;
    await d.open();
    if (!d.configuration) await d.selectConfiguration(1);
    // The V2-1 also has storage and COM interfaces. Pick the vendor one.
    for (const i of d.configuration.interfaces) {
      const alt = i.alternates[0];
      const bulk = (dir) => alt.endpoints.find((e) => e.type === 'bulk' && e.direction === dir);
      if (alt.interfaceClass === 0xff && bulk('in') && bulk('out')) {
        await d.claimInterface(i.interfaceNumber);
        this.in = bulk('in').endpointNumber;
        this.out = bulk('out').endpointNumber;
        break;
      }
    }
    if (!this.out) throw new Error('ST-LINK USB arayüzü bulunamadı.');
    const v = (await this.command([0xf1, 0x80], 6)).getUint16(0);
    this.jtag = (v >> 6) & 63;
    this.name = 'V' + (v >> 12) + 'J' + this.jtag;
    if (this.jtag < 15)
      throw new Error('ST-LINK yazılımı çok eski (' + this.name + '). STM32CubeProgrammer ile güncelleyin.');
  }
  async transfer(request, length) {
    try {
      const r = await limit(request, 1000, 'ST-LINK yanıt vermiyor.');
      if (r.status !== 'ok' || (length && r.data.byteLength < length)) throw new Error('ST-LINK USB hatası.');
      return r.data;
    } catch (e) {
      throw Object.assign(new Error(e.message), { usb: true });
    }
  }
  write(bytes) {
    return this.transfer(this.device.transferOut(this.out, bytes));
  }
  async command(head, replyLength = 0, body) {
    const packet = new Uint8Array(16);
    packet.set(head);
    await this.write(packet);
    if (body) await this.write(body);
    if (!replyLength) return null;
    return this.transfer(this.device.transferIn(this.in, Math.max(64, replyLength)), replyLength);
  }
  async voltage() {
    const r = await this.command([0xf7], 8);
    const ref = r.getUint32(0, true);
    return ref ? (2.4 * r.getUint32(4, true)) / ref : 0;
  }
  async leave() {
    const mode = (await this.command([0xf5], 2)).getUint8(0);
    if (mode === 0) await this.command([0xf3, 0x07]);
    else if (mode === 2) await this.command([0xf2, 0x21]);
    else if (mode === 3) await this.command([0xf4, 0x01]);
  }
  // Returns false if the target does not answer at this clock.
  async attach(divisor) {
    await this.leave();
    if (this.jtag >= 22) await this.command([0xf2, 0x43, divisor & 255, divisor >> 8], 2);
    return (await this.command([0xf2, 0x30, 0xa3], 2)).getUint8(0) === 0x80;
  }
  async status() {
    return (await this.command([0xf2, 0x3e], 12)).getUint8(0);
  }
  memoryCommand(op, address, length) {
    return [0xf2, op, ...words(address), length & 255, length >> 8];
  }
  async retry(action) {
    // Positions are absolute, so repeating a transfer is harmless.
    for (let i = 0; ; ++i) {
      const value = await action();
      const status = await this.status();
      if (status === 0x80) return value;
      if (i === 4) throw new Error('SWD bağlantısı koptu (0x' + hex(status) + '). Kablo ve GND’yi kontrol edin.');
      await pause(i);
    }
  }
  // At most 1 KiB per call without crossing a 1 KiB address boundary.
  async read(address, length) {
    const parts = new Uint8Array(length);
    for (let at = 0; at < length; ) {
      const n = Math.min(length - at, 1024 - ((address + at) & 1023));
      const data = await this.retry(() => this.command(this.memoryCommand(0x07, address + at, n), n));
      parts.set(new Uint8Array(data.buffer, data.byteOffset, n), at);
      at += n;
    }
    return parts;
  }
  async store(address, bytes) {
    for (let at = 0; at < bytes.length; ) {
      const n = Math.min(bytes.length - at, 1024 - ((address + at) & 1023));
      const part = bytes.slice(at, at + n);
      await this.retry(() => this.command(this.memoryCommand(0x08, address + at, n), 0, part));
      at += n;
    }
  }
  async release() {
    try {
      await this.leave();
    } catch {}
    try {
      await this.device.close();
    } catch {}
  }
}

class StlinkPort {
  constructor(device) {
    this.probe = new StlinkProbe(device);
    this.pending = [];
    this.tasks = [];
    this.lost = 0;
    this.onFrame = null;
  }
  async header() {
    const h = await this.probe.read(SWD.base, 36);
    const u = new DataView(h.buffer);
    const at = (i) => u.getUint32(4 * i, true);
    return {
      magic: at(0),
      version: at(1),
      address: at(2) & 255,
      route: (at(2) >> 8) & 255,
      gateway: (at(2) >> 16) & 255,
      state: at(3) & 255,
      ack: at(4),
      upPut: at(5),
      downTake: at(6),
      tracePut: at(7),
      polls: at(8),
    };
  }
  static fault(state, name = 'N01') {
    const text = {
      2: 'adres veya profil ayarı geçersiz.',
      3: 'saat hatası. 20 MHz kristali ve beslemeyi kontrol edin.',
      4: 'donanım hatası verdi. CAN hattını kontrol edip kartı yeniden başlatın.',
      5: 'Bus-Off durumunda. CAN hattını ve sonlandırmayı kontrol edip kartı yeniden başlatın.',
    }[state];
    return text ? name + ' ' + text : '';
  }
  async register(address) {
    const b = await this.probe.read(address, 4);
    return new DataView(b.buffer).getUint32(0, true);
  }
  // Looks at the pins and the CAN controller of one bus. The only write is the
  // weak internal pull of the RX pin, for a few milliseconds.
  async inspect(route) {
    const can = 0x4000a000 + (route - 1) * 0x400;
    // PD0, PD1 and PB9 for FDCAN1. PB12, PB13 and PA3 for FDCAN2.
    const port = route === 1 ? 0x58020c00 : 0x58020400,
      rx = route === 1 ? 0 : 12,
      stbPort = route === 1 ? 0x58020400 : 0x58020000,
      stb = route === 1 ? 9 : 3;
    const level = async () => {
      let high = 0;
      for (let i = 0; i < 8; ++i) high += ((await this.register(port + 0x10)) >>> rx) & 1;
      return high;
    };
    const r = {
      route,
      high: await level(),
      cccr: await this.register(can + 0x18),
      errors: await this.register(can + 0x40),
      status: await this.register(can + 0x44),
      waiting: await this.register(can + 0xcc),
      sent: await this.register(can + 0xd8),
      moder: await this.register(port),
      af: await this.register(port + (route === 1 ? 0x20 : 0x24)),
      txHigh: ((await this.register(port + 0x10)) >>> (rx + 1)) & 1,
      stbSet: ((await this.register(stbPort + 0x14)) >>> stb) & 1,
      stbPin: ((await this.register(stbPort + 0x10)) >>> stb) & 1,
    };
    r.tec = r.errors & 255;
    r.rec = (r.errors >>> 8) & 127;
    // A pin that follows a 40 kOhm pull is not driven by any transceiver.
    const pull = await this.register(port + 0x0c),
      field = 3 << (2 * rx);
    try {
      await this.probe.store(port + 0x0c, words(((pull & ~field) | (1 << (2 * rx))) >>> 0));
      r.up = await level();
      await this.probe.store(port + 0x0c, words(((pull & ~field) | (2 << (2 * rx))) >>> 0));
      r.down = await level();
    } finally {
      await this.probe.store(port + 0x0c, words(pull));
    }
    r.floating = r.up === 8 && r.down === 0;
    r.low = !r.floating && !r.high && !r.up;
    r.code = [
      route, r.high, r.up, r.down, r.txHigh, r.stbSet, r.stbPin,
      ...[r.cccr, r.errors, r.status, r.waiting, r.sent, r.moder, r.af].map((x) => x.toString(16)),
    ].join('-').toUpperCase();
    return r;
  }
  // Faults that keep any board off the bus, in the order of the signal path.
  static wiring(r) {
    if (r.stbSet) return 'yazılım alıcı-vericiyi uykuda tutuyor. Bu bir yazılım sorunudur.';
    if (r.stbPin) return 'STB ucu 0’a inmiyor, alıcı-verici uykuda kalıyor. STB hattını kontrol edin.';
    if (r.floating)
      return 'işlemcinin alıcı ucu (' + (r.route === 1 ? 'PD0' : 'PB12') +
        ') boşta, alıcı-vericiye bağlı değil. Seçici MCP2518FD tarafında olabilir.';
    if (r.low)
      return 'alıcı-verici hattı sürekli dolu gösteriyor. Hatta takılı diğer kartları, CAN_H / CAN_L bağlantısını ve işlemcinin alıcı ucunu kontrol edin.';
    if (!r.txHigh && !r.waiting) return 'işlemcinin gönderme ucu sürekli 0. Uçtaki kısa devreyi kontrol edin.';
    // TCAN1472 below its VCC limit reports an idle bus and drives nothing, so
    // the missing supply looks like this and not like a held bus.
    if (r.off || r.status & 128)
      return (
        'Bus-Off. Kart gönderiyor ama kendi sinyalini geri okuyamıyor. Alıcı-vericinin ' +
        (r.route === 1 ? '5 V' : '3,3 V') +
        ' beslemesini, 120 Ω dirençleri, CAN_H–CAN_L kısa devresini ve gönderme ucunu (' +
        (r.route === 1 ? 'PD1' : 'PB13') +
        ') kontrol edin.'
      );
    return '';
  }
  async portReport(route) {
    const r = await this.inspect(route);
    // The board restarts a controller within a second of its Bus-Off, which
    // clears the counters. Watch it over two of its status messages.
    const can = 0x4000a000 + (route - 1) * 0x400;
    for (let i = 0; i < 12; ++i) {
      const errors = await this.register(can + 0x40);
      r.off ||= !!((await this.register(can + 0x44)) & 128);
      r.tec = Math.max(r.tec, errors & 255);
      r.rec = Math.max(r.rec, (errors >>> 8) & 127);
      await pause(100);
    }
    const count = ' (TEC ' + r.tec + ' / REC ' + r.rec + ')';
    const trouble = StlinkPort.wiring(r);
    if (trouble) return trouble;
    // TXBTO keeps older successes. A high TEC means that the last ones failed.
    if (r.sent && r.tec < 96) return 'N01’i duyuyor ve cevabı hatta onaylanıyor' + count + '.';
    if (r.tec) return 'N01’i duyuyor ama cevabını kimse onaylamıyor' + count + '.';
    if (r.rec) return 'bozuk sinyal duyuyor' + count + '. 120 Ω dirençleri ve CAN_H / CAN_L yönünü kontrol edin.';
    return (
      'N01’den hiçbir şey duymadı' +
      count +
      '. Bu kanalı taradıysanız kartın seçicisini ve CAN bağlantısını kontrol edin.'
    );
  }
  // The same for N01, which has just tried to send a scan. Runs between two
  // steps of the session, since the probe takes one command at a time.
  // off: N01 has reported a Bus-Off since its last successful frame.
  report(route, off) {
    return new Promise((done, fail) =>
      this.tasks.push(async () => {
        try {
          const r = await this.inspect(route),
            count = ' (TEC ' + r.tec + ' / REC ' + r.rec + ')';
          r.off = off;
          const text =
            StlinkPort.wiring(r) ||
            (r.sent && r.tec < 96
              ? 'N01’in mesajı hatta onaylandı' + count + '. N01’in CAN yolu çalışıyor.'
              : r.tec
                ? 'N01 gönderiyor ama hiçbir kart onaylamıyor' + count + '. N01’in uçları sağlam görünüyor, diğer karta bakın.'
                : r.rec
                  ? 'N01 bozuk sinyal duyuyor' + count + '. 120 Ω dirençleri ve CAN_H / CAN_L yönünü kontrol edin.'
                  : 'N01’in uçları sağlam görünüyor ama mesaj gönderilmemiş' + count + '. Sorun yazılımda olabilir, tanı kodunu gönderin.');
          done({ text, code: r.code + (off ? '-OFF' : '') });
        } catch (e) {
          fail(e);
        }
      }),
    );
  }
  // ST-LINK is on another board. Say how that board is doing.
  async peerReport(h) {
    const name = addr(h.address),
      lines = ['ST-LINK ' + name + ' kartına bağlı. Test için N01 kartına bağlayın.'];
    const trouble = StlinkPort.fault(h.state, name);
    if (trouble) return [...lines, trouble].join('\n');
    await pause(20);
    if ((await this.header()).polls === h.polls)
      return [...lines, name + ' işlemcisi çalışmıyor. Kartı yeniden başlatın.'].join('\n');
    lines.push(name + ' yazılımı ve kristali çalışıyor.');
    for (const route of h.route ? [h.route] : [1, 2])
      lines.push('FDCAN' + route + ': ' + (await this.portReport(route).catch(() => 'durumu okunamadı.')));
    return lines.join('\n');
  }
  async open() {
    try {
      await this.attach();
    } catch (e) {
      await this.probe.release();
      throw e;
    }
    this.readable = new ReadableStream({
      start: (c) => {
        this.stream = c;
      },
      cancel: () => {
        this.closing = true;
      },
    });
    this.writable = new WritableStream({
      write: (bytes) => new Promise((done, fail) => this.pending.push({ bytes, done, fail })),
    });
    this.loop = this.run();
  }
  async attach() {
    const probe = this.probe;
    await probe.open();
    let found = false,
      h;
    // 1.8 MHz, then slower for long or loose programming cables.
    for (const divisor of [1, 3, 7]) {
      if (!(await probe.attach(divisor))) continue;
      found = true;
      try {
        h = await this.header();
        if (h.magic === SWD.magic) break;
      } catch {
        h = null;
      }
    }
    if (!found) {
      const v = await probe.voltage().catch(() => 0);
      throw new Error(
        'Karta SWD ile ulaşılamadı. Kart beslemesini, SWCLK, SWDIO ve GND bağlantılarını kontrol edin.' +
          (v ? ' Ölçülen hedef gerilimi ' + v.toFixed(1) + ' V.' : ''),
      );
    }
    if (!h) throw new Error('Kart belleği okunamadı. SWD kablosunu ve beslemeyi kontrol edin.');
    if (h.magic !== SWD.magic || h.version !== SWD.version)
      throw new Error('Kartta ST-LINK destekli yazılım yok. Güncel N01.hex dosyasını yükleyin.');
    if (!h.gateway) throw new Error(await this.peerReport(h));
    const trouble = StlinkPort.fault(h.state);
    if (trouble) throw new Error(trouble);
    await pause(20);
    if ((await this.header()).polls === h.polls)
      throw new Error('N01 işlemcisi çalışmıyor. Kartı yeniden başlatın ve diğer hata ayıklayıcıları kapatın.');
    this.session = (crypto.getRandomValues(new Uint32Array(1))[0] | 1) >>> 0;
    this.upTake = this.downPut = this.traceTake = 0;
    await probe.store(SWD.base + SWD.host, words(0, 0, 0));
    await pause(5);
    await probe.store(SWD.base + SWD.host, words(this.session));
    for (let i = 0; i < 50; ++i) {
      if ((await this.header()).ack === this.session) return;
      await pause(10);
    }
    throw new Error('N01 bağlantı isteğini kabul etmedi. Kartı yeniden başlatın.');
  }
  async ring(base, capacity, from, length) {
    const at = from % capacity,
      first = Math.min(length, capacity - at);
    const head = await this.probe.read(base + at, first);
    if (first === length) return head;
    const all = new Uint8Array(length);
    all.set(head);
    all.set(await this.probe.read(base, length - first), first);
    return all;
  }
  // Status first, commands second, then as much bus traffic as time allows.
  async step() {
    const h = await this.header();
    // A stopped session can still hold the final fault report.
    const alive = h.ack === this.session;
    if (!alive)
      throw new Error(
        h.magic === SWD.magic && h.ack === 0 && h.upPut
          ? 'Panel verileri zamanında okuyamadı. Sekmeyi ön planda tutup yeniden bağlanın.'
          : 'N01 yeniden başladı veya beslemesi kesildi.',
      );
    let busy = false;
    const ready = (h.upPut - this.upTake) >>> 0;
    if (ready > SWD.upCap) throw new Error('N01 ile bağlantı verisi bozuldu.');
    if (ready) {
      // Whole words only on the wire. The extra bytes are ignored.
      const skip = this.upTake & 3,
        size = Math.min((ready + skip + 3) & ~3, 4096);
      const usable = Math.min(ready, size - skip);
      const data = await this.ring(SWD.base + SWD.up, SWD.upCap, (this.upTake - skip) >>> 0, size);
      this.upTake = (this.upTake + usable) >>> 0;
      await this.probe.store(SWD.base + SWD.host + 4, words(this.upTake));
      this.stream.enqueue(data.slice(skip, skip + usable));
      busy = true;
    }
    const job = this.pending[0];
    if (job) {
      const padded = new Uint8Array((job.bytes.length + 3) & ~3);
      padded.set(job.bytes);
      if (SWD.downCap - ((this.downPut - h.downTake) >>> 0) >= padded.length) {
        const at = this.downPut % SWD.downCap,
          first = Math.min(padded.length, SWD.downCap - at);
        await this.probe.store(SWD.base + SWD.down + at, padded.slice(0, first));
        if (first < padded.length) await this.probe.store(SWD.base + SWD.down, padded.slice(first));
        this.downPut = (this.downPut + padded.length) >>> 0;
        await this.probe.store(SWD.base + SWD.host + 8, words(this.downPut));
        this.pending.shift();
        job.done();
      }
      busy = true;
    }
    const task = this.tasks.shift();
    if (task) await task();
    busy = (await this.frames(h.tracePut)) || busy;
    const trouble = StlinkPort.fault(h.state);
    if (trouble && !ready) throw new Error(trouble);
    return busy;
  }
  async frames(put) {
    const drop = (n) => {
      this.lost += n;
      this.traceTake = (this.traceTake + n) >>> 0;
    };
    let waiting = (put - this.traceTake) >>> 0;
    if (!waiting) return false;
    // Leave a margin, since the board keeps writing during the transfer.
    if (waiting > SWD.traceCap - 64) {
      drop(waiting - (SWD.traceCap - 128));
      waiting = SWD.traceCap - 128;
    }
    const first = this.traceTake % SWD.traceCap;
    const count = Math.min(waiting, 40, SWD.traceCap - first);
    const data = await this.probe.read(SWD.base + SWD.trace + first * SWD.traceSize, count * SWD.traceSize);
    const now = (await this.header()).tracePut;
    // Records overwritten during the read could mix two frames.
    const stale = Math.min(count, Math.max(0, ((now - this.traceTake) >>> 0) - (SWD.traceCap - 1)));
    const view = new DataView(data.buffer);
    for (let i = stale; i < count; ++i) {
      const at = i * SWD.traceSize,
        info = view.getUint32(at + 8, true);
      const us = view.getUint32(at, true);
      this.us = this.us == null ? 0 : this.us + ((us - this.lastUS) >>> 0);
      this.lastUS = us;
      this.onFrame?.({
        us: this.us,
        id: view.getUint32(at + 4, true),
        brs: !!(info & 256),
        sent: !!(info & 512),
        route: info & 1024 ? 2 : 1,
        data: data.slice(at + 12, at + 12 + Math.min(64, info & 255)),
      });
    }
    this.lost += stale;
    this.traceTake = (this.traceTake + count) >>> 0;
    return true;
  }
  async run() {
    try {
      while (!this.closing) if (!(await this.step())) await pause(4);
    } catch (e) {
      this.reason = this.reason || e.message;
    }
    for (const job of this.pending.splice(0)) job.fail(new Error('closed'));
    try {
      this.stream.close();
    } catch {}
  }
  async close() {
    this.closing = true;
    if (!this.loop) return; // open() failed and has released the probe.
    await this.loop;
    try {
      await this.probe.store(SWD.base + SWD.host, words(0));
    } catch {}
    await this.probe.release();
  }
}
