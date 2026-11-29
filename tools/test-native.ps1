[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$Sandbox = '',      # isolated home (cases, ~/.myfoam, testcases) so parallel runs never collide
    [int]$Port = 0,             # MYFOAM_TEST_PORT for tests that start their own server
    [int]$Tail = 8,             # lines of output shown per test
    [switch]$Serve,             # start a dev server (port = -Port, default 8643) instead of running tests
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Tests
)
# Developer helper: run myFoam tests (or a dev server) natively with the release runtime.
#   powershell -File tools\test-native.ps1 -Sandbox C:\Users\me\mf-sb\a1 -Port 8811 tests\test_meshops.py "tests\test_api_smoke.py"
#   powershell -File tools\test-native.ps1 -Sandbox C:\Users\me\mf-sb\a1 -Port 8651 -Serve
# A sandbox gets its own USERPROFILE: ~/myFoam/cases, ~/myFoam/testcases (made on first use) and a copy of the
# demo case "kure" (needed by test_meshops / test_bccheck).
$ErrorActionPreference = 'Continue'
$realHome = $env:USERPROFILE
$rel = Get-ChildItem "$realHome\myFoam-dagitim" -Directory -Filter 'myFoam-*' |
    Where-Object { Test-Path (Join-Path $_.FullName 'runtime\python\python.exe') } | Sort-Object Name | Select-Object -Last 1
if (-not $rel) { Write-Error 'runtime bulunamadi'; exit 1 }
$rt = Join-Path $rel.FullName 'runtime'
$env:MYFOAM_OPENFOAM = (Get-ChildItem "$rt\openfoam" -Directory -Filter 'OpenFOAM-v*' | Select-Object -First 1).FullName
$env:MYFOAM_MSMPI = "$rt\msmpi"
$env:MYFOAM_TOOLS = "$rt\tools"
$env:PYTHONUTF8 = '1'
$py = "$rt\python\python.exe"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if ($Sandbox) {
    New-Item -ItemType Directory -Force -Path "$Sandbox\myFoam\cases" | Out-Null
    $env:USERPROFILE = $Sandbox
    $env:HOME = $Sandbox
    $kure = "$realHome\myFoam\cases\kure"
    if ((Test-Path $kure) -and -not (Test-Path "$Sandbox\myFoam\cases\kure")) {
        Copy-Item -Recurse $kure "$Sandbox\myFoam\cases\kure"
    }
    if (-not $Serve -and -not (Test-Path "$Sandbox\myFoam\testcases\pitzDaily")) {
        & $py -X utf8 tests\make_testcases.py *> "$Sandbox\make_testcases.log"
        "(sandbox testcases created, rc=$LASTEXITCODE)"
    }
}
if ($Port) { $env:MYFOAM_TEST_PORT = "$Port" }

if ($Serve) {
    $p = if ($Port) { $Port } else { 8643 }
    & $py -X utf8 -u server\app.py --port $p
    exit $LASTEXITCODE
}

$fail = 0
foreach ($t in $Tests) {
    $parts = $t -split ' '
    $t0 = Get-Date
    if ($parts[0] -like '*.mjs') { $out = & node @parts 2>&1 | Out-String }
    else { $out = & $py -X utf8 @parts 2>&1 | Out-String }
    $rc = $LASTEXITCODE
    if ($rc -ne 0) { $fail++ }
    "=== $t  rc=$rc  ({0:N0} s)" -f ((Get-Date) - $t0).TotalSeconds
    ($out -split "`n" | Select-Object -Last $Tail) -join "`n"
}
exit $fail
