/* A virtual serial endpoint. One isolated WASM memory per network. */
(() => {
  let firmware;
  const encoder = new TextEncoder();
  const decoder = new TextDecoder();

  function range(value, lo, hi) {
    if (!Number.isInteger(value) || value < lo || value > hi) {
      throw new RangeError(`Geçersiz simülasyon değeri: ${value}`);
    }
    return value;
  }

  globalThis.BenchSim = class BenchSim {
    constructor(onLine, route = 1, size = 40) {
      if (!firmware) {
        const bytes = Uint8Array.from(atob(globalThis.BenchFirmware), (c) => c.charCodeAt(0));
        firmware = new WebAssembly.Module(bytes);
      }
      this.wasm = new WebAssembly.Instance(firmware).exports;
      this.onLine = onLine;
      this.size = range(size, 1, 40);
      if (!this.wasm.init(range(route, 1, 4), size)) {
        throw new Error('Sanal düğümler başlatılamadı.');
      }
      this.input = new Uint8Array(this.wasm.memory.buffer, this.wasm.input(), 64);
      this.output = new Uint8Array(this.wasm.memory.buffer, this.wasm.output());
      this.lines = [];
      this.reading = false;
    }

    flush() {
      const count = this.wasm.drain();
      if (this.onFrame && count) {
        const view = new DataView(this.wasm.memory.buffer, this.wasm.trace());
        for (let i = 0; i < count; i++) {
          const o = 80 * i;
          this.onFrame({
            us: Number(view.getBigUint64(o, true)),
            id: view.getUint32(o + 8, true),
            src: view.getUint8(o + 12),
            dst: view.getUint8(o + 13),
            data: new Uint8Array(view.buffer, view.byteOffset + o + 16, view.getUint8(o + 14)).slice(),
            brs: !!(view.getUint8(o + 15) & 1),
            dropped: !!(view.getUint8(o + 15) & 2),
          });
        }
      }
      const length = this.wasm.read();
      if (length < 0) throw new Error('Sanal veri yolu tamponu doldu.');
      if (!length) return;
      const lines = decoder.decode(this.output.subarray(0, length)).split('\n');
      for (const line of lines) if (line) this.lines.push(line + '\n');
      if (this.reading) return;
      this.reading = true;
      try {
        while (this.lines.length) this.onLine(this.lines.shift());
      } finally {
        this.reading = false;
      }
    }

    send(line) {
      const bytes = encoder.encode(line);
      for (let i = 0; i < bytes.length; i += this.input.length) {
        const part = bytes.subarray(i, i + this.input.length);
        this.input.set(part);
        this.wasm.send(part.length);
        this.flush();
      }
    }

    step(ms) {
      let remaining = range(Math.round(ms * 1000), 0, 3600000000);
      while (remaining) {
        const us = Math.min(remaining, 100000);
        this.wasm.step(us);
        remaining -= us;
        this.flush();
      }
    }

    online(id, enabled) {
      if (!this.wasm.online(range(id, 1, this.size), Number(!!enabled))) {
        throw new Error('Sanal düğüm yeniden başlatılamadı.');
      }
    }

    loss(n) {
      this.wasm.loss(range(n, 0, 1000000));
    }

    errors(id, tec, rec, busOff) {
      this.wasm.errors(
        range(id, 1, this.size),
        range(tec, 0, 255),
        range(rec, 0, 255),
        Number(!!busOff),
      );
    }
  };
})();
