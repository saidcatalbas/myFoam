"""
Deterministic execution engine for `myfoam.plan.v1` plans.

Turns a validated plan into a real OpenFOAM case using myFoam's existing engines:
  1. prepare_case(): creates template / CHT case + saves .myfoam/ai_plan.json
  2. (browser ai_cad.js builds CAD model + exports STL / multi-region STL)
  3. setup_mesh(): computes thin-wall-safe blockMeshDict + snappyHexMeshDict (+ 2D / CHT)
  4. apply_bcs(): applies boundary roles across all regions after meshing/splitting + preflight check
  5. summarize(): extracts T_out, delta-p, heat balance, forces, y+, convergence + HTML/DOCX report
"""
from __future__ import annotations

import json
import math
import os
import re

import numpy as np

import aispec as SP
import cases as CS
import catalog as C
import cht as CH
import cht_balance as BAL
import diagnose as DG
import foamdict as fd
import locate as LOC
import logparse as LP
import mesh2d as M2
import meshdiag as MD
import polymesh as pm
import report as RPT
import results_eng as RE
import surfaces as SF
import templates as T
import validate as VD

AI_PLAN_FILE = ".myfoam/ai_plan.json"
IO_RE = re.compile(r"(inlet|outlet|inflow|outflow|giris|cikis|branch|branches|port|suction|discharge|pressure|velocity|freestream|farfield|ambient)", re.I)


def save_case_plan(case, plan):
    p = os.path.join(case, AI_PLAN_FILE)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=1, ensure_ascii=False)


def load_case_plan(case):
    try:
        with open(os.path.join(case, AI_PLAN_FILE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _fmt_vec(v):
    if isinstance(v, (list, tuple)) and len(v) == 3:
        return f"({T.fmt(v[0])} {T.fmt(v[1])} {T.fmt(v[2])})"
    return str(v)


def prepare_case(A, raw_plan):
    """Create the OpenFOAM case for `raw_plan` and save `.myfoam/ai_plan.json`."""
    vr = SP.validate_plan(raw_plan)
    if not vr["ok"]:
        raise A.ApiError(400, "Invalid plan: " + "; ".join(vr["errors"]))
    plan = vr["plan"]
    ph = plan["physics"]
    g = plan["geometry"]
    root = A.FE.settings["cases_root"]
    path = CS.unique_path(root, plan["caseName"])
    CS.create_blank(path)
    np_ = A.FE.settings.get("default_np", 4)

    if ph["mode"] == "cht":
        t0 = ph.get("T0") or 293.15
        regs = [{"name": ph["fluid"], "kind": "fluid", "material": ph["fluid"], "T0": t0, "power": 0.0}]
        for lay in g.get("layers") or []:
            regs.append({
                "name": lay["name"],
                "kind": "solid",
                "material": lay["material"],
                "T0": lay.get("T0") or t0,
                "power": float(lay.get("power") or 0.0),
            })
        if g["kind"] == "heatsink" and not g.get("layers"):
            regs.append({
                "name": "heatsink",
                "kind": "solid",
                "material": g["params"].get("material") or "aluminium",
                "T0": t0,
                "power": float(g["params"].get("power") or 0.0),
            })
        CH.write_case(
            path, ph["solver"], regs, ph["turbulence"],
            ph["turbModel"] if ph["turbulence"] != "laminar" else None,
            "balanced", rest=None, gravity=ph["gravity"], np_=np_,
        )
    else:
        T.write_case(
            path, ph["solver"], ph["turbulence"], ph["turbModel"] or "kOmegaSST",
            "wallFunction", "balanced", ph["fluid"], T.fmt(ph["nu"]),
            None, overwrite=True, np_=np_,
        )

    needs_cad = g["kind"] != "channel"
    if not needs_cad:
        P = g["params"]
        L, W, H = float(P["L"]), float(P["W"]), float(P["H"])
        two_d = bool(P.get("twoD"))
        q_div = {"fast": 14, "standard": 22, "fine": 32}.get(plan["mesh"]["quality"], 16)
        h_cell = min(L, W, H if not two_d else W) / q_div
        nx = max(8, min(160, int(round(L / max(h_cell, 1e-6)))))
        ny = max(6, min(120, int(round(W / max(h_cell, 1e-6)))))
        nz = 1 if two_d else max(6, min(120, int(round(H / max(h_cell, 1e-6)))))
        patches = {
            "xmin": ["inlet", "patch"], "xmax": ["outlet", "patch"],
            "ymin": ["wall", "wall"], "ymax": ["wall", "wall"],
            "zmin": ["frontAndBack", "empty"] if two_d else ["wall", "wall"],
            "zmax": ["frontAndBack", "empty"] if two_d else ["wall", "wall"],
        }
        bm = T.block_mesh_box([0.0, 0.0, 0.0], [L, W, H], [nx, ny, nz], patches)
        fd.write_text(os.path.join(path, "system/blockMeshDict"), fd.new_file_text("blockMeshDict", bm, location="system"))

    save_case_plan(path, plan)
    A.remember(path)
    return {
        "ok": True,
        "case": path,
        "needsCad": needs_cad,
        "plan": plan,
        "warnings": vr["warnings"],
        "derived": vr["derived"],
        "summary": CS.summary(path),
    }


def _choose_cht_sizing(bounds, min_gap, quality):
    """Pick background cell size h0 and surface level L so thin CHT walls separate cleanly without cell explosion."""
    mn, mx = bounds[0], bounds[1]
    ext = [max(1e-6, mx[i] - mn[i]) for i in range(3)]
    max_e = max(ext)
    pad = max_e * 0.03
    bmin = [mn[i] - pad for i in range(3)]
    bmax = [mx[i] + pad for i in range(3)]
    bext = [bmax[i] - bmin[i] for i in range(3)]

    # Target cells across the thinnest wall: >=3.0 cleanly separates curved concentric thin shells
    # while keeping L=3 on a ~42-cell background grid (fast in parallel MPI without L=4 cell explosion).
    target_across = {"fast": 3.0, "standard": 3.6, "fine": 4.4}.get(quality, 3.2)
    bg_div = {"fast": 42, "standard": 46, "fine": 52}.get(quality, 44)
    max_level = {"fast": 4, "standard": 4, "fine": 5}.get(quality, 4)

    h0 = max_e / bg_div
    L = 1
    if min_gap and min_gap > 0:
        want_hs = min_gap / target_across
        # Pick L in [1..max_level] so h0 = want_hs * 2^L gives a compact background grid closest to bg_div
        best = None
        for cand_L in range(1, max_level + 1):
            cand_h0 = want_hs * (2 ** cand_L)
            n_max = max_e / cand_h0
            if n_max < 8 or n_max > 70:
                continue
            score = abs(math.log(max(1e-6, n_max) / bg_div))
            if best is None or score < best[0]:
                best = (score, cand_L, cand_h0)
        if best is not None:
            _, L, h0 = best
        else:
            L = min(max_level, max(1, int(math.ceil(math.log2(max(1.0, h0 / want_hs))))))

    cells = [max(4, min(90, int(math.ceil(bext[i] / h0)))) for i in range(3)]
    h0_actual = max(bext[i] / cells[i] for i in range(3))
    hs = h0_actual / (2 ** L)
    return {
        "min": bmin, "max": bmax, "cells": cells,
        "h0": h0_actual, "level": L, "hs": hs,
        "cellsAcrossMinWall": (min_gap / hs) if (min_gap and min_gap > 0) else None,
    }


def _parallel_np(A, case):
    """Return parallel rank count (>1) when MPI is available and decomposeParDict exists, else 1."""
    try:
        info = A.FE.info()
        if not info.get("mpirun"):
            return 1
        np_ = int(A.FE.settings.get("default_np") or 4)
        np_ = min(np_, int(info.get("nproc") or 1))
        dp = os.path.join(case, "system", "decomposeParDict")
        if np_ > 1 and os.path.isfile(dp):
            m = re.search(r"numberOfSubdomains\s+(\d+)", open(dp, encoding="utf-8", errors="replace").read())
            if m:
                np_ = min(np_, int(m.group(1)))
            return np_ if np_ > 1 else 1
    except Exception:  # noqa
        pass
    return 1


def setup_mesh(A, case, plan=None):
    """Write meshing dictionaries (blockMeshDict + snappyHexMeshDict + sfe) and return the ordered step list."""
    plan = plan or load_case_plan(case)
    if not plan:
        raise A.ApiError(400, "No AI plan found for this case.")
    g = plan["geometry"]
    ph = plan["physics"]
    quality = (plan.get("mesh") or {}).get("quality") or "fast"

    # 1. Direct blockMesh channel
    if g["kind"] == "channel":
        return {
            "ok": True,
            "mode": "blockMesh",
            "steps": [{"app": "blockMesh"}, {"app": "checkMesh", "allowFail": True}],
            "sizing": {},
        }

    # 2. Multi-region CHT exported from CAD
    if CH.is_multi_region(case):
        meta = CH.load_meta(case)
        cad = meta.get("cad") or {}
        stl_file = cad.get("file")
        if not stl_file:
            # Find any STL in constant/triSurface
            tri = os.path.join(case, "constant", "triSurface")
            stls = sorted(f for f in os.listdir(tri) if f.lower().endswith(".stl")) if os.path.isdir(tri) else []
            if not stls:
                raise A.ApiError(400, "Multi-region STL not found in constant/triSurface/. Export CAD first.")
            stl_file = stls[0]
        stl_path = os.path.join(case, "constant", "triSurface", stl_file)
        sinfo = SF.read_any(stl_path).info()
        gaps = [float(r.get("gap") or 0) for r in (cad.get("regions") or {}).values() if float(r.get("gap") or 0) > 0]
        min_gap = min(gaps) if gaps else 0.0
        sizing = _choose_cht_sizing(sinfo["bounds"], min_gap, quality)

        # Write blockMeshDict
        bg_patches = {k: ["background", "wall"] for k in ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax")}
        bm = T.block_mesh_box(sizing["min"], sizing["max"], sizing["cells"], bg_patches)
        fd.write_text(os.path.join(case, "system/blockMeshDict"), fd.new_file_text("blockMeshDict", bm, location="system"))

        # Write snappyHexMeshDict (matches mesh.js multi-region wizard exactly)
        stem = re.sub(r"\.(stl|obj|vtk|vtp)(\.gz)?$", "", stl_file, flags=re.I)
        nm = stem.replace(".", "_")
        L = sizing["level"]
        lv = f"({L} {L})"
        if_names = {i.get("name") for i in (cad.get("interfaces") or [])}
        reg_names = [r["name"] for r in (sinfo.get("regions") or [])]
        geom_entry = {"file": stl_file, "type": "triSurfaceMesh", "name": nm}
        rs = {}
        if len(reg_names) > 1:
            geom_entry["regions"] = {}
            for rname in reg_names:
                geom_entry["regions"][rname] = {"name": rname}
                if rname not in if_names and IO_RE.search(rname):
                    rs[rname] = {"level": lv, "patchInfo": {"type": "patch"}}
        ref_surfs = {nm: {"level": lv, "patchInfo": {"type": "wall"}}}
        if rs:
            ref_surfs[nm]["regions"] = rs

        snappy = T.snappy_dict(
            [geom_entry], ref_surfs, [0, 0, 0],
            features=[{"file": f'"{stem}.eMesh"', "level": L}],
            regions={}, layers={}, add_layers=False,
        )
        CH.apply_locations(snappy, meta)
        fd.write_text(os.path.join(case, "system/snappyHexMeshDict"),
                      fd.new_file_text("snappyHexMeshDict", snappy, location="system"))

        sfe = T.feature_extract_dict([stl_file], 150)
        fd.write_text(os.path.join(case, "system/surfaceFeatureExtractDict"),
                      fd.new_file_text("surfaceFeatureExtractDict", sfe, location="system"))
        MD.set_intent(case, "internal")

        np_ = _parallel_np(A, case)
        steps = [
            {"app": "surfaceFeatureExtract"},
            {"app": "blockMesh"},
        ]
        if np_ > 1:
            steps += [
                {"app": "decomposePar", "args": ["-force"], "np": np_},
                {"app": "snappyHexMesh", "args": ["-overwrite"], "parallel": True, "np": np_},
                {"app": "reconstructParMesh", "args": ["-constant"]},
            ]
        else:
            steps.append({"app": "snappyHexMesh", "args": ["-overwrite"]})
        steps += [
            {"app": "splitMeshRegions", "args": ["-cellZonesOnly", "-overwrite"]},
            {"fn": "chtFields", "name": "region fields & coupled interfaces"},
            {"fn": "chtCheck", "name": "region check"},
            {"app": "checkMesh", "allowFail": True},
        ]
        return {"ok": True, "mode": "cht", "steps": steps, "sizing": sizing, "file": stl_file, "np": np_}

    # 3. Single-region CAD (3D internal/external or 2D slice)
    tri = os.path.join(case, "constant", "triSurface")
    stls = sorted(f for f in os.listdir(tri) if f.lower().endswith(".stl")) if os.path.isdir(tri) else []
    if not stls:
        raise A.ApiError(400, "No STL found in constant/triSurface/. Export CAD first.")
    stl_file = stls[0]
    stl_path = os.path.join(case, "constant", "triSurface", stl_file)
    sinfo = SF.read_any(stl_path).info()
    m2 = M2.status(case)
    is_2d = bool(m2 and m2.get("record"))

    mn, mx = sinfo["bounds"][0], sinfo["bounds"][1]
    ext = [max(1e-6, mx[i] - mn[i]) for i in range(3)]
    max_e = max(ext)
    pad = max_e * 0.03
    bmin = [mn[i] - pad for i in range(3)]
    bmax = [mx[i] + pad for i in range(3)]
    bext = [bmax[i] - bmin[i] for i in range(3)]
    bg_div = {"fast": 18, "standard": 26, "fine": 36}.get(quality, 20)
    L = {"fast": 2, "standard": 3, "fine": 3}.get(quality, 2)
    h0 = max_e / bg_div
    cells = [max(4, min(90, int(math.ceil(bext[i] / h0)))) for i in range(3)]
    if is_2d:
        # Thin 2D slab along z: keep z coarse (3-4 cells) before extrudeMesh collapses to 1 cell
        cells[2] = max(2, min(6, cells[2]))

    bg_patches = {k: ["background", "wall"] for k in ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax")}
    bm = T.block_mesh_box(bmin, bmax, cells, bg_patches)
    fd.write_text(os.path.join(case, "system/blockMeshDict"), fd.new_file_text("blockMeshDict", bm, location="system"))

    # Auto-locate interior point of the fluid volume
    loc_res = LOC.suggest(case, mode="internal")
    loc_pt = loc_res.get("point") or [(mn[i] + mx[i]) / 2.0 for i in range(3)]

    stem = re.sub(r"\.(stl|obj|vtk|vtp)(\.gz)?$", "", stl_file, flags=re.I)
    nm = stem.replace(".", "_")
    lv = f"({L} {L})"
    reg_names = [r["name"] for r in (sinfo.get("regions") or [])]
    geom_entry = {"file": stl_file, "type": "triSurfaceMesh", "name": nm}
    rs = {}
    if len(reg_names) > 1:
        geom_entry["regions"] = {}
        for rname in reg_names:
            geom_entry["regions"][rname] = {"name": rname}
            if IO_RE.search(rname):
                rs[rname] = {"level": lv, "patchInfo": {"type": "patch"}}
            elif re.search(r"sym", rname, re.I):
                rs[rname] = {"level": lv, "patchInfo": {"type": "symmetryPlane"}}
    ref_surfs = {nm: {"level": lv, "patchInfo": {"type": "wall"}}}
    if rs:
        ref_surfs[nm]["regions"] = rs

    features = [] if is_2d else [{"file": f'"{stem}.eMesh"', "level": L}]
    snappy = T.snappy_dict(
        [geom_entry], ref_surfs, loc_pt,
        features=features, regions={}, layers={}, add_layers=False,
    )
    fd.write_text(os.path.join(case, "system/snappyHexMeshDict"),
                  fd.new_file_text("snappyHexMeshDict", snappy, location="system"))
    if not is_2d:
        sfe = T.feature_extract_dict([stl_file], 150)
        fd.write_text(os.path.join(case, "system/surfaceFeatureExtractDict"),
                      fd.new_file_text("surfaceFeatureExtractDict", sfe, location="system"))
    else:
        M2.setup(case)
    MD.set_intent(case, "internal")

    steps = []
    if not is_2d:
        steps.append({"app": "surfaceFeatureExtract"})
    steps.extend([
        {"app": "blockMesh"},
        {"app": "snappyHexMesh", "args": ["-overwrite"]},
    ])
    if is_2d:
        steps.extend([
            {"app": "extrudeMesh", "name": "extrudeMesh (2D single cell)"},
            {"fn": "mesh2DEmpty", "name": "2D front/back -> empty"},
        ])
    steps.append({"app": "checkMesh", "allowFail": True})
    return {
        "ok": True,
        "mode": "2d" if is_2d else "3d",
        "steps": steps,
        "sizing": {"min": bmin, "max": bmax, "cells": cells, "h0": h0, "level": L, "location": loc_pt},
        "file": stl_file,
    }


def _bc_params_for_role(spec):
    """Convert plan boundary dict into myFoam template/roles params dict."""
    out = {}
    for k, v in (spec or {}).items():
        if k == "role" or v is None:
            continue
        if k == "U" and isinstance(v, (list, tuple)):
            out[k] = _fmt_vec(v)
        else:
            out[k] = str(v)
    return out


def _match_bc_spec(patch_name, bcs, kind="fluid"):
    """Find matching boundary spec in plan.boundaries for a real mesh patch name."""
    if patch_name in bcs:
        return bcs[patch_name]
    low = patch_name.lower()
    # Suffix / alias match: e.g. copper_ends or ss304_ends -> 'ends'; outer_wall -> 'outer_wall'
    if low.endswith("_ends") and "ends" in bcs:
        return bcs["ends"]
    if kind == "solid":
        for k in ("outer_wall", "outer", "ambient", "outside"):
            if k in bcs and ("outer" in low or "wall" in low or "base" in low):
                return bcs[k]
        if low.endswith("_ends"):
            return {"role": "solidAdiabatic"}
        return {"role": "solidAdiabatic"}
    # Fluid fallbacks
    if "inlet" in low and "inlet" in bcs:
        return bcs["inlet"]
    if "outlet" in low and "outlet" in bcs:
        return bcs["outlet"]
    if "branch" in low and "branches" in bcs:
        return bcs["branches"]
    if "wall" in low and "wall" in bcs:
        return bcs["wall"]
    if "walls" in bcs and low in ("walls", "top", "bottom", "sides"):
        return bcs["walls"]
    return None


def _update_control_dict(case, plan):
    ph = plan["physics"]
    cd_path = os.path.join(case, "system", "controlDict")
    if not os.path.exists(cd_path):
        return
    doc = fd.load(cd_path)
    end_t = float(ph.get("endTime") or 200)
    if ph["steady"]:
        wi = max(10, int(round(end_t / 4)))
        doc.set(["endTime"], str(int(round(end_t))))
        doc.set(["writeInterval"], str(wi))
        doc.set(["purgeWrite"], "2")
    else:
        doc.set(["endTime"], T.fmt(end_t))
        doc.set(["writeInterval"], T.fmt(end_t / 10.0))
    fd.save(doc)


def apply_bcs(A, case, plan=None):
    """Apply plan boundary conditions onto the generated mesh patches (single-region or CHT) + preflight validate."""
    plan = plan or load_case_plan(case)
    if not plan:
        raise A.ApiError(400, "No AI plan found for this case.")
    A.CACHE.invalidate(case)
    _update_control_dict(case, plan)
    bcs = plan.get("boundaries") or {}
    ph = plan["physics"]
    applied = {}

    if CH.is_multi_region(case):
        CH.setup_fields(case, backup=lambda rel: CS.backup(case, rel))
        regs = CH.regions(case)
        all_names = [r["name"] for r in regs]
        zdir = CH.zero_dir(case)
        t0 = float(ph.get("T0") or 293.15)
        for r in regs:
            rname, rkind = r["name"], r["kind"]
            others = [n for n in all_names if n != rname]
            patches = CH.region_boundary(case, rname) or []
            roles = {}
            params = {}
            for b in patches:
                pn, pt = b["name"], b["type"]
                if pt == "processor" or pt in C.CONSTRAINT_TYPES:
                    continue
                if CH.is_interface(pn, pt, rname, others):
                    roles[pn] = "chtInterface"
                    continue
                spec = _match_bc_spec(pn, bcs, kind=rkind)
                if spec and spec.get("role"):
                    roles[pn] = spec["role"]
                    params[pn] = _bc_params_for_role(spec)
                else:
                    roles[pn] = CH.guess_role(rkind, pn, pt, rname, others)
            # Set initial temperature T0 in 0/<region>/T before applying patch BCs
            tpath = os.path.join(case, zdir, rname, "T")
            if os.path.exists(tpath):
                tdoc = fd.load(tpath)
                tdoc.set(["internalField"], f"uniform {T.fmt(t0)}")
                fd.save(tdoc)
            A._cht_roles(case, rname, {"roles": roles, "params": params, "fillMissing": True})
            applied[rname] = roles
    else:
        patches = A._patches(case) or []
        roles = {}
        params = {}
        for b in patches:
            pn, pt = b["name"], b["type"]
            if pt == "processor" or pt in C.CONSTRAINT_TYPES:
                continue
            spec = _match_bc_spec(pn, bcs, kind="fluid")
            if spec and spec.get("role"):
                roles[pn] = spec["role"]
                params[pn] = _bc_params_for_role(spec)
            else:
                roles[pn] = T.guess_role(pn, pt, "wall")
        A.api_template_roles({}, {"case": case, "roles": roles, "params": params, "fillMissing": True})
        applied["global"] = roles

    issues = VD.validate(case, A.CACHE)
    A.CACHE.invalidate(case)
    np_ = _parallel_np(A, case)
    if np_ > 1:
        all_r = ["-allRegions"] if CH.is_multi_region(case) else []
        if CH.is_multi_region(case):
            CH.sync_decompose(case)
        run_steps = [
            {"app": "decomposePar", "args": ["-force", *all_r], "np": np_},
            {"app": ph["solver"], "parallel": True, "np": np_},
            {"app": "reconstructPar", "args": [*all_r, "-latestTime"]},
        ]
    else:
        run_steps = [{"app": ph["solver"]}]
    return {
        "ok": True,
        "applied": applied,
        "issues": issues,
        "runSteps": run_steps,
        "np": np_,
    }


def _fluid_region_metrics(case, t, region, cache):
    """Compute mass/area-weighted T_in, T_out, deltaT, p_in, p_out, deltaP_static, deltaP_total, massFlow on a CHT fluid region."""
    mesh = cache.mesh(case, t, region)
    Sf = mesh.face_areas()
    area = np.linalg.norm(Sf, axis=1)

    def _fld(name):
        try:
            return cache.field(case, t, name, mesh, region)
        except Exception:  # noqa
            return None

    U = _fld("U")
    p = _fld("p") or _fld("p_rgh")
    T_f = _fld("T")
    rho_f = _fld("rho")
    phi = _fld("phi")

    # Estimate constant fluid rho from thermophysicalProperties if rho field is absent
    rho_const = 998.0
    try:
        tp = fd.load(os.path.join(case, "constant", region, "thermophysicalProperties")).to_json()
        r_v = (((tp.get("mixture") or {}).get("equationOfState") or {}).get("rho"))
        if r_v is not None:
            rho_const = float(r_v)
    except Exception:  # noqa
        pass

    inlets, outlets = [], []
    for b in mesh.boundary:
        nm, nf = b["name"], b["nFaces"]
        if nf <= 0 or b["type"] in ("empty", "wedge", "symmetry", "symmetryPlane", "processor") or b["type"].startswith("mapped"):
            continue
        fids = np.arange(b["startFace"], b["startFace"] + nf)
        A_b = area[fids]
        A_tot = float(A_b.sum())
        if A_tot <= 0:
            continue
        # Flux through boundary: negative = inflow (Sf points outward), positive = outflow
        if phi is not None and phi.patches.get(nm) is not None and len(phi.patches[nm]) == nf:
            mdot = float(np.sum(phi.patches[nm]))
            w = np.abs(phi.patches[nm])
        elif U is not None and U.patches.get(nm) is not None and len(U.patches[nm]) == nf:
            un = np.sum(U.patches[nm] * Sf[fids], axis=1)
            r_arr = rho_f.patches[nm] if (rho_f is not None and rho_f.patches.get(nm) is not None and len(rho_f.patches[nm]) == nf) else rho_const
            mdot = float(np.sum(un * r_arr))
            w = np.abs(un * r_arr)
        else:
            continue
        if abs(mdot) < 1e-12:
            continue
        w_sum = float(w.sum())
        wt = w if w_sum > 1e-15 else A_b
        wt_s = float(wt.sum())

        rec = {"patch": nm, "area": A_tot, "mdot": mdot}
        if T_f is not None and T_f.patches.get(nm) is not None and len(T_f.patches[nm]) == nf:
            rec["T"] = float(np.sum(T_f.patches[nm] * wt) / wt_s)
        if p is not None and p.patches.get(nm) is not None and len(p.patches[nm]) == nf:
            pv = p.patches[nm]
            rec["p"] = float(np.sum(pv * A_b) / A_tot)
            if U is not None and U.patches.get(nm) is not None and len(U.patches[nm]) == nf:
                umag2 = np.sum(U.patches[nm] ** 2, axis=1)
                r_arr = rho_f.patches[nm] if (rho_f is not None and rho_f.patches.get(nm) is not None and len(rho_f.patches[nm]) == nf) else rho_const
                ptot = pv + 0.5 * r_arr * umag2
                rec["pTotal"] = float(np.sum(ptot * wt) / wt_s)
                rec["Umean"] = float(np.sum(np.sqrt(umag2) * A_b) / A_tot)
        if mdot < 0:
            inlets.append(rec)
        else:
            outlets.append(rec)

    def _wavg(items, key):
        vals = [(abs(x["mdot"]), x[key]) for x in items if key in x]
        s = sum(w for w, _ in vals)
        return (sum(w * v for w, v in vals) / s) if s > 0 else None

    t_in = _wavg(inlets, "T")
    t_out = _wavg(outlets, "T")
    p_in = _wavg(inlets, "p")
    p_out = _wavg(outlets, "p")
    pt_in = _wavg(inlets, "pTotal")
    pt_out = _wavg(outlets, "pTotal")
    mdot_in = sum(-x["mdot"] for x in inlets)
    mdot_out = sum(x["mdot"] for x in outlets)
    return {
        "region": region,
        "T_in_K": t_in, "T_out_K": t_out,
        "T_in_C": (t_in - 273.15) if t_in is not None else None,
        "T_out_C": (t_out - 273.15) if t_out is not None else None,
        "deltaT_K": (t_out - t_in) if (t_in is not None and t_out is not None) else None,
        "p_in_Pa": p_in, "p_out_Pa": p_out,
        "dp_static_Pa": (p_in - p_out) if (p_in is not None and p_out is not None) else None,
        "dp_total_Pa": (pt_in - pt_out) if (pt_in is not None and pt_out is not None) else None,
        "massFlow_kg_s": mdot_in if mdot_in > 0 else mdot_out,
        "inlets": inlets, "outlets": outlets,
    }


def summarize(A, case, plan=None, lang="en", make_report=True):
    """Collect post-run CFD / CHT engineering metrics and optionally generate HTML + DOCX reports."""
    plan = plan or load_case_plan(case) or {}
    A.CACHE.invalidate(case)
    times = pm.time_dirs(case)
    non_zero = [t for t in times if float(t) != 0]
    t = non_zero[-1] if non_zero else (times[-1] if times else None)
    if t is None:
        raise A.ApiError(404, "No result time directory found.")

    out = {"ok": True, "case": case, "time": t, "metrics": {}, "reports": [], "notes": []}

    # Convergence from solver log
    app = DG.case_app(case)
    log_path, _ = RPT.solver_log(case, app)
    if log_path and os.path.isfile(log_path):
        try:
            with open(log_path, encoding="utf-8", errors="replace") as f:
                mon = LP.monitor(f.read())
            out["convergence"] = {
                "steps": mon.get("nTimes"),
                "converged": bool(mon.get("converged")),
                "fatal": mon.get("fatal") or [],
            }
        except Exception:  # noqa
            pass

    if CH.is_multi_region(case):
        bal = BAL.compute(case, t, A.CACHE)
        out["cht"] = {
            "balance": bal.get("balance"),
            "regions": bal.get("regions"),
            "interfaces": bal.get("interfaces"),
            "notes": bal.get("notes") or [],
        }
        fluid_regs = [r["name"] for r in CH.regions(case) if r["kind"] == "fluid"]
        if fluid_regs:
            fm = _fluid_region_metrics(case, t, fluid_regs[0], A.CACHE)
            out["fluid"] = fm
            out["metrics"].update({
                "T_in_C": fm["T_in_C"],
                "T_out_C": fm["T_out_C"],
                "deltaT_K": fm["deltaT_K"],
                "dp_static_Pa": fm["dp_static_Pa"],
                "dp_total_Pa": fm["dp_total_Pa"],
                "massFlow_kg_s": fm["massFlow_kg_s"],
            })
        if bal.get("balance"):
            b = bal["balance"]
            out["metrics"]["heatTransfer_W"] = max(abs(b.get("in") or 0.0), abs(b.get("out") or 0.0))
            out["metrics"]["energyImbalance_pct"] = b.get("pct")
            out["metrics"]["energyVerdict"] = b.get("verdict")
        out["metrics"]["solidRegions"] = [
            {"name": r["name"], "Tmin_C": r["Tmin"] - 273.15, "Tmean_C": r["Tmean"] - 273.15, "Tmax_C": r["Tmax"] - 273.15}
            for r in (bal.get("regions") or []) if r.get("kind") == "solid" and r.get("Tmax") is not None
        ]
    else:
        eng = RE.summary(case, t, A.CACHE)
        dp = eng.get("dp") or {}
        out["eng"] = {
            "dp": dp,
            "flow": eng.get("flow"),
            "forcesPreview": eng.get("forcesPreview"),
            "pUnit": eng.get("pUnit"),
        }
        if dp:
            out["metrics"]["dp_static_Pa"] = dp.get("static")
            out["metrics"]["dp_total_Pa"] = dp.get("total")
            out["metrics"]["pUnit"] = eng.get("pUnit")
        if eng.get("forcesPreview"):
            fp = eng["forcesPreview"]
            out["metrics"]["drag_N"] = fp.get("drag")
            out["metrics"]["Cd"] = fp.get("Cd")
            out["metrics"]["Cl"] = fp.get("Cl")
        yps = [r["yPlus"]["max"] for r in (eng.get("patches") or []) if isinstance(r.get("yPlus"), dict) and r["yPlus"].get("max") is not None]
        if yps:
            out["metrics"]["yPlus_max"] = max(yps)

    want_report = make_report and ("report" in (plan.get("outputs") or ["report"]))
    if want_report:
        try:
            ctx = RPT.Ctx(case, A.CACHE, lang=lang or "en", time_=t, env={"version": getattr(A.FE, "version", "?")}, version=A.VERSION)
            files, _ = RPT.generate(ctx, ["html", "docx"], title=(plan.get("summary") or os.path.basename(case))[:120])
            out["reports"] = files
        except Exception as e:  # noqa
            out["notes"].append(f"Report generation skipped: {e}")

    return out
