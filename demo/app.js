/* The whole page. On GitHub Pages data.json is a file made by Python. When api/main.py serves
   the page, data.json comes from the database and DATA.server is true, so actions are saved.
   Text from a bill can hold anything, so it goes into the page only through esc(), t() or safe(). */
'use strict';
const REPO = 'https://github.com/tankim-prio/BillMil';
const TODAY = '2026-12-24';  // the day of the sample data
const PAGES = ['check', 'bills', 'ask', 'how'], RULES = { price_tolerance: 0, duplicate_days: 7, most_tax: 0.15 }, TWO_PEOPLE = 5000000;  // paisa
const state = { lang: 'en', page: 'check', id: null, decision: {}, answer: {}, question: 'stuck', typed: '', reply: null, own: null, agent: {}, busy: false, error: '', asking: false, note: '', made: 0 };
let DATA;

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const L = () => (state.lang === 'en' ? 0 : 1);
const digits = (s) => (state.lang === 'bn' ? String(s).replace(/[0-9]/g, (d) => '০১২৩৪৫৬৭৮৯'[d]) : String(s));
/* t: a text pair from text.js, with {names} filled in, digits translated and HTML escaped */
const t = (pair, values = {}) => esc(digits(pair[L()].replace(/\{(\w+)\}/g, (_, k) => values[k])));
const safe = (s) => esc(digits(s));
const num = (n) => digits(Number(n).toLocaleString('en-US', { maximumFractionDigits: 3 }));
const now = () => { const d = new Date().toISOString().slice(0, 10); return DATA.server || d > TODAY ? d : TODAY; };
const taka = (paisa) => '৳' + (paisa / 100).toLocaleString('en-US', { minimumFractionDigits: paisa % 100 ? 2 : 0 });
const MONTHS = [['Jan', 'জানু'], ['Feb', 'ফেব্রু'], ['Mar', 'মার্চ'], ['Apr', 'এপ্রিল'], ['May', 'মে'], ['Jun', 'জুন'], ['Jul', 'জুলাই'], ['Aug', 'আগস্ট'], ['Sep', 'সেপ্টে'], ['Oct', 'অক্টো'], ['Nov', 'নভে'], ['Dec', 'ডিসে']];
const day = (iso) => { const [, m, d] = iso.split('-'); return `${Number(d)} ${MONTHS[m - 1][L()]}`; };
const supplier = (b) => (DATA.names.suppliers[b.supplier] ? DATA.names.suppliers[b.supplier][L()] : b.supplier);
const place = (b) => (DATA.names.suppliers[b.supplier] ? DATA.names.suppliers[b.supplier][L() + 2] : '');
const item = (key) => (DATA.names.items[key] ? DATA.names.items[key][L()] : key);
const due = (b) => b.due || b.date;

/* On the server the database knows the other bills. Here they are on the page, so each answer is
   worked out again after every decision, with the same rules (rules.js). */
const plainBill = (b) => ({ id: b.id, supplier: b.supplier, order_id: b.order_id, date: b.date, total: b.total, tax: b.tax, discount: b.discount, lines: lines(b).map((x) => ({ item: x.item, quantity: x.billed, price: x.price })) });
function result(b) {
  if (DATA.server || (b.result.status === 'needs_fix' && !state.answer[b.key])) return b.result;
  const at = DATA.bills.indexOf(b), others = DATA.bills.filter((x) => x !== b && x.supplier === b.supplier), is = (x, ...ds) => ds.includes(state.decision[x.key]);
  const past = { paid: DATA.paid, approved: others.filter((x) => is(x, 'yes', 'half')).map(plainBill), waiting: others.filter((x) => !is(x, 'yes', 'half', 'reject', 'back') && (at < 0 || DATA.bills.indexOf(x) < at)).map(plainBill) };
  const me = plainBill(b), r = Rules.check(me, b.orders || DATA.orders, b.receipts || DATA.receipts, past, RULES, now());
  return { ...r, lines_total: me.lines.reduce((n, x) => n + Rules.amount(x.quantity, x.price), 0) + me.tax - me.discount };
}
const paidOn = (b) => b.paid_on || (DATA.paid.find((p) => p.supplier === b.supplier && Rules.normalNumber(p.id) === Rules.normalNumber(b.id)) || {}).paid_on;
const lines = (b) => b.lines.map((x) => (state.answer[b.key] ? { ...x, billed: Number(state.answer[b.key]) } : x));
/* kind: which words to use for a result */
const KIND = [['duplicate', 'duplicate'], ['repeat', 'repeat'], ['total_mismatch', 'mismatch'], ['high_tax', 'tax'], ['future_date', 'future'], ['over_quantity', 'over'], ['over_order', 'order'], ['over_price', 'price'], ['not_on_order', 'notOrdered'], ['possible_duplicate', 'maybe'], ['no_order', 'noOrder'], ['not_received', 'wait']];
function kind(b) {
  const r = result(b);
  if (r.status === 'ready') return 'ready';
  if (r.status === 'needs_fix') return 'unclear';
  return KIND.find(([code]) => r.findings.some((f) => f.code === code))[1];
}
/* finding: the one to describe. Left out, it is the one that gives the bill its kind. */
function facts(b, finding) {
  const r = result(b), code = (KIND.find(([, k]) => k === kind(b)) || [])[0], f = finding || r.findings.find((x) => x.code === code) || {};
  const options = Object.keys(b.answers), cash = ['over_price', 'total_mismatch', 'high_tax'].includes(f.code);
  const show = (v) => (cash ? taka(v) : /^\d{4}-\d\d-\d\d$/.test(v) ? day(v) : v);
  return {
    id: b.id, total: taka(b.total), risk: taka(r.at_risk), right: taka(b.total - r.at_risk),
    item: f.item ? item(f.item) : '', expected: show(f.expected), actual: show(f.actual),
    paid: paidOn(b) ? day(paidOn(b)) : '', a: options[0], b: options[1], fits: options.find((n) => b.answers[n].status === 'ready'),
    n: state.answer[b.key], sum: taka(r.lines_total),
  };
}
/* One sentence for each problem on the bill */
function why(b) {
  const r = result(b), k = kind(b);
  if (k === 'ready' || k === 'unclear') return t(TEXT.why[k], facts(b));
  return r.findings.map((f) => t(TEXT.why[KIND.find(([c]) => c === f.code)[1]], facts(b, f))).join(' ');
}
const open = (b) => !state.decision[b.key];
const needsYou = () => DATA.bills.filter((b) => open(b) && ['hold', 'review', 'needs_fix'].includes(result(b).status));
const ready = () => DATA.bills.filter((b) => open(b) && result(b).status === 'ready' && !b.why_not);
const sum = (bills) => taka(bills.reduce((n, b) => n + b.total, 0));

function chip(b) {
  const d = state.decision[b.key];
  if (d) return `<span class="chip ${d === 'yes' ? 'yes' : d === 'half' ? 'needs_fix' : 'no'}">${t(TEXT.after[d])}</span>`;
  return `<span class="chip ${result(b).status}">${t(TEXT.state[kind(b)])}</span>`;
}

/* What the agent found: from the server, or a recorded run on the static page */
function agentOf(b) {
  if (state.answer[b.key]) return null;
  if (DATA.server) return state.agent[`${b.key}-${state.lang}`];
  const run = DATA.results.agent && b.sample && DATA.results.agent.details.find((x) => x.bill === b.id && x.lang === state.lang);
  return run ? { ...run, seen: run.tools.map((tool) => ({ tool })) } : null;
}
function agentPanel(b, k) {
  if (k === 'ready' || k === 'unclear') return '';
  const a = agentOf(b);
  if (!a) return DATA.server && b.decision !== 'yes' ? `<div><button type="button" class="second" data-do="agent"${state.busy ? ' disabled' : ''}>${t(state.busy ? TEXT.agent.busy : TEXT.agent.run)}</button></div>` : '';
  return `<details class="card"><summary>${t(TEXT.agent.title)}</summary><ol class="trail">${a.seen.map((x) => `<li><span class="chip who ${x.chosen_by === 'rule' ? 'code' : 'ai'}">${t(TEXT.who[x.chosen_by === 'rule' ? 'code' : 'ai'])}</span><span>${t(TEXT.agent.tools[x.tool])}</span></li>`).join('')}
<li><span class="chip who code">${t(TEXT.who.code)}</span><span>${t(TEXT.agent.wrote)}</span></li></ol><div class="msg box">${esc(a.message)}</div>${DATA.server ? '' : `<p class="small" style="padding:10px 0">${t(TEXT.agent.recorded)}</p>`}</details>`;
}

/* "Use my own bill": choose a file, wait, then correct what was read */
function ownView() {
  const o = state.own, top = `<div><h1>${t(TEXT.ownTitle)}</h1><p class="sub">${t(DATA.server ? TEXT.ownSubServer : TEXT.ownSub)}</p></div><div><button type="button" class="link" data-do="closeOwn">${t(TEXT.backToSamples)}</button></div>`;
  const error = o.error ? `<p class="note" role="alert">${t(TEXT.errors[o.error])}</p>` : '';
  if (o.step === 'busy') return `${top}<section class="card pad" role="status"><h2>${t(o.done ? TEXT.reading : TEXT.loadingReader, { n: Math.round(o.done * 100) })}</h2><progress max="1"${o.done ? ` value="${o.done}"` : ''}></progress></section>`;
  if (o.step === 'pick') return `${top}${error}<label class="drop" id="drop"><strong>${t(TEXT.choose)}</strong><span class="small">${t(TEXT.chooseNote)}</span><input type="file" id="file" accept="image/*,application/pdf"></label>
<div class="row"><span>${t(TEXT.noBill)}</span>${['en', 'bn'].map((l) => `<button type="button" class="pick" data-do="sample" data-v="${l}">${t(TEXT.photo[l])}</button>`).join('')}</div>`;
  const f = o.form, m = Own.match(f, DATA), bad = new Set(o.missing);
  const field = (name, label, value, look, more = '') => `<label class="field${bad.has(name) ? ' bad' : look ? ' look' : ''}"><span>${label}</span><input data-f="${name}" value="${esc(value)}" ${more}></label>`;
  const own = f.order === 'own', known = m.order && !own;
  const came = (i) => m.receipts.flatMap((r) => r.lines).filter((x) => x.item === m.items[i]).reduce((n, x) => n + x.quantity, 0);
  const agreed = (i) => { const x = m.order.lines.find((y) => y.item === m.items[i]); return x ? digits(taka(x.price)) : t(TEXT.notThere); };
  const line = (x, i) => { const name = `<span class="nth">${t(TEXT.item)}</span>`; return `<fieldset class="line"><legend class="off">${t(TEXT.item)} ${num(i + 1)}</legend>${field(`item-${i}`, name, x.item)}${field(`quantity-${i}`, t(TEXT.billed), x.quantity, x.doubt.length, 'inputmode="decimal"')}${field(`price-${i}`, t(TEXT.price), x.price, x.doubt.length, 'inputmode="decimal"')}
${own ? field(`received-${i}`, t(TEXT.received), x.received, false, 'inputmode="decimal"') + field(`agreed-${i}`, t(TEXT.agreed), x.agreed, false, 'inputmode="decimal"') : known ? `<span class="field"><span>${t(TEXT.received)}</span><b>${num(came(i))}</b></span><span class="field"><span>${t(TEXT.agreed)}</span><b>${agreed(i)}</b></span>` : ''}
<button type="button" class="link" data-do="drop" data-v="${i}" aria-label="${t(TEXT.removeLine)} ${num(i + 1)}">${t(TEXT.remove)}</button></fieldset>`; };
  const d = new Set(f.doubt), orders = [...DATA.orders.map((x) => [x.id, x.id]), ...(DATA.server ? [] : [['own', TEXT.orderOwn[L()]]]), ['none', TEXT.orderNone[L()]]];
  return `${top}${error}<p class="note">${t(o.key ? TEXT.changeNote : f.doubt.length || f.lines.some((x) => x.doubt.length) ? TEXT.lookYellow : TEXT.lookAll)}</p>
<div class="cols">${o.picture ? `<section class="paper"><img src="${o.picture}" alt="${t(TEXT.yourBill)}"></section>` : ''}
<section class="answer"><div class="card pad form">${field('supplier', t(TEXT.supplier), f.supplier, d.has('supplier'))}${field('number', t(TEXT.billNo), f.number, d.has('bill_no'))}${field('date', t(TEXT.date), f.date, d.has('date'), 'type="date"')}${field('discount', `${t(TEXT.discount)} (৳)`, f.discount, d.has('total'), 'inputmode="decimal"')}${field('tax', `${t(TEXT.tax)} (৳)`, f.tax, d.has('total'), 'inputmode="decimal"')}${field('total', `${t(TEXT.total)} (৳)`, f.total, d.has('total'), 'inputmode="decimal"')}
<label class="field${d.has('order') || d.has('order_no') ? ' look' : ''}"><span>${t(TEXT.order)}</span><select data-f="order">${orders.map(([v, words]) => `<option value="${esc(v)}"${v === f.order ? ' selected' : ''}>${esc(words)}</option>`).join('')}</select></label></div>
<div class="card pad"><h2>${t(TEXT.items)}</h2>${own ? `<p class="small">${t(TEXT.ownOrderNote)}</p>` : ''}${f.lines.map(line).join('')}<button type="button" class="link" data-do="add">${t(TEXT.addLine)}</button></div>
<div class="acts"><button type="button" class="main" data-do="checkOwn"${state.busy ? ' disabled' : ''}>${t(o.key ? TEXT.saveChange : TEXT.checkBill)}</button></div></section></div>`;
}

/* 12 blocks of 4 past weeks and the estimate, as one row of bars */
function spending(f) {
  const n = f.weeks.length, blocks = Array.from({ length: 12 }, (_, i) => f.weeks.slice(n - 48 + i * 4, n - 44 + i * 4).reduce((a, b) => a + b, 0));
  const start = (i) => new Date(Date.parse(f.from) + (n - 48 + i * 4) * 6048e5).toISOString().slice(0, 10);
  const most = Math.max(...blocks, f.high), m = (v) => `$${(v / 1e6).toFixed(1)}M`, W = 640, H = 190, step = W / 13, wide = step - 8, y = (v) => H - v / most * (H - 22);
  const bar = (v, i, cls, tip) => `<g class="bar ${cls}"><title>${tip}</title><rect x="${i * step}" y="0" width="${step}" height="${H}" fill="transparent"/><path d="M${i * step + 4} ${H}V${y(v) + 4}q0-4 4-4h${wide - 8}q4 0 4 4V${H}z"/></g>`;
  const mid = 12.5 * step;
  return `<svg class="chart" viewBox="0 0 ${W} ${H + 26}" role="img" aria-label="${t(TEXT.fc.alt, { low: m(f.low), high: m(f.high) })}">${blocks.map((v, i) => bar(v, i, '', `${digits(day(start(i)))}: ${digits(m(v))}`)).join('')}${bar(f.next_4_weeks, 12, 'next', `${t(TEXT.fc.next)}: ${digits(m(f.next_4_weeks))}`)}
<path class="range" d="M${mid} ${y(f.high)}V${y(f.low)}M${mid - 6} ${y(f.high)}h12M${mid - 6} ${y(f.low)}h12"/><line x1="0" x2="${W}" y1="${H}" y2="${H}"/>
<text x="4" y="${H + 19}">${digits(day(start(0)))} ${digits(start(0).slice(0, 4))}</text><text x="${W}" y="${H + 19}" text-anchor="end">${t(TEXT.fc.next)}</text></svg>`;
}

/* Answers from the bills on this page, including your decisions */
function answer(text) {
  const a = Ask.understand(text, DATA), mine = (b) => !a.supplier || b.supplier === a.supplier, live = DATA.bills.filter((b) => open(b) && mine(b));
  if (a.kind === 'policy') a.rules = a.rules.map((n) => DATA.policy.find((p) => p.number === n && p.lang === Ask.language(text)));
  const soon = new Date(Date.parse(now()) + 7 * 864e5).toISOString().slice(0, 10);
  a.bills = {
    stuck: () => live.filter((b) => result(b).status !== 'ready'), pay: () => live.filter((b) => result(b).status === 'ready'), due: () => live.filter((b) => b.due && b.due <= soon),
    risk: () => live.filter((b) => result(b).at_risk).sort((x, y) => result(y).at_risk - result(x).at_risk), supplier: () => live, paid: () => DATA.paid.filter(mine),
  }[a.kind]?.() || [];
  return a;
}

const VIEW = {
  check() {
    if (state.own) return ownView();
    const b = DATA.bills.find((x) => x.key === state.id), k = kind(b), f = facts(b), d = state.decision[b.key];
    const unclear = k === 'unclear';
    const wrong = (x, code) => result(b).findings.find((q) => q.item === x.item && q.code === code);
    const extra = (x) => result(b).findings.filter((q) => q.item === x.item).reduce((n, q) => n + q.extra, 0);
    const mark = (x) => (unclear ? 'unclear' : wrong(x, 'over_quantity') || wrong(x, 'over_order') ? 'over' : '');
    const billed = (x) => (unclear ? digits(`${f.a}/${f.b}?`) : num(x.billed));
    const samples = DATA.bills.filter((x) => x.sample).map((x) => `<button type="button" class="pick" data-do="open" data-v="${x.key}" aria-pressed="${x.key === b.key}">${t(TEXT.samples[x.sample])}</button>`).join('');
    const send = [['back', 'back'], ['yes', 'anyway']];
    const buttons = {
      ready: [['yes', 'approve'], ['later', 'later']], duplicate: [['reject', 'reject'], ['yes', 'isNew']], maybe: [['later', 'later'], ['yes', 'isNew']],
      wait: [['later', 'waiting'], ['yes', 'anyway']], noOrder: [['later', 'later'], ['yes', 'anyway']],
    }[k] || send;
    const half = d === 'half', block = DATA.server ? b.why_not : '', twoHere = half && !DATA.server;
    let act;
    if (unclear) act = Object.keys(b.answers).map((n) => `<button type="button" class="second" data-do="answer" data-v="${n}">${t(TEXT.act.says, { n })}</button>`).join('');
    else if (!d) act = buttons.filter(([v]) => v !== 'yes' || !block).map(([v, words], i) => `<button type="button" class="${i ? 'second' : 'main'}" data-do="decide" data-v="${v}"${state.busy ? ' disabled' : ''}>${t(TEXT.act[words])}</button>`).join('');
    else if (half && !block) act = `<button type="button" class="main" data-do="decide" data-v="yes">${t(twoHere ? TEXT.act.asDirector : TEXT.act.second)}</button>`;
    if (state.asking) act = `<form class="reason" id="reason"><label class="field"><span>${t(state.asking === 'remove' ? TEXT.removeWhy : TEXT.reason)}</span><input id="note" maxlength="500" required minlength="5" value="${esc(state.note)}"></label><button class="main">${t(state.asking === 'remove' ? TEXT.act.remove : TEXT.act.anyway)}</button><button type="button" class="second" data-do="cancel">${t(TEXT.act.cancel)}</button></form>`;
    const pay = DATA.server && d === 'yes' && DATA.me.role !== 'clerk' ? `<button type="button" data-do="paid">${t(TEXT.act.paid)}</button>` : '';
    const mine = !state.asking && !['yes', 'half'].includes(d) && (DATA.server || b.key.startsWith('own-')) ? `<div class="row"><button type="button" class="link" data-do="change">${t(TEXT.act.change)}</button><button type="button" class="link" data-do="remove">${t(TEXT.act.remove)}</button></div>` : '';
    const sent = (d === 'back' || d === 'reject') && TEXT.msg[k];
    const list = (key) => b.lines.map((x) => `${item(x.item)} ${x[key] ?? '–'}`).join(', ');
    const came = b.lines.some((x) => x.received);
    const trail = [!b.sample ? ['ai', t(TEXT.trail.read)] : ['code', t(TEXT.trail.sample)]];
    if (b.result.status === 'needs_fix') trail.push(['man', unclear ? t(TEXT.trail.asked) : t(TEXT.trail.confirmed, f)]);
    trail.push(['code', !b.order_id || k === 'noOrder' ? t(TEXT.trail.noOrder) : t(TEXT.trail.order, { id: b.orders ? '' : b.order_id, list: list('ordered') })]);
    trail.push(['code', came ? t(TEXT.trail.goods, { list: list('received') }) : t(TEXT.trail.noGoods)]);
    trail.push(['code', k === 'duplicate' ? t(TEXT.trail.pastSame, f) : ['repeat', 'maybe'].includes(k) ? t(TEXT.trail.pastLike) : t(TEXT.trail.past)]);
    return `
<div><h1>${t(TEXT.title)}</h1><p class="sub">${t(TEXT.sub)}</p></div>
<div class="row">${samples}<button type="button" class="pick own" data-do="own">${t(TEXT.own)}</button></div>
${problem()}
<div class="cols">
<section class="paper" aria-label="${t(TEXT.bill)}">
<div class="top"><div><strong>${esc(supplier(b))}</strong><br><span class="small">${esc(place(b))}</span></div><div><strong>${safe(b.id)}</strong><br><span class="small">${safe(b.date)}</span></div></div>
<div class="items">${lines(b).map((x) => `<div class="item"><span>${esc(item(x.item))}<br><span class="small"><span class="mark ${mark(x)}" style="margin-left:-6px;margin-right:0">${billed(x)}</span> × <span class="${wrong(x, 'over_price') ? 'mark over' : ''}" style="margin-right:0">${digits(taka(x.price))}</span></span></span><strong>${unclear ? '?' : digits(taka(Rules.amount(x.billed, x.price)))}</strong></div>`).join('')}
${['discount', 'tax'].filter((c) => b[c]).map((c) => `<div class="item"><span>${t(TEXT[c])}</span><span>${c === 'discount' ? '−' : ''}${digits(taka(b[c]))}</span></div>`).join('')}
<div class="item sum"><span>${t(TEXT.total)}</span><span>${digits(taka(b.total))}</span></div></div>
</section>
<section class="answer" aria-label="${t(TEXT.result)}">
<div class="verdict ${result(b).status}" aria-live="polite"><h2>${t(TEXT.verdict[k], f)}</h2><p>${why(b)}</p></div>
${unclear ? '' : `<div class="card"><table><thead><tr><th scope="col">${t(TEXT.item)}</th>${['ordered', 'received', 'billed', 'extra'].map((c) => `<th scope="col" class="n">${t(TEXT[c])}</th>`).join('')}</tr></thead><tbody>${lines(b).map((x) => `<tr><th scope="row" style="font-weight:500">${esc(item(x.item))}</th><td class="n">${x.ordered === null ? '–' : num(x.ordered)}</td><td class="n">${num(x.received)}</td><td class="n"><span class="mark ${mark(x)}">${num(x.billed)}</span></td><td class="n"><strong>${extra(x) ? digits(taka(extra(x))) : num(0)}</strong></td></tr>`).join('')}</tbody></table></div>`}
${act ? `<div class="acts">${act}</div>` : ''}
${block && (!d || half) && !unclear ? `<p class="note">${t(TEXT.whyNot[block])}</p>` : ''}
${d ? `<div class="done" role="status"><div class="row"><strong>${t(half ? TEXT.needsTwo : DATA.server ? TEXT.saved : TEXT.recorded, { s: TEXT.after[d][L()], who: (b.signed || []).join(', ') || TEXT.you[L()] })}</strong><span class="row">${pay}<button type="button" data-do="undo">${t(TEXT.act.undo)}</button></span></div>${sent ? `<div class="msg"><span class="small">${t(TEXT.msgTo)}</span><br>${agentOf(b) ? esc(agentOf(b).message) : t(TEXT.msg[k], f)}</div>` : ''}</div>` : ''}
${!d && state.answer[b.key] ? `<div><button type="button" class="link" data-do="undo">${t(TEXT.act.undo)}</button></div>` : ''}
<details class="card"><summary>${t(TEXT.how)}</summary><ol class="trail">${trail.map(([w, s]) => `<li><span class="chip who ${w}">${t(TEXT.who[w])}</span><span>${s}</span></li>`).join('')}</ol></details>
${agentPanel(b, k)}
${mine}
<p class="small">${t(TEXT.human)}</p>
</section></div>`;
  },

  bills() {
    const need = needsYou().length, good = ready();
    const caught = DATA.bills.filter((b) => !['yes', 'half'].includes(state.decision[b.key])).reduce((n, b) => n + result(b).at_risk, 0);
    const F = DATA.results.forecast;
    const byDue = [...good].sort((a, b) => due(a).localeCompare(due(b)));
    return `
<div class="row between"><div><h1>${need > 1 ? t(TEXT.needYou, { n: need }) : t(need ? TEXT.needOne : TEXT.needNone)}</h1><p class="sub">${t(TEXT.billsSub)}</p></div>
${good.length ? `<button type="button" class="main" data-do="approveAll">${t(TEXT.approveAll, { n: good.length })}</button>` : ''}</div>
<div class="card"><table><thead><tr><th scope="col">${t(TEXT.supplier)}</th><th scope="col" class="wide">${t(TEXT.due)}</th><th scope="col" class="n">${t(TEXT.amount)}</th><th scope="col">${t(TEXT.status)}</th></tr></thead><tbody>
${DATA.bills.map((b) => `<tr><th scope="row"><button type="button" class="link" data-do="open" data-v="${b.key}">${esc(supplier(b))}</button></th><td class="wide">${b.due ? digits(day(b.due)) : '–'}</td><td class="n">${digits(taka(b.total))}</td><td>${chip(b)}</td></tr>`).join('')}
</tbody></table></div>
<div class="cols" style="align-items:stretch"><section class="card pad grow2"><h2>${good.length ? t(TEXT.dueTitle, { total: sum(good) }) : t(TEXT.dueNone)}</h2>
${good.length ? `<table>${`<tbody>${byDue.map((b) => `<tr><td>${digits(day(due(b)))}</td><td>${esc(supplier(b))}</td><td class="n"><strong>${digits(taka(b.total))}</strong></td></tr>`).join('')}</tbody>`}</table>` : ''}
<p class="small">${t(TEXT.dueNote)}</p></section>
<section class="dark pad grow1"><h2>${t(TEXT.caught)}</h2><div class="big">${digits(taka(caught))}</div><p>${t(TEXT.caughtNote)}</p></section></div>
${F ? `<section class="card pad"><h2>${t(TEXT.fc.title, { v: `$${(F.next_4_weeks / 1e6).toFixed(1)}M` })}</h2><p class="small">${t(TEXT.fc.note, { low: `$${(F.low / 1e6).toFixed(1)}M`, high: `$${(F.high / 1e6).toFixed(1)}M` })}</p>${spending(F)}
<details><summary>${t(TEXT.fc.how)}</summary><p>${t(TEXT.fc.why, { n: F.tests })}</p><table class="tight"><tbody>${Object.entries(F.average_error).sort((x, y) => x[1] - y[1]).map(([m, e]) => `<tr><th scope="row">${t(TEXT.fc.methods[m])}${m === F.used ? ` <span class="chip live">${t(TEXT.fc.used)}</span>` : ''}</th><td class="n">${digits((e * 100).toFixed(1))}%</td></tr>`).join('')}</tbody></table></details></section>` : ''}`;
  },

  ask() {
    const line = (b, words) => `<li><button type="button" class="link inline" data-do="open" data-v="${b.key}">${esc(supplier(b))}</button>, ${digits(taka(b.total))}${words ? `${L() ? '।' : '.'} ${why(b)}` : ''} <span class="src">(${safe(b.id)})</span></li>`;
    const list = (xs, words) => (xs.length ? `<ul class="list">${xs.map((b) => line(b, words)).join('')}</ul>` : '');
    const a = state.reply || answer(TEXT.q[state.question][L()]);
    let body;
    if (a.kind === 'policy') body = a.rules.map((r, i) => `<div><h2>${esc(r.title)}</h2><p>${i || !a.picked ? esc(r.text) : a.picked.reduce((s, x) => s.replace(esc(x), () => `<mark>${esc(x)}</mark>`), esc(r.text))}</p><span class="src">(${t(TEXT.a.rule, { n: r.number })})</span></div>`).join('') + `<p class="small">${a.picked && a.picked.length ? `${t(TEXT.a.picked)} ` : ''}${t(TEXT.a.policyNote)}</p>`;
    else if (a.kind === 'unknown') body = `<h2>${t(TEXT.a.unknown)}</h2><p>${t(TEXT.a.try)}</p>`;
    else {
      const x = a.bills, name = a.supplier && DATA.names.suppliers[a.supplier][L()], total = sum(x);
      const paid = (p) => `<li>${esc(DATA.names.suppliers[p.supplier] ? DATA.names.suppliers[p.supplier][L()] : p.supplier)}, ${digits(taka(p.total))}, ${digits(day(p.paid_on))} <span class="src">(${safe(p.id)})</span></li>`;
      const head = { stuck: [TEXT.a.stuck, TEXT.a.stuckNone], pay: [TEXT.a.pay, TEXT.a.payNone], due: [TEXT.a.due, TEXT.a.dueNone], supplier: [TEXT.a.owe, TEXT.a.oweNone], paid: [TEXT.a.paid, TEXT.a.paidNone] }[a.kind];
      if (a.kind === 'risk') body = x.length ? `<h2>${t(TEXT.a.most, { s: supplier(x[0]), risk: taka(result(x[0]).at_risk) })}</h2>${list(x.slice(0, 1), true)}` : `<h2>${t(TEXT.a.mostNone)}</h2>`;
      else body = `<h2>${t(x.length ? head[0] : head[1], { n: x.length, total, s: name || '' })}</h2>${a.kind === 'paid' ? (x.length ? `<ul class="list">${x.map(paid).join('')}</ul>` : '') : list(x, a.kind !== 'pay')}`;
      body += `<p class="small">${t(TEXT.a.how)}</p>`;
    }
    return `
<div><h1>${t(TEXT.askTitle)}</h1><p class="sub">${t(TEXT.askSub)}</p></div>
<form class="askbox" id="ask"><input id="q" aria-label="${t(TEXT.askTitle)}" placeholder="${t(TEXT.askHint)}" maxlength="300" value="${esc(state.typed)}"><button class="main">${t(TEXT.askGo)}</button></form>
<div class="row">${Object.keys(TEXT.q).map((q) => `<button type="button" class="pick" data-do="question" data-v="${q}" aria-pressed="${!state.reply && q === state.question}">${t(TEXT.q[q])}</button>`).join('')}</div>
<section class="card pad" aria-live="polite" style="display:flex;flex-direction:column;gap:14px">${state.reply ? `<p class="small">${esc(state.typed)}</p>` : ''}${state.busy ? `<p>${t(TEXT.agent.busy)}</p>` : body}</section>`;
  },

  how() {
    const words = (x) => (Array.isArray(x) ? t(x) : esc(x));
    return `
<div><h1>${t(TEXT.howTitle)}</h1><p class="sub">${t(TEXT.howSub)}</p></div>
<div class="card"><table class="stack"><thead><tr>${['stage', 'does', 'built', 'ready'].map((c) => `<th scope="col">${t(TEXT[c])}</th>`).join('')}</tr></thead><tbody>
${TEXT.stages.map(([w, name, does, built, where]) => `<tr><th scope="row"><span class="chip who ${w}">${t(TEXT.who[w])}</span>${t(name)}</th><td>${t(does)}</td><td><strong>${words(built)}</strong></td><td><span class="chip ${where ? 'plan' : 'live'}">${t(TEXT.where[where])}</span></td></tr>`).join('')}
</tbody></table></div>
<section><h2>${t(TEXT.testTitle)}</h2><p class="sub">${t(TEXT.testSub)}</p></section>
${tests()}
<p><a href="${REPO}">${t(TEXT.code)}</a></p>`;
  },
};

/* Every number comes from eval/results, which the tests write */
function tests() {
  const { reading_model: M, reading_rules: Q, agent: G, questions: K, rag: A, real_receipts: E } = DATA.results, pc = (v) => `${num(Math.round(v * 100))}%`, part = (s) => { const [a, b] = s.split('/'); return L() ? digits(`${b} বারের মধ্যে ${a}`) : `${a} of ${b}`; }, out = [], T = TEXT.tests;
  const box = (title, body) => out.push(`<section class="card pad"><h3>${t(title)}</h3>${body}</section>`);
  if (E) {
    const { unseen: now, unseen_before: old } = E;
    box(T.real, `<p class="small">${t(T.realNote, { n: now.receipts, w: now.date_wrong_without_warning + now.total_wrong_without_warning })}</p><div class="scroll"><table class="tight"><thead><tr><th></th><th class="n">${t(T.before)}</th><th class="n">${t(T.after)}</th></tr></thead><tbody>${[['total', T.total], ['date', T.date], ['supplier', T.shop]].map(([k, name]) => `<tr><th scope="row">${t(name)}</th><td class="n">${pc(old[k] / old.receipts)}</td><td class="n">${pc(now[k] / now.receipts)}</td></tr>`).join('')}</tbody></table></div>`);
  }
  if (Q) {
    const sets = { clean: { rules: Q.test, ...(M ? { no_lora: M.test.no_lora, lora: M.test.lora } : {}) }, hard: { rules: Q.hard, ...(M ? { no_lora: M.hard.no_lora, lora: M.hard.lora } : {}) } };
    const row = (name, k) => `<tr><th scope="row">${t(name)}</th>${['en', 'bn'].map((l) => `<td class="n">${pc(sets.clean[k][l].f1)}</td><td class="n">${pc(sets.clean[k][l].bills_fully_right)}</td>`).join('')}<td class="n">${pc(sets.hard[k].all.f1)}</td><td class="n">${num(sets.clean[k].all.wrong_without_warning + sets.hard[k].all.wrong_without_warning)}</td></tr>`;
    box(T.reading, `<p class="small">${t(T.readingNote, { n: Q.test.all.bills, h: Q.hard.all.bills, f: Q.fonts.all.bills, g: pc(Q.fonts.all.bills_fully_right) })}</p><div class="scroll"><table class="tight"><thead><tr><th></th><th colspan="2" class="n">${t(T.en)}</th><th colspan="2" class="n">${t(T.bn)}</th><th class="n">${t(T.hard)}</th><th></th></tr><tr><th>${t(T.method)}</th>${[0, 1].map(() => `<th class="n">${t(T.fields)}</th><th class="n">${t(T.perfect)}</th>`).join('')}<th class="n">${t(T.fields)}</th><th class="n">${t(T.silent)}</th></tr></thead><tbody>${row(T.rules, 'rules')}${M ? row(T.noLora, 'no_lora') + row(T.lora, 'lora') : ''}</tbody></table></div>${M ? `<p style="margin-top:12px">${t(T.loraText, { a: digits((M.cord_test_word_f1.no_lora * 100).toFixed(0)), b: digits((M.cord_test_word_f1.lora * 100).toFixed(0)), n: num(M.trained_numbers.lora), all: num(Math.round(M.all_numbers / 1e6)) })}</p>` : ''}`);
  }
  if (K) box(T.ask, `<p>${t(T.askText, { a: K.new.right, n: K.new.questions, b: K.tuned.right + K.tuned_later.right + K.tuned_last.right, m: K.tuned.questions + K.tuned_later.questions + K.tuned_last.questions })}${A ? ` ${t(T.ragText, { a: A.new.right, n: A.new.questions, w: part(A.picked_right) })}` : ''}</p>`);
  if (G) box(T.agent, `<p>${t(T.agentText, { found: part(G.found_what_was_needed), used: G.tools_used_on_average })}</p>`);
  return out.join('');
}

const api = async (path, method = 'GET', body = undefined) => {
  let r;
  try { r = await fetch(path, body instanceof FormData ? { method, body } : { method, headers: body && { 'content-type': 'application/json' }, body: body && JSON.stringify(body) }); } catch { throw new Error('server'); }
  if (r.ok) return r.json();
  if (r.status === 401 && path !== 'login') { location.reload(); }
  const say = (await r.json().catch(() => ({}))).detail;
  const e = new Error({ 401: 'login', 403: 'role', 409: say === 'changed' ? 'changed' : 'refused', 413: 'large', 415: 'file', 422: 'missing', 429: 'tries' }[r.status] || 'server');
  e.say = typeof say === 'string' ? say : '';
  throw e;
};
const adopt = (b) => { b.key = String(b.key); if (b.decision) state.decision[b.key] = b.decision; else if (DATA.server) delete state.decision[b.key]; return b; };
const put = (b) => { const i = DATA.bills.findIndex((x) => x.key === adopt(b).key); if (i < 0) DATA.bills.push(b); else DATA.bills[i] = b; };
/* One decision can change the answer for other bills, so everything is loaded again */
async function reload() {
  DATA = await (await fetch('data.json')).json();
  if (!DATA.me) return;
  DATA.bills.forEach(adopt);
  if (!DATA.bills.some((b) => b.key === state.id)) state.id = DATA.bills[0]?.key;
}
/* Runs something on the server and shows the page again when it is done */
async function ask(job) {
  state.busy = true; state.error = ''; draw();
  try { await job(); } catch (e) { state.error = e.message in TEXT.errors ? e.message : 'server'; state.say = e.say; if (state.error === 'changed') await reload(); }
  state.busy = false; draw();
}
const problem = () => (state.error ? `<p class="note" role="alert">${t(TEXT.errors[state.error])}${state.say && state.error === 'refused' ? ` ${esc(state.say)}.` : ''}</p>` : '');
const save = (key, action, note = '') => ask(async () => { const b = DATA.bills.find((x) => x.key === key); await api(`bills/${key}/decision`, 'POST', { action, note, seen: b.result.status }); await reload(); });
/* On the static page you play every role yourself */
function decideHere(b, action) {
  const before = state.decision[b.key], same = (x) => x.supplier === b.supplier && x.order_id === b.order_id;
  const others = [...DATA.paid.filter(same), ...DATA.bills.filter((x) => x !== b && same(x) && ['yes', 'half'].includes(state.decision[x.key]))];  // one order counts as one amount
  state.decision[b.key] = action === 'yes' && others.reduce((n, x) => n + x.total, b.total) > TWO_PEOPLE && before !== 'half' ? 'half' : action;
}

async function readOwn(file) {
  const o = { step: 'busy', done: 0 };
  state.own = o; draw();
  try {
    let bill, picture;
    if (DATA.server) {
      const form = new FormData(); form.append('file', file);
      const r = await api('bills/read', 'POST', form);
      bill = r;
      picture = file.type.startsWith('image/') ? URL.createObjectURL(file) : (await Own.picture(file));
    } else {
      const r = await Own.read(file, (p) => { if (state.own === o) { o.done = p; draw(); } });
      bill = r.bill; picture = r.picture;
    }
    if (!bill.lines.length && !bill.bill_no && bill.total === null) throw new Error('nothing');
    if (state.own !== o) return;
    state.own = { step: 'edit', picture, missing: [], form: Own.toForm(bill, DATA, L()) };
    if (DATA.server && state.own.form.order === 'own') state.own.form.order = 'none';
  } catch (e) {
    if (state.own !== o) return;
    state.own = { step: 'pick', error: e.message in TEXT.errors ? e.message : 'offline' };
  }
  draw();
}

const DO = {
  open(v) { state.id = String(v); state.own = null; state.error = ''; state.asking = false; location.hash = `check/${v}`; },
  own() { state.own = { step: 'pick' }; },
  closeOwn() { state.own = null; },
  async sample(v) { const r = await fetch(`samples/bill-${v}.jpg`); await readOwn(new File([await r.blob()], 'bill.jpg', { type: 'image/jpeg' })); },
  add() { state.own.form.lines.push({ item: '', quantity: '', price: '', received: '', agreed: '', doubt: [] }); },
  drop(v) { state.own.form.lines.splice(v, 1); },
  checkOwn() {
    const o = state.own;
    o.missing = Own.missing(o.form); o.error = o.missing.length ? 'missing' : '';
    if (o.error) return;
    const b = Own.toBill(o.form, DATA);
    if (!DATA.server) { if (o.key) delete state.decision[o.key]; else state.made += 1; b.key = o.key || `own-${state.made}`; put(b); DO.open(b.key); return; }
    ask(async () => {
      const cash = (n) => (n / 100).toFixed(2);
      const saved = await api(o.key ? `bills/${o.key}` : 'bills', o.key ? 'PUT' : 'POST', { number: b.id, supplier: b.supplier, order_id: b.order_id, billed_on: b.date, total: cash(b.total), tax: cash(b.tax), discount: cash(b.discount), lines: b.lines.map((x) => ({ item: x.item, quantity: x.billed, price: cash(x.price) })) });
      await reload(); DO.open(saved.key);
    });
  },
  change() { const b = DATA.bills.find((x) => x.key === state.id); state.own = { step: 'edit', key: b.key, picture: null, missing: [], form: Own.fromBill(b) }; },
  remove() { state.asking = 'remove'; state.note = ''; },
  removeNow() {
    const key = state.id;
    state.asking = false;
    if (DATA.server) { ask(async () => { await api(`bills/${key}/remove`, 'POST', { note: state.note }); await reload(); location.hash = 'bills'; }); return; }
    DATA.bills = DATA.bills.filter((b) => b.key !== key); delete state.decision[key]; state.id = DATA.bills[0].key; location.hash = 'bills';
  },
  agent() { const b = DATA.bills.find((x) => x.key === state.id), at = `${b.key}-${state.lang}`; ask(async () => { state.agent[at] = await api(`bills/${b.key}/investigate?lang=${state.lang}`, 'POST'); }); },
  answer(v) {
    if (!DATA.server) { state.answer[state.id] = v; return; }
    const b = DATA.bills.find((x) => x.key === state.id);
    ask(async () => { await api(`bills/${b.key}/fields`, 'PATCH', { item: b.result.findings.find((f) => f.code === 'unclear_number').item, quantity: Number(v) }); await reload(); });
  },
  /* Approving a bill that has a problem needs a reason */
  decide(v) {
    const b = DATA.bills.find((x) => x.key === state.id);
    if (v === 'yes' && result(b).status !== 'ready' && !state.asking) { state.asking = true; state.note = ''; return; }
    state.asking = false;
    if (DATA.server) save(state.id, v, state.note); else decideHere(b, v);
  },
  cancel() { state.asking = false; },
  paid() { ask(async () => { await api(`bills/${state.id}/paid`, 'POST'); await reload(); location.hash = 'bills'; }); },
  undo() {
    if (DATA.server) { save(state.id, 'undo'); return; }
    if (state.decision[state.id]) delete state.decision[state.id]; else delete state.answer[state.id];
  },
  approveAll() {
    if (!DATA.server) { ready().forEach((b) => decideHere(b, 'yes')); return; }
    ask(async () => { for (const b of ready()) await api(`bills/${b.key}/decision`, 'POST', { action: 'yes', seen: 'ready' }); await reload(); });
  },
  question(v) { state.question = v; state.reply = null; state.typed = ''; },
};

const pages = () => (DATA.server ? [...PAGES.slice(0, 3), 'office', 'how'] : PAGES);
function draw() {
  document.documentElement.lang = state.lang;
  document.getElementById('lang').textContent = TEXT.otherLang[L()];
  const signedOut = DATA.server && !DATA.me, n = signedOut ? 0 : needsYou().length;
  document.getElementById('nav').innerHTML = signedOut ? '' : pages().map((p) => `<a href="#${p}"${p === state.page ? ' aria-current="page"' : ''}>${t(TEXT.nav[p])}${p === 'bills' && n ? `<span class="badge">${num(n)}</span>` : ''}</a>`).join('');
  document.getElementById('me').innerHTML = DATA.me ? `${esc(DATA.me.name)}, ${t(TEXT.roles[DATA.me.role])} <button type="button">${t(TEXT.office.signOut)}</button>` : '';
  document.getElementById('main').innerHTML = signedOut ? Office.signIn() : state.page === 'office' ? Office.view() : !DATA.bills.length && state.page === 'check' && !state.own ? Office.empty() : VIEW[state.page]();
}
function route() {
  const [page, id] = location.hash.slice(1).split('/');
  const before = state.page;
  state.page = pages().includes(page) ? page : 'check';
  const same = (DATA.bills || []).find((b) => b.key === id || b.id === id);
  if (same) state.id = same.key;
  draw();
  if (before !== state.page) window.scrollTo(0, 0);
}
document.getElementById('main').addEventListener('click', (e) => {
  const el = e.target.closest('[data-do]');
  if (!el) return;
  DO[el.dataset.do](el.dataset.v);
  if (el.dataset.do !== 'sample') draw();
  if (state.asking) { document.getElementById('note').focus(); return; }
  const again = document.querySelector(`#main [data-do="${el.dataset.do}"][data-v="${el.dataset.v}"]`);
  if (again) again.focus({ preventScroll: true }); else document.getElementById('main').focus({ preventScroll: true });
});
/* Typing in the form only stores the value. A new order changes other fields, so it draws again. */
document.getElementById('main').addEventListener('input', (e) => {
  if (e.target.id === 'note') state.note = e.target.value;
  if (e.target.dataset.g) Office.type(e.target);
  const name = e.target.dataset.f;
  if (!name) return;
  const [field, i] = name.split('-');
  if (i === undefined) state.own.form[field] = e.target.value; else state.own.form.lines[i][field] = e.target.value;
  if (name === 'order') { draw(); document.querySelector('[data-f=order]').focus(); }
});
document.getElementById('main').addEventListener('change', (e) => { if (e.target.id === 'file' && e.target.files[0]) readOwn(e.target.files[0]); });
document.getElementById('main').addEventListener('submit', (e) => {
  e.preventDefault();
  if (e.target.id === 'reason') { if (state.asking === 'remove') DO.removeNow(); else DO.decide('yes'); draw(); return; }
  if (e.target.id !== 'ask') { Office.send(e.target.id); return; }
  const text = document.getElementById('q').value.trim();
  if (text.length < 2) return;
  state.typed = text;
  if (!DATA.server) { state.reply = answer(text); draw(); document.getElementById('q').focus(); return; }
  state.reply = { kind: 'unknown' };
  ask(async () => { const a = await api('ask', 'POST', { text }); a.bills.forEach((b) => { b.key = String(b.key); }); state.reply = a.kind === 'risk' ? { ...a, bills: a.bills.filter((b) => b.result.at_risk && !b.decision).sort((x, y) => y.result.at_risk - x.result.at_risk) } : a; });
});
for (const type of ['dragover', 'drop']) document.getElementById('main').addEventListener(type, (e) => {
  if (!e.target.closest('#drop')) return;
  e.preventDefault();
  if (type === 'drop' && e.dataTransfer.files[0]) readOwn(e.dataTransfer.files[0]);
});
document.getElementById('lang').addEventListener('click', () => {
  state.lang = state.lang === 'en' ? 'bn' : 'en';
  try { localStorage.setItem('billmil-lang', state.lang); } catch { /* private window */ }
  draw();
});

document.getElementById('me').addEventListener('click', (e) => { if (e.target.closest('button')) DO.signOut(); });

window.addEventListener('DOMContentLoaded', async () => {
  try { if (localStorage.getItem('billmil-lang') === 'bn') state.lang = 'bn'; } catch { /* private window */ }
  try {
    const r = await fetch('data.json');
    if (!r.ok) throw new Error(r.status);
    DATA = await r.json();
  } catch {
    document.getElementById('main').innerHTML = `<p class="note">${t(TEXT.loadError)}</p>`;
    return;
  }
  if (!DATA.server || DATA.me) { DATA.bills.forEach(adopt); state.id = DATA.bills[0]?.key; }
  window.addEventListener('hashchange', route);
  route();
});
