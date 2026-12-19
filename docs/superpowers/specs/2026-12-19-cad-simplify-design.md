# CAD panelini sadeleştirme ve çizimden mesh'e yol — tasarım (aşama 1)

Tarih: 2026-12-19. Durum: kullanıcı onayladı ("Sırayla başla").

## Amaç ve neden

Kullanıcı isteği: "CAD, sketch ve geometri oluşturma kısmını geliştir… Bazı şeyler çok karmaşık duruyor. Bu tool tam
anlamıyla bir OpenFOAM simülasyonu için başka hiçbir araca gerek duymadan tek başına çalışabilir olmalı."

Bugün CAD panelinin üstünde, seçime bakmadan hep görünen yaklaşık 25 eşit ağırlıkta düğme var: temel şekiller,
taslak özellikleri, boolean, bölgeler, akış alanı, dizi, radyus, kopyala, sil ve eski "Nokta listesinden…". Çizimden
mesh'e giden yol (çiz → akış alanı → yüzleri adlandır → dışa aktar → Mesh paneli) hiçbir yerde gösterilmiyor. Taslak
düzenleyicide 27 etiketsiz simge var; kısıtlar ancak simgesi bilinirse bulunuyor.

Kabul edilen sıra (üç aşama, her biri ayrı tasarım + plan):

1. **Sadeleştirme (bu belge):** Ekle menüsü, seçime uyan işlemler, dört adımlı yol şeridi + "Mesh'e gönder", taslak
   araçlarının gruplanması ve seçime uyan kısıt düğmeleri.
2. Hazır CFD şekilleri (NACA profili, boru hattı, T bağlantı, venturi/lüle, kanatçıklı ısı alıcı; yüzleri adlandırılmış)
   ve taslaktan 2B vaka yolu (tek hücre kalınlığı, ön/arka `empty`).
3. CAD'de bölge gövdeleri (snappy inceltme bölgesi, MRF / gözenekli hücre bölgesi), adlandırılmış model parametreleri
   (Parametrik Çalışma bunları değiştirebilsin) ve ölçüm aracı.

STEP/IGES içe aktarma ayrı ve sonraya bırakılan bir proje. cfMesh'i Windows paketine ekleme işi bu üç aşamadan sonra.

## Hedefler

- Yeni kullanıcı panelde ilk bakışta tek bir "Ekle" düğmesi, seçtiği şeye uyan birkaç işlem ve dört adımlık bir yol
  görür; sıradaki adımı yol şeridi söyler.
- "Mesh'e gönder" tek tıkla STL'i `constant/triSurface`'e yazar (çok bölgeli modelde bölge dışa aktarımını yapar) ve
  snappyHexMesh adımını açar.
- Taslakta kısıtlar seçimden bulunabilir: iki çizgi seçilince "Paralel, Dik, Eşit…" düğmeleri adlarıyla görünür.

## Hedef olmayanlar / anti-hedefler

- Hiçbir özellik kaldırılmaz; hepsi ya Ekle menüsünde ya seçime uyan işlemlerde ya da satır menüsünde kalır.
- Eski model JSON'ları değişmeden açılır; modele yalnız isteğe bağlı `exported` alanı eklenir.
- Mesh paneline dokunulmaz (snappy sihirbazı CAD akış alanını zaten tanıyor: kapalı + inlet/outlet → iç akış).
- Yeni bağımlılık yok, sunucu değişmez.
- Anti-hedef: yol şeridi kullanıcıyı bloke etmez; yalnız durum gösterir ve kısayol verir.

## Yaklaşımlar

- **A — Mevcut paneli yeniden düzenlemek (seçildi):** düğme duvarı yerine Ekle menüsü + seçime uyan işlemler; panelin
  başına yol şeridi. Tüm mevcut işlevler aynı fonksiyonları çağırır, risk düşük.
- B — Ayrı bir "sihirbaz" paneli: iki ayrı yol karışıklık yaratır, aynı işlevler iki yerde bakım ister.
- C — 3B görünümün üstünde şerit (ribbon) araç çubuğu: sol panel dar, görünüm araç çubuğu zaten dolu.

## Tasarım

### Ekle menüsü

Model ağacı bölümünün başında tek "Ekle" düğmesi; iki sütunlu, başlıklı bir menü açar:

- **Temel şekil:** Kutu, Silindir, Küre, Koni, Simit, Boru, Dirsek, Kama.
- **Taslak (2B çizim):** XY (üstten), XZ (önden), YZ (yandan), bir gövde yüzünün düzleminde…
- **Taslaktan katı:** Çek, Döndürerek, Süpür, Loft (taslak yoksa pasif).
- **İçe aktar:** triSurface'teki bir yüzey (STL/OBJ/VTK)…, nokta listesinden profil çek / döndür (eski yöntem).

`ui.js` `menu()` başlık öğesini (`{ header }`) ve iki sütun seçeneğini kazanır.

### Seçime uyan işlemler

Ekle'nin yanında yalnız seçime uyan işlemler görünür (koşullar bugünkü işlev korumalarının aynısı; uymayan işlem
gösterilmez):

| Seçim | İşlemler |
|---|---|
| hiçbir şey | "Bir gövde ya da taslak seçin" notu |
| 1 taslak | Çek, Döndürerek, Düzenle, Sil |
| 2 taslak | Süpür (ilk profil, ikinci yol), Loft, Sil |
| ≥ 3 taslak | Loft, Sil |
| 1 gövde | Radyus / Pah, Dizi, Akış alanı…, Kopyala, Sil (+ üst düzey "Çıkar" ise Bölgelere ayır…) |
| ≥ 2 gövde (aynı düzey) | Birleştir, Çıkar, Kesiştir, Bölgelere ayır…, Akış alanı…, Kopyala, Sil |
| bölme düğümü içeren seçim | Bölgelere ayır… (bölme + yeni gövdeler), Sil |
| taslak + gövde karışık | Kopyala, Sil |

Kural mantığı DOM'suz `web/js/cad/workflow.js` `selectionActions(model, sel)` içinde, node'da test edilir.

### Yol şeridi ("Adımlar" bölümü)

Panelin başında, dört satırlık açılır kapanır bölüm. Her satır: durum simgesi, adım adı, tek satırlık durum metni, bir
kısayol düğmesi.

| Adım | Durum kuralı | Düğme |
|---|---|---|
| ① Geometri | gövde yok → yapılacak; sonuç açık → uyarı (açık / manifold-dışı kenar sayısı); değilse tamam ("N gövde · kapalı") | Ekle |
| ② Akış alanı | çok bölgeli → tamam ("N bölge"); sonuçta inlet ve outlet yaması var → tamam ("akışkan hacmi modelde"); değilse isteğe bağlı ("gövdenin etrafındaki akış kutusunu mesh adımı kurar") | Akış alanı… |
| ③ Sınırlar | inlet + outlet var → tamam (yama listesi); çok bölgede giriş/çıkışı adsız akışkan → uyarı; değilse isteğe bağlı ("adsız yüzler duvar olur") | Yüz seçerek adlandır |
| ④ Mesh | gönderilmedi → yapılacak; model gönderimden sonra değişti ya da dosya triSurface'te yok → uyarı; değilse tamam ("<dosya>.stl gönderildi") + triSurface'teki başka yüzeyler "mesh'e girer" notu | Mesh'e gönder |

Durum mantığı `workflow.js` `stepStates(info)` içinde (DOM'suz, test edilir). "Akış alanı…" düğmesi seçim yoksa
görünür üst düzey gövdelerin hepsini çevreler.

**Mesh'e gönder:** tek bölgeli modelde bugünkü "triSurface'e kaydet" ile aynı yazımı yapar (açık yüzeyde onay ister),
çok bölgeli modelde "Çok bölgeli olarak dışa aktar"ı çalıştırır; başarılıysa Mesh panelinin snappyHexMesh sekmesine
geçer. Dışa aktarım modele `exported = { file, sig }` olarak kaydedilir; `sig = modelSig(model)` dışa aktarımı
etkilemeyen alanları (`exported`, taslak görünürlüğü) saymaz. Geri al / yinele `exported` alanını taşır (dışa aktarım
geri alınabilir bir işlem değildir).

### Taslak düzenleyici

- Sol araç çubuğu üç başlıklı gruba ayrılır: **Çizim**, **Düzenle**, **Kısıt** (ölçü dahil); seç, yardımcı yap ve sil
  yerinde kalır.
- Araç düğmesinin üstüne gelince hemen bir ipucu açılır: ad, kısayol ve aracın ilk adım yönergesi (`HINTS`).
- Sağdaki **Seçim** bölümünde seçime uygulanabilen kısıtlar adlarıyla düğme olarak görünür ("Kısıt ekle: Paralel · Dik ·
  Eşit"). Uygunluk mantığı (`CONS_TOOLS`, `patMatch`, seçimden kısıt listesi) `sketcher.js`'ten DOM'suz
  `web/js/cad/constools.js`'e taşınır ve test edilir; araç kısayolları ve "önce seç, sonra araç" davranışı aynı kalır.

## Test

- `tests/cad/test_workflow.mjs` (yeni, CI'a eklenir): `selectionActions`, `stepStates`, `modelSig`,
  `applicableCons` / `consFromPicks`.
- Mevcut CAD takımları değişmeden geçmeli.
- Tarayıcıda (yalıtılmış sunucu): Ekle menüsü, seçime göre işlemler, yol şeridi durumları, "Mesh'e gönder" → snappy
  sekmesi, taslak ipuçları ve Seçim'deki kısıt düğmeleri.

## Kurucuya kalanlar

Düğme simgeleri, durum renkleri, menü yerleşimi ve metinlerin son biçimi; mevcut CSS değişkenleriyle uyumlu olmalı.
