"""Multiphysics helpers (track "mphys"): Lagrangian cloud reader and the setup description of particle, combustion,
cavitation and phase-change cases.

Clouds: <case>/<time>/lagrangian/<cloud>/. OpenFOAM v2606 writes 'coordinates' (barycentric + celli tetFacei tetPti)
and, for compatibility, 'positions' (Cartesian "(x y z) celli"; binary: '(' 3 scalars + 1 label ')' per particle).
read_cloud() uses 'positions'; when only 'coordinates' exists the particle is placed at the centre of its cell
(approximate, flagged). Per-particle fields (d, U, T, rho, age, nParticle …) are IOFields read with polymesh.

setup(case) returns the editable key parameters as sections of items {file, path, label, type, value, …}; apply(case,
changes) writes them (backup first) and keeps dependent sub-dictionaries consistent (size distribution coefficients,
model coefficient dictionaries).
"""
from __future__ import annotations

import os
import re
import threading

import numpy as np

import catalog as C
import foamdict as fd
import polymesh as pm

FAMILIES = ("lagrangian", "reacting", "cavitation", "phaseChange")


class MphysError(Exception):
    pass


def case_app(case):
    try:
        return fd.load(os.path.join(case, "system", "controlDict")).get_text(["application"]) or ""
    except Exception:  # noqa
        return ""


def family(app):
    return (C.SOLVERS.get(app) or {}).get("family", "other")


# ===========================================================================
# Lagrangian clouds
# ===========================================================================

def cloud_names(case, time):
    d = os.path.join(case, str(time), "lagrangian")
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return []
    return [n for n in names if os.path.isdir(os.path.join(d, n))
            and (pm.exists(os.path.join(d, n, "positions")) or pm.exists(os.path.join(d, n, "coordinates")))]


def cloud_times(case):
    """{time: [cloud names]} for every time directory that holds particles."""
    out = {}
    for t in pm.time_dirs(case):
        names = cloud_names(case, t)
        if names:
            out[t] = names
    return out


def _header_and_body(path):
    data = pm._open_bytes(path)
    hdr, body = pm.split_header(data)
    return hdr, body


def _count_and_open(body, binary):
    """(N, index just after the list's opening parenthesis)."""
    if not binary:
        body = pm._strip_comments(body)
    m = re.compile(rb"(\d+)\s*\(").search(body)
    if not m:
        # "0()" or an empty cloud
        return 0, len(body), body
    return int(m.group(1)), m.end(), body


def parse_positions(path):
    """Cartesian particle positions (N,3) and cell labels (N,) from a 'positions' file (ascii or binary)."""
    hdr, body = _header_and_body(path)
    binary = hdr.get("format", "ascii") == "binary"
    lab, sca = pm._arch(hdr)
    n, start, body = _count_and_open(body, binary)
    if n == 0:
        return np.zeros((0, 3)), np.zeros(0, dtype=np.int64)
    if not binary:
        end = body.rfind(b")")
        nums = pm._parse_numbers(body[start:end], np.float64)
        if nums.size == 4 * n:
            a = nums.reshape(n, 4)
            return a[:, :3].copy(), a[:, 3].astype(np.int64)
        # unexpected layout: one particle per line "(x y z) celli …"
        rx = re.compile(rb"\(\s*([^\s()]+)\s+([^\s()]+)\s+([^\s()]+)\s*\)\s*(-?\d+)")
        rows = rx.findall(body, start)
        if len(rows) < n:
            raise MphysError(f"positions okunamadı ({len(rows)}/{n} parçacık)")
        arr = np.array([[float(x), float(y), float(z), float(c)] for x, y, z, c in rows[:n]])
        return arr[:, :3], arr[:, 3].astype(np.int64)
    # binary: per particle '(' + 3*scalar + label + ')' (+ newline)
    rec = 3 * sca + lab
    sdt = "<f8" if sca == 8 else "<f4"
    ldt = "<i4" if lab == 4 else "<i8"
    p = start
    while p < len(body) and body[p:p + 1] in b" \t\r\n":
        p += 1
    raw = np.frombuffer(body, dtype=np.uint8, offset=p) if p < len(body) else np.zeros(0, np.uint8)
    for stride in (rec + 3, rec + 2, rec + 4):     # '(' data ')' '\n' is what v2606 writes
        if raw.size < (n - 1) * stride + rec + 2:
            continue
        idx = np.arange(n) * stride
        if np.all(raw[idx] == ord("(")) and np.all(raw[idx + rec + 1] == ord(")")):
            dt = np.dtype([("o", "u1"), ("x", sdt, (3,)), ("c", ldt), ("rest", "u1", (stride - rec - 1,))])
            buf = np.zeros(n * stride, np.uint8)
            m = min(raw.size, n * stride)
            buf[:m] = raw[:m]
            a = np.frombuffer(buf.tobytes(), dtype=dt, count=n)
            return a["x"].astype(np.float64), a["c"].astype(np.int64)
    # slow, tolerant path
    xs, cs = np.zeros((n, 3)), np.zeros(n, dtype=np.int64)
    for i in range(n):
        while p < len(body) and body[p:p + 1] in b" \t\r\n":
            p += 1
        if body[p:p + 1] != b"(":
            raise MphysError("positions (binary) beklenmeyen biçim")
        xs[i] = np.frombuffer(body, dtype=sdt, count=3, offset=p + 1)
        cs[i] = int(np.frombuffer(body, dtype=ldt, count=1, offset=p + 1 + 3 * sca)[0])
        p += rec + 2
    return xs, cs


def parse_coordinates_cells(path):
    """Cell labels from a barycentric 'coordinates' file ((a b c d) celli tetFacei tetPti); ascii only."""
    hdr, body = _header_and_body(path)
    if hdr.get("format", "ascii") == "binary":
        raise MphysError("coordinates (binary) desteklenmiyor")
    n, start, body = _count_and_open(body, False)
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    nums = pm._parse_numbers(body[start:body.rfind(b")")], np.float64)
    if nums.size != 7 * n:
        raise MphysError("coordinates beklenmeyen biçim")
    return nums.reshape(n, 7)[:, 4].astype(np.int64)


_FIELD_CLASSES = {"scalarField": 1, "vectorField": 3, "labelField": 1}


def cloud_fields(case, time, cloud):
    """Per-particle fields of a cloud: [{name, class, ncomp}]."""
    d = os.path.join(case, str(time), "lagrangian", cloud)
    out = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for n in names:
        if n in ("positions", "coordinates") or n.startswith("."):
            continue
        p = os.path.join(d, n)
        if not os.path.isfile(p):
            continue
        try:
            with open(p, "rb") as f:
                head = f.read(1200)
        except OSError:
            continue
        m = re.search(rb"class\s+(\w+)\s*;", head)
        cls = m.group(1).decode() if m else ""
        if cls in _FIELD_CLASSES:
            out.append({"name": n[:-3] if n.endswith(".gz") else n, "class": cls, "ncomp": _FIELD_CLASSES[cls]})
    return out


def read_cloud_field(case, time, cloud, name, n):
    d = os.path.join(case, str(time), "lagrangian", cloud)
    info = {f["name"]: f for f in cloud_fields(case, time, cloud)}.get(name)
    if not info:
        raise MphysError(f"Parçacık alanı yok: {name}")
    dtype = np.int64 if info["class"] == "labelField" else np.float64
    _, arr = pm.read_list_file(os.path.join(d, name), ncomp=info["ncomp"], dtype=dtype)
    if len(arr) != n:
        raise MphysError(f"{name}: {len(arr)} değer, {n} parçacık bekleniyordu")
    return arr.astype(np.float64)


_CACHE = {}
_LOCK = threading.Lock()


def _cached(key, mt, fn):
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and hit[0] == mt:
            return hit[1]
    val = fn()
    with _LOCK:
        if len(_CACHE) > 16:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = (mt, val)
    return val


def read_cloud(case, time, cloud, mesh=None):
    """{'positions': (N,3), 'cells': (N,), 'approx': bool} of one cloud at one time."""
    d = os.path.join(case, str(time), "lagrangian", cloud)
    pp = os.path.join(d, "positions")
    if pm.exists(pp):
        return _cached(("pos", pp), pm.mtime(pp), lambda: dict(zip(("positions", "cells"), parse_positions(pp)), approx=False))
    cp = os.path.join(d, "coordinates")
    if not pm.exists(cp):
        raise MphysError(f"Bulut bulunamadı: {time}/lagrangian/{cloud}")
    if mesh is None:
        raise MphysError("coordinates için mesh gerekli")
    cells = _cached(("coord", cp), pm.mtime(cp), lambda: parse_coordinates_cells(cp))
    cc = mesh.cell_centres()
    ok = (cells >= 0) & (cells < len(cc))
    return {"positions": cc[np.clip(cells, 0, len(cc) - 1)] * ok[:, None], "cells": cells, "approx": True}


def cloud_package(case, time, cloud=None, color="d", max_points=200000, mesh_loader=None):
    """Points + scalars of one cloud for the 3D view. color: a field name ('U' → |U|) or '' (solid)."""
    names = cloud_names(case, time)
    meta = {"time": time, "clouds": names, "cloud": None, "n": 0, "nTotal": 0, "field": None, "range": None, "fields": [],
            "approx": False, "stats": {}}
    if not names:
        return None, meta
    cloud = cloud if cloud in names else names[0]
    meta["cloud"] = cloud
    mesh = None
    if not pm.exists(os.path.join(case, str(time), "lagrangian", cloud, "positions")) and mesh_loader:
        mesh = mesh_loader()
    cl = read_cloud(case, time, cloud, mesh)
    pos = cl["positions"]
    n = len(pos)
    meta.update(nTotal=n, approx=cl["approx"], fields=cloud_fields(case, time, cloud))
    stats = {"n": n}
    names_f = {f["name"] for f in meta["fields"]}
    if "d" in names_f and n:
        try:
            dd = read_cloud_field(case, time, cloud, "d", n)
            stats.update(dMean=float(dd.mean()), dMin=float(dd.min()), dMax=float(dd.max()))
        except (MphysError, ValueError):
            pass
    if "U" in names_f and n:
        try:
            uu = np.linalg.norm(read_cloud_field(case, time, cloud, "U", n).reshape(n, -1), axis=1)
            stats.update(UMean=float(uu.mean()), UMax=float(uu.max()))
        except (MphysError, ValueError):
            pass
    if n:
        stats.update(bounds=[pos.min(0).tolist(), pos.max(0).tolist()])
    meta["stats"] = stats
    sc = None
    if color and color in names_f and n:
        try:
            v = read_cloud_field(case, time, cloud, color, n)
            sc = np.linalg.norm(v.reshape(n, -1), axis=1) if v.ndim > 1 and v.shape[-1] > 1 else v.reshape(n)
            meta["field"] = color
            fin = sc[np.isfinite(sc)]
            meta["range"] = [float(fin.min()), float(fin.max())] if fin.size else None
        except (MphysError, ValueError) as e:
            meta["fieldError"] = str(e)
    if n > max_points:
        sel = np.linspace(0, n - 1, int(max_points)).astype(np.int64)
        pos = pos[sel]
        sc = sc[sel] if sc is not None else None
    meta["n"] = int(len(pos))
    if not len(pos):
        return None, meta
    obj = {"id": f"particles:{cloud}", "kind": "points", "name": cloud, "positions": pos.reshape(-1).astype(np.float32)}
    if sc is not None:
        obj["scalars"] = sc.astype(np.float32)
    return obj, meta


# ===========================================================================
# setup description (Fizik paneli)
# ===========================================================================

SIZE_DISTRIBUTIONS = ["fixedValue", "normal", "RosinRammler", "massRosinRammler", "uniform", "exponential"]
COMBUSTION_MODELS = [["laminar", "laminar (doğrudan kimya)"], ["EDC", "EDC (türbülanslı, girdap dağılımı)"],
                     ["PaSR", "PaSR (kısmen karışmış reaktör)"], ["infinitelyFastChemistry", "Sonsuz hızlı kimya"],
                     ["diffusion", "Difüzyon (karışınca yanar)"], ["none", "Yanma yok"]]
CAVITATION_MODELS = [["SchnerrSauer", "Schnerr-Sauer"], ["Kunz", "Kunz"], ["Merkle", "Merkle"]]
COEFF_LABELS = {
    "mu": ("Ortalama μ", "m"), "sigma": ("Standart sapma σ", "m"), "minValue": ("En küçük", "m"), "maxValue": ("En büyük", "m"),
    "value": ("Çap", "m"), "lambda": ("Ölçek λ", "m"), "n": ("Biçim n", ""),
}


def _load(case, rel):
    p = os.path.join(case, rel)
    if not os.path.isfile(p):
        return None
    try:
        return fd.load(p)
    except Exception:  # noqa
        return None


def _s(v):
    if v is None:
        return None
    if isinstance(v, (dict, list)):
        return None
    return str(v)


def _item(file, path, label, typ="num", value=None, **kw):
    d = {"file": file, "path": list(path), "label": label, "type": typ, "value": _s(value)}
    d.update({k: v for k, v in kw.items() if v is not None})
    return d


def _info(text, label=""):
    return {"type": "info", "label": label, "value": text}


def _heading(text):
    return {"heading": text}


def _cloud_files(case):
    d = os.path.join(case, "constant")
    try:
        return sorted(f for f in os.listdir(d) if f.endswith("CloudProperties") and os.path.isfile(os.path.join(d, f)))
    except OSError:
        return []


def _cloud_section(case, fname):
    rel = f"constant/{fname}"
    doc = _load(case, rel)
    if doc is None:
        return None
    j = doc.to_json()
    sol = j.get("solution") or {}
    cp = j.get("constantProperties") or {}
    sm = j.get("subModels") or {}
    items = [_heading("Genel")]
    if isinstance(sol, dict):
        if "active" in sol:
            items.append(_item(rel, ["solution", "active"], "Bulut etkin", "bool", sol.get("active")))
        if "coupled" in sol:
            items.append(_item(rel, ["solution", "coupled"], "İki yönlü eşleşme (parçacık → akış)", "bool", sol.get("coupled"),
                               help="Kapalıysa parçacıklar akışı etkilemez (tek yönlü eşleşme)."))
    if isinstance(cp, dict):
        if "rho0" in cp:
            items.append(_item(rel, ["constantProperties", "rho0"], "Parçacık yoğunluğu ρ", value=cp.get("rho0"), unit="kg/m³"))
        if "T0" in cp:
            items.append(_item(rel, ["constantProperties", "T0"], "Parçacık başlangıç sıcaklığı", value=cp.get("T0"), unit="K"))
        if "alphaMax" in cp:
            items.append(_item(rel, ["constantProperties", "alphaMax"], "En büyük parçacık hacim oranı", value=cp.get("alphaMax")))
    forces = sm.get("particleForces") if isinstance(sm, dict) else None
    if isinstance(forces, dict):
        items.append(_info(", ".join(forces.keys()) or "—", "Parçacık kuvvetleri"))
    pim = sm.get("patchInteractionModel") if isinstance(sm, dict) else None
    if pim:
        items.append(_info(str(pim), "Duvar etkileşimi"))
        coeffs = sm.get(f"{pim}Coeffs")
        if pim == "standardWallInteraction" and isinstance(coeffs, dict):
            items.append(_item(rel, ["subModels", f"{pim}Coeffs", "type"], "Duvarda davranış", "sel", coeffs.get("type"),
                               opts=[["rebound", "sekme (rebound)"], ["stick", "yapışma (stick)"], ["escape", "kaçış (escape)"]]))
            if "e" in coeffs:
                items.append(_item(rel, ["subModels", f"{pim}Coeffs", "e"], "Geri sıçrama katsayısı e", value=coeffs.get("e")))
            if "mu" in coeffs:
                items.append(_item(rel, ["subModels", f"{pim}Coeffs", "mu"], "Sürtünme katsayısı μ", value=coeffs.get("mu")))
    inj = sm.get("injectionModels") if isinstance(sm, dict) else None
    if isinstance(inj, dict):
        for name, m in inj.items():
            if not isinstance(m, dict):
                continue
            base = ["subModels", "injectionModels", name]
            items.append(_heading(f"Püskürtme: {name} ({m.get('type', '?')})"))
            if "patch" in m or "patchName" in m:
                k = "patch" if "patch" in m else "patchName"
                items.append(_item(rel, base + [k], "Yama", "text", m.get(k)))
            if "position" in m:
                items.append(_item(rel, base + ["position"], "Konum", "vec", m.get("position")))
            for k, lab, unit, typ in (("U0", "Başlangıç hızı U0", "m/s", "vec"),
                                      ("parcelBasisType", "Parsel tabanı", "", "sel"),
                                      ("parcelsPerSecond", "Parsel sayısı", "1/s", "num"),
                                      ("massTotal", "Toplam kütle", "kg", "num"),
                                      ("duration", "Süre", "s", "num"), ("SOI", "Başlangıç zamanı (SOI)", "s", "num"),
                                      ("nParticle", "Parsel başına parçacık", "", "num"),
                                      ("flowRateProfile", "Debi profili", "", "text")):
                if k in m:
                    kw = {"opts": [["mass", "kütle (massTotal)"], ["number", "sayı"], ["fixed", "sabit (nParticle)"]]} if typ == "sel" else {}
                    items.append(_item(rel, base + [k], lab, typ, m.get(k), unit=unit or None, **kw))
            sd = m.get("sizeDistribution")
            if isinstance(sd, dict):
                t = str(sd.get("type", ""))
                items.append(_item(rel, base + ["sizeDistribution", "type"], "Boyut dağılımı", "sel", t,
                                   opts=SIZE_DISTRIBUTIONS if t in SIZE_DISTRIBUTIONS else SIZE_DISTRIBUTIONS + [t],
                                   help="Değiştirince yeni dağılımın katsayıları mevcut ortalama çaptan türetilir."))
                co = sd.get(f"{t}Distribution")
                if isinstance(co, dict):
                    for k, v in co.items():
                        if isinstance(v, (dict, list)):
                            continue
                        lab, unit = COEFF_LABELS.get(k, (k, ""))
                        items.append(_item(rel, base + ["sizeDistribution", f"{t}Distribution", k], lab, value=v, unit=unit or None))
    return {"id": f"cloud:{fname}", "title": f"Parçacık bulutu ({fname.replace('Properties', '')})", "file": rel, "items": items}


def _reaction_file(case, thermo):
    if thermo is None:
        return None
    v = fd.unquote(thermo.get_text(["foamChemistryFile"], "") or "")
    if not v:
        return None
    v = v.replace("<constant>", "constant").replace("$FOAM_CASE/", "").replace("<case>/", "")
    return v if not os.path.isabs(v) else None


def _reacting_sections(case):
    out = []
    comb = _load(case, "constant/combustionProperties")
    if comb is not None:
        j = comb.to_json()
        items = [_item("constant/combustionProperties", ["combustionModel"], "Yanma modeli", "sel", j.get("combustionModel"),
                       opts=COMBUSTION_MODELS, help="laminar: kimya hücre değerleriyle doğrudan; EDC/PaSR türbülans–kimya etkileşimi için (RAS/LES gerekir).")]
        if "active" in j:
            items.append(_item("constant/combustionProperties", ["active"], "Etkin", "bool", j.get("active")))
        m = j.get("combustionModel")
        co = j.get(f"{m}Coeffs")
        if isinstance(co, dict):
            for k, v in co.items():
                if not isinstance(v, (dict, list)):
                    items.append(_item("constant/combustionProperties", [f"{m}Coeffs", k], k, "text", v))
        out.append({"id": "combustion", "title": "Yanma modeli", "file": "constant/combustionProperties", "items": items})
    chem = _load(case, "constant/chemistryProperties")
    if chem is not None:
        j = chem.to_json()
        rel = "constant/chemistryProperties"
        ct = j.get("chemistryType") or {}
        items = [_item(rel, ["chemistry"], "Kimya", "bool", j.get("chemistry"), help="Kapalıysa reaksiyon olmaz (yalnızca karışım).")]
        if isinstance(ct, dict):
            items.append(_item(rel, ["chemistryType", "solver"], "Kimya çözücüsü", "sel", ct.get("solver"),
                               opts=[["EulerImplicit", "EulerImplicit (hızlı)"], ["ode", "ode (ODE çözücüsü)"], ["none", "none"]]))
        if "initialChemicalTimeStep" in j:
            items.append(_item(rel, ["initialChemicalTimeStep"], "İlk kimyasal zaman adımı", value=j.get("initialChemicalTimeStep"), unit="s"))
        if isinstance(ct, dict) and ct.get("solver") == "ode" and isinstance(j.get("odeCoeffs"), dict):
            items.append(_item(rel, ["odeCoeffs", "solver"], "ODE yöntemi", "sel", j["odeCoeffs"].get("solver"),
                               opts=["Rosenbrock34", "Rosenbrock23", "Rosenbrock12", "rodas23", "rodas34", "seulex", "RKCK45", "RKF45"]))
        out.append({"id": "chemistry", "title": "Kimya", "file": rel, "items": items})
    thermo = _load(case, "constant/thermophysicalProperties")
    rf = _reaction_file(case, thermo)
    rdoc = _load(case, rf) if rf else None
    if rdoc is not None:
        j = rdoc.to_json()
        reactions = j.get("reactions") or {}
        items = []
        species = str(j.get("species") or "").strip("()").split()
        if species:
            items.append(_info(", ".join(species), f"Türler ({len(species)})"))
        if isinstance(reactions, dict):
            if len(reactions) > 25:
                items.append(_info(f"{len(reactions)} reaksiyon — ayrıntılı mekanizmayı Dosyalar panelinden düzenleyin.", "Reaksiyonlar"))
            else:
                for name, r in reactions.items():
                    if not isinstance(r, dict):
                        continue
                    items.append(_heading(f"{name}: {fd.unquote(str(r.get('reaction', '')))}"))
                    items.append(_info(str(r.get("type", "")), "Tip"))
                    for k, lab, unit in (("A", "Ön üstel çarpan A", ""), ("beta", "Sıcaklık üssü β", ""), ("Ta", "Aktivasyon sıcaklığı Ta", "K")):
                        if k in r and not isinstance(r[k], (dict, list)):
                            items.append(_item(rf, ["reactions", name, k], lab, value=r[k], unit=unit or None))
        out.append({"id": "reactions", "title": "Reaksiyonlar", "file": rf, "items": items})
    if thermo is not None:
        j = thermo.to_json()
        tt = j.get("thermoType") or {}
        items = []
        if isinstance(tt, dict) and tt:
            items.append(_info(" · ".join(str(tt.get(k, "")) for k in ("type", "mixture", "transport", "thermo", "energy", "equationOfState") if tt.get(k)), "thermoType"))
        if "inertSpecie" in j:
            items.append(_item("constant/thermophysicalProperties", ["inertSpecie"], "Etkisiz tür (inertSpecie)", "text", j.get("inertSpecie"),
                               help="Kütle kesirlerinin toplamı 1 olacak şekilde kalan tür (genellikle N2)."))
        if items:
            out.append({"id": "thermo", "title": "Termofizik (karışım)", "file": "constant/thermophysicalProperties", "items": items})
    return out


def _phases(j, rel, keys):
    items = []
    ph = str(j.get("phases") or "").strip("()").split()
    for p in ph:
        d = j.get(p)
        if not isinstance(d, dict):
            continue
        items.append(_heading(f"Faz: {p}"))
        for k, lab, unit in keys:
            if k in d and not isinstance(d[k], (dict, list)):
                items.append(_item(rel, [p, k], lab, value=d[k], unit=unit or None))
    return items


PHASE_KEYS = (("rho", "Yoğunluk ρ", "kg/m³"), ("nu", "Kinematik viskozite ν", "m²/s"), ("Cp", "Özgül ısı Cp", "J/(kg·K)"),
              ("kappa", "Isıl iletkenlik k", "W/(m·K)"), ("hf", "Oluşum entalpisi hf", "J/kg"))


def _cavitation_sections(case):
    out = []
    rel = "constant/transportProperties"
    doc = _load(case, rel)
    if doc is not None and doc.has(["phaseChangeTwoPhaseMixture"]):
        j = doc.to_json()
        m = str(j.get("phaseChangeTwoPhaseMixture") or "")
        items = [_item(rel, ["phaseChangeTwoPhaseMixture"], "Kavitasyon modeli", "sel", m, opts=CAVITATION_MODELS,
                       help="Schnerr-Sauer: kabarcık çekirdeği sayısı ve çapı; Kunz/Merkle: deneysel buharlaşma/yoğuşma katsayıları."),
                 _item(rel, ["pSat"], "Buhar (doyma) basıncı", value=j.get("pSat"), unit="Pa", help="Su 20 °C ≈ 2340 Pa, 60 °C ≈ 19900 Pa."),
                 _item(rel, ["sigma"], "Yüzey gerilimi σ", value=j.get("sigma"), unit="N/m")]
        co = j.get(f"{m}Coeffs")
        if isinstance(co, dict):
            items.append(_heading(f"{m} katsayıları"))
            labels = {"n": ("Çekirdek sayısı n", "1/m³"), "dNuc": ("Çekirdek çapı", "m"), "Cc": ("Yoğuşma katsayısı Cc", ""),
                      "Cv": ("Buharlaşma katsayısı Cv", ""), "UInf": ("Referans hız U∞", "m/s"), "tInf": ("Referans zaman t∞", "s")}
            for k, v in co.items():
                if not isinstance(v, (dict, list)):
                    lab, unit = labels.get(k, (k, ""))
                    items.append(_item(rel, [f"{m}Coeffs", k], lab, value=v, unit=unit or None))
        items += _phases(j, rel, PHASE_KEYS[:2])
        out.append({"id": "cavitation", "title": "Kavitasyon", "file": rel, "items": items})
    td = _load(case, "constant/thermodynamicProperties")   # cavitatingFoam
    if td is not None:
        j = td.to_json()
        items = [_item("constant/thermodynamicProperties", [k], k, "text", v) for k, v in j.items() if not isinstance(v, (dict, list))]
        if items:
            out.append({"id": "barotropic", "title": "Barotropik model (thermodynamicProperties)", "file": "constant/thermodynamicProperties",
                        "items": items})
    return out


def _phase_change_sections(case):
    out = []
    th = _load(case, "constant/thermophysicalProperties")
    pc = _load(case, "constant/phaseChangeProperties")
    if pc is None and (th is None or not th.has(["TSat"])):
        return out
    items = []
    if th is not None and th.has(["TSat"]):
        items.append(_item("constant/thermophysicalProperties", ["TSat"], "Doyma sıcaklığı TSat", value=th.get_text(["TSat"]), unit="K",
                           help="Sıcaklık TSat'ın altına düşen buhar yoğuşur, üstüne çıkan sıvı buharlaşır."))
    if th is not None and th.has(["pSat"]):
        items.append(_item("constant/thermophysicalProperties", ["pSat"], "Doyma basıncı pSat", value=th.get_text(["pSat"]), unit="Pa"))
    files = ["constant/thermophysicalProperties"]
    if pc is not None:
        j = pc.to_json()
        m = str(j.get("phaseChangeTwoPhaseModel") or "")
        items.append(_item("constant/phaseChangeProperties", ["phaseChangeTwoPhaseModel"], "Faz değişimi modeli", "combo", m,
                           opts=[["constant", "constant (sabit katsayılı Lee tipi)"]]))
        co = j.get(f"{m}Coeffs")
        if isinstance(co, dict):
            labels = {"coeffC": ("Yoğuşma katsayısı", "1/s"), "coeffE": ("Buharlaşma katsayısı", "1/s")}
            for k, v in co.items():
                if not isinstance(v, (dict, list)):
                    lab, unit = labels.get(k, (k, ""))
                    items.append(_item("constant/phaseChangeProperties", [f"{m}Coeffs", k], lab, value=v, unit=unit or None))
        files.append("constant/phaseChangeProperties")
    tr = _load(case, "constant/transportProperties")
    if tr is not None and tr.has(["phases"]):
        j = tr.to_json()
        items += _phases(j, "constant/transportProperties", PHASE_KEYS)
        if "sigma" in j and not isinstance(j["sigma"], (dict, list)):
            items.append(_item("constant/transportProperties", ["sigma"], "Yüzey gerilimi σ", value=j.get("sigma"), unit="N/m"))
    out.append({"id": "phaseChange", "title": "Faz değişimi (buharlaşma / yoğuşma)", "file": files[-1], "files": files, "items": items})
    pp = _load(case, "constant/phaseProperties")     # icoReactingMultiphaseInterFoam
    if pp is not None:
        j = pp.to_json()
        out.append({"id": "phaseProperties", "title": "Fazlar (phaseProperties)", "file": "constant/phaseProperties",
                    "items": [_info(str(j.get("phases") or "—"), "Fazlar"),
                              _info("Faz değişimi, kütle aktarımı ve yüzey gerilimi modelleri bu dosyada; Dosyalar panelinden düzenleyin.", "")]})
    return out


def _continuous_phase_section(case):
    rel = "constant/transportProperties"
    doc = _load(case, rel)
    if doc is None or not doc.has(["continuousPhase"]):
        return None
    j = doc.to_json()
    ph = str(j.get("continuousPhase"))
    items = [_info(ph, "Sürekli faz")]
    if f"rho.{ph}" in j:
        items.append(_item(rel, [f"rho.{ph}"], "Akışkan yoğunluğu ρ", value=j.get(f"rho.{ph}"), unit="kg/m³"))
    if "nu" in j:
        items.append(_item(rel, ["nu"], "Kinematik viskozite ν", value=j.get("nu"), unit="m²/s"))
    return {"id": "continuous", "title": f"Sürekli faz ({ph})", "file": rel, "items": items}


def _common_sections(case):
    out = []
    tfile = None
    for f in sorted(os.listdir(os.path.join(case, "constant"))) if os.path.isdir(os.path.join(case, "constant")) else []:
        if f.startswith("turbulenceProperties") or f.startswith("momentumTransport"):
            tfile = f"constant/{f}"
            break
    items = []
    if tfile:
        doc = _load(case, tfile)
        if doc is not None:
            j = doc.to_json()
            sim = str(j.get("simulationType", "laminar"))
            mdl = (j.get(sim) or {}).get(f"{sim}Model") or (j.get(sim) or {}).get("model") if isinstance(j.get(sim), dict) else None
            items.append(_info(sim + (f" · {mdl}" if mdl else ""), f"Türbülans ({tfile.split('/')[-1]})"))
    g = _load(case, "constant/g")
    if g is not None:
        items.append(_item("constant/g", ["value"], "Yerçekimi g", "vec", g.get_text(["value"]), unit="m/s²"))
    if items:
        out.append({"id": "general", "title": "Genel", "file": "constant/g" if g is not None else (tfile or ""), "items": items,
                    "editFile": tfile})
    return out


def setup(case):
    app = case_app(case)
    fam = family(app)
    sections = []
    for f in _cloud_files(case):
        s = _cloud_section(case, f)
        if s:
            sections.append(s)
    cont = _continuous_phase_section(case)
    if cont:
        sections.append(cont)
    sections += _reacting_sections(case)
    sections += _cavitation_sections(case)
    sections += _phase_change_sections(case)
    sections += _common_sections(case)
    return {"application": app, "family": fam, "mphys": fam in FAMILIES, "sections": sections}


def _allowed_files(spec):
    out = set()
    for s in spec["sections"]:
        for it in s["items"]:
            if it.get("file"):
                out.add(it["file"])
    return out


def _mean_diameter(sd):
    t = str(sd.get("type", ""))
    co = sd.get(f"{t}Distribution") if isinstance(sd.get(f"{t}Distribution"), dict) else {}
    for k in ("mu", "value", "lambda", "expectation"):
        try:
            return float(co[k])
        except (KeyError, TypeError, ValueError):
            pass
    try:
        return 0.5 * (float(co["minValue"]) + float(co["maxValue"]))
    except (KeyError, TypeError, ValueError):
        return 1e-4


def size_distribution_coeffs(kind, d):
    g = lambda x: f"{x:.6g}"  # noqa: E731
    if kind == "fixedValue":
        return {"value": g(d)}
    if kind == "normal":
        return {"mu": g(d), "sigma": g(0.1 * d), "minValue": g(0.7 * d), "maxValue": g(1.3 * d)}
    if kind in ("RosinRammler", "massRosinRammler"):
        return {"lambda": g(d), "n": "3", "minValue": g(0.2 * d), "maxValue": g(3 * d)}
    if kind == "uniform":
        return {"minValue": g(0.5 * d), "maxValue": g(1.5 * d)}
    if kind == "exponential":
        return {"lambda": g(1.0 / d), "minValue": g(0.2 * d), "maxValue": g(3 * d)}
    raise MphysError(f"Bilinmeyen boyut dağılımı: {kind}")


MODEL_COEFFS = {
    "SchnerrSauer": {"n": "1.6e+13", "dNuc": "2.0e-06", "Cc": "1", "Cv": "1"},
    "Kunz": {"UInf": "20", "tInf": "0.005", "Cc": "1000", "Cv": "1000"},
    "Merkle": {"UInf": "20", "tInf": "0.005", "Cc": "80", "Cv": "1e-03"},
    "EDC": {"version": "v2005"},
    "PaSR": {"Cmix": "1.0"},
    "infinitelyFastChemistry": {"semiImplicit": "no", "C": "5.0"},
    "diffusion": {"semiImplicit": "no", "C": "5.0", "oxidant": "O2"},
    "laminar": {},
    "constant": {"coeffC": "150", "coeffE": "150"},
}


def apply(case, changes, backup=None):
    """changes: [{file, path, value}] (value None = delete). Only files that setup() exposes may be written."""
    spec = setup(case)
    allowed = _allowed_files(spec)
    by_file = {}
    for ch in changes or []:
        rel = str(ch.get("file") or "")
        path = ch.get("path")
        if rel not in allowed:
            raise MphysError(f"Bu dosya buradan düzenlenemez: {rel}")
        if not isinstance(path, list) or not path or not all(isinstance(x, str) and x for x in path):
            raise MphysError("Geçersiz sözlük yolu")
        v = ch.get("value")
        if v is not None:
            v = str(v).strip()
            if not v or any(c in v for c in ";{}"):
                raise MphysError(f"Geçersiz değer: {v!r}")
        by_file.setdefault(rel, []).append((path, v))
    done = []
    for rel, ops in by_file.items():
        p = os.path.join(case, rel)
        doc = fd.load(p)
        for path, v in ops:
            if v is None:
                doc.delete(path)
                done.append({"file": rel, "path": path, "value": None})
                continue
            if path[-2:] == ["sizeDistribution", "type"]:
                sd = doc.to_json()
                for k in path[:-1]:
                    sd = sd.get(k) if isinstance(sd, dict) else None
                d = _mean_diameter(sd if isinstance(sd, dict) else {})
                if v not in SIZE_DISTRIBUTIONS:
                    raise MphysError(f"Bilinmeyen boyut dağılımı: {v}")
                doc.set(path, v)
                key = path[:-1] + [f"{v}Distribution"]
                if not doc.has(key):
                    doc.set(key, size_distribution_coeffs(v, d))
            elif path in (["phaseChangeTwoPhaseMixture"], ["combustionModel"], ["phaseChangeTwoPhaseModel"]):
                doc.set(path, v)
                if v in MODEL_COEFFS and not doc.has([f"{v}Coeffs"]):
                    doc.set([f"{v}Coeffs"], dict(MODEL_COEFFS[v]))
            elif path == ["chemistryType", "solver"] and v == "ode":
                doc.set(path, v)
                if not doc.has(["odeCoeffs"]):
                    doc.set(["odeCoeffs"], {"solver": "Rosenbrock34", "absTol": "1e-12", "relTol": "0.01"})
            else:
                doc.set(path, v)
            done.append({"file": rel, "path": path, "value": v})
        if backup:
            backup(rel)
        fd.save(doc)
    return done
