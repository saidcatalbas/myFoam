# Ölçüm aracı, bölge gövdeleri, model parametreleri ve parametrik geometri (aşama 3) — uygulama planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** CAD'de ölçüm aracı; gövdeye rol (inceltme / MRF / gözenekli) verip mesh'te cellZone + MRF / fvOptions
girdisi; adlı model parametreleri ve ifadeler; Parametrik Çalışma'da *CAD parametresi* ile her değer için yeniden
üretilen geometri.

**Architecture:** Ölçüm, ifade / parametre ve dışa aktarma paketi yeni DOM'suz modüllerde (`web/js/cad/measure.js`,
`params.js`, `package.js`; node ile test edilir). Rol ve izleyen tünel `model.js`'te (değerlendirici izleyen tüneli
işçide uydurur). Vaka tarafında bölge sözlüklerini tek modül yazar (`server/cadzones.py` + `ext_cadzones.py`);
`locationInMesh` önerisi `server/locate.py`'ye taşınır; çalışma varyantının geometrisi `server/geomvariant.py`.
Çalışmanın geometrileri tarayıcıda ayrı bir işçide (`web/js/cad/genworker.js`) üretilip yüklenir.

**Tech Stack:** saf ES modülleri (node testleri), Python 3 stdlib + numpy, OpenFOAM v2606 (`topoSet`
`searchableSurfaceToCell` — runtime'da var, doğrulandı).

**Spec:** `docs/superpowers/specs/2026-12-19-cad-zones-params-measure-design.md`

## Global Constraints

- Yeni bağımlılık yok. Rolsüz gövde, ifadesiz alan, `follow`suz tünel içeren eski modeller aynen açılır, aynı
  `ev.key` ve aynı sonucu verir.
- Sözlüklere yazım `foamdict` ile, değişen dosya önce `CS.backup`; dosya yolları `CS.safe_join`; yüklenen dosya adları
  `mesh2d.NAME` kuralına uyar (düz ad, `.stl`).
- Bölge kaydı ve paket SI birimlerdedir (mm modelde ×0.001; açı, devir, Δp, ρ birimsiz çevrilmez).
- Rol yalnız bölmesiz modelde üst düzey gövdeye; bölgeli (CHT) vakada bölge gövdesi ve CAD parametresi yok.
- Girdi adları: `MRF_<ad>`, `porosity_<ad>`; topoSet dosyası `system/topoSetDict.cadZones`; kayıt
  `.myfoam/cadzones.json`.
- CAD parametresi en çok 50 geometri (`MAX_GEOMETRIES = 50`); CAD parametreli varyant her zaman yeniden meshlenir.
- Arayüz metinleri Türkçe, tek kalıp (parça birleştirme yok); çeviri `tools/i18n` (en_36…, ml _38…).
  `web/js/cad/*.js`, `tests/cad/*.mjs` yorumları Türkçe; Python yorumları İngilizce.
- Commit yalnız kullanıcı isteyince; iş `cad-simplify` dalında (adımlarda commit yok).

## Review Focus

1. **mm modeli:** MRF merkezi, gözenekli L, bölge STL'leri ve izleyen tünel SI'ye doğru çevrilmeli → T6 testi
   (mm model paketinde merkez = 0.001 × model değeri).
2. **Eski modeller:** rol / ifade / follow içermeyen modelde `applyParams` hiçbir şeyi değiştirmemeli, `ev.key`
   aynı kalmalı → T3 testi.
3. **`locationInMesh` bölge gövdesini katı saymamalı:** bölge STL'leri `locate` ve snappy yüzey listesinin dışında
   kalmalı → T7 testi (alanın ortasını kaplayan bölge silindiriyle öneri yine bulunur, `check` iç/dış hatası yok).
4. **Karma çalışma** (CAD parametresi × sınır koşulu, factorial): aynı CAD değerleri tek geometriyi paylaşmalı →
   T9 `--unit` testi (6 varyant, 3 geometri).
5. **Geri al:** parametre değişikliği tek geri alma adımı; ifadeler ve değerler birlikte geri gelir; `applyParams`
   girdiyi değiştirmez → T3 testi (saflık) + T5 tarayıcı denetimi.

---

### Task 1: Ölçüm çekirdeği (`measure.js`)

**Files:** Create `web/js/cad/measure.js`, `tests/cad/test_measure.mjs`

**Interfaces — Produces** (hepsi saf; uzunluklar modelin biriminde):
- `distance(a, b) → { d, dx, dy, dz }`
- `snapToVertex(me, tri, point, tol) → number[3]` (üçgenin `tol` içindeki en yakın köşesi, yoksa `point`)
- `nearestEdge(edges, point, tol) → edge | null` (`fillet.edgesOf` ögeleri; segment uzaklığı)
- `faceArea(me, tag) → { area, normal | null }` (normal yalnız yüz düzse)
- `faceAngle(n1, n2) → derece` (0–180)
- `bodyInfo(polys) → { min, max, size, volume, area }`
- `minGap(polysA, polysB) → { d, pa, pb } | { intersect: true }` (üçgen–üçgen en kısa uzaklık; ızgara ya da AABB
  ağacıyla budanır)

- [ ] **Test yaz** (`ck` biçimi, `test_shapes.mjs`'teki gibi):
  - `distance([0,0,0],[3,4,0]).d === 5`, `dx === 3`.
  - 1×2×3 kutu: `bodyInfo` hacim 6 ± 1e-9, alan 22, size `[1,2,3]`.
  - kutunun `xmax` yüzü: `faceArea` alanı 6, normal `[1,0,0]`; silindirin `side` yüzünde normal `null`.
  - iki dik yüz `faceAngle` 90; zıt normaller 180.
  - `nearestEdge`: kutu kenarının ortasına 0.01 uzaktaki nokta o kenarı verir, `length` 1 (ya da kenar uzunluğu).
  - `minGap`: x'te 0.5 aralıklı iki birim kutu → `d` 0.5 ± 1e-9, `pa[0]` 1, `pb[0]` 1.5; kesişen kutular →
    `intersect: true`; dokunan kutular → `d` 0.
  - süre: 48 segmentli iki küre (her biri ~4–5 bin üçgen) ve 100 bin üçgenlik iki gövde (yüksek `n`'li silindir /
    küre) için `minGap` < 1000 ms.
- [ ] **Çalıştır:** `node tests\cad\test_measure.mjs` → Expected: modül yok hatası (RED).
- [ ] **Uygula** `measure.js`.
- [ ] **Çalıştır:** aynı komut → Expected: hepsi `ok`, çıkış 0.

### Task 2: Ölçüm aracı — panel

**Files:** Modify `web/js/panels/cad.js`, `web/css/app.css`

**Interfaces — Consumes:** Task 1; `scene.v.addLines`, `addMarker`, `removeMarker`, `pickPoint`, `fillet.edgesOf`.
**Produces:** `ST.measure = { mode, picks, items: [{ id, kind, text, draw }] }` (oturumluk, modele yazılmaz).

- [ ] **Uygula:** araç çubuğunda *Ölç* düğmesi (kısayol `M`; sketcher ve kenar/yüz kipleri açıkken çalışmaz); açılınca
  kip seçici (Mesafe, Kenar, Yüz, Açı, Gövde, Boşluk) + sonuç listesi + *Temizle*; Esc kipten çıkar. Pick dinleyicisi
  `scene.pickMode`'u kullanır (var olan pick dinleyicisi `if (scene.pickMode) return` ile karışmaz). Her sonuç bir
  etiket (`addMarker`, metin = değer + birim) ve gerekiyorsa çizgi (`addLines`) çizer; *Temizle* ve panelden çıkış
  hepsini kaldırır. Mesafe köşeye yapışır (`snapToVertex`, tol = görünür model boyunun %1'i). Gövde / Boşluk
  kipleri tıklanan sahne kimliğinden düğümü bulur (`cad:<id>` ya da `cad:<bölme>~<gövde>`); `minGap` 20 bin
  üçgenden büyük gövde çiftinde işçide değil ana iş parçacığında çalışır ama önce "hesaplanıyor…" durumu gösterilir.
- [ ] **Tarayıcıda doğrula** (`myFoam-sandbox`, 8650; JS `location.reload()`): kutu + silindir modelinde her kip bir
  kez; mesafe etiketi ve dx/dy/dz; mm modelde birim "mm"; Esc ve *Temizle* etiketleri kaldırır; konsolda hata yok.
  Ekran görüntüsü al.

### Task 3: İfadeler ve parametreler (`params.js`)

**Files:** Create `web/js/cad/params.js`, `tests/cad/test_params.mjs`

**Interfaces — Produces:**
- Model alanları: `model.params = [{ name, expr, note }]`; düğümde `node.expr = { '<yol>': '<ifade>' }` (yol nokta
  ayrımlı, dizinler sayı: `params.r`, `tf.t.0`, `role.rpm`); taslak ölçüsünde `constraint.expr`.
- `parseExpr(text) → ast` (sayılar, ondalık virgül, `+ - * / ^`, tekli `-`, parantez, adlar, `pi`, tek bağımsız
  değişkenli `sqrt abs sin cos tan` (radyan); başka her şey Türkçe mesajlı `Error`). `Function`/`eval` kullanılmaz.
- `evalExpr(ast, scope: Map) → number`, `refsOf(ast) → Set<string>`
- `validName(name, model, except?) → string | null` (hata metni; `/^[A-Za-z_]\w*$/`, ayrılmış adlar `pi` ve
  fonksiyonlar, tekillik)
- `resolveParams(params) → { values: Map, errors: Map<name, msg> }` (döngü: "döngüsel tanım: A → B → A")
- `applyParams(model) → { model, errors: [{ nodeId, path | cid, msg }], conflicts: [{ sketchId, cid }] }` — **saf**
  (girdiyi kopyalar): her `node.expr` yolunu hesaplanan değere yazar; ifadeli taslak ölçülerini
  `constraints.setValue` ile sırayla uygular; çelişki varsa o taslak değişmez ve `conflicts`'e girer.
- `setExpr(model, nodeId, path, text)` (adsız düz sayıda ifadeyi siler, değeri yazar); `usages(model, name) →
  [{ nodeId, path } | { sketchId, cid }]`; `renameParam(model, from, to)` (ifadelerdeki adları da değiştirir);
  `unbindParam(model, name)` (kullanan ifadeleri o anki değere çevirir, parametreyi siler).

- [ ] **Test yaz:**
  - `evalExpr(parseExpr('2*pi*0,1'))` = 0.6283185307 ± 1e-12; `'2^3^2'` = 512 (sağdan birleşir); `'-2^2'` = -4.
  - `parseExpr('alert(1)')`, `'a.b'`, `'1;2'`, `'constructor'` (bilinmeyen ad olarak çözülür, `Function` yok) →
    hata ya da çözümde "bilinmeyen ad".
  - `resolveParams([{name:'D',expr:'0.1'},{name:'R',expr:'D/2'}]).values.get('R')` = 0.05; `A=B, B=A` → iki ad da
    `errors`'ta, mesaj "döngüsel".
  - silindir `r` → `node.expr['params.r'] = 'D/2'`, `D=0.2` → `applyParams` sonrası `params.r` 0.1, hacim
    π·0.01·h ± %1; girdi modeli değişmemiş (JSON karşılaştırması).
  - `tf.t.0 = 'L+0.1'` ile konum yazılır.
  - taslakta dikdörtgen genişlik ölçüsü `expr: 'W'`, `W=0.3` → çözülmüş genişlik 0.3; `W=0` → `conflicts` dolu,
    taslak eski hâlinde.
  - `renameParam(m,'D','Dia')` → `node.expr['params.r'] === 'Dia/2'`; `usages` iki kullanım listeler;
    `unbindParam` → `node.expr` boş, `params.r` son değer.
  - **Eski model:** `params`/`expr` içermeyen bir model (kutu − silindir boolean) `applyParams` sonrası JSON aynı ve
    `ev.key` aynı.
- [ ] **Çalıştır:** `node tests\cad\test_params.mjs` → RED (modül yok).
- [ ] **Uygula** `params.js`.
- [ ] **Çalıştır:** → hepsi `ok`.

### Task 4: Gövdeyi izleyen akış alanı

**Files:** Modify `web/js/cad/model.js`, `tests/cad/test_params.mjs`

**Interfaces — Produces:**
- `tunnelBox(bb, opts) → { lo, hi, regions }` (`addTunnel`'ın boyut kuralı buraya taşınır; `addTunnel` onu kullanır,
  hata metinleri aynı).
- `addTunnel` yeni tünele `follow: { ...opts' (mode, up, down, side, top, bottom, ground, symmetry, offset, twoD, T,
  gap) }` yazar (`polys` saklanmaz).
- Değerlendirici: `subtract` boolean'ın ilk çocuğu `follow`lu tünelse, öteki çocukların katılarının sınır kutusundan
  `tunnelBox` ile kutu uydurulur ve tünel düğümünün `params.size` / `tf.t` uydurulmuş bir kopyası aynı ilkel yoluyla
  çizilir (yüz etiketleri değişmez). Uydurulan boyut `ev.meta`'ya `fitted: { size, t }` olarak girer. Zemin
  kuralı (`flatBase`) izleyen tünelde de geçerlidir (hata düğüm hatası olur).
- `stopFollow(model, boolId, fitted)` → tünel o anki boyutta sabitlenir, `follow` silinir.

- [ ] **Test yaz** (`test_params.mjs`): kutu gövde + `addTunnel` (dış akış, up 3, down 6); gövdenin `size[0]`'ı
  ifadeyle 2 katına çıkınca sonuç sınır kutusunun x boyu `(1+3+6)·L` kuralıyla büyür; `follow`suz (elle kurulmuş)
  tünel aynı değişiklikte sabit kalır; 2B izleyen tünelde dilim kalınlığı T değişmez; `stopFollow` sonrası düğümde
  `follow` yok, boyut uydurulmuş boyut.
- [ ] **Çalıştır:** `node tests\cad\test_params.mjs` → yeni testler FAIL.
- [ ] **Uygula.** `node tests\cad\test_shapes.mjs`, `test_partition.mjs`, `test_workflow.mjs` da geçmeli (addTunnel
  davranışı aynı).
- [ ] **Çalıştır:** dört takım → hepsi `ok`.

### Task 5: Parametreler — panel ve taslak

**Files:** Modify `web/js/panels/cad.js`, `web/js/cad/sketcher.js`, `web/css/app.css`, `web/css/sketch.css`

**Interfaces — Consumes:** Task 3, Task 4.

- [ ] **Uygula:**
  - Panelde *Parametreler* bölümü: satır = ad, değer (ifade), açıklama, hesaplanan değer / hata; *Ekle*, sil,
    yeniden adlandır (`validName`; `renameParam`). Kullanılan parametre silinirken `usages` listelenir ve onay
    istenir (`unbindParam`).
  - `num(value, onChange, opt)` `opt.bind = { nodeId, path }` alır: kutuda ifade gösterilir, bağlıysa `.linked`
    işareti; ad içeren metin `setExpr` ile saklanır, düz sayı bağı koparır. `vec3` her bileşene `path.i` verir.
    Özellikler'deki bütün `numRow`/`vec3` çağrıları ve rol sayıları (Task 8) bağ alır.
  - Her model değişikliği `commit` içinde `applyParams` çağırır (tek geri alma adımı); `errors` ilgili alanları
    kırmızı yapar ve tabloda gösterilir, `conflicts` varsa değişiklik geri alınır ve uyarı verilir.
  - Sketcher: ölçü kutusu (`numIn`) ad içeren ifade kabul eder (`openSketcher`'a `scope` geçer); ölçüde `c.expr`
    saklanır, ölçü etiketinde ifade gösterilir.
  - İzleyen tünelin Özellikler'i: "Boyut (gövdeyi izliyor): …" (`ev.meta` `fitted`), *Gövdeyi izle* anahtarı
    (`stopFollow`).
- [ ] **Tarayıcıda doğrula:** `D` parametresi → silindir `r = D/2`; `D` değişince gövde ve izleyen tünel büyür;
  ctrl+z ifade ve değeri birlikte geri getirir; `D` yeniden adlandırılınca kutuda yeni ad; taslak ölçüsüne `W`
  yazılıp `W` değiştirilince taslak ve çekme güncellenir; `W = 0` uyarı verip geri alınır; konsolda hata yok.

### Task 6: Bölge gövdeleri — model ve dışa aktarma paketi

**Files:** Modify `web/js/cad/model.js`, `web/js/cad/workflow.js`; Create `web/js/cad/package.js`,
`tests/cad/test_zones.mjs`

**Interfaces — Produces:**
- `node.role = { kind: 'refine' | 'mrf' | 'porous', level, rpm, axis, origin, auto, dir, dp, U, L, model:
  'inertial' | 'viscous', aniso, rho }` (yalnız ilgili alanlar). `ROLE_DEFAULTS`: refine `{level: 2}`; mrf `{rpm:
  1000, level: 0, auto: true}`; porous `{dir: [1,0,0], dp: 100, U: 1, L: null (= gövde boyu), model: 'inertial',
  aniso: 1000, rho: 1.2, level: 0}`.
- `canHaveRole(model, id) → bool` (üst düzey, sketch değil, modelde görünür bölme yok); `setRole(model, id, role |
  null)`; `isZoneBody(n)`.
- `Evaluator.result(model)` ve `resultMemoFor` bölge gövdelerini almaz; `bodies()` alır ve her öğeye `zone: true`
  ekler; `isTwoD` bölge gövdelerini yok sayar; `addTunnel` seçimsiz çağrıda bölge gövdelerini çıkarmaz.
- `mrfAxis(model, ev, id) → { axis, origin }` (silindir / koni: dönüşümün yerel z'si ve konumu; `revolve`: onun
  ekseni; değilse `[0,0,1]` ve sınır kutusu merkezi). `role.auto === false` ise rol değerleri.
- `package.js`: `buildPackage(model, ev, { file }) → { file, stl, info: { nTriangles, nOpen, nNonManifold }, twoD:
  { z0, z1 } | null, zones: [{ name, file, stl, kind, level, mrf?: { omega, axis, origin, nonRotating: [...],
  rotating: [...] }, porous?: { dp, U, L, model, aniso, rho, e1, e3 } }], errors: [string], warnings: [string] }` — SI; ana yüzey
  `namedMesh(model, toMesh(ev.result(model)))`. Bölge adı `zoneName`: `word(node.name)`, ana yüzeyin bölge adlarıyla
  ya da dosya adıyla çakışırsa `_zone` eki, tekil. MRF yamaları: ana yüzeyin her bölgesi için üçgen merkezleri
  `pointInSolid(zonePolys, c)`; tamamı içeride → `rotating`, gerisi `nonRotating`. 2B modelde bölge katısı
  `intersect` ile dilim kutusuna (z0…z1) kırpılır. `omega = rpm·2π/60`; gözenekli `e1 = dir`, `e3` dir'e dik ilk
  eksen; `L` boşsa gövdenin `dir` doğrultusundaki boyu.
- `errors` (gönderimi durdurur): açık bölge gövdesi "bölge gövdesi kapalı değil: <ad>"; 2B'de z'de dilimden kısa
  "bölge gövdesi dilimi boydan boya kesmiyor: <ad>"; 2B'de eksen z değil "2B'de dönen bölgenin ekseni z olmalı:
  <ad>"; bölmeli modelde rol "bölme olan modelde bölge gövdesi kullanılamaz". Uyarı (`warnings`): kesişen bölge
  gövdeleri.
- `workflow.stepStates(info)`: `info.zones` (sayı) → geo metni `"${bodies} gövde · kapalı · +${zones} bölge"`
  (2B'de `"… · 2B · +${zones} bölge"`); `others` bölge dosyalarını ve `_2d` kopyalarını içermez (`info.zoneFiles`).

- [ ] **Test yaz** (`test_zones.mjs`):
  - kutu gövde + içinde silindir (rol mrf) + `addTunnel` seçimsiz: tünel yalnız kutuyu çıkarır; `result` hacmi =
    tünel − kutu (silindir dahil değil); `bodies` silindiri `zone: true` ile verir.
  - `canHaveRole`: boolean içindeki çocuk false; bölme olan modelde false.
  - `mrfAxis`: x ekseni çevresinde 90° döndürülmüş, (1,2,3)'e taşınmış silindir → axis `[0,-1,0]` ya da `[0,1,0]`
    (birim, işaret serbest), origin `[1,2,3]`.
  - `buildPackage`: `zones[0].kind === 'mrf'`, `omega` = 1000·2π/60; pervane (bölgenin tamamen içindeki kutu, yüzü
    `blade`) `rotating`'de, `walls` (kısmen içeride kanal) `nonRotating`'de; bölge STL'i tek `solid <ad>` ve kapalı.
  - **mm:** `unit: 'mm'` modelde silindir konumu (100,0,0) → `origin` `[0.1,0,0]`, gözenekli `L` SI.
  - ad çakışması: gövde adı `inlet` → bölge adı `inlet_zone`.
  - 2B: 2B tünel + z'de dilimden uzun silindir (rol refine) → bölge STL'inin z aralığı = dilim; kısa silindir →
    `errors`'ta "dilimi boydan boya kesmiyor".
  - açık bölge gövdesi (kapaksız boru) → `errors`; kesişen iki bölge gövdesi → `warnings`'te ikisinin adı.
  - `stepStates({bodies: 1, closed: true, zones: 1, …})` metni "1 gövde · kapalı · +1 bölge".
- [ ] **Çalıştır:** `node tests\cad\test_zones.mjs` → RED.
- [ ] **Uygula.**
- [ ] **Çalıştır:** `test_zones`, `test_shapes`, `test_partition`, `test_workflow`, `test_kernel` → hepsi `ok`.

### Task 7: Sunucu — bölge kaydı ve bölge sözlükleri (`cadzones.py`), `locate.py`

**Files:** Create `server/cadzones.py`, `server/ext_cadzones.py`, `server/locate.py`, `tests/test_cadzones.py`;
Modify `server/app.py`, `server/mesh2d.py`

**Interfaces — Produces:**
- `cadzones.check_package(pkg) → dict` (doğrulanmış paket; ad `mesh2d.NAME`, sayılar sonlu, `kind` bilinen, `level`
  0–10 tam sayı; `ValueError` Türkçe mesajla).
- `cadzones.porous_coeffs(dp, U, L, model, aniso, rho, nu) → { d: [3], f: [3] }` — Bölgeler panelindeki formül:
  `dk = dp/L/rho`; inertial `f = 2·dk/U²`, viscous `d = dk/(nu·U)`; akış yönü değeri, dik yönler × `aniso`
  (`zones.js` ~715–760 ile aynı vektör düzeni).
- `cadzones.apply_package(case, pkg) → { path, file, info, zones, notes }`: ana STL + `twoD` kaydı (`M2.set_record` /
  `clear_record`, bugünkü `api_cad_export` davranışı buraya taşınır), bölge STL'leri, kayıt, sonra `write_dicts`.
  Kayıttan düşen bölge STL'leri yedeklenip silinir.
- `cadzones.clear(case)`: kaydı boşaltır, bölge STL'lerini yedekleyip siler, `write_dicts` ile üretilmiş girdileri
  kaldırır. `api_cad_export_parts` ve çok bölgeli (CHT) CAD dışa aktarması bunu çağırır (`M2.clear_record` ile
  birlikte).
- `cadzones.load(case) → { model, zones: [...], generated: { geometry, regions, mrf, fvoptions } } | None`
- `cadzones.write_dicts(case) → notes`: kayda göre `snappyHexMeshDict` (varsa) geometri + `refinementRegions`
  (seviye > 0), `system/topoSetDict.cadZones` (mrf / porous bölgeler: `searchableSurfaceToCell` →
  `cellSet` → `setToCellZone`; kayıt boşsa dosya silinir), `constant/MRFProperties` `MRF_<ad>` (`cellZone, active
  yes, nonRotatingPatches (…), origin, axis, omega`), `fvOptions` (vakada hangisi varsa) `porosity_<ad>`
  (`explicitPorositySource`, `DarcyForchheimer`, `coordinateSystem e1 e3`); ν `study.viscosity_entry`'den, yoksa
  1.5e-5 + not. `generated` artık üretilmeyen adları siler, elle yazılmışlara dokunmaz. 2B kaydında `zr` varsa
  snappy geometrisi `<ad>_2d.stl`.
- `mesh2d.setup` bölge kaydındaki her bölge için `<ad>_2d.stl` yazar (z0→zr[0], z1→zr[1] doğrusal germe, kapalı);
  `mesh2d` kaydına `h0` eklenir.
- `locate.suggest(case, mode, files=None, pick=None) → { location, bounds, check }` (`api_locate` gövdesi,
  `_snappy_surfaces`, `_background_box`, `_slice2d` buraya taşınır; bölge dosyaları ve `_2d` kopyaları yüzey
  listesinden çıkarılır; `LocateError`). `app.py` rotaları ince kalır.
- Rotalar (`ext_cadzones.py`): `GET /api/cadzones?case` → `load` + `files`; `POST /api/cadzones/apply {case}` →
  `write_dicts`. `POST /api/cad/export` gövdesine `zones` eklenir → `apply_package`. `summary`'ye `cadzones: { files,
  zones: [{name, kind}], cellZones: bool, generated }`.
- İş adımı `{ fn: 'cadZonesCheck' }` (`ext_mesh2d._fn_empty` ile aynı imza): `constant/polyMesh/cellZones`'ta kayıttaki
  her cellZone'un hücre sayısı; 0 olan için günlüğe uyarı, adım başarısız olmaz.

- [ ] **Test yaz** (`tests/test_cadzones.py`, `check(cond, msg)` biçimi; `--unit` geçici vaka klasörüyle):
  - `porous_coeffs(100, 1, 0.1, 'inertial', 1000, 1.2, 1.5e-5)` → `f[0]` = 2·(100/0.1/1.2)/1 = 1666.67 ± 1e-6,
    `f[1]` = 1000·`f[0]`, `d` sıfır; viscous → `d[0]` = (1000/1.2)/(1.5e-5·1) ± 1e-6.
  - `check_package`: `"../x.stl"` ad, `level: 99`, `kind: 'foo'`, NaN merkez → `ValueError`.
  - snappy sözlüklü (şablondan) vaka + paket (refine + mrf + porous) → `snappyHexMeshDict`'te üç geometri,
    `refinementRegions` yalnız seviyesi > 0 olanlar; `topoSetDict.cadZones`'ta iki cellZoneSet; `MRFProperties`'te
    `MRF_rotor` (`omega` 104.72 ± 0.01, `nonRotatingPatches (walls)`); `fvOptions`'ta `porosity_filtre` (`f` yukarıdaki
    değer).
  - elle yazılmış `MRF_el` girdisi + rotor rolü kaldırılmış ikinci paket → `MRF_rotor` silindi, `MRF_el` duruyor,
    `rotor.stl` yedeklenip silindi; bölgesiz paket → `topoSetDict.cadZones` yok.
  - rotor yeniden adlandırılınca (`pervane`) eski adın bütün girdileri gider, yenisi yazılır.
  - `cadzones.clear` (ve sunucu kısmında `cad/export_parts`) sonrası kayıt yok, `MRF_rotor` yok, `MRF_el` duruyor.
  - kesişen iki bölge gövdesi paketi kabul edilir (uyarı tarayıcıda; sunucu reddetmez).
  - 2B kayıtlı vaka: `mesh2d.setup` sonrası `rotor_2d.stl` z aralığı = `zr`, kapalı; snappy geometrisi `_2d` dosyası.
  - **locate:** dış akış vakasında alanın ortasını kaplayan bölge silindiri varken `locate.suggest` nokta döndürür
    ve `check` hatasız; bölge dosyası `surfaces` listesinde yok.
  - Sunucu kısmı (`--unit` olmadan, gerçek OpenFOAM; `test-native.ps1`): kutu kanal + içinde silindir MRF bölgesi
    paketi `cad/export` ile → `template/dict` snappy (testte sihirbaz taklidi) → `cadzones/apply` → blockMesh,
    snappyHexMesh, `topoSet -dict system/topoSetDict.cadZones`, `cadZonesCheck`, checkMesh → `cellZones`'ta `rotor`
    hücre sayısı > 0, Mesh OK; 2B: 2B tünel + refine + mrf bölgesi → mesh2d setup + snappy + extrudeMesh +
    mesh2DEmpty + topoSet → cellZone > 0, z yalnız {z0, z1}.
- [ ] **Çalıştır:** `py -3 tests\test_cadzones.py --unit` → RED.
- [ ] **Uygula.** `py -3 tests\test_mesh2d.py --unit` ve `py -3 -m compileall -q server tests tools` de geçmeli.
- [ ] **Çalıştır:** `py -3 tests\test_cadzones.py --unit` → `ALL OK`; sonra
  `powershell -ExecutionPolicy Bypass -File tools\test-native.ps1 -Sandbox $env:USERPROFILE\mf-sb\cz -Port 8815 tests\test_cadzones.py`
  → `ALL OK`; `tests\test_mesh2d.py` (m2d, 8812) ve `tests\test_api_smoke.py` (a1, 8811) → geçer.

### Task 8: Bölge gövdeleri — panel, sihirbaz, Mesh / Çalıştır, Bölgeler

**Files:** Modify `web/js/panels/cad.js`, `web/js/panels/mesh.js`, `web/js/panels/run.js`,
`web/js/panels/zones.js`, `web/css/app.css`

**Interfaces — Consumes:** Task 6 (`buildPackage`, `setRole`, `mrfAxis`), Task 7 (rotalar, `summary.cadzones`).

- [ ] **Uygula:**
  - CAD Özellikler: *Rol* seçimi (`canHaveRole` değilse gizli) ve role göre alanlar (Task 5 bağlarıyla); MRF'de
    otomatik eksen / merkez gösterilir, elle değişince `auto: false`; "Dönen duvarlar: …" satırı (son paketin
    `rotating` listesi). Bölge gövdeleri yarı saydam (0.35) ve rol rengiyle çizilir; ağaçta rol simgesi.
  - `sendToMesh`/`writeSingle`: `buildPackage` (ana iş parçacığında, `ST.ev` önbelleğiyle); `errors` varsa toast ve
    dur; `cad/export` gövdesi `zones` içerir. Bölmeli model yolu (`regionExportFn`) rol varsa durur.
  - snappy sihirbazı: dosya listesi ve `locate` isteği `summary.cadzones.files` ve `_2d` kopyalarını içermez;
    `template/dict` snappy yazımından sonra `cadzones/apply` çağrılır (2B'de `mesh2d/setup`'tan sonra).
  - *Mesh oluştur* (mesh.js ~724) ve Çalıştır adımları (run.js ~30): `cadzones.cellZones` doğruysa
    reconstructParMesh / mesh2DEmpty'den sonra, checkMesh'ten önce `{ app: 'topoSet', args: ['-dict',
    'system/topoSetDict.cadZones'], name: 'topoSet (CAD bölgeleri)' }` + `{ fn: 'cadZonesCheck', name: 'CAD bölgeleri
    denetimi' }`; run.js'te `key: 'cz'`, `on: !meshOk`; "son zamandan sürdür" süzgeci bu ikisini de atlar.
  - Bölgeler paneli: `summary.cadzones.generated` adlarındaki MRF / fvOptions kartlarına "CAD'den" rozeti ve
    "Bu girdi CAD modelinden gelir; burada yapılan değişiklik bir sonraki *Mesh'e gönder*de CAD'deki değerle
    değişir." notu.
  - Seçili çözücü MRF / fvOptions okumuyorsa gönderimde uyarı (çözücü listesi `solverInfo()`'dan; MRF: simpleFoam,
    pimpleFoam, rhoSimpleFoam, rhoPimpleFoam ve fvOptions okuyan bütün çözücüler).
- [ ] **Tarayıcıda doğrula** (sandbox sunucusunu yeniden başlat: sunucu kodu değişti): kanal + pervane kutusu + MRF
  silindiri → *Mesh'e gönder* → sihirbaz → `MRFProperties` ve topoSet sözlüğü yazılmış; *Mesh oluştur* adım
  listesinde topoSet (CAD bölgeleri) var (isteği yakalayıp adım listesini oku, çalıştırma); Bölgeler panelinde
  "CAD'den" rozeti; rol kaldırılıp yeniden gönderilince girdiler gider. Ekran görüntüsü.

### Task 9: Parametrik Çalışma — CAD parametresi (sunucu)

**Files:** Modify `server/study.py`, `server/ext_study.py`; Create `server/geomvariant.py`, `tests/test_study_cad.py`

**Interfaces — Produces:**
- `KINDS` += `"cad"`; parametre `{ kind: 'cad', model, name, values }`; `normalise_param`: vaka CHT değil,
  `cad/<model>.json` var ve `model.params`'ta `name` var, `mesh_kind == 'snappy'`, 2B kaydı yoksa blockMeshDict tek
  hex blok; birden çok CAD parametresi aynı modelden (`"CAD parametreleri aynı modelden olmalı"`); `short` = `name`.
- `plan()`: CAD değer birleşimlerinden `st["geometries"] = [{ id: 'g01', values: { pid: v }, ready: False }]`
  (tekil, sıra kararlı), her varyanta `"geom"`; `len > MAX_GEOMETRIES (50)` → `StudyError`.
- `put_geometry(sdir, gid, pkg)`: `cadzones.check_package`, ana dosya adı taban vakanın gönderilen dosyasıyla aynı
  olmalı, yüz (bölge) adları taban yüzeyinkiyle aynı olmalı (yoksa "geometri yüz adları taban vakadan farklı:
  …"); dosyalar `<sdir>/geom/<gid>/` (STL'ler + `package.json`), `ready = True`. Rota `POST /api/study/geometry
  {study, gid, package}`. `api/study/run` hazır olmayan geometri varsa `StudyError("Geometri bekleniyor: g03, …")`.
- `geomvariant.apply(dst, st, gdir) → notes`: paketi `cadzones.apply_package` ile varyanta yazar; 2B kaydı varsa
  `mesh2d.setup(dst, h0=<taban kaydının h0>)`; değilse `fit_background(dst, old_bb, new_bb)` (taban ana STL sınır
  kutusundan yenisine eksen başına doğrusal eşleme; blockMeshDict köşeleri ve `snappyHexMeshDict` `type box`
  geometrilerinin `min/max`'ı taşınır; hücre boyu korunur, hücre sayısı `max(1, round(span/h))`); sonra
  `locate.suggest(dst, mode)` (`meshintent` mode) ile `locationInMesh` yazılır (`LocateError` → varyant hatası
  "mesh kurulamadı: …", çalışma sürer).
- `make_variant`: `v.geom` varsa `geomvariant.apply` ve `remesh = True`; `changes_mesh` CAD için True.
- `pipeline`: remesh'te snappy'den sonra 2B (`M2.status(case)` kayıt + sözlükler) → `extrudeMesh` + `mesh2DEmpty`;
  `cadzones.load(case)` cellZone'lu ise `topoSet -dict system/topoSetDict.cadZones` + `cadZonesCheck`.
- Varyant adı / etiketi parametre adını kullanır (`D_0.05`).

- [ ] **Test yaz** (`tests/test_study_cad.py`; `--unit` kısmı geçici vakalarla, OpenFOAM'suz):
  - CAD `D: [0.05, 0.1, 0.2]` × bc `U: [1, 2]` factorial → 6 varyant, 3 geometri; aynı `D`'li varyantların `geom`'u
    aynı.
  - 51 geometri → `StudyError` "50"; iki farklı modelden CAD parametresi → hata; CHT vakası → hata; bilinmeyen
    parametre adı → hata.
  - `fit_background`: [0,1]³ yüzey + [-1,3]×[-1,2]×[-1,2] kutu, h 0.1 → yüzey [0,2]×[0,1]×[0,1] olunca kutu x
    [-2,6], hücre x 80; `wakeBox` min/max aynı eşlemeyle.
  - `put_geometry` farklı yüz adlı paket → hata; doğru paket → `ready`; eksik geometriyle `run` → "Geometri
    bekleniyor".
  - `pipeline`: 2B kayıtlı + bölgeli varyant adımlarında sıra `snappyHexMesh, extrudeMesh, mesh2DEmpty, topoSet
    (-dict …cadZones), cadZonesCheck`.
  - Sunucu kısmı (gerçek OpenFOAM, `test-native.ps1`): kutu kanal içinde silindir (D parametresi) — üç paket önceden
    `node tests\cad\make_study_pkgs.mjs <çıkış>` ile üretilir (yeni yardımcı betik, `make_2d.mjs` gibi) → çalışma
    oluştur, üç geometriyi yükle, çalıştır (simpleFoam birkaç yineleme) → üç varyantta mesh OK, `locationInMesh`
    akışkanda, arka plan kutusu silindiri içeriyor, sonuç tablosunda `D_0.05…`; bir 2B varyantlı küçük çalışma.
- [ ] **Çalıştır:** `py -3 tests\test_study_cad.py --unit` → RED.
- [ ] **Uygula.** `py -3 tests\test_study.py --unit` de geçmeli.
- [ ] **Çalıştır:** `--unit` → `ALL OK`; `test-native.ps1 -Sandbox $env:USERPROFILE\mf-sb\sc -Port 8816
  tests\test_study_cad.py` → `ALL OK`.

### Task 10: Parametrik Çalışma — CAD parametresi (arayüz, geometri üretimi)

**Files:** Create `web/js/cad/genworker.js`; Modify `web/js/panels/study.js`

**Interfaces — Consumes:** Task 3 (`applyParams`), Task 6 (`buildPackage`), Task 9 (rotalar).
**Produces:** işçi isteği `{ id, model, imports: [[path, data]…], file }` → yanıt `{ id, pkg } | { id, error }`;
işçi her istekte modelin parametrelerini uygular, yeni `Evaluator` ile değerlendirir, `buildPackage` döndürür.

- [ ] **Uygula:**
  - Parametre türü listesine "CAD parametresi (geometri)"; seçilince model (`cad/list`) ve parametre (modelin
    `params`'ı, o anki değeriyle) seçimleri.
  - *Oluştur*dan sonra eksik her geometri için: modeli kopyala, parametre değerlerini `params`'a yaz, işçiye gönder,
    paketi `study/geometry`'ye yükle; ilerleme çubuğu ("Geometri 3 / 12"); `errors` ya da işçi hatası olan
    birleşim için üretim durur ve "D = 0.2: bölge gövdesi kapalı değil" gibi mesaj verilir. İçe aktarılan
    (`import`) düğümlerin verisi CAD panelinin önbelleğinden ya da `cad/import` okumasından işçiye geçer.
  - Hazır olmayan geometri varken *Çalıştır* kapalı, durum "geometri bekleniyor"; *Geometriyi yeniden üret* eksikleri
    üretir.
- [ ] **Tarayıcıda doğrula:** sandbox'ta kanal + silindir modeli, `D` parametresi, 3 değerli çalışma → üç geometri
  yüklenir, durum hazır; sayfa yenilenince *Geometriyi yeniden üret* yalnız eksikleri üretir; varyant çalıştırmayı
  başlat ve ilk varyantın adım listesini (iş kaydı) oku, sonra durdur. Konsolda hata yok.

### Task 11: Çeviriler, belgeler, CI, son doğrulama

**Files:** Modify `tools/i18n/*` (yeni `work/batch_36.json`, `work/en_36.json`, `work/ml/{de,es,zh}_src_38.json`,
`{de,es,zh}_38.json`…), `web/js/i18n/*.json`, `CHANGELOG.md`, `README.md`, `README.tr.md`, `docs/REFERANS.md`,
`CLAUDE.md`, `.github/workflows/tests.yml`

- [ ] `py -3 tools\i18n\extract.py` → eksik metinler `batch_36…` → `en_36…` (`batches.py check work/en_36.json` 0
  sorun) → `merge`; `ml.py split <dil> --size 400` → `check` 0 sorun → `merge` (de, es, zh).
- [ ] CHANGELOG (İngilizce, kullanıcı diliyle), README'ler (özellik listesi), REFERANS (yeni modüller, kayıt biçimi,
  test listesi: `test_measure`, `test_params`, `test_zones`, `test_cadzones`, `test_study_cad`), CLAUDE.md (aşama 3
  durumu, komut listesine yeni node takımları), `tests.yml`'e `test_measure.mjs`, `test_params.mjs`,
  `test_zones.mjs`, `test_cadzones.py --unit`, `test_study_cad.py --unit`.
- [ ] **Son doğrulama:** JS sözdizimi (geçici `web\package.json` `{"type":"module"}` + `node --check`
  `web\js\**\*.js` ve `tests\**\*.mjs`, sonra dosyayı sil); bütün `tests\cad\*.mjs` takımları + `fuzz_kernel.mjs 300 7`;
  `py -3 -m compileall -q server tests tools`; hızlı Python testleri (`test_foamdict_unit`, `test_results_diag_unit`,
  `test_study --unit`, `test_remote --unit`, `test_mesh2d --unit`, `test_cadzones --unit`, `test_study_cad --unit`);
  sandbox'ta `test_api_smoke`, `test_mesh2d`, `test_cad_2d`, `test_cadzones`, `test_study_cad`. Expected: hepsi
  geçer, çıkış 0.
