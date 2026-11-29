@echo off
rem myFoam (native Windows): OpenFOAM calls "wmake -s libso <dir>" through cmd.exe for coded
rem boundary conditions / function objects (dynamicCode). Forward it to the bundled bash + wmake.
setlocal
set "MF_WMAKE=%WM_DIR:\=/%/wmake"
"%~dp0..\usr\bin\bash.exe" "%~dp0..\myfoam-run.sh" "%MF_WMAKE%" %*
