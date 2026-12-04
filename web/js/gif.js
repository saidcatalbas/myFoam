// myFoam — animated GIF (GIF89a) encoder without libraries.
//   const g = new GifEncoder(w, h, { loop: 0 });
//   g.addFrame(imageData.data, { delay: 10 });      // RGBA bytes, delay in 1/100 s
//   const bytes = g.finish();                        // Uint8Array -> new Blob([bytes], { type: 'image/gif' })
// Every frame gets its own 256-colour table (median-cut quantisation on a 5-5-5 bit histogram, no dithering), so
// colour maps keep their full range in every frame. Image data is compressed with the variable-length-code LZW of
// the GIF specification.

class ByteWriter {
  constructor(size = 1 << 16) { this.buf = new Uint8Array(size); this.n = 0; }
  ensure(k) {
    if (this.n + k <= this.buf.length) return;
    let s = this.buf.length * 2;
    while (s < this.n + k) s *= 2;
    const b = new Uint8Array(s);
    b.set(this.buf.subarray(0, this.n));
    this.buf = b;
  }
  byte(v) { this.ensure(1); this.buf[this.n++] = v & 0xff; }
  u16(v) { this.ensure(2); this.buf[this.n++] = v & 0xff; this.buf[this.n++] = (v >> 8) & 0xff; }
  bytes(arr) { this.ensure(arr.length); this.buf.set(arr, this.n); this.n += arr.length; }
  str(s) { for (let i = 0; i < s.length; i++) this.byte(s.charCodeAt(i)); }
  result() { return this.buf.slice(0, this.n); }
}

/**
 * Median-cut palette of an RGBA image.
 * @returns {{palette: Uint8Array (256*3), lut: Int16Array (32768 -> palette index)}}
 */
export function quantize(rgba, maxColors = 256) {
  const hist = new Uint32Array(32768);
  const n = rgba.length >> 2;
  for (let i = 0, p = 0; i < n; i++, p += 4) {
    hist[((rgba[p] >> 3) << 10) | ((rgba[p + 1] >> 3) << 5) | (rgba[p + 2] >> 3)]++;
  }
  const used = [];
  for (let k = 0; k < 32768; k++) if (hist[k]) used.push(k);
  const comp = (k, c) => (c === 0 ? (k >> 10) & 31 : c === 1 ? (k >> 5) & 31 : k & 31);
  // boxes: [start, end) ranges of `used`
  const boxes = [{ a: 0, b: used.length }];
  const spread = (box) => {
    let best = -1, ch = 0;
    for (let c = 0; c < 3; c++) {
      let lo = 31, hi = 0;
      for (let i = box.a; i < box.b; i++) { const v = comp(used[i], c); if (v < lo) lo = v; if (v > hi) hi = v; }
      if (hi - lo > best) { best = hi - lo; ch = c; }
    }
    return { range: best, ch };
  };
  while (boxes.length < maxColors) {
    // split the box with the largest population-weighted range
    let bi = -1, bscore = 0, bch = 0;
    for (let i = 0; i < boxes.length; i++) {
      const bx = boxes[i];
      if (bx.b - bx.a < 2) continue;
      const s = spread(bx);
      if (s.range === 0) continue;
      let pop = 0;
      for (let j = bx.a; j < bx.b; j++) pop += hist[used[j]];
      const score = s.range * Math.sqrt(pop);
      if (score > bscore) { bscore = score; bi = i; bch = s.ch; }
    }
    if (bi < 0) break;
    const bx = boxes[bi];
    const sub = used.slice(bx.a, bx.b).sort((x, y) => comp(x, bch) - comp(y, bch));
    for (let j = 0; j < sub.length; j++) used[bx.a + j] = sub[j];
    let total = 0;
    for (let j = bx.a; j < bx.b; j++) total += hist[used[j]];
    let acc = 0, m = bx.a;
    for (; m < bx.b - 1; m++) { acc += hist[used[m]]; if (acc * 2 >= total) { m++; break; } }
    if (m <= bx.a) m = bx.a + 1;
    if (m >= bx.b) m = bx.b - 1;
    boxes.splice(bi, 1, { a: bx.a, b: m }, { a: m, b: bx.b });
  }
  const palette = new Uint8Array(256 * 3);
  const lut = new Int16Array(32768).fill(-1);
  boxes.forEach((bx, i) => {
    let r = 0, g = 0, b = 0, w = 0;
    for (let j = bx.a; j < bx.b; j++) {
      const k = used[j], c = hist[k];
      r += (((k >> 10) & 31) * 8 + 4) * c; g += (((k >> 5) & 31) * 8 + 4) * c; b += ((k & 31) * 8 + 4) * c; w += c;
      lut[k] = i;
    }
    if (w) { palette[i * 3] = Math.round(r / w); palette[i * 3 + 1] = Math.round(g / w); palette[i * 3 + 2] = Math.round(b / w); }
  });
  return { palette, lut, colors: boxes.length };
}

/** GIF LZW compression of palette indices -> data sub-blocks (without the terminator). */
export function lzw(indices, minCodeSize, out) {
  const clear = 1 << minCodeSize, eoi = clear + 1;
  let codeSize = minCodeSize + 1;
  let next = eoi + 1;
  // open-addressing hash: key = prefix * 256 + byte
  const HSIZE = 5003;
  const hkey = new Int32Array(HSIZE);
  const hcode = new Int32Array(HSIZE);
  hkey.fill(-1);
  let cur = 0, bits = 0;
  const block = new Uint8Array(255);
  let bl = 0;
  const flushByte = (v) => { block[bl++] = v; if (bl === 255) { out.byte(255); out.bytes(block); bl = 0; } };
  const emit = (code) => {
    cur |= code << bits;
    bits += codeSize;
    while (bits >= 8) { flushByte(cur & 0xff); cur >>>= 8; bits -= 8; }
  };
  emit(clear);
  if (!indices.length) { emit(eoi); if (bits > 0) flushByte(cur & 0xff); if (bl) { out.byte(bl); out.bytes(block.subarray(0, bl)); } return; }
  let prefix = indices[0];
  for (let i = 1; i < indices.length; i++) {
    const c = indices[i];
    const key = prefix * 256 + c;
    let h = ((c << 4) ^ prefix) % HSIZE;
    let found = -1;
    while (hkey[h] !== -1) {
      if (hkey[h] === key) { found = hcode[h]; break; }
      h = h + 1 === HSIZE ? 0 : h + 1;
    }
    if (found >= 0) { prefix = found; continue; }
    emit(prefix);
    if (next < 4096) {
      hkey[h] = key; hcode[h] = next++;
      if (next > (1 << codeSize) && codeSize < 12) codeSize++;
    } else {
      emit(clear);
      hkey.fill(-1);
      codeSize = minCodeSize + 1;
      next = eoi + 1;
    }
    prefix = c;
  }
  emit(prefix);
  // the decoder adds the entry of the last code before it reads EOI: widen the same way it does
  if (next >= (1 << codeSize) && codeSize < 12 && next < 4096) codeSize++;
  emit(eoi);
  if (bits > 0) flushByte(cur & 0xff);
  if (bl) { out.byte(bl); out.bytes(block.subarray(0, bl)); }
}

export class GifEncoder {
  /** @param {number} width @param {number} height @param {{loop?: number}} [o] loop 0 = forever, -1 = play once */
  constructor(width, height, o = {}) {
    this.w = width | 0;
    this.h = height | 0;
    this.out = new ByteWriter(Math.max(1 << 16, this.w * this.h));
    this.frames = 0;
    const out = this.out;
    out.str('GIF89a');
    out.u16(this.w); out.u16(this.h);
    out.byte(0x70);     // no global colour table, colour resolution 8 bits
    out.byte(0); out.byte(0);
    const loop = o.loop === undefined ? 0 : o.loop;
    if (loop >= 0) {   // NETSCAPE2.0 looping extension
      out.byte(0x21); out.byte(0xff); out.byte(11); out.str('NETSCAPE2.0');
      out.byte(3); out.byte(1); out.u16(loop); out.byte(0);
    }
  }

  /** @param {Uint8ClampedArray|Uint8Array} rgba width*height*4 bytes @param {{delay?: number}} [o] delay in 1/100 s */
  addFrame(rgba, o = {}) {
    const n = this.w * this.h;
    if (rgba.length < n * 4) throw new Error('GifEncoder: frame has the wrong size');
    const { palette, lut } = quantize(rgba);
    const idx = new Uint8Array(n);
    for (let i = 0, p = 0; i < n; i++, p += 4) idx[i] = lut[((rgba[p] >> 3) << 10) | ((rgba[p + 1] >> 3) << 5) | (rgba[p + 2] >> 3)];
    const out = this.out;
    // graphic control extension: disposal "leave in place", no transparency
    out.byte(0x21); out.byte(0xf9); out.byte(4); out.byte(0x04); out.u16(Math.max(2, Math.round(o.delay ?? 10))); out.byte(0); out.byte(0);
    // image descriptor with a local 256-colour table
    out.byte(0x2c); out.u16(0); out.u16(0); out.u16(this.w); out.u16(this.h); out.byte(0x87);
    out.bytes(palette);
    out.byte(8);
    lzw(idx, 8, out);
    out.byte(0);
    this.frames++;
  }

  finish() {
    this.out.byte(0x3b);
    return this.out.result();
  }
}

/** Count the frames (image descriptors) of GIF bytes; null when the data is not a GIF. Walks the block structure. */
export function gifFrameCount(bytes) {
  const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  const sig = String.fromCharCode(...b.subarray(0, 6));
  if (sig !== 'GIF89a' && sig !== 'GIF87a') return null;
  let p = 13;
  if (b[10] & 0x80) p += 3 * (1 << ((b[10] & 7) + 1));
  let frames = 0;
  const skipBlocks = () => { while (p < b.length && b[p] !== 0) p += b[p] + 1; p++; };
  while (p < b.length) {
    const t = b[p++];
    if (t === 0x3b) return frames;
    if (t === 0x21) { p++; skipBlocks(); continue; }
    if (t === 0x2c) {
      const flags = b[p + 8];
      p += 9;
      if (flags & 0x80) p += 3 * (1 << ((flags & 7) + 1));
      p++;           // LZW minimum code size
      skipBlocks();
      frames++;
      continue;
    }
    return null;
  }
  return null;
}
