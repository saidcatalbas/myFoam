<#
.SYNOPSIS
  Dağıtım klasörü üretir: <OutDir>\myFoam-<sürüm>\  (+ .zip)
.DESCRIPTION
  myFoam.exe (gömülü uygulama ile) + runtime\ (yerli Windows çalışma ortamı: gömülü Python + numpy,
  OpenFOAM v2606 Windows/mingw derlemesi, MS-MPI, derleyici: MSYS2 bash/make + mingw64 GCC, OpenFOAM
  başlıkları) + lisans metinleri + KURULUM.txt. WSL veya kurulum gerekmez.
  runtime\ klasörü tools\native\build_runtime.ps1 ile üretilir (-Runtime ile verilir; zaten hedefteyse kopyalanmaz).
  Yayına eklenecekler (OutDir): myFoam-<sürüm>-windows.zip (tam paket), myFoam.exe (tek dosyalık güncelleme;
  uygulama içi güncelleme bu adı arar), cfmesh-src-<foam>.zip (exe'deki cfMesh'in derlenen GPL kaynağı) ve
  SHA256SUMS.txt. cfMesh zorunludur: -CfMesh <klasör> = tools\native\build_cfmesh.py çıktısı.
#>
param(
    [string]$OutDir = '',   # çıktı klasörü (boş: <proje>\dist)
    [string]$Runtime = '',  # runtime klasörü (boş: <OutDir>\myFoam-<sürüm>\runtime zaten varsa o)
    [string]$Exe = '',      # önceden derlenmiş myFoam.exe (boş: tools\build_exe.ps1 ile <proje>\myFoam.exe derlenir)
    [string]$CfMesh = '',   # cfMesh klasörü (tools\native\build_cfmesh.py --out): zorunlu
    [switch]$NoZip
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
# cfMesh is part of every release: its programs come with the exe's runtime overlay, its built source is a release file
if (-not $CfMesh -or -not (Test-Path (Join-Path $CfMesh 'cfmesh-manifest.txt'))) {
    throw "cfMesh klasörü gerekli: -CfMesh <klasör> (tools\native\build_cfmesh.py çıktısı)"
}
$CfMesh = (Resolve-Path $CfMesh).Path
$cfText = Get-Content -Raw -Encoding UTF8 (Join-Path $CfMesh 'cfmesh-manifest.txt')
$cfFoam = ([regex]::Match($cfText, '(?m)^foam\s+(\S+)')).Groups[1].Value
$cfWmo = ([regex]::Match($cfText, '(?m)^wmoptions\s+(\S+)')).Groups[1].Value
$cfSrc = ([regex]::Match($cfText, '(?m)^srczip\s+(\S+)')).Groups[1].Value
$cfFiles = @([regex]::Matches($cfText, '(?m)^file\s+([0-9a-f]{64})\s+\d+\s+bin/(\S+)') | ForEach-Object { @{ sha = $_.Groups[1].Value; name = $_.Groups[2].Value } })
if (-not $cfFoam -or -not $cfWmo -or -not $cfSrc -or -not $cfFiles.Count) { throw "cfmesh-manifest.txt eksik (foam / wmoptions / srczip / file satırları): $CfMesh" }
if (-not (Test-Path (Join-Path $CfMesh $cfSrc))) { throw "cfMesh kaynak zip'i yok: $(Join-Path $CfMesh $cfSrc)" }
$ver = ([regex]::Match((Get-Content -Raw -Encoding UTF8 (Join-Path $root 'server\app.py')), '(?m)^VERSION = "([^"]+)"')).Groups[1].Value
Write-Host "myFoam $ver dağıtımı hazırlanıyor"

if (-not $Exe) {
    & (Join-Path $PSScriptRoot 'build_exe.ps1') -CfMesh $CfMesh
    $Exe = Join-Path $root 'myFoam.exe'
}
$exeVer = (Get-Item $Exe).VersionInfo.ProductVersion
if ($exeVer -ne $ver) { throw "myFoam.exe sürümü ($exeVer) server\app.py VERSION ($ver) ile aynı değil" }

if (-not $OutDir) { $OutDir = Join-Path $root 'dist' }
New-Item -ItemType Directory -Force $OutDir | Out-Null
$dist = Join-Path $OutDir "myFoam-$ver"
New-Item -ItemType Directory -Force (Join-Path $dist 'lisanslar') | Out-Null
Copy-Item $Exe (Join-Path $dist 'myFoam.exe') -Force

$rtDst = Join-Path $dist 'runtime'
if ($Runtime -and ((Resolve-Path $Runtime).Path -ne $rtDst)) {
    Write-Host "  çalışma ortamı kopyalanıyor: $Runtime"
    robocopy $Runtime $rtDst /MIR /NFL /NDL /NJH /NP /R:1 /W:1 | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy başarısız ($LASTEXITCODE)" }
}
foreach ($need in 'python\python.exe', 'openfoam', 'msmpi\mpiexec.exe', 'tools\usr\bin\bash.exe') {
    if (-not (Test-Path (Join-Path $rtDst $need))) { throw "runtime eksik: $need  (tools\native\build_runtime.ps1)" }
}
# the package's cfMesh must come from the exe's overlay, not from a development install in the copied runtime:
# empty the site bin and drop the stamp in the copy, so the overlay below writes the programs (and an exe without
# cfMesh fails). The whole folder, not only this build's files: a program an earlier install left there (one no
# longer built) would otherwise ship without its source in this release.
$ofDir = Get-ChildItem (Join-Path $rtDst 'openfoam') -Directory -Filter 'OpenFOAM-v*' | Select-Object -First 1
$cfBin = Join-Path $ofDir.FullName "site\$cfFoam\platforms\$cfWmo\bin"
Remove-Item -LiteralPath $cfBin -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath (Join-Path $ofDir.FullName "site\$cfFoam\cfmesh") -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath (Join-Path $rtDst '.overlay-version') -Force -ErrorAction SilentlyContinue
# runtime overlay (repo files in runtime\ + fix-ups, embedded in the exe): apply it now and stamp
# runtime\.overlay-version, so the first start of the release does not have to
$ovReport = Join-Path $OutDir 'overlay-report.txt'
$ov = Start-Process -FilePath (Join-Path $dist 'myFoam.exe') -ArgumentList '--apply-overlay', "`"$rtDst`"", "`"$ovReport`"" -Wait -PassThru
Get-Content $ovReport -ErrorAction SilentlyContinue | Where-Object { $_ -match '^(before|result|after)=' } | ForEach-Object { "  katman: $_" }
if ($ov.ExitCode -ne 0) { throw "çalışma ortamı katmanı uygulanamadı ($($ov.ExitCode)): $ovReport" }
Remove-Item -Force $ovReport -ErrorAction SilentlyContinue
foreach ($f in $cfFiles) {
    $p = Join-Path $cfBin $f.name
    if (-not (Test-Path $p) -or (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower() -ne $f.sha) {
        throw "myFoam.exe cfMesh içermiyor ya da eksik: $($f.name) (-Exe ile verilen exe -CfMesh ile derlenmemiş olabilir)"
    }
}
Write-Host ("  cfMesh: {0} dosya katmandan geldi ({1})" -f $cfFiles.Count, $cfBin)
# Python byte-code caches embed the absolute path of the machine that produced them (incl. the user name):
# never ship them — each user's Python recreates them on first use
$pyc = @(Get-ChildItem (Join-Path $rtDst 'python') -Recurse -Directory -Filter '__pycache__' -ErrorAction SilentlyContinue)
foreach ($d in $pyc) { Remove-Item -LiteralPath $d.FullName -Recurse -Force }
Write-Host ("  __pycache__ temizlendi: {0} klasör" -f $pyc.Count)

# user manuals (Word and PDF) next to the exe
$man = Join-Path $root 'docs\manual'
if (Test-Path $man) { Get-ChildItem $man -File | Where-Object { $_.Extension -in '.docx', '.pdf' } | ForEach-Object { Copy-Item $_.FullName $dist -Force } }

# ---- licences
$enc = New-Object Text.UTF8Encoding $true
$of = Get-ChildItem (Join-Path $rtDst 'openfoam') -Directory -Filter 'OpenFOAM-v*' | Select-Object -First 1
[IO.File]::WriteAllText((Join-Path $dist 'lisanslar\myFoam-LISANS.txt'), @"
myFoam $ver — OpenFOAM v2606 için web arayüzü
Salih Said ÇATALBAŞ tarafından üretilmiştir. İletişim: saidcatalbas@gmail.com

myFoam'un kendi kodu (myFoam.exe ve içindeki arayüz/sunucu dosyaları) kamu malı olarak
"The Unlicense" ile yayımlanmıştır: yazarın koyduğu bir lisans koşulu yoktur. Herkes dilediği gibi
indirebilir, kullanabilir, değiştirebilir, derleyebilir, satabilir ve dağıtabilir. Yazılım "olduğu
gibi" sunulur; hiçbir garanti verilmez ve yazar doğabilecek zararlardan sorumlu tutulamaz.
Tam metin: UNLICENSE.txt (İngilizce) — https://unlicense.org

myFoam's own code is released into the public domain under The Unlicense. There are no licence
conditions set by the author: anyone may download, use, modify and redistribute it as they wish.
It is provided "as is", without any warranty.

runtime\ klasöründeki üçüncü taraf bileşenler kendi lisanslarıyla dağıtılır (bu paketi yeniden
dağıtan, özellikle GPL v3 koşullarına uymalıdır):
  • OpenFOAM v2606 (OpenCFD Ltd., Windows/mingw derlemesi) — GNU GPL v3: GPL-3.txt, KAYNAK-KODU.txt
  • cfMesh (OpenFOAM v2606 modülü, myFoam için Windows'ta derlendi) — GNU GPL v3: GPL-3.txt, KAYNAK-KODU.txt
  • Python 3.12 — PSF lisansı: runtime\python\LICENSE.txt
  • numpy — BSD: runtime\python\Lib\site-packages\numpy-*.dist-info\
  • Microsoft MPI 10.1 — Microsoft MPI Redistributable lisansı: runtime\msmpi\
  • MSYS2 araçları ve GCC (mingw-w64) — GPL/LGPL/çeşitli: runtime\tools\ (kaynaklar: https://packages.msys2.org)

This offering is not approved or endorsed by OpenCFD Limited, producer and distributor of the
OpenFOAM software via www.openfoam.com, and owner of the OPENFOAM® and OpenCFD® trade marks.
(Bu yazılım OpenCFD Limited tarafından onaylanmamış veya desteklenmemiştir.)
"@, $enc)
$unl = Join-Path $root 'LICENSE'
if (Test-Path $unl) { Copy-Item $unl (Join-Path $dist 'lisanslar\UNLICENSE.txt') -Force }
if ($of -and (Test-Path (Join-Path $of.FullName 'LICENSE.md'))) {
    Copy-Item (Join-Path $of.FullName 'LICENSE.md') (Join-Path $dist 'lisanslar\OpenFOAM-LICENSE.md') -Force
}
$gpl = Join-Path $rtDst 'tools\usr\share\licenses\gcc\COPYING3'
if (-not (Test-Path $gpl)) { $gpl = Get-ChildItem (Join-Path $rtDst 'tools') -Recurse -Filter 'COPYING3' -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName }
if ($gpl) { Copy-Item $gpl (Join-Path $dist 'lisanslar\GPL-3.txt') -Force }
[IO.File]::WriteAllText((Join-Path $dist 'lisanslar\KAYNAK-KODU.txt'), @"
Kaynak kodu (GPL v3 bileşenleri)

OpenFOAM v2606: https://develop.openfoam.com/Development/openfoam (etiket OpenFOAM-v2606)
  ve https://sourceforge.net/projects/openfoam/files/v2606/ (OpenFOAM-v2606.tgz; Windows ikilileri:
  OpenFOAM-v2606-windows-mingw.exe, OpenCFD). runtime\openfoam\OpenFOAM-v2606\src altında derleme için
  gereken başlık/şablon dosyaları da vardır. Windows dosya adları büyük/küçük harf ayırmadığından yalnızca
  harf büyüklüğüyle ayrılan ~130 dosya yeniden adlandırılmıştır: src\case-renames.txt.
cfMesh (OpenFOAM v2606 modülü): myFoam için Windows'ta derlendi. Derlenen kaynak, myFoam'un Windows
  değişiklikleriyle birlikte, bu sürümün GitHub Release'indeki $cfSrc dosyasıdır:
  https://github.com/saidcatalbas/myFoam/releases/tag/v$ver (değişiklikler: zip içindeki MYFOAM-CHANGES.txt).
  Programlar: runtime\openfoam\$($ofDir.Name)\site\$cfFoam\platforms\$cfWmo\bin
MSYS2 / mingw-w64 GCC 16: https://packages.msys2.org, https://gcc.gnu.org
Microsoft MPI: https://github.com/microsoft/Microsoft-MPI

Kendi derlediğiniz ve OpenFOAM'a bağlanan kütüphane/çözücüleri başkalarına dağıtırsanız bunlar da GPL v3
koşullarına tabi olur (kaynak kodunu birlikte sunmanız gerekir). Bu bilgi hukuki tavsiye değildir.
"@, $enc)

[IO.File]::WriteAllText((Join-Path $dist 'KURULUM.txt'), @"
myFoam $ver — kurulum

1) Klasörü istediğiniz yere kopyalayın (ör. C:\myFoam). Yolda boşluk olmaması önerilir (derleyici için).
2) myFoam.exe'yi çalıştırın. Hepsi bu: OpenFOAM v2606, Python, paralel çalıştırma (MS-MPI) ve derleyici
   (GCC + wmake) klasörün içindedir. WSL, yönetici izni, internet veya ayrı kurulum gerekmez.
   • İlk açılış ~30-60 sn sürebilir (Windows Defender dosyaları ilk kez tarar); sonrakiler birkaç saniye.
   • Windows "bilinmeyen yayımcı" uyarısı gösterirse: "Ek bilgi" → "Yine de çalıştır".
3) Arayüz kendi penceresinde açılır. Tepsi simgesi: arayüzü aç, günlük, yeniden başlat, çıkış.

Verileriniz
  Vakalar: %USERPROFILE%\myFoam\cases      Ayarlar: %USERPROFILE%\.myfoam
  Kendi kodunuz (Derleyici paneli): %USERPROFILE%\myFoam\src → kütüphaneler %USERPROFILE%\OpenFOAM\

Güncelleme
  Çoğu yeni sürümde yalnızca myFoam.exe değişir: Ayarlar → "Güncellemeleri denetle" (yalnızca siz
  bastığınızda internete bağlanır; indirilen dosyanın SHA-256 özeti doğrulanır) ya da GitHub Releases
  sayfasından tek başına yayımlanan myFoam.exe'yi indirip bu klasördeki myFoam.exe ile değiştirin.
  runtime\ klasörüne gereken küçük düzeltmeleri yeni exe ilk açılışta kendisi uygular. Sürüm notlarında
  "tam paket gerekli" yazıyorsa zip'in tamamını indirin. Vakalarınız ve ayarlarınız etkilenmez.

Kaldırma
  Bu klasörü silin. İsterseniz %LOCALAPPDATA%\myFoam (günlük ve önbellek) klasörünü de silin.

Kılavuz ve lisans
  Kullanım kılavuzu: myFoam-Kilavuz-TR.pdf / .docx (English: myFoam-Manual-EN.pdf / .docx)
  myFoam'un kendi kodu kamu malıdır (The Unlicense): dilediğiniz gibi kullanın, değiştirin, paylaşın.
  Paketteki üçüncü taraf bileşenlerin lisansları: lisanslar\
  Kaynak kodu: GitHub'daki myFoam deposu.
"@, $enc)

if (-not $NoZip) {
    $zip = Join-Path $OutDir "myFoam-$ver-windows.zip"
    if (Test-Path $zip) { Remove-Item $zip }
    Write-Host '  zip oluşturuluyor'
    $7z = Join-Path $env:ProgramFiles '7-Zip\7z.exe'
    if (Test-Path $7z) {
        & $7z a -tzip -mx=5 -mmt=on $zip $dist | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "7z başarısız ($LASTEXITCODE)" }
    } else {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::CreateFromDirectory($dist, $zip, [IO.Compression.CompressionLevel]::Optimal, $true)
    }
    Write-Host ("Hazır: {0} ({1:N0} MB)" -f $zip, ((Get-Item $zip).Length / 1MB))
}
# the plain exe is published as a separate release asset named exactly "myFoam.exe": updating = replacing one file
# (the in-app updater looks for this asset and checks the SHA-256 "digest" GitHub publishes for it)
$asset = Join-Path $OutDir 'myFoam.exe'
Copy-Item (Join-Path $dist 'myFoam.exe') $asset -Force
# cfMesh's built GPL source: a release file of its own (KAYNAK-KODU.txt and the overlay's KAYNAK.txt point to it)
$cfSrcOut = Join-Path $OutDir $cfSrc
Copy-Item (Join-Path $CfMesh $cfSrc) $cfSrcOut -Force
$sums = foreach ($f in @($asset, $cfSrcOut) + @(Get-ChildItem $OutDir -Filter "myFoam-$ver-windows.zip" | ForEach-Object FullName)) {
    '{0}  {1}' -f (Get-FileHash -Algorithm SHA256 -LiteralPath $f).Hash.ToLower(), (Split-Path -Leaf $f)
}
[IO.File]::WriteAllText((Join-Path $OutDir 'SHA256SUMS.txt'), (($sums -join "`n") + "`n"), (New-Object Text.UTF8Encoding $false))
Write-Host "Yayın dosyaları: myFoam-$ver-windows.zip, myFoam.exe (tek dosyalık güncelleme), $cfSrc (cfMesh kaynağı), SHA256SUMS.txt -> $OutDir"
Write-Host "Klasör: $dist"
