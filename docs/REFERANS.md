# myFoam — teknik başvuru kılavuzu

> Kısa tanıtım: [README.tr.md](../README.tr.md) · English: [README.md](../README.md)

myFoam, OpenFOAM iş akışının tamamını tek bir tarayıcı arayüzünden yürütür. Sırasıyla:

1. Geometri (STL/OBJ/VTK)
2. Mesh: blockMesh, snappyHexMesh, cfMesh veya içe aktarma
3. Fizik ve model seçimi
4. Sınır ve başlangıç koşulları
5. Sayısal şemalar ve çözüm ayarları
6. Seri/paralel çözüm
7. Görselleştirme, grafik ve dışa aktarma

Kendi **hata ayıklama motoru** var: sorunu dosya, sözlük yolu, satır, yama, alan ve 3B konum düzeyinde gösterir, nedenini Türkçe açıklar ve mümkünse tek tıkla düzeltir.

- **Bağımlılık yok:** Backend Python standart kütüphanesi ve numpy ile yazıldı. Frontend saf JavaScript ES modüllerinden oluşuyor; build adımı yok, CDN kullanılmıyor.
- **Hızlı:**
  - Mesh/alan okuyucu numpy ile çalışır ve ascii, binary ve gzip formatlarını destekler.
  - 3B görüntüleyici WebGL2 kullanır ve yalnızca bir şey değiştiğinde yeniden çizer; 1.5 milyon üçgenle bir kare yaklaşık 6 ms sürüyor.
  - Veri tarayıcıya ikili paketler halinde gönderilir.
- **Kayıpsız düzenleme:** Formlar OpenFOAM sözlüklerinde yalnızca değişen girdiyi yerinde günceller. Yorumlar, biçim, `#include` ve `$makro` satırları korunur. Her değişiklikten önce dosyanın otomatik yedeği alınır (Dosyalar → Geçmiş).

## Başlatma

### Windows: tek tık, kurulumsuz (önerilen)

`myFoam-<sürüm>-windows.zip` dosyasını açın ve `myFoam.exe`'yi çalıştırın. Başka hiçbir şey gerekmez: **WSL, OpenFOAM kurulumu, Python, yönetici izni veya internet gerekmez.** Klasörün içinde her şey var (`runtime\`):

| Klasör | İçerik |
|---|---|
| `runtime\openfoam\OpenFOAM-v2606` | OpenCFD'nin resmi Windows (mingw) derlemesi: 270 uygulama + kütüphaneler + tutorial'lar; derleme için başlıklar, `wmake`, çözücü kaynakları |
| `runtime\python` | Gömülü Python 3.12 + numpy (myFoam sunucusu) |
| `runtime\msmpi` | Microsoft MPI 10.1 x64 — paralel çalıştırma (kurulumsuz, yalnızca paylaşımlı bellek; güvenlik duvarı sorusu çıkmaz) |
| `runtime\tools` | MSYS2 bash/make + mingw64 GCC 16 — Derleyici paneli, kodlu BC/FO/fvOption, wmake |

- Sunucu yerli Windows'ta çalışır (`runtime\python\python.exe server\app.py`). Seri çözümler MPI'sız `Pstream` ile, paralel çözümler `mpiexec -n N` ile çalışır. OpenFOAM'un iki `libPstream.dll` sürümü (`bin\dummy`, `bin\mpi`) PATH ile seçilir.
- Vakalar `%USERPROFILE%\myFoam\cases`, ayarlar `%USERPROFILE%\.myfoam`, kendi kodunuz `%USERPROFILE%\myFoam\src` altında, kütüphaneleriniz `%USERPROFILE%\OpenFOAM\<kullanıcı>-v2606\platforms\win64MingwDPInt32Opt\lib` altında tutulur.
- **Windows'ta derleme:** OpenCFD Windows'ta derlemeyi desteklemez. myFoam bunu üç düzenlemeyle mümkün kılar:
  - **Büyük/küçük harf çakışmaları:** Windows dosya adlarında harf büyüklüğünü ayırmaz, OpenFOAM'da ise yalnızca harf büyüklüğüyle ayrılan ~130 başlık çifti var (`Vector.H`/`vector.H`, `Cloud.H`/`cloud.H`…). Paketlenen başlıklarda bu çiftler `_0`/`_1` ekiyle ayrılır ve tüm `#include` satırları yeniden yazılır. Ortak ada her iki varyantı `__has_include` ile içeren küçük bir birleşik başlık konur (`src\case-renames.txt`). Sistem başlıklarıyla çakışmalar (`<time.h>` → `Time.H`) için OpenFOAM dizinleri yalnız `-iquote` ile verilir (`wmake\rules\win64Mingw`): tırnaklı `#include`'lar sistem başlıklarından önce OpenFOAM'da, köşeli olanlar yalnız sistemde aranır. Aynı dizin `-idirafter` ile de verilirse GCC `-iquote` kopyasını atar ve OpenFOAM klasörleri dışındaki bir dosyanın `"Time.H"`'ı sistemin `time.h`'ına düşer.
  - **GCC sürümü:** OpenCFD ikilileri GCC 9.2 ile derlenmiştir. Paketteki GCC 16'nın libstdc++/libgcc/winpthread DLL'leri onların yerine konur (geriye uyumludur; eskileri `bin\esi-gcc9-runtime\`). Bütün testler bu hâliyle geçer.
  - **Köprüler:** OpenFOAM kodlu sınır koşullarını `cmd.exe` üzerinden `wmake` diye çağırır; `runtime\tools\cmd\wmake.cmd` bunu paketteki bash'e iletir. `tools\myfoam-run.sh`, `WM_*`/`FOAM_*` yollarını POSIX biçimine çevirir.
  - **Kodlu girdiler (codedFixedValue, coded FO, codedSource):** OpenCFD'nin Windows sürümünde `Foam::isAdministrator()` her zaman `true` döner. Bu yüzden `dynamicCode` güvenlik denetimi bu girdileri her kullanıcı için reddeder. myFoam bunu "blocked" diye bildirir ve aynı kodu Derleyici projesi olarak derlemeyi önerir (`coded-blocked-windows` teşhisi). Derleyici projeleri (wmake ile kendi BC/FO/çözücünüz) bu denetimden etkilenmez ve Windows'ta çalışır. Kodlu girdiler WSL modunda Linux'taki gibi çalışır.
- Yolu 150 karakteri aşan birkaç özel tutorial ve kaynak klasörü pakete alınmaz (Windows'un 260 karakter sınırı için; `tools\native\prune_long_paths.py`). Örnekler: adjoint topoloji optimizasyonu, atmFlatTerrain doğrulaması.
- Ölçülen değerler (2026-11):
  - Sıcak açılış ~6-9 s. İlk açılış ~60 s; bu süre Windows Defender'ın dosyaları ilk kez taramasından gelir.
  - cavity: icoFoam 2 s. pitzDaily: 150 iterasyon 21 s (seri).
- `myFoam.ini` (exe yanında), isteğe bağlı:
  - `port=8642`, `window=app|browser`
  - `runtime=<klasör>`: başka bir runtime klasörü kullanır
  - `mode=wsl` ya da `distro=<ad>`: eski WSL moduna geçer
- **Çalışma ortamının aranması:** exe önce `myFoam.ini`'deki `runtime=` klasörüne, sonra yanındaki `runtime\` klasörüne bakar. Bulamazsa daha önce gösterilen klasörü, exe'nin yanında ya da bir üst klasörde açılmış sürümleri (`myFoam-<sürüm>\runtime`, Explorer'ın "Tümünü ayıkla" düzeni `myFoam-<sürüm>-windows\myFoam-<sürüm>\runtime` dahil; en yeni sürüm seçilir) ve `%USERPROFILE%\myFoam-dagitim` klasörünü arar. Hiçbiri yoksa sessizce WSL'e geçmez, sorar: açılmış klasörü seç (yeri hatırlanır), WSL ile çalış ya da kapat.
- `myFoam.exe --plan <dosya>` kararı yazar (`decision=native`). `--selftest <dosya>` sunucuyu açar, denetler ve kapatır.

**Paketi üretmek (geliştirici; internet + bir kez WSL/Linux gerekir):**

```
powershell -ExecutionPolicy Bypass -File tools\native\build_runtime.ps1 -Work C:\mf-work -Out C:\mf-dist\myFoam-1.9.0\runtime
py -3 tools\native\prune_long_paths.py C:\mf-dist\myFoam-1.9.0\runtime 150
py -3 tools\native\build_cfmesh.py --runtime C:\mf-dist\myFoam-1.9.0\runtime --source <OpenFOAM-v2606.tgz> --out %USERPROFILE%\myFoam-dagitim\cfmesh-v2606\out
powershell -ExecutionPolicy Bypass -File tools\build_release.ps1 -OutDir C:\mf-dist -CfMesh %USERPROFILE%\myFoam-dagitim\cfmesh-v2606\out
```

- `build_runtime.ps1` şunları yapar:
  - Resmi OpenFOAM v2606 Windows paketini (SHA1), Python ve numpy'ı (SHA256) indirir.
  - MS-MPI x64'ü OpenCFD paketindeki `msmpisetup.exe` içinden çıkarır.
  - GCC'yi MSYS2 `pacman` ile kurar.
  - Başlıkları WSL'de `tools/native/mkdev.sh` ile hazırlar (lnInclude, harf çakışması düzeltmesi, wmake, çözücü kaynakları, `Make/options`).
  - `wmkdepend.exe`'yi Windows'ta derler.
- `build_cfmesh.py` cfMesh'i (OpenFOAM v2606 kaynak arşivindeki `plugins/cfmesh`, SHA256 sabitli) runtime'ın kendi bash + wmake + GCC'siyle derler; ağ ve WSL gerekmez:
  - Kaynağı kısa yollu çalışma klasörüne (`C:\mf-work\cfmesh`) açar; yalnız harf büyüklüğüyle ayrılan ya da klasör dışına çıkan girdileri reddeder.
  - Windows için hazırlar: `#include` adlarını `src\case-renames.txt`'e göre yeniden yazar, OpenMP'yi kapatır (runtime'da libgomp yok), hedefleri ve kütüphane yolunu çalışma klasörüne yöneltir. Hazırlanan ağaç `MYFOAM-CHANGES.txt` ile `cfmesh-src-v2606.zip` olur (GPL kaynağı; her Release'e eklenir).
  - Runtime'ın `wmake` klasörünü çalışma klasörüne kopyalayıp depodaki `tools\native\rules\win64Mingw` kurallarıyla derler (paketin göndereceği kurallar); runtime'a ve `%USERPROFILE%\OpenFOAM`'a yazmaz.
  - Programları `strip` edip `<out>\bin`'e, lisans ve `KAYNAK.txt`'yi `<out>\doc`'a toplar, `cfmesh-manifest.txt`'yi (kaynak ve zip özetleri, GCC, dosya özetleri, dışarıda kalanlar) yazar. Sıkıştırılmış pay 50 MB'ı aşarsa 3 ile durur. `--install` çıktıyı geliştirme runtime'ının `site` klasörüne de kurar (yalnız kendi kurduğu dosyaları değiştirir), `--skip <program>` bir programı dışarıda bırakır (cartesianMesh dışarıda bırakılamaz). `FMSToVTK` (FMS → VTK dönüştürücü, myFoam kullanmaz) her pakette dışarıda: geliştirme makinesindeki Kaspersky onu bağlanır bağlanmaz sezgisel olarak sildi (`VHO:Trojan-PSW.Win32.Convagent.gen`, hatalı alarm); exe'nin içinde olsa exe'yi de işaretletebilirdi. Derlemeden sonra okunamayan (silinmiş) program çökme yerine "derlenmedi" diye bildirilir. Strip `-o` ile çıktıya yazar, derlenen dosyaya dokunmaz; strip başarısızsa dosya olduğu gibi kopyalanır.
- `build_exe.ps1 -CfMesh <out>` cfMesh'i exe'nin çalışma ortamı katmanına koyar (`site\v2606\platforms\…\bin` ve `site\v2606\cfmesh`); `-CfMesh`'siz derleme yalnız geliştirme içindir. `build_release.ps1` `-CfMesh` olmadan durur, kopyalanan runtime'daki `site\v2606\platforms\…\bin` klasörünü önce boşaltır (geliştirme runtime'ına `--install` ile kurulmuş ya da artık derlenmeyen bir program pakete kaynaksız sızmaz), paketteki cfMesh'in exe'den geldiğini dosya özetleriyle denetler ve `cfmesh-src-v2606.zip`'i Release dosyalarına ve `SHA256SUMS.txt`'ye ekler.
- `-Work`/`-OutDir` bulut eşitlemeli klasörlerin (Google Drive/OneDrive) dışında olmalı.

### WSL modu (eski, isteğe bağlı)

myFoam hâlâ WSL içindeki bir OpenFOAM kurulumuyla da çalışabilir (`myFoam.ini`: `distro=Ubuntu-24.04` ya da `mode=wsl`, ya da çalışma ortamı bulunamadığında açılan pencerede "Hayır: WSL ile çalış" seçilirse). Gereksinimler: WSL içinde OpenFOAM v2606 (`/usr/lib/openfoam/openfoam2606`), `python3`, `python3-numpy`. `tools\distro\build_distro.ps1` ayrı bir "myFoam" WSL dağıtım paketi üretir. Bu yol yerli Windows modu yüzünden artık gerekmez.

Alternatif olarak:

```
start.bat                 (varsayılan: Ubuntu-24.04, port 8642)
start.bat Ubuntu-24.04 9000
```

Linux / WSL içinde:

```
./start.sh 8642     →  http://localhost:8642
```

Notlar:

- Vakalar varsayılan olarak hızlı Linux dosya sisteminde, `~/myFoam/cases` altında tutulur. Windows'tan `\\wsl.localhost\Ubuntu-24.04\home\<kullanıcı>\myFoam\cases` yoluyla erişilir. Vaka panelindeki "Explorer'da aç" düğmesi bu klasörü doğrudan açar.
- Birden fazla OpenFOAM kurulu ise (v2406, v2412, v2606, openfoam12…) Ayarlar'dan seçilebilir. Varsayılan v2606'dır.

## Paneller

| Panel | İçerik |
|---|---|
| **Vaka** | Vaka listesi ve arama. Yeni vaka sihirbazı: 20+ çözücü şablonu, türbülans modeli, duvar yaklaşımı, şema önayarı ve isteğe bağlı kutu mesh. Tutorial tarayıcı (tüm v2606 tutorial'ları). Vaka açma (WSL/Windows yolu), klonlama, yeniden adlandırma, temizleme, zip indirme, çöpe taşıma. **Hazır başlangıç vakaları** sekmesi (`/api/starters`, `server/starters*.py`): kategoriye göre kartlar, parametre formu (sayı/seçim/açık-kapalı, birim ve açıklamayla); Oluştur vakayı kurar, notları ve adım listesini gösterir, Çalıştır adımları tek iş olarak başlatır. Vakalar: AMI rotorlu karıştırma tankı, salınan silindir (mesh deformasyonu), overset silindir, yaylı silindirde girdap kaynaklı titreşim (6-DoF), parçacıklı kanal (MPPICFoam), metan–hava karşıt akış alevi (reactingFoam), kavitasyonlu venturi (interPhaseChangeFoam), soğuk duvarda yoğuşma (interCondensatingEvaporatingFoam). |
| **CAD** | Parametrik katı modelleme (ayrıntı aşağıda): **2B taslak düzenleyici** ve taslaktan çekme / döndürme / süpürme / loft; kutu, silindir, küre, koni, simit, boru, kama, profil çekme, döndürme ve STL içe aktarma. Birleştir/çıkar/kesiştir boolean işlemleri, doğrusal veya dairesel dizi, taşıma/döndürme/ölçek/ayna. Yüzeylere yama adı verilebilir. Sonuç kapalı STL olarak `constant/triSurface`'e yazılır. **Dirsek** ve kısmi döndürme, **akış alanı sihirbazı** (gövdeyi tünel/kanal kutusuyla çevreleyip çıkarır, yamalar hazır), yan yüz/kapak grup adlandırma, model birimi (m/mm), boolean uyarıları ve sürüm geçmişi. **Bölgelere ayır:** iç içe ya da birbirine değen gövdeler çok bölgeli (CHT) model için ayrı bölgeler olarak tutulur ve tek komutla dışa aktarılır. Ağır modeller arka planda hesaplanır; arayüz donmaz. |
| **Geometri** | STL/OBJ/VTK yükleme (sürükle-bırak). Kapalılık, açık kenar, alan/hacim ve bölge analizi. mm→m uyarısı. Dönüştürme (ölçek/öteleme/döndürme), surfaceCheck/Clean/Orient/SplitByPatch. surfaceFeatureExtract ve kenarların 3B gösterimi. **Birim satırı:** mm / cm / inç → m dönüştürme. İçe bakan normaller için uyarı ve tek tık düzeltme. Dönüştür / yönlendir / temizle işlemlerinden önce otomatik yedek ve "Geri al (son yedek)". |
| **Mesh** | **Mesh sonrası y+ raporu:** mesh üreten her işin (blockMesh, snappyHexMesh, cfMesh, içe aktarma…) sonuna otomatik bir "mesh özeti ve y+ tahmini" adımı eklenir. Bu adım hücre sayısını, her duvarın ilk hücre kalınlığını (Δy₁) ve tahmini y+ değerini (ortalama, min, maks) log'a yazar. Türbülans modeli ve `nut` duvar koşuluna göre değerlendirme yapar ve y+≈1 ile y+≈30 için gereken Δy₁'i verir. Aynı bilgi bildirim olarak gösterilir ve panelin üstünde kalır. Gövde duvarları düz levha, alanı boydan boya geçen duvarlar kanal korelasyonuyla hesaplanır. Hız `0/U` giriş koşulundan alınır; henüz yoksa panele girilen referans hız vakaya kaydedilir. **blockMesh:** geometriden otomatik arka plan kutusu (dış/iç akış), hücre boyutu, 2B, yüz yamaları, önizleme. **snappyHexMesh:** sihirbaz ve tüm ayarlar (geometri ve ilkel şekiller, yüzey/bölge/kenar inceltme, seviye→boyut tablosu, castellated/snap/katman/kalite parametreleri, seri/paralel çalıştırma). Sihirbaz blockMeshDict yoksa arka plan kutusunu da yazar. Geometri, arka plan kutusu ve nokta 3B görünümde gösterilir. **locationInMesh:** akışkan bölgesini seçersiniz (geometrinin dışı = dış akış, içi = iç akış). Nokta üç yoldan konur: otomatik bulma, koordinat yazma ya da **3B'de yüzeye tıklama**. Tıklamada nokta bakış ışını boyunca yerleştirilir: iç akışta tıklanan duvarın arkasındaki hacmin ortasına (ör. boru ekseni), dış akışta yüzeyle arka plan kutusu arasındaki boşluğa. Altındaki kontrol satırı şunları söyler: nokta hangi kapalı yüzeyin içinde ya da dışında, arka plan kutusunun içinde mi, en yakın duvara uzaklığı ve arka plan hücre boyutu, bir hücre yüzüne denk gelip gelmediği, yüzey kapalı mı. **Sınır tabakası / y+ tasarımcısı:** hedef y+ ↔ ilk katman kalınlığı iki yönlü hesaplanır (Re, Cf, uτ, δ; dış akış düz levha / iç akış boru korelasyonları). Katman sayısı, genişleme oranı ve toplam kalınlıktan herhangi ikisi verilince diğerleri çözülür; geçişe göre otomatik mod da var. Yüzey hücresine geçiş oranı, göreli/mutlak değerler, katman grafiği ve uyarılar gösterilir. Tek tıkla snappyHexMeshDict'e yazılır. **Duvar analizi:** mesh'teki gerçek ilk hücre kalınlıkları, tahmini ve ölçülen y+ (`-postProcess -func yPlus`), hedefe göre önerilen Δy₁. **blockMesh kademelendirmesi:** ilk hücre kalınlığından simpleGrading veya iki duvarlı çoklu grading. **İçe aktarma:** Fluent, Gmsh, UNV, STAR, ANSYS, CFX, Gambit, Netgen, TetGen, VTK, Plot3D, KIVA, EnSight, FIRE. **Araçlar:** checkMesh, transformPoints, renumberMesh, refineMesh, createPatch, topoSet, extrudeMesh (2B/kama), cfMesh ve herhangi bir uygulama. **Kalite:** checkMesh raporu ve sorunlu hücre kümelerinin 3B gösterimi. **Sihirbaz güvenlikleri:** çalıştırmadan önce tahmini hücre sayısı (500 bin üstü turuncu; 2 milyon ya da maxGlobalCells üstü kırmızı). Kapalı olmayan STL için kırmızı uyarı ("Onar" / "Yine de devam et"). locationInMesh seçilen akış tipiyle çelişirse "Mesh oluştur"un üstünde kırmızı uyarı ve tek tık düzeltme. Kapalı ve inlet/outlet yüzeyli bir STL (ör. CAD akış alanı) otomatik olarak iç akış olarak meshlenir; uzak alan yüzleri (sides, symmetry, inlet, outlet) arka plan çözünürlüğünde kalır, gövde yüzeyleri inceltilir ve katman alır. **Hedef y+:** akış hızı ve hedef y+ (1 / 30 / 100) girilirse ilk katman kalınlığı korelasyondan hesaplanıp mutlak boyutla yazılır. **Mesh sonrası denetim kartı:** yama başına katman kapsaması, Δy₁ aralığı, aşama süreleri; snappy sorunları (yanlış bölge, sızıntı, katman çökmesi, kalite hataları) ve önceki denemelerle karşılaştırma tablosu. **Paralel snappy** `decomposePar -copyZero` ile çalışır (yaklaşık 500 bin hücrenin altında seri daha hızlıdır). checkMesh hatalı hücre kümeleri Windows'ta da 3B çizilir. **cfMesh:** araçlar sekmesindeki cfMesh bölümü `system/meshDict` yazar ve seçilen mesher'ı çalıştırır; *Mesher* listesi yalnız ortamda bulunan programları gösterir (cartesianMesh yoksa bölüm yerine "kurulu değil" notu çıkar). Windows paketinde cfMesh exe'nin çalışma ortamı katmanıyla `runtime\openfoam\OpenFOAM-v2606\site\v2606\platforms\win64MingwDPInt32Opt\bin` klasörüne gelir (`FOAM_SITE_APPBIN`, PATH'te); lisansı ve kaynak notu `site\v2606\cfmesh\`. **Çok bölgeli sihirbaz:** CAD'den çok bölgeli dışa aktarılmış vakalarda snappyHexMesh sekmesi bölge sihirbazını açar: arka plan kutusu modelin çevresine kurulur (bütün yüzleri `background`), bütün yüzeylere ve kenarlara tek seviye uygulanır, seviye en dar bölgeye göre önerilir (kalınlık boyunca ≈ 4 hücre; 2'nin altı hata, 3,5'in altı uyarı), `locationsInMesh` bölge noktalarından yazılır. *Mesh oluştur* ardından `splitMeshRegions`, bölge alanları ve **bölge denetimi** (`chtCheck`) adımlarını ekler: hücresi olmayan bölge, duvar olarak kalan arayüz, başka bölgeye taşan yama ya da oluşmayan arayüz işi başarısız sayar. Bu vakalarda tek noktalı `locationInMesh` düzenleyicisi yerine bölge noktaları tablosu gösterilir. |
| **Bölgeler & İşlemler** | **Bölgeler:** cellZone/faceZone/pointZone ve set listesi; 3B gösterim, hacim/alan, yeniden adlandırma, silme, set↔zone dönüşümü, cellZone sınırından faceZone, faceZone'dan baffle (createBaffles), splitMeshRegions -cellZones. **Seçim oluşturucu:** kutu, küre/kabuk, silindir/halka, döndürülmüş kutu, yarım uzay, kapalı STL içi, yama komşusu, mevcut zone/set, alan değeri aralığı, büyütme ve az komşulu hücreler. Kaynaklar ekle, çıkar, kesişim ve ters çevir ile birleştirilir; canlı 3B önizleme topoSet ile birebir aynı hücreleri verir. Yüz seçiminde yama, kutu, küre, silindir, normal yönü ve STL içi kullanılır. Seçimden cellSet/cellZone, faceZone, setFields değerleri, yerel incelme (refineMesh), alt mesh (subsetMesh), yeni yama/yama bölme (createPatch) ve iç duvar (baffle) üretilir. **Mesh işlemleri:** taşı, döndür, ölçekle (alanlarla birlikte), aynala (mirrorMesh), yama birleştir/yeniden adlandır, autoPatch, mergeMeshes, renumberMesh. **Bölge fiziği:** MRF (rpm→ω, bölge merkezinden eksen), Darcy-Forchheimer gözenekli bölge (ölçülen Δp'den d/f hesabı), ısı/skaler kaynağı, ortalama hız sürücüsü. |
| **Çok Bölge (CHT)** | Yalnızca `chtMultiRegionSimpleFoam` / `chtMultiRegionFoam` vakalarında görünür. **Bölge listesi:** ad, tür (akışkan/katı), malzeme (hava, su; alüminyum, bakır, çelik, paslanmaz, silisyum, FR-4, cam, ABS, beton), başlangıç sıcaklığı ve katılar için hacimsel ısı üretimi (W, `system/<bölge>/fvOptions`). `constant/regionProperties` her zaman bu listeyle eşleşir; myFoam'a özgü bilgiler `.myfoam/cht.json`'dadır. **Hücre bölgeleri:** genel mesh'teki cellZone'lar ve hücre sayıları; zone'u olmayan hücreler seçilen akışkan bölgeye katılır (`system/topoSetDict.cht`). Zone'lar üç yoldan gelir: blockMesh + topoSet kutuları (yeni vaka sihirbazının "kanal + katı bloklar" seçeneği bunu hazır yazar), snappyHexMesh'te her bölgeye bir nokta (`locationsInMesh`, sihirbaz da bu noktaları kullanır) ya da zone'lu içe aktarılmış mesh. **Bölgelere ayır:** topoSet → `splitMeshRegions -cellZonesOnly -overwrite` → bölge alanları; bölgeler arası yamalar (`<a>_to_<b>`) sıcaklık için `compressible::turbulentTemperatureRadCoupledMixed` ile ısıl olarak bağlanır. **Arayüzler** listesi ve temas direnci (katman kalınlığı/iletkenliği). Üst çubuktaki **Bölge** seçimi Fizik, Sınır Koşulları, Başlangıç, Şemalar ve Çözüm Ayarları panellerinin hangi bölgenin dosyalarını (`0/<bölge>/`, `constant/<bölge>/`, `system/<bölge>/`) gösterdiğini belirler. Katı bölgelerde roller: yalıtılmış, sabit sıcaklık, ısı akısı, dış taşınım (h, T∞). Sonuçlar'da "Tüm bölgeler" sıcaklığı katı ve akışkanda tek renk ölçeğiyle gösterir (sınırlar ve kesit); prob ve çizgi grafiği bölgeler arasında kesintisiz ilerler. **Isı dengesi ve bölge sıcaklıkları** (`server/cht_balance.py`, `/api/cht/balance`): giren/çıkan ısı ve fark (≤ %2 "Dengede"; daha büyükse yakınsamamış olabilir uyarısı), ısı kaynakları, giriş/çıkışlarda ṁ·cp·(T−Tref), dış sınırlar, geçici çözümde depolanan ısı; ısıtılan katı denetimi; arayüz başına iki taraftaki ısı ve uyuşmazlık; duvar/arayüz tablosu (alan, Q, ışınım payı, ortalama ve tepe q, duvar sıcaklığı, h ve Nu; Tref varsayılanı kütle ağırlıklı giriş sıcaklığı, L varsayılanı girişin hidrolik çapı); bölge tablosu ve "En sıcak nokta" işaretçisi; "Isı akısına göre renklendir" her bölgeye `qWall` alanı yazar. **Isıl ışınım** bölümü (`server/cht_radiation.py`): akışkan bölge başına Yok / fvDOM (önerilen) / P1, soğurma katsayısı, nPhi×nTheta, çözüm sıklığı; her duvar, arayüz ve açıklık için salım katsayısı (malzemeden varsayılan, 13 yüzey bitişi önayarı). Uygula `radiationProperties`, `boundaryRadiationProperties`, G/IDefault ve qr alanlarını, arayüz `qr`/`qrNbr` bağlantısını, çözücü girdilerini ve şemayı yazar. P1 yalnız soğuran ortamlar içindir; sıcak ve yüksek salımlı katılarda fvDOM kullanılmalıdır. Paralel çalıştırmada `decomposePar`/`reconstructPar -allRegions`. **OpenFOAM CHT tutorial'ları:** Windows paketinde kaybolan sembolik bağlantılar (boş dosyalar) kopyalarken kardeş dosyalardan doldurulur; tutorial'ın `Allrun.pre` betiği Çalıştır panelinde ilk adım olarak önerilir; betiklerde OpenFOAM araçlarının CRLF çıktısı temizlenir; `changeDictionary` regex anahtarları açılarak Windows derlemesinin çökmesi önlenir. |
| **Fizik & Model** | Çözücü seçme/değiştirme (şablonlu geçiş). Laminer/RAS/LES ve 30+ model. Taşınım (Newtonyen ve Newtonyen olmayan, VOF fazları, Boussinesq). Termofiziksel özellikler (hazır akışkanlar ve tüm thermoType seçenekleri). Yerçekimi. MRF, fvOptions, dinamik mesh, radyasyon, SRF ve gözeneklilik şablonları. **Çözücü/model değiştirme kurulumu korur:** yeni alanlar 0/ dosyalarındaki giriş hızı, türbülans, sıcaklık ve çıkış basıncından türetilir. Kararlı ↔ geçici geçişte zaman ayarları (deltaT, adjustTimeStep, maxCo), kinematik ↔ Pa geçişinde p / p_rgh yeniden yazılır; kullanılmayan türbülans alanları kaldırılır. Neyin yenilendiği bildirilir; yedekler Dosyalar → Geçmiş'tedir. **Hareketli mesh** bölümü (`server/motionsetup.py`, `/api/motion`): hareket türü (sabit / katı cisim / overset / deforme / 6-DoF), katı cisim formu (cellZone ya da tüm mesh; dönme, açısal salınım, doğrusal salınım, öteleme; merkez, eksen, rpm, genlik, frekans), overset bölgeleri, AMI çiftleri, dönen bölgede AMI yoksa uyarı, "3B'de göster". **Parçacık / yanma / kavitasyon / faz değişimi** çözücülerinde (`server/mphys.py`) genel türbülans ve termofizik bölümleri yerine kendi bölümleri gelir: parçacık bulutu (enjeksiyon, boyut dağılımı, duvar etkileşimi), sürekli faz, yanma modeli ve reaksiyon katsayıları, kavitasyon modeli ve pSat, faz değişimi (TSat/pSat, model). Her yazmadan önce yedek alınır. |
| **Sınır Koşulları** | 3B ile senkron yama listesi (tıkla-seç, vurgulama). Mesh yama tipi düzenleme. **Rol atama:** hız/debi/basınç girişi, basınç çıkışı, serbest akış, duvar, hareketli/dönen/kaymalı duvar, atmosfer, simetri, empty, wedge; tüm alanların BC'leri otomatik üretilir. Alan bazında 65 BC tipi ve parametreleri. Regex/grup girdisi desteği. **Uygunluk uyarıları:** her yamada rozet ve tek tık düzeltme; çalıştırmayı durdurmaz (ayrıntı aşağıda). Sıkıştırılabilir ve ısı transferi çözücülerinde basınç mutlak Pa olarak sorulur (varsayılan 100000), diğerlerinde kinematik. Rol tahmini tek bir sunucu kuralından gelir (sides/top/bottom → kaymalı duvar). Giriş türbülans uzunluk ölçeği varsayılanı 0.07 × giriş hidrolik çapıdır. |
| **Başlangıç** | İç alanlar. Türbülans hesaplayıcı (k, ε, ω, νt, ν̃; iç alana ve girişlere uygular). setFields bölgeleri (3B önizlemeli). potentialFoam, mapFields, 0/0.orig yönetimi. Türbülans hesaplayıcıda "D_h'den hesapla" (giriş yamasından ℓ = 0.07·D_h). |
| **Şemalar** | 4 önayar. ddt, grad, div, laplacian, interpolation ve snGrad için açıklamalı seçenek listesi. Çözücü ve modele göre **eksik div terimlerini** kırmızı işaretleyip ekleme. wallDist. |
| **Çözüm Ayarları** | Lineer çözücüler (GAMG, PCG, PBiCGStab, smoothSolver…) ve parametreleri, Final kopyaları. SIMPLE/PIMPLE/PISO, residualControl, gevşetme katsayıları. PCG'nin asimetrik denklemde kullanımı uyarısı. |
| **Kontrol & FO** | Zaman ve yazma kontrolleri; adım, yazma ve disk tahmini. 28 fonksiyon nesnesi şablonu: forces, forceCoeffs, yPlus, probes, kesit, eş-yüzey, akım çizgisi, fieldAverage, surfaceFieldValue… |
| **Paralel** | decomposeParDict, çekirdek önerisi, decompose/reconstruct. Çalıştırmada np ile numberOfSubdomains otomatik senkronlanır. |
| **Çalıştır** | Vaka durumuna göre önerilen adım hattı, paralel seçeneği, kaldığı yerden devam veya temiz başlatma, çalıştırma öncesi ön kontrol. Canlı residual, Courant, min/maks, ilerleme ve kalan süre. "Yaz ve durdur" (stopAt writeNow) veya öldür. İş geçmişi. **Yakınsama özeti:** residualControl hedefleri residual grafiğinde kesik çizgidir; iş bitince "yakınsadı / yakınsamadı / ıraksadı" kararı, alan başına residual düşüşü ve izlenen büyüklüklerin (Cd, Cl, debi) oturup oturmadığı gösterilir. "Yaz ve durdur" çözüm yeni başlamışken de çalışır ve paralel çalışmada sonuçları birleştirir (reconstructPar); devam ederken processor* içindeki daha yeni zamanlar silinmez. Önceki çözücü logları `log.X.1…5` olarak saklanır, `-postProcess` işleri çözücü logunun üzerine yazmaz. İş durumu `logs/.job.json` içinde tutulur: sunucu yeniden açılırsa çalışan çözücü yeniden bağlanır; aynı vakada ikinci çözücü başlatılmaz. "Uzakta çalıştır…" Uzak Çalıştırma panelini açar. |
| **Parametrik Çalışma** | `server/study.py`. Parametreler: BC değeri (sayı, vektör büyüklüğü, bileşen, ham metin), viskozite, CHT ısı gücü, blockMesh hücre çarpanı, herhangi bir sözlük girdisi ya da **CAD parametresi** (aşağıda). Tam faktöriyel ya da tek tek (isteğe bağlı temel vaka). Varyantlar `<vaka>_study[_N]/` içinde kopyadır; temel vaka hiç yazılmaz. Sırayla ya da N tanesi aynı anda, isteğe bağlı MPI. Toplanan sonuçlar: residual ve yakınsama kararı, mühendislik özeti, FO son değerleri, alan min/maks (CHT'de bölge başına maks T), nokta probları, hücre sayısı, süre. Sıralanabilir tablo, sütun seçimi, CSV, parametreye karşı grafik. **Mesh bağımsızlığı (GCI, Celik vd. 2008):** r ≥ 1.3 ile 3–5 mesh (blockMesh hücre sayıları ölçeklenir, grading korunur; snappy'de arka plan mesh'i), p, φ_ext, e_a, e_ext, GCI_fine, yakınsama türü, asimptotik oran ve sade Türkçe karar. Kesintiye uğrayan çalışma "Devam et" ile sürer. **CAD parametresi (geometri):** vakaya gönderilmiş bir CAD modelinin adlı parametresi (`{kind: 'cad', model, name}`); her farklı CAD değer birleşimi bir geometridir (`study.json` `geometries: [{id: 'g01', values, ready}]`, en çok 50, tek model). Geometriler tarayıcıda üretilir: `web/js/cad/genworker.js` (`generate({model, values, imports, file})`, modül işçisi) modeli değerle yeniden kurar ve `buildPackage` paketini döndürür; panel her eksik geometriyi `POST /api/study/geometry {study|dir, gid, package}` ile yükler (`<çalışma>/geom/<gid>/`, yüz adları taban vakayla aynı olmalı). Eksik geometri varken çalıştırma reddedilir ("geometri bekleniyor"; *Geometriyi yeniden üret* yalnız eksikleri üretir). Varyant kurulurken (`server/geomvariant.py` `apply`) yüzey ve bölge STL'leri yerine konur, tek hex bloklu arka plan kutusu aynı hücre boyutuyla yeni yüzeye uydurulur (`fit_background`; 2B'de `mesh2d.setup` aynı h0 ile), snappy kutu inceltme bölgeleri geometriyle taşınır (`fit_boxes`), `locationInMesh` yeniden bulunur (`locate.suggest`); mesh yeniden kurulur (2B'de extrudeMesh + empty, bölgeler varsa topoSet + cadZonesCheck), eski mesh'in `cellLevel` / `pointLevel` alanları silinir. Koşullar (`_cad_target`): CHT değil, model gönderilmiş ve yüzeyi `constant/triSurface`'da, mesh türü snappy, 3B'de arka plan tek hex blok. Geometriler modelin taban vakaya **gönderilen** sürümünden üretilir: `POST /api/cad/export` gönderdiği modeli `cad/.exported/<model>.json` olarak saklar (parçalara / bölgelere ayrı dışa aktarma bu kopyayı siler), parametre listesi ve taban değerler buradan okunur ve çalışma oluşturulurken kopya `<çalışma>/geom/model.json` olarak dondurulur; panel modeli `GET /api/study/cadmodel?dir=` ile alır. `study/options` `cad` girdisinde `changed` (canlı model gönderilenden farklı) varsa düzenleyici uyarır. Geometri kimlikleri yol parçasıdır: `g\d{2,3}` dışındakiler reddedilir. |
| **Uzak Çalıştırma** | `server/remote.py`. Bağlantı profilleri `~/.myfoam/remote.json`'da (kullanıcı@sunucu, port, anahtar dosyası yolu, uzak klasör, OpenFOAM bashrc, ön komutlar, zamanlayıcı yok / SLURM / PBS, np, MPI komutu). Yalnız anahtarla giriş (`BatchMode=yes`), parola saklanmaz. "Bağlantıyı sına" işletim sistemi, çekirdek, OpenFOAM sürümü, çözücü/mpirun/sbatch varlığı ve boş alanı gösterir. Gönder: vakayı (isteğe bağlı mesh'le) yükler, betiği (önizlenebilir) başlatır; np > 1 ise decomposeParDict eşitlenir. Uzak işler listesi: durum, canlı residual, log kuyruğu, iptal, indirme (son ya da tüm zamanlar, postProcessing ve loglar; processor* hariç; yalnız vaka klasörünün içine açılır). |
| **Karşılaştır** | 2–4 vaka (etkin vaka, çalışma varyantları, diğer vakalar): residual üst üste, mühendislik özeti yan yana ve A'ya göre % fark (≥%5 vurgulu), çizgi boyunca alan, aynı mesh'teki vakalar için fark alanı istatistiği. Salt okunur. |
| **Rapor** | `server/report.py`. Açılıp kapatılabilen sekiz bölüm (veri yoksa kapalı), başlık, yazar, notlar, referans yoğunluğu, biçim (HTML + DOCX / yalnız HTML / yalnız DOCX), arayüz dilinde (Türkçe ya da İngilizce). Görüntü listesi: açıklama düzenleme, rapordan çıkarma, silme, "Geçerli 3B görünümü ekle". Raporlar `<vaka>/report/` altında; metinlerde kullanıcı klasörü ve bilgisayar adı gizlenir. |
| **Geçmiş** | `server/snapshots.py`. Vaka kurulumunun anlık görüntüleri (system, constant — mesh hariç —, 0, 0.orig, .myfoam): elle ya da riskli işlemlerden (şablon yenileme, çözücü/model değişikliği, şablondan sözlük, CHT bölge listesi, 0.orig → 0) önce kendiliğinden. Değişmeyen dosyalar sabit bağlantıdır (ek yer kaplamaz). Fark görünümü (dosya ve satır), tüm ya da seçili dosyaları geri yükleme (önce o anki durumun görüntüsü alınır), sabitleme, silme. |
| **Doğrulama Vakaları** | `server/validation.py`, `server/validation_data.py`. Vaka açmadan kullanılır. Yedi vaka, kaynakları ve toleranslarıyla: kapak sürüklemeli kavite Re 100 ve 1000 (Ghia vd. 1982), düzlem Poiseuille, Blasius düz levha (Cf ve benzerlik profili), Re 100 silindir (St, Cd; uzun), türbülanslı geriye dönük basamak (Driver & Seegmiller 1985, x_r/h; uzun), iki katmanlı kompozit duvar (CHT, analitik seri direnç). "Oluştur ve çalıştır", "Yeniden çalıştır", "Yeniden değerlendir"; sonuç: genel karar, ölçüt başına değer/referans/hata/tolerans, referans (kesikli) ve myFoam grafikleri. Son değerlendirme `<vaka>/.myfoam/validation.json`'da. |
| **Sonuçlar** | Zaman seçimi ve animasyon. Alan/bileşen seçimi, düzgün veya hücre renklendirme, renk aralığı. Kesit (düzlem/crinkle/clip), vektör okları. OpenFOAM ile akım çizgisi ve eş-yüzey (seed çizgisi 3B'den seçilebilir), postProcess fonksiyonları (yPlus, Q, vorticity…). İstatistik (min/maks konumu ve en yakın yama), nokta sorgu, çizgi grafiği. VTK/EnSight dışa aktarma, PNG. **Mühendislik özeti** (çözücüyü yeniden çalıştırmadan, yazılmış alanlardan): yama başına debi ve giren/çıkan dengesi; alan ve debi ağırlıklı p, toplam basınç, |U|, T; giriş → çıkış basınç düşümü (ρ girilirse Pa); duvar başına y+; otomatik dolan referans değerleri (Aref, lRef, |U∞|); basınç kuvveti ön izlemesi ve OpenFOAM `forces`/`forceCoeffs` ile viskoz dahil Cd/Cl (tek tık); CSV ve HTML rapor. 1 milyon hücrelik meshlerde çizgi grafiği, prob ve kırpma ızgara aramasıyla hızlıdır; ASCII mesh okuma ~10 kat hızlandı. **Parçacıklar** (Lagrange vakalarında): bulut seçimi, çapa / hıza / herhangi bir bulut alanına göre renk, nokta boyutu, istatistik; zaman seçimini izler. **Hareketli mesh:** her zamanda hareket etmiş noktalar okunur. **Animasyon dışa aktar:** GIF (kendi GIF89a kodlayıcısı) ya da WebM; zaman aralığı, her n'inci zaman, fps, genişlik. **Yüzey dağılımı:** duvar yaması + kesit düzlemi boyunca Cp, Cf, p, |τw|, wallHeatFlux, y+, T; yay uzunluğuna ya da eksene karşı; CSV, rapora ekle. **Sinyal spektrumu (FFT):** postProcessing zaman serilerinden genlik spektrumu, baskın frekans, tepe tablosu, Strouhal sayısı (L ve U düzenlenebilir); 5 periyottan kısa pencerede uyarı. |
| **Son İşlem Fonksiyonları** | `server/postproc.py`, `server/ext_post.py`, `web/js/panels/post.js`. OpenFOAM fonksiyon nesnesi kataloğu (ayrıntı aşağıda): türetilmiş alanlar, duvar büyüklükleri, kuvvetler, istatistikler, örnekleme, 3B görselleştirme ve serbest `-func`. Liste vakaya kaydedilir; çalıştırma tek iş olarak `postProcess` ve/veya `<çözücü> -postProcess` adımları üretir. |
| **Grafikler** | postProcessing tabloları (forceCoeffs, probes, fieldMinMax…) için sütun seçimi; logların residual ve Courant geçmişi. Zoom, log ölçek, PNG ve CSV. Yeniden çalıştırma / devam parçaları "Tüm çalıştırmalar" ile zamana göre tek grafikte birleşir. Log analizi önbelleklidir ve büyüyen logu artımlı okur. "Spektrum (FFT)" düğmesi sinyal spektrumu penceresini açar. |
| **Dosyalar** | Ağaç görünüm ve sözdizimi renklendirmeli editör (bul/değiştir, Ctrl+S). OpenFOAM'ın kendi ayrıştırıcısıyla doğrulama (`foamDictionary`). Geçmiş sürümler, log görüntüleyici. |
| **Derleyici** | Kendi sınır koşulu, fonksiyon nesnesi ve çözücünüz (wmake projeleri), kodlu nesneler (codedFixedValue/codedMixed, coded FO, coded fvOption) ve kütüphane yönetimi. Vaka açmadan da kullanılır; ayrıntı aşağıda. |
| **Teşhis** | Ön kontrol, iş ve log teşhisi, sistem sağlığı. Windows'ta logda hata mesajı bırakmadan çöken çözücüler (çıkış kodu 3, 0xC0000094 …) ıraksama olarak teşhis edilir. |

Üst çubuktaki dil düğmesi arayüzü Türkçe, İngilizce, Almanca, İspanyolca ya da Çinceye çevirir (menüler, paneller, sunucu mesajları, teşhis metinleri ve grafik etiketleri). Seçim saklanır. Çeviriler `web/js/i18n/<dil>.json` dosyalarındadır: İngilizce kaynak metinlerden `tools/i18n/batches.py`, diğer diller İngilizceden `tools/i18n/ml.py` ile üretilir; bir dilde eksik metin İngilizce görünür.

**Rehberli turlar** (`web/js/tour.js`, `tours.js`): üst çubuktaki **Rehber** düğmesi ilk vaka, CAD, CHT, sonuçlar gibi turları açar; her adım ilgili öğeyi vurgular. **Güncelleme:** Ayarlar → "Güncellemeleri denetle" yalnız basıldığında GitHub'a sorar; Windows paketinde yeni `myFoam.exe` indirilir, SHA-256 özeti denetlenir ve myFoam yeniden başlar (`server/updater.py`). Exe, `runtime\` klasörüne gereken dosyaları (kurallar, betikler, cfMesh) gömülü bir katmanda taşır ve ilk açılışta uygular (`runtime\.overlay-version`); katman güncelse açılışta dosyaların özetine yeniden bakılmaz.

3B görünüm her zaman sağda açıktır. Araç çubuğunda yön görünümleri, sığdırma, gösterim modu, renk haritası, kırpma düzlemi ve ekran görüntüsü bulunur. Sahne ağacından nesneler gösterilip gizlenebilir, opaklıkları ayarlanabilir. Bir yamaya tıklamak değerini gösterir. `F` tuşu görünümü sığdırır.

## CAD: geometriyi arayüzde çizmek

CAD paneli harici bir CAD programı olmadan akış geometrisi hazırlamak içindir. Modeller parametrik bir özellik ağacı olarak `<vaka>/cad/<model>.json` dosyasına otomatik kaydedilir.

- **Ekle menüsü ve seçime uyan işlemler:** bir şey oluşturan her şey tek **Ekle** menüsündedir: temel şekiller, hazır CFD şekilleri, taslak (XY/XZ/YZ düzlemi ya da bir gövde yüzü), taslaktan katı (çek, döndür, süpür, loft; taslak yoksa soluk) ve içe aktarma (STL/OBJ/VTK yüzeyi — doğrudan bilgisayardan yükleme dahil — ve eski nokta listesi profilleri). Ekle'nin yanında yalnız seçime uyan işlemler görünür (`web/js/cad/workflow.js` `selectionActions`): bir taslak → çek, döndür, taslağı düzenle; iki taslak → süpür, loft; üç ve fazlası → loft; bir gövde → radyus/pah, kabuk, ayna, dizi, hizala/yasla, (üst düzeydeyse) akış alanı, (üst düzey çıkarma ise) bölgelere ayır, kopyala; birden çok gövde (aynı üst düğümde) → birleştir, çıkar, kesiştir, hizala/yasla, (hepsi üst düzeydeyse) bölgelere ayır ve akış alanı; bölme seçiliyse yalnız bölgelere ekleme ve sil; her durumda sil.
- **Adımlar şeridi (çizimden mesh'e):** panelin başında dört satır (`stepStates`): ① **Geometri** (gövde ya da bölge sayısı ve kapalılık; açık / manifold-dışı kenar sayısı; boş sonuç; bütün gövdeler gizliyse bunu söyler), ② **Akış alanı** (modelde `inlet` ve `outlet` adlı yüzler varsa ya da çok bölgeliyse tamam; yoksa isteğe bağlı: dış akışta snappy sihirbazı arka plan kutusunu kendisi kurar), ③ **Sınırlar** (yama adları; adsız yüzler `wall` olur; çok bölgeli modelde giriş/çıkışı adsız akışkan bölge uyarısı), ④ **Mesh** (gönderilmedi / gönderildi / sonra değişti / dosya triSurface'te yok; kayıt yokken dosya varsa "güncelliği bilinmiyor"). Her satırın düğmesi o işi yapar: Ekle, *Akış alanı…* (seçim yoksa bütün görünür gövdeler), *Yüz seçerek adlandır*, **Mesh'e gönder**. Mesh'e gönder tek bölgeli modelde STL'i `constant/triSurface/<ad>.stl` olarak yazar (yüzey kapalı değilse önce sorar), çok bölgeli modelde *Çok bölgeli olarak dışa aktar* ile aynı işi yapar, sonra Mesh panelinin snappyHexMesh sekmesini açar. Gönderim modelde `exported: {file, sig}` olarak saklanır (`sig` = `modelSig(model, ev)`: birim, görünür üst düzey gövdelerin değerlendirici anahtarları — geometri, kullanılan taslaklar, içe aktarılan dosyanın sürümü — ve taslak dışı düğümlerin ad / yüz adı / bölge ayarlarının FNV-1a özeti; dosya adı, kullanılmayan taslaklar, kısıtlar ve gizli gövdeler sayılmaz); kayıt modele yalnız yazım başarılı olunca girer. Geri al/yinele ve sürüm geri yükleme bu kaydı korur, böylece geri alınan değişiklik "gönderildi" durumuna döner. Gönder düğmesi önce sonucun güncelliğine bakar (`Evaluator.isReady`; çok bölgeli yol birleşimi hesaplamadığı için `{ result: false }`). triSurface'te başka yüzeyler varsa (snappy sihirbazı hepsini meshler) şeridin altında adlarıyla yazılır.

- **Gövdeler:** kutu (merkez + boyut ya da min/maks köşe), silindir, küre, koni/kesik koni, simit, boru, kama, **profil çekme** (x–y noktalarından) ve **döndürme** ((r z) profilinin z ekseni etrafında 360° döndürülmesi). `constant/triSurface` içindeki bir STL de gövde olarak alınabilir. Segment sayısı yüzey pürüzsüzlüğünü belirler.
- **İşlemler:** ∪ birleştir, − çıkar, ∩ kesiştir. Gövdeler Ctrl+tık ile seçilir; çıkarma işleminde ilk seçilen hedeftir. İşlenenler boolean düğümünün altında saklanır, sonradan düzenlenebilir, sırası değiştirilebilir ya da işlem çözülebilir. Seçili işlemin işlenenleri 3B'de saydam gösterilir (hedef sarı, çıkarılan kırmızı). Doğrusal ve dairesel **dizi**, kopyala ve sil de vardır.
- **Bölgelere ayır (çok bölgeli model, CHT):** çıkarma tek katı bırakır; *Bölgelere ayır…* ise seçili gövdeleri birbirini kesmeyen ayrı bölgeler olarak tutar (`partition` düğümü). Kesişen hacim listede **altta** olan gövdede kalır, üsttekiler ondan oyulur: dış silindir üstte, iç silindir altta ise üstteki boru cidarı, alttaki akış hacmi olur. Daha önce yapılmış bir çıkarma, işlem düğümünün özelliklerindeki *Bölgelere ayır…* düğmesiyle ya da satır menüsünden bölmeye çevrilir; *Bölmeyi çöz* geri alır. Her bölgenin adı (OpenFOAM bölge klasörü) ve türü (akışkan/katı) düğümün özelliklerinde verilir; sıra ↑/↓ ile değişir. Bölgeler 3B'de türüne göre renklendirilir; *Sonuç* bölümü bölge başına hacmi, en dar kalınlığı ve komşularla ortak alanı listeler. İki bölgenin ortak yüzeyi *Sınırlar* listesinde `arayuz_<a>_<b>` adıyla **arayüz** olarak görünür ve adlandırılamaz. Çekirdek: `kernel.js` `outside` / `insideOrOn` / `interiorPoint`, `model.js` `regionsOf` / `regionSurface` / `regionExport`.
- **Çok bölgeli dışa aktarma:** *Çok bölgeli olarak dışa aktar* (`POST /api/cad/export_regions`) tek bir STL yazar: her yama ayrı `solid`, her arayüz dosyada **yalnızca bir kez**. Bölge listesi `.myfoam/cht.json`'a işlenir; her bölge için duvarlardan en uzak iç nokta `locationsInMesh` için saklanır. Tek bölgeli vakada onay penceresinden sonra vaka yerinde CHT'ye dönüştürülür (`server/cht.py` `convert_case`): çözücü `chtMultiRegionSimpleFoam` / `chtMultiRegionFoam` olur, bölge sözlükleri yazılır, tek bölgeli `0/` dosyaları ve `constant` sözlükleri yedeklenip kaldırılır, önce anlık görüntü alınır; sonuç zaman klasörleri varsa silineceği açıkça sorulur. Yeniden dışa aktarmada adı ve türü değişmeyen bölgelerin malzemesi, başlangıç sıcaklığı ve ısı kaynağı korunur; türü değişen bölgenin alan dosyaları yeniden yazılır.
- **Bölge modeli denetimleri:** listedeki "en dar yer" bölgenin **en ince** yerindeki kalınlıktır (kanatçık, sac, gövde ile duvar arasındaki aralık); mesh sihirbazı seviyeyi buna göre önerir. Bir bölge altındaki gövdelerce birbirine değmeyen hacimlere bölünmüşse (`kernel.js` `lumps`) ya da modelde birden çok görünür bölme varsa dışa aktarma reddedilir ve neden hata kutusunda gösterilir (`regionSurface` → `blockers`). İkinci kez *Bölgelere ayır…* seçili gövdeleri var olan bölmeye ekler; bölme düğümü çoğaltılamaz. Bölge ve arayüz adları büyük/küçük harften bağımsız olarak benzersizdir; Windows aygıt adları (`nul`, `con`…) bölge adı olamaz.
- **Dışa aktarma korumaları (sunucu):** vakada iş çalışırken dışa aktarma 409 verir; girdiler hiçbir dosya değişmeden önce doğrulanır; dönüştürmede `processor*` içindeki sonuçlar da zaman klasörü sayılır ve eski ayrıştırma kaldırılır; hücre bölgesi tanımlayan `system/topoSetDict` yedeklenip kaldırılır (`removedTopoSet`); kopyalanan vaka `.myfoam/cht.json` kaydını korur. Bölge denetimi (`chtCheck`) `split_steps` içindedir, dolayısıyla Mesh, Çok Bölge ve Çalıştır panellerinin hepsinde çalışır. Paralel çalıştırma için her bölgeye `system/<bölge>/decomposeParDict` yazılır (`cht.sync_decompose`; `decomposePar -allRegions` bunu ister).
- **Dönüşümler:** öteleme, x→y→z sırasıyla döndürme (derece), eksen başına ölçek ve negatif ölçekle ayna. Silindir benzeri gövdelerde tek tıkla eksen X/Y/Z yapılabilir.
- **Girdi:** sayı alanları `0.5/2`, `2*pi*0.1` gibi ifadeleri kabul eder. ↑/↓ ile değer artar veya azalır (Shift ×10, Alt ÷10). Kısayollar: Ctrl+Z / Ctrl+Y (200 adım), Delete, Ctrl+D, Esc. 3B görünümde tıklayarak seçim yapılır.
- **Sınırlar (yüzey adları = yamalar):** "Sınırlar" bölümünde **Yüz seçerek adlandır**'a basın ve 3B görünümde yüzlere tıklayın (Ctrl+tık: birden çok yüz). Seçili yüzlere ad yazın ya da hazır adlardan birini seçin (`inlet`, `outlet`, `walls`, `symmetry`…). Boolean sonucundaki yüzler de tıklanabilir: her üçgen hangi gövdenin hangi yüzünden geldiğini bilir (ör. "kanal · x min", "engel · yan yüzey"). Aynı adı taşıyan yüzler tek yama olur. Liste her yamanın yüz sayısını ve alanını gösterir; satıra tıklamak o yamanın yüzlerini seçer, kalem simgesi yamayı yeniden adlandırır. Ad verilmeyen yüzler gövdenin adını alır. Adlar geometriyi değiştirmez, bu yüzden yeniden adlandırma boolean hesabını yeniden yaptırmaz. Gövde özelliklerinde yüzleri tek tek ("alt kapak", "x min"…) adlandırmak da mümkündür.
- **snappyHexMesh'te yama adları:** CAD'de verilen adlar çok parçalı STL'de ayrı `solid` olarak yazılır. Sihirbaz `geometry { <dosya> { regions { inlet { name inlet; } … } } }` yazdığı için yamalar `model_inlet` değil, tam olarak `inlet`, `outlet`, `walls` adını alır. `inlet`/`outlet` adlı olanlar `patch`, diğerleri `wall` olur. Arka plan kutusunun bir yamasıyla ya da başka bir STL'in bölgesiyle aynı adı taşıyan bölge, karışmasın diye `<geometri>_<bölge>` olarak kalır.
- **Akış alanı (tünel/kanal):** "Akış alanı…" seçili gövdeyi bir kutuyla çevreler ve çıkarır (tek geri alma adımı). Dış akışta giriş/çıkış/yan/üst/alt payları gövde boyutunun katı olarak verilir; zemin (ground) ve simetri düzlemi seçilebilir. Yamalar hazırdır: x min = `inlet`, x maks = `outlet`, diğer yüzler `sides` (kaymalı uzak alan), gövde yüzeyleri kendi adlarıyla. snappyHexMesh sihirbazı bu STL'i tanır ve iç akış olarak meshler. İç akış seçeneği gövdeyi ince bir kutuyla sarar (yanlar `walls`).
- **Hazır CFD şekilleri:** Ekle → *Hazır CFD şekilleri* (`web/js/cad/shapes.js`, model düğümü şeklin adıyla). Akış +x yönündedir; yüzler hazır adlıdır, gövde doğrudan Mesh'e gönderilebilir (dış akış gövdeleri önce Akış alanı ister).

  | Şekil | Parametreler | Yüz adları |
  |---|---|---|
  | NACA kanat profili | 4 haneli kod (kamber %, kamber konumu, kalınlık %), veter, açıklık (z), hücum açısı (çeyrek veter etrafında), sonlu firar kenarı kalınlığı (`te`, % veter), yüzey başına nokta (kosinüs aralıklı) | `airfoil` (yüzey ve uçlar) |
  | Düz boru (akış hacmi) | çap, boy, segment | `inlet`, `outlet`, `wall` |
  | T / Y-bağlantı (akış hacmi) | ana boru çapı / boyu, dal çapı / boyu (ana eksenden), dal açısı (20°–160°), dal konumu (0–1), dal girişi ya da çıkışı | `inlet`, `outlet`, `inlet2` ya da `outlet2`, `wall` |
  | Venturi / lüle | giriş / boğaz / çıkış çapı; giriş, daralma, boğaz, genişleme, çıkış boyları (çıkış çapı = boğaz ve genişleme 0 → lüle) | `inlet`, `outlet`, `wall` |
  | Geçiş / difüzör (akış hacmi) | giriş ve çıkış kesiti (daire / dikdörtgen), çap veya genişlik × yükseklik, geçiş ve düz uç boyları, eksantrik kayma (`dy`, `dz`) | `inlet`, `outlet`, `wall` |
  | Kollektör / dağıtıcı (akış hacmi) | ana boru çapı / boyu, dal sayısı (2–32), dal çapı / boyu, kapalı uç seçeneği, dal uçları giriş/çıkış | `inlet`, `outlet` (açıksa), `outlets`/`inlets`, `wall` |
  | Helisel boru / serpantin (akış hacmi) | sargı yarıçapı, boru çapı, hatve, sarım sayısı, düz giriş/çıkış uçları | `inlet`, `outlet`, `wall` |
  | Kanatçıklı soğutucu (katı) | taban genişliği / boyu / kalınlığı, kanatçık sayısı / kalınlığı / yüksekliği | `base`, `heatsink` |
  | Dirsek (akış hacmi) | R, r, açı (< 360°), giriş ve çıkış düz bölümleri | `inlet`, `outlet`, `wall` |

  Geçersiz ölçüler (ör. dal çapı ana borudan büyük, kanatçıklar tabana sığmıyor, kendini kesen NACA profili) düğümde notla gösterilir, model bozulmaz. Testler: `tests/cad/test_shapes.mjs` (hacimler, kapalılık, yüz adları, ölçü denetimleri).
- **2B vakalar:** *Akış alanı…* penceresindeki **2B (XY)** seçeneği gövdenin z ortasından *dilim kalınlığı* kadar ince bir alan alır (`addTunnel(..., { twoD: true, T })`; gövde z'de dilimin en az iki katı uzun olmalı; varsayılan T = `sliceDefault`: min(xy boyunun %5'i, z yüksekliğinin yarısı), aşağı yuvarlanır); z yüzleri `back` / `front` olur. 2B dış akışta *Zemin* açıkken *Zemin aralığı* (`gap`, gövde boyu katı) zemini gövdenin altından o kadar aşağı koyar; aralık 0 iken alt yüzü düz olmayan gövde (kanat, silindir: `flatBase` denetimi, tabandaki her köşe tamamı tabanda bir poligonda olmalı) reddedilir, çünkü zemine yalnız bir çizgide değer ve yüzey kapanmaz. XY düzlemindeki bir taslak da *2B akış alanı* olarak çekilebilir (simetrik çekme, kapaklar back / front; engeller ondan çıkarılır). Model 2B ise (`isTwoD`: görünür her üst düzey gövde 2B işaretli, bölme yok) Adımlar şeridi "2B" der; *Mesh'e gönder* `POST /api/cad/export`'a `twoD: {z0, z1}` ekler ve vakaya 2B kaydı yazılır (`server/mesh2d.py`, `.myfoam/meshintent.json` içinde `twoD`; kayıttaki dosya adı okunurken de doğrulanır, yol içeren ad yok sayılır; 3B dışa aktarma, *Gövdeleri ayrı yaz* ya da çok bölgeli dışa aktarma kaydı siler). Aynı dosya aynı dilimle ve aynı xy boyutuyla yeniden gönderilirse kurulum korunur: kapaksız kopya yeni yüzeyden aynı uzatmayla (kayıttaki `zr`) yeniden yazılır, kutu, extrudeMeshDict ve snappyHexMeshDict geçerli kalır (kayıttaki `xy`, kutunun kurulduğu yüzey boyutu); başka her durumda kopya silinir ve sihirbaz yeniden istenir. snappyHexMesh sihirbazı bu durumda **2B (XY, tek hücre kalınlık)** anahtarını gösterir; Oluştur `POST /api/mesh2d/setup` çağırır: dilimin kapaksız, z'de uzatılmış bir kopyası (`<model>_2d.stl`, z0…z1 → min(z0, z1−h0)…z1+3·h0, xy değişmez) yazılır; arka plan kutusu (blockMeshDict) dilimin üstünde z1…z1+2·h0 aralığında küp hücrelerle kurulur (h0 = min(√(sx·sy/20000), min(sx, sy)/10), nz = 2; yamalar `background` duvar, `back` zmin, `front` zmax); `extrudeMeshDict` `back` yamasından (0 0 −1) yönünde dilim kalınlığı kadar tek katman çeker. snappy sözlüğünde kenar inceltmesi yoktur (`features ()`, `implicitFeatureSnap`); `locationInMesh` sunucuda kutunun içine konur (`locate` 2B yolu: iç/dış denetimi dilim ortasında yapılır). *Mesh oluştur* (Mesh ve Çalıştır panelleri; paralelde reconstructParMesh'ten sonra) blockMesh → snappyHexMesh → **extrudeMesh** → `mesh2DEmpty` (front / back mesh'te ve 0/ alanlarında `empty`, extrude öncesi bilgi alanları ve `0/polyMesh` kaldırılır) → checkMesh sırasını kurar; sonuç tek hücre kalınlığında, noktaları tam z0 ve z1'de olan bir mesh'tir. Hücre tahmini 2B'de 2B hücre sayısını ve snappy'nin ara (3B) mesh boyutunu verir (`meshdiag.estimate_2d`). 3B gönderimden sonra kalan 2B kutusu meshlenmez: snappy sekmesi uyarır, *Mesh oluştur* reddeder ve sihirbazı yeniden çalıştırmayı önerir. Rotalar: `GET /api/mesh2d?case=` (`{record, active, slab, side, dicts}`), `POST /api/mesh2d/setup` (`{case, h0?}` → kutu, hücre sayısı, kalınlık, kopya dosyası, bölgeler).
- **Ölçüm aracı:** araç çubuğunda **Ölç** (M) (`web/js/cad/measure.js`, DOM'suz). Kipler: iki nokta arası mesafe (köşeye yakın tık köşeye yapışır; dx/dy/dz ile), kenar uzunluğu (yakındaki keskin kenar), yüz alanı ve normali (düz değilse yalnız alan), iki düz yüz arası açı, gövde bilgisi (boyut, min/maks köşe, hacim, alan) ve iki gövde arası en kısa boşluk ("değiyor" / "kesişiyor" ayrımıyla). Sonuçlar modelin biriminde listelenir ve sahnede çizilir; *Temizle* ya da aracı kapatmak (Esc) siler. Ölçüm modeli değiştirmez, geri alma geçmişine girmez.
- **Bölge gövdeleri (inceltme / MRF / gözenekli):** bölmesi olmayan modelde üst düzey bir gövdenin Özellikler'inde **Bölge rolü (mesh)**: *Yok (katı gövde)*, *İnceltme bölgesi*, *Dönen bölge (MRF)*, *Gözenekli bölge* (`node.role = {kind: 'refine'|'mrf'|'porous', …}`; varsayılanlar `model.js` `ROLE_DEFAULTS`: inceltme `level 2`; MRF `rpm 1000, level 0, auto` — *Eksen ve merkez otomatik*: silindir/koni kendi ekseni, döndürme döndürme ekseni, başka gövde z ekseni ve sınır kutusu merkezi; gözenekli `dir, dp, U, L (boş → gövdenin akış yönündeki boyu), model inertial|viscous, aniso, rho, level`). Rolü olan gövde yarı saydam rol renginde çizilir, akış alanından çıkarılmaz, ana yüzeye girmez; kapalı olmalı, bölge gövdeleri birbirini kesmemeli, 2B'de dilimi boydan boya kesmeli ve MRF ekseni z olmalı (`web/js/cad/package.js` `buildPackage` denetler). *Mesh'e gönder* paketi (`buildPackage(model, ev, {file, named})` → `{file, stl, info, twoD, zones, hiddenZones, errors, warnings}`, uzunluklar SI) ana yüzeyi ve her bölge için ayrı `constant/triSurface/<ad>.stl` yazar; kayıt `.myfoam/cadzones.json` (model, her bölge: ad, dosya, tür, seviye, MRF {omega rad/s, axis, origin, dönen / duran yamalar}, gözenekli {d, f, e1, e2}, `generated` girdi adları). Sözlükler (`server/cadzones.py`): snappyHexMeshDict'te `geometry` + seviye > 0 ise `refinementRegions` (mode inside; 2B'de bölgenin uzatılmış kopyası `<ad>_2d.stl`), `system/topoSetDict.cadZones` (searchableSurfaceToCell → cellSet → setToCellZone), `constant/MRFProperties` içinde `MRF_<ad>` (bölgenin tamamen içinde kalan adlı yüzler döner, kısmen içeridekiler `nonRotatingPatches`), fvOptions'ta `porosity_<ad>` (explicitPorositySource, DarcyForchheimer; d / f Bölgeler panelindeki formülle Δp, U, L, ρ ve vakanın ν'sünden; ν bulunamazsa 1.5e-5 ve not). Bir sonraki yazım `generated` listesindeki ama artık üretilmeyen girdileri siler, elle yazılmış girdilere dokunmaz; 3B / 2B / çok bölgeli dışa aktarma bölgesiz model gönderilince kaydı ve girdileri temizler. Mesh ve Çalıştır panelleri mesh'ten (2B'de extrudeMesh + empty'den) sonra `topoSet (CAD bölgeleri)` ve `cadZonesCheck` (her cellZone'un hücre sayısı; boşsa günlükte uyarı) ekler; `cadzones.summary` hücresi olmayan MRF / gözenekli bölgeleri `emptyZones` ile verir ve kabuk (`main.js` `checkZoneCells`) `cadZonesCheck` adımı biter bitmez, çözücüden önce bunları adlarıyla uyarı olarak gösterir. Gizli bölge gövdeleri gönderilmez: `buildPackage` onları `hiddenZones: [{name, kind}]` ile bildirir ve CAD paneli göndermeden önce sorar (vakadaki girdileri bu gönderimle silinir). Bölgeler panelinde bu girdiler "CAD'den" işaretlidir; seçili çözücü MRFProperties ya da fvOptions okumuyorsa CAD panelinde uyarı çıkar. `locate.py` bölge STL'lerini `locationInMesh` adaylarından hariç tutar. Rotalar: `GET /api/cadzones?case=` (`{record, files, summary}`), `POST /api/cadzones/apply {case}` (sözlükleri kayıttan yeniden yazar).
- **Model parametreleri ve ifadeler:** Özellikler'in **Parametreler** bölümü (`web/js/cad/params.js`, DOM'suz): `model.params = [{name, expr}]`, ad harf ya da _ ile başlar, ayrılmış adlar (`pi`, `sqrt`, `abs`, `sin`, `cos`, `tan`) kullanılamaz. Güvenli ifade ayrıştırıcı (Function / eval yok; + − * / ^, parantez, tek değişkenli fonksiyonlar). Gövde ölçü kutuları ve taslak ölçüleri ifade kabul eder; ifade `node.expr = {'<yol>': '<ifade>'}` (ör. `params.r`, `tf.t.0`, `role.rpm`) ya da taslak kısıtının `.expr` alanında tutulur, değer düğümde de yazılıdır (eski model aynen çalışır). `applyParams(model)` saf: `{model, values, errors, conflicts}`; parametre değişikliği tek geri alma adımıdır, taslak ölçüsü çözülemezse değişiklik geri alınır. Yeniden adlandırma ifadeleri günceller (`renameParam`), silme kullanım listesini sorar ve alanları o anki değerde sabitler (`unbindParam`). Bilinmeyen ad, döngüsel tanım ve sözdizimi hataları parametrede ve alanda gösterilir.
- **Gövdeyi izleyen akış alanı:** *Akış alanı…* paylarını tünel kutusunun `follow` alanında saklar (*Gövdeyi izle* varsayılan açık): çıkarma düğümünün ilk çocuğu `follow`'lu kutuysa Evaluator kutuyu öteki çocukların o anki sınır kutusundan yeniden kurar (`_followKids`), gövde elle ya da parametreyle büyüyünce alan da büyür. Kapatınca kutu şimdiki boyutunda sabitlenir.
- **Taslaklar (2B düzenleyici):** Ekle → Taslak bir düzlem seçer: XY (normal +z), XZ (normal −y; u = x, v = z), YZ (normal +x) ve düzlem kaydırması ya da 3B'de tıklanan bir gövde yüzünün düzlemi. Düzenleyici tam ekran açılır. Çizim araçları: çizgi, üç noktalı yay, merkezli yay, daire, iki köşeden ve merkezden dikdörtgen, düzgün çokgen, eğri (merkezcil Catmull–Rom) ve nokta; herhangi bir varlık **yardımcı** (X) yapılabilir. Düzenleme: köşe yuvarlama, pah, kırpma, aynalama, kapalı döngü ofseti, taşı/kopyala, döndür, sil; geri al/yinele (Ctrl+Z / Ctrl+Y). Yakalama uç, orta, merkez, çeyrek ve kesişim noktalarına ve ızgaraya yapışır, yatay/dikey hizayı tahmin eder (Alt basılıyken kapalı). Koordinatlar yazılarak da girilir: `x y`, `@dx dy`, `@uzunluk<açı` ya da tek bir uzunluk/yarıçap. Seçili varlığın uç noktaları, merkezi, yarıçapı ve açıları yan panelde sayıyla düzenlenir; bir uç sürüklendiğinde ona bağlı uçlar da taşınır. Kapalı döngüler çift-tek kuralıyla bölgelere ayrılır (delikler ve adacıklar); açık uçlar, dallanmalar ve kesişen kenarlar kırmızı işaretlenir. İçe aktarma: nokta listesi ve DXF (LINE, ARC, CIRCLE, bulge'lı LWPOLYLINE; mm ölçeği). Geometri tam (yay merkezi, yarıçap) saklanır; çokgenleştirme yalnızca katı oluşturulurken, taslağın eğri çözünürlüğü ayarıyla (tam çember başına segment ya da kiriş toleransı) yapılır.
- **Taslak araç çubuğu:** araçlar başlıklı gruplardadır (Çizim, Düzenle, Kısıt, Seçili); bir aracın üstüne gelince adı, kısayolu ve kullanımı gösterilir. Varlık seçiliyken yan paneldeki Seçim bölümü yalnız seçime uyan kısıtları "Kısıt ekle:" satırında listeler (`web/js/cad/constools.js` `applicableCons`: ör. tek çizgi → yatay/dikey; iki çizgi → yatay, dikey, paralel, dik, eşit; çizgi + daire → teğet; iki nokta + çizgi → simetrik); tıklamak kısıtı seçime uygular.
- **Kısıtlar ve ölçüler:** araç çubuğunun Kısıt grubunda **Ölçü** (D) ve geometrik kısıtlar vardır: yatay (H), dikey (V), çakışık, eğri üzerinde, paralel, dik, teğet, eşit (E), eşmerkezli, orta nokta, simetrik, sabit. Kısıt aracı önce seçili varlıklara uygulanır (ör. iki çizgi seçip E); seçim yoksa varlıklar sırayla tıklanır, x/y eksenleri ve orijin de seçilebilir. Ölçü aracı seçime göre türü belirler: çizgi → uzunluk, daire → çap, yay → yarıçap, iki nokta → uzaklık (yazı iki noktanın yanına konursa dikey, üstüne konursa yatay, çapraza konursa hizalı), nokta–çizgi ya da nokta–daire → uzaklık, iki çizgi → açı. Yazı yerleştirilince değer kutusu açılır (ifade yazılabilir); ölçü yazısı sürüklenerek taşınır, çift tıkla değiştirilir. Çizerken yatay/dikey çizgi, dikdörtgen kenarları, merkeze yakalanan uçlar ve köşe yuvarlamanın teğetleri kendiliğinden kısıtlanır ("Otomatik kısıt" ile kapatılır). Köşe yuvarlama ve pah, köşedeki ölçüler kaybolmasın diye köşeyi yardımcı bir nokta olarak tutar; kırpma ve silme, artık var olmayan uçlara bağlı kısıtları kaldırır. Kısıtlı taslakta sürükleme ve yan paneldeki sayısal düzenleme çözücüden geçer: sabitlenmiş nokta taşınmaz, bir ölçünün sürdüğü uzunluk/yarıçap alanı ölçüyü değiştirir, kısıtların izin vermediği değişiklik ilgili kısıtlar söylenerek reddedilir. Durum satırı kalan serbestlik derecesini gösterir; tam tanımlı varlıklar yeşil, çelişen ya da gereksiz kısıtlar kırmızı çizilir. Taslağı aşırı kısıtlayacak bir ölçü için **referans ölçü** (yalnız gösterilen, değeri ölçülen) önerilir; çelişen ya da yeni bir şey söylemeyen geometrik kısıt eklenmez. Yan paneldeki "Kısıtlar" listesi seçili varlığın (seçim yoksa tümünün) kısıtlarını gösterir; ölçü değerleri buradan da değişir. CAD panelinde taslağın özellikleri tanımlılık durumunu ve **Ölçüler** listesini gösterir: değer değişince taslak yeniden çözülür ve onu kullanan katılar güncellenir. Kısıtlar taslakla birlikte modelde saklanır; kısıtsız taslaklar eskisi gibi doğrudan düzenlenir. Çözücü (`web/js/cad/constraints.js`) Levenberg–Marquardt yöntemiyle en küçük değişikliği bulur; 600 değişkenden büyük taslaklarda tanımlılık analizi atlanır.
- **Taslaktan katı:** **Çek** (normal yönünde, ters, simetrik ya da iki yönde iki mesafe; eğim açısı; XY'de *2B akış alanı*), **Döndürerek** (taslağın x / y ekseni ya da bir yardımcı çizgi etrafında, açı ve segment sayısıyla), **Süpür** (profil taslağı başka bir taslaktaki yol boyunca; *Profili yolun başına hizala* varsayılan açık) ve **Loft** (sıralı kesit taslakları arasında; eşleşen delikli kesitler ve 3+ kesitte *Yumuşak geçiş* desteklenir). Özellik formunda bölge seçimi ve "Mevcut gövdeyle işlem" (birleştir / çıkar / kesiştir) vardır; işlem mevcut boolean düğümüyle kurulur. Taslak değişince ona bağlı katılar yeniden hesaplanır. Yan yüzler taslak varlığının kimliğiyle adlandırılır (ör. `cekme1_e3`), kapaklar `bottom`/`top` (çekme) ya da `start`/`end`; `@sides` ve `@caps` grupları tek adla adlandırılabilir. Bir katının kullandığı taslak silinemez. Eski nokta listesi tabanlı profil düğümleri "Taslak düzenleyicide aç…" ile aynı düğüm kimliği ve bölge adlarıyla taslağa dönüştürülür. Yüz düzleminde açılan taslakta yüzün sınır kenarları yansıtılan referans kenarları olarak gösterilir (köşe/orta nokta yakalama ve *Yardımcı çizgiye kopyala*); taslakta ayrıca **Yuva / oluk** (otomatik kısıtlı) ve **Elips** çizim araçları vardır. **Sınırlamalar:** eğri (spline) kısıtlarda eğri olarak seçilemez, yalnız kontrol noktaları nokta olarak kısıtlanır; eğri yüzeyler düzlemsel üçgenlerle temsil edilir.
- **Kabuk, Ayna ve Hizalama (3B):** **Kabuk** (`web/js/cad/shell.js`, ağaçta `kabuk<n>`) kapalı bir gövdeyi tek tip et kalınlığıyla *İçe oy* (dış ölçü korunur) ya da *Dışa sar* (iç hacim korunur — akışkan boru/dirsek/kollektör/serpantin etrafına CHT katı cidarı) biçiminde kabuğa çevirir; *Açık yüz seç* ile 3B'de tıklanan yüzler açık bırakılır. **Ayna** (ağaçta `ayna<n>`) XY/XZ/YZ düzlemine (ofsetli) göre aynalar, *Aslını koru ve birleştir* açıkken simetriğiyle birleştirir. **Hizala / Yasla** (`web/js/cad/align.js`) tek gövdeyi orijine/zemine oturtur veya seçili gövdeleri ilk seçilen sabit hedef gövdeye eksen başına hizalar/yaslar (boşlukla).
- **Radyus / pah (3B):** bir gövde seçilip **Radyus / Pah**'a basılınca ağaçta gövdenin üstüne bir `radyus<n>` adımı eklenir (gövde onun "kaynak"ıdır). **Kenar seç** açılınca 3B görünümde gövdenin keskin kenarları gri çizilir; kenara tıklamak seçer (turuncu), yeniden tıklamak çıkarır; yüze tıklanırsa en yakın kenar alınır. **Tüm kenarlar** bütün keskin kenarları seçer, Esc ya da *Kenar seçimini bitir* kipten çıkar. Tür *Radyus* (yuvarlatma: yarıçap ve 90°'lik yaydaki segment sayısı) ya da *Pah* (iki yüz boyunca eşit geri çekilme). Dış kenarlarda malzeme kesilir, iç kenarlarda (ör. çıkıntının dibi) dolgu eklenir. Bir köşede buluşan seçili kenarlar gönye ile birleşir, açık zincir uçları komşu uç yüzüne kadar uzatılır; üç yuvarlatılmış dış kenarın buluştuğu dik köşeye küre parçası konur. Kenar, buluşan iki yüzün etiket çiftiyle saklanır (`edges: [{id, a, b}]`, `a`/`b` = `"düğüm|yüz"`), bu yüzden gövdenin ölçüsü ya da taslağı değişince radyus yeniden uygulanır; aynı iki yüzün buluştuğu bütün parçalar (ör. dizi kopyaları) birlikte işlenir. Artık bulunamayan kenar, yarıçapı komşu yüzden/kenar eğriliğinden büyük kenar ya da işlenince yüzey kapalı kalmayan kenar (iki eğri yüzün buluştuğu kenarlarda olabilir; önce başka araç kurgularıyla yeniden denenir) atlanır ve ağaçta not olarak gösterilir (model bozulmaz, gövde hep kapalı kalır); ölçü sıfırsa gövde olduğu gibi geçer. Radyus ya da dizi içindeki gövde kopyalanınca kopya o adımın yanına eklenir. Yeni yüzeyler ad verilmezse komşu yüzün adını alır (`inlet`/`outlet`/`giris`/`cikis` adlı yüzü atlar); "Sınırlar"da `Radyus yüzeyi (r1)` olarak ayrıca adlandırılabilir. Radyusu kaldırmak (ağaç menüsü) gövdeyi geri getirir. Çekirdek: `web/js/cad/fillet.js` (`edgesOf`, `applyFillet`): kenar boyunca kesit (kare eksi yay ya da pah üçgeni) süpürülür, dış kenar araçları birleştirilip çıkarılır, iç kenar araçları eklenir.
- **Dirsek ve kısmi döndürme:** "Dirsek" (R, r, açı) uçları aynı segment sayılı silindirle artık yüz bırakmadan birleşir. Döndürme 360°'den küçük açıyla kapaklı dilim verir.
- **Grup adları:** profil çekme/döndürmede bütün yan yüzler (`@sides`) ya da kapaklar tek adla adlandırılır. Yüz seçme kipinde "Aynı gruptaki tüm yüzleri seç" ve "Komşu yüzleri seç (açı < 30°)" vardır.
- **Hızlı hesaplama:** boolean'lar sınırlayıcı kutu ön süzgeci ve tembel BSP ile 10–40 kat hızlandı; çok büyük STL'lerde küçük işlenen yerel olarak bölünür, parçalar ışın paritesiyle sınıflandırılır (60 bin üçgenli STL ile birleştir/çıkar/kesiştir ~0,3–2 s). Ağır modeller Web Worker'da hesaplanır: "Hesaplanıyor… İptal" göstergesi çıkar, önceki görüntü kalır.
- **Uyarılar ve sürümler:** kesişmeyen çıkarma, boş sonuç gibi durumlar ağaçta ⚠ ile gösterilir. Son 10 sürüm `cad/.history/` altında tutulur (5 dakikada bir otomatik + "Kaydet noktası"); Model menüsü → Sürümler'den geri yüklenir. Model birimi mm seçilirse dışa aktarmada metreye çevrilir.
- **Dışa aktarma:** görünür üst düzey gövdeler birleştirilip `constant/triSurface/<ad>.stl` olarak yazılır (eskisi yedeklenir). Panel üçgen sayısını, kapalılığı, hacmi, alanı, sınır kutusunu ve bölgeleri gösterir. Ardından snappyHexMesh sihirbazına geçilebilir. Yazmadan önce görünen sonucun güncel olduğu denetlenir (`Evaluator.isReady`: görünür üst düzey düğümler ve birleşim önbellekte; gizli gövdeler ve kullanılmayan taslaklar sayılmaz).
- **Çekirdek (`web/js/cad/`):** çokgen tabanlı BSP-CSG kullanır (yalnızca düzlem tutan sınıflandırıcı ağaç). Kırpılan çokgenin hiçbir parçası atılmadıysa özgün çokgen geri birleştirilir, böylece gereksiz parçalanma olmaz. Ardından toleranslı köşe kaynağı, T-birleşim onarımı ve doğrusal köşeleri gözeten kulak kırpma uygulanır. Sonuç kapalı ve manifold bir üçgen ağıdır. Kalan kusur olursa tolerans kademeli olarak genişletilir. Rastgele 1500 boolean zincirinde (eş düzlemli/temas eden yüzler, eğik dönüşümler, ayna) tüm sonuçlar kapalı ve manifold çıktı. OpenFOAM `surfaceCheck` de "Surface is closed" ve tek tutarlı normal bölgesi rapor eder.
- **Sınırlar:** eğri yüzeyler düz yüzlere bölünür (segment sayısını artırın). 3B radyus düzlemsel segmentlerle yaklaşıklanır; dış ve iç kenarın aynı köşede buluştuğu karışık köşeler ve üçten fazla kenarın buluştuğu köşeler yaklaşık kapanır; eğri kenar boyunca yarıçap, kenar eğrilik yarıçapından küçük olmalıdır; iki eğri yüzün buluştuğu kenarların (dirsek ağzı, borudaki delik ağzı) bir kısmı kapalı yapılamaz ve notla atlanır. Kesim çizgisi büyük bir STL'in köşe noktalarına çok yakın düşerse dikişte birkaç açık kenar kalabilir (tolerans genişletmesi çoğunu kapatır). Boolean sonrası bazı üçgenler ince olabilir; snappyHexMesh için sorun değildir, çünkü yalnızca kapalı yüzey gerekir.

## Son işlem fonksiyonları

"Son İşlem Fonksiyonları" paneli (`web/js/panels/post.js`, `server/postproc.py`, `server/ext_post.py`) OpenFOAM'un fonksiyon nesnelerini formdan kurup çalıştırır. Katalog yedi gruptur:

- **Türetilmiş alanlar:** `mag`, `components`, `grad`, `div`, `vorticity`, `Q`, `Lambda2`, `enstrophy`, `flowType`, `streamFunction`, `CourantNo`, `PecletNo`, `MachNo`, `pressure` (statik/toplam basınç, Cp, Cp0), `add`, `subtract`, `exprField`, `writeCellCentres`, `writeCellVolumes`, `turbulenceFields`, `R`.
- **Duvar ve ısı:** `yPlus`, `wallShearStress`, `wallHeatFlux`, `heatTransferCoeff`.
- **Kuvvetler:** `forces`, `forceCoeffs` (Cd, Cl, Cm; referans değerleri formdan).
- **İntegraller ve istatistikler:** `surfaceFieldValue` (debi, ortalama, min/maks), `volFieldValue`, iki yama arası basınç düşümü (`multiFieldValue`), `fieldMinMax`, `fieldStatistics`, histogram, `fieldAverage`.
- **Örnekleme:** prob noktaları, çizgi grafikleri (`sets`), yüzeyler (kesit, eş-yüzey, yama).
- **3B görselleştirme:** `streamLine`, `isoSurface`, `cuttingPlane` (VTK çıktısı Sonuçlar'da açılır).
- **Serbest `-func`:** kurulu OpenFOAM'un `postProcess -list` çıktısındaki herhangi bir fonksiyon.

Her fonksiyon parametreleri, birimleri ve açıklamasıyla bir form olarak eklenir; liste vakada `.myfoam/post.json`'a kaydedilir. "Önizle" üretilecek sözlüğü ve controlDict girdisini gösterir; bir fonksiyon controlDict'in `functions` bölümüne de eklenebilir (çözüm sırasında çalışır). **Çalıştır** tek bir iş oluşturur: türbülans ya da termofizik modele gerek duymayan fonksiyonlar `postProcess -dict …` ile, gerek duyanlar (`yPlus`, `wallShearStress`, `forces`, `forceCoeffs`, `turbulenceFields`, `wallHeatFlux` …) `<çözücü> -postProcess -dict …` ile çalışır. Zaman seçimi: son zaman, tümü, aralık ya da liste (0 isteğe bağlı). Ayrıştırılmış vakada veri yalnızca `processor*` içindeyse fonksiyonlar `mpiexec` ile paralel çalışır ve istenirse `reconstructPar` ile birleştirilir. Çok bölgeli (CHT) vakalarda bölge seçilir. Sonuç kartı üretilen alanları (Sonuçlar'da ilgili alan ve zamanla açılır), tabloları (grafik ve CSV), çizgi örneklerini ve VTK dosyalarını listeler; son çalıştırma `.myfoam/post-last.json`'da tutulur.

Bilinen sınırlamalar: CHT vakalarında `wallHeatFlux`, `-postProcess` kipinde sıfır verebilir (çözüm sırasında controlDict'te çalıştırılması önerilir); vaka başına tek bir fonksiyon listesi tutulur.

## Derleyici: kendi kodunuz

**Projeler (wmake).** Projeler WSL içinde `~/myFoam/src/<ad>` altında durur (Ayarlar: `dev_root`). Kütüphaneler `$FOAM_USER_LIBBIN`, uygulamalar `$FOAM_USER_APPBIN` içine derlenir.

- **Yeni proje:** OpenFOAM'ın kendi üreticileri kullanılır.
  - `foamNewBC`: fixedValue/mixed tabanlı; skaler, vektör, tensör ya da şablon sınıf.
  - `foamNewFunctionObject` ve `foamNewApp`.
- **Klonlama:**
  - Var olan bir çözücüyü klonlayabilirsiniz ($FOAM_SOLVERS içinde ~80 çözücü). EXE hedefi yeniden adlandırılır; göreli include yolları mutlak yola çevrilir.
  - $FOAM_SRC içindeki 200+ türetilmiş sınır koşulundan birini klonlayabilirsiniz. Sınıf adları ve TypeName yeni ada çevrilir; Make/options, koşulun ait olduğu modülden hazırlanır.
- **Editör:** C++ renklendirmeli; dosya ağacı, yeni dosya, yeniden adlandırma. **Make** sekmesi: modül onay kutuları (EXE_INC + LIB_LIBS/EXE_LIBS), ek satırlar ve Make/files.
- **Derle / Temiz derle / Temizle:** `wmake -j N [libso]` / `wclean`, canlı çıktıyla.
- **Derleme hatası teşhisi:** g++/ld/make çıktısı Türkçe açıklanır. Dosya:satır'a tıklayınca editör o satıra gider.
  - Eksik başlık: başlığı içeren modül bulunur ve `-I…/lnInclude` + `-l…` tek tıkla eklenir.
  - `undefined reference`: sembolü tanımlayan kütüphane bulunur (sınıf başlığından ya da `nm`).
  - `cannot find -lX`: en yakın kütüphane adı önerilir.
  - Ayrıca şunlar açıklanır: tanımsız ad, noktalı virgül, tip uyuşmazlığı, API değişikliği…
- **Tip keşfi:** derleme bitince myFoam yeni tipleri OpenFOAM'ın kendisine sorar ve kütüphanesiz listeyle karşılaştırır: `simpleFoam -lib libX.so -listScalarBCs/-listVectorBCs/-listFunctionObjects/-listFvOptions/-listTurbulenceModels`. Sonuç tahmin değil kesindir ve `~/.myfoam/userlibs.json` içinde tutulur.

**Kısıtları kaldıran entegrasyon:**

- **BC paneli:** kendi koşullarınız "Kendi derlediklerim" grubunda çıkar. Seçilince `libs ("libX.so");` controlDict'e otomatik eklenir.
- **Parametre formu:** proje içindeki `myfoam.json`'dan gelir. Dosya yoksa kaynak koddaki `dict.get<…>("…")`, `getOrDefault`, `Function1::New(…)` çağrılarından çıkarılır. İsteğe bağlı parametreler doldurulmaz.
- Kendi fonksiyon nesneleriniz Kontrol & FO şablonlarına, RAS/LES modelleriniz model listesine eklenir.
- **Klonlanan çözücü:** atasının katalog bilgisini (aile, alanlar, algoritma, kararlı/geçici) miras alır. Şablonlar, şemalar ve ön kontrol onu ata çözücü gibi ele alır.
- **Ön kontrol kuralları:**
  - Kendi tipiniz kullanılıyor ama kütüphanesi yüklenmiyor → tek tıkla `libs`'e ekle.
  - `libs` içindeki kütüphane yok ya da başka bir OpenFOAM sürümü için derlenmiş → "derle" düzeltmesi.
  - Kütüphane yüklenemiyor (`undefined symbol`), kaynak son derlemeden yeni.
  - Kendi tipleriniz artık "tanınmayan tip" uyarısı almaz.
- Çalışma sırasında "Unknown patchField type X" hatası, X sizin kütüphanenizdeyse "libs'e ekle" düzeltmesiyle teşhis edilir.

**Kodlu nesneler (proje gerektirmez):**

- BC kartında `codedFixedValue`/`codedMixed` seçilince ya da "C++" düğmesiyle kod penceresi açılır. Sekmeler: `code`, `codeInclude`, `localCode`, `codeOptions`, `codeLibs`.
  - Hazır şablonlar: parabolik profil, zamanla rampa, sinüs pulsasyon, girdap girişi, başka alandan değer, taşınım (Robin) koşulu.
- Derleyici → Kodlu nesneler sekmesinden kodlu fonksiyon nesnesi (maks. hız, ortalama basınç, debi, yeni alan yazma) ve kodlu kaynak (`scalarCodedSource`/`vectorCodedSource`: ısı kaynağı, hacim kuvveti) oluşturulur.
- **"Kaydet ve derlemeyi dene":** çözücüyü çalıştırmadan derler.
  - BC: `postProcess -func mag(alan)`.
  - FO: geçici `-dict` ile.
  - fvOption: `<çözücü> -dry-run`, bir adım.
- g++ hataları OpenFOAM'ın `#line` bilgisinden sizin yazdığınız satıra eşlenir: editörde işaretlenir, dosyadaki satır numarası da verilir.
- Derlenen kütüphane `dynamicCode/` altında kalır; çözücü kod değişmedikçe yeniden derlemez.

**Güvenlik:** derleyici sunucuya kod çalıştırma yeteneği kattığı için API yalnızca yerel arayüzden gelen istekleri kabul eder. Sunucu yalnızca 127.0.0.1'de dinler (`--host` başka adrese izin vermez). `Host` yalnızca localhost/127.0.0.1/::1 olabilir (DNS rebinding); tarayıcı istekleri arayüzün tam kökenini (`http://localhost:<port>`) taşımalıdır, `Origin: null` ve `Sec-Fetch-Site: cross-site/same-site` reddedilir; değişiklik yapan her tarayıcı isteği `X-myFoam: 1` başlığını taşımalıdır (başka siteler bunu CORS ön isteği olmadan ekleyemez, sunucu ön isteğe izin vermez). Vaka dosyalarına erişim symlink üzerinden de vaka klasörüyle sınırlıdır; zip indirmesi bağlantıları paketlemez; `logs/.job.json` yalnızca kaydettiği sürecin kendisine (pid + oluşturulma zamanı) yeniden bağlanır. Ayrıntılar: ../SECURITY.md.

## Hata ayıklama motoru

Motor iki katmandan oluşur.

**1. Ön kontrol** (`server/validate.py`) çalıştırmadan önce şunları denetler:

- Mesh var mı, 0 klasörü var mı (0.orig kopyası gerekiyor mu)
- Çözücü ve türbülans modelinin gerektirdiği alanlar mevcut mu
- Her mesh yamasının her alanda sınır koşulu var mı
- Kısıt tipi uyumu (empty/symmetry/wedge/cyclic), duvar fonksiyonunun `wall` olmayan yamada kullanılması
- Tanınmayan BC tipi; tutorial'lardan çıkarılmış ~400 tiplik listeyle "bunu mu demek istediniz?" önerisi
- `fixedValue` için `value`, `inletOutlet` için `inletValue` eksikliği
- Sıfır k/ε/ω değerleri, alan boyutları (kinematik ve dinamik p)
- Liste iç alan ile `$internalField` makrosunun birlikte kullanılması
- Basınç referansı (kapalı alan)
- Kararlı/geçici çözücü ile ddt şeması uyumu, eksik div terimleri, wallDist
- Eksik lineer çözücü ve Final girdileri, asimetrik denklemde PCG kullanımı
- Algoritma sözlüğü ve gevşetme katsayıları
- endTime/deltaT, aşırı yazma sayısı, mesh'ten Courant tahmini
- ν birim kontrolü, Reynolds sayısı ile laminer seçimin uyumu
- İşlemci sayısı ve eski ayrıştırma
- snappy için geometri/eMesh dosyaları ve locationInMesh'in kutu içinde olup olmadığı
- residualControl'de birden fazla düzenli ifadeli anahtar (ör. `"(h|e)"` + `"(k|omega)"`): Windows çalışma ortamında çözücü çıkışta çöker; şablonlar enerji için `h` / `e` yazar
- Sıkıştırılabilir/ısı transferi çözücüsünde 1e4 Pa'nın altında sabit p / p0 / p_rgh ve 0 K'nin altında sıcaklık (tek tıkla düzeltme)
- İşlemci başına 10 bin hücreden az düşen paralel ayrıştırma (yalnızca paralel çalıştırmada gösterilir)
- Son checkMesh raporu

**Sınır koşulu fizik kontrolü** (`server/bccheck.py`) mesh geometrisini (yama normalleri, alanlar, duvardaki ilk hücre mesafesi) alan dosyalarıyla birlikte kullanır. Sözdizimi doğru ama fiziksel olarak uygunsuz kurulumları **yalnızca bildirir, çalıştırmayı durdurmaz**:

- Giriş hızının alanın dışına bakması, yüzeye teğet hız, sıfır giriş hızı, işareti ters surfaceNormalFixedValue
- Basınç sınırı yokken giren ve çıkan debinin eşit olmaması (süreklilik sağlanamaz)
- Aynı sınırda hem hız hem basınç sabit (aşırı tanımlı), ya da ikisi de gradyan (eksik tanımlı)
- Duvarda zeroGradient hız, sabit basınç, k > 0, zeroGradient ω/ε; normal bileşenli duvar hızı; noSlip olup tipi `patch` olan yama
- Giriş türbülans yoğunluğu (%) ve νt/ν oranının makul olmaması (önerilen değerlerle düzeltme)
- Çıkışta sabit türbülans değeri, basınç çıkışında sabit hız
- **Duvar yaklaşımı ve y+ uyumu:** log-law duvar fonksiyonu y+ < 11 iken; düşük-Re yaklaşımı y+ > 5 iken; y+ > 500; tampon bölge (5–30). Önce ölçülen y+, yoksa mesh ve düz levha korelasyonu kullanılır.
- Düzlemsel olmayan symmetryPlane (tek tıkla `symmetry`'ye çevirme), 2B mesh ile tutarsız empty yamaları, eşleşmeyen cyclic çiftleri

Çalıştırmadan önceki ön kontrol de varsayılan olarak durdurmaz: sonuçlar bildirim olarak verilir ve Çalıştır panelinde listelenir. İstenirse Ayarlar'dan "hata varsa sor" seçeneği açılabilir.

Mesh yeniden üretilirken önceki snappy çalıştırmasından 0/ içinde kalan bilgi alanları (cellLevel, pointLevel, nSurfaceLayers…) otomatik temizlenir. Aksi halde decomposePar "Size N is not equal to the expected length M" hatasıyla çöker; bu hata için de ayrıca bir teşhis kuralı var.

**2. Log analizi** (`server/diagnose.py`, `server/logparse.py`) OpenFOAM FATAL bloklarını ayrıştırır. Dosya, sözlük yolu ve satır aralığı çıkarılır; 30'dan fazla bilinen hata kalıbı Türkçe açıklanır. Örnekler:

- Eksik şema veya çözücü girdisi
- Eksik veya bilinmeyen sınır koşulu
- Kısıt uyumsuzluğu, basınç referansı
- Eksik dosya veya mesh
- Sözdizimi hatası, boyut hatası
- Ayrıştırma uyumsuzluğu
- locationInMesh, blockMesh topolojisi
- Bilinmeyen model, şema veya FO; "Valid … are" listesinden en yakın öneri çıkarılır
- Termo yakınsamazlığı

**Iraksama ve çökme analizi** şunları yapar:

- Residual geçmişinden ilk patlayan alanı ve zamanı bulur.
- Stack trace'ten çökmenin nerede olduğunu (basınç çözücüsü, türbülans modeli, termo) belirler.
- Courant sayısını değerlendirir.
- Şablonların her vakaya eklediği `fieldMinMax` fonksiyon nesnesinden **sorunlu hücrenin konumunu** alır ve **en yakın sınır yamasını** bulur. Konum 3B'de işaretlenir.

Ayrıca bounding uyarıları, süreklilik hatası, yakınsama, snappy katman kapsaması, OOM ve checkMesh yorumları da raporlanır.

Logda FATAL bloğu ya da sinyal satırı olmadan sıfırdan farklı kodla biten çözücüler (native Windows'ta kayan nokta istisnası) "Çözücü beklenmedik şekilde çöktü (çıkış kodu N)" olarak raporlanır; hiç iterasyon tamamlanmadıysa başlangıç/sınır koşulları önerilir. snappyHexMesh için ayrıca: yüzey inceltmesinin hiç hücre seçmemesi, katman çökmesi, düşük katman kapsaması (hangi ölçütün düşük olduğu ve 90° köşe ipucuyla), son kalite hataları, dış akışta mesh'in yalnızca gövdenin içini kapsaması ve iç akışta sızıntı.

Her sorun kartında şunlar bulunur:

- **Nerede** kırıntısı: aşama › dosya › yol › yama/alan › satır › 3B konum
- Açıklama ve kanıt (log/dosya kesiti)
- Öneriler
- **Tek tık düzeltme:** sözlük işlemi, eylem veya komut çalıştırma
- "Git" düğmesi: ilgili panele gidip alanı vurgular

Başarısız işler otomatik olarak teşhis edilir.

## Mimari

```
server/
  app.py        HTTP sunucusu (ThreadingHTTPServer), REST API, SSE canlı olaylar, ikili 3B paketler
  foamdict.py   OpenFOAM sözlük ayrıştırıcı/serileştirici, kayıpsız cerrahi düzenleme
                (9130 tutorial dosyasında test edildi)
  polymesh.py   polyMesh/alan okuyucu (ascii/binary/gzip), yüzey üçgenleme, kesit/crinkle/clip,
                hücre→nokta interpolasyonu
  surfaces.py   STL/OBJ/VTK/VTP/eMesh okuyucu, kapalılık ve içerde mi testi, locationInMesh önerisi
  jobs.py       iş hattı çalıştırıcı (seri/mpirun), log akışı, durdurma, ayrıştırma senkronu
  logparse.py   artımlı log izleyici (residual, Courant, bounding, fieldMinMax, FATAL, snappy katman tablosu)
  validate.py   ön kontrol
  bccheck.py    sınır koşulu fizik/uygunluk kontrolü (mesh normalleri, debi dengesi, y+ uyumu)
  meshops.py    zone/set okuma-yazma, topoSet kaynaklarının numpy önizlemesi (OpenFOAM ile birebir),
                duvar ilk hücre analizi, tahmini/ölçülen y+, akış referans değerleri
  diagnose.py   hata/ıraksama analizi ve düzeltmeler
  catalog.py    bilgi tabanı: çözücüler, modeller, BC'ler, şemalar, lineer çözücüler, FO'lar, içe aktarıcılar
  userlibs.py   kendi derlenmiş kütüphane/uygulamaların keşfi (-lib + -listXxx farkı), kayıt, kataloğa ekleme,
                controlDict libs yönetimi ve ön kontrol kuralları
  devtools.py   wmake proje çalışma alanı: üreticiler, çözücü/BC klonlama, Make/options, başlık indeksi,
                derleme çıktısı teşhisi (g++/ld/make → Türkçe açıklama + düzeltme)
  coded.py      kodlu girdiler (codedFixedValue/Mixed, coded FO, coded fvOption): okuma/yazma, şablonlar,
                deneme derlemesi ve #line tabanlı hata satırı eşleme
  templates.py  vaka ve sözlük üreteçleri, rol→BC eşlemesi, türbülans ve y+ hesapları
  cases.py      vaka yönetimi, dosya ağacı, yedek geçmişi, tutorial indeksi, postProcessing tabloları
  postproc.py   son işlem fonksiyon kataloğu, doğrulama, sözlük üretimi, zaman seçimi, çıktı okuma (ext_post.py: rotalar)
  mesh2d.py     CAD'den 2B vaka: 2B kaydı, kapaksız dilim kopyası, arka plan kutusu ve extrudeMeshDict,
                front / back → empty adımı (ext_mesh2d.py: rotalar ve mesh2DEmpty iş adımı)
  cadzones.py   CAD bölge gövdeleri: kayıt, refinementRegions, topoSetDict.cadZones, MRFProperties, fvOptions
                porosity girdileri, cellZone denetimi (ext_cadzones.py: rotalar ve cadZonesCheck iş adımı)
  locate.py     locationInMesh: snappy'nin kapalı yüzeyleri, arka plan kutusu, önerilen nokta (app.py ve
                Parametrik Çalışma kullanır; bölge STL'leri aday değildir)
  geomvariant.py  Parametrik Çalışma'da CAD geometrisi: paketi saklama, arka plan kutusunu ve snappy kutularını
                yeni yüzeye uydurma, varyantta yüzeyi ve bölgeleri yerine koyma
  ext_*.py      eklenti modülleri: app.py sonunda kendiliğinden yüklenir, register(app) ile kendi
                rotalarını ve iş adımlarını ekler (biri yüklenemezse diğerleri çalışır; GET /api/ext)
  starters.py, starters_motion.py, starters_mphys.py   hazır başlangıç vakaları kaydı ve kurucuları
  study.py      parametrik çalışma, GCI, vaka karşılaştırma
  report.py, reportplot.py, sigproc.py, surfcut.py   HTML/DOCX rapor, SVG grafikler, FFT, yüzey kesiti (Cp/Cf)
  validation.py, validation_data.py   doğrulama vakaları ve kaynaklı referans verileri
  motionsetup.py, mphys.py   hareketli mesh; parçacık/yanma/kavitasyon/faz değişimi kurulumu ve bulut okuma
  remote.py     SSH/SLURM/PBS uzak çalıştırma
  snapshots.py  vaka geçmişi (anlık görüntüler)
  updater.py    isteğe bağlı güncelleme denetimi ve exe değişimi
  peercheck.py  bağlantının aynı işletim sistemi kullanıcısından geldiğini doğrular
  privacy.py    dışa aktarılan metinlerde kullanıcı klasörü ve bilgisayar adını gizler
web/
  index.html, css/, js/main.js (kabuk), js/panels/*.js (25 panel),
  js/tour.js + tours.js (rehberli turlar), js/update.js, js/gif.js (GIF kodlayıcı),
  js/viewer3d.js (WebGL2), js/plot.js, js/editor.js, js/logview.js,
  js/blcalc.js (BL / y+ tasarımcısı, duvar analizi, mesh sonrası y+ raporu kartı, blockMesh kademelendirme),
  js/coded.js (kodlu nesne C++ penceresi), js/panels/dev.js (Derleyici paneli),
  js/cad/kernel.js (BSP-CSG boolean, dönüşümler, kapalı üçgenleme, çok bölgeli STL),
  js/cad/model.js (primitifler, özellik ağacı, önbellekli değerlendirme), js/panels/cad.js (CAD paneli),
  js/cad/sketch.js (taslak geometrisi ve araçları, DOM'suz), js/cad/sketcher.js (taslak düzenleyici),
  js/cad/constraints.js + consdraw.js + constools.js (kısıt/ölçü çözücüsü ve çizim/seçim kuralları),
  js/cad/features.js (taslaktan çekme/döndürme/süpürme/loft), js/cad/fillet.js (3B radyus/pah),
  js/cad/shell.js (3B kabuk / et kalınlığı), js/cad/align.js (hizalama / yaslama),
  js/cad/shapes.js (hazır CFD şekilleri), js/cad/workflow.js (Adımlar şeridi ve seçime uyan işlemler),
  js/panels/post.js (Son İşlem Fonksiyonları),
  js/cad/measure.js (ölçüm çekirdeği), js/cad/params.js (parametreler ve güvenli ifadeler),
  js/cad/package.js (Mesh'e gönder paketi: ana yüzey + bölge gövdeleri), js/cad/genworker.js (çalışma geometrisi işçisi)
tools/
  launcher/Launcher.cs   Windows başlatıcısı (myFoam.exe kaynak kodu, C# 5 / .NET Framework 4):
                         WSL denetimi/kurulumu, gömülü çalışma ortamı kurma/kaldırma, --plan kuru çalıştırma
  build_exe.ps1          exe derleme betiği (uygulamayı zip'leyip gömer, ikon üretir)
  build_release.ps1      dağıtım klasörü + zip (exe, çalışma ortamı, lisanslar, KURULUM.txt)
  distro/build_distro.ps1, distro/provision.sh   gömülü OpenFOAM v2606 WSL dağıtım paketini üretir
tests/          ayrıştırıcı, mesh okuyucu, şablon→gerçek çözücü ve uçtan uca API testleri
```

## Testler

```
python3 tests/test_foamdict_unit.py          # sözlük düzenleme birim testleri
python3 tests/test_foamdict_tutorials.py     # tüm tutorial sözlükleri: ayrıştır→yaz→ayrıştır (+ --foam: foamDictionary ile doğrula)
bash tests/make_testcases.sh && python3 tests/test_polymesh.py   # ascii/binary mesh ve alan okuma
python3 tests/test_polymesh_unit.py          # yüz okuyucu: ascii faceList, ikili faceCompactList ve ikili faceList (cfMesh
                                             #   böyle yazar), 64 bit etiketli ikili başlık; OpenFOAM gerekmez (CI)
python3 tests/test_templates_run.py          # tek bölgeli çözücü/model şablonlarını gerçekten çalıştırır
python3 tests/test_api_smoke.py              # uçtan uca API: vaka, sözlük, 3B, iş, teşhis, düzeltme, paralel
python3 tests/test_meshops.py                # seçim önizlemesi = gerçek topoSet sonucu, zone okuma, duvar/y+ analizi
python3 tests/test_bccheck.py                # kasıtlı bozuk BC'ler doğru uyarıları üretmeli (hiçbiri hata değil)
python3 tests/test_devtools.py               # derleyici: foamNewBC/FO, BC ve çözücü klonu gerçekten derlenir, tip keşfi,
                                             # derleme hatası teşhisi + Make/options düzeltmesi, libs ön kontrolü,
                                             # kodlu BC/FO/fvOption derlemesi ve hata satırı eşleme, Host/Origin denetimi
                                             # (--quick: çözücü klonu hariç, --keep: üretilenleri silme)
python3 tests/test_cad_yplus.py              # mesh sonrası y+ raporu (log, elle hesapla karşılaştırma, U önceliği),
                                             # CAD API'si, CAD çekirdeği + fuzz (node varsa), surfaceCheck "closed",
                                             # locationInMesh (otomatik / tıklama / kontrol) ve gerçek snappyHexMesh ile
                                             # yama adları = CAD bölge adları (inlet/outlet patch, walls wall)
node tests/cad/test_kernel.mjs [klasör]      # CAD çekirdeği: primitif/boolean hacimleri, kapalılık, bölgeler (+ STL yazar)
node tests/cad/fuzz_kernel.mjs 300 7         # rastgele boolean zincirleri: hepsi kapalı ve manifold olmalı
node tests/cad/test_features.mjs             # dirsek, kısmi döndürme, akış alanı, grup adları, boolean notları
node tests/cad/bench_kernel.mjs              # boolean hız bütçeleri (60 bin üçgenli STL dahil)
node tests/cad/test_partition.mjs            # bölgelere ayırma: parça hacimleri, arayüz tekliği, bölge noktaları, mm birimi, çevirme/çözme,
                                             # sonucun hazır olma denetimi (gizli gövde / kullanılmayan taslak sayılmaz)
python3 tests/test_cad_regions.py            # CAD → çok bölgeli vaka: dışa aktarma, yerinde CHT dönüşümü, bölge sihirbazı sözlükleri,
                                             # gerçek snappyHexMesh + splitMeshRegions (iç içe silindir, kanal + blok), kaba mesh'te hata
node tests/cad/test_sketch.mjs               # taslak: bölgeler/delikler, araçlar, DXF, çekme/döndürme/süpürme/loft hacimleri, Ahmed gövdesi
node tests/cad/test_constraints.mjs          # taslak kısıtları: her kısıt/ölçü türü, serbestlik derecesi, çelişki/gereksizlik, sürükleme,
                                             # köşe yuvarlama/kırpma sonrası bakım, ölçü değişince katı hacmi, ölçü çizim yerleşimi
node tests/cad/test_fillet.mjs               # 3B radyus/pah: kenar bulma, kutu/silindir/delik/çıkıntı hacimleri (analitik), gönye, köşe küresi,
                                             # L profil, dar yüz çakışması, zincir teğet gizleme, atlanan kenar notları, model adımı
node tests/cad/test_shell_mirror.mjs         # 3B kabuk (içe/dışa, açık yüzler, boru/dirsek cidarı), ayna (XY/XZ/YZ, birleştir), hizalama, çocuk notu yalıtımı
node tests/cad/test_shapes.mjs               # hazır CFD şekilleri (hacim, kapalılık, yüz adları, ölçü denetimleri), 2B akış alanı ve 2B taslak çekme
python3 tests/test_mesh2d.py [--unit]        # 2B kurulum: kayıt, kapaksız kopya, arka plan kutusu, extrudeMeshDict, hücre tahmini, empty adımı, locate
python3 tests/test_cad_2d.py                 # CAD'den 2B vaka: silindirli kanal → snappyHexMesh (katmanlı) → extrudeMesh → empty → checkMesh; aynı modeli yeniden gönderip paralel (np 2) yeniden mesh → simpleFoam
node tests/cad/test_workflow.mjs             # CAD paneli kuralları: seçime uyan işlemler, Adımlar şeridinin durumları (kapalılık, akış alanı,
                                             # adlar, gönderim/bayatlık, çok bölge), model imzası, taslakta seçime uyan kısıtlar
node tests/cad/test_measure.mjs              # ölçüm: mesafe, köşeye yapışma, kenar, yüz alanı/normali, açı, gövde bilgisi, en kısa boşluk
node tests/cad/test_params.mjs               # ifade ayrıştırıcı, parametre çözümü/döngü, alanlara ve taslak ölçülerine uygulama, yeniden
                                             # adlandırma/silme, izleyen akış alanı, genworker (değerle yeniden üretim, hatalar)
node tests/cad/test_zones.mjs                # bölge rolü kuralları, akış alanına/ana yüzeye girmeme, MRF ekseni, kesişme/kapalılık/2B
                                             # denetimleri, buildPackage (SI, mm, 2B)
python3 tests/test_cadzones.py [--unit]      # vakada bölge gövdeleri: sözlükler, Bölgeler paneliyle aynı d/f, eski girdilerin silinmesi,
                                             # elle yazılanların korunması; gerçek snappyHexMesh + topoSet ile dolu cellZone'lar (3B ve 2B)
python3 tests/test_study_cad.py [--unit]     # CAD parametreli çalışma: plan/geometri kaydı, kutu uydurma, yükleme denetimleri, iş hattı;
                                             # gerçek mesh ile 3B (D 0.05/0.1/0.2) ve 2B varyantlar
python3 tests/test_postproc.py               # son işlem kataloğu: sözlük üretimi, gerçek postProcess çalıştırmaları, paralel, CHT
python3 tests/test_cad_a1.py                 # CAD sürüm geçmişi, çoklu dışa aktarma, yüzey yedeği + node testleri
python3 tests/test_mesh_diag.py              # snappy log ayrıştırma, yanlış bölge/sızıntı, hücre tahmini, paralel snappy, checkMesh kümeleri
python3 tests/test_setup_rules.py            # mutlak basınç, Boussinesq açık sınırlar, scalarTransport, rol tahmini, D_h
python3 tests/test_setup_switch.py           # çözücü değiştirme zinciri (simple → pimple → buoyantPimple → rhoPimple → simple), her adımda kısa çalıştırma
python3 tests/test_results_convergence.py    # yakınsama kararı, log önbelleği
python3 tests/test_results_eng.py            # mühendislik özeti: debi dengesi, Cd (numpy = OpenFOAM forces)
python3 tests/test_results_parallel_stop.py  # paralel yaz-ve-durdur → birleştir, devam, ikinci iş reddi
python3 tests/test_results_restart.py        # sunucu çökmesinden sonra çalışan çözücüye yeniden bağlanma
python3 tests/test_results_diag_unit.py      # FATAL'siz çökmeler (çıkış kodu 3, 0xC0000094…)
python3 tests/test_results_perf.py           # 1M hücre: çizgi grafiği / prob / kırpma süre bütçeleri
python3 tests/test_security.py               # CSRF / DNS rebinding / symlink / sahte iş dosyası / --host
python3 tests/test_cht.py                    # CHT: bölge yolları, tutorial onarımı, kanal + ısıtılan blok (mesh → bölgelere ayır →
                                             # arayüzler → ön kontrol → türbülans geçişi → kararlı ve geçici çözüm, prob/çizgi)
python3 tests/test_cht_results.py            # ısı dengesi, h/Nu, qWall, fvDOM ışınımı, geçici çözümde depolanan ısı
python3 tests/test_security_peer.py          # aynı kullanıcı denetimi, çerçeve başlıkları, ad/yol doğrulama, zip gizliliği
python3 tests/test_history.py                # anlık görüntü, fark, geri yükleme, otomatik görüntüler
python3 tests/test_study.py                  # GCI matematiği (Celik Tablo 1), blockMesh ölçekleme, 2×2 çalışma, 3 mesh GCI,
                                             # karşılaştırma rotaları (--unit: yalnız birim testleri)
python3 tests/test_report.py                 # FFT, Cp kesiti (potansiyel akış küresi), HTML/DOCX yapısı, API
python3 tests/test_validation.py [vaka…]     # kavite Re100, Poiseuille, Blasius, CHT duvar (+ cylinder, bfs, cavity1000)
python3 tests/test_motion.py                 # 4 hareketli mesh başlangıç vakası, hareket formu, roller
python3 tests/test_mphys.py                  # bulut okuma, 4 çoklu fizik başlangıç vakası (parçacık, alev, kavitasyon, yoğuşma)
python3 tests/test_remote.py [--unit]        # betik ve tırnaklama, güvenli açma; WSL'yi uzak sunucu olarak kullanan uçtan uca
python3 tests/test_updater.py                # güncelleme denetimi, özet doğrulama, exe değişimi
python3 tests/test_launcher.py               # (yalnız Windows) exe derleme, runtime overlay (cfMesh dosyaları dahil), güncel damgada
                                             # özet atlanması, eksik dosyada yeniden uygulama, güncelle-ve-yeniden-başlat
python3 tests/test_build_cfmesh.py --unit    # cfMesh derleme betiği: kaynak açma (harf çakışması, dışarı çıkan girdi), Windows
                                             # hazırlığı, kaynak zip'i, wmake kopyası ve kurallar, toplama, manifest, kurulum
python3 tests/test_cfmesh.py                 # uçtan uca cfMesh: kapalı kutu STL → meshDict → cartesianMesh / tetMesh / pMesh +
                                             # checkMesh, yamalar (cfMesh yoksa SKIP)
```

Yerli Windows'ta testler ve geliştirme sunucusu, dağıtım klasöründeki çalışma ortamıyla çalışır: `tools\dev-native.cmd [port]` sunucuyu bu kaynak ağacından başlatır. `tools\test-native.ps1 -Sandbox <klasör> -Port <port> tests\test_x.py …` testleri ayrı bir ev klasöründe (vakalar, ayarlar, testcases) ve ayrı portta çalıştırır; böylece birden çok test takımı paralel koşabilir. `-Serve` aynı yalıtımla geliştirme sunucusu açar.

## Hakkında

myFoam, **Salih Said ÇATALBAŞ** tarafından üretilmiştir. İletişim: saidcatalbas@gmail.com

**Lisans:** myFoam'un kendi kodu kamu malıdır ([The Unlicense](../LICENSE)). Yazarın koyduğu bir lisans ya da koşul yoktur: herkes dilediği gibi indirebilir, kullanabilir, değiştirebilir, kendi adıyla yayımlayabilir ve dağıtabilir. Yazılım olduğu gibi, hiçbir garanti olmadan sunulur. Windows paketindeki üçüncü taraf bileşenler (OpenFOAM, cfMesh, Python, numpy, MS-MPI, MSYS2/GCC) kendi lisanslarına tabidir; ayrıntılar [NOTICE.md](../NOTICE.md) dosyasında.

Bu yazılım OpenCFD Limited tarafından onaylanmamış veya desteklenmemiştir. OpenCFD Limited, OpenFOAM yazılımının üreticisi ve dağıtıcısı (www.openfoam.com) ile OPENFOAM® ve OpenCFD® ticari markalarının sahibidir.
