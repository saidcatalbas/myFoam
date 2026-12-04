"""Remote runs: run a case on a Linux machine or cluster over SSH (optionally through SLURM / PBS) and bring the
results back into the local case.

Transport
    A transport is an argv prefix that runs ONE shell command string on the remote side, exactly like
    `ssh host CMD`. The default one is built from the profile: Windows' own OpenSSH client with BatchMode=yes
    (key-based authentication only; myFoam never stores passwords and never reads private keys - it only passes the
    key file's path to ssh). A profile may set its own prefix ("transport"); the tests use WSL as the "remote":
    ["wsl.exe", "-d", "Ubuntu-24.04", "-e", "bash", "-c"].

Scripts
    Every remote script is written to the stdin of `bash -s` (wrapped in `{ ...; } < /dev/null` so no command can
    eat the rest of the script), never through the quoting of the remote login shell. Every user value that ends up
    in a script is validated and shlex.quote'd; remote paths may start with ~/ (expanded as "$HOME"/'rest').
    Scripts report back with '@@MF key=value' lines and '@@MF name-begin' ... '@@MF name-end' sections, so output
    of login scripts or module systems does not confuse the parser.

Files
    Case files go up and results come back as tar.gz streams over the same channel. Both archives are written and
    read locally with Python's tarfile; the remote side only runs `tar`. Local extraction accepts regular files and
    directories only and rejects absolute names, '..', drive letters and anything that would land outside the case
    (links are skipped).

Remote case layout
    <workdir>/<name>/                 case files (system, constant, 0 ...)
    <workdir>/<name>/myfoam-run.sh    generated run script (also the SLURM / PBS batch script)
    <workdir>/<name>/logs/            log.<app> per step (same names as local runs) + myfoam-run.log
    <workdir>/<name>/.myfoam-remote/  owner marker, pid, state ("running|done|failed|cancelled <epoch> <step> <rc>")
Local job records: <case>/.myfoam/remote.json
"""

from __future__ import annotations

import json
import math
import os
import re
import shlex
import shutil
import subprocess
import tarfile
import threading
import time
import uuid

import foamenv

DEFAULT_BASHRC = "/usr/lib/openfoam/openfoam2606/etc/bashrc"
DEFAULT_WORKDIR = "~/myfoam-runs"
DEFAULT_MPI = "mpirun -np {np}"
SCHEDULERS = ("none", "slurm", "pbs")
STATE_DIR = ".myfoam-remote"
RUN_SCRIPT = "myfoam-run.sh"
RUN_LOG = "logs/myfoam-run.log"
HEREDOC = "MYFOAM_RUN_EOF"
TAR_MARK = b"MYFOAM-TAR-1\n"
CHUNK_MAX = 1_000_000            # bytes of the solver log fetched per status call (residual plot)
ACTIVE = ("submitted", "pending", "running", "unknown")
TERMINAL = ("done", "failed", "cancelled")

EXCLUDE_TOP = {"postProcessing", "logs", "VTK", "dynamicCode", ".myfoam", STATE_DIR, RUN_SCRIPT, "__pycache__", ".git"}


class RemoteError(Exception):
    def __init__(self, msg, hint=None, detail=None):
        super().__init__(msg)
        self.msg = msg
        self.hint = hint
        self.detail = detail

    def __str__(self):
        return self.msg + (f" — {self.hint}" if self.hint else "")


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------
_PNAME = re.compile(r"^\w[\w .-]{0,47}$")
_HOST = re.compile(r"^(?:[A-Za-z0-9_][A-Za-z0-9._-]{0,63}@)?[A-Za-z0-9][A-Za-z0-9.:-]{0,252}$")
_RPATH = re.compile(r"^(?:~|~/[A-Za-z0-9_.+@=,/-]*|/[A-Za-z0-9_.+@=,/-]*)$")
_TOKEN = re.compile(r"^[A-Za-z0-9_.,:+=@-]{1,64}$")
_WALL = re.compile(r"^(?:\d{1,3}-)?\d{1,5}(?::\d{1,2}){0,2}$")
_APP = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_MPI_TOK = re.compile(r"^[A-Za-z0-9_./=:,+@{}%-]+$")
_TIME = re.compile(r"^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$")
_JOBID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\[\]-]{0,127}$")
_RELNAME_RE = re.compile(r"^[A-Za-z0-9_.+-]+(?:/[A-Za-z0-9_.+-]+)*$")


class _RelName:
    """Relative remote name: simple characters, no '.' / '..' components, not an option."""

    @staticmethod
    def match(n):
        return bool(_RELNAME_RE.match(n or "")) and not n.startswith("-") and all(p not in (".", "..") for p in n.split("/"))


_RELNAME = _RelName()


def _no_ctl(s, what):
    if any(c in s for c in ("\x00", "\n", "\r")):
        raise RemoteError(f"{what}: satır sonu / denetim karakteri içeremez")
    return s


def check_remote_path(p, what="uzak yol", allow_empty=False):
    """Remote absolute path or ~/path; no spaces, quotes or '..' (they would need quoting on schedulers too)."""
    p = (p or "").strip()
    if not p:
        if allow_empty:
            return ""
        raise RemoteError(f"{what} boş olamaz")
    if len(p) > 400 or not _RPATH.match(p) or any(x == ".." for x in p.split("/")):
        raise RemoteError(f"Geçersiz {what}: {p!r}",
                          hint="/ veya ~/ ile başlayan, boşluksuz, yalnızca harf, rakam ve . _ - + / içeren bir yol yazın")
    p = re.sub(r"/{2,}", "/", p)
    return p.rstrip("/") if len(p) > 1 else p


def rq(path):
    """Shell-quote a validated remote path; a leading ~ becomes "$HOME" (quoted tilde would not expand)."""
    if path == "~":
        return '"$HOME"'
    if path.startswith("~/"):
        rest = path[2:]
        return '"$HOME"/' + shlex.quote(rest) if rest else '"$HOME"'
    return shlex.quote(path)


def rjoin(base, name):
    return ("" if base == "/" else base.rstrip("/")) + "/" + name


def safe_name(s):
    """Remote folder / job name from a case name: ASCII letters, digits, . _ - only."""
    n = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(s or "")).strip("._-")
    return (n or "case")[:80]


def split_cmdline(s):
    """Split a transport command written on one line: whitespace separated, "double quotes" group, backslashes
    are literal (Windows paths)."""
    out, cur, quoted, any_ = [], [], False, False
    for ch in str(s):
        if ch == '"':
            quoted = not quoted
            any_ = True
        elif ch.isspace() and not quoted:
            if cur or any_:
                out.append("".join(cur))
            cur, any_ = [], False
        else:
            cur.append(ch)
    if quoted:
        raise RemoteError("Bağlantı komutunda kapanmamış tırnak var")
    if cur or any_:
        out.append("".join(cur))
    return out


def _lines(text, what):
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    if "\x00" in text:
        raise RemoteError(f"{what}: geçersiz karakter")
    if len(text) > 8000:
        raise RemoteError(f"{what} çok uzun")
    lines = [ln.rstrip() for ln in text.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    if any(ln.strip() == HEREDOC for ln in lines):
        raise RemoteError(f"{what}: '{HEREDOC}' satırı kullanılamaz")
    return lines


def _int(v, lo, hi, what, default=None):
    if v in (None, ""):
        if default is not None:
            return default
        raise RemoteError(f"{what} gerekli")
    try:
        n = int(str(v).strip())
    except ValueError:
        raise RemoteError(f"{what} bir tamsayı olmalı: {v!r}")
    if not lo <= n <= hi:
        raise RemoteError(f"{what} {lo}–{hi} arasında olmalı")
    return n


def check_mpi_template(t):
    t = (t or "").strip() or DEFAULT_MPI
    try:
        toks = shlex.split(t)
    except ValueError as e:
        raise RemoteError(f"MPI komutu ayrıştırılamadı: {e}")
    if not toks or any(not _MPI_TOK.match(x) for x in toks):
        raise RemoteError(f"MPI komutu yalnızca basit sözcükler içerebilir: {t!r}",
                          hint="ör. 'mpirun -np {np}', 'srun -n {np}', 'mpirun --oversubscribe -np {np}'")
    return " ".join(toks)


def normalize_profile(p):
    """Validated, complete copy of a remote profile (raises RemoteError)."""
    if not isinstance(p, dict):
        raise RemoteError("Profil bir nesne olmalı")
    name = str(p.get("name") or "").strip()
    if not _PNAME.match(name):
        raise RemoteError(f"Geçersiz profil adı: {name!r}", hint="harf/rakamla başlayan, en çok 48 karakter")
    transport = p.get("transport") or []
    if isinstance(transport, str):
        transport = split_cmdline(transport)
    transport = [str(x) for x in transport]
    if len(transport) > 24 or any(not x for x in transport):
        raise RemoteError("Bağlantı komutu geçersiz")
    for x in transport:
        _no_ctl(x, "Bağlantı komutu")
    host = str(p.get("host") or "").strip()
    if host or not transport:
        if not _HOST.match(host):
            raise RemoteError(f"Geçersiz sunucu: {host!r}", hint="kullanıcı@sunucu biçiminde yazın (ör. ali@hpc.ornek.edu.tr)")
    identity = str(p.get("identity") or "").strip()
    if identity:
        _no_ctl(identity, "Anahtar dosyası")
        if identity.startswith("-") or len(identity) > 500:
            raise RemoteError("Geçersiz anahtar dosyası yolu")
        identity = os.path.expanduser(identity)
    sched = str(p.get("scheduler") or "none").lower()
    if sched not in SCHEDULERS:
        raise RemoteError(f"Bilinmeyen zamanlayıcı: {sched}")
    b = p.get("batch") or {}
    batch = {}
    for k in ("partition", "account"):
        v = str(b.get(k) or "").strip()
        if v and not _TOKEN.match(v):
            raise RemoteError(f"Geçersiz {'bölüm/kuyruk' if k == 'partition' else 'hesap'}: {v!r}")
        batch[k] = v
    wt = str(b.get("time") or "").strip()
    if wt and not _WALL.match(wt):
        raise RemoteError(f"Geçersiz süre: {wt!r}", hint="SS:DD:ss, DD:ss ya da G-SS:DD:ss (ör. 02:00:00)")
    batch["time"] = wt
    batch["nodes"] = _int(b.get("nodes"), 1, 10000, "Düğüm sayısı", default=0) if str(b.get("nodes") or "").strip() else 0
    batch["extra"] = "\n".join(_lines(b.get("extra"), "Ek toplu iş satırları"))
    return {
        "name": name,
        "host": host,
        "port": _int(p.get("port"), 1, 65535, "Port", default=22),
        "identity": identity,
        "workdir": check_remote_path(p.get("workdir") or DEFAULT_WORKDIR, "uzak çalışma klasörü"),
        "bashrc": check_remote_path(p.get("bashrc") if p.get("bashrc") is not None else DEFAULT_BASHRC,
                                    "OpenFOAM bashrc yolu", allow_empty=True),
        "scheduler": sched,
        "np": _int(p.get("np"), 1, 100000, "İşlemci sayısı", default=1),
        "mpirun": check_mpi_template(p.get("mpirun")),
        "prelude": "\n".join(_lines(p.get("prelude"), "Ön komutlar")),
        "batch": batch,
        "acceptNewHostKey": bool(p.get("acceptNewHostKey")),
        "connectTimeout": _int(p.get("connectTimeout"), 3, 120, "Bağlantı zaman aşımı", default=15),
        "transport": transport,
    }


# ---------------------------------------------------------------------------
# profiles (~/.myfoam/remote.json)
# ---------------------------------------------------------------------------
_plock = threading.Lock()


def profiles_file():
    return os.path.join(foamenv.CONF_DIR, "remote.json")


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_profiles():
    try:
        with open(profiles_file(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for p in data.get("profiles", []) if isinstance(data, dict) else []:
        try:
            out.append(normalize_profile(p))
        except RemoteError:
            continue
    return out


def get_profile(name):
    for p in load_profiles():
        if p["name"] == name:
            return p
    raise RemoteError(f"Uzak profil bulunamadı: {name}")


def save_profile(p, old_name=None):
    p = normalize_profile(p)
    with _plock:
        profs = [x for x in load_profiles() if x["name"] not in (p["name"], old_name)]
        profs.append(p)
        profs.sort(key=lambda x: x["name"].lower())
        _write_json(profiles_file(), {"profiles": profs})
    return p


def delete_profile(name):
    with _plock:
        profs = load_profiles()
        left = [x for x in profs if x["name"] != name]
        _write_json(profiles_file(), {"profiles": left})
    return len(left) != len(profs)


# ---------------------------------------------------------------------------
# transport
# ---------------------------------------------------------------------------
def ssh_exe():
    if os.name == "nt":
        p = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "OpenSSH", "ssh.exe")
        if os.path.isfile(p):
            return p
    return shutil.which("ssh")


def ssh_argv(prof, ssh=None):
    """`ssh ... -- host` (the remote command string is appended by the caller)."""
    a = [ssh or ssh_exe() or "ssh", "-T", "-x",
         "-o", "BatchMode=yes",                         # never prompt (no passwords / passphrases / host key questions)
         "-o", f"ConnectTimeout={int(prof.get('connectTimeout') or 15)}",
         "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=6",
         "-o", "LogLevel=ERROR"]
    if prof.get("acceptNewHostKey"):
        a += ["-o", "StrictHostKeyChecking=accept-new"]  # first contact only; a CHANGED key is still refused
    a += ["-p", str(int(prof.get("port") or 22))]
    if prof.get("identity"):
        a += ["-i", prof["identity"], "-o", "IdentitiesOnly=yes"]
    a += ["--", prof["host"]]
    return a


def transport_argv(prof):
    if prof.get("transport"):
        return list(prof["transport"])
    if not prof.get("host"):
        raise RemoteError("Sunucu adresi (kullanıcı@sunucu) girilmemiş")
    if not ssh_exe():
        raise RemoteError("ssh istemcisi bulunamadı",
                          hint="Windows: Ayarlar → Sistem → İsteğe bağlı özellikler → OpenSSH İstemcisi")
    return ssh_argv(prof)


def describe(prof):
    """One-line human readable transport."""
    argv = prof.get("transport") or (ssh_argv(prof, "ssh") if prof.get("host") else ["ssh", "?"])
    return " ".join(shlex.quote(x) if not re.match(r"^[\w@%+=:,./\\-]+$", x) else x for x in argv)


def _nowin():
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}


def _popen(argv):
    try:
        return subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **_nowin())
    except OSError as e:
        raise RemoteError(f"Bağlantı komutu başlatılamadı: {argv[0]} ({e})")


def wrap(script):
    """Whole script as one brace group reading /dev/null: bash parses it completely before running it, so no
    command can swallow the rest of the script from stdin."""
    return "{\n" + script.strip("\n") + "\n} < /dev/null\n"


def ssh_hint(err):
    e = (err or "").lower()
    if "permission denied" in e:
        return ("Anahtar kabul edilmedi: anahtar dosyasını ve sunucudaki ~/.ssh/authorized_keys'i denetleyin. "
                "myFoam parola sormaz; yalnızca anahtarla (parolasız ya da ssh-agent'a yüklenmiş) giriş yapılır.")
    if "host key verification failed" in e or "remote host identification has changed" in e:
        return ("Sunucu anahtarı tanınmıyor ya da değişmiş. İlk bağlantı için profilde 'Yeni sunucu anahtarını kabul et'i "
                "açın ya da bir kez terminalden ssh ile bağlanın. Anahtar DEĞİŞTİYSE known_hosts kaydını denetleyin.")
    if "could not resolve" in e or "name or service not known" in e:
        return "Sunucu adı çözülemedi: adresi (ve gerekiyorsa VPN'i) denetleyin."
    if "timed out" in e:
        return "Bağlantı zaman aşımına uğradı: adres, port, VPN ya da güvenlik duvarı."
    if "connection refused" in e:
        return "Bağlantı reddedildi: port yanlış ya da sunucuda SSH çalışmıyor."
    if "identity file" in e and ("no such file" in e or "not accessible" in e):
        return "Anahtar dosyası bulunamadı: profildeki yolu denetleyin."
    if "bash: command not found" in e or "bash: not found" in e:
        return "Uzak makinede bash yok; myFoam uzak tarafta bash ve tar bekler."
    if "is not recognized" in e or "wsl" in e and "not found" in e:
        return "Bağlantı komutu çalıştırılamadı."
    return None


def _conn_failed(rc, out, transport):
    """ssh reports its own failures with 255 (our scripts never exit 255); for a custom transport a failure that
    printed nothing at all on stdout means the command never reached bash."""
    if rc == 255 and not transport:
        return True
    return rc != 0 and not (out or b"").strip()


def remote_exec(prof, script, timeout=90):
    """Run a bash script on the remote side (on stdin of `bash -s`). Returns (rc, stdout bytes, stderr text).
    Raises RemoteError when the connection itself fails."""
    argv = transport_argv(prof) + ["bash -s"]
    p = _popen(argv)
    try:
        out, err = p.communicate(wrap(script).encode("utf-8"), timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        try:
            p.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        raise RemoteError(f"Uzak komut {timeout} s içinde yanıt vermedi", hint="bağlantıyı ve sunucunun yükünü denetleyin")
    errt = err.decode("utf-8", "replace")
    if _conn_failed(p.returncode, out, prof.get("transport")):
        raise RemoteError("Bağlantı kurulamadı", hint=ssh_hint(errt), detail=errt.strip()[-2000:])
    return p.returncode, out, errt


def parse_markers(out):
    """'@@MF key=value' lines -> (vals {key: last value}, multi {key: [values]}, sections {name: bytes})."""
    vals, multi, secs = {}, {}, {}
    cur, buf = None, []
    for line in (out or b"").split(b"\n"):
        if cur is not None:
            if line.rstrip(b"\r") == b"@@MF " + cur.encode() + b"-end":
                secs[cur] = b"\n".join(buf)
                cur, buf = None, []
            else:
                buf.append(line)
            continue
        ln = line.rstrip(b"\r")
        if not ln.startswith(b"@@MF "):
            continue
        body = ln[5:].decode("utf-8", "replace")
        if "=" not in body and body.endswith("-begin"):
            cur, buf = body[:-6], []
            continue
        k, _, v = body.partition("=")
        vals[k] = v
        multi.setdefault(k, []).append(v)
    if cur is not None:
        secs[cur] = b"\n".join(buf)
    return vals, multi, secs


# ---------------------------------------------------------------------------
# connection test
# ---------------------------------------------------------------------------
def test_script(prof):
    L = ['echo "@@MF hello=1"',
         'echo "@@MF host=$(hostname 2>/dev/null || uname -n)"',
         'echo "@@MF user=$(id -un 2>/dev/null)"',
         'echo "@@MF os=$(uname -sr 2>/dev/null)"',
         'echo "@@MF nproc=$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null)"']
    if prof["prelude"]:
        L.append(prof["prelude"])
    if prof["bashrc"]:
        br = rq(prof["bashrc"])
        L.append(f"if [ -f {br} ]; then echo '@@MF bashrc=1'; . {br} > /dev/null 2>&1; else echo '@@MF bashrc=0'; fi")
    L += ['echo "@@MF version=${WM_PROJECT_VERSION:-}"',
          'echo "@@MF foamdir=${WM_PROJECT_DIR:-}"',
          'echo "@@MF solver=$(command -v simpleFoam 2>/dev/null)"',
          'echo "@@MF mpirun=$(command -v mpirun 2>/dev/null)"',
          'echo "@@MF sbatch=$(command -v sbatch 2>/dev/null)"',
          'echo "@@MF qsub=$(command -v qsub 2>/dev/null)"',
          'echo "@@MF tar=$(command -v tar 2>/dev/null)"',
          f"d={rq(prof['workdir'])}",
          'if mkdir -p "$d" 2>/dev/null && [ -w "$d" ]; then echo "@@MF workdir=1"; '
          "echo \"@@MF free=$(df -Pk \"$d\" 2>/dev/null | awk 'NR==2{print $4}')\"; else echo '@@MF workdir=0'; fi"]
    return "\n".join(L)


def test_connection(prof):
    t0 = time.time()
    rc, out, err = remote_exec(prof, test_script(prof), timeout=max(60, prof["connectTimeout"] + 45))
    v, _, _ = parse_markers(out)
    if v.get("hello") != "1":
        raise RemoteError("Uzak komut çalışmadı", hint=ssh_hint(err) or "uzak tarafta bash gerekir",
                          detail=(err or out.decode("utf-8", "replace")).strip()[-2000:])
    warn = []
    if prof["bashrc"] and v.get("bashrc") == "0":
        warn.append(f"OpenFOAM bashrc bulunamadı: {prof['bashrc']}")
    if not v.get("version"):
        warn.append("OpenFOAM ortamı yüklenmedi (WM_PROJECT_VERSION boş): bashrc yolunu ya da ön komutları (module load …) denetleyin.")
    elif v.get("version") != "v2606":
        warn.append(f"Uzak OpenFOAM sürümü {v.get('version')}; myFoam vakaları v2606 için hazırlar.")
    if not v.get("solver") and v.get("version"):
        warn.append("simpleFoam PATH'te değil: OpenFOAM ortamı eksik yüklenmiş olabilir.")
    if prof["scheduler"] == "slurm" and not v.get("sbatch"):
        warn.append("sbatch bulunamadı: SLURM yüklü değil ya da ön komutlarda 'module load slurm' gerekiyor.")
    if prof["scheduler"] == "pbs" and not v.get("qsub"):
        warn.append("qsub bulunamadı: PBS yüklü değil ya da ön komutlarda yüklenmesi gerekiyor.")
    if prof["np"] > 1 and not v.get("mpirun") and prof["mpirun"].split()[0] == "mpirun":
        warn.append("mpirun bulunamadı: paralel çalıştırma için MPI gerekir.")
    if v.get("workdir") != "1":
        warn.append(f"Uzak çalışma klasörü oluşturulamadı ya da yazılamıyor: {prof['workdir']}")
    if not v.get("tar"):
        warn.append("Uzak makinede tar yok: dosya aktarımı için gerekir.")
    try:
        free = int(v.get("free") or 0)
    except ValueError:
        free = 0
    return {"ok": not any(w.startswith(("OpenFOAM ortamı", "Uzak çalışma", "Uzak makinede tar")) for w in warn),
            "host": v.get("host"), "user": v.get("user"), "os": v.get("os"), "nproc": v.get("nproc"),
            "version": v.get("version"), "foamDir": v.get("foamdir"), "solver": v.get("solver"),
            "mpirun": v.get("mpirun"), "sbatch": v.get("sbatch"), "qsub": v.get("qsub"),
            "workdirOk": v.get("workdir") == "1", "freeKB": free, "warnings": warn,
            "seconds": round(time.time() - t0, 2), "transport": describe(prof), "stderr": err.strip()[-1500:]}


# ---------------------------------------------------------------------------
# case files and upload
# ---------------------------------------------------------------------------
def is_time(name):
    return bool(_TIME.match(name))


def _is_link(p):
    return os.path.islink(p) or bool(getattr(os.path, "isjunction", lambda _p: False)(p))


def has_mesh(case):
    """Local mesh present (single region, or every region of a split CHT case)."""
    def ok(d):
        return any(os.path.isfile(os.path.join(d, f)) for f in ("faces", "faces.gz"))
    if ok(os.path.join(case, "constant", "polyMesh")):
        return True
    regs = regions(case)
    return bool(regs) and all(ok(os.path.join(case, "constant", r, "polyMesh")) for r in regs)


def regions(case):
    """Region names from constant/regionProperties (multi-region / CHT cases), else []."""
    p = os.path.join(case, "constant", "regionProperties")
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            txt = re.sub(r"//.*", "", f.read())
    except OSError:
        return []
    m = re.search(r"\bregions\s*\((.*)\)\s*;", txt, re.S)
    if not m:
        return []
    names = re.findall(r"\(([^()]*)\)", m.group(1))
    return [n for grp in names for n in grp.split() if re.match(r"^[A-Za-z_]\w*$", n)]


def upload_files(case, include_mesh=True):
    """[(abs path, archive name)] to send; directories end with '/'. Leaves out results, logs, processor dirs,
    myFoam's own metadata, links and (optionally) constant[/<region>]/polyMesh."""
    case = os.path.abspath(case)
    out = []
    for top in sorted(os.listdir(case)):
        full = os.path.join(case, top)
        if _is_link(full):
            continue
        if top in EXCLUDE_TOP or top.startswith("log.") or top.endswith("~"):
            continue
        if os.path.isdir(full) and (top.startswith("processor") or (is_time(top) and float(top) != 0)):
            continue
        if os.path.isfile(full):
            out.append((full, top))
            continue
        if not os.path.isdir(full):
            continue
        for dp, dns, fns in os.walk(full):
            rel = os.path.relpath(dp, case).replace("\\", "/")
            parts = rel.split("/")
            keep = []
            for d in sorted(dns):
                rp = parts + [d]
                if _is_link(os.path.join(dp, d)):
                    continue
                if not include_mesh and rp[0] == "constant" and rp[-1] == "polyMesh" and len(rp) in (2, 3):
                    continue
                keep.append(d)
            dns[:] = keep
            out.append((dp, rel + "/"))
            for fn in sorted(fns):
                p = os.path.join(dp, fn)
                if fn.endswith("~") or _is_link(p) or not os.path.isfile(p):
                    continue
                out.append((p, rel + "/" + fn))
    return out


def _mode(arc):
    base = arc.rsplit("/", 1)[-1]
    return 0o755 if base.startswith(("Allrun", "Allclean", "Allpre")) or base.endswith(".sh") else 0o644


def write_tar(fileobj, entries):
    """Stream entries as tar.gz; returns (files, bytes). Owner/permissions are normalised (Windows has neither)."""
    nfiles = nbytes = 0
    with tarfile.open(fileobj=fileobj, mode="w|gz", format=tarfile.PAX_FORMAT) as tf:
        for full, arc in entries:
            if arc.endswith("/"):
                ti = tarfile.TarInfo(arc.rstrip("/"))
                ti.type = tarfile.DIRTYPE
                ti.mode = 0o755
                ti.mtime = int(os.path.getmtime(full))
                tf.addfile(ti)
                continue
            with open(full, "rb") as f:
                st = os.fstat(f.fileno())
                ti = tarfile.TarInfo(arc)
                ti.size = st.st_size
                ti.mtime = int(st.st_mtime)
                ti.mode = _mode(arc)
                tf.addfile(ti, f)
            nfiles += 1
            nbytes += st.st_size
    return nfiles, nbytes


def prepare_script(rdir, fresh=True):
    """Create the remote case dir; refuse a non-empty dir that myFoam did not create (so a mistyped name can never
    wipe someone's folder) and a dir whose run is still alive; with fresh=True remove the previous contents."""
    L = [f"d={rq(rdir)}",
         'if [ -e "$d" ] && [ ! -d "$d" ]; then echo "@@MF ready=0"; echo "@@MF why=notdir"; exit 0; fi',
         'mkdir -p "$d" && cd "$d" || { echo "@@MF ready=0"; echo "@@MF why=mkdir"; exit 0; }',
         f'if [ -n "$(ls -A 2>/dev/null)" ] && [ ! -f {STATE_DIR}/owner ]; then echo "@@MF ready=0"; echo "@@MF why=foreign"; exit 0; fi',
         f'if grep -q "^running" {STATE_DIR}/state 2>/dev/null; then p=$(cat {STATE_DIR}/pid 2>/dev/null); '
         'case "$p" in ""|*[!0-9]*) ;; *) if kill -0 "$p" 2>/dev/null; then echo "@@MF ready=0"; echo "@@MF why=busy"; exit 0; fi;; esac; fi']
    if fresh:
        L.append(f"find . -mindepth 1 -maxdepth 1 ! -name {STATE_DIR} -exec rm -rf {{}} +")
        L.append(f"rm -f {STATE_DIR}/state {STATE_DIR}/pid")
    L += [f"mkdir -p {STATE_DIR} && echo myFoam > {STATE_DIR}/owner", 'echo "@@MF ready=1"']
    return "\n".join(L)


_WHY = {
    "notdir": "Uzak yolda klasör değil, bir dosya var.",
    "mkdir": "Uzak klasör oluşturulamadı (izin / disk).",
    "foreign": "Uzak klasör boş değil ve myFoam tarafından oluşturulmamış; üzerine yazılmaz. Başka bir uzak ad seçin.",
    "busy": "Bu uzak klasörde çalışan bir myFoam işi var; önce iptal edin ya da bitmesini bekleyin.",
}


def _pump(stream, sink):
    try:
        while True:
            b = stream.read(65536)
            if not b:
                break
            sink.append(b)
    except (OSError, ValueError):
        pass


def upload(prof, case, rdir, include_mesh=True, fresh=True, out=None):
    out = out or (lambda m: None)
    rdir = check_remote_path(rdir, "uzak vaka klasörü")
    entries = upload_files(case, include_mesh)
    total = sum(os.path.getsize(f) for f, a in entries if not a.endswith("/"))
    nf = sum(1 for _, a in entries if not a.endswith("/"))
    out(f"[uzak] {nf} dosya ({_mb(total)}) → {rdir}{'' if include_mesh else ' (mesh hariç)'}")
    rc, o, err = remote_exec(prof, prepare_script(rdir, fresh), timeout=180)
    v, _, _ = parse_markers(o)
    if v.get("ready") != "1":
        raise RemoteError("Uzak klasör hazırlanamadı: " + _WHY.get(v.get("why", ""), "bilinmeyen hata"),
                          detail=(err or "").strip()[-1500:])
    t0 = time.time()
    p = _popen(transport_argv(prof) + [f"tar -xzf - -C {rq(rdir)} && echo '@@MF extracted=1'"])
    so, se = [], []
    th = [threading.Thread(target=_pump, args=(p.stdout, so), daemon=True),
          threading.Thread(target=_pump, args=(p.stderr, se), daemon=True)]
    for t in th:
        t.start()
    broken = None
    try:
        nfiles, nbytes = write_tar(p.stdin, entries)
    except (OSError, ValueError) as e:      # broken pipe: the remote tar / connection died
        broken = e
        nfiles = nbytes = 0
    finally:
        try:
            p.stdin.close()
        except OSError:
            pass
    rc = p.wait()
    for t in th:
        t.join(10)
    errt = b"".join(se).decode("utf-8", "replace")
    if broken or rc != 0 or b"@@MF extracted=1" not in b"".join(so):
        raise RemoteError("Dosyalar uzak makineye aktarılamadı", hint=ssh_hint(errt), detail=(errt or str(broken or "")).strip()[-2000:])
    dt = time.time() - t0
    out(f"[uzak] yüklendi: {nfiles} dosya, {_mb(nbytes)} ({dt:.1f} s)")
    return {"files": nfiles, "bytes": nbytes, "seconds": round(dt, 2)}


def _mb(n):
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{n / 1024:.0f} kB"


# ---------------------------------------------------------------------------
# run / batch script
# ---------------------------------------------------------------------------
def mesh_steps(case):
    """Steps that build the mesh on the remote side when no mesh is uploaded."""
    has = lambda rel: os.path.isfile(os.path.join(case, "system", rel))  # noqa: E731
    steps = []
    if has("surfaceFeatureExtractDict"):
        steps.append(("surfaceFeatureExtract", ["surfaceFeatureExtract"]))
    if has("blockMeshDict"):
        steps.append(("blockMesh", ["blockMesh"]))
    if has("snappyHexMeshDict"):
        steps.append(("snappyHexMesh", ["snappyHexMesh", "-overwrite"]))
    return steps


def job_name(case_name, sched):
    n = safe_name(case_name)
    n = n if n[0].isalpha() else "mf" + n
    return n[:15] if sched == "pbs" else n[:64]


def _directive_lines(extra, sched):
    pre = "#SBATCH " if sched == "slurm" else "#PBS "
    out = []
    for ln in (extra or "").split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        out.append(ln if ln.startswith("#") else pre + ln)
    return out


def build_run_script(prof, rdir, solver, np_, mesh=(), all_regions=False, name="myfoam", version="myFoam"):
    """The run script (bash; for SLURM / PBS also the batch script). Every step logs to logs/log.<app> like local
    runs and updates .myfoam-remote/state, which status() reads."""
    if not _APP.match(solver or ""):
        raise RemoteError(f"Geçersiz çözücü adı: {solver!r}")
    np_ = _int(np_, 1, 100000, "İşlemci sayısı")
    sch, b = prof["scheduler"], prof["batch"]
    L = ["#!/bin/bash"]
    jn = job_name(name, sch)
    if sch == "slurm":
        L += [f"#SBATCH --job-name={jn}", f"#SBATCH --output={RUN_LOG}", f"#SBATCH --ntasks={np_}"]
        if b.get("nodes"):
            L.append(f"#SBATCH --nodes={b['nodes']}")
        if b.get("partition"):
            L.append(f"#SBATCH --partition={b['partition']}")
        if b.get("time"):
            L.append(f"#SBATCH --time={b['time']}")
        if b.get("account"):
            L.append(f"#SBATCH --account={b['account']}")
    elif sch == "pbs":
        nodes = b.get("nodes") or 1
        L += [f"#PBS -N {jn}", "#PBS -j oe", f"#PBS -o {RUN_LOG}", f"#PBS -l nodes={nodes}:ppn={max(1, math.ceil(np_ / nodes))}"]
        if b.get("time"):
            L.append(f"#PBS -l walltime={b['time']}")
        if b.get("partition"):
            L.append(f"#PBS -q {b['partition']}")
        if b.get("account"):
            L.append(f"#PBS -A {b['account']}")
    if sch != "none":
        L += _directive_lines(b.get("extra"), sch)
    sv = shlex.quote(solver)
    L += [f"# {version}: uzak çalıştırma betiği (her gönderimde yeniden yazılır)",
          f"cd {rq(rdir)} || exit 1",
          f"mkdir -p logs {STATE_DIR}",
          f"echo $$ > {STATE_DIR}/pid",
          f'mf_state() {{ echo "$*" > {STATE_DIR}/state; }}',
          "MF_STEP=setup",
          'mf_state "running $(date +%s) setup"',
          "trap 'mf_state \"cancelled $(date +%s) $MF_STEP 143\"; exit 143' TERM INT"]
    if prof["prelude"]:
        L += ["# ön komutlar (profil)", prof["prelude"]]
    if prof["bashrc"]:
        br = rq(prof["bashrc"])
        L.append(f'if [ -f {br} ]; then . {br} > /dev/null 2>&1; else echo "[myFoam] UYARI: OpenFOAM bashrc bulunamadı: "{br}; fi')
    L += [f"if ! command -v {sv} > /dev/null 2>&1; then",
          f'  echo "[myFoam] HATA: "{sv}" bulunamadı: OpenFOAM ortamı yüklenmedi (bashrc / ön komutlar)"',
          '  mf_state "failed $(date +%s) setup 127"; exit 127',
          "fi",
          f'echo "[myFoam] $(date \'+%F %T\') $(hostname) · OpenFOAM ${{WM_PROJECT_VERSION:-?}} · "{sv}" · np={np_}"',
          "mf_run() {",
          '  MF_STEP=$1; shift',
          '  mf_state "running $(date +%s) $MF_STEP"',
          "  echo \"[myFoam] $(date '+%F %T') $MF_STEP: $*\"",
          '  "$@" > "logs/log.$MF_STEP" 2>&1 < /dev/null',
          "  rc=$?",
          '  if [ $rc -ne 0 ]; then',
          '    echo "[myFoam] $MF_STEP başarısız (çıkış kodu $rc):"; tail -n 25 "logs/log.$MF_STEP"',
          '    mf_state "failed $(date +%s) $MF_STEP $rc"; exit $rc',
          "  fi",
          "}",
          "if [ ! -d 0 ] && [ -d 0.orig ]; then cp -r 0.orig 0; fi"]
    for step, argv in mesh:
        L.append("mf_run " + " ".join(shlex.quote(x) for x in [step] + list(argv)))
    reg = ["-allRegions"] if all_regions else []
    if np_ > 1:
        mpi = [x.replace("{np}", str(np_)) for x in shlex.split(prof["mpirun"])]
        L.append("mf_run decomposePar decomposePar -force" + "".join(" " + x for x in reg))
        L.append(f"mf_run {sv} " + " ".join(shlex.quote(x) for x in mpi + [solver, "-parallel"]))
        L.append("mf_run reconstructPar reconstructPar" + "".join(" " + x for x in reg))
    else:
        L.append(f"mf_run {sv} {sv}")
    L += ['mf_state "done $(date +%s) - 0"', "echo \"[myFoam] $(date '+%F %T') bitti\""]
    text = "\n".join(L) + "\n"
    if any(ln.strip() == HEREDOC for ln in text.split("\n")):
        raise RemoteError(f"Betik '{HEREDOC}' satırı içeremez")
    return text


def submit_script(prof, rdir, run_text):
    if any(ln.strip() == HEREDOC for ln in run_text.split("\n")):
        raise RemoteError(f"Betik '{HEREDOC}' satırı içeremez")
    sch = prof["scheduler"]
    L = []
    if prof["prelude"] and sch != "none":
        L.append(prof["prelude"])           # e.g. `module load slurm`
    L += [f"cd {rq(rdir)} || {{ echo '@@MF error=nodir'; exit 0; }}",
          f"mkdir -p logs {STATE_DIR}",
          f"cat > {RUN_SCRIPT} <<'{HEREDOC}'",
          run_text.rstrip("\n"),
          HEREDOC,
          f"chmod +x {RUN_SCRIPT}",
          f"rm -f {STATE_DIR}/state {STATE_DIR}/pid",
          f": > {RUN_LOG}"]
    if sch == "none":
        # detach from the ssh session (setsid -f where available; old util-linux: setsid in background; else nohup)
        L += ["if setsid -f true > /dev/null 2>&1; then",
              f"  setsid -f bash {RUN_SCRIPT} > {RUN_LOG} 2>&1 < /dev/null",
              "elif command -v setsid > /dev/null 2>&1; then",
              f"  setsid nohup bash {RUN_SCRIPT} > {RUN_LOG} 2>&1 < /dev/null &",
              "else",
              f"  nohup bash {RUN_SCRIPT} > {RUN_LOG} 2>&1 < /dev/null &",
              "fi",
              f"i=0; while [ ! -s {STATE_DIR}/pid ] && [ $i -lt 80 ]; do sleep 0.25; i=$((i+1)); done",
              f'echo "@@MF jobid=$(cat {STATE_DIR}/pid 2>/dev/null)"']
    else:
        cmd = "sbatch" if sch == "slurm" else "qsub"
        L += [f"out=$({cmd} {RUN_SCRIPT} 2>&1 < /dev/null); rc=$?",
              'echo "@@MF submitrc=$rc"',
              "printf '%s\\n' \"$out\" | sed 's/^/@@MF out=/'"]
    return "\n".join(L)


def parse_submit(sched, vals, multi):
    """Job id from the submit script's output, or raise."""
    if vals.get("error") == "nodir":
        raise RemoteError("Uzak vaka klasörü yok: önce yükleyin")
    if sched == "none":
        jid = (vals.get("jobid") or "").strip()
        if not jid.isdigit():
            raise RemoteError("Uzak çalıştırma başlatılamadı (süreç numarası alınamadı)")
        return jid
    outs = "\n".join(multi.get("out", []))
    if vals.get("submitrc") not in ("0", None) and vals.get("submitrc") != "":
        raise RemoteError(f"{'sbatch' if sched == 'slurm' else 'qsub'} işi reddetti", detail=outs[-2000:])
    if sched == "slurm":
        m = re.search(r"Submitted batch job (\d+)", outs)
        if not m:
            raise RemoteError("sbatch çıktısında iş numarası yok", detail=outs[-2000:])
        return m.group(1)
    for ln in multi.get("out", []):
        ln = ln.strip()
        if _JOBID.match(ln) and ln[0].isdigit():
            return ln
    raise RemoteError("qsub çıktısında iş numarası yok", detail=outs[-2000:])


def submit(prof, rdir, run_text):
    rc, o, err = remote_exec(prof, submit_script(prof, rdir, run_text), timeout=120)
    vals, multi, _ = parse_markers(o)
    try:
        return parse_submit(prof["scheduler"], vals, multi)
    except RemoteError as e:
        if not e.detail:
            e.detail = (err or o.decode("utf-8", "replace")).strip()[-2000:]
        raise


# ---------------------------------------------------------------------------
# status / cancel
# ---------------------------------------------------------------------------
def _jid(rec):
    jid = str(rec.get("jobId") or "")
    if not _JOBID.match(jid):
        raise RemoteError(f"Geçersiz uzak iş numarası: {jid!r}")
    return jid


def status_script(prof, rec, offset=0, solver=None):
    sch = rec.get("scheduler") or prof["scheduler"]
    jid = shlex.quote(_jid(rec))
    lg = shlex.quote(f"logs/log.{solver or rec.get('solver')}")
    L = []
    if prof["prelude"] and sch != "none":
        L.append(prof["prelude"])
    L += [f"cd {rq(check_remote_path(rec.get('remoteDir'), 'uzak vaka klasörü'))} 2>/dev/null || {{ echo '@@MF nodir=1'; exit 0; }}",
          f'echo "@@MF state=$(head -c 200 {STATE_DIR}/state 2>/dev/null)"']
    if sch == "none":
        L.append(f'if kill -0 {jid} 2>/dev/null; then echo "@@MF alive=1"; else echo "@@MF alive=0"; fi')
    elif sch == "slurm":
        L += [f's=$(squeue -h -j {jid} -o %T 2>/dev/null | head -n 1); echo "@@MF sched=$s"',
              f'if [ -z "$s" ]; then a=$(sacct -n -X -P -j {jid} -o State 2>/dev/null | head -n 1); echo "@@MF acct=$a"; fi']
    else:
        L += [f"s=$(qstat -f {jid} 2>/dev/null | sed -n 's/^ *job_state = //p' | head -n 1)",
              f"if [ -z \"$s\" ]; then s=$(qstat -x -f {jid} 2>/dev/null | sed -n 's/^ *job_state = //p' | head -n 1); fi",
              f"e=$(qstat -x -f {jid} 2>/dev/null | sed -n 's/^ *Exit_status = //p' | head -n 1)",
              'echo "@@MF sched=$s"', 'echo "@@MF exit=$e"']
    L += ["t=$(ls -1d [0-9]* processor0/[0-9]* 2>/dev/null | sed 's#.*/##' | grep -E '^[0-9.eE+-]+$' | sort -g | tail -n 1)",
          'echo "@@MF time=$t"',
          f"set -f; set -- $(head -c 200 {STATE_DIR}/state 2>/dev/null); set +f; st=${{3:-}}",
          f'case "$st" in ""|-|setup|*[!A-Za-z0-9_.-]*) st={shlex.quote(solver or rec.get("solver") or "")} ;; esac',
          'echo "@@MF tail-begin"', f"tail -n 40 {RUN_LOG} 2>/dev/null", 'echo "@@MF tail-end"',
          'echo "@@MF steptail-begin"', 'if [ -n "$st" ] && [ -f "logs/log.$st" ]; then tail -n 30 "logs/log.$st"; fi',
          'echo "@@MF steptail-end"',
          f'echo "@@MF logsize=$(wc -c < {lg} 2>/dev/null || echo 0)"',
          'echo "@@MF chunk-begin"', f"tail -c +{int(offset) + 1} {lg} 2>/dev/null | head -c {CHUNK_MAX}", "echo",
          'echo "@@MF chunk-end"']
    return "\n".join(L)


def combine_state(sched, state_line="", alive=None, sched_state="", acct="", pbs_exit=""):
    """Common job state from the run script's state file and the scheduler:
    submitted | pending | running | done | failed | cancelled | unknown."""
    st = (state_line or "").split()
    word = st[0] if st else ""
    if word in TERMINAL:
        return word
    if sched == "none":
        if alive:
            return "running"
        return "failed"          # process gone without writing done/failed: killed (OOM, reboot …)
    if sched == "slurm":
        s = (sched_state or "").strip().upper()
        a = (acct or "").strip().upper().split(" ")[0] if acct else ""
        if s in ("PENDING", "CONFIGURING", "REQUEUED", "REQUEUE_HOLD", "REQUEUE_FED", "RESV_DEL_HOLD", "SUSPENDED"):
            return "pending"
        if s:
            return "running"
        if a.startswith("CANCELLED"):
            return "cancelled"
        if a in ("FAILED", "TIMEOUT", "NODE_FAIL", "OUT_OF_MEMORY", "BOOT_FAIL", "DEADLINE", "PREEMPTED", "COMPLETED"):
            return "failed"          # left the queue without the script writing done
        if a in ("PENDING",):
            return "pending"
        if a in ("RUNNING", "COMPLETING"):
            return "running"
        return "unknown"
    s = (sched_state or "").strip().upper()
    if s in ("Q", "H", "W", "T", "S", "U"):
        return "pending"
    if s in ("R", "E", "B"):
        return "running"
    if s in ("F", "X") or pbs_exit not in ("", None):
        return "failed"
    return "unknown"


# residual monitors of remote solver logs: (case key, record id) -> {"off", "pending", "mon"}
_MON = {}
_MON_LOCK = threading.Lock()


def _mon_entry(key, solver, reset=False):
    import logparse
    with _MON_LOCK:
        ent = _MON.get(key)
        if ent is None or reset:
            ent = {"off": 0, "pending": b"", "mon": logparse.LogMonitor(solver)}
            _MON[key] = ent
            if len(_MON) > 64:
                _MON.pop(next(iter(_MON)))
        return ent


def status(prof, case, rec):
    key = (os.path.normcase(os.path.abspath(case)), rec["id"])
    ent = _mon_entry(key, rec.get("solver"))
    rc, o, err = remote_exec(prof, status_script(prof, rec, ent["off"]), timeout=90)
    vals, _, secs = parse_markers(o)
    if vals.get("nodir") == "1":
        return {"state": "missing", "message": "Uzak vaka klasörü bulunamadı (silinmiş olabilir).", "tail": "", "stepTail": ""}
    if "state" not in vals:
        raise RemoteError("Uzak durum okunamadı", detail=(err or o.decode("utf-8", "replace")).strip()[-1500:])
    sch = rec.get("scheduler") or prof["scheduler"]
    state = combine_state(sch, vals.get("state"), vals.get("alive") == "1", vals.get("sched", ""),
                          vals.get("acct", ""), vals.get("exit", ""))
    try:
        logsize = int((vals.get("logsize") or "0").strip() or 0)
    except ValueError:
        logsize = 0
    chunk = secs.get("chunk", b"")
    if logsize < ent["off"]:                     # the log was rewritten (re-submitted): start over
        ent = _mon_entry(key, rec.get("solver"), reset=True)
    else:
        data = ent["pending"] + chunk
        lines = data.split(b"\n")
        ent["pending"] = lines.pop()
        ent["off"] += len(chunk)
        if lines:
            ent["mon"].feed([ln.decode("utf-8", "replace") for ln in lines])
    mon = ent["mon"]
    snap = mon.snapshot(decimate=2000)
    sl = (vals.get("state") or "").split()
    return {"state": state, "stateLine": vals.get("state", ""), "step": sl[2] if len(sl) > 2 and sl[2] != "-" else None,
            "rc": sl[3] if len(sl) > 3 else None, "sched": vals.get("sched") or vals.get("acct") or "",
            "latestTime": vals.get("time") or None,
            "tail": secs.get("tail", b"").decode("utf-8", "replace"),
            "stepTail": secs.get("steptail", b"").decode("utf-8", "replace"),
            "monitor": {"res": snap["res"], "timeValues": snap["timeValues"], "co": snap["co"], "lastTime": snap["lastTime"],
                        "nTimes": snap["nTimes"], "exec": snap["exec"], "fatal": snap["fatal"]},
            "logBytes": logsize}


def cancel_script(prof, rec):
    sch = rec.get("scheduler") or prof["scheduler"]
    jid = _jid(rec)
    q = shlex.quote(jid)
    L = []
    if prof["prelude"] and sch != "none":
        L.append(prof["prelude"])
    L.append(f"cd {rq(check_remote_path(rec.get('remoteDir'), 'uzak vaka klasörü'))} 2>/dev/null || {{ echo '@@MF nodir=1'; exit 0; }}")
    if sch == "none":
        if not jid.isdigit():
            raise RemoteError(f"Geçersiz süreç numarası: {jid!r}")
        # the run script is a session / process group leader (setsid): signal the whole group (mpirun, solver)
        L += [f"kill -TERM -- -{jid} 2>/dev/null || kill -TERM {jid} 2>/dev/null", 'echo "@@MF rc=$?"',
              f"pkill -TERM -P {jid} 2>/dev/null"]
    elif sch == "slurm":
        L += [f"scancel {q}", 'echo "@@MF rc=$?"']
    else:
        L += [f"qdel {q}", 'echo "@@MF rc=$?"']
    L.append(f'if [ ! -s {STATE_DIR}/state ] || grep -q "^running" {STATE_DIR}/state; then '
             f'echo "cancelled $(date +%s) - 143" > {STATE_DIR}/state; fi')
    return "\n".join(L)


def cancel(prof, rec):
    rc, o, err = remote_exec(prof, cancel_script(prof, rec), timeout=90)
    vals, _, _ = parse_markers(o)
    return {"rc": vals.get("rc"), "nodir": vals.get("nodir") == "1", "stderr": err.strip()[-1000:]}


# ---------------------------------------------------------------------------
# download and safe extraction
# ---------------------------------------------------------------------------
def listing_script(rdir):
    return "\n".join([
        f"cd {rq(rdir)} 2>/dev/null || {{ echo '@@MF nodir=1'; exit 0; }}",
        'for f in * .[!.]*; do if [ -d "$f" ] && [ ! -L "$f" ]; then echo "@@MF d=$f"; fi; done',
        'for f in constant/polyMesh constant/*/polyMesh; do if [ -d "$f" ]; then echo "@@MF mesh=$f"; fi; done',
        'for f in processor0/*; do if [ -d "$f" ]; then echo "@@MF pt=${f#processor0/}"; fi; done'])


def select_download(dirs, meshes, times="latest", mesh=False):
    """Remote names to fetch: result time dirs (latest or all, never the initial 0), postProcessing, logs and
    optionally the mesh."""
    tdirs = sorted((d for d in dirs if is_time(d) and float(d) != 0), key=float)
    names = []
    if tdirs:
        names += tdirs if times == "all" else [tdirs[-1]]
    for d in ("postProcessing", "logs"):
        if d in dirs:
            names.append(d)
    if mesh:
        names += [m for m in meshes if re.match(r"^constant(?:/[A-Za-z0-9_.-]+)?/polyMesh$", m)]
    return [n for n in names if _RELNAME.match(n)], tdirs


def download_script(rdir, names):
    if not names or any(not _RELNAME.match(n) for n in names):
        raise RemoteError("İndirilecek geçersiz ad")
    return "\n".join([f"cd {rq(rdir)} || exit 3",
                      "printf 'MYFOAM-TAR-1\\n'",
                      "tar -czf - --exclude=logs/.job.json -- " + " ".join(shlex.quote(n) for n in names)])


class _AfterMark:
    """File-like reader that skips everything up to and including the marker line (login banners, module output)."""

    def __init__(self, raw, mark=TAR_MARK, limit=1 << 20):
        self.raw = raw
        buf = b""
        while True:
            chunk = raw.read1(65536) if hasattr(raw, "read1") else raw.read(65536)
            if not chunk:
                raise RemoteError("Uzak arşiv akışı başlamadı", detail=buf.decode("utf-8", "replace")[-1500:])
            buf += chunk
            i = buf.find(mark)
            if i >= 0:
                self.pre = buf[:i]
                self.buf = buf[i + len(mark):]
                return
            if len(buf) > limit:
                raise RemoteError("Uzak arşiv akışı tanınamadı")

    def read(self, n=-1):
        if self.buf:
            if n is None or n < 0:
                d, self.buf = self.buf + self.raw.read(), b""
                return d
            d, self.buf = self.buf[:n], self.buf[n:]
            return d
        return self.raw.read(n)


_WIN_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d|conin\$|conout\$)(\..*)?$", re.I)


def member_parts(name):
    """Path components of an archive member, or raise RemoteError for anything unsafe."""
    bad = RemoteError(f"Güvensiz arşiv girdisi reddedildi: {name!r}")
    if not name or "\x00" in name or "\\" in name or ":" in name or name.startswith("/"):
        raise bad
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        raise bad
    for p in parts:
        if _WIN_RESERVED.match(p) or p.endswith((" ", ".")) or any(ord(c) < 32 for c in p):
            raise bad
    return parts


def safe_extract(fileobj, dest, allowed=None, out=None, mode="r|gz"):
    """Extract a tar stream into dest: regular files and directories only; links, devices, absolute paths, '..'
    and members outside `allowed` (list of relative prefixes) are refused. Returns statistics."""
    out = out or (lambda m: None)
    dest = os.path.realpath(dest)
    stats = {"files": 0, "dirs": 0, "bytes": 0, "skipped": []}

    def inside(p):
        rp = os.path.realpath(p)
        return rp == dest or rp.startswith(dest.rstrip(os.sep) + os.sep)

    with tarfile.open(fileobj=fileobj, mode=mode) as tf:
        for m in tf:
            parts = member_parts(m.name)
            rel = "/".join(parts)
            if m.issym() or m.islnk():
                stats["skipped"].append(rel + " (bağlantı)")
                continue
            if not (m.isfile() or m.isdir()):
                stats["skipped"].append(rel + " (özel dosya)")
                continue
            if allowed is not None and not any(rel == a or rel.startswith(a + "/") for a in allowed):
                stats["skipped"].append(rel + " (istenmedi)")
                continue
            if parts[-1] == ".job.json" or parts[0] == STATE_DIR:
                continue
            target = os.path.join(dest, *parts)
            if m.isdir():
                if os.path.lexists(target) and (_is_link(target) or not os.path.isdir(target)):
                    raise RemoteError(f"Yerelde klasör yerine başka bir şey var: {rel}")
                os.makedirs(target, exist_ok=True)
                if not inside(target):
                    raise RemoteError(f"Arşiv girdisi vaka dışına çıkıyor: {rel}")
                stats["dirs"] += 1
                continue
            parent = os.path.dirname(target)
            os.makedirs(parent, exist_ok=True)
            if not inside(parent):
                raise RemoteError(f"Arşiv girdisi vaka dışına çıkıyor: {rel}")
            if os.path.lexists(target) and (_is_link(target) or os.path.isdir(target)):
                raise RemoteError(f"Yerelde dosya yerine bağlantı/klasör var: {rel}")
            src = tf.extractfile(m)
            tmp = target + ".mfpart"
            with open(tmp, "wb") as f:
                shutil.copyfileobj(src, f, 1 << 20)
            if len(parts) == 2 and parts[0] == "logs" and parts[1].startswith("log."):
                _rotate_if_different(target, m.size)
            os.replace(tmp, target)
            try:
                os.utime(target, (m.mtime, m.mtime))
            except (OSError, OverflowError):
                pass
            stats["files"] += 1
            stats["bytes"] += m.size
    return stats


def _rotate_if_different(path, size):
    """Keep a local log of the same name (earlier local run) as log.X.1 … like local reruns do."""
    try:
        if os.path.isfile(path) and os.path.getsize(path) != size:
            import jobs
            jobs.rotate_log(path)
    except Exception:  # noqa
        pass


def download(prof, case, rdir, times="latest", mesh=False, out=None):
    out = out or (lambda m: None)
    rdir = check_remote_path(rdir, "uzak vaka klasörü")
    rc, o, err = remote_exec(prof, listing_script(rdir), timeout=90)
    vals, multi, _ = parse_markers(o)
    if vals.get("nodir") == "1":
        raise RemoteError(f"Uzak vaka klasörü bulunamadı: {rdir}")
    dirs = multi.get("d", [])
    names, tdirs = select_download(dirs, multi.get("mesh", []), times, mesh)
    ptimes = [t for t in multi.get("pt", []) if is_time(t) and float(t) != 0]
    if not tdirs and ptimes:
        out("[uzak] UYARI: sonuçlar yalnızca processor* içinde (reconstructPar çalışmamış); birleştirilmiş zaman yok.")
    if not names:
        raise RemoteError("Uzak klasörde indirilecek sonuç yok")
    out(f"[uzak] indiriliyor: {', '.join(names)}")
    t0 = time.time()
    p = _popen(transport_argv(prof) + ["bash -s"])
    se = []
    te = threading.Thread(target=_pump, args=(p.stderr, se), daemon=True)
    te.start()
    try:
        p.stdin.write(wrap(download_script(rdir, names)).encode("utf-8"))
        p.stdin.close()
    except OSError:
        pass
    try:
        stats = safe_extract(_AfterMark(p.stdout), case, allowed=names, out=out)
    except (tarfile.TarError, EOFError) as e:
        p.kill()
        p.wait()
        te.join(5)
        errt = b"".join(se).decode("utf-8", "replace")
        raise RemoteError("İndirilen arşiv bozuk ya da yarım", hint=ssh_hint(errt), detail=(errt or str(e)).strip()[-1500:])
    except RemoteError:
        p.kill()
        p.wait()
        raise
    try:
        p.stdout.read()
    except OSError:
        pass
    rc = p.wait()
    te.join(5)
    errt = b"".join(se).decode("utf-8", "replace")
    if rc != 0:
        raise RemoteError("İndirme tamamlanamadı", hint=ssh_hint(errt), detail=errt.strip()[-1500:])
    dt = time.time() - t0
    for s in stats["skipped"][:20]:
        out(f"[uzak] atlandı: {s}")
    out(f"[uzak] indirildi: {stats['files']} dosya, {_mb(stats['bytes'])} ({dt:.1f} s)")
    stats.update({"names": names, "times": [n for n in names if is_time(n)], "seconds": round(dt, 2)})
    return stats


# ---------------------------------------------------------------------------
# local job records (<case>/.myfoam/remote.json)
# ---------------------------------------------------------------------------
_rlock = threading.Lock()


def records_file(case):
    return os.path.join(case, ".myfoam", "remote.json")


def load_records(case):
    try:
        with open(records_file(case), encoding="utf-8") as f:
            d = json.load(f)
        return [r for r in d.get("jobs", []) if isinstance(r, dict) and r.get("id")]
    except (OSError, ValueError, AttributeError):
        return []


def save_records(case, recs):
    _write_json(records_file(case), {"jobs": recs[-100:]})


def new_record(case, **fields):
    rec = {"id": "r" + time.strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:4], "submitted": time.time(), "state": "submitted"}
    rec.update(fields)
    with _rlock:
        recs = load_records(case)
        recs.append(rec)
        save_records(case, recs)
    return rec


def update_record(case, rid, **fields):
    with _rlock:
        recs = load_records(case)
        for r in recs:
            if r["id"] == rid:
                r.update(fields)
                save_records(case, recs)
                return r
    raise RemoteError(f"Uzak iş kaydı yok: {rid}")


def get_record(case, rid):
    for r in load_records(case):
        if r["id"] == rid:
            return r
    raise RemoteError(f"Uzak iş kaydı yok: {rid}")


def forget_record(case, rid):
    with _rlock:
        recs = load_records(case)
        left = [r for r in recs if r["id"] != rid]
        save_records(case, left)
    with _MON_LOCK:
        _MON.pop((os.path.normcase(os.path.abspath(case)), rid), None)
    return len(left) != len(recs)


def profile_for(rec):
    """Current profile of a record (by name), else the snapshot taken at submit time."""
    try:
        return get_profile(rec.get("profile", ""))
    except RemoteError:
        if rec.get("prof"):
            return normalize_profile(rec["prof"])
        raise
