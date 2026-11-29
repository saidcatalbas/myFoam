<#
.SYNOPSIS
  myFoam gömülü çalışma ortamını üretir: Ubuntu 24.04 + OpenFOAM v2606 (+ g++/wmake) içeren WSL dağıtım paketi.

.DESCRIPTION
  1. Temiz bir Ubuntu 24.04 kök dosya sistemi alınır: -BaseRootfs ile verilen yerel dosya, ya da
     'wsl --install Ubuntu-24.04 --name' (WSL >= 2.4.4), olmazsa Canonical'ın resmi WSL imajı indirilir.
  2. Geçici 'myFoam-build' dağıtımı olarak içe aktarılır; tools\distro\provision.sh root olarak çalışır
     (OpenFOAM ESI deposu + openfoam2606-default + python3-numpy + 'foam' kullanıcısı + wsl.conf).
  3. 'wsl --export' ile dist\myFoam-runtime-v2606.tar.gz üretilir (+ .sha256 ve .json manifest),
     geçici dağıtım silinir. Kullanıcının mevcut WSL dağıtımlarına dokunulmaz.

  İNTERNET GEREKİR: Ubuntu tabanı (~350 MB, yerel dosya verilmezse) ve OpenFOAM/derleyici paketleri (~450 MB) indirilir.
  Çıktı (2026-11, openfoam2606-default): ~680 MB sıkıştırılmış paket; kurulunca ~2,5 GB. Toplam indirme ~790 MB,
  süre ~15 dk. -Work ve -Out bulut eşitlemesi yapılan klasörlerin (OneDrive/Google Drive) dışında olmalı.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\distro\build_distro.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\distro\build_distro.ps1 -BaseRootfs D:\ubuntu-noble.rootfs.tar.gz -Package openfoam2606-dev
#>
param(
    [string]$BaseRootfs = '',
    [string]$BaseUrl = 'https://cloud-images.ubuntu.com/wsl/releases/24.04/current/ubuntu-noble-wsl-amd64-24.04lts.rootfs.tar.gz',
    [ValidateSet('openfoam2606-default', 'openfoam2606-dev')]
    [string]$Package = 'openfoam2606-default',
    [string]$Out = '',
    [string]$Work = '',
    [switch]$Keep
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$root = Split-Path -Parent (Split-Path -Parent $here)
$name = 'myFoam-build'
if (-not $Work) { $Work = Join-Path $env:TEMP 'myfoam-distro-build' }
if (-not $Out) { $Out = Join-Path $root 'dist\myFoam-runtime-v2606.tar.gz' }
New-Item -ItemType Directory -Force $Work | Out-Null
New-Item -ItemType Directory -Force (Split-Path $Out) | Out-Null

function Invoke-Wsl([string[]]$a) {
    & wsl.exe @a
    if ($LASTEXITCODE -ne 0) { throw "wsl $($a -join ' ') başarısız (kod $LASTEXITCODE)" }
}
function Test-Distro([string]$n) {
    $l = @(& wsl.exe -l -q) | ForEach-Object { ($_ -replace "`0", '').Trim() }
    return ($l -contains $n)
}

Write-Host '[1/6] WSL denetleniyor'
& wsl.exe --status *> $null
if ($LASTEXITCODE -ne 0) { throw 'WSL etkin değil. Önce yönetici PowerShell: wsl --install --no-distribution, sonra yeniden başlatın.' }
if (Test-Distro $name) { Write-Host "  önceki $name siliniyor"; Invoke-Wsl @('--unregister', $name) }

Write-Host '[2/6] Ubuntu 24.04 tabanı'
$vhd = Join-Path $Work 'vhd'
if (Test-Path $vhd) { Remove-Item -Recurse -Force $vhd }
New-Item -ItemType Directory -Force $vhd | Out-Null
if ($BaseRootfs) {
    Invoke-Wsl @('--import', $name, $vhd, $BaseRootfs, '--version', '2')
} else {
    Write-Host '  wsl --install Ubuntu-24.04 --name deneniyor (WSL >= 2.4.4)'
    & wsl.exe --install Ubuntu-24.04 --name $name --location $vhd --no-launch 2>&1 | Out-Host
    if (-not (Test-Distro $name)) {
        $base = Join-Path $Work 'ubuntu-noble-wsl-amd64.rootfs.tar.gz'
        $ProgressPreference = 'SilentlyContinue'
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        if (-not (Test-Path $base)) {
            Write-Host "  indiriliyor: $BaseUrl"
            Invoke-WebRequest -Uri $BaseUrl -OutFile "$base.part" -UseBasicParsing
            Move-Item "$base.part" $base
        }
        # integrity: compare with Canonical's SHA256SUMS next to the image
        try {
            $sums = (Invoke-WebRequest -Uri ($BaseUrl.Substring(0, $BaseUrl.LastIndexOf('/')) + '/SHA256SUMS') -UseBasicParsing).Content
            if ($sums -is [byte[]]) { $sums = [Text.Encoding]::ASCII.GetString($sums) }
            $leafB = $BaseUrl.Substring($BaseUrl.LastIndexOf('/') + 1)
            $want = ($sums -split "`n" | Where-Object { $_ -match [regex]::Escape($leafB) } | Select-Object -First 1) -replace '\s.*$', ''
            $got = (Get-FileHash $base -Algorithm SHA256).Hash.ToLower()
            if ($want -and $want -ne $got) { Remove-Item $base; throw "Ubuntu imajı SHA256 uyuşmuyor ($got ≠ $want); dosya silindi, tekrar deneyin." }
            if ($want) { Write-Host "  SHA256 doğrulandı: $got" } else { Write-Warning 'SHA256SUMS içinde imaj bulunamadı; doğrulama atlandı' }
        } catch [System.Net.WebException] { Write-Warning "SHA256SUMS indirilemedi: $($_.Exception.Message)" }
        Invoke-Wsl @('--import', $name, $vhd, $base, '--version', '2')
    }
}

Write-Host "[3/6] OpenFOAM v2606 + derleyici kuruluyor ($Package) — birkaç dakika"
$prov = (& wsl.exe -d $name -u root -- wslpath -a ($here -replace '\\', '/')).Trim() + '/provision.sh'
& wsl.exe -d $name -u root -- bash -c "tr -d '\r' < '$prov' > /tmp/provision.sh && OF_PKG=$Package bash /tmp/provision.sh"
if ($LASTEXITCODE -ne 0) { throw "provision.sh başarısız (kod $LASTEXITCODE). Geçici dağıtım incelemek için duruyor: wsl -d $name" }
$meta = (& wsl.exe -d $name -- cat /etc/myfoam-runtime) -join "`n"

Write-Host '[4/6] dağıtım kapatılıyor'
& wsl.exe --terminate $name | Out-Null

Write-Host "[5/6] dışa aktarılıyor: $Out"
if (Test-Path $Out) { Remove-Item $Out }
& wsl.exe --export $name $Out --format tar.gz 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $Out)) {
    # older WSL: plain tar, then gzip with .NET
    $tar = $Out -replace '\.gz$', ''
    Invoke-Wsl @('--export', $name, $tar)
    Write-Host '  gzip ile sıkıştırılıyor'
    $in = [IO.File]::OpenRead($tar)
    $os = [IO.File]::Create($Out)
    $gz = New-Object IO.Compression.GZipStream($os, [IO.Compression.CompressionLevel]::Optimal)
    $in.CopyTo($gz, 4MB)
    $gz.Dispose(); $os.Dispose(); $in.Dispose()
    Remove-Item $tar
}

Write-Host '[6/6] SHA256 + manifest'
$hash = (Get-FileHash $Out -Algorithm SHA256).Hash.ToLower()
$leaf = Split-Path $Out -Leaf
[IO.File]::WriteAllText("$Out.sha256", "$hash  $leaf`n")
$m = [ordered]@{ name = 'myFoam runtime'; file = $leaf; size = (Get-Item $Out).Length; sha256 = $hash; package = $Package;
                 built = (Get-Date).ToUniversalTime().ToString('s') + 'Z'; info = $meta }
[IO.File]::WriteAllText(($Out -replace '\.tar\.gz$', '.json'), ($m | ConvertTo-Json))
if (-not $Keep) {
    Invoke-Wsl @('--unregister', $name)
    Remove-Item -Recurse -Force $vhd -ErrorAction SilentlyContinue
}
Write-Host ("Hazır: {0}  ({1:N0} MB)" -f $Out, ((Get-Item $Out).Length / 1MB))
Write-Host 'Kullanım: paketi myFoam.exe ile aynı klasöre koyun; ilk açılışta "myFoam" dağıtımı olarak kurulur.'
