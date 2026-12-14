# Katılarda 3B radyus ve pah — uygulama planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** CAD model ağacına bir gövdenin seçilen kenarlarını yuvarlatan ya da pahlayan parametrik "Radyus / Pah"
adımı eklemek.

**Architecture:** DOM'suz yeni modül `web/js/cad/fillet.js` (kenar bulma, zincirler, araç prizmaları, köşe küresi,
uygulama). `model.js` yeni `fillet` düğüm türünü değerlendirir (dizi düğümü gibi tek çocuklu) ve yüz adlarını
devralır. `panels/cad.js` düğmeyi, özellikleri ve 3B kenar seçim kipini ekler.

**Tech Stack:** saf JavaScript ES modülleri; testler `node tests/cad/test_fillet.mjs`.

**Spec:** `docs/superpowers/specs/2026-12-14-solid-fillet-design.md`

## Global Constraints

- Yeni bağımlılık yok; çekirdek DOM'suz ve node'da test edilir.
- Eski model JSON'ları değişmeden açılır; `fillet` yeni bir düğüm türüdür.
- Arayüz metinleri Türkçe, `tools/i18n` ile en/de/es/zh. Kod yorumları `web/js/cad/*.js` ve `tests/cad/*.mjs`'de Türkçe.
- Sonuç ağı kapalı ve manifold olmalı (`toMesh(...).nOpen === 0 && nNonManifold === 0`).

## Review Focus

1. Yarıçap komşu yüzden büyük (ince plaka) → gövde kaybolmaz, kenar atlanır, not düşülür → T1 testi.
2. Seçili kenar artık yok (kutu silindire dönüştü / yüz kalktı) → not, gövde korunur → T3 testi.
3. Kenar hem dışbükey hem içbükey segment içeriyor (karışık) → her segment kendi türüyle işlenir, ağ kapalı → T1 testi.
4. Delik ağzı (dışbükey kenar, içbükey dönüş): gönyesiz prizmalar arasında malzeme kıymığı kalmamalı → T1 testi
   (hacim analitik değere yakın).
5. Radyus düğümü boolean içinde / bölme içinde / kopyalanınca → anahtar, kopya ve yüz adları doğru → T3 testi.

---

### Task 1: Kenar bulma ve araçlar (`fillet.js`)

**Files:** Create `web/js/cad/fillet.js`; Test `tests/cad/test_fillet.mjs`

**Interfaces — Produces:**
- `edgesOf(polys) → [{ key, a, b, segs: [{p, q, n1, n2, convex}], convex: true|false|'mixed', length, area: {[tag]: number} }]`
  (`a < b` sözlük sırası; `n1` a'nın, `n2` b'nin normali; `key = a + '#' + b`)
- `applyFillet(polys, { mode: 'round'|'chamfer', r, seg, edges: [{id, a, b}], tagOf: (edge) => string }) → { polys, notes: string[], skipped: string[] }`

Testler (önce yazılır, kırmızı görülür):
- kutu 1³, x maks / z maks kenarı r=0.2 seg=8: ağ kapalı, hacim `1 − (r² − ½ r² k sin(π/2k))` (1e-9).
- aynı kenar pah d=0.2: hacim `1 − d²/2`.
- 12 kenar (köşe küresi olmadan T1'de): ağ kapalı.
- silindir (r=0.5, h=1, n=48) üst ağzı r=0.1: ağ kapalı; hacim, analitik yuvarlatılmış silindirin ±%1'i.
- kutudan çıkarılmış delik (r=0.2) ağzı r=0.05: ağ kapalı; çıkarılan hacim analitik torus kesitinin ±%5'i (kıymık yok).
- plaka + silindir çıkıntı (birleşim) taban kenarı r=0.05 (içbükey): hacim artar, analitiğe ±%5, ağ kapalı.
- ince plaka (kalınlık 0.05) kenarı r=0.2: kenar atlanır (`skipped`), not var, sonuç = girdi hacmi.
- radyus yüzlerinin etiketi `tagOf(edge)`; atılan yüz kalmaz.

### Task 2: Köşe küresi

**Files:** Modify `web/js/cad/fillet.js`; Test `tests/cad/test_fillet.mjs`

- kutu 1³, 12 kenar r=0.2 seg=8: ağ kapalı; hacim yuvarlatılmış küp formülünün
  `(a−2r)³ + 6(a−2r)²r + 3πr²(a−2r) + 4/3πr³` ±%1'i; köşede küre noktası (köşegen üzerindeki en uç nokta
  `X + r(1,1,1)/√3`'e yakın).
- yalnız üst 4 kenar: köşe küresi uygulanmaz (2 kenar), ağ kapalı.

### Task 3: Model entegrasyonu (`model.js`)

**Files:** Modify `web/js/cad/model.js`; Test `tests/cad/test_fillet.mjs`

**Interfaces — Produces:** `KINDS.fillet`, `DEFAULTS.fillet = { mode: 'round', r: 0.05, seg: 8, edges: [], eseq: 0 }`,
`isFillet(n)`, `placement(model, id) → 3x4 matris` (düğüm katısını dünyaya taşıyan üst düğüm dönüşümleri),
`filletFaceName(model, node, key)`; `tagName` radyus yüzlerinde devralır; `removeNode` boş radyus düğümünü siler.

Testler: Evaluator ile kutu → radyus düğümü: hacim T1 ile aynı; kutu boyu değişince kenar hâlâ bulunur; kenar
kaybolunca not; radyus yüzü yama adı komşu yüzün adı (inlet kuralı dahil); boolean içinde radyus düğümü; `cloneSubtree`.

### Task 4: Arayüz (`panels/cad.js`)

**Files:** Modify `web/js/panels/cad.js`, `web/css/*.css` (gerekirse), `web/js/ui.js` (ikon)

Radyus / Pah düğmesi, özellikler, kenar seçim kipi (çizim, tıklama, vurgulama, Esc), satır menüsü, ağaçta "kaynak"
rolü. Doğrulama tarayıcıda (sandbox sunucusu): kutuya radyus ekle, kenar seç, ölçü değiştir, pah, Tüm kenarlar.

### Task 5: Çeviri, belgeler, CI

`tools/i18n` akışı (extract → batch → check/merge, ml.py de/es/zh), `CHANGELOG.md`, `README.md`, `README.tr.md`,
`docs/REFERANS.md` (test listesi), `.github/workflows/tests.yml` (test_fillet.mjs), `CLAUDE.md` (süren iş, sınırlamalar).
