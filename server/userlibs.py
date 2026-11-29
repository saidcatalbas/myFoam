"""User-compiled OpenFOAM code (boundary conditions, function objects, fvOptions, turbulence models, solvers).

* discovery   — asks OpenFOAM itself which run-time selectable types a library adds:
                <solver> -lib <lib> -listScalarBCs/-listVectorBCs/-listFunctionObjects/-listFvOptions/-listTurbulenceModels
                and diffs the result against the same listing without the library (exact, no guessing)
* registry    — ~/.myfoam/userlibs.json  {libs: {name: {path, mtime, types, loadError, project}}, apps: {...}}
* catalog     — injects user types into catalog.BC_TYPES / FUNCTION_OBJECTS / RAS_MODELS / LES_MODELS and user
                solvers into catalog.SOLVERS (a cloned solver inherits its parent's family/fields/algorithm), so
                templates, forms and pre-flight checks treat them like built-in ones
* libs        — controlDict `libs (...)` helpers and the pre-flight rules for user libraries
"""

from __future__ import annotations

import copy
import glob
import json
import os
import re
import subprocess
import tempfile
import threading
import time

import catalog as C
import foamenv
from jobs import no_window as _nowin
import foamdict as fd

HOME = os.path.expanduser("~")
CONF_DIR = os.path.join(HOME, ".myfoam")
REG_FILE = os.path.join(CONF_DIR, "userlibs.json")
BASE_FILE = os.path.join(CONF_DIR, "basetypes.json")
LIBTYPES_FILE = os.path.join(CONF_DIR, "libtypes.json")
CAT_USER = "Kendi derlediklerim"

LIST_OPTS = {
    "scalarBC": "-listScalarBCs",
    "vectorBC": "-listVectorBCs",
    "functionObject": "-listFunctionObjects",
    "fvOption": "-listFvOptions",
    "turbulence": "-listTurbulenceModels",
}
KIND_LABEL = {"scalarBC": "Skaler sınır koşulu", "vectorBC": "Vektör sınır koşulu", "functionObject": "Fonksiyon nesnesi",
              "fvOption": "fvOption kaynağı", "RAS": "RAS türbülans modeli", "LES": "LES türbülans modeli"}

_lock = threading.RLock()
_injected = {"BC_TYPES": set(), "FUNCTION_OBJECTS": set(), "SOLVERS": set(), "RAS_MODELS": set(), "LES_MODELS": set()}
_reg_cache = None


# ---------------------------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------------------------

def norm_lib(s):
    """'"libmyBC.so"' / 'libmyBC' / 'myBC' -> 'myBC' (OpenFOAM accepts all three spellings)."""
    s = (s or "").strip().strip('"').strip("'")
    s = os.path.basename(s)
    for ext in (".so", ".dll"):
        if s.endswith(ext):
            s = s[:-len(ext)]
    if s.startswith("lib") and len(s) > 3:
        s = s[3:]
    return s


def lib_file(name):
    return f"lib{norm_lib(name)}{foamenv.SO}"


def _json_load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _json_save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, path)


def lib_dirs(fe, system=False):
    env = fe.env
    ds = [env.get("FOAM_USER_LIBBIN", ""), env.get("FOAM_SITE_LIBBIN", "")]
    if system:
        lb = env.get("FOAM_LIBBIN", "")
        ds += [lb] + sorted(glob.glob(os.path.join(lb, "*"))) if lb else []
        ds += [p for p in env.get("LD_LIBRARY_PATH", "").split(":") if p]
    out = []
    for d in ds:
        if d and os.path.isdir(d) and d not in out:
            out.append(d)
    return out


def app_dirs(fe):
    env = fe.env
    return [d for d in (env.get("FOAM_USER_APPBIN", ""), env.get("FOAM_SITE_APPBIN", "")) if d and os.path.isdir(d)]


def find_lib(fe, name):
    fn = lib_file(name)
    for d in lib_dirs(fe, system=True):
        p = os.path.join(d, fn)
        if os.path.exists(p):
            return p
    return None


def other_version_libs(fe, name):
    """Copies of the library built for other OpenFOAM versions (~/OpenFOAM/<user>-<ver>/platforms/*/lib)."""
    fn = lib_file(name)
    cur = os.path.realpath(fe.env.get("FOAM_USER_LIBBIN", "") or "/nonexistent")
    out = []
    for p in glob.glob(os.path.join(HOME, "OpenFOAM", "*", "platforms", "*", "lib", fn)):
        if os.path.realpath(os.path.dirname(p)) != cur:
            m = re.search(r"OpenFOAM/[^/]*?-(v?\d+[\w.]*)/", p)
            out.append({"path": p, "version": m.group(1) if m else "?"})
    return out


def probe_app(fe):
    apps = fe.apps()
    for a in ("simpleFoam", "pimpleFoam", "icoFoam"):
        if a in apps:
            return a
    return next((a for a in apps if a.endswith("Foam")), "simpleFoam")


# ---------------------------------------------------------------------------------------------
# listing parser / type discovery
# ---------------------------------------------------------------------------------------------

def parse_lists(text):
    """Parse OpenFOAM '-listXxx' output into {header: [names]}.

    Handles both forms:   header \\n N \\n ( \\n a \\n b \\n )      and      header7(a b c)  /  3(a b c)
    """
    i = text.find("// * * *")
    if i >= 0:
        text = text[text.find("\n", i) + 1:]
    out = {}
    header = None
    acc = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("-->") or line in ("End", "FOAM exiting"):
            continue
        if acc is not None:
            if line == ")":
                out[header or "?"] = acc
                acc = None
            else:
                acc.extend(line.split())
            continue
        m = re.match(r"^(.*?)(\d+)\((.*)\)$", line)
        if m:
            h = m.group(1).strip() or header or "?"
            out[h] = m.group(3).split()
            header = h
            continue
        if re.fullmatch(r"\d+", line):
            continue
        if line == "(":
            acc = []
            continue
        header = line
    return out


def _sections_to_types(key, secs):
    if key == "scalarBC":
        return sorted(set(secs.get("scalarBCs", [])))
    if key == "vectorBC":
        return sorted(set(secs.get("vectorBCs", [])))
    if key == "fvOption":
        return sorted(set(secs.get("fvOptions", [])))
    if key == "functionObject":
        s = set()
        for h, v in secs.items():
            if h.lower().startswith("functionobject"):
                s.update(v)
        return sorted(s)
    if key == "turbulence":
        return {"RAS": sorted(set(secs.get("RAS models", []))), "LES": sorted(set(secs.get("LES models", [])))}
    return []


def list_types(fe, libs=(), timeout=120):
    """Run the probe solver once per listing option with the given libraries loaded."""
    app = probe_app(fe)
    res = {"app": app, "types": {}, "errors": []}
    libargs = []
    for lb in libs:
        libargs += ["-lib", lb]
    with tempfile.TemporaryDirectory(prefix="myfoam-list-") as td:
        for key, opt in LIST_OPTS.items():
            try:
                r = subprocess.run(fe.resolve([app] + libargs + [opt]), cwd=td, env=fe.env, capture_output=True, text=True, **_nowin(),
                                   timeout=timeout, errors="replace")
            except (OSError, subprocess.TimeoutExpired) as e:
                res["errors"].append(f"{opt}: {e}")
                continue
            out = r.stdout + "\n" + r.stderr
            for m in re.finditer(r"Could not load \"?([^\"\n]+)\"?\s*\n?(.*)", out):
                msg = (m.group(1) + " " + m.group(2)).strip()
                if msg not in res["errors"]:
                    res["errors"].append(msg)
            for m in re.finditer(r"(undefined symbol: \S+)", out):
                if m.group(1) not in " ".join(res["errors"]):
                    res["errors"].append(m.group(1))
            res["types"][key] = _sections_to_types(key, parse_lists(r.stdout))
    return res


def base_types(fe, force=False):
    """Types available in the probe solver without extra libraries (cached per installation)."""
    app = probe_app(fe)
    exe = fe.which(app) or ""
    key = f"{fe.version}|{app}|{exe}|{os.path.getmtime(exe) if exe and os.path.exists(exe) else 0}"
    d = _json_load(BASE_FILE, {})
    if not force and d.get("key") == key and d.get("types"):
        return d["types"]
    r = list_types(fe)
    _json_save(BASE_FILE, {"key": key, "types": r["types"], "time": time.time()})
    return r["types"]


def _diff(with_lib, base):
    out = {}
    for k, v in with_lib.items():
        if isinstance(v, dict):
            for sub, names in v.items():
                extra = sorted(set(names) - set((base.get(k) or {}).get(sub, [])))
                if extra:
                    out[sub] = extra
        else:
            extra = sorted(set(v) - set(base.get(k) or []))
            if extra:
                out[k] = extra
    return out


def types_for_lib(fe, path_or_name, base=None):
    base = base if base is not None else base_types(fe)
    r = list_types(fe, [path_or_name])
    return _diff(r["types"], base), r["errors"]


# ---------------------------------------------------------------------------------------------
# registry
# ---------------------------------------------------------------------------------------------

def load_registry():
    global _reg_cache
    with _lock:
        if _reg_cache is None:
            _reg_cache = _json_load(REG_FILE, {})
            _reg_cache.setdefault("libs", {})
            _reg_cache.setdefault("apps", {})
            _reg_cache.setdefault("projects", {})
        return _reg_cache


def save_registry(reg):
    global _reg_cache
    with _lock:
        _reg_cache = reg
        _json_save(REG_FILE, reg)


def link_project(target, kind, project_dir, meta=None):
    """Called by the compiler module: remembers which source project produces a library/app."""
    reg = load_registry()
    with _lock:
        reg["projects"][target] = {"kind": kind, "dir": project_dir, "meta": meta or {}}
        if kind == "app" and meta and meta.get("parent"):
            reg["apps"].setdefault(target, {})["parent"] = meta["parent"]
        save_registry(reg)


def _guess_parent(name):
    low = name.lower()
    best = None
    for s in C.SOLVERS:
        if s.lower() in low and (best is None or len(s) > len(best)):
            best = s
    return best


def scan(fe, force=False, only=None):
    """Re-scan user/site lib + app dirs. Probes new or changed libraries only (unless force)."""
    with _lock:
        reg = load_registry()
        base = base_types(fe, force=force)
        seen = set()
        changed = []
        for d in lib_dirs(fe):
            for p in sorted(glob.glob(os.path.join(d, "lib*" + foamenv.SO))):
                name = norm_lib(p)
                if only and name not in only:
                    seen.add(name)
                    continue
                seen.add(name)
                st = os.stat(p)
                ent = reg["libs"].get(name)
                if not force and ent and ent.get("path") == p and ent.get("mtime") == st.st_mtime and ent.get("size") == st.st_size:
                    continue
                types, errors = types_for_lib(fe, os.path.basename(p), base)   # -lib needs the name, not a path
                reg["libs"][name] = {"path": p, "mtime": st.st_mtime, "size": st.st_size, "types": types,
                                     "loadError": "; ".join(errors) or None, "scanned": time.time(),
                                     "site": d == fe.env.get("FOAM_SITE_LIBBIN")}
                changed.append(name)
        for name in list(reg["libs"]):
            if name not in seen:
                reg["libs"].pop(name)
                changed.append(name)
        apps = {}
        for d in app_dirs(fe):
            for a in sorted(os.listdir(d)):
                p = os.path.join(d, a)
                if not os.access(p, os.X_OK) or os.path.isdir(p):
                    continue
                if foamenv.WINDOWS:
                    if not a.lower().endswith(".exe"):
                        continue
                    a = a[:-4]
                prev = reg["apps"].get(a, {})
                proj = reg["projects"].get(a, {})
                parent = (proj.get("meta") or {}).get("parent") or prev.get("parent") or _guess_parent(a)
                apps[a] = {"path": p, "mtime": os.path.getmtime(p), "parent": parent}
        reg["apps"] = apps
        reg["projects"] = {k: v for k, v in reg["projects"].items() if os.path.isdir(v.get("dir", ""))}
        reg["foamVersion"] = fe.version
        reg["scanned"] = time.time()
        save_registry(reg)
        apply_to_catalog(reg)
        return {"changed": changed, "registry": public_registry(fe, reg)}


def project_for(target):
    reg = load_registry()
    p = reg["projects"].get(target)
    return p if p and os.path.isdir(p.get("dir", "")) else None


def newest_source(dir_):
    t = 0
    for root, dirs, files in os.walk(dir_):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("lnInclude", "logs") and not x.startswith("linux")]
        if os.path.basename(root) == "Make":
            dirs[:] = []
        for f in files:
            if f.endswith((".C", ".H", ".c", ".h", ".cpp", ".hpp", ".cxx", ".hxx")) or root.endswith("Make"):
                try:
                    t = max(t, os.path.getmtime(os.path.join(root, f)))
                except OSError:
                    pass
    return t


def is_stale(target, built_path):
    proj = project_for(target)
    if not proj or not built_path or not os.path.exists(built_path):
        return False
    return newest_source(proj["dir"]) > os.path.getmtime(built_path) + 1


def public_registry(fe, reg=None):
    reg = reg or load_registry()
    libs = []
    for name, e in sorted(reg["libs"].items()):
        proj = project_for(name)
        libs.append({"name": name, "file": lib_file(name), "path": e["path"], "mtime": e["mtime"], "types": e.get("types", {}),
                     "loadError": e.get("loadError"), "project": proj["dir"] if proj else None,
                     "stale": is_stale(name, e["path"]), "site": e.get("site", False)})
    apps = []
    for name, e in sorted(reg["apps"].items()):
        proj = project_for(name)
        apps.append({"name": name, "path": e["path"], "mtime": e["mtime"], "parent": e.get("parent"),
                     "project": proj["dir"] if proj else None, "stale": is_stale(name, e["path"])})
    return {"libs": libs, "apps": apps, "dirs": {"lib": fe.env.get("FOAM_USER_LIBBIN"), "app": fe.env.get("FOAM_USER_APPBIN")},
            "scanned": reg.get("scanned"), "probe": probe_app(fe)}


def user_types():
    """type -> {kind, lib} for every type a registered library adds."""
    out = {}
    for name, e in load_registry()["libs"].items():
        for kind, names in (e.get("types") or {}).items():
            for t in names:
                d = out.setdefault(t, {"kinds": [], "lib": name})
                d["kinds"].append(kind)
    return out


# ---------------------------------------------------------------------------------------------
# parameters of a user type (sidecar myfoam.json or source scan)
# ---------------------------------------------------------------------------------------------

_RX_DICT = re.compile(
    r"\b(?:dict|dict_|coeffs_?|coeffDict\(\)|\w*[Dd]ict\w*)\s*\.\s*"
    r"(get|getOrDefault|getCheck|getCheckOrDefault|lookup|lookupOrDefault|subDict|subOrEmptyDict|readEntry|readIfPresent)"
    r"\s*(?:<\s*([\w:]+)\s*>)?\s*\(\s*\"(\w+)\"\s*(?:,\s*([^;{}]*?))?\)\s*[),;.]")
_RX_FIELD = re.compile(r"\(\s*\"(\w+)\"\s*,\s*dict\s*,\s*p\.size\(\)\s*\)")
_RX_FN1 = re.compile(r"(?:Patch)?Function1(?:<[^>]*>)?\s*::\s*New(?:IfPresent)?\s*\(([^;\"]*?)\"(\w+)\"")
_SKIP_KEYS = {"type", "value", "patchType", "name", "libs", "region", "enabled", "log", "writeControl", "writeInterval",
              "executeControl", "executeInterval", "timeStart", "timeEnd", "selectionMode", "cellZone", "cellSet", "points"}


def _kind_of(t, key):
    t = (t or "").split("::")[-1]
    if t in ("scalar", "label", "double", "float", "int"):
        return "scalar"
    if t in ("vector", "point"):
        return "vector"
    if t in ("bool", "Switch"):
        return "bool"
    if t in ("word", "fileName", "string", "keyType"):
        return "word"
    if t in ("Type",) or key in ("refValue", "refGradient", "inletValue", "gradient"):
        return "value"
    return "raw"


def scan_params(src_dir, type_name=None):
    """Dictionary keys the sources read. Returns [[key, kind, default, label]]."""
    params = []
    seen = set()
    files = []
    for root, dirs, fs in os.walk(src_dir):
        dirs[:] = [x for x in dirs if x not in ("Make", "lnInclude", "logs") and not x.startswith(".")]
        files += [os.path.join(root, f) for f in fs if f.endswith((".C", ".H", ".cxx", ".hxx"))]
    if type_name:
        pref = [f for f in files if os.path.basename(f).startswith(type_name)]
        files = pref + [f for f in files if f not in pref]
    for f in files:
        try:
            with open(f, errors="replace") as fh:
                src = fh.read()
        except OSError:
            continue
        src = re.sub(r"//[^\n]*", "", src)
        for m in _RX_DICT.finditer(src):
            fnn, typ, key, rest = m.groups()
            if key in seen or key in _SKIP_KEYS:
                continue
            seen.add(key)
            default = None
            if fnn in ("getOrDefault", "getCheckOrDefault", "lookupOrDefault") and rest:
                default = rest.split(",")[0].strip()
                default = re.sub(r"^\w+\((.*)\)$", r"\1", default).strip('"')
            kind = "raw" if fnn in ("subDict", "subOrEmptyDict") else _kind_of(typ, key)
            if fnn == "readEntry" and rest:
                kind = "raw"
            # optional entries are not pre-filled (OpenFOAM uses its own default); the label shows it
            params.append([key, kind, None, key + ("" if default is None else f" (isteğe bağlı, varsayılan {default})")])
        for m in _RX_FIELD.finditer(src):
            key = m.group(1)
            if key in seen or key in _SKIP_KEYS:
                continue
            seen.add(key)
            params.append([key, "value", None, key + " (alan)"])
        for m in _RX_FN1.finditer(src):
            key = m.group(2)
            if key in seen or key in _SKIP_KEYS:
                continue
            seen.add(key)
            params.append([key, "raw", None, key + " (Function1, ör. constant 1 / table / sine)"])
    return params


def type_meta(target_lib, type_name):
    """{desc, params} from the project's myfoam.json sidecar, else scanned from its sources."""
    proj = project_for(target_lib)
    if not proj:
        return {"desc": None, "params": []}
    meta = _json_load(os.path.join(proj["dir"], "myfoam.json"), {})
    t = (meta.get("types") or {}).get(type_name)
    if t and t.get("params") is not None:
        return {"desc": t.get("desc") or meta.get("desc"), "params": t["params"]}
    return {"desc": (t or {}).get("desc") or meta.get("desc"), "params": scan_params(proj["dir"], type_name)}


# ---------------------------------------------------------------------------------------------
# catalog injection
# ---------------------------------------------------------------------------------------------

def _turb_fields(name):
    n = name.lower()
    if "omega" in n:
        return ["k", "omega", "nut"]
    if "epsilon" in n or "keps" in n:
        return ["k", "epsilon", "nut"]
    if "spalart" in n or "nutilda" in n:
        return ["nuTilda", "nut"]
    if "kequation" in n or n.startswith("k"):
        return ["k", "nut"]
    return ["nut"]


def apply_to_catalog(reg=None):
    reg = reg or load_registry()
    with _lock:
        for tbl, keys in _injected.items():
            d = getattr(C, tbl)
            for k in keys:
                if d.get(k, {}).get("user"):
                    d.pop(k, None)
            keys.clear()
        for lib, e in reg["libs"].items():
            types = e.get("types") or {}
            sc, vc = set(types.get("scalarBC", [])), set(types.get("vectorBC", []))
            for t in sorted(sc | vc):
                if t in C.BC_TYPES:
                    continue
                meta = type_meta(lib, t)
                fields = "any" if (t in sc and t in vc) else ("scalar" if t in sc else "vector")
                params = meta["params"] or []
                if not any(p[0] == "value" for p in params):
                    params = params + [["value", "value", None, "Değer"]]
                C.BC_TYPES[t] = dict(fields=fields, cat=CAT_USER, params=params, user=True, lib=lib,
                                     desc=meta["desc"] or f"Kendi derlediğiniz koşul (lib{lib}.so). Seçildiğinde controlDict 'libs' listesine eklenir.")
                _injected["BC_TYPES"].add(t)
            for t in types.get("functionObject", []):
                if t in C.FUNCTION_OBJECTS:
                    continue
                meta = type_meta(lib, t)
                params = [p for p in (meta["params"] or []) if p[1] != "value"] + [["writeControl", "word", "timeStep", ""]]
                C.FUNCTION_OBJECTS[t] = {"label": f"{t} (kendi)", "lib": lib, "params": params, "user": True,
                                         "desc": meta["desc"] or f"lib{lib}.so içindeki fonksiyon nesnesi"}
                _injected["FUNCTION_OBJECTS"].add(t)
            for sub, tbl in (("RAS", "RAS_MODELS"), ("LES", "LES_MODELS")):
                d = getattr(C, tbl)
                for t in types.get(sub, []):
                    if t in d:
                        continue
                    d[t] = dict(fields=_turb_fields(t), user=True, lib=lib, desc=f"Kendi derlediğiniz model (lib{lib}.so)")
                    _injected[tbl].add(t)
        for app, e in reg["apps"].items():
            if app in C.SOLVERS and not C.SOLVERS[app].get("user"):
                continue
            parent = e.get("parent")
            base = copy.deepcopy(C.SOLVERS.get(parent)) if parent in C.SOLVERS else \
                dict(family="other", steady=False, algo="PIMPLE", turb=True, template=False)
            base.update(cat=CAT_USER, user=True, parent=parent,
                        desc=(f"Kendi derlediğiniz çözücü — {parent} tabanlı (şablonlar ve ön kontrol {parent} gibi davranır)."
                              if parent in C.SOLVERS else "Kendi derlediğiniz uygulama (atası bilinmiyor; şablon yok)."))
            C.SOLVERS[app] = base
            _injected["SOLVERS"].add(app)


# ---------------------------------------------------------------------------------------------
# controlDict libs
# ---------------------------------------------------------------------------------------------

_RX_TOK = re.compile(r'"[^"]*"|[^\s()]+')


def parse_libs_text(txt):
    if not txt:
        return []
    return [t for t in _RX_TOK.findall(txt) if t not in ("(", ")")]


def case_libs(case):
    p = os.path.join(case, "system", "controlDict")
    if not os.path.exists(p):
        return []
    try:
        doc = fd.load(p)
    except Exception:  # noqa
        return []
    return parse_libs_text(doc.get_text(["libs"], ""))


def ensure_libs(case, names, backup=None):
    """Append missing libraries to controlDict libs. Returns the list of added names."""
    p = os.path.join(case, "system", "controlDict")
    doc = fd.load(p)
    cur = parse_libs_text(doc.get_text(["libs"], ""))
    have = {norm_lib(x) for x in cur}
    added = []
    for n in names:
        if norm_lib(n) not in have:
            cur.append(f'"{lib_file(n)}"')
            have.add(norm_lib(n))
            added.append(norm_lib(n))
    if added:
        if backup:
            backup("system/controlDict")
        doc.set(["libs"], "(" + " ".join(cur) + ")")
        fd.save(doc)
    return added


def remove_libs(case, names, backup=None):
    p = os.path.join(case, "system", "controlDict")
    doc = fd.load(p)
    cur = parse_libs_text(doc.get_text(["libs"], ""))
    drop = {norm_lib(n) for n in names}
    keep = [x for x in cur if norm_lib(x) not in drop]
    if len(keep) != len(cur):
        if backup:
            backup("system/controlDict")
        if keep:
            doc.set(["libs"], "(" + " ".join(keep) + ")")
        else:
            doc.delete(["libs"]) if hasattr(doc, "delete") else doc.set(["libs"], "()")
        fd.save(doc)
    return sorted(drop)


def libs_status(fe, case):
    out = []
    reg = load_registry()
    for tok in case_libs(case):
        n = norm_lib(tok)
        path = find_lib(fe, n)
        e = reg["libs"].get(n)
        st = {"token": tok, "name": n, "path": path, "user": bool(e), "found": bool(path),
              "types": (e or {}).get("types", {}), "loadError": (e or {}).get("loadError"),
              "stale": bool(e) and is_stale(n, e["path"]), "other": [] if path else other_version_libs(fe, n)}
        out.append(st)
    return out


def types_for_case_libs(fe, case):
    """Types added by every library the case loads (system ones too), cached by path+mtime."""
    cache = _json_load(LIBTYPES_FILE, {})
    base = None
    res = set()
    dirty = False
    for tok in case_libs(case):
        p = find_lib(fe, tok)
        if not p:
            continue
        key = f"{p}|{os.path.getmtime(p)}"
        if key not in cache:
            if base is None:
                base = base_types(fe)
            types, errors = types_for_lib(fe, os.path.basename(p), base)
            cache[key] = {"types": types, "errors": errors}
            dirty = True
        for v in (cache[key]["types"] or {}).values():
            res.update(v)
    if dirty:
        _json_save(LIBTYPES_FILE, cache)
    return res


# ---------------------------------------------------------------------------------------------
# pre-flight rules
# ---------------------------------------------------------------------------------------------

def _required_types(case, t0):
    """[(type, kind, file, path, ownLibs)] used by the case."""
    req = []
    zd = os.path.join(case, t0) if t0 else None
    if zd and os.path.isdir(zd):
        for f in sorted(os.listdir(zd)):
            p = os.path.join(zd, f)
            if not os.path.isfile(p) or os.path.getsize(p) > 50_000_000:
                continue
            try:
                doc = fd.load(p)
                bf = doc.get(["boundaryField"], {}) or {}
            except Exception:  # noqa
                continue
            if not isinstance(bf, dict):
                continue
            for patch, e in bf.items():
                if isinstance(e, dict) and isinstance(e.get("type"), str):
                    req.append((e["type"], "bc", f"{t0}/{f}", ["boundaryField", patch, "type"], []))
    cd = os.path.join(case, "system", "controlDict")
    if os.path.exists(cd):
        try:
            funcs = fd.load(cd).get(["functions"], {}) or {}
        except Exception:  # noqa
            funcs = {}
        if isinstance(funcs, dict):
            for name, e in funcs.items():
                if isinstance(e, dict) and isinstance(e.get("type"), str):
                    req.append((e["type"], "fo", "system/controlDict", ["functions", name, "type"],
                                parse_libs_text(e.get("libs") if isinstance(e.get("libs"), str) else "")))
    for rel in ("constant/fvOptions", "system/fvOptions", "constant/fvModels", "constant/fvConstraints"):
        p = os.path.join(case, rel)
        if os.path.exists(p):
            try:
                d = fd.load(p).to_json()
            except Exception:  # noqa
                continue
            for name, e in (d or {}).items():
                if isinstance(e, dict) and isinstance(e.get("type"), str):
                    req.append((e["type"], "fvOption", rel, [name, "type"],
                                parse_libs_text(e.get("libs") if isinstance(e.get("libs"), str) else "")))
    for rel in ("constant/turbulenceProperties", "constant/momentumTransport"):
        p = os.path.join(case, rel)
        if os.path.exists(p):
            try:
                d = fd.load(p).to_json()
            except Exception:  # noqa
                continue
            for sub, key in (("RAS", "RASModel"), ("RAS", "model"), ("LES", "LESModel"), ("LES", "model")):
                v = (d.get(sub) or {}).get(key) if isinstance(d.get(sub), dict) else None
                if isinstance(v, str) and d.get("simulationType") == sub:
                    req.append((v, "turbulence", rel, [sub, key], []))
            break
    return req


def check_case(fe, case, t0, issue):
    """Pre-flight issues for user-compiled code. `issue` is validate.issue()."""
    out = []
    reg = load_registry()
    if not reg["libs"] and not reg["apps"] and not case_libs(case):
        return out
    ut = user_types()
    loaded = {norm_lib(x) for x in case_libs(case)}
    need = {}
    for typ, kind, rel, path, own in _required_types(case, t0):
        u = ut.get(typ)
        if not u:
            continue
        if u["lib"] in loaded or u["lib"] in {norm_lib(x) for x in own}:
            continue
        need.setdefault(u["lib"], []).append((typ, kind, rel, path))
    for lib, uses in need.items():
        names = ", ".join(sorted({u[0] for u in uses}))
        files = ", ".join(sorted({u[2] for u in uses}))
        out.append(issue("lib-not-loaded", "error", f"lib{lib}.so yüklenmiyor ({names})",
                         f"{files} içinde kendi derlediğiniz '{names}' tipi kullanılıyor, ama bu tipi içeren lib{lib}.so "
                         f"controlDict 'libs' listesinde yok. Çözücü 'Unknown … type' hatasıyla duracak.",
                         {"stage": "setup", "panel": "control", "file": "system/controlDict", "path": ["libs"]},
                         fixes=[{"label": f"libs listesine lib{lib}.so ekle", "kind": "action", "action": "ensureLibs", "libs": [lib]}]))
    for st in libs_status(fe, case):
        n = st["name"]
        if not st["found"]:
            if st["other"]:
                vers = ", ".join(sorted({o["version"] for o in st["other"]}))
                proj = project_for(n)
                out.append(issue("lib-other-version", "error", f"lib{n}.so başka OpenFOAM sürümü için derlenmiş ({vers})",
                                 f"Kütüphane yalnızca {vers} kullanıcı dizininde var; {fe.version} ile çalışmaz (ABI farklı). "
                                 f"Kaynağı bu sürümle yeniden derleyin.",
                                 {"stage": "setup", "panel": "dev", "file": "system/controlDict", "path": ["libs"]},
                                 fixes=([{"label": "Projeyi derle", "kind": "action", "action": "devBuild", "project": proj["dir"]}] if proj else [])
                                 + [{"label": "Derleyici paneline git", "kind": "navigate", "panel": "dev"}]))
            else:
                proj = project_for(n)
                out.append(issue("lib-missing", "error", f"Kütüphane bulunamadı: {st['token']}",
                                 f"controlDict 'libs' içindeki {st['token']} hiçbir kütüphane dizininde yok "
                                 f"($FOAM_USER_LIBBIN, $FOAM_SITE_LIBBIN, $FOAM_LIBBIN). Yazım hatası ya da derlenmemiş bir proje olabilir.",
                                 {"stage": "setup", "panel": "control", "file": "system/controlDict", "path": ["libs"]},
                                 fixes=([{"label": "Projeyi derle", "kind": "action", "action": "devBuild", "project": proj["dir"]}] if proj else [])
                                 + [{"label": f"{st['token']} kaldır", "kind": "action", "action": "removeLibs", "libs": [n]}]))
            continue
        if st["loadError"]:
            out.append(issue("lib-load-error", "error", f"lib{n}.so yüklenemiyor",
                             f"OpenFOAM kütüphaneyi açamadı: {st['loadError'][:300]}. 'undefined symbol' genellikle Make/options içinde "
                             f"LIB_LIBS (-l…) eksik olduğu anlamına gelir.",
                             {"stage": "setup", "panel": "dev"},
                             fixes=[{"label": "Derleyici paneline git", "kind": "navigate", "panel": "dev"}]))
        if st["stale"]:
            proj = project_for(n)
            out.append(issue("lib-stale", "warning", f"lib{n}.so kaynaktan eski",
                             "Proje kaynak dosyaları son derlemeden sonra değişmiş; çalıştırma eski kodu kullanacak.",
                             {"stage": "setup", "panel": "dev"},
                             fixes=[{"label": "Yeniden derle", "kind": "action", "action": "devBuild", "project": proj["dir"]}] if proj else []))
    # application
    cd = os.path.join(case, "system", "controlDict")
    try:
        app = fd.load(cd).get_text(["application"]) if os.path.exists(cd) else None
    except Exception:  # noqa
        app = None
    e = reg["apps"].get(app or "")
    if e and is_stale(app, e.get("path")):
        proj = project_for(app)
        out.append(issue("app-stale", "warning", f"{app} kaynaktan eski",
                         "Çözücü kaynak dosyaları son derlemeden sonra değişmiş.", {"stage": "setup", "panel": "dev"},
                         fixes=[{"label": "Yeniden derle", "kind": "action", "action": "devBuild", "project": proj["dir"]}] if proj else []))
    return out


_FE = None


def set_env(fe):
    global _FE
    _FE = fe


def get_env():
    return _FE
