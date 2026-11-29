#!/bin/bash
# myFoam — source directories that Make/options files reference directly (-I$(LIB_SRC)/<dir> without
# lnInclude, e.g. transportModels/incompressible/singlePhaseTransportModel used by simpleFoam), in their
# original layout, with the same case renames + #include rewrite as the shipped headers.
#   bash mkinc.sh OpenFOAM-v2606.tgz case-renames.txt out.tar
set -e
TGZ="$1"
REN="$2"
OUT="$3"
W="${TMPDIR:-/tmp}/myfoam-incprep"
rm -rf "$W"
mkdir -p "$W"
cd "$W"
tar xzf "$TGZ"
D="$W/$(ls "$W" | head -1)"
S="$W/stage"
mkdir -p "$S"
find "$D/src" "$D/applications" -path '*/Make/options' -type f -print0 \
    | xargs -0 grep -ohE '\$\(LIB_SRC\)/[A-Za-z0-9_./-]+' | sed 's#^\$(LIB_SRC)/##; s#/$##' \
    | grep -v 'lnInclude$' | sort -u > "$W/dirs"
n=0
while read -r d; do
    [ -d "$D/src/$d" ] || continue
    mkdir -p "$S/src/$d"
    find "$D/src/$d" -maxdepth 1 -type f \( -name '*.[CHh]' -o -name '*.[ch]xx' -o -name '*.[ch]pp' \) -exec cp -L {} "$S/src/$d/" \;
    n=$((n + 1))
done < "$W/dirs"
echo "dirs: $n, files: $(find "$S" -type f | wc -l)"
# same renames as the lnInclude trees (exact names), then rewrite #include lines
tr -d '\r' < "$REN" > "$W/ren"
while read -r old new; do
    find "$S" -type f -name "$old" | while read -r f; do mv "$f" "$(dirname "$f")/$new"; done
done < "$W/ren"
sedscript="$W/rename.sed"
: > "$sedscript"
while read -r old new; do
    o=$(printf '%s' "$old" | sed 's/[.]/\\./g')
    echo "s#^\\([[:space:]]*\\#[[:space:]]*include[[:space:]]*\"\\)$o\"#\\1$new\"#" >> "$sedscript"
done < "$W/ren"
find "$S" -type f -print0 | xargs -0 -r sed -i -f "$sedscript"
dup=$(find "$S" -type d | while read -r d; do ls -p "$d" | grep -v / | tr '[:upper:]' '[:lower:]' | sort | uniq -d | sed "s#^#$d/#"; done)
[ -n "$dup" ] && echo "case duplicates: $dup"
tar -C "$S" -cf "$OUT" .
ls -la "$OUT"
rm -rf "$W"
echo DONE
