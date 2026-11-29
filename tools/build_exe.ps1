# Builds myFoam.exe (Windows launcher with the whole app embedded) using the C# compiler
# that ships with Windows (.NET Framework 4.x). No SDK or internet needed.
#   powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$src = Join-Path $PSScriptRoot 'launcher\Launcher.cs'
$obj = Join-Path $PSScriptRoot 'launcher\obj'
$out = Join-Path $root 'myFoam.exe'
New-Item -ItemType Directory -Force $obj | Out-Null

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
Copy-Item $ico (Join-Path $root 'web\favicon.ico') -Force

# ---- 3. compile
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe' }
$fw = Split-Path $csc
$refs = @('System.dll', 'System.Drawing.dll', 'System.Windows.Forms.dll', 'System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll')
$args = @('/nologo', '/target:winexe', '/optimize+', '/codepage:65001', "/out:$out", "/win32icon:$ico", "/resource:$zip,app.zip")
foreach ($r in $refs) { $args += "/r:$(Join-Path $fw $r)" }
# a running myFoam.exe locks the file; Windows still allows renaming it, so move it aside instead of failing
if (Test-Path $out) {
  try { [IO.File]::Open($out, 'Open', 'ReadWrite', 'None').Close() }
  catch {
    $aside = Join-Path $obj ('myFoam.running-' + (Get-Date -Format 'yyyyMMddHHmmss') + '.exe')
    Move-Item $out $aside -Force
    Write-Host "  çalışan myFoam.exe kenara alındı: $aside"
  }
}
$args += $src
& $csc $args
if ($LASTEXITCODE -ne 0) { throw "csc failed ($LASTEXITCODE)" }
Write-Host ("myFoam.exe: {0:N0} KB -> {1}" -f ((Get-Item $out).Length / 1KB), $out)
