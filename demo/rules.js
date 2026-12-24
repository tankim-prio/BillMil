/* The checks from billmil/matching.py, for bills that you read in the browser.
   tests/test_browser_code.py checks that both give the same answer. Money is in paisa. */
'use strict';
const Rules = (() => {
  const STATUS_OF = { unclear_number: 'needs_fix', duplicate: 'hold', over_quantity: 'hold', over_price: 'hold', not_on_order: 'hold', no_order: 'review', possible_duplicate: 'review', total_mismatch: 'review', not_received: 'wait' };
  const PRIORITY = ['needs_fix', 'hold', 'review', 'wait'];
  const normalNumber = (s) => s.toUpperCase().replace(/[^0-9A-Z]/g, '');
  const days = (a, b) => Math.abs(Date.parse(a) - Date.parse(b)) / 86400000;
  const add = (lines, into = {}) => { lines.forEach((x) => { into[x.item] = (into[x.item] || 0) + x.quantity; }); return into; };
  const result = (findings) => ({ findings, status: PRIORITY.find((s) => findings.some((f) => STATUS_OF[f.code] === s)) || 'ready', at_risk: findings.reduce((n, f) => n + (f.extra || 0), 0) });

  function check(bill, orders, receipts, paid = [], policy = { price_tolerance: 0, duplicate_days: 7 }) {
    const earlier = paid.filter((p) => p.supplier === bill.supplier);
    const same = earlier.find((p) => normalNumber(p.id) === normalNumber(bill.id));
    if (same) return result([{ code: 'duplicate', expected: same.date, extra: bill.total }]);
    const findings = earlier.filter((p) => p.total === bill.total && days(p.date, bill.date) <= policy.duplicate_days).map((p) => ({ code: 'possible_duplicate', expected: p.id }));
    const sum = bill.lines.reduce((n, x) => n + x.quantity * x.price, 0);
    if (sum !== bill.total) findings.push({ code: 'total_mismatch', expected: sum, actual: bill.total });
    const order = orders.find((o) => o.id === bill.order_id && o.supplier === bill.supplier);
    if (!order) return result(findings.concat({ code: 'no_order', actual: bill.order_id }));
    const received = {}, used = {};
    receipts.filter((r) => r.order_id === order.id).forEach((r) => add(r.lines, received));
    earlier.filter((p) => p.order_id === order.id).forEach((p) => add(p.lines, used));
    const billed = add(bill.lines), price = Object.fromEntries(order.lines.map((x) => [x.item, x.price])), seen = new Set();
    const came = Object.keys(received).length > 0;
    if (!came) findings.push({ code: 'not_received' });
    for (const x of bill.lines) {
      if (!(x.item in price)) { findings.push({ code: 'not_on_order', item: x.item, extra: x.quantity * x.price }); continue; }
      const over = x.price - price[x.item];
      if (over > policy.price_tolerance) findings.push({ code: 'over_price', item: x.item, expected: price[x.item], actual: x.price, extra: over * x.quantity });
      const open = Math.max((received[x.item] || 0) - (used[x.item] || 0), 0);
      if (came && !seen.has(x.item) && billed[x.item] > open) findings.push({ code: 'over_quantity', item: x.item, expected: open, actual: billed[x.item], extra: (billed[x.item] - open) * price[x.item] });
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
  return { check, normalNumber, key, likeness, closest, findOrder };
})();
if (typeof module !== 'undefined') module.exports = Rules;
