# Hazır CFD şekilleri ve 2B vaka (aşama 2) — uygulama planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** *Ekle → Hazır CFD şekilleri* (NACA, düz boru, dirsek, T-bağlantı, venturi/lüle, kanatçıklı soğutucu; yüzleri
adlı) ve CAD'den tek hücre kalınlığında 2B mesh'e giden yol (2B akış alanı → snappyHexMesh → extrudeMesh → empty).

**Architecture:** Şekil geometrisi yeni DOM'suz modül `web/js/cad/shapes.js`'te (`prim()` oraya devreder); hazır yüz
adları `presetRegions()` ile panelin *Ekle* yolunda yazılır. 2B'nin CAD tarafı `model.js` (`addTunnel`, `setTwoD`,
`isTwoD`) ve `workflow.js`'te; vaka tarafı yeni `server/mesh2d.py` (kayıt, 2B arka plan kutusu, extrudeMeshDict,
`empty` adımı) + `server/ext_mesh2d.py` (rotalar, iş adımı). snappy sihirbazı ve *Mesh oluştur* bunları çağırır.

**Tech Stack:** saf ES modülleri (node testleri), Python 3 stdlib + numpy, OpenFOAM v2606 (`extrudeMesh`).

**Spec:** `docs/superpowers/specs/2026-12-19-cad-shapes-2d-design.md`

## Global Constraints

- Yeni bağımlılık yok. Eski model JSON'ları değişmeden açılır ve aynı geometriyi verir (`bend` `Lin`/`Lout` yoksa 0).
- Akış +x yönünde; 2B'de kalınlık z yönünde, y yukarı.
- 2B yalnız tek bölgeli modelde; görünür bölme varsa 2B seçenekleri kapalı, `isTwoD` false.
- 2B kaydı yalnız CAD'den 2B gönderimle yazılır; CAD'den her 3B gönderim (tek ya da çok bölgeli) siler; `set_intent`
  kaydı korur.
- Arayüz metinleri Türkçe; `tools/i18n` ile en/de/es/zh. `web/js/cad/*.js`, `tests/cad/*.mjs` yorumları Türkçe;
  Python yorumları İngilizce. OpenFOAM sözlükleri foamdict / var olan şablon yolundan, yazmadan önce yedek.
- Commit yalnız kullanıcı isteyince; iş `cad-simplify` dalında (adımlarda commit yok).

## Review Focus

1. **mm modeli 2B gönderim:** `twoD.z0/z1` SI'ye çevrilmeli (×0.001), yüzey de metre yazılıyor → T6 testi mm kaydı.
2. **NACA uç durumları:** kalın/kamberli kod (`4424`) ve yüksek hücum açısı (20°) kapalı, kendini kesmeyen kesit
   vermeli; firar kenarı tek noktada kapanmalı → T1 testi.
3. **Önce 2B sonra 3B gönderim** (başka model ya da çok bölgeli): kayıt silinmeli, sihirbaz 2B anahtarını göstermemeli,
   *Mesh oluştur* extrudeMesh eklememeli → T6 testi + T7 tarayıcı.
4. **Paralel snappy + 2B:** extrudeMesh `reconstructParMesh`'ten sonra gelmeli → T7'de adım sırası.
5. **T-bağlantıda `d = D`** (eşit çaplar, teğet silindirler BSP için zor) kapalı yüzey vermeli; veremiyorsa `d ≤
   0.95·D` sınırı ve anlaşılır hata (ledger'a karar) → T2 testi.

---

### Task 1: Şekil geometrisi — NACA, düz boru, venturi, soğutucu (`shapes.js`)

**Files:** Create `web/js/cad/shapes.js`, `tests/cad/test_shapes.mjs`; Modify `web/js/cad/model.js`

**Interfaces — Produces:**
- `shapes.js`: `SHAPE_KINDS = ['naca','pipe','tee','venturi','heatsink']`, `shapePolys(kind, p) → polygon[]`
  (etiket = yüz anahtarı), `nacaProfile(code, n) → [[x,y],…]` (birim veter, kapalı, saat yönü tersine, LE ve TE
  tek nokta).
- `model.js`: `KINDS`/`DEFAULTS`/`FACE_LABELS` girdileri; `prim()` `SHAPE_KINDS` için `shapePolys`'e devreder;
  `presetRegions(kind, params) → {key: name}`; `newNode` kök adları: naca→`naca`, pipe→`boruhacmi`,
  tee→`tbaglanti`, venturi→`venturi`, heatsink→`sogutucu`.
- Yüz anahtarları: naca `surface`,`tips`; pipe/venturi `inlet`,`outlet`,`wall`; heatsink `base`,`fins`.
- `DEFAULTS`: naca `{code:'0012', c:1, span:0.5, aoa:0, n:60}`; pipe `{D:0.1, L:1, n:48}`; venturi `{D1:0.1, d:0.05,
  D2:0.1, L1:0.2, Lc:0.135, Lt:0.05, Ld:0.19, L2:0.3, n:48}`; heatsink `{W:0.1, Lx:0.1, tb:0.005, nf:8, tf:0.002,
  hf:0.03}`. `FACE_LABELS` ekleri: tips 'uçlar', branch 'dal ucu', base 'taban', fins 'kanatçıklar'.

- [ ] **Test yaz** (`test_shapes.mjs`, `test_partition.mjs`'teki `ck` biçimi; hacim/kapalılık `toMesh` ile):
  - naca 0012: `nacaProfile('0012',60)` alanı `0.685·0.12 ± %2`; düğüm kapalı/manifold, hacim = alan·span ± %2;
    `4424` ve `aoa: 20` kapalı; `aoa: 10` → en küçük x'li köşenin y'si > 0, en büyük x'li köşenin y'si < 0
    (¼ veter etrafında, pozitif açı burnu kaldırır); `code: '12'` ve `'0000'` → `prim` anlaşılır hata fırlatır.
  - pipe: kapalı; hacim `(n/2)·r²·sin(2π/n)·L ± %0.5`; `inlet` yüzleri x=0'da, `outlet` x=L'de.
  - venturi: kapalı; hacim kesik koniler toplamı (n-gon katsayısıyla) ± %1; `D2=d, Ld=0` (lüle) kapalı.
  - heatsink: kapalı; hacim tam `W·Lx·tb + nf·tf·hf·Lx` ± 1e-9 bağıl; `base` yüzleri z=0'da; `nf=1` kapalı;
    `nf·tf ≥ W` → hata.
  - `presetRegions`: naca `{surface:'airfoil',tips:'airfoil'}`, pipe/venturi/bend `{inlet:'inlet',outlet:'outlet',
    wall:'wall'}`, heatsink `{base:'base',fins:'heatsink'}`; bunlarla kurulan düğümde `namedMesh` bölgeleri
    tam bu adlar.
- [ ] Çalıştır: `node tests/cad/test_shapes.mjs` → FAIL (modül yok).
- [ ] `shapes.js`'i yaz. NACA: 4 haneli kalınlık + kamber, kosinüs aralığı, TE katsayısı −0.1036; kesit z'de
  `−span/2…span/2` çekilir; hücum açısı z ekseni etrafında (c/4, 0) noktasında `−aoa`. Boru/venturi: x ekseninde
  halka profili (venturi yinelenen noktaları atar). Soğutucu: y–z düzleminde tarak çokgeni x boyunca çekilir.
- [ ] Çalıştır: `node tests/cad/test_shapes.mjs` → hepsi ok; `test_features.mjs`, `test_partition.mjs`,
  `fuzz_kernel.mjs 300 7` → değişmeden geçer.

### Task 2: T-bağlantı ve düz bölümlü dirsek

**Files:** Modify `web/js/cad/shapes.js`, `web/js/cad/model.js`; Test `tests/cad/test_shapes.mjs`

**Interfaces:**
- Consumes: T1 `shapePolys`, `presetRegions`.
- Produces: tee `DEFAULTS {D:0.1, L:1, d:0.05, Lb:0.4, branch:'inlet', n:48}`, yüzler `inlet`,`outlet`,`branch`,
  `wall`; `presetRegions('tee', p).branch` = `p.branch==='outlet' ? 'outlet2' : 'inlet2'`. bend `DEFAULTS` →
  `{R:0.15, r:0.05, angle:90, n:48, m:24, Lin:0.5, Lout:0.5}`; `Lin`/`Lout` yok ya da 0 → bugünkü geometri.

- [ ] **Test yaz:**
  - tee: kapalı/manifold; `π(D/2)²L·k < V < (π(D/2)²L + π(d/2)²Lb)·k` (k = n-gon katsayısı); dört yüz anahtarı
    da var; `branch` yüzleri y = Lb'de; `d = D` kapalı; `d > D` → hata.
  - bend: `{Lin:0, Lout:0}` çokgenleri eski parametrelerle (Lin/Lout yok) aynı; `Lin=Lout=0.5` kapalı, hacim
    `π r²(Rθ + Lin + Lout)·k ± %1`; `inlet` yüzünün merkezi `(R, −Lin, 0)`; `test_features.mjs` dirsek testleri değişmez.
- [ ] Çalıştır → FAIL.
- [ ] tee: ana silindir (x ekseni) ∪ dal silindiri (x = L/2, y = 0…Lb), `kernel.union` ile; etiketler birleşimde
  korunur (dal yan yüzleri `wall`). bend: giriş halkasından −y'ye, çıkış halkasından teğet yönde aynı `n` ve fazlı
  halkalarla düz bölüm (CSG yok), `inlet`/`outlet` uçlara taşınır.
- [ ] Çalıştır: `test_shapes`, `test_features`, `test_fillet`, `fuzz_kernel 300 7` → geçer. `d = D` kapanmıyorsa
  `d ≤ 0.95·D` sınırı + hata metni ve ledger'a `Ruling:`.

### Task 3: Panel — Hazır CFD şekilleri menüsü ve özellikler

**Files:** Modify `web/js/panels/cad.js`

**Interfaces:** Consumes T1–T2 (`KINDS`, `presetRegions`, `SHAPE_KINDS`).

- [ ] `ADD`'den `bend` çıkar; `addMenu`'de "Temel şekil"den sonra `{ header: 'Hazır CFD şekilleri' }` + naca, pipe,
  bend ('Dirsek (akış hacmi)'), tee, venturi, heatsink; her öğenin `title`'ı ne olduğunu ve hazır yüz adlarını
  söyler (ör. "İç akış hacmi: yüzler inlet / outlet / wall; Mesh'e doğrudan gönderilebilir").
- [ ] `add(kind)`: `newNode(m, kind, { regions: presetRegions(kind, DEFAULTS[kind]) })` (boş eşlemede `{}`).
- [ ] Özellikler: naca (kod metin kutusu — 4 rakam değilse uyarı ve yazmaz; veter, açıklık, hücum açısı °, nokta
  sayısı), pipe (çap, boy, segment), tee (ana çap/boy, dal çapı/boy, dal ucu seçimi giriş/çıkış — değişince
  `regions.branch` hâlâ `inlet2`/`outlet2` ise ona göre güncellenir, segment), venturi (8 ölçü + segment; "Çıkış çapı
  = boğaz ve genişleme 0 → lüle" ipucu), heatsink (6 ölçü), bend'e `Lin`/`Lout`. Akış yönü notu: "Akış +x yönünde".
- [ ] Tarayıcıda (`myFoam-sandbox`, 8650): her şekil eklenir, Sınırlar tablosunda hazır adlar görünür, parametre
  değişince 3B güncellenir; boru eklenip *Mesh'e gönder* → snappy sihirbazı "İç akış" seçer. Konsolda hata yok.

### Task 4: 2B — CAD modeli (`addTunnel`, `setTwoD`, `isTwoD`, adım metni)

**Files:** Modify `web/js/cad/model.js`, `web/js/cad/features.js`, `web/js/cad/workflow.js`; Test
`tests/cad/test_shapes.mjs`, `tests/cad/test_workflow.mjs`

**Interfaces — Produces:**
- `addTunnel(model, ids, bb, o)`: `o.twoD` (bool), `o.T` (dilim kalınlığı). 2B dış akışta `Lref` = bb x boyu;
  `lo/hi`: x `mn−up·Lref … mx+down·Lref`; y `ground ? mn : symmetry ? yc : mn−side·Lref … mx+side·Lref`; z `zc ± T/2`.
  2B iç akışta xy `offset·max(Lx,Ly)`, y yüzleri `walls`. Yüzler: zmin `back`, zmax `front`, ymin `ground` |
  `symmetry` | `sides` (iç akışta `walls`). Tünel düğümüne `twoD: true`. Hata fırlatır: 2B'de ground ve symmetry
  birlikte; gövdenin z boyu `< 2T` ("Gövde dilimi boydan boya kesmiyor: gövdeyi z'de uzatın"). 3B dış akışta
  yan/üst/alt paylar `max(W, L/4)`, `max(H, L/4)` ile.
- `setTwoD(model, id, on, T)` (sk_extrude): açıkken `params.twoD = true, dir = 'sym', d = T`; taslak normalinin z
  bileşeni > 0 ise `regions.bottom='back', regions.top='front'`, < 0 ise tersi; normal ±z değilse hata. Kapanınca
  `twoD` silinir, bu iki ad hâlâ `back`/`front` ise silinir.
- `isTwoD(model) → bool`: görünür üst düzey gövdelerden birinin alt ağacında `twoD: true` var ve görünür bölme yok.
- `stepStates(info)`: `info.twoD` true ise geo metnine `' · 2B'` eklenir.

- [ ] **Test yaz:** NACA 0012 + 2B dış tünel (`T` 0.05, varsayılan paylar 10/20/10) → tünel y yarı yüksekliği ≥ 10c,
  `twoD` işaretli, `subtract` sonucu kapalı ve bölgeler `inlet, outlet, sides, back, front, airfoil`; `ground` →
  ymin gövde altında; ground+symmetry → hata; span 0.05 gövde + T 0.05 → hata; 3B'de 1×0.02×0.02 levha → yan pay
  `2·0.25` ile; XY taslak + `setTwoD` → kapaklar `back` (z<0) / `front`, `twoD`; XZ taslakta `setTwoD` → hata;
  `isTwoD` tünelde true, gizlenince false, bölme eklenince false; `stepStates({…, twoD:true})` geo metni `2B` içerir.
- [ ] Çalıştır → FAIL. Uygula. Çalıştır: `test_shapes`, `test_workflow`, `test_partition`, `test_features` → geçer.

### Task 5: 2B — panel (Akış alanı penceresi, taslaktan çekme, gönderim)

**Files:** Modify `web/js/panels/cad.js`

**Interfaces:** Consumes T4; Produces gönderim gövdesinde `twoD: {z0, z1} | null` (SI).

- [ ] `tunnelDialog`: 'Boyut' seçimi 3B / 2B (XY). 2B'de: 'Dilim kalınlığı' (varsayılan xy en büyük boyutun %5'i),
  paylar "veter (x boyu) katı" etiketli, varsayılan 10/20/10; üst/alt pay gizli; ground/symmetry kalır.
  `addTunnel` hatası toast olarak gösterilir, pencere açık kalır.
- [ ] `featureProps` (sk_extrude): taslak normali ±z ise '2B akış alanı' anahtarı → `setTwoD`; açıkken 'Dilim
  kalınlığı' (`d`) gösterilir, Yön ve eğim gizlenir.
- [ ] `drawResult` → `drawSteps({…, twoD: isTwoD(m)})`. `writeSingle` gövdesine `twoD: isTwoD(m) ? {z0: mn[2]·uf,
  z1: mx[2]·uf} : null` (me.bounds; uf mm'de 0.001). Çok bölgeli dışa aktarım değişmez (sunucu kaydı siler).
- [ ] Tarayıcı: NACA → Akış alanı 2B → Mesh'e gönder; şerit "· 2B"; ağ isteğinde `twoD` var. Konsol temiz.

### Task 6: Sunucu — 2B kaydı, arka plan kutusu, extrudeMeshDict, empty adımı

**Files:** Create `server/mesh2d.py`, `server/ext_mesh2d.py`, `tests/test_mesh2d.py`; Modify `server/app.py`
(`api_cad_export`, `api_cad_export_regions`), `server/meshdiag.py` (`set_intent` birleştirir)

**Interfaces — Produces (`mesh2d.py`, kısa ad `M2`):**
- `get_record(case) → {file, z0, z1} | None`, `set_record(case, file, z0, z1)`, `clear_record(case)` —
  `.myfoam/meshintent.json`'da `twoD` anahtarı (öbür anahtarlar korunur).
- `status(case) → {record, active, dicts}`: `active` = kayıt var ve `constant/triSurface/<file>` var; `dicts` =
  blockMeshDict sınırında `back` ve `front` var ve `system/extrudeMeshDict` var.
- `setup(case, h0=None) → {mn, mx, cells, thickness, h0}`: kayıt + yüzey sınırları; xy %2 pay; z `[z0+T/4, z1−T/4]`;
  `h0` yoksa `max(Lxy/40, sqrt(Axy/20000))` (2 anlamlı hane); hücre `ceil(span/h0)`, z'de `max(1, round(T/2/h0))`;
  `templates.block_mesh_box` ile blockMeshDict (xmin…ymax `background` wall, zmin `back` patch, zmax `front`
  patch) ve extrudeMeshDict (`constructFrom patch; sourceCase "$FOAM_CASE"; sourcePatches (back); exposedPatchName
  front; extrudeModel linearNormal; nLayers 1; expansionRatio 1.0; linearNormalCoeffs {thickness T/2};
  mergeFaces false; mergeTol 0; flipNormals` T8'de doğrulanan değer); var olan dosyalar `CS.backup`.
- `fn_empty(case, spec, out)`: `constant/polyMesh/boundary`'de `front`, `back` tipini `empty` yapar (foamdict,
  yedekli; `inGroups` gerekiyorsa düzeltilir — T8 doğrular); biri yoksa `RuntimeError`.
- Rotalar (`ext_mesh2d.py`): `GET /api/mesh2d?case=` → `status`; `POST /api/mesh2d/setup {case, h0?}` → `setup`;
  `JM.register_fn('mesh2DEmpty', M2.fn_empty)`.
- `api_cad_export`: `body.twoD` sözlükse `set_record(c, fname, z0, z1)`, değilse `clear_record(c)`;
  `api_cad_export_regions`: `clear_record(c)`.

- [ ] **Test yaz** (`tests/test_mesh2d.py --unit`, düz betik `check()` biçimi, OpenFOAM gerektirmez; geçici vaka
  klasörü): kayıt yaz/oku/sil; `meshdiag.set_intent` sonrası kayıt duruyor; `status` dosya yokken `active` false;
  Python'la yazılmış dilim STL'i (0…1 × 0…0.5 × −0.05…0.05) + kayıt → `setup` blockMeshDict z aralığı
  `[−0.025, 0.025]`, yamalar `back`/`front`/`background`, extrudeMeshDict alanları; mm kaydı yoktur (SI gelir) ama
  `z0 ≥ z1` → hata; `fn_empty` örnek boundary dosyasında iki yamayı `empty` yapar, eksik yamada hata.
- [ ] Çalıştır: `py -3 tests\test_mesh2d.py --unit` → FAIL. Uygula. Çalıştır → geçer; `py -3 -m compileall -q server
  tests tools` → 0; `test-native.ps1 … tests\test_api_smoke.py` → geçer.

### Task 7: Mesh paneli — 2B kipli snappy sihirbazı ve *Mesh oluştur*

**Files:** Modify `web/js/panels/mesh.js`

**Interfaces:** Consumes T6 rotaları ve `mesh2DEmpty` adımı.

- [ ] `snappyWizard`: açılışta `GET mesh2d`; `active` ise '2B (XY, tek hücre kalınlık)' anahtarı (varsayılan açık) +
  başka yüzey varsa uyarı. 2B açıkken *Oluştur*: akış tipi `internal`; arka plan `POST mesh2d/setup` (normal kutu
  yazımı atlanır, "2B kipte arka plan her zaman yeniden yazılır, eskisi yedeklenir" notu); `front`/`back`
  bölgeleri `FAR_RE` gibi (seviye `(0 0)`, `patch`, katman yok); iz kutusu yok; `locate` sonucunun z'si
  `(z0+z1)/2` yapılır.
- [ ] `runBar` *Mesh oluştur*: `GET mesh2d` → `record && dicts` ise snappy'den (paralelde `reconstructParMesh`'ten)
  sonra `{app:'extrudeMesh'}`, `{fn:'mesh2DEmpty', name:'2B: front/back → empty'}`, sonra `checkMesh`;
  `record && !dicts` ise "2B kaydı var ama sözlükler 3B: 3B meshleniyor" bilgisi.
- [ ] Tarayıcı: T5'teki NACA vakasıyla sihirbaz 2B açılır, sözlükler yazılır (blockMeshDict `back`/`front`,
  extrudeMeshDict). Kısa mesh deneme sunucusunda çalıştırılır: özet "2B", konsol temiz. Ardından 3B bir model
  gönderilip anahtarın kaybolduğu görülür.

### Task 8: Uzun test — gerçek OpenFOAM ile 2B zinciri

**Files:** Create `tests/test_cad_2d.py`; Modify (gerekirse) `server/mesh2d.py` (`flipNormals`, empty biçimi)

- [ ] `test_cad_regions.py`'nin yardımcılarıyla (sunucu, `req`, `/api/run` + iş bekleme): boş vaka; node ile CAD
  çekirdeğinden 2B kanal + silindir (silindir r 0.05, kutu 1×0.4, `addTunnel` 2B iç akış ya da dış akış, T 0.02)
  STL'i → `/api/cad/export` (`twoD`); `mesh2d/setup`; sihirbazın yazdığı biçimde `template/dict snappy` (front/back
  `(0 0)`); iş: blockMesh → snappyHexMesh -overwrite → extrudeMesh → mesh2DEmpty → checkMesh.
- [ ] Beklenen: iş `done`; mesh özeti 2B (`is2D`); nokta z değerleri tam iki farklı değer; `front`/`back` `empty`;
  checkMesh logunda "Mesh OK"; sınır koşulları API'si (`boundary` paneli rolleri) `front`/`back`'i `empty` olarak
  verir ve alan dosyaları yazılınca ikisi `empty` tipindedir. Başarısızsa `flipNormals` / boundary biçimi düzeltilir, ledger'a `Ruling:`.
- [ ] Çalıştır: `powershell -ExecutionPolicy Bypass -File tools\test-native.ps1 -Sandbox $env:USERPROFILE\mf-sb\m2d -Port
  8812 tests\test_cad_2d.py` → geçer (dakikalar sürer, arka planda).

### Task 9: Çeviriler, belgeler, CI, son doğrulama

**Files:** Modify `web/js/i18n/*.json`, `tools/i18n/strings.json` + `work/` dosyaları, `CHANGELOG.md`, `README.md`,
`README.tr.md`, `docs/REFERANS.md`, `.github/workflows/tests.yml`, `CLAUDE.md` (süren iş satırı)

- [ ] i18n: `extract.py` → `work/batch_34.json` + `en_34.json` → `batches.py check/merge` → `ml.py split|check|merge`
  de/es/zh (`*_36`). Beklenen: dört dilde 0 sorun, eşit sayılar.
- [ ] CHANGELOG "Unreleased": *Ready CFD shapes* ve *2D cases from the CAD panel* maddeleri; README/README.tr CAD
  satırı; REFERANS CAD bölümü (şekiller tablosu, 2B yolu, `mesh2d` rotaları) + test listesi (`test_shapes.mjs`,
  `test_mesh2d.py --unit`, `test_cad_2d.py`); CI'a `node tests/cad/test_shapes.mjs` ve `py tests/test_mesh2d.py
  --unit`.
- [ ] Son doğrulama: `node --check` (geçici `web/package.json`), bütün `tests/cad/*.mjs`, `fuzz_kernel 300 7`,
  `compileall`, `test_mesh2d.py --unit`, `test_cad_2d.py` (T8 sonucu), tarayıcıda Türkçe ve İngilizce arayüz.
