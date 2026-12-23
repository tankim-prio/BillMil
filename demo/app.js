/* Shows the results in data.json. Every check was done in Python (billmil/matching.py). */
'use strict';
const REPO = 'https://github.com/tankim-prio/BillMil';
const PAGES = ['check', 'bills', 'ask', 'how'];
const state = { lang: 'en', page: 'check', id: null, decision: {}, answer: {}, question: 'stuck', own: false };
let DATA;

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const L = () => (state.lang === 'en' ? 0 : 1);
const digits = (s) => (state.lang === 'bn' ? String(s).replace(/[0-9]/g, (d) => '০১২৩৪৫৬৭৮৯'[d]) : String(s));
/* t: a text pair from text.js, with {names} filled in, digits translated and HTML escaped */
const t = (pair, values = {}) => esc(digits(pair[L()].replace(/\{(\w+)\}/g, (_, k) => values[k])));
const num = (n) => digits(n.toLocaleString('en-US'));
const taka = (n) => '৳' + n.toLocaleString('en-US');
const MONTHS = [['Jan', 'জানু'], ['Feb', 'ফেব্রু'], ['Mar', 'মার্চ'], ['Apr', 'এপ্রিল'], ['May', 'মে'], ['Jun', 'জুন'], ['Jul', 'জুলাই'], ['Aug', 'আগস্ট'], ['Sep', 'সেপ্টে'], ['Oct', 'অক্টো'], ['Nov', 'নভে'], ['Dec', 'ডিসে']];
const day = (iso) => { const [, m, d] = iso.split('-'); return `${Number(d)} ${MONTHS[m - 1][L()]}`; };
const supplier = (b) => DATA.names.suppliers[b.supplier][L()];
const place = (b) => DATA.names.suppliers[b.supplier][L() + 2];
const item = (key) => DATA.names.items[key][L()];

const result = (b) => (state.answer[b.id] ? b.answers[state.answer[b.id]] : b.result);
const lines = (b) => b.lines.map((x) => (state.answer[b.id] ? { ...x, billed: Number(state.answer[b.id]) } : x));
/* kind: which words to use for a result */
function kind(b) {
  const r = result(b), has = (c) => r.findings.some((f) => f.code === c);
  if (r.status === 'ready') return 'ready';
  if (r.status === 'needs_fix') return 'unclear';
  if (r.status === 'wait') return 'wait';
  if (has('duplicate')) return 'duplicate';
  if (has('total_mismatch')) return 'mismatch';
  return 'over';
}
function facts(b) {
  const r = result(b), over = r.findings.find((f) => f.code === 'over_quantity');
  const options = Object.keys(b.answers), fits = options.find((n) => b.answers[n].status === 'ready');
  return {
    id: b.id, total: taka(b.total), risk: taka(r.at_risk), right: taka(b.total - r.at_risk),
    item: over ? item(over.item) : '', received: over ? over.expected : '', billed: over ? over.actual : '',
    paid: DATA.paid_on[b.id] ? day(DATA.paid_on[b.id]) : '', a: options[0], b: options[1], fits,
    n: state.answer[b.id], sum: r.lines_total ? taka(r.lines_total) : '',
  };
}
const open = (b) => !state.decision[b.id];
const needsYou = () => DATA.bills.filter((b) => open(b) && ['hold', 'review', 'needs_fix'].includes(result(b).status));
const ready = () => DATA.bills.filter((b) => open(b) && result(b).status === 'ready');
const sum = (bills) => taka(bills.reduce((n, b) => n + b.total, 0));

function chip(b) {
  const d = state.decision[b.id];
  if (d) return `<span class="chip ${d === 'yes' ? 'yes' : 'no'}">${t(TEXT.after[d])}</span>`;
  return `<span class="chip ${result(b).status}">${t(TEXT.state[kind(b)])}</span>`;
}

const VIEW = {
  check() {
    const b = DATA.bills.find((x) => x.id === state.id), k = kind(b), f = facts(b), d = state.decision[b.id];
    const unclear = k === 'unclear';
    const mark = (x) => (unclear ? 'unclear' : x.billed > x.received ? 'over' : '');
    const billed = (x) => (unclear ? digits(`${f.a}/${f.b}?`) : num(x.billed));
    const samples = DATA.bills.filter((x) => x.sample).map((x) => `<button type="button" class="pick" data-do="open" data-v="${x.id}" aria-pressed="${x.id === b.id}">${t(TEXT.samples[x.sample])}</button>`).join('');
    const buttons = {
      ready: [['yes', 'approve'], ['later', 'later']], over: [['back', 'back'], ['yes', 'anyway']], mismatch: [['back', 'back'], ['yes', 'anyway']],
      duplicate: [['reject', 'reject'], ['yes', 'isNew']], wait: [['later', 'waiting'], ['yes', 'anyway']],
    }[k];
    let act;
    if (unclear) act = Object.keys(b.answers).map((n) => `<button type="button" class="second" data-do="answer" data-v="${n}">${t(TEXT.act.says, { n })}</button>`).join('');
    else if (!d) act = buttons.map(([v, words], i) => `<button type="button" class="${i ? 'second' : 'main'}" data-do="decide" data-v="${v}">${t(TEXT.act[words])}</button>`).join('');
    const sent = (d === 'back' || d === 'reject') && TEXT.msg[k];
    const list = (key) => b.lines.map((x) => `${item(x.item)} ${x[key]}`).join(', ');
    const came = b.lines.some((x) => x.received);
    const trail = [['code', t(TEXT.trail.sample)]];
    if (b.result.status === 'needs_fix') trail.push(['man', unclear ? t(TEXT.trail.asked) : t(TEXT.trail.confirmed, f)]);
    trail.push(['code', t(TEXT.trail.order, { id: b.order_id, list: list('ordered') })]);
    trail.push(['code', came ? t(TEXT.trail.goods, { list: list('received') }) : t(TEXT.trail.noGoods)]);
    trail.push(['code', k === 'duplicate' ? t(TEXT.trail.pastSame, f) : t(TEXT.trail.past)]);
    if (TEXT.msg[k]) trail.push(['code', t(TEXT.trail.message)]);
    return `
<div><h1>${t(TEXT.title)}</h1><p class="sub">${t(TEXT.sub)}</p></div>
<div class="row">${samples}<button type="button" class="pick own" data-do="own" aria-expanded="${state.own}">${t(TEXT.own)}</button></div>
${state.own ? `<p class="note" role="status">${t(TEXT.ownNote)}</p>` : ''}
<div class="cols">
<section class="paper" aria-label="${t(TEXT.bill)}">
<div class="top"><div><strong>${esc(supplier(b))}</strong><br><span class="small">${esc(place(b))}</span></div><div><strong>${digits(b.id)}</strong><br><span class="small">${digits(b.date)}</span></div></div>
<div class="items">${lines(b).map((x) => `<div class="item"><span>${esc(item(x.item))}<br><span class="small"><span class="mark ${mark(x)}" style="margin-left:-6px;margin-right:0">${billed(x)}</span> × ${digits(taka(x.price))}</span></span><strong>${unclear ? '?' : digits(taka(x.billed * x.price))}</strong></div>`).join('')}
<div class="item sum"><span>${t(TEXT.total)}</span><span>${digits(taka(b.total))}</span></div></div>
</section>
<section class="answer" aria-label="${t(TEXT.result)}">
<div class="verdict ${result(b).status}" aria-live="polite"><h2>${t(TEXT.verdict[k], f)}</h2><p>${t(TEXT.why[k], f)}</p></div>
${unclear ? '' : `<div class="card"><table><thead><tr><th scope="col">${t(TEXT.item)}</th>${['ordered', 'received', 'billed', 'extra'].map((c) => `<th scope="col" class="n">${t(TEXT[c])}</th>`).join('')}</tr></thead><tbody>${lines(b).map((x) => `<tr><th scope="row" style="font-weight:500">${esc(item(x.item))}</th><td class="n">${num(x.ordered)}</td><td class="n">${num(x.received)}</td><td class="n"><span class="mark ${mark(x)}">${num(x.billed)}</span></td><td class="n"><strong>${x.billed > x.received ? digits(taka((x.billed - x.received) * x.price)) : num(0)}</strong></td></tr>`).join('')}</tbody></table></div>`}
${act ? `<div class="acts">${act}</div>` : ''}
${d ? `<div class="done" role="status"><div class="row"><strong>${t(TEXT.recorded, { s: TEXT.after[d][L()] })}</strong><button type="button" data-do="undo">${t(TEXT.act.undo)}</button></div>${sent ? `<div class="msg"><span class="small">${t(TEXT.msgTo)}</span><br>${t(TEXT.msg[k], f)}</div>` : ''}</div>` : ''}
${!d && state.answer[b.id] ? `<div><button type="button" class="link" data-do="undo">${t(TEXT.act.undo)}</button></div>` : ''}
<details class="card"><summary>${t(TEXT.how)}</summary><ol class="trail">${trail.map(([w, s]) => `<li><span class="chip who ${w}">${t(TEXT.who[w])}</span><span>${s}</span></li>`).join('')}</ol></details>
<p class="small">${t(TEXT.human)}</p>
</section></div>`;
  },

  bills() {
    const need = needsYou().length, good = ready();
    const caught = DATA.bills.filter((b) => state.decision[b.id] !== 'yes').reduce((n, b) => n + result(b).at_risk, 0);
    const byDue = [...good].sort((a, b) => a.due.localeCompare(b.due));
    return `
<div class="row between"><div><h1>${need > 1 ? t(TEXT.needYou, { n: need }) : t(need ? TEXT.needOne : TEXT.needNone)}</h1><p class="sub">${t(TEXT.billsSub)}</p></div>
${good.length ? `<button type="button" class="main" data-do="approveAll">${t(TEXT.approveAll, { n: good.length })}</button>` : ''}</div>
<div class="card"><table><thead><tr><th scope="col">${t(TEXT.supplier)}</th><th scope="col" class="wide">${t(TEXT.due)}</th><th scope="col" class="n">${t(TEXT.amount)}</th><th scope="col">${t(TEXT.status)}</th></tr></thead><tbody>
${DATA.bills.map((b) => `<tr><th scope="row"><button type="button" class="link" data-do="open" data-v="${b.id}">${esc(supplier(b))}</button></th><td class="wide">${digits(day(b.due))}</td><td class="n">${digits(taka(b.total))}</td><td>${chip(b)}</td></tr>`).join('')}
</tbody></table></div>
<div class="cols" style="align-items:stretch"><section class="card pad grow2"><h2>${good.length ? t(TEXT.dueTitle, { total: sum(good) }) : t(TEXT.dueNone)}</h2>
${good.length ? `<table>${`<tbody>${byDue.map((b) => `<tr><td>${digits(day(b.due))}</td><td>${esc(supplier(b))}</td><td class="n"><strong>${digits(taka(b.total))}</strong></td></tr>`).join('')}</tbody>`}</table>` : ''}
<p class="small">${t(TEXT.dueNote)}</p></section>
<section class="dark pad grow1"><h2>${t(TEXT.caught)}</h2><div class="big">${digits(taka(caught))}</div><p>${t(TEXT.caughtNote)}</p></section></div>`;
  },

  ask() {
    const stuck = DATA.bills.filter((b) => open(b) && result(b).status !== 'ready'), good = ready();
    const risky = DATA.bills.filter((b) => open(b) && result(b).at_risk).sort((x, y) => result(y).at_risk - result(x).at_risk)[0];
    const line = (b, why) => `<li>${esc(supplier(b))}, ${digits(taka(b.total))}${why ? `${L() ? '।' : '.'} ${t(TEXT.why[kind(b)], facts(b))}` : ''} <span class="src">(${digits(b.id)})</span></li>`;
    const A = {
      stuck: [stuck.length ? t(TEXT.a.stuck, { n: stuck.length, total: sum(stuck) }) : t(TEXT.a.stuckNone), stuck.map((b) => line(b, true))],
      pay: [good.length ? t(TEXT.a.pay, { total: sum(good) }) : t(TEXT.a.payNone), good.map((b) => line(b))],
      most: [risky ? t(TEXT.a.most, { s: supplier(risky), risk: taka(result(risky).at_risk) }) : t(TEXT.a.mostNone), risky ? [line(risky, true)] : []],
    }[state.question];
    return `
<div><h1>${t(TEXT.askTitle)}</h1><p class="sub">${t(TEXT.askSub)}</p></div>
<div class="row">${Object.keys(TEXT.q).map((q) => `<button type="button" class="pick" data-do="question" data-v="${q}" aria-pressed="${q === state.question}">${t(TEXT.q[q])}</button>`).join('')}</div>
<section class="card pad" aria-live="polite" style="display:flex;flex-direction:column;gap:14px"><h2>${A[0]}</h2>${A[1].length ? `<ul class="list">${A[1].join('')}</ul>` : ''}<p class="small">${t(TEXT.a.how)}</p></section>`;
  },

  how() {
    const words = (x) => (Array.isArray(x) ? t(x) : esc(x));
    return `
<div><h1>${t(TEXT.howTitle)}</h1><p class="sub">${t(TEXT.howSub)}</p></div>
<div class="card"><table class="stack"><thead><tr>${['stage', 'does', 'built', 'ready'].map((c) => `<th scope="col">${t(TEXT[c])}</th>`).join('')}</tr></thead><tbody>
${TEXT.stages.map(([w, name, does, built, step]) => `<tr><th scope="row"><span class="chip who ${w}">${t(TEXT.who[w])}</span>${t(name)}</th><td>${t(does)}</td><td><strong>${words(built)}</strong></td><td><span class="chip ${step ? 'plan' : 'live'}">${step ? t(TEXT.plan, { n: step }) : t(TEXT.live)}</span></td></tr>`).join('')}
</tbody></table></div>
<section><h2>${t(TEXT.testTitle)}</h2><p class="sub">${t(TEXT.testSub)}</p></section>
<p><a href="${REPO}">${t(TEXT.code)}</a></p>`;
  },
};

const DO = {
  open(v) { state.id = v; state.own = false; location.hash = `check/${v}`; },
  own() { state.own = !state.own; },
  answer(v) { state.answer[state.id] = v; },
  decide(v) { state.decision[state.id] = v; },
  undo() { if (state.decision[state.id]) delete state.decision[state.id]; else delete state.answer[state.id]; },
  approveAll() { ready().forEach((b) => { state.decision[b.id] = 'yes'; }); },
  question(v) { state.question = v; },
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
  if (DATA.bills.some((b) => b.id === id)) state.id = id;
  draw();
  if (before !== state.page) window.scrollTo(0, 0);
}
document.getElementById('main').addEventListener('click', (e) => {
  const el = e.target.closest('[data-do]');
  if (!el) return;
  DO[el.dataset.do](el.dataset.v);
  draw();
  const again = document.querySelector(`#main [data-do="${el.dataset.do}"][data-v="${el.dataset.v}"]`);
  if (again) again.focus({ preventScroll: true }); else document.getElementById('main').focus({ preventScroll: true });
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
  state.id = DATA.bills[0].id;
  window.addEventListener('hashchange', route);
  route();
})();
