#!/usr/bin/bash
# myFoam (native Windows): run an OpenFOAM shell script (wmake, wclean, foamNewBC …) with the bundled
# MSYS2 bash + mingw64 GCC. myFoam passes Windows paths (C:\…) in WM_*/FOAM_* — make/wmake need POSIX paths.
#   bash myfoam-run.sh <script> [args…]
for v in WM_PROJECT_DIR WM_DIR WM_THIRD_PARTY_DIR WM_PROJECT_USER_DIR \
         FOAM_ETC FOAM_APPBIN FOAM_LIBBIN FOAM_SRC FOAM_APP FOAM_SOLVERS FOAM_UTILITIES FOAM_TUTORIALS \
         FOAM_USER_APPBIN FOAM_USER_LIBBIN FOAM_SITE_APPBIN FOAM_SITE_LIBBIN FOAM_RUN FOAM_CASE HOME; do
    val="${!v}"
    if [ -n "$val" ]; then
        export "$v=$(cygpath -u "$val")"
    fi
done
export PATH="/mingw64/bin:/usr/bin:$PATH"
if [ -n "$TEMP" ]; then
    TMPDIR="$(cygpath -u "$TEMP")"
    export TMPDIR
fi
export WM_SHELL=bash WM_NCOMPPROCS="${WM_NCOMPPROCS:-$(nproc 2>/dev/null || echo 2)}"
# scripts locate their own directory from $0 ("${0%/*}") → give them a POSIX path
script="$(cygpath -u "$1")"
shift
exec bash "$script" "$@"
