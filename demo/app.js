/* The whole page. On GitHub Pages data.json is a file made by Python. When api/main.py serves
   the page, data.json comes from the database and DATA.server is true, so actions are saved. */
'use strict';
const REPO = 'https://github.com/tankim-prio/BillMil';
const TODAY = '2026-12-24';  // the day of the sample data
const PAGES = ['check', 'bills', 'ask', 'how'];
const state = { lang: 'en', page: 'check', id: null, decision: {}, answer: {}, question: 'stuck', typed: '', reply: null, own: null, agent: {}, busy: false, error: '' };
let DATA;

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const L = () => (state.lang === 'en' ? 0 : 1);
const digits = (s) => (state.lang === 'bn' ? String(s).replace(/[0-9]/g, (d) => '০১২৩৪৫৬৭৮৯'[d]) : String(s));
/* t: a text pair from text.js, with {names} filled in, digits translated and HTML escaped */
const t = (pair, values = {}) => esc(digits(pair[L()].replace(/\{(\w+)\}/g, (_, k) => values[k])));
const num = (n) => digits(n.toLocaleString('en-US'));
const taka = (paisa) => '৳' + (paisa / 100).toLocaleString('en-US', { minimumFractionDigits: paisa % 100 ? 2 : 0 });
const MONTHS = [['Jan', 'জানু'], ['Feb', 'ফেব্রু'], ['Mar', 'মার্চ'], ['Apr', 'এপ্রিল'], ['May', 'মে'], ['Jun', 'জুন'], ['Jul', 'জুলাই'], ['Aug', 'আগস্ট'], ['Sep', 'সেপ্টে'], ['Oct', 'অক্টো'], ['Nov', 'নভে'], ['Dec', 'ডিসে']];
const day = (iso) => { const [, m, d] = iso.split('-'); return `${Number(d)} ${MONTHS[m - 1][L()]}`; };
const supplier = (b) => (DATA.names.suppliers[b.supplier] ? DATA.names.suppliers[b.supplier][L()] : b.supplier);
const place = (b) => (DATA.names.suppliers[b.supplier] ? DATA.names.suppliers[b.supplier][L() + 2] : '');
const item = (key) => (DATA.names.items[key] ? DATA.names.items[key][L()] : key);
const due = (b) => b.due || b.date;

const result = (b) => (state.answer[b.key] ? b.answers[state.answer[b.key]] : b.result);
const lines = (b) => b.lines.map((x) => (state.answer[b.key] ? { ...x, billed: Number(state.answer[b.key]) } : x));
/* kind: which words to use for a result */
const KIND = [['duplicate', 'duplicate'], ['total_mismatch', 'mismatch'], ['over_quantity', 'over'], ['over_price', 'price'], ['not_on_order', 'notOrdered'], ['possible_duplicate', 'maybe'], ['no_order', 'noOrder'], ['not_received', 'wait']];
function kind(b) {
  const r = result(b);
  if (r.status === 'ready') return 'ready';
  if (r.status === 'needs_fix') return 'unclear';
  return KIND.find(([code]) => r.findings.some((f) => f.code === code))[1];
}
/* finding: the one to describe. Left out, it is the one that gives the bill its kind. */
function facts(b, finding) {
  const r = result(b), code = (KIND.find(([, k]) => k === kind(b)) || [])[0], f = finding || r.findings.find((x) => x.code === code) || {};
  const options = Object.keys(b.answers), cash = ['over_price', 'total_mismatch'].includes(f.code);
  const show = (v) => (cash ? taka(v) : v);
  return {
    id: b.id, total: taka(b.total), risk: taka(r.at_risk), right: taka(b.total - r.at_risk),
    item: f.item ? item(f.item) : '', expected: show(f.expected), actual: show(f.actual),
    paid: b.paid_on ? day(b.paid_on) : '', a: options[0], b: options[1], fits: options.find((n) => b.answers[n].status === 'ready'),
    n: state.answer[b.key], sum: taka(r.lines_total),
  };
}
/* One sentence for each problem on the bill */
function why(b) {
  const r = result(b), k = kind(b);
  if (k === 'ready' || k === 'unclear') return t(TEXT.why[k], facts(b));
  return r.findings.filter((f) => k !== 'duplicate' || f.code === 'duplicate').map((f) => t(TEXT.why[KIND.find(([c]) => c === f.code)[1]], facts(b, f))).join(' ');
}
const open = (b) => !state.decision[b.key];
const needsYou = () => DATA.bills.filter((b) => open(b) && ['hold', 'review', 'needs_fix'].includes(result(b).status));
const ready = () => DATA.bills.filter((b) => open(b) && result(b).status === 'ready');
const sum = (bills) => taka(bills.reduce((n, b) => n + b.total, 0));

function chip(b) {
  const d = state.decision[b.key];
  if (d) return `<span class="chip ${d === 'yes' ? 'yes' : 'no'}">${t(TEXT.after[d])}</span>`;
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
  if (!a) return DATA.server ? `<div><button type="button" class="second" data-do="agent"${state.busy ? ' disabled' : ''}>${t(state.busy ? TEXT.agent.busy : TEXT.agent.run)}</button></div>` : '';
  const by = a.written_by === 'model' ? t(TEXT.agent.byModel) : a.why_template ? t(TEXT.agent.refused) : t(TEXT.agent.byTemplate);
  return `<details class="card"><summary>${t(TEXT.agent.title)}</summary><ol class="trail">${a.seen.map((x) => `<li><span class="chip who ${x.chosen_by === 'rule' ? 'code' : 'ai'}">${t(TEXT.who[x.chosen_by === 'rule' ? 'code' : 'ai'])}</span><span>${t(TEXT.agent.tools[x.tool])}</span></li>`).join('')}
<li><span class="chip who ${a.written_by === 'model' ? 'ai' : 'code'}">${t(TEXT.who[a.written_by === 'model' ? 'ai' : 'code'])}</span><span>${by}</span></li></ol><div class="msg box">${esc(a.message)}</div>${DATA.server ? '' : `<p class="small" style="padding:10px 0">${t(TEXT.agent.recorded)}</p>`}</details>`;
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
  const line = (x, i) => { const name = `<span class="nth">${t(TEXT.item)}</span>`; return `<fieldset class="line"><legend class="off">${t(TEXT.item)} ${num(i + 1)}</legend>${field(`item-${i}`, name, x.item)}${field(`quantity-${i}`, t(TEXT.billed), x.quantity, x.doubt.length, 'inputmode="numeric"')}${field(`price-${i}`, t(TEXT.price), x.price, x.doubt.length, 'inputmode="decimal"')}
${own ? field(`received-${i}`, t(TEXT.received), x.received, false, 'inputmode="numeric"') + field(`agreed-${i}`, t(TEXT.agreed), x.agreed, false, 'inputmode="decimal"') : known ? `<span class="field"><span>${t(TEXT.received)}</span><b>${num(came(i))}</b></span><span class="field"><span>${t(TEXT.agreed)}</span><b>${agreed(i)}</b></span>` : ''}
<button type="button" class="link" data-do="drop" data-v="${i}" aria-label="${t(TEXT.removeLine)} ${num(i + 1)}">${t(TEXT.remove)}</button></fieldset>`; };
  const d = new Set(f.doubt), orders = [...DATA.orders.map((x) => [x.id, x.id]), ...(DATA.server ? [] : [['own', TEXT.orderOwn[L()]]]), ['none', TEXT.orderNone[L()]]];
  return `${top}${error}<p class="note">${t(f.doubt.length || f.lines.some((x) => x.doubt.length) ? TEXT.lookYellow : TEXT.lookAll)}</p>
<div class="cols"><section class="paper"><img src="${o.picture}" alt="${t(TEXT.yourBill)}"></section>
<section class="answer"><div class="card pad form">${field('supplier', t(TEXT.supplier), f.supplier, d.has('supplier'))}${field('number', t(TEXT.billNo), f.number, d.has('bill_no'))}${field('date', t(TEXT.date), f.date, d.has('date'), 'type="date"')}${field('total', `${t(TEXT.total)} (৳)`, f.total, d.has('total'), 'inputmode="decimal"')}
<label class="field${d.has('order') || d.has('order_no') ? ' look' : ''}"><span>${t(TEXT.order)}</span><select data-f="order">${orders.map(([v, words]) => `<option value="${v}"${v === f.order ? ' selected' : ''}>${esc(words)}</option>`).join('')}</select></label></div>
<div class="card pad"><h2>${t(TEXT.items)}</h2>${own ? `<p class="small">${t(TEXT.ownOrderNote)}</p>` : ''}${f.lines.map(line).join('')}<button type="button" class="link" data-do="add">${t(TEXT.addLine)}</button></div>
<div class="acts"><button type="button" class="main" data-do="checkOwn"${state.busy ? ' disabled' : ''}>${t(TEXT.checkBill)}</button></div></section></div>`;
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
  if (a.kind === 'policy') a.rules = a.rules.map((n) => DATA.policy.find((p) => p.number === n && p.lang === (/[\u0980-\u09f1]/.test(text) ? 'bn' : 'en')));
  const soon = new Date(Date.parse(DATA.server ? new Date().toISOString().slice(0, 10) : TODAY) + 7 * 864e5).toISOString().slice(0, 10);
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
    const mark = (x) => (unclear ? 'unclear' : k !== 'duplicate' && x.billed > x.received ? 'over' : '');
    const wrong = (x, code) => result(b).findings.find((q) => q.item === x.item && q.code === code);
    const extra = (x) => result(b).findings.filter((q) => q.item === x.item).reduce((n, q) => n + q.extra, 0);
    const billed = (x) => (unclear ? digits(`${f.a}/${f.b}?`) : num(x.billed));
    const samples = DATA.bills.filter((x) => x.sample).map((x) => `<button type="button" class="pick" data-do="open" data-v="${x.key}" aria-pressed="${x.key === b.key}">${t(TEXT.samples[x.sample])}</button>`).join('');
    const send = [['back', 'back'], ['yes', 'anyway']];
    const buttons = {
      ready: [['yes', 'approve'], ['later', 'later']], duplicate: [['reject', 'reject'], ['yes', 'isNew']], maybe: [['later', 'later'], ['yes', 'isNew']],
      wait: [['later', 'waiting'], ['yes', 'anyway']], noOrder: [['later', 'later'], ['yes', 'anyway']],
    }[k] || send;
    let act;
    if (unclear) act = Object.keys(b.answers).map((n) => `<button type="button" class="second" data-do="answer" data-v="${n}">${t(TEXT.act.says, { n })}</button>`).join('');
    else if (!d) act = buttons.map(([v, words], i) => `<button type="button" class="${i ? 'second' : 'main'}" data-do="decide" data-v="${v}">${t(TEXT.act[words])}</button>`).join('');
    const sent = (d === 'back' || d === 'reject') && TEXT.msg[k];
    const list = (key) => b.lines.map((x) => `${item(x.item)} ${x[key]}`).join(', ');
    const came = b.lines.some((x) => x.received);
    const trail = [b.key.startsWith('own') || !b.sample ? ['ai', t(TEXT.trail.read)] : ['code', t(TEXT.trail.sample)]];
    if (b.result.status === 'needs_fix') trail.push(['man', unclear ? t(TEXT.trail.asked) : t(TEXT.trail.confirmed, f)]);
    trail.push(['code', !b.order_id || k === 'noOrder' ? t(TEXT.trail.noOrder) : t(TEXT.trail.order, { id: b.order_id === 'own' ? '' : b.order_id, list: list('ordered') })]);
    trail.push(['code', came ? t(TEXT.trail.goods, { list: list('received') }) : t(TEXT.trail.noGoods)]);
    trail.push(['code', k === 'duplicate' ? t(TEXT.trail.pastSame, f) : t(TEXT.trail.past)]);
    return `
<div><h1>${t(TEXT.title)}</h1><p class="sub">${t(TEXT.sub)}</p></div>
<div class="row">${samples}<button type="button" class="pick own" data-do="own">${t(TEXT.own)}</button></div>
${state.error ? `<p class="note" role="alert">${t(TEXT.errors[state.error])}</p>` : ''}
<div class="cols">
<section class="paper" aria-label="${t(TEXT.bill)}">
<div class="top"><div><strong>${esc(supplier(b))}</strong><br><span class="small">${esc(place(b))}</span></div><div><strong>${digits(b.id)}</strong><br><span class="small">${digits(b.date)}</span></div></div>
<div class="items">${lines(b).map((x) => `<div class="item"><span>${esc(item(x.item))}<br><span class="small"><span class="mark ${mark(x)}" style="margin-left:-6px;margin-right:0">${billed(x)}</span> × <span class="${wrong(x, 'over_price') ? 'mark over' : ''}" style="margin-right:0">${digits(taka(x.price))}</span></span></span><strong>${unclear ? '?' : digits(taka(x.billed * x.price))}</strong></div>`).join('')}
<div class="item sum"><span>${t(TEXT.total)}</span><span>${digits(taka(b.total))}</span></div></div>
</section>
<section class="answer" aria-label="${t(TEXT.result)}">
<div class="verdict ${result(b).status}" aria-live="polite"><h2>${t(TEXT.verdict[k], f)}</h2><p>${why(b)}</p></div>
${unclear ? '' : `<div class="card"><table><thead><tr><th scope="col">${t(TEXT.item)}</th>${['ordered', 'received', 'billed', 'extra'].map((c) => `<th scope="col" class="n">${t(TEXT[c])}</th>`).join('')}</tr></thead><tbody>${lines(b).map((x) => `<tr><th scope="row" style="font-weight:500">${esc(item(x.item))}</th><td class="n">${x.ordered === null ? '–' : num(x.ordered)}</td><td class="n">${num(x.received)}</td><td class="n"><span class="mark ${mark(x)}">${num(x.billed)}</span></td><td class="n"><strong>${extra(x) ? digits(taka(extra(x))) : num(0)}</strong></td></tr>`).join('')}</tbody></table></div>`}
${act ? `<div class="acts">${act}</div>` : ''}
${d ? `<div class="done" role="status"><div class="row"><strong>${t(DATA.server ? TEXT.saved : TEXT.recorded, { s: TEXT.after[d][L()] })}</strong><button type="button" data-do="undo">${t(TEXT.act.undo)}</button></div>${sent ? `<div class="msg"><span class="small">${t(TEXT.msgTo)}</span><br>${agentOf(b) ? esc(agentOf(b).message) : t(TEXT.msg[k], f)}</div>` : ''}</div>` : ''}
${!d && state.answer[b.key] ? `<div><button type="button" class="link" data-do="undo">${t(TEXT.act.undo)}</button></div>` : ''}
<details class="card"><summary>${t(TEXT.how)}</summary><ol class="trail">${trail.map(([w, s]) => `<li><span class="chip who ${w}">${t(TEXT.who[w])}</span><span>${s}</span></li>`).join('')}</ol></details>
${agentPanel(b, k)}
<p class="small">${t(TEXT.human)}</p>
</section></div>`;
  },

  bills() {
    const need = needsYou().length, good = ready();
    const caught = DATA.bills.filter((b) => state.decision[b.key] !== 'yes').reduce((n, b) => n + result(b).at_risk, 0);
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
    const line = (b, words) => `<li><button type="button" class="link inline" data-do="open" data-v="${b.key}">${esc(supplier(b))}</button>, ${digits(taka(b.total))}${words ? `${L() ? '।' : '.'} ${why(b)}` : ''} <span class="src">(${digits(b.id)})</span></li>`;
    const list = (xs, words) => (xs.length ? `<ul class="list">${xs.map((b) => line(b, words)).join('')}</ul>` : '');
    const a = state.reply || answer(TEXT.q[state.question][L()]);
    let body;
    if (a.kind === 'policy') body = a.rules.map((r) => `<div><h2>${esc(r.title)}</h2><p>${esc(r.text)}</p><span class="src">(${t(TEXT.a.rule, { n: r.number })})</span></div>`).join('') + `<p class="small">${t(TEXT.a.policyNote)}</p>`;
    else if (a.kind === 'unknown') body = `<h2>${t(TEXT.a.unknown)}</h2><p>${t(TEXT.a.try)}</p>`;
    else {
      const x = a.bills, name = a.supplier && DATA.names.suppliers[a.supplier][L()], total = sum(x);
      const paid = (p) => `<li>${esc(DATA.names.suppliers[p.supplier] ? DATA.names.suppliers[p.supplier][L()] : p.supplier)}, ${digits(taka(p.total))}, ${digits(day(p.paid_on))} <span class="src">(${digits(p.id)})</span></li>`;
      const head = { stuck: [TEXT.a.stuck, TEXT.a.stuckNone], pay: [TEXT.a.pay, TEXT.a.payNone], due: [TEXT.a.due, TEXT.a.dueNone], supplier: [TEXT.a.owe, TEXT.a.oweNone], paid: [TEXT.a.paid, TEXT.a.paidNone] }[a.kind];
      if (a.kind === 'risk') body = x.length ? `<h2>${t(TEXT.a.most, { s: supplier(x[0]), risk: taka(result(x[0]).at_risk) })}</h2>${list(x.slice(0, 1), true)}` : `<h2>${t(TEXT.a.mostNone)}</h2>`;
      else body = `<h2>${t(x.length ? head[0] : head[1], { n: x.length, total, s: name || '' })}</h2>${a.kind === 'paid' ? (x.length ? `<ul class="list">${x.map(paid).join('')}</ul>` : '') : list(x, a.kind !== 'pay')}`;
      body += `<p class="small">${t(TEXT.a.how)}</p>`;
    }
    return `
<div><h1>${t(TEXT.askTitle)}</h1><p class="sub">${t(TEXT.askSub)}</p></div>
<form class="askbox" id="ask"><input id="q" aria-label="${t(TEXT.askTitle)}" placeholder="${t(TEXT.askHint)}" maxlength="300" value="${esc(state.typed)}"><button class="main">${t(TEXT.askGo)}</button></form>
<div class="row">${Object.keys(TEXT.q).map((q) => `<button type="button" class="pick" data-do="question" data-v="${q}" aria-pressed="${!state.reply && q === state.question}">${t(TEXT.q[q])}</button>`).join('')}</div>
<section class="card pad" aria-live="polite" style="display:flex;flex-direction:column;gap:14px">${state.reply ? `<p class="small">${esc(state.typed)}</p>` : ''}${body}</section>`;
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
  const { reading_model: M, reading_rules: Q, agent: G, questions: K } = DATA.results, pc = (v) => `${num(Math.round(v * 100))}%`, part = (s) => { const [a, b] = s.split('/'); return L() ? digits(`${b} বারের মধ্যে ${a}`) : `${a} of ${b}`; }, out = [];
  const R = Q && { ...(M ? M.made_up_test : {}), rules: Q };
  if (R) {
    const row = (name, k) => `<tr><th scope="row">${t(name)}</th>${['en', 'bn'].map((l) => `<td class="n">${pc(R[k][l].f1)}</td><td class="n">${pc(R[k][l].bills_fully_right)}</td>`).join('')}<td class="n">${num(R[k].all.wrong_without_warning)}</td></tr>`;
    out.push(`<section class="card pad"><h3>${t(TEXT.tests.reading)}</h3><p class="small">${t(TEXT.tests.readingNote, { n: R.rules.all.bills })}</p><div class="scroll"><table class="tight"><thead><tr><th></th><th colspan="2" class="n">${t(TEXT.tests.en)}</th><th colspan="2" class="n">${t(TEXT.tests.bn)}</th><th></th></tr><tr><th>${t(TEXT.tests.method)}</th>${[0, 1].map(() => `<th class="n">${t(TEXT.tests.fields)}</th><th class="n">${t(TEXT.tests.perfect)}</th>`).join('')}<th class="n">${t(TEXT.tests.silent)}</th></tr></thead><tbody>${row(TEXT.tests.rules, 'rules')}${M ? row(TEXT.tests.noLora, 'no_lora') + row(TEXT.tests.lora, 'lora') : ''}</tbody></table></div>${M ? `<p style="margin-top:12px">${t(TEXT.tests.loraText, { a: digits((M.cord_test_word_f1.no_lora * 100).toFixed(0)), b: digits((M.cord_test_word_f1.lora * 100).toFixed(0)), n: num(M.trained_numbers.lora), all: num(Math.round(M.all_numbers / 1e6)) })}</p>` : ''}</section>`);
  }
  if (G) out.push(`<section class="card pad"><h3>${t(TEXT.tests.agent)}</h3><p>${t(TEXT.tests.agentText, { m: 'Qwen', found: part(G.found_what_was_needed), used: G.tools_used_on_average, en: part(G.model_message_accepted) })}</p></section>`);
  if (K) out.push(`<section class="card pad"><h3>${t(TEXT.tests.ask)}</h3><p>${t(TEXT.tests.askText, { right: K.right, n: K.questions })}</p></section>`);
  return out.join('');
}

const api = async (path, method = 'GET', body = undefined) => {
  const r = await fetch(path, body instanceof FormData ? { method, body } : { method, headers: body && { 'content-type': 'application/json' }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(r.status === 413 ? 'large' : r.status === 422 ? 'file' : 'server');
  return r.json();
};
const adopt = (b) => { b.key = String(b.key); if (b.decision) state.decision[b.key] = b.decision; else delete state.decision[b.key]; return b; };
const put = (b) => { const i = DATA.bills.findIndex((x) => x.key === adopt(b).key); if (i < 0) DATA.bills.push(b); else DATA.bills[i] = b; };
/* Runs something on the server and shows the page again when it is done */
async function ask(job) { state.busy = true; state.error = ''; draw(); try { await job(); } catch (e) { state.error = e.message in TEXT.errors ? e.message : 'server'; } state.busy = false; draw(); }
const save = (key, action) => ask(async () => put(await api(`bills/${key}/decision`, 'POST', { action })));

async function readOwn(file) {
  const o = { step: 'busy', done: 0 };
  state.own = o; draw();
  try {
    let bill, picture;
    if (DATA.server) {
      const form = new FormData(); form.append('file', file);
      const r = await api('bills/read', 'POST', form);
      bill = { supplier: r.supplier_text, bill_no: r.number, order_no: r.order_id || '', date: r.date, total: r.total, doubt: r.doubt, lines: r.lines.map((x) => ({ ...x, item: x.item_text })) };
      picture = file.type.startsWith('image/') ? URL.createObjectURL(file) : (await Own.picture(file));
    } else {
      const r = await Own.read(file, (p) => { if (state.own === o) { o.done = p; draw(); } });
      bill = Reader.parse(r.words); picture = r.picture;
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
  open(v) { state.id = String(v); state.own = null; state.error = ''; location.hash = `check/${v}`; },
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
    if (!DATA.server) { put(b); DO.open(b.key); return; }
    ask(async () => {
      const cash = (n) => (n / 100).toFixed(2);
      const saved = await api('bills', 'POST', { number: b.id, supplier: b.supplier, order_id: b.order_id, billed_on: b.date, total: cash(b.total), lines: b.lines.map((x) => ({ item: x.item, quantity: x.billed, price: cash(x.price) })) });
      put(saved); DO.open(saved.key);
    });
  },
  agent() { const b = DATA.bills.find((x) => x.key === state.id), at = `${b.key}-${state.lang}`; ask(async () => { state.agent[at] = await api(`bills/${b.key}/investigate?lang=${state.lang}`, 'POST'); }); },
  answer(v) {
    if (!DATA.server) { state.answer[state.id] = v; return; }
    const b = DATA.bills.find((x) => x.key === state.id);
    ask(async () => put(await api(`bills/${b.key}/fields`, 'PATCH', { item: result(b).findings.find((f) => f.code === 'unclear_number').item, quantity: Number(v) })));
  },
  decide(v) { if (DATA.server) save(state.id, v); else state.decision[state.id] = v; },
  undo() {
    if (DATA.server) { save(state.id, 'undo'); return; }
    if (state.decision[state.id]) delete state.decision[state.id]; else delete state.answer[state.id];
  },
  approveAll() { if (DATA.server) ask(async () => { for (const b of ready()) put(await api(`bills/${b.key}/decision`, 'POST', { action: 'yes' })); }); else ready().forEach((b) => { state.decision[b.key] = 'yes'; }); },
  question(v) { state.question = v; state.reply = null; state.typed = ''; },
};

function draw() {
  document.documentElement.lang = state.lang;
  document.getElementById('lang').textContent = TEXT.otherLang[L()];
  const n = needsYou().length;
  document.getElementById('nav').innerHTML = PAGES.map((p) => `<a href="#${p}"${p === state.page ? ' aria-current="page"' : ''}>${t(TEXT.nav[p])}${p === 'bills' && n ? `<span class="badge">${num(n)}</span>` : ''}</a>`).join('');
  document.getElementById('main').innerHTML = VIEW[state.page]();
}
function route() {
  const [page, id] = location.hash.slice(1).split('/');
  const before = state.page;
  state.page = PAGES.includes(page) ? page : 'check';
  const same = DATA.bills.find((b) => b.key === id || b.id === id);
  if (same) state.id = same.key;
  draw();
  if (before !== state.page) window.scrollTo(0, 0);
}
document.getElementById('main').addEventListener('click', (e) => {
  const el = e.target.closest('[data-do]');
  if (!el) return;
  DO[el.dataset.do](el.dataset.v);
  if (el.dataset.do !== 'sample') draw();
  const again = document.querySelector(`#main [data-do="${el.dataset.do}"][data-v="${el.dataset.v}"]`);
  if (again) again.focus({ preventScroll: true }); else document.getElementById('main').focus({ preventScroll: true });
});
/* Typing in the form only stores the value. A new order changes other fields, so it draws again. */
document.getElementById('main').addEventListener('input', (e) => {
  const name = e.target.dataset.f;
  if (!name) return;
  const [field, i] = name.split('-');
  if (i === undefined) state.own.form[field] = e.target.value; else state.own.form.lines[i][field] = e.target.value;
  if (name === 'order') { draw(); document.querySelector('[data-f=order]').focus(); }
});
document.getElementById('main').addEventListener('change', (e) => { if (e.target.id === 'file' && e.target.files[0]) readOwn(e.target.files[0]); });
document.getElementById('main').addEventListener('submit', (e) => {
  e.preventDefault();
  const text = document.getElementById('q').value.trim();
  if (text.length < 2) return;
  state.typed = text; state.reply = answer(text); draw();
  document.getElementById('q').focus();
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

(async () => {
  try { if (localStorage.getItem('billmil-lang') === 'bn') state.lang = 'bn'; } catch { /* private window */ }
  try {
    const r = await fetch('data.json');
    if (!r.ok) throw new Error(r.status);
    DATA = await r.json();
  } catch {
    document.getElementById('main').innerHTML = `<p class="note">${t(TEXT.loadError)}</p>`;
    return;
  }
  DATA.bills.forEach(adopt);
  state.id = DATA.bills[0].key;
  window.addEventListener('hashchange', route);
  route();
})();
