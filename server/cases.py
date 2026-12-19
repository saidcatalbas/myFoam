"""Case management: listing, creation, cloning, cleaning, file tree, history,
tutorial index and postProcessing data access."""

from __future__ import annotations

import json
import os
import re
import shutil
import time

import foamdict as fd
import polymesh as pm

HIST_DIR = ".myfoam/history"
TRASH = os.path.join(os.path.expanduser("~"), ".myfoam", "trash")


def is_case(path):
    return os.path.isdir(os.path.join(path, "system")) and (
        os.path.exists(os.path.join(path, "system", "controlDict")) or os.path.isdir(os.path.join(path, "constant")))


def _inside(p, root):
    return p == root or p.startswith(root.rstrip(os.sep) + os.sep)


def safe_join(case, rel):
    rel = (rel or "").replace("\\", "/").lstrip("/")
    p = os.path.normpath(os.path.join(case, rel))
    if not _inside(p, os.path.normpath(case)):
        raise PermissionError("Vaka dışına erişim engellendi")
    # a symlink inside a (downloaded) case must not lead to files outside it, e.g. ~/.ssh
    if not _inside(os.path.normcase(os.path.realpath(p)), os.path.normcase(os.path.realpath(case))):
        raise PermissionError("Vaka dışını gösteren bağlantı (symlink) engellendi")
    return p


def mesh_header_info(case):
    """Cheap mesh stats from the owner file header note (no full read)."""
    for d in (os.path.join(case, "constant", "polyMesh"),):
        own = os.path.join(d, "owner")
        if not pm.exists(own):
            continue
        try:
            data = pm._open_bytes(own)[:3000]
            hdr, _ = pm.split_header(data)
            note = hdr.get("note", "")
            info = {}
            for k in ("nPoints", "nCells", "nFaces", "nInternalFaces"):
                m = re.search(k + r":\s*(\d+)", note)
                if m:
                    info[k] = int(m.group(1))
            info["mtime"] = pm.mtime(own)
            return info
        except Exception:  # noqa
            return {}
    return None


def summary(case, jobs=None):
    s = {"path": case, "name": os.path.basename(case.rstrip("/")), "exists": os.path.isdir(case)}
    if not s["exists"]:
        return s
    try:
        cd = fd.load(os.path.join(case, "system", "controlDict"))
        j = cd.to_json()
        s["application"] = j.get("application")
        s["control"] = {k: j.get(k) for k in ("startFrom", "startTime", "stopAt", "endTime", "deltaT", "writeControl",
                                              "writeInterval", "writeFormat", "adjustTimeStep", "maxCo")}
    except Exception:  # noqa
        s["application"] = None
    try:
        tp = fd.load(os.path.join(case, "constant", "turbulenceProperties")).to_json()
        s["simulationType"] = tp.get("simulationType")
        s["model"] = (tp.get("RAS") or {}).get("RASModel") or (tp.get("LES") or {}).get("LESModel")
    except Exception:  # noqa
        s["simulationType"] = None
    s["mesh"] = mesh_header_info(case)
    s["times"] = pm.time_dirs(case)
    s["has0orig"] = os.path.isdir(os.path.join(case, "0.orig"))
    s["processors"] = sorted([d for d in os.listdir(case) if re.match(r"processor\d+$", d)], key=lambda x: int(x[9:]))
    s["processorTimes"] = pm.time_dirs(os.path.join(case, "processor0")) if s["processors"] else []
    tri = os.path.join(case, "constant", "triSurface")
    s["surfaces"] = sorted(f for f in os.listdir(tri) if not f.startswith(".")) if os.path.isdir(tri) else []
    s["dicts"] = {rel: os.path.exists(os.path.join(case, rel)) for rel in (
        "system/blockMeshDict", "system/snappyHexMeshDict", "system/surfaceFeatureExtractDict", "system/setFieldsDict",
        "system/decomposeParDict", "system/topoSetDict", "system/topoSetDict.cht", "system/topoSetDict.cadZones", "system/meshDict", "system/extrudeMeshDict", "system/createPatchDict",
        "constant/transportProperties", "constant/thermophysicalProperties", "constant/turbulenceProperties",
        "constant/g", "constant/dynamicMeshDict", "constant/MRFProperties", "constant/fvOptions", "system/fvOptions",
        "constant/porosityProperties", "constant/radiationProperties", "constant/SRFProperties")}
    s["logs"] = list_logs(case)
    s["scripts"] = sorted(f for f in os.listdir(case) if re.fullmatch(r"(Allrun|Allclean)([.\-][A-Za-z0-9_-]+)?", f)
                          and os.path.isfile(os.path.join(case, f)))
    s["regions"] = [d for d in os.listdir(os.path.join(case, "constant")) if os.path.isdir(os.path.join(case, "constant", d, "polyMesh"))] \
        if os.path.isdir(os.path.join(case, "constant")) else []
    try:
        import cht as CH
        if CH.is_multi_region(case) or CH.is_cht_app(s.get("application")):
            zd = "0" if os.path.isdir(os.path.join(case, "0")) or not s["has0orig"] else "0.orig"
            last = s["times"][-1] if s["times"] else None
            s["cht"] = {"regions": [dict(r, split=pm.exists(os.path.join(case, "constant", r["name"], "polyMesh", "owner")),
                                         fields0=pm.field_names(case, f"{zd}/{r['name']}"),
                                         fields=pm.field_names(case, f"{last}/{r['name']}") if last else [])
                                    for r in CH.regions(case)]}
    except Exception:  # noqa
        pass
    from foamenv import win_path
    s["winPath"] = win_path(case)
    if s["times"]:
        s["fields"] = pm.field_names(case, s["times"][-1])
        s["fields0"] = pm.field_names(case, s["times"][0])
    else:
        s["fields"] = []
        s["fields0"] = pm.field_names(case, "0.orig") if s["has0orig"] else []
    s["modified"] = os.path.getmtime(case)
    s["onMntC"] = case.startswith("/mnt/")
    return s


def list_logs(case):
    out = []
    for d in (os.path.join(case, "logs"), case):
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if f.startswith("log.") or f.startswith("log-"):
                p = os.path.join(d, f)
                out.append({"name": f, "path": os.path.relpath(p, case), "size": os.path.getsize(p), "mtime": os.path.getmtime(p)})
    out.sort(key=lambda x: -x["mtime"])
    return out


def list_cases(root, recent):
    out = []
    seen = set()
    paths = []
    if os.path.isdir(root):
        for n in sorted(os.listdir(root)):
            p = os.path.join(root, n)
            if os.path.isdir(p) and is_case(p):
                paths.append(p)
    for p in recent or []:
        if p not in paths and os.path.isdir(p) and is_case(p):
            paths.append(p)
    for p in paths:
        if p in seen:
            continue
        seen.add(p)
        item = {"path": p, "name": os.path.basename(p), "modified": os.path.getmtime(p), "external": not p.startswith(root)}
        try:
            item["application"] = fd.load(os.path.join(p, "system", "controlDict")).get_text(["application"])
        except Exception:  # noqa
            item["application"] = None
        item["mesh"] = mesh_header_info(p)
        t = pm.time_dirs(p)
        item["latestTime"] = t[-1] if t else None
        item["nTimes"] = len(t)
        out.append(item)
    out.sort(key=lambda x: -x["modified"])
    return out


def unique_path(root, name):
    name = re.sub(r"[^\w.\-]+", "_", name.strip()) or "case"
    p = os.path.join(root, name)
    i = 2
    while os.path.exists(p):
        p = os.path.join(root, f"{name}_{i}")
        i += 1
    return p


def copy_tree(src, dst, include_results=False):
    def ignore(d, names):
        ign = set()
        for n in names:
            full = os.path.join(d, n)
            if n in (".myfoam",) or n.startswith("processor") and os.path.isdir(full):
                if not include_results:
                    ign.add(n)
            if not include_results and d == src:
                try:
                    float(n)
                    if n not in ("0",) and os.path.isdir(full):
                        ign.add(n)
                except ValueError:
                    pass
                if n in ("postProcessing", "logs", "VTK", "dynamicCode") or n.startswith("log."):
                    ign.add(n)
        return ign
    # symlinks are copied as links: never pull in the content of files outside the case
    shutil.copytree(src, dst, ignore=ignore, symlinks=True)


def create_blank(path, app="simpleFoam"):
    os.makedirs(os.path.join(path, "system"), exist_ok=True)
    os.makedirs(os.path.join(path, "constant"), exist_ok=True)
    os.makedirs(os.path.join(path, "0"), exist_ok=True)
    os.makedirs(os.path.join(path, "constant", "triSurface"), exist_ok=True)


def trash(case):
    os.makedirs(TRASH, exist_ok=True)
    dst = os.path.join(TRASH, os.path.basename(case.rstrip("/")) + time.strftime("-%Y%m%d-%H%M%S"))
    shutil.move(case, dst)
    return dst


def clean(case, what):
    removed = []
    for n in os.listdir(case):
        full = os.path.join(case, n)
        try:
            v = float(n)
        except ValueError:
            v = None
        if "times" in what and v is not None and v != 0 and os.path.isdir(full):
            shutil.rmtree(full)
            removed.append(n)
        elif "processors" in what and re.match(r"processor\d+$", n):
            shutil.rmtree(full)
            removed.append(n)
        elif "postProcessing" in what and n in ("postProcessing", "VTK", "EnSight"):
            shutil.rmtree(full)
            removed.append(n)
        elif "logs" in what and (n == "logs" or n.startswith("log.")):
            if os.path.isdir(full):
                shutil.rmtree(full)
            else:
                os.remove(full)
            removed.append(n)
        elif "dynamicCode" in what and n == "dynamicCode":
            shutil.rmtree(full)
            removed.append(n)
    if "mesh" in what:
        pmd = os.path.join(case, "constant", "polyMesh")
        if os.path.isdir(pmd):
            keep = os.path.join(case, "system", "blockMeshDict")
            shutil.rmtree(pmd)
            removed.append("constant/polyMesh")
        for d in ("extendedFeatureEdgeMesh",):
            p = os.path.join(case, "constant", d)
            if os.path.isdir(p):
                shutil.rmtree(p)
                removed.append("constant/" + d)
    return removed


def drop_time0_mesh(case):
    """Remove 0/polyMesh: snappyHexMesh with layers writes its final points there even with -overwrite. Before a
    re-mesh (and after a topology change such as extrudeMesh) they no longer fit constant/polyMesh, yet every
    application reading time 0 would take them. Returns whether something was removed."""
    p = os.path.join(case, "0", "polyMesh")
    if not os.path.isdir(p):
        return False
    shutil.rmtree(p)
    return True


def restore0(case):
    src = os.path.join(case, "0.orig")
    dst = os.path.join(case, "0")
    if not os.path.isdir(src):
        raise FileNotFoundError("0.orig yok")
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    return True


def file_tree(case, max_entries=4000):
    out = []
    count = [0]

    def walk(d, rel, depth):
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return []
        items = []
        dirs = [n for n in names if os.path.isdir(os.path.join(d, n))]
        files = [n for n in names if not os.path.isdir(os.path.join(d, n))]
        for n in dirs:
            if n in (".myfoam", "dynamicCode") and depth == 0:
                continue
            r = f"{rel}/{n}" if rel else n
            node = {"name": n, "path": r, "dir": True}
            if (n.startswith("processor") and depth == 0) or depth > 6 or count[0] > max_entries:
                node["lazy"] = True
                node["children"] = []
            else:
                node["children"] = walk(os.path.join(d, n), r, depth + 1)
            items.append(node)
        for n in files:
            count[0] += 1
            if count[0] > max_entries:
                break
            p = os.path.join(d, n)
            try:
                st = os.stat(p)
            except OSError:
                continue
            items.append({"name": n, "path": f"{rel}/{n}" if rel else n, "size": st.st_size, "mtime": st.st_mtime})
        return items

    out = walk(case, "", 0)
    return out


def backup(case, rel):
    src = safe_join(case, rel)
    if not os.path.isfile(src):
        return None
    d = os.path.join(case, HIST_DIR, rel.replace("/", "__"))
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, time.strftime("%Y%m%d-%H%M%S-") + str(int(time.time() * 1000) % 1000))
    shutil.copy2(src, dst)
    vers = sorted(os.listdir(d))
    for v in vers[:-25]:
        try:
            os.remove(os.path.join(d, v))
        except OSError:
            pass
    return dst


def history(case, rel):
    d = os.path.join(case, HIST_DIR, rel.replace("/", "__"))
    if not os.path.isdir(d):
        return []
    return [{"id": v, "time": os.path.getmtime(os.path.join(d, v)), "size": os.path.getsize(os.path.join(d, v))}
            for v in sorted(os.listdir(d), reverse=True)]


def restore_version(case, rel, vid):
    d = os.path.join(case, HIST_DIR, rel.replace("/", "__"))
    src = os.path.join(d, os.path.basename(vid))
    if not os.path.isfile(src):
        raise FileNotFoundError(vid)
    backup(case, rel)
    shutil.copy2(src, safe_join(case, rel))


# ---------------------------------------------------------------------------
# tutorials
# ---------------------------------------------------------------------------

def tutorial_index(tut_root, cache_file):
    try:
        with open(cache_file) as f:
            data = json.load(f)
        if data.get("root") == tut_root:
            return data["items"]
    except (OSError, ValueError):
        pass
    items = []
    for root, dirs, files in os.walk(tut_root):
        if "system" in dirs and os.path.exists(os.path.join(root, "system", "controlDict")):
            rel = os.path.relpath(root, tut_root)
            app = None
            try:
                with open(os.path.join(root, "system", "controlDict"), errors="replace") as f:
                    m = re.search(r"^\s*application\s+(\S+);", f.read(), re.M)
                    app = m.group(1) if m else None
            except OSError:
                pass
            has_allrun = os.path.exists(os.path.join(root, "Allrun"))
            items.append({"path": rel, "app": app, "allrun": has_allrun, "category": rel.split("/")[0]})
            dirs[:] = [d for d in dirs if d not in ("system", "constant", "0", "0.orig")]
    items.sort(key=lambda x: x["path"])
    os.makedirs(os.path.dirname(cache_file), exist_ok=True)
    with open(cache_file, "w") as f:
        json.dump({"root": tut_root, "items": items}, f)
    return items


# ---------------------------------------------------------------------------
# postProcessing
# ---------------------------------------------------------------------------

def list_postprocessing(case):
    root = os.path.join(case, "postProcessing")
    out = []
    if not os.path.isdir(root):
        return out
    for dirpath, dirs, files in os.walk(root):
        for f in files:
            p = os.path.join(dirpath, f)
            rel = os.path.relpath(p, case)
            ext = os.path.splitext(f)[1].lower()
            kind = "data" if ext in (".dat", ".xy", ".csv", ".raw", "") else ("vtk" if ext in (".vtk", ".vtp", ".vtu") else "other")
            if ext == "" and not re.search(r"(probes|forces|coefficient|residual|fieldMinMax|surfaceFieldValue|volFieldValue)", rel):
                kind = "data"
            parts = os.path.relpath(p, root).split(os.sep)
            out.append({"path": rel, "fo": parts[0], "time": parts[1] if len(parts) > 2 else None, "file": f,
                        "kind": kind, "size": os.path.getsize(p), "mtime": os.path.getmtime(p)})
    out.sort(key=lambda x: (x["fo"], x["file"], _tkey(x["time"])))
    return out


def _tkey(t):
    try:
        return float(t)
    except (TypeError, ValueError):
        return -1


def read_table(path, max_rows=200000):
    """Parse OpenFOAM postProcessing tables (dat/xy/csv). Vectors '(a b c)' expand to _x _y _z."""
    with open(path, errors="replace") as f:
        lines = f.readlines()
    header = None
    data = []
    sep = "," if path.endswith(".csv") else None
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#"):
            if not data:
                header = s.lstrip("#").strip()   # last comment line before data = column names
            continue
        if not data and re.match(r"^[A-Za-z\"]", s):
            header = s
            continue
        vals = s.replace("(", " ( ").replace(")", " ) ")
        toks = vals.split(",") if sep else vals.split()
        row = []
        group = None
        for t in toks:
            t = t.strip()
            if t == "(":
                group = []
                continue
            if t == ")":
                row.append(group)
                group = None
                continue
            try:
                v = float(t)
            except ValueError:
                v = float("nan")
            if group is not None:
                group.append(v)
            else:
                row.append(v)
        data.append(row)
        if len(data) > max_rows:
            break
    if not data:
        return {"columns": [], "data": []}
    ncol = len(data[0])
    names = []
    if header:
        hs = [h.strip() for h in (header.split(",") if sep else re.split(r"\t+|\s{2,}", header)) if h.strip()]
        if len(hs) < ncol:
            hs = header.split()
        names = hs
    cols = []
    for i in range(ncol):
        nm = names[i] if i < len(names) else f"c{i}"
        first = data[0][i]
        if isinstance(first, list):
            comps = "xyz" if len(first) == 3 else [str(k) for k in range(len(first))]
            for k in range(len(first)):
                cols.append({"name": f"{nm}_{comps[k]}", "values": [r[i][k] if i < len(r) and isinstance(r[i], list) and k < len(r[i]) else None for r in data]})
        else:
            cols.append({"name": nm, "values": [r[i] if i < len(r) and not isinstance(r[i], list) else None for r in data]})
    return {"columns": cols, "nRows": len(data)}
