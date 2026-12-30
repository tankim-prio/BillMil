/* Reads your own photo or PDF inside the browser. The file is never uploaded.
   The reading engine (about 8 MB) is fetched only when you use it. */
'use strict';
const Own = (() => {
  const CDN = 'https://cdn.jsdelivr.net/npm/';
  const PDF = `${CDN}pdfjs-dist@6.5.438/build/`;
  const MOST_BYTES = 10_000_000, MOST_PAGES = 5;
  const BOTH = ['eng', 'ben'];
  let worker = null, knows = '', progress = () => {};

  const load = () => new Promise((done, fail) => {
    if (window.Tesseract) { done(); return; }
    const s = document.createElement('script');
    s.src = `${CDN}tesseract.js@7.0.0/dist/tesseract.min.js`;
    s.integrity = 'sha384-2BQ3U3OdKOb0Uczxqr41I9UvZkzr4V9Hv8uSzMMZAlmhsFClvdZX5wi5fDCzG+tM'; s.crossOrigin = 'anonymous';
    s.onload = done; s.onerror = () => fail(new Error('offline'));
    document.head.append(s);
  });
  /* One reading engine for everything. For the second look it switches to one language: with both it adds digits that are not there. */
  async function engine(languages = BOTH, allowed = '') {
    if (!worker) {
      await load();
      worker = await window.Tesseract.createWorker(languages, 1, { logger: (m) => { if (m.status === 'recognizing text') progress(m.progress); } });
    } else if (knows !== languages.join()) await worker.reinitialize(languages, 1);
    knows = languages.join();
    await worker.setParameters({ tessedit_pageseg_mode: '6', preserve_interword_spaces: allowed ? '0' : '1', tessedit_char_whitelist: allowed });
    return worker;
  }
  const canvas = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; };
  /* A copy turned by some degrees, against the clock, on a sheet that is large enough */
  function turn(image, w, h, degrees, fill) {
    const r = degrees * Math.PI / 180, c = canvas(Math.abs(w * Math.cos(r)) + Math.abs(h * Math.sin(r)), Math.abs(h * Math.cos(r)) + Math.abs(w * Math.sin(r))), g = c.getContext('2d');
    g.fillStyle = fill; g.fillRect(0, 0, c.width, c.height);
    g.translate(c.width / 2, c.height / 2); g.rotate(-r); g.drawImage(image, -w / 2, -h / 2, w, h);
    return c;
  }
  /* The angle that makes the lines of text level, as in billmil/reading/words.py */
  function straighten(image, w, h) {
    const k = Math.min(1, 500 / Math.max(w, h)), small = canvas(w * k, h * k), g = small.getContext('2d', { willReadFrequently: true });
    g.imageSmoothingQuality = 'high'; g.drawImage(image, 0, 0, small.width, small.height);
    const tiny = canvas(small.width / 16, small.height / 16), paper = canvas(small.width, small.height), pg = paper.getContext('2d', { willReadFrequently: true });
    const tg = tiny.getContext('2d'); tg.imageSmoothingQuality = 'high'; tg.drawImage(small, 0, 0, tiny.width, tiny.height);
    pg.drawImage(tiny, 0, 0, paper.width, paper.height);
    const a = g.getImageData(0, 0, small.width, small.height), b = pg.getImageData(0, 0, paper.width, paper.height).data;
    const grey = (d, i) => 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
    let light = 0;
    for (let i = 0; i < a.data.length; i += 4) {
      const v = grey(b, i) - grey(a.data, i) > 14 ? 255 : 0;
      light += grey(b, i); a.data[i] = v; a.data[i + 1] = v; a.data[i + 2] = v; a.data[i + 3] = 255;
    }
    g.putImageData(a, 0, 0);
    const level = (angle, ink) => {
      const t = turn(ink, ink.width, ink.height, angle, '#000'), x = Math.round((t.width - ink.width * 0.8) / 2), y = Math.round((t.height - ink.height * 0.8) / 2);
      const [cw, ch] = [Math.floor(ink.width * 0.8), Math.floor(ink.height * 0.8)], d = t.getContext('2d').getImageData(x, y, cw, ch).data;
      let sum = 0, last = null;
      for (let r = 0; r < ch; r += 1) { let n = 0; for (let q = 0; q < cw; q += 1) n += d[(r * cw + q) * 4]; n /= cw; if (last !== null) sum += (n - last) ** 2; last = n; }
      return sum;
    };
    const most = (xs, ink) => xs.map((x) => [level(x, ink), x]).reduce((p, q) => (q[0] > p[0] ? q : p));
    const best = (ink) => { const [, rough] = most(Array.from({ length: 25 }, (_, i) => i - 12), ink); return most([-3, -2, -1, 0, 1, 2, 3].map((d) => rough + d / 4), ink); };
    const [up, angle] = best(small), [side, turned] = best(turn(small, small.width, small.height, 90, '#000')), onSide = side > up * 1.3;
    return { angle: onSide ? turned : angle, onSide, fill: `rgb(${Array(3).fill(Math.round(light / (a.data.length / 4))).join()})` };
  }
  const sense = (words) => words.filter((w) => w.text.length >= 3 && w.confidence >= 60).reduce((n, w) => n + w.confidence, 0);
  /* Text that is upside down still gives words, but OCR is not sure of them */
  const strange = (words) => sense(words) < 600 || words.reduce((n, w) => n + w.confidence, 0) < 75 * words.length;
  /* A photo of a bill made to look like a scan, as in billmil/reading/photo.py */
  function pixels(image, w, h) {
    const c = canvas(w, h), g = c.getContext('2d', { willReadFrequently: true });
    g.imageSmoothingQuality = 'high'; g.drawImage(image, 0, 0, c.width, c.height);
    return { c, g, w: c.width, h: c.height, data: g.getImageData(0, 0, c.width, c.height) };
  }
  const greys = ({ data: { data }, w, h }) => Float32Array.from({ length: w * h }, (_, i) => 0.299 * data[i * 4] + 0.587 * data[i * 4 + 1] + 0.114 * data[i * 4 + 2]);
  function threshold(a) {  // Otsu: the grey value that splits the picture best into dark and bright
    const n = new Array(256).fill(0);
    a.forEach((v) => { n[Math.min(255, Math.floor(v))] += 1; });
    const all = a.length, sum = n.reduce((s, x, i) => s + x * i, 0);
    let below = 0, value = 0, best = 0, most = -1;
    n.forEach((x, i) => {
      below += x; value += x * i;
      if (below && below < all) { const gap = below * (all - below) * (value / below - (sum - value) / (all - below)) ** 2; if (gap > most) { most = gap; best = i; } }
    });
    return best;
  }
  const middle = (xs) => { const s = Float32Array.from(xs).sort(); return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2; };
  /* The four corners of the sheet, clockwise from the top left. null when there is no clear sheet on a darker table. */
  function findPaper(image, w, h) {
    const k = Math.min(1, 300 / Math.max(w, h)), small = pixels(image, w * k, h * k), a = greys(small), cut = threshold(a), spots = [];
    a.forEach((v, i) => { if (v > cut) spots.push([i % small.w, Math.floor(i / small.w)]); });
    if (spots.length <= 0.3 * a.length || spots.length >= 0.97 * a.length) return null;
    const least = (f) => spots.reduce((p, q) => (f(q) < f(p) ? q : p));
    const corners = [least(([x, y]) => x + y), least(([x, y]) => y - x), least(([x, y]) => -x - y), least(([x, y]) => x - y)];
    const inside = [], outside = [];
    a.forEach((v, i) => {
      const x = i % small.w, y = Math.floor(i / small.w);
      const ok = corners.every(([x0, y0], n) => { const [x1, y1] = corners[(n + 1) % 4]; return (x1 - x0) * (y - y0) - (y1 - y0) * (x - x0) >= 0; });
      (ok ? inside : outside).push(v);
    });
    const share = (xs) => xs.filter((v) => v > cut).length / xs.length, full = inside.length / a.length;
    if (full < 0.3 || full > 0.97 || share(inside) < 0.8 || share(outside) > 0.12 || middle(inside) < 1.25 * middle(outside) + 5) return null;
    return corners.map(([x, y]) => [(x + 0.5) * w / small.w, (y + 0.5) * h / small.h]);
  }
  /* Stretches the sheet back to a rectangle */
  function unslant(image, w, h, corners) {
    const far = corners.map(([x, y], i) => Math.hypot(x - corners[(i + 1) % 4][0], y - corners[(i + 1) % 4][1]));
    const W = Math.round((far[0] + far[2]) / 2), H = Math.round((far[1] + far[3]) / 2), rows = [];
    [[0, 0], [W, 0], [W, H], [0, H]].forEach(([u, v], i) => { const [x, y] = corners[i]; rows.push([u, v, 1, 0, 0, 0, -u * x, -v * x, x], [0, 0, 0, u, v, 1, -u * y, -v * y, y]); });
    for (let i = 0; i < 8; i += 1) {  // eight equations with eight unknowns
      const p = rows.slice(i).reduce((m, r, n) => (Math.abs(r[i]) > Math.abs(rows[m][i]) ? n + i : m), i);
      [rows[i], rows[p]] = [rows[p], rows[i]];
      rows.forEach((r, n) => { if (n !== i) { const f = r[i] / rows[i][i]; for (let j = i; j < 9; j += 1) r[j] -= f * rows[i][j]; } });
    }
    const m = rows.map((r, i) => r[8] / r[i]), from = pixels(image, w, h), c = canvas(W, H), g = c.getContext('2d'), to = g.createImageData(c.width, c.height), s = from.data.data;
    for (let v = 0, o = 0; v < c.height; v += 1) {
      for (let u = 0; u < c.width; u += 1, o += 4) {
        const z = m[6] * (u + 0.5) + m[7] * (v + 0.5) + 1;
        const x = Math.min(Math.max((m[0] * (u + 0.5) + m[1] * (v + 0.5) + m[2]) / z - 0.5, 0), from.w - 1.001), y = Math.min(Math.max((m[3] * (u + 0.5) + m[4] * (v + 0.5) + m[5]) / z - 0.5, 0), from.h - 1.001);
        const [a, b] = [Math.floor(x), Math.floor(y)], [p, q] = [x - a, y - b], i = (b * from.w + a) * 4, below = i + from.w * 4;
        for (let k = 0; k < 3; k += 1) to.data[o + k] = (s[i + k] * (1 - p) + s[i + 4 + k] * p) * (1 - q) + (s[below + k] * (1 - p) + s[below + 4 + k] * p) * q;
        to.data[o + 3] = 255;
      }
    }
    g.putImageData(to, 0, 0);
    return c;
  }
  /* Makes the paper white everywhere, when the photo is dark or has a shadow */
  function evenLight(image, w, h) {
    const tiny = pixels(image, Math.max(1, Math.floor(w / 40)), Math.max(1, Math.floor(h / 40))), sorted = greys(tiny).sort(), at = (k) => sorted[Math.round((sorted.length - 1) * k)];
    if (at(0.1) > 0.8 * at(0.9) && at(0.9) > 170) return image;
    const page = pixels(image, w, h), paper = greys(pixels(tiny.c, w, h)), d = page.data.data;
    greys(page).forEach((v, i) => { const x = Math.min(255, v * 235 / Math.max(paper[i], 1)); d[i * 4] = x; d[i * 4 + 1] = x; d[i * 4 + 2] = x; });
    page.g.putImageData(page.data, 0, 0);
    return page.c;
  }
  const MOST = 150;  // OCR refuses a picture that is too tall
  const LINE = 46;  // height of a number on the sheet for the second look
  /* Copies the words onto a white sheet, one below the other, and reads it with only some letters allowed */
  async function sheet(image, width, height, words, language, allowed) {
    if (words.length > MOST) return [...await sheet(image, width, height, words.slice(0, MOST), language, allowed), ...await sheet(image, width, height, words.slice(MOST), language, allowed)];
    const step = LINE * 2, c = canvas(1000, step * words.length + 40), g = c.getContext('2d', { willReadFrequently: true });
    g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.imageSmoothingQuality = 'high';
    words.forEach((w, n) => {
      const high = w.y1 - w.y0, x = Math.max(0, Math.floor(w.x0 - high * 0.15)), y = Math.max(0, Math.floor(w.y0 - high * 0.2));
      const cw = Math.min(width, Math.floor(w.x1 + high * 0.15) + 1) - x, ch = Math.min(height, Math.floor(w.y1 + high * 0.2) + 1) - y;
      if (cw < 1 || ch < 1) return;
      const wide = Math.min(Math.max(Math.round(cw * LINE / ch), 1), 900), top = 20 + n * step + LINE / 2;
      g.drawImage(image, x, y, cw, ch, 40, top, wide, LINE);
      const part = g.getImageData(40, top, wide, LINE), a = greys({ data: part, w: wide, h: LINE }), dark = a.reduce((p, q) => Math.min(p, q)), light = a.reduce((p, q) => Math.max(p, q));
      a.forEach((v, i) => { const s = 255 * (v - dark) / Math.max(light - dark, 1); part.data[i * 4] = s; part.data[i * 4 + 1] = s; part.data[i * 4 + 2] = s; });
      g.putImageData(part, 40, top);
    });
    const { data } = await (await engine([language], allowed)).recognize(c, {}, { blocks: true, text: false }), out = words.map(() => ['', 100]);
    for (const w of wordsOf(data)) {
      const n = Math.floor(((w.bbox.y0 + w.bbox.y1) / 2 - 20) / step);
      if (out[n]) out[n] = [out[n][0] + w.text.trim(), Math.min(out[n][1], w.confidence)];
    }
    return out;
  }
  async function lookAgain(image, width, height, words) {
    const pick = Reader.numbersIn(words);
    if (!pick.length) return words;
    const digits = Reader.scriptOf(words), out = [...words], codes = pick.filter((i) => Reader.isCode(words[i].text));
    const seen = await sheet(image, width, height, pick.map((i) => words[i]), digits[0] === '0' ? 'eng' : 'ben', `${digits},./-`);
    const letters = codes.length ? await sheet(image, width, height, codes.map((i) => words[i]), 'eng', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ-0123456789') : [];
    pick.forEach((i, n) => { out[i] = Reader.secondOpinion(words[i], ...seen[n], digits, codes.includes(i) ? letters[codes.indexOf(i)][0] : ''); });
    return out;
  }
  const wordsOf = (data) => (data.blocks || []).flatMap((b) => b.paragraphs).flatMap((p) => p.lines).flatMap((l) => l.words).filter((w) => w.text.trim());
  async function ocr(image, width, height, wide) {
    const scale = Math.min(Math.max(1, wide / width), 3) * Math.min(1, 2600 / width);  // small photos read better when enlarged
    const c = canvas(width * scale, height * scale);
    const g = c.getContext('2d');
    g.filter = 'blur(0.8px)';  // joins the dots of cheap printers
    g.drawImage(image, 0, 0, c.width, c.height);
    const { data } = await (await engine()).recognize(c, {}, { blocks: true, text: false });
    return wordsOf(data).map((w) => ({ text: w.text.trim(), x0: w.bbox.x0 / scale, y0: w.bbox.y0 / scale, x1: w.bbox.x1 / scale, y1: w.bbox.y1 / scale, confidence: w.confidence }));
  }
  /* image: anything that a canvas can draw. Also works when the photo is tilted, on its side or upside down. */
  async function readImage(image, width, height, top = 0) {
    const shrink = Math.min(1, 3000 / Math.max(width, height));
    if (shrink < 1) { const c = pixels(image, width * shrink, height * shrink); [image, width, height] = [c.c, c.w, c.h]; }
    const corners = findPaper(image, width, height);
    if (corners) { image = unslant(image, width, height, corners); [width, height] = [image.width, image.height]; }
    image = evenLight(image, width, height);
    const { angle, onSide, fill } = straighten(image, width, height), tilted = Math.abs(angle) >= 0.5, wide = tilted ? 1700 : 1400;
    let page = image, [w, h] = [width, height];
    const by = (degrees) => { page = turn(page, w, h, degrees, fill); [w, h] = [page.width, page.height]; };
    if (onSide) by(90);
    if (tilted) by(angle);
    let words = await ocr(page, w, h, wide);
    if (onSide || strange(words)) {
      const first = page;
      by(180);
      const again = await ocr(page, w, h, wide);
      if (sense(again) > sense(words)) words = again; else page = first;
    }
    words = await lookAgain(page, w, h, words);
    return words.map((x) => ({ ...x, y0: x.y0 + top, y1: x.y1 + top }));
  }
  async function readPdf(file) {
    const pdfjs = await import(`${PDF}pdf.min.mjs`);
    pdfjs.GlobalWorkerOptions.workerSrc = `${PDF}pdf.worker.min.mjs`;
    const pdf = await pdfjs.getDocument({ data: await file.arrayBuffer() }).promise;
    const words = [], pages = [];
    let top = 0, picture = null;
    for (let n = 1; n <= Math.min(pdf.numPages, MOST_PAGES); n += 1) {
      const page = await pdf.getPage(n), size = page.getViewport({ scale: 1 });
      for (const t of (await page.getTextContent()).items) {
        const [, , , , x, y] = t.transform, letter = t.width / Math.max(t.str.length, 1);
        for (const m of t.str.matchAll(/\S+/g)) words.push({ text: m[0], x0: x + m.index * letter, y0: size.height - y - t.height + top, x1: x + (m.index + m[0].length) * letter, y1: size.height - y + top, confidence: 100 });
      }
      top += size.height;
      pages.push(page);
    }
    const draw = async (page) => {
      const view = page.getViewport({ scale: 2.5 }), c = document.createElement('canvas');
      c.width = view.width; c.height = view.height;
      await page.render({ canvas: c, canvasContext: c.getContext('2d'), viewport: view }).promise;
      return c;
    };
    const first = await draw(pages[0]);
    picture = first.toDataURL('image/jpeg', 0.8);
    if (words.length >= 5) return { words, picture };
    const seen = [];  // a scan: there is no text inside the PDF, so read the picture
    let below = 0;
    for (const page of pages) {
      const c = page === pages[0] ? first : await draw(page);
      seen.push(...await readImage(c, c.width, c.height, below));
      below += c.height;
    }
    return { words: seen, picture };
  }
  const picture = async (file) => (await readPdf(file)).picture;
  async function read(file, onProgress) {
    progress = onProgress;
    if (file.size > MOST_BYTES) throw new Error('large');
    if (file.type === 'application/pdf' || /\.pdf$/i.test(file.name)) return readPdf(file).catch((e) => { throw e.message === 'offline' ? e : new Error('file'); });
    let image;
    try { image = await createImageBitmap(file); } catch { throw new Error('file'); }
    return { words: await readImage(image, image.width, image.height), picture: URL.createObjectURL(file) };
  }

  /* form: what the person sees and can correct. Money is typed in taka. */
  const taka = (paisa) => (paisa === null ? '' : String(paisa / 100));
  const paisa = (s) => { const n = Number(String(s).replace(/[^0-9.]/g, '')); return String(s).trim() && Number.isFinite(n) ? Math.round(n * 100) : null; };
  const count = (s) => { const n = Number(String(s).replace(/,/g, '')); return String(s).trim() && Number.isFinite(n) && n >= 0 && Math.abs(n * 1000 - Math.round(n * 1000)) < 1e-6 ? n : null; };
  function toForm(bill, data, lang) {
    const known = Rules.closest(bill.supplier, data.names.suppliers), doubt = [...bill.doubt];
    if (known && Rules.likeness(bill.supplier, data.names.suppliers[known][lang]) < 0.9) doubt.push('supplier');
    if (!known && !doubt.includes('supplier')) doubt.push('supplier');  // a name that is not in the list
    let order = bill.order_no ? Rules.findOrder(bill.order_no, data.orders.map((o) => o.id)) : null;
    if (!order) {  // suggest the only order of this supplier, and ask the person to look
      const theirs = data.orders.filter((o) => o.supplier === known);
      if (theirs.length === 1) order = theirs[0].id;
      if (order || bill.order_no) doubt.push('order');
    }
    return {
      supplier: known ? data.names.suppliers[known][lang] : bill.supplier, number: bill.bill_no, date: bill.date, total: taka(bill.total), tax: bill.tax ? taka(bill.tax) : '', discount: bill.discount ? taka(bill.discount) : '', order: order || 'own', doubt,
      lines: bill.lines.map((x) => ({ item: x.item, quantity: String(x.quantity), price: taka(x.price), received: '', agreed: '', doubt: Rules.closest(x.item, data.names.items, 0.6) ? x.doubt : [...x.doubt, 'item'] })),
    };
  }
  /* The same form for a bill that is already in the list */
  function fromBill(b) {
    const typed = b.orders && b.orders[0], find = (xs, x) => xs.find((y) => y.item === x.item);
    return {
      supplier: supplier(b), number: b.id, date: b.date, total: taka(b.total), tax: b.tax ? taka(b.tax) : '', discount: b.discount ? taka(b.discount) : '', order: typed ? 'own' : b.order_id || 'none', doubt: [],
      lines: b.lines.map((x) => ({ item: item(x.item), quantity: String(x.billed), price: taka(x.price), received: typed ? String(x.received) : '', agreed: typed ? taka(find(typed.lines, x).price) : '', doubt: [] })),
    };
  }
  /* The order and the goods for this bill: ours if the order is known, otherwise what the person typed. */
  function match(form, data) {
    const supplier = Rules.closest(form.supplier, data.names.suppliers) || form.supplier.trim();
    const known = data.orders.find((o) => o.id === form.order);
    const names = known ? Object.fromEntries(known.lines.map((x) => [x.item, data.names.items[x.item] || [x.item]])) : data.names.items;
    const items = form.lines.map((x) => Rules.closest(x.item, names, known ? 0.45 : 0.6) || x.item.trim());
    if (known) return { supplier, items, order: known, receipts: data.receipts.filter((r) => r.order_id === known.id) };
    if (form.order === 'none') return { supplier, items, order: null, receipts: [] };
    const goods = form.lines.map((x, i) => ({ item: items[i], quantity: count(x.received) || 0 }));
    return { supplier, items, order: { id: 'own', supplier, lines: form.lines.map((x, i) => ({ item: items[i], quantity: count(x.received) || 0, price: paisa(x.agreed) })) }, receipts: goods.some((x) => x.quantity) ? [{ order_id: 'own', lines: goods }] : [] };
  }
  /* The names of the fields that still need a value. */
  function missing(form) {
    const out = ['supplier', 'number', 'date'].filter((k) => !String(form[k]).trim());
    if (!paisa(form.total)) out.push('total');
    form.lines.forEach((x, i) => {
      if (!x.item.trim()) out.push(`item-${i}`);
      if (!count(x.quantity)) out.push(`quantity-${i}`);
      if (paisa(x.price) === null) out.push(`price-${i}`);
      if (form.order === 'own') { if (count(x.received) === null) out.push(`received-${i}`); if (paisa(x.agreed) === null) out.push(`agreed-${i}`); }
    });
    if (!form.lines.length) out.push('lines');
    return out;
  }
  function toBill(form, data) {
    const m = match(form, data), typed = form.order === 'own';
    const came = (item) => m.receipts.flatMap((r) => r.lines).filter((x) => x.item === item).reduce((n, x) => n + x.quantity, 0);
    const ordered = (item) => ((m.order && m.order.lines.find((x) => x.item === item)) || { quantity: 0 }).quantity;
    return {
      id: form.number.trim(), supplier: m.supplier, order_id: m.order && m.order.id, date: form.date, due: null, paid_on: null, answers: {}, result: { status: 'ready', findings: [] },
      total: paisa(form.total), tax: paisa(form.tax) || 0, discount: paisa(form.discount) || 0, ...(typed ? { orders: [m.order], receipts: m.receipts } : {}),
      lines: form.lines.map((x, i) => ({ item: m.items[i], ordered: typed ? null : ordered(m.items[i]), received: came(m.items[i]), billed: count(x.quantity), price: paisa(x.price) })),
    };
  }
  return { read, picture, toForm, fromBill, match, missing, toBill, taka, paisa };
})();
