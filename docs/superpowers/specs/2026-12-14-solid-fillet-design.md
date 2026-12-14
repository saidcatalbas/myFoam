# Katılarda 3B radyus ve pah — tasarım

Tarih: 2026-12-14 · Durum: kullanıcı A yaklaşımını onayladı ("Devam et, sonra github'a yükle") · Kapsam:
`web/js/cad/fillet.js` (yeni), `web/js/cad/model.js`, `web/js/panels/cad.js`

## Amaç ve neden

CFD'de akışa giren gövdelerin kenarları çoğu zaman yuvarlatılmış olur: giriş ağızları, küt gövdelerin köşeleri,
bir kanalın içine giren boruların dudakları. Bugün CAD panelinde 2B taslakta köşe yuvarlanabiliyor ama katının bir
kenarı yuvarlatılamıyor ya da pahlanamıyor. Amaç: bir gövdenin seçilen kenarlarını 3B'de yuvarlatmak (radyus) ya da
pahlamak; ölçü değişince sonuç kendiliğinden güncellensin (parametrik).

## Hedefler

- Model ağacında yeni adım **Radyus / Pah** (`fillet` düğümü): tek bir gövdeyi (primitif, taslak özelliği, boolean,
  dizi, başka bir radyus düğümü) çocuk olarak alır, seçilen kenarlarını işler. Dizi düğümü gibi davranır.
- Tür: radyus (yuvarlatma) ya da pah (eşit mesafeli düz kesim). Ölçü: yarıçap / pah mesafesi (model biriminde).
  Radyusta yay segment sayısı ayarlanır (90°'lik kenar için, varsayılan 8).
- Kenar seçimi 3B görünümde: düğüm seçiliyken "Kenar seç" kipinde gövdenin keskin kenarları çizilir, tıklanan kenar
  seçime girer/çıkar; "Tüm kenarlar" ve "Temizle" kısayolları.
- Dışbükey kenar (malzeme açısı < 180°) malzemeden kesilir; içbükey kenar (iç köşe, ör. silindir çıkıntısının plakaya
  oturduğu yer) dolgu ile doldurulur. Pahta da aynısı (içbükeyde dolgu üçgen).
- Üç yuvarlatılmış dışbükey kenarın buluştuğu köşe (kutu köşesi) küre parçasıyla kapanır.
- Boolean sonrası oluşan kenarlarda da çalışır (kutudan çıkarılan deliğin ağzı).

## Hedef olmayanlar

- Gerçek eğri yüzey (NURBS): çekirdek düz çokgenlerle çalışıyor; yuvarlatma segmentli çıkar (silindirler gibi).
- Değişken yarıçap, kenar başına ayrı ölçü (aynı gövdede farklı ölçü için ikinci bir Radyus / Pah adımı eklenir).
- İki eğri yüzün kesişimindeki kenarda tam doğruluk (ör. boru T-bağlantısı): segment çözünürlüğünde yaklaşık.
- Taslak çözücüsüyle bağ: radyus ölçüsü taslak kısıtı değildir.

## Kenar kimliği (kalıcılık)

Katı çokgenleri `etiket = "düğümId|yüzAnahtarı"` taşır ve boolean'dan sonra da korunur. Bir kenar, **iki farklı
etiketli yüzün buluştuğu yer** olarak saklanır: `{ id: 'r3', a: etiketA, b: etiketB }`. Kutunun boyu ya da taslaktaki
bir ölçü değişince aynı iki yüz yine buluşur ve kenar yeniden bulunur. Aynı iki yüzün buluştuğu bütün kenar parçaları
(ör. dizideki kopyalar ya da bir yüzün iki ayrı yerden kesişmesi) birlikte işlenir. Kenar artık yoksa (yüzlerden biri
kalktı) atlanır ve not düşülür.

`a`, seçim anında alanı büyük olan yüzdür (yüzey adı için, aşağıya bakın).

## Algoritma (`fillet.js`, DOM'suz, node'da test edilir)

1. **Kenar bulma**: çocuğun katısı `toMesh` ile kaynaklanır (T-birleşimleri onarılmış, kapalı üçgen ağı). Farklı
   etiketli iki üçgenin paylaştığı her ağ kenarı bir segmenttir; segmentler etiket çiftine göre gruplanır. Her segmentin
   iki yüz normali ve dışbükey/içbükey bilgisi vardır; yüzler eş düzlemliyse (açı < 1°) segment kenar sayılmaz.
2. **Zincirler**: aynı kenarın segmentleri uç uca eklenir (açık ya da kapalı zincir); eş doğrusal ardışık segmentler
   birleştirilir. Dönüş açısı 30°'den büyükse zincir orada bölünür. Seçili iki kenar aynı köşede buluşuyor ve o köşe
   "kapalı" ise (zincir yönünde malzeme sürüyor: ör. cep ağzının iç köşesi) zincirler birleştirilir.
3. **Araç gövdesi** (segment başına prizma): kesit, kenar noktası P, iki teğet noktası T1, T2 ve aradaki yaydan oluşur
   (dışbükeyde malzeme içinde, içbükeyde boşlukta). Merkez `C = P − r (m1+m2)/(1+m1·m2)`, `Tk = C + r·mk`;
   `mk` dışbükeyde yüz normali, içbükeyde tersi. Pahta kesit P, T1, T2 üçgeni (`Tk = P + d (c·mk − mj)/sinθ`).
   Kesit, ortak yüzlerle çakışmasın diye malzemenin dışına (dolguda içine) 0,05 r uzatılır.
   Zincir içinde ardışık prizmalar gönye düzleminde (yön vektörlerinin açıortayı) kesilir; simetrik durumda kesitler
   birebir oturur.
4. **Zincir uçları**: uç köşedeki üçüncü yüz ("uç yüzü") bulunur. Kenar yönü uç yüzünden dışarı çıkıyorsa
   (`n_uç · t > 0,3`) prizma uç yüzü düzlemine kadar uzatılır (dışbükeyde +δ dışarı; dolguda tam düzlemde, kapak o
   yüzün etiketini alır). Aksi hâlde (iç köşe / malzeme sürüyor) kenara dik düzlemde kesilir.
5. **Köşe küresi**: üç seçili dışbükey radyus kenarı tam üç yüzün buluştuğu bir köşede birleşiyorsa, üç yüzden r
   uzaklıktaki X noktası çözülür; kenar prizmaları X'in izdüşümünde kesilir; köşe aracı = (X'ten üç normalin gerdiği
   hücre ∩ yüzler+δ) − küre(X, r).
6. **Uygulama**: dışbükey araçlar dengeli ikili birleşimle birleştirilip katıdan bir kerede çıkarılır; sonra içbükey
   (dolgu) araçları birleştirilip eklenir. Sonuç düğümün dönüşümüyle yerleştirilir.
7. **Ölçü denetimi**: her segmentin ortasında teğet noktalarının gerçekten yüz üzerinde olduğu (biraz içi katının
   içinde, biraz dışı dışında) sınanır. Tutmayan kenar atlanır, not düşülür: "yarıçap komşu yüzden büyük". Gövde
   kaybolmaz; diğer kenarlar işlenir.

## Yüzey adları (snappy yamaları)

Radyus/pah yüzeyleri radyus düğümünün yüzleridir: etiket `radyusDüğümü|r3`. Ad verilmezse komşu `a` yüzünün adını
alır (genelde duvar); `a` inlet/outlet adlıysa ve `b` değilse `b`'nin adını alır. Böylece kutunun kenarı yuvarlanınca
yeni bir "radyus1" yaması çıkmaz. Kullanıcı Özellikler'den ya da yüz seçim kipinden ad verebilir.

## Arayüz

- İşlemler satırına **Radyus / Pah** düğmesi: tek gövde seçiliyken onu yeni düğüme sarar (dizi gibi), düğümü seçer ve
  kenar seçim kipini açar. Ölçünün ilk değeri gövde boyutunun ~%5'i (yuvarlak sayı).
- Özellikler: Tür (Radyus / Pah), Yarıçap / Pah mesafesi, Segment (yalnız radyus), seçili kenar listesi
  ("kutu1 · x maks ↔ kutu1 · z maks", dışbükey/içbükey, kaldır düğmesi), Kenar seç / seçimi bitir, Tüm kenarlar,
  Temizle; atlanan kenarlar için not. Yüzey adları bölümünde her kenar yüzeyi için ad alanı (yer tutucu = devralınan ad).
- Kenar seçim kipinde 3B'de: radyus uygulanmamış gövde, keskin kenarları gri (tıklanabilir) çizgiler, seçililer
  turuncu ve kalın; imlecin altındaki kenar vurgulanır. Esc kipten çıkar. Yüz seçim kipiyle birlikte açılmaz.
- Satır menüsü: "Radyusu kaldır (gövdeyi geri al)" = düğümü çöz.

## Kısıtlar

- Yeni bağımlılık yok; arayüz metinleri Türkçe, `tools/i18n` ile en/de/es/zh. Kod yorumları bu dosyalarda Türkçe.
- Model JSON'u geriye uyumlu: yeni düğüm türü eklenir, eski düğümler değişmez.
- Hesap işçide de çalışır (Evaluator içinde).
- Tipik gövdede (kutu 12 kenar, silindir ağzı 48 segment) hesap < 1 s.

## Yaklaşımlar (onaylanan: A)

- **A — Kenar seçerek ayrı adım** (seçildi): her kenar için ince araç gövdesi kurulur, dışbükeyde çıkarılır, içbükeyde
  eklenir; boolean sonrası kenarlarda da çalışır, yüz adlarıyla kalıcı.
- B — Özelliğin içinde radyus (kutu/çekme/silindir seçeneği): basit ve kesin ama tek kenar seçilemez ve boolean
  sonrası kenarlara ulaşamaz.
- Ağ düzeyinde yumuşatma: gerçek geometri vermez, yamaları bozar — elendi.

## Builder'a bırakılanlar / benim kararlarım

- Kenar başına tek ölçü değil düğüm başına tek ölçü (sade arayüz; farklı ölçü = ikinci adım).
- Pah eşit mesafeli (iki yüzde aynı geri çekilme).
- Dışbükey açık uçta (kutu köşesi, iki kenar) iki prizmanın birleşimi kullanılır: keskin dikey kenarlı köşede doğru
  sonuç (iki silindirin kesişimi). Üç kenarlı köşede küre.
- Cep ağzının iç köşesi gibi kapalı köşelerde gönye birleşimi (kusursuz torus yerine gönyeli köşe).
