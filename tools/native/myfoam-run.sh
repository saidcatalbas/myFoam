#!/usr/bin/bash
# myFoam (native Windows): run an OpenFOAM shell script (wmake, wclean, foamNewBC …) with the bundled
# MSYS2 bash + mingw64 GCC. myFoam passes Windows paths (C:\…) in WM_*/FOAM_* — make/wmake need POSIX paths.
#   bash myfoam-run.sh <script> [args…]
for v in WM_PROJECT_DIR WM_DIR WM_THIRD_PARTY_DIR WM_PROJECT_USER_DIR \
         FOAM_ETC FOAM_APPBIN FOAM_LIBBIN FOAM_SRC FOAM_APP FOAM_SOLVERS FOAM_UTILITIES FOAM_TUTORIALS \
         FOAM_USER_APPBIN FOAM_USER_LIBBIN FOAM_SITE_APPBIN FOAM_SITE_LIBBIN FOAM_RUN FOAM_CASE HOME \
         MYFOAM_PYTHON MYFOAM_SERVER; do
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
# The Windows OpenFOAM utilities print CRLF: in tutorial scripts "for region in $(foamListRegions)" would yield
# "heater\r" (an invalid region name for changeDictionary -region). Exported wrappers drop the CR; the exit status
# stays the utility's own.
for _app in foamListRegions foamDictionary foamListTimes foamHasLibrary; do
    eval "$_app() { command $_app \"\$@\" | tr -d '\\r'; return \${PIPESTATUS[0]}; }"
    export -f "$_app"
done
unset _app
# Native OpenFOAM corrupts its heap on the second regex used in one process: a tutorial changeDictionaryDict with
# ".*" in several fields crashes changeDictionary. myFoam writes a copy with the regex patch keys expanded to the
# region's patch names (server/tutorialfix.py) and passes it with -dict.
if [ -n "$MYFOAM_PYTHON" ] && [ -f "$MYFOAM_SERVER/tutorialfix.py" ]; then
    changeDictionary() {
        local d
        d="$("$MYFOAM_PYTHON" -X utf8 "$MYFOAM_SERVER/tutorialfix.py" --expand-changedict "$(cygpath -w "$PWD")" "$@" | tr -d '\r')"
        if [ -n "$d" ]; then command changeDictionary "$@" -dict "$d"; else command changeDictionary "$@"; fi
    }
    export -f changeDictionary
fi
# scripts locate their own directory from $0 ("${0%/*}") → give them a POSIX path
script="$(cygpath -u "$1")"
shift
exec bash "$script" "$@"
