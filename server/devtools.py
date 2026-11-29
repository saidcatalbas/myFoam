"""Compiler workspace for user OpenFOAM code (wmake projects).

Projects live in ~/myFoam/src/<name> (WSL file system — fast builds). A project is any directory with Make/files.

* generators   — OpenFOAM's own foamNewBC / foamNewFunctionObject / foamNewApp, plus "clone a solver" and
                 "clone a boundary condition" from $FOAM_SOLVERS / $FOAM_SRC (class names renamed, include paths fixed)
* Make/options — parsed into include / library lists and written back (other lines kept)
* diagnosis    — g++/ld/make output → Turkish explanations with fixes: missing header → -I + -l from the module that
                 owns it, undefined reference → library that defines it, cannot find -lX → closest library name …
"""

from __future__ import annotations

import difflib
import glob
import json
import os
import re
import shutil
import subprocess
import time

import foamenv
import userlibs as UL
from jobs import no_window as _nowin

HOME = os.path.expanduser("~")
CONF_DIR = os.path.join(HOME, ".myfoam")
DEFAULT_ROOT = os.path.join(HOME, "myFoam", "src")
SRC_EXT = (".C", ".cxx", ".cpp", ".cc", ".H", ".h", ".hxx", ".hpp")

# common modules offered in the Make/options form: label, include dir (relative to $(LIB_SRC)), library
MODULES = [
    ("finiteVolume", "finiteVolume", "finiteVolume"),
    ("meshTools", "meshTools", "meshTools"),
    ("sampling", "sampling", "sampling"),
    ("fvOptions", "fvOptions", "fvOptions"),
    ("fileFormats", "fileFormats", "fileFormats"),
    ("surfMesh", "surfMesh", "surfMesh"),
    ("dynamicMesh", "dynamicMesh", "dynamicMesh"),
    ("dynamicFvMesh", "dynamicFvMesh", "dynamicFvMesh"),
    ("turbulenceModels", "TurbulenceModels/turbulenceModels", "turbulenceModels"),
    ("incompressibleTurbulenceModels", "TurbulenceModels/incompressible", "incompressibleTurbulenceModels"),
    ("compressibleTurbulenceModels", "TurbulenceModels/compressible", "compressibleTurbulenceModels"),
    ("incompressibleTransportModels", "transportModels/incompressible", "incompressibleTransportModels"),
    ("transportModels", "transportModels", None),
    ("fluidThermophysicalModels", "thermophysicalModels/basic", "fluidThermophysicalModels"),
    ("specie", "thermophysicalModels/specie", "specie"),
    ("radiationModels", "thermophysicalModels/radiation", "radiationModels"),
    ("lagrangian", "lagrangian/basic", "lagrangian"),
    ("finiteArea", "finiteArea", "finiteArea"),
    ("functionObjects (field)", "functionObjects/field", "fieldFunctionObjects"),
    ("atmosphericModels", "atmosphericModels", "atmosphericModels"),
]


class DevError(Exception):
    pass


def dev_root(fe):
    r = os.path.expanduser(os.environ.get("MYFOAM_DEV_ROOT") or fe.settings.get("dev_root") or DEFAULT_ROOT)
    os.makedirs(r, exist_ok=True)
    return r


def safe_project(fe, path):
    root = os.path.realpath(dev_root(fe))
    p = os.path.realpath(os.path.expanduser(path or ""))
    if not (p == root or p.startswith(root + os.sep)) or p == root:
        raise DevError(f"Proje kök dizin dışında: {path}")
    if not os.path.isdir(p):
        raise DevError(f"Proje yok: {path}")
    return p


def safe_file(fe, proj, rel):
    p = os.path.realpath(os.path.join(proj, rel or ""))
    if not (p == proj or p.startswith(proj + os.sep)):
        raise DevError("Dosya proje dışında")
    return p


def _expand(fe, s):
    def rep(m):
        k = m.group(1) or m.group(2)
        if k == "LIB_SRC":
            k = "FOAM_SRC"
        return fe.env.get(k, m.group(0))
    return re.sub(r"\$\((\w+)\)|\$\{?(\w+)\}?", rep, s)


# ---------------------------------------------------------------------------------------------
# Make/files, Make/options
# ---------------------------------------------------------------------------------------------

def _vars(text):
    """{VAR: (start, end, tokens)} for `VAR = a \\ b` style assignments (continuations joined)."""
    out = {}
    for m in re.finditer(r"^([A-Za-z_]\w*)\s*[+:]?=[ \t]*((?:[^\n]*\\\n)*[^\n]*)", text, re.M):
        toks = [t for t in re.split(r"\s+", m.group(2).replace("\\\n", " ")) if t and t != "\\"]
        out[m.group(1)] = (m.start(), m.end(), toks)
    return out


def read_make(proj):
    files_p = os.path.join(proj, "Make", "files")
    opts_p = os.path.join(proj, "Make", "options")
    ft = open(files_p, errors="replace").read() if os.path.exists(files_p) else ""
    ot = open(opts_p, errors="replace").read() if os.path.exists(opts_p) else ""
    fv = _vars(ft)
    sources = []
    for line in ft.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "//")) or re.match(r"^[A-Za-z_]\w*\s*[+:]?=", s):
            continue
        sources.append(s)
    ov = _vars(ot)
    kind, target = None, None
    if "LIB" in fv:
        kind, target = "lib", fv["LIB"][2][0] if fv["LIB"][2] else ""
    elif "EXE" in fv:
        kind, target = "app", fv["EXE"][2][0] if fv["EXE"][2] else ""
    libs_var = "LIB_LIBS" if kind == "lib" else "EXE_LIBS"
    return {"filesText": ft, "optionsText": ot, "sources": sources, "kind": kind, "target": target,
            "inc": (ov.get("EXE_INC") or (0, 0, []))[2], "libs": (ov.get(libs_var) or (0, 0, []))[2], "libsVar": libs_var}


def _fmt_var(name, toks):
    if not toks:
        return f"{name} ="
    return f"{name} = \\\n" + " \\\n".join("    " + t for t in toks)


def write_options(proj, inc, libs):
    mk = read_make(proj)
    text = mk["optionsText"]
    for name, toks in (("EXE_INC", inc), (mk["libsVar"], libs)):
        v = _vars(text).get(name)
        block = _fmt_var(name, toks)
        if v:
            text = text[:v[0]] + block + text[v[1]:]
        else:
            text = text.rstrip("\n") + ("\n\n" if text.strip() else "") + block + "\n"
    if not text.endswith("\n"):
        text += "\n"
    os.makedirs(os.path.join(proj, "Make"), exist_ok=True)
    with open(os.path.join(proj, "Make", "options"), "w") as f:
        f.write(text)
    return read_make(proj)


def add_to_options(proj, inc=(), libs=()):
    mk = read_make(proj)
    cur_inc, cur_libs = list(mk["inc"]), list(mk["libs"])
    added = []
    for t in inc:
        if t not in cur_inc:
            cur_inc.append(t)
            added.append(t)
    for t in libs:
        if t not in cur_libs:
            cur_libs.append(t)
            added.append(t)
    if added:
        write_options(proj, cur_inc, cur_libs)
    return added


def modules(fe):
    src = fe.env.get("FOAM_SRC", "")
    out = []
    for label, inc, lib in MODULES:
        if os.path.isdir(os.path.join(src, inc, "lnInclude")) or os.path.isdir(os.path.join(src, inc)):
            has_ln = os.path.isdir(os.path.join(src, inc, "lnInclude"))
            out.append({"label": label, "inc": f"-I$(LIB_SRC)/{inc}" + ("/lnInclude" if has_ln else ""),
                        "lib": f"-l{lib}" if lib else None})
    return out


# ---------------------------------------------------------------------------------------------
# projects
# ---------------------------------------------------------------------------------------------

def target_info(fe, mk):
    t = mk.get("target") or ""
    if not t:
        return None, None
    path = _expand(fe, t)
    if mk["kind"] == "lib":
        name = UL.norm_lib(os.path.basename(t))
        if not path.endswith(foamenv.SO):
            path += foamenv.SO
    else:
        name = os.path.basename(t)
        if foamenv.EXE and not path.lower().endswith(foamenv.EXE):
            path += foamenv.EXE
    return name, path


def _last_build(proj):
    p = os.path.join(proj, "logs", "log.wmake")
    if not os.path.exists(p):
        return None
    try:
        with open(p, errors="replace") as f:
            f.seek(max(0, os.path.getsize(p) - 4000))
            tail = f.read()
    except OSError:
        return None
    m = re.findall(r"çıkış kodu (-?\d+)", tail)
    rc = int(m[-1]) if m else None
    return {"time": os.path.getmtime(p), "rc": rc, "ok": rc == 0}


def project_info(fe, proj):
    mk = read_make(proj)
    name, path = target_info(fe, mk)
    meta = UL._json_load(os.path.join(proj, "myfoam.json"), {})
    built = bool(path and os.path.exists(path))
    info = {"dir": proj, "name": os.path.basename(proj), "kind": mk["kind"], "target": name, "targetPath": path,
            "built": built, "builtTime": os.path.getmtime(path) if built else None,
            "stale": built and UL.newest_source(proj) > os.path.getmtime(path) + 1,
            "sources": mk["sources"], "meta": meta, "lastBuild": _last_build(proj)}
    if mk["kind"] == "lib" and name:
        e = UL.load_registry()["libs"].get(name)
        info["types"] = (e or {}).get("types", {})
        info["loadError"] = (e or {}).get("loadError")
    elif name:
        e = UL.load_registry()["apps"].get(name)
        info["parent"] = (e or {}).get("parent") or meta.get("parent")
    return info


def list_projects(fe):
    root = dev_root(fe)
    out = []
    for mf in sorted(glob.glob(os.path.join(root, "*", "Make", "files")) + glob.glob(os.path.join(root, "*", "*", "Make", "files"))):
        proj = os.path.dirname(os.path.dirname(mf))
        if any(os.path.dirname(os.path.dirname(o["dir"] + "/x/y")) == proj for o in out):
            continue
        try:
            out.append(project_info(fe, proj))
        except Exception as e:  # noqa
            out.append({"dir": proj, "name": os.path.basename(proj), "error": str(e)})
    return out


def file_tree(proj):
    out = []
    for root, dirs, files in os.walk(proj):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ("lnInclude",) and not re.match(r"linux|darwin", d))
        rel = os.path.relpath(root, proj)
        if rel != "." and rel.split(os.sep)[0] in ("Make",) and rel != "Make":
            continue
        for f in sorted(files):
            p = os.path.join(root, f)
            r = os.path.normpath(os.path.join(rel, f)).replace(os.sep, "/")
            out.append({"path": r, "size": os.path.getsize(p), "mtime": os.path.getmtime(p)})
    return out


def _valid_name(name):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{1,60}", name or ""):
        raise DevError("Ad yalnızca harf, rakam ve _ içerebilir ve harfle başlamalı (ör. parabolicInlet).")


def _write_meta(proj, meta):
    with open(os.path.join(proj, "myfoam.json"), "w") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)


def _run(fe, cmd, cwd, timeout=120):
    r = subprocess.run(fe.resolve(cmd), cwd=cwd, env=fe.env, capture_output=True, text=True, timeout=timeout, errors="replace",
                       **_nowin())
    if r.returncode != 0:
        raise DevError(f"{' '.join(cmd)} başarısız: {(r.stdout + r.stderr)[-600:]}")
    return r.stdout + r.stderr


def create_project(fe, kind, name, opts=None):
    opts = opts or {}
    _valid_name(name)
    root = dev_root(fe)
    proj = os.path.join(root, name)
    if os.path.exists(proj):
        raise DevError(f"'{name}' adında bir proje zaten var.")
    meta = {"kind": kind, "created": time.time(), "generator": kind}
    if kind == "bc":
        base = opts.get("base", "fixedValue")
        ftype = opts.get("fieldType", "vector")
        if base not in ("fixedValue", "mixed") or ftype not in ("scalar", "vector", "tensor", "symmTensor", "sphericalTensor", "all"):
            raise DevError("Geçersiz temel/alan tipi")
        _run(fe, ["foamNewBC", "-" + base, "-" + ftype, name], root)
        meta["types"] = {name: {"desc": opts.get("desc") or f"{name}: {base} tabanlı {ftype} koşulu (foamNewBC şablonu)"}}
    elif kind == "fo":
        _run(fe, ["foamNewFunctionObject", name], root)
        meta["types"] = {name: {"desc": opts.get("desc") or f"{name}: fonksiyon nesnesi (foamNewFunctionObject şablonu)"}}
    elif kind == "app":
        _run(fe, ["foamNewApp", name], root)
    elif kind == "cloneSolver":
        parent = opts.get("parent")
        src = find_solver_source(fe, parent)
        if not src:
            raise DevError(f"{parent} kaynak kodu bulunamadı ($FOAM_SOLVERS içinde).")
        clone_solver(fe, src, parent, proj, name)
        meta.update(parent=parent, clonedFrom=src)
    elif kind == "cloneBC":
        bc = opts.get("source")
        srcs = {b["type"]: b for b in bc_sources(fe)}
        if bc not in srcs:
            raise DevError(f"{bc} kaynağı bulunamadı.")
        clone_bc(fe, srcs[bc], proj, name)
        meta.update(clonedFrom=srcs[bc]["dir"], types={name: {"desc": opts.get("desc") or f"{name}: {bc} koşulunun kopyası"}})
    else:
        raise DevError(f"Bilinmeyen proje tipi: {kind}")
    if not os.path.isdir(proj):
        raise DevError("Üretici proje dizinini oluşturmadı.")
    _write_meta(proj, meta)
    info = project_info(fe, proj)
    if info["target"]:
        UL.link_project(info["target"], info["kind"], proj, meta)
    return info


# ---------------------------------------------------------------------------------------------
# cloning
# ---------------------------------------------------------------------------------------------

def find_solver_source(fe, solver):
    root = fe.env.get("FOAM_SOLVERS", "")
    if not solver or not root:
        return None
    for mf in glob.glob(os.path.join(root, "**", "Make", "files"), recursive=True):
        try:
            txt = open(mf, errors="replace").read()
        except OSError:
            continue
        if re.search(r"^EXE\s*=\s*\$\(FOAM_APPBIN\)/" + re.escape(solver) + r"\s*$", txt, re.M):
            return os.path.dirname(os.path.dirname(mf))
    return None


def _rel_to_abs_inc(tok, src_dir, fe):
    m = re.match(r"^-I(.+)$", tok)
    if not m or m.group(1).startswith(("$", "/")):
        return tok
    absp = os.path.normpath(os.path.join(src_dir, m.group(1)))
    sol = fe.env.get("FOAM_SOLVERS", "")
    if sol and absp.startswith(sol):
        return ("-I$(FOAM_SOLVERS)" + absp[len(sol):]).replace("\\", "/")
    return ("-I" + absp).replace("\\", "/")


def clone_solver(fe, src, parent, proj, name):
    def ignore(d, names):
        return [n for n in names if os.path.isdir(os.path.join(d, n)) and (
            os.path.exists(os.path.join(d, n, "Make", "files")) or re.match(r"linux|darwin|win64|lnInclude", n))]
    shutil.copytree(src, proj, ignore=ignore, symlinks=False)
    for ext in (".C", ".cxx"):
        a = os.path.join(proj, parent + ext)
        if os.path.exists(a):
            os.rename(a, os.path.join(proj, name + ext))
    fp = os.path.join(proj, "Make", "files")
    txt = open(fp).read()
    txt = re.sub(r"\b" + re.escape(parent) + r"(\.(?:C|cxx))\b", name + r"\1", txt)
    txt = re.sub(r"^EXE\s*=.*$", f"EXE = $(FOAM_USER_APPBIN)/{name}", txt, flags=re.M)
    with open(fp, "w") as f:
        f.write(txt)
    mk = read_make(proj)
    inc = [_rel_to_abs_inc(t, src, fe) for t in mk["inc"]]
    sol = fe.env.get("FOAM_SOLVERS", "")
    orig = "-I$(FOAM_SOLVERS)" + src[len(sol):] if sol and src.startswith(sol) else "-I" + src
    orig = orig.replace("\\", "/")        # make/wmake paths: always '/' (also on Windows)
    if orig not in inc:
        inc.append(orig)          # resolves '#include "../xyz.H"' style relative includes of the original layout
    write_options(proj, inc, mk["libs"])


_BC_CACHE = {}


def bc_sources(fe):
    """Derived boundary conditions in $FOAM_SRC that can be cloned: [{type, dir, files, module}]."""
    src = fe.env.get("FOAM_SRC", "")
    if src in _BC_CACHE:
        return _BC_CACHE[src]
    cache_f = os.path.join(CONF_DIR, "bcsources.json")
    d = UL._json_load(cache_f, {})
    if d.get("src") == src and d.get("version") == fe.version and d.get("list"):
        _BC_CACHE[src] = d["list"]
        return d["list"]
    out = []
    rx = re.compile(r"^(\w+?)FvPatch(Scalar|Vector|Tensor|SymmTensor|SphericalTensor)?Field\.H$")
    # native Windows runtime ships only the lnInclude trees (flat, one per module) + Make/; Linux has full sources
    flat = not os.path.isdir(os.path.join(src, "finiteVolume", "fields"))
    constraint = ("cyclic", "processor", "empty", "symmetry", "wedge", "jumpCyclic", "nonConformal", "calculated",
                  "sliced", "transform", "coupled", "basicSymmetry", "extrapolatedCalculated")
    for root, dirs, files in os.walk(src):
        if flat:
            dirs[:] = [x for x in dirs if x not in ("Make", "doc") and not x.startswith(".")]
            if os.path.basename(root) != "lnInclude":
                continue
            for fn in sorted(files):
                m = rx.match(fn)
                if not m:
                    continue
                base = m.group(1)
                if base.startswith(constraint):
                    continue
                try:
                    h = open(os.path.join(root, fn), errors="replace").read()
                except OSError:
                    continue
                tm = re.search(r'TypeName\("([\w:]+)"\)', h)
                if not tm:
                    continue
                own = sorted(f for f in files if f.startswith((base + "FvPatch", base + "PointPatch")) and f.endswith(SRC_EXT))
                out.append({"type": tm.group(1), "dir": root, "base": base,
                            "rel": os.path.relpath(os.path.dirname(root), src) + "/" + base,
                            "field": (m.group(2) or "template").lower(), "files": own})
            continue
        dirs[:] = [x for x in dirs if x not in ("lnInclude", "Make", "doc") and not x.startswith(".")]
        base = os.path.basename(root)
        for fn in files:
            m = rx.match(fn)
            if not m or m.group(1) != base:
                continue
            try:
                h = open(os.path.join(root, fn), errors="replace").read()
            except OSError:
                continue
            tm = re.search(r'TypeName\("([\w:]+)"\)', h)
            if not tm:
                continue
            if "/derived" not in root and "derived" not in root.lower() and "Patch" not in root:
                continue
            out.append({"type": tm.group(1), "dir": root, "base": base, "rel": os.path.relpath(root, src),
                        "field": (m.group(2) or "template").lower(), "files": sorted(os.listdir(root))})
            break
    out.sort(key=lambda x: x["type"].lower())
    seen = set()
    uniq = []
    for b in out:
        if b["type"] not in seen:
            seen.add(b["type"])
            uniq.append(b)
    UL._json_save(cache_f, {"src": src, "version": fe.version, "list": uniq})
    _BC_CACHE[src] = uniq
    return uniq


def _module_of(path, stop):
    d = path
    while d and d.startswith(stop) and d != stop:
        mf = os.path.join(d, "Make", "files")
        if os.path.exists(mf):
            m = re.search(r"^LIB\s*=\s*\S*/lib(\w+)", open(mf, errors="replace").read(), re.M)
            return d, (m.group(1) if m else None)
        d = os.path.dirname(d)
    return None, None


def clone_bc(fe, b, proj, name):
    src_dir, base = b["dir"], b["base"]
    os.makedirs(os.path.join(proj, "Make"))
    rx_word = re.compile(r"\b" + re.escape(base) + r"(?=FvPatch|PointPatch|\b)")
    new_files = []
    headers = ""
    for fn in (b.get("files") or sorted(os.listdir(src_dir))):
        p = os.path.join(src_dir, fn)
        if not os.path.isfile(p) or not fn.endswith(SRC_EXT):
            continue
        nfn = rx_word.sub(name, fn, count=1) if fn.startswith(base) else fn
        txt = open(p, errors="replace").read()
        txt = rx_word.sub(name, txt)
        txt = re.sub(r'TypeName\("' + re.escape(b["type"]) + r'"\)', f'TypeName("{name}")', txt)
        with open(os.path.join(proj, nfn), "w") as f:
            f.write(txt)
        new_files.append(nfn)
        if nfn.endswith((".H", ".h")):
            headers += txt
    comp = [f for f in new_files if f.endswith((".C", ".cxx", ".cpp")) and f'"{f}"' not in headers]
    inst = [f for f in comp if re.search(r"Fields\.(C|cxx)$", f)]
    comp = inst or comp
    with open(os.path.join(proj, "Make", "files"), "w") as f:
        f.write("\n".join(comp) + f"\n\nLIB = $(FOAM_USER_LIBBIN)/lib{name}\n")
    src = fe.env.get("FOAM_SRC", "")
    inc = ["-I$(LIB_SRC)/finiteVolume/lnInclude", "-I$(LIB_SRC)/meshTools/lnInclude"]
    libs = ["-lfiniteVolume", "-lmeshTools"]
    mod, lib = _module_of(src_dir, src)
    if mod and lib and lib not in ("finiteVolume", "meshTools"):
        mopts = os.path.join(mod, "Make", "options")
        if os.path.exists(mopts):
            for t in _vars(open(mopts, errors="replace").read()).get("EXE_INC", (0, 0, []))[2]:
                t2 = t if t.startswith(("-I$", "-I/", "-D", "-W")) else _rel_to_abs_inc(t, mod, fe)
                if t2 not in inc and t2.startswith("-I"):
                    inc.append(t2)
        rel = os.path.relpath(mod, src)
        if os.path.isdir(os.path.join(mod, "lnInclude")):
            t = f"-I$(LIB_SRC)/{rel}/lnInclude"
            if t not in inc:
                inc.insert(0, t)
        libs.append(f"-l{lib}")
    write_options(proj, inc, libs)


# ---------------------------------------------------------------------------------------------
# header / library index (for compile-error fixes)
# ---------------------------------------------------------------------------------------------

_HDR = {}


def header_index(fe):
    src = fe.env.get("FOAM_SRC", "")
    if src in _HDR:
        return _HDR[src]
    cache_f = os.path.join(CONF_DIR, "headerindex.json")
    d = UL._json_load(cache_f, {})
    if d.get("src") == src and d.get("version") == fe.version and d.get("index"):
        _HDR[src] = d
        return d
    index, mods = {}, {}
    for root, dirs, files in os.walk(src):
        if os.path.basename(root) == "lnInclude":
            mod = os.path.dirname(root)
            rel = os.path.relpath(mod, src)
            lib = None
            mf = os.path.join(mod, "Make", "files")
            if os.path.exists(mf):
                m = re.search(r"^LIB\s*=\s*\S*/lib(\w+)", open(mf, errors="replace").read(), re.M)
                lib = m.group(1) if m else None
            mods[rel] = lib
            for fn in files:
                if fn.endswith((".H", ".h", ".hxx")):
                    index.setdefault(fn, []).append(rel)
            dirs[:] = []
            continue
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("Make", "doc")]
    d = {"src": src, "version": fe.version, "index": index, "modules": mods}
    UL._json_save(cache_f, d)
    _HDR[src] = d
    return d


def _best_module(rels):
    order = ["OpenFOAM", "finiteVolume", "meshTools"]
    for o in order:
        if o in rels:
            return o
    return sorted(rels, key=len)[0] if rels else None


def fix_for_header(fe, header):
    hi = header_index(fe)
    rels = hi["index"].get(os.path.basename(header))
    if not rels:
        return None
    rel = _best_module(rels)
    lib = hi["modules"].get(rel)
    inc = [] if rel == "OpenFOAM" else [f"-I$(LIB_SRC)/{rel}/lnInclude"]
    libs = [f"-l{lib}"] if lib and lib != "OpenFOAM" else []
    return {"module": rel, "lib": lib, "inc": inc, "libs": libs}


def libs_defining(fe, symbol, limit=40):
    """Search $FOAM_LIBBIN for a library that defines the (demangled) symbol."""
    lb = fe.env.get("FOAM_LIBBIN", "")
    if not lb:
        return []
    needle = symbol.split("(")[0].strip()
    found = []
    t0 = time.time()
    for p in sorted(glob.glob(os.path.join(lb, "lib*" + foamenv.SO))):
        if time.time() - t0 > 25:
            break
        try:
            if foamenv.WINDOWS:
                # PE DLLs (stripped): read the export table and demangle it
                r = subprocess.run(fe.resolve(["objdump", "-p", p]), env=fe.env, capture_output=True, text=True, timeout=10,
                                   errors="replace", **_nowin())
                r = subprocess.run(fe.resolve(["c++filt"]), env=fe.env, input=r.stdout, capture_output=True, text=True,
                                   timeout=10, errors="replace", **_nowin())
            else:
                r = subprocess.run(["nm", "-DC", "--defined-only", p], capture_output=True, text=True, timeout=10, errors="replace")
        except (OSError, subprocess.TimeoutExpired):
            continue
        if needle in r.stdout:
            found.append(UL.norm_lib(p))
            if len(found) >= 3:
                break
    return found


# ---------------------------------------------------------------------------------------------
# build-log diagnosis
# ---------------------------------------------------------------------------------------------

RX_DIAG = re.compile(r"^(?P<file>(?:[A-Za-z]:)?[^\s:][^:\n]*?):(?P<line>\d+):(?:(?P<col>\d+):)? (?P<sev>fatal error|error|warning|note): (?P<msg>.*)$", re.M)
RX_UNDEF = re.compile(r"undefined reference to [`'‘](?P<sym>.+?)['’]\s*$", re.M)
RX_NOLIB = re.compile(r"cannot find -l(?P<lib>\S+)")
RX_NORULE = re.compile(r"No rule to make target '(?P<t>[^']+)'")

EXPLAIN = [
    (r"No such file or directory", "Başlık dosyası bulunamadı. Make/options içindeki EXE_INC'te ilgili modülün lnInclude dizini eksik ya da dosya adı yanlış."),
    (r"was not declared in this scope|has not been declared", "Bu ad tanımlı değil: yazım hatası, eksik #include ya da eksik 'Foam::' ad alanı olabilir."),
    (r"does not name a type", "Tip adı tanınmadı: ilgili başlık dosyası #include edilmemiş ya da adı yanlış yazılmış."),
    (r"expected ['‘]?;['’]? before|expected ['‘]?;['’]? at end", "Noktalı virgül eksik (çoğunlukla bir önceki satırın sonunda)."),
    (r"expected ['‘]?\)['’]?|expected primary-expression", "Parantez/ifade hatası: eksik ya da fazla parantez, virgül veya operatör."),
    (r"has no member named|is not a member of", "Sınıfta böyle bir üye yok. Yazım hatası ya da OpenFOAM sürümleri arasında API değişikliği (ör. lookup → get<T>) olabilir."),
    (r"no matching function for call to", "Bu çağrıya uyan fonksiyon imzası yok: argüman tipleri/sayısı yanlış ya da const uyuşmazlığı var."),
    (r"cannot convert|invalid conversion|no match for ['‘]?operator", "Tip uyuşmazlığı: skaler/vektör/alan tipleri birbirine karıştırılmış olabilir (ör. vector yerine scalar)."),
    (r"is private|is protected", "Erişim hatası: sınıfın özel/korumalı üyesine dışarıdan erişiliyor."),
    (r"redefinition of|multiple definition", "Aynı şey iki kez tanımlanmış (aynı .C iki kez derleniyor ya da başlıkta fonksiyon gövdesi var)."),
    (r"abstract", "Soyut sınıftan nesne oluşturulamaz: tüm saf sanal fonksiyonları (ör. clone, updateCoeffs) uygulamalısınız."),
    (r"discards qualifiers|passing ['‘]?const", "const doğruluğu: const bir nesne üzerinde const olmayan fonksiyon çağrılıyor."),
    (r"lvalue required", "Atama sol tarafı değiştirilebilir değil (ör. const referansa atama)."),
]


def _explain(msg):
    for rx, text in EXPLAIN:
        if re.search(rx, msg):
            return text
    return None


def diagnose_log(fe, proj, text):
    """Parse wmake output → {errors:[{file,line,col,severity,message,explain,fixes}], warnings, summary}."""
    errors = []
    nwarn = 0
    seen = set()
    for m in RX_DIAG.finditer(text):
        sev = m.group("sev")
        if sev == "note":
            continue
        if sev == "warning":
            nwarn += 1
            continue
        f = m.group("file").strip()
        key = (f, m.group("line"), m.group("msg"))
        if key in seen:
            continue
        seen.add(key)
        fn = f.replace("\\", "/")
        pn = (proj or "").replace("\\", "/").rstrip("/")
        is_abs = fn.startswith("/") or bool(re.match(r"^[A-Za-z]:/", fn))
        inside = bool(proj) and is_abs and (fn.lower().startswith(pn.lower() + "/") if foamenv.WINDOWS
                                            else fn.startswith(pn + "/"))
        rel = os.path.relpath(f, proj) if inside else f
        e = {"file": rel, "abs": f, "line": int(m.group("line")), "col": int(m.group("col") or 0), "severity": "error",
             "message": m.group("msg").strip(), "explain": _explain(m.group("msg")), "fixes": [],
             "inProject": not (rel.startswith(("/", "..")) or bool(re.match(r"^[A-Za-z]:[\\/]", rel)))}
        hm = re.search(r"([\w./-]+\.(?:H|h|hxx|hpp)): No such file", e["message"])
        if hm:
            fx = fix_for_header(fe, hm.group(1))
            if fx:
                e["explain"] = (f"'{hm.group(1)}' OpenFOAM'da {fx['module']} modülünde (lib{fx['lib']}.so). "
                                f"Make/options'a {' '.join(fx['inc'] + fx['libs']) or 'bir şey'} eklenmeli.")
                if fx["inc"] or fx["libs"]:
                    e["fixes"].append({"label": f"Make/options: {fx['module']} ekle", "kind": "makeOptions", "inc": fx["inc"], "libs": fx["libs"]})
            else:
                e["explain"] = f"'{hm.group(1)}' ne projede ne de $FOAM_SRC lnInclude dizinlerinde var; adı kontrol edin."
        nm = re.search(r"['‘](\w+)['’] (?:was not declared|does not name a type|has not been declared)", e["message"])
        if nm and not e["fixes"]:
            fx = fix_for_header(fe, nm.group(1) + ".H")
            if fx:
                e["explain"] = (e["explain"] or "") + f" '{nm.group(1)}' sınıfı {nm.group(1)}.H içinde ({fx['module']}); dosyaya #include \"{nm.group(1)}.H\" eklemeyi deneyin."
                if fx["inc"] or fx["libs"]:
                    e["fixes"].append({"label": f"Make/options: {fx['module']} ekle", "kind": "makeOptions", "inc": fx["inc"], "libs": fx["libs"]})
        errors.append(e)
        if len(errors) >= 60:
            break
    undef = []
    for m in RX_UNDEF.finditer(text):
        s = m.group("sym")
        if s not in undef:
            undef.append(s)
    for s in undef[:6]:
        e = {"file": None, "line": None, "severity": "error", "message": f"undefined reference to '{s}'",
             "explain": "Bağlayıcı (linker) bu sembolün tanımını bulamadı: tanımlayan kütüphane Make/options içinde "
                        "LIB_LIBS/EXE_LIBS listesinde (-l…) eksik.", "fixes": []}
        cands = re.findall(r"Foam::(?:\w+::)*?(\w+)(?=<|::)", s)
        fx = None
        for c in cands:
            if c in ("List", "UList", "Field", "tmp", "autoPtr", "word", "string", "dictionary", "Time", "fvPatch", "Detail"):
                continue
            fx = fix_for_header(fe, c + ".H")
            if fx and fx["libs"]:
                break
            fx = None
        if not fx:
            found = libs_defining(fe, s)
            if found:
                fx = {"module": found[0], "lib": found[0], "inc": [], "libs": [f"-l{found[0]}"]}
        if fx and fx["libs"]:
            e["explain"] += f" Sembol lib{fx['lib']}.so içinde."
            e["fixes"].append({"label": f"Make/options: -l{fx['lib']} ekle", "kind": "makeOptions", "inc": fx["inc"], "libs": fx["libs"]})
        errors.append(e)
    for m in RX_NOLIB.finditer(text):
        lib = m.group("lib")
        have = [UL.norm_lib(p) for p in glob.glob(os.path.join(fe.env.get("FOAM_LIBBIN", ""), "lib*" + foamenv.SO))]
        near = difflib.get_close_matches(lib, have, 3, 0.6)
        errors.append({"file": "Make/options", "line": None, "severity": "error", "message": f"cannot find -l{lib}",
                       "explain": f"lib{lib}.so hiçbir kütüphane dizininde yok." + (f" Bunu mu demek istediniz: {', '.join(near)}?" if near else ""),
                       "fixes": [{"label": f"-l{lib} → -l{n}", "kind": "replaceLib", "from": f"-l{lib}", "to": f"-l{n}"} for n in near[:2]]})
    for m in RX_NORULE.finditer(text):
        errors.append({"file": "Make/files", "line": None, "severity": "error", "message": m.group(0),
                       "explain": f"Make/files içinde listelenen '{m.group('t')}' dosyası projede yok (yeniden adlandırılmış ya da silinmiş olabilir).",
                       "fixes": []})
    ok = re.search(r"çıkış kodu 0\b", text) is not None and not errors
    if ok:
        summary = "Derleme başarılı" + (f" ({nwarn} uyarı)" if nwarn else "")
    elif errors:
        summary = f"{len(errors)} hata" + (f", {nwarn} uyarı" if nwarn else "")
    else:
        summary = "Derleme bitmedi ya da hata ayrıştırılamadı — günlüğe bakın."
    return {"ok": ok, "errors": errors, "warnings": nwarn, "summary": summary}
