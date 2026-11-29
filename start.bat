@echo off
setlocal
rem myFoam baslatici: WSL icinde sunucuyu baslatir ve tarayiciyi acar.
rem Kullanim: start.bat [dagitim] [port]
set DISTRO=%1
if "%DISTRO%"=="" set DISTRO=Ubuntu-24.04
set PORT=%2
if "%PORT%"=="" set PORT=8642

set "HERE=%~dp0"
for /f "usebackq delims=" %%i in (`wsl -d %DISTRO% -- wslpath -a "%HERE%server/app.py"`) do set "APP=%%i"

echo myFoam baslatiliyor (WSL: %DISTRO%, port: %PORT%)...
wsl -d %DISTRO% -- bash -c "pkill -f 'server/app.py --port %PORT%' 2>/dev/null; true"
start "myFoam sunucu" /min wsl -d %DISTRO% -- python3 "%APP%" --port %PORT%

rem sunucunun hazir olmasini bekle (en fazla ~20 s)
set /a N=0
:wait
timeout /t 1 /nobreak >nul
powershell -NoProfile -Command "try { (Invoke-WebRequest -UseBasicParsing http://localhost:%PORT%/api/env -TimeoutSec 2) | Out-Null; exit 0 } catch { exit 1 }"
if %errorlevel%==0 goto ready
set /a N+=1
if %N% lss 20 goto wait
echo Sunucu baslamadi. "myFoam sunucu" penceresindeki hatayi kontrol edin.
pause
exit /b 1

:ready
start "" http://localhost:%PORT%
echo Arayuz acildi: http://localhost:%PORT%
echo Sunucuyu durdurmak icin "myFoam sunucu" penceresini kapatin.
endlocal
