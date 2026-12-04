"""Opt-in update check and one-file self-update of myFoam.exe.

Nothing in this module runs on its own. The server contacts the release feed ONLY when the user presses
"Güncellemeleri denetle" in Settings (POST /api/update/check) or "İndir ve kur" (POST /api/update/install);
there is no background or scheduled check.

Feed: GitHub's "latest release" JSON of the myFoam repository; MYFOAM_UPDATE_URL overrides it (a mirror, a test
server). Only https URLs are accepted (plain http only for a loopback test server), also after redirects.

Install (Windows, server started by myFoam.exe, which sets MYFOAM_EXE):
  1. the release asset "myFoam.exe" is downloaded to <exe folder>/<exe name>.update.tmp,
  2. its size and SHA-256 are checked against the asset's "size" and "digest" ("sha256:<hex>") fields of the
     release JSON — fail closed: no digest, a wrong digest or a wrong size means no install,
  3. the running exe is renamed to <name>.old.exe (Windows allows renaming a running exe) and the new file takes
     its name; the launcher deletes *.old.exe at its next start,
  4. POST /api/update/restart makes the server exit with RESTART_EXIT_CODE: the launcher then starts the new exe.

Release convention: a release whose runtime changed beyond what the exe's runtime overlay repairs puts the marker
FULL_PACKAGE_MARK (an HTML comment, invisible on GitHub) into its notes; the app then only points to the full
package instead of offering the one-file update.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_URL = "https://api.github.com/repos/saidcatalbas/myFoam/releases/latest"
USER_AGENT = "myFoam-updater"
ASSET_NAME = "myFoam.exe"
FULL_PACKAGE_MARK = "<!-- myfoam:full-package -->"
RESTART_EXIT_CODE = 75
MAX_JSON = 4 << 20          # release JSON
MAX_ASSET = 512 << 20       # the exe is a few MB; anything this big is not ours
MAX_NOTES = 20000
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class UpdateError(Exception):
    """A user-facing failure (Turkish message)."""


# ---------------------------------------------------------------------------
# versions
# ---------------------------------------------------------------------------
_VER = re.compile(r"^\s*[vV]?(\d+(?:\.\d+){0,3})(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?\s*$")


def parse_version(s):
    """'v1.8.0' -> ((1, 8, 0, 0), ''); '1.9.0-rc1' -> ((1, 9, 0, 0), 'rc1'); None if it is not a version."""
    m = _VER.match(str(s or ""))
    if not m:
        return None
    nums = [int(x) for x in m.group(1).split(".")]
    nums += [0] * (4 - len(nums))
    return tuple(nums), (m.group(2) or "")[1:]


def is_newer(latest, current):
    """True if version string `latest` is newer than `current` (a release beats its own pre-releases)."""
    a, b = parse_version(latest), parse_version(current)
    if not a or not b:
        return False
    if a[0] != b[0]:
        return a[0] > b[0]
    return not a[1] and bool(b[1])


# ---------------------------------------------------------------------------
# network (only ever called from a user action)
# ---------------------------------------------------------------------------
def update_url():
    return os.environ.get("MYFOAM_UPDATE_URL", "").strip() or DEFAULT_URL


def check_url(url, what="adres"):
    """Accept https, and plain http only for a loopback host (local test server); raise UpdateError otherwise."""
    try:
        p = urllib.parse.urlsplit(str(url or ""))
        host = (p.hostname or "").lower()
    except ValueError:
        raise UpdateError(f"geçersiz {what}: {url}") from None
    if p.scheme == "https" and host:
        return str(url)
    if p.scheme == "http" and host in _LOOPBACK:
        return str(url)
    raise UpdateError(f"{what} kabul edilmedi (yalnızca https): {url}")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """GitHub redirects asset downloads to its file host: follow, but never to a non-https address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, "yönlendirme adresi")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url, accept, timeout):
    req = urllib.request.Request(check_url(url), headers={"User-Agent": USER_AGENT, "Accept": accept})
    opener = urllib.request.build_opener(_SafeRedirect())   # proxy settings of the system / environment apply
    try:
        return opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        raise UpdateError(f"sunucu HTTP {e.code} döndürdü ({url})") from None
    except UpdateError:
        raise
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError(f"bağlanılamadı: {getattr(e, 'reason', None) or e}") from None


def fetch_release(url=None, timeout=15):
    """The release JSON (dict with tag_name, body, assets …)."""
    url = url or update_url()
    with _open(url, "application/vnd.github+json", timeout) as r:
        raw = r.read(MAX_JSON + 1)
    if len(raw) > MAX_JSON:
        raise UpdateError("sürüm bilgisi beklenenden büyük")
    try:
        rel = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise UpdateError("sürüm bilgisi okunamadı (JSON değil)") from None
    if not isinstance(rel, dict) or not isinstance(rel.get("tag_name"), str) or not rel.get("tag_name"):
        raise UpdateError("sürüm bilgisinde tag_name yok")
    return rel


def parse_digest(d):
    """'sha256:<64 hex>' -> lower-case hex, else None."""
    m = re.fullmatch(r"sha256:([0-9a-fA-F]{64})", str(d or "").strip())
    return m.group(1).lower() if m else None


def pick_asset(rel, name=ASSET_NAME):
    for a in rel.get("assets") or []:
        if isinstance(a, dict) and str(a.get("name") or "").lower() == name.lower():
            return a
    return None


def _https_or_none(u):
    try:
        return check_url(u) if u else None
    except UpdateError:
        return None


def summarize(rel, current):
    """What the UI shows: versions, notes and whether the one-file update is possible."""
    tag = str(rel.get("tag_name") or "")
    notes = str(rel.get("body") or "")
    a = pick_asset(rel)
    asset, problem = None, None
    full = FULL_PACKAGE_MARK in notes
    if a is not None:
        size = a.get("size")
        asset = {"name": a.get("name"), "size": size if isinstance(size, int) else None,
                 "sha256": parse_digest(a.get("digest")), "url": _https_or_none(a.get("browser_download_url"))}
    if full:
        problem = "Bu sürüm yeni bir çalışma ortamı gerektiriyor: tam paketi (zip) indirin."
    elif asset is None:
        problem = "Bu sürümde ayrı bir myFoam.exe dosyası yok: tam paketi (zip) indirin."
    elif not asset["sha256"]:
        problem = "Dosyanın SHA-256 özeti yayımlanmamış; güvenlik için otomatik kurulum yapılmaz."
    elif not asset["size"] or asset["size"] <= 0 or asset["size"] > MAX_ASSET:
        problem = "Dosya boyutu bilinmiyor ya da geçersiz; otomatik kurulum yapılmaz."
    elif not asset["url"]:
        problem = "İndirme adresi https değil; otomatik kurulum yapılmaz."
    if len(notes) > MAX_NOTES:
        notes = notes[:MAX_NOTES] + "\n…"
    notes = notes.replace(FULL_PACKAGE_MARK, "").strip()
    return {
        "current": current, "latest": tag.lstrip("vV"), "tag": tag, "name": str(rel.get("name") or tag),
        "newer": is_newer(tag, current), "prerelease": bool(rel.get("prerelease")),
        "published": rel.get("published_at"), "page": _https_or_none(rel.get("html_url")),
        "notes": notes, "asset": asset, "assetProblem": problem, "fullPackage": full,
    }


def _remove(p):
    try:
        os.remove(p)
    except OSError:
        pass


def download(asset, dest_dir, timeout=60):
    """Download the asset into dest_dir and verify size + SHA-256 (fail closed). Returns the verified temp file."""
    want = parse_digest(asset.get("digest"))
    if not want:
        raise UpdateError("yayında dosyanın SHA-256 özeti yok — güvenlik için kurulum yapılmadı")
    size = asset.get("size")
    if not isinstance(size, int) or not 0 < size <= MAX_ASSET:
        raise UpdateError("yayındaki dosya boyutu geçersiz — kurulum yapılmadı")
    url = check_url(asset.get("browser_download_url"), "indirme adresi")
    tmp = os.path.join(dest_dir, os.path.splitext(ASSET_NAME)[0] + ".update.tmp")
    _remove(tmp)
    h = hashlib.sha256()
    n = 0
    try:
        with _open(url, "application/octet-stream", timeout) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                n += len(chunk)
                if n > size:
                    raise UpdateError("indirilen dosya yayındaki boyuttan büyük — kurulum yapılmadı")
                h.update(chunk)
                f.write(chunk)
        if n != size:
            raise UpdateError(f"indirilen dosyanın boyutu uyuşmuyor ({n} / {size} bayt) — kurulum yapılmadı")
        if h.hexdigest() != want:
            raise UpdateError("SHA-256 özeti uyuşmuyor: dosya bozuk ya da değiştirilmiş — kurulum yapılmadı")
        with open(tmp, "rb") as f:
            if f.read(2) != b"MZ":
                raise UpdateError("indirilen dosya bir Windows programı değil — kurulum yapılmadı")
    except BaseException:
        _remove(tmp)
        raise
    return tmp


def install(new_file, exe):
    """Swap the verified new exe in: exe -> <name>.old.exe, new_file -> exe (rolled back on failure)."""
    d = os.path.dirname(os.path.abspath(exe))
    stem = os.path.splitext(os.path.basename(exe))[0]
    old = os.path.join(d, stem + ".old.exe")
    if os.path.exists(old):
        try:
            os.remove(old)
        except OSError:   # a previous old exe still running: keep it, use another name
            old = os.path.join(d, f"{stem}.old-{int(time.time())}.exe")
    try:
        os.rename(exe, old)
    except OSError as e:
        _remove(new_file)
        raise UpdateError(f"çalışan exe yeniden adlandırılamadı ({e}); yeni myFoam.exe'yi elle indirip değiştirin") from None
    try:
        os.rename(new_file, exe)
    except OSError as e:
        try:
            os.rename(old, exe)
        except OSError:
            pass
        _remove(new_file)
        raise UpdateError(f"yeni exe yerine konamadı ({e}); eski sürüm geri alındı") from None
    return old


# ---------------------------------------------------------------------------
# where are we running from
# ---------------------------------------------------------------------------
def _inside(path, folder):
    p = os.path.normcase(os.path.abspath(path))
    f = os.path.normcase(os.path.abspath(folder)).rstrip("\\/")
    return p == f or p.startswith(f + os.sep)


def overlay_version(runtime=None):
    """Contents of <runtime>/.overlay-version (written by the launcher's runtime overlay), or None."""
    rt = runtime if runtime is not None else os.environ.get("MYFOAM_RUNTIME", "")
    if not rt:
        return None
    try:
        with open(os.path.join(rt, ".overlay-version"), encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def self_update_info(server_dir):
    """Can this server replace the exe it was started from? mode: exe | dev | source."""
    exe = os.environ.get("MYFOAM_EXE", "").strip()
    info = {"mode": "source", "exe": None, "canInstall": False, "canRestart": False,
            "overlay": overlay_version()}
    if not exe:
        info["reason"] = "myFoam.exe ile başlatılmadı (kaynak koddan ya da WSL): yeni sürümü elle kurun."
        return info
    exe = os.path.abspath(exe)
    info["exe"] = exe
    if not os.path.isfile(exe):
        info["reason"] = "myFoam.exe bulunamadı."
        return info
    exe_dir = os.path.dirname(exe)
    if _inside(server_dir, exe_dir):
        info["mode"] = "dev"
        info["reason"] = "Geliştirme modu: uygulama dosyaları exe'nin yanındaki kaynak klasöründen geliyor; git ile güncelleyin."
        return info
    info["mode"] = "exe"
    if not os.access(exe_dir, os.W_OK):
        info["reason"] = "myFoam.exe'nin klasörüne yazılamıyor; yeni myFoam.exe'yi elle indirip değiştirin."
        return info
    info["canInstall"] = True
    info["canRestart"] = bool(os.environ.get("MYFOAM_LAUNCHER_PID"))
    return info
