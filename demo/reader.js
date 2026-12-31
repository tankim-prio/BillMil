/* Finds the supplier, numbers, items and prices among the words of a bill.
   The same rules as billmil/reading/parse.py. tests/test_browser_code.py checks that both agree. */
'use strict';
const Reader = (() => {
  const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
  const LABELS = {
    bill_no: ['bill', 'invoice', 'memo', 'বিল', 'চালান', 'মেমো', 'ইনভয়েস'],
    order_no: ['order', 'po', 'purchase', 'অর্ডার', 'আদেশ'],
    date: ['date', 'dated', 'তারিখ'],
    other_date: ['due', 'delivery', 'order', 'expiry', 'ডেলিভারি', 'অর্ডার', 'শেষ', 'মেয়াদ'],
    total: ['total', 'totalamount', 'মোট', 'সর্বমোট'],
    not_total: ['qty', 'quantity', 'qtys', 'item', 'items', 'saving', 'savings', 'points', 'পরিমাণ', 'সংখ্যা'],  // "Total items: 3"
    best_total: ['grand', 'net', 'rounded', 'payable', 'due', 'nett', 'সর্বমোট', 'প্রদেয়'],
    handed: ['cash', 'tender', 'tendered', 'paid', 'visa', 'master', 'card', 'নগদ', 'জমা'],
    change: ['change', 'ফেরত'],
    rounding: ['rounding', 'round'],
    sub: ['subtotal', 'sub', 'উপমোট'],
    included: ['incl', 'inclusive', 'including', 'includes', 'included', 'with', 'সহ'],
    without: ['excl', 'exc', 'excluding', 'without', 'ছাড়া'],
    vat: ['vat', 'tax', 'gst', 'ভ্যাট', 'কর'],
    discount: ['discount', 'ছাড়'],
    qty_column: ['qty', 'quantity', 'পরিমাণ', 'সংখ্যা'],
    price_column: ['price', 'rate', 'দাম', 'দর'],
    part: ['subtotal', 'sub', 'উপমোট', 'vat', 'tax', 'gst', 'ভ্যাট', 'কর', 'discount', 'ছাড়'],
    title: ['invoice', 'bill', 'memo', 'cash', 'receipt', 'বিল', 'চালান', 'ক্যাশ', 'মেমো', 'রসিদ'],
    header: ['item', 'description', 'particulars', 'qty', 'quantity', 'price', 'rate', 'unit', 'amount', 'total', 'sl',
      'পণ্য', 'বিবরণ', 'পরিমাণ', 'সংখ্যা', 'দাম', 'দর', 'টাকা', 'মূল্য', 'ক্রম'],
  };
  const SURE = 75, OR = '‖';  // OR stands between two readings of the same number
  // words that end a company name
  const COMPANY = new Set(('ltd limited co company corporation corp inc enterprise enterprises traders trading industries industry store stores mart sdn bhd pvt plc bros brothers '
    + 'লিমিটেড লিঃ লি কোম্পানি এন্টারপ্রাইজ ট্রেডার্স ট্রেডিং ইন্ডাস্ট্রিজ স্টোর স্টোরস ব্রাদার্স').split(' '));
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
  const isLabel = (text, kind) => { const t = plain(text); return t !== 'charge' && LABELS[kind].some((w) => t === w || (chars(w) >= 5 && distance(t, w) <= Math.floor(chars(w) / 5))); };

  /* Money is in paisa (1/100 taka), so it is always a whole number. */
  function money(text) {
    let t = trim(latin(text.split(OR)[0]), ' :;|').replace(/^8?[টঠ৳](?=\d)/, '').replace(/^(tk\.?|bdt|rs\.?|rm|usd|[xbv]|[^\p{L}\p{N}_.])+/iu, '').replace(/(\/-|\/|=|-|\))+$/, '').replace(/,(?=\d\d$)/, '.');
    if (t.length > 0 && (t.match(/\d/g) || []).length * 2 >= chars(t)) t = t.replace(/[Oo]/g, '0').replace(/l/g, '1');
    if (!/^\d[\d,]*(\.\d{1,2})?$/.test(t)) return null;
    const [whole, cents = ''] = t.replace(/,/g, '').split('.');
    return whole.length <= 10 ? Number(whole) * 100 + Number(`${cents}00`.slice(0, 2)) : null;
  }
  function withoutSign(v) {
    const d = String(Math.floor(v / 100));
    return d.length > 1 && '568'.includes(d[0]) && d[1] !== '0' ? Number(d.slice(1)) * 100 + (v % 100) : null;
  }
  function choices(both) {
    const [text, second = ''] = both.split(OR);
    let found = [money(text)];
    if (second && money(second) !== null) found = found.concat(choices(second));
    if (/[0-9A-Za-z]/.test(text)) { const other = money(text.replace(/[8Gb9]/g, (c) => LOOKALIKE[c])); if (other !== null) found.push(other); }
    if (/[0-9]/.test(text)) { const other = money(text.replace(/[৪৭]/g, (c) => OTHERWAY[c])); if (other !== null) found.push(other); }
    if (text.includes('০৪')) { const other = money(text.replaceAll('০৪', '৫')); if (other !== null) found.push(other); }
    if (text.includes('৳')) return unique(found);  // a sign that was seen is not one of the digits
    return unique(found.concat(found.map(withoutSign).filter((v) => v !== null)));
  }
  function signFirst(text) { const v = choices(text); if (text.split(OR)[0].includes('৳')) return v; return unique(v.map(withoutSign).filter((x) => x !== null).concat(v)); }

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
    else if ((hit = /(?<![\da-z-])(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?![\d-])/.exec(t))) [d, m, y] = hit.slice(1).map(Number);
    else if ((hit = /(?<!\d)(\d{1,2})[ \-/]?([a-z]{3})[a-z]*[ \-/,]{0,2}(\d{4}|\d{2})(?!\d)/.exec(t)) && MONTHS.includes(hit[2])) { d = Number(hit[1]); m = MONTHS.indexOf(hit[2]) + 1; y = Number(hit[3]); }
    if (m > 12 && d <= 12) [d, m] = [m, d];  // 12/28/2017: only the American order fits
    if (y < 100) y += 2000;
    const two = (n) => String(n).padStart(2, '0');
    return m >= 1 && m <= 12 && d >= 1 && d <= 31 && y >= 2000 && y < 2100 ? `${String(y).padStart(4, '0')}-${two(m)}-${two(d)}` : '';
  }
  function valueAfter(row, kind) {
    for (let i = 0; i < row.length; i += 1) {
      if (isLabel(row[i].text, kind)) {
        for (const v of row.slice(i + 1, i + 5)) {
          if (isLabel(v.text, 'date')) break;  // "Bill Date: 6 Aug" is not a bill number
          if (!v.text.endsWith(':')) {
            const t = trim(latin(v.text), ' .:;,#|');
            if (/\d/.test(t) && !findDate(t)) return [t.toUpperCase(), v.confidence >= SURE && (v.confidence >= 100 || !/[০-৯]/.test(v.text))];  // ৫ and ৭ look alike in a photo, and no sum can prove a bill number
          }
        }
      }
    }
    return ['', false];
  }
  function splitTimes(words) {
    const out = [];
    for (const x of words) {
      const before = out.at(-1);
      if (before && /^[^\p{L}\p{N}_]?\d+[.,]$/u.test(latin(before.text)) && /^\d\d$/.test(latin(x.text)) && x.x0 - before.x1 >= 0
        && x.x0 - before.x1 < (x.y1 - x.y0) * 1.5 && Math.abs(x.y0 - before.y0) < x.y1 - x.y0) {
        out[out.length - 1] = { ...before, text: before.text + x.text, x1: x.x1, other: '' };  // "6. 00"
        continue;
      }
      const w = x.other && money(x.text) === null && money(x.other) !== null ? { ...x, text: x.other, other: '' } : x;  // "3.400", and the second look says 3,400
      const hit = /^(\d+(?:\.\d)?)[xX×%](৳?[\d,.]*(?:\/-)?)$/.exec(latin(w.text));
      if (hit) {
        const cut = w.x0 + ((w.x1 - w.x0) * (hit[1].length + 0.5)) / chars(w.text);
        out.push({ ...w, text: hit[1], x1: cut, other: '' });
        if (hit[2]) out.push({ ...w, text: hit[2], x0: cut + 1, other: '' });
      } else out.push(w);
    }
    return out;
  }
  const readings = (w) => (w.other ? `${w.text}${OR}${w.other}` : w.text);
  function supplierOf(rows) {
    for (const row of rows.slice(0, 8)) {  // a line near the top that ends like a company name
      const name = row.filter((w) => !/\d/.test(latin(w.text))), end = name.findLastIndex((w) => COMPANY.has(plain(w.text)));
      if (end > 0) return name.slice(0, end + 1).map((w) => w.text).join(' ');
    }
    let best = '', size = 0;
    for (const row of rows.slice(0, 8)) {
      if (row.some((w) => /\d/.test(latin(w.text)))) continue;
      const name = row.filter((w) => !isLabel(w.text, 'title'));
      if (!name.length || name.reduce((n, w) => n + w.confidence, 0) < 50 * name.length) continue;  // lines and stains are read as nonsense
      const height = name.reduce((n, w) => n + w.y1 - w.y0, 0) / name.length;
      if (height > size * 1.05 && name.reduce((n, w) => n + chars(plain(w.text)), 0) >= 3) { best = name.map((w) => w.text).join(' '); size = height; }
    }
    return best;
  }
  /* Some bills print the price before the quantity. null means that nothing on the bill tells which comes first. */
  function priceFirst(header, rows) {
    const [qty, price] = ['qty_column', 'price_column'].map((k) => header.find((w) => isLabel(w.text, k)));
    if (qty && price) return price.x0 < qty.x0;
    const marked = (w) => /৳|\/-|\.\d\d$/.test(latin(w.text));
    let yes = 0, no = 0;
    for (const row of rows) {
      const places = row.map((_, i) => i).filter((i) => money(row[i].text) !== null).slice(-3);
      if (places.length < 3) continue;
      const a = row[places[0]], b = row[places[1]], label = qty || price;
      let vote = null;
      if (b.x0 - a.x1 < 1.5 || row.slice(places[0] + 1, places[1]).some((w) => /^[xX×%]$/.test(w.text) || chars(plain(w.text)) > 1)) vote = false;  // "20 x 35", or the name of the item stands between them
      else if (marked(a) !== marked(b)) vote = marked(a);
      else if (label) vote = (Math.abs(a.x1 - label.x1) < Math.abs(b.x1 - label.x1)) === (label === price);
      if (vote === true) yes += 1; else if (vote === false) no += 1;
    }
    return yes + no ? yes > no : null;
  }
  function tableOf(rows) {
    const out = []; let name = '';
    for (const row of rows) {
      const numbers = row.filter((w) => money(w.text) !== null).map(readings);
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
  /* One of the three numbers was misread: the one that needs the fewest changed digits to make the sum right */
  function nearest(quantities, prices, amounts) {
    let best = null;
    for (const q of quantities) for (const p of prices) for (const a of amounts) {
      const tries = [['quantity', q, p ? a * 100 / p : 0], ['price', p, q ? a * 100 / q : 0], ['amount', a, q * p / 100]];
      for (const [name, read, right] of tries) {
        if (right < 1 || !Number.isInteger(right) || (name !== 'amount' && right % (name === 'quantity' ? 50 : 100))) continue;
        const cost = [distance(String(read), String(right)), { price: 0, quantity: 1, amount: 2 }[name]];
        if (cost[0] <= 1 && (!best || cost[0] < best.cost[0] || (cost[0] === best.cost[0] && cost[1] < best.cost[1]))) best = { cost, name, v: { quantity: q, price: p, amount: a, [name]: right } };
      }
    }
    return best && { quantity: best.v.quantity / 100, price: best.v.price, amount: best.v.amount, doubt: [best.name] };
  }
  function solve(table) {
    let solved = table.map(([item, texts]) => lineOf(item, texts.map(choices)));
    const signs = solved.some(([line, sign]) => line && sign);
    if (signs) solved = table.map(([item, texts]) => lineOf(item, [choices(texts[0])].concat(texts.slice(1).map(signFirst)), true));
    const lines = table.map(([item, texts], n) => {
      if (solved[n][0]) return solved[n][0];
      const options = texts.map((t) => (signs ? signFirst(t) : choices(t)));
      const price = options.at(-2)[0], amount = options.at(-1)[0];
      const near = texts.length >= 3 && nearest(choices(texts.at(-3)), options.at(-2), options.at(-1));
      if (near) return { item, ...near };
      for (const p of options.at(-2)) for (const a of options.at(-1)) {
        if (p && a % p === 0 && a / p > 0 && a / p <= 10000) return { item, quantity: a / p, price: p, amount: a, doubt: ['quantity'] };
      }
      const quantity = texts.length >= 3 ? Math.floor(choices(texts.at(-3))[0] / 100) : 1;
      return { item, quantity: quantity || 1, price, amount, doubt: ['quantity', 'price', 'amount'] };
    });
    return [lines, signs];
  }
  /* Goods + VAT - discount must give the printed total. Returns false when a person must look. */
  function setTotal(bill, totals, extras, signs, rounding) {
    const read = signs ? signFirst : choices, [taxes, discounts] = ['vat', 'discount'].map((k) => (extras[k] === null ? [0] : read(extras[k])));
    const goods = bill.lines.reduce((n, x) => n + x.amount, 0), off = read(rounding).filter((v) => v < 100).flatMap((v) => [v, -v]).concat(0);  // rounded to a whole taka
    const withNone = taxes.includes(0) ? taxes : [...taxes, 0];  // the prices may already include the VAT
    for (let n = 0; n < totals.length; n += 1) for (const total of read(totals.at(-1 - n))) for (const tax of withNone) for (const discount of discounts) {
      if (off.includes(total - (goods + tax - discount))) { Object.assign(bill, { total, tax, discount }); return n === 0 && total > 0; }
    }
    Object.assign(bill, { total: totals.length ? read(totals.at(-1))[0] : null, tax: taxes[0], discount: discounts[0] });
    return false;
  }

  /* When OCR could not read "Order No", a number like PO-318 still tells what it is. A person must look. */
  function codesWithoutLabel(bill, rows) {
    for (const w of rows.flat()) {
      const code = trim(latin(w.text), ' .:;,#|').toUpperCase();
      if (/^[A-Z]{2,4}-\d{2,8}$/.test(code) && code !== bill.bill_no && code !== bill.order_no) {
        const name = code.startsWith('PO-') ? 'order_no' : 'bill_no';
        if (!bill[name]) { bill[name] = code; bill.doubt.push(name); }
      }
    }
  }
  /* The second look at the numbers, as in billmil/reading/words.py */
  const BANGLA = '০১২৩৪৫৬৭৮৯', LATIN = '0123456789', SIGNS = '৳.,/-:%()x', CAPITALS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
  const DATE_LIKE = /[\d০-৯]+[-/.][\d০-৯]+[-/.][\d০-৯]+/, CODE = /^([A-Z]{1,4})([-/][\d০-৯/-]*[\d০-৯])$/, NUMBER = /^[^\p{L}\p{N}\p{M}_]*[\d০-৯,.]+(?:\/-)?$/u;
  function scriptOf(words) {
    const clean = [...words.filter((w) => w.confidence >= 80).map((w) => w.text).join('')];
    return clean.filter((c) => BANGLA.includes(c)).length > clean.filter((c) => LATIN.includes(c)).length ? BANGLA : LATIN;
  }
  /* "12." and "5" are one number when they stand close together */
  function whole(words) {
    const out = [];
    for (const w of words) {
      const a = out.at(-1);
      if (a && /^[^\p{L}\p{N}\p{M}_]?[\d০-৯,]*[\d০-৯][.,]$/u.test(a.text) && /^[\d০-৯]{1,3}[^\p{L}\p{N}\p{M}_]?$/u.test(w.text) && w.x0 - a.x1 >= 0
        && w.x0 - a.x1 < 0.7 * (a.y1 - a.y0) && Math.abs(w.y0 - a.y0) < 0.6 * (a.y1 - a.y0)) {
        out[out.length - 1] = { ...a, text: a.text + w.text, x1: w.x1, y0: Math.min(a.y0, w.y0), y1: Math.max(a.y1, w.y1), confidence: Math.min(a.confidence, w.confidence) };
      } else out.push(w);
    }
    return out;
  }
  /* Which words the network looks at: numbers, codes, and short unsure words where numbers usually stand */
  function numbersIn(words) {
    const left = Math.min(...words.map((w) => w.x0)), right = Math.max(...words.map((w) => w.x1));
    return words.map((_, i) => i).filter((i) => {
      const w = words[i];
      return /[\d০-৯]/.test(w.text) || /^[A-Z]{1,4}-[\p{L}\p{N}_]/u.test(w.text) || (w.confidence < 85 && chars(w.text) <= 4 && !w.text.endsWith(':') && w.x0 > left + 0.3 * (right - left));
    });
  }
  const digitsOf = (s) => latin(s).replace(/\D/g, '');
  /* text: what the network read when only digits were allowed. code: with capital letters allowed. */
  function secondOpinion(w, read, sure, code, codeSure) {
    const seen = DATE_LIKE.exec(read), before = DATE_LIKE.exec(w.text), c = CODE.exec(code);
    if (c && !seen && !before) {  // a bill or order number
      const first = /^[^\p{L}\p{N}\p{M}_]*([A-Z]{1,4})[-—]/u.exec(w.text), head = first && w.confidence >= 75 && codeSure < 90 ? first[1] : c[1];
      const same = digitsOf(w.text.split('-').at(-1)) === digitsOf(c[2]) && (!first || first[1] === head);
      return { ...w, text: head + c[2], confidence: same ? Math.max(w.confidence, 80) : codeSure >= 97 ? codeSure : Math.min(codeSure, 70) };
    }
    if (seen || before) {  // no sum can prove a date, so two different readings mean that a person looks
      if (!seen) return w;
      if (before && digitsOf(seen[0]) === digitsOf(before[0])) return { ...w, confidence: Math.max(w.confidence, 80) };
      return !before || sure >= 80 ? { ...w, text: seen[0], other: w.text, confidence: Math.min(sure, 70) } : { ...w, other: seen[0] };
    }
    let text = trim(read, ' .,:%()');
    if (!text.endsWith('/-')) text = text.replace(/[-/]+$/, '');
    const wasNumber = NUMBER.test(w.text);
    if (!/[\d০-৯]/.test(text) || sure < (/[\d০-৯]/.test(w.text) ? 20 : 60)) return w;
    if (wasNumber && digitsOf(w.text) === digitsOf(text)) return { ...w, text, confidence: Math.max(w.confidence, sure) };
    // Tesseract's reading is kept too, but not when it only took the taka sign for a digit
    const keep = wasNumber && !(text[0] === '৳' && digitsOf(w.text).slice(1) === digitsOf(text));
    return { ...w, text, other: keep ? w.text : '', confidence: sure };
  }
  const has = (row, kind) => row.some((w) => w.text.split(/[^\p{L}\p{N}_\u0980-\u09ff]+/u).some((part) => part && isLabel(part, kind)));
  /* No sum can prove a date, so a person looks when OCR was unsure or the second look saw another number */
  function doubtDate(bill, row) {
    if (row.some((w) => (findDate(w.text) || /^\d{1,4}$/.test(latin(w.text))) && (w.confidence < SURE || w.other))) bill.doubt.push('date');
  }
  /* Cash minus change must be the total too, when the bill prints both. This finds a rounding that was not read. */
  function paidAgrees(bill, seen) {
    const [paid, back] = ['handed', 'change'].map((k) => seen[k].map((x) => money(x.split(OR)[0])));
    return !(paid.length && back.length) || paid.some((g) => back.some((b) => g - b === bill.total));
  }
  /* The total when the lines do not prove it: the reading that most other numbers on the bill support */
  function likelyTotal(seen, extras, rounding, read) {
    const all = (texts) => texts.flatMap(read), [tax, discount] = ['vat', 'discount'].map((k) => [...(extras[k] ? read(extras[k]) : []), 0]);
    const off = [0, ...read(rounding).filter((v) => v < 100).flatMap((v) => [v, -v])], paid = all(seen.handed), back = all(seen.change), named = all(seen.best);
    const afterChange = new Set(back.length ? paid.flatMap((g) => back.map((b) => g - b)) : paid);
    const added = new Set(all(seen.sub).flatMap((x) => tax.flatMap((t) => discount.flatMap((d) => off.map((o) => x + t - d + o)))));
    let texts = [...[...seen.best].reverse(), ...[...seen.total].reverse()];
    for (const k of ['maybe', 'sub', 'handed']) if (!texts.length) texts = [...seen[k]].reverse();
    const support = (v) => 2 * afterChange.has(v) + added.has(v) + named.includes(v) + (seen.best.length > 0 && v === read(seen.best.at(-1))[0]);
    let best = null, most = -1;
    for (const v of all(texts)) if (v > 0 && support(v) > most) { best = v; most = support(v); }
    return best;
  }
  function parse(words) {
    const rows = rowsOf(splitTimes(words));
    const bill = { supplier: '', bill_no: '', order_no: '', date: '', total: null, tax: 0, discount: 0, lines: [], doubt: [] };
    let header = rows.findIndex((r) => r.filter((w) => has([w], 'header')).length >= (r.some((w) => money(w.text)) ? 3 : 2));
    if (header < 0) header = null;
    // without column names, the lines of the bill come before the first total
    let firstTotal = rows.findIndex((r) => has(r, 'total') && r.some((w) => money(w.text) !== null));
    if (firstTotal < 0) firstTotal = rows.length;
    if (header !== null && header > firstTotal) header = null;  // the column names of a tax summary at the bottom
    const top = header ?? firstTotal;
    let lastFact = -1;
    for (let i = 0; i < top; i += 1) {
      let found = false;
      const date = bill.date ? '' : findDate(rows[i].map((w) => w.text).join(' '));
      if (date) { bill.date = date; found = true; doubtDate(bill, rows[i]); }
      for (const name of ['order_no', 'bill_no']) {
        const [value, sure] = valueAfter(rows[i], name);
        if (value && !bill[name] && value !== bill.order_no) {
          bill[name] = value; found = true;
          if (!sure || /[^A-Z0-9/-]/.test(value) || !/[A-Z]/.test(value)) bill.doubt.push(name);
        }
      }
      if (found) lastFact = i;
    }
    if (!bill.date) {  // shop receipts often print the date at the bottom
      const row = rows.find((r) => findDate(r.map((w) => w.text).join(' ')));
      if (row) { bill.date = findDate(row.map((w) => w.text).join(' ')); doubtDate(bill, row); }
    }
    for (const name of ['order_no', 'bill_no']) for (const row of rows.slice(top)) {  // the number may also stand below the total
      const [value] = valueAfter(row, name);
      if (value && !bill[name] && value !== bill.order_no && value !== bill.bill_no && value.length >= 3) { bill[name] = value; if (!bill.doubt.includes(name)) bill.doubt.push(name); }
    }
    codesWithoutLabel(bill, rows.slice(0, header !== null ? header : lastFact + 2));
    const start = header !== null ? header + 1 : lastFact + 1;
    bill.supplier = supplierOf(rows.slice(0, header !== null ? header : Math.max(start, 3)));
    let end = rows.length;
    const seen = { total: [], best: [], maybe: [], sub: [], handed: [], change: [] }, totals = seen.total, extras = { vat: null, discount: null };
    let rounding = '0';
    for (let i = start; i < rows.length; i += 1) {
      const row = rows[i], amounts = row.filter((w) => money(w.text) !== null).map(readings), total = has(row, 'total'), tax = has(row, 'vat');
      if (amounts.length >= 3 && lineOf('', amounts.slice(-3).map(choices))[0]) continue;  // quantity × price = amount, so "Tax stamp" is something that was sold
      const part = has(row, 'part') && !(total && has(row, 'included')), last = amounts.at(-1), back = has(row, 'change');
      if (part || (amounts.length && total)) end = Math.min(end, i);
      if (!amounts.length) continue;
      if (back || has(row, 'handed')) {
        seen[back ? 'change' : 'handed'].push(last);
        if (totals.length || seen.sub.length) continue;
      } else if (totals.length && seen.handed.length + seen.change.length) continue;  // what follows is a summary of the tax
      if (has(row, 'rounding') && !total) {
        const gap = totals.length ? Math.abs(money(last) - money(totals.at(-1))) : 0;
        if (gap > 0 && gap < 100 && money(last) >= 100) { totals.push(last); seen.best.push(last); } else rounding = last;  // "Rounding 182.00" is the new total
        continue;
      }
      if (total && has(row, 'not_total') && !/[.,]\d\d$/.test(latin(last.split(OR)[0]))) continue;  // "Total items: 3"
      if (has(row, 'sub')) seen.sub.push(last); else if (total && part && tax && !has(row, 'without')) seen.maybe.push(last);
      if (total && !part) { totals.push(last); if (has(row, 'best_total')) seen.best.push(last); }
      for (const kind of Object.keys(extras)) if (extras[kind] === null && has(row, kind) && !total) extras[kind] = last;
    }
    let table = tableOf(rows.slice(start, end));
    const swapped = priceFirst(header !== null ? rows[header] : [], rows.slice(start, end));
    if (swapped) table = table.map(([item, x]) => [item, x.length >= 3 ? [...x.slice(0, -3), x.at(-2), x.at(-3), x.at(-1)] : x]);
    const [lines, signs] = solve(table);
    bill.lines = lines;
    if (swapped === null) {  // 20 × 35 and 35 × 20 give the same amount, so a person must say which one is the price
      lines.forEach((x, i) => { if (table[i][1].length >= 3 && x.quantity * 100 !== x.price) x.doubt = unique([...x.doubt, 'quantity', 'price']); });
    }
    if (!setTotal(bill, totals, extras, signs, rounding)) { bill.doubt.push('total'); bill.total = likelyTotal(seen, extras, rounding, signs ? signFirst : choices); }
    else if (!paidAgrees(bill, seen)) bill.doubt.push('total');
    // two dates, and nothing tells which one is the date of the bill
    if (!bill.doubt.includes('date') && rows.some((r) => { const d = findDate(r.map((w) => w.text).join(' ')); return d && d !== bill.date && !has(r, 'other_date'); })) bill.doubt.push('date');
    for (const name of ['supplier', 'bill_no', 'date']) if (!bill[name] && !bill.doubt.includes(name)) bill.doubt.push(name);
    return bill;
  }
  /* Takes a missing date or total from other readings of the same photo. It stays marked, so that a person looks. */
  function fillIn(bill, others) {
    for (const k of ['date', 'total']) if (!bill[k]) {
      const found = others.map((o) => o[k]).filter(Boolean), votes = (v) => found.filter((x) => x === v).length;
      if (found.length) bill[k] = found.reduce((p, q) => (votes(q) > votes(p) ? q : p));
    }
  }
  return { fillIn, parse, money, distance, SIGNS, CAPITALS, scriptOf, whole, numbersIn, secondOpinion };
})();
if (typeof module !== 'undefined') module.exports = Reader;
