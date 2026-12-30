/* Understands a typed question. The same matching as billmil/ask.py; tests/test_browser_code.py compares them. */
'use strict';
const Ask = (() => {
  const LEAST = 3.2, FEW = 0.4, ALIKE = 0.3, VERY_ALIKE = 0.45;
  const R = typeof Rules === 'undefined' ? require('./rules.js') : Rules;
  const clean = (s) => s.normalize('NFC').toLowerCase().replace(/\s+/g, ' ').trim();
  const start = (w) => [...w].slice(0, 4).join('');
  function tokens(s, stop) {
    const words = clean(s).replace(/[^\p{L}\p{M}\p{N}]/gu, ' ').split(/\s+/).filter((w) => w && !stop.includes(w));
    return words.concat(words.filter((w) => [...w].length >= 4).map((w) => '^' + start(w)));
  }
  const language = (s) => (/[\u0980-\u09f1]/.test(s) ? 'bn' : 'en');
  function usualWords(question, same) {
    let q = ` ${clean(question)} `;
    for (const [word, others] of Object.entries(same)) for (const o of others) {
      q = q.replace(new RegExp(`(?<=[^\\p{L}\\p{M}\\p{N}_])${o}${language(o) === 'bn' ? '' : '(?=[^\\p{L}\\p{M}\\p{N}_])'}`, 'gu'), word);
    }
    return q.trim();
  }
  function search(question, policy, stop) {
    const docs = policy.map((p) => { const d = new Map(); [...tokens(p.title, stop), ...tokens(p.title, stop), ...tokens(p.text, stop)].forEach((w) => d.set(w, (d.get(w) || 0) + 1)); return d; });
    const size = docs.map((d) => [...d.values()].reduce((a, b) => a + b, 0)), average = size.reduce((a, b) => a + b, 0) / docs.length;
    return policy.map((p, i) => {
      let score = 0;
      for (const w of new Set(tokens(question, stop))) {
        const n = docs[i].get(w) || 0, seen = docs.filter((d) => d.has(w)).length;
        if (n) score += Math.log(1 + (docs.length - seen + 0.5) / (seen + 0.5)) * n * 2.2 / (n + 1.2 * (0.25 + 0.75 * size[i] / average));
      }
      return [score, p];
    }).sort((a, b) => b[0] - a[0]);
  }
  function covered(question, rule, stop) {
    const starts = (s) => new Set(tokens(s, stop).filter((w) => !w.startsWith('^')).map(start));
    const words = starts(question), has = starts(`${rule.title} ${rule.text}`);
    return [...words].filter((w) => has.has(w)).length / Math.max(words.size, 1);
  }
  function findSupplier(question, names) {
    const words = clean(question).split(/[\s,.?!।]+/).filter((w) => [...R.key(w)].length >= 4);
    let best = null, score = 0.79;
    for (const [k, options] of Object.entries(names)) for (const name of options.slice(0, 2)) {
      const first = clean(name).split(' ')[0];
      for (const w of words) {
        const s = R.key(w).startsWith(R.key(first)) ? 1 : R.likeness(w, first);
        if (s > score) { best = k; score = s; }
      }
    }
    return best;
  }
  /* All runs of 2 to 4 letters inside words, so that small spelling differences and endings matter little */
  function pieces(question) {
    const out = new Map();
    for (const word of clean(question).split(/[\s,.?!।;:]+/).filter(Boolean)) {
      const w = [' ', ...word, ' '];
      for (const n of [2, 3, 4]) for (let i = 0; i + n <= w.length; i += 1) { const p = w.slice(i, i + n).join(''); out.set(p, (out.get(p) || 0) + 1); }
    }
    return out;
  }
  function weigh(found, rare, never) {
    const v = [...found].map(([p, n]) => [p, (1 + Math.log(n)) * (rare.get(p) || never)]), size = Math.sqrt(v.reduce((n, [, x]) => n + x * x, 0)) || 1;
    return new Map(v.map(([p, x]) => [p, x / size]));
  }
  let known = null;
  /* The seven most similar example questions vote on the kind. Also says how similar the best one is (0 to 1) */
  function closest(question, examples) {
    if (!known) {
      const asked = Object.entries(examples).flatMap(([kind, qs]) => qs.map((q) => [kind, pieces(q)])), seen = new Map(), rare = new Map();
      asked.forEach(([, found]) => found.forEach((_, p) => seen.set(p, (seen.get(p) || 0) + 1)));
      seen.forEach((n, p) => rare.set(p, Math.log((asked.length + 1) / (n + 1)) + 1));
      const never = Math.log(asked.length + 1) + 1;
      known = { rare, never, list: asked.map(([kind, found]) => [kind, weigh(found, rare, never)]) };
    }
    const mine = weigh(pieces(question), known.rare, known.never);
    const round = (x) => Math.round(x * 1e9), votes = new Map();
    const like = known.list.map(([, v]) => { let s = 0; mine.forEach((x, p) => { s += x * (v.get(p) || 0); }); return s; });
    const order = like.map((_, i) => i).sort((i, j) => round(like[j]) - round(like[i])).slice(0, 7);
    order.forEach((i) => { const k = known.list[i][0]; votes.set(k, (votes.get(k) || 0) + like[i] ** 2); });
    return [[...votes].reduce((p, q) => (round(q[1]) > round(p[1]) ? q : p))[0], like[order[0]]];
  }
  function answerFor(kind, supplier) {
    if (kind === 'unknown') return { kind, supplier: null };
    if (supplier && kind !== 'paid') return { kind: 'supplier', supplier };
    return kind.startsWith('rule-') ? { kind: 'policy', supplier: null, rules: [Number(kind.slice(5))] } : { kind, supplier };
  }
  function understand(question, data) {
    const q = clean(question), supplier = findSupplier(question, data.names.suppliers), { intents, stop, same } = data.ask;
    const [kind, like] = closest(question, data.ask.examples);
    if (like >= VERY_ALIKE) return answerFor(kind, supplier);
    const hit = intents.find((i) => i.groups.every((g) => g.some((w) => (w === '{supplier}' ? supplier : q.includes(w)))));
    if (hit) return { kind: hit.id, supplier };
    const words = usualWords(question, same), found = search(words, data.policy.filter((p) => p.lang === language(question)), stop);
    if (found[0][0] >= LEAST && covered(words, found[0][1], stop) >= FEW) {
      return { kind: 'policy', supplier: null, rules: found.slice(0, 2).filter(([s]) => s >= found[0][0] * 0.7).map(([, p]) => p.number) };
    }
    return answerFor(like >= ALIKE ? kind : 'unknown', supplier);
  }
  return { understand, language };
})();
if (typeof module !== 'undefined') module.exports = Ask;
