@echo off
rem Dev: start the server from this checkout with the native Windows runtime of a release folder.
rem   tools\dev-native.cmd [port] [runtime-dir]
rem Without runtime-dir the newest %USERPROFILE%\myFoam-dagitim\myFoam-*\runtime is used.
setlocal
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8643"
set "RT=%~2"
if "%RT%"=="" for /d %%D in ("%USERPROFILE%\myFoam-dagitim\myFoam-*") do if exist "%%D\runtime\python\python.exe" set "RT=%%D\runtime"
if "%RT%"=="" (echo runtime bulunamadi & exit /b 1)
for /d %%D in ("%RT%\openfoam\OpenFOAM-v*") do set "MYFOAM_OPENFOAM=%%D"
set "MYFOAM_MSMPI=%RT%\msmpi"
set "MYFOAM_TOOLS=%RT%\tools"
set "PYTHONUTF8=1"
cd /d "%~dp0.."
"%RT%\python\python.exe" -X utf8 -u server\app.py --port %PORT%
