/* Pages that only exist on the server: sign-in, suppliers, orders, goods received and people. */
'use strict';
const Office = (() => {
  const blank = () => ({
    login: { username: '', password: '' }, setup: { name: '', username: '', password: '' }, person: { name: '', username: '', role: 'clerk', password: '' },
    mine: { old: '', new: '' }, given: { id: '', password: '' }, supplier: { name: '', name_bn: '', place: '' }, order: { id: '', supplier: '', lines: [{}] }, receipt: { order_id: '', received_on: now(), lines: {} },
  });
  let form = null, people = null, saved = '';
  const W = () => TEXT.office;
  const label = (words, input) => `<label class="field"><span>${t(words)}</span>${input}</label>`;
  const text = (path, value, more = '') => `<input data-g="${path}" value="${esc(value ?? '')}" ${more}>`;
  const pick = (path, options, value) => `<select data-g="${path}"><option value=""></option>${options.map(([v, words]) => `<option value="${esc(v)}"${v === value ? ' selected' : ''}>${esc(words)}</option>`).join('')}</select>`;
  const card = (id, title, body, button) => `<form class="card pad office" id="${id}"><h2>${t(title)}</h2>${saved === id ? `<p class="note good" role="status">${t(W().saved)}</p>` : ''}<div class="form">${body}</div><div><button class="main"${state.busy ? ' disabled' : ''}>${t(button)}</button></div></form>`;
  const secret = (path, words, kind) => label(words, `<input type="password" data-g="${path}" required ${kind === 'new' ? 'minlength="10" autocomplete="new-password"' : 'autocomplete="current-password"'}>`);

  function signIn() {
    form ??= blank();
    const first = DATA.first, at = first ? 'setup' : 'login';
    const body = (first ? label(W().yourName, text('setup.name', form.setup.name, 'required autocomplete="name"')) : '')
      + label(W().username, text(`${at}.username`, form[at].username, `required autocomplete="username" autocapitalize="none" ${first ? 'pattern="[a-z0-9._\\-]{2,40}"' : ''}`)) + secret(`${at}.password`, W().password, first ? 'new' : 'old');
    return `<div><h1>${t(first ? W().firstTitle : W().signInTitle)}</h1><p class="sub">${t(first ? W().firstSub : W().signInSub)}</p></div>${problem()}<div class="narrow">${card(at, first ? W().firstTitle : W().signIn, body, first ? W().create : W().signIn)}</div>`;
  }
  const empty = () => `<div><h1>${t(W().noBills)}</h1><p class="sub">${t(W().noBillsSub)}</p></div><div class="acts"><button type="button" class="main" data-do="own">${t(TEXT.own)}</button></div>`;

  function view() {
    form ??= blank();
    const boss = DATA.me.role !== 'clerk', o = form.order, r = form.receipt, order = DATA.orders.find((x) => x.id === r.order_id);
    const suppliers = Object.keys(DATA.names.suppliers).map((k) => [k, DATA.names.suppliers[k][L()]]);
    const lines = o.lines.map((x, i) => `<div class="line three">${label(TEXT.item, text(`order.lines.${i}.item`, x.item, 'required maxlength="120"'))}${label(TEXT.ordered, text(`order.lines.${i}.quantity`, x.quantity, 'required inputmode="decimal"'))}${label(TEXT.agreed, text(`order.lines.${i}.price`, x.price, 'required inputmode="decimal"'))}</div>`).join('');
    const came = order ? order.lines.map((x) => {
      const before = DATA.receipts.filter((y) => y.order_id === order.id).flatMap((y) => y.lines).filter((y) => y.item === x.item).reduce((n, y) => n + y.quantity, 0);
      return label([0, 1].map((l) => `${(DATA.names.items[x.item] || [x.item, x.item])[l]} (${W().came[l].replace('{a}', before).replace('{b}', x.quantity)})`), text(`receipt.lines.${x.item}`, r.lines[x.item], 'inputmode="decimal"'));
    }).join('') : '';
    return `<div><h1>${t(W().title)}</h1><p class="sub">${t(W().sub)}</p></div>${problem()}
${card('receipt', W().goods, label(TEXT.order, pick('receipt.order_id', DATA.orders.map((x) => [x.id, `${x.id}, ${DATA.names.suppliers[x.supplier][L()]}`]), r.order_id)) + label(W().day, text('receipt.received_on', r.received_on, 'type="date" required')) + came, W().save)}
${boss ? card('order', W().order, label(W().orderNo, text('order.id', o.id, 'required maxlength="40"')) + label(TEXT.supplier, pick('order.supplier', suppliers, o.supplier)) + `</div><div>${lines}<button type="button" class="link" data-do="orderLine">${t(TEXT.addLine)}</button>`, W().save)
    + card('supplier', W().supplier, label(W().nameEn, text('supplier.name', form.supplier.name, 'required maxlength="120"')) + label(W().nameBn, text('supplier.name_bn', form.supplier.name_bn, 'maxlength="120"')) + label(W().place, text('supplier.place', form.supplier.place, 'maxlength="120"')), W().save) : `<p class="note">${t(W().clerk)}</p>`}
${DATA.me.role === 'director' ? staff() : ''}
${card('mine', W().myPassword, secret('mine.old', W().oldPassword, 'old') + secret('mine.new', W().newPassword, 'new'), W().save)}`;
  }
  function staff() {
    if (!people) { api('users').then((x) => { people = x; draw(); }).catch(() => {}); return ''; }
    const p = form.person, roles = ['clerk', 'manager', 'director'].map((x) => [x, TEXT.roles[x][L()]]);
    return `<section class="card pad"><h2>${t(W().people)}</h2><p class="small">${t(W().rules)}</p><table class="tight"><tbody>${people.map((x) => `<tr><th scope="row">${esc(x.name)}</th><td>${esc(x.username)}</td><td>${t(TEXT.roles[x.role])}</td><td class="n">${x.name === DATA.me.name ? '' : `<button type="button" class="link" data-do="person" data-v="${x.id}/${x.active ? 'off' : 'on'}">${t(x.active ? W().off : W().on)}</button>`}</td></tr>`).join('')}</tbody></table></section>
${card('person', W().addPerson, label(W().name, text('person.name', p.name, 'required')) + label(W().username, text('person.username', p.username, 'required pattern="[a-z0-9._\\-]{2,40}" autocapitalize="none" autocomplete="off"')) + label(W().role, pick('person.role', roles, p.role)) + secret('person.password', W().password, 'new'), W().create)}
${people.length > 1 ? card('given', W().given, label(W().name, pick('given.id', people.filter((x) => x.name !== DATA.me.name).map((x) => [String(x.id), x.name]), form.given.id)) + secret('given.password', W().newPassword, 'new'), W().save) : ''}`;
  }

  function type(el) {
    const path = el.dataset.g.split('.'), last = path.pop();
    let at = form;
    if (path[0] === 'receipt' && path[1] === 'lines') { form.receipt.lines[[...path.slice(2), last].join('.')] = el.value; return; }
    path.forEach((k) => { at = at[k]; });
    at[last] = el.value;
    if (el.dataset.g === 'receipt.order_id') { form.receipt.lines = {}; draw(); document.querySelector('[data-g="receipt.order_id"]').focus(); }
  }
  const number = (s) => String(s ?? '').replace(/,/g, '').trim();
  const SEND = {
    login: () => api('login', 'POST', form.login), setup: () => api('setup', 'POST', form.setup), supplier: () => api('suppliers', 'POST', form.supplier),
    mine: () => api('me/password', 'POST', form.mine), given: async () => { people = await api(`users/${form.given.id}/password`, 'POST', { password: form.given.password }); },
    person: async () => { people = await api('users', 'POST', form.person); },
    order: () => api('orders', 'POST', { ...form.order, id: form.order.id.trim(), lines: form.order.lines.map((x) => ({ item: (x.item || '').trim(), quantity: number(x.quantity), price: number(x.price) })) }),
    receipt: () => api('receipts', 'POST', { ...form.receipt, lines: Object.entries(form.receipt.lines).filter(([, q]) => Number(number(q))).map(([item, q]) => ({ item, quantity: number(q) })) }),
  };
  const send = (id) => ask(async () => {
    saved = '';
    await SEND[id]();
    form[id] = blank()[id]; saved = id;
    await reload();
    if (id === 'login' || id === 'setup') { saved = ''; form = null; DATA.first = false; }
  });
  DO.orderLine = () => { form.order.lines.push({}); };
  DO.person = (v) => ask(async () => { people = await api(`users/${v}`, 'POST'); });
  DO.signOut = () => ask(async () => { await api('logout', 'POST'); location.hash = ''; location.reload(); });
  return { signIn, empty, view, type, send };
})();
