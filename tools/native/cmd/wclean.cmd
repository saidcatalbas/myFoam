@echo off
rem myFoam (native Windows): forward wclean to the bundled bash.
setlocal
set "MF_WCLEAN=%WM_DIR:\=/%/wclean"
"%~dp0..\usr\bin\bash.exe" "%~dp0..\myfoam-run.sh" "%MF_WCLEAN%" %*
