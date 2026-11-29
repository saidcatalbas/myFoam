"""Physics-level boundary condition suitability checks (non-blocking warnings).

Uses the mesh (patch normals, areas, first-cell wall distance) together with the field files to
spot set-ups that are syntactically valid but physically questionable: inlet velocity pointing
out of the domain, net mass imbalance without a pressure boundary, over/under-specified patches,
wall-function / y+ mismatches, implausible inlet turbulence, non-planar symmetry planes ...
Every issue is a warning or info — never an error — so runs are not blocked."""

from __future__ import annotations

import math
import os
import re

import numpy as np

import catalog as C
import foamdict as fd
import meshops as MO
import polymesh as pm
import templates as T
from diagnose import issue

U_DIRICHLET = {"fixedValue", "flowRateInletVelocity", "surfaceNormalFixedValue", "uniformFixedValue", "cylindricalInletVelocity",
               "swirlFlowRateInletVelocity", "turbulentInlet", "timeVaryingMappedFixedValue", "codedFixedValue",
               "variableHeightFlowRateInletVelocity", "turbulentDigitalFilterInlet", "atmBoundaryLayerInletVelocity",
               "fixedProfile", "exprFixedValue", "rotatingWallVelocity", "movingWallVelocity", "noSlip"}
U_INFLOW = U_DIRICHLET - {"noSlip", "movingWallVelocity", "rotatingWallVelocity"}
U_NEUMANN = {"zeroGradient", "inletOutlet", "pressureInletOutletVelocity", "pressureInletVelocity", "outletInlet",
             "fixedGradient", "pressureDirectedInletOutletVelocity", "pressureInletUniformVelocity"}
P_DIRICHLET = {"fixedValue", "totalPressure", "prghPressure", "prghTotalPressure", "fixedMean", "fixedMeanOutletInlet",
               "uniformFixedValue", "timeVaryingTotalPressure", "fanPressure", "prghTotalHydrostaticPressure",
               "plenumPressure", "totalPressureCorrector", "exprFixedValue", "codedFixedValue", "waveTransmissive", "advective"}
P_NEUMANN = {"zeroGradient", "fixedFluxPressure", "fixedFluxExtrapolatedPressure", "fixedGradient"}
HIGH_RE_WF = {"nutkWallFunction", "nutUWallFunction", "nutkRoughWallFunction", "nutURoughWallFunction"}
LOW_RE_NUT = {"nutLowReWallFunction"}
KE_MODELS = {"kEpsilon", "realizableKE", "RNGkEpsilon", "LaunderSharmaKE", "kEpsilonLopesdaCosta"}
LOWRE_MODELS = {"LaunderSharmaKE", "LienCubicKE", "LienLeschziner", "ShihQuadraticKE", "kOmegaSSTLM", "v2f"}


def _bc(bf, patch, groups):
    if not isinstance(bf, dict):
        return None
    if patch in bf and isinstance(bf[patch], dict):
        return bf[patch]
    for k, v in bf.items():
        if isinstance(v, dict) and (fd.key_matches(k, patch) or k in groups):
            return v
    return None


def _uniform_vec(s):
    if not isinstance(s, str):
        return None
    s = s.strip()
    if not s.startswith("uniform"):
        return None
    m = re.search(r"\(([^()]*)\)", s)
    if not m:
        return None
    try:
        v = [float(x) for x in m.group(1).split()]
    except ValueError:
        return None
    return np.array(v) if len(v) == 3 else None


def _uniform_scalar(s):
    if not isinstance(s, str):
        return None
    s = s.strip()
    if not s.startswith("uniform"):
        return None
    try:
        return float(s.split()[1])
    except (IndexError, ValueError):
        return None


def check(case, mesh, t0, app, sim, model, nu=None, measured_yplus=None):
    out = []
    add = out.append
    if mesh is None or not t0:
        return out
    s = C.SOLVERS.get(app, {})
    fam = s.get("family", "other")
    fields = {}
    for f in pm.field_names(case, t0):
        try:
            d = fd.load(os.path.join(case, t0, f["name"]))
            fields[f["name"]] = d.to_json()
        except Exception:  # noqa
            continue
    patches = [b for b in mesh.boundary if b["type"] != "processor"]
    U = (fields.get("U") or {}).get("boundaryField") or {}
    pname = "p_rgh" if "p_rgh" in fields and fam in ("buoy", "boussinesq", "vof") else "p"
    P = (fields.get(pname) or {}).get("boundaryField") or {}
    geo = {}

    def g(name):
        if name not in geo:
            try:
                geo[name] = MO.patch_geometry(mesh, name)
            except Exception:  # noqa
                geo[name] = None
        return geo[name]

    def where(patch, field, extra=None):
        w = {"stage": "setup", "panel": "boundary", "patch": patch, "field": field, "file": f"{t0}/{field}",
             "path": ["boundaryField", patch], "focus": f"bc:{patch}:{field}"}
        if extra:
            w.update(extra)
        return w

    is_comp = fam in ("comp",)
    driven = False
    flux_in, flux_abs = 0.0, 0.0
    flux_parts = []
    pressure_open = False
    inflow_speeds = []

    for b in patches:
        name, ptype = b["name"], b["type"]
        groups = b.get("inGroups", [])
        ub, pb = _bc(U, name, groups), _bc(P, name, groups)
        cur_speed = None
        ut = (ub or {}).get("type", "")
        pt = (pb or {}).get("type", "")
        if ptype in C.CONSTRAINT_TYPES:
            # symmetry plane planarity / empty consistency
            if ptype == "symmetryPlane":
                gg = g(name)
                if gg and gg["maxDev"] > 0.5:
                    add(issue("bc-sym-nonplanar", "warning", f"'{name}' symmetryPlane düzlemsel değil (sapma {gg['maxDev']:.2g}°)",
                              "OpenFOAM symmetryPlane yamalarının tamamen düzlemsel olmasını ister; aksi halde çözücü "
                              "'Symmetry plane ... is not planar' hatasıyla durur. Düzlemsel olmayan simetri için 'symmetry' tipini kullanın.",
                              {"stage": "setup", "panel": "boundary", "patch": name},
                              fixes=[{"label": f"'{name}' → symmetry (mesh + alanlar)", "kind": "action", "action": "patchType",
                                      "patch": name, "type": "symmetry", "syncFields": True}]))
            continue
        if ut in ("noSlip", "movingWallVelocity", "rotatingWallVelocity", "slip", "partialSlip") or ptype == "wall":
            if ut == "movingWallVelocity" or ut == "rotatingWallVelocity":
                driven = True
            if ut == "fixedValue":
                v = _uniform_vec(ub.get("value"))
                gg = g(name)
                if v is not None and np.linalg.norm(v) > 0:
                    driven = True
                    if gg and abs(v @ np.array(gg["normal"])) > 0.05 * np.linalg.norm(v) and gg["planarity"] > 0.9:
                        add(issue("bc-wall-normal-u", "warning", f"{name}: duvar hızının normal bileşeni var",
                                  f"'{name}' bir duvar ama U={ub.get('value')} yüzeyin normaline {np.degrees(np.arccos(min(1, abs(v @ np.array(gg['normal'])) / np.linalg.norm(v)))):.0f}° açıda; "
                                  "duvardan kütle girer/çıkar. Hareketli duvar için hız yüzeye teğet olmalı.", where(name, "U")))
            if ptype == "wall" and ut in ("zeroGradient", "inletOutlet"):
                add(issue("bc-wall-zerograd-u", "warning", f"{name}: duvarda U '{ut}'",
                          "Viskoz bir duvarda hız genellikle noSlip olmalıdır. zeroGradient duvarı sürtünmesiz ve sızdıran bir sınır yapar.",
                          where(name, "U"), fixes=[{"label": "noSlip yap", "kind": "dict", "file": f"{t0}/U",
                                                     "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "noSlip"}}]}]))
            if ptype == "patch" and ut == "noSlip" and sim != "laminar":
                add(issue("bc-noslip-patch", "info", f"{name}: noSlip ama mesh tipi 'patch'",
                          "Türbülans modelleri duvar mesafesini yalnızca 'wall' tipli yamalardan hesaplar; duvar fonksiyonları da 'wall' ister.",
                          {"stage": "setup", "panel": "boundary", "patch": name},
                          fixes=[{"label": f"'{name}' → wall", "kind": "patchType", "patch": name, "type": "wall"}]))
            if pt in P_DIRICHLET and ptype == "wall":
                add(issue("bc-wall-fixedp", "warning", f"{name}: duvarda basınç sabitlenmiş ({pt})",
                          "Duvarda basınç genellikle zeroGradient (ya da kaldırma kuvvetli çözücülerde fixedFluxPressure) olur. "
                          "Sabit basınçlı duvar fiziksel değildir ve akışı bozar.",
                          where(name, pname), fixes=[{"label": "zeroGradient yap", "kind": "dict", "file": f"{t0}/{pname}",
                                                       "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "fixedFluxPressure" if fam in ("buoy", "boussinesq", "vof") else "zeroGradient"}}]}]))
            # turbulence on walls
            if ptype == "wall" and sim == "RAS":
                kb = _bc((fields.get("k") or {}).get("boundaryField") or {}, name, groups)
                if kb and kb.get("type") == "fixedValue" and (_uniform_scalar(kb.get("value")) or 0) > 0:
                    add(issue("bc-wall-k", "warning", f"{name}: duvarda k = {kb.get('value')}",
                              "Duvarda türbülans kinetik enerjisi sıfırdır: duvar fonksiyonu için kqRWallFunction, düşük-Re için fixedValue 0 kullanın.",
                              where(name, "k"), fixes=[{"label": "kqRWallFunction", "kind": "dict", "file": f"{t0}/k",
                                                         "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "kqRWallFunction", "value": "$internalField"}}]}]))
                ob = _bc((fields.get("omega") or {}).get("boundaryField") or {}, name, groups)
                if ob and ob.get("type") in ("zeroGradient", "fixedValue") and "omega" in fields:
                    add(issue("bc-wall-omega", "warning", f"{name}: duvarda omega '{ob.get('type')}'",
                              "omega duvarda çok büyük değer alır; omegaWallFunction hem düşük hem yüksek y+ için doğru değeri verir.",
                              where(name, "omega"), fixes=[{"label": "omegaWallFunction", "kind": "dict", "file": f"{t0}/omega",
                                                             "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "omegaWallFunction", "value": "$internalField"}}]}]))
                eb = _bc((fields.get("epsilon") or {}).get("boundaryField") or {}, name, groups)
                if eb and eb.get("type") == "zeroGradient" and model in KE_MODELS and model not in LOWRE_MODELS:
                    add(issue("bc-wall-eps", "warning", f"{name}: duvarda epsilon zeroGradient",
                              "Yüksek-Re k-ε modelleri duvarda epsilonWallFunction ister.",
                              where(name, "epsilon"), fixes=[{"label": "epsilonWallFunction", "kind": "dict", "file": f"{t0}/epsilon",
                                                               "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "epsilonWallFunction", "value": "$internalField"}}]}]))
            if ptype == "wall":
                continue
        # ---- open boundaries (ptype patch)
        gg = g(name)
        u_dir = ut in U_INFLOW
        p_dir = pt in P_DIRICHLET
        if p_dir:
            pressure_open = True
        if ut in ("freestreamVelocity",) or pt in ("freestreamPressure", "freestream"):
            pressure_open = True
            driven = True
        if u_dir and p_dir and not is_comp and ut != "pressureInletOutletVelocity" and pname in fields and "U" in fields:
            add(issue("bc-overspec", "warning", f"{name}: hem hız hem basınç sabit",
                      f"'{name}' sınırında U ({ut}) ve {pname} ({pt}) birlikte belirlenmiş. Sıkıştırılamaz akışta bir sınırda ya hız "
                      "ya basınç belirlenir; ikisi birden aşırı tanımlıdır ve süreklilik hatasına/ıraksamaya yol açabilir.",
                      where(name, pname), fixes=[{"label": f"{pname} → zeroGradient (hız girişi)", "kind": "dict", "file": f"{t0}/{pname}",
                                                    "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "fixedFluxPressure" if fam in ("buoy", "boussinesq", "vof") else "zeroGradient"}}]}]))
        if ut in U_NEUMANN and pt in P_NEUMANN and "U" in fields and pname in fields and fam not in ("buoy", "boussinesq", "vof"):
            add(issue("bc-underspec", "warning", f"{name}: ne hız ne basınç belirli",
                      f"'{name}' sınırında U '{ut}' ve {pname} '{pt}': ikisi de gradyan koşulu. Bu sınırdan geçen akış belirsizdir; "
                      "çıkış ise basıncı sabitleyin (fixedValue), giriş ise hızı verin. Duvar ise mesh tipini 'wall' ve U'yu noSlip yapın.",
                      where(name, pname), fixes=[{"label": f"{pname} fixedValue 0 (basınç çıkışı)", "kind": "dict", "file": f"{t0}/{pname}",
                                                    "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "fixedValue", "value": "uniform 0" if fam not in ("comp",) else "uniform 1e5"}}]}]))
        # velocity direction & flux
        if gg and ub:
            n = np.array(gg["normal"])
            A = gg["area"]
            q = None
            if ut in ("fixedValue", "uniformFixedValue"):
                v = _uniform_vec(ub.get("value") if ut == "fixedValue" else ub.get("uniformValue", ub.get("value")))
                if v is not None:
                    sp = float(np.linalg.norm(v))
                    if sp > 0:
                        driven = True
                        vn = float(v @ n)
                        q = -float(v @ np.array(gg["Sf"]))        # positive = inflow
                        if gg["planarity"] > 0.8:
                            if vn > 0.2 * sp and re.search(r"in(let|flow)|giris", name, re.I):
                                add(issue("bc-inlet-outward", "warning", f"{name}: giriş hızı alanın dışına bakıyor",
                                          f"U = {ub.get('value')} ama '{name}' yamasının dış normali ≈ ({' '.join(f'{x:.2g}' for x in n)}). "
                                          "Bu sınırdan akış girmez, çıkar. Hız vektörünün işaretini kontrol edin.",
                                          where(name, "U", {"location": gg["centre"]}),
                                          fixes=[{"label": f"Yönü çevir: uniform ({' '.join(T.fmt(-x) for x in v)})", "kind": "dict", "file": f"{t0}/U",
                                                  "ops": [{"op": "set", "path": ["boundaryField", name, "value"], "value": f"uniform ({' '.join(T.fmt(-x) for x in v)})"}]}]))
                            elif abs(vn) < 0.1 * sp:
                                add(issue("bc-u-tangent", "info", f"{name}: hız yüzeye neredeyse teğet",
                                          f"U = {ub.get('value')} '{name}' yüzeyine paralel; bu sınırdan neredeyse hiç debi geçmez.",
                                          where(name, "U")))
                            elif vn < 0:
                                inflow_speeds.append(sp)
                                cur_speed = sp
                    elif re.search(r"in(let|flow)|giris", name, re.I) and not p_dir:
                        add(issue("bc-inlet-zero", "warning", f"{name}: giriş hızı sıfır",
                                  "Giriş olarak adlandırılmış yamada hız (0 0 0). Akış başka bir yerden sürülmüyorsa çözüm durgun kalır.",
                                  where(name, "U")))
            elif ut == "surfaceNormalFixedValue":
                rv = _uniform_scalar(ub.get("refValue"))
                if rv is not None:
                    q = -rv * A
                    driven = driven or rv != 0
                    if rv > 0 and re.search(r"in(let|flow)|giris", name, re.I):
                        add(issue("bc-snfv-sign", "warning", f"{name}: surfaceNormalFixedValue pozitif (dışarı akış)",
                                  "surfaceNormalFixedValue yüzey normali (dışa doğru) yönündedir; giriş için refValue negatif olmalı.",
                                  where(name, "U"), fixes=[{"label": f"refValue uniform {T.fmt(-rv)}", "kind": "dict", "file": f"{t0}/U",
                                                             "ops": [{"op": "set", "path": ["boundaryField", name, "refValue"], "value": f"uniform {T.fmt(-rv)}"}]}]))
            elif ut == "flowRateInletVelocity":
                vf = ub.get("volumetricFlowRate")
                mf = ub.get("massFlowRate")
                try:
                    if isinstance(vf, str):
                        q = float(vf.split()[-1].rstrip(";")) if not vf.strip().startswith(("table", "csv", "sine", "square", "coded", "polynomial")) else None
                    elif isinstance(mf, str):
                        q = float(mf.split()[-1]) / T.fnum(ub.get("rhoInlet", "1"), 1)
                except ValueError:
                    q = None
                driven = True
                if q:
                    cur_speed = abs(q) / max(A, 1e-30)
                    inflow_speeds.append(cur_speed)
            if q is not None:
                flux_in += q
                flux_abs += abs(q)
                flux_parts.append((name, q))
        # turbulence plausibility at inflow boundaries
        if u_dir and sim == "RAS" and cur_speed:
            sp = cur_speed
            kb = _bc((fields.get("k") or {}).get("boundaryField") or {}, name, groups)
            kv = _uniform_scalar((kb or {}).get("value")) if kb and kb.get("type") in ("fixedValue",) else None
            if kv is not None and kv > 0 and sp > 0:
                I = math.sqrt(2 * kv / 3) / sp
                good = T.turbulence_values(sp, 0.05, (gg or {}).get("area", 1e-4) ** 0.5 * 0.07 if gg else 0.01, nu or 1.5e-5)
                if I > 0.4 or I < 1e-4:
                    add(issue("bc-k-intensity", "warning", f"{name}: türbülans yoğunluğu ≈ %{I * 100:.3g}",
                              f"k = {kv:g} ve |U| ≈ {sp:.3g} m/s → I = √(2k/3)/|U| ≈ %{I * 100:.3g}. Tipik değerler %1–10 aralığındadır.",
                              where(name, "k"), fixes=[{"label": f"k = {T.fmt(good['k'])} (I=%5)", "kind": "dict", "file": f"{t0}/k",
                                                         "ops": [{"op": "set", "path": ["boundaryField", name, "value"], "value": f"uniform {T.fmt(good['k'])}"}]}]))
                for tf, val_of in (("omega", lambda w: kv / w), ("epsilon", lambda e: 0.09 * kv * kv / e)):
                    tb = _bc((fields.get(tf) or {}).get("boundaryField") or {}, name, groups)
                    tv = _uniform_scalar((tb or {}).get("value")) if tb and tb.get("type") == "fixedValue" else None
                    if tv and tv > 0 and nu:
                        ratio = val_of(tv) / nu
                        if ratio > 1e5 or ratio < 1e-2:
                            add(issue(f"bc-{tf}-ratio", "warning", f"{name}: νt/ν ≈ {ratio:.3g} ({tf})",
                                      f"Girişteki {tf} = {tv:g} ile türbülans viskozite oranı νt/ν ≈ {ratio:.3g}. Tipik aralık 1–100 "
                                      "(dış akışta 1–10). Çok büyük değer akışı aşırı sönümler; çok küçük değer türbülansı yok eder.",
                                      where(name, tf), fixes=[{"label": f"{tf} = {T.fmt(good[tf])}", "kind": "dict", "file": f"{t0}/{tf}",
                                                                "ops": [{"op": "set", "path": ["boundaryField", name, "value"], "value": f"uniform {T.fmt(good[tf])}"}]}]))
        # outlets: turbulence fixedValue, backflow
        if p_dir and not u_dir:
            for tf in ("k", "omega", "epsilon", "nuTilda"):
                tb = _bc((fields.get(tf) or {}).get("boundaryField") or {}, name, groups)
                if tb and tb.get("type") == "fixedValue":
                    add(issue("bc-outlet-turb-fixed", "info", f"{name}: çıkışta {tf} fixedValue",
                              f"Basınç çıkışında {tf} genellikle zeroGradient ya da inletOutlet olur; sabit değer çıkışta yapay sınır tabakası oluşturur.",
                              where(name, tf), fixes=[{"label": "inletOutlet", "kind": "dict", "file": f"{t0}/{tf}",
                                                        "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "inletOutlet", "inletValue": "$internalField", "value": "$internalField"}}]}]))
            if ut == "fixedValue" and not is_comp:
                add(issue("bc-outlet-fixed-u", "info", f"{name}: basınç sabit sınırda U da sabit", "Basınç çıkışında hız genellikle zeroGradient/inletOutlet olur.",
                          where(name, "U")))

    # ---- global mass balance
    if fam in ("inc", "ico", "boussinesq") and flux_abs > 0 and not pressure_open:
        if abs(flux_in) > 1e-3 * flux_abs:
            parts = ", ".join(f"{n}: {q:+.3g}" for n, q in flux_parts)
            add(issue("bc-mass-imbalance", "warning", f"Debi dengesizliği: net {flux_in:+.3g} m³/s ve basınç sınırı yok",
                      f"Tüm açık sınırlarda hız belirlenmiş ama giren ve çıkan debi eşit değil ({parts}). Sıkıştırılamaz akışta "
                      "süreklilik sağlanamaz; basınç denklemi yakınsamaz. Bir sınırı basınç çıkışı yapın (p fixedValue, U zeroGradient/inletOutlet).",
                      {"stage": "setup", "panel": "boundary"}))
    if fam in ("inc", "ico", "comp") and "U" in fields and not driven and not pressure_open and not any(
            (x.get("type") in ("totalPressure", "fixedValue")) for x in P.values() if isinstance(x, dict)):
        add(issue("bc-not-driven", "info", "Akışı süren bir sınır görünmüyor",
                  "Hiçbir sınırda sıfırdan farklı hız, debi, basınç farkı ya da hareketli duvar yok. fvOptions/MRF ile sürülmüyorsa çözüm durgun kalır.",
                  {"stage": "setup", "panel": "boundary"}))

    # ---- 2D consistency
    empties = [b for b in patches if b["type"] == "empty"]
    if empties:
        ne = sum(b["nFaces"] for b in empties)
        if ne and ne != 2 * mesh.nCells:
            add(issue("bc-empty-3d", "warning", "empty yamaları 2B mesh ile tutarsız",
                      f"empty yamalarında {ne} yüz var; tek hücre kalınlığındaki 2B bir mesh'te bu sayı 2 × hücre sayısı = {2 * mesh.nCells} olmalı. "
                      "Mesh ilgili yönde birden fazla hücre içeriyor olabilir ya da empty yanlış yamaya atanmış.",
                      {"stage": "setup", "panel": "boundary"}))
    # ---- cyclic pairs
    byname = {b["name"]: b for b in patches}
    for b in patches:
        if b["type"] == "cyclic" and b.get("neighbourPatch"):
            nb = byname.get(fd.unquote(b["neighbourPatch"]))
            if nb is None:
                add(issue("bc-cyclic-nb", "warning", f"{b['name']}: komşu yama '{b['neighbourPatch']}' yok", "cyclic yamanın eşi mesh'te bulunamadı.",
                          {"stage": "setup", "panel": "boundary", "patch": b["name"]}))
            elif nb["nFaces"] != b["nFaces"]:
                add(issue("bc-cyclic-n", "warning", f"{b['name']} ↔ {nb['name']}: yüz sayıları farklı ({b['nFaces']} / {nb['nFaces']})",
                          "cyclic eşlerin yüz sayısı aynı olmalı; farklı ise cyclicAMI kullanın.", {"stage": "setup", "panel": "boundary", "patch": b["name"]}))

    # ---- wall treatment vs y+
    if sim == "RAS" and nu and any(b["type"] == "wall" for b in patches):
        nut = (fields.get("nut") or {}).get("boundaryField") or {}
        Uref = max(inflow_speeds) if inflow_speeds else None
        try:
            est = {e["patch"]: e for e in MO.estimate_yplus(mesh, Uref, nu)} if Uref else {}
        except Exception:  # noqa
            est = {}
        for b in patches:
            if b["type"] != "wall":
                continue
            name = b["name"]
            nb = _bc(nut, name, b.get("inGroups", []))
            nt = (nb or {}).get("type", "")
            meas = (measured_yplus or {}).get(name)
            ypl = meas["avg"] if meas else (est.get(name) or {}).get("yPlusMean")
            if ypl is None:
                continue
            src = "ölçülen" if meas else "tahmini (düz levha korelasyonu, U≈%.3g m/s)" % Uref
            hcur = (est.get(name) or {}).get("hMean")
            if (nt in HIGH_RE_WF or model in KE_MODELS and model not in LOWRE_MODELS) and ypl < 11:
                add(issue("bc-yplus-wf-low", "warning", f"{name}: y+ ≈ {ypl:.2g} — log-law duvar fonksiyonu için çok düşük",
                          f"{src} ortalama y+ ≈ {ypl:.3g}. '{nt or model}' logaritmik bölgeyi (y+ ≳ 30) varsayar; y+ < 11'de duvar kayma gerilmesi "
                          "hatalı hesaplanır. nutUSpaldingWallFunction tüm y+ aralığında geçerlidir; ya da ilk hücreyi büyütün.",
                          where(name, "nut"), fixes=[{"label": "nutUSpaldingWallFunction", "kind": "dict", "file": f"{t0}/nut",
                                                       "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "nutUSpaldingWallFunction", "value": "$internalField"}}]},
                                                      {"label": "BL / y+ tasarımcısını aç", "kind": "navigate", "panel": "mesh", "focus": "snappy:layers"}]))
            elif (nt in LOW_RE_NUT or (nt in ("fixedValue", "calculated") and model not in KE_MODELS)) and ypl > 5:
                fixes = [{"label": "nutUSpaldingWallFunction (y+ bağımsız)", "kind": "dict", "file": f"{t0}/nut",
                          "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "nutUSpaldingWallFunction", "value": "$internalField"}}]},
                         {"label": "BL / y+ tasarımcısını aç", "kind": "navigate", "panel": "mesh", "focus": "snappy:layers"}]
                add(issue("bc-yplus-lowre-high", "warning", f"{name}: y+ ≈ {ypl:.2g} — düşük-Re duvar yaklaşımı için çok yüksek",
                          f"{src} ortalama y+ ≈ {ypl:.3g}. '{nt}' ile viskoz alt tabaka çözülür; bunun için y+ ≈ 1 (en fazla ~5) gerekir."
                          + (f" İlk hücre ≈ {hcur:.3g} m; y+=1 için ≈ {hcur / ypl:.3g} m olmalı." if hcur else ""),
                          where(name, "nut"), fixes=fixes))
            elif nt in HIGH_RE_WF and ypl > 500:
                add(issue("bc-yplus-high", "warning", f"{name}: y+ ≈ {ypl:.3g} — çok yüksek",
                          f"{src} y+ ≈ {ypl:.3g}; duvar fonksiyonları y+ ≲ 300 için geçerlidir. Duvar yakınını inceltin.",
                          where(name, "nut"), fixes=[{"label": "BL / y+ tasarımcısını aç", "kind": "navigate", "panel": "mesh", "focus": "snappy:layers"}]))
            elif 5 < ypl < 30 and nt in HIGH_RE_WF:
                add(issue("bc-yplus-buffer", "info", f"{name}: y+ ≈ {ypl:.2g} tampon bölgede",
                          "y+ 5–30 tampon bölgesi duvar modellemesi için en belirsiz aralıktır. nutUSpaldingWallFunction burada en güvenilir seçimdir.",
                          where(name, "nut"), fixes=[{"label": "nutUSpaldingWallFunction", "kind": "dict", "file": f"{t0}/nut",
                                                       "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": "nutUSpaldingWallFunction", "value": "$internalField"}}]}]))
    _abs_checks(out, fam, fields, patches, t0, where)
    return out


# value keys that carry the level of a fixed absolute pressure, per BC type
_P_VALUE_KEYS = {"fixedValue": "value", "totalPressure": "p0", "prghPressure": "p", "prghTotalPressure": "p0",
                 "freestreamPressure": "freestreamValue", "uniformFixedValue": None, "fixedMean": "meanValue"}


def _abs_checks(out, fam, fields, patches, t0, where):
    """Compressible / buoyant solvers use absolute pressure [Pa] and temperature [K]: a fixed p of ~0 Pa (typically the
    kinematic default of the role panel) or T <= 0 K makes the thermo package crash at the first step."""
    if fam not in ("comp", "buoy"):
        return
    for fname in ("p", "p_rgh"):
        bf = (fields.get(fname) or {}).get("boundaryField") or {}
        if not isinstance(bf, dict):
            continue
        for b in patches:
            bc = _bc(bf, b["name"], b.get("inGroups", []))
            if not bc:
                continue
            key = _P_VALUE_KEYS.get(bc.get("type"))
            if key is None:
                continue
            v = _uniform_scalar(bc.get(key))
            if v is None or v >= 1e4:
                continue
            out.append(issue("bc-abs-pressure", "warning", f"{b['name']}: {fname} = {v:g} Pa — mutlak basınç olmalı",
                             f"{fname} sıkıştırılabilir/ısı transferi çözücülerinde mutlak basınçtır (atmosfer ≈ 100000 Pa). "
                             f"'{b['name']}' sınırında {bc.get('type')} {v:g} Pa verilmiş; termo paketi negatif/sıfır yoğunlukla ilk adımda çöker. "
                             "Kinematik basınç (m²/s²) yalnızca sıkıştırılamaz çözücülerde kullanılır.",
                             where(b["name"], fname),
                             fixes=[{"label": "100000 Pa yap", "kind": "dict", "file": f"{t0}/{fname}",
                                     "ops": [{"op": "set", "path": ["boundaryField", b["name"], key], "value": "uniform 100000"}]}]))
    bf = (fields.get("T") or {}).get("boundaryField") or {}
    if isinstance(bf, dict):
        for b in patches:
            bc = _bc(bf, b["name"], b.get("inGroups", []))
            if not bc or bc.get("type") not in ("fixedValue", "inletOutlet", "uniformFixedValue"):
                continue
            v = _uniform_scalar(bc.get("inletValue") if bc.get("type") == "inletOutlet" else bc.get("value"))
            if v is not None and v <= 0:
                out.append(issue("bc-temperature", "warning", f"{b['name']}: T = {v:g} K — geçersiz",
                                 "Sıcaklık Kelvin cinsindendir ve pozitif olmalıdır (ör. 300 K). °C girilmiş olabilir.",
                                 where(b["name"], "T"),
                                 fixes=[{"label": "300 K yap", "kind": "dict", "file": f"{t0}/T",
                                         "ops": [{"op": "set", "path": ["boundaryField", b["name"], "inletValue" if bc.get("type") == "inletOutlet" else "value"],
                                                  "value": "uniform 300"}]}]))
