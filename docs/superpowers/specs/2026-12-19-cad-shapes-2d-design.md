# CAD 2. aşama: hazır CFD şekilleri ve taslaktan 2B vaka — tasarım

Tarih: 2026-12-19. Durum: kullanıcı onayladı ("Evet, yaz"). Önceki aşama: `2026-12-19-cad-simplify-design.md`
(Ekle menüsü, seçime uyan işlemler, Adımlar şeridi); bu aşama onun üstüne kurulur ve aynı dalda (`cad-simplify`) yürür.

## Amaç ve neden

Kullanıcının isteği: myFoam bir OpenFOAM simülasyonu için başka hiçbir araca gerek duymadan çalışabilmeli; CAD /
taslak / geometri kısmı sade olmalı. CFD'de en sık kurulan geometriler (kanat profili, boru, T-bağlantı, venturi /
lüle, kanatçıklı soğutucu) bugün elle birkaç düğümle kuruluyor ve yüzleri adsız geliyor (dirsek bile tek "dirsek1"
yaması olarak çıkıyor). 2B vakalar (kanat profili, silindir çevresinde akış, basamaklı kanal) CFD öğreniminin ve
hızlı tasarımın temelidir; CAD'den 2B mesh'e giden bir yol yoktur.

Başarı: kullanıcı *Ekle → Hazır CFD şekilleri*nden bir şekil seçer, parametreleri girer, *Mesh'e gönder* ile
snappyHexMesh'e geçer; yüz adları (inlet, outlet, wall…) hazırdır. 2B için aynı akış: şekli ya da taslağı 2B akış
alanına çevirir, *Mesh'e gönder*, *Mesh oluştur* → tek hücre kalınlığında, ön/arka yüzleri `empty` bir 2B mesh.

## Hedefler

1. Beş yeni parametrik şekil türü, her biri ağaçta **tek düğüm**, parametreleri Özellikler bölümünde düzenlenir,
   yüzleri oluşturulduğu anda adlıdır:
   - **NACA 4 haneli kanat profili** (`naca`)
   - **Düz boru akış hacmi** (`pipe`)
   - **T-bağlantı** (`tee`)
   - **Venturi / lüle** (`venturi`)
   - **Kanatçıklı soğutucu** (`heatsink`)
2. Var olan **Dirsek** (`bend`) yeni oluşturulduğunda yüzleri `inlet` / `outlet` / `wall` adlı gelir.
3. **2B yol** (XY düzlemi, kalınlık z yönünde):
   - *Akış alanı…* penceresinde **2B** seçeneği: tünel z'de ince bir dilim olur, ön/arka yüzleri `front` / `back`.
   - Taslaktan çekmede **2B akış alanı** seçeneği: taslağın kapalı bölgesi dilim olur, kapaklar `front` / `back`.
   - *Mesh'e gönder* 2B bilgisini vakaya kaydeder; snappy sihirbazı 2B kipinde arka plan kutusunu dilimin içine
     kurar; *Mesh oluştur* snappy'den sonra `extrudeMesh` ile tek hücre kalınlığa indirir ve `front` / `back`
     yamalarını `empty` yapar.

## Hedef olmayanlar

- Eksenel simetrik (kama) 2B, NACA 5 haneli / 6 serisi, iğne (pin) kanatçıklar, eğri kanatçıklar.
- Çok bölgeli (CHT) 2B: 2B yalnız tek bölgeli modelde. Bölme düğümü olan modelde 2B seçenekleri kapalıdır.
- XY dışındaki düzlemlerde 2B (kalınlık her zaman z yönünde; OpenFOAM için yeterli).
- İç akış şekillerini uç uca birleştirmek (boru ∪ dirsek ∪ boru): her iç akış şekli kendi düz giriş / çıkış boylarını
  taşır (aşağıda dirseğe eklenen düz bölümler). *(Benim kararım: gözden geçirmede soruldu; birleşim dikişlerinin
  kapanmasını garanti etmek ayrı bir iş olurdu.)*
- cfMesh (`cartesian2DMesh`): Windows paketinde yok; cfMesh paketleme işi ayrı ve sonra.
- STEP içe aktarma (ayrı proje).

## Karşı-hedefler (teknik olarak çalışsa bile başarısızlık sayılır)

- Hazır şekil ağaca birden çok düğüm döker ya da parametresi (NACA kodu, kanatçık sayısı) oluşturulduktan sonra
  kaybolur.
- Hazır şeklin yüzleri tek bir yama olarak çıkar (adsız).
- 2B mesh'te z yönünde birden fazla hücre kalır ya da ön/arka yamalar `empty` değildir; kullanıcı bunu elle
  düzeltmek zorunda kalır.
- 2B seçeneği 3B modelleri bozar: 2B kaydı, sonradan 3B gönderilen modelde kalırsa sihirbaz yanlış kipe girer.

## Kısıtlar

- Bağımlılık eklenmez: arayüz saf ES modülü, sunucu stdlib + numpy.
- Geometri `web/js/cad/model.js` `prim()` içinde yerel koordinatlarda çokgen listesi olarak üretilir (etiket = yüz
  anahtarı); DOM'dan bağımsızdır, node testleriyle sınanır.
- Arayüz metinleri Türkçe yazılır; en/de/es/zh çevirileri `tools/i18n` akışıyla eklenir.
- `web/js/cad/*.js` ve `tests/cad/*.mjs` yorumları Türkçe; öbür kod yorumları İngilizce.
- OpenFOAM sözlüklerine yazım `server/foamdict.py` / var olan `template/dict` yolundan; kullanıcı dosyası
  değişmeden önce yedek.
- Windows paketinde `extrudeMesh`, `createPatch`, `foamDictionary` var (doğrulandı); `cartesian2DMesh` yok.
- Akış yönü kuralı (*Akış alanı* ile aynı): akış **+x** yönündedir.

## Yaklaşımlar

**Şekiller.**
- **A — yeni parametrik şekil türleri (seçilen).** Her şekil `KINDS`/`DEFAULTS`/`prim()`'e yeni bir tür; tek düğüm,
  parametreler korunur, yüz anahtarları sabit. Kullanıcının istediği sadelikle ve 3. aşamadaki "parametrik
  çalışmaya bağlı model parametreleri" ile (ör. NACA hücum açısını taramak) doğrudan uyumlu. Bedeli: her şekil için
  yeni geometri kodu ve testi.
- B — var olan düğümleri (taslak + çekme, silindir + birleştir, dizi) dizen şablonlar. Yeni çekirdek kodu az; ama
  ağaç her şekilde 3–5 düğümle dolar, "NACA 2412" eğri noktalarına dönüşüp kaybolur, soğutucu birbirine değen
  kutuların birleşimi olur (BSP-CSG'de eş düzlemli yüz riski). Karşı-hedeflerle çelişir.

**2B.**
- **A — dilim + snappyHexMesh + extrudeMesh (seçilen).** Bilinen yöntem: ince bir dilimi 3B meshle, arka yüzden
  tek katmanlı ekstrüzyonla 2B mesh üret. Her şekille ve sınır tabakalarıyla çalışır; araçlar Windows paketinde var.
- B — taslaktan doğrudan blockMesh: yalnız dikdörtgensi alanlarda olur, gövde çevresinde akışı karşılamaz.
- C — cfMesh `cartesian2DMesh`: Windows paketinde yok.

## Kullanıcının göreceği

### Ekle menüsü

*Ekle*'ye "Temel şekil" grubundan sonra **Hazır CFD şekilleri** grubu eklenir: NACA kanat profili, Düz boru (akış
hacmi), Dirsek (akış hacmi), T-bağlantı, Venturi / lüle, Kanatçıklı soğutucu. (Dirsek "Temel şekil"den buraya
taşınır.) Her öğenin ipucu ne olduğunu ve hazır yüz adlarını söyler. Seçilince şekil eklenir ve seçilir, Özellikler
bölümünde parametreleri görünür (bugünkü primitiflerle aynı davranış).

### Şekiller (parametreler, varsayılanlar, yüzler)

Ölçüler model biriminde (m ya da mm); varsayılanlar metre içindir. "Yüz anahtarı → hazır ad" eşlemesi düğümün
`regions` alanına oluşturulurken yazılır; kullanıcı adları bugünkü gibi değiştirebilir.

| Tür | Parametreler (varsayılan) | Konum | Yüz anahtarı → hazır ad |
|---|---|---|---|
| `naca` | kod `0012`, veter `c` 1, açıklık `span` 0.5, hücum açısı `aoa` 0°, kenar başına nokta `n` 60 | veter x boyunca, ön kenar (0,0); açıklık z boyunca, z = −span/2…span/2; hücum açısı z ekseni etrafında ¼ veter noktasında, pozitif açı burnu yukarı (+y) kaldırır | `surface` → `airfoil`, `tips` → `airfoil` |
| `pipe` | çap `D` 0.1, boy `L` 1, segment `n` 48 | eksen x, x = 0…L | `inlet` (x=0) → `inlet`, `outlet` → `outlet`, `wall` → `wall` |
| `bend` (var olan) | var olanlar + yeni **düz giriş boyu `Lin`** ve **düz çıkış boyu `Lout`** (varsayılan 0: eski modeller değişmez). *Hazır CFD şekilleri*nden eklenen dirsek: `r` 0.05 (çap 0.1), `R` 0.15, `Lin` = `Lout` = 0.5 | değişmez; giriş düz bölümü giriş halkasından akışın tersi yönünde, çıkış düz bölümü çıkış halkasından teğet yönde uzanır; halkalar aynı `n` ve fazla tek yüzey olarak kurulur (CSG yok) | `inlet`→`inlet`, `outlet`→`outlet`, `wall`→`wall` (yalnız yeni düğümde; uç yüzler düz bölümlerin ucuna taşınır) |
| `tee` | ana çap `D` 0.1, ana boy `L` 1, dal çapı `d` 0.05 (≤ D), dal boyu `Lb` 0.4 (eksenden dal ucuna), dal ucu `branch` `inlet` ya da `outlet` (varsayılan `inlet`: karışım), segment `n` 48 | ana eksen x (x=0…L), dal +y yönünde x = L/2'de | `inlet` → `inlet`, `outlet` → `outlet`, `branch` → `inlet2` (ya da `outlet2`), `wall` → `wall` |
| `venturi` | giriş çapı `D1` 0.1, boğaz `d` 0.05, çıkış çapı `D2` 0.1, giriş düz boyu `L1` 0.2, daralma boyu `Lc` 0.135 (≈21° tepe açısı), boğaz boyu `Lt` 0.05, genişleme boyu `Ld` 0.19 (≈15° tepe açısı), çıkış düz boyu `L2` 0.3, segment `n` 48 | eksen x, x = 0…toplam boy | `inlet` → `inlet`, `outlet` → `outlet`, `wall` → `wall` |
| `heatsink` | taban genişliği `W` 0.1 (y), taban boyu `Lx` 0.1 (x), taban kalınlığı `tb` 0.005, kanatçık sayısı `nf` 8, kanatçık kalınlığı `tf` 0.002, kanatçık yüksekliği `hf` 0.03 | taban z = 0…tb, kanatçıklar +z yönünde, x boyunca uzanır (kanallar akış yönünde); y'de ortalı | `base` (z=0 alt yüzü) → `base`, `fins` (öbür bütün yüzler) → `heatsink` |

- **NACA:** 4 haneli kalınlık + kamber formülü, kosinüs aralıklı noktalar, **kapalı firar kenarı** (son katsayı
  −0.1036) — açık firar kenarı küt bir yüz bırakır ve snappy'de sorun çıkarır. Kesit z boyunca çekilir. Geçersiz kod
  (4 rakam değil, kalınlık 0) düğüm hatası olarak gösterilir.
- **Lüle:** `D2 = d` ve `Ld = 0` verilince venturi lüle olur; sıfır boylu bölümler sorunsuz atlanır (yinelenen
  profil noktaları birleştirilir).
- **T-bağlantı:** ana ve dal silindirlerinin birleşimi; birleşim kenarındaki yüzler `wall`. `d > D` hata.
- **Soğutucu:** kesit (taban + kanatçıklar, y–z düzleminde tek çokgen, tarak biçimi) x boyunca çekilir — kutu
  birleşimi değil, eş düzlemli CSG yok. Kanatçıklar y'de eşit aralıklı, dıştakiler taban kenarıyla hizalı;
  `nf·tf ≥ W` hata.
- İç akış şekilleri (`pipe`, `tee`, `venturi`, `bend`) **akışkan hacminin kendisidir**: kapalı yüzey + `inlet` ve
  `outlet` adları sayesinde snappy sihirbazı onları kendiliğinden iç akış olarak tanır; *Akış alanı* gerekmez
  (Adımlar şeridinin 2. adımı zaten "tamam" der). `naca` ve `heatsink` dış akış gövdeleridir: *Akış alanı…* ile
  tünele alınırlar; soğutucu CHT için *Bölgelere ayır* ile katı bölge yapılabilir.

### 2B: Akış alanı penceresi

*Akış alanı…* penceresine **Boyut: 3B / 2B (XY düzlemi)** seçimi gelir (yalnız dış akış ve iç akış kiplerinde,
bölme yokken). 2B seçilince:
- z'de **dilim kalınlığı** `T` olur (varsayılan: seçili gövdelerin xy'deki en büyük boyutunun %5'i; düzenlenebilir),
  z'de gövdelerin ortasına oturur.
- **Dış akışta paylar referans boyun katıdır:** `Lref` = gövdelerin x boyu (kanatta veter). Varsayılanlar giriş 10,
  çıkış 20, yan (y'nin iki yanı) 10. Bugünkü "gövde genişliği katı" 2B'de kullanılmaz: ince bir profilde (NACA 0012:
  y boyu 0.12c) alan ±0.24c'ye daralır ve sonuç fiziksel olarak bozulur. *(Benim kararım: gözden geçirmede
  soruldu.)* İç akışta pay bugünkü gibi en büyük boyutun katıdır.
- 2B'de **y yukarı yöndür** (NACA'da pozitif hücum açısı burnu +y'ye kaldırır): *Zemin* açıkken `ymin` gövdenin en
  altından geçer ve `ground` olur; *Simetri* açıkken `ymin` gövdenin y ortasından geçer ve `symmetry` olur. İkisi
  2B'de birlikte seçilemez. *(Benim kararım.)*
- Tünelin `zmin` / `zmax` yüzleri `back` / `front` adını alır; xy yüzleri `inlet`, `outlet`, `sides` (iç akışta
  `walls`), `ground`, `symmetry`. Üst/alt (z) pay alanları gizlenir.
- 3B dış akışta yan / üst / alt paylar bugünkü gibi gövdenin o yöndeki boyunun katıdır, ama o boy en az `L/4`
  sayılır (`L` = x boyu): ince gövdede (3B kanat, düz levha) alan gövdeye yapışmasın. Araç gibi tıknaz gövdelerde
  değişiklik olmaz. *(Benim kararım.)*
- Gövde dilimi **boydan boya kesmelidir**: gövdelerin z aralığı dilimi her iki yanda en az `T/2` aşmıyorsa pencere
  oluşturmayı reddeder ve gövdeyi z'de uzatmasını söyler. (NACA'nın varsayılan açıklığı 0.5 ve varsayılan dilim
  ≈ 0.05 olduğundan kendiliğinden sağlanır.)
- Tünel düğümüne `twoD: true` işareti konur.

### 2B: taslaktan çekme

*Çek* (taslaktan çekme) düzenleyicisine **2B akış alanı** seçeneği gelir; yalnız taslak düzlemi XY (normal ±z) ise
görünür. Açıkken: çekme simetrik olur, kalınlık `T` (varsayılan: taslağın en büyük boyutunun %5'i), `bottom` /
`top` kapakları `back` / `front` adını alır (normal −z olan `back`), düğüme `twoD: true` konur. Giriş / çıkış /
duvar kenarları bugünkü gibi 3B görünümde yüze tıklanarak adlandırılır (yan yüz anahtarları taslak kenarlarıdır).
Basamaklı kanal gibi alanın kendisi çizildiğinde bu yol, gövde çevresinde akışta *Akış alanı* 2B yolu kullanılır.

### 2B: gönderim ve mesh

- **2B model** = görünür üst düzey gövdelerden birinde ya da onların alt ağacında `twoD: true` olan düğüm var ve
  model tek bölgeli. Bölme varsa 2B sayılmaz (2B seçenekleri zaten kapalıdır).
- *Mesh'e gönder* / *triSurface'e kaydet* 2B modelde isteğe `twoD: { z0, z1 }` ekler (sonucun z sınırları, SI
  biriminde — mm modelde ×0.001). Sunucu bunu vakanın mesh niyeti kaydına (`meshintent.json`, `twoD: {file, z0,
  z1}`) yazar; **CAD'den yapılan her 3B gönderim (tek ya da çok bölgeli) bu alanı siler** (karşı-hedef: eski 2B
  kaydı 3B modelde kalmasın). Akış tipini kaydeden var olan çağrı (`set_intent`) dosyanın tamamını yeniden
  yazıyor; artık **birleştirerek** yazar, `twoD` korunur.
- **Kayıt tek başına kipi belirlemez** *(Benim kararım: gözden geçirmede soruldu)*:
  - Sihirbaz kayıt varsa ve kayıttaki dosya triSurface'te duruyorsa **"2B (XY, tek hücre kalınlık)"** anahtarını
    açık gösterir; kullanıcı kapatıp aynı yüzeyi bilerek 3B meshleyebilir. Kayıt yoksa anahtar görünmez.
  - 2B kipte triSurface'te başka yüzeyler de varsa uyarır (sihirbaz hepsini meshe katar; 2B dilimi kesmeyen bir
    yüzey mesh'i bozar).
  - *Mesh oluştur* extrudeMesh adımlarını yalnız üçü birden doğruysa ekler: 2B kaydı var, `blockMeshDict`'te
    `back` ve `front` yamaları var (2B sihirbazının kurduğu kutu), `system/extrudeMeshDict` var. Kayıt olup
    sözlükler 3B ise 3B meshler ve bunu bir satırla söyler.
- Adımlar şeridi: Geometri satırı "… · 2B" der; mesh adımı değişmez.
- **snappy sihirbazı** vakada 2B kaydı varsa ve kayıttaki dosya triSurface'te duruyorsa "2B (XY, tek hücre
  kalınlık)" bilgisini gösterir ve 2B kipinde yazar:
  - Arka plan kutusu: xy bugünkü iç akış kuralıyla (%2 pay); z = `[z0 + T/4, z1 − T/4]` (dilimin orta yarısı; yüzeyin
    ön/arka yüzleri kutunun dışında kalır, eş düzlemli kesişme olmaz), z'de hücre sayısı = en az 1, xy hücre
    boyutuna göre. Kutunun `zmin` yaması `back`, `zmax` yaması `front`, öbürleri `background` (snappy onları siler).
  - Yüzeydeki `front` / `back` bölgeleri inceltilmez (seviye `(0 0)`, iç akıştaki uzak alan kuralı gibi) ve katman
    almaz.
  - `system/extrudeMeshDict` da yazılır: `constructFrom patch`, `sourceCase "$FOAM_CASE"`, `sourcePatches (back)`,
    `exposedPatchName front`, `nLayers 1`, `linearNormal`, kalınlık = kutunun z yüksekliği, ekstrüzyon yönü
    alan içine doğru (`flipNormals` gerçek çalıştırmayla doğrulanır).
- **Mesh oluştur** 2B kayıtta snappy'den (ve paralelde yeniden birleştirmeden) sonra: `extrudeMesh` → sunucu adımı
  (`fn`) ile `constant/polyMesh/boundary` içinde `front` ve `back` tipini `empty` yapar (foamdict ile, yedekli) →
  `checkMesh`. Sonuç: mesh özeti "2B" der (`polymesh.is2D`), z'de tek hücre.
- Sınır koşulları paneli `empty` yamaları bugünkü 2B blockMesh vakalarındaki gibi işler (yeni iş yok; testle
  doğrulanır).

## Testler

- `tests/cad/test_shapes.mjs` (yeni, CI'a): her yeni tür için kapalı ve manifold yüzey; hacim beklenene yakın
  (boru πD²L/4; venturi kesik koni toplamı; soğutucu tam; NACA kesit alanı × açıklık, kesit alanı formülün sayısal
  integraliyle; T-bağlantı ana silindir < hacim < ana + dal silindiri); yüz adları (`tagName` → `inlet`, `outlet`,
  `wall`, `airfoil`, `base`, `heatsink`, `inlet2`/`outlet2`); parametre değişince geometri değişir; geçersiz
  parametreler anlaşılır hata verir; hücum açısı burnu doğru yöne kaldırır; yeni dirsek düğümü adlı gelir; düz
  bölümlü dirsek kapalı, hacmi yay + iki silindire yakın, `Lin = Lout = 0` eski geometriyle aynı.
- 2B CAD tarafı (aynı dosya ya da `test_workflow.mjs`): 2B tünel `front`/`back` adlı dilim ve `twoD` işareti;
  2B paylar veter katı (NACA 0012 için y yarı yüksekliği ≥ 10c); 2B zemin / simetri `ymin`'de ve birlikte reddedilir;
  3B'de ince gövdenin yan payı `L/4` tabanıyla; dilimi kesmeyen gövdede ret; taslaktan 2B çekmede kapak adları; "model 2B mi ve z sınırları" yardımcısı (bölmede
  2B değil); `stepStates` 2B metni.
- Sunucu: 2B kaydının yazılması / 3B gönderimde (tek ve çok bölgeli) silinmesi, akış tipi kaydının `twoD`'yi
  koruması, boundary tip değişikliği adımı (hızlı birim testi).
- Uzun test `tests/test_cad_2d.py` (gerçek OpenFOAM, `test_cad_regions.py` gibi): node ile CAD çekirdeğinden 2B
  kanal + silindir dilimi üretip API'den gönder, sihirbazın yazdığı sözlüklerle blockMesh → snappyHexMesh →
  extrudeMesh → empty → checkMesh; mesh 2B (z'de tek hücre, `front`/`back` `empty`), checkMesh hatasız.
- Var olan bütün CAD takımları ve `fuzz_kernel` geçmeye devam eder.

## Kurucuya bırakılanlar

- Fonksiyon adları, dosya bölünmesi (ör. şekil geometrisi `model.js` çok büyürse `web/js/cad/shapes.js`), NACA nokta
  dağılımının ayrıntısı, ekstrüzyon yönünün (`flipNormals`) ve boundary tip değişikliğinin tam biçimi (foamdict
  ya da `createPatch`) — gerçek OpenFOAM çalıştırmasıyla doğrulanarak.
- Menü ipuçlarının ve hata metinlerinin tam sözü (Türkçe, kısa, çevrilebilir).
- Belgeler: CHANGELOG (İngilizce), README / README.tr özellik satırı, REFERANS (CAD bölümü + test listesi),
  CI'a `test_shapes.mjs`; kılavuz (Word/PDF) bu aşamada güncellenmez.
