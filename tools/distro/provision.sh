#!/bin/bash
# myFoam çalışma ortamı — taze bir Ubuntu 24.04 WSL dağıtımının içinde root olarak çalışır.
# build_distro.ps1 tarafından stdin üzerinden çalıştırılır:  wsl -d myFoam-build -u root -- bash -s < provision.sh
#
# Kurulanlar: OpenFOAM v2606 (geliştirme dosyaları + wmake + g++ + tutorial'lar), python3 + numpy (myFoam sunucusu),
#             'foam' kullanıcısı, wsl.conf (varsayılan kullanıcı, Windows PATH'i karıştırılmaz).
# Ortam değişkenleri:
#   OF_PKG=openfoam2606-default   (openfoam2606-dev: tutorial'sız, ~75 MB daha küçük)
#   SLIM=1                        (man sayfaları ve belgeler silinir; paketlerin copyright/lisans dosyaları korunur)
#   MYFOAM_USER=foam
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
OF_PKG="${OF_PKG:-openfoam2606-default}"
SLIM="${SLIM:-1}"
U="${MYFOAM_USER:-foam}"
step() { echo; echo "[myFoam] === $* ==="; }

step "1/7 Ubuntu paketleri güncelleniyor (güvenlik güncellemeleri dahil)"
apt-get update -y
apt-get -y -o Dpkg::Options::=--force-confold upgrade
apt-get install -y --no-install-recommends ca-certificates curl gnupg python3 python3-numpy build-essential \
    less nano procps file

step "2/7 OpenFOAM (ESI) deposu ekleniyor"
if ! grep -rqs "dl.openfoam.com\|packagecloud.io/OpenCFD" /etc/apt/sources.list.d/ 2>/dev/null; then
    curl -fsSL https://dl.openfoam.com/add-debian-repo.sh | bash
fi
apt-get update -y

step "3/7 ${OF_PKG} kuruluyor (birkaç dakika sürebilir)"
apt-get install -y --no-install-recommends "${OF_PKG}"
BASHRC=$(ls -d /usr/lib/openfoam/openfoam2606/etc/bashrc 2>/dev/null || true)
[ -n "$BASHRC" ] || { echo "[myFoam] HATA: OpenFOAM v2606 bashrc bulunamadı"; exit 2; }

step "4/7 '${U}' kullanıcısı"
if ! id -u "$U" >/dev/null 2>&1; then
    useradd -m -s /bin/bash -u 1000 "$U" 2>/dev/null || useradd -m -s /bin/bash "$U"
fi
passwd -d "$U" >/dev/null
usermod -aG sudo "$U"
echo "$U ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/90-myfoam
chmod 440 /etc/sudoers.d/90-myfoam
H=$(getent passwd "$U" | cut -d: -f6)
grep -q "openfoam2606/etc/bashrc" "$H/.bashrc" || echo "source $BASHRC" >> "$H/.bashrc"
mkdir -p "$H/myFoam/cases" "$H/myFoam/src" "$H/.myfoam"
chown -R "$U:$U" "$H/myFoam" "$H/.myfoam"

step "5/7 wsl.conf"
cat > /etc/wsl.conf <<CONF
[user]
default=${U}

[interop]
appendWindowsPath=false

[boot]
systemd=false

[automount]
options="metadata"
CONF

step "6/7 doğrulama"
su - "$U" -c "source $BASHRC && simpleFoam -help >/dev/null && wmake -help >/dev/null && which g++ >/dev/null && python3 -c 'import numpy' && echo '[myFoam] OpenFOAM + derleyici + numpy hazır'"
# derleyicinin gerçekten çalıştığını küçük bir uygulamayla kontrol et
su - "$U" -c "source $BASHRC && rm -rf /tmp/mfcheck && mkdir /tmp/mfcheck && cd /tmp/mfcheck && foamNewApp mfCheck >/dev/null && cd mfCheck && wmake >/dev/null 2>&1 && mfCheck -help >/dev/null && echo '[myFoam] wmake ile örnek uygulama derlendi' ; rm -f \$FOAM_USER_APPBIN/mfCheck; rm -rf /tmp/mfcheck"

step "7/7 temizlik"
apt-get clean
rm -rf /var/lib/apt/lists/* /var/cache/apt/*.bin /tmp/* /root/.cache
if [ "$SLIM" = "1" ]; then
    rm -rf /usr/share/man/* /usr/share/info/* /usr/share/lintian/*
    # belgeleri sil ama her paketin lisans/telif dosyasını (copyright) KORU — yeniden dağıtım için gerekli
    find /usr/share/doc -type f ! -name 'copyright' ! -path '*/openfoam*' -delete 2>/dev/null || true
    find /usr/share/doc -type d -empty -delete 2>/dev/null || true
fi
VER=$(dpkg-query -W -f='${Version}' openfoam2606 2>/dev/null || echo "?")
cat > /etc/myfoam-runtime <<META
name=myFoam runtime
openfoam=v2606 (${VER})
package=${OF_PKG}
user=${U}
built=$(date -u +%Y-%m-%dT%H:%M:%SZ)
META
echo
echo "[myFoam] Çalışma ortamı hazır: OpenFOAM v2606 ${VER}, kullanıcı ${U}"
du -sh / --exclude=/mnt --exclude=/proc --exclude=/sys 2>/dev/null | tail -1 || true
