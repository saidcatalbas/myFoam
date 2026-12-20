# cfMesh'i Windows paketine ekleme — tasarım

Tarih: 2026-12-19. Durum: yaklaşımı kullanıcı seçti ("exe katmanında"), kaynak kodu sunumunu da ("Release'e
kaynak ekle"); belge onay bekliyor. CAD işinden sonra
sıradaki iş olarak not edilmişti ("indirme gerektirir, önce tasarım + onay"). Commit/push ve Release yalnız kullanıcı
isteyince; indirme onaysız yapılmaz.

## Amaç ve neden

myFoam'ın hedefi, bir OpenFOAM simülasyonunu başka hiçbir araca gerek duymadan baştan sona yürütmek. Linux / WSL
kurulumunda cfMesh (cartesianMesh, tetMesh, pMesh, cartesian2DMesh) varsa Mesh paneli onu kullanıyor. Windows paketinde
ise cfMesh yok: ESI'nin mingw derlemesi onu içermiyor. Windows kullanıcısı kapalı bir yüzeyden hızlı, hex ağırlıklı
bir mesh almak için snappyHexMesh'in arka plan kutusu, `locationInMesh` ve katman ayarlarıyla uğraşmak zorunda.
cfMesh'te ise tek gereken bir yüzey ve hücre boyutu.

Başarı:

1. Mevcut bir Windows kurulumu, uygulama içi tek dosyalık güncellemeyle (yeni `myFoam.exe`) cfMesh'i alır. 585 MB'lık
   tam paketi yeniden indirmesi gerekmez.
2. Güncellemeden sonra Mesh panelinin *cfMesh* bölümü kendiliğinden açılır. Bugün orada "kurulu değil" kutusu var.
   Kullanıcı yüzeyi ve hücre boyutlarını seçer, *Mesh oluştur*'a basar: cartesianMesh / tetMesh / pMesh çalışır ve
   checkMesh "Mesh OK" der.
3. Yeni indirilen tam paket de cfMesh'i içerir.

## Hedefler, hedef olmayanlar, anti-hedefler

Hedefler:

- cfMesh'in mesh üreticilerini ve yardımcı programlarını, paketin kendi OpenFOAM v2606 mingw derlemesiyle uyumlu
  biçimde derleyip exe'nin çalışma ortamı katmanıyla dağıtmak.
- Derlemeyi tekrarlanabilir kılmak. Kaynağın SHA256'sı sabitlenir, derleme tek komutla yapılır, sonuçta bir dosya
  listesi ve sürüm bilgisi bulunur.
- Gerçek OpenFOAM ile çalışan bir test eklemek.

Hedef olmayanlar (sonraki işler):

- CAD'in *Mesh'e gönder* akışında cfMesh'i snappy'ye seçenek yapmak. Aynı şey Parametrik Çalışma, 2B CAD yolu ve
  bölge gövdeleri için de geçerli.
- OpenMP ile çok çekirdekli cfMesh. Runtime'da `libgomp` yok; ilk sürüm tek çekirdek.
- cfMesh bölümünün arayüzünü genişletmek (sınır katmanları, yerel inceltme, nesne inceltme). Bugünkü bölüm olduğu
  gibi kalır.
- Linux / WSL / Docker kurulumlarında değişiklik.

Anti-hedefler (teknik olarak çalışsa bile başarısızlık sayılır):

- exe'nin ölçüsüz büyümesi. cfMesh'in katmandaki **sıkıştırılmış** payı 50 MB'ı geçerse iş durur ve kullanıcıya
  sorulur (geri dönüş: tam paket).
- Kaynağı belirsiz ya da hazır indirilmiş ikililer. Her şey, SHA256'sı belli kaynaktan bu makinede derlenir.
- Runtime'ın kendisini değiştirip tam paket zorunluluğu getirmek (`<!-- myfoam:full-package -->` işareti gerekmemeli).
- Mevcut snappy / blockMesh akışlarında herhangi bir değişiklik.
- myFoam'ın açılışının belirgin biçimde yavaşlaması (bkz. Tasarım 3: katman denetimi).

## Bugünkü durum (incelemede bulunanlar)

- **Arayüz hazır.** `web/js/panels/mesh.js` (~1397) cfMesh bölümünü `S.env.apps` içinde `cartesianMesh` varsa
  gösteriyor: mesher seçimi, yüzey, maks / sınır / min hücre boyutu. `POST /api/template/dict kind=meshDict`
  (`server/app.py` ~992) `system/meshDict` yazıyor, ardından seçilen mesher ve checkMesh çalışıyor. Yoksa "cfMesh bu
  çalışma ortamında kurulu değil" kutusu çıkıyor. `run.js` da `system/meshDict` + `cartesianMesh` varsa bir adım
  öneriyor. `main.js` `MESH_APPS` ve `app.py` `MESH_GENERATORS` cfMesh adlarını zaten biliyor.
- **Program bulma hazır.** `server/foamenv.py` yerli Windows ortamında `FOAM_SITE_APPBIN =
  <OpenFOAM>/site/v2606/platforms/win64MingwDPInt32Opt/bin` tanımlıyor. Bu klasörü PATH'e katıyor ve `apps()` ile
  orada `.exe` arıyor. cfMesh programları buraya konursa uygulama onları başka değişiklik olmadan görür.
- **Derleme araçları runtime'da.** `tools/native/build_runtime.ps1` runtime'a mingw64 GCC 16 (MSYS2), make, bash,
  wmake, `win64Mingw` kuralları (`tools/native/rules/win64Mingw`) ve bütün `src/**/lnInclude` başlıklarını koyuyor.
  Kütüphaneler DLL olarak `platforms/win64MingwDPInt32Opt/bin`'de duruyor; `ld` DLL'lere doğrudan bağlanıyor.
  Derleyici paneli kullanıcı kodunu bu araçlarla derliyor: GCC 16 ile ESI'nin DLL'lerine bağlanmak çalışıyor.
  **WSL gerekmiyor.** CLAUDE.md'deki "runtime yeniden üretimi için WSL" notu tüm runtime içindir, cfMesh için değil.
- **Pürüzler.** Windows'ta yalnız büyük/küçük harfle ayrılan ~130 başlık yeniden adlandırılmış
  (`src/case-renames.txt`, satır biçimi `eski yeni`, ör. `barycentric.H barycentric_1.H`). cfMesh kaynağındaki
  `#include` satırlarına aynı eşleme uygulanmalı. Runtime'da `libgomp-1.dll` yok, bu yüzden OpenMP kapalı derlenmeli.
- **Katman (overlay) mekanizması.** `tools/build_exe.ps1` depo dosyalarını `overlay.zip`'e koyuyor (manifest:
  `file <sha256> <rel>`, `@FOAM@` = runtime'daki `OpenFOAM-v*` klasörü). `Launcher.cs` `Overlay.Target` yalnız
  `tools\` ve `openfoam\` altına yazmaya izin veriyor. Katman, `runtime\.overlay-version` damgası farklıysa her
  başlangıçta uygulanıyor; dosyaları SHA256 ile denetleyerek yazıyor, silme yapmıyor. **Ancak** plan
  (`Overlay.MakePlan`, `ApplyOverlayAtStart`'tan her açılışta çağrılıyor) damga güncel olsa bile `overlay.zip`'in
  tamamını belleğe alıyor ve katmandaki her hedef dosyanın SHA256'sını yeniden hesaplıyor (`Launcher.cs` ~1450–1483).
  Bugün birkaç küçük dosya için önemsiz; on MB'larca cfMesh ikilisiyle her açılışı yavaşlatır. `build_release.ps1` paketteki
  runtime'a `myFoam.exe --apply-overlay` ile aynı katmanı uyguluyor: tam paket de katmanın içeriğini alıyor.
- **Güncelleme.** `server/updater.py` Release'teki `myFoam.exe`'yi indirip değiştiriyor (en çok 512 MB). Tam paket
  işareti yoksa uygulama içi güncelleme öneriliyor.

## Yaklaşımlar

1. **Tam pakette (runtime'a):** cfMesh `build_runtime.ps1`'e bir adım olarak girer. En basit yol, ama mevcut kullanıcı
   ~585 MB'ı yeniden indirir ve Release notları tam paket işareti ister.
2. **exe'nin çalışma ortamı katmanında (seçilen):** cfMesh bir kez geliştirici makinesinde, runtime'ın kendi
   araçlarıyla derlenir. Programlar `overlay.zip`'e girer ve uygulama içi güncelleme onları `site` klasörüne yazar.
   Bedeli exe'nin büyümesi: bugün ~2 MB, cfMesh ile tahminen birkaç on MB. Kesin boyut derleyince belli olur; 50 MB
   sınırı yukarıda.
3. **Kullanıcının makinesinde derleme:** Pakete kaynak girer, Mesh panelinde *cfMesh'i derle* düğmesi olur. Paket
   büyümez, ama ilk kullanımda muhtemelen yarım saatlik derleme ve kullanıcı makinesinde hata riski var.

Kullanıcı 2'yi seçti. Gerekçe: tek tıklık güncellemeyle gelir, derleme bir kez yapılır ve test edilmiş olarak
dağıtılır.

## Tasarım

### 1. Kaynak (indirme onayla)

- Tercih edilen kaynak: OpenFOAM v2606 kaynak arşivi `OpenFOAM-v2606.tgz`. `build_runtime.ps1` aynı arşivi zaten
  indiriyor (SHA1 `b750bea07b67049fccf811679d4f20671b0b0b00`). İçinde `modules/cfmesh` varsa runtime ile birebir aynı
  sürümdür. Yoksa OpenCFD'nin cfMesh modül deposundaki (`Community/integration-cfmesh`) v2606'ya karşılık gelen
  etiket kullanılır.
- Hangisinin kullanılacağı ilk indirmede doğrulanır. İndirmeden önce kullanıcıya adres ve boyut söylenip onay alınır.
  Seçilen kaynağın SHA256'sı derleme betiğine sabitlenir.
- İndirilen arşiv ve derleme çıktısı depoya girmez. Yer: `%USERPROFILE%\myFoam-dagitim\cfmesh-v2606\` (kaynak
  arşivi, `bin\` çıktısı, manifest). Yol kısa, boşluksuz ve bulut eşitlemesinin dışında olmalı.

### 2. Derleme betiği: `tools/native/build_cfmesh.py`

`py -3 tools/native/build_cfmesh.py --runtime <runtime> --source <arşiv ya da klasör> --out <klasör> [--install]`

- **Ortam.** `server/foamenv.py`'nin yerli Windows ortamı kullanılır (Derleyici ile aynı ortam değişkenleri).
  Komutlar runtime'ın `tools/usr/bin/bash.exe` + `tools/myfoam-run.sh` ile çalışır.
- **Çalışma klasörü.** Kısa bir yolda açılır (ör. `C:\mf-work\cfmesh`, parametreyle değişir); 260 karakter sınırı
  nedeniyle.
- **Başlık adları.** Kaynak açıldıktan sonra her `.C` / `.H` dosyasındaki `#include "X"` satırları
  `src/case-renames.txt` eşlemesine göre yeniden yazılır. Kaç satırın değiştiği yazdırılır.
- **OpenMP kapalı.** `Make/options` dosyalarındaki `$(COMP_OPENMP)` / `$(LINK_OPENMP)` ya da `-fopenmp` /
  `-DUSE_OMP` boş geçilir. cfMesh OpenMP'siz tek iş parçacığıyla derlenebiliyor; bunu ilk derleme doğrular.
- **Çıktı yeri.** `FOAM_USER_APPBIN` ve `FOAM_USER_LIBBIN` çalışma klasöründeki geçici bir yere yönlendirilir, böylece
  kullanıcının `OpenFOAM/<user>-v2606` klasörüne hiçbir şey yazılmaz. Sonra cfMesh'in `Allwmake`'i (ya da kütüphane
  + uygulamalar için `wmake`) çalıştırılır.
- **Toplama.** Bütün `.exe` ve `.dll` dosyaları `--out\bin\` içine toplanır. DLL'ler programların yanına konur,
  çünkü mingw düzeninde PATH'te yalnız `bin` var. `strip --strip-unneeded` ile küçültülür (runtime'da varsa).
- **Manifest.** `--out\cfmesh-manifest.txt` yazılır: kaynak adı + SHA256, derleme tarihi, `g++ --version` ilk
  satırı, dosya listesi + SHA256 + boyut, toplam boyut. Sıkıştırılmış boyut 50 MB'ı geçerse betik uyarıyla biter
  (anti-hedef).
- **Lisans.** cfMesh GPL-3'tür. Kaynaktaki lisans dosyası ve kaynağın adresini + SHA256'sını söyleyen kısa bir
  `KAYNAK.txt` `--out\` altına konur. Derlemede değiştirilmiş kaynağın nasıl sunulacağı aşağıda: *Lisans ve
  kaynak kodu*.
- `--install`: çıktıyı verilen runtime'ın `site/v2606/platforms/win64MingwDPInt32Opt/bin` klasörüne kopyalar.
  Geliştirme ve testte, `myFoam-dagitim` runtime'ında kullanılır; yalnız ekleme yapar, var olan dosyaya dokunmaz.

### 3. Katmana ekleme

- `tools/build_exe.ps1` `-CfMesh <klasör>` parametresi alır. Verilirse `<klasör>\bin\*` dosyaları
  `openfoam/@FOAM@/site/v2606/platforms/win64MingwDPInt32Opt/bin/<ad>` olarak, lisans dosyaları da
  `openfoam/@FOAM@/site/v2606/cfmesh/` altına katmana girer. `v2606`, `cfmesh-manifest.txt`'ten ya da `@FOAM@`
  klasör adından türetilir. Verilmezse exe bugünkü gibi cfMesh'siz üretilir ve betik bunu bir satırla söyler
  (geliştirme derlemeleri için).
- Yollar `openfoam\` altında; `Overlay.Target` zaten izin veriyor, yol kuralları değişmez.
- **`Launcher.cs` değişikliği (benim kararım, okuyucu incelemesinden):** normal açılışta damga güncelse (`Decide` →
  `current`) katman dosyalarının SHA256'sı hesaplanmaz ve `overlay.zip` yalnız manifest için açılır, tamamı belleğe
  kopyalanmaz. Dosya başına karşılaştırma (`Changed`) yalnız karar `apply` olduğunda, bir de `--plan` / `--selftest`
  / `--apply-overlay` raporlarında yapılır. `test_launcher.py`'ye bir durum eklenir: damga güncelken normal
  açılış katman dosyalarını yeniden yazmaz ve günlükte `current` görünür; damga eskiyken cfMesh dosyaları yazılır.
  Katmanın ilk uygulanması dosya başına SHA256 denetimiyle yapılır; büyük ikililerde birkaç saniye sürebilir.
- `tools/build_release.ps1` `-CfMesh` ister. Verilmezse durur, çünkü cfMesh'siz bir Release yeni tam paket
  kullanıcılarında cfMesh'i eksik bırakırdı. Paketteki runtime cfMesh'i zaten `--apply-overlay` ile alır.
- Release notları tam paket işareti taşımaz: değişiklik katmanla taşınır.
- **Hedef kurulumlar (benim kararım):** uygulama içi güncellemenin geldiği 1.8.0 ve sonraki kurulumlar. Bunların
  runtime'ı aynı `tools/native` ile üretildi (v1.8.0'dan beri değişmedi) ve OpenFOAM `bin`'inde GCC 16 çalışma
  zamanı DLL'leri var; cfMesh kütüphanesi onlara bağlanır. Daha eski kurulumlar tam paketi indirmeli; Release
  notunda bir satırla söylenir. Yalnız 1.9.0 runtime'ı burada test edilebilir.

### 4. Uygulama

- Mesh panelindeki cfMesh bölümü, programlar görünür olunca kendiliğinden açılır.
- **Kısmen çalışan cfMesh (benim kararım):** `cartesianMesh` derlenemez ya da `test_cfmesh.py`'de mesh
  üretemezse iş durur ve kullanıcıya sorulur. tetMesh, pMesh, cartesian2DMesh ya da bir yardımcı program
  derlenemez veya testte başarısız olursa o program pakete girmez. Mesh panelindeki *Mesher* listesi `S.env.apps`'e
  göre süzülür, yalnız ortamda bulunan mesher'lar listelenir. Mevcut etiketler kullanılır, yeni metin gerekmez.
  Hangi programların neden dışarıda kaldığı `cfmesh-manifest.txt`'e ve CHANGELOG'a yazılır.
- Builder doğrulamalı: `S.env.apps` listesi katman uygulandıktan sonra başlayan sunucuda `cartesianMesh`'i içeriyor
  mu; `run.js`'in cfMesh adımı ve *Mesh oluştur* yerli Windows'ta uçtan uca çalışıyor mu. Gerekirse küçük
  düzeltmeler yapılır (örneğin Windows'ta yolların `meshDict`'e yazımı).
- "cfMesh bu çalışma ortamında kurulu değil" kutusu kalır (cfMesh'siz Linux / WSL kurulumları için).

### Lisans ve kaynak kodu (kullanıcının kararı: "Release'e kaynak ekle")

Derleme cfMesh kaynağını değiştiriyor (`#include` adları, OpenMP kapalı) ve ikilileri `myFoam.exe` ile dağıtıyor.
Mevcut düzen (`NOTICE.md`, paketteki `lisanslar\KAYNAK-KODU.txt`) değişmemiş OpenFOAM ikilileri için yalnız kaynak
adresini gösteriyor. cfMesh için tam olarak derlenen kaynak her Release'e eklenir:

- `build_cfmesh.py` derlemeden hemen önceki (değişiklikler uygulanmış) kaynak ağacını `--out\cfmesh-src-v2606.zip`
  olarak paketler. İçinde şunlar bulunur: cfMesh'in kendi dosyaları, lisansı, derleme betiğinin uyguladığı
  değişikliklerin kısa açıklaması (`MYFOAM-CHANGES.txt`: hangi dosyada kaç `#include` değişti, OpenMP nasıl
  kapatıldı) ve asıl kaynağın adresi + SHA256'sı. Bu zip derlenen ikililerle aynı çalıştırmadan çıkar;
  `cfmesh-manifest.txt` zip'in SHA256'sını da yazar.
- `tools/build_release.ps1` bu zip'i Release çıktı klasörüne kopyalar ve `SHA256SUMS`'a ekler. Release adımları
  zip + exe + `SHA256SUMS` + `cfmesh-src-v2606.zip` yükler (CLAUDE.md'deki Release adımı güncellenir).
- `KAYNAK.txt` (katmanda, `site/v2606/cfmesh/`), `NOTICE.md` (bileşen tablosuna cfMesh satırı) ve paketteki
  `lisanslar\KAYNAK-KODU.txt` kaynağın Release'teki bu dosya olduğunu söyler. Release'in etiketi ve dosya adı
  yazılır, adres `github.com/saidcatalbas/myFoam/releases`.
- Kaynak zip'i cfMesh içermeyen bir derlemede üretilmez. `build_release.ps1` zaten `-CfMesh` olmadan durur, bu
  yüzden her Release'te ikisi birlikte bulunur.

### 5. Testler

- **`tests/test_cfmesh.py` (yeni, gerçek OpenFOAM).** Kendi sunucusunu `MYFOAM_TEST_PORT`'ta açar. Kapalı,
  yüzleri adlı bir kutu STL'i (`inlet`, `outlet`, `walls`) yazar, `template/dict kind=meshDict` ile `meshDict` kurar.
  Sırayla `cartesianMesh`, `tetMesh`, `pMesh` çalıştırır; her birinde checkMesh "Mesh OK", hücre sayısı > 0 ve yama
  adları korunmuş olmalı.
  - `cartesianMesh` ortamda yoksa "SKIP: cfMesh yok" yazıp 0 ile çıkar.
  - Builder, CI'daki Ubuntu apt OpenFOAM v2606 paketinde cfMesh olup olmadığına bakar: varsa test CI'a eklenir,
    yoksa yalnız yerel listede kalır.
- **`tests/test_launcher.py` (Windows).** Sahte, iki küçük dosyalık bir `-CfMesh` klasörüyle exe üretilir.
  `--plan` / `--apply-overlay` sonrası dosyalar `site/v2606/platforms/win64MingwDPInt32Opt/bin` altında olmalı.
  Ayrıca `-CfMesh` verilmeden üretilen exe'nin katmanı eskisi gibi kalmalı.
- **Uçtan uca (elle).** Gerçek cfMesh ile üretilen exe, `build_release.ps1` paketinde `--selftest` ve `test_cfmesh.py`.
  Arayüzde Mesh panelinin cfMesh bölümü tarayıcıda denenir.

### 6. Belgeler

- `CHANGELOG.md`.
- `README.md` / `README.tr.md`: Windows paketinin içeriği, test listesi.
- `docs/REFERANS.md`: Mesh paneli, mimari, derleme adımları, test listesi; "cfMesh (WSL modunda)" ifadesi düzeltilir.
- `CLAUDE.md`: "cfMesh Windows paketinde yok" sınırlaması kalkar; ikililerin yeri ve derleme komutu eklenir;
  Release adımlarına `-CfMesh` girer.
- `tools/manual/manual_content.py`: sınırlama paragrafı, varsa.
- Yeni arayüz metni çıkarsa i18n akışı uygulanır.

## Kısıtlar

- Sunucu yalnız stdlib + numpy; arayüz saf ES modülü. Derleme betiği stdlib Python ile yazılır.
- Build çıktıları (cfMesh ikilileri, `myFoam.exe`, zip'ler) asla commit edilmez.
- İndirme, kurulum ve uzun işler kullanıcıya sorulmadan yapılmaz. Release her seferinde ayrı onay ister.
- Kod yorumları ve commit mesajları İngilizce, kullanıcıya giden metinler Türkçe.
- Güvenlik denetimleri gevşetilmez: katman yolu kuralları (`tools\` / `openfoam\`) aynen kalır.

## Builder'a bırakılanlar

- `Allwmake` mi, kütüphane ve uygulamalar için ayrı ayrı `wmake` mi; hangi cfMesh yardımcı programlarının
  pakete gireceği. Varsayılan hepsi; boyut sınırı aşılırsa yalnız dört mesher ve onların ihtiyaç duyduğu kütüphane.
- OpenMP bayraklarının hangi yolla kapatılacağı (kural dosyası mı, `Make/options` yeniden yazımı mı).
- Test STL'inin boyutu ve hücre boyutları: testin birkaç saniyede bitmesi yeterli.
- `strip` yoksa küçültmenin atlanması.

## Riskler

- cfMesh mingw ile derlenmeyebilir. Emsal: blueCFD-Core, cfMesh'i MinGW ile Windows'a derlemişti. İlk derleme
  denemesi bu riski hemen ortaya çıkarır; başarısız olursa iş durur ve kullanıcıya sorulur.
- GCC 16 ile ESI'nin GCC 9 DLL'leri arasındaki ABI. Emsal: Derleyici paneli aynı birleşimle çalışıyor. Yine de
  test_cfmesh bunu gerçek mesh üretimiyle sınar.
- Tek çekirdek cfMesh büyük mesh'te yavaş kalabilir; OpenMP sonraki iş.
- Boyut: 50 MB sıkıştırılmış sınırı aşılırsa kullanıcıya sorulur.
