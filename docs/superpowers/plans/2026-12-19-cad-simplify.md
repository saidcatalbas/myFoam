# CAD panelini sadeleştirme (aşama 1) — uygulama planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** CAD panelinde düğme duvarı yerine Ekle menüsü + seçime uyan işlemler, dört adımlı yol şeridi ve "Mesh'e
gönder"; taslak düzenleyicide gruplu araçlar, ipuçları ve seçime uyan kısıt düğmeleri.

**Architecture:** Kural mantığı iki yeni DOM'suz modülde: `web/js/cad/workflow.js` (seçime uyan işlemler, adım
durumları, model imzası) ve `web/js/cad/constools.js` (kısıt araçlarının seçime uygunluğu; `sketcher.js`'ten taşınır).
`panels/cad.js` ve `cad/sketcher.js` bunları kullanır; mevcut işlem fonksiyonları aynen çağrılır.

**Tech Stack:** saf JavaScript ES modülleri; testler `node tests/cad/test_workflow.mjs`.

**Spec:** `docs/superpowers/specs/2026-12-19-cad-simplify-design.md`

## Global Constraints

- Yeni bağımlılık yok; sunucu ve Mesh paneli değişmez.
- Eski model JSON'ları değişmeden açılır; modele yalnız isteğe bağlı `exported: { file, sig }` eklenir.
- Hiçbir mevcut işlev kaldırılmaz (Ekle menüsü, seçime uyan işlemler ya da satır menüsü üzerinden erişilir).
- Arayüz metinleri Türkçe; `tools/i18n` ile en/de/es/zh. `web/js/cad/*.js` ve `tests/cad/*.mjs` yorumları Türkçe.
- Commit yalnız kullanıcı isteyince; iş `cad-simplify` dalında.

## Review Focus

1. Seçim değişince (ağaç, 3B, Esc, silme, geri al) işlem çubuğu bayat kalmamalı → her `setSel`/`drawTree` ile yenilenir.
2. "Mesh'e gönder" hesap bitmeden basılırsa eski yüzey yazılmamalı → bayatlık denetimi (T4 testi: imza karşılaştırması).
3. Geri al / yinele dışa aktarım kaydını silmemeli → `exported` taşınır (T2 `modelSig` testi + tarayıcı).
4. Bölme düğümü seçiliyken boolean / dizi / radyus / akış alanı önerilmemeli → T2 testi.
5. Spline seçiliyken kısıt düğmesi önerilmemeli; üç çizgide "Dik" önerilmemeli → T1 testi.

---

### Task 1: Kısıt araçlarının seçime uygunluğu (`constools.js`)

**Files:** Create `web/js/cad/constools.js`; Modify `web/js/cad/sketcher.js`; Test `tests/cad/test_workflow.mjs`

**Interfaces — Produces:**
- `CONS_TOOLS` (sketcher'daki tablo, her girdiye `label` eklenir: Yatay, Dikey, Çakışık, Eğri üzerinde, Paralel, Dik,
  Teğet, Eşit, Eşmerkezli, Orta nokta, Simetrik, Sabitle), `patMatch(tool, kinds)`, `consOf(tool, picks)`
- `picksOf(ents) → [{kind:'P'|'L'|'C', ref}] | null` (spline ya da bilinmeyen tür → null)
- `consFromPicks(tool, picks) → [{type, refs}] | null` (bugünkü `fromSelection` kuralları)
- `applicableCons(picks) → toolId[]` (CONS_TOOLS sırasıyla, `consFromPicks` null olmayanlar)

- [ ] Test: çizgi → `['c_h','c_v']`; iki çizgi → `['c_h','c_v','c_par','c_perp','c_eq']`; üç çizgi →
  `['c_h','c_v','c_par','c_eq']` ve `consFromPicks('c_par')` 2 kısıt, ikisi de ilk çizgiye bağlı; çizgi + daire →
  `['c_tan']`; iki daire → `['c_tan','c_eq','c_conc']`; nokta + çizgi → `['c_on','c_mid']`; iki nokta →
  `['c_h','c_v','c_coin','c_fix']`; iki nokta + çizgi → `['c_sym']`; spline → `picksOf` null.
- [ ] Çalıştır, FAIL gör (modül yok).
- [ ] `constools.js`'i yaz; `sketcher.js` tabloyu ve `fromSelection` içini buradan kullansın.
- [ ] Testler + `test_constraints.mjs`, `test_sketch.mjs` geçer.

### Task 2: Seçime uyan işlemler, adım durumları, imza (`workflow.js`)

**Files:** Create `web/js/cad/workflow.js`; Test `tests/cad/test_workflow.mjs`

**Interfaces — Produces:**
- `selectionActions(model, sel) → string[]` — kimlikler: `sk_extrude, sk_revolve, sweep, loft, editSketch, fillet,
  pattern, tunnel, union, subtract, intersect, partition, duplicate, delete` (tasarımdaki tablo ve sıra).
- `modelSig(model) → string` (8 hane onaltılı FNV-1a; `exported` ve taslakların `hidden` alanı sayılmaz)
- `stepStates(info) → [{ id:'geo'|'domain'|'names'|'mesh', state:'ok'|'warn'|'todo'|'opt', text, others? }]`;
  `info = { bodies, closed, nOpen, nNonManifold, patches, multi: null|{regions, noIO, blockers}, exported, sig, surfaces }`

- [ ] Test `selectionActions`: boş → `[]`; 1 taslak → `['sk_extrude','sk_revolve','editSketch','delete']`; 2 taslak →
  `['sweep','loft','delete']`; 3 taslak → `['loft','delete']`; 1 kutu → `['fillet','pattern','tunnel','duplicate','delete']`;
  üst düzey çıkarma düğümü → aynısı + `partition` (tunnel'dan sonra); iki üst düzey kutu →
  `['union','subtract','intersect','partition','tunnel','duplicate','delete']`; farklı düzeyde iki gövde → boolean yok;
  bölme + kutu → `['partition','delete']`; yalnız bölme → `['delete']`; taslak + kutu → `['duplicate','delete']`.
- [ ] Test `modelSig`: aynı model aynı imza; boyut değişince farklı; `exported` ya da taslak `hidden` değişince aynı;
  gövde `hidden` değişince farklı.
- [ ] Test `stepStates`: boş model (hepsi `todo`); kapalı tek gövde, adsız → geo ok, domain opt, names opt, mesh todo;
  inlet+outlet → domain ok, names ok; açık yüzey → geo warn; `exported.sig !== sig` → mesh warn; dosya triSurface'te
  yok → mesh warn; güncel → mesh ok ve `others` başka `.stl` dosyalarını listeler (`.eMesh` hariç); çok bölge + noIO →
  names warn, blockers → mesh warn.
- [ ] FAIL gör, `workflow.js`'i yaz, geç.

### Task 3: Ekle menüsü ve seçime uyan işlem çubuğu (`cad.js`, `ui.js`)

**Files:** Modify `web/js/ui.js` (`menu()` başlık `{header}` + `{cols:2}` seçeneği), `web/js/panels/cad.js`,
`web/css/app.css`

**Interfaces — Consumes:** `selectionActions` (Task 2).

- [ ] `addRow/skRow/opRow` yerine: `Ekle` düğmesi (tasarımdaki dört grup) + `ctxRow` (işlem kimliği → etiket, simge,
  ipucu, mevcut fonksiyon). `drawTree` her çağrıda `ctxRow`'u yeniler. `importDialog` menü çapası Ekle düğmesi olur.
- [ ] "Kullanım" metni yeni düzene göre kısalır.
- [ ] Tarayıcıda: menü açılır, her öğe doğru işlevi çağırır; seçim değişince işlemler değişir.

### Task 4: Yol şeridi ve "Mesh'e gönder" (`cad.js`)

**Files:** Modify `web/js/panels/cad.js`, `web/css/app.css`

**Interfaces — Consumes:** `stepStates`, `modelSig` (Task 2).

- [ ] "Adımlar" bölümü (Model ağacının üstünde); `drawResult` / `drawRegionResult` / boş model sonunda `drawSteps(info)`.
- [ ] Tek bölgeli yazım `writeSingle()` olarak panel kapsamına çıkar (hem "triSurface'e kaydet" hem "Mesh'e gönder"
  kullanır); bayatlık denetimi sonucun hesaplandığı model JSON'u ile yapılır. Çok bölgeli `doExport` başarıda `true`
  döner ve panel kapsamından çağrılabilir.
- [ ] Başarılı yazımda `ST.model.exported = { file, sig }` (geçmişe girmeden) + kaydet; `undo`/`redo` `exported`'ı
  taşır. "Mesh'e gönder" sonra `navigate('mesh', 'snappy')`.
- [ ] "Akış alanı…" seçim yoksa görünür üst düzey gövdeleri kullanır.
- [ ] Tarayıcıda: durumlar model değişince güncellenir; gönder → snappy sekmesi; geri al sonrası ④ "değişti" der.

### Task 5: Taslak araç çubuğu ve Seçim'de kısıt düğmeleri (`sketcher.js`)

**Files:** Modify `web/js/cad/sketcher.js`, `web/css/sketch.css`

**Interfaces — Consumes:** `picksOf`, `applicableCons`, `CONS_TOOLS[*].label` (Task 1).

- [ ] Ayırıcılar yerine grup başlıkları (Çizim / Düzenle / Kısıt; son grup Seçili); düğmelerde `title` yerine anında
  açılan ipucu (ad + kısayol + `HINTS[id+'0']`).
- [ ] Seçim bölümünde "Kısıt ekle" satırı: `applicableCons(picksOf(seçili varlıklar))` düğmeleri → `fromSelection(id)`.
- [ ] Tarayıcıda: ipucu görünür; iki çizgi seçince Paralel/Dik/Eşit düğmeleri çıkar ve uygulanır.

### Task 6: Çeviri, belgeler, CI

**Files:** `web/js/i18n/*.json`, `tools/i18n/work/*`, `CHANGELOG.md`, `README.md`, `README.tr.md`, `docs/REFERANS.md`,
`.github/workflows/tests.yml`, `CLAUDE.md`

- [ ] `extract.py` → yeni dizgeler `work/en_<n>.json` → `batches.py check/merge`; `ml.py split|check|merge de|es|zh`.
- [ ] CHANGELOG "Unreleased"; README/REFERANS CAD bölümü; REFERANS test listesine `test_workflow.mjs`; CI'a
  `node tests/cad/test_workflow.mjs`; CLAUDE.md "Süren iş" yeni sıra.
- [ ] `compileall`, `node --check` (geçici `web/package.json`), bütün CAD takımları geçer.

### Task 7: Doğrulama ve inceleme

- [ ] Tarayıcıda uçtan uca: boş model → kutu ekle → akış alanı → gönder → snappy sekmesi; taslak → çek; iki gövde →
  çıkar; çok bölgeli model.
- [ ] Bütün dal için taze bir gözden geçirme (alt ajan); önemli bulgular düzeltilir.
