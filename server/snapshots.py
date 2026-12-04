"""Case history: snapshots of a case's set-up (Geçmiş panel).

A snapshot is a copy of the set-up files of a case at one moment:
  system/, constant/ (without polyMesh, triSurface and extendedFeatureEdgeMesh unless include_mesh),
  0/ and 0.orig/ (without mesh-generated info fields such as cellLevel unless include_mesh) and .myfoam/*.json.
It lives in <case>/.myfoam/snapshots/<YYYYmmdd-HHMMSS-mmm>_<slug>/ as files/<rel> + manifest.json
(label, time, reason, auto, files: {rel: {sha1, size}}). Files identical to the previous snapshot are hard links
(no extra disk space); snapshots are never written after creation, restore always copies out of them.

  create()   labelled snapshot            auto()     before a risky operation (debounced, never raises)
  listing()  newest first (+ differences to the current state)
  diff() / file_diff()   snapshot vs current or snapshot vs snapshot (per file + unified text diff)
  restore()  all files or some files; first takes an automatic snapshot of the current state
  delete() / update() / prune()   automatic snapshots beyond the last KEEP_AUTO are removed (pinned ones stay)

Plain module: standard library only, no dependency on the server.
"""

from __future__ import annotations

import difflib
import gzip
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import threading
import time
import traceback
import unicodedata

SNAP_DIR = ".myfoam/snapshots"
KEEP_AUTO = 20                  # automatic snapshots kept per case (manual and pinned ones are never pruned)
DEBOUNCE_S = float(os.environ.get("MYFOAM_SNAPSHOT_DEBOUNCE") or 60.0)   # at most one automatic snapshot per case
                                                                         # in this interval unless forced (env: tests)
MAX_FILE = 200 * 1024 * 1024    # bigger files are listed as skipped, not copied
DIFF_MAX_BYTES = 3 * 1024 * 1024
DIFF_MAX_LINES = 4000
SETUP_ROOTS = ("system", "constant", "0", "0.orig")
MESH_CONST = {"triSurface", "extendedFeatureEdgeMesh"}          # directly under constant/ (geometry, derived edges)
META_SKIP = {"meshruns.json"}                                   # logs, not set-up
# fields written by meshers/utilities for information only (same list as app.INFO_FIELDS): mesh data, not set-up
INFO_FIELDS = {"cellLevel", "pointLevel", "nSurfaceLayers", "thickness", "thicknessFraction", "layerThickness", "cellZone",
               "processorID", "cellDist", "nonOrthoAngle", "skewness", "cellVolume", "cellAspectRatio", "faceWeight", "cellShapes",
               "minPyrVolume", "minTetVolume", "cellDeterminant", "cellRegion", "wallDistance", "refinementLevel", "cellToRegion"}
ID_RE = re.compile(r"^\d{8}-\d{6}-\d{3}(?:-\d+)?(?:_[a-z0-9-]{0,48})?$")
CURRENT = "current"


class SnapshotError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


_guard = threading.Lock()
_locks = {}
_last_auto = {}
_hash_cache = {}


def _key(case):
    return os.path.normcase(os.path.abspath(case))


def _lock(case):
    with _guard:
        lk = _locks.get(_key(case))
        if lk is None:
            lk = _locks[_key(case)] = threading.RLock()
        return lk


def snap_root(case):
    return os.path.join(case, *SNAP_DIR.split("/"))


def slugify(text, n=40):
    s = str(text or "").translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:n].strip("-")


# ---------------------------------------------------------------------------
# which files belong to the set-up
# ---------------------------------------------------------------------------

def is_mesh_path(rel):
    """Mesh / geometry data (only in snapshots taken with include_mesh)."""
    parts = rel.replace("\\", "/").strip("/").split("/")
    if not parts:
        return False
    if parts[0] == "constant":
        if len(parts) > 1 and parts[1] in MESH_CONST:
            return True
        return "polyMesh" in parts[1:-1] or (len(parts) > 1 and parts[-1] == "polyMesh")
    if parts[0] in ("0", "0.orig") and len(parts) > 1:
        name = parts[-1][:-3] if parts[-1].endswith(".gz") else parts[-1]
        return name in INFO_FIELDS or "polyMesh" in parts[1:]
    return False


def collect(case, include_mesh=False):
    """{rel: absolute path} of the set-up files of a case (symlinks are never followed)."""
    out = {}
    for top in SETUP_ROOTS:
        base = os.path.join(case, top)
        if not os.path.isdir(base) or os.path.islink(base):
            continue
        for dirpath, dirs, files in os.walk(base):
            rel_dir = os.path.relpath(dirpath, case).replace(os.sep, "/")
            dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(dirpath, d))
                             and (include_mesh or not is_mesh_path(f"{rel_dir}/{d}")))
            for f in sorted(files):
                p = os.path.join(dirpath, f)
                if os.path.islink(p) or not os.path.isfile(p):
                    continue
                rel = f"{rel_dir}/{f}"
                if include_mesh or not is_mesh_path(rel):
                    out[rel] = p
    meta = os.path.join(case, ".myfoam")
    if os.path.isdir(meta):
        for f in sorted(os.listdir(meta)):
            p = os.path.join(meta, f)
            if f.endswith(".json") and f not in META_SKIP and os.path.isfile(p) and not os.path.islink(p):
                out[f".myfoam/{f}"] = p
    return out


def _sha1(path, st=None):
    st = st or os.stat(path)
    ck = (os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns)
    hit = _hash_cache.get(ck)
    if hit:
        return hit
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    d = h.hexdigest()
    if len(_hash_cache) > 20000:
        _hash_cache.clear()
    _hash_cache[ck] = d
    return d


def current_state(case, include_mesh=False):
    """{rel: {sha1, size}} of the set-up files as they are now."""
    out = {}
    for rel, p in collect(case, include_mesh).items():
        try:
            st = os.stat(p)
            if st.st_size > MAX_FILE:
                continue
            out[rel] = {"sha1": _sha1(p, st), "size": st.st_size}
        except OSError:
            continue
    return out


def _case_info(case):
    """Solver and mesh size (cheap: controlDict regex and the owner header note)."""
    info = {}
    try:
        with open(os.path.join(case, "system", "controlDict"), encoding="utf-8", errors="replace") as f:
            m = re.search(r"^\s*application\s+([^\s;]+)\s*;", f.read(), re.M)
            if m:
                info["app"] = m.group(1)
    except OSError:
        pass
    for name in ("owner", "owner.gz"):
        p = os.path.join(case, "constant", "polyMesh", name)
        if not os.path.isfile(p):
            continue
        try:
            with (gzip.open(p, "rb") if name.endswith(".gz") else open(p, "rb")) as f:
                head = f.read(4096)
            m = re.search(rb"nCells:\s*(\d+)", head)
            if m:
                info["nCells"] = int(m.group(1))
            m = re.search(rb"nFaces:\s*(\d+)", head)
            if m:
                info["nFaces"] = int(m.group(1))
        except (OSError, EOFError):
            pass
        break
    return info


# ---------------------------------------------------------------------------
# manifests
# ---------------------------------------------------------------------------

def _check_id(sid):
    sid = os.path.basename(str(sid or ""))
    if not ID_RE.match(sid):
        raise SnapshotError(f"Geçersiz anlık görüntü kimliği: {sid!r}")
    return sid


def _dir(case, sid):
    return os.path.join(snap_root(case), _check_id(sid))


def get(case, sid):
    p = os.path.join(_dir(case, sid), "manifest.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise SnapshotError(f"Anlık görüntü bulunamadı: {sid}", 404) from None
    except ValueError:
        raise SnapshotError(f"Anlık görüntü bozuk (manifest okunamadı): {sid}", 500) from None


def _write_manifest(folder, m):
    tmp = os.path.join(folder, "manifest.json.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(folder, "manifest.json"))


def _manifests(case):
    root = snap_root(case)
    out = []
    if not os.path.isdir(root):
        return out
    for n in os.listdir(root):
        if n.startswith(".") or not ID_RE.match(n):
            continue
        try:
            with open(os.path.join(root, n, "manifest.json"), encoding="utf-8") as f:
                m = json.load(f)
            m["id"] = n
            out.append(m)
        except (OSError, ValueError):
            continue
    out.sort(key=lambda m: (m.get("time", 0), m["id"]), reverse=True)
    return out


def summary(m):
    """Manifest without the file table (for lists)."""
    s = {k: v for k, v in m.items() if k != "files"}
    s["nFiles"] = len(m.get("files") or {})
    return s


def _new_id(case, now, text):
    lt = time.localtime(now)
    stamp = time.strftime("%Y%m%d-%H%M%S", lt) + f"-{int(now * 1000) % 1000:03d}"
    slug = slugify(text)
    root = snap_root(case)
    sid, n = stamp + (f"_{slug}" if slug else ""), 2
    while os.path.exists(os.path.join(root, sid)) or os.path.exists(os.path.join(root, "." + sid + ".tmp")):
        sid = f"{stamp}-{n}" + (f"_{slug}" if slug else "")
        n += 1
    return sid


# ---------------------------------------------------------------------------
# create / auto / prune
# ---------------------------------------------------------------------------

def create(case, label="", reason="", auto=False, include_mesh=False):
    """Copy the set-up files into a new snapshot; returns its summary."""
    if not os.path.isdir(os.path.join(case, "system")):
        raise SnapshotError("Bu klasör bir OpenFOAM vakası değil (system/ yok)")
    label = str(label or "").strip()[:200]
    reason = str(reason or "").strip()[:200]
    with _lock(case):
        files = collect(case, include_mesh)
        now = time.time()
        sid = _new_id(case, now, label or reason or ("otomatik" if auto else "elle"))
        root = snap_root(case)
        os.makedirs(root, exist_ok=True)
        tmp = os.path.join(root, "." + sid + ".tmp")
        prev = next(iter(_manifests(case)), None)
        prev_files = (prev or {}).get("files") or {}
        prev_dir = os.path.join(root, prev["id"], "files") if prev else None
        table, skipped, total, linked = {}, [], 0, 0
        try:
            for rel, src in files.items():
                try:
                    st = os.stat(src)
                except OSError:
                    continue
                if st.st_size > MAX_FILE:
                    skipped.append({"path": rel, "size": st.st_size, "why": "çok büyük"})
                    continue
                dst = os.path.join(tmp, "files", *rel.split("/"))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                pf = prev_files.get(rel)
                done = False
                if pf and pf.get("size") == st.st_size and pf.get("sha1") == _sha1(src, st):
                    try:
                        os.link(os.path.join(prev_dir, *rel.split("/")), dst)
                        table[rel] = {"sha1": pf["sha1"], "size": st.st_size}
                        linked += 1
                        done = True
                    except OSError:
                        done = False
                if not done:
                    try:
                        shutil.copyfile(src, dst)
                    except OSError as e:
                        skipped.append({"path": rel, "size": st.st_size, "why": str(e)[:120]})
                        continue
                    dst_st = os.stat(dst)
                    table[rel] = {"sha1": _sha1(dst, dst_st), "size": dst_st.st_size}
                total += table[rel]["size"]
            m = {"version": 1, "id": sid, "label": label or reason, "reason": reason, "auto": bool(auto), "pinned": False,
                 "time": now, "includeMesh": bool(include_mesh), "files": table, "skipped": skipped, "bytes": total,
                 "linked": linked}
            m.update(_case_info(case))
            os.makedirs(tmp, exist_ok=True)
            _write_manifest(tmp, m)
            os.replace(tmp, os.path.join(root, sid))
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        if auto:
            _last_auto[_key(case)] = now
        return summary(m)


def _newest_auto_time(case):
    for m in _manifests(case):
        if m.get("auto"):
            return float(m.get("time") or 0)
    return 0.0


def auto(case, reason, force=False, include_mesh=False):
    """Automatic snapshot before a risky operation. Debounced: at most one per case every DEBOUNCE_S seconds unless
    force. Never raises (a failing snapshot must not block the operation); returns the summary or None."""
    try:
        if not case or not os.path.isdir(os.path.join(case, "system")):
            return None
        with _lock(case):
            k = _key(case)
            last = _last_auto.get(k)
            if last is None:
                last = _newest_auto_time(case)
            if not force and time.time() - last < DEBOUNCE_S:
                return None
            s = create(case, label=reason, reason=reason, auto=True, include_mesh=include_mesh)
            prune(case)
            return s
    except Exception:  # noqa
        sys.stderr.write("[snapshots] otomatik anlık görüntü alınamadı:\n" + traceback.format_exc())
        return None


def _rmtree(p):
    def onerror(fn, path, exc):
        try:
            os.chmod(path, stat.S_IWRITE)
            fn(path)
        except OSError:
            pass
    shutil.rmtree(p, onerror=onerror)


def prune(case, keep=KEEP_AUTO):
    """Remove automatic snapshots beyond the newest `keep` (manual and pinned snapshots stay)."""
    keep = max(0, int(keep))
    removed = []
    with _lock(case):
        autos = [m for m in _manifests(case) if m.get("auto") and not m.get("pinned")]
        for m in autos[keep:]:
            _rmtree(os.path.join(snap_root(case), m["id"]))
            removed.append(m["id"])
    return removed


def delete(case, sid):
    d = _dir(case, sid)
    if not os.path.isdir(d):
        raise SnapshotError(f"Anlık görüntü bulunamadı: {sid}", 404)
    with _lock(case):
        _rmtree(d)
    return True


def update(case, sid, label=None, pinned=None):
    with _lock(case):
        m = get(case, sid)
        if label is not None:
            m["label"] = str(label).strip()[:200] or m.get("reason") or m["id"]
        if pinned is not None:
            m["pinned"] = bool(pinned)
        _write_manifest(_dir(case, sid), m)
    return summary(m)


# ---------------------------------------------------------------------------
# listing / diff
# ---------------------------------------------------------------------------

def _compare(fa, fb):
    added = sorted(set(fb) - set(fa))
    removed = sorted(set(fa) - set(fb))
    changed = sorted(r for r in set(fa) & set(fb) if fa[r].get("sha1") != fb[r].get("sha1"))
    return added, removed, changed


def listing(case, with_status=True):
    """Snapshots, newest first. with_status: number of differing files against the current state."""
    ms = _manifests(case)
    cur = {}
    out = []
    for m in ms:
        s = summary(m)
        if with_status:
            im = bool(m.get("includeMesh"))
            if im not in cur:
                cur[im] = current_state(case, im)
            skip = {x["path"] for x in m.get("skipped") or []}
            now = {r: v for r, v in cur[im].items() if r not in skip}
            a, r, c = _compare(m.get("files") or {}, now)
            s["diffCurrent"] = {"added": len(a), "removed": len(r), "changed": len(c)}
        out.append(s)
    return out


def _side(case, ref, include_mesh=None):
    """(label, files, include_mesh, manifest or None) of a snapshot id or 'current'."""
    if ref in (None, "", CURRENT):
        im = bool(include_mesh)
        return {"id": CURRENT, "label": "Şimdiki durum", "files": current_state(case, im), "includeMesh": im, "m": None}
    m = get(case, ref)
    return {"id": m["id"], "label": m.get("label") or m["id"], "files": m.get("files") or {}, "includeMesh": bool(m.get("includeMesh")),
            "m": m, "time": m.get("time"), "skipped": {x["path"] for x in m.get("skipped") or []}}


def _pair(case, a, b):
    if a in (None, "", CURRENT) and b in (None, "", CURRENT):
        raise SnapshotError("Karşılaştırma için en az bir anlık görüntü seçin")
    if a in (None, "", CURRENT):
        sb = _side(case, b)
        sa = _side(case, a, sb["includeMesh"])
    else:
        sa = _side(case, a)
        sb = _side(case, b, sa["includeMesh"])
    fa, fb = dict(sa["files"]), dict(sb["files"])
    for s, f in ((sa, fb), (sb, fa)):          # files a snapshot skipped (too big) are not compared
        for p in s.get("skipped") or ():
            f.pop(p, None)
    if sa["includeMesh"] != sb["includeMesh"]:  # one side has no mesh: compare the set-up only
        fa = {r: v for r, v in fa.items() if not is_mesh_path(r)}
        fb = {r: v for r, v in fb.items() if not is_mesh_path(r)}
    return sa, sb, fa, fb


def diff(case, a, b=CURRENT):
    """Per-file differences from a to b (snapshot ids or 'current')."""
    sa, sb, fa, fb = _pair(case, a, b)
    added, removed, changed = _compare(fa, fb)
    rows = [{"path": r, "status": "added", "sizeA": None, "sizeB": fb[r]["size"]} for r in added]
    rows += [{"path": r, "status": "removed", "sizeA": fa[r]["size"], "sizeB": None} for r in removed]
    rows += [{"path": r, "status": "changed", "sizeA": fa[r]["size"], "sizeB": fb[r]["size"]} for r in changed]
    rows.sort(key=lambda x: x["path"])
    side = lambda s: {"id": s["id"], "label": s["label"], "time": s.get("time"), "includeMesh": s["includeMesh"]}  # noqa: E731
    return {"a": side(sa), "b": side(sb), "files": rows,
            "counts": {"added": len(added), "removed": len(removed), "changed": len(changed),
                       "same": len(set(fa) & set(fb)) - len(changed)}}


def _read(case, side, rel):
    if side["id"] == CURRENT:
        p = _safe(case, rel)
    else:
        p = os.path.join(_dir(case, side["id"]), "files", *rel.split("/"))
    with open(p, "rb") as f:
        data = f.read(DIFF_MAX_BYTES + 1)
    if rel.endswith(".gz") and len(data) <= DIFF_MAX_BYTES:
        try:
            data = gzip.decompress(data)[:DIFF_MAX_BYTES + 1]
        except (OSError, EOFError):
            pass
    return data


def file_diff(case, a, b, rel):
    """Unified text diff of one file between a and b."""
    rel = str(rel or "").replace("\\", "/").strip("/")
    sa, sb, fa, fb = _pair(case, a, b)
    if rel not in fa and rel not in fb:
        raise SnapshotError(f"Dosya iki tarafta da yok: {rel}", 404)
    status = "added" if rel not in fa else "removed" if rel not in fb else \
        ("same" if fa[rel].get("sha1") == fb[rel].get("sha1") else "changed")
    out = {"path": rel, "status": status, "sizeA": (fa.get(rel) or {}).get("size"), "sizeB": (fb.get(rel) or {}).get("size"),
           "binary": False, "tooBig": False, "truncated": False, "diff": "", "a": sa["label"], "b": sb["label"]}
    da = _read(case, sa, rel) if rel in fa else b""
    db = _read(case, sb, rel) if rel in fb else b""
    if len(da) > DIFF_MAX_BYTES or len(db) > DIFF_MAX_BYTES:
        out["tooBig"] = True
        return out
    if b"\0" in da[:8000] or b"\0" in db[:8000]:
        out["binary"] = True
        return out
    la = da.decode("utf-8", errors="replace").splitlines(keepends=True)
    lb = db.decode("utf-8", errors="replace").splitlines(keepends=True)
    lines = []
    for ln in difflib.unified_diff(la, lb, fromfile=f"a/{rel}", tofile=f"b/{rel}", n=3):
        lines.append(ln if ln.endswith("\n") else ln + "\n")
        if len(lines) >= DIFF_MAX_LINES:
            out["truncated"] = True
            break
    out["diff"] = "".join(lines)
    return out


# ---------------------------------------------------------------------------
# restore
# ---------------------------------------------------------------------------

def _inside(p, root):
    return p == root or p.startswith(root.rstrip(os.sep) + os.sep)


def _safe(case, rel):
    """Absolute path of a case-relative path; refuses '..' escapes and symlinks leading outside the case."""
    rel = str(rel or "").replace("\\", "/").lstrip("/")
    p = os.path.normpath(os.path.join(case, rel))
    if not rel or not _inside(p, os.path.normpath(case)):
        raise PermissionError("Vaka dışına erişim engellendi")
    if not _inside(os.path.normcase(os.path.realpath(p)), os.path.normcase(os.path.realpath(case))):
        raise PermissionError("Vaka dışını gösteren bağlantı (symlink) engellendi")
    if rel.split("/")[0] == ".myfoam" and rel.count("/") != 1:
        raise PermissionError("Yalnızca .myfoam/*.json geri yüklenebilir")
    return p


def _drop_empty_dirs(case, rels):
    tops = {os.path.normcase(os.path.normpath(os.path.join(case, t))) for t in SETUP_ROOTS + (".myfoam",)}
    seen = set()
    for rel in sorted(rels, key=lambda r: -r.count("/")):
        d = os.path.dirname(os.path.join(case, *rel.split("/")))
        while d and os.path.normcase(os.path.normpath(d)) not in tops and d not in seen:
            seen.add(d)
            try:
                os.rmdir(d)          # only succeeds when empty
            except OSError:
                break
            d = os.path.dirname(d)


PRE_RESTORE = "Geri yükleme öncesi"
PRE_UNDO = "Geri alma öncesi"


def _base_label(m):
    """Label of a snapshot without the pre-restore/undo prefixes ("Geri yükleme öncesi — X" → "X")."""
    s = m.get("label") or m["id"]
    prefixes = tuple(p + " — " for p in (PRE_RESTORE, PRE_UNDO))
    while s.startswith(prefixes):
        s = s.split(" — ", 1)[1]
    return s or m["id"]


def restore(case, sid, paths=None):
    """Put the case back to snapshot `sid`. paths=None: every set-up file (files added since are removed);
    otherwise only these files (a file the snapshot does not have is removed). The current state is saved first
    as an automatic snapshot (forced), so a restore can itself be undone."""
    m = get(case, sid)
    snap_files = m.get("files") or {}
    skipped = {x["path"] for x in m.get("skipped") or []}
    im = bool(m.get("includeMesh"))
    if paths is not None:
        paths = [str(p).replace("\\", "/").strip("/") for p in paths if str(p or "").strip()]
        if not paths:
            raise SnapshotError("Geri yüklenecek dosya seçilmedi")
        for p in paths:
            _safe(case, p)           # refuse paths outside the case before anything is written
        im = im or any(is_mesh_path(p) for p in paths)
    with _lock(case):
        cur = current_state(case, im)
        if paths is None:
            writes = [r for r in snap_files if (cur.get(r) or {}).get("sha1") != snap_files[r].get("sha1")]
            removes = [r for r in cur if r not in snap_files and r not in skipped]
        else:
            writes = [r for r in paths if r in snap_files and (cur.get(r) or {}).get("sha1") != snap_files[r].get("sha1")]
            removes = [r for r in paths if r not in snap_files and r not in skipped and os.path.isfile(os.path.join(case, *r.split("/")))]
        res = {"id": m["id"], "label": m.get("label"), "restored": [], "removed": [], "unchanged": 0, "pre": None, "notes": []}
        if paths is None:
            res["unchanged"] = len(snap_files) - len(writes)
        if not writes and not removes:
            res["notes"].append("Vaka zaten bu anlık görüntüyle aynı; değişiklik yapılmadı.")
            return res
        # restoring a pre-restore snapshot is an undo: name it so, without nesting the prefixes
        kind = PRE_UNDO if m.get("reason") in (PRE_RESTORE, PRE_UNDO) else PRE_RESTORE
        pre = create(case, label=f"{kind} — {_base_label(m)}"[:200], reason=kind, auto=True, include_mesh=im)
        res["pre"] = pre["id"]
        for r in writes:
            dst = _safe(case, r)
            src = os.path.join(_dir(case, m["id"]), "files", *r.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.isfile(dst) and not os.access(dst, os.W_OK):
                os.chmod(dst, stat.S_IWRITE | stat.S_IREAD)
            shutil.copyfile(src, dst)
            res["restored"].append(r)
        for r in removes:
            p = _safe(case, r)
            if os.path.isfile(p):
                os.remove(p)
                res["removed"].append(r)
        _drop_empty_dirs(case, res["removed"])
        prune(case)
        info = _case_info(case)
        if m.get("nCells") and info.get("nCells") and m["nCells"] != info["nCells"] and not m.get("includeMesh"):
            res["notes"].append(f"Mesh bu anlık görüntüden sonra değişti ({m['nCells']} → {info['nCells']} hücre); "
                                "geri yüklenen nonuniform alanlar yeni mesh ile uyumsuz olabilir.")
        res["meshTouched"] = any(is_mesh_path(r) for r in res["restored"] + res["removed"])
        return res
