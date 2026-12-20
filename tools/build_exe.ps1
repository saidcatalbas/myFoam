# Builds myFoam.exe (Windows launcher with the whole app embedded) using the C# compiler
# that ships with Windows (.NET Framework 4.x). No SDK or internet needed.
#   powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1 [-Out <exe>] [-Obj <work folder>]
# Embedded resources:
#   app.zip      server\*.py + web\**  (extracted by the launcher to %LOCALAPPDATA%\myFoam\app-<hash>)
#   overlay.zip  runtime overlay: repo files that belong in runtime\ + idempotent fix-ups (see Launcher.cs, class Overlay)
# Version: VERSION in server\app.py is the single source; it is stamped into the exe (BuildInfo.cs, AssemblyVersion)
# and into the overlay manifest.
#   -CfMesh <folder>: cfMesh built by tools\native\build_cfmesh.py (bin\, doc\, cfmesh-manifest.txt); its programs go
#   into the overlay as openfoam/@FOAM@/site/<foam>/platforms/<wmoptions>/bin (FOAM_SITE_APPBIN, on PATH)
param(
    [string]$Out = '',   # output exe (default: <project>\myFoam.exe)
    [string]$Obj = '',   # work folder (default: tools\launcher\obj)
    [string]$CfMesh = '' # cfMesh folder (default: none — a development build without cfMesh)
)
$ErrorActionPreference = 'Stop'
$cf = $null
if ($CfMesh) {
    $cfManifest = Join-Path $CfMesh 'cfmesh-manifest.txt'
    if (-not (Test-Path $cfManifest)) { throw "-CfMesh: $cfManifest yok (tools\native\build_cfmesh.py çıktısı değil)" }
    if (-not (Test-Path (Join-Path $CfMesh 'bin\cartesianMesh.exe'))) { throw "-CfMesh: $(Join-Path $CfMesh 'bin\cartesianMesh.exe') yok" }
    $cfText = Get-Content -Raw -Encoding UTF8 $cfManifest
    $cf = @{
        dir  = (Resolve-Path $CfMesh).Path
        foam = ([regex]::Match($cfText, '(?m)^foam\s+(\S+)')).Groups[1].Value
        wmo  = ([regex]::Match($cfText, '(?m)^wmoptions\s+(\S+)')).Groups[1].Value
    }
    if (-not $cf.foam -or -not $cf.wmo) { throw "-CfMesh: cfmesh-manifest.txt 'foam' ya da 'wmoptions' satırı yok" }
}
$root = Split-Path -Parent $PSScriptRoot
$src = Join-Path $PSScriptRoot 'launcher\Launcher.cs'
$defaultOut = -not $Out
if (-not $Obj) { $Obj = Join-Path $PSScriptRoot 'launcher\obj' }
if (-not $Out) { $Out = Join-Path $root 'myFoam.exe' }
$obj = $Obj
$out = $Out
New-Item -ItemType Directory -Force $obj | Out-Null
New-Item -ItemType Directory -Force (Split-Path -Parent ([IO.Path]::GetFullPath($out))) | Out-Null

# ---- 0. version (single source: server\app.py)
$ver = ([regex]::Match((Get-Content -Raw -Encoding UTF8 (Join-Path $root 'server\app.py')), '(?m)^VERSION = "([^"]+)"')).Groups[1].Value
if ($ver -notmatch '^\d+\.\d+\.\d+$') { throw "server\app.py: VERSION okunamadı ya da x.y.z biçiminde değil: '$ver'" }
Write-Host "myFoam $ver"

# ---- 1. stage + zip the app (server/*.py, web/**)
$stage = Join-Path $obj 'stage'
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Force (Join-Path $stage 'server') | Out-Null
Copy-Item (Join-Path $root 'server\*.py') (Join-Path $stage 'server')
Copy-Item -Recurse (Join-Path $root 'web') (Join-Path $stage 'web')
Get-ChildItem -Recurse -Directory $stage -Filter '__pycache__' | Remove-Item -Recurse -Force
$zip = Join-Path $obj 'app.zip'
if (Test-Path $zip) { Remove-Item -Force $zip }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($stage, $zip, [IO.Compression.CompressionLevel]::Optimal, $false)
Write-Host ("app.zip: {0:N0} KB" -f ((Get-Item $zip).Length / 1KB))

# ---- 1b. runtime overlay: the repo files tools\native\build_runtime.ps1 puts into runtime\, plus fix-ups.
#      Paths are relative to runtime\; openfoam/@FOAM@ = the runtime's OpenFOAM-v* folder. Bytes are copied as they
#      are (myfoam-run.sh / wmake rules LF, *.cmd CRLF — see .gitattributes).
$native = Join-Path $root 'tools\native'
$ovFiles = @(
    @{ src = Join-Path $native 'myfoam-run.sh'; rel = 'tools/myfoam-run.sh' }
)
foreach ($f in Get-ChildItem (Join-Path $native 'cmd') -Filter '*.cmd' | Sort-Object Name) {
    $ovFiles += @{ src = $f.FullName; rel = "tools/cmd/$($f.Name)" }
}
foreach ($f in Get-ChildItem (Join-Path $native 'rules\win64Mingw') -File | Sort-Object Name) {
    $ovFiles += @{ src = $f.FullName; rel = "openfoam/@FOAM@/wmake/rules/win64Mingw/$($f.Name)" }
}
# cfMesh (optional): programs + DLLs next to each other in the site bin; licence, source note and manifest beside them
if ($cf) {
    foreach ($f in Get-ChildItem (Join-Path $cf.dir 'bin') -File | Sort-Object Name) {
        $ovFiles += @{ src = $f.FullName; rel = "openfoam/@FOAM@/site/$($cf.foam)/platforms/$($cf.wmo)/bin/$($f.Name)" }
    }
    $cfDoc = @(Get-ChildItem (Join-Path $cf.dir 'doc') -File -ErrorAction SilentlyContinue | Sort-Object Name) + @(Get-Item (Join-Path $cf.dir 'cfmesh-manifest.txt'))
    foreach ($f in $cfDoc) {
        $ovFiles += @{ src = $f.FullName; rel = "openfoam/@FOAM@/site/$($cf.foam)/cfmesh/$($f.Name)" }
    }
    Write-Host ("cfMesh: {0} dosya katmana ekleniyor ({1})" -f ($ovFiles | Where-Object { $_.rel -like '*/site/*' }).Count, $cf.dir)
} else {
    Write-Host "cfMesh yok: katman cfMesh'siz (yalnız geliştirme derlemesi)"
}
# fix-ups: py <script> <args> (@RT@ = runtime folder); each must be idempotent
$ovFixups = @(
    @{ src = Join-Path $root 'server\tutorialfix.py'; name = 'tutorialfix.py'; args = '@RT@/openfoam/@FOAM@/tutorials' }
)
$ovStage = Join-Path $obj 'overlay'
if (Test-Path $ovStage) { Remove-Item -Recurse -Force $ovStage }
$lines = New-Object System.Collections.Generic.List[string]
foreach ($f in $ovFiles) {
    $dst = Join-Path $ovStage ('files\' + ($f.rel -replace '/', '\'))
    New-Item -ItemType Directory -Force (Split-Path -Parent $dst) | Out-Null
    Copy-Item -LiteralPath $f.src -Destination $dst
    $lines.Add("file $((Get-FileHash -Algorithm SHA256 -LiteralPath $dst).Hash.ToLower()) $($f.rel)")
}
New-Item -ItemType Directory -Force (Join-Path $ovStage 'fixups') | Out-Null
foreach ($x in $ovFixups) {
    $dst = Join-Path $ovStage "fixups\$($x.name)"
    Copy-Item -LiteralPath $x.src -Destination $dst
    $lines.Add("py fixups/$($x.name) $($x.args)")
    $lines.Add("# fixup $((Get-FileHash -Algorithm SHA256 -LiteralPath $dst).Hash.ToLower()) $($x.name)")
}
# id = hash of everything above: a rebuilt exe with other overlay content is applied again even at the same version
$sha = [Security.Cryptography.SHA256]::Create()
$ovId = (($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes(($lines -join "`n"))) | ForEach-Object { $_.ToString('x2') }) -join '').Substring(0, 12)
$manifest = "# myFoam runtime overlay (tools\build_exe.ps1)`nversion $ver`nid $ovId`n" + ($lines -join "`n") + "`n"
[IO.File]::WriteAllText((Join-Path $ovStage 'overlay.manifest'), $manifest, (New-Object Text.UTF8Encoding $false))
$ovZip = Join-Path $obj 'overlay.zip'
if (Test-Path $ovZip) { Remove-Item -Force $ovZip }
[IO.Compression.ZipFile]::CreateFromDirectory($ovStage, $ovZip, [IO.Compression.CompressionLevel]::Optimal, $false)
Write-Host ("overlay.zip: {0} dosya + {1} onarım, id {2}" -f $ovFiles.Count, $ovFixups.Count, $ovId)

# ---- 1c. version stamp (BuildInfo.cs)
$buildInfo = Join-Path $obj 'BuildInfo.cs'
[IO.File]::WriteAllText($buildInfo, @"
// generated by tools\build_exe.ps1 from server\app.py — do not edit
[assembly: System.Reflection.AssemblyVersion("$ver.0")]
[assembly: System.Reflection.AssemblyFileVersion("$ver.0")]
[assembly: System.Reflection.AssemblyInformationalVersion("$ver")]
namespace MyFoam { static class BuildInfo { public const string Version = "$ver"; public const string OverlayId = "$ovId"; } }
"@, (New-Object Text.UTF8Encoding $false))

# ---- 2. icon (PNG-compressed multi-size .ico drawn with System.Drawing)
Add-Type -AssemblyName System.Drawing
function New-IconPng([int]$s) {
  $bmp = New-Object System.Drawing.Bitmap $s, $s, ([System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.SmoothingMode = 'AntiAlias'
  $g.Clear([System.Drawing.Color]::Transparent)
  $r = [single]($s * 0.2)
  $path = New-Object System.Drawing.Drawing2D.GraphicsPath
  $w = [single]($s - 1)
  $path.AddArc(0, 0, $r, $r, 180, 90); $path.AddArc($w - $r, 0, $r, $r, 270, 90)
  $path.AddArc($w - $r, $w - $r, $r, $r, 0, 90); $path.AddArc(0, $w - $r, $r, $r, 90, 90); $path.CloseFigure()
  $rect = New-Object System.Drawing.RectangleF 0, 0, $s, $s
  $grad = New-Object System.Drawing.Drawing2D.LinearGradientBrush $rect, ([System.Drawing.Color]::FromArgb(255, 31, 111, 235)), ([System.Drawing.Color]::FromArgb(255, 14, 165, 164)), 45
  $g.FillPath($grad, $path)
  # streamlines
  $pen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(150, 255, 255, 255)), ([single]([Math]::Max(1, $s * 0.035)))
  foreach ($k in 0..2) {
    $y = $s * (0.30 + 0.2 * $k)
    $pts = @()
    foreach ($i in 0..20) { $x = $s * (0.08 + 0.84 * $i / 20); $pts += New-Object System.Drawing.PointF ([single]$x), ([single]($y + $s * 0.05 * [Math]::Sin($i / 20 * 6.283 + $k))) }
    $g.DrawCurve($pen, [System.Drawing.PointF[]]$pts)
  }
  # foam bubbles
  $wb = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(235, 255, 255, 255))
  $rim = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(255, 255, 255, 255)), ([single]([Math]::Max(1, $s * 0.02)))
  foreach ($b in @(@(0.62, 0.30, 0.20), @(0.36, 0.58, 0.15), @(0.70, 0.68, 0.10))) {
    $d = $s * $b[2] * 2
    $g.FillEllipse($wb, [single]($s * $b[0] - $d / 2), [single]($s * $b[1] - $d / 2), [single]$d, [single]$d)
  }
  $g.Dispose()
  $ms = New-Object System.IO.MemoryStream
  $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
  return ,$ms.ToArray()
}
$sizes = @(256, 64, 48, 32, 24, 16)
$pngs = @(); foreach ($s in $sizes) { $pngs += ,(New-IconPng $s) }
$ico = Join-Path $obj 'myFoam.ico'
$fs = [IO.File]::Create($ico)
$bw = New-Object IO.BinaryWriter $fs
$bw.Write([uint16]0); $bw.Write([uint16]1); $bw.Write([uint16]$sizes.Count)
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
  $sz = $sizes[$i]; $len = $pngs[$i].Length
  $dim = if ($sz -ge 256) { 0 } else { $sz }
  $bw.Write([byte]$dim); $bw.Write([byte]$dim); $bw.Write([byte]0); $bw.Write([byte]0)
  $bw.Write([uint16]1); $bw.Write([uint16]32); $bw.Write([uint32]$len); $bw.Write([uint32]$offset)
  $offset += $len
}
foreach ($p in $pngs) { $bw.Write([byte[]]$p) }
$bw.Close()
# the web UI uses the same icon (only for the real build, not for test builds into another folder)
if ($defaultOut) { Copy-Item $ico (Join-Path $root 'web\favicon.ico') -Force }

# ---- 3. compile
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe' }
$fw = Split-Path $csc
$refs = @('System.dll', 'System.Drawing.dll', 'System.Windows.Forms.dll', 'System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll')
$cscArgs = @('/nologo', '/target:winexe', '/optimize+', '/codepage:65001', "/out:$out", "/win32icon:$ico", "/resource:$zip,app.zip", "/resource:$ovZip,overlay.zip")
foreach ($r in $refs) { $cscArgs += "/r:$(Join-Path $fw $r)" }
# a running myFoam.exe locks the file; Windows still allows renaming it, so move it aside instead of failing
if (Test-Path $out) {
  try { [IO.File]::Open($out, 'Open', 'ReadWrite', 'None').Close() }
  catch {
    $aside = Join-Path $obj ('myFoam.running-' + (Get-Date -Format 'yyyyMMddHHmmss') + '.exe')
    Move-Item $out $aside -Force
    Write-Host "  çalışan myFoam.exe kenara alındı: $aside"
  }
}
$cscArgs += $src
$cscArgs += $buildInfo
& $csc $cscArgs
if ($LASTEXITCODE -ne 0) { throw "csc failed ($LASTEXITCODE)" }
Write-Host ("myFoam.exe {0}: {1:N0} KB -> {2}" -f $ver, ((Get-Item $out).Length / 1KB), $out)
