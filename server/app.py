#!/usr/bin/env python3
"""myFoam — lightweight web GUI backend for OpenFOAM (v2606).

Stdlib HTTP server + numpy. Runs where OpenFOAM is: Linux/WSL (python3 server/app.py --port 8642)
or natively on Windows with the bundled mingw OpenFOAM build (myFoam.exe starts it).
"""

from __future__ import annotations

import os as _os
import sys as _sys

_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import winsupport  # noqa: E402,F401  (Windows: UTF-8, LF files, POSIX relative paths)

import argparse  # noqa: E402
import glob
import gzip
import io
import json
import math
import mimetypes
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cases as CS  # noqa: E402
import catalog as C  # noqa: E402
import cht as CH  # noqa: E402
import diagnose as DG  # noqa: E402
import foamdict as fd  # noqa: E402
import foamenv  # noqa: E402
import jobs as JB  # noqa: E402
import logparse  # noqa: E402
import polymesh as pm  # noqa: E402
import surfaces as SF  # noqa: E402
import templates as T  # noqa: E402
import validate as VD  # noqa: E402
import meshops as MO  # noqa: E402
import bccheck as BCC  # noqa: E402
import userlibs as UL  # noqa: E402
import devtools as DV  # noqa: E402
import coded as CD  # noqa: E402
import meshdiag as MD  # noqa: E402
import mesh2d as M2  # noqa: E402
import cadzones as CZ  # noqa: E402  (zone bodies from CAD: refinement / MRF / porous cellZones)
import locate as LOC  # noqa: E402  (locationInMesh suggestion)
import setupswitch as SW  # noqa: E402
import snapshots as SNAP  # noqa: E402  (Geçmiş: automatic set-up snapshot before risky operations)
import peercheck  # noqa: E402
import privacy  # noqa: E402

WEB = os.path.normpath(os.path.join(HERE, "..", "web"))
VERSION = "1.15.0"

INFO_FIELDS = {"cellLevel", "pointLevel", "nSurfaceLayers", "thickness", "thicknessFraction", "layerThickness", "cellZone",
               "processorID", "cellDist", "nonOrthoAngle", "skewness", "cellVolume", "cellAspectRatio", "faceWeight", "cellShapes",
               "minPyrVolume", "minTetVolume", "cellDeterminant", "cellRegion", "wallDistance", "refinementLevel", "cellToRegion"}

FE = foamenv.FoamEnv()
JM = JB.JobManager(FE)
CACHE = pm.MeshCache()
UL.set_env(FE)
try:
    UL.apply_to_catalog()          # user solvers / BC types known from the last scan
except Exception:  # noqa
    pass


class ApiError(Exception):
    def __init__(self, status, msg, extra=None):
        super().__init__(msg)
        self.status = status
        self.msg = msg
        self.extra = extra or {}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def need_case(q):
    c = q.get("case")
    if not c:
        raise ApiError(400, "case parametresi gerekli")
    c = os.path.normpath(c)
    if not os.path.isdir(c):
        raise ApiError(404, f"Vaka bulunamadı: {c}")
    return c


def need_region(c, q):
    """Region of a multi-region (CHT) request: '' (global) or a region listed in constant/regionProperties."""
    try:
        return CH.check_region(c, str((q or {}).get("region") or ""))
    except CH.ChtError as e:
        raise ApiError(400, str(e))


def remember(case):
    s = FE.settings
    rec = [p for p in s.get("recent", []) if p != case]
    rec.insert(0, case)
    s["recent"] = rec[:30]
    foamenv.save_settings(s)


def resolve_time(case, t):
    times = pm.time_dirs(case)
    if t in (None, "", "latest"):
        return times[-1] if times else None
    if t == "first":
        return times[0] if times else None
    return t


def pack(objects, meta=None):
    header = {"objects": [], "meta": meta or {}}
    bufs = []
    off = 0
    for obj in objects:
        o = {}
        bmap = {}
        for k, v in obj.items():
            if isinstance(v, np.ndarray):
                if v.dtype.kind == "f":
                    arr = np.ascontiguousarray(v, dtype="<f4")
                    t = "f32"
                else:
                    arr = np.ascontiguousarray(v, dtype="<u4")
                    t = "u32"
                b = arr.tobytes()
                bmap[k] = {"offset": off, "length": int(arr.size), "type": t}
                bufs.append(b)
                off += len(b)
            else:
                o[k] = v
        o["buffers"] = bmap
        header["objects"].append(o)
    hj = json.dumps(header, default=_json_default).encode()
    pad = (4 - (4 + len(hj)) % 4) % 4
    hj += b" " * pad
    return struct.pack("<I", len(hj)) + hj + b"".join(bufs)


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def _sanitize(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _sanitize(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_sanitize(v) for v in o]
    if isinstance(o, np.floating):
        return float(o) if np.isfinite(o) else None
    return o


def frange(*arrs):
    lo, hi = math.inf, -math.inf
    for a in arrs:
        if a is None or len(a) == 0:
            continue
        a = a[np.isfinite(a)]
        if len(a):
            lo = min(lo, float(a.min()))
            hi = max(hi, float(a.max()))
    if lo == math.inf:
        return None
    return [lo, hi]


def parse_vec3(s, default=None):
    if s is None:
        return default
    v = [float(x) for x in re.split(r"[,\s]+", str(s).strip("() ")) if x]
    return v if len(v) == 3 else default


def load_field(case, time, field, mesh, region=""):
    if not field or time is None:
        return None
    try:
        return CACHE.field(case, time, field, mesh, region)
    except FileNotFoundError:
        return None


# ---------------------------------------------------------------------------
# API handlers
# ---------------------------------------------------------------------------

ROUTES = {}


def route(method, path):
    def deco(fn):
        ROUTES[(method, path)] = fn
        return fn
    return deco


@route("GET", "/api/env")
def api_env(q, body):
    info = FE.info()
    info["apps"] = FE.apps()
    info["serverVersion"] = VERSION
    info["casesRoot"] = FE.settings["cases_root"]
    info["casesRootWin"] = foamenv.win_path(FE.settings["cases_root"])
    return info


@route("POST", "/api/settings")
def api_settings(q, body):
    s = FE.settings
    for k in ("foam_bashrc", "cases_root", "default_np", "theme", "preflight_block", "dev_root"):
        if k in body:
            s[k] = body[k]
    foamenv.save_settings(s)
    if "foam_bashrc" in body:
        foamenv._env_cache.clear()
    FE.reload()
    return api_env({}, {})


@route("GET", "/api/catalog")
def api_catalog(q, body):
    return {k: getattr(C, k) for k in dir(C) if k.isupper()}


@route("GET", "/api/cases")
def api_cases(q, body):
    return {"root": FE.settings["cases_root"], "cases": CS.list_cases(FE.settings["cases_root"], FE.settings.get("recent", []))}


@route("GET", "/api/case")
def api_case(q, body):
    c = need_case(q)
    s = CS.summary(c)
    j = JM.running_for(c)
    s["runningJob"] = j.info() if j else None
    s["mesh2d"] = M2.status(c)      # 2D case from a CAD slice: the mesh pipelines add extrudeMesh + empty
    s["cadzones"] = CZ.summary(c)   # zone bodies sent from CAD (mesh panel adds topoSet for their cellZones)
    return s


@route("POST", "/api/cases/create")
def api_case_create(q, body):
    root = FE.settings["cases_root"]
    name = body.get("name") or "yeniVaka"
    mode = body.get("mode", "template")
    path = CS.unique_path(root, name)
    if mode == "tutorial":
        try:
            src = CS.safe_join(FE.tutorials, body["tutorial"])   # never a folder outside the tutorials
        except PermissionError:
            raise ApiError(400, "Geçersiz tutorial yolu")
        if not os.path.isdir(src):
            raise ApiError(404, "Tutorial bulunamadı")
        CS.copy_tree(src, path)
        import tutorialfix     # lost symlinks (empty files) of the Windows package: refill from sibling files
        tutorialfix.repair(path)
        if foamenv.WINDOWS:    # native runtime: two regex keys in one dictionary crash changeDictionary
            tutorialfix.expand_interface_regex(path)
    elif mode == "clone":
        src = os.path.normpath(body["source"])
        CS.copy_tree(src, path, include_results=bool(body.get("withResults")))
        import study as _study      # copy_tree leaves .myfoam (history, snapshots) out; the settings files in it are part of the set-up
        _study._copy_meta(src, path)
    elif mode == "blank":
        CS.create_blank(path)
        T.write_case(path, body.get("solver", "simpleFoam"), body.get("simType", "RAS"), body.get("model", "kOmegaSST"),
                     body.get("wall", "wallFunction"), body.get("preset", "balanced"), body.get("thermo", "air"),
                     body.get("nu", "1.5e-05"), None, overwrite=True, np_=FE.settings.get("default_np", 4))
    elif CH.is_cht_app(body.get("solver")):
        regs = body.get("regions") or [{"name": "fluid", "kind": "fluid", "material": "air"},
                                        {"name": "solid", "kind": "solid", "material": "aluminium"}]
        try:
            CH.normalise_regions(regs)
        except CH.ChtError as e:
            raise ApiError(400, str(e))
        CS.create_blank(path)
        sim = body.get("simType", "RAS")
        CH.write_case(path, body["solver"], regs, sim, body.get("model") if sim != "laminar" else None,
                      body.get("preset", "balanced"), rest=body.get("rest"), gravity=T.vec(body.get("gravity") or "(0 -9.81 0)"),
                      np_=FE.settings.get("default_np", 4), box=body.get("box"),
                      solid_boxes={k: (v["min"], v["max"]) for k, v in (body.get("solidBoxes") or {}).items()})
    else:
        CS.create_blank(path)
        T.write_case(path, body.get("solver", "simpleFoam"), body.get("simType", "RAS"), body.get("model", "kOmegaSST"),
                     body.get("wall", "wallFunction"), body.get("preset", "balanced"), body.get("thermo", "air"),
                     body.get("nu", "1.5e-05"), None, overwrite=True, np_=FE.settings.get("default_np", 4))
        if body.get("box"):
            b = body["box"]
            bm = T.block_mesh_box(b["min"], b["max"], b["cells"], b.get("patches"))
            fd.write_text(os.path.join(path, "system/blockMeshDict"), fd.new_file_text("blockMeshDict", bm, location="system"))
    remember(path)
    return {"path": path, "summary": CS.summary(path)}


@route("POST", "/api/cases/open")
def api_case_open(q, body):
    p = os.path.normpath(os.path.expanduser(body.get("path", "")))
    # accept windows paths like C:\Users\...
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", body.get("path", ""))
    if m and not foamenv.WINDOWS:
        p = "/mnt/" + m.group(1).lower() + "/" + m.group(2).replace("\\", "/")
    if not os.path.isdir(p):
        raise ApiError(404, f"Klasör yok: {p}")
    if not CS.is_case(p):
        raise ApiError(400, "Bu klasör bir OpenFOAM vakası değil (system/ klasörü yok)")
    remember(p)
    return {"path": p, "summary": CS.summary(p)}


@route("POST", "/api/cases/delete")
def api_case_delete(q, body):
    c = need_case(body)
    if JM.running_for(c):
        raise ApiError(409, "Çalışan iş var")
    dst = CS.trash(c)
    s = FE.settings
    s["recent"] = [p for p in s.get("recent", []) if p != c]
    foamenv.save_settings(s)
    CACHE.invalidate(c)
    return {"trash": dst}


@route("POST", "/api/cases/clean")
def api_case_clean(q, body):
    c = need_case(body)
    if JM.running_for(c):
        raise ApiError(409, "Çalışan iş var")
    removed = CS.clean(c, body.get("what", ["times", "processors", "postProcessing", "logs"]))
    CACHE.invalidate(c)
    return {"removed": removed}


@route("POST", "/api/cases/rename")
def api_case_rename(q, body):
    c = need_case(body)
    new = os.path.join(os.path.dirname(c), re.sub(r"[^\w.\-]+", "_", body["name"]))
    if os.path.exists(new):
        raise ApiError(409, "Bu isimde vaka var")
    os.rename(c, new)
    s = FE.settings
    s["recent"] = [new if p == c else p for p in s.get("recent", [])]
    foamenv.save_settings(s)
    return {"path": new}


@route("GET", "/api/tutorials")
def api_tutorials(q, body):
    items = CS.tutorial_index(FE.tutorials, os.path.join(foamenv.CONF_DIR, f"tutorials-{FE.version}.json"))
    return {"root": FE.tutorials, "items": items}


# --- files ---------------------------------------------------------------------

@route("GET", "/api/tree")
def api_tree(q, body):
    c = need_case(q)
    sub = q.get("path", "")
    if sub:
        p = CS.safe_join(c, sub)
        node = CS.file_tree(p)
        def fix(items, prefix):
            for it in items:
                it["path"] = prefix + "/" + it["path"]
                if it.get("children"):
                    fix(it["children"], prefix)
        fix(node, sub)
        return {"tree": node}
    return {"tree": CS.file_tree(c)}


@route("GET", "/api/file")
def api_file(q, body):
    c = need_case(q)
    p = CS.safe_join(c, q.get("path"))
    if not os.path.isfile(p):
        raise ApiError(404, "Dosya yok")
    size = os.path.getsize(p)
    limit = int(q.get("limit", 6_000_000))
    offset = int(q.get("offset", 0))
    tail = q.get("tail")
    with open(p, "rb") as f:
        if tail:
            n = int(tail)
            f.seek(max(0, size - n))
            data = f.read()
            offset = max(0, size - n)
        else:
            f.seek(offset)
            data = f.read(limit)
    if p.endswith(".gz"):
        try:
            data = gzip.decompress(data)
        except OSError:
            pass
    binary = b"\0" in data[:8000] and not data[:3000].count(b"FoamFile")
    text = data.decode("utf-8", errors="replace")
    if binary:
        text = "(ikili dosya — metin olarak gösterilemiyor)"
    return {"path": q.get("path"), "size": size, "offset": offset, "text": text,
            "truncated": offset + len(data) < size, "binary": binary, "mtime": os.path.getmtime(p),
            "foamBinary": fd.detect_binary(data[:3000])}


@route("PUT", "/api/file")
def api_file_put(q, body):
    c = need_case(q)
    rel = q.get("path")
    p = CS.safe_join(c, rel)
    if os.path.exists(p):
        CS.backup(c, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    text = body.get("text", "") if isinstance(body, dict) else body
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    CACHE.invalidate(c) if "polyMesh" in rel else None
    errors = []
    if not rel.startswith("logs/") and not rel.endswith((".stl", ".obj", ".sh")) and "FoamFile" in text[:3000]:
        errors = fd.loads(text).errors
    return {"ok": True, "mtime": os.path.getmtime(p), "errors": errors}


@route("POST", "/api/file/delete")
def api_file_delete(q, body):
    c = need_case(body)
    p = CS.safe_join(c, body["path"])
    if os.path.isdir(p):
        shutil.rmtree(p)
    elif os.path.exists(p):
        CS.backup(c, body["path"])
        os.remove(p)
    CACHE.invalidate(c)
    return {"ok": True}


@route("POST", "/api/file/rename")
def api_file_rename(q, body):
    c = need_case(body)
    a = CS.safe_join(c, body["path"])
    b = CS.safe_join(c, body["to"])
    os.makedirs(os.path.dirname(b), exist_ok=True)
    os.rename(a, b)
    return {"ok": True}


@route("POST", "/api/file/copy")
def api_file_copy(q, body):
    c = need_case(body)
    a = CS.safe_join(c, body["path"])
    b = CS.safe_join(c, body["to"])
    os.makedirs(os.path.dirname(b), exist_ok=True)
    if os.path.isdir(a):
        shutil.copytree(a, b, dirs_exist_ok=True)
    else:
        shutil.copy2(a, b)
    return {"ok": True}


@route("GET", "/api/history")
def api_history(q, body):
    c = need_case(q)
    return {"versions": CS.history(c, q["path"])}


@route("POST", "/api/history/restore")
def api_history_restore(q, body):
    c = need_case(body)
    CS.restore_version(c, body["path"], body["id"])
    CACHE.invalidate(c)
    return {"ok": True}


@route("POST", "/api/foamDictionary")
def api_foamdictionary(q, body):
    """Validate a file with OpenFOAM's own parser."""
    c = need_case(body)
    rel = body["path"]
    env = dict(FE.env, PWD=c)
    r = subprocess.run(FE.resolve(["foamDictionary", rel] + (body.get("args") or []), env), cwd=c, env=env, capture_output=True, text=True,
                       timeout=60, errors="replace", **JB.no_window())
    out = r.stdout + r.stderr
    issues = []
    if r.returncode != 0:
        for blk in re.findall(r"--> FOAM FATAL.*?(?:FOAM exiting|$)", out, re.S):
            issues.extend(DG.analyze_fatal(c, blk))
    return {"rc": r.returncode, "output": out[-20000:], "issues": issues}


# --- dictionaries -------------------------------------------------------------

@route("GET", "/api/dict")
def api_dict(q, body):
    c = need_case(q)
    rel = q["path"]
    p = CS.safe_join(c, rel)
    if not (os.path.exists(p) or os.path.exists(p + ".gz")):
        return {"exists": False, "data": None, "path": rel}
    doc = fd.load(p if os.path.exists(p) else p + ".gz")
    return {"exists": True, "path": rel, "data": doc.to_json(), "header": doc.header, "errors": doc.errors,
            "mtime": os.path.getmtime(p if os.path.exists(p) else p + ".gz")}


@route("POST", "/api/dict/ops")
def api_dict_ops(q, body):
    c = need_case(body)
    rel = body["path"]
    p = CS.safe_join(c, rel)
    if not os.path.exists(p):
        cr = body.get("create")
        if not cr:
            raise ApiError(404, f"{rel} yok")
        loc = os.path.dirname(rel) or None
        fd.write_text(p, fd.new_file_text(cr.get("object", os.path.basename(rel)), {}, cls=cr.get("class", "dictionary"),
                                          location=cr.get("location", loc)))
    else:
        CS.backup(c, rel)
    doc = fd.load(p)
    try:
        doc.apply(body.get("ops", []))
    except Exception as e:  # noqa
        raise ApiError(400, f"Düzenleme uygulanamadı: {e}")
    fd.save(doc)
    if "polyMesh" in rel:
        CACHE.invalidate(c)
    return {"ok": True, "data": doc.to_json(), "errors": doc.errors, "mtime": os.path.getmtime(p)}


@route("POST", "/api/dict/write")
def api_dict_write(q, body):
    c = need_case(body)
    rel = body["path"]
    p = CS.safe_join(c, rel)
    if os.path.exists(p):
        CS.backup(c, rel)
    loc = body.get("location") or (os.path.dirname(rel) if "/" in rel else None)
    txt = fd.new_file_text(body.get("object", os.path.basename(rel)), body.get("content", {}), cls=body.get("class", "dictionary"),
                           location=loc)
    fd.write_text(p, txt)
    return {"ok": True, "path": rel}


# --- templates / generators ------------------------------------------------------

def concretize_macros(bc, internal_text, is_vec):
    """Replace '$internalField' in a BC dict when the internal field is nonuniform
    (OpenFOAM cannot expand a compound list token twice)."""
    if not isinstance(bc, dict):
        return bc
    uniform = internal_text.strip().startswith("uniform")
    repl = internal_text.strip() if uniform else ("uniform (0 0 0)" if is_vec else "uniform 0")
    return {k: (repl if v == "$internalField" else v) for k, v in bc.items()}


def _uniform_guess(doc):
    """Uniform value for a field whose internal list no longer fits the mesh: the value of the first fixedValue-like
    boundary with a uniform value (e.g. the inlet velocity), otherwise zero of the field's type."""
    cls = str(doc.get(["FoamFile", "class"]) or "")
    bf = doc.get(["boundaryField"]) or {}
    if isinstance(bf, dict):
        for _name, e in bf.items():
            if not isinstance(e, dict):
                continue
            v = e.get("value")
            if e.get("type") in ("fixedValue", "uniformFixedValue", "freestream", "freestreamVelocity", "freestreamPressure") \
                    and isinstance(v, str) and v.strip().startswith("uniform"):
                return v.strip()
    n = pm.field_ncomp(cls)
    return "uniform 0" if n == 1 else "uniform (" + " ".join(["0"] * n) + ")"


def fix_internal_macros(c, rel):
    p = CS.safe_join(c, rel)
    doc = fd.load(p)
    internal = doc.value_head(["internalField"]) or ""
    if internal.strip().startswith("uniform"):
        return 0
    is_vec = "Vector" in doc.header.get("class", "")
    bf = doc.get(["boundaryField"]) or {}
    ops = []
    for patch, bc in bf.items():
        if isinstance(bc, dict):
            for k, v in bc.items():
                if v == "$internalField":
                    ops.append({"op": "set", "path": ["boundaryField", patch, k], "value": "uniform (0 0 0)" if is_vec else "uniform 0"})
    if ops:
        CS.backup(c, rel)
        doc.apply(ops)
        fd.save(doc)
    return len(ops)


def _patches(c):
    try:
        return CACHE.mesh(c).boundary
    except Exception:  # noqa
        return None


@route("POST", "/api/template/case")
def api_template_case(q, body):
    c = need_case(body)
    SNAP.auto(c, "Şablon yenileme öncesi")
    for rel in ("system/controlDict", "system/fvSchemes", "system/fvSolution", "constant/turbulenceProperties",
                "constant/transportProperties", "constant/thermophysicalProperties"):
        if os.path.exists(os.path.join(c, rel)):
            CS.backup(c, rel)
    written = T.write_case(c, body.get("solver", "simpleFoam"), body.get("simType", "RAS"), body.get("model", "kOmegaSST"),
                           body.get("wall", "wallFunction"), body.get("preset", "balanced"), body.get("thermo", "air"),
                           body.get("nu", "1.5e-05"), _patches(c), body.get("roles"), body.get("roleParams"),
                           np_=FE.settings.get("default_np", 4), overwrite=bool(body.get("overwrite", True)))
    if body.get("keepFields") is False:
        pass
    return {"written": written}


@route("POST", "/api/template/solver")
def api_template_solver(q, body):
    """Switch solver / turbulence model on an existing case.
    - application, time block (steady <-> transient), schemes, solution and constant/ dictionaries are regenerated
      (every replaced file is backed up first: Dosyalar -> Gecmis)
    - missing fields are created from the roles/params read back from the existing 0/ fields (inlet U, I/L, T, p ...)
    - p / p_rgh whose pressure class changed (kinematic <-> Pa) are regenerated, obsolete turbulence fields removed (backed up)."""
    c = need_case(body)
    solver = body["solver"]
    old_app = DG.case_app(c)
    SNAP.auto(c, f"Çözücü/model değişikliği öncesi ({old_app or '?'} → {solver})")
    if CH.is_cht_app(solver) or CH.is_cht_app(old_app) or CH.is_multi_region(c):
        return _cht_template_solver(c, body, solver, old_app, need_region(c, body))
    sim = body.get("simType", "RAS")
    model = body.get("model", "kOmegaSST")
    s = C.SOLVERS.get(solver, {})
    if not s.get("turb"):
        sim = "laminar"
    new_fam = s.get("family")
    plan = SW.switch_plan(c, old_app, solver, None)
    zdir = "0" if os.path.isdir(os.path.join(c, "0")) or not os.path.isdir(os.path.join(c, "0.orig")) else "0.orig"
    patches = _patches(c) or []
    d_roles, d_params = SW.derive_roles(c, zdir, patches, new_fam)
    roles = dict(d_roles, **(body.get("roles") or {}))
    params = dict(d_params, **(body.get("roleParams") or {}))
    cdp = os.path.join(c, "system/controlDict")
    changed, created, replaced, removed, kept = [], [], [], [], []
    if os.path.exists(cdp):
        CS.backup(c, "system/controlDict")
        doc = fd.load(cdp)
        doc.set(["application"], solver)
        if plan["steadyChange"] or (s.get("steady") is True and doc.get_text(["deltaT"]) not in ("1",)):
            SW.rewrite_time_block(doc, solver, True)
        SW.refresh_function_fields(doc, solver, sim, model)
        fd.save(doc)
        changed.append("system/controlDict")
    for rel, gen in (("system/fvSchemes", lambda: T.fv_schemes(solver, sim, model, body.get("preset", "balanced"))),
                     ("system/fvSolution", lambda: T.fv_solution(solver, sim, model, SW.thermo_energy(c)))):
        if body.get("regenerate", True):
            p = os.path.join(c, rel)
            if os.path.exists(p):
                CS.backup(c, rel)
            fd.write_text(p, fd.new_file_text(os.path.basename(rel), gen(), location="system"))
            changed.append(rel)
            replaced.append(rel)
    tmp = tempfile.mkdtemp()
    try:
        T.write_case(tmp, solver, sim, model, body.get("wall", "wallFunction"), body.get("preset", "balanced"),
                     body.get("thermo", "air"), body.get("nu", "1.5e-05"), patches, roles, params, overwrite=True)
        for rel in ("constant/transportProperties", "constant/thermophysicalProperties", "constant/g",
                    "constant/turbulenceProperties", "system/setFieldsDict", "constant/mechanicalProperties", "constant/thermalProperties"):
            src = os.path.join(tmp, rel)
            dst = os.path.join(c, rel)
            if os.path.exists(src) and (not os.path.exists(dst) or rel == "constant/turbulenceProperties"):
                if os.path.exists(dst):
                    CS.backup(c, rel)
                    replaced.append(rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                changed.append(rel)
        for f in os.listdir(os.path.join(tmp, "0")):
            dst = os.path.join(c, zdir, f)
            rel = f"{zdir}/{f}"
            if not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(os.path.join(tmp, "0", f), dst)
                changed.append(rel)
                created.append(rel)
                continue
            want = SW.pressure_class(new_fam, f)
            if want:
                try:
                    pdoc = fd.load(dst)
                    dims = pdoc.get_text(["dimensions"], "") or ""
                    pbf = pdoc.to_json().get("boundaryField") or {}
                except Exception:  # noqa
                    dims, pbf = "", {}
                have = "kin" if dims.replace("[", "").strip().startswith("0 2 -2") else "abs"
                # buoyant / VOF solvers derive p from p_rgh (calculated BCs); rho* solvers solve p (real BCs)
                derived_now = any(isinstance(v, dict) and v.get("type") == "calculated" for v in pbf.values())
                derived_want = f == "p" and new_fam in ("buoy", "boussinesq", "vof")
                if have != want or (f == "p" and derived_now != derived_want):
                    CS.backup(c, rel)
                    shutil.copy2(os.path.join(tmp, "0", f), dst)
                    changed.append(rel)
                    replaced.append(rel)
                    continue
            kept.append(rel)
        if body.get("removeObsolete", True):
            need = set(os.listdir(os.path.join(tmp, "0")))
            for f in os.listdir(os.path.join(c, zdir)):
                if f in SW.TURB_FIELDS and f not in need and os.path.isfile(os.path.join(c, zdir, f)):
                    CS.backup(c, f"{zdir}/{f}")
                    os.remove(os.path.join(c, zdir, f))
                    removed.append(f"{zdir}/{f}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    T.ensure_pressure_reference(c, solver, roles, patches)
    return {"changed": changed, "created": created, "replaced": replaced, "removed": removed, "kept": kept,
            "timeBlockReset": bool(plan["steadyChange"]), "derivedRoles": roles,
            "note": "Değiştirilen/silinen dosyaların yedeği: Dosyalar → Geçmiş"}


def _cht_template_solver(c, body, solver, cur, region):
    """CHT: switch steady <-> transient, or change the turbulence model of one fluid region."""
    if not CH.is_cht_app(solver):
        raise ApiError(400, "Çok bölgeli (CHT) bir vaka tek bölgeli bir çözücüye çevrilemez; yeni bir vaka oluşturun.")
    if not CH.is_multi_region(c):
        raise ApiError(400, "Bu vaka tek bölgeli. CHT için Yeni vaka → chtMultiRegion… şablonuyla bölgeli bir vaka oluşturun.")
    bk = lambda rel: CS.backup(c, rel)  # noqa: E731
    preset = body.get("preset", "balanced")
    out = {"changed": [], "created": [], "replaced": [], "removed": [], "kept": [], "timeBlockReset": False}
    if solver != cur:
        ch = CH.switch_solver(c, solver, backup=bk, preset=preset)
        out["changed"] += ch
        out["replaced"] += ch
        out["timeBlockReset"] = True
    if region and CH.kind_of(c, region) == "fluid" and body.get("simType"):
        sim = body["simType"]
        model = None if sim == "laminar" else (body.get("model") or ("kOmegaSST" if sim == "RAS" else "WALE"))
        try:
            r = CH.set_turbulence(c, region, sim, model, backup=bk, preset=preset)
        except CH.ChtError as e:
            raise ApiError(400, str(e))
        out["changed"] += r["changed"]
        rep = r["fields"].get(region) or {}
        zdir = CH.zero_dir(c)
        out["created"] += [f"{zdir}/{region}/{f}" for f in rep.get("created", [])]
        out["removed"] += [f"{zdir}/{region}/{f}" for f in rep.get("removed", [])]
    CACHE.invalidate(c)
    out["note"] = "Değiştirilen/silinen dosyaların yedeği: Dosyalar → Geçmiş"
    return out


def _cht_roles(c, region, body):
    """template/roles for one region of a CHT case."""
    kind = CH.kind_of(c, region) or "fluid"
    roles = body.get("roles", {})
    params = {k: dict(v or {}) for k, v in (body.get("params") or {}).items()}
    sim, model = CH.sim_model(c, region) if kind == "fluid" else ("laminar", None)
    wall = body.get("wall", "wallFunction")
    zdir = body.get("time") or CH.zero_dir(c)
    others = [n for n in CH.region_names(c) if n != region]
    rel_b = f"constant/{region}/polyMesh/boundary"
    bpath = os.path.join(c, rel_b)
    patches = CH.region_boundary(c, region) or []
    ptype = {b["name"]: b["type"] for b in patches}
    # a coupling patch stays a coupling patch whatever the request says
    for pn in list(roles):
        if CH.is_interface(pn, ptype.get(pn, ""), region, others):
            roles[pn] = "chtInterface"
    if os.path.exists(bpath):
        bdoc = fd.load(bpath)
        changed = False
        for patch, role in roles.items():
            want = (C.ROLES.get(role) or {}).get("patchType")
            cur = bdoc.get(["__list__", "@" + patch, "type"])
            if not want or not cur or cur == want or cur.startswith("mapped"):
                continue
            if want == "patch" and cur == "wall" and role == "velocityInlet":
                continue
            if want == "symmetryPlane" and cur == "symmetry":
                continue
            bdoc.set(["__list__", "@" + patch, "type"], want)
            if bdoc.get(["__list__", "@" + patch, "inGroups"]) is not None:
                bdoc.delete(["__list__", "@" + patch, "inGroups"])
            changed = True
        if changed:
            CS.backup(c, rel_b)
            fd.save(bdoc)
            CACHE.invalidate(c)
    updated = []
    for f in pm.field_names(c, f"{zdir}/{region}"):
        name = f["name"]
        if name in INFO_FIELDS:
            continue
        rel = f"{zdir}/{region}/{name}"
        doc = fd.load(os.path.join(c, rel))
        ops = []
        for patch, role in roles.items():
            if role not in C.ROLES:
                continue
            ops.append({"op": "set", "path": ["boundaryField", patch],
                        "value": CH.bc(kind, role, name, params.get(patch), sim, model, wall)})
        if body.get("fillMissing", True):
            bf = doc.get(["boundaryField"]) or {}
            for b in patches:
                if b["name"] in roles or b["type"] == "processor":
                    continue
                if isinstance(bf, dict) and (b["name"] in bf or any(fd.key_matches(k, b["name"]) for k in bf)):
                    continue
                ops.append({"op": "set", "path": ["boundaryField", b["name"]],
                            "value": CH._patch_bc(kind, b, name, region, others, sim, model, {}, {})})
        if ops:
            internal = doc.value_head(["internalField"]) or ""
            for op in ops:
                op["value"] = concretize_macros(op["value"], internal, "Vector" in f["class"])
            CS.backup(c, rel)
            doc.apply(ops)
            fd.save(doc)
            updated.append(name)
    return {"updated": updated, "region": region}


@route("POST", "/api/template/roles")
def api_template_roles(q, body):
    """Apply patch roles to every field in 0/ (or given time) and adapt mesh patch types."""
    c = need_case(body)
    region = need_region(c, body)
    if region:
        return _cht_roles(c, region, body)
    roles = body.get("roles", {})
    params = body.get("params", {})
    app = DG.case_app(c) or "simpleFoam"
    fam = T.family(app)
    try:
        tp = fd.load(os.path.join(c, "constant/turbulenceProperties")).to_json()
        sim = tp.get("simulationType", "laminar")
        model = (tp.get("RAS") or {}).get("RASModel") or (tp.get("LES") or {}).get("LESModel")
    except Exception:  # noqa
        sim, model = "laminar", None
    nu = 1.5e-5
    try:
        nu = T.fnum(fd.load(os.path.join(c, "constant/transportProperties")).get_text(["nu"], "1.5e-5"), 1.5e-5)
    except Exception:  # noqa
        pass
    wall = body.get("wall", "wallFunction")
    params = {k: dict(v or {}) for k, v in params.items()}
    for patch, role in roles.items():          # turbulence length scale default: 0.07 x hydraulic diameter of the inlet
        if role in ("velocityInlet", "normalVelocityInlet", "flowRateInlet", "pressureInlet") and "L" not in params.setdefault(patch, {}):
            try:
                dh = _patch_dh(CACHE.mesh(c), patch)["Dh"]
                if dh > 0:
                    params[patch]["L"] = f"{0.07 * dh:.4g}"
            except Exception:  # noqa
                pass
    zdir = body.get("time") or ("0" if os.path.isdir(os.path.join(c, "0")) else "0.orig")
    # mesh patch types
    bpath = os.path.join(c, "constant/polyMesh/boundary")
    if os.path.exists(bpath):
        bdoc = fd.load(bpath)
        changed = False
        for patch, role in roles.items():
            want = C.ROLES.get(role, {}).get("patchType")
            cur = bdoc.get(["__list__", "@" + patch, "type"])
            if want and cur and cur != want and not (want == "patch" and cur == "wall" and role in ("velocityInlet",)) \
                    and not (want == "symmetryPlane" and cur == "symmetry"):
                if want == "patch" and cur in ("patch",):
                    continue
                bdoc.set(["__list__", "@" + patch, "type"], want)
                if bdoc.get(["__list__", "@" + patch, "inGroups"]) is not None:
                    bdoc.delete(["__list__", "@" + patch, "inGroups"])
                changed = True
        if changed:
            CS.backup(c, "constant/polyMesh/boundary")
            fd.save(bdoc)
            CACHE.invalidate(c)
    updated = []
    patches = _patches(c) or []
    for f in pm.field_names(c, zdir):
        name = f["name"]
        if name in INFO_FIELDS:
            continue
        p = os.path.join(c, zdir, name)
        doc = fd.load(p)
        ops = []
        for patch, role in roles.items():
            if role not in C.ROLES:
                continue
            bc = T.bc_for_role(role, name, fam, params.get(patch), sim, model, wall, nu)
            ops.append({"op": "set", "path": ["boundaryField", patch], "value": bc})
        if body.get("fillMissing", True):
            bf = doc.get(["boundaryField"]) or {}
            for b in patches:
                if b["name"] in roles or b["type"] == "processor":
                    continue
                if isinstance(bf, dict) and (b["name"] in bf or any(fd.key_matches(k, b["name"]) for k in bf)):
                    continue
                if b["type"] in C.CONSTRAINT_TYPES:
                    bc = {"type": b["type"]}
                else:
                    r = T.guess_role(b["name"], b["type"]) or ("wall" if b["type"] == "wall" else "outflow")
                    bc = T.bc_for_role(r, name, fam, None, sim, model, wall, nu)
                ops.append({"op": "set", "path": ["boundaryField", b["name"]], "value": bc})
        if ops:
            internal = doc.value_head(["internalField"]) or ""
            for op in ops:
                op["value"] = concretize_macros(op["value"], internal, "Vector" in f["class"])
            CS.backup(c, f"{zdir}/{name}")
            doc.apply(ops)
            fd.save(doc)
            updated.append(name)
    T.ensure_pressure_reference(c, app, roles, _patches(c) or [])
    return {"updated": updated}


@route("POST", "/api/template/dict")
def api_template_dict(q, body):
    c = need_case(body)
    kind = body["kind"]
    P = body.get("params", {})
    SNAP.auto(c, f"Şablondan sözlük yazma öncesi ({kind})")
    if kind == "blockMeshBox":
        content = T.block_mesh_box(P["min"], P["max"], P["cells"], P.get("patches"), P.get("grading", (1, 1, 1)))
        rel, obj = "system/blockMeshDict", "blockMeshDict"
    elif kind == "snappy":
        content = T.snappy_dict(P.get("geometry", []), P.get("refinementSurfaces", {}), P.get("location", [0, 0, 0]),
                                P.get("features"), P.get("regions"), P.get("layers"), add_layers=P.get("addLayers", False),
                                layer_params=P.get("layerParams"),
                                snap_controls=P.get("snapControls") if isinstance(P.get("snapControls"), dict) else None)
        rel, obj = "system/snappyHexMeshDict", "snappyHexMeshDict"
        if CH.is_multi_region(c):      # CHT: one seed point per region instead of a single locationInMesh
            CH.apply_locations(content, CH.load_meta(c))
    elif kind == "surfaceFeatureExtract":
        content = T.feature_extract_dict(P.get("files", []), P.get("angle", 150))
        rel, obj = "system/surfaceFeatureExtractDict", "surfaceFeatureExtractDict"
    elif kind == "decomposePar":
        content = T.decompose_dict(int(P.get("n", 4)), P.get("method", "scotch"))
        rel, obj = "system/decomposeParDict", "decomposeParDict"
    elif kind == "fvSchemes":
        content = T.fv_schemes(P.get("solver") or DG.case_app(c), P.get("simType", "RAS"), P.get("model", "kOmegaSST"), P.get("preset", "balanced"))
        rel, obj = "system/fvSchemes", "fvSchemes"
    elif kind == "fvSolution":
        content = T.fv_solution(P.get("solver") or DG.case_app(c), P.get("simType", "RAS"), P.get("model", "kOmegaSST"))
        rel, obj = "system/fvSolution", "fvSolution"
    elif kind == "controlDict":
        content = T.control_dict(P.get("solver") or DG.case_app(c))
        rel, obj = "system/controlDict", "controlDict"
    elif kind == "turbulenceProperties":
        content = T.turbulence_properties(P.get("simType", "RAS"), P.get("model", "kOmegaSST"), P.get("delta", "cubeRootVol"))
        rel, obj = "constant/turbulenceProperties", "turbulenceProperties"
    elif kind == "thermophysicalProperties":
        content = T.thermophysical(P.get("preset", "air"))
        rel, obj = "constant/thermophysicalProperties", "thermophysicalProperties"
    elif kind == "setFields":
        content = {"defaultFieldValues": P.get("defaults", "()"), "regions": P.get("regions", [])}
        rel, obj = "system/setFieldsDict", "setFieldsDict"
    elif kind == "topoSet":
        content = {"actions": P.get("actions", [])}
        rel, obj = "system/topoSetDict", "topoSetDict"
    elif kind == "createPatch":
        content = {"pointSync": "false", "patches": P.get("patches", [])}
        rel, obj = "system/createPatchDict", "createPatchDict"
    elif kind == "extrudeMesh":
        content = P.get("content", {})
        rel, obj = "system/extrudeMeshDict", "extrudeMeshDict"
    elif kind == "meshDict":
        content = P.get("content", {})
        rel, obj = "system/meshDict", "meshDict"
    else:
        raise ApiError(400, f"bilinmeyen şablon {kind}")
    region = need_region(c, body)
    if region and kind in ("fvSchemes", "fvSolution", "thermophysicalProperties", "turbulenceProperties"):
        content, rel = _cht_dict(c, region, kind, P)
    p = os.path.join(c, rel)
    if os.path.exists(p):
        CS.backup(c, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd.write_text(p, fd.new_file_text(obj, content, location=os.path.dirname(rel)))
    notes = []
    if kind == "snappy" and CZ.load(c):     # a rewritten snappyHexMeshDict gets the CAD zone bodies back
        notes = CZ.write_dicts(c)
    return {"ok": True, "path": rel, "notes": notes}


def _cht_dict(c, region, kind, P):
    """Region versions of the generated dictionaries (template/dict with a region)."""
    rk = CH.kind_of(c, region) or "fluid"
    app = DG.case_app(c) or "chtMultiRegionSimpleFoam"
    sim, model = CH.sim_model(c, region) if rk == "fluid" else ("laminar", None)
    preset = P.get("preset", "balanced")
    if kind == "fvSchemes":
        return (CH.fluid_schemes(app, sim, model, preset) if rk == "fluid" else CH.solid_schemes(app)), f"system/{region}/fvSchemes"
    if kind == "fvSolution":
        return (CH.fluid_solution(app, sim, model) if rk == "fluid" else CH.solid_solution(app)), f"system/{region}/fvSolution"
    if kind == "turbulenceProperties":
        return T.turbulence_properties(P.get("simType", sim), P.get("model", model)), f"constant/{region}/turbulenceProperties"
    mat = P.get("material") or P.get("preset") or ("air" if rk == "fluid" else "aluminium")
    if (rk == "fluid" and mat not in C.CHT_FLUIDS) or (rk == "solid" and mat not in C.SOLID_MATERIALS):
        raise ApiError(400, f"{region}: bu bölge türü için bilinmeyen malzeme '{mat}'")
    meta = CH.load_meta(c)
    meta.setdefault("regions", {}).setdefault(region, {})["material"] = mat
    CH.save_meta(c, meta)
    return (CH.fluid_thermo(mat) if rk == "fluid" else CH.solid_thermo(mat)), f"constant/{region}/thermophysicalProperties"


@route("POST", "/api/calc/turbulence")
def api_calc_turb(q, body):
    def num(key, default, positive=True):
        try:
            v = float(body.get(key, default))
        except (TypeError, ValueError):
            raise ApiError(400, f"'{key}' sayı olmalı")
        if not math.isfinite(v) or (positive and v <= 0 and key != "U"):
            raise ApiError(400, f"'{key}' pozitif bir sayı olmalı")
        return v
    U, I, nu = num("U", 10), num("I", 0.05), num("nu", 1.5e-5)
    Dh = body.get("Dh")
    L = num("L", 0.01)
    if Dh not in (None, ""):
        try:
            L = 0.07 * float(Dh)
        except (TypeError, ValueError):
            raise ApiError(400, "'Dh' sayı olmalı")
        if not L > 0:
            raise ApiError(400, "'Dh' pozitif olmalı")
    tv = T.turbulence_values(U, I, L, nu)
    yp = T.first_cell_height(U, num("Lref", 1.0), nu, num("yplus", 1.0))
    return {"turbulence": tv, "yplus": yp, "L": L}


def _patch_dh(mesh, name):
    """Hydraulic diameter of a patch: 4A/P of its bounding rectangle, sqrt(4A/pi) when it is round."""
    f = mesh.patch_faces(name)
    if len(f) and np.all(np.diff(f) == 1):
        pidx = mesh.verts[mesh.offs[f[0]]:mesh.offs[f[-1] + 1]]
    else:
        pidx = np.concatenate([mesh.verts[mesh.offs[i]:mesh.offs[i + 1]] for i in f])
    ext = np.sort(np.ptp(mesh.points[pidx], axis=0))[::-1]
    A = MO.patch_geometry(mesh, name)["area"]
    a, b2 = float(ext[0]), float(ext[1])
    rect = 4 * A / (2 * (a + b2)) if a + b2 > 0 else 0.0
    rnd = math.sqrt(4 * A / math.pi)
    round_ = abs(a - b2) < 0.1 * max(a, 1e-30) and A < 0.9 * a * b2
    try:
        flat = bool(mesh.is2D())
    except Exception:  # noqa
        flat = False
    if flat and not round_:                    # 2-D channel: the empty direction does not wet; Dh = 2 x height
        return {"area": A, "Dh": 2 * a, "shape": "2B kanal"}
    return {"area": A, "Dh": rnd if round_ else rect, "shape": "yuvarlak" if round_ else "dikdörtgen"}


@route("GET", "/api/calc/hydraulic")
def api_calc_hydraulic(q, body):
    """Hydraulic diameter of the inlet (patch with the largest inflow velocity / first inlet-like patch) from its area and
    the extent of its points: Dh = 4A/P for a rectangular section, sqrt(4A/pi) for a round one. L = 0.07 Dh."""
    c = need_case(q)
    region = need_region(c, q)
    mesh = CACHE.mesh(c, None, region)
    zdir = "0" if os.path.isdir(os.path.join(c, "0")) else "0.orig"
    cand = None
    try:
        ub = fd.load(os.path.join(c, zdir, region, "U")).to_json().get("boundaryField") or {}
    except Exception:  # noqa
        ub = {}
    for b in mesh.boundary:
        bc = ub.get(b["name"]) if isinstance(ub.get(b["name"]), dict) else {}
        if (bc or {}).get("type") in ("fixedValue", "flowRateInletVelocity", "surfaceNormalFixedValue") and b["type"] != "wall"                 and T.guess_role(b["name"], b["type"]) not in ("wall", "movingWall"):
            cand = b
            break
    if cand is None:
        cand = next((b for b in mesh.boundary if T.guess_role(b["name"], b["type"]) == "velocityInlet"), None)
    if cand is None:
        return {"found": False}
    r = _patch_dh(mesh, cand["name"])
    return dict(r, found=True, patch=cand["name"], L=0.07 * r["Dh"])


@route("GET", "/api/template/guessroles")
def api_guess_roles(q, body):
    """Role per patch from names/types (the one rule set; the boundary panel's 'Rolleri otomatik ata' uses it)."""
    c = need_case(q)
    region = need_region(c, q)
    out = {}
    if region:
        kind = CH.kind_of(c, region) or "fluid"
        others = [n for n in CH.region_names(c) if n != region]
        for b in CH.region_boundary(c, region) or []:
            if b["type"] == "processor" or b["type"] in C.CONSTRAINT_TYPES or b["type"].startswith("cyclic"):
                continue
            out[b["name"]] = CH.guess_role(kind, b["name"], b["type"], region, others)
        return {"roles": out}
    for b in _patches(c) or []:
        if b["type"] == "processor" or b["type"] in C.CONSTRAINT_TYPES or b["type"].startswith("cyclic"):
            continue
        out[b["name"]] = T.guess_role(b["name"], b["type"], "wall")
    return {"roles": out}


# --- mesh & visualisation ------------------------------------------------------

@route("GET", "/api/mesh")
def api_mesh(q, body):
    c = need_case(q)
    try:
        m = CACHE.mesh(c, q.get("time"), q.get("region", ""))
    except FileNotFoundError as e:
        return {"exists": False, "message": str(e)}
    st = m.stats()
    st["exists"] = True
    st["is2D"] = m.is2D()
    sets_dir = os.path.join(c, "constant", "polyMesh", "sets")
    st["sets"] = sorted(os.listdir(sets_dir)) if os.path.isdir(sets_dir) else []
    zones = []
    for z in ("cellZones", "faceZones", "pointZones"):
        if pm.exists(os.path.join(m.dir, z)):
            zones.append(z)
    st["zones"] = zones
    return st


@route("GET", "/api/checkmesh")
def api_checkmesh(q, body):
    c = need_case(q)
    for rel in ("logs/log.checkMesh", "log.checkMesh"):
        p = os.path.join(c, rel)
        if os.path.exists(p):
            with open(p, errors="replace") as f:
                text = f.read()
            cm = logparse.parse_checkmesh(text)
            fresh = True
            faces = os.path.join(c, "constant", "polyMesh", "faces")
            if pm.exists(faces) and pm.mtime(faces) > os.path.getmtime(p) + 1:
                fresh = False
            return {"exists": True, "log": rel, "fresh": fresh, "mtime": os.path.getmtime(p), "parsed": cm,
                    "issues": DG.analyze_checkmesh(c, cm)}
    return {"exists": False}


@route("GET", "/api/fields")
def api_fields(q, body):
    c = need_case(q)
    region = need_region(c, q)
    sub = (lambda t: f"{t}/{region}") if region else (lambda t: t)
    times = pm.time_dirs(c)
    out = {"times": times, "fields": {}, "region": region}
    for t in ([times[0], times[-1]] if len(times) > 1 else times):
        out["fields"][t] = pm.field_names(c, sub(t))
    t = q.get("time")
    if t and t not in out["fields"]:
        out["fields"][t] = pm.field_names(c, sub(t))
    return out


def _scalars_for(fld, comp):
    if fld is None:
        return None, {}
    cell = pm.Field.component(fld.internal, comp) if fld.internal is not None else None
    patches = {k: pm.Field.component(v, comp) for k, v in fld.patches.items() if v is not None}
    return cell, patches


@route("GET", "/api/viz/boundary")
def api_viz_boundary(q, body):
    c = need_case(q)
    region = q.get("region", "")
    t = resolve_time(c, q.get("time"))
    mesh = CACHE.mesh(c, t, region)
    field = q.get("field")
    comp = q.get("comp", "mag")
    smooth = q.get("smooth", "1") == "1"
    edges = q.get("edges", "1") == "1"
    sel = q.get("patches")
    sel = set(sel.split(",")) if sel else None
    fld = load_field(c, t, field, mesh, region) if field else None
    cellv, pvals = _scalars_for(fld, comp)
    pointv = None
    if fld is not None and smooth and cellv is not None and len(cellv) == mesh.nCells:
        pointv = mesh.cell_to_point(cellv, pvals)
    objs = []
    allv = []
    for b in mesh.boundary:
        if b["nFaces"] == 0 or b["type"] == "processor":
            continue
        if sel and b["name"] not in sel:
            continue
        faces = np.arange(b["startFace"], b["startFace"] + b["nFaces"])
        fv = pvals.get(b["name"]) if fld is not None else None
        if fld is not None and fv is None and cellv is not None and len(cellv) == mesh.nCells:
            fv = cellv[mesh.owner[faces]]
        pkg = mesh.surface_package(faces, face_vals=None if smooth else fv, point_vals=pointv if smooth else None, edges=edges)
        if fv is not None:
            allv.append(np.asarray(fv))
        o = {"id": f"patch:{b['name']}", "name": b["name"], "kind": "patch", "patchType": b["type"], "nFaces": b["nFaces"],
             "group": "patches"}
        o.update(pkg)
        objs.append(o)
    meta = {"time": t, "field": field, "comp": comp, "range": frange(*allv) if allv else None,
            "class": fld.cls if fld else None, "bounds": mesh.bounds(), "nCells": mesh.nCells,
            "dims": fld.dims if fld else None}
    return ("bin", pack(objs, meta))


@route("GET", "/api/viz/slice")
def api_viz_slice(q, body):
    c = need_case(q)
    region = q.get("region", "")
    t = resolve_time(c, q.get("time"))
    mesh = CACHE.mesh(c, t, region)
    origin = parse_vec3(q.get("origin"), None)
    normal = parse_vec3(q.get("normal"), [1, 0, 0])
    if origin is None:
        mn, mx = mesh.bounds()
        origin = [(a + b) / 2 for a, b in zip(mn, mx)]
    mode = q.get("mode", "slice")
    field = q.get("field")
    comp = q.get("comp", "mag")
    fld = load_field(c, t, field, mesh, region) if field else None
    cellv, pvals = _scalars_for(fld, comp)
    if cellv is not None and len(cellv) != mesh.nCells:
        cellv = None
    objs = []
    rng = None
    if mode == "slice":
        pointv = mesh.cell_to_point(cellv, pvals) if (cellv is not None and q.get("smooth", "1") == "1") else None
        res = mesh.slice_plane(origin, normal, cellv, pointv)
        if res:
            res.pop("triCell", None)
            if pointv is not None:
                res.pop("cellScalars", None)
            o = {"id": "slice", "name": "Kesit", "kind": "slice", "group": "slice"}
            o.update(res)
            objs.append(o)
            rng = frange(res.get("pointScalars"), res.get("cellScalars"))
    else:
        mask = mesh.cell_mask_plane(origin, normal, mode)
        faces, fcell = mesh.cellset_surface(mask, all_faces=(mode == "crinkle"))
        pkg = mesh.surface_package(faces, face_vals=cellv[fcell] if cellv is not None else None, edges=True)
        o = {"id": "slice", "name": "Kesit (" + mode + ")", "kind": "slice", "group": "slice", "nCells": int(mask.sum())}
        o.update(pkg)
        objs.append(o)
        rng = frange(pkg.get("cellScalars"))
    return ("bin", pack(objs, {"time": t, "field": field, "comp": comp, "range": rng, "origin": origin, "normal": normal}))


@route("GET", "/api/viz/glyphs")
def api_viz_glyphs(q, body):
    c = need_case(q)
    region = q.get("region", "")
    t = resolve_time(c, q.get("time"))
    mesh = CACHE.mesh(c, t, region)
    field = q.get("field", "U")
    fld = load_field(c, t, field, mesh, region)
    if fld is None or fld.internal is None or fld.internal.ndim != 2:
        raise ApiError(400, "Vektör alanı gerekli")
    origin = parse_vec3(q.get("origin"))
    normal = parse_vec3(q.get("normal"), [0, 0, 1])
    maxn = int(q.get("max", 4000))
    cc = mesh.cell_centres()
    if origin is not None:
        mask = mesh.cell_mask_plane(origin, normal, "crinkle")
        idx = np.nonzero(mask)[0]
    else:
        idx = np.arange(mesh.nCells)
    if len(idx) > maxn:
        rng = np.random.default_rng(0)
        idx = np.sort(rng.choice(idx, maxn, replace=False))
    pos = cc[idx].copy()
    if origin is not None:
        n = np.asarray(normal, float) / (np.linalg.norm(normal) or 1)
        pos -= ((pos - np.asarray(origin)) @ n)[:, None] * n   # project onto plane
    vecs = fld.internal[idx]
    mag = np.linalg.norm(vecs, axis=1)
    o = {"id": "glyphs", "name": "Vektörler", "kind": "glyphs", "positions": pos.astype(np.float32).ravel(),
         "vectors": vecs.astype(np.float32).ravel(), "scalars": mag.astype(np.float32)}
    mn, mx = mesh.bounds()
    diag = float(np.linalg.norm(np.array(mx) - np.array(mn)))
    return ("bin", pack([o], {"range": frange(mag), "scale": diag / 40.0}))


@route("GET", "/api/viz/surface")
def api_viz_surface(q, body):
    c = need_case(q)
    rel = q["path"]
    p = CS.safe_join(c, rel)
    if rel.endswith(".eMesh") or rel.endswith(".eMesh.gz"):
        pts, edges = SF.read_emesh(p)
        o = {"id": f"emesh:{rel}", "name": os.path.basename(rel), "kind": "lines", "group": "features",
             "positions": pts.astype(np.float32).ravel(), "indices": edges.astype(np.uint32).ravel()}
        return ("bin", pack([o], {"nEdges": int(len(edges))}))
    s = SF.read_any(p)
    objs = []
    for ri, rname in enumerate(s.regions):
        sel = s.region_ids == ri
        if not sel.any():
            continue
        tris = s.tris[sel]
        used, inv = np.unique(tris.ravel(), return_inverse=True)
        objs.append({"id": f"surf:{rel}:{rname}", "name": rname, "kind": "surface", "group": "geometry", "file": rel,
                     "positions": s.points[used].astype(np.float32).ravel(), "indices": inv.astype(np.uint32)})
    mn, mx = s.bounds()
    return ("bin", pack(objs, {"bounds": [mn, mx], "nTriangles": int(len(s.tris)), "regions": s.regions}))


@route("GET", "/api/viz/vtk")
def api_viz_vtk(q, body):
    c = need_case(q)
    p = CS.safe_join(c, q["path"])
    v = SF.read_vtp(p) if p.endswith(".vtp") else SF.read_vtk_legacy(p)
    pkg = SF.vtk_to_package(v, q.get("field"), q.get("comp"))
    objs = []
    rng = []
    if "surface" in pkg:
        o = {"id": "vtk:" + q["path"], "name": os.path.basename(p), "kind": "surface", "group": "post"}
        o.update(pkg["surface"])
        objs.append(o)
        rng.append(pkg["surface"].get("pointScalars", pkg["surface"].get("cellScalars")))
    if "lines" in pkg:
        o = {"id": "vtkl:" + q["path"], "name": os.path.basename(p), "kind": "lines", "group": "post"}
        o.update(pkg["lines"])
        objs.append(o)
        rng.append(pkg["lines"].get("scalars"))
    return ("bin", pack(objs, {"fields": pkg.get("fields", []), "field": pkg.get("field"), "range": frange(*[r for r in rng if r is not None])}))


@route("GET", "/api/viz/set")
def api_viz_set(q, body):
    c = need_case(q)
    mesh = CACHE.mesh(c)
    name = q["name"]
    p = os.path.join(mesh.dir, "sets", name)
    cls, labels = MO.read_set(p)
    labels = labels[(labels >= 0)]
    if cls == "cellSet":
        labels = labels[labels < mesh.nCells]
        mask = np.zeros(mesh.nCells, bool)
        mask[labels] = True
        faces, _ = mesh.cellset_surface(mask, all_faces=False)
    elif cls == "faceSet":
        faces = labels[labels < mesh.nFaces]
    else:
        pts = mesh.points[labels[labels < len(mesh.points)]]
        o = {"id": f"set:{name}", "name": name, "kind": "points", "positions": pts.astype(np.float32).ravel()}
        return ("bin", pack([o], {"class": cls, "n": int(len(labels))}))
    pkg = mesh.surface_package(faces, edges=True)
    o = {"id": f"set:{name}", "name": name, "kind": "set", "group": "sets"}
    o.update(pkg)
    cc = mesh.face_centres()[faces] if len(faces) else np.zeros((0, 3))
    return ("bin", pack([o], {"class": cls, "n": int(len(labels)),
                              "centre": cc.mean(0).tolist() if len(cc) else None}))


@route("GET", "/api/field/stats")
def api_field_stats(q, body):
    c = need_case(q)
    region = q.get("region", "")
    t = resolve_time(c, q.get("time"))
    mesh = CACHE.mesh(c, t, region)
    fld = load_field(c, t, q["field"], mesh, region)
    if fld is None:
        raise ApiError(404, "Alan yok")
    comp = q.get("comp", "mag")
    v = pm.Field.component(fld.internal, comp)
    out = {"time": t, "field": q["field"], "class": fld.cls, "dims": fld.dims}
    if v is not None and len(v) == mesh.nCells:
        cc = mesh.cell_centres()
        i0, i1 = int(np.nanargmin(v)), int(np.nanargmax(v))
        out.update({"min": float(v[i0]), "max": float(v[i1]), "mean": float(np.nanmean(v)),
                    "minAt": {"cell": i0, "location": cc[i0].tolist(), "near": DG.nearest_patch(c, cc[i0], CACHE)},
                    "maxAt": {"cell": i1, "location": cc[i1].tolist(), "near": DG.nearest_patch(c, cc[i1], CACHE)},
                    "nan": int(np.isnan(v).sum())})
    patches = []
    fc_area = None
    for b in mesh.boundary:
        pv = fld.patches.get(b["name"])
        if pv is None or b["nFaces"] == 0:
            continue
        sv = pm.Field.component(pv, comp)
        faces = np.arange(b["startFace"], b["startFace"] + b["nFaces"])
        tris, tf = mesh.triangulate(faces)
        P = mesh.points
        a = 0.5 * np.linalg.norm(np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]]), axis=1)
        area = np.bincount(tf, a, len(faces))
        A = float(area.sum())
        patches.append({"patch": b["name"], "type": fld.patch_types.get(b["name"]), "area": A,
                        "min": float(np.min(sv)), "max": float(np.max(sv)),
                        "areaAvg": float((sv * area).sum() / A) if A > 0 else None,
                        "sum": float(np.sum(sv))})   # for flux fields (phi) this is the total flow through the patch
    out["patches"] = patches
    return out


@route("GET", "/api/eng/summary")
def api_eng_summary(q, body):
    """Engineering summary: flow per patch and imbalance, averaged p / pt / U / T, dp inlet->outlet, y+, force preview."""
    import results_eng as RE
    c = need_case(q)
    t = resolve_time(c, q.get("time"))
    refs = json.loads(q["refs"]) if q.get("refs") else {}
    return RE.summary(c, t, CACHE, refs)


@route("POST", "/api/eng/forces")
def api_eng_forces(q, body):
    """Write system/myFoamEng_forces (forces + forceCoeffs) and return the solver step that evaluates it post-hoc."""
    import results_eng as RE
    c = need_case(body)
    t = resolve_time(c, body.get("time"))
    refs = body.get("refs") or {}
    sm = RE.summary(c, t, CACHE, refs)
    r = sm["ref"]
    if not r["wallPatches"]:
        raise ApiError(400, "Kuvvet için en az bir duvar yaması seçin")
    for k in ("Aref", "lRef", "magUInf"):
        if not r.get(k):
            raise ApiError(400, f"Referans değer eksik: {k}")
    app_name = fd.load(os.path.join(c, "system", "controlDict")).get_text(["application"])
    if not app_name:
        raise ApiError(400, "controlDict application tanımlı değil")
    content = RE.forces_dict(c, r, r["wallPatches"])
    p = CS.safe_join(c, RE.ENG_DICT)
    fd.write_text(p, fd.new_file_text("myFoamEng_forces", content, location="system"))
    for fo in RE.ENG_FOS:      # drop earlier results so the newest run is unambiguous
        shutil.rmtree(os.path.join(c, "postProcessing", fo), ignore_errors=True)
    return {"ok": True, "step": {"app": app_name, "args": ["-postProcess", "-dict", RE.ENG_DICT, "-time", str(t)],
                                 "name": f"{app_name} -postProcess (kuvvetler t={t})"}, "ref": r}


def _probe_regions(c, q):
    """Regions a point query looks in: the requested one, every split region of a multi-region case, or the global mesh."""
    r = str(q.get("region") or "")
    if r and r != "all":
        return [need_region(c, {"region": r})]
    if CH.is_multi_region(c):
        regs = [n for n in CH.region_names(c) if pm.exists(os.path.join(c, "constant", n, "polyMesh", "owner"))]
        if regs:
            return regs
    return [""]


@route("GET", "/api/probe")
def api_probe(q, body):
    c = need_case(q)
    t = resolve_time(c, q.get("time"))
    p = np.asarray(parse_vec3(q["point"]), float)
    best = None
    for r in _probe_regions(c, q):
        try:
            m = CACHE.mesh(c, t, r)
        except FileNotFoundError:
            continue
        ii, dd = m.nearest_cells(p)
        if best is None or float(dd[0]) < best[2]:
            best = (r, m, float(dd[0]), int(ii[0]))
    if best is None:
        raise ApiError(404, "Mesh bulunamadı")
    region, mesh, dist, i = best
    cc = mesh.cell_centres()
    vals = {}
    for f in (q.get("fields") or "").split(","):
        if not f:
            continue
        try:
            fld = load_field(c, t, f, mesh, region)
        except Exception:  # noqa  (field not in this region)
            continue
        if fld is not None and fld.internal is not None and len(fld.internal) == mesh.nCells:
            v = fld.internal[i]
            vals[f] = v.tolist() if hasattr(v, "tolist") else float(v)
    return {"cell": i, "centre": cc[i].tolist(), "distance": dist, "values": vals, "region": region}


@route("GET", "/api/lineplot")
def api_lineplot(q, body):
    """Field values along a line. In a multi-region case every sample takes the region whose nearest cell centre is
    closest, so one profile runs through solid and fluid alike (e.g. T across a heated wall)."""
    c = need_case(q)
    t = resolve_time(c, q.get("time"))
    a = np.asarray(parse_vec3(q["start"]), float)
    b = np.asarray(parse_vec3(q["end"]), float)
    n = min(int(q.get("n", 200)), 2000)
    pts = a + np.linspace(0, 1, n)[:, None] * (b - a)
    regs = []
    for r in _probe_regions(c, q):
        try:
            m = CACHE.mesh(c, t, r)
        except FileNotFoundError:
            continue
        idx, dist = m.nearest_cells(pts)      # grid-binned exact nearest cell centre
        mn, mx = m.bounds()
        h = (np.prod(np.maximum(np.array(mx) - np.array(mn), 1e-12)) / max(m.nCells, 1)) ** (1 / 3)
        regs.append((r, m, idx, np.asarray(dist, float), h))
    if not regs:
        raise ApiError(404, "Mesh bulunamadı")
    D = np.vstack([x[3] for x in regs])
    who = np.argmin(D, axis=0)
    best = D[who, np.arange(n)]
    H = np.array([x[4] for x in regs])[who]
    inside = best < 3 * H                    # discard points outside the domain (far from any cell centre)
    s_arr = np.linalg.norm(pts - a, axis=1)
    out = {"s": s_arr.tolist(), "inside": inside.tolist(), "fields": {}}
    if len(regs) > 1:
        out["regions"] = [regs[k][0] for k in who.tolist()]
    for f in (q.get("fields") or "U").split(","):
        cols = {}
        for k, (r, m, idx, _d, _h) in enumerate(regs):
            sel = who == k
            if not sel.any():
                continue
            try:
                fld = load_field(c, t, f, m, r)
            except Exception:  # noqa  (field not in this region)
                continue
            if fld is None or fld.internal is None or len(fld.internal) != m.nCells:
                continue
            v = fld.internal[idx]
            if v.ndim == 2:
                mag = np.linalg.norm(v, axis=1)
                parts = [(f + "_mag", mag)] + [(f + "_" + ax, v[:, j]) for j, ax in enumerate("xyz"[:v.shape[1]])]
            else:
                parts = [(f, v)]
            for key, arr in parts:
                col = cols.setdefault(key, np.full(n, np.nan))
                col[sel] = arr[sel]
        for key, col in cols.items():
            out["fields"][key] = [None if not np.isfinite(x) else float(x) for x in col]
    return out


@route("GET", "/api/surface/info")
def api_surface_info(q, body):
    c = need_case(q)
    s = SF.read_any(CS.safe_join(c, q["path"]))
    info = s.info()
    # multi-region CAD export: the interface is in the file once, so three faces meet along its rims (non-manifold on
    # purpose). Such a surface counts as watertight when it has no open edge.
    try:
        cad = CH.load_meta(c).get("cad")
        if isinstance(cad, dict) and cad.get("file") == os.path.basename(q["path"]):
            info["multiRegion"] = True
            # the divergence-theorem volume is meaningless with an internal sheet: use the CAD region volumes
            vols = [v.get("volume") or 0 for v in (cad.get("regions") or {}).values()]
            info["volume"] = sum(vols) if vols and not info["openEdges"] else None
    except Exception:  # noqa
        pass
    return info


@route("POST", "/api/surface/backup")
def api_surface_backup(q, body):
    """Copy a triSurface file to the case history before an in-place operation (transform / orient / clean)."""
    c = need_case(body)
    rel = body["path"]
    if not rel.replace("\\", "/").startswith("constant/triSurface/"):
        raise ApiError(400, "yalnızca constant/triSurface dosyaları")
    return {"ok": CS.backup(c, rel) is not None}


# --- CAD (web/js/cad): parametric models in <case>/cad/<name>.json, export to constant/triSurface ----------------

def _cad_name(name):
    n = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name or "").strip()).strip("._")
    if not n:
        raise ApiError(400, "model adı gerekli")
    return n[:80]


@route("GET", "/api/cad/list")
def api_cad_list(q, body):
    c = need_case(q)
    d = os.path.join(c, "cad")
    out = []
    if os.path.isdir(d):
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".json"):
                p = os.path.join(d, fn)
                out.append({"name": fn[:-5], "mtime": os.path.getmtime(p), "size": os.path.getsize(p)})
    return {"models": out}


@route("GET", "/api/cad/model")
def api_cad_model(q, body):
    c = need_case(q)
    p = os.path.join(c, "cad", _cad_name(q.get("name")) + ".json")
    if not os.path.isfile(p):
        raise ApiError(404, "model yok")
    with open(p, encoding="utf-8") as f:
        return {"model": json.load(f), "mtime": os.path.getmtime(p)}


@route("POST", "/api/cad/save")
def api_cad_save(q, body):
    c = need_case(body)
    name = _cad_name(body.get("name"))
    model = body.get("model")
    if not isinstance(model, dict) or not isinstance(model.get("nodes"), list):
        raise ApiError(400, "geçersiz model")
    d = os.path.join(c, "cad")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name + ".json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(model, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    _cad_history(c, name, p, body.get("checkpoint"), body.get("label"))
    return {"ok": True, "name": name, "mtime": os.path.getmtime(p)}


CAD_HIST_KEEP = 10          # versions kept per model
CAD_HIST_EVERY = 300        # seconds between automatic versions


def _cad_hist_dir(c, name):
    return os.path.join(c, "cad", ".history", name)


def _cad_history(c, name, p, checkpoint=False, label=None):
    """Light version history of a CAD model: at most one automatic copy per 5 minutes of edits + explicit save points."""
    try:
        d = _cad_hist_dir(c, name)
        os.makedirs(d, exist_ok=True)
        files = sorted(f for f in os.listdir(d) if f.endswith(".json"))
        now = time.time()
        last = os.path.getmtime(os.path.join(d, files[-1])) if files else 0
        if not (checkpoint or now - last >= CAD_HIST_EVERY):
            return
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + "-%03d" % (int(now * 1000) % 1000)
        tag = "-nokta" if checkpoint else ""
        shutil.copy2(p, os.path.join(d, stamp + tag + ".json"))
        if label and checkpoint:
            with open(os.path.join(d, stamp + tag + ".label"), "w", encoding="utf-8") as f:
                f.write(str(label)[:80])
        files = sorted(f for f in os.listdir(d) if f.endswith(".json"))
        for old in files[:-CAD_HIST_KEEP]:
            for ext in (".json", ".label"):
                try:
                    os.remove(os.path.join(d, old[:-5] + ext))
                except OSError:
                    pass
    except OSError:
        pass


@route("GET", "/api/cad/history")
def api_cad_history(q, body):
    c = need_case(q)
    d = _cad_hist_dir(c, _cad_name(q.get("name")))
    out = []
    if os.path.isdir(d):
        for f in sorted(os.listdir(d), reverse=True):
            if not f.endswith(".json"):
                continue
            lab = ""
            lp = os.path.join(d, f[:-5] + ".label")
            if os.path.isfile(lp):
                with open(lp, encoding="utf-8") as fh:
                    lab = fh.read()
            fp = os.path.join(d, f)
            out.append({"id": f, "time": os.path.getmtime(fp), "size": os.path.getsize(fp), "checkpoint": f.endswith("-nokta.json"), "label": lab})
    return {"versions": out}


@route("GET", "/api/cad/history_model")
def api_cad_history_model(q, body):
    c = need_case(q)
    p = os.path.join(_cad_hist_dir(c, _cad_name(q.get("name"))), os.path.basename(q.get("id") or ""))
    if not os.path.isfile(p):
        raise ApiError(404, "sürüm yok")
    with open(p, encoding="utf-8") as f:
        return {"model": json.load(f)}


@route("POST", "/api/cad/delete")
def api_cad_delete(q, body):
    c = need_case(body)
    p = os.path.join(c, "cad", _cad_name(body.get("name")) + ".json")
    if os.path.isfile(p):
        os.remove(p)
    return {"ok": True}


def _cad_sent(c, name, model=None):
    """cad/.exported/<name>.json: copy of the model a single-surface export (cad/export) sent, i.e. the model the case's
    surface was built from. A Parametric Study regenerates its geometries from it (study.py); any other export of the
    model (separate parts, regions, or one without the model) removes it."""
    if not name:
        return
    p = os.path.join(c, "cad", ".exported", _cad_name(name) + ".json")
    if not isinstance(model, dict):
        if os.path.isfile(p):
            os.remove(p)
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(model, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


@route("POST", "/api/cad/export")
def api_cad_export(q, body):
    """Write the CAD result (multi-solid ASCII STL built in the browser) to constant/triSurface/<file>.stl, with the
    2D slice record (twoD) and the zone bodies (zones: refinement / MRF / porous STLs + their dictionaries, cadzones)."""
    c = need_case(body)
    fname = _cad_name(body.get("file") or body.get("name"))
    if not fname.lower().endswith(".stl"):
        fname += ".stl"
    pkg = {"file": fname, "stl": body.get("stl") or "", "twoD": body.get("twoD"), "zones": body.get("zones") or [],
           "model": body.get("name")}
    try:
        pkg = CZ.check_package(pkg)         # everything is checked before anything is written
        r = CZ.apply_package(c, pkg)
    except ValueError as e:
        raise ApiError(400, str(e))
    if isinstance(body.get("model"), dict) and body.get("name"):
        api_cad_save(q, {"case": body["case"], "name": body["name"], "model": body["model"]})
    _cad_sent(c, body.get("name"), body.get("model"))
    return {"ok": True, **r}


@route("POST", "/api/cad/export_parts")
def api_cad_export_parts(q, body):
    """Write several STL files at once (one per top-level body): parts = [{file, stl}, ...]."""
    c = need_case(body)
    out = []
    for part in body.get("parts") or []:
        fname = _cad_name(part.get("file"))
        if not fname.lower().endswith(".stl"):
            fname += ".stl"
        stl = part.get("stl") or ""
        if not stl.lstrip().startswith("solid"):
            raise ApiError(400, "STL verisi yok: " + fname)
        rel = "constant/triSurface/" + fname
        p = CS.safe_join(c, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if os.path.exists(p):
            CS.backup(c, rel)
        with open(p, "w", encoding="ascii", errors="replace", newline="\n") as f:
            f.write(stl)
        inf = SF.read_any(p).info()
        out.append({"path": rel, "file": fname, "info": inf})
    if out:
        M2.clear_record(c)          # separate files are a 3D export: it ends a 2D set-up
        CZ.clear(c)                 # … and the zone bodies of an earlier single-surface export
    if isinstance(body.get("model"), dict) and body.get("name"):
        api_cad_save(q, {"case": body["case"], "name": body["name"], "model": body["model"]})
    _cad_sent(c, body.get("name"))
    return {"ok": True, "files": out}


@route("POST", "/api/cad/export_regions")
def api_cad_export_regions(q, body):
    """Multi-region CAD export in one step: the multi-solid STL (every interface exactly once) goes to
    constant/triSurface, the region list (name, kind, seed point inside the body) becomes the case's region set-up.
    A single-region case is converted to CHT in place when body.convert = {solver, simType, model} is given."""
    c = need_case(body)
    items = body.get("regions") or []
    if len(items) < 2:
        raise ApiError(400, "Çok bölgeli dışa aktarım için en az iki bölge gerekli")
    fname = _cad_name(body.get("file") or body.get("name"))
    if not fname.lower().endswith(".stl"):
        fname += ".stl"
    stl = body.get("stl") or ""
    if not stl.lstrip().startswith("solid"):
        raise ApiError(400, "STL verisi yok")
    for r in items:
        pt = r.get("point")
        if not (isinstance(pt, (list, tuple)) and len(pt) == 3 and all(isinstance(x, (int, float)) and math.isfinite(x) for x in pt)):
            raise ApiError(400, f"{r.get('name')}: bölgenin içinde bir nokta gerekli")
    try:
        norm = CH.normalise_regions(items)
    except CH.ChtError as e:
        raise ApiError(400, str(e))
    # the record of the export (thickness, volume and patch names per region, interfaces): parsed before anything is
    # written, so that a malformed request cannot leave a half converted case behind
    try:
        cad_regs = {}
        for r in items:
            cad_regs[str(r.get("name"))] = {"gap": T.fnum(r.get("gap", 0), 0), "volume": T.fnum(r.get("volume", 0), 0),
                                            "patches": [str(x) for x in list(r.get("patches") or [])][:200]}
        cad_ifaces = [{"name": str(i["name"]), "a": str(i["a"]), "b": str(i["b"]), "area": T.fnum(i.get("area", 0), 0)}
                      for i in list(body.get("interfaces") or [])][:200]
    except (TypeError, KeyError, AttributeError):
        raise ApiError(400, "Bölge / arayüz listesi biçimi geçersiz")
    app = DG.case_app(c)
    is_cht = CH.is_cht_app(app)
    conv = body.get("convert") if isinstance(body.get("convert"), dict) else None
    if JM.running_for(c):      # a mesh job would go on with half of the old and half of the new files
        raise ApiError(409, "Vakada çalışan bir iş var: bitmesini bekleyin ya da durdurun")
    if not is_cht:
        if not conv:
            raise ApiError(409, "Bu vaka tek bölgeli: çok bölgeli dışa aktarım için vakanın çok bölgeli (CHT) vakaya dönüştürülmesi gerekir.")
        if conv.get("solver") not in CH.CHT_SOLVERS:
            raise ApiError(400, "Çözücü chtMultiRegionSimpleFoam ya da chtMultiRegionFoam olmalı")
        if (conv.get("simType") or "RAS") not in ("RAS", "laminar") or not isinstance(conv.get("model") or "", str) \
                or (conv.get("model") or "kOmegaSST") not in C.RAS_MODELS:
            raise ApiError(400, "Akış türü 'RAS' ya da 'laminar', model bilinen bir RAS modeli olmalı")
        times = [n for n in pm.time_dirs(c) if float(n) != 0]
        for d in sorted(os.listdir(c)):         # results of a parallel run that were never reconstructed
            if re.match(r"processor\d+$", d) and os.path.isdir(os.path.join(c, d)):
                times += [f"{d}/{n}" for n in pm.time_dirs(os.path.join(c, d)) if float(n) != 0][:2]
        if times and not conv.get("clearResults"):
            raise ApiError(409, "Vakada tek bölgeli çözüm sonuçları var (" + ", ".join(times[:6])
                           + "): dönüştürmek için silinmeleri gerekir.")
    # the snapshot before a conversion is the way back to the single-region set-up: always taken; later exports into
    # the converted case use the ordinary rate limit, so that iterating on the model does not push it out
    SNAP.auto(c, "Çok bölgeli CAD dışa aktarımı öncesi", force=not is_cht)
    bk = lambda rel: CS.backup(c, rel)  # noqa: E731
    rel = "constant/triSurface/" + fname
    p = CS.safe_join(c, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p):
        CS.backup(c, rel)
    with open(p, "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write(stl)
    M2.clear_record(c)          # a multi-region export ends a 2D set-up
    CZ.clear(c)                 # … and zone bodies (no cellZone roles in a multi-region model)
    info = SF.read_any(p).info()
    out = {"ok": True, "path": rel, "file": fname, "info": info, "converted": False, "removedRegions": []}
    try:
        if not is_cht:
            # a single-region decomposition is useless to the multi-region solver (and "continue from processor*"
            # would be offered for it): processor folders always go, time folders when the dialog said so
            CS.clean(c, ["times", "processors"] if conv.get("clearResults") else ["processors"])
            sim = conv.get("simType") or "RAS"
            res = CH.convert_case(c, conv["solver"], norm, sim, conv.get("model") or "kOmegaSST", backup=bk)
            out.update(converted=True, solver=conv["solver"], written=res["written"], removed=res["removed"])
        else:
            old = CH.load_meta(c).get("regions") or {}
            known = {r["name"]: r["kind"] for r in CH.regions(c)}
            merged = []
            for r in norm:
                prev = old.get(r["name"]) if known.get(r["name"]) == r["kind"] else None
                if prev:                     # same region as before: keep its material, initial temperature and heat source
                    r = dict(r, material=prev.get("material", r["material"]), T0=prev.get("T0", r["T0"]), power=prev.get("power", r["power"]))
                merged.append(r)
            out["removedRegions"] = [n for n in known if n not in {r["name"] for r in norm}]
            rest = CH.load_meta(c).get("rest")
            if rest not in [r["name"] for r in merged if r["kind"] == "fluid"]:      # the old "remaining cells" region is gone
                rest = next((r["name"] for r in merged if r["kind"] == "fluid"), "")
            out["written"] = CH.update_regions(c, app, merged, rest, backup=bk)
            out["solver"] = app
    except CH.ChtError as e:
        raise ApiError(400, str(e))
    # cellZones of an older set-up (the solid boxes of the template, made by topoSet) would be laid over the zones
    # snappyHexMesh makes from the region points: the dictionary is put aside
    tsd = os.path.join(c, "system", "topoSetDict")
    try:
        if os.path.exists(tsd) and re.search(r"cellZoneSet|setToCellZone", open(tsd, encoding="utf-8", errors="replace").read()):
            bk("system/topoSetDict")
            os.remove(tsd)
            out["removedTopoSet"] = True
    except OSError:
        pass
    gaps = [v["gap"] for v in cad_regs.values() if v["gap"] > 0]
    CH.set_cad(c, {"file": fname, "model": body.get("name"), "regions": cad_regs, "minGap": min(gaps) if gaps else 0,
                   "interfaces": cad_ifaces, "time": time.time(), "sig": CH.file_sig(p)})
    if isinstance(body.get("model"), dict) and body.get("name"):
        api_cad_save(q, {"case": body["case"], "name": body["name"], "model": body["model"]})
    _cad_sent(c, body.get("name"))
    CACHE.invalidate(c)
    out["snappyStale"] = CH.snappy_stale(c, CH.load_meta(c).get("cad"))
    out["hasMesh"] = pm.exists(os.path.join(c, "constant", "polyMesh", "owner"))
    return out


@route("GET", "/api/cad/surface")
def api_cad_surface(q, body):
    """Triangulated surface in full precision (for CAD 'STL içe aktarma' nodes)."""
    c = need_case(q)
    rel = q["path"]
    p = CS.safe_join(c, rel)
    if not os.path.isfile(p):
        raise ApiError(404, "dosya yok")
    s = SF.read_any(p)
    if len(s.tris) > 400000:
        raise ApiError(413, f"{len(s.tris)} üçgen: CAD içe aktarma için çok büyük (en fazla 400 000)")
    return {"path": rel, "version": os.path.getmtime(p), "points": s.points.tolist(), "tris": s.tris.tolist(),
            "regionIds": s.region_ids.tolist(), "regions": s.regions, "bounds": list(s.bounds())}


def _snappy_surfaces(c, files=None):
    """Closed-surface candidates for locationInMesh (locate.py: zone bodies excluded)."""
    return LOC.snappy_surfaces(c, files)


def _background_box(c):
    """(min, max, source, uniform-cells) of the background mesh: blockMeshDict, else the current mesh."""
    return LOC.background_box(c, lambda: CACHE.mesh(c).bounds())


@route("POST", "/api/locate")
def api_locate(q, body):
    """Suggest locationInMesh. With pick={point, dir} the point is placed from a click on a surface
    (into the wall for internal flow, away from it for external flow)."""
    c = need_case(body)
    try:
        return LOC.suggest(c, body.get("mode", "external"), body.get("files"), body.get("pick"), lambda: CACHE.mesh(c).bounds())
    except LOC.LocateError as e:
        raise ApiError(e.code, str(e))


def _slice2d(c):
    """(z0, z1) of a 2D slice whose background box is set up (mesh2d), else None."""
    return LOC.slice2d(c)


@route("POST", "/api/locate/check")
def api_locate_check(q, body):
    """Where does a locationInMesh candidate lie (inside which surfaces / the background box, wall distance)?"""
    c = need_case(body)
    p = body.get("point")
    if isinstance(p, str):
        p = T.parse_vec(p)
    if not p or len(p) != 3:
        raise ApiError(400, "point (x y z) gerekli")
    surfs = _snappy_surfaces(c, body.get("files"))
    bg = _background_box(c)
    res = SF.location_check(surfs, p, (bg[0], bg[1]) if bg else None, bg[3] if bg else None, skip_z=_slice2d(c))
    res["box"] = [bg[0], bg[1]] if bg else None
    res["boxSource"] = bg[2] if bg else None
    res["surfaces"] = [s.name for s in surfs]
    res["closed"] = {s.name: s.edges_count()["open"] == 0 for s in surfs}
    res["intent"] = MD.get_intent(c)
    res["intentMismatch"] = bool(res["intent"] and ((res["intent"] == "external") == bool(res["inside"])) and bool(surfs))
    return res


# --- mesh diagnostics (server/meshdiag.py) ---------------------------------------------

@route("POST", "/api/mesh/intent")
def api_mesh_intent(q, body):
    """Remember what the user wants to keep (external = around the body, internal = inside) for post-mesh sanity checks."""
    c = need_case(body)
    try:
        return {"mode": MD.set_intent(c, body.get("mode"))}
    except ValueError as e:
        raise ApiError(400, str(e))


def _zspan(surfs):
    """z extent of 2D slice surfaces: the slice itself or snappy's stretched cap-free copy (area / extent = perimeter)."""
    b = [s.bounds() for s in surfs]
    return max(x[1][2] for x in b) - min(x[0][2] for x in b)


@route("POST", "/api/mesh/estimate")
def api_mesh_estimate(q, body):
    """Cell-count estimate: explicit wizard parameters, or (fromDict) from the case's snappyHexMeshDict + blockMesh box."""
    c = need_case(body)
    surfs = _snappy_surfaces(c, body.get("files"))
    if not surfs:
        raise ApiError(400, "Geometri yok")
    bg = body.get("bg")
    if not bg:
        b = _background_box(c)
        if not b or not b[3]:
            raise ApiError(400, "Arka plan kutusu (tek bloklu, tekdüze blockMeshDict) yok")
        bg = {"mn": b[3][0], "mx": b[3][1], "cells": b[3][2]}
    if body.get("fromDict"):
        est, info = MD.estimate_from_case(c, surfs, bg, body.get("mode"), two_d=_zspan(surfs) if M2.status(c)["dicts"] else None)
        est["settings"] = info
        return est
    lv = body.get("level") or [2, 3]
    rec = M2.get_record(c) if body.get("twoD") else None
    if rec:   # 2D slice: its back / front caps lie outside the background box; far field as below
        sd = MD.surface_data(surfs, lambda s: MD.coarse_regions(s) | {"front", "back"})
        return MD.estimate_2d(sd, int(lv[0]), int(lv[1]), body.get("nBetween") or 3, int(body.get("layers") or 0), bg,
                              _zspan(surfs), regions=body.get("regions"))
    # flow-domain far-field faces (sides/inlet/outlet…) are left at level (0 0) by the wizard
    sd = MD.surface_data(surfs)
    return MD.estimate(sd, int(lv[0]), int(lv[1]), int(body.get("feature") or 0), body.get("nBetween") or 3, int(body.get("layers") or 0),
                       bg, body.get("mode") or MD.get_intent(c) or "external", regions=body.get("regions"))


@route("GET", "/api/mesh/diag")
def api_mesh_diag(q, body):
    """Mesh panel after meshing: layer table (+ first-cell Δy₁ range per wall), snappy issues, region/leak check, run history."""
    c = need_case(q)
    out = {"intent": MD.get_intent(c), "history": MD.history(c), "layers": MD.layer_rows(c), "walls": [], "issues": [], "region": None}
    try:
        out["issues"] = MD.analyze_snappy(c)
    except Exception:  # noqa
        pass
    try:
        mesh = CACHE.mesh(c)
    except FileNotFoundError:
        return out
    for w in MO.wall_stats(mesh):
        out["walls"].append({"patch": w["patch"], "hMin": w.get("hMin"), "hMean": w.get("hMean"), "hMax": w.get("hMax")})
    surfs = _snappy_surfaces(c)
    bg = _background_box(c)
    if surfs and bg and bg[2] == "blockMeshDict":
        b = np.array([s.bounds() for s in surfs])
        mn, mx = mesh.bounds()
        mvol = None
        try:
            cl = os.path.join(c, "logs", "log.checkMesh")
            if os.path.exists(cl) and os.path.getmtime(cl) >= pm.mtime(os.path.join(mesh.dir, "faces")) - 5:
                with open(cl, errors="replace") as f:
                    mvol = (logparse.parse_checkmesh(f.read()).get("stats") or {}).get("totalVolume")
        except Exception:  # noqa
            mvol = None
        svol = sum(s_.volume() for s_ in surfs if s_.edges_count()["open"] == 0) or None
        try:
            multi = fd.load(os.path.join(c, "system", "snappyHexMeshDict")).get(["castellatedMeshControls", "locationsInMesh"]) is not None
        except Exception:  # noqa
            multi = False
        # multi-region: one seed per region, the surface holds internal interface sheets (no meaningful enclosed
        # volume) and the advice below is about a single locationInMesh; the region check (chtCheck) covers it instead
        if not multi:
            out["region"] = MD.region_check(c, mn, mx, b[:, 0].min(0), b[:, 1].max(0), bg[0], bg[1], mesh_volume=mvol, surf_volume=svol)
    return out


# --- jobs ---------------------------------------------------------------------------

@route("POST", "/api/run")
def api_run(q, body):
    c = need_case(body)
    steps = body.get("steps") or []
    if not steps:
        raise ApiError(400, "adım yok")
    for s in steps:
        if s.get("script"):
            # a tutorial's own run script (Allrun.pre sets up multi-region cases with changeDictionary…), run by the
            # bundled bash; only the case's top-level Allrun*/Allclean files are accepted
            name = str(s.pop("script"))
            if not re.fullmatch(r"(Allrun|Allclean)([.\-][A-Za-z0-9_-]+)?", name) or not os.path.isfile(os.path.join(c, name)):
                raise ApiError(400, f"Betik bulunamadı: {name}")
            s["app"] = os.path.join(c, name)
            s.setdefault("name", name)
            s.setdefault("log", f"log.{name}")
            continue
        if s.get("app") and s["app"] not in FE.apps() and s["app"] not in ("foamDictionary",) and not FE.which(s["app"]):
            raise ApiError(400, f"Uygulama bulunamadı: {s['app']}")
    # a fresh mesh invalidates mesher info fields (cellLevel, nSurfaceLayers...) left in 0/ by an earlier
    # snappyHexMesh -overwrite; they make decomposePar/solvers fail with a size mismatch → drop them first
    if any(s.get("app") in MESH_GENERATORS for s in steps) and not any(s.get("fn") == "cleanInfoFields" for s in steps):
        first = next(i for i, s in enumerate(steps) if s.get("app") in MESH_GENERATORS)
        steps = steps[:first] + [{"fn": "cleanInfoFields", "name": "eski mesh bilgi alanlarını temizle"}] + steps[first:]
    if body.get("meshReport", True):
        steps = with_mesh_report(steps)
    try:
        job = JM.submit(c, steps, body.get("title"))
    except RuntimeError as e:
        raise ApiError(409, str(e))
    CACHE.invalidate(c)
    return job.info()


@route("POST", "/api/jobs/stop")
def api_job_stop(q, body):
    ok = JM.stop(body["id"], body.get("mode", "write"))
    return {"ok": ok}


@route("GET", "/api/jobs")
def api_jobs(q, body):
    return {"jobs": JM.list(q.get("case"))}


@route("GET", "/api/job")
def api_job(q, body):
    j = JM.get(q["id"])
    if not j:
        raise ApiError(404, "İş yok")
    d = j.info(full=True)
    if q.get("step") is not None:
        i = int(q["step"])
        if 0 <= i < len(j.steps):
            d["monitor"] = j.steps[i].monitor.snapshot()
    # convergence verdict of the (last started) solver step
    try:
        import convergence as CV
        cand = [s for s in j.steps if s.app and s.app.endswith("Foam") and s.status != "pending" and "-postProcess" not in s.args]
        if cand:
            st = cand[-1]
            d["convergence"] = CV.summary(j.case, st.monitor, st.app, running=(st.status == "running"), rc=st.rc)
            d["convergence"]["step"] = st.name
    except Exception as e:  # noqa
        d["convergence"] = {"error": str(e)}
    return d


@route("GET", "/api/log/monitor")
def api_log_monitor(q, body):
    c = need_case(q)
    p = CS.safe_join(c, q["path"])
    app = None
    m = re.search(r"log[.-](\w+)", os.path.basename(p))
    if m:
        app = m.group(1)
    segs = logparse.log_segments(p)
    if q.get("merge") == "1" and len(segs) > 1:
        names = [os.path.basename(x) for x in segs]
        out = logparse.merge_snapshots([logparse.cached_snapshot(x, app) for x in segs], names)
    else:
        out = logparse.cached_snapshot(p, app)
    out["nSegments"] = len(segs)
    return out


# --- diagnostics ------------------------------------------------------------------------

@route("POST", "/api/validate")
def api_validate(q, body):
    c = need_case(body)
    t0 = time.time()
    issues = VD.validate(c, CACHE)
    return {"issues": issues, "time": round(time.time() - t0, 3)}


@route("POST", "/api/diagnose")
def api_diagnose(q, body):
    c = need_case(body)
    issues = []
    jid = body.get("job")
    if jid:
        j = JM.get(jid)
        if not j:
            raise ApiError(404, "İş yok")
        for st in j.steps:
            if st.status in ("failed", "stopped") or (st.status == "done" and st.app and (
                    st.app.endswith("Foam") or st.app == "snappyHexMesh" or st.monitor.fatal)):
                if st.app == "checkMesh":
                    continue
                issues.extend([dict(i, step=st.name) for i in DG.analyze_run(c, st.monitor, st.rc, st.app, CACHE)])
            if st.app == "checkMesh" and st.status in ("done", "failed"):
                p = os.path.join(c, "logs", st.log)
                if os.path.exists(p):
                    with open(p, errors="replace") as f:
                        issues.extend([dict(i, step=st.name) for i in DG.analyze_checkmesh(c, logparse.parse_checkmesh(f.read()))])
    elif body.get("log"):
        p = CS.safe_join(c, body["log"])
        name = os.path.basename(p)
        with open(p, errors="replace") as f:
            text = f.read()
        if "checkMesh" in name:
            issues.extend(DG.analyze_checkmesh(c, logparse.parse_checkmesh(text)))
        else:
            m = re.search(r"log[.-](\w+)", name)
            mon = logparse.LogMonitor(m.group(1) if m else None)
            mon.feed(text.splitlines())
            mon.finish()
            rc = -8 if mon.signals else (1 if mon.fatal else 0)
            issues.extend(DG.analyze_run(c, mon, rc, mon.app, CACHE))
    return {"issues": issues}


@route("POST", "/api/action")
def api_action(q, body):
    """Execute a fix action from the diagnostics engine."""
    c = need_case(body)
    a = body.get("action")
    P = body.get("params") or {}
    region = need_region(c, dict(P, **body))
    rsys = (lambda n: f"system/{region}/{n}") if region else (lambda n: f"system/{n}")
    if a == "restore0":
        CS.restore0(c)
        return {"ok": True, "message": "0.orig → 0 kopyalandı"}
    if a == "ensureLibs":
        added = UL.ensure_libs(c, P.get("libs") or [], backup=lambda rel: CS.backup(c, rel))
        return {"ok": True, "message": ("libs: " + ", ".join(f"lib{x}.so" for x in added) + " eklendi") if added else "Zaten yüklü"}
    if a == "removeLibs":
        UL.remove_libs(c, P.get("libs") or [], backup=lambda rel: CS.backup(c, rel))
        return {"ok": True, "message": "libs listesinden kaldırıldı"}
    if a == "devBuild":
        try:
            p = DV.safe_project(FE, P.get("project"))
        except DV.DevError as e:
            raise ApiError(400, str(e))
        job = _dev_build_job(p, "build")
        return {"ok": True, "message": f"Derleme başlatıldı: {os.path.basename(p)}", "job": job.info()}
    if a == "createField" and region:
        rep = CH.setup_fields(c, only=[region], backup=lambda rel: CS.backup(c, rel)).get(region) or {}
        return {"ok": True, "message": f"{region}: " + (", ".join(rep.get("created", []) + rep.get("completed", [])) or "eksik alan yok")}
    if a == "chtFields":
        rep = CH.setup_fields(c, backup=lambda rel: CS.backup(c, rel))
        return {"ok": True, "message": "; ".join(f"{k}: {len(v.get('created', []))} yeni, {len(v.get('completed', []))} tamamlandı"
                                                 for k, v in rep.items() if "skipped" not in v) or "bölge mesh'i yok", "report": rep}
    if a == "createField":
        f = P.get("field") or body.get("field")
        app = DG.case_app(c) or "simpleFoam"
        fam = T.family(app)
        try:
            tp = fd.load(os.path.join(c, "constant/turbulenceProperties")).to_json()
            sim = tp.get("simulationType", "laminar")
            model = (tp.get("RAS") or {}).get("RASModel") or (tp.get("LES") or {}).get("LESModel")
        except Exception:  # noqa
            sim, model = "laminar", None
        bnd = {}
        for b in _patches(c) or []:
            if b["type"] in C.CONSTRAINT_TYPES:
                bnd[b["name"]] = {"type": b["type"]}
                continue
            role = T.guess_role(b["name"], b["type"]) or ("wall" if b["type"] == "wall" else "outflow")
            bnd[b["name"]] = T.bc_for_role(role, f, fam, None, sim, model)
        internal = None
        if f in ("k", "epsilon", "omega", "nuTilda"):
            internal = f"uniform {T.fmt(T.turbulence_values(1.0, 0.05, 0.05)[f])}"
        zdir = "0" if os.path.isdir(os.path.join(c, "0")) else "0.orig"
        p = os.path.join(c, zdir, f)
        fd.write_text(p, T.field_file(f, fam, bnd, internal))
        return {"ok": True, "message": f"{zdir}/{f} oluşturuldu"}
    if a == "schemesPreset":
        app = DG.case_app(c)
        p = os.path.join(c, rsys("fvSchemes"))
        CS.backup(c, rsys("fvSchemes"))
        preset = P.get("preset") or body.get("preset", "robust")
        Pr = C.SCHEME_PRESETS[preset]
        doc = fd.load(p)
        j = doc.to_json()
        steady = "steadyState" in (j.get("ddtSchemes") or {}).get("default", "")
        b = (lambda s: s) if steady else (lambda s: s.replace("bounded ", ""))
        ops = [{"op": "set", "path": ["gradSchemes", "default"], "value": Pr["grad"]},
               {"op": "set", "path": ["laplacianSchemes", "default"], "value": Pr["lap"]},
               {"op": "set", "path": ["snGradSchemes", "default"], "value": Pr["sn"]}]
        for k, v in (j.get("divSchemes") or {}).items():
            if not isinstance(v, str) or v.startswith("$") or k == "default" or "dev" in k or k in ("div(phirb,alpha)",):
                continue
            if k in ("div(phi,U)", "div(rhoPhi,U)"):
                ops.append({"op": "set", "path": ["divSchemes", k], "value": b(Pr["U"])})
            elif k == "turbulence" or k.startswith("div(phi,"):
                if k.startswith("div(phi,alpha"):
                    continue
                ops.append({"op": "set", "path": ["divSchemes", k], "value": b(Pr["turb"] if k == "turbulence" else Pr["scalar"])})
        doc.apply(ops)
        fd.save(doc)
        return {"ok": True, "message": f"Şemalar '{Pr['label']}' olarak ayarlandı"}
    if a == "halveDeltaT":
        p = os.path.join(c, "system/controlDict")
        CS.backup(c, "system/controlDict")
        doc = fd.load(p)
        dt = T.fnum(doc.get_text(["deltaT"], "1"), 1)
        doc.set(["deltaT"], T.fmt(dt / 2))
        fd.save(doc)
        return {"ok": True, "message": f"deltaT = {dt / 2:g}"}
    if a == "nonOrthoFix":
        p = os.path.join(c, rsys("fvSchemes"))
        CS.backup(c, rsys("fvSchemes"))
        doc = fd.load(p)
        doc.apply([{"op": "set", "path": ["laplacianSchemes", "default"], "value": "Gauss linear limited corrected 0.33"},
                   {"op": "set", "path": ["snGradSchemes", "default"], "value": "limited corrected 0.33"}])
        fd.save(doc)
        sp = os.path.join(c, rsys("fvSolution"))
        sdoc = fd.load(sp)
        for algo in ("SIMPLE", "PIMPLE", "PISO"):
            if sdoc.get([algo]) is not None:
                sdoc.set([algo, "nNonOrthogonalCorrectors"], "2")
        CS.backup(c, rsys("fvSolution"))
        fd.save(sdoc)
        return {"ok": True, "message": "laplacian/snGrad sınırlı düzeltme + nNonOrthogonalCorrectors 2"}
    if a == "patchType":
        brel = f"constant/{region}/polyMesh/boundary" if region else "constant/polyMesh/boundary"
        bp = os.path.join(c, brel)
        CS.backup(c, brel)
        doc = fd.load(bp)
        patch = P.get("patch") or body.get("patch")
        typ = P.get("type") or body.get("type")
        doc.set(["__list__", "@" + patch, "type"], typ)
        if doc.get(["__list__", "@" + patch, "inGroups"]) is not None:
            doc.delete(["__list__", "@" + patch, "inGroups"])
        fd.save(doc)
        CACHE.invalidate(c)
        if (P.get("syncFields") or body.get("syncFields")) and typ in C.CONSTRAINT_TYPES:
            zdir = "0" if os.path.isdir(os.path.join(c, "0")) else "0.orig"
            if region:
                zdir = f"{zdir}/{region}"
            for f in pm.field_names(c, zdir):
                fp = os.path.join(c, zdir, f["name"])
                try:
                    fdoc = fd.load(fp)
                    if fdoc.get(["boundaryField", patch]) is not None:
                        CS.backup(c, f"{zdir}/{f['name']}")
                        fdoc.set(["boundaryField", patch], {"type": typ})
                        fd.save(fdoc)
                except Exception:  # noqa
                    pass
        return {"ok": True, "message": f"{patch} → {typ}"}
    if a == "renamePatch":
        src, dst = P.get("from"), re.sub(r"[^\w.:-]+", "_", P.get("to") or "")
        if not src or not dst:
            raise ApiError(400, "kaynak ve hedef ad gerekli")
        bp = os.path.join(c, "constant/polyMesh/boundary")
        CS.backup(c, "constant/polyMesh/boundary")
        txt, codec = fd.read_text(bp)
        rx = re.compile(r"(^[ \t]*)" + re.escape(src) + r"([ \t]*\n[ \t]*\{)", re.M)
        if not rx.search(txt):
            raise ApiError(404, f"yama bulunamadı: {src}")
        txt = rx.sub(lambda m: m.group(1) + dst + m.group(2), txt, count=1)
        txt = re.sub(r"(neighbourPatch\s+)" + re.escape(src) + r"(\s*;)", lambda m: m.group(1) + dst + m.group(2), txt)
        fd.write_text(bp, txt, codec)
        CACHE.invalidate(c)
        n = 0
        for zdir in [d for d in ["0", "0.orig"] + pm.time_dirs(c) if os.path.isdir(os.path.join(c, d))]:
            for f in pm.field_names(c, zdir):
                fp = os.path.join(c, zdir, f["name"])
                try:
                    doc = fd.load(fp)
                    if doc.get(["boundaryField", src]) is not None and doc.get(["boundaryField", dst]) is None:
                        doc.rename(["boundaryField", src], dst)
                        fd.save(doc)
                        n += 1
                except Exception:  # noqa
                    pass
        return {"ok": True, "message": f"{src} → {dst} ({n} alan dosyası güncellendi)"}
    if a == "decompose":
        n = int(P.get("np") or body.get("np") or FE.settings.get("default_np", 4))
        p = os.path.join(c, "system/decomposeParDict")
        if os.path.exists(p):
            doc = fd.load(p)
            doc.set(["numberOfSubdomains"], str(n))
            fd.save(doc)
        else:
            fd.write_text(p, fd.new_file_text("decomposeParDict", T.decompose_dict(n), location="system"))
        multi = CH.is_multi_region(c)       # region meshes are decomposed together, each with its own dictionary
        job = JM.submit(c, [{"app": "decomposePar", "args": ["-force"] + (["-allRegions"] if multi else [])}], "decomposePar")
        return {"ok": True, "job": job.info()}
    if a == "regenerate":
        what = P.get("what") or body.get("what")
        app = DG.case_app(c) or "simpleFoam"
        m = re.match(r"^system/([A-Za-z][\w]*)/(fvSchemes|fvSolution)$", what or "")
        if m and CH.kind_of(c, m.group(1)):
            content, rel = _cht_dict(c, m.group(1), m.group(2), P)
            CS.backup(c, rel) if os.path.exists(os.path.join(c, rel)) else None
            os.makedirs(os.path.dirname(os.path.join(c, rel)), exist_ok=True)
            fd.write_text(os.path.join(c, rel), fd.new_file_text(m.group(2), content, location=os.path.dirname(rel)))
            return {"ok": True}
        if what == "system/fvSchemes" and CH.is_cht_app(app):
            content = CH.root_schemes()
        elif what == "system/fvSolution" and CH.is_cht_app(app):
            content = CH.root_solution(app)
        elif what == "system/fvSchemes":
            content = T.fv_schemes(app)
        elif what == "system/fvSolution":
            content = T.fv_solution(app)
        else:
            raise ApiError(400, "bilinmiyor")
        fd.write_text(os.path.join(c, what), fd.new_file_text(os.path.basename(what), content, location="system"))
        return {"ok": True}
    if a == "autoLocation":
        sp = os.path.join(c, "system/snappyHexMeshDict")
        mode = P.get("mode")
        if not mode:
            # keep the user's intent: a current point inside the geometry means internal flow
            mode = "external"
            try:
                cur = fd.load(sp).get(["castellatedMeshControls", "locationInMesh"])
                if cur is not None and SF.inside_any(_snappy_surfaces(c), T.parse_vec(str(cur))):
                    mode = "internal"
            except Exception:  # noqa
                pass
        try:
            multi = os.path.exists(sp) and fd.load(sp).get(["castellatedMeshControls", "locationsInMesh"]) is not None
        except Exception:  # noqa
            multi = False
        if multi:       # the two keywords are mutually exclusive: snappyHexMesh aborts when both are present
            raise ApiError(400, "Bu vaka çok bölgeli: bölge noktaları (locationsInMesh) CAD dışa aktarımından ya da Çok Bölge "
                                "(CHT) panelinden gelir; tek bir locationInMesh yazılamaz.")
        res = api_locate({}, {"case": c, "mode": mode})
        if os.path.exists(sp):
            CS.backup(c, "system/snappyHexMeshDict")
            doc = fd.load(sp)
            doc.set(["castellatedMeshControls", "locationInMesh"], T.vec(res["location"]))
            fd.save(doc)
        return {"ok": True, "message": f"locationInMesh = {T.vec(res['location'])}", "location": res["location"]}
    if a == "fixInternalMacros":
        files = P.get("files") or ([P.get("file")] if P.get("file") else [])
        n = sum(fix_internal_macros(c, f) for f in files)
        return {"ok": True, "message": f"{n} '$internalField' girdisi somut değere çevrildi"}
    if a == "uniformInternal":
        rel = (P.get("file") or "").replace("\\", "/")
        p = CS.safe_join(c, rel)
        if not rel or not os.path.isfile(p):
            raise ApiError(404, f"{rel or '?'} bulunamadı")
        doc = fd.load(p)
        val = str(P.get("value") or "").strip() or _uniform_guess(doc)
        CS.backup(c, rel)
        doc.set(["internalField"], val)
        fd.save(doc)
        return {"ok": True, "message": f"{rel}: internalField {val}"}
    if a == "deleteInfoFields":
        zdir = P.get("time") or "0"
        removed = []
        d = os.path.join(c, zdir)
        for fn in (os.listdir(d) if os.path.isdir(d) else []):
            if fn.split(".gz")[0] in INFO_FIELDS and os.path.isfile(os.path.join(d, fn)):
                CS.backup(c, f"{zdir}/{fn}")
                os.remove(os.path.join(d, fn))
                removed.append(fn)
        return {"ok": True, "message": "Silindi: " + (", ".join(removed) or "yok")}
    if a == "explorer":
        sub = P.get("path", "")
        target = CS.safe_join(c, sub) if sub else c
        try:
            subprocess.Popen(["explorer.exe", foamenv.win_path(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            raise ApiError(500, f"Explorer açılamadı: {e}")
        return {"ok": True}
    raise ApiError(400, f"bilinmeyen aksiyon {a}")


# --- zones / sets / selection / mesh operations ---------------------------------------

def _mesh_or_404(c, time_=None):
    try:
        return CACHE.mesh(c, time_)
    except FileNotFoundError:
        raise ApiError(404, "Mesh yok — önce mesh oluşturun")


@route("GET", "/api/cht")
def api_cht(q, body):
    """Multi-region (CHT) status: regions, cellZones of the global mesh, split state, interfaces."""
    c = need_case(q)
    zones, ncells = None, None
    try:
        m = CACHE.mesh(c)
        zones = MO.list_zones_sets(m)["cellZones"]
        ncells = int(m.nCells)
    except Exception:  # noqa  (no global mesh yet)
        pass
    st = CH.status(c, zones, ncells)
    st["application"] = DG.case_app(c)
    st["isChtApp"] = CH.is_cht_app(st["application"])
    return st


@route("POST", "/api/cht/regions")
def api_cht_regions(q, body):
    """Save the region list: regionProperties, per-region dictionaries of new regions, materials, heat sources."""
    c = need_case(body)
    app = DG.case_app(c)
    if not CH.is_cht_app(app):
        raise ApiError(400, "Bu vaka bir CHT çözücüsü kullanmıyor (chtMultiRegionSimpleFoam / chtMultiRegionFoam).")
    SNAP.auto(c, "Bölge listesi değişikliği öncesi (CHT)")
    try:
        written = CH.update_regions(c, app, body.get("regions") or [], body.get("rest"), backup=lambda rel: CS.backup(c, rel))
    except CH.ChtError as e:
        raise ApiError(400, str(e))
    CACHE.invalidate(c)
    return dict(api_cht({"case": c}, None), written=written)


@route("POST", "/api/cht/fields")
def api_cht_fields(q, body):
    """Create/complete the fields of every split region (interfaces coupled, other patches by role)."""
    c = need_case(body)
    rep = CH.setup_fields(c, backup=lambda rel: CS.backup(c, rel))
    return {"ok": True, "report": rep}


def _fn_cht_fields(case, spec, out):
    rep = CH.setup_fields(case, backup=lambda rel: CS.backup(case, rel))
    for n, r in rep.items():
        if "skipped" in r:
            out(f"[myFoam] {n}: {r['skipped']}")
            continue
        out(f"[myFoam] {n}: yeni {', '.join(r['created']) or '-'}; tamamlanan {', '.join(r['completed']) or '-'}")
    CACHE.invalidate(case)


JM.register_fn("chtFields", _fn_cht_fields)


def _fn_cht_check(case, spec, out):
    """Last step of 'mesh + split': report what the region meshes look like and fail the job when a region is missing
    (snappyHexMesh / splitMeshRegions exit with 0 in every one of these cases)."""
    CACHE.invalidate(case)
    st = api_cht({"case": case}, None)
    for r in st["regions"]:
        if r["split"]:
            out(f"[myFoam] {r['name']} ({'akışkan' if r['kind'] == 'fluid' else 'katı'}): yamalar {', '.join(r['patches']) or '-'}")
        else:
            out(f"[myFoam] {r['name']}: bölge mesh'i YOK")
    for i in st["issues"]:
        out(f"[myFoam] {'HATA' if i['severity'] == 'error' else 'UYARI'}: {i['text']}")
    missing = [r["name"] for r in st["regions"] if not r["split"]]
    if missing:
        raise RuntimeError("Bölge mesh'i oluşmadı: " + ", ".join(missing) + ". snappyHexMesh hücreleri bu bölge(ler)e ayıramadı; "
                           "bölge noktalarını ve yüzey seviyesini kontrol edin.")
    if any(i["severity"] == "error" for i in st["issues"]):
        raise RuntimeError("Bölgeler hatalı ayrıştı (yukarıdaki HATA satırlarına bakın).")


JM.register_fn("chtCheck", _fn_cht_check)


@route("GET", "/api/zones")
def api_zones(q, body):
    c = need_case(q)
    return MO.list_zones_sets(_mesh_or_404(c))


@route("GET", "/api/viz/zone")
def api_viz_zone(q, body):
    c = need_case(q)
    mesh = _mesh_or_404(c)
    kind, name = q.get("kind", "cellZones"), q["name"]
    meta = {"kind": kind, "name": name}
    if kind == "sets":
        cls, lab = MO.set_labels(mesh, name)
        kind = {"cellSet": "cellZones", "faceSet": "faceZones", "pointSet": "pointZones"}.get(cls, "cellZones")
        meta["class"] = cls
    else:
        lab = MO.zone_labels(mesh, kind, name)["labels"]
    meta["n"] = int(len(lab))
    if kind == "pointZones":
        pts = mesh.points[lab[(lab >= 0) & (lab < len(mesh.points))]]
        o = {"id": f"zone:{name}", "name": name, "kind": "points", "positions": pts.astype(np.float32).ravel()}
        if len(pts):
            meta["bounds"] = [pts.min(0).tolist(), pts.max(0).tolist()]
        return ("bin", pack([o], meta))
    if kind == "cellZones":
        mask = np.zeros(mesh.nCells, bool)
        mask[lab[(lab >= 0) & (lab < mesh.nCells)]] = True
        faces, _ = mesh.cellset_surface(mask)
        vols = mesh.cell_volumes()
        meta["volume"] = float(vols[mask].sum())
        P = mesh.cell_centres()[mask]
    else:
        faces = lab[(lab >= 0) & (lab < mesh.nFaces)]
        meta["area"] = float(np.linalg.norm(mesh.face_areas()[faces], axis=1).sum()) if len(faces) else 0.0
        P = mesh.face_centres()[faces]
    if len(P):
        meta["bounds"] = [P.min(0).tolist(), P.max(0).tolist()]
        meta["centre"] = P.mean(0).tolist()
    pkg = mesh.surface_package(faces, edges=len(faces) < 400000)
    o = {"id": f"zone:{name}", "name": name, "kind": "set", "group": "zones"}
    o.update(pkg)
    return ("bin", pack([o], meta))


@route("POST", "/api/select/preview")
def api_select_preview(q, body):
    c = need_case(body)
    mesh = _mesh_or_404(c)
    kind = body.get("kind", "cell")
    ops = body.get("ops") or []
    t0 = time.time()
    try:
        mask = MO.apply_ops(c, mesh, ops, kind, body.get("time"))
    except (ValueError, KeyError, FileNotFoundError) as e:
        raise ApiError(400, f"Seçim hesaplanamadı: {e}")
    n = int(mask.sum())
    meta = {"n": n, "kind": kind}
    if kind == "cell":
        meta["total"] = int(mesh.nCells)
        vols = mesh.cell_volumes()
        meta["volume"] = float(vols[mask].sum())
        meta["totalVolume"] = float(vols.sum())
        faces = mesh.cellset_surface(mask)[0] if n else np.zeros(0, np.int64)
        P = mesh.cell_centres()[mask]
    else:
        meta["total"] = int(mesh.nFaces - mesh.nInternal)
        faces = np.nonzero(mask)[0]
        meta["area"] = float(np.linalg.norm(mesh.face_areas()[faces], axis=1).sum()) if n else 0.0
        meta["nBoundary"] = int((faces >= mesh.nInternal).sum())
        pat = {}
        for b in mesh.boundary:
            k = int(((faces >= b["startFace"]) & (faces < b["startFace"] + b["nFaces"])).sum())
            if k:
                pat[b["name"]] = k
        meta["patches"] = pat
        P = mesh.face_centres()[faces]
    if n:
        meta["bounds"] = [P.min(0).tolist(), P.max(0).tolist()]
    if len(faces) > 1500000:
        faces = faces[::len(faces) // 1500000 + 1]
        meta["decimated"] = True
    meta["ms"] = int((time.time() - t0) * 1000)
    pkg = mesh.surface_package(faces, edges=len(faces) < 300000)
    o = {"id": "selection", "name": f"Seçim ({n})", "kind": "set", "group": "helpers"}
    o.update(pkg)
    return ("bin", pack([o], meta))


def _field_class(c, field):
    for t in ("0", "0.orig") + tuple(pm.time_dirs(c)[-1:]):
        for f in pm.field_names(c, t):
            if f["name"] == field:
                return f["class"]
    return "volScalarField"


@route("POST", "/api/select/apply")
def api_select_apply(q, body):
    """Turn a UI selection into topoSet actions (+ optional follow-up mesh operations) and run them as one job."""
    c = need_case(body)
    mesh = _mesh_or_404(c)
    kind = body.get("kind", "cell")
    ops = body.get("ops") or []
    if not ops:
        raise ApiError(400, "Seçim boş")
    name = re.sub(r"[^\w.-]+", "_", body.get("name") or "selection")
    tg = body.get("targets") or {}
    actions = MO.toposet_actions(name, ops, kind)
    steps = []
    title = []
    if kind == "cell":
        if tg.get("zone"):
            actions.append({"name": tg.get("zoneName") or name, "type": "cellZoneSet", "action": "new", "source": "setToCellZone", "set": name})
            title.append("cellZone")
        if tg.get("faceZone"):
            actions.append({"name": tg.get("faceZoneName") or f"{name}_faces", "type": "faceZoneSet", "action": "new",
                            "source": "cellToFaceZone", "set": name})
            title.append("faceZone")
    else:
        if tg.get("faceZone"):
            actions.append({"name": tg.get("faceZoneName") or name, "type": "faceZoneSet", "action": "new", "source": "setToFaceZone", "faceSet": name})
            title.append("faceZone")
    rel = MO.write_toposet(c, actions)
    steps.append({"app": "topoSet", "args": ["-dict", rel]})
    if kind == "cell" and tg.get("setFields"):
        vals = []
        for fv in tg["setFields"]:
            f, v = fv.get("field"), str(fv.get("value", "")).strip()
            if not f or not v:
                continue
            cls = _field_class(c, f)
            typ = "volVectorFieldValue" if "Vector" in cls else "volScalarFieldValue"
            if typ == "volVectorFieldValue" and not v.startswith("("):
                v = f"({v})"
            vals.append(f"{typ} {f} {v}")
        if vals:
            sf = {"defaultFieldValues": "()", "regions": [{"__name__": "cellToCell", "set": name, "fieldValues": "(\n        " + "\n        ".join(vals) + "\n    )"}]}
            p = os.path.join(c, "system", "setFieldsDict.myfoam")
            fd.write_text(p, fd.new_file_text("setFieldsDict", sf, location="system"))
            steps.append({"app": "setFields", "args": ["-dict", "system/setFieldsDict.myfoam"]})
            title.append("setFields")
    if kind == "cell" and tg.get("refine"):
        dirs = tg["refine"].get("directions") or (["tan1", "tan2"] if mesh.is2D() else ["tan1", "tan2", "normal"])
        rd = {"set": name, "coordinateSystem": "global", "globalCoeffs": {"tan1": "(1 0 0)", "tan2": "(0 1 0)"},
              "directions": "(" + " ".join(dirs) + ")", "useHexTopology": "true", "geometricCut": "false", "writeMesh": "false"}
        fd.write_text(os.path.join(c, "system", "refineMeshDict.myfoam"), fd.new_file_text("refineMeshDict", rd, location="system"))
        for _ in range(max(1, min(4, int(tg["refine"].get("times", 1))))):
            steps.append({"app": "refineMesh", "args": ["-dict", "system/refineMeshDict.myfoam", "-overwrite"]})
        title.append("refineMesh")
    if kind == "cell" and tg.get("subset"):
        args = [name, "-overwrite"]
        if tg["subset"].get("patch"):
            args += ["-patch", tg["subset"]["patch"]]
        steps.append({"app": "subsetMesh", "args": args})
        title.append("subsetMesh")
    if kind == "face" and tg.get("patch"):
        pt = tg["patch"]
        cp = {"pointSync": "false", "patches": [{"name": pt.get("name") or name, "patchInfo": {"type": pt.get("type", "patch")},
                                                  "constructFrom": "set", "set": name}]}
        fd.write_text(os.path.join(c, "system", "createPatchDict.myfoam"), fd.new_file_text("createPatchDict", cp, location="system"))
        steps.append({"app": "createPatch", "args": ["-dict", "system/createPatchDict.myfoam", "-overwrite"]})
        # give the new patch the boundary conditions of the patch most of its faces came from
        try:
            fmask = MO.apply_ops(c, mesh, ops, "face")
            fids = np.nonzero(fmask)[0]
            counts = {b["name"]: int(((fids >= b["startFace"]) & (fids < b["startFace"] + b["nFaces"])).sum()) for b in mesh.boundary}
            src = max(counts, key=counts.get) if counts and max(counts.values()) > 0 else None
        except Exception:  # noqa
            src = None
        if src:
            steps.append({"fn": "copyPatchBCs", "name": f"{src} koşullarını {pt.get('name') or name} yamasına kopyala",
                          "patch": pt.get("name") or name, "from": src})
        title.append("createPatch")
    if tg.get("baffles"):
        fz = tg.get("faceZoneName") or (f"{name}_faces" if kind == "cell" else name)
        bt = tg["baffles"].get("type", "wall")
        cb = {"internalFacesOnly": "true", "baffles": {fz: {"type": "faceZone", "zoneName": fz, "patchPairs": {"type": bt}}}}
        fd.write_text(os.path.join(c, "system", "createBafflesDict.myfoam"), fd.new_file_text("createBafflesDict", cb, location="system"))
        steps.append({"app": "createBaffles", "args": ["-dict", "system/createBafflesDict.myfoam", "-overwrite"]})
        title.append("createBaffles")
    if any(s["app"] in ("refineMesh", "subsetMesh", "createPatch", "createBaffles") for s in steps):
        steps.append({"app": "checkMesh", "allowFail": True})
    job = JM.submit(c, steps, f"Seçim '{name}' → " + (" + ".join(["topoSet"] + title)))
    return {"ok": True, "job": job.info(), "dict": rel, "actions": actions}


def _write_zones(path, kind, zones):
    key = {"cellZones": "cellLabels", "faceZones": "faceLabels", "pointZones": "pointLabels"}[kind]
    typ = {"cellZones": "cellZone", "faceZones": "faceZone", "pointZones": "pointZone"}[kind]
    out = [fd.header_banner("v2606"), "FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       regIOobject;\n",
           f'    location    "constant/polyMesh";\n    object      {kind};\n}}\n\n{len(zones)}\n(\n']

    def lst(arr, t="label"):
        a = np.asarray(arr, np.int64)
        body = "\n".join(" ".join(str(int(x)) for x in a[i:i + 20]) for i in range(0, len(a), 20))
        return f"List<{t}> {len(a)}\n(\n{body}\n)\n;\n"
    for z in zones:
        out.append(f"{z['name']}\n{{\n    type {typ};\n{key} {lst(z['labels'])}")
        if kind == "faceZones":
            fl = z.get("flip")
            if fl is None or len(fl) != len(z["labels"]):
                fl = np.zeros(len(z["labels"]), np.int64)
            out.append(f"flipMap {lst(fl, 'bool')}")
        out.append("}\n\n")
    out.append(")\n\n// ************************************************************************* //\n")
    fd.write_text(path, "".join(out))


@route("POST", "/api/zones/op")
def api_zones_op(q, body):
    c = need_case(body)
    op, kind, name = body.get("op"), body.get("kind"), body.get("name")
    if not isinstance(name, str) or not re.match(r"^[A-Za-z0-9_][\w.\-]*$", name):
        # set/zone names become file names and dictionary words: no paths, no quotes, no spaces
        raise ApiError(400, f"Geçersiz ad: {name!r}")
    if body.get("newName") and op != "rename" and not re.match(r"^[A-Za-z0-9_][\w.\-]*$", str(body["newName"])):
        raise ApiError(400, f"Geçersiz yeni ad: {body['newName']!r}")
    mesh = _mesh_or_404(c)
    if kind == "sets":
        p = os.path.join(mesh.dir, "sets", name)
        if op == "delete":
            for x in (p, p + ".gz"):
                if os.path.exists(x):
                    os.remove(x)
            return {"ok": True, "message": f"küme silindi: {name}"}
        if op == "toZone":
            cls, _ = MO.set_labels(mesh, name)
            zn = body.get("newName") or name
            src = {"cellSet": ("cellZoneSet", "setToCellZone", "set"), "faceSet": ("faceZoneSet", "setToFaceZone", "faceSet"),
                   "pointSet": ("pointZoneSet", "setToPointZone", "set")}[cls]
            rel = MO.write_toposet(c, [{"name": zn, "type": src[0], "action": "new", "source": src[1], src[2]: name}])
            job = JM.submit(c, [{"app": "topoSet", "args": ["-dict", rel]}], f"{name} → {src[0][:-3]}")
            return {"ok": True, "job": job.info()}
    elif kind in MO.ZONE_KINDS:
        p = os.path.join(mesh.dir, kind)
        zones = pm.read_zones(p)
        if op in ("delete", "rename"):
            CS.backup(c, f"constant/polyMesh/{kind}")
            if op == "delete":
                zones = [z for z in zones if z["name"] != name]
            else:
                nn = re.sub(r"[^\w.-]+", "_", body.get("newName") or "")
                if not nn:
                    raise ApiError(400, "yeni ad gerekli")
                for z in zones:
                    if z["name"] == name:
                        z["name"] = nn
            if zones:
                _write_zones(p if not p.endswith(".gz") else p[:-3], kind, zones)
            else:
                for x in (p, p + ".gz"):
                    if os.path.exists(x):
                        os.remove(x)
            CACHE.invalidate(c)
            return {"ok": True, "message": f"{kind}/{name}: {op}"}
        if op == "toSet":
            src = {"cellZones": ("cellSet", "zoneToCell"), "faceZones": ("faceSet", "zoneToFace"), "pointZones": ("pointSet", "zoneToPoint")}[kind]
            rel = MO.write_toposet(c, [{"name": body.get("newName") or name, "type": src[0], "action": "new", "source": src[1], "zone": name}])
            job = JM.submit(c, [{"app": "topoSet", "args": ["-dict", rel]}], f"{name} → {src[0]}")
            return {"ok": True, "job": job.info()}
        if op == "faceZoneOf":
            rel = MO.write_toposet(c, [
                {"name": f"{name}_cells", "type": "cellSet", "action": "new", "source": "zoneToCell", "zone": name},
                {"name": body.get("newName") or f"{name}_faces", "type": "faceZoneSet", "action": "new", "source": "cellToFaceZone", "set": f"{name}_cells"}])
            job = JM.submit(c, [{"app": "topoSet", "args": ["-dict", rel]}], f"{name} sınırı → faceZone")
            return {"ok": True, "job": job.info()}
    raise ApiError(400, f"bilinmeyen işlem {op} / {kind}")


@route("GET", "/api/flowref")
def api_flowref(q, body):
    c = need_case(q)
    try:
        mesh = CACHE.mesh(c)
    except FileNotFoundError:
        mesh = None
    return MO.flow_reference(c, mesh)


@route("POST", "/api/flowref")
def api_flowref_save(q, body):
    """Remember a user-supplied reference speed (used for y+ estimates when 0/U has no inlet value yet)."""
    c = need_case(body)
    U = body.get("U")
    try:
        U = float(U) if U not in (None, "") else None
    except (TypeError, ValueError):
        raise ApiError(400, "U sayı olmalı")
    return MO.save_user_flowref(c, U=U)


@route("GET", "/api/walls")
def api_walls(q, body):
    """First-cell wall distance per wall patch, estimated y+ and the latest measured y+."""
    c = need_case(q)
    mesh = _mesh_or_404(c)
    ref = MO.flow_reference(c, mesh)
    U = float(q.get("U") or ref.get("U") or 0)
    nu = float(q.get("nu") or ref.get("nu") or 1.5e-5)
    L = float(q["L"]) if q.get("L") else None
    flow = q.get("flow") or ref.get("flow") or "external"
    patches = [x for x in (q.get("patches") or "").split(",") if x] or None
    stats = MO.wall_stats(mesh, patches)
    est = MO.estimate_yplus(mesh, U, nu, L, patches, flow) if U > 0 else []
    meas, mpath = MO.read_yplus_results(c)
    stale = False
    if mpath:
        stale = os.path.getmtime(os.path.join(c, mpath)) < pm.mtime(os.path.join(mesh.dir, "faces"))
    for s in stats:
        s.pop("_d", None)
        s.pop("_a", None)
    return {"ref": ref, "U": U, "nu": nu, "flow": flow, "stats": stats, "estimate": est, "measured": meas,
            "measuredPath": mpath, "measuredStale": stale}


@route("GET", "/api/meshreport")
def api_mesh_report(q, body):
    """Mesh summary with per-wall first-cell height and estimated y+ (same as the post-meshing log report)."""
    c = need_case(q)
    try:
        mesh = CACHE.mesh(c)
    except FileNotFoundError:
        return {"exists": False}
    rep = MO.mesh_report(c, mesh, U=q.get("U") or None)
    rep["exists"] = True
    meas, mpath = MO.read_yplus_results(c)
    if mpath and os.path.getmtime(os.path.join(c, mpath)) >= pm.mtime(os.path.join(mesh.dir, "faces")):
        rep["measured"], rep["measuredPath"] = meas, mpath
    return rep


@route("POST", "/api/bc/check")
def api_bc_check(q, body):
    """Fast physics-level BC checks for the boundary panel (warnings only)."""
    c = need_case(body)
    if CH.is_multi_region(c):
        region = need_region(c, body)
        return {"issues": [i for i in CH.validate(c) if (i.get("where") or {}).get("region") in (region, None)
                           and i["id"] in ("cht-uncoupled", "cht-missing-bc")]}
    try:
        mesh = CACHE.mesh(c)
    except FileNotFoundError:
        return {"issues": []}
    t0 = "0" if os.path.isdir(os.path.join(c, "0")) else ("0.orig" if os.path.isdir(os.path.join(c, "0.orig")) else None)
    app = DG.case_app(c) or ""
    try:
        tp = fd.load(os.path.join(c, "constant/turbulenceProperties")).to_json()
        sim = fd.unquote(tp.get("simulationType", "laminar"))
        model = (tp.get("RAS") or {}).get("RASModel") or (tp.get("RAS") or {}).get("model") or (tp.get("LES") or {}).get("LESModel")
    except Exception:  # noqa
        sim, model = "laminar", None
    ref = MO.flow_reference(c, mesh)
    meas, mpath = MO.read_yplus_results(c)
    if mpath and os.path.getmtime(os.path.join(c, mpath)) < pm.mtime(os.path.join(mesh.dir, "faces")):
        meas = None
    return {"issues": BCC.check(c, mesh, t0, app, sim, model, ref.get("nu"), meas)}


# --- postProcessing / logs --------------------------------------------------------------

@route("GET", "/api/pp/list")
def api_pp_list(q, body):
    c = need_case(q)
    return {"items": CS.list_postprocessing(c), "logs": CS.list_logs(c)}


@route("GET", "/api/pp/table")
def api_pp_table(q, body):
    c = need_case(q)
    return CS.read_table(CS.safe_join(c, q["path"]))


# --- upload / download -------------------------------------------------------------------

# --- user-compiled code: libraries, solvers, libs ----------------------------------------------------

def _startup_scan():
    try:
        UL.scan(FE)
    except Exception as e:  # noqa
        print(f"[myFoam] kullanıcı kütüphanesi taraması başarısız: {e}", flush=True)


@route("GET", "/api/userlibs")
def api_userlibs(q, body):
    return UL.public_registry(FE)


@route("POST", "/api/userlibs/scan")
def api_userlibs_scan(q, body):
    FE._apps = None
    r = UL.scan(FE, force=bool(body.get("force")))
    return {"changed": r["changed"], **r["registry"]}


@route("GET", "/api/libs")
def api_libs(q, body):
    c = need_case(q)
    return {"libs": UL.libs_status(FE, c), "registry": UL.public_registry(FE)}


@route("POST", "/api/libs")
def api_libs_set(q, body):
    c = need_case(body)
    bk = lambda rel: CS.backup(c, rel)  # noqa: E731
    added = UL.ensure_libs(c, body.get("add") or [], backup=bk) if body.get("add") else []
    removed = UL.remove_libs(c, body.get("remove") or [], backup=bk) if body.get("remove") else []
    return {"added": added, "removed": removed, "libs": UL.libs_status(FE, c)}


# --- compiler workspace (wmake projects) ---------------------------------------------------------------

def _proj(q):
    try:
        return DV.safe_project(FE, q.get("project"))
    except DV.DevError as e:
        raise ApiError(400, str(e))


_SOLVER_SRC = {}


def _solver_sources():
    root = FE.env.get("FOAM_SOLVERS", "")
    if root in _SOLVER_SRC:
        return _SOLVER_SRC[root]
    out = []
    for mf in glob.glob(os.path.join(root, "**", "Make", "files"), recursive=True):
        try:
            m = re.search(r"^EXE\s*=\s*\$\(FOAM_APPBIN\)/(\w+)", open(mf, errors="replace").read(), re.M)
        except OSError:
            continue
        if m:
            d = os.path.dirname(os.path.dirname(mf))
            cat = C.SOLVERS.get(m.group(1), {}).get("cat")
            out.append({"name": m.group(1), "dir": d, "rel": os.path.relpath(d, root), "catalog": bool(cat), "cat": cat})
    out.sort(key=lambda x: (not x["catalog"], x["name"].lower()))
    _SOLVER_SRC[root] = out
    return out


@route("GET", "/api/dev/projects")
def api_dev_projects(q, body):
    return {"root": DV.dev_root(FE), "rootWin": foamenv.win_path(DV.dev_root(FE)), "projects": DV.list_projects(FE),
            "modules": DV.modules(FE), "version": FE.version, "userLibBin": FE.env.get("FOAM_USER_LIBBIN"),
            "userAppBin": FE.env.get("FOAM_USER_APPBIN"), "compiler": FE.which("g++"), "wmake": FE.which("wmake")}


@route("GET", "/api/dev/sources")
def api_dev_sources(q, body):
    if q.get("kind") == "bc":
        return {"list": [{k: b[k] for k in ("type", "rel", "field")} for b in DV.bc_sources(FE)]}
    return {"list": _solver_sources()}


@route("POST", "/api/dev/create")
def api_dev_create(q, body):
    try:
        info = DV.create_project(FE, body.get("kind"), (body.get("name") or "").strip(), body.get("opts") or {})
    except DV.DevError as e:
        raise ApiError(400, str(e))
    return info


@route("GET", "/api/dev/project")
def api_dev_project(q, body):
    p = _proj(q)
    info = DV.project_info(FE, p)
    info["tree"] = DV.file_tree(p)
    info["make"] = {k: v for k, v in DV.read_make(p).items()}
    return info


@route("POST", "/api/dev/delete")
def api_dev_delete(q, body):
    p = _proj(body)
    dst = CS.trash(p)
    return {"ok": True, "trash": dst}


@route("GET", "/api/dev/file")
def api_dev_file(q, body):
    p = _proj(q)
    f = DV.safe_file(FE, p, q.get("path"))
    if not os.path.isfile(f):
        raise ApiError(404, "Dosya yok")
    size = os.path.getsize(f)
    with open(f, "rb") as fh:
        data = fh.read(4_000_000)
    binary = b"\0" in data[:8000]
    return {"path": q.get("path"), "size": size, "text": "(ikili dosya)" if binary else data.decode("utf-8", errors="replace"),
            "binary": binary, "truncated": size > len(data), "mtime": os.path.getmtime(f)}


@route("PUT", "/api/dev/file")
def api_dev_file_put(q, body):
    p = _proj(q)
    f = DV.safe_file(FE, p, q.get("path"))
    os.makedirs(os.path.dirname(f), exist_ok=True)
    text = body.get("text", "") if isinstance(body, dict) else body
    with open(f, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return {"ok": True, "mtime": os.path.getmtime(f)}


@route("POST", "/api/dev/file/op")
def api_dev_file_op(q, body):
    p = _proj(body)
    f = DV.safe_file(FE, p, body.get("path"))
    op = body.get("op")
    if op == "delete":
        if os.path.isdir(f):
            shutil.rmtree(f)
        elif os.path.exists(f):
            os.remove(f)
    elif op == "rename":
        t = DV.safe_file(FE, p, body.get("to"))
        os.makedirs(os.path.dirname(t), exist_ok=True)
        os.rename(f, t)
    else:
        raise ApiError(400, "bilinmeyen işlem")
    return {"ok": True}


@route("GET", "/api/dev/make")
def api_dev_make(q, body):
    p = _proj(q)
    return {**DV.read_make(p), "modules": DV.modules(FE)}


@route("POST", "/api/dev/make")
def api_dev_make_set(q, body):
    p = _proj(body)
    if body.get("filesText") is not None:
        with open(os.path.join(p, "Make", "files"), "w") as fh:
            fh.write(body["filesText"].rstrip("\n") + "\n")
    if body.get("optionsText") is not None:
        with open(os.path.join(p, "Make", "options"), "w") as fh:
            fh.write(body["optionsText"].rstrip("\n") + "\n")
    if body.get("inc") is not None or body.get("libs") is not None:
        mk = DV.read_make(p)
        DV.write_options(p, body.get("inc", mk["inc"]), body.get("libs", mk["libs"]))
    return {**DV.read_make(p), "modules": DV.modules(FE)}


@route("POST", "/api/dev/fix")
def api_dev_fix(q, body):
    p = _proj(body)
    fx = body.get("fix") or {}
    if fx.get("kind") == "makeOptions":
        added = DV.add_to_options(p, fx.get("inc") or [], fx.get("libs") or [])
        return {"ok": True, "message": ("Make/options: " + " ".join(added)) if added else "Zaten ekli"}
    if fx.get("kind") == "replaceLib":
        mk = DV.read_make(p)
        DV.write_options(p, mk["inc"], [fx["to"] if t == fx["from"] else t for t in mk["libs"]])
        return {"ok": True, "message": f"{fx['from']} → {fx['to']}"}
    raise ApiError(400, "bilinmeyen düzeltme")


def _dev_build_job(p, target="build"):
    mk = DV.read_make(p)
    if not mk["kind"]:
        raise ApiError(400, "Make/files içinde LIB = … ya da EXE = … satırı yok")
    n = max(1, min(int(FE.settings.get("default_np") or 2), os.cpu_count() or 2))
    steps = []
    if target in ("clean", "rebuild"):
        steps.append({"app": "wclean", "name": "wclean", "log": "log.wclean"})
    if target in ("build", "rebuild"):
        steps.append({"app": "wmake", "args": ["-j", str(n)] + (["libso"] if mk["kind"] == "lib" else []), "name": "wmake", "log": "log.wmake"})
        steps.append({"fn": "devPostBuild", "name": "tip keşfi / kayıt"})
    title = {"build": "Derle", "clean": "Temizle", "rebuild": "Temiz derle"}.get(target, target) + f": {os.path.basename(p)}"
    try:
        return JM.submit(p, steps, title)
    except RuntimeError as e:
        raise ApiError(409, str(e))


@route("POST", "/api/dev/build")
def api_dev_build(q, body):
    p = _proj(body)
    return _dev_build_job(p, body.get("target", "build")).info()


@route("GET", "/api/dev/diagnose")
def api_dev_diagnose(q, body):
    p = _proj(q)
    lp = os.path.join(p, "logs", "log.wmake")
    if not os.path.exists(lp):
        return {"ok": None, "errors": [], "warnings": 0, "summary": "Henüz derlenmedi"}
    with open(lp, errors="replace") as fh:
        text = fh.read()
    r = DV.diagnose_log(FE, p, text)
    r["logTime"] = os.path.getmtime(lp)
    return r


def _fn_dev_post_build(case, spec, out):
    info = DV.project_info(FE, case)
    if not info.get("built"):
        raise RuntimeError("hedef dosya oluşmadı")
    if info.get("target"):
        UL.link_project(info["target"], info["kind"], case, info.get("meta"))
    FE._apps = None
    r = UL.scan(FE, only=[info["target"]] if info["kind"] == "lib" else [])
    if info["kind"] == "lib":
        e = next((x for x in r["registry"]["libs"] if x["name"] == info["target"]), None)
        types = (e or {}).get("types") or {}
        if types:
            for k, v in types.items():
                out(f"[myFoam] {UL.KIND_LABEL.get(k, k)}: {', '.join(v)}")
        else:
            out("[myFoam] Kütüphane yeni bir çalışma-zamanı tipi eklemiyor (ya da yüklenemedi).")
        if e and e.get("loadError"):
            out(f"[myFoam] UYARI: kütüphane yüklenemedi: {e['loadError']}")
        out(f"[myFoam] {info['targetPath']} hazır. Kullanmak için vakada controlDict 'libs' listesine lib{info['target']}.so ekleyin "
            f"(BC panelinde tip seçildiğinde otomatik eklenir).")
    else:
        parent = info.get("parent")
        out(f"[myFoam] {info['target']} hazır" + (f" — {parent} kataloğunu miras aldı." if parent else "."))


def _fn_coded_cleanup(case, spec, out):
    for rel in spec.get("files") or []:
        try:
            p = CS.safe_join(case, rel)   # only files inside the case
        except PermissionError:
            out(f"[myFoam] atlandı (vaka dışında): {rel}")
            continue
        if os.path.isfile(p):
            os.remove(p)
            out(f"[myFoam] silindi: {rel}")


JM.register_fn("devPostBuild", _fn_dev_post_build)
JM.register_fn("codedCleanup", _fn_coded_cleanup)


# --- coded (dynamicCode) entries -----------------------------------------------------------------------

def _jpath(v):
    if isinstance(v, list):
        return v
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return [x for x in str(v or "").split("/") if x]


@route("GET", "/api/coded")
def api_coded(q, body):
    c = need_case(q)
    return {"entries": CD.list_entries(c), "snippets": CD.SNIPPETS, "help": CD.KEY_HELP}


@route("GET", "/api/coded/entry")
def api_coded_entry(q, body):
    c = need_case(q)
    try:
        return CD.read_entry(c, q["file"], _jpath(q.get("path")))
    except ValueError as e:
        raise ApiError(404, str(e))


@route("POST", "/api/coded/entry")
def api_coded_entry_set(q, body):
    c = need_case(body)
    CS.backup(c, body["file"])
    try:
        return CD.write_entry(c, body["file"], _jpath(body.get("path")), body.get("codes") or {}, body.get("extra"))
    except ValueError as e:
        raise ApiError(400, str(e))


@route("POST", "/api/coded/create")
def api_coded_create(q, body):
    c = need_case(body)
    for rel in ("system/controlDict", "constant/fvOptions", "system/fvOptions"):
        if os.path.exists(os.path.join(c, rel)):
            CS.backup(c, rel)
    try:
        return CD.create_entry(c, body.get("kind"), body.get("opts") or {})
    except (ValueError, KeyError) as e:
        raise ApiError(400, str(e))


@route("POST", "/api/coded/test")
def api_coded_test(q, body):
    c = need_case(body)
    app = DG.case_app(c)
    try:
        steps = CD.test_steps(c, body["file"], _jpath(body.get("path")), app)
    except ValueError as e:
        raise ApiError(400, str(e))
    try:
        job = JM.submit(c, steps, "Kod derleme denemesi")
    except RuntimeError as e:
        raise ApiError(409, str(e))
    return job.info()


@route("GET", "/api/coded/result")
def api_coded_result(q, body):
    c = need_case(q)
    lp = os.path.join(c, "logs", "log.codedTest")
    if not os.path.exists(lp):
        raise ApiError(404, "Deneme günlüğü yok")
    with open(lp, errors="replace") as fh:
        text = fh.read()
    r = CD.map_errors(c, text, q["file"], _jpath(q.get("path")))
    r["log"] = "logs/log.codedTest"
    tmp = os.path.join(c, CD.TEST_DICT)
    if os.path.exists(tmp) and not JM.running_for(c):
        os.remove(tmp)
    return r


def handle_upload(handler, q):
    c = need_case(q)
    rel = q.get("dest")
    if not rel:
        raise ApiError(400, "dest gerekli")
    p = CS.safe_join(c, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    n = int(handler.headers.get("Content-Length", "0"))
    tmp = p + ".upload"
    with open(tmp, "wb") as f:
        left = n
        while left > 0:
            chunk = handler.rfile.read(min(1 << 20, left))
            if not chunk:
                break
            f.write(chunk)
            left -= len(chunk)
    os.replace(tmp, p)
    info = {"ok": True, "path": rel, "size": n}
    if p.lower().endswith(SF.SURFACE_EXT) and "triSurface" in rel:
        try:
            info["surface"] = SF.read_any(p).info()
        except Exception as e:  # noqa
            info["surfaceError"] = str(e)
    return info


def make_zip(case, what):
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    tmp.close()
    with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for root, dirs, files in os.walk(case):
            rel_root = os.path.relpath(root, case)
            top = rel_root.split(os.sep)[0]
            if top in (".myfoam", "dynamicCode"):
                continue
            if what == "setup":
                if top not in (".", "system", "constant", "0", "0.orig") or "processor" in top:
                    continue
            if what == "results" and top.startswith("processor"):
                continue
            for f in files:
                p = os.path.join(root, f)
                if os.path.islink(p):   # never pack what a link points to (could be outside the case)
                    continue
                arc = os.path.join(os.path.basename(case), os.path.relpath(p, case))
                if re.match(r"^[-+]?\d", top) or "polyMesh" in rel_root:
                    z.write(p, arc)   # fields and mesh: no personal data, may be large
                else:                 # logs, dictionaries, scripts: home folder and computer name removed
                    privacy.zip_write(z, p, arc)
    return tmp.name


# ---------------------------------------------------------------------------
# HTTP layer
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "myFoam/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        # no framing by other sites (clickjacking); no MIME sniffing
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Content-Security-Policy", "frame-ancestors 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def _peer_allowed(self):
        """Once per connection: only processes of the server's own OS user may talk to it (peercheck.py)."""
        ok = getattr(self, "_peer_ok", None)
        if ok is None:
            ok, why = peercheck.check(self.client_address, self.server.server_address[1])
            self._peer_ok, self._peer_why = ok, why
        return ok

    def _send(self, status, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status, obj):
        try:
            txt = json.dumps(obj, default=_json_default, ensure_ascii=False, allow_nan=False)
        except ValueError:   # NaN / Infinity are not valid JSON -> null
            txt = json.dumps(_sanitize(obj), default=_json_default, ensure_ascii=False, allow_nan=False)
        self._send(status, txt)

    LOCAL_NAMES = {"localhost", "127.0.0.1", "::1"}
    UI_HEADER = "X-myFoam"   # sent by web/js/api.js; a cross-site page cannot add it without a CORS preflight

    def _local_request(self, method="GET"):
        """Only the local UI (same origin) and local non-browser tools may call the API.

        Blocks DNS rebinding (Host), cross-site requests (Origin, incl. "null" from sandboxed iframes, file://
        pages and redirects; Sec-Fetch-Site) and CSRF: a browser request that changes something must carry the
        custom X-myFoam header, which other origins can only send after a preflight this server never grants.
        """
        h = self.headers
        host = (h.get("Host") or "").strip().lower()
        if host:
            name = host[1:host.index("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0]
            if name not in self.LOCAL_NAMES:
                return False
        site = (h.get("Sec-Fetch-Site") or "").strip().lower()
        if site and site not in ("same-origin", "none"):
            return False
        origin = h.get("Origin")
        if origin is not None:
            try:
                o = urllib.parse.urlsplit(origin.strip())
                port = o.port or 80
            except ValueError:
                return False
            if o.scheme != "http" or (o.hostname or "").lower() not in self.LOCAL_NAMES or port != self.server.server_address[1]:
                return False
        browser = origin is not None or bool(site) or bool(h.get("Sec-Fetch-Mode"))
        if method not in ("GET", "HEAD") and browser and h.get(self.UI_HEADER) != "1":
            return False
        return True

    def _drain(self):
        """Read and discard the request body (when answering without using it)."""
        try:
            left = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            left = 0
        while left > 0:
            chunk = self.rfile.read(min(1 << 20, left))
            if not chunk:
                break
            left -= len(chunk)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def _dispatch(self, method):
        url = urllib.parse.urlsplit(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(url.query, keep_blank_values=True).items()}
        path = url.path
        if not self._peer_allowed():
            # another OS user on this computer: the API runs programs with OUR rights
            self._drain()
            self.close_connection = True
            return self._json(403, {"error": f"Bu myFoam sunucusu bu bilgisayardaki başka bir kullanıcıya ait ({self._peer_why})"})
        if path.startswith("/api/") and not self._local_request(method):
            # the API can run solvers and compile code: only the local UI may call it (blocks DNS rebinding / CSRF)
            self._drain()
            return self._json(403, {"error": "Yalnızca yerel arayüzden (localhost) erişilebilir"})
        try:
            if path == "/api/events":
                return self._sse()
            if path == "/api/upload" and method in ("PUT", "POST"):
                return self._json(200, handle_upload(self, q))
            if path == "/api/download":
                return self._download(q)
            if path == "/api/zip":
                return self._zip(q)
            fn = ROUTES.get((method, path))
            if fn is None:
                if method == "GET" and not path.startswith("/api/"):
                    return self._static(path)
                self._drain()   # keep-alive: an unread body would be parsed as the next request line
                raise ApiError(404, f"Bilinmeyen uç: {method} {path}")
            body = {}
            if method in ("POST", "PUT"):
                n = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(n) if n else b""
                ctype = self.headers.get("Content-Type", "")
                if raw and "json" in ctype:
                    body = json.loads(raw.decode("utf-8"))
                elif raw:
                    body = {"text": raw.decode("utf-8", errors="replace")}
            res = fn(q, body)
            if isinstance(res, tuple) and res[0] == "bin":
                return self._send(200, res[1], "application/octet-stream")
            return self._json(200, res)
        except ApiError as e:
            return self._json(e.status, {"error": e.msg, **e.extra})
        except FileNotFoundError as e:
            return self._json(404, {"error": str(e)})
        except PermissionError as e:
            return self._json(403, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError):
            return None
        except Exception as e:  # noqa
            tb = traceback.format_exc()
            sys.stderr.write(tb)
            return self._json(500, {"error": f"{type(e).__name__}: {e}", "trace": tb[-3000:]})

    def _static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        p = os.path.normpath(os.path.join(WEB, urllib.parse.unquote(path).lstrip("/")))
        if not p.startswith(WEB + os.sep) or not os.path.isfile(p):
            return self._send(404, "not found", "text/plain")
        ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
        if p.endswith(".js"):
            ctype = "text/javascript; charset=utf-8"
        elif p.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        elif p.endswith(".html"):
            ctype = "text/html; charset=utf-8"
        elif p.endswith(".woff2"):
            ctype = "font/woff2"
        elif p.endswith(".svg"):
            ctype = "image/svg+xml"
        with open(p, "rb") as f:
            data = f.read()
        self._send(200, data, ctype)

    def _download(self, q):
        c = need_case(q)
        p = CS.safe_join(c, q["path"])
        if not os.path.isfile(p):
            raise ApiError(404, "yok")
        size = os.path.getsize(p)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(p)}"')
        self.end_headers()
        with open(p, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def _zip(self, q):
        c = need_case(q)
        z = make_zip(c, q.get("what", "setup"))
        try:
            size = os.path.getsize(z)
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(c)}-{q.get("what", "setup")}.zip"')
            self.end_headers()
            with open(z, "rb") as f:
                shutil.copyfileobj(f, self.wfile, 1 << 20)
        finally:
            os.remove(z)

    def _sse(self):
        qd = JB.BUS.subscribe()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while True:
                try:
                    data = qd.get(timeout=15)
                    batch = [data]
                    while len(batch) < 50:
                        try:
                            batch.append(qd.get_nowait())
                        except queue.Empty:
                            break
                    self.wfile.write("".join(f"data: {d}\n\n" for d in batch).encode("utf-8"))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            JB.BUS.unsubscribe(qd)


# step functions (python-implemented pipeline steps)
MESH_GENERATORS = {"blockMesh", "snappyHexMesh", "cartesianMesh", "cartesian2DMesh", "tetMesh", "pMesh", "extrudeMesh",
                   "fluentMeshToFoam", "fluent3DMeshToFoam", "gmshToFoam", "ideasUnvToFoam", "starToFoam", "ccmToFoam"}


def _fn_clean_info_fields(case, spec, out):
    removed = ["0/polyMesh"] if CS.drop_time0_mesh(case) else []   # an earlier snappy run's points (layers)
    for zdir in ("0", "0.orig"):
        d = os.path.join(case, zdir)
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if fn.split(".gz")[0] in INFO_FIELDS and os.path.isfile(os.path.join(d, fn)):
                try:
                    os.remove(os.path.join(d, fn))
                    removed.append(f"{zdir}/{fn}")
                except OSError:
                    pass
    out("Silindi: " + ", ".join(removed) if removed else "Eski mesh bilgi alanı yok")

def _fn_restore0(case, spec, out):
    if os.path.isdir(os.path.join(case, "0")):
        SNAP.auto(case, "0.orig → 0 kopyalama öncesi")
    CS.restore0(case)
    out("0.orig → 0 kopyalandı")


def _fn_clean(case, spec, out):
    r = CS.clean(case, spec.get("what", ["times"]))
    out("Silindi: " + ", ".join(r) if r else "Silinecek bir şey yok")


def _fn_mesh_report(case, spec, out):
    """Printed after meshing: cell count and per-wall first-cell height / estimated y+ (never fails the job)."""
    try:
        mesh = CACHE.mesh(case)
    except FileNotFoundError:
        out("[myFoam] y+ raporu: constant/polyMesh yok (paralel mesh reconstructParMesh ile birleştirilince raporlanır)")
        return
    except Exception as e:  # noqa
        out(f"[myFoam] y+ raporu: mesh okunamadı ({e})")
        return
    try:
        rep = MO.mesh_report(case, mesh)
    except Exception as e:  # noqa
        out(f"[myFoam] y+ raporu hesaplanamadı: {e}")
        return
    for line in rep["lines"]:
        out(line)
    try:
        MD.record_run(case, mesh)
    except Exception:  # noqa
        pass


JM.register_fn("restore0", _fn_restore0)
JM.register_fn("clean", _fn_clean)
JM.register_fn("cleanInfoFields", _fn_clean_info_fields)
JM.register_fn("meshReport", _fn_mesh_report)

# steps after which the mesh report is printed (the last one of these that follows a generator)
MESH_STEP_APPS = MESH_GENERATORS | {
    "checkMesh", "createPatch", "topoSet", "renumberMesh", "transformPoints", "refineMesh", "mirrorMesh", "createBaffles",
    "reconstructParMesh", "splitMeshRegions", "stitchMesh", "mergeMeshes", "subsetMesh", "refineHexMesh", "collapseEdges",
    "setsToZones", "autoPatch", "polyDualMesh", "rotateMesh", "extrude2DMesh", "surfaceToPatch", "foamyHexMesh"}


def with_mesh_report(steps):
    """Insert a meshReport step after the meshing part of a pipeline (before decomposePar / the solver)."""
    if any(s.get("fn") == "meshReport" for s in steps):
        return steps
    gens = [i for i, s in enumerate(steps) if s.get("app") in MESH_GENERATORS]
    if not gens:
        return steps
    last = gens[-1]
    for i in range(gens[-1] + 1, len(steps)):
        if steps[i].get("app") in MESH_STEP_APPS:
            last = i
        elif steps[i].get("fn") in ("mesh2DEmpty", "cadZonesCheck"):
            last = i
        elif steps[i].get("app") or steps[i].get("fn") not in ("cleanInfoFields",):
            break
    # a parallel mesher writes processor*/ only: report after reconstructParMesh, otherwise skip
    par = [i for i in gens if steps[i].get("parallel") and int(steps[i].get("np") or 1) > 1]
    if par and not any(s.get("app") == "reconstructParMesh" for s in steps[par[-1]:]):
        return steps
    return steps[:last + 1] + [{"fn": "meshReport", "name": "mesh özeti ve y+ tahmini"}] + steps[last + 1:]


def _fn_copy_patch_bcs(case, spec, out):
    new, src = spec.get("patch"), spec.get("from")
    done = []
    for zdir in ("0", "0.orig"):
        if not os.path.isdir(os.path.join(case, zdir)):
            continue
        for f in pm.field_names(case, zdir):
            if f["name"] in INFO_FIELDS:
                continue
            fp = os.path.join(case, zdir, f["name"])
            try:
                doc = fd.load(fp)
                bf = doc.get(["boundaryField"]) or {}
                if not isinstance(bf, dict) or new in bf:
                    continue
                ent = bf.get(src)
                if ent is None:
                    ent = next((v for k, v in bf.items() if fd.key_matches(k, src)), None)
                if not isinstance(ent, dict):
                    continue
                ent = {k: v for k, v in ent.items() if not (isinstance(v, dict) and "$big" in v)}
                if "value" not in ent and ent.get("type") not in ("zeroGradient", "noSlip", "slip", "empty", "symmetry", "symmetryPlane"):
                    head = (doc.value_head(["internalField"]) or "").strip()
                    ent["value"] = head if head.startswith("uniform") else ("uniform (0 0 0)" if "Vector" in f["class"] else "uniform 0")
                doc.set(["boundaryField", new], ent)
                fd.save(doc)
                done.append(f"{zdir}/{f['name']}")
            except Exception as e:  # noqa
                out(f"{zdir}/{f['name']}: {e}")
    out(f"'{src}' koşulları '{new}' yamasına kopyalandı: " + (", ".join(done) or "yok"))


JM.register_fn("copyPatchBCs", _fn_copy_patch_bcs)


# ---------------------------------------------------------------------------
# Extensions: every server/ext_*.py module has register(A), where A is this module (A.route, A.need_case,
# A.JM, A.FE, A.CACHE …). A module that fails to load is reported and skipped; it never stops the server.
# ---------------------------------------------------------------------------
EXT_ERRORS = {}


def _load_extensions():
    import importlib
    me = sys.modules[__name__]
    here = os.path.dirname(os.path.abspath(__file__))
    for path in sorted(glob.glob(os.path.join(here, "ext_*.py"))):
        name = os.path.splitext(os.path.basename(path))[0]
        try:
            mod = importlib.import_module(name)
            reg = getattr(mod, "register", None)
            if callable(reg):
                reg(me)
        except Exception:  # noqa
            EXT_ERRORS[name] = traceback.format_exc()
            print(f"[eklenti] {name} yüklenemedi:\n{EXT_ERRORS[name]}", file=sys.stderr, flush=True)


@route("GET", "/api/ext")
def api_ext(q, body):
    here = os.path.dirname(os.path.abspath(__file__))
    names = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(here, "ext_*.py")))
    return {"loaded": [n for n in names if n not in EXT_ERRORS], "errors": EXT_ERRORS}


_load_extensions()

# Docker / Podman image (Dockerfile): inside a container the server has to listen on 0.0.0.0 so that a published
# port reaches it (docker run -p 127.0.0.1:8642:8642 …). Allowed ONLY with MYFOAM_CONTAINER=1 AND a container
# marker file; the Host/Origin/CSRF checks of Handler stay as they are (the browser still uses localhost:<port>).
CONTAINER_MARKERS = ("/.dockerenv", "/run/.containerenv")


def container_bind_allowed(host):
    return (host == "0.0.0.0" and os.environ.get("MYFOAM_CONTAINER") == "1"
            and any(os.path.exists(p) for p in CONTAINER_MARKERS))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8642)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1") and not container_bind_allowed(args.host):
        # the API runs programs and writes files with the user's rights and has no authentication:
        # never expose it to the network
        sys.exit(f"myFoam yalnızca bu bilgisayardan (127.0.0.1) dinler; --host {args.host} reddedildi.")
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    srv.daemon_threads = True
    # warm caches in the background (BC type whitelist, tutorial index)
    threading.Thread(target=lambda: (VD.known_bc_types(), api_tutorials({}, {})), daemon=True).start()
    threading.Thread(target=_startup_scan, daemon=True).start()
    print(f"myFoam {VERSION} — OpenFOAM {FE.version} ({FE.bashrc})")
    print(f"Vaka klasörü: {FE.settings['cases_root']}")
    print(f"Arayüz: http://localhost:{args.port}", flush=True)
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
