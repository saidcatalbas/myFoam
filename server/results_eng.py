"""Engineering summary of a finished (or running) case computed from the written fields with numpy:
flow per patch and imbalance, area / flux averaged p, total pressure, U, T, inlet->outlet pressure drop, y+ per wall,
a pressure-only force preview. The authoritative forces / force coefficients (incl. the viscous part) are produced by
OpenFOAM itself (`<solver> -postProcess -dict system/myFoamEng_forces`) and read back by `openfoam_forces`."""

from __future__ import annotations

import math
import os
import re

import numpy as np

import foamdict as fd

SKIP_TYPES = ("empty", "processor", "processorCyclic")
ENG_DICT = "system/myFoamEng_forces"
ENG_FOS = ("myFoamEng_forces", "myFoamEng_coeffs")


# ---------------------------------------------------------------------------------------------
def _dims(txt):
    try:
        return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", txt or "")][:7]
    except ValueError:
        return []


def _is_vol_flux(dims):
    return len(dims) >= 3 and abs(dims[0]) < 1e-9 and abs(dims[1] - 3) < 1e-9 and abs(dims[2] + 1) < 1e-9


def _is_mass_flux(dims):
    return len(dims) >= 3 and abs(dims[0] - 1) < 1e-9 and abs(dims[1]) < 1e-9 and abs(dims[2] + 1) < 1e-9


def _kinematic_p(dims):
    return len(dims) >= 3 and abs(dims[0]) < 1e-9 and abs(dims[1] - 2) < 1e-9 and abs(dims[2] + 2) < 1e-9


def find_rho(case):
    """rho from constant/{transportProperties,physicalProperties}; None when not given (kinematic solver)."""
    for fn in ("transportProperties", "physicalProperties"):
        p = os.path.join(case, "constant", fn)
        if not os.path.isfile(p):
            continue
        try:
            doc = fd.load(p)
            for key in ("rho", "rhoInf"):
                t = doc.get_text([key])
                if t:
                    nums = re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", t.split("]")[-1])
                    if nums:
                        return float(nums[-1])
        except Exception:  # noqa
            pass
    return None


def _safe(cache, case, time, name, mesh):
    try:
        return cache.field(case, time, name, mesh)
    except (FileNotFoundError, OSError, ValueError):
        return None


def _vec(x, default):
    try:
        v = [float(t) for t in (x if isinstance(x, (list, tuple)) else re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(x)))][:3]
        return v if len(v) == 3 else default
    except (TypeError, ValueError):
        return default


def _unit(v):
    n = float(np.linalg.norm(v))
    return [x / n for x in v] if n > 0 else list(v)


# ---------------------------------------------------------------------------------------------
def summary(case, time, cache, refs=None):
    """Return the engineering summary dict. `refs` (user overrides): rho, magUInf, Aref, lRef, CofR, dragDir, liftDir,
    wallPatches (list), inlets/outlets (lists)."""
    refs = dict(refs or {})
    mesh = cache.mesh(case, time)
    Sf = mesh.face_areas()
    Cf = mesh.face_centres()
    U = _safe(cache, case, time, "U", mesh)
    p = _safe(cache, case, time, "p", mesh)
    T = _safe(cache, case, time, "T", mesh)
    phi = _safe(cache, case, time, "phi", mesh)
    rhof = _safe(cache, case, time, "rho", mesh)
    yp = _safe(cache, case, time, "yPlus", mesh)
    notes = []
    pdims = _dims(p.dims) if p else []
    kin = _kinematic_p(pdims)
    rho_case = find_rho(case)
    rho_user = refs.get("rho")
    rho = float(rho_user) if rho_user not in (None, "", 0) else rho_case
    phidims = _dims(phi.dims) if phi else []

    rows = []
    for b in mesh.boundary:
        if b["nFaces"] == 0 or b["type"] in SKIP_TYPES:
            continue
        a, c = b["startFace"], b["startFace"] + b["nFaces"]
        S = Sf[a:c]
        A = np.linalg.norm(S, axis=1)
        area = float(A.sum())
        nm = b["name"]
        r = {"patch": nm, "type": b["type"], "nFaces": b["nFaces"], "area": area, "nAvg": (S.sum(0) / max(area, 1e-300)).tolist()}
        Uv = U.patches.get(nm) if U else None
        pv = p.patches.get(nm) if p else None
        phiv = phi.patches.get(nm) if phi else None
        # volumetric flow through the patch (negative = into the domain)
        Qv = None
        if Uv is not None and Uv.ndim == 2 and len(Uv) == len(A):
            Qv = np.einsum("ij,ij->i", Uv, S)
        if phiv is not None and len(phiv) == len(A) and _is_vol_flux(phidims):
            Q = float(phiv.sum())
            r["flowSource"] = "phi"
        elif Qv is not None:
            Q = float(Qv.sum())
            r["flowSource"] = "U·Sf"
        else:
            Q = None
        r["Q"] = Q
        if phiv is not None and len(phiv) == len(A) and _is_mass_flux(phidims):
            r["mdot"] = float(phiv.sum())
            r["flowSource"] = "phi (kütlesel)"
        elif Q is not None and rho:
            r["mdot"] = Q * rho
        w = np.abs(phiv) if (phiv is not None and len(phiv) == len(A)) else (np.abs(Qv) if Qv is not None else A)
        wsum = float(w.sum())
        if wsum <= 1e-300:
            w, wsum = A, area

        def avg(v, ww, ws):
            return float((v * ww).sum() / ws) if v is not None and len(v) == len(ww) and ws > 0 else None
        if Uv is not None and Uv.ndim == 2:
            um = np.linalg.norm(Uv, axis=1)
            r["Umag"] = avg(um, A, area)
            r["Uvec"] = [float((Uv[:, k] * A).sum() / area) for k in range(3)] if area > 0 else None
        if pv is not None and pv.ndim == 1:
            r["p"] = avg(pv, A, area)
            r["pFlux"] = avg(pv, w, wsum)
        if Uv is not None and pv is not None and pv.ndim == 1 and Uv.ndim == 2:
            q_dyn = 0.5 * (Uv * Uv).sum(1)
            if kin:
                pt = pv + q_dyn
            else:
                rr = None
                if rhof and rhof.patches.get(nm) is not None and len(rhof.patches[nm]) == len(A):
                    rr = rhof.patches[nm]
                elif rho:
                    rr = rho
                pt = pv + rr * q_dyn if rr is not None else None
            if pt is not None:
                r["pt"] = avg(pt, A, area)
                r["ptFlux"] = avg(pt, w, wsum)
        tv = T.patches.get(nm) if T else None
        if tv is not None and tv.ndim == 1:
            r["T"] = avg(tv, A, area)
        yv = yp.patches.get(nm) if yp else None
        if yv is not None and b["type"] == "wall" and yv.ndim == 1 and len(yv) == len(A):
            r["yPlus"] = {"min": float(yv.min()), "avg": avg(yv, A, area), "max": float(yv.max())}
        rows.append(r)

    # ---- flow balance
    qs = [r["Q"] for r in rows if r.get("Q") is not None]
    qmax = max([abs(x) for x in qs] or [0.0])
    thr = 1e-3 * qmax
    inlets = [r["patch"] for r in rows if r.get("Q") is not None and r["Q"] < -thr]
    outlets = [r["patch"] for r in rows if r.get("Q") is not None and r["Q"] > thr]
    if refs.get("inlets"):
        inlets = [x for x in refs["inlets"] if any(r["patch"] == x for r in rows)]
    if refs.get("outlets"):
        outlets = [x for x in refs["outlets"] if any(r["patch"] == x for r in rows)]
    qin = -sum(r["Q"] for r in rows if r["patch"] in inlets and r.get("Q") is not None)
    qout = sum(r["Q"] for r in rows if r["patch"] in outlets and r.get("Q") is not None)
    net = sum(qs) if qs else None
    flow = {"inlets": inlets, "outlets": outlets, "Qin": qin, "Qout": qout, "net": net,
            "imbalance": (abs(net) / max(abs(qin), 1e-300)) if net is not None and qin else None,
            "unit": "m³/s"}
    if rho:
        flow["mdotIn"], flow["mdotOut"] = qin * rho, qout * rho
    if _is_mass_flux(phidims):
        mi = -sum(r.get("mdot", 0.0) for r in rows if r["patch"] in inlets)
        mo = sum(r.get("mdot", 0.0) for r in rows if r["patch"] in outlets)
        flow["mdotIn"], flow["mdotOut"] = mi, mo
        flow["mdotNet"] = sum(r.get("mdot", 0.0) for r in rows)
        flow["imbalance"] = abs(flow["mdotNet"]) / max(abs(mi), 1e-300) if mi else None

    # ---- unit handling of pressure: kinematic p x rho -> Pa
    pscale, punit = 1.0, "Pa"
    if kin:
        if rho:
            pscale, punit = rho, "Pa"
        else:
            punit = "m²/s² (kinematik; Pa için ρ girin)"
            notes.append("Basınç kinematik (p/ρ). Pa için yoğunluğu girin.")
    for r in rows:
        for k in ("p", "pFlux", "pt", "ptFlux"):
            if r.get(k) is not None:
                r[k] *= pscale

    def grp(names, key):
        sel = [r for r in rows if r["patch"] in names and r.get(key) is not None]
        if not sel:
            return None
        ws = np.array([abs(r["Q"]) if r.get("Q") else r["area"] for r in sel])
        return float((np.array([r[key] for r in sel]) * ws).sum() / ws.sum())
    dp = None
    if inlets and outlets:
        dp = {"unit": punit, "inlets": inlets, "outlets": outlets}
        for k, lab in (("p", "static"), ("pFlux", "staticFlux"), ("pt", "total"), ("ptFlux", "totalFlux")):
            a_, b_ = grp(inlets, k), grp(outlets, k)
            dp[lab] = (a_ - b_) if (a_ is not None and b_ is not None) else None
            dp[lab + "In"], dp[lab + "Out"] = a_, b_

    # ---- reference values for coefficients + force preview
    walls_all = [r["patch"] for r in rows if r["type"] == "wall"]
    inU = [r for r in rows if r["patch"] in inlets and r.get("Uvec")]
    uin = None
    if inU:
        ws = np.array([r["area"] for r in inU])
        uin = np.array([r["Uvec"] for r in inU])
        uin = (uin * ws[:, None]).sum(0) / ws.sum()
    drag_auto = _unit(uin) if uin is not None and np.linalg.norm(uin) > 0 else [1.0, 0.0, 0.0]
    drag = _unit(_vec(refs.get("dragDir"), drag_auto))
    # walls running the whole domain length along the flow (ground, tunnel/channel walls) are not "the body":
    # leave them out of the default force patches; a flat one of them tells which way is up (lift)
    def _fids(nm):
        b = mesh.patch(nm)
        return np.arange(b["startFace"], b["startFace"] + b["nFaces"])
    dproj = Cf @ np.array(drag)
    dom_len = float(dproj.max() - dproj.min()) if len(dproj) else 0.0
    spanning, up = [], None
    for nm in walls_all:
        f = _fids(nm)
        if not len(f) or dom_len <= 0:
            continue
        pr = Cf[f] @ np.array(drag)
        if pr.max() - pr.min() > 0.9 * dom_len:
            spanning.append(nm)
            n = Sf[f].sum(0)
            a = np.abs(Sf[f]).sum()
            if up is None and a > 0 and np.linalg.norm(n) > 0.9 * np.linalg.norm(Sf[f], axis=1).sum():
                up = -n / np.linalg.norm(n)          # flat wall (e.g. the ground): its inward normal points "up"
    body_default = [w for w in walls_all if w not in spanning] or walls_all
    walls = [w for w in (refs.get("wallPatches") or body_default) if w in [r["patch"] for r in rows]]
    if refs.get("liftDir"):
        lift = _unit(_vec(refs["liftDir"], [0.0, 1.0, 0.0]))
    else:
        if up is not None and abs(float(np.dot(up, drag))) < 0.3:
            ref_axis = up
        else:
            ref_axis = np.array([0.0, 1.0, 0.0]) if abs(drag[1]) < 0.9 else np.array([0.0, 0.0, 1.0])
        lift = _unit((ref_axis - np.dot(ref_axis, drag) * np.array(drag)).tolist())
    lift = [0.0 if abs(x) < 1e-9 else float(x) for x in lift]   # no 1e-20 noise in the UI
    magU_auto = float(np.linalg.norm(uin)) if uin is not None else 1.0
    Aref_auto = lref_auto = None
    cofr_auto = [0.0, 0.0, 0.0]
    ids = []
    for nm in walls:
        b = mesh.patch(nm)
        ids.append(np.arange(b["startFace"], b["startFace"] + b["nFaces"]))
    if ids:
        fid = np.concatenate(ids)
        Aref_auto = float(0.5 * np.abs(Sf[fid] @ np.array(drag)).sum())
        P = Cf[fid]
        ext = (P @ np.array(drag)).max() - (P @ np.array(drag)).min()
        lref_auto = float(ext) if ext > 0 else None
        span = float(np.abs(P.max(0) - P.min(0)).max()) or 1.0
        cofr_auto = [0.0 if abs(x) < 1e-9 * span else float(x) for x in ((P.min(0) + P.max(0)) / 2)]
    ref = {"rho": rho, "rhoSource": ("kullanıcı" if rho_user not in (None, "", 0) else ("constant/*Properties" if rho_case else None)),
           "magUInf": float(refs["magUInf"]) if refs.get("magUInf") else magU_auto,
           "Aref": float(refs["Aref"]) if refs.get("Aref") else Aref_auto,
           "lRef": float(refs["lRef"]) if refs.get("lRef") else lref_auto,
           "CofR": _vec(refs.get("CofR"), cofr_auto) if refs.get("CofR") else cofr_auto,
           "dragDir": drag, "liftDir": lift, "wallPatches": walls, "wallsAvailable": walls_all,
           "auto": [k for k in ("magUInf", "Aref", "lRef", "CofR") if not refs.get(k)]}
    forces = None
    if p is not None and ids:
        pv_all = np.concatenate([p.patches[nm] for nm in walls if p.patches.get(nm) is not None] or [np.zeros(0)])
        fid = np.concatenate([ids[i] for i, nm in enumerate(walls) if p.patches.get(nm) is not None] or [np.zeros(0, np.int64)])
        if len(pv_all) and len(pv_all) == len(fid):
            rr = rho if (rho and kin) else (1.0 if kin else 1.0)
            fF = pv_all[:, None] * Sf[fid] * (rr if kin else 1.0)       # force on the body = p * Sf (Sf points into the body)
            Ft = fF.sum(0)
            Mt = np.cross(Cf[fid] - np.array(ref["CofR"]), fF).sum(0)
            q = 0.5 * (rr if kin else (rho or 1.0)) * ref["magUInf"] ** 2
            forces = {"label": "Yalnızca basınç kuvveti (ön izleme; viskoz kısım yok)", "F": Ft.tolist(), "M": Mt.tolist(),
                      "drag": float(Ft @ np.array(drag)), "lift": float(Ft @ np.array(lift)),
                      "unit": "N" if (rho or not kin) else "N/ρ (kinematik)"}
            if ref["Aref"] and ref["lRef"] and q > 0:
                forces["Cd"] = forces["drag"] / (q * ref["Aref"])
                forces["Cl"] = forces["lift"] / (q * ref["Aref"])
                forces["Cm"] = float(Mt @ np.cross(drag, lift)) / (q * ref["Aref"] * ref["lRef"])
            if not (rho or not kin):
                notes.append("Kuvvet kinematik (ρ=1 varsayıldı); katsayılar (Cd, Cl) bundan etkilenmez.")
    out = {"case": case, "time": time, "patches": rows, "flow": flow, "dp": dp, "ref": ref, "forcesPreview": forces,
           "pUnit": punit, "kinematicP": kin, "notes": notes, "hasYPlus": yp is not None,
           "fields": {"U": U is not None, "p": p is not None, "T": T is not None, "phi": phi is not None}}
    if yp is None:
        try:
            import meshops as MO
            best, rel = MO.read_yplus_results(case)
            if best:
                for r in rows:
                    if r["patch"] in best and "yPlus" not in r:
                        b = best[r["patch"]]
                        r["yPlus"] = {"min": b["min"], "avg": b["avg"], "max": b["max"], "from": rel, "time": b["time"]}
        except Exception:  # noqa
            pass
    out["openfoam"] = openfoam_forces(case, time)
    of = out["openfoam"]
    if of and "force.dat" in of and ref.get("Aref") and ref.get("magUInf"):
        v = of["force.dat"]["values"]
        rr = rho if rho else 1.0
        qA = 0.5 * rr * ref["magUInf"] ** 2 * ref["Aref"]
        try:
            def proj(pre, d):
                return sum(v[f"{pre}_{c}"] * d[i] for i, c in enumerate("xyz"))
            split = {}
            for nm, d in (("drag", drag), ("lift", lift)):
                split[nm] = {k: proj(k, d) for k in ("total", "pressure", "viscous")}
                split["C" + nm[0]] = {k: x / qA for k, x in split[nm].items()}
            out["openfoamSplit"] = split
        except (KeyError, ZeroDivisionError):
            pass
    return out


# ---------------------------------------------------------------------------------------------
def forces_dict(case, refs, patches, solver_rho_inf=None):
    """Function-object dictionary (functions { ... }) for a post-hoc OpenFOAM forces / forceCoeffs evaluation."""
    pat = "(" + " ".join(patches) + ")"
    common = {"libs": "(forces)", "patches": pat, "CofR": "(" + " ".join(f"{x:.8g}" for x in refs["CofR"]) + ")",
              "writeControl": "timeStep", "writeInterval": "1", "log": "true"}
    rho_name = "rhoInf" if refs.get("rho") else "rhoInf"
    rho_inf = refs.get("rho") or 1.0
    f1 = dict(type="forces", rho=rho_name, rhoInf=f"{rho_inf:g}", **common)
    f2 = dict(type="forceCoeffs", rho=rho_name, rhoInf=f"{rho_inf:g}", magUInf=f"{refs['magUInf']:.8g}", lRef=f"{refs['lRef']:.8g}",
              Aref=f"{refs['Aref']:.8g}", liftDir="(" + " ".join(f"{x:.8g}" for x in refs["liftDir"]) + ")",
              dragDir="(" + " ".join(f"{x:.8g}" for x in refs["dragDir"]) + ")",
              pitchAxis="(" + " ".join(f"{x:.8g}" for x in np.cross(refs["dragDir"], refs["liftDir"])) + ")", **common)
    return {"functions": {ENG_FOS[0]: f1, ENG_FOS[1]: f2}}


def openfoam_forces(case, time=None):
    """Read the newest OpenFOAM forces / forceCoeffs result written by forces_dict (or None)."""
    import cases as CS
    res = {}
    for fo in ENG_FOS:
        base = os.path.join(case, "postProcessing", fo)
        if not os.path.isdir(base):
            continue
        best = None
        for t in os.listdir(base):
            d = os.path.join(base, t)
            for fn in (os.listdir(d) if os.path.isdir(d) else []):
                if fn in ("force.dat", "moment.dat", "coefficient.dat", "forceCoeffs.dat") or fn.endswith(".dat"):
                    mt = os.path.getmtime(os.path.join(d, fn))
                    if best is None or mt > best[0]:
                        best = (mt, d)
        if not best:
            continue
        d = best[1]
        for fn in os.listdir(d):
            if not fn.endswith(".dat"):
                continue
            try:
                tb = CS.read_table(os.path.join(d, fn))
            except Exception:  # noqa
                continue
            cols = {c["name"]: c["values"] for c in tb.get("columns", [])}
            last = {k: v[-1] for k, v in cols.items() if v and isinstance(v[-1], (int, float))}
            res[fn] = {"time": last.get(next(iter(cols), ""), None), "values": last, "mtime": best[0]}
    if not res:
        return None
    return res
