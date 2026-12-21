# myFoam — Claude için proje notları

## Proje ve durum
- OpenFOAM® v2606 için tarayıcıdan kullanılan, hafif ve eksiksiz bir arayüz: CAD → geometri → mesh → fizik/BC → çözüm →
  sonuçlar, artı teşhis, derleyici, CHT, parametrik çalışma, rapor ve doğrulama. Windows paketi kurulumsuz çalışır
  (`myFoam.exe` + `runtime\` = OpenFOAM mingw derlemesi, gömülü Python + numpy, MS-MPI, MSYS2/GCC).
- Tek geliştirici: Salih Said ÇATALBAŞ. Repo: github.com/saidcatalbas/myFoam (`origin`). Lisans: Unlicense (kamu malı).
- Sürüm **1.12.0** (tek kaynak: `server/app.py` `VERSION`), 2026-12-21'de GitHub Release olarak yayınlandı: CAD
  sadeleştirme, hazır CFD şekilleri, 2B vakalar, bölge gövdeleri, parametreler ve Windows paketinde cfMesh. Önceki
  Release 1.11.0 (2026-12-14); 1.9.0 ve 1.10.0 Release olarak hiç yayınlanmadı, 1.11.0 onları da içerir. 1.10.0:
  CAD'den çok bölgeli model (*Bölgelere ayır*, CHT dışa aktarma, bölge mesh sihirbazı).
- **Süren iş (kullanıcı, 2026-12-13/14): yeni özellikler, sırayla** — (1) taslak ölçü / geometrik kısıt çözücüsü
  (`web/js/cad/constraints.js`, `consdraw.js`) ve (2) katılarda 3B radyus/pah (`web/js/cad/fillet.js`, ağaçta
  `fillet` düğümü) bitti, `main`'de ve 1.11.0'da (`09edf3f`, `fabe3f7`). Word/PDF kılavuzlar hâlâ 1.10.0'ınki:
  bu iki özelliği anlatmıyor (yalnız `manual_content.py`'deki sınırlama paragrafları güncel). Tasarım/plan:
  `docs/superpowers/specs|plans/2026-12-14-*`.
- **Biten iş (kullanıcı, 2026-12-19): CAD/taslak/geometri "başka araca gerek kalmasın", sadeleştir** — onaylanan
  üç aşama, sırayla: (1) sadeleştirme — tek *Ekle* menüsü, seçime uyan işlemler, Adımlar şeridi + *Mesh'e gönder*,
  taslak araç çubuğu grupları ve seçime uyan kısıt düğmeleri (`web/js/cad/workflow.js`, `constools.js`; tasarım/plan
  `docs/superpowers/specs|plans/2026-12-19-cad-simplify*`); (2) hazır CFD şekilleri (NACA, boru, T-bağlantı,
  venturi/lüle, kanatçıklı soğutucu; yüzleri adlı; `web/js/cad/shapes.js`) + 2B vaka yolu (2B akış alanı / 2B taslak
  çekme → kapaksız dilim kopyası + snappy + extrudeMesh + empty; `server/mesh2d.py`, `ext_mesh2d.py`; tasarım/plan
  `docs/superpowers/specs|plans/2026-12-19-cad-shapes-2d*`). (1) ve (2) bitti, (2)'nin bütün dal incelemesi yapıldı
  ve önemli bulguları düzeltildi; (3) ölçüm aracı (`measure.js`), bölge gövdeleri (inceltme / MRF / gözenekli
  cellZone; `package.js`, `server/cadzones.py`, `ext_cadzones.py`), adlı model parametreleri + gövdeyi izleyen akış
  alanı (`params.js`), Parametrik Çalışma'da CAD parametresi (`genworker.js`, `server/geomvariant.py`, `locate.py`)
  uygulandı (tasarım/plan `docs/superpowers/specs|plans/2026-12-19-cad-zones-params-measure*`, defter
  `.superpowers/sdd/2026-12-19-cad-zones-params-measure/progress.md`); bütün dal incelemesi yapıldı, önemli
  bulguları düzeltildi (geometri kimliği denetimi, gizli bölge gövdesi onayı, çalışma modeli gönderilen kopyadan
  `cad/.exported/<model>.json` → `<çalışma>/geom/model.json`, boş cellZone uyarısı). Üçü de tek commit'te
  (`762381c`) 2026-12-19'da `main`'e birleştirildi; 1.12.0'da yayınlandı.
  Bu değişiklikten önce gönderilmiş CAD modellerinin gönderilen kopyası yok: CAD parametreli çalışma için model bir
  kez daha *Mesh'e gönder*ilmeli. Word/PDF kılavuzlar bu üç aşamayı anlatmıyor. STEP içe aktarma ayrı proje
  (ertelendi). Commit/push yalnız kullanıcı isteyince.
- **Biten iş (kullanıcı, 2026-12-19/20): cfMesh'i Windows paketine ekleme** — tasarım
  `docs/superpowers/specs/2026-12-19-cfmesh-windows-design.md` (onaylı: exe katmanında, Release'e kaynak zip'i),
  plan `docs/superpowers/plans/2026-12-20-cfmesh-windows.md`, defter `.superpowers/sdd/2026-12-20-cfmesh-windows/
  progress.md` (kararlar ve ertelenenler). Bütün dal incelemesi yapıldı, önemli bulguları düzeltildi; tek commit'te
  (`795d886`) 2026-12-20'de `main`'e birleştirildi; 1.12.0'da yayınlandı (Release'ler `-CfMesh` ile üretilir).
  cfMesh `tools/native/build_cfmesh.py` ile runtime'ın kendi
  araçlarıyla derlenir, `build_exe.ps1 -CfMesh` ile exe katmanına girer (`site\v2606\platforms\…\bin`), Release'e
  `cfmesh-src-v2606.zip` eklenir; `build_release.ps1` `-CfMesh`'siz durur. Yan bulgular: win64Mingw wmake kuralları
  OpenFOAM başlık klasörlerini `-iquote` + `-idirafter` veriyordu, GCC 16.2 `-iquote`'u atıp doğrudan `"Time.H"`'ı
  sistemin `time.h`'ına düşürüyordu → kurallar yalnız `-iquote` (katmanla kullanıcılara gider; Derleyici'yi de
  düzeltir; `#include <X.H>` artık bulunmaz, tırnak gerekir). `FMSToVTK` her pakette dışarıda (Kaspersky'nin
  sezgiseli bağlanır bağlanmaz siliyor, hatalı alarm). Başlatıcı güncel damgada da dosyaların varlığını denetler,
  eksik dosyayı yeniden yazar; `build_release.ps1` kopyadaki cfMesh `site` bin klasörünü önce boşaltır.
- Ayrıntılı Türkçe teknik başvuru: `docs/REFERANS.md` (paneller, mimari, **tam test listesi**). Kullanıcıya dönük
  özellik listesi: `README.md` / `README.tr.md`. Ayrıntı için önce oraya bak; burada tekrarlanmıyor.

## Yapı
- `server/` — Python 3 stdlib + numpy, başka bağımlılık yok. `app.py`: ThreadingHTTPServer, `@route(method, path)`
  ile REST + SSE. `ext_*.py` eklentileri `app.py` sonunda yüklenir, `register(A)` ile kendi rotalarını ekler (yeni
  büyük özellik = mantık `<ad>.py` + rotalar `ext_<ad>.py`). `foamdict.py`: kayıpsız sözlük ayrıştırıcı/yazıcı.
  `foamenv.py`: OpenFOAM ortamı (yerli Windows / WSL / Linux). `jobs.py`: iş hattı. `peercheck.py`, `privacy.py`: güvenlik.
- `web/` — saf JavaScript ES modülleri; build yok, npm/CDN yok. `js/main.js` kabuk, `js/panels/*.js` paneller,
  `js/cad/` (BSP-CSG çekirdeği `kernel.js`, `model.js`, `sketch*.js`, `features.js`, `worker.js`), `js/viewer3d.js`
  (WebGL2), `js/i18n.js` + `js/i18n/<dil>.json`. `web/dev/*.html` geliştirici demo sayfaları.
- `tools/` — `launcher/Launcher.cs` (myFoam.exe, C# 5/.NET 4), `build_exe.ps1`, `build_release.ps1`, `native/`
  (runtime üretimi; `cmd/`, `rules/win64Mingw/`, `myfoam-run.sh` exe içindeki *runtime overlay*'e girer), `i18n/`,
  `manual/` (Word kılavuz üreteci), `distro/` (eski WSL dağıtımı).
- `tests/` — çoğu düz betik (`check(cond, msg)` → "ok: …", hata = sıfırdan farklı çıkış kodu); `unittest` az.
  Sunucu gereken testler kendi sunucusunu `MYFOAM_TEST_PORT`'ta açar. `tests/cad/*.mjs` node ile çalışır.
- `docs/manual/` (TR/EN Word + PDF, her biri 30–45 MB) ve `docs/screenshots/` (Türkçe kökte, İngilizce `en/`,
  1920×1080) büyük ikili dosyalar: okuma.
- Kökte git'e girmeyen dosyalar: `myFoam-1.9.0-windows.zip` (584 MB, runtime dahil tam paket), `myFoam.exe` (1.9.0),
  `tools/launcher/obj/` (exe derleme artığı), `.claude/`.

## Bu bilgisayar (2026-12-16 kontrolü; repo `C:\saidcatalbasrepo\myFoam`, kullanıcı `pc`)
- Var: Git 2.56, **Node.js 26** (altı CAD takımı bununla geçti; CI Node 22), **GitHub CLI 2.106** (`gh`, giriş
  yapılmış), Python 3.14 (`py -3`, varsayılan) ve 3.12 (`py -3.12`), ikisinde de numpy 2.5.5; python-docx 1.2.0
  (kılavuz) yalnız 3.14'te; Windows PowerShell 5.1, .NET Framework `csc.exe` (exe derlenir), OpenSSH, Word.
  **Python'u `py -3` ile çağır**: `python`/`python3` Microsoft Store takma adı, çalışmaz. Türkçe çıktı için
  `PYTHONIOENCODING=utf-8`. Yeni kurulan araç açık oturumun PATH'inde görünmeyebilir: "yok" demeden önce
  `C:\Program Files\...` altına bak.
- **Runtime** (2026-12-14 açıldı): `%USERPROFILE%\myFoam-dagitim\myFoam-1.9.0\runtime` (kökteki 1.9.0 zip'inden;
  `tar` Windows'ta özel karakterli adlarda takıldı, Python `zipfile` ile açıldı). Dev/test betikleri bunu bulur;
  1.11.0 ve 1.12.0 paketleri de bununla üretildi (`tools/native` v1.8.0'dan beri değişmedi; 2026-12-20'de wmake
  kuralları değişti, exe katmanıyla gelir).
- **cfMesh** (2026-12-20): kaynak `%USERPROFILE%\myFoam-dagitim\cfmesh-v2606\src\OpenFOAM-v2606.tgz` (69 MB,
  SourceForge, SHA1 `build_runtime.ps1` ile aynı, SHA256 `build_cfmesh.py`'de sabitli; cfMesh içinde
  `plugins/cfmesh`), çıktı `%USERPROFILE%\myFoam-dagitim\cfmesh-v2606\out` (Release'te `-CfMesh` buraya), çalışma
  klasörü `C:\mf-work\cfmesh` (her derlemede silinir; derleme ~10 dk, `-j 12`). Geliştirme runtime'ına `--install`
  ile kuruldu (`site\v2606\…`). `%TEMP%` altındaki bir çalışma klasöründe wmake çalışmaz (MSYS2 onu `/tmp` yapar).
- **Virüs koruması: Kaspersky 21.27** (Defender'ın gerçek zamanlı koruması kapalı; Defender kaydında iz aramak boşuna).
  Kendi raporu salt okunur alınır: `& "C:\Program Files (x86)\Kaspersky Lab\Kaspersky 21.27\avp.com" REPORT
  File_Monitoring /RA:<dosya>` (davranış analizi için `SW2`). 2026-12-20'de: `FMSToVTK.exe`'yi derlenir derlenmez
  sildi (`VHO:Trojan-PSW.Win32.Convagent.gen`); `test_launcher`'a eklenen, `%TEMP%`'teki sahte runtime'la
  `build_release.ps1` çalıştıran adımda PowerShell'i "PDM:Trojan.Win32.Generic" diye durdurup **depodaki
  `tools/build_release.ps1`'i karantinaya alıp sildi** (bir sonraki denemede süreç 15 dk asılı kaldı). O adım
  kaldırıldı; testlerden `build_release.ps1` çalıştırma. Gerçek sürüm koşuları (`C:\mf-dist-test`) işaretlenmedi,
  `myFoam.exe` temiz. Kaspersky ayarlarına (dışlama vb.) yalnız kullanıcı dokunur.
- Yok:
  - **`kure` demo vakası** (`%USERPROFILE%\myFoam\cases\kure`, çözülmüş küre vakası; test_meshops, test_bccheck,
    test_postproc ister; `MYFOAM_KURE=<vaka>` ile de verilir). Repoda yok, eski bilgisayardan taşınmalı.
  - İsteğe bağlı: WSL dağıtımı (eski WSL modu, test_remote entegrasyonu, runtime yeniden üretimi)
    `wsl --install -d Ubuntu-24.04`; Docker.
- `.claude/launch.json` (git dışı) bu bilgisayara göre güncellendi: `myFoam-sandbox` yapılandırması
  `tools/test-native.ps1 -Serve` ile yalıtılmış sunucuyu 8650'de açar (tarayıcı önizlemesi için).
- Bu bilgisayarda doğrulananlar: `compileall`; `test_foamdict_unit`, `test_results_diag_unit`, `test_study --unit`,
  `test_remote --unit`; `tests/cad/*` takımları; `test_updater`, `test_launcher` (test-native ile); `build_release.ps1`
  ile 1.11.0 ve 1.12.0 paketleri (açılan zip'te `myFoam.exe --selftest <dosya> --port N` gerçek runtime ile geçti).

## Komutlar (PowerShell, repo kökünden)
```powershell
tools\dev-native.cmd 8643                     # kaynak ağacından sunucu (runtime'ı myFoam-dagitim'de bulur) → http://localhost:8643
tools\dev-native.cmd 8643 C:\yol\runtime      # runtime'ı açıkça ver
powershell -ExecutionPolicy Bypass -File tools\test-native.ps1 -Sandbox $env:USERPROFILE\mf-sb\a1 -Port 8811 tests\test_api_smoke.py
powershell -ExecutionPolicy Bypass -File tools\test-native.ps1 -Sandbox $env:USERPROFILE\mf-sb\ui -Port 8650 -Serve   # yalıtılmış sunucu
py -3 tests\test_foamdict_unit.py             # runtime gerektirmeyen hızlı testler: + test_results_diag_unit.py,
py -3 tests\test_study.py --unit              #   test_remote.py --unit, test_mesh2d.py --unit, test_cadzones.py --unit,
                                              #   test_study_cad.py --unit
py -3 -m compileall -q server tests tools     # CI lint (Python)
node tests\cad\test_kernel.mjs                # + test_partition.mjs, test_sketch.mjs, test_features.mjs, test_constraints.mjs, test_fillet.mjs, test_workflow.mjs, test_shapes.mjs, test_measure.mjs, test_params.mjs, test_zones.mjs, fuzz_kernel.mjs 300 7
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1                  # → kökte myFoam.exe (web\favicon.ico'yu da yazar)
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1 -Out C:\tmp\mf\myFoam.exe -Obj C:\tmp\mf\obj   # repoya dokunmadan
py -3 tools\native\build_cfmesh.py --runtime <runtime> --source <OpenFOAM-v2606.tgz> --out <cfMesh out> [--install]   # cfMesh, ~10 dk
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1 -CfMesh <cfMesh out>   # exe katmanında cfMesh (Release exe'si hep böyle)
powershell -ExecutionPolicy Bypass -File tools\build_release.ps1 -OutDir C:\mf-dist -Runtime <runtime> -CfMesh <cfMesh out>   # zip + exe + cfmesh-src zip + SHA256SUMS
```
- Her sandbox kendi `USERPROFILE`'ını (vakalar, `~/.myfoam`, testcases) alır; paralel test takımlarına ayrı
  sandbox + port ver. İlk kullanımda `tests/make_testcases.py` çalışır (OpenFOAM tutorial'larını kopyalar).
- JS sözdizimi (CI ile aynı): `web\package.json`'a geçici `{"type":"module"}` yaz, `web\js\**\*.js` ve `tests\**\*.mjs`
  için `node --check`, sonra dosyayı sil.
- Uzun testler (validation, templates_run, cht, setup_switch, cad_regions…) gerçek OpenFOAM çalıştırır, dakikalar sürer.
- CI (`.github/workflows/tests.yml`): Ubuntu 24.04 + OpenFOAM v2606 apt; lint + hızlı testler. Windows paketi yalnız
  yerelde test edilir (`test_launcher.py` yalnız Windows).
- Kılavuz: `py -3 tools\manual\build_manual.py tr en` → `tools\manual\finish_docx.ps1 -Pdf docs\manual\*.docx` (Word ile
  içindekiler + PDF). İçerik `tools/manual/manual_content.py`'de.

## Ortam değişkenleri ve gizli dosyalar
- Geliştirme için zorunlu değişken yok; `dev-native.cmd` / `test-native.ps1` şunları kendisi ayarlar:
  `MYFOAM_OPENFOAM`, `MYFOAM_MSMPI`, `MYFOAM_TOOLS`, `PYTHONUTF8`. Testler: `MYFOAM_TEST_PORT`, `MYFOAM_APP_ROOT`,
  `MYFOAM_KURE`. Diğerleri: `MYFOAM_UPDATE_URL` (başka güncelleme kaynağı, yalnız https), `MYFOAM_CONTAINER` +
  `MYFOAM_PORT` (Docker), `MYFOAM_PEERCHECK=0` (aynı kullanıcı denetimini kapatır, yalnız hata ayıklama),
  `MYFOAM_DEV_ROOT`, `MYFOAM_SNAPSHOT_DEBOUNCE`; `MYFOAM_EXE`, `MYFOAM_LAUNCHER_*`, `MYFOAM_RUNTIME` launcher'dan gelir.
- `.env` veya sır dosyası yok. Uzak çalıştırma profilleri `~/.myfoam/remote.json` (yalnız SSH anahtar yolu; parola
  saklanmaz). Push için Git Credential Manager kullanılır.

## Kurallar ve alışkanlıklar
- **Bağımlılık ekleme**: sunucu yalnız stdlib + numpy; arayüz saf ES modülü (npm, CDN, build adımı yok).
- OpenFOAM sözlüklerine yazım hep `server/foamdict.py` üzerinden: yalnız değişen girdi, yorumlar/`#include`/`$makro`
  korunur. Kullanıcı dosyası değişmeden önce yedek; riskli işlemlerden önce `snapshots.py` anlık görüntüsü.
- Güvenlik denetimlerini gevşetme: sunucu `127.0.0.1`'e bağlanır, Host/Origin/CSRF, symlink ve aynı kullanıcı
  (`peercheck`) denetimleri var; `tests/test_security*.py` bunları sınar.
- Arayüz metinleri kodda **Türkçe** yazılır (kaynak dil); çeviriler `web/js/i18n/{en,de,es,zh}.json`. Yeni/değişen
  metin akışı (`tools/i18n/README.md`): `extract.py` → `batches.py` ile `work/en_<n>.json` → `check` → `merge`;
  sonra `ml.py split|check|merge <dil>` ile de/es/zh. Terimler `tools/i18n/glossary.md`. Çeviri iş dosyaları da commit edilir.
- Python: LF + UTF-8 (`.gitattributes`; yalnız `.cmd`/`.bat` CRLF), `from __future__ import annotations`, kısa modül
  takma adları (`fd`, `CS`, `CH`, `JB`…). Kod yorumları ve commit mesajları İngilizce; kullanıcıya giden mesajlar Türkçe.
  İstisna: `web/js/cad/*.js` ve CAD testlerinin (`tests/cad/*.mjs`) yorumları Türkçe — o dosyalarda Türkçe sürdür.
- Her özellik/düzeltmeyle birlikte: `CHANGELOG.md` (İngilizce, kullanıcı diliyle), gerekirse `README.md` +
  `README.tr.md` + `docs/REFERANS.md` (test listesi dahil), yeni test dosyası `tests/test_<alan>.py`, hızlı olanlar CI'a.
- Sürüm commit'i: `myFoam X.Y.Z: <özet>` + ayrıntılı gövde; düzeltmeler kısa başlık + madde listesi. Sürüm etiketleri
  `vX.Y.Z` (v1.9.0 / v1.10.0 etiketi yok).
- Release (yalnız kullanıcı onayıyla; kullanıcı denemeyi Release paketinden yapar, kaynak ZIP'te runtime yok):
  `VERSION` + CHANGELOG başlığı + `manual_content.py` `VERSION` → commit → `build_release.ps1 -CfMesh <cfMesh out>`
  (~590 MB zip, dakikalar sürer) → paketi test et → etiketi ve `main`'i gönder → `gh release create vX.Y.Z --draft
  --verify-tag` ile zip + exe + `cfmesh-src-v2606.zip` + SHA256SUMS yükle → GitHub'daki özetleri karşılaştır → `gh release edit vX.Y.Z --draft=false --latest`. Notlar EN +
  TR, önceki Release'lerin biçiminde; runtime exe katmanının onaramayacağı kadar değiştiyse notlara
  `<!-- myfoam:full-package -->` eklenir (uygulama içi güncelleme o zaman yalnız tam paketi önerir).
- Build çıktılarını asla commit etme (`myFoam.exe`, zip'ler, `runtime\`, `dist\`, `tools/launcher/obj/`); GitHub
  Release'e eklenir. Runtime/çalışma klasörleri kısa yollu, boşluksuz ve bulut eşitlemesinin dışında olmalı (260 karakter sınırı).
- `backup/pre-rewrite-main` yerel dalı 1.6.0 öncesi geçmiş yeniden yazımının yedeği; dokunma.

## Bilinen sınırlamalar
- Windows'ta kodlu girdiler (codedFixedValue vb.) OpenFOAM'un `isAdministrator()` hatası yüzünden engelli → Derleyici
  projesi önerilir.
- CAD: taslak kısıtları spline'ı eğri olarak kısıtlamaz (yalnız kontrol noktaları); 600 değişkenden büyük taslakta
  tanımlılık analizi atlanır; süpürmede profil yol başında çizilmeli; loft kesitleri deliksiz tek döngü; 3B radyus
  segmentli (gerçek eğri değil), dış+iç kenarın ya da 3'ten çok kenarın buluştuğu köşeler yaklaşık kapanır; iki
  eğri yüzün buluştuğu kenarların bir kısmı kapalı yapılamayıp notla atlanır.
- İncelemede bulunup ertelenen küçük sorunlar (1.11.0):
  - Radyus: iki radyusun paylaştığı dar yüz algılanmaz, not yanlış kenarı gösterebilir; kenar listesi ana iş
    parçacığında hesaplanır (büyük gövdede kısa duraklama); radyus düğümü alt gövdenin notunu gösterebilir; radyus
    üstüne radyusta yuvarlatılmış yerler keskin kenar gibi listelenebilir.
  - Kısıtlar: çözücünün 60 yineleme sınırı çok büyük taslakta geçerli bir değişikliği "çelişiyor" diye reddedebilir;
    maliyet kübik (600 yaylı zincirde sürükleme karesi ~470 ms); kırpmayla bölünen çizginin yeni parçası
    yatay/düşey/paralel kısıtını almaz; kısmen fazlalık olan çakışık/sabit kısıt "yeni bir şey eklemiyor" diye
    reddedilir; geri al/yinele yarım seçimi, kutu seçimi de kısıt seçimini temizlemez; ilk öğesi başlangıç noktası
    olan yatay/düşey kısıtın simgesi çizilmez.
- İncelemede bulunup ertelenen küçük sorunlar (cad-simplify aşama 2, şekiller + 2B):
  - 2B: `mesh2d.status().dicts` snappyHexMeshDict'in içine bakmaz; z-prizma olmayan "2B" model sessizce kabul edilir;
    meshReport `mesh2DEmpty`'den önce basılır; "2B: front / back → empty" adım adı `extra.json`'da yok (İngilizcede
    "2B" görünür); `mesh2d/setup` sözlükleri `SNAP.auto`'dan önce yazar; kapak toleransı yalnız 1e-6·T (orijinden çok
    uzak dilimde kapak tanınmaz); `fn_empty` 0 ve 0.orig birlikteyken yalnız 0'ı günceller; dilimi bilerek 3B
    meshleyen kullanıcıda snappy sekmesi uyarısı kalır; başka model 3B gönderilince CAD Adımlar şeridi 2B model için
    hâlâ "gönderildi" der.
  - Her mesh işinden önce `0/polyMesh` yedeksiz silinir (`cases.drop_time0_mesh`). 3B zeminde alt yüzü eğri gövde
    (zemine teğet silindir) açık yüzey verir (2B'de *Zemin aralığı* ile çözüldü). Venturi L1 = Lc = 0'da sıfır
    kalınlıklı flanş, 360° dirsek + düz bölüm manifold değil: ikisi de reddedilmeli.
  - Test boşlukları: 2B dışa aktarmanın mm yolu otomatik testte yok; `test_cad_2d.py` sihirbazın snappy sözlüğünü
    elle taklit eder.
- İncelemede bulunup ertelenen küçük sorunlar (cad-simplify aşama 3, ölçüm + bölgeler + parametreler):
  - Parametreye bağlı alanlar giriş sınırlarını (tam sayı / en az / mutlak değer) atlar. Gözenekli L, MRF eksen/merkez
    ve gözenekli yön parametreye bağlanamaz. Tek ν bütün viskoz gözenekli bölgelere uygulanır.
  - İzleyen akış alanının hayalet önizlemesi oluşturma boyutunu gösterir; *Gövdeyi izle* `fitted` olmadan açılırsa
    eski boyutta donar. Boolean'la tüketilen gövdede rol kalır. 2B'de kırpılan bölgenin kapalılığı yeniden denetlenmez.
  - Çalışma: ifade olan parametrede `baseValue` None; arka planın eksene hizalı / düz köşe denetimi yalnız varyant
    kurulurken; `fit_background` `doc._replace` (özel) kullanır; `MESH_DICTS` topoSetDict.cadZones'u içermez;
    `setPath` `length` parçasını kabul eder.
- İncelemede bulunup ertelenen küçük sorunlar (cfMesh, Windows paketi):
  - cfMesh her yamayı `wall` yazar (meshDict'te `renameBoundary` yoksa); öznitelik kenarı verilmezse keskin kenarlar
    pahlı çıkar. `FMSToVTK` pakette yok.
  - `--install` sahipliği dosya adına göre (özete göre değil); lnInclude'daki yalnız harf büyüklüğüyle çakışan adlar
    denetlenmiyor; `build_release.ps1` sabitlenmemiş ya da 50 MB'ı aşan cfMesh çıktısını da kabul eder; polymesh'te
    ikili başlıklı ama metin gövdeli dosyaya geri dönüş yok; `test_cfmesh` ortam bağlanamayınca / önceki vaka
    kalınca çökebilir; tasarım ile plan seçili testte (selftest) ayrışıyor; kaynak zip'indeki `MYFOAM-CHANGES.txt` ve
    paketteki `KAYNAK-KODU.txt` derleme betiklerini (`build_cfmesh.py`, win64Mingw wmake kuralları) anmıyor.
  - `build_release.ps1`'in "kalıntı program pakete girmez" düzeltmesinin otomatik testi yok (Kaspersky yüzünden test
    kaldırıldı; elle doğrulandı). Test sandbox'ında `%LOCALAPPDATA%` yoksa `--apply-overlay` veri klasörünü göreli
    `myFoam` olarak çalışma klasörüne açar (kullanıcıda olmaz; testte `MYFOAM_LAUNCHER_DATA` ver).
- CHT'de `wallHeatFlux` `-postProcess` kipinde sıfır verebilir; vaka başına tek son işlem listesi.
- Kodda TODO/FIXME notu yok.
