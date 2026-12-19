# CAD 3. aşama: ölçüm aracı, bölge gövdeleri, model parametreleri ve parametrik geometri — tasarım

Tarih: 2026-12-19. Durum: kullanıcı onayladı ("Evet, yaz"). Önceki aşamalar: `2026-12-19-cad-simplify-design.md`
(1: sadeleştirme) ve `2026-12-19-cad-shapes-2d-design.md` (2: hazır şekiller + 2B). Aynı dalda (`cad-simplify`)
yürür; commit/push yalnız kullanıcı isteyince.

## Amaç ve neden

Kullanıcının isteği: myFoam bir OpenFOAM simülasyonu için başka hiçbir araca gerek duymadan çalışmalı; CAD sade
kalmalı. Üç eksik kaldı:

- **Bölge gövdeleri.** Bölgeler panelinde MRF (devir, eksen, merkez) ve gözenekli bölge (basınç düşüşünden d / f)
  yazılabiliyor, ama bunlar mesh'te bir cellZone ister. CAD'de bir gövdeye "bu bir bölge" demenin yolu yok: snappy
  sihirbazı her yüzeyi duvar yapar. Bugün cellZone ancak topoSet ile elle (kutu, silindir…) kurulur; pervaneyi saran
  silindiri ya da filtre bloğunu CAD'de çizen kullanıcı onu meshe bölge olarak taşıyamaz. Yerel inceltme için de
  CAD gövdesi kullanılamaz (yalnız sihirbazın iz kutusu var).
- **Parametrik geometri.** Parametrik Çalışma sınır koşulu, viskozite, sözlük girdisi, mesh çarpanı ve CHT gücünü
  değiştirir; geometriyi değiştiremez. "Silindir çapı 5 değer", "kanat hücum açısı 0…12°" gibi çalışmalar için CAD
  sayılarının adlı parametrelere bağlanması ve çalışmanın her değer için geometriyi yeniden üretmesi gerekir.
- **Ölçme.** CAD'de yalnız toplam hacim / alan özeti ve bölgelerin en dar yeri var; iki nokta arası mesafe, yüz
  alanı, açı, gövdeler arası boşluk (mesh için önemli) ölçülemiyor.

Başarı:

1. Kullanıcı bir pervanenin çevresine silindir koyar, *Rol: Dönen bölge (MRF)*, 1500 devir/dk der, *Mesh'e gönder*
   → sihirbaz → *Mesh oluştur*: mesh'te silindirin içindeki hücreler `rotor` cellZone'u olur, `constant/MRFProperties`
   doğru eksen / merkez / ω ile yazılmıştır; çözücü doğrudan çalışır.
2. Kullanıcı CAD'de `D = 0.1` parametresi tanımlar, silindir yarıçapına `D/2` yazar; Parametrik Çalışma'da *CAD
   parametresi D: 0.05, 0.1, 0.2* seçer; her varyant kendi geometrisiyle meshlenip çözülür ve sonuçlar
   karşılaştırılır. Akış alanı her varyantta gövdeyi izler.
3. *Ölç* ile iki noktaya tıklayınca mesafe (ve dx, dy, dz) 3B görünümde etiket olarak çıkar.

## Hedefler

### A. Ölçüm aracı (CAD paneli)

Araç çubuğunda **Ölç** düğmesi (kısayol `M`); açıkken bir kip seçilir, sonuçlar 3B görünümde etiket + çizgi olarak
kalır ve panelde bir listede görünür; *Temizle* hepsini siler, Esc kipten çıkar. Kipler:

| Kip | Tıklama | Sonuç |
|---|---|---|
| Mesafe | iki nokta (yüzeyde; köşeye yakınsa köşeye yapışır) | uzunluk, dx dy dz |
| Kenar | bir kenar (radyus kenar seçimiyle aynı yakalama) | kenar uzunluğu (zincir değil, tek kenar) |
| Yüz | bir yüz (adlandırmadaki yüz seçimiyle aynı) | alan; düzlemse normal |
| Açı | iki düz yüz | yüzler arası açı (normaller arası, 0–180°) |
| Gövde | bir gövde | sınır kutusu (min, maks, boyut), hacim, yüzey alanı |
| Boşluk | iki gövde | aralarındaki en kısa mesafe ve iki uç nokta (çizgi çizilir); kesişiyorlarsa "kesişiyor" |

Değerler model biriminde gösterilir (mm modelde mm). Ölçümler modele kaydedilmez (oturumluk). Boşluk hesabı büyük
gövdede ana iş parçacığını kilitlememeli (ızgara hızlandırma ya da CAD worker; 100 bin üçgenlik iki gövdede < 1 s).

### B. Bölge gövdeleri

Üst düzey bir gövdenin Özellikler'inde **Rol** seçimi: *Akış gövdesi* (varsayılan, bugünkü davranış), *İnceltme
bölgesi*, *Dönen bölge (MRF)*, *Gözenekli bölge*. Rol yalnız üst düzey, bölme (partition) olmayan modeldeki gövdelere
verilir; bir işlemin (boolean) içindeki gövdeye verilemez.

Rolü olan gövde (bundan sonra *bölge gövdesi*):

- Akış alanından **çıkarılmaz** ve ana STL'e girmez: *Akış alanı…* (seçimsiz "hepsi") onları almaz, ana dışa
  aktarma (ev.result) onları atlar, Adımlar şeridi gövde sayısına katmaz ("2 gövde · kapalı · +1 bölge" gibi ayrı
  sayar), `isTwoD` onları yok sayar.
- 3B görünümde yarı saydam ve rolüne göre renkli çizilir; ağaçta rol simgesiyle görünür.
- Kapalı olmalıdır; açık bölge gövdesi dışa aktarımda hata verir ("bölge gövdesi kapalı değil").
- Ayrı bir STL olarak yazılır: `constant/triSurface/<gövde adı>.stl` (ad OpenFOAM sözcüğü; ana modelin adıyla ya da
  yüz adlarıyla çakışırsa `_zone` eki).

Rol parametreleri (Özellikler'de, rol seçilince açılır):

- **İnceltme bölgesi:** *Seviye* (tam sayı ≥ 1, varsayılan 2; sihirbaz, bölgenin seviyesi yüzey seviyesinin üst
  değerinden düşükse onu yüzey seviyesine çıkarmaz, olduğu gibi yazar).
- **Dönen bölge (MRF):** *Devir (dev/dk)* (varsayılan 1000), *Eksen* ve *Merkez*. Gövde silindir ya da koni
  ilkeliyse eksen ve merkez dönüşümünden **otomatik** gelir (yerel z ekseni, merkez = konum); *Döndürme* özelliğiyle
  yapılmışsa onun ekseni; değilse varsayılan z ekseni ve sınır kutusu merkezi. Otomatik değer gösterilir, kullanıcı
  elle değiştirebilir (elle girilince otomatik kapanır). Ayrıca *Seviye* (bölgenin **içinde** inceltme; varsayılan
  0 = ek inceltme yok).
  **Duran duvarlar** (`nonRotatingPatches`) dışa aktarımda otomatik bulunur: ana yüzeyin her adlı bölgesi (yama)
  için üçgen merkezleri bölge gövdesinin içinde mi diye bakılır; **tamamı içeride** olan yamalar döner (pervane),
  geri kalan bütün yamalar (kısmen içeride olan kanal duvarı, mil, dış yüzeyler) duran listesine yazılır. Özellikler'de
  "Dönen duvarlar: …" satırı olarak gösterilir (Kararlarım'a bkz.).
- **Gözenekli bölge:** *Akış yönü* (varsayılan +x), *Basınç düşüşü Δp [Pa]*, *Hız U [m/s]*, *Kalınlık L*
  (varsayılan: gövdenin akış yönündeki boyu), *Model* (atalet ağırlıklı / viskoz ağırlıklı), *Dik yönlerde direnç
  katı* (varsayılan 1000), *Akışkan yoğunluğu ρ [kg/m³]* (varsayılan 1.2; Bölgeler panelinin sorduğu gibi:
  sıkıştırılamaz vakada ρ yoktur ve sunucunun akış başvurusundaki ρ = 1 yer tutucudur, kullanılmaz). Kayıt girdileri
  (Δp, U, L, model, kat, ρ, yön) saklar, d / f'yi değil; d / f **sözlükler yazılırken** sunucuda, Bölgeler
  panelindeki hesapla **aynı** formülden ve vakanın ν değerinden (yoksa 1.5e-5, notla) hesaplanır. Formül sunucuya
  taşınır; Bölgeler paneli de aynı sonucu verir (test iki tarafı aynı girdiyle karşılaştırır). Ayrıca *Seviye*
  (MRF'deki gibi, varsayılan 0).

Mesh'e giden yol:

1. *Mesh'e gönder* ana STL'le birlikte bölge STL'lerini ve bölge listesini gönderir; sunucu listeyi vakaya kaydeder
   (`.myfoam/cadzones.json`: model adı, her bölge için ad, dosya, rol, seviye, MRF {ω rad/s, eksen, merkez, duran
   yamalar}, gözenekli {Δp, U, L, model, kat, ρ, e1, e3}; SI birimlerde) ve **bölge sözlüklerini** hemen yazar
   (aşağıda). Bölge gövdesi olmayan bir gönderim (ya da 3B / çok bölgeli dışa aktarma) kaydı boşaltır; kayıttan
   düşen bölge STL'leri yedeklenip kaldırılır.
2. **Bölge sözlükleri** tek bir sunucu modülünde yazılır (`server/cadzones.py`); onu gönderim, snappy sihirbazı
   (sözlüğü baştan kurduktan sonra) ve Parametrik Çalışma varyantları çağırır. Kayıttaki her bölge için:
   - `snappyHexMeshDict` varsa geometriye bölge STL'i eklenir; seviyesi > 0 ise `refinementRegions`'a
     `mode inside; levels ((1E15 <seviye>))` yazılır (yüzey olarak eklenmez: duvar ya da arayüz yaması üretmez).
     Sözlük yoksa bu kısım sihirbaz çalışınca yazılır.
   - MRF ve gözenekli bölgeler için `system/topoSetDict.cadZones`: her bölge için `searchableSurfaceToCell`
     (STL'in içindeki hücreler) → cellSet → `setToCellZone` ile adı bölge adı olan cellZone.
   - MRF için `constant/MRFProperties`'e `MRF_<ad>` (ω, eksen, merkez, `nonRotatingPatches`), gözenekli için
     `fvOptions`'a (vakada hangisi varsa `system/` ya da `constant/`) `porosity_<ad>` `explicitPorositySource`
     girdisi (Bölgeler panelinin yazdığıyla aynı biçim ve adlar).
   - Değişen dosya önce yedeklenir. **Kayıt, yazdığı girdilerin adlarını tutar** (geometri, refinementRegions,
     MRF, fvOptions girdileri): bir sonraki yazımda artık üretilmeyen (rolü kaldırılmış, yeniden adlandırılmış ya da
     rolü değişmiş bölgenin) girdileri silinir; myFoam'un üretmediği (elle yazılmış) girdilere dokunulmaz. Kayıt
     boşalınca `topoSetDict.cadZones` de silinir.
   - Seçili çözücü MRF / fvOptions okumuyorsa uyarır, yine de yazar.
3. **CAD değerleri geçerlidir:** CAD'den gelen girdiler Bölgeler panelinde "CAD'den" işaretiyle görünür; orada
   yapılan değişiklik bir sonraki *Mesh'e gönder*de CAD'deki değerlerle değişir (panel bunu girdinin yanında yazar).
   Kalıcı değişiklik CAD'de rol değerinden yapılır.
4. *Mesh oluştur* (Mesh ve Çalıştır panelleri, Parametrik Çalışma varyantları) checkMesh'ten önce
   `topoSet -dict system/topoSetDict.cadZones` adımını ekler (paralelde reconstructParMesh'ten sonra; 2B'de
   `mesh2DEmpty`'den sonra). Adımdan sonra boş kalan cellZone (0 hücre) uyarı olarak bildirilir.
5. Sonuç: mesh'te bölge adlı cellZone'lar; Bölgeler panelinin *Bölge fiziği* sekmesi bunları ve yazılan MRF /
   gözenekli girdileri gösterir.

2B modelde bölge gövdeleri:

- Dışa aktarımda dilimle (z0 … z1) kesiştirilir (gövde z'de dilimden kısaysa hata: "bölge gövdesi dilimi boydan boya
  kesmiyor").
- İnceltme için mesh2d kurulumu, bölge STL'inin z'de uzatılmış **kapalı** bir kopyasını (`<ad>_2d.stl`, dilim kopyasıyla
  aynı uzatma) yazar ve snappy onu kullanır; cellZone'lar extrudeMesh'ten sonra topoSet ile asıl (dilimdeki) STL'den
  kurulur.
- MRF ekseni z olmalıdır (değilse hata).

### C. Model parametreleri ve parametrik geometri

**Parametre tablosu.** CAD panelinde *Parametreler* bölümü: satır başına ad (harfle başlayan OpenFOAM sözcüğü,
modelde tek), değer (sayı ya da başka parametrelere dayanan ifade), açıklama. Ekle / sil / yeniden adlandır
(yeniden adlandırma ifadeleri günceller). Kullanılmayan parametre silinebilir; kullanılan silinmek istenirse kullanan
yerler listelenip onay istenir (ifadeler o anki değerlerine döner).

**İfadeler.** Özellikler'deki her sayı girişi (ilkel / şekil / özellik parametreleri, konum / dönüş / ölçek, bölge
rolü sayıları) ve taslak ölçüleri bugünkü gibi sayı ve ifade (`0.5/2`, `2*pi*0.1`) kabul eder; artık ifade
parametre adları da içerebilir (`D/2`, `L + 0.1`). Parametre adı içeren ifade **saklanır** (düğümde alanın yolu →
ifade metni; taslak ölçüsünde ölçünün yanında), alan değeri ifadenin o anki sonucudur ve giriş kutusunda ifade
gösterilir (bağlı olduğunu belli eden bir işaretle). Kutuya düz sayı yazmak bağı koparır.

**Yeniden hesap.** Bir parametre (ya da ifade) değişince modeldeki bütün ifadeler yeniden hesaplanıp değerler yerine
yazılır, taslak ölçüsü değişen taslaklar kısıt çözücüsüyle yeniden çözülür, sonra model her zamanki gibi değerlendirilir
(değerlendirici ifadeleri görmez). Tek geri alma adımıdır. Hesaplanamayan ifade (bilinmeyen ad, döngü, sayı olmayan
sonuç) değeri değiştirmez, alanı kırmızı gösterir ve parametre tablosunda hatayı belirtir; çözücünün reddettiği
ölçü değişikliği (çelişki) bütün değişikliği geri alır ve bildirir.

**Akış alanı gövdeyi izler.** *Akış alanı…* ile oluşturulan yeni tüneller paylarını (giriş / çıkış / yan / üst / alt
katsayıları, zemin, zemin aralığı, simetri, iç akış payı, 2B dilim kalınlığı) düğümde saklar; boyutu ve konumu her
değerlendirmede, çıkarılan gövdelerin o anki sınır kutusundan `addTunnel` ile aynı kurala göre hesaplanır. Böylece
gövde parametreyle büyüdüğünde alan da büyür. Özellikler'de *Gövdeyi izle* açık / kapalı (kapatınca o anki boyutta
sabitlenir). Bu aşamadan önce oluşturulmuş tüneller sabit kalır.

**Parametrik Çalışma'da CAD parametresi.** Yeni parametre türü *CAD parametresi*: CAD modeli (vakanın `cad/`
klasöründeki, son gönderilen varsayılan) ve parametre adı seçilir, değerler bugünkü gibi girilir. Kurallar:

- Yalnız tek bölgeli vakalarda (CHT'de yok: "çok bölgeli vakada CAD parametresi henüz desteklenmiyor").
- Mesh'i olan, snappy ile meshlenmiş vaka gerekir (blockMeshDict tek hex blok kutu olmalı; değilse açık hata).
- Farklı geometri sayısı (CAD parametrelerinin değer birleşimleri) en çok 50.
- Çalışma oluşturulurken tarayıcı her geometri birleşimi için modeli kopyalar, parametreleri uygular, CAD worker'da
  değerlendirir ve *Mesh'e gönder* ile **aynı paketi** (ana STL, bölge STL'leri ve listesi, 2B kaydı) üretir; bir
  ilerleme çubuğu gösterir ve her paketi sunucuya yükler (varyant başına bir istek). Geometrisi hatalı bir birleşim
  (açık yüzey, değerlendirme hatası) çalışmayı oluşturmaz: hangi değerlerde bozulduğu söylenir.
- Yükleme bitmeden çalışma çalıştırılamaz (durum "geometri bekleniyor"); tarayıcı kapanıp yarıda kalırsa çalışma
  panelinde *Geometriyi yeniden üret* düğmesi eksikleri tamamlar.
- Sunucu her varyantta: yüzey dosyalarını değiştirir, bölge kaydını yazar, **arka plan kutusunu uydurur** (taban
  vakada kutunun ana STL'in sınır kutusuna göre konumu korunarak yeni sınır kutusuna eşlenir, hücre boyu aynı kalır,
  hücre sayıları yeniden hesaplanır), snappy sözlüğündeki kutu biçimli geometrileri (iz kutusu, kutu biçimli inceltme
  bölgeleri) aynı eşlemeyle taşır, `locationInMesh`'i sunucudaki konum bulucuyla yeniden bulur (vakanın akış tipiyle);
  2B'de 2B kaydını yazar ve mesh2d kurulumunu taban vakanın hücre boyuyla (`h0`, kayda eklenir) yeniden yapar. Sonra
  varyant yeniden meshlenir ve çözülür.
- Sunucu her varyantta bölge sözlüklerini (MRF, gözenekli, topoSet, inceltme bölgeleri) varyantın kendi bölge
  kaydından `cadzones.py` ile yeniden yazar (geometriye bağlı merkez, L, duran yamalar varyanta göre değişir).
- CAD parametresi olan her varyant yeniden meshlenir (parametre yalnız devir ya da Δp'yi sürse bile; geometri
  değişmediğini anlamaya çalışılmaz).
- Varyant boru hattı, mesh yeniden kurulduğunda 2B'de `extrudeMesh` + `mesh2DEmpty`, bölge kaydı varsa
  `topoSet -dict system/topoSetDict.cadZones` adımlarını içerir (bu, aşama 2'den kalan bir boşluğu da kapatır:
  bugün 2B vakada *mesh çarpanı* çalışması 3B dilim mesh'i üretir).
- Varyant adı ve sonuç tablosu parametre adını kullanır (`D_0.05`).

## Hedef olmayanlar

- Ölçümleri modele kaydetmek; ölçüye kısıt koymak (taslak kısıtları zaten var).
- snappy'nin yüzeye uyan (conforming) cellZone / faceZone'u ve AMI ile dönen mesh: bölge sınırı hücre merkezine göre
  (topoSet) belirlenir. MRF için yeterli; kayan mesh (AMI) ayrı bir iş.
- Isı kaynağı, momentum kaynağı gibi başka bölge fizikleri (Bölgeler panelinde elle kurulur).
- CHT (çok bölgeli) vakalarda bölge gövdesi ve CAD parametresi.
- Parametreye birim sistemi (değer modelin biriminde), parametreler arası koşullar / kısıtlar, optimizasyon döngüsü.
- Sunucuda CAD çekirdeği (geometri yalnız tarayıcıda üretilir).
- Word/PDF kılavuz güncellemesi.

## Kısıtlar

- Bağımlılık yok: sunucu stdlib + numpy, arayüz saf ES modülü.
- Sözlüklere yazım `foamdict` üzerinden, değişmeden önce yedek; riskli toplu işlemlerden önce anlık görüntü.
- Arayüz metinleri Türkçe, çeviriler en / de / es / zh; `web/js/cad/*.js` ve `tests/cad/*.mjs` yorumları Türkçe.
- Mevcut modeller ve vakalar aynen açılır ve aynı sonucu verir (rolsüz gövde, ifadesiz alan, izlemeyen tünel).
- Güvenlik: yüklenen dosya adları `set_record` ile aynı kurala uyar (yalnız `constant/triSurface` altında düz ad),
  yollar `safe_join` ile kurulur.

## Yaklaşımlar

**Bölgelerin cellZone olarak kurulması:**

1. *snappy refinementSurfaces + cellZone / faceZone* (yüzeye uyan sınır). Sınır pürüzsüz olur; ama 2B'de extrudeMesh
   cellZone'ları taşımaz, paralel / CHT etkileşimleri ve yüzeyin ayrıca yama ya da baffle üretmesi riskli.
2. *topoSet `searchableSurfaceToCell`, mesh'ten sonra* (seçildi). 3B, 2B ve paralelde aynı yol; snappy sözlüğüne
   yalnız inceltme bölgesi eklenir; Bölgeler panelinin zaten kullandığı yöntem. Bedeli: bölge sınırı hücre
   basamaklı (inceltme bunu küçültür).

**Parametrelerin modele bağlanması:**

1. *Değerlendirici ifadeleri her seferinde çözer.* Değerlendirici, worker ve önbellek anahtarları değişir.
2. *İfadeler değerlerin yanında saklanır, parametre değişince değerler yeniden yazılır* (seçildi). Değerlendirici,
   worker, dışa aktarma ve testler sayılarla çalışmaya devam eder; çalışma varyantları da aynı "uygula" fonksiyonunu
   kullanır.
3. *Yalnız seçilmiş "sürücü ölçüler"* (bir alanı parametre yap). Daha basit ama `D/2` gibi ilişkiler kurulamaz.

**Varyant geometrisi:**

1. *Tarayıcıda, çalışma oluşturulurken üretilip yüklenir* (seçildi; çekirdek yalnız tarayıcıda).
2. *Sunucuda node ile.* Windows paketinde node yok.

## Kararlarım (kullanıcının değil; gözden geçirilebilir)

- Bölge cellZone'u topoSet ile (yukarıda); inceltme `refinementRegions inside`.
- Rol yalnız üst düzey gövdelere; bölme olan modelde rol yok.
- MRF / gözenekli girdiler, topoSet ve inceltme bölgeleri tek sunucu modülünde (`cadzones.py`) yazılır; gönderim,
  sihirbaz ve çalışma varyantları onu çağırır. Adlar Bölgeler panelindekiyle aynı (`MRF_<ad>`, `porosity_<ad>`).
- CAD değerleri geçerlidir: Bölgeler panelinde CAD'den gelen girdide yapılan değişiklik sonraki gönderimde ezilir
  (panel bunu yazar). Kayıt ürettiği girdilerin adlarını tutar; artık üretilmeyenleri siler, elle yazılmışlara
  dokunmaz.
- Gözenekli d / f girdilerden yazım anında hesaplanır; ρ rol girdisidir (varsayılan 1.2), ν vakadan.
- MRF duran yamaları otomatik: tamamı bölge gövdesinin içinde olan yamalar döner, gerisi duran listesine girer.
  Yanlışsa kullanıcı Bölgeler panelinde düzeltir (sonraki gönderim yine otomatik değeri yazar; elle liste
  verilebilmesi sonraki bir iş).
- *Seviye* bütün rollerde bölgenin içinde inceltmedir; MRF / gözenekli için varsayılan 0 (yok), inceltme bölgesi
  için 2.
- CAD parametresi olan her varyant yeniden meshlenir.
- İfadeler saklanır, değerler yeniden yazılır; düz sayı yazmak bağı koparır.
- Yeni tüneller gövdeyi izler, eskiler sabit; *Gövdeyi izle* kapatılabilir.
- CAD parametresi tek bölgeli, snappy + tek blok kutu vakalarda; en çok 50 geometri.
- Arka plan kutusu ve kutu biçimli snappy geometrileri sınır kutusu eşlemesiyle taşınır; hücre boyu korunur.
- Ölçümler oturumluk.

## Hata ve sınır durumları

- Açık bölge gövdesi, 2B'de dilimi kesmeyen bölge gövdesi, 2B'de z ekseni olmayan MRF → dışa aktarma hatası, açık
  mesaj.
- Bölge gövdesi akış alanının dışında ya da tümüyle bir katı gövdenin içinde → topoSet boş küme üretir; *Mesh
  oluştur* sonrası adım bunu uyarı olarak bildirir (cellZone 0 hücre).
- İki bölge gövdesi kesişirse → dışa aktarmada uyarı (bir hücre tek cellZone'a girer; sonraki kazanır).
- Parametre adı bir fonksiyon / sabit adıyla (`pi`, `sin`…) çakışamaz.
- Varyant geometrisi taban vakanınkiyle aynı yüz adlarını vermiyorsa (ör. bir yüz kayboldu) → yüklemede hata.
- `locationInMesh` bir varyantta bulunamazsa → o varyant "mesh kurulamadı" olur, çalışma diğerleriyle sürer.

## Testler

- `tests/cad/test_measure.mjs`: mesafe / kenar / yüz alanı / açı / sınır kutusu / boşluk hesapları (bilinen kutu,
  silindir, iki kutu arası boşluk, kesişen gövdeler), boşluk hesabının süresi.
- `tests/cad/test_zones.mjs`: rol atama kuralları, bölge gövdelerinin akış alanına ve ana sonuca girmemesi, MRF
  otomatik eksen / merkez (döndürülmüş silindir, koni, döndürme), gözenekli d / f formülü (Bölgeler paneliyle aynı),
  2B kesiştirme, paket üretimi (ana STL + bölge STL'leri + liste).
- `tests/cad/test_params.mjs`: ifade ayrıştırma / döngü / bilinmeyen ad, yeniden adlandırma, değerlerin yeniden
  yazılması, taslak ölçüsü ifadesi ve çelişki geri alma, izleyen tünel (gövde büyüyünce alan büyür), eski tünelin
  sabit kalması.
- `tests/test_cadzones.py`: `--unit` kısmı (CI'da) kayıt doğrulama, yazılan sözlükler, d / f formülünün Bölgeler
  paneliyle aynı sonucu vermesi, rolü kaldırılan / yeniden adlandırılan bölgenin girdilerinin silinip elle yazılmış
  girdinin kalması; sunucu + gerçek OpenFOAM kısmı: kutu içinde silindir MRF bölgesi → blockMesh + snappy + topoSet
  → cellZone hücre sayısı > 0, MRFProperties; 2B bölgeli kısa bir zincir.
- `tests/test_study_cad.py` (sunucu + gerçek OpenFOAM): üç geometrili CAD parametresi çalışması (önceden üretilmiş
  paketlerle), kutu uydurma, `locationInMesh` yeniden bulma, 2B varyant boru hattı, sonuç tablosu.
- Hızlı olanlar CI'a; `docs/REFERANS.md` test listesi, CHANGELOG, README'ler güncellenir.

## Uygulayıcıya bırakılanlar

- Ölçüm etiketlerinin görünümü, köşeye yapışma yarıçapı, boşluk hesabının hızlandırma yöntemi.
- Parametre tablosunun düzeni ve bağlı alan işaretinin görünümü.
- Bölge gövdelerinin renkleri ve saydamlığı.
- Arayüz metinlerinin tam ifadesi (Türkçe, mevcut üslupta).
