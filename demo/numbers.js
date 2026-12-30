/* A small neural network that reads one number, trained with PyTorch in training/train_numbers.py.
   The same steps as billmil/reading/numbers.py. No library is needed. */
'use strict';
const Numbers = (() => {
  const LETTERS = '0123456789০১২৩৪৫৬৭৮৯৳.,/-:%()xABCDEFGHIJKLMNOPQRSTUVWXYZ', HIGH = 32, WIDEST = 320, MARGIN = 0.2;
  const TWINS = { '০': '0O', '৪': '8', 0: '০O', 8: '৪', 1: 'I' };  // shapes that look the same in two scripts
  let layers = null;

  /* half: the 16-bit numbers of weights.bin */
  function unpack(shapes, half) {
    const wide = (h) => { const e = (h >> 10) & 31, m = h & 1023, s = h & 32768 ? -1 : 1; return e ? s * 2 ** (e - 15) * (1 + m / 1024) : s * 2 ** -14 * (m / 1024); };
    let at = 0;
    layers = shapes.map((x) => {
      const take = (shape) => { const n = shape.reduce((a, b) => a * b, 1), out = Float32Array.from({ length: n }, (_, i) => wide(half[at + i])); at += n; return out; };
      return { shape: x.w, w: take(x.w), b: take(x.b), pool: x.pool, flatten: x.flatten };
    });
  }
  async function load(folder = 'numbers/') {
    if (layers) return;
    const [shapes, bytes] = await Promise.all([fetch(`${folder}layers.json`).then((r) => r.json()), fetch(`${folder}weights.bin`).then((r) => r.arrayBuffer())]);
    unpack(shapes, new Uint16Array(bytes));
  }
  /* grey: rows × columns, 0 is black. Dark letters become 1 and paper 0. */
  function clean(grey) {
    const s = Float32Array.from(grey).sort(), at = (q) => { const p = (s.length - 1) * q, i = Math.floor(p); return s[i] + (s[Math.min(i + 1, s.length - 1)] - s[i]) * (p - i); };
    const dark = at(0.02), light = at(0.9), gap = Math.max(light - dark, 20);
    return Float32Array.from(grey, (v) => Math.min(Math.max((light - v) / gap, 0), 1));
  }
  function conv(x, { shape: [out, into, kh, kw], w, b }) {
    const [, h, wide] = x.size, y = new Float32Array(out * h * wide), ph = kh >> 1, pw = kw >> 1;
    for (let o = 0; o < out; o += 1) {
      const from = o * h * wide;
      y.fill(b[o], from, from + h * wide);
      for (let i = 0; i < into; i += 1) for (let r = 0; r < kh; r += 1) for (let c = 0; c < kw; c += 1) {
        const k = w[((o * into + i) * kh + r) * kw + c], dy = r - ph, dx = c - pw;
        const left = Math.max(0, -dx), right = Math.min(wide, wide - dx);
        for (let row = Math.max(0, -dy); row < Math.min(h, h - dy); row += 1) {
          const a = from + row * wide, q = (i * h + row + dy) * wide + dx;
          for (let col = left; col < right; col += 1) y[a + col] += k * x.data[q + col];
        }
      }
    }
    return { data: y, size: [out, h, wide] };
  }
  function pool(x, [ph, pw]) {
    const [n, h, w] = x.size, H = Math.floor(h / ph), W = Math.floor(w / pw), y = new Float32Array(n * H * W).fill(-Infinity);
    for (let c = 0; c < n; c += 1) for (let r = 0; r < H * ph; r += 1) for (let q = 0; q < W * pw; q += 1) {
      const to = (c * H + Math.floor(r / ph)) * W + Math.floor(q / pw), v = x.data[(c * h + r) * w + q];
      if (v > y[to]) y[to] = v;
    }
    return { data: y, size: [n, H, W] };
  }
  /* picture: a cleaned Float32Array of 32 rows. Returns a score for every letter at every step. */
  function look(picture, wide) {
    let x = { data: picture, size: [1, HIGH, wide] };
    layers.forEach((layer, n) => {
      x = conv(x, layer);
      if (n < layers.length - 1) x.data = x.data.map((v) => (v > 0 ? v : 0));
      if (layer.pool[0] * layer.pool[1] > 1) x = pool(x, layer.pool);
      if (layer.flatten) x.size = [x.size[0] * x.size[1], 1, x.size[2]];
    });
    return x;
  }
  /* The best text and how sure the network is. A forbidden letter counts for its allowed twin. */
  function decode(x, allowed = LETTERS) {
    const [n, , steps] = x.size, open = Array.from({ length: n }, (_, k) => k === 0 || allowed.includes(LETTERS[k - 1])), twins = [];
    for (const [c, others] of Object.entries(TWINS)) if (allowed.includes(c)) for (const o of others) if (!allowed.includes(o)) twins.push([LETTERS.indexOf(c) + 1, LETTERS.indexOf(o) + 1]);
    let text = '', sure = 1, last = 0;
    for (let s = 0; s < steps; s += 1) {
      const p = Array.from({ length: n }, (_, k) => x.data[k * steps + s]), high = Math.max(...p);
      let all = 0, best = 0;
      p.forEach((v, k) => { p[k] = Math.exp(v - high); all += p[k]; });
      p.forEach((v, k) => { p[k] = v / all; });
      twins.forEach(([to, from]) => { p[to] += p[from]; });
      for (let k = 1; k < n; k += 1) if (open[k] && p[k] > p[best]) best = k;
      if (best && best !== last) text += LETTERS[best - 1];
      last = best; sure = Math.min(sure, p[best]);
    }
    return [text, 100 * sure];
  }
  /* image: anything a canvas can draw */
  function read(image, words, allowed) {
    const c = document.createElement('canvas'), g = c.getContext('2d', { willReadFrequently: true });
    return words.map((w) => {
      const m = (w.y1 - w.y0) * MARGIN, x = Math.trunc(w.x0 - m), y = Math.trunc(w.y0 - m), cw = Math.trunc(w.x1 + m) + 1 - x, ch = Math.trunc(w.y1 + m) + 1 - y;
      const wide = Math.min(Math.max(Math.round(cw * HIGH / Math.max(ch, 1)), 8), WIDEST);
      c.width = wide; c.height = HIGH; g.imageSmoothingQuality = 'high'; g.fillStyle = '#000'; g.fillRect(0, 0, wide, HIGH);
      g.drawImage(image, x, y, cw, ch, 0, 0, wide, HIGH);
      const d = g.getImageData(0, 0, wide, HIGH).data;
      const seen = look(clean(Float32Array.from({ length: wide * HIGH }, (_, i) => 0.299 * d[i * 4] + 0.587 * d[i * 4 + 1] + 0.114 * d[i * 4 + 2])), wide);
      return allowed.map((a) => decode(seen, a));
    });
  }
  return { load, unpack, clean, look, decode, read };
})();
if (typeof module !== 'undefined') module.exports = Numbers;
