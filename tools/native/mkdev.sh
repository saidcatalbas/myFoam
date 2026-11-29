#!/bin/bash
# myFoam — prepares the OpenFOAM development files for the native Windows runtime (run on Linux/WSL):
#   headers (every src/**/lnInclude, as real files), wmake, solver/utility sources, codeTemplates.
#
# Windows file names are case-insensitive. OpenFOAM has ~130 header/template pairs that differ only by
# case (Vector.H / vector.H, Cloud.H / cloud.H, fvcDDt.H / fvcDdt.H …). In every pair the name that is
# #included most often keeps its name; the others get a "_" suffix (Vector.H → Vector_.H) and all
# #include lines in the shipped files are rewritten. The mapping is written to case-renames.txt.
#
#   bash mkdev.sh OpenFOAM-v2606.tgz out.tar
set -e
TGZ="$1"
OUT="$2"
W="${TMPDIR:-/tmp}/myfoam-devprep"
rm -rf "$W"
mkdir -p "$W"
cd "$W"
tar xzf "$TGZ"
D="$W/$(ls "$W" | head -1)"
echo "source: $D ($(cat "$D/META-INFO/build-info" 2>/dev/null | tr '\n' ' '))"
export WM_PROJECT_DIR="$D" WM_DIR="$D/wmake" PATH="$D/wmake:$PATH"
(cd "$D/src" && "$D/wmake/wmakeLnIncludeAll" . > /dev/null 2>&1 || true)
echo "lnInclude dirs: $(find "$D/src" -type d -name lnInclude | wc -l)"

S="$W/stage"
mkdir -p "$S"
# real copies of the lnInclude trees (+ sources, templates, wmake)
(cd "$D" && find src -type d -name lnInclude) | while read -r d; do
    mkdir -p "$S/$d"
    cp -rL "$D/$d/." "$S/$d/"
done
# boundary-condition source directories in their original layout: lnInclude holds headers and template
# sources only, cloning a BC ("Var olan sınır koşulunu klonla") needs its compiled .C as well
(cd "$D" && find src -type f \( -name '*FvPatch*Field*.[CH]' -o -name '*FvPatch*Field*.[ch]xx' -o -name '*PointPatch*Field*.[CH]' -o -name '*PointPatch*Field*.[ch]xx' \) \
    -not -path '*/lnInclude/*' -printf '%h\n' | sort -u) | while read -r d; do
    mkdir -p "$S/$d"
    find "$D/$d" -maxdepth 1 -type f \( -name '*.[CH]' -o -name '*.[ch]xx' \) -exec cp -L {} "$S/$d/" \;
done
# directories that Make/options files name directly (-I$(LIB_SRC)/<dir> without lnInclude, e.g.
# transportModels/incompressible/singlePhaseTransportModel for simpleFoam) — needed to clone solvers
find "$D/src" "$D/applications" -path '*/Make/options' -type f -print0 \
    | xargs -0 grep -ohE '\$\(LIB_SRC\)/[A-Za-z0-9_./-]+' | sed 's#^\$(LIB_SRC)/##; s#/$##' \
    | grep -v 'lnInclude$' | sort -u | while read -r d; do
    [ -d "$D/src/$d" ] || continue
    mkdir -p "$S/src/$d"
    find "$D/src/$d" -maxdepth 1 -type f \( -name '*.[CHh]' -o -name '*.[ch]xx' -o -name '*.[ch]pp' \) -exec cp -L {} "$S/src/$d/" \;
done
# module Make/files + Make/options (myFoam reads them to clone boundary conditions with the right -I/-l)
(cd "$D" && find src -path '*/Make/*' -type f \( -name files -o -name options \)) | while read -r f; do
    mkdir -p "$S/$(dirname "$f")"
    cp "$D/$f" "$S/$f"
done
mkdir -p "$S/applications" "$S/etc"
# -L: Windows tar cannot create symlinks (solidRegionDiffNo.*, wmake/wmakeCheckPwd, wclean-*, Clang/openmp)
cp -rL "$D/wmake" "$S/"
cp -rL "$D/applications/solvers" "$D/applications/utilities" "$S/applications/"
cp -rL "$D/etc/codeTemplates" "$S/etc/"

# --- case-insensitive collisions inside the shipped headers
find "$S/src" -path '*/lnInclude/*' -type f -printf '%f\n' | sort -u > "$W/names"
tr '[:upper:]' '[:lower:]' < "$W/names" | sort | uniq -d > "$W/dups"
grep -rhoE '#[[:space:]]*include[[:space:]]*"[^"]+"' "$D/src" "$D/applications" 2>/dev/null \
    | sed -E 's/.*"([^"]+)"/\1/; s#.*/##' | sort | uniq -c | awk '{print $2" "$1}' > "$W/counts"
: > "$W/renames"
: > "$W/unions"
while read -r low; do
    best=""
    bestn=-1
    names=$(grep -i -x -F "$low" "$W/names")
    for n in $names; do
        c=$(awk -v n="$n" '$1==n {print $2}' "$W/counts")
        c=${c:-0}
        if [ "$c" -gt "$bestn" ]; then best="$n"; bestn="$c"; fi
    done
    k=0
    members=""
    for n in $names; do
        new="${n%.*}_$k.${n##*.}"           # distinct even when compared case-insensitively
        echo "$n $new" >> "$W/renames"
        members="$members $new"
        k=$((k + 1))
    done
    # headers: a small "union" header under the common name includes every variant, so code written
    # with either spelling (#include "Vector.H" / "vector.H") still compiles. Template sources (.C) are
    # only included by their own headers (rewritten below), so they need no union.
    case "$best" in
        (*.H) echo "$best$members" >> "$W/unions" ;;
    esac
done < "$W/dups"
echo "renamed: $(wc -l < "$W/renames"), union headers: $(wc -l < "$W/unions")"

# rename the files …
while read -r old new; do
    find "$S/src" -type f -name "$old" | while read -r f; do
        mv "$f" "$(dirname "$f")/$new"
    done
done < "$W/renames"
# … union headers next to the renamed variants (one per lnInclude dir that holds any of them)
while read -r name members; do
    for m in $members; do
        find "$S/src" -path '*/lnInclude/*' -type f -name "$m" -printf '%h\n'
    done | sort -u | while read -r dir; do
        {
            echo "// myFoam: '$name' — case-insensitive union of:$members"
            echo "// (Windows cannot hold files whose names differ only by case; see case-renames.txt)"
            for m in $members; do
                echo "#if __has_include(\"$m\")"
                echo "#include \"$m\""
                echo "#endif"
            done
        } > "$dir/$name.union"
    done
done < "$W/unions"
# a union file may exist in several dirs; give each its final name now that the variants are renamed
find "$S/src" -path '*/lnInclude/*' -type f -name '*.union' | while read -r f; do mv "$f" "${f%.union}"; done
# … and rewrite #include "old" → #include "new" (exact case) everywhere in the stage
sedscript="$W/rename.sed"
: > "$sedscript"
while read -r old new; do
    o=$(printf '%s' "$old" | sed 's/[.]/\\./g')
    echo "s#^\\([[:space:]]*\\#[[:space:]]*include[[:space:]]*\"\\)$o\"#\\1$new\"#" >> "$sedscript"
done < "$W/renames"
find "$S/src" "$S/applications" "$S/etc" -type f \( -name '*.H' -o -name '*.C' -o -name '*.h' -o -name '*.hxx' \
    -o -name '*.cxx' -o -name '*.cc' -o -name '*.cpp' -o -name '*Template*' -o -name 'files' -o -name 'options' \) \
    -print0 | xargs -0 sed -i -f "$sedscript"
cp "$W/renames" "$S/case-renames.txt"
# sanity: no case-insensitive duplicates left in any single lnInclude dir
left=$(find "$S/src" -path '*/lnInclude/*' -type f -printf '%f\n' | tr '[:upper:]' '[:lower:]' | sort | uniq -d | wc -l)
echo "remaining collisions: $left"

tar -C "$S" -cf "$OUT" .
ls -la "$OUT"
rm -rf "$W"
echo DONE
