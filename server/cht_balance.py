"""
Heat balance of a conjugate heat transfer (multi-region) result, computed from the written fields.

Every boundary face of every region gets the heat flux the solver itself applies there:

    q_in = kappa_eff * (T_face - T_cell) * deltaCoeff  -  qr          [W/m², positive = into the region]

    kappa_eff   solid: kappa of the material (constIso); fluid: Cp*mu/Pr (+ Cp*alphat of a turbulent region)
    deltaCoeff  1 / (n . (C_face - C_cell))   (fvPatch::delta() of OpenFOAM: the patch-normal distance)
    qr          radiative heat flux on the wall (fluid regions with a radiation model; positive = into the wall)

which is OpenFOAM's wallHeatFlux definition. Open boundaries of a fluid region (inlet / outlet) also carry heat with
the flow: phi * Cp * (T_face - T_ref) (enthalpy flux of hConst thermo, relative to the inlet bulk temperature, so the
inlet contributes ~0 and the outlet the heat picked up). Region heat sources come from system/<region>/fvOptions.

Steady state: in every region  sum(boundary q_in*A) + sources - convected out = 0, and across an interface the two
sides carry the same heat with opposite sign. The imbalance of the whole system shows how converged the run is.
"""
from __future__ import annotations

import os
import re

import numpy as np

import cht as CH
import foamdict as fd
import polymesh as pm

R_UNIV = 8314.462618          # J/(kmol K)
CONSTRAINT = {"empty", "symmetry", "symmetryPlane", "wedge", "cyclic", "cyclicAMI", "cyclicSlip", "processor",
              "processorCyclic", "nonConformalCyclic"}
SKIP_EDGE = {"empty", "symmetry", "symmetryPlane", "wedge"}
FIELD_NAME = "qWall"          # visualisation field written by write_flux_field


def _num(v, default=None):
    """Number of a dictionary entry: '1004.4', 'Cp [0 2 -2 -1 0] 1004.4', 1004.4 -> float."""
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return float(v)
    toks = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", str(v).split("]")[-1])
    try:
        return float(toks[-1]) if toks else default
    except ValueError:
        return default


# ---------------------------------------------------------------------------
# thermophysical properties
# ---------------------------------------------------------------------------

class Props:
    """Heat conduction properties of one region (only what the balance needs)."""

    def __init__(self, kind, cp=None, kappa=None, mu=None, pr=None, as_=None, ts=None, w=None, rho=None,
                 transport="const", note=None):
        self.kind, self.cp, self._kappa, self.mu, self.pr = kind, cp, kappa, mu, pr
        self.as_, self.ts, self.w, self.rho, self.transport, self.note = as_, ts, w, rho, transport, note

    def kappa(self, T):
        """Molecular conductivity [W/(m K)] at temperature(s) T."""
        T = np.asarray(T, float)
        if self.kind == "solid" or self.transport == "solid":
            return np.full(T.shape, self._kappa if self._kappa is not None else np.nan)
        if self.transport == "sutherland" and self.as_ and self.ts and self.w:
            Ts = np.maximum(T, 1.0)
            mu = self.as_ * np.sqrt(Ts) / (1.0 + self.ts / Ts)
            R = R_UNIV / self.w
            cv = self.cp - R
            return mu * cv * (1.32 + 1.77 * R / cv)          # modified Eucken (OpenFOAM sutherlandTransport)
        if self.mu is not None and self.pr:
            return np.full(T.shape, self.cp * self.mu / self.pr)
        return np.full(T.shape, np.nan)

    @property
    def ok(self):
        return self.cp is not None and np.isfinite(self.kappa(300.0)).all()


def read_props(case, region, kind):
    p = os.path.join(case, "constant", region, "thermophysicalProperties")
    try:
        j = fd.load(p).to_json()
    except Exception:  # noqa
        return Props(kind, note=f"{region}: thermophysicalProperties okunamadı")
    tt = j.get("thermoType") if isinstance(j.get("thermoType"), dict) else {}
    mix = j.get("mixture") if isinstance(j.get("mixture"), dict) else {}
    th = mix.get("thermodynamics") if isinstance(mix.get("thermodynamics"), dict) else {}
    tr = mix.get("transport") if isinstance(mix.get("transport"), dict) else {}
    eos = mix.get("equationOfState") if isinstance(mix.get("equationOfState"), dict) else {}
    sp = mix.get("specie") if isinstance(mix.get("specie"), dict) else {}
    w = _num(sp.get("molWeight"))
    cp = _num(th.get("Cp"))
    if cp is None and _num(th.get("Cv")) is not None and w:
        cp = _num(th.get("Cv")) + R_UNIV / w
    note = None
    if tt.get("thermo") not in (None, "hConst", "eConst"):
        note = f"{region}: {tt.get('thermo')} termodinamiği için Cp sabit kabul edildi"
    rho = _num(eos.get("rho"))
    if kind == "solid":
        k = _num(tr.get("kappa"))
        if k is None and tr.get("kappa") is not None:          # constAnIso: (kx ky kz) -> mean
            vals = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", str(tr.get("kappa")))]
            k = sum(vals[-3:]) / 3 if vals else None
        return Props("solid", cp=cp, kappa=k, rho=rho, transport="solid", note=note)
    transport = tt.get("transport", "const")
    if transport == "sutherland":
        return Props("fluid", cp=cp, as_=_num(tr.get("As")), ts=_num(tr.get("Ts")), w=w, rho=rho,
                     transport="sutherland", note=note)
    return Props("fluid", cp=cp, mu=_num(tr.get("mu")), pr=_num(tr.get("Pr")), w=w, rho=rho, transport="const",
                 note=note)


# ---------------------------------------------------------------------------
# heat sources (fvOptions)
# ---------------------------------------------------------------------------

def region_sources(case, region, volume, meta_power=0.0):
    """Total heat released in the region [W] by scalarSemiImplicitSource entries on h/e (selectionMode all, or
    volumeMode absolute). Returns (watts, [notes])."""
    notes = []
    total = 0.0
    found = False
    for rel in (f"system/{region}/fvOptions", f"constant/{region}/fvOptions"):
        p = os.path.join(case, rel)
        if not os.path.exists(p):
            continue
        try:
            j = fd.load(p).to_json()
        except Exception:  # noqa
            continue
        for name, e in j.items():
            if not isinstance(e, dict) or e.get("type") not in ("scalarSemiImplicitSource", "semiImplicitSource"):
                continue
            if str(e.get("active", "true")).lower() in ("false", "no", "off"):
                continue
            coeffs = e.get(e["type"] + "Coeffs") if isinstance(e.get(e["type"] + "Coeffs"), dict) else e
            src = coeffs.get("sources") or coeffs.get("injectionRateSuSp") or {}
            if not isinstance(src, dict):
                continue
            val = src.get("h", src.get("e"))
            if val is None:
                continue
            nums = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", str(val))
            if not nums:
                continue
            su = float(nums[0])
            sp_ = float(nums[1]) if len(nums) > 1 else 0.0
            mode = coeffs.get("volumeMode", "absolute")
            sel = coeffs.get("selectionMode", "all")
            found = True
            if sp_:
                notes.append(f"{region}/{name}: Sp terimi (sıcaklığa bağlı kaynak) dengeye katılmadı")
            if mode == "absolute":
                total += su
            elif sel == "all":
                total += su * volume
            else:
                notes.append(f"{region}/{name}: hacme göre (specific) kaynak, seçili hücreler için hesaplanamadı")
    if not found and meta_power:
        total = float(meta_power)
    return total, notes


# ---------------------------------------------------------------------------
# geometry helpers
# ---------------------------------------------------------------------------

def _patch_geom(mesh, b):
    fi = np.arange(b["startFace"], b["startFace"] + b["nFaces"], dtype=np.int64)
    sf = mesh.face_areas()[fi]
    area = np.linalg.norm(sf, axis=1)
    nhat = sf / np.where(area > 0, area, 1.0)[:, None]
    own = mesh.owner[fi]
    d = ((mesh.face_centres()[fi] - mesh.cell_centres()[own]) * nhat).sum(1)
    dc = 1.0 / np.maximum(d, 1e-300)
    return fi, area, own, dc


def hydraulic_diameter(mesh, patch):
    """4A/P of a patch; edges shared with empty / symmetry patches are not wetted perimeter (2D: plates 2H)."""
    b = mesh.patch(patch)
    if not b or not b["nFaces"]:
        return None
    fi = np.arange(b["startFace"], b["startFace"] + b["nFaces"], dtype=np.int64)
    area = float(np.linalg.norm(mesh.face_areas()[fi], axis=1).sum())
    starts = mesh.offs[fi]
    sizes = mesh.offs[fi + 1] - starts
    es = []
    for k in np.unique(sizes):
        sel = np.nonzero(sizes == k)[0]
        st = starts[sel]
        for j in range(k):
            es.append(np.stack([mesh.verts[st + j], mesh.verts[st + (j + 1) % k]], 1))
    e = np.sort(np.concatenate(es), axis=1)
    npt = len(mesh.points) + 1
    key = e[:, 0] * npt + e[:, 1]
    u, cnt = np.unique(key, return_counts=True)
    border = u[cnt == 1]
    skip = [x for x in mesh.boundary if x["type"] in SKIP_EDGE and x["nFaces"]]
    if skip and len(border):
        sk = mesh.face_edges(np.concatenate([np.arange(x["startFace"], x["startFace"] + x["nFaces"]) for x in skip]))
        border = border[~np.isin(border, sk[:, 0] * npt + sk[:, 1])]
    if not len(border):
        return None
    a, c = border // npt, border % npt
    per = float(np.linalg.norm(mesh.points[a] - mesh.points[c], axis=1).sum())
    return 4.0 * area / per if per > 0 else None


def _mapped_neighbours(case, region):
    """{patch: (sampleRegion, samplePatch)} of the mapped (interface) patches of a region."""
    out = {}
    p = os.path.join(case, "constant", region, "polyMesh", "boundary")
    try:
        lst = fd.load(p).to_json().get("__list__") or []
    except Exception:  # noqa
        return out
    for it in lst:
        if isinstance(it, dict) and it.get("sampleRegion"):
            out[it.get("__name__")] = (fd.unquote(str(it.get("sampleRegion"))), fd.unquote(str(it.get("samplePatch", ""))))
    return out


# ---------------------------------------------------------------------------
# per-face heat flux of one region
# ---------------------------------------------------------------------------

def _field(cache, case, t, name, mesh, region):
    try:
        return cache.field(case, t, name, mesh, region)
    except (FileNotFoundError, OSError):
        return None


MIXED_KEYS = ("refValue", "refGradient", "valueFraction", "gradient")


def _bc_coeffs(path, mesh):
    """{patch: {key: array}} of the mixed / gradient coefficients written in a scalar field file (refValue,
    refGradient, valueFraction, gradient). These give the boundary normal gradient exactly as the boundary condition
    applies it (fvPatchField::snGrad), which is what OpenFOAM's wallHeatFlux evaluates."""
    out = {}
    try:
        doc = fd.load(path)
    except Exception:  # noqa
        return out
    binary = doc.codec == "latin-1"
    _, sca = pm._arch({"arch": (doc.header.get("arch", "") or "").strip('"')})
    for b in mesh.boundary:
        if not b["nFaces"] or b["type"] in CONSTRAINT:
            continue
        got = {}
        for key in MIXED_KEYS:
            try:
                node, _, _ = doc.resolve(["boundaryField", b["name"], key])
            except Exception:  # noqa
                node = None
            if node is None:
                continue
            try:
                v = pm._value_from_node(doc, node, b["nFaces"], 1, binary, sca)
            except Exception:  # noqa
                v = None
            if v is not None and len(v) == b["nFaces"]:
                got[key] = np.asarray(v, float)
        if got:
            out[b["name"]] = got
    return out


def _sn_grad(tp, tc, dc, ptype, coeffs):
    """Boundary-normal temperature gradient of one patch (fvPatchField::snGrad of its boundary condition)."""
    if coeffs and "valueFraction" in coeffs and "refValue" in coeffs:
        vf = coeffs["valueFraction"]
        rg = coeffs.get("refGradient", np.zeros_like(vf))
        return vf * (coeffs["refValue"] - tc) * dc + (1.0 - vf) * rg
    if coeffs and "gradient" in coeffs:
        return coeffs["gradient"]
    if ptype == "zeroGradient":
        return np.zeros_like(tc)
    return (tp - tc) * dc


def region_faces(case, t, region, kind, cache, props=None):
    """Per patch face data of a region: {patch: {...arrays...}} plus the mesh and T field."""
    mesh = cache.mesh(case, t, region)
    T = _field(cache, case, t, "T", mesh, region)
    if T is None or T.internal is None or len(T.internal) != mesh.nCells:
        raise FileNotFoundError(f"{t}/{region}/T yok")
    props = props or read_props(case, region, kind)
    alphat = _field(cache, case, t, "alphat", mesh, region) if kind == "fluid" else None
    qr = _field(cache, case, t, "qr", mesh, region) if kind == "fluid" else None
    phi = _field(cache, case, t, "phi", mesh, region) if kind == "fluid" else None
    coeffs = _bc_coeffs(T.path, mesh)
    out = {}
    for b in mesh.boundary:
        if not b["nFaces"] or b["type"] in CONSTRAINT:
            continue
        fi, area, own, dc = _patch_geom(mesh, b)
        tc = T.internal[own]
        tp = T.patches.get(b["name"])
        tp = tc if tp is None or len(tp) != len(fi) else np.asarray(tp, float)
        kap = props.kappa(tp)
        if alphat is not None and props.cp:
            at = alphat.patches.get(b["name"])
            if at is not None and len(at) == len(fi):
                kap = kap + props.cp * np.asarray(at, float)
        qc = kap * _sn_grad(tp, tc, dc, T.patch_types.get(b["name"]), coeffs.get(b["name"]))
        qrad = np.zeros(len(fi))
        if qr is not None:
            v = qr.patches.get(b["name"])
            if v is not None and len(v) == len(fi):
                qrad = np.asarray(v, float)
        ph = None
        if phi is not None:
            v = phi.patches.get(b["name"])
            if v is not None and len(v) == len(fi):
                ph = np.asarray(v, float)
        out[b["name"]] = {"b": b, "area": area, "Tp": tp, "q": qc - qrad, "qrad": -qrad, "phi": ph,
                          "faces": fi}
    return mesh, T, props, out


def _classify(b, name, region, others, nbrs):
    if name in nbrs or CH.is_interface(name, b["type"], region, others):
        return "interface"
    if b["type"] == "wall" or "wall" in (b.get("inGroups") or []):
        return "wall"
    return "open"


# ---------------------------------------------------------------------------
# the balance
# ---------------------------------------------------------------------------

def compute(case, t, cache, tref=None, length=None, ok_pct=2.0):
    regs = [r for r in CH.regions(case) if pm.exists(os.path.join(case, "constant", r["name"], "polyMesh", "owner"))]
    if not regs:
        raise FileNotFoundError("Bölge mesh'i yok (bölgelere ayrılmamış)")
    names = [r["name"] for r in regs]
    meta = CH.load_meta(case).get("regions") or {}
    app = CH._app(case)
    notes = []
    data = {}
    for r in regs:
        n, k = r["name"], r["kind"]
        try:
            mesh, T, props, faces = region_faces(case, t, n, k, cache)
        except FileNotFoundError as e:
            notes.append(str(e))
            continue
        if props.note:
            notes.append(props.note)
        if not props.ok:
            notes.append(f"{n}: ısıl iletkenlik okunamadı (desteklenmeyen taşınım modeli), bu bölgenin akıları eksik")
        data[n] = (r, mesh, T, props, faces)
    if not data:
        raise FileNotFoundError(f"t={t} için sıcaklık alanı yok")

    # reference temperature: mass-weighted inflow temperature of the fluid regions
    tsrc = "user"
    if tref is None:
        m = s = 0.0
        for n, (r, mesh, T, props, faces) in data.items():
            for f in faces.values():
                if f["phi"] is not None and f["b"]["type"] != "wall":
                    inflow = f["phi"] < 0
                    m += float(-f["phi"][inflow].sum())
                    s += float((-f["phi"][inflow] * f["Tp"][inflow]).sum())
        if m > 0:
            tref, tsrc = s / m, "inlet"
        else:
            fl = [d for d in data.values() if d[0]["kind"] == "fluid"]
            if fl:
                vols = [d[1].cell_volumes() for d in fl]
                tref = float(sum((d[2].internal * v).sum() for d, v in zip(fl, vols)) / sum(v.sum() for v in vols))
                tsrc = "fluidMean"
            else:
                tref, tsrc = 300.0, "default"

    # characteristic length: hydraulic diameter of the (first) inlet
    lsrc = "user"
    if length is None:
        lsrc = None
        for n, (r, mesh, T, props, faces) in data.items():
            for pn, f in faces.items():
                if f["phi"] is not None and f["b"]["type"] != "wall" and (f["phi"] < 0).sum() > 0.5 * len(f["phi"]):
                    dh = hydraulic_diameter(mesh, pn)
                    if dh:
                        length, lsrc = dh, f"inlet:{n}/{pn}"
                        break
            if length:
                break
        if not length:
            b0, b1 = np.array(data[names[0]][1].bounds()[0]), np.array(data[names[0]][1].bounds()[1])
            ext = sorted((b1 - b0)[(b1 - b0) > 0])
            length, lsrc = (float(ext[0]) if ext else 1.0), "bbox"

    patches, regions_out = [], []
    by_key = {}
    for n, (r, mesh, T, props, faces) in data.items():
        k = r["kind"]
        others = [x for x in names if x != n]
        nbrs = _mapped_neighbours(case, n)
        vol = mesh.cell_volumes()
        V = float(vol.sum())
        power, pn_notes = region_sources(case, n, V, (meta.get(n) or {}).get("power", 0))
        notes.extend(pn_notes)
        kf = float(props.kappa(tref)) if k == "fluid" else None
        tot_q = 0.0
        conv_out = 0.0
        for pn, f in faces.items():
            b = f["b"]
            cls = _classify(b, pn, n, others, nbrs)
            A = float(f["area"].sum())
            Q = float((f["q"] * f["area"]).sum())
            Qrad = float((f["qrad"] * f["area"]).sum())
            Tw = float((f["Tp"] * f["area"]).sum() / A) if A > 0 else None
            item = {"region": n, "kind": k, "patch": pn, "type": b["type"], "class": cls, "area": A, "Q": Q,
                    "Qrad": Qrad, "qMean": Q / A if A > 0 else None, "qMax": float(f["q"].max()),
                    "qMin": float(f["q"].min()), "Tw": Tw, "TwMax": float(f["Tp"].max()), "TwMin": float(f["Tp"].min())}
            if cls == "interface":
                nr, np_ = nbrs.get(pn) or (None, None)
                if not nr:
                    nr = next((o for o in others if pn == f"{n}_to_{o}"), None)
                    np_ = f"{nr}_to_{n}" if nr else None
                item.update({"nbrRegion": nr, "nbrPatch": np_})
            if f["phi"] is not None and cls == "open" and props.cp:
                ph = f["phi"]
                item["mdot"] = float(ph.sum())
                item["conv"] = float((ph * props.cp * (f["Tp"] - tref)).sum())
                pos = ph > 0
                if pos.any():
                    item["Tbulk"] = float((ph[pos] * f["Tp"][pos]).sum() / ph[pos].sum())
                elif (~pos).any() and ph.sum() < 0:
                    item["Tbulk"] = float((ph * f["Tp"]).sum() / ph.sum())
                conv_out += item["conv"]
            # convective coefficient from the conductive/convective part only (radiation has its own path)
            Qc = Q - Qrad
            if k == "fluid" and cls in ("interface", "wall") and A > 0 and Tw is not None \
                    and abs(Qc) > 1e-9 * max(1.0, abs(Q)) and T.patch_types.get(pn) != "zeroGradient":
                dT = Tw - tref
                item["qConvMean"] = Qc / A
                if abs(dT) > 1e-3:
                    hh = (Qc / A) / dT      # Q is heat INTO the fluid; h > 0 when the wall is hotter than Tref
                    item["h"] = hh
                    if kf and kf > 0:
                        item["Nu"] = hh * length / kf
            tot_q += Q
            patches.append(item)
            by_key[(n, pn)] = item
        tin = T.internal
        i1, i0 = int(np.argmax(tin)), int(np.argmin(tin))
        cc = mesh.cell_centres()
        regions_out.append({
            "name": n, "kind": k, "material": (meta.get(n) or {}).get("material"), "volume": V, "power": power,
            "Tmax": float(tin[i1]), "Tmin": float(tin[i0]), "Tmean": float((tin * vol).sum() / V) if V > 0 else None,
            "maxAt": cc[i1].tolist(), "minAt": cc[i0].tolist(), "Qboundary": tot_q, "convOut": conv_out,
            "residual": tot_q + power - conv_out, "kappa": kf if kf is not None else float(props.kappa(300.0)),
            "cp": props.cp})

    # interfaces: one entry per pair
    interfaces, seen = [], set()
    for it in patches:
        if it["class"] != "interface" or not it.get("nbrRegion"):
            continue
        key = tuple(sorted([(it["region"], it["patch"]), (it["nbrRegion"], it["nbrPatch"])]))
        if key in seen:
            continue
        seen.add(key)
        other = by_key.get((it["nbrRegion"], it["nbrPatch"]))
        a, b = it, other
        # orientation: from the solid into the fluid when the pair is mixed, else from the first region
        if other and it["kind"] == "fluid" and other["kind"] == "solid":
            a, b = other, it
        qa = -a["Q"]                        # heat leaving side a ...
        qb = b["Q"] if b else None          # ... arriving on side b
        ref = max(abs(qa), abs(qb or 0.0))
        interfaces.append({"from": a["region"], "to": b["region"] if b else it["nbrRegion"], "fromPatch": a["patch"],
                           "toPatch": b["patch"] if b else it["nbrPatch"], "Qfrom": qa, "Qto": qb, "area": a["area"],
                           "mismatchPct": (abs(qa - qb) / ref * 100.0) if (qb is not None and ref > 1e-12) else None})

    # system balance: sources + external boundaries + flow
    items = []
    tin_ = tout = 0.0
    for rg in regions_out:
        if rg["power"]:
            items.append({"what": "source", "region": rg["name"], "W": rg["power"]})
            tin_ += max(rg["power"], 0.0)
            tout += max(-rg["power"], 0.0)
    for it in patches:
        if it["class"] == "interface":
            continue
        if it.get("conv") is not None and abs(it["conv"]) > 0:
            items.append({"what": "flow", "region": it["region"], "patch": it["patch"], "W": -it["conv"],
                          "mdot": it.get("mdot"), "Tbulk": it.get("Tbulk")})
            tin_ += max(-it["conv"], 0.0)
            tout += max(it["conv"], 0.0)
        if abs(it["Q"]) > 0:
            items.append({"what": "boundary", "region": it["region"], "patch": it["patch"], "W": it["Q"],
                          "Wrad": it["Qrad"]})
            tin_ += max(it["Q"], 0.0)
            tout += max(-it["Q"], 0.0)
    imb = tin_ - tout
    ref = max(tin_, tout)
    pct = imb / ref * 100.0 if ref > 1e-12 else None
    steady = CH._steady(app)
    verdict = "none" if pct is None else ("ok" if abs(pct) <= ok_pct else ("warn" if abs(pct) <= 10 else "bad"))
    storage = None
    if not steady:
        storage = _storage(case, t, data, cache)
    return {"time": t, "application": app, "steady": steady, "Tref": tref, "TrefSource": tsrc, "L": length,
            "LSource": lsrc, "regions": regions_out, "patches": patches, "interfaces": interfaces,
            "balance": {"in": tin_, "out": tout, "imbalance": imb, "pct": pct, "verdict": verdict, "okPct": ok_pct,
                        "items": items, "storage": storage},
            "radiation": any(abs(p["Qrad"]) > 0 for p in patches), "notes": notes}


def _storage(case, t, data, cache):
    """Heat stored per second between the previous written time and t (transient runs) [W]."""
    times = pm.time_dirs(case)
    if t not in times:
        return None
    i = times.index(t)
    if i == 0:
        return None
    t0 = times[i - 1]
    try:
        dt = float(t) - float(t0)
    except ValueError:
        return None
    if dt <= 0:
        return None
    total = 0.0
    for n, (r, mesh, T, props, faces) in data.items():
        old = _field(cache, case, t0, "T", mesh, n)
        if old is None or old.internal is None or len(old.internal) != mesh.nCells or not props.cp:
            return None
        rho = props.rho
        if r["kind"] == "fluid" or rho is None:
            rf = _field(cache, case, t, "rho", mesh, n)
            rho = rf.internal if rf is not None and rf.internal is not None else rho
        if rho is None:
            return None
        total += float((rho * props.cp * mesh.cell_volumes() * (T.internal - old.internal)).sum() / dt)
    return {"W": total, "from": t0}


# ---------------------------------------------------------------------------
# visualisation field
# ---------------------------------------------------------------------------

def _list_text(vals):
    body = "\n".join(f"{v:.6g}" for v in vals)
    return f"nonuniform List<scalar> \n{len(vals)}\n(\n{body}\n)"


def write_flux_field(case, t, cache):
    """Write <t>/<region>/qWall for every split region: wall heat flux [W/m²] on the boundary faces, positive =
    heat leaving a solid / entering a fluid, so both sides of a solid–fluid interface show the same value."""
    written = []
    for r in CH.regions(case):
        n, k = r["name"], r["kind"]
        if not pm.exists(os.path.join(case, "constant", n, "polyMesh", "owner")):
            continue
        try:
            mesh, T, props, faces = region_faces(case, t, n, k, cache)
        except FileNotFoundError:
            continue
        sign = -1.0 if k == "solid" else 1.0
        parts = []
        for b in mesh.boundary:
            if b["type"] in ("empty",):
                parts.append(f"    {b['name']}\n    {{\n        type            empty;\n    }}\n")
                continue
            if b["type"] in CONSTRAINT and b["type"] != "processor":
                parts.append(f"    {b['name']}\n    {{\n        type            {b['type']};\n    }}\n")
                continue
            f = faces.get(b["name"])
            vals = (sign * f["q"]) if f is not None else np.zeros(b["nFaces"])
            if b["type"] == "processor":
                parts.append(f"    {b['name']}\n    {{\n        type            processor;\n"
                             f"        value           uniform 0;\n    }}\n")
                continue
            val = _list_text(vals) if len(vals) else "nonuniform List<scalar> 0()"
            parts.append(f"    {b['name']}\n    {{\n        type            calculated;\n        value           {val};\n    }}\n")
        content = ("dimensions      [1 0 -3 0 0 0 0];\n\ninternalField   uniform 0;\n\nboundaryField\n{\n"
                   + "".join(parts) + "}")
        rel = f"{t}/{n}/{FIELD_NAME}"
        p = os.path.join(case, str(t), n, FIELD_NAME)
        fd.write_text(p, fd.new_file_text(FIELD_NAME, content, cls="volScalarField", location=f"{t}/{n}"))
        written.append(rel)
    return written

