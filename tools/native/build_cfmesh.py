"""Build cfMesh for the myFoam Windows package with the runtime's own tools (MSYS2 bash/make, mingw64 GCC, wmake,
OpenFOAM v2606 mingw headers and DLLs). No WSL, no network: the source archive is given on the command line.

    py -3 tools/native/build_cfmesh.py --runtime <runtime> --source <OpenFOAM-v2606.tgz | cfMesh archive | folder>
        --out <folder> [--work C:\\mf-work\\cfmesh] [-j N] [--unpinned] [--install] [--skip NAME]...

Steps: check the source hash, extract only cfMesh, prepare it for Windows (header renames from the runtime's
src/case-renames.txt, OpenMP off, build targets in a private work folder), zip that prepared source (the GPL source
shipped with each Release), build, collect the programs and DLLs into <out>\\bin, write <out>\\doc and
<out>\\cfmesh-manifest.txt. tools/build_exe.ps1 -CfMesh <out> puts them into the exe's runtime overlay.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
import tarfile
import zipfile


class BuildError(Exception):
    """A problem the person running the build has to fix (message in Turkish, printed as it is)."""


# ---------------------------------------------------------------------------------------------------------------
# source: extraction and preparation for Windows
# ---------------------------------------------------------------------------------------------------------------
SOURCE_EXT = (".C", ".H", ".h", ".hxx", ".cxx", ".cpp", ".cc")


def _cfmesh_prefix(names):
    """The shallowest folder (POSIX path, "" = archive root) that holds both meshLibrary/ and executables/."""
    lib, exe = set(), set()
    for n in names:
        parts = n.split("/")
        for i, p in enumerate(parts[:-1]):
            if p == "meshLibrary":
                lib.add("/".join(parts[:i]))
            elif p == "executables":
                exe.add("/".join(parts[:i]))
    both = lib & exe
    if not both:
        return None
    return min(both, key=lambda s: (s.count("/") if s else -1, s))


def _check_names(rels):
    """Relative member paths below the cfMesh root: no absolute paths, no '..', no names that differ only by case
    (Windows would write one over the other)."""
    bad = [r for r in rels if r.startswith("/") or re.match(r"^[A-Za-z]:", r) or ".." in r.split("/")]
    if bad:
        raise BuildError("Arşivde cfMesh klasörünün dışına çıkan girdi var: " + ", ".join(sorted(bad)[:10]))
    seen = {}
    clash = []
    for r in rels:
        k = r.rstrip("/").lower()
        if k in seen and seen[k] != r.rstrip("/"):
            clash.append(f"{seen[k]} / {r}")
        seen.setdefault(k, r.rstrip("/"))
    if clash:
        raise BuildError("Kaynakta yalnız harf büyüklüğüyle ayrılan dosyalar var (Windows'ta üst üste yazılır): "
                         + "; ".join(clash[:10]))


def extract_cfmesh(source: str, dest: str) -> str:
    """Extract only cfMesh from an archive (.tgz/.tar.gz/.tar/.zip) or copy it from a folder into <dest>/cfmesh.
    Returns that folder."""
    root = os.path.join(dest, "cfmesh")
    if os.path.isdir(source):
        names = []
        for d, dirs, files in os.walk(source):
            rel = os.path.relpath(d, source).replace("\\", "/")
            rel = "" if rel == "." else rel + "/"
            names += [rel + f for f in files] + [rel + x + "/" for x in dirs]
        prefix = _cfmesh_prefix(names)
        if prefix is None:
            raise BuildError(f"{source}: cfMesh bulunamadı (meshLibrary/ ve executables/ içeren klasör yok)")
        src = os.path.join(source, *prefix.split("/")) if prefix else source
        _check_names([n[len(prefix) + 1:] if prefix else n for n in names if not prefix or n.startswith(prefix + "/")])
        shutil.copytree(src, root)
        return root
    if zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as z:
            names = [n.lstrip("./") if n.startswith("./") else n for n in z.namelist()]
            prefix = _cfmesh_prefix(names)
            if prefix is None:
                raise BuildError(f"{source}: cfMesh bulunamadı (meshLibrary/ ve executables/ içeren klasör yok)")
            sel = [(i, n[len(prefix) + 1:] if prefix else n) for i, n in zip(z.infolist(), names)
                   if (not prefix or n.startswith(prefix + "/")) and (n[len(prefix) + 1:] if prefix else n)]
            _check_names([r for _, r in sel])
            for info, rel in sel:
                target = os.path.join(root, *rel.rstrip("/").split("/"))
                if info.is_dir():
                    os.makedirs(target, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(info) as f, open(target, "wb") as g:
                    shutil.copyfileobj(f, g)
        return root
    try:
        tar = tarfile.open(source)
    except (tarfile.TarError, OSError) as e:
        raise BuildError(f"{source}: arşiv açılamadı ({e})")
    with tar:
        members = tar.getmembers()
        names = [m.name[2:] if m.name.startswith("./") else m.name for m in members]
        prefix = _cfmesh_prefix(names)
        if prefix is None:
            raise BuildError(f"{source}: cfMesh bulunamadı (meshLibrary/ ve executables/ içeren klasör yok)")
        sel = []
        for m, n in zip(members, names):
            if prefix and not n.startswith(prefix + "/"):
                continue
            rel = n[len(prefix) + 1:] if prefix else n
            if rel:
                sel.append((m, rel + ("/" if m.isdir() else "")))
        _check_names([r for _, r in sel])
        out = []
        for m, rel in sel:
            m.name = "cfmesh/" + rel.rstrip("/")
            out.append(m)
        try:
            tar.extractall(dest, members=out, filter="data")
        except tarfile.FilterError as e:
            raise BuildError(f"{source}: güvensiz arşiv girdisi ({e})")
    return root


def load_renames(path: str) -> dict:
    """src/case-renames.txt of the runtime: 'old new' per line (headers renamed because of case-only clashes)."""
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            t = line.split()
            if len(t) == 2:
                out[t[0]] = t[1]
    return out


_INCLUDE = re.compile(r'^([ \t]*#[ \t]*include[ \t]*")([^"\n]+)(")', re.M)


def rewrite_includes(text: str, renames: dict) -> tuple:
    """#include "old" → #include "new" for exact old names (the rule tools/native/mkdev.sh applies to OpenFOAM)."""
    n = 0

    def rep(m):
        nonlocal n
        new = renames.get(m.group(2))
        if new is None:
            return m.group(0)
        n += 1
        return m.group(1) + new + m.group(3)

    return _INCLUDE.sub(rep, text), n


_OPENMP = re.compile(r"(?<!\S)(\$\(COMP_OPENMP\)|\$\(LINK_OPENMP\)|-fopenmp|-DUSE_OMP)(?!\S)")


def strip_openmp(text: str) -> tuple:
    """Drop the OpenMP flags from a Make/options (the runtime has no libgomp; cfMesh builds serial without them)."""
    out, n = _OPENMP.subn("", text)
    return out, n


def redirect_targets(text: str) -> tuple:
    """Make/files: build into FOAM_USER_* (set to a private work folder) instead of the runtime's own bin."""
    n = text.count("$(FOAM_APPBIN)") + text.count("$(FOAM_LIBBIN)")
    return text.replace("$(FOAM_APPBIN)", "$(FOAM_USER_APPBIN)").replace("$(FOAM_LIBBIN)", "$(FOAM_USER_LIBBIN)"), n


_EXE_LIBS = re.compile(r"^(EXE_LIBS[ \t]*\+?=)", re.M)


def add_user_libpath(text: str) -> tuple:
    """Programs link cfMesh's own library from FOAM_USER_LIBBIN: put -L$(FOAM_USER_LIBBIN) first in EXE_LIBS."""
    if "-L$(FOAM_USER_LIBBIN)" in text or not _EXE_LIBS.search(text):
        return text, False
    return _EXE_LIBS.sub(lambda m: m.group(1) + " -L$(FOAM_USER_LIBBIN)", text, count=1), True


def _read(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def _write(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(text)


def prepare_tree(root: str, renames: dict) -> dict:
    """Apply every Windows change to the extracted cfMesh tree in place; returns what changed where (POSIX paths)."""
    ch = {"includes": {}, "openmp": {}, "targets": {}, "libpath": []}
    for d, dirs, files in os.walk(root):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(d, f)
            rel = os.path.relpath(p, root).replace("\\", "/")
            in_make = os.path.basename(d) == "Make"
            if f.endswith(SOURCE_EXT):
                text, n = rewrite_includes(_read(p), renames)
                if n:
                    _write(p, text)
                    ch["includes"][rel] = n
            elif in_make and f == "options":
                text, n = strip_openmp(_read(p))
                text, added = add_user_libpath(text)
                if n or added:
                    _write(p, text)
                if n:
                    ch["openmp"][rel] = n
                if added:
                    ch["libpath"].append(rel)
            elif in_make and f == "files":
                text, n = redirect_targets(_read(p))
                if n:
                    _write(p, text)
                    ch["targets"][rel] = n
    return ch


def changes_text(changes: dict, source_name: str, source_sha: str) -> str:
    """MYFOAM-CHANGES.txt: what this script changed in the cfMesh source (shipped in the source zip)."""
    def block(title, items):
        lines = [title]
        lines += [f"   {k}" + (f": {v}" if v is not None else "") for k, v in items] or ["   (none)"]
        return "\n".join(lines)

    return "\n\n".join([
        "myFoam changes to the cfMesh source (tools/native/build_cfmesh.py, https://github.com/saidcatalbas/myFoam)",
        f"Source: {source_name}\nSHA256: {source_sha}\n"
        "Built for Windows with the OpenFOAM v2606 mingw runtime of the myFoam package (MSYS2 bash/make, mingw-w64 GCC).",
        block("1. #include names. OpenFOAM's Windows build renames the headers whose names differ only by case\n"
              "   (src/case-renames.txt of the runtime); these #include lines were rewritten to the new names:",
              sorted(changes["includes"].items())),
        block("2. OpenMP off (the runtime has no libgomp; cfMesh builds serial). Flags removed from Make/options:",
              [(k, f"{v} flag(s)") for k, v in sorted(changes["openmp"].items())]),
        block("3. Build targets moved to $(FOAM_USER_APPBIN) / $(FOAM_USER_LIBBIN) in Make/files:",
              [(k, None) for k in sorted(changes["targets"])]),
        block("4. -L$(FOAM_USER_LIBBIN) added to EXE_LIBS in Make/options:",
              [(k, None) for k in sorted(changes["libpath"])]),
    ]) + "\n"


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def make_source_zip(root: str, zip_path: str, extra: dict) -> str:
    """Zip the prepared cfMesh tree under cfmesh/ plus `extra` files (name → text) at the top; returns its SHA256.
    Called before the build, so no build output is in it."""
    os.makedirs(os.path.dirname(os.path.abspath(zip_path)), exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
        for name, text in sorted(extra.items()):
            z.writestr(name, text)
        for d, dirs, files in os.walk(root):
            dirs.sort()
            for f in sorted(files):
                p = os.path.join(d, f)
                z.write(p, "cfmesh/" + os.path.relpath(p, root).replace("\\", "/"))
    return _sha256(zip_path)


# ---------------------------------------------------------------------------------------------------------------
# build, collection, manifest, install
# ---------------------------------------------------------------------------------------------------------------
# archive name -> SHA256 of the cfMesh sources this script was checked with (pinned after the first real build)
# official OpenFOAM v2606 source (sourceforge.net/projects/openfoam/files/v2606/, SHA1
# b750bea07b67049fccf811679d4f20671b0b0b00 as in build_runtime.ps1); cfMesh is its plugins/cfmesh folder
KNOWN_SOURCES = {
    "OpenFOAM-v2606.tgz": "2a1310e3ed192cc4c521e1d22dcc176f57bec61160c878dc4348f21d6672294d",
}
SIZE_LIMIT = 50 * 1024 * 1024        # compressed share of cfMesh in myFoam.exe (design: stop and ask above this)
# left out of every package: FMSToVTK.exe (an FMS → VTK converter myFoam does not use) is deleted right after the
# link on the build machine by Kaspersky's heuristic (VHO:Trojan-PSW.Win32.Convagent.gen, a false positive); shipped
# inside myFoam.exe it could get the exe flagged on users' machines
DEFAULT_SKIP = ("FMSToVTK",)
WORK_MARK = ".mf-cfmesh-work"
OUT_MARK = ".mf-cfmesh-out"
HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.normpath(os.path.join(HERE, "..", "..", "server"))


def check_source(path: str, unpinned: bool) -> str:
    """SHA256 of the source; a known name must match its pinned hash, an unknown one needs --unpinned."""
    if not os.path.exists(path):
        raise BuildError(f"Kaynak bulunamadı: {path}")
    if os.path.isdir(path):
        if not unpinned:
            raise BuildError(f"{path} bir klasör: özeti sabitlenemez; --unpinned ile deneme derlemesi yapılabilir")
        return "folder"
    sha = _sha256(path)
    name = os.path.basename(path)
    pinned = KNOWN_SOURCES.get(name)
    if pinned and pinned != sha:
        raise BuildError(f"{name}: SHA256 {sha}, beklenen {pinned} (dosya değişmiş ya da bozuk)")
    if not pinned and not unpinned:
        raise BuildError(f"{name} bilinen bir kaynak değil (SHA256 {sha}). Deneme için --unpinned verin; doğrulandıktan "
                         f"sonra özeti KNOWN_SOURCES'a yazın.")
    return sha


_EXE_LINE = re.compile(r"^EXE[ \t]*=[ \t]*\S*?([^/\s]+)[ \t]*$", re.M)


def expected_programs(root: str) -> list:
    """Program names cfMesh builds: EXE = …/<name> in executables/**/Make/files and utilities/**/Make/files."""
    names = set()
    for top in ("executables", "utilities"):
        for d, dirs, files in os.walk(os.path.join(root, top)):
            if os.path.basename(d) == "Make" and "files" in files:
                for m in _EXE_LINE.finditer(_read(os.path.join(d, "files"))):
                    names.add(m.group(1))
    return sorted(names)


def _foam_root(runtime):
    base = os.path.join(runtime, "openfoam")
    dirs = sorted(d for d in os.listdir(base) if d.startswith("OpenFOAM-v")) if os.path.isdir(base) else []
    if not dirs:
        raise BuildError(f"{runtime}: openfoam\\OpenFOAM-v* klasörü yok (myFoam runtime'ı değil)")
    return os.path.join(base, dirs[-1])


RULES = os.path.join(HERE, "rules", "win64Mingw")   # the wmake rules the runtime overlay ships


def prepare_wmake(runtime: str, work: str) -> str:
    """A copy of the runtime's wmake folder in <work>/wmake with this checkout's win64Mingw rules on top, so cfMesh
    is built with the rules the package ships (they reach users' runtimes through the overlay), whatever state the
    development runtime is in, and without writing to it. Returns the copy."""
    dst = os.path.join(work, "wmake")
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(os.path.join(_foam_root(runtime), "wmake"), dst)
    rules = os.path.join(dst, "rules", "win64Mingw")
    os.makedirs(rules, exist_ok=True)
    for f in os.listdir(RULES):
        shutil.copy2(os.path.join(RULES, f), os.path.join(rules, f))
    return dst


def build_env(runtime: str, work: str, wmake_dir: str = "") -> dict:
    """The native OpenFOAM environment myFoam itself uses (server/foamenv.py), with FOAM_USER_APPBIN/LIBBIN moved
    into the work folder so nothing is written to the runtime or to the user's OpenFOAM folder; with wmake_dir
    (prepare_wmake), WM_DIR and the wmake entry of PATH point to that copy."""
    of = _foam_root(runtime)
    os.environ["MYFOAM_TOOLS"] = os.path.join(runtime, "tools")
    if SERVER not in sys.path:
        sys.path.insert(0, SERVER)
    import foamenv as FE  # noqa: E402  (server module: stdlib only)
    env = FE._win_env(os.path.join(of, "etc", "bashrc"))
    plat = os.path.join(work, "platforms", env["WM_OPTIONS"])
    swap = {os.path.normcase(env["FOAM_USER_APPBIN"]): os.path.join(plat, "bin"),
            os.path.normcase(env["FOAM_USER_LIBBIN"]): os.path.join(plat, "lib")}
    if wmake_dir:
        swap[os.path.normcase(env["WM_DIR"])] = wmake_dir
        env["WM_DIR"] = wmake_dir
    for k in ("PATH", "MYFOAM_MPI_PATH"):
        if env.get(k):
            env[k] = os.pathsep.join(swap.get(os.path.normcase(p), p) for p in env[k].split(os.pathsep))
    env["FOAM_USER_APPBIN"] = os.path.join(plat, "bin")
    env["FOAM_USER_LIBBIN"] = os.path.join(plat, "lib")
    # cfMesh (v2606) targets $(FOAM_MODULE_APPBIN/LIBBIN), which wmake takes from the environment (or
    # FOAM_MODULE_PREFIX) before falling back to FOAM_USER_* above; myfoam-run.sh does not convert them to POSIX
    # paths, so drop them all and let wmake fall back to the work folder
    for k in ("FOAM_MODULE_PREFIX", "FOAM_MODULE_APPBIN", "FOAM_MODULE_LIBBIN", "FOAM_MODULE_MPI_LIBBIN"):
        env.pop(k, None)
    env["WM_PROJECT_USER_DIR"] = work
    env["FOAM_RUN"] = os.path.join(work, "run")
    return env


def run_build(env: dict, root: str, log_path: str, jobs: int) -> int:
    """cfMesh's Allwmake through the runtime's bash (tools/myfoam-run.sh turns the Windows paths into POSIX ones)."""
    bash, runsh = env.get("MYFOAM_BASH"), env.get("MYFOAM_RUNSH")
    if not bash or not os.path.isfile(bash) or not os.path.isfile(runsh or ""):
        raise BuildError("runtime'da tools\\usr\\bin\\bash.exe ya da tools\\myfoam-run.sh yok")
    import subprocess
    env = dict(env, WM_NCOMPPROCS=str(jobs))
    cmd = [bash, runsh.replace("\\", "/"), root.replace("\\", "/") + "/Allwmake", "-j", str(jobs)]
    with open(log_path, "w", encoding="utf-8", errors="replace") as log:
        log.write("$ " + " ".join(cmd) + "\n")
        log.flush()
        return subprocess.run(cmd, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT).returncode


def collect(platform_dir: str, out: str, expected: list, skip: list = (), strip: list = None) -> tuple:
    """Copy the built programs (bin\\*.exe) and DLLs (lib\\*.dll) into <out>\\bin, side by side as the mingw layout
    needs. With strip (a command prefix, e.g. [strip.exe, "--strip-unneeded"]) each file is stripped straight into
    <out>\\bin with -o: the built file is never rewritten in place (a virus scanner holding a fresh exe makes an
    in-place strip lose it); a failing strip leaves the file copied as built. A file that cannot be read any more (a
    virus scanner removed it after the link) is reported and left out. Returns (copied file names, expected
    programs not copied)."""
    if "cartesianMesh" in skip:
        raise BuildError("cartesianMesh dışarıda bırakılamaz: cfMesh bölümü ona dayanır")
    files = []
    for sub, ext in (("bin", ".exe"), ("lib", ".dll")):
        d = os.path.join(platform_dir, sub)
        if os.path.isdir(d):
            files += [os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(ext)
                      and not (ext == ".exe" and f[:-4] in skip)]
    if not any(os.path.basename(f).lower() == "cartesianmesh.exe" for f in files):
        raise BuildError("cartesianMesh derlenmedi (derleme günlüğüne bakın)")
    os.makedirs(os.path.join(out, "bin"), exist_ok=True)
    copied = []
    for f in files:
        name = os.path.basename(f)
        dst = os.path.join(out, "bin", name)
        if strip:
            import subprocess
            r = subprocess.run(list(strip) + ["-o", dst, f], capture_output=True, text=True, errors="replace")
            if r.returncode == 0 and os.path.isfile(dst):
                copied.append(name)
                continue
            if os.path.exists(dst):
                os.remove(dst)
            if os.path.isfile(f):
                print(f"UYARI: strip {name}: {(r.stderr or r.stdout).strip()[:200]} (olduğu gibi kopyalandı)")
        try:
            shutil.copy2(f, dst)
        except OSError as e:
            if name.lower() == "cartesianmesh.exe":
                raise BuildError(f"cartesianMesh.exe okunamıyor ({e}); virüs koruması silmiş olabilir")
            print(f"UYARI: {name} okunamıyor, pakete girmeyecek ({e}); virüs koruması silmiş olabilir")
            continue
        copied.append(name)
    copied.sort()
    have = {n[:-4] for n in copied if n.lower().endswith(".exe")}
    return copied, [p for p in expected if p not in have]


def compressed_size(paths: list) -> int:
    """Bytes the files take deflated (about what they add to myFoam.exe's overlay.zip)."""
    import zlib
    total = 0
    for p in paths:
        c = zlib.compressobj(6)
        with open(p, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                total += len(c.compress(b))
        total += len(c.flush())
    return total


def write_manifest(out: str, info: dict) -> str:
    """<out>\\cfmesh-manifest.txt; the file lines are taken from <out>\\bin as it is now."""
    lines = ["# myFoam cfMesh build (tools/native/build_cfmesh.py)",
             f"foam {info['foam']}", f"wmoptions {info['wmoptions']}",
             f"source {info['source']} sha256 {info['source_sha']}",
             f"srczip {info['srczip']} sha256 {info['srczip_sha']}",
             f"gcc {info['gcc']}", f"built {info['built']}", f"compressed {info['compressed']}"]
    lines += [f"skipped {n} {why}" for n, why in info.get("skipped", [])]
    bdir = os.path.join(out, "bin")
    for f in sorted(os.listdir(bdir)) if os.path.isdir(bdir) else []:
        p = os.path.join(bdir, f)
        lines.append(f"file {_sha256(p)} {os.path.getsize(p)} bin/{f}")
    path = os.path.join(out, "cfmesh-manifest.txt")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return path


def read_manifest(path: str) -> dict:
    m = {"files": {}, "skipped": []}
    with open(path, encoding="utf-8") as f:
        for line in f:
            t = line.split()
            if not t or t[0].startswith("#"):
                continue
            if t[0] == "file" and len(t) == 4:
                m["files"][t[3]] = t[1]
            elif t[0] == "skipped" and len(t) >= 2:
                m["skipped"].append((t[1], " ".join(t[2:])))
            elif len(t) >= 2:
                m[t[0]] = t[1] if len(t) == 2 else t[1:]
    return m


def install(out: str, runtime: str) -> list:
    """Copy <out> into the runtime's OpenFOAM site folder (development / tests). Identical files are skipped; a
    differing file is replaced only if the previously installed manifest lists it (we put it there)."""
    m = read_manifest(os.path.join(out, "cfmesh-manifest.txt"))
    of = _foam_root(runtime)
    site = os.path.join(of, "site", m["foam"])
    site_bin = os.path.join(site, "platforms", m["wmoptions"], "bin")
    doc_dir = os.path.join(site, "cfmesh")
    prev = os.path.join(doc_dir, "cfmesh-manifest.txt")
    ours = set(read_manifest(prev)["files"]) if os.path.isfile(prev) else set()
    plan, foreign = [], []
    for f in sorted(os.listdir(os.path.join(out, "bin"))):
        src, dst = os.path.join(out, "bin", f), os.path.join(site_bin, f)
        if os.path.isfile(dst):
            if _sha256(dst) == _sha256(src):
                continue
            if "bin/" + f not in ours:
                foreign.append(dst)
                continue
        plan.append((src, dst))
    if foreign:
        raise BuildError("Kurulmadı: şu dosyalar başka bir kurulumdan, içerikleri farklı: " + ", ".join(foreign))
    os.makedirs(site_bin, exist_ok=True)
    os.makedirs(doc_dir, exist_ok=True)
    for src, dst in plan:
        shutil.copy2(src, dst)
    docs = [os.path.join(out, "doc", f) for f in sorted(os.listdir(os.path.join(out, "doc")))] \
        if os.path.isdir(os.path.join(out, "doc")) else []
    for src in docs + [os.path.join(out, "cfmesh-manifest.txt")]:
        shutil.copy2(src, os.path.join(doc_dir, os.path.basename(src)))
    return [os.path.basename(d) for _, d in plan]


def kaynak_text(source_name: str, source_sha: str, srczip: str) -> str:
    """KAYNAK.txt (Turkish, next to the programs): licence and where the built source is."""
    return (
        "cfMesh (OpenFOAM v2606 modülü) — GNU GPL v3\n"
        "\n"
        "Bu klasördeki cfMesh programları myFoam için Windows'ta, paketteki OpenFOAM v2606 mingw derlemesi ve\n"
        "mingw-w64 GCC ile derlendi.\n"
        "\n"
        f"Asıl kaynak: {source_name}, SHA256 {source_sha}\n"
        "  (OpenFOAM v2606: https://sourceforge.net/projects/openfoam/files/v2606/)\n"
        f"Derlenen kaynak (myFoam'un Windows değişiklikleriyle): {srczip}, bu myFoam.exe'nin yayımlandığı\n"
        "  GitHub Release'te: https://github.com/saidcatalbas/myFoam/releases\n"
        f"Değişikliklerin listesi: {srczip} içindeki MYFOAM-CHANGES.txt\n"
    )


def _licence_files(root, runtime):
    found = [os.path.join(root, f) for f in sorted(os.listdir(root))
             if os.path.isfile(os.path.join(root, f)) and f.upper().startswith(("COPYING", "LICENSE"))]
    if found:
        return [(p, os.path.basename(p)) for p in found]
    gpl = os.path.join(runtime, "tools", "usr", "share", "licenses", "gcc", "COPYING3")
    if not os.path.isfile(gpl):
        for d, _, files in os.walk(os.path.join(runtime, "tools")):
            if "COPYING3" in files:
                gpl = os.path.join(d, "COPYING3")
                break
    if not os.path.isfile(gpl):
        raise BuildError("cfMesh'in lisans dosyası yok ve runtime'da GPL-3 metni (COPYING3) bulunamadı")
    return [(gpl, "GPL-3.txt")]


def _prepare_work(work):
    if os.path.isdir(work) and os.listdir(work):
        if not os.path.isfile(os.path.join(work, WORK_MARK)):
            raise BuildError(f"{work} boş değil ve bu betiğin çalışma klasörü değil: başka bir klasör verin (--work)")
        shutil.rmtree(work)
    os.makedirs(work, exist_ok=True)
    with open(os.path.join(work, WORK_MARK), "w") as f:
        f.write("build_cfmesh.py work folder: removed and recreated on every run\n")


def _prepare_out(out):
    if os.path.isdir(out) and os.listdir(out):
        if not os.path.isfile(os.path.join(out, "cfmesh-manifest.txt")) and not os.path.isfile(os.path.join(out, OUT_MARK)):
            raise BuildError(f"{out} boş değil ve önceki bir cfMesh çıktısı değil: başka bir klasör verin (--out)")
        for d in ("bin", "doc"):
            shutil.rmtree(os.path.join(out, d), ignore_errors=True)
        for f in os.listdir(out):
            if f == "cfmesh-manifest.txt" or (f.startswith("cfmesh-src-") and f.endswith(".zip")):
                os.remove(os.path.join(out, f))
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, OUT_MARK), "w") as f:
        f.write("build_cfmesh.py output folder\n")


def _gcc_version(runtime):
    import subprocess
    gxx = os.path.join(runtime, "tools", "mingw64", "bin", "g++.exe")
    try:
        r = subprocess.run([gxx, "--version"], capture_output=True, text=True, timeout=60)
        return (r.stdout.splitlines() or ["?"])[0].strip()
    except OSError:
        return "?"


def _args(argv: list):
    import argparse
    ap = argparse.ArgumentParser(description="cfMesh'i myFoam Windows paketi için derler.")
    ap.add_argument("--runtime", required=True, help="myFoam runtime klasörü")
    ap.add_argument("--source", required=True, help="OpenFOAM-v2606.tgz, cfMesh arşivi ya da klasörü")
    ap.add_argument("--out", required=True, help="çıktı klasörü (bin, doc, manifest, kaynak zip'i)")
    ap.add_argument("--work", default=r"C:\mf-work\cfmesh", help="kısa yollu çalışma klasörü (her çalıştırmada silinir)")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--unpinned", action="store_true", help="özeti sabitlenmemiş kaynağı kabul et (ilk deneme)")
    ap.add_argument("--install", action="store_true", help="çıktıyı runtime'ın site klasörüne de kur")
    ap.add_argument("--skip", action="append", default=list(DEFAULT_SKIP),
                    help="pakete girmeyecek program (tekrarlanabilir; " + ", ".join(DEFAULT_SKIP) + " hep dışarıda)")
    return ap.parse_args(argv)


def main(argv: list) -> int:
    import datetime
    a = _args(argv)
    try:
        runtime, out, work = (os.path.abspath(p) for p in (a.runtime, a.out, a.work))
        sha = check_source(a.source, a.unpinned)
        _prepare_work(work)
        foam = os.path.basename(_foam_root(runtime)).split("-", 1)[1]
        print(f"cfMesh kaynağı: {a.source} (SHA256 {sha})")
        root = extract_cfmesh(a.source, os.path.join(work, "src"))
        renames_path = os.path.join(_foam_root(runtime), "src", "case-renames.txt")
        renames = load_renames(renames_path) if os.path.isfile(renames_path) else {}
        ch = prepare_tree(root, renames)
        print("Windows için hazırlandı: {} #include, {} OpenMP, {} hedef, {} kütüphane yolu".format(
            sum(ch["includes"].values()), sum(ch["openmp"].values()), len(ch["targets"]), len(ch["libpath"])))
        _prepare_out(out)
        srczip = f"cfmesh-src-{foam}.zip"
        src_name = os.path.basename(os.path.normpath(a.source))
        kaynak = kaynak_text(src_name, sha, srczip)
        zsha = make_source_zip(root, os.path.join(out, srczip),
                               {"MYFOAM-CHANGES.txt": changes_text(ch, src_name, sha), "KAYNAK.txt": kaynak})
        expected = expected_programs(root)
        env = build_env(runtime, work, prepare_wmake(runtime, work))
        log = os.path.join(work, "log.Allwmake")
        print(f"derleniyor (-j {a.jobs}); günlük: {log}")
        rc = run_build(env, root, log, a.jobs)
        plat = os.path.join(work, "platforms", env["WM_OPTIONS"])
        strip = os.path.join(runtime, "tools", "mingw64", "bin", "strip.exe")
        copied, missing = collect(plat, out, expected, a.skip,
                                  [strip, "--strip-unneeded"] if os.path.isfile(strip) else None)
        if rc != 0:
            print(f"UYARI: Allwmake {rc} ile bitti; derlenmeyenler pakete girmeyecek: {', '.join(missing) or '-'}")
        os.makedirs(os.path.join(out, "doc"), exist_ok=True)
        for p, name in _licence_files(root, runtime):
            shutil.copy2(p, os.path.join(out, "doc", name))
        with open(os.path.join(out, "doc", "KAYNAK.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write(kaynak)
        size = compressed_size([os.path.join(out, "bin", f) for f in copied])
        skipped = [(n, "excluded") for n in expected if n in a.skip] + \
                  [(n, "not built") for n in missing if n not in a.skip]
        write_manifest(out, {"foam": foam, "wmoptions": env["WM_OPTIONS"], "source": src_name, "source_sha": sha,
                             "srczip": srczip, "srczip_sha": zsha, "gcc": _gcc_version(runtime),
                             "built": datetime.date.today().isoformat(), "compressed": size, "skipped": skipped})
        print("toplandı: {} dosya, sıkıştırılmış {:.1f} MB{}".format(
            len(copied), size / 2 ** 20, "; dışarıda: " + ", ".join(f"{n} ({w})" for n, w in skipped) if skipped else ""))
        if size > SIZE_LIMIT:
            print(f"DUR: sıkıştırılmış boyut {size / 2 ** 20:.1f} MB, sınır {SIZE_LIMIT / 2 ** 20:.0f} MB. Çıktı {out} "
                  "klasöründe; pakete eklemeden önce karar verin.")
            return 3
        if a.install:
            done = install(out, runtime)
            print(f"kuruldu: {len(done)} dosya → {runtime}")
        print(f"Hazır: {out}")
        return 0
    except BuildError as e:
        print("HATA:", e)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
