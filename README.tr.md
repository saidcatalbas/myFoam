# myFoam

**OpenFOAM® v2606 için hafif ve eksiksiz bir web arayüzü: CFD vakalarını tek pencereden çizin, mesh'leyin,
kurun, çözün, son işlemini yapın ve hatalarını ayıklayın. Windows'ta kurulumsuz çalışır: WSL, OpenFOAM kurulumu
ya da yönetici izni gerekmez.**

[English](README.md) · [Sürüm notları](CHANGELOG.md) · [Bildirimler](NOTICE.md) · [Güvenlik](SECURITY.md) ·
Kullanım kılavuzu: [Türkçe](docs/manual/myFoam-Kilavuz-TR.docx) / [English](docs/manual/myFoam-Manual-EN.docx) ·
Teknik başvuru: [docs/REFERANS.md](docs/REFERANS.md)

![CAD paneli: rüzgar tünelinde Ahmed gövdesi](docs/screenshots/01-cad.png)

## Neler yapar?

| Adım | myFoam'da |
|---|---|
| **CAD** | Parametrik katılar (kutu, silindir, küre, koni, simit, boru, kama, dirsek, profil çekme/döndürme, STL içe aktarma), birleştir / çıkar / kesiştir, dizi, dönüşümler. Yüzlere 3B'de tıklayarak ad verin; adlar mesh yamaları olur. Akış alanı (rüzgar tüneli / kanal) sihirbazı. Kapalı, çok bölgeli STL dışa aktarır. |
| **Geometri** | STL/OBJ/VTK içe aktarma, kapalılık ve normal denetimi, birim dönüştürme, surfaceCheck / surfaceFeatureExtract. |
| **Mesh** | blockMesh ve snappyHexMesh sihirbazları (inceltme seviyeleri, hedef y+'dan katmanlar, `locationInMesh`'i 3B'de tıklayarak koyma), Fluent/Gmsh/STAR/… mesh içe aktarma, kötü hücreleri 3B'de gösteren checkMesh, mesh'ten önce hücre sayısı tahmini, her mesh işinden sonra otomatik **y+ raporu**. |
| **Fizik** | 20+ çözücü şablonu, laminer/RAS/LES modeller, taşınım ve termofiziksel özellikler, MRF, gözeneklilik, fvOptions. Çözücü ya da model değiştirmek sınır koşullarınızı korur. |
| **Eşlenik ısı transferi (CHT)** | Akışkan ve katı bölgeler birlikte çözülür (`chtMultiRegionSimpleFoam`, `chtMultiRegionFoam`): malzeme ve ısı kaynağıyla bölge listesi; topoSet, snappyHexMesh bölge noktaları ya da içe aktarılan mesh'ten hücre bölgeleri; tek tıkla bölgelere ayırma; ısıl olarak bağlı arayüzler; her kurulum panelinde bölge seçimi; tüm bölgelerde tek renk ölçeğinde sıcaklık. OpenFOAM'un CHT örnekleri olduğu gibi çalışır. |
| **Sınır / başlangıç koşulları** | Yamaya rol verin (hız girişi, basınç çıkışı, duvar, kaymalı duvar, simetri…), tüm alanların koşulları üretilir; 65 BC tipi; tek tıkla düzeltilen fizik denetimleri; türbülans hesaplayıcı. |
| **Sayısal ayarlar / kontrol** | Açıklamalı fvSchemes / fvSolution düzenleyicileri ve önayarlar, 28 fonksiyon nesnesi şablonu, paralel ayrıştırma. |
| **Çalıştırma** | Seri ya da MPI ile paralel çözüm; canlı residual, Courant sayısı ve kalan süre; ön kontrol; "yaz ve durdur"; yakınsama kararı. |
| **Sonuçlar** | WebGL görüntüleyici: yüzeylerde alanlar, kesit, kırpma, vektörler, akım çizgileri ve eş-yüzeyler (OpenFOAM hesaplar), prob, çizgi grafiği, istatistik, mühendislik özeti (debi dengesi, basınç düşümü, y+, Cd/Cl), VTK/EnSight dışa aktarma. |
| **Teşhis** | Kendi hata ayıklama motoru: log ve sözlükleri okur, hatayı sade Türkçe ile açıklar, dosyayı, satırı, yamayı ve 3B konumu gösterir, mümkünse tek tıkla düzeltir. |
| **Derleyici** | Kendi sınır koşulunuzu, fonksiyon nesnenizi ve çözücünüzü (wmake projeleri) ve kodlu girdileri yazın — Windows'ta da; g++ hataları kendi kodunuzun satırına eşlenir. |

Arayüz **Türkçe ve İngilizce** kullanılabilir: üst çubuktaki **EN** / **TR** düğmesi dili istediğiniz an değiştirir.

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

## İndirme ve çalıştırma (Windows 10/11, 64 bit)

1. [Releases](../../releases) sayfasından `myFoam-<sürüm>-windows.zip` dosyasını indirin (~430 MB, açılmış hâli ~1,5 GB).
2. İstediğiniz bir klasöre açın (derleyici için yolunda boşluk olmayan bir klasör, ör. `C:\myFoam`, en iyisidir).
3. `myFoam.exe`'yi çalıştırın.

Her şey klasörün içindedir (`runtime\`): OpenFOAM v2606 (OpenCFD'nin resmi Windows derlemesi), numpy'lı gömülü
Python, paralel çözüm için Microsoft MPI ve kendi kodunuzu derlemek için MSYS2/GCC. İlk açılış, Windows Defender
dosyaları taradığı için ~30–60 sn sürebilir; sonrakiler birkaç saniyedir. Exe kod imzalı olmadığından Windows
"bilinmeyen yayımcı" uyarısı gösterebilir: *Ek bilgi → Yine de çalıştır*.

Verileriniz: vakalar `%USERPROFILE%\myFoam\cases`, ayarlar `%USERPROFILE%\.myfoam` altında. Kaldırmak için
klasörü silin (isterseniz `%LOCALAPPDATA%\myFoam` klasörünü de).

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

Sunucu yalnızca `127.0.0.1` üzerinde dinler; `Host`/`Origin` başlığı yerel olmayan istekleri reddeder.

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
node tests/cad/test_kernel.mjs
```

Windows'ta `tools\test-native.ps1 -Sandbox <klasör> -Port <port> tests\test_x.py …` testleri paketteki
çalışma ortamıyla, ayrı bir ev klasöründe çalıştırır. Tam liste [docs/REFERANS.md](docs/REFERANS.md#testler)
dosyasında.

## Lisans

**myFoam'un kendi kodu kamu malıdır** ([The Unlicense](LICENSE)). Yazar bu yazılımı lisanslamaz ve hiçbir koşul
koymaz: herkes dilediği gibi indirebilir, kullanabilir, değiştirebilir, adını değiştirip yeniden yayımlayabilir ve
dağıtabilir — kişisel ya da ticari amaçla, değiştirerek ya da olduğu gibi. Kaynak belirtmek hoş olur ama zorunlu
değildir. Yazılım **hiçbir garanti olmadan** sunulur; CFD sonuçlarına güvenmeden önce onları doğrulayın.

Windows paketindeki üçüncü taraf bileşenler (OpenFOAM, Python, numpy, MS-MPI, MSYS2/GCC) kendi lisanslarına
tabidir — bkz. [NOTICE.md](NOTICE.md).

Bu yazılım OpenCFD Limited tarafından onaylanmamış veya desteklenmemiştir. OpenCFD Limited, OpenFOAM yazılımının
üreticisi ve dağıtıcısı (www.openfoam.com) ile OPENFOAM® ve OpenCFD® ticari markalarının sahibidir.

## Yazar

Salih Said ÇATALBAŞ — saidcatalbas@gmail.com
