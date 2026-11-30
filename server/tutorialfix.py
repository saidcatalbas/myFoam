"""
Repair OpenFOAM tutorial copies whose symbolic links were lost.

OpenCFD's Windows package stores the tutorials' symlinks (e.g. constant/topAir/turbulenceProperties ->
../bottomWater/turbulenceProperties) as EMPTY files, so a copied multi-region tutorial fails with "empty file" errors.
A link always points at a sibling of the same name, so an empty file is refilled from:
  1. the same file of another region of the same kind (constant/regionProperties: fluid / solid),
  2. the same file of any other sibling directory,
  3. <name>.<suffix> next to it (system/decomposeParDict -> system/decomposeParDict.4).
Files without a unique source stay empty and are reported.

  python tutorialfix.py <dir> [--dry-run]     # dir = one case or a whole tutorials tree
"""
from __future__ import annotations

import os
import re
import sys

SKIP_DIRS = {"logs", ".myfoam", "postProcessing", "processor0"}


def _kinds(case):
    p = os.path.join(case, "constant", "regionProperties")
    out = {}
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            txt = re.sub(r"//.*", "", f.read())
    except OSError:
        return out
    m = re.search(r"regions\s*\((.*)\)\s*;", txt, re.S)
    for kind, names in re.findall(r"(\w+)\s*\(([^()]*)\)", m.group(1) if m else ""):
        for n in names.split():
            out[n] = kind
    return out


def _case_root(path):
    """Nearest ancestor that looks like a case (has system/ or constant/)."""
    d = os.path.dirname(path)
    while True:
        if os.path.isdir(os.path.join(d, "system")) or os.path.isdir(os.path.join(d, "constant")):
            return d
        nd = os.path.dirname(d)
        if nd == d:
            return os.path.dirname(path)
        d = nd


def _source_for(path):
    name = os.path.basename(path)
    parent = os.path.dirname(path)
    grand = os.path.dirname(parent)
    case = _case_root(path)
    kinds = _kinds(case)
    me = os.path.basename(parent)
    sibs = []
    inside = os.path.normcase(os.path.normpath(parent)) != os.path.normcase(os.path.normpath(case))
    try:
        # only directories of the same case: a file at the case root (Allrun…) never borrows from another tutorial
        sibs = sorted(d for d in os.listdir(grand) if d != me and os.path.isdir(os.path.join(grand, d))) if inside else []
    except OSError:
        pass
    same = [d for d in sibs if kinds.get(me) and kinds.get(d) == kinds.get(me)]
    for group in (same, sibs):
        for d in group:
            c = os.path.join(grand, d, name)
            if os.path.isfile(c) and os.path.getsize(c) > 0:
                return c
    # per-region decomposeParDict etc. falls back to the global one, then to <name>.<suffix>
    for d in ((grand, parent) if inside else (parent,)):
        c = os.path.join(d, name)
        if c != path and os.path.isfile(c) and os.path.getsize(c) > 0:
            return c
        try:
            alts = sorted(f for f in os.listdir(d) if f.startswith(name + ".") and os.path.getsize(os.path.join(d, f)) > 0)
        except OSError:
            alts = []
        if alts:
            return os.path.join(d, alts[0])
    return None


def repair(root, dry_run=False):
    """Refill empty files under root. Returns (fixed [(path, source)], left [path])."""
    empties = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            p = os.path.join(d, f)
            try:
                if os.path.getsize(p) == 0 and not f.startswith("."):
                    empties.append(p)
            except OSError:
                pass
    fixed, left = [], []
    # several passes: a source may itself be an empty file that a previous pass refilled
    for _ in range(3):
        todo = []
        for p in empties:
            src = _source_for(p)
            if src:
                if not dry_run:
                    with open(src, "rb") as fi, open(p, "wb") as fo:
                        fo.write(fi.read())
                fixed.append((p, src))
            else:
                todo.append(p)
        if len(todo) == len(empties) or dry_run:
            empties = todo
            break
        empties = todo
    left = empties
    return fixed, left


def expand_interface_regex(case):
    """Native Windows OpenFOAM crashes (heap corruption, 0xC0000374) when one dictionary holds two regex keys, e.g.
    ".*" and "topAir_to_.*" in a CHT tutorial's changeDictionaryDict. Replace every "<region>_to_.*" key by the explicit
    coupling patch names <region>_to_<other> (regions from regionProperties; explicit entries already present win).
    Returns the files changed."""
    import foamdict as fd   # server module: only needed here
    kinds = _kinds(case)
    if not kinds:
        return []
    changed = []
    for region in kinds:
        p = os.path.join(case, "system", region, "changeDictionaryDict")
        if not os.path.isfile(p) or os.path.getsize(p) == 0:
            continue
        try:
            doc = fd.load(p)
            data = doc.to_json()
        except Exception:  # noqa
            continue
        key = f'"{region}_to_.*"'
        touched = False
        for top, val in data.items():
            if not isinstance(val, dict):
                continue
            for sub in ("boundaryField", None):
                d = val.get(sub) if sub else val
                path = [top, sub] if sub else [top]
                if not isinstance(d, dict) or key not in d:
                    continue
                entry = d[key]
                for other in kinds:
                    name = f"{region}_to_{other}"
                    if other != region and name not in d:
                        doc.set(path + [name], entry)
                doc.delete(path + [key])
                touched = True
        if touched:
            fd.save(doc)
            changed.append(p)
    return changed


def expand_changedict(case, argv):
    """For a changeDictionary call (argv = its arguments): write a copy of the dictionary in which every regex patch
    key ("…") is replaced by the matching patch names of the (region) mesh, merged in dictionary order with literal
    names last — what changeDictionary itself would do. Native Windows OpenFOAM corrupts its heap on the second regex
    used in one process, so several regex keys (".*" in T, k, epsilon…) crash changeDictionary. Returns the
    case-relative path of the copy, or None when nothing had to change."""
    import foamdict as fd
    import polymesh as pm
    region, dpath = "", None
    for i, a in enumerate(argv):
        if a == "-region" and i + 1 < len(argv):
            region = argv[i + 1]
        if a == "-dict" and i + 1 < len(argv):
            dpath = argv[i + 1]
    src = os.path.join(case, dpath) if dpath else os.path.join(case, "system", region, "changeDictionaryDict")
    bfile = os.path.join(case, "constant", region, "polyMesh", "boundary")
    if not os.path.isfile(src) or not os.path.isfile(bfile):
        return None
    patches = [b["name"] for b in pm.read_boundary(bfile)]
    doc = fd.load(src)
    data = doc.to_json()

    def expand(d):
        regex = [k for k in d if k.startswith('"') and k.endswith('"')]
        if not regex:
            return None
        out = {}
        for name in patches:
            merged, hit = {}, False
            for k, v in d.items():          # regex keys in order, then the literal name
                if k in regex and isinstance(v, dict) and fd.key_matches(k, name):
                    merged.update(v)
                    hit = True
            if isinstance(d.get(name), dict):
                merged.update(d[name])
                hit = True
            if hit:
                out[name] = merged
        for k, v in d.items():              # literal entries for patches this mesh does not have stay as they were
            if k not in regex and k not in out:
                out[k] = v
        return out

    touched = False
    for top, val in data.items():
        if not isinstance(val, dict):
            continue
        if top == "boundary":
            new = expand(val)
            if new is not None:
                doc.set([top], new)
                touched = True
            continue
        bf = val.get("boundaryField")
        if isinstance(bf, dict):
            new = expand(bf)
            if new is not None:
                doc.set([top, "boundaryField"], new)
                touched = True
    if not touched:
        return None
    rel = os.path.join("system", region, "changeDictionaryDict.myfoam") if region else os.path.join("system", "changeDictionaryDict.myfoam")
    out = os.path.join(case, rel)
    fd.save(doc, out)
    # absolute: with -region, changeDictionary resolves a relative -dict below system/<region>/ once more
    return os.path.abspath(out).replace("\\", "/")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--expand-changedict":
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        try:
            r = expand_changedict(sys.argv[2], sys.argv[3:])
        except Exception as e:  # noqa  (fall back to the plain changeDictionary call)
            print(f"tutorialfix: {e}", file=sys.stderr)
            r = None
        print(r or "")
        sys.exit(0)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        sys.exit(2)
    fx, lf = repair(args[0], dry_run="--dry-run" in sys.argv)
    for p, s in fx:
        print(f"fixed  {os.path.relpath(p, args[0])}  <-  {os.path.relpath(s, args[0])}")
    for p in lf:
        print(f"empty  {os.path.relpath(p, args[0])}")
    print(f"{len(fx)} refilled, {len(lf)} left empty")
