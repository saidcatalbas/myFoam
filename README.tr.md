# myFoam

**OpenFOAM® v2606 için hafif ve eksiksiz bir web arayüzü: CFD vakalarını tek pencereden çizin, mesh'leyin,
kurun, çözün, son işlemini yapın ve hatalarını ayıklayın. Windows'ta kurulumsuz çalışır: WSL, OpenFOAM kurulumu
ya da yönetici izni gerekmez.**

[English](README.md) · [Sürüm notları](CHANGELOG.md) · [Bildirimler](NOTICE.md) · [Güvenlik](SECURITY.md) ·
Kullanım kılavuzu: Türkçe ([PDF](docs/manual/myFoam-Kilavuz-TR.pdf), [Word](docs/manual/myFoam-Kilavuz-TR.docx)) / English ([PDF](docs/manual/myFoam-Manual-EN.pdf), [Word](docs/manual/myFoam-Manual-EN.docx)) ·
Teknik başvuru: [docs/REFERANS.md](docs/REFERANS.md)

![CAD paneli: rüzgar tünelinde Ahmed gövdesi](docs/screenshots/01-cad.png)

## Neler yapar?

| Adım | myFoam'da |
|---|---|
| **Simülasyon Diktesi (AI & Ses)** | Üst bardaki **Dikte** (`Ctrl+K`) penceresinden Türkçe ya da İngilizce yazarak veya mikrofonla (tarayıcı ses tanıma ya da yerel Whisper STT) CFD / çok katmanlı CHT problemini anlatın. Yalnızca siz istediğinizde yerel/OpenAI uyumlu modellere (**Ollama**, **LM Studio**, **Bionic**, **`llama-server` / GGUF**) bağlanır. Her planı `myfoam.plan.v1` şemasına göre doğrular, metinde eksik bırakılan parametreleri düzenlenebilir varsayımlar olarak sunar; ardından çok bölgeli 3B/2B CAD üretimi, paralel mesh, sınır koşulları, OpenFOAM çözümü ve mühendislik özeti (`T_out`, `Δp`, `Q`, `Cd/Cl`) + HTML/DOCX raporunu tek akışta tamamlar. İnce ayarlı yerel Qwen3-8B GGUF modeli ([Hugging Face](https://huggingface.co/saidcatalbas/myfoam-qwen3-8b-gguf)) ile SFT+GRPO eğitim ve kıyaslama araçlarını (`tools/ai_train/`) içerir. |
| **CAD** | Geometri oluşturan her şey tek *Ekle* menüsünde, yanında yalnız seçime uyan işlemler; **Adımlar** listesi (geometri → akış alanı → yüz adları → *Mesh'e gönder*) kalan işi gösterir ve modeli tek tıkla snappyHexMesh sihirbazına götürür. XY / XZ / YZ düzlemlerinde ya da bir gövde yüzünde 2B taslak (yansıtılan yüz referans kenarlarıyla; çizgi, yay, daire, dikdörtgen, **yuva/oluk, elips**, çokgen, eğri; köşe yuvarlama, pah, kırpma, ayna, ofset; yakalama, sayısal koordinat girişi, DXF ve nokta listesi içe aktarma), **ölçüler ve geometrik kısıtlar** (yatay, dikey, çakışık, paralel, dik, teğet, eşit, eşmerkezli, simetrik, sabit…; kalan serbestlik derecesi gösterilir, ölçü değişince katılar güncellenir) ve taslaktan katı: çekme (eğimli), döndürme, **otomatik hizalamalı süpürme**, **delikli ve yumuşak loft**. Parametrik katılar (kutu, silindir, küre, koni, simit, boru, kama, dirsek, doğrudan STL/OBJ/VTK yükleme) ve yüzleri adlı **hazır CFD şekilleri** (isteğe bağlı düz firar kenarlı NACA kanat profili, düz boru, T / Y-bağlantı, venturi / lüle, **daire ↔ dikdörtgen geçiş / difüzör**, **kollektör / manifold**, **helisel boru / serpantin**, kanatçıklı soğutucu), birleştir / çıkar / kesiştir, dizi, dönüşümler, 3B görünümde seçilen kenarlara **radyus ve pah**, **3B kabuk** (içe oyma ya da CHT boru cidarı için dışa sarma, 3B'de açık yüz seçimiyle), **3B ayna** (isteğe bağlı aslıyla birleştirme) ve **hizala / yasla**. Yüzlere 3B'de tıklayarak ad verin; adlar mesh yamaları olur. Her ölçü kutusunda ve taslak ölçüsünde **adlı parametreler** (`D = 0.1`) ve ifadeler (`D/2`); **ölçüm aracı** (mesafe, kenar, yüz alanı, açı, gövde boyutu, gövdeler arası boşluk). Akış alanı (rüzgar tüneli / kanal) sihirbazı; alan boyutu değişen **gövdeyi izler**. **Bölge gövdeleri**: bir gövdeye inceltme, dönen (MRF) ya da gözenekli rol verin, *Mesh'e gönder* `refinementRegions`, cellZone (`topoSet`), `MRFProperties` ve `fvOptions`'taki gözeneklilik girdisini kurar. **2B vakalar**: 2B akış alanı (ya da öyle çekilmiş bir taslak) tek hücre kalınlıkta meshlenir — snappyHexMesh, ardından extrudeMesh; `front` / `back` mesh'te ve alanlarda `empty` olur. Kapalı, çok bölgeli STL dışa aktarır. **Bölgelere ayır**: iç içe ya da birbirine değen gövdeler (boru cidarı ve içindeki akışkan) ayrı akışkan ve katı bölgeler olarak tutulur, tek adımda çok bölgeli (CHT) vaka olarak dışa aktarılır. |
| **Geometri** | STL/OBJ/VTK içe aktarma, kapalılık ve normal denetimi, birim dönüştürme, surfaceCheck / surfaceFeatureExtract. |
| **Mesh** | blockMesh ve snappyHexMesh sihirbazları (inceltme seviyeleri, hedef y+'dan katmanlar, `locationInMesh`'i 3B'de tıklayarak koyma), cfMesh (cartesianMesh, tetMesh, pMesh; Windows paketinde de), Fluent/Gmsh/STAR/… mesh içe aktarma, kötü hücreleri 3B'de gösteren checkMesh, mesh'ten önce hücre sayısı tahmini, her mesh işinden sonra otomatik **y+ raporu**. Bölge sihirbazı çok bölgeli CAD modellerini mesh'ler, mesh'i bölgelere ayırır ve her bölgenin ve arayüzün oluştuğunu denetler. |
| **Hazır başlangıç vakaları** | Tek tıkla mesh'lenip çözülen, parametreli hazır vakalar: kayan (AMI) rotorlu karıştırma tankı, salınan ve overset silindir, girdap kaynaklı titreşimde yaylı silindir (6 serbestlik derecesi), parçacıklı kanal (MPPICFoam), metan–hava karşıt akış alevi (reactingFoam), kavitasyonlu venturi, soğuk duvarda yoğuşma. |
| **Fizik** | 20+ çözücü şablonu, laminer/RAS/LES modeller, taşınım ve termofiziksel özellikler, MRF, gözeneklilik, fvOptions. Hareketli mesh (katı cisim dönmesi ve salınımı, AMI, overset, mesh deformasyonu, 6 serbestlik dereceli cisimler), Lagrange parçacık bulutları, yanma ve kimya, kavitasyon ve faz değişimi; her biri kendi formuyla. Çözücü ya da model değiştirmek sınır koşullarınızı korur. |
| **Eşlenik ısı transferi (CHT)** | Akışkan ve katı bölgeler birlikte çözülür (`chtMultiRegionSimpleFoam`, `chtMultiRegionFoam`): malzeme ve ısı kaynağıyla bölge listesi; topoSet, snappyHexMesh bölge noktaları ya da içe aktarılan mesh'ten hücre bölgeleri; tek tıkla bölgelere ayırma; ısıl olarak bağlı arayüzler; her kurulum panelinde bölge seçimi; tüm bölgelerde tek renk ölçeğinde sıcaklık; yüzey başına salım katsayısıyla ısıl ışınım (fvDOM / P1). Sonuçlar: kararlı enerji dengesi, her duvar ve arayüzden geçen ısı, ısı taşınım katsayısı h ve Nusselt sayısı, en sıcak nokta, 3B'de duvar ısı akısı. OpenFOAM'un CHT örnekleri olduğu gibi çalışır. |
| **Sınır / başlangıç koşulları** | Yamaya rol verin (hız girişi, basınç çıkışı, duvar, kaymalı duvar, simetri…), tüm alanların koşulları üretilir; 65 BC tipi; tek tıkla düzeltilen fizik denetimleri; türbülans hesaplayıcı. |
| **Sayısal ayarlar / kontrol** | Açıklamalı fvSchemes / fvSolution düzenleyicileri ve önayarlar, 28 fonksiyon nesnesi şablonu, paralel ayrıştırma. |
| **Çalıştırma** | Seri ya da MPI ile paralel çözüm; canlı residual, Courant sayısı ve kalan süre; ön kontrol; "yaz ve durdur"; yakınsama kararı. |
| **Sonuçlar** | WebGL görüntüleyici: yüzeylerde alanlar, kesit, kırpma, vektörler, akım çizgileri ve eş-yüzeyler (OpenFOAM hesaplar), parçacıklar, hareketli mesh, prob, çizgi grafiği, istatistik, mühendislik özeti (debi dengesi, basınç düşümü, y+, Cd/Cl), yüzey kesiti boyunca Cp / Cf, sinyal spektrumu (FFT, Strouhal sayısı), GIF / WebM animasyon, VTK/EnSight dışa aktarma. |
| **Son işlem fonksiyonları** | OpenFOAM fonksiyon nesnelerinden oluşan bir katalog, formdan `postProcess` ya da `<çözücü> -postProcess` ile çalışır: türetilmiş alanlar (girdaplılık, Q, λ2, gradyanlar, Courant/Péclet sayıları, toplam ve statik basınç, Cp), duvar büyüklükleri (y+, duvar kayma gerilmesi, ısı akısı), kuvvetler ve katsayılar, yüzey ve hacim istatistikleri, basınç düşümü, problar, çizgi ve yüzey örnekleme, akım çizgileri, eş-yüzeyler ve kesit düzlemleri; zaman aralığı, paralel çalışma ve CHT bölgeleri desteklenir. Tablolar çizilir, alanlar Sonuçlar'da açılır. |
| **Çalışmalar** | Parametrik çalışma (herhangi bir sınır değeri, viskozite, ısı gücü, mesh boyutu, sözlük girdisi ya da bir **CAD model parametresi** — geometri her değer için yeniden üretilip meshlenir; tam faktöriyel ya da tek tek) varyant kopyalarında çözülür; sonuç tablosu ve grafikler. Ağ Yakınsama İndeksi (GCI, Celik vd. 2008) ile mesh bağımsızlığı. 2–4 vakanın yan yana karşılaştırması. |
| **Rapor** | Tek tıkla HTML ve Word (DOCX) raporu: vaka kurulumu, mesh, yakınsama, mühendislik özeti, grafikler ve açıklamalı 3B görünümler. |
| **Doğrulama** | Kendini kurup çözen ve yayımlanmış verilerle karşılaştıran yedi klasik test vakası: kapak sürüklemeli kavite (Ghia vd.), Poiseuille, Blasius, silindir Strouhal sayısı, geriye dönük basamak, kompozit duvar. |
| **Uzak çalıştırma** | Vakayı SSH ile (yalnız anahtarla giriş) bir Linux iş istasyonuna ya da HPC kümesine gönderin, SLURM / PBS ile ya da onlarsız; residual ve logları izleyin, sonra sonuçları indirin. |
| **Geçmiş** | Vaka kurulumunun anlık görüntüleri: elle ya da riskli işlemlerden (şablon yenileme, çözücü/model değişikliği, bölge değişikliği) önce kendiliğinden alınır; nelerin değiştiğini görün, tüm dosyaları ya da bir kısmını geri yükleyin. |
| **Teşhis** | Kendi hata ayıklama motoru: log ve sözlükleri okur, hatayı sade Türkçe ile açıklar, dosyayı, satırı, yamayı ve 3B konumu gösterir, mümkünse tek tıkla düzeltir. |
| **Derleyici** | Kendi sınır koşulunuzu, fonksiyon nesnenizi ve çözücünüzü (wmake projeleri) ve kodlu girdileri yazın — Windows'ta da; g++ hataları kendi kodunuzun satırına eşlenir. |

Arayüz varsayılan olarak **İngilizce** ve **açık tema** ile açılır; üst çubuktan **İngilizce, Türkçe, Almanca,
İspanyolca ve Çince** dilleri ile koyu/açık tema arasında istediğiniz an geçiş yapılabilir. Rehberli turlar
(**Rehber** düğmesi) her paneli adım adım tanıtır.

Kayıpsız düzenleme: formlar OpenFOAM sözlüklerinde yalnızca değiştirdiğiniz girdiyi günceller; yorumlar,
`#include` ve `$makro` satırları kalır; her dosya değiştirilmeden önce yedeklenir.

## Ekran görüntüleri

| | |
|---|---|
| ![snappyHexMesh sihirbazı](docs/screenshots/02-snappy-wizard.png) | ![Mesh ve y+ raporu](docs/screenshots/03-mesh-yplus.png) |
| ![Sınır koşulları](docs/screenshots/04-boundary.png) | ![Canlı çözüm](docs/screenshots/05-run.png) |
| ![Basınç ve hız](docs/screenshots/06-results.png) | ![Akım çizgileri](docs/screenshots/07-streamlines.png) |
| ![Mühendislik özeti](docs/screenshots/08-engineering.png) | ![Teşhis](docs/screenshots/09-diagnostics.png) |
| ![Eşlenik ısı transferi: hava kanalında ısıtılan blok](docs/screenshots/11-cht.png) | ![Derleyici](docs/screenshots/10-compiler.png) |
| ![Hazır başlangıç vakaları](docs/screenshots/12-starters.png) | ![Parçacıklı kanal akışı (MPPICFoam)](docs/screenshots/13-particles.png) |
| ![Mesh bağımsızlığı (GCI)](docs/screenshots/14-gci.png) | ![Doğrulama: kapak sürüklemeli kavite, Re = 100](docs/screenshots/15-validation.png) |
| ![CHT enerji dengesi ve ısı taşınım katsayısı](docs/screenshots/16-cht-balance.png) | ![Taslak düzenleyici: Ahmed gövdesinin yan profili](docs/screenshots/17-cad-sketch.png) |
| ![İki taslağın çekilmesiyle oluşan katı](docs/screenshots/18-cad-solid.png) | ![Son işlem fonksiyonları](docs/screenshots/19-post.png) |

## İndirme ve çalıştırma (Windows 10/11, 64 bit)

1. [Releases](../../releases) sayfasından `myFoam-<sürüm>-windows.zip` dosyasını indirin (~430 MB, açılmış hâli ~1,5 GB).
2. İstediğiniz bir klasöre açın (derleyici için yolunda boşluk olmayan bir klasör, ör. `C:\myFoam`, en iyisidir).
3. `myFoam.exe`'yi çalıştırın.

Her şey klasörün içindedir (`runtime\`): OpenFOAM v2606 (OpenCFD'nin resmi Windows derlemesi), numpy'lı gömülü
Python, paralel çözüm için Microsoft MPI, cfMesh (myFoam'un Windows için derlediği) ve kendi kodunuzu derlemek
için MSYS2/GCC. İlk açılış, Windows Defender
dosyaları taradığı için ~30–60 sn sürebilir; sonrakiler birkaç saniyedir. Exe kod imzalı olmadığından Windows
"bilinmeyen yayımcı" uyarısı gösterebilir: *Ek bilgi → Yine de çalıştır*.

Verileriniz: vakalar `%USERPROFILE%\myFoam\cases`, ayarlar `%USERPROFILE%\.myfoam` altında. Kaldırmak için
klasörü silin (isterseniz `%LOCALAPPDATA%\myFoam` klasörünü de).

### İsteğe bağlı yerel yapay zeka modeli (Simülasyon Diktesi)

myFoam içinde gömülü ağırlık taşımaz ve açılışta **0 MB VRAM** tüketir. Türkçe/İngilizce Simülasyon Diktesi
için ince ayarlanan yerel modeli (`myfoam-qwen3-8b-q4_k_m.gguf`, 4.68 GB, 60 vakalık testte %95.0 doğruluk)
[Hugging Face](https://huggingface.co/saidcatalbas/myfoam-qwen3-8b-gguf) üzerinden indirebilir veya Ollama ile
tek komutla çekebilirsiniz:

```bash
ollama run hf.co/saidcatalbas/myfoam-qwen3-8b-gguf:Q4_K_M
```

Ardından **Dikte** (`Ctrl+K`) → **Ayarlar** bölümünden yerel Ollama / LM Studio / Bionic / `llama-server`
adresinizi seçmeniz yeterlidir.

## Güncellemeler

myFoam kendiliğinden internete bağlanmaz. **Ayarlar → Güncellemeleri denetle**, GitHub'daki son sürümü yalnızca
siz bastığınızda sorar ve sürüm notlarını gösterir. Windows paketinde **İndir ve kur** yeni `myFoam.exe`'yi
mevcut olanın yanına indirir, boyutunu ve GitHub'ın dosya için yayımladığı SHA-256 özetini denetler (özet yoksa
ya da tutmuyorsa hiçbir şey kurulmaz), dosyayı yerine koyar (eski exe bir sonraki açılışa kadar
`myFoam.old.exe` olarak kalır) ve myFoam'u yeniden başlatır. Vakalarınıza ve ayarlarınıza dokunulmaz.

Elle: her sürüm, tek başına `myFoam.exe` dosyasını (ve `SHA256SUMS.txt`) da yayımlar. Çoğu güncellemede yalnızca
bu dosya değişir — [Releases](../../releases) sayfasından indirip myFoam klasörünüzdeki `myFoam.exe` ile
değiştirin. `runtime\` klasörüne gereken küçük düzeltmeler exe'nin içinde gelir ve ilk açılışta uygulanır
(çalışma ortamı katmanı; `runtime\.overlay-version` dosyasına yazılır). Bir sürüm yeni bir çalışma ortamı
gerektiriyorsa (ör. yeni OpenFOAM) sürüm notları bunu söyler ve güncelleyici sizi tam zip'e yönlendirir.
`MYFOAM_UPDATE_URL` denetimi başka bir sürüm kaynağına yönlendirir (yansı; yalnızca https).

## Kaynaktan çalıştırma

Sunucu düz Python 3'tür (standart kütüphane + numpy); arayüz düz JavaScript ES modülleridir — derleme adımı, CDN
ya da npm paketi yoktur.

**OpenFOAM v2606 kurulu Linux ya da WSL** (`/usr/lib/openfoam/openfoam2606`, ya da Ayarlar'dan seçin):

```bash
sudo apt install python3 python3-numpy
./start.sh 8642          # sonra http://localhost:8642
```

**Windows, yerli:** bir sürümün `runtime\` klasörünü alın ve sunucuyu bu kaynak ağacından başlatın:

```bat
tools\dev-native.cmd 8643 C:\myFoam\runtime
```

**Windows başlatıcısı:** `powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1`, Windows ile gelen C#
derleyicisiyle (.NET Framework 4) `myFoam.exe`'yi üretir; uygulama dosyaları exe'nin içine gömülür.
`tools\build_release.ps1` dağıtım klasörünü ve zip'i hazırlar, `tools\native\build_runtime.ps1` çalışma ortamını
resmi indirmelerden yeniden kurar (sağlama değerleri denetlenir).

Sunucu yalnızca `127.0.0.1` üzerinde dinler; `Host`/`Origin` başlığı yerel olmayan istekleri reddeder ve birden
çok kullanıcının paylaştığı bir bilgisayarda başka bir Windows/Linux kullanıcı hesabından gelen bağlantıları kabul
etmez.

## Docker (Linux, macOS)

İmajda Ubuntu 24.04, OpenCFD'nin apt deposundan OpenFOAM v2606 ve myFoam sunucusu vardır; arayüz kendi
tarayıcınızda açılır.

```bash
docker build -t myfoam .
docker run --rm -p 127.0.0.1:8642:8642 -v myfoam:/root/myFoam myfoam     # sonra http://localhost:8642
```

- **Portu yalnızca `127.0.0.1` üzerinde yayımlayın** (yukarıdaki gibi). API çözücü çalıştırır, kod derler ve
  oturum açma yoktur; `-p 8642:8642` onu bütün ağınıza açar.
- Kapsayıcının içinde sunucu `0.0.0.0` üzerinde dinler. myFoam buna yalnızca `MYFOAM_CONTAINER=1` tanımlıysa
  (imaj tanımlar) *ve* gerçekten bir kapsayıcıda çalışıyorsa (`/.dockerenv` ya da `/run/.containerenv`) izin
  verir. `Host`/`Origin`/CSRF denetimleri aynen kalır: arayüzü `http://localhost:<port>` olarak, dışarıda ve içeride
  aynı port numarasıyla açın (başka port: `-p 127.0.0.1:9000:9000 -e MYFOAM_PORT=9000`).
- `/root/myFoam` birimi vakaları, kaynak projelerini ve ayarları saklar. Derlediğiniz kütüphane ve çözücüleri
  korumak için `-v myfoam-libs:/root/OpenFOAM`, büyük paralel çözümler için `--shm-size=2g` ekleyin.

## Klasör yapısı

```
server/      HTTP + JSON API, OpenFOAM sözlük ayrıştırıcı/yazıcı, mesh ve alan okuyucular (numpy),
             iş çalıştırıcı, log ayrıştırıcı, teşhis, şablonlar, CAD/STL araçları, derleyici yardımcıları
web/         index.html, css/, js/ (paneller, WebGL görüntüleyici, grafikler, editör, CAD çekirdeği)
tools/       Windows başlatıcısı (C#), derleme ve dağıtım betikleri, yerli çalışma ortamı, WSL dağıtımı
tests/       ayrıştırıcı, mesh, şablon→çözücü, API, CAD çekirdeği ve sonuç testleri
docs/        kılavuzlar ve ekran görüntüleri
```

## Testler

```bash
python3 tests/make_testcases.py      # birkaç OpenFOAM tutorial'ını ~/myFoam/testcases altına kopyalar
python3 tests/test_foamdict_unit.py
python3 tests/test_api_smoke.py      # kendi sunucusunu başlatır
python3 tests/test_cht.py            # eşlenik ısı transferi uçtan uca (kendi sunucusunu başlatır)
python3 tests/test_validation.py     # test vakaları yayımlanmış verilere karşı (birkaç dakika)
node tests/cad/test_kernel.mjs
node tests/cad/test_constraints.mjs  # taslak kısıt çözücüsü
node tests/cad/test_fillet.mjs       # katılarda 3B radyus ve pah
node tests/cad/test_workflow.mjs     # CAD paneli: seçime uyan işlemler, mesh'e adımlar
node tests/cad/test_shapes.mjs       # hazır CFD şekilleri, 2B akış alanları
python3 tests/test_mesh2d.py --unit  # 2B mesh kurulumu
python3 tests/test_cad_2d.py         # CAD'den 2B vaka uçtan uca (kendi sunucusunu başlatır)
node tests/cad/test_measure.mjs      # ölçüm aracı
node tests/cad/test_params.mjs       # model parametreleri ve ifadeler, gövdeyi izleyen akış alanı
node tests/cad/test_zones.mjs        # bölge gövdeleri (inceltme / MRF / gözenekli) ve dışa aktarma paketi
python3 tests/test_cadzones.py       # vakada bölge gövdeleri: sözlükler, topoSet, cellZone'lar (--unit: OpenFOAM'suz)
python3 tests/test_study_cad.py      # CAD parametreli Parametrik Çalışma (--unit: OpenFOAM'suz)
python3 tests/test_build_cfmesh.py --unit  # Windows paketi için cfMesh derleme betiği (OpenFOAM'suz)
python3 tests/test_cfmesh.py         # uçtan uca cfMesh: meshDict, her mesher + checkMesh (cfMesh yoksa SKIP)
python3 tests/test_polymesh_unit.py  # mesh yüz okuyucu: ascii / ikili yüz listeleri, 64 bit etiket (OpenFOAM'suz)
```

Windows'ta `tools\test-native.ps1 -Sandbox <klasör> -Port <port> tests\test_x.py …` testleri paketteki
çalışma ortamıyla, ayrı bir ev klasöründe çalıştırır. Tam liste [docs/REFERANS.md](docs/REFERANS.md#testler)
dosyasında.

GitHub Actions ([.github/workflows/tests.yml](.github/workflows/tests.yml)) her push ve pull request'te hızlı
testleri çalıştırır — OpenCFD'nin apt deposundan OpenFOAM v2606 kurulu Ubuntu 24.04: test vakaları, sözlük
ayrıştırıcı, mesh okuyucular, kurulum kuralları, güncelleme denetimi, güvenlik, API duman testi, CAD çekirdeği, taslak kısıt çözücüsü, 3B radyus, CAD paneli kuralları, CFD şekilleri ve 2B vaka yolu, ölçüm aracı, model parametreleri, bölge gövdeleri, çalışmalarda CAD parametresi, cfMesh derleme betiği ve cfMesh'in kendisi —
ayrıca bir lint işi (`python -m compileall`, her `web/js` dosyasına `node --check`). `tests/test_launcher.py`
(yalnızca Windows) `myFoam.exe`'yi derler; çalışma ortamı katmanını ve güncelle-yeniden başlat döngüsünü denetler.

## Lisans

**myFoam'un kendi kodu kamu malıdır** ([The Unlicense](LICENSE)). Yazar bu yazılımı lisanslamaz ve hiçbir koşul
koymaz: herkes dilediği gibi indirebilir, kullanabilir, değiştirebilir, adını değiştirip yeniden yayımlayabilir ve
dağıtabilir — kişisel ya da ticari amaçla, değiştirerek ya da olduğu gibi. Kaynak belirtmek hoş olur ama zorunlu
değildir. Yazılım **hiçbir garanti olmadan** sunulur; CFD sonuçlarına güvenmeden önce onları doğrulayın.

Windows paketindeki üçüncü taraf bileşenler (OpenFOAM, cfMesh, Python, numpy, MS-MPI, MSYS2/GCC) kendi lisanslarına
tabidir — bkz. [NOTICE.md](NOTICE.md).

Bu yazılım OpenCFD Limited tarafından onaylanmamış veya desteklenmemiştir. OpenCFD Limited, OpenFOAM yazılımının
üreticisi ve dağıtıcısı (www.openfoam.com) ile OPENFOAM® ve OpenCFD® ticari markalarının sahibidir.

## Yazar

Salih Said ÇATALBAŞ — saidcatalbas@gmail.com
