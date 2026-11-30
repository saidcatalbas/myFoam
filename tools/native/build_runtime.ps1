<#
.SYNOPSIS
  myFoam yerli Windows çalışma ortamını (runtime\) üretir: WSL'siz, kurulumsuz, kendi içinde.
.DESCRIPTION
  runtime\
    python\     gömülü Python 3.12 + numpy               (python.org, PyPI; SHA256 denetimli)
    openfoam\   OpenFOAM-v2606 Windows/mingw derlemesi    (OpenCFD, SourceForge; SHA1 denetimli)
                + derleme için başlıklar/wmake/çözücü kaynakları (OpenFOAM-v2606.tgz, Linux'ta mkdev.sh ile)
    msmpi\      Microsoft MPI 10.1 x64 (mpiexec, smpd, msmpi.dll) — paralel çalıştırma, kurulumsuz
    tools\      MSYS2 bash/make/coreutils + mingw64 GCC 16 (pacman), wmake.cmd köprüsü, myfoam-run.sh
  Adım 9 (başlıklar) için WSL (ya da Linux) gerekir: yalnızca paketi üretirken, kullanıcıda değil.
  İndirme ~550 MB; süre ~1 saat (Windows Defender çok sayıda dosyayı tararken yavaşlar).
  -Work ve -Out bulut eşitlemeli klasörlerin (OneDrive/Google Drive) dışında olmalı.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\native\build_runtime.ps1 -Work C:\mf-work -Out C:\mf-dist\runtime
#>
param(
    [Parameter(Mandatory = $true)][string]$Work,
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$Distro = 'Ubuntu-24.04'
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$7z = Join-Path $env:ProgramFiles '7-Zip\7z.exe'
if (-not (Test-Path $7z)) { throw '7-Zip gerekli (https://www.7-zip.org)' }
New-Item -ItemType Directory -Force $Work, $Out | Out-Null
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Get-File([string]$url, [string]$dest, [string]$algo, [string]$hash) {
    if (-not (Test-Path $dest)) {
        Write-Host "  indiriliyor: $url"
        Invoke-WebRequest -Uri $url -OutFile "$dest.part" -UseBasicParsing -UserAgent 'curl/8'
        Move-Item "$dest.part" $dest
    }
    $got = (Get-FileHash $dest -Algorithm $algo).Hash.ToLower()
    if ($hash -and $got -ne $hash) { Remove-Item $dest; throw "$dest $algo uyuşmuyor ($got)" }
}

Write-Host '[1/10] OpenFOAM v2606 Windows paketi'
$ofExe = Join-Path $Work 'OpenFOAM-v2606-windows-mingw.exe'
Get-File 'https://sourceforge.net/projects/openfoam/files/v2606/OpenFOAM-v2606-windows-mingw.exe/download' $ofExe 'SHA1' '34d272f45ad8c4c045c33c777da99b456f580886'
$x = Join-Path $Work 'ofx'
if (-not (Test-Path (Join-Path $x 'msys64'))) {
    & $7z x -y "-o$x" $ofExe '-x!$PLUGINSDIR' | Out-Null
    & $7z x -y "-o$x" (Join-Path $x 'msys64.7z') | Out-Null
}

Write-Host '[2/10] OpenFOAM ikilileri → runtime\openfoam'
$of = Join-Path $Out 'openfoam\OpenFOAM-v2606'
if (-not (Test-Path (Join-Path $of 'platforms'))) {
    robocopy (Join-Path $x 'msys64\home\ofuser\OpenFOAM\OpenFOAM-v2606') $of /E /MOVE /NFL /NDL /NJH /NP /R:1 /W:1 | Out-Null
}
$bin = Join-Path $of 'platforms\win64MingwDPInt32Opt\bin'
New-Item -ItemType Directory -Force (Join-Path $bin 'dummy'), (Join-Path $bin 'mpi') | Out-Null
if (Test-Path "$bin\libPstream.dll-dummy") { Move-Item -Force "$bin\libPstream.dll-dummy" "$bin\dummy\libPstream.dll" }
if (Test-Path "$bin\libPstream.dll-msmpi") { Move-Item -Force "$bin\libPstream.dll-msmpi" "$bin\mpi\libPstream.dll" }
if (Test-Path "$bin\libPstream.dll") { Remove-Item "$bin\libPstream.dll" }   # chosen at run time via PATH (seri: dummy, paralel: mpi)

Write-Host '[3/10] MS-MPI x64 (msmpisetup.exe içindeki ikinci MSI)'
$mpiOut = Join-Path $Out 'msmpi'
New-Item -ItemType Directory -Force $mpiOut | Out-Null
$setup = [IO.File]::ReadAllBytes((Join-Path $x 'thirdParty\msmpisetup.exe'))
$sig = [byte[]](0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1)
$hits = @()
for ($i = 0; $i -lt $setup.Length - 8; $i += 512) {
    $ok = $true; for ($k = 0; $k -lt 8; $k++) { if ($setup[$i + $k] -ne $sig[$k]) { $ok = $false; break } }
    if ($ok) { $hits += $i }
}
if ($hits.Count -lt 2) { throw 'msmpisetup.exe içinde x64 MSI bulunamadı' }
$msiDir = Join-Path $Work 'msmpi64'
New-Item -ItemType Directory -Force $msiDir | Out-Null
$msi = Join-Path $msiDir 'x64.msi'
[IO.File]::WriteAllBytes($msi, $setup[$hits[-1]..($setup.Length - 1)])
& $7z x -y "-o$msiDir" $msi | Out-Null
Copy-Item "$msiDir\mpiexec.exe", "$msiDir\smpd.exe", "$msiDir\MicrosoftMPI_Redistributable_EULA.rtf", "$msiDir\MPI_Redistributables_TPN.txt" $mpiOut -Force
Copy-Item "$msiDir\msmpi64.dll" "$mpiOut\msmpi.dll" -Force
Copy-Item "$msiDir\msmpires64.dll" "$mpiOut\msmpires.dll" -Force

Write-Host '[4/10] Python 3.12 + numpy'
$py = Join-Path $Out 'python'
$pz = Join-Path $Work 'python-3.12.10-embed-amd64.zip'
$np = Join-Path $Work 'numpy-1.26.4-cp312-cp312-win_amd64.whl'
Get-File 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip' $pz 'SHA256' '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'
Get-File 'https://files.pythonhosted.org/packages/16/2e/86f24451c2d530c88daf997cb8d6ac622c1d40d19f5a031ed68a4b73a374/numpy-1.26.4-cp312-cp312-win_amd64.whl' $np 'SHA256' '08beddf13648eb95f8d867350f6a018a4be2e5ad54c8d8caed89ebca558b2818'
& $7z x -y "-o$py" $pz | Out-Null
& $7z x -y "-o$py\Lib\site-packages" $np | Out-Null
[IO.File]::WriteAllText("$py\python312._pth", "python312.zip`r`n.`r`nLib\site-packages`r`n")

Write-Host '[5/10] MSYS2: make + mingw64 GCC (pacman)'
$m = Join-Path $x 'msys64'
Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $m 'var\lib\pacman\db.lck')   # ESI paketinde kalmış kilit
$env:MSYSTEM = 'MSYS'; $env:CHERE_INVOKING = '1'
& (Join-Path $m 'usr\bin\bash.exe') -lc 'pacman-key --init; pacman-key --populate msys2; pacman -Sy --noconfirm; pacman -S --noconfirm --needed make mingw-w64-x86_64-gcc; gpgconf --kill gpg-agent' | Out-Host
if (-not (Test-Path (Join-Path $m 'mingw64\bin\g++.exe'))) { throw 'GCC kurulamadı' }

Write-Host '[6/10] runtime\tools'
$t = Join-Path $Out 'tools'
$xf = @('pacman*.exe', 'testpkg.exe', 'pactree.exe', 'ex.exe', 'rview.exe', 'rvim.exe', 'view.exe', 'vim.exe', 'vimdiff.exe', 'xxd.exe',
        'mintty.exe', 'dumper.exe', 'gpg*.exe', 'openssl.exe', 'rebase*.exe', 'perl*.exe', 'ssh*.exe', 'scp.exe', 'sftp.exe', 'curl.exe',
        'tmux.exe', 'mc*.exe', 'dirmngr*.exe', 'kbxutil.exe', 'watchgnupg.exe')
robocopy (Join-Path $m 'usr\bin') (Join-Path $t 'usr\bin') /E /NFL /NDL /NJH /NP /R:1 /W:1 /XF $xf | Out-Null
robocopy (Join-Path $m 'mingw64') (Join-Path $t 'mingw64') /E /NFL /NDL /NJH /NP /R:1 /W:1 /XD (Join-Path $m 'mingw64\share\locale') (Join-Path $m 'mingw64\share\doc') (Join-Path $m 'mingw64\share\man') (Join-Path $m 'mingw64\share\info') (Join-Path $m 'mingw64\share\zoneinfo') | Out-Null
New-Item -ItemType Directory -Force (Join-Path $t 'etc'), (Join-Path $t 'tmp'), (Join-Path $t 'cmd') | Out-Null
foreach ($f in 'fstab', 'nsswitch.conf') { Copy-Item (Join-Path $m "etc\$f") (Join-Path $t 'etc') -Force -ErrorAction SilentlyContinue }
Copy-Item (Join-Path $here 'myfoam-run.sh') $t -Force
Copy-Item (Join-Path $here 'cmd\*.cmd') (Join-Path $t 'cmd') -Force
New-Item -ItemType Directory -Force (Join-Path $t 'usr\share\licenses\gcc') | Out-Null
Get-ChildItem (Join-Path $m 'mingw64') -Recurse -Filter 'COPYING3' -ErrorAction SilentlyContinue | Select-Object -First 1 | Copy-Item -Destination (Join-Path $t 'usr\share\licenses\gcc\COPYING3')

Write-Host '[7/10] GCC çalışma zamanı DLL''leri (GCC 9 → 16; libstdc++ geriye uyumlu)'
New-Item -ItemType Directory -Force (Join-Path $bin 'esi-gcc9-runtime') | Out-Null
foreach ($d in 'libstdc++-6.dll', 'libgcc_s_seh-1.dll', 'libwinpthread-1.dll') {
    if (-not (Test-Path (Join-Path $bin "esi-gcc9-runtime\$d"))) { Copy-Item (Join-Path $bin $d) (Join-Path $bin "esi-gcc9-runtime\$d") }
    Copy-Item (Join-Path $t "mingw64\bin\$d") (Join-Path $bin $d) -Force
}

Write-Host '[8/10] OpenFOAM kaynakları (başlıklar, wmake, çözücüler) — WSL/Linux'
$tgz = Join-Path $Work 'OpenFOAM-v2606.tgz'
Get-File 'https://sourceforge.net/projects/openfoam/files/v2606/OpenFOAM-v2606.tgz/download' $tgz 'SHA1' 'b750bea07b67049fccf811679d4f20671b0b0b00'
$dev = Join-Path $Work 'of-dev.tar'
$wsl = { param($p) (& wsl.exe -d $Distro -e wslpath -a ($p -replace '\\', '/')).Trim() }
$sh = & $wsl (Join-Path $here 'mkdev.sh')
& wsl.exe -d $Distro -e bash -c "tr -d '\r' < '$sh' > ~/.mf-mkdev.sh && TMPDIR=~/.cache bash ~/.mf-mkdev.sh '$(& $wsl $tgz)' '$(& $wsl $dev)'; rm -f ~/.mf-mkdev.sh"
if (-not (Test-Path $dev)) { throw 'mkdev.sh başarısız' }
& "$env:SystemRoot\System32\tar.exe" -xf $dev -C $of --exclude './etc' --exclude './etc/*'
Move-Item -Force (Join-Path $of 'case-renames.txt') (Join-Path $of 'src\case-renames.txt')

Write-Host '[9/10] wmake kuralları (win64Mingw) + wmkdepend'
Copy-Item -Recurse -Force (Join-Path $here 'rules\win64Mingw') (Join-Path $of 'wmake\rules\')
$env:WM_PROJECT_DIR = $of; $env:WM_DIR = Join-Path $of 'wmake'; $env:WM_ARCH = 'win64'; $env:WM_COMPILER = 'Mingw'
$env:WM_OPTIONS = 'win64MingwDPInt32Opt'; $env:WM_PRECISION_OPTION = 'DP'; $env:WM_LABEL_SIZE = '32'; $env:WM_COMPILE_OPTION = 'Opt'
& (Join-Path $t 'usr\bin\bash.exe') (Join-Path $t 'myfoam-run.sh') ((Join-Path $of 'wmake\src\Allmake') -replace '\\', '/') | Out-Host
if (-not (Test-Path (Join-Path $of 'platforms\tools\win64Mingw\wmkdepend.exe'))) { throw 'wmkdepend derlenemedi' }

Write-Host '[10/10] 260 karakter sınırı: çok derin tutorial/kaynak klasörleri ayıklanıyor'
& (Join-Path $py 'python.exe') -X utf8 (Join-Path $here 'prune_long_paths.py') $Out 150
# the Windows package keeps the tutorials' symlinks as empty files (multi-region/CHT tutorials break): refill them
Write-Host 'Tutorial bağlantıları: boş kalan dosyalar kardeş dosyalardan dolduruluyor'
& (Join-Path $py 'python.exe') -X utf8 (Join-Path $here '..\..\server\tutorialfix.py') (Join-Path $of 'tutorials') | Select-Object -Last 1 | Out-Host
Write-Host ("Hazır — runtime: {0}" -f $Out)
