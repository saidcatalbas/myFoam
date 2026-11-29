#!/bin/bash
# myFoam çalışma ortamı doğrulaması — dağıtımın içinde varsayılan kullanıcıyla çalışır:
#   wsl -d myFoam -- bash -c "tr -d '\r' < /mnt/c/.../tools/distro/verify_runtime.sh | bash -s"
# OpenFOAM ortamı, örnek vaka (blockMesh + icoFoam), wmake ile BC derleme ve myFoam sunucusunun açılışı denetlenir.
# (set -u yok: OpenFOAM bashrc tanımsız değişkenlere dokunur)
BASHRC=/usr/lib/openfoam/openfoam2606/etc/bashrc
ok=0; bad=0
pass() { echo "  ✓ $*"; ok=$((ok+1)); }
fail() { echo "  ✗ $*"; bad=$((bad+1)); }

echo "== kimlik"
echo "  kullanıcı: $(id -un) ($(id -u)), ev: $HOME"
[ "$(id -un)" != "root" ] && pass "varsayılan kullanıcı root değil" || fail "varsayılan kullanıcı root (wsl.conf [user] default çalışmadı)"
cat /etc/myfoam-runtime 2>/dev/null | sed 's/^/  /'
grep -q "appendWindowsPath=false" /etc/wsl.conf && pass "Windows PATH eklenmiyor" || fail "wsl.conf interop ayarı yok"

echo "== OpenFOAM"
# shellcheck disable=SC1090
source "$BASHRC" >/dev/null 2>&1 || true
case "${WM_PROJECT_VERSION:-}" in *2606) true ;; *) false ;; esac && pass "OpenFOAM $WM_PROJECT_VERSION ($WM_OPTIONS)" || fail "bashrc yüklenemedi"
for t in simpleFoam icoFoam blockMesh snappyHexMesh wmake foamNewBC g++ mpirun; do
  command -v "$t" >/dev/null && pass "$t" || fail "$t yok"
done
[ -d "$FOAM_TUTORIALS" ] && pass "tutorial'lar ($(ls "$FOAM_TUTORIALS" | wc -l) grup)" || echo "  · tutorial'lar yok (openfoam2606-dev paketi)"
[ -d "$FOAM_SRC/finiteVolume/lnInclude" ] && pass "kaynak/başlıklar ($FOAM_SRC)" || fail "lnInclude başlıkları yok"
python3 -c "import numpy, sys; print('  ✓ python', sys.version.split()[0], 'numpy', numpy.__version__)" || fail "python3/numpy"

echo "== örnek vaka"
W=$(mktemp -d)
if [ -d "$FOAM_TUTORIALS/incompressible/icoFoam/cavity/cavity" ]; then
  cp -r "$FOAM_TUTORIALS/incompressible/icoFoam/cavity/cavity" "$W/cavity"
  (cd "$W/cavity" && blockMesh > log.blockMesh 2>&1 && icoFoam > log.icoFoam 2>&1) \
    && grep -q "^End" "$W/cavity/log.icoFoam" && pass "cavity: blockMesh + icoFoam bitti ($(ls -d "$W"/cavity/[0-9]* | wc -l) zaman dizini)" \
    || fail "cavity çalışmadı: $(tail -3 "$W/cavity/log.icoFoam" 2>/dev/null)"
fi

echo "== derleyici (wmake)"
(cd "$W" && foamNewBC -f -v mfVerifyBC >/dev/null 2>&1 && cd mfVerifyBC && wmake libso > log.wmake 2>&1)
if [ -f "$FOAM_USER_LIBBIN/libmfVerifyBC.so" ]; then
  pass "foamNewBC + wmake libso → libmfVerifyBC.so"
  (cd "$W" && simpleFoam -lib libmfVerifyBC.so -listVectorBCs 2>/dev/null | grep -qx mfVerifyBC) && pass "OpenFOAM yeni tipi tanıyor (-lib … -listVectorBCs)" || fail "tip keşfi"
  rm -f "$FOAM_USER_LIBBIN/libmfVerifyBC.so"
else
  fail "wmake başarısız: $(tail -5 "$W/mfVerifyBC/log.wmake" 2>/dev/null)"
fi

echo "== myFoam sunucusu"
APP="${MYFOAM_APP:-}"
if [ -n "$APP" ] && [ -f "$APP/server/app.py" ]; then
  python3 "$APP/server/app.py" --port 8791 > "$W/server.log" 2>&1 &
  pid=$!
  for _ in $(seq 1 60); do curl -s -o /dev/null http://127.0.0.1:8791/api/env && break; sleep 0.5; done
  v=$(curl -s http://127.0.0.1:8791/api/env | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['version'], d['serverVersion'], d['numApps'], d['ok'])" 2>/dev/null)
  [ -n "$v" ] && pass "sunucu yanıt verdi: OpenFOAM/myFoam/uygulama/ok = $v" || fail "sunucu açılmadı: $(tail -5 "$W/server.log")"
  kill $pid 2>/dev/null; wait $pid 2>/dev/null
else
  echo "  · MYFOAM_APP verilmedi, sunucu denetimi atlandı"
fi
rm -rf "$W"
echo
echo "SONUÇ: $ok başarılı, $bad başarısız"
[ "$bad" -eq 0 ]
