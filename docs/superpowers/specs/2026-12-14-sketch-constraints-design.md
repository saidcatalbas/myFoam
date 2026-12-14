# Taslakta ölçü ve geometrik kısıtlar — tasarım

Tarih: 2026-12-14 · Durum: kullanıcı onayladı (yaklaşım ve tasarım) · Kapsam: `web/js/cad/`, `web/js/panels/cad.js`

## Amaç ve neden

CAD panelinin 2B taslak düzenleyicisinde konumlar bugün elle sayıyla giriliyor; bir ölçüyü değiştirmek ona bağlı her
şeyi elle taşımayı gerektiriyor (`sketcher.js` başlığı: "Kısıt çözücü yoktur"). Kullanıcı, kısıt ve ölçü verip
taslağın kendini bunlara göre çözmesini istiyor. Amaç taslağı **parametrik** yapmak: bir ölçü değişince profil ve
ondan üretilen katı (çekme, döndürme, süpürme, loft) kendiliğinden güncellensin.

## Hedefler

- Geometrik kısıtlar: çakışık, noktayı eğriye (çizgi/yay/daire/eksen), yatay, dikey, paralel, dik, teğet, eşit
  (uzunluk ya da yarıçap), eşmerkezli, orta nokta, simetrik (bir çizgiye göre), sabitle.
- Ölçüler: uzaklık (nokta–nokta, nokta–çizgi), yatay uzaklık, dikey uzaklık, uzunluk, yarıçap, çap, iki çizgi arası açı.
  Ölçüler çizimde değeriyle gösterilir ve düzenlenir; değer alanı mevcut ifade sözdizimini kabul eder (`0.5/2`, `2*pi*0.1`).
- Orijin noktası ve x/y eksenleri seçilebilir sabit referanslardır (taslağı orijine bağlamak için).
- Sürüklerken ve sayısal düzenlemede kısıtlar korunur.
- Tanımlılık durumu: "Tam tanımlı" / "N serbestlik derecesi kaldı" / "Aşırı kısıtlı"; çelişen kısıtlar kırmızı, tam
  tanımlı varlıklar ayrı renkte.
- Taslakla çelişen ya da gereksiz bir ölçü eklenirse onu **referans ölçü** (yalnız gösterilen, sürmeyen) olarak
  eklemeyi önerir.
- Otomatik kısıt: çizerken yatay/dikey yakalama, dikdörtgen ve köşe yuvarlama ilgili kısıtları kendisi ekler; düzenleyici
  başlığındaki "Otomatik kısıt" anahtarıyla kapatılır (varsayılan açık).
- CAD panelinde taslak düğümünün özelliklerinde sürülen ölçüler listelenir; düzenleyiciyi açmadan değer değiştirilince
  taslak çözülür ve katılar güncellenir.

## Hedef dışı

- Eğri (spline) için yalnız nokta kısıtları (çakışık, sabitle, nokta ölçüleri); eğri teğetliği yok.
- Taslaklar arası değişken, adlandırılmış parametre, denklem yok. 3B kısıt yok.
- Ölçülerin parametrik çalışmaya (server/study.py) bağlanması yok (CAD çekirdeği tarayıcıda çalışıyor).
- Word kılavuzu bu işte güncellenmez (ayrı iş).

## Olmaması gerekenler (anti-hedefler)

- Kısıtsız taslaklar bugünkünden farklı davranmamalı: renk, sürükleme, düzenleme araçları aynen. Kısıt yoksa çözücü
  hiç çalışmaz.
- Eski modeller aynen açılmalı; varlık kimlikleri ve dolayısıyla yüz/yama adları (`cekme1_e3`) değişmemeli.
- Yeni bağımlılık yok (npm, WASM, CDN). Düzenleyici takılmamalı: tipik taslakta (≤ 100 varlık) sürükleme başına çözüm
  bir kareden kısa (< ~10 ms).

## Yaklaşımlar

1. **Kendi sayısal çözücümüz, saf JS (seçilen).** Yoğun matrisli, ağırlıklı en küçük normlu Gauss–Newton /
   Levenberg–Marquardt; serbestlik analizi QR ile. Taslaklar küçük, yoğun matris yeter. Projenin "bağımlılık yok"
   kuralına uyar, DOM'suz modül node ile test edilir.
2. FreeCAD planegcs ya da SolveSpace çözücüsünü WASM olarak gömmek: sağlam ama büyük üçüncü taraf ikili, LGPL/GPL
   lisansı ve "bağımlılık yok" kuralıyla çelişir. Reddedildi.
3. Yalnız yapıcı (kural tabanlı) çözüm: basit zincirlerde deterministik ama kapalı döngülerde (dikdörtgen + ölçüler)
   tıkanır; yine sayısal çözücü gerekir. Reddedildi.

Kullanıcı nasıl yapılacağını bana bıraktı; 1. yol benim seçimim.

## Veri modeli

Taslak düğümü `params` alanına iki alan eklenir (yoksa boş sayılır; eski taslaklar aynen çalışır):

```
constraints: [ { id: 'k1', type, refs: [...], value?, driving?, side?, pos? } ]
kseq: son kısıt numarası
```

- `refs` öğeleri: varlık `{ e: 'e3' }`; nokta `{ e: 'e3', k: 'a'|'b'|'s'|'e'|'c'|'p'|'pt<i>' }` (`handlesOf`
  anahtarlarıyla aynı); sabit referans `{ o: 'origin' | 'x' | 'y' }`.
- `value`: ölçünün değeri (uzunluk model biriminde, açı derece). `driving: false` → referans ölçü (çözücüye girmez,
  ölçülen değer gösterilir). `side`: oluşturulduğu andaki yön/işaret seçimi (ör. nokta–çizgi uzaklığında çizginin
  hangi tarafı, teğetlikte iç/dış, yatay uzaklıkta işaret) — çözüm dalının sıçramasını önler. `pos`: ölçü yazısının
  yeri, ölçülen geometrinin dayanak noktasına (çizgi / iki nokta ortası, merkez, kesişim) göre taslak biriminde
  kaydırma; geometri taşınınca yazı onunla gider (kullanıcı sürükleyebilir).
- Tipler: `coincident, onCurve, horizontal, vertical, parallel, perpendicular, tangent, equal, concentric, midpoint,
  symmetric, fix` ve ölçüler `distance, hdistance, vdistance, length, radius, diameter, angle`.
- `fix` sabitlenen konumu (`at`) saklar.

**Örtük çakışıklık:** bugünkü gibi, birleşme toleransı içinde üst üste düşen uçlar (çizgi `a/b`, yay `s/e`, nokta,
eğri noktaları; merkezler hariç) bağlı sayılır ve çözümde çakışıklık denklemi olarak girer. Açık `coincident`
kısıtı yalnızca örtük gruba girmeyen durumlar içindir (uç → merkez, uç → eğri noktası…); aynı örtük gruptaki iki
nokta arasındaki açık çakışıklık denklemi çift sayılmaz.

## Çözücü (`web/js/cad/constraints.js`, DOM'suz)

- Değişkenler: çizgi `ax ay bx by`, yay `cx cy r a0 a1` (açılar içeride radyan), daire `cx cy r`, nokta `x y`, eğri
  noktaları. Sisteme yalnızca bir kısıta bağlı varlıklar ve örtük çakışıklıkla bunlara bağlananlar girer; geri kalanlar
  dokunulmadan kalır.
- Artıklar uzunluk biriminde: açısal kısıtlar (paralel, dik, yatay/dikey olmayan açı) birim vektörlerle yazılıp
  taslak boyutuyla ölçeklenir. Yakınsama ölçütü taslak boyutuna göre bağıl (≈ 1e-10 · boyut).
- Adım: ağırlıklı en küçük normlu düzeltme, `dx = W⁻¹Jᵀ (J W⁻¹ Jᵀ + μI)⁻¹ (−r)`; μ uyarlanır. Eksik tanımlı
  taslakta geometri en az değişir. Sürüklenen nokta / sayısal düzenlenen varlık yüksek ağırlık alır, böylece fareyi ya da
  girilen değeri izler, gerisi uyum sağlar.
- Sonuç: `{ ok, ents, dof, status: 'ok'|'under'|'full'|'over', conflicts: [kısıt id], redundant: [kısıt id],
  fixedEnts: Set }`. Yakınsamazsa geometri değiştirilmez, artığı büyük kısıtlar `conflicts`'e girer.
- Serbestlik analizi: çözümde Jacobian'ın sıralı (sütun pivotlu) QR'ı → rank, DOF = n − rank, bağımlı (gereksiz)
  satırlar, sıfır uzayına izdüşümü ≈ 0 olan değişkenler "belirli"; bütün değişkenleri belirli varlık tam tanımlı.
  Çok büyük sistemlerde (n > ~600) analiz yapılmaz, durum "analiz edilmedi" olur.
- Yazma: yay açıları dereceye çevrilip `mod360` ile saklanır; süpürme yönü korunur.
- Dış API (önerilen): `solve(params, { weights, drag })`, `analyzeDof(params)`, `measure(params, c)`,
  `addConstraint(params, c)` (çelişki/gereksizlik denetimiyle), `dropRefsTo(params, ids)`, `constraintLabel(c)`.

## Düzenleyici (`sketcher.js`)

- Araç çubuğunda yeni grup: **Ölçü (D)** ve kısıt düğmeleri (Yatay H, Dikey V, Çakışık, Eğri üzerinde, Paralel,
  Dik, Teğet, Eşit E, Eşmerkezli, Orta nokta, Simetrik, Sabitle). Seçim uygunsa kısıt hemen uygulanır; değilse araç
  modunda varlık/nokta sırayla seçilir, ipucu satırı ne beklendiğini söyler.
- Ölçü aracı: tıklanan şeye göre çizgi → uzunluk, iki nokta → uzaklık (yazı yerleştirilirken fare konumuna göre hizalı /
  yatay / dikey), daire → çap, yay → yarıçap, nokta + çizgi → uzaklık, iki çizgi → açı. Yerleştirince değer kutusu
  açılır; Enter uygular, Esc ölçülen değeri bırakır. Çift tık var olan ölçüyü düzenler; yazı sürüklenebilir.
- Çizimde: ölçü okları ve değer; referans ölçü parantez içinde ve soluk; kısıt simgeleri varlıkların yanında (H, V,
  ∥, ⊥, T, =, ◎, M, S, sabitle). Simgenin üstüne gelmek ilgili varlıkları vurgular, tıklamak seçer, Delete siler.
  Başlıkta "Kısıtları göster" anahtarı.
- Renk: taslakta en az bir kısıt varsa tam tanımlı varlıklar ayrı renkte; çelişen kısıtlar ve varlıkları kırmızı.
  Kısıtsız taslakta bugünkü renkler.
- Durum satırına tanımlılık durumu eklenir; yan panele "Kısıtlar" bölümü (liste, değer düzenleme, silme; tek varlık
  seçiliyken o varlığın kısıtları).
- Sürükleme, sayısal düzenleme (`editEnt`), taşı/döndür/ayna (yerinde) sonrasında çözücü çalışır; düzenlenen
  varlıklar yüksek ağırlıklı (çözüm bulunamazsa davranış: aşağıda karar 3).
- Silme / kırpma: kaldırılan varlıklara ya da yeri değişen uçlara bağlı kısıtlar düşer. Kırpma ve bölmede tutulan
  parça yön kısıtlarını (yatay, dikey, paralel, dik, teğet, eğri üzerinde) korur; uzunluk ölçüsü düşer. Köşe yuvarlama
  ve pah: aşağıda karar 1. Köşe yuvarlama, otomatik kısıt açıkken yeni yay ile iki kenar arasına teğetlik ekler.
- Geri al / yinele kısıtları da kapsar (taslak JSON'unun parçası).

## CAD paneli (`panels/cad.js`)

`sketchProps` içinde "Ölçüler" bölümü: sürülen ölçüler etiketleri ve değer kutularıyla. Değer değişince taslak çözülür;
başarılıysa `params.ents` ve ölçü güncellenip model yeniden hesaplanır, başarısızsa uyarı verilir ve hiçbir şey
değişmez. Tanımlılık durumu da burada gösterilir.

## Testler, çeviri, belgeler

- `tests/cad/test_constraints.mjs`: her kısıt tipinin çözümü; ölçülü dikdörtgen DOF 0; yay ve teğetlik; ölçü
  değişince çekme hacminin beklenen değere gelmesi (model `Evaluator` ile); çelişki ve gereksizlik algılama; ağırlıklı
  sürükleme; kırpma/yuvarlama sonrası kısıt bakımı; eski taslak uyumluluğu; süre bütçesi. CI'a (`tests.yml`) ve
  `docs/REFERANS.md` test listesine eklenir.
- Arayüz metinleri Türkçe yazılır; `tools/i18n` akışıyla İngilizce, Almanca, İspanyolca, Çince çevrilir.
- `CHANGELOG.md`, `README.md`, `README.tr.md`, `docs/REFERANS.md` (CAD bölümündeki "kısıt çözücüsü yoktur"
  sınırlaması dahil) güncellenir.

## Gözden geçirme sonrası kararlar (benim kararım; kullanıcı değiştirebilir)

1. **Köşe yuvarlama ve pah ölçüleri atmaz ("sanal köşe").** Köşeye bağlı kısıt varsa eski köşe yerine yardımcı bir
   nokta varlığı eklenir; bu nokta iki kenarın (uzatılmış) doğrusu üzerinde tutulur (`onCurve`) ve köşedeki nokta
   başvuruları ona taşınır. Kısaltılan kenarın uzunluk ölçüsü, kenarın diğer ucu ile sanal köşe arasındaki uzaklık
   ölçüsüne çevrilir. Böylece yuvarlanmış dikdörtgenin genişlik/yüksekliği ölçülü kalır. Bu kenarlara bağlı eşit
   uzunluk kısıtları düşer. Kırpmada (bilinçli kısaltma) uzunluk ölçüsü düşer.
2. **Gereksiz ya da çelişen geometrik kısıt eklenmez.** Elle eklenen geometrik kısıt çelişiyorsa ya da yeni bir şey
   söylemiyorsa (iki yatay çizgiye paralel…) uyarıyla reddedilir; ölçüde referans ölçü önerilir. Otomatik kısıtlar
   aynı durumda sessizce atlanır. Böylece "Aşırı kısıtlı" durumu yalnızca sağlanamayan kısıtlardan ya da sonradan
   bağımlı hâle gelenlerden doğar.
3. **Mevcut sayı alanları ölçüyü izler.** Yan paneldeki uzunluk / yarıçap / çap alanı, aynı büyüklüğü süren bir ölçü
   varsa o ölçünün değerini değiştirir (taslak yeniden çözülür). Sabitlenmiş noktanın koordinatı değiştirilemez (uyarı).
   Diğer sayısal düzenlemeler ve taşı/döndür/ayna, düzenlenen varlık ağır tutularak çözülür; çözüm bulunamazsa
   değişiklik geri alınır ve hangi kısıtların engellediği söylenir. Sürüklemede son geçerli konum kalır.

## Uygulayıcıya bırakılanlar

Simge çizimleri, kısıt simgelerinin yerleşimi, μ/ağırlık değerleri, ölçü yazısı yerleşim kuralları, otomatik kısıtın
hangi yakalamalarda devreye gireceğinin ayrıntısı (en az: yatay/dikey çizim, dikdörtgen, köşe yuvarlama teğetliği,
merkeze yakalanan uç için çakışık), CHANGELOG başlığı (sürüm numarası yayın sırasında verilir).
