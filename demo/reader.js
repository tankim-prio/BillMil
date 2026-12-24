/* Finds the supplier, numbers, items and prices among the words of a bill.
   The same rules as billmil/reading/parse.py. tests/test_browser_code.py checks that both agree. */
'use strict';
const Reader = (() => {
  const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
  const LABELS = {
    bill_no: ['bill', 'invoice', 'memo', 'বিল', 'চালান', 'মেমো', 'ইনভয়েস'],
    order_no: ['order', 'po', 'purchase', 'অর্ডার', 'আদেশ'],
    date: ['date', 'dated', 'তারিখ'],
    total: ['total', 'মোট', 'সর্বমোট'],
    vat: ['vat', 'tax', 'ভ্যাট', 'কর'],
    discount: ['discount', 'ছাড়'],
    part: ['subtotal', 'sub', 'উপমোট', 'vat', 'tax', 'ভ্যাট', 'কর', 'discount', 'ছাড়'],
    title: ['invoice', 'bill', 'memo', 'cash', 'receipt', 'বিল', 'চালান', 'ক্যাশ', 'মেমো', 'রসিদ'],
    header: ['item', 'description', 'particulars', 'qty', 'quantity', 'price', 'rate', 'unit', 'amount', 'total', 'sl',
      'পণ্য', 'বিবরণ', 'পরিমাণ', 'সংখ্যা', 'দাম', 'দর', 'টাকা', 'মূল্য', 'ক্রম'],
  };
  const SURE = 75;
  const LOOKALIKE = { 8: '4', G: '5', b: '8', 9: '7' }, OTHERWAY = { '৪': '8', '৭': '9' };
  const latin = (s) => s.replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d)));
  const trim = (s, set) => { let a = 0, b = s.length; while (a < b && set.includes(s[a])) a += 1; while (b > a && set.includes(s[b - 1])) b -= 1; return s.slice(a, b); };
  const plain = (s) => trim(latin(s).toLowerCase(), " .:;,#|-_()[]*'\"");
  const chars = (s) => [...s].length;
  const unique = (xs) => [...new Set(xs)];

  function distance(a, b) {
    const x = [...a], y = [...b], row = y.map((_, i) => i).concat(y.length);
    x.forEach((c, i) => {
      let last = row[0]; row[0] = i + 1;
      y.forEach((d, j) => { const keep = row[j + 1]; row[j + 1] = Math.min(row[j + 1] + 1, row[j] + 1, last + (c !== d ? 1 : 0)); last = keep; });
    });
    return row[y.length];
  }
  const isLabel = (text, kind) => { const t = plain(text); return LABELS[kind].some((w) => t === w || (chars(w) >= 5 && distance(t, w) <= Math.floor(chars(w) / 5))); };

  /* Money is in paisa (1/100 taka), so it is always a whole number. */
  function money(text) {
    let t = trim(latin(text), ' :;|').replace(/^(tk\.?|bdt|[xbv]|[^\p{L}\p{N}_.])+/iu, '').replace(/(\/-|\/|=|-)+$/, '');
    if (t.length > 0 && (t.match(/\d/g) || []).length * 2 >= chars(t)) t = t.replace(/[Oo]/g, '0').replace(/l/g, '1');
    if (!/^\d[\d,]*(\.\d{1,2})?$/.test(t)) return null;
    const [whole, cents = ''] = t.replace(/,/g, '').split('.');
    return whole.length <= 10 ? Number(whole) * 100 + Number(`${cents}00`.slice(0, 2)) : null;
  }
  function withoutSign(v) {
    const d = String(Math.floor(v / 100));
    return d.length > 1 && '568'.includes(d[0]) && d[1] !== '0' ? Number(d.slice(1)) * 100 + (v % 100) : null;
  }
  function choices(text) {
    const found = [money(text)];
    if (/[0-9A-Za-z]/.test(text)) { const other = money(text.replace(/[8Gb9]/g, (c) => LOOKALIKE[c])); if (other !== null) found.push(other); }
    if (/[0-9]/.test(text)) { const other = money(text.replace(/[৪৭]/g, (c) => OTHERWAY[c])); if (other !== null) found.push(other); }
    return unique(found.concat(found.map(withoutSign).filter((v) => v !== null)));
  }
  function signFirst(text) { const v = choices(text); return unique(v.map(withoutSign).filter((x) => x !== null).concat(v)); }

  function rowsOf(words) {
    const rows = [];
    for (const w of [...words].sort((p, q) => (p.y0 + p.y1) - (q.y0 + q.y1) || p.x0 - q.x0)) {
      const middle = (w.y0 + w.y1) / 2, height = w.y1 - w.y0;
      let best = null;
      for (const row of rows.slice(-4)) {
        const off = (o) => Math.abs((o.x0 + o.x1) - (w.x0 + w.x1));
        const near = row.reduce((m, o) => (off(o) < off(m) ? o : m));
        const gap = Math.abs((near.y0 + near.y1) / 2 - middle);
        if (gap < 0.55 * Math.max(height, near.y1 - near.y0) && (!best || gap < best.gap)) best = { gap, row };
      }
      if (best) best.row.push(w); else rows.push([w]);
    }
    rows.forEach((r) => r.sort((p, q) => p.x0 - q.x0));
    return rows;
  }

  function findDate(text) {
    const t = plain(text);
    let y = 0, m = 0, d = 0, hit;
    if ((hit = /(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)/.exec(t))) [y, m, d] = hit.slice(1).map(Number);
    else if ((hit = /(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?!\d)/.exec(t))) [d, m, y] = hit.slice(1).map(Number);
    else if ((hit = /(?<!\d)(\d{1,2}) ([a-z]{3})[a-z]* (\d{4})(?!\d)/.exec(t)) && MONTHS.includes(hit[2])) { d = Number(hit[1]); m = MONTHS.indexOf(hit[2]) + 1; y = Number(hit[3]); }
    const two = (n) => String(n).padStart(2, '0');
    return m >= 1 && m <= 12 && d >= 1 && d <= 31 ? `${String(y).padStart(4, '0')}-${two(m)}-${two(d)}` : '';
  }
  function valueAfter(row, kind) {
    for (let i = 0; i < row.length; i += 1) {
      if (isLabel(row[i].text, kind)) {
        for (const v of row.slice(i + 1, i + 5)) {
          if (!v.text.endsWith(':')) {
            const t = trim(latin(v.text), ' .:;,#|');
            if (/\d/.test(t) && !findDate(t)) return [t.toUpperCase(), v.confidence >= SURE];
          }
        }
      }
    }
    return ['', false];
  }
  function splitTimes(words) {
    const out = [];
    for (const w of words) {
      const hit = /^(\d+)[xX×](৳?[\d,.]*(?:\/-)?)$/.exec(latin(w.text));
      if (hit) {
        const cut = w.x0 + ((w.x1 - w.x0) * (hit[1].length + 0.5)) / chars(w.text);
        out.push({ ...w, text: hit[1], x1: cut });
        if (hit[2]) out.push({ ...w, text: hit[2], x0: cut + 1 });
      } else out.push(w);
    }
    return out;
  }
  function supplierOf(rows) {
    let best = '', size = 0;
    for (const row of rows) {
      if (row.some((w) => /\d/.test(latin(w.text)))) continue;
      const name = row.filter((w) => !isLabel(w.text, 'title'));
      if (!name.length) continue;
      const height = name.reduce((n, w) => n + w.y1 - w.y0, 0) / name.length;
      if (height > size * 1.05 && name.reduce((n, w) => n + chars(plain(w.text)), 0) >= 3) { best = name.map((w) => w.text).join(' '); size = height; }
    }
    return best;
  }
  function tableOf(rows) {
    const out = []; let name = '';
    for (const row of rows) {
      const numbers = row.filter((w) => money(w.text) !== null).map((w) => w.text);
      const words = row.filter((w) => money(w.text) === null && chars(plain(w.text)) > 1).map((w) => w.text);
      if (numbers.length >= 2) { out.push([words.join(' ') || name, numbers]); name = ''; } else if (words.length) name = words.join(' ');
    }
    return out;
  }
  /* Fewest corrections first. When other readings of the same numbers also fit, a person must look. */
  function lineOf(item, options, signs = false) {
    let best = null;
    const fits = new Map(), less = (a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2];
    for (let j = options.length - 2; j > 0; j -= 1) for (let i = j - 1; i >= 0; i -= 1) {
      options.at(-1).forEach((amount, a) => options[j].forEach((price, p) => options[i].forEach((quantity, q) => {
        if (quantity && price && Math.floor((quantity * price * 2 + 100) / 200) === amount) {
          const cost = [a + p + q, -j, -i], place = `${j},${i}`;
          if (!fits.has(place)) fits.set(place, new Map());
          fits.get(place).set(`${quantity},${price},${amount}`, [quantity, price, amount]);
          if (!best || less(cost, best.cost) < 0) {
            const sign = [[amount, options.at(-1)], [price, options[j]]].some(([v, o]) => o.map(withoutSign).includes(v));
            best = { cost, sign, place, values: [quantity, price, amount] };
          }
        }
      })));
    }
    if (!best) return [null, false];
    const [quantity, price, amount] = best.values;
    let others = [...fits.get(best.place).values()].filter((o) => o.join() !== best.values.join());
    if (signs) others = others.filter((o) => withoutSign(o[1]) !== price || withoutSign(o[2]) !== amount);
    return [{ item, quantity: quantity / 100, price, amount, doubt: others.length ? ['price'] : [] }, best.sign];
  }
  function solve(table) {
    let solved = table.map(([item, texts]) => lineOf(item, texts.map(choices)));
    const signs = solved.some(([line, sign]) => line && sign);
    if (signs) solved = table.map(([item, texts]) => lineOf(item, [choices(texts[0])].concat(texts.slice(1).map(signFirst)), true));
    const lines = table.map(([item, texts], n) => {
      if (solved[n][0]) return solved[n][0];
      const options = texts.map((t) => (signs ? signFirst(t) : choices(t)));
      const price = options.at(-2)[0], amount = options.at(-1)[0];
      for (const p of options.at(-2)) for (const a of options.at(-1)) {
        if (p && a % p === 0 && a / p > 0 && a / p <= 10000) return { item, quantity: a / p, price: p, amount: a, doubt: ['quantity'] };
      }
      const quantity = texts.length >= 3 ? Math.floor(choices(texts.at(-3))[0] / 100) : 1;
      return { item, quantity: quantity || 1, price, amount, doubt: ['quantity', 'price', 'amount'] };
    });
    return [lines, signs];
  }
  /* Goods + VAT - discount must give the printed total. Returns false when a person must look. */
  function setTotal(bill, totals, extras, signs) {
    const read = signs ? signFirst : choices, [taxes, discounts] = ['vat', 'discount'].map((k) => (extras[k] === null ? [0] : read(extras[k])));
    const goods = bill.lines.reduce((n, x) => n + x.amount, 0);
    for (let n = 0; n < totals.length; n += 1) for (const total of read(totals.at(-1 - n))) for (const tax of taxes) for (const discount of discounts) {
      if (total === goods + tax - discount) { Object.assign(bill, { total, tax, discount }); return n === 0 && total > 0; }
    }
    Object.assign(bill, { total: totals.length ? read(totals.at(-1))[0] : null, tax: taxes[0], discount: discounts[0] });
    return false;
  }

  function parse(words) {
    const rows = rowsOf(splitTimes(words));
    const bill = { supplier: '', bill_no: '', order_no: '', date: '', total: null, tax: 0, discount: 0, lines: [], doubt: [] };
    let header = rows.findIndex((r) => r.filter((w) => isLabel(w.text, 'header')).length >= (r.some((w) => money(w.text)) ? 3 : 2));
    if (header < 0) header = null;
    let lastFact = -1;
    for (let i = 0; i < (header ?? rows.length); i += 1) {
      let found = false;
      const date = bill.date ? '' : findDate(rows[i].map((w) => w.text).join(' '));
      if (date) { bill.date = date; found = true; }
      for (const name of ['order_no', 'bill_no']) {
        const [value, sure] = valueAfter(rows[i], name);
        if (value && !bill[name] && value !== bill.order_no) {
          bill[name] = value; found = true;
          if (!sure || /[^A-Z0-9/-]/.test(value) || !/[A-Z]/.test(value)) bill.doubt.push(name);
        }
      }
      if (found) lastFact = i;
    }
    const start = header !== null ? header + 1 : lastFact + 1;
    bill.supplier = supplierOf(rows.slice(0, header !== null ? header : Math.max(start, 3)));
    let end = rows.length;
    const totals = [], extras = { vat: null, discount: null };
    const has = (row, kind) => row.some((w) => w.text.split(/[^\p{L}\p{N}_\u0980-\u09ff]+/u).some((part) => part && isLabel(part, kind)));
    for (let i = start; i < rows.length; i += 1) {
      const amounts = rows[i].filter((w) => money(w.text) !== null).map((w) => w.text), part = has(rows[i], 'part'), total = has(rows[i], 'total');
      if (part || (amounts.length && total)) end = Math.min(end, i);
      if (!amounts.length) continue;
      if (!part && total) totals.push(amounts.at(-1));
      for (const kind of Object.keys(extras)) if (extras[kind] === null && has(rows[i], kind) && !total) extras[kind] = amounts.at(-1);
    }
    const [lines, signs] = solve(tableOf(rows.slice(start, end)));
    bill.lines = lines;
    if (!setTotal(bill, totals, extras, signs)) bill.doubt.push('total');
    for (const name of ['supplier', 'bill_no', 'date']) if (!bill[name]) bill.doubt.push(name);
    return bill;
  }
  return { parse, money, distance };
})();
if (typeof module !== 'undefined') module.exports = Reader;
