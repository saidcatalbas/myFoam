# cfMesh'i Windows paketine ekleme — uygulama planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** cfMesh (cartesianMesh, tetMesh, pMesh, cartesian2DMesh ve yardımcıları) runtime'ın kendi araçlarıyla bir
kez derlenir, `myFoam.exe`'nin çalışma ortamı katmanıyla dağıtılır; Mesh panelinin cfMesh bölümü Windows'ta açılır.

**Architecture:** Yeni `tools/native/build_cfmesh.py` kaynağı açar, Windows için hazırlar (başlık adları, OpenMP,
hedef klasörler), kaynağın kendisini zip'ler, runtime'ın bash + wmake + GCC'siyle derler ve programları bir çıktı
klasörüne toplar. `tools/build_exe.ps1 -CfMesh <klasör>` bu programları katmana
`openfoam/@FOAM@/site/v2606/platforms/win64MingwDPInt32Opt/bin` yoluyla koyar (`FOAM_SITE_APPBIN`, sunucu zaten
tarıyor). Başlatıcı, katman güncelken dosya özeti hesaplamaz. `build_release.ps1` cfMesh'siz Release üretmez ve
kaynak zip'ini Release dosyalarına ekler.

**Tech Stack:** Python 3 stdlib (`tarfile`, `zipfile`, `hashlib`), PowerShell 5.1, C# 5 / .NET 4 (`Launcher.cs`),
OpenFOAM v2606 mingw + MSYS2 bash/make + mingw64 GCC 16 (runtime içinde), saf ES modülü (`mesh.js`).

**Spec:** `docs/superpowers/specs/2026-12-19-cfmesh-windows-design.md`

## Global Constraints

- Sunucu yalnız stdlib + numpy; derleme betiği yalnız stdlib. Arayüzde yeni metin yok (i18n gerekmez).
- Build çıktıları asla commit edilmez: cfMesh ikilileri, kaynak arşivi ve zip'i, `myFoam.exe`, paket zip'i depo
  dışında durur: `%USERPROFILE%\myFoam-dagitim\cfmesh-v2606\` (kaynak `src\`, çıktı `out\`).
- İndirme ve Release kullanıcıya sorulmadan yapılmaz (Görev 5'te iki durak var). Commit yalnız kullanıcı isteyince;
  iş `cfmesh-windows` dalında, adımlarda commit yok.
- Yorumlar ve commit mesajları İngilizce; kullanıcıya giden konsol/arayüz metinleri Türkçe. `MYFOAM-CHANGES.txt`
  İngilizce (GPL kaynağının yanında durur), `KAYNAK.txt` Türkçe.
- Katman yol kuralları (`tools\` / `openfoam\`) ve güvenlik denetimleri değişmez.
- Sıkıştırılmış cfMesh payı en çok **50 MB** (`SIZE_LIMIT = 50 * 1024 * 1024`); aşılırsa dur ve sor.
- `cartesianMesh` derlenemez ya da test mesh'i üretemezse dur ve sor. Diğer bir program derlenemezse pakete girmez,
  manifestte `skipped` satırıyla yazılır.
- **cfMesh klasörü** (`build_cfmesh.py --out`; Görev 2, 4, 7 paylaşır):
  ```
  <out>\bin\*.exe, *.dll           → katman: openfoam/@FOAM@/site/<foam>/platforms/<wmoptions>/bin/<ad>
  <out>\doc\*  (lisans, KAYNAK.txt) → katman: openfoam/@FOAM@/site/<foam>/cfmesh/<ad>
  <out>\cfmesh-manifest.txt         → katman: openfoam/@FOAM@/site/<foam>/cfmesh/cfmesh-manifest.txt
  <out>\cfmesh-src-<foam>.zip       → yalnız Release dosyası (katmana girmez)
  ```
- **`cfmesh-manifest.txt`** satırları (boşlukla ayrılmış, `#` yorum):
  `foam v2606` · `wmoptions win64MingwDPInt32Opt` · `source <arşiv adı> sha256 <hex>` ·
  `srczip cfmesh-src-v2606.zip sha256 <hex>` · `gcc <g++ --version ilk satırı>` · `built <YYYY-MM-DD>` ·
  `compressed <bayt>` · `file <sha256> <bayt> bin/<ad>` (her program/DLL) · `skipped <program> <neden>`.

## Review Focus

1. **Kaynakta yalnız harf büyüklüğüyle ayrılan dosyalar** Windows'ta üst üste yazılır, derleme sessizce yanlış
   dosyayla sürer → `extract_cfmesh` adları listeleyip durmalı (Görev 3 testi).
2. **Derleme runtime'a ya da kullanıcının `OpenFOAM\<user>-v2606` klasörüne yazmamalı** (`Make/files`'taki
   `$(FOAM_APPBIN)` / `$(FOAM_LIBBIN)`) → Görev 3 `redirect_targets` testi + Görev 5'te runtime `bin` listesi
   önce/sonra aynı.
3. **`--install` yeniden derlemeden sonra ikinci kez** çalışınca kendi kurduğu dosyaları yenilemeli, başka birinin
   koyduğu dosyaya dokunmamalı → Görev 4 testi.
4. **Release'teki kaynak zip'i derlenen ağaçla aynı olmalı**: değişiklikler uygulanmış, derleme artığı yok →
   Görev 3 testi (zip'teki `Make/files` hazırlanmış sürüm).
5. **cfMesh'siz exe ile Release** (`-Exe` eski bir exe'yi gösterirse) paketi cfMesh'siz bırakır → Görev 7, kopya
   runtime'daki cfMesh dosyalarını silip katmanı yeniden uygulatır ve SHA256'ları manifestle karşılaştırır.

---

### Task 1: Başlatıcı — katman güncelken dosya özeti yok

**Files:**
- Modify: `tools/launcher/Launcher.cs` (`Overlay.Plan`, `ZipData`, `MakePlan`, `Apply`, `ApplyOverlayAtStart`,
  `--plan` raporu ~940, `ApplyOverlayCommand`)
- Test: `tests/test_launcher.py`

**Interfaces:**
- Produces: `public static Plan MakePlan(string rt, bool compareFiles)`; `Plan.Compared` (bool); `Plan.Summary()`
  karşılaştırma yapılmadıysa `changed=-` yazar. `ZipData()` (bütün kaynağı `byte[]`'e kopyalıyor) yerine
  `static Stream OpenZip()`: gömülü `overlay.zip` kaynak akışını kopyalamadan döndürür (`GetManifestResourceStream`
  aranabilir bir akış verir; çağıran kapatır). `MakePlan` ve `Apply` bunu kullanır.
- Çağıranlar: `ApplyOverlayAtStart` → `MakePlan(nativeRt, false)` (karar `apply` ise `Apply` dosya başına kendi
  denetimini zaten yapıyor); `--plan` raporu ve `ApplyOverlayCommand` → `MakePlan(rt, true)`.

- [ ] **Adım 1: Başarısız testi yaz** — `tests/test_launcher.py`'de `--selftest` bölümünden sonra (damga o an güncel;
  başlatıcı günlüğü `<MYFOAM_LAUNCHER_DATA>\server.log`, her açılışta baştan yazılır):

```python
        # ---- start with a current stamp: files are not hashed, nothing is rewritten
        write(runsh, "edited by hand")
        rc = run_exe(exe, ["--selftest", os.path.join(tmp, "st2.txt"), "--port", str(PORT)], env)
        log = open(os.path.join(tmp, "ldata", "server.log"), encoding="utf-8", errors="replace").read()
        line = next((l for l in log.splitlines() if "çalışma ortamı katmanı:" in l), "")
        ck("start, stamp current: decision current, files not compared",
           line.split("katmanı: ", 1)[-1].startswith("current") and "changed=-" in line, line)
        ck("start, stamp current: nothing rewritten", read(runsh) == b"edited by hand")
        write(runsh, repo_runsh)
```

- [ ] **Adım 2: Kırmızıyı gör**
  Run: `powershell -ExecutionPolicy Bypass -File tools\test-native.ps1 -Sandbox $env:USERPROFILE\mf-sb\la -Port 8691 tests\test_launcher.py`
  Expected: `FAIL start, stamp current: decision current, files not compared … changed=1`; diğer satırlar `ok`.

- [ ] **Adım 3: `Launcher.cs`'i Interfaces'taki gibi değiştir.** `compareFiles` false iken `Changed` döngüsü hiç
  çalışmaz ve `Compared = false` kalır.

- [ ] **Adım 4: Yeşili gör** — aynı komut. Expected: hiç `FAIL` yok, çıkış 0; eski `--plan: … overlayChanged`
  denetimi de geçer (rapor yine karşılaştırıyor).

---

### Task 2: `build_exe.ps1 -CfMesh`

**Files:**
- Modify: `tools/build_exe.ps1` (param bloğu; adım 1b `$ovFiles`)
- Test: `tests/test_launcher.py`

**Interfaces:**
- Consumes: Global Constraints'teki cfMesh klasörü ve manifest (`foam`, `wmoptions` satırları).
- Produces: `build_exe.ps1 -CfMesh <klasör>`. Katmana `bin\*` → `openfoam/@FOAM@/site/<foam>/platforms/<wmoptions>/bin/<ad>`,
  `doc\*` ve `cfmesh-manifest.txt` → `openfoam/@FOAM@/site/<foam>/cfmesh/<ad>` girer; `cfmesh-src-*.zip` girmez.
  `-CfMesh` yoksa bir satır yazar: `cfMesh yok: katman cfMesh'siz (yalnız geliştirme derlemesi)`. Klasörde
  `cfmesh-manifest.txt` ya da `bin\cartesianMesh.exe` yoksa `throw` (mesaj dosya adını içerir).

- [ ] **Adım 1: Başarısız testi yaz** — `tests/test_launcher.py`:
  - `build(tmp, cfmesh=None, name="build")`: `cfmesh` verilirse `-CfMesh` geçer, `MYFOAM_TEST_EXE`'yi yok sayar,
    `<tmp>\<name>\myFoam.exe` üretir.
  - `fake_cfmesh(d)`: `bin\cartesianMesh.exe` (`b"fake cartesianMesh"`), `bin\libmeshLibrary.dll` (`b"fake dll"`),
    `doc\KAYNAK.txt`, `cfmesh-manifest.txt` (`foam v2606` + `wmoptions win64MingwDPInt32Opt`),
    `cfmesh-src-v2606.zip` (herhangi bayt).
  - Kilitli dosya bölümünden sonra (damgayı önce `1.0.0 000000000000` yap):

```python
        site_bin = os.path.join(rt, "openfoam", "OpenFOAM-v2606", "site", "v2606", "platforms", "win64MingwDPInt32Opt", "bin")
        ck("plain exe: no cfMesh in the overlay", "site/" not in kv(os.path.join(tmp, "plan.txt")).get("overlayChanged", ""))
        cf = fake_cfmesh(os.path.join(tmp, "cfmesh"))
        exe_cf = build(tmp, cfmesh=cf, name="build-cf")
        rc = run_exe(exe_cf, ["--apply-overlay", rt, os.path.join(tmp, "apply-cf.txt")], env)
        ck("cfMesh overlay: applied", rc == 0 and kv(os.path.join(tmp, "apply-cf.txt")).get("result") == "applied")
        ck("cfMesh overlay: programs in the site bin", read(os.path.join(site_bin, "cartesianMesh.exe")) == b"fake cartesianMesh"
           and read(os.path.join(site_bin, "libmeshLibrary.dll")) == b"fake dll")
        ck("cfMesh overlay: manifest + doc in site/v2606/cfmesh", os.path.isfile(os.path.join(
            rt, "openfoam", "OpenFOAM-v2606", "site", "v2606", "cfmesh", "cfmesh-manifest.txt")))
        ck("cfMesh overlay: source zip not in the runtime",
           not any("cfmesh-src" in f for _, _, fs in os.walk(rt) for f in fs))
        os.remove(os.path.join(cf, "cfmesh-manifest.txt"))
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(ROOT, "tools", "build_exe.ps1"),
                            "-Out", os.path.join(tmp, "bad", "myFoam.exe"), "-Obj", os.path.join(tmp, "bad", "obj"), "-CfMesh", cf],
                           capture_output=True, text=True, errors="replace")
        ck("-CfMesh without a manifest: refused", r.returncode != 0 and "cfmesh-manifest.txt" in r.stdout + r.stderr)
```

- [ ] **Adım 2: Kırmızıyı gör** — Görev 1'deki komut. Expected: `build_exe.ps1` `-CfMesh`'i tanımadığı için cfMesh
  satırları `FAIL`.
- [ ] **Adım 3: `build_exe.ps1`'e `[string]$CfMesh = ''` ekle**; manifestten `foam` / `wmoptions` okunur, dosyalar
  `$ovFiles`'a ad sırasıyla eklenir (katman kimliği içerikten hesaplandığı için başka değişiklik gerekmez).
- [ ] **Adım 4: Yeşili gör** — aynı komut. Expected: hiç `FAIL` yok, çıkış 0.

---

### Task 3: `build_cfmesh.py` — kaynağı açma ve Windows için hazırlama

**Files:**
- Create: `tools/native/build_cfmesh.py`
- Create: `tests/test_build_cfmesh.py` (runtime'sız; `--unit` bayrağını kabul eder, hep birim testidir)

**Interfaces** (modül düzeyinde, testten `sys.path` ile içe aktarılır; `import build_cfmesh as BC`):
- `class BuildError(Exception)`
- `extract_cfmesh(source: str, dest: str) -> str` — `.tgz` / `.tar.gz` / `.zip` ya da klasör. cfMesh kökü, hem
  `meshLibrary/` hem `executables/` içeren en sığ klasördür (`OpenFOAM-v2606/modules/cfmesh` ya da depo arşivinin
  kökü); yalnız onun altı açılır, `tarfile` `filter="data"` ile. Kök yoksa, kök altında yalnız harf büyüklüğüyle
  ayrılan yollar varsa (adlarıyla) ya da üye hedef dışına çıkıyorsa `BuildError`. Açılan kökün yolunu döndürür.
- `load_renames(path: str) -> dict[str, str]` — `case-renames.txt` (`eski yeni` satırları).
- `rewrite_includes(text: str, renames: dict[str, str]) -> tuple[str, int]` — `mkdev.sh` ile aynı kural: satır
  başında `#  include "X"` ve `X` tam olarak bir eski ad ise yeni adla değiştirilir; `<X>` ve başka adlar dokunulmaz.
- `strip_openmp(text: str) -> tuple[str, int]` — `$(COMP_OPENMP)`, `$(LINK_OPENMP)`, `-fopenmp`, `-DUSE_OMP`
  sözcüklerini siler (satır devamları `\` kalır).
- `redirect_targets(text: str) -> tuple[str, int]` — `Make/files`'ta `$(FOAM_APPBIN)` → `$(FOAM_USER_APPBIN)`,
  `$(FOAM_LIBBIN)` → `$(FOAM_USER_LIBBIN)`.
- `add_user_libpath(text: str) -> tuple[str, bool]` — `EXE_LIBS` olan `Make/options`'a ilk öğe olarak
  `-L$(FOAM_USER_LIBBIN)` ekler; zaten varsa değiştirmez.
- `prepare_tree(root: str, renames: dict[str, str]) -> dict` — kaynak dosyalarında (`.C .H .h .hxx .cxx .cpp`)
  `rewrite_includes`, her `Make/options`'ta `strip_openmp` + `add_user_libpath`, her `Make/files`'ta
  `redirect_targets`. Döner: `{"includes": {rel: n}, "openmp": {rel: n}, "targets": {rel: n}, "libpath": [rel]}`
  (yalnız değişen dosyalar).
- `changes_text(changes: dict, source_name: str, source_sha: str) -> str` — `MYFOAM-CHANGES.txt` içeriği.
- `make_source_zip(root: str, zip_path: str, extra: dict[str, str]) -> str` — kökü zip'te `cfmesh/` altına, `extra`
  (ad → metin) dosyalarını zip köküne yazar; zip'in SHA256'sını döndürür. Derlemeden **önce** çağrılır.

- [ ] **Adım 1: Başarısız testleri yaz** — `fake_source(tmp, extra=())` sahte bir `OpenFOAM-v2606.tgz` üretir:
  `OpenFOAM-v2606/modules/cfmesh/{Allwmake, meshLibrary/Make/files (LIB = $(FOAM_LIBBIN)/libmeshLibrary),
  meshLibrary/Make/options ($(COMP_OPENMP), $(LINK_OPENMP)), meshLibrary/a/foo.H (#include "barycentric.H"),
  executables/cartesianMesh/Make/{files (EXE = $(FOAM_APPBIN)/cartesianMesh), options (EXE_LIBS = -lmeshLibrary)},
  executables/cartesianMesh/cartesianMesh.C}` + `OpenFOAM-v2606/src/OpenFOAM/x.H`. Denetimler:

```python
renames = {"barycentric.H": "barycentric_1.H", "Barycentric.H": "Barycentric_0.H"}
t, n = BC.rewrite_includes('#include "barycentric.H"\n  #  include "Barycentric.H"\n#include "myBarycentric.H"\n#include <barycentric.H>\n', renames)
check(n == 2 and '"barycentric_1.H"' in t and '"Barycentric_0.H"' in t and '"myBarycentric.H"' in t and "<barycentric.H>" in t, "include rewrite")
t, n = BC.strip_openmp("EXE_INC = \\\n    $(COMP_OPENMP) \\\n    -I$(LIB_SRC)/meshTools/lnInclude\n\nLIB_LIBS = \\\n    $(LINK_OPENMP) -fopenmp \\\n    -lmeshTools\n")
check(n == 3 and "OPENMP" not in t and "-fopenmp" not in t and "-I$(LIB_SRC)/meshTools/lnInclude" in t and "-lmeshTools" in t, "openmp stripped")
check(BC.redirect_targets("x.C\n\nEXE = $(FOAM_APPBIN)/cartesianMesh\n") == ("x.C\n\nEXE = $(FOAM_USER_APPBIN)/cartesianMesh\n", 1), "exe redirected")
check(BC.redirect_targets("LIB = $(FOAM_LIBBIN)/libmeshLibrary\n")[0] == "LIB = $(FOAM_USER_LIBBIN)/libmeshLibrary\n", "lib redirected")
t, added = BC.add_user_libpath("EXE_INC = -I.\nEXE_LIBS = \\\n    -lmeshLibrary\n")
check(added and t.index("-L$(FOAM_USER_LIBBIN)") < t.index("-lmeshLibrary") and not BC.add_user_libpath(t)[1], "user lib path once")
root = BC.extract_cfmesh(fake_source(tmp), os.path.join(tmp, "x"))
check(os.path.isfile(os.path.join(root, "meshLibrary", "Make", "files")) and not os.path.exists(os.path.join(tmp, "x", "OpenFOAM-v2606", "src")), "only cfMesh extracted")
check(raises(lambda: BC.extract_cfmesh(fake_source(tmp, extra=[("meshLibrary/a/Foo.H", "x")]), os.path.join(tmp, "y")), BC.BuildError), "case clash refused")
check(raises(lambda: BC.extract_cfmesh(fake_source(tmp, extra=[("../../../../evil.txt", "x")]), os.path.join(tmp, "z")), BC.BuildError), "escaping member refused")
ch = BC.prepare_tree(root, renames)
check(sum(ch["includes"].values()) == 1 and ch["targets"] and ch["openmp"] and ch["libpath"] == ["executables/cartesianMesh/Make/options"], f"prepare_tree {ch}")
sha = BC.make_source_zip(root, os.path.join(tmp, "src.zip"), {"MYFOAM-CHANGES.txt": BC.changes_text(ch, "OpenFOAM-v2606.tgz", "ab" * 32)})
with zipfile.ZipFile(os.path.join(tmp, "src.zip")) as z:
    check("MYFOAM-CHANGES.txt" in z.namelist() and "$(FOAM_USER_LIBBIN)" in z.read("cfmesh/meshLibrary/Make/files").decode(), "source zip = prepared tree")
check(sha == hashlib.sha256(open(os.path.join(tmp, "src.zip"), "rb").read()).hexdigest(), "zip sha256")
```

  `extra` yolları cfMesh köküne göredir ve normalleştirilmeden üye adına eklenir: `Foo.H` sahte ağaçtaki `foo.H` ile
  çakışır; `../../../../evil.txt` açma klasörünün dışına çıkar (`tarfile` hatası `BuildError`'a sarılır).
- [ ] **Adım 2: Kırmızıyı gör** — `py -3 tests\test_build_cfmesh.py --unit`. Expected: `ModuleNotFoundError: build_cfmesh`.
- [ ] **Adım 3: Interfaces'taki işlevleri `tools/native/build_cfmesh.py`'de yaz.**
- [ ] **Adım 4: Yeşili gör** — aynı komut. Expected: hepsi `ok:`, son satır `ALL OK`, çıkış 0.
- [ ] **Adım 5: CI'a ekle** — `.github/workflows/tests.yml`'de `test_cadzones.py --unit` adımının yanına
  `/usr/bin/python3 tests/test_build_cfmesh.py --unit`.

---

### Task 4: `build_cfmesh.py` — derleme, toplama, manifest, kurulum

**Files:**
- Modify: `tools/native/build_cfmesh.py`
- Test: `tests/test_build_cfmesh.py`

**Interfaces:**
- Consumes: Görev 3'ün işlevleri.
- Produces:
  - `KNOWN_SOURCES: dict[str, str]` (arşiv adı → SHA256; Görev 5'e kadar boş);
    `check_source(path: str, unpinned: bool) -> str` — SHA256'yı döndürür; ad bilinmiyorsa (`unpinned` değilse) ya
    da özet tutmuyorsa (her zaman) `BuildError`, mesaj gerçek özeti içerir.
  - `expected_programs(root: str) -> list[str]` — `executables/` ve `utilities/` altındaki `Make/files`
    `EXE = …/<ad>` adları, sıralı.
  - `build_env(runtime: str, work: str) -> dict[str, str]` — `os.environ["MYFOAM_TOOLS"] = <runtime>\tools` ile
    `foamenv._win_env(<OpenFOAM>\etc\bashrc)`; `FOAM_USER_APPBIN` / `FOAM_USER_LIBBIN` →
    `<work>\platforms\<WM_OPTIONS>\bin|lib`; `PATH`'teki eski kullanıcı klasörleri bu ikisiyle değiştirilir.
  - `run_build(env: dict, root: str, log_path: str, jobs: int) -> int` — `[MYFOAM_BASH, MYFOAM_RUNSH,
    <root>/Allwmake, "-j", jobs]`, `cwd=root`, çıktı `log_path`'e; dönüş kodu.
  - `collect(platform_dir: str, out: str, expected: list[str], skip: list[str] = ()) -> tuple[list[str], list[str]]` —
    `<platform_dir>\bin\*.exe` ve `<platform_dir>\lib\*.dll` → `<out>\bin\`; `skip`'teki programlar kopyalanmaz;
    `(kopyalananlar, beklenip kopyalanmayan programlar)`; `cartesianMesh.exe` yoksa ya da `skip`'teyse `BuildError`.
  - `compressed_size(paths: list[str]) -> int` — deflate ile sıkıştırılmış toplam bayt.
  - `write_manifest(out: str, info: dict) -> str` — Global Constraints biçiminde `cfmesh-manifest.txt`.
  - `install(out: str, runtime: str) -> list[str]` — `bin\*` → runtime'ın site `bin`'i, `doc\*` + manifest →
    `site\<foam>\cfmesh\`. Aynı içerik atlanır; farklı içerikli dosya yalnız daha önce kurulmuş manifestte
    `bin/<ad>` olarak geçiyorsa değiştirilir, değilse `BuildError` (dosya adlarıyla).
  - `main(argv: list[str]) -> int` — `--runtime R --source S --out O [--work C:\mf-work\cfmesh] [-j N]
    [--unpinned] [--install] [--skip AD]…`. Sıra: `check_source` → çalışma klasörü (`.mf-cfmesh-work` işaretli eski klasör
    silinip yeniden açılır; işaretsiz dolu klasör `BuildError`) → `extract_cfmesh` → `prepare_tree` →
    `make_source_zip` (`<out>\cfmesh-src-<foam>.zip`, `MYFOAM-CHANGES.txt` + `KAYNAK.txt` ile) → `build_env` →
    `run_build` → `collect` → `strip --strip-unneeded` (runtime'da `tools\mingw64\bin\strip.exe` varsa) →
    `doc\` (cfMesh kökündeki `COPYING*` / `LICENSE*`; yoksa runtime'daki GPL-3 metni, `build_release.ps1` ile aynı
    arama) + `KAYNAK.txt` → `write_manifest` → boyut denetimi → `--install`. Çıkış: 0 tamam, 2 `BuildError`,
    3 boyut sınırı aşıldı (çıktı yine yazılır). `run_build` sıfırdan farklı dönüp `cartesianMesh` yine de
    çıktıysa uyarı yazılır ve eksikler `skipped <ad> not built` olur; `--skip` ile bırakılanlar
    `skipped <ad> excluded` olur (Görev 6: testte mesh üretemeyen program).
  - `KAYNAK.txt` metni (Türkçe): cfMesh'in GPL v3 olduğu, asıl kaynağın adı + SHA256 + OpenFOAM v2606 indirme
    sayfası, derlenen (değiştirilmiş) kaynağın bu `myFoam.exe`'nin yayımlandığı GitHub Release'teki
    `cfmesh-src-v2606.zip` olduğu (`https://github.com/saidcatalbas/myFoam/releases`), değişikliklerin
    zip'teki `MYFOAM-CHANGES.txt`'te olduğu.

- [ ] **Adım 1: Başarısız testleri yaz** (aynı dosya):
  - `check_source`: bilinmeyen ad → `BuildError`; `unpinned=True` → özet döner; `KNOWN_SOURCES`'a yanlış özetle
    eklenen ad → `unpinned` olsa da `BuildError` (test `KNOWN_SOURCES`'u geçici değiştirip geri koyar).
  - `expected_programs(root)` (Görev 3'ün sahte ağacı) `== ["cartesianMesh"]`.
  - `collect`: sahte `platform\bin\{cartesianMesh.exe, junk.txt}` + `platform\lib\libmeshLibrary.dll`, beklenen
    `["cartesianMesh", "tetMesh"]` → `(["cartesianMesh.exe", "libmeshLibrary.dll"], ["tetMesh"])`, `junk.txt`
    kopyalanmaz; `skip=["tetMesh"]` iken `bin\tetMesh.exe` olsa da kopyalanmaz; `cartesianMesh.exe` yokken ya da
    `skip=["cartesianMesh"]` iken `BuildError`.
  - `write_manifest` → dosyada `foam v2606`, `wmoptions win64MingwDPInt32Opt`, her dosya için
    `file <64 hex> <bayt> bin/<ad>`, `skipped tetMesh not built`.
  - `compressed_size([1 MB sıfır dosyası]) < 100_000`.
  - `install` (sahte runtime iskeleti `openfoam\OpenFOAM-v2606\{etc\bashrc, platforms\win64MingwDPInt32Opt\bin}`):
    ilk kurulum dosyaları ve `site\v2606\cfmesh\cfmesh-manifest.txt`'i yazar; içerik değişip yeniden kurulunca
    kendi dosyası yenilenir; site `bin`'ine elle konmuş farklı içerikli `pMesh.exe` çıktıda da varsa `BuildError`
    ve dosya değişmez.
  - `build_env(sahte runtime, work)`: `FOAM_USER_LIBBIN` `work` altında; `PATH`'te
    `OpenFOAM\<USERNAME>-v2606` geçmez.
  - `main`: işaretsiz dolu `--work` klasörü → çıkış 2 ve klasör dokunulmamış.
- [ ] **Adım 2: Kırmızıyı gör** — `py -3 tests\test_build_cfmesh.py --unit`. Expected: yeni denetimler
  `AttributeError` / `FAIL`; Görev 3'ün denetimleri `ok`.
- [ ] **Adım 3: Interfaces'taki işlevleri ve `main`'i yaz.**
- [ ] **Adım 4: Yeşili gör** — aynı komut. Expected: `ALL OK`, çıkış 0.

---

### Task 5: Kaynağı indir, gerçek derleme (kullanıcı durakları)

**Files:**
- Modify: `tools/native/build_cfmesh.py` (`KNOWN_SOURCES`; derleme hatalarının gerektirdiği yeni hazırlama kuralları)
- Test: `tests/test_build_cfmesh.py` (her yeni kural için bir birim testi)

**Interfaces:**
- Consumes: `main` (Görev 4).
- Produces: `%USERPROFILE%\myFoam-dagitim\cfmesh-v2606\out\` (Global Constraints'teki klasör), dev runtime'a
  `--install` edilmiş cfMesh; `KNOWN_SOURCES`'ta sabitlenmiş SHA256.

- [ ] **Adım 1: DUR — indirme onayı.** Kullanıcıya sor: `OpenFOAM-v2606.tgz`,
  `https://sourceforge.net/projects/openfoam/files/v2606/OpenFOAM-v2606.tgz/download`, hedef
  `%USERPROFILE%\myFoam-dagitim\cfmesh-v2606\src\` (yeni, boş klasör), boyut bilinmiyorsa "yaklaşık" de. Onaysız
  devam etme.
- [ ] **Adım 2: İndir ve doğrula.** SHA1 `b750bea07b67049fccf811679d4f20671b0b0b00` olmalı
  (`build_runtime.ps1` ile aynı). Listede `OpenFOAM-v2606/modules/cfmesh/meshLibrary/` var mı bak
  (`py -3 -I -c` ile `tarfile` listesi). Yoksa **DUR**: OpenCFD `Community/integration-cfmesh` deposunda v2606'ya
  karşılık gelen etiketi indirmek için ayrıca onay iste.
- [ ] **Adım 3: Runtime'ın `platforms\win64MingwDPInt32Opt\bin` listesini ve `%USERPROFILE%\OpenFOAM` var mı
  bilgisini bir dosyaya yaz** (Review Focus 2).
- [ ] **Adım 4: İlk derleme** (uzun; arka planda, günlük çalışma alanına):
  `py -3 tools\native\build_cfmesh.py --runtime $env:USERPROFILE\myFoam-dagitim\myFoam-1.9.0\runtime --source <tgz> --out $env:USERPROFILE\myFoam-dagitim\cfmesh-v2606\out --unpinned -j 8`
  Expected: çıkış 0, `out\bin\cartesianMesh.exe` var. Derleme hatası → hatayı açıklayan en küçük hazırlama kuralı
  (`prepare_tree`'ye), önce onu sınayan birim testi (kırmızı → yeşil), defterde `Ruling:` satırı,
  `MYFOAM-CHANGES.txt`'e yansır; yeniden derle. `cartesianMesh` hiçbir yolla derlenmezse **DUR** ve sor.
  `Allwmake` Windows'ta çalışmazsa `run_build` `wmake libso meshLibrary` + `wmake all executables` +
  `wmake all utilities` adımlarına geçer (ruling).
- [ ] **Adım 5: Adım 3'teki liste yeniden alınır.** Expected: aynı; `%USERPROFILE%\OpenFOAM` oluşmamış/değişmemiş.
- [ ] **Adım 6: Sabitle.** Kaynağın SHA256'sını `KNOWN_SOURCES`'a yaz; `--unpinned` olmadan yeniden çalıştır.
  Expected: çıkış 0. Çıkış 3 (50 MB üstü) → **DUR** ve sor (manifestteki `compressed` değerini söyle).
- [ ] **Adım 7: Kur.** Aynı komut + `--install`. Expected: çıkış 0;
  `runtime\openfoam\OpenFOAM-v2606\site\v2606\platforms\win64MingwDPInt32Opt\bin\cartesianMesh.exe` var.
  `py -3 tests\test_build_cfmesh.py --unit` → `ALL OK`.

---

### Task 6: Gerçek mesh testi ve *Mesher* listesi

**Files:**
- Create: `tests/test_cfmesh.py`
- Modify: `web/js/panels/mesh.js` (~1398, cfMesh bölümü), `.github/workflows/tests.yml`

**Interfaces:**
- Consumes: dev runtime'a kurulmuş cfMesh (Görev 5); rotalar `GET /api/env` (`apps`), `POST /api/cases/create`,
  `POST /api/cad/export` (STL'i `constant/triSurface/<ad>.stl`'e yazar), `POST /api/template/dict`
  (`kind: meshDict`), `POST /api/run`, `GET /api/job?id=`, `GET /api/mesh?case=` (`patches[].name`, `nCells`).

- [ ] **Adım 1: Testi yaz** — `tests/test_mesh2d.py`'nin `server()` / `call()` yapısı ve
  `tests/test_api_smoke.py`'nin `wait_job` döngüsüyle; varsayılan `MYFOAM_TEST_PORT` 8671.
  - `cartesianMesh` `env.apps`'te yoksa `SKIP: cfMesh yok (cartesianMesh bu ortamda bulunamadı)` yaz, çıkış 0.
  - Kapalı kutu STL'i (`1 × 0.5 × 0.5`, katılar `inlet` x=0, `outlet` x=1, `walls` kalan dört yüz;
    `test_mesh2d.slab_stl` gibi) `cad/export` ile `kutu` adıyla.
  - `["cartesianMesh", "tetMesh", "pMesh"]` içinden `apps`'te olan her biri için: `meshDict` içeriği
    `{"surfaceFile": '"constant/triSurface/kutu.stl"', "maxCellSize": "0.1", "boundaryCellSize": "0.05"}`
    (Mesh panelinin yazdığıyla aynı); `run` adımları `[{"app": m}, {"app": "checkMesh", "allowFail": True}]`.
    Denetimler: iş `done`; `<vaka>\log.checkMesh` `Mesh OK` içeriyor; `mesh` rotası `nCells > 0` ve yama adları
    `{"inlet", "outlet", "walls"}`'u kapsıyor. Ortamda olmayan mesher için `skip: <ad> bu pakette yok`.
- [ ] **Adım 2: Çalıştır** —
  `powershell -ExecutionPolicy Bypass -File tools\test-native.ps1 -Sandbox $env:USERPROFILE\mf-sb\cf -Port 8671 tests\test_cfmesh.py`
  Expected: üç mesher için `ok:` satırları, `ALL OK` (bu test kurulu cfMesh'i sınar; cfMesh'siz runtime'da aynı
  komut `SKIP` verir). Mesher hata verirse: `cartesianMesh` → **DUR** ve sor; diğerleri → `build_cfmesh.py` o
  programı `--skip <ad>` ile dışarıda bırakarak yeniden çalıştırılır (`--install` ile), test yeniden yeşil, defterde
  `Ruling:` satırı. Dev runtime'da elle konmuş eski kopya kalmaz: `--install` kendi önceki dosyasını tanır, ama
  dışarıda bırakılan programı silmez; o dosya defterde not edilir ve kullanıcıya söylenir.
- [ ] **Adım 3: *Mesher* listesini süz** — `mesh.js`'te dört seçenek bir sabite (`CF_MESHERS`) taşınır, `select`
  yalnız `S.env.apps`'te olanları gösterir, `cf.app` ilk bulunan olur. Etiketler aynı, yeni metin yok.
- [ ] **Adım 4: Tarayıcıda doğrula** — `myFoam-sandbox` önizlemesi (8650, cfMesh kurulu runtime): Mesh paneli
  cfMesh bölümü açılıyor, liste ortamdaki mesher'ları gösteriyor, STL'li bir vakada *Mesh oluştur*
  cartesianMesh + checkMesh'i çalıştırıyor, iş bitiyor; konsolda hata yok. Ekran görüntüsü al.
- [ ] **Adım 5: JS sözdizimi** — `web\package.json`'a geçici `{"type":"module"}`, `node --check web\js\panels\mesh.js`,
  dosyayı sil. Expected: çıktı yok.
- [ ] **Adım 6: CI** — `tests.yml`'e `/usr/bin/python3 tests/test_cfmesh.py` (cfMesh yoksa SKIP ile geçer).

---

### Task 7: `build_release.ps1` — cfMesh zorunlu, kaynak zip'i, lisanslar

**Files:**
- Modify: `tools/build_release.ps1`, `NOTICE.md`

**Interfaces:**
- Consumes: cfMesh klasörü ve manifesti (`foam`, `wmoptions`, `srczip`, `file` satırları); `build_exe.ps1 -CfMesh`.
- Produces: `build_release.ps1 -CfMesh <klasör>` (zorunlu). Release çıktısı: `myFoam-<sürüm>-windows.zip`,
  `myFoam.exe`, `cfmesh-src-v2606.zip`, `SHA256SUMS.txt` (üçünün özeti).

- [ ] **Adım 1: Zorunluluğu yaz** — betiğin başında, `build_exe.ps1` çağrısından önce: `-CfMesh` yoksa ya da
  klasörde `cfmesh-manifest.txt` yoksa `throw "cfMesh klasörü gerekli: -CfMesh <klasör> (tools\native\build_cfmesh.py çıktısı)"`.
  `build_exe.ps1` çağrısına `-CfMesh $CfMesh` geçer.
- [ ] **Adım 2: Doğrula** — `powershell -ExecutionPolicy Bypass -File tools\build_release.ps1 -OutDir C:\mf-dist-test -NoZip`
  Expected: birkaç saniyede `cfMesh klasörü gerekli` hatası, çıkış ≠ 0.
- [ ] **Adım 3: Katmanın cfMesh'i getirdiğini zorla** — runtime kopyalandıktan sonra, kopyadaki
  `.overlay-version` ile manifestin `file` satırlarındaki dosyalar ve `site\<foam>\cfmesh\` silinir (kopya build
  çıktısıdır; geliştirme runtime'ındaki `--install` kopyası pakete böyle sızamaz). `--apply-overlay` sonrası her
  `file` satırının SHA256'sı kopyadaki dosyayla karşılaştırılır; tutmazsa
  `throw "myFoam.exe cfMesh içermiyor ya da eksik: <ad> (-Exe ile verilen exe -CfMesh ile derlenmemiş olabilir)"`.
- [ ] **Adım 4: Kaynak zip'i ve lisans metinleri** — `cfmesh-src-v2606.zip` `OutDir`'e kopyalanır ve
  `SHA256SUMS.txt`'e girer; son `Write-Host` dört dosyayı sayar. `myFoam-LISANS.txt` bileşen listesine
  `• cfMesh (OpenFOAM v2606 modülü, myFoam için Windows'ta derlendi) — GNU GPL v3: GPL-3.txt, KAYNAK-KODU.txt`;
  `KAYNAK-KODU.txt`'e cfMesh paragrafı (derlenen kaynak: bu sürümün GitHub Release'indeki `cfmesh-src-v2606.zip`,
  `https://github.com/saidcatalbas/myFoam/releases/tag/v<sürüm>`; değişiklikler zip'teki `MYFOAM-CHANGES.txt`).
  `NOTICE.md` bileşen tablosuna cfMesh satırı (GPL-3.0-or-later; kaynak: Release'teki `cfmesh-src-v2606.zip`).
- [ ] **Adım 5: Uçtan uca dene** — `tools\build_release.ps1 -OutDir C:\mf-dist-test -NoZip -Runtime <dev runtime> -CfMesh <out>`
  (dakikalar sürer; arka planda). Expected: `katman: result=applied`; `C:\mf-dist-test\SHA256SUMS.txt`'te
  `myFoam.exe` ve `cfmesh-src-v2606.zip`; paket klasöründe `myFoam.exe --selftest st.txt --port 8813` →
  `OK mode=native`; paket runtime'ında site `bin`'inde `cartesianMesh.exe`. `C:\mf-dist-test` silinmez,
  kullanıcıya söylenir.

---

### Task 8: Belgeler

**Files:**
- Modify: `CHANGELOG.md`, `README.md`, `README.tr.md`, `docs/REFERANS.md`, `CLAUDE.md`

- [ ] **Adım 1: `CHANGELOG.md` `## Unreleased`** — kullanıcı diliyle: cfMesh Windows paketinde (cartesianMesh,
  tetMesh, pMesh…; uygulama içi tek dosyalık güncellemeyle gelir; 1.8.0'dan eski kurulumlar tam paketi indirmeli);
  dışarıda kalan program varsa adı; *Mesher* listesi yalnız kurulu olanları gösterir; açılış katman güncelken
  dosyaları yeniden özetlemez; Release'lerde cfMesh'in derlenen kaynağı (`cfmesh-src-v2606.zip`).
- [ ] **Adım 2: README'ler** — Windows paketinin içeriğine cfMesh; test listesine `test_build_cfmesh.py`,
  `test_cfmesh.py`.
- [ ] **Adım 3: `docs/REFERANS.md`** — satır 8 `cfMesh (WSL modunda)` → `cfMesh`; Mesh satırındaki
  "cfMesh Windows paketinde yoktur; araçlar sekmesi bunu söyler." cümlesi yerine *Mesher* listesinin ortama göre
  süzüldüğü; runtime/exe üretimi bölümüne `build_cfmesh.py` ve `build_exe.ps1 -CfMesh`; katman anlatımına site
  dosyaları ve "damga güncelken özet yok"; test listesine iki yeni test.
- [ ] **Adım 4: `CLAUDE.md`** — "cfMesh Windows paketinde yok." sınırlaması kalkar; Komutlar'a `build_cfmesh.py`
  satırı; "Bu bilgisayar"a cfMesh kaynak/çıktı klasörü; Release adımlarına `-CfMesh` ve `cfmesh-src-v2606.zip`
  yüklemesi; "Süren iş" durumu.
- [ ] **Adım 5: Kılavuz** — `grep -i cfmesh tools/manual/manual_content.py`; geçen bir sınırlama cümlesi varsa
  güncellenir, yoksa dokunulmaz.

---

## Son doğrulama

- Hızlı takım: `py -3 -m compileall -q server tests tools`; `py -3 tests\test_build_cfmesh.py --unit`;
  `test_foamdict_unit`, `test_results_diag_unit`, `test_study --unit`, `test_remote --unit`, `test_mesh2d --unit`,
  `test_cadzones --unit`, `test_study_cad --unit`; `node --check` (CI yöntemi) + `tests/cad/*.mjs` takımları.
  Expected: hepsi geçer.
- Yerli takımlar (ayrı sandbox + port, paralel): `test_launcher.py` (8691), `test_cfmesh.py` (8671),
  `test_api_smoke.py` (8811). Expected: `FAIL` yok.
