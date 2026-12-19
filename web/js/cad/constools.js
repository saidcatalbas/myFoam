// Taslak kısıt araçları: hangi seçime hangi kısıt uygulanır (DOM'suz; sketcher.js ve testler kullanır).

/** Kısıt araçları: kısıt tipi, kabul edilen seçimler (P nokta, L çizgi ya da eksen, C yay ya da daire; sıra serbest)
 *  ve Seçim bölümündeki düğme adı */
export const CONS_TOOLS = {
  c_h: { type: 'horizontal', pats: ['L', 'PP'], label: 'Yatay' },
  c_v: { type: 'vertical', pats: ['L', 'PP'], label: 'Dikey' },
  c_coin: { type: 'coincident', pats: ['PP'], label: 'Çakışık' },
  c_on: { type: 'onCurve', pats: ['PL', 'PC'], label: 'Eğri üzerinde' },
  c_par: { type: 'parallel', pats: ['LL'], label: 'Paralel' },
  c_perp: { type: 'perpendicular', pats: ['LL'], label: 'Dik' },
  c_tan: { type: 'tangent', pats: ['LC', 'CC'], label: 'Teğet' },
  c_eq: { type: 'equal', pats: ['LL', 'CC'], label: 'Eşit' },
  c_conc: { type: 'concentric', pats: ['CC'], label: 'Eşmerkezli' },
  c_mid: { type: 'midpoint', pats: ['PL'], label: 'Orta nokta' },
  c_sym: { type: 'symmetric', pats: ['PPL'], label: 'Simetrik' },
  c_fix: { type: 'fix', pats: ['P'], label: 'Sabitle' },
};

/** Seçilenlerin türleri bir kalıba uyuyor mu: 'full' (tamam), 'partial' (devam), 'no' */
export function patMatch(tool, kinds) {
  let partial = false;
  for (const p of CONS_TOOLS[tool].pats) {
    const need = [...p];
    let ok = true;
    for (const k of kinds) { const i = need.indexOf(k); if (i < 0) { ok = false; break; } need.splice(i, 1); }
    if (ok && !need.length) return 'full';
    if (ok) partial = true;
  }
  return partial ? 'partial' : 'no';
}

/** Seçimlerden kısıt: önce noktalar, sonra eğriler (seçim sırasıyla) */
export const consOf = (tool, picks) => ({
  type: CONS_TOOLS[tool].type,
  refs: [...picks.filter((q) => q.kind === 'P'), ...picks.filter((q) => q.kind !== 'P')].map((q) => q.ref),
});

/** Seçili varlıklar → kısıt seçimleri; kısıt alamayan bir varlık (eğri / spline) varsa null */
export function picksOf(ents) {
  const picks = [];
  for (const e of ents || []) {
    if (!e) continue;
    if (e.type === 'point') picks.push({ kind: 'P', ref: { e: e.id, k: 'p' } });
    else if (e.type === 'line') picks.push({ kind: 'L', ref: { e: e.id } });
    else if (e.type === 'arc' || e.type === 'circle') picks.push({ kind: 'C', ref: { e: e.id } });
    else return null;
  }
  return picks;
}

/** Seçili varlıklardan kısıt listesi ya da null: birden çok çizgiye yatay/dikey ve birden çok noktaya sabitleme tek tek;
 *  üç ya da daha çok aynı türde varlıkta eşit / paralel / eşmerkezli ilkine bağlanır */
export function consFromPicks(tool, picks) {
  if (!CONS_TOOLS[tool] || !picks || !picks.length) return null;
  const type = CONS_TOOLS[tool].type;
  const all = (k) => picks.every((q) => q.kind === k);
  if ((tool === 'c_h' || tool === 'c_v') && all('L')) return picks.map((q) => ({ type, refs: [q.ref] }));
  if (tool === 'c_fix' && all('P')) return picks.map((q) => ({ type, refs: [q.ref] }));
  if (['c_eq', 'c_par', 'c_conc'].includes(tool) && picks.length > 2 && all(picks[0].kind) && patMatch(tool, [picks[0].kind, picks[0].kind]) === 'full') {
    return picks.slice(1).map((q) => ({ type, refs: [picks[0].ref, q.ref] }));
  }
  if (patMatch(tool, picks.map((q) => q.kind)) === 'full') return [consOf(tool, picks)];
  return null;
}

/** Seçime uygulanabilen kısıt araçları (CONS_TOOLS sırasıyla) */
export function applicableCons(picks) {
  if (!picks || !picks.length) return [];
  return Object.keys(CONS_TOOLS).filter((t) => consFromPicks(t, picks));
}
