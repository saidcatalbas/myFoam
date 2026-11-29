#!/bin/bash
# myFoam — boundary-condition source directories only (subset of mkdev.sh), with the same #include
# rewrite as the shipped headers. Used to update an existing runtime without rebuilding all headers.
#   bash mkbc.sh OpenFOAM-v2606.tgz case-renames.txt out.tar
set -e
TGZ="$1"
REN="$2"
OUT="$3"
W="${TMPDIR:-/tmp}/myfoam-bcprep"
rm -rf "$W"
mkdir -p "$W"
cd "$W"
tar xzf "$TGZ" --wildcards '*/src/*'
D="$W/$(ls "$W" | head -1)"
S="$W/stage"
mkdir -p "$S"
(cd "$D" && find src -type f \( -name '*FvPatch*Field*.[CH]' -o -name '*FvPatch*Field*.[ch]xx' -o -name '*PointPatch*Field*.[CH]' -o -name '*PointPatch*Field*.[ch]xx' \) \
    -not -path '*/lnInclude/*' -printf '%h\n' | sort -u) > "$W/dirs"
while read -r d; do
    mkdir -p "$S/$d"
    find "$D/$d" -maxdepth 1 -type f \( -name '*.[CH]' -o -name '*.[ch]xx' \) -exec cp -L {} "$S/$d/" \;
done < "$W/dirs"
echo "dirs: $(wc -l < "$W/dirs"), files: $(find "$S" -type f | wc -l)"
sedscript="$W/rename.sed"
: > "$sedscript"
tr -d '\r' < "$REN" | while read -r old new; do
    o=$(printf '%s' "$old" | sed 's/[.]/\\./g')
    echo "s#^\\([[:space:]]*\\#[[:space:]]*include[[:space:]]*\"\\)$o\"#\\1$new\"#" >> "$sedscript"
done
find "$S" -type f -print0 | xargs -0 sed -i -f "$sedscript"
# case-insensitive duplicates inside one directory would break on Windows
dup=$(find "$S" -type f | while read -r f; do dirname "$f"; done | sort -u | while read -r d; do
    ls "$d" | tr '[:upper:]' '[:lower:]' | sort | uniq -d | sed "s#^#$d/#"; done)
[ -n "$dup" ] && echo "case duplicates: $dup"
tar -C "$S" -cf "$OUT" .
ls -la "$OUT"
rm -rf "$W"
echo DONE
