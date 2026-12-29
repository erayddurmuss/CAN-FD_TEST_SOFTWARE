// Strict WebUSB model of an ST-LINK/V2 (0483:3748) for tests only. Command
// codes and rules follow OpenOCD's stlink_usb.c. Memory access is delegated,
// so the same model serves the browser test and the emulated STM32 images.
'use strict';
class FakeStlink {
  constructor({ read, write, version = 0x2947, reachable = () => true, waitEvery = 0, stuck = false }) {
    Object.assign(this, { read, write, version, reachable, waitEvery, stuck });
    this.mode = 1;
    this.status = 0x80;
    this.replies = [];
    this.transfers = 0;
    this.log = new Set();
    this.vendorId = 0x0483;
    this.productId = 0x3748;
    this.configuration = null;
  }
  must(ok, text) {
    if (ok) return;
    FakeStlink.violation = text;
    throw new Error('Protocol violation: ' + text);
  }
  async open() {
    this.opened = true;
  }
  async close() {
    this.opened = this.claimed = false;
  }
  async reset() {
    this.must(this.opened, 'reset');
    this.stuck = false;
    this.replies = [];
    this.expect = null;
    this.mode = 1;
  }
  async selectConfiguration(n) {
    this.must(n === 1, 'configuration');
    const endpoint = (endpointNumber, direction) => ({ endpointNumber, direction, type: 'bulk' });
    this.configuration = {
      interfaces: [
        {
          interfaceNumber: 0,
          alternates: [
            { interfaceClass: 255, endpoints: [endpoint(1, 'in'), endpoint(2, 'out'), endpoint(3, 'in')] },
          ],
        },
      ],
    };
  }
  async claimInterface(n) {
    this.must(this.opened && n === 0, 'claim');
    this.claimed = true;
  }
  unplug() {
    this.gone = true;
  }
  check() {
    if (this.gone) throw new DOMException('The device was disconnected.', 'NotFoundError');
    this.must(this.opened && this.claimed, 'closed device');
  }
  async transferOut(ep, bytes) {
    this.check();
    if (this.stuck) return new Promise(() => {});
    this.must(ep === 2, 'OUT endpoint');
    const b = Uint8Array.from(bytes);
    if (this.expect) {
      const { address, length } = this.expect;
      this.expect = null;
      this.must(b.length === length, 'write length');
      if (this.access()) await this.write(address, b);
    } else {
      this.must(b.length === 16, 'command size');
      this.must(!this.replies.length, 'unread reply');
      await this.command(b);
    }
    return { status: 'ok', bytesWritten: b.length };
  }
  async transferIn(ep, length) {
    this.check();
    this.must(ep === 1 && this.replies.length === 1, 'IN without reply');
    const data = this.replies.shift();
    this.must(length >= data.length, 'babble');
    // A copy at a nonzero offset, as WebUSB makes no promise about it.
    const copy = new Uint8Array(data.length + 8);
    copy.set(data, 8);
    return { status: 'ok', data: new DataView(copy.buffer, 8, data.length) };
  }
  access() {
    const wait = this.waitEvery && ++this.transfers % this.waitEvery === 0;
    this.status = !this.reachable() ? 0x14 : wait ? 0x10 : 0x80;
    return this.status === 0x80;
  }
  reply(...bytes) {
    this.replies.push(Uint8Array.from(bytes));
  }
  async command(b) {
    const v = new DataView(b.buffer);
    if (b[0] === 0xf1) return this.reply(this.version >> 8, this.version & 255, 0x83, 4, 0x48, 0x37);
    if (b[0] === 0xf5) return this.reply(this.mode, 0);
    if (b[0] === 0xf7) return this.reply(0xd0, 5, 0, 0, 0xff, 7, 0, 0);
    this.must(b[0] === 0xf2, 'command ' + b[0]);
    this.log.add(b[1]);
    if (b[1] === 0x21) {
      this.mode = 1;
      return;
    }
    if (b[1] === 0x43) {
      this.must(this.mode !== 2 && [0, 1, 2, 3, 7].includes(v.getUint16(2, true)), 'frequency');
      return this.reply(0x80, 0);
    }
    if (b[1] === 0x30) {
      this.must(b[2] === 0xa3, 'SWD entry');
      if (this.reachable()) this.mode = 2;
      return this.reply(this.reachable() ? 0x80 : 0x15, 0);
    }
    this.must(this.mode === 2, 'debug mode');
    if (b[1] === 0x3e) return this.reply(this.status, ...new Array(11).fill(0));
    const address = v.getUint32(2, true),
      length = v.getUint16(6, true);
    // Only plain memory access. Halting, resetting or flashing is an error.
    this.must(b[1] === 7 || b[1] === 8, 'debug command ' + b[1]);
    this.must(!(address & 3) && !(length & 3) && length, 'alignment');
    this.must((address & 1023) + length <= 1024, 'crosses 1 KiB');
    // Single registers of both CAN controllers and of GPIO A, B and D. The
    // only register that may be written is the pull of the port with RX.
    const pull = address === 0x58020c0c || address === 0x5802040c;
    const register = length === 4 && ((address >= 0x4000a000 && address < 0x4000a800) ||
      (address >= 0x58020000 && address < 0x58021000));
    this.must((address >= 0x38000000 && address + length <= 0x38010000) || (register && (b[1] === 7 || pull)),
      'outside SRAM4');
    this.must(b.slice(8).every((x) => !x), 'AP number');
    if (b[1] === 8) {
      const host = address >= 0x38000040 && address + length <= 0x38000480;
      this.must(host || pull, 'write outside host area');
      this.expect = { address, length };
    } else {
      const data = this.access() ? await this.read(address, length) : new Uint8Array(length);
      this.replies.push(Uint8Array.from(data));
    }
  }
}
if (typeof module !== 'undefined') module.exports = FakeStlink;
