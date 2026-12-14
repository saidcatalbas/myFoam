# Taslak kısıtları ve ölçüler — uygulama planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** CAD taslak düzenleyicisine geometrik kısıtlar, ölçüler ve sayısal kısıt çözücüsü eklemek; ölçü değişince
katılar güncellensin.

**Architecture:** DOM'suz yeni modül `web/js/cad/constraints.js` (nokta tabanlı değişkenler, birleşim-bul ile
çakışıklık, ağırlıklı en küçük normlu Gauss–Newton/LM, MGS ile serbestlik analizi). `sketcher.js` bu modülü sürükleme,
düzenleme ve araçlarda çağırır; `panels/cad.js` taslak özelliklerinde ölçüleri listeler. Taslak verisine
`constraints`/`kseq` eklenir; varlık geometrisi ve kimlikleri bugünkü biçimde kalır.

**Tech Stack:** saf JavaScript ES modülleri (bağımlılık yok); testler `node tests/cad/*.mjs` (bu bilgisayarda Node
olarak `ELECTRON_RUN_AS_NODE=1` ile VS Code'un `Code.exe`'si).

**Spec:** `docs/superpowers/specs/2026-12-14-sketch-constraints-design.md`

## Global Constraints

- Yeni bağımlılık yok (npm, WASM, CDN yok); çözücü DOM'suz ve node'da test edilir.
- Kısıtsız taslakta çözücü hiç çalışmaz; renk, sürükleme ve araçlar bugünkü gibi.
- Varlık kimlikleri ve geometri alanları (`a,b`, `c,r,a0,a1`, `p`, `pts`) değişmez; açılar derece, `mod360`.
- Kısıt yoksa `params`'a `constraints`/`kseq` alanı eklenmez (eski JSON bire bir aynı kalır).
- Arayüz metinleri Türkçe yazılır, `tools/i18n` ile en/de/es/zh çevrilir. Kod yorumları bu dosyalarda Türkçe.
- Tipik taslakta (≤ 100 varlık) sürükleme başına çözüm < 10 ms.

## Review Focus

1. Yayın uç noktası sürüklenirken/çözülürken süpürme yönü ters dönmemeli (yay kısa yoldan uzun yola atlamamalı) →
   T1'de "yay ucu çözümden sonra aynı yönde" testi.
2. Ölçü değeri 0 ya da negatif girilirse (uzunluk, yarıçap) taslak bozulmamalı: değer reddedilir → T2'de `tryAdd` /
   `setValue` testi.
3. Çakışık (aynı yerde) iki nokta arasına uzaklık ölçüsü ya da sıfır uzunluklu çizgi: türev tekilliği NaN üretmemeli →
   T1'de "NaN yok" testi.
4. DXF ile gelen büyük taslak (n > 600): analiz atlanır, düzenleyici takılmaz → T2'de "büyük taslak analiz edilmez" testi.
5. Kırpma/yuvarlama sonrası silinen uca bağlı ölçü kalmamalı, kalan kısıtlar çözülebilmeli → T2'de bakım testi.

---

### Task 1: Çözücü çekirdeği (`constraints.js`)

**Files:** Create `web/js/cad/constraints.js`; Test `tests/cad/test_constraints.mjs`

**Interfaces — Produces:**
- `export const CTYPES` — tip → `{ label, sym, dim: bool }` (Türkçe etiket, çizim simgesi).
- `export function hasConstraints(params): boolean`
- `export function refPoint(ents, ref): [x,y] | null` — `{e,k}` ya da `{o:'origin'}`.
- `export function solve(params, opts?): { ok, params, maxResidual, iters, conflicts: string[] }`
  `opts = { weights?: {[entId]: number}, drag?: { ref, to:[x,y] }, maxIter?: 60 }`. `params` kopyası döner; `ok=false`
  ise `params` girdiyle aynı geometriyi taşır.
- `export function measure(params, c): number` — ölçünün bugünkü değeri (uzunluk birimi ya da derece).

Model: değişkenler nokta grupları (çizgi `a,b`; yay `c,s,e` + iç denklem `|s−c|−|e−c|`; daire `c` ve `r`; nokta `p`;
eğri noktaları). Örtük gruplar: `mergeTol` içinde üst üste düşen uçlar (merkezler hariç). `coincident` kısıtları
birleşim-bul ile grupları birleştirir; `fix` ve `origin` grubu sabittir (değişken değil). Artıklar uzunluk biriminde;
açısal olanlar taslak boyutu `L` ile ölçeklenir; yakınsama `max|f| < 1e-9·L`. Jacobian: denklem başına yerel merkezi
fark. Adım: `dx = W⁻¹Jᵀ(JW⁻¹Jᵀ + μI)⁻¹(−f)`, adım kötüleşirse μ büyür. Sürüklenen grup ağırlığı 1e4.

- [ ] Test: tip başına çözüm — `horizontal`, `vertical` (çizgi ve iki nokta), `parallel`, `perpendicular`,
  `tangent` (çizgi–daire, yay–yay dış/iç), `equal` (uzunluk, yarıçap), `concentric`, `midpoint`, `symmetric`,
  `onCurve` (çizgi, daire, x ekseni), `fix`, `coincident` (uç–merkez, uç–orijin), ölçüler `distance` (nokta–nokta,
  nokta–çizgi), `hdistance`, `vdistance`, `length`, `radius`, `diameter`, `angle`: çözümden sonra `measure` hedefe
  `1e-9` bağıl yakın ve `ok === true`.
- [ ] Test: kısıtsız taslakta `solve` girdiyi değiştirmez (JSON eşit); bağlı olmayan varlıklar yerinde kalır.
- [ ] Test: dikdörtgen + yatay/dikey + genişlik 2 + yükseklik 1 + köşe orijinde → köşeler `(0,0) (2,0) (2,1) (0,1)`.
- [ ] Test: `drag` ile serbest dikdörtgen köşesi (H/V'li) sürüklenince köşe hedefe gider, karşı köşe yerinde kalır.
- [ ] Test (Review 1): çeyrek yay ucuna uzunluk ölçüsü değişince `sweepOf` 90°'ye yakın kalır.
- [ ] Test (Review 3): aynı noktadaki iki uç arasına `distance 0.5` ve sıfır uzunluklu çizgi → sonuçta NaN yok.
- [ ] Test: çelişen ölçüler (yatay çizgiye `length 1` ve uçlarına `hdistance 2`) → `ok === false`, `conflicts` boş değil,
  geometri değişmemiş.
- [ ] Uygula; testleri çalıştır: `node tests/cad/test_constraints.mjs` → "TÜM KISIT TESTLERİ GEÇTİ".

### Task 2: Analiz ve kısıt bakımı

**Files:** Modify `web/js/cad/constraints.js`; Test `tests/cad/test_constraints.mjs`

**Interfaces — Produces:**
- `export function analyzeDof(params): { status: 'none'|'under'|'full'|'over'|'skipped', dof, n, rank,
  redundant: string[], conflicts: string[], fullEnts: Set<string> }` — sıra: iç denklemler, sonra kısıtlar oluşturma
  sırasıyla; sonradan eklenen gereksiz kısıt raporlanır. `n > 600` → `skipped`.
- `export function addConstraint(params, c): { ok, params?, id?, reason?: 'conflict'|'redundant'|'invalid' }` —
  kimlik `k<n>` (`kseq`), ölçü değeri `measure` ile doldurulur (verilmemişse), `side` oluşturma anındaki işaret.
- `export function setValue(params, id, v): { ok, params?, reason? }` — uzunluk/yarıçap/çap `> 0`, yatay/dikey uzaklık
  `>= 0`, açı `(0,180]`; değilse `invalid`.
- `export function prune(params): params` — var olmayan varlık/tutamağa başvuran kısıtları atar (boş liste → alanlar silinir).
- `export function afterTrim(before, after, id): params` — kırpılan/bölünen varlıkta yeri değişen uçlara başvuranlar ve
  o varlığın `length`/`equal` kısıtları düşer; yön kısıtları kalır.
- `export function keepCorner(before, after, corner): params` — köşe yuvarlama/pah sonrası "sanal köşe": köşeye
  başvuru varsa yardımcı nokta varlığı (`corner.p`) + iki `onCurve`, köşe başvuruları ona taşınır, kısalan kenarın
  `length` ölçüsü `distance(diğer uç, sanal köşe)` olur, bu kenarların `equal` kısıtları düşer.
- `export function governing(params, entId, what: 'length'|'radius'|'diameter'): constraint | null` — yan panel alanını
  süren ölçü (karar 3).
- `export function constraintRefsEnts(c): string[]`, `export function constraintLabel(c): string`.

- [ ] Test DOF: serbest çizgi 4; H/V'li dikdörtgen 4; + iki ölçü 2; + köşe orijinde 0 → `status 'full'`, `fullEnts`
  dört çizgiyi içerir.
- [ ] Test: dörtgen dikdörtgene ikinci kez `parallel` eklemek → `addConstraint` `reason 'redundant'`; çelişen ölçü →
  `reason 'conflict'`, `params` değişmemiş.
- [ ] Test (Review 2): `setValue(length, 0)` ve `-1` → `invalid`; `setValue(angle, 200)` → `invalid`.
- [ ] Test (Review 4): 400 çizgilik taslak → `analyzeDof(...).status === 'skipped'`, süre < 50 ms.
- [ ] Test (Review 5): ölçülü dikdörtgenin köşesi yuvarlanınca (`fillet` + `keepCorner`) genişlik ölçüsü korunur,
  `setValue(width, 3)` sonrası yuvarlama yarıçapı ve teğetlik korunur, yay sağlam; `afterTrim` kırpılan kenarın
  uzunluk ölçüsünü atar; silinen varlığa bağlı kısıt `prune` ile gider; son kısıt gidince alanlar kalkar.
- [ ] Uygula; testleri çalıştır.

### Task 3: Model entegrasyonu

**Files:** Modify `web/js/cad/model.js` (önbellek anahtarı); Test `tests/cad/test_constraints.mjs`

- [ ] Test: ölçülü dikdörtgen taslak + `sk_extrude d=0.5`; `setValue(width, 3)` → hacim `3·1·0.5`; yalnız ölçü
  yazısı yeri (`pos`) değişince değerlendirme anahtarı değişmez.
- [ ] `Evaluator.key`: taslak içeriğinden `constraints`, `kseq` çıkarılarak (`{plane, ents, tess}`) anahtar üretilir.
- [ ] `test_sketch.mjs`, `test_kernel.mjs`, `test_features.mjs`, `test_partition.mjs` hâlâ geçer.

### Task 4: Düzenleyici — kısıt araçları, çözüm, gösterim

**Files:** Modify `web/js/cad/sketcher.js`, `web/js/ui.js` (simgeler), `web/css/sketch.css`

**Consumes:** Task 1–2 API'leri.

- Araç çubuğu grubu: `c_h, c_v, c_coin, c_on, c_par, c_perp, c_tan, c_eq, c_conc, c_mid, c_sym, c_fix` (kısayollar
  H, V, E). Seçim uygunsa düğme hemen uygular; değilse sırayla nokta/varlık seçtirir (ipucu satırı). Seçilebilenler:
  tutamaklar (merkez dahil), orijin, x/y eksenleri, varlıklar.
- `S.csel` (seçili kısıtlar), `S.opts.auto` (varsayılan açık), `S.opts.showCons` (açık); başlıkta iki anahtar.
- Sürükleme / `editEnt` / taşı-döndür-ayna: taslakta kısıt varsa `solve` (düzenlenenler ağır); çözüm yoksa geri al +
  uyarı (sürüklemede son geçerli konum); kısıt yoksa bugünkü yol. Uzunluk/yarıçap/çap alanı `governing` ölçü varsa
  `setValue`; sabit noktanın koordinatı değiştirilemez. `mutate` sonrası `prune`; kırpma → `afterTrim`, yuvarlama/pah →
  `keepCorner`. Elle eklenen gereksiz/çelişen geometrik kısıt uyarıyla reddedilir, otomatikler sessizce atlanır.
- Otomatik kısıt: çizgi `h`/`v` yakalaması → `horizontal`/`vertical`; uç merkeze yakalandıysa `coincident`; dikdörtgen
  → 2 yatay + 2 dikey; köşe yuvarlama → iki `tangent`.
- Çizim: kısıt simgeleri (varlık ortasına göre kaydırılmış küçük kutular), üstüne gelince ilgili varlık vurgusu;
  tam tanımlı varlıklar yeşil, çelişenler kırmızı (yalnız kısıtlı taslakta). Durum satırında tanımlılık; yan panelde
  "Kısıtlar" bölümü (liste, silme, seçili varlığın kısıtları).
- [ ] Tarayıcıda doğrula (Task 7 ile birlikte).

### Task 5: Düzenleyici — ölçü aracı

**Files:** Modify `web/js/cad/sketcher.js`

- Araç `dim` (D): çizgi → uzunluk; iki nokta → uzaklık (yerleştirmede fare iki noktanın x aralığı dışında ve y aralığı
  içindeyse dikey, tersiyse yatay, değilse hizalı); nokta + çizgi → uzaklık; iki çizgi → açı; daire → çap; yay → yarıçap.
  Boşluğa tıklama yerleştirir → değer kutusu (Enter uygular, Esc ölçüleni bırakır). Gereksiz/çelişen ölçüde
  "Referans ölçü olarak ekle?" onayı.
- Çizim: ölçü çizgileri, oklar, değer (referans parantezli, soluk); yazı sürüklenir (`pos`); çift tık değer kutusunu açar.
- [ ] Tarayıcıda doğrula (Task 7).

### Task 6: CAD paneli, çeviri, belgeler, CI

**Files:** Modify `web/js/panels/cad.js`, `tools/i18n/*`, `web/js/i18n/*.json`, `CHANGELOG.md`, `README.md`,
`README.tr.md`, `docs/REFERANS.md`, `.github/workflows/tests.yml`, `CLAUDE.md`

- `sketchProps`: tanımlılık satırı ve "Ölçüler" listesi (sürülen ölçüler, `setValue` → başarılıysa `set`).
- i18n: `extract.py` → yeni batch → `work/en_<n>.json` → `check` → `merge`; `ml.py split/check/merge` de, es, zh.
- CI: `node tests/cad/test_constraints.mjs` adımı; REFERANS test listesi ve CAD bölümü; CHANGELOG "Unreleased".

### Task 7: Tarayıcıda uçtan uca doğrulama

- Yalıtılmış sunucu (`myFoam-sandbox`, port 8650): vaka → CAD → taslak → dikdörtgen + daire, kısıt ve ölçüler,
  sürükleme, ölçü değiştirme, çekme; CAD panelinden ölçü değişince katı hacmi değişir; dil İngilizce'ye geçince yeni
  metinler çevrilmiş; konsolda hata yok.
