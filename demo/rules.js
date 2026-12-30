/* The checks from billmil/matching.py, for bills that you read in the browser.
   tests/test_browser_code.py checks that both give the same answer. Money is in paisa.
   Quantities may have three decimals, so they are added up as whole thousandths. */
'use strict';
const Rules = (() => {
  const STATUS_OF = { unclear_number: 'needs_fix', duplicate: 'hold', repeat: 'hold', over_quantity: 'hold', over_order: 'hold', over_price: 'hold', not_on_order: 'hold', no_order: 'review', possible_duplicate: 'review', total_mismatch: 'review', high_tax: 'review', future_date: 'review', not_received: 'wait' };
  const PRIORITY = ['needs_fix', 'hold', 'review', 'wait'];
  const normalNumber = (s) => s.normalize('NFKC').toUpperCase().replace(/[^\p{L}\p{M}\p{N}]/gu, '').replace(/[০-৯]/g, (d) => '০১২৩৪৫৬৭৮৯'.indexOf(d));
  const days = (a, b) => Math.abs(Date.parse(a) - Date.parse(b)) / 86400000;
  const milli = (q) => Math.round(q * 1000);
  const amount = (q, price) => Math.round(milli(q) * price / 1000);  // rounds half a paisa up, like the Python code
  const add = (lines, into = {}) => { lines.forEach((x) => { into[x.item] = (into[x.item] || 0) + milli(x.quantity); }); return into; };
  const result = (findings) => ({ findings, status: PRIORITY.find((s) => findings.some((f) => STATUS_OF[f.code] === s)) || 'ready', at_risk: findings.reduce((n, f) => n + (f.extra || 0), 0) });

  /* past: { paid, approved, waiting }, all lists of bills */
  function check(bill, orders, receipts, past = {}, policy = { price_tolerance: 0, duplicate_days: 7, most_tax: 0.15 }, today = null) {
    const [paid, approved, waiting] = ['paid', 'approved', 'waiting'].map((k) => (past[k] || []).filter((p) => p.supplier === bill.supplier));
    const number = normalNumber(bill.id), same = (p) => number && normalNumber(p.id) === number;
    for (const [code, others] of [['duplicate', paid], ['repeat', [...approved, ...waiting]]]) {
      const p = others.find(same);
      if (p) return result([{ code, expected: p.date, extra: bill.total }]);
    }
    const used = [...paid, ...approved];
    const findings = [...used, ...waiting].filter((p) => p.total === bill.total && days(p.date, bill.date) <= policy.duplicate_days).map((p) => ({ code: 'possible_duplicate', expected: p.id }));
    if (today && Date.parse(bill.date) > Date.parse(today) + 86400000) findings.push({ code: 'future_date', actual: bill.date });
    const tax = bill.tax || 0, discount = bill.discount || 0, goods = bill.lines.reduce((n, x) => n + amount(x.quantity, x.price), 0);
    if (goods + tax - discount !== bill.total) findings.push({ code: 'total_mismatch', expected: goods + tax - discount, actual: bill.total });
    const mostTax = Math.max(Math.round((goods - discount) * policy.most_tax), 0);
    if (tax > mostTax + 100) findings.push({ code: 'high_tax', expected: mostTax, actual: tax });
    const order = orders.find((o) => o.id === bill.order_id && o.supplier === bill.supplier);
    if (!order) return result(findings.concat({ code: 'no_order', actual: bill.order_id }));
    const received = {}, gone = {};
    receipts.filter((r) => r.order_id === order.id).forEach((r) => add(r.lines, received));
    used.filter((p) => p.order_id === order.id).forEach((p) => add(p.lines, gone));
    const billed = add(bill.lines), price = Object.fromEntries(order.lines.map((x) => [x.item, x.price])), seen = new Set(), ordered = add(order.lines);
    const came = Object.keys(received).length > 0;
    if (!came) findings.push({ code: 'not_received' });
    for (const x of bill.lines) {
      if (!(x.item in price)) { findings.push({ code: 'not_on_order', item: x.item, extra: amount(x.quantity, x.price) }); continue; }
      const over = x.price - price[x.item];
      if (over > policy.price_tolerance) findings.push({ code: 'over_price', item: x.item, expected: price[x.item], actual: x.price, extra: amount(x.quantity, over) });
      const open = Math.max((received[x.item] || 0) - (gone[x.item] || 0), 0);
      const left = Math.max((ordered[x.item] || 0) - (gone[x.item] || 0), 0);
      if (came && !seen.has(x.item) && billed[x.item] > open) findings.push({ code: 'over_quantity', item: x.item, expected: open / 1000, actual: billed[x.item] / 1000, extra: amount((billed[x.item] - open) / 1000, price[x.item]) });
      else if (!seen.has(x.item) && billed[x.item] > left) findings.push({ code: 'over_order', item: x.item, expected: left / 1000, actual: billed[x.item] / 1000, extra: amount((billed[x.item] - left) / 1000, price[x.item]) });
      seen.add(x.item);
    }
    return result(findings);
  }

  /* From billmil/link.py: connects the words on a bill to the suppliers, items and orders we know. */
  const key = (s) => s.normalize('NFC').toLowerCase().replace(/[^\p{L}\p{M}\p{N}]/gu, '');
  function likeness(x, y) {
    const a = key(x), b = key(y), la = [...a].length, lb = [...b].length;
    if (!a || !b) return 0;
    if (Math.min(la, lb) >= 4 && (a.includes(b) || b.includes(a))) return 0.9;
    return 1 - (typeof Reader === 'undefined' ? require('./reader.js') : Reader).distance(a, b) / Math.max(la, lb);
  }
  function closest(text, names, least = 0.6) {
    let best = null, score = least;
    for (const [k, options] of Object.entries(names)) for (const name of options.slice(0, 2)) {
      const s = likeness(text, name);
      if (s > score || (s === score && best === null)) { best = k; score = s; }
    }
    return best;
  }
  function findOrder(text, ids) {
    const wanted = normalNumber(text), exact = ids.find((o) => normalNumber(o) === wanted);
    if (exact) return exact;
    const digits = wanted.replace(/\D/g, ''), same = ids.filter((o) => digits && o.replace(/\D/g, '') === digits);
    return same.length === 1 ? same[0] : null;
  }
  return { check, amount, normalNumber, key, likeness, closest, findOrder };
})();
if (typeof module !== 'undefined') module.exports = Rules;
