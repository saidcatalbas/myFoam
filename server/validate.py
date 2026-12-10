"""Pre-flight case validator: finds setup problems BEFORE running and points to
exactly where they are (file / dictionary path / patch / field)."""

from __future__ import annotations

import difflib
import json
import math
import os
import re

import numpy as np

import catalog as C
import foamdict as fd
import polymesh as pm
import templates as T
from diagnose import issue, guess_scheme

PRESSURE_FIXING = {"fixedValue", "totalPressure", "prghPressure", "prghTotalPressure", "fixedMean", "fixedMeanOutletInlet",
                   "freestreamPressure", "uniformFixedValue", "timeVaryingTotalPressure", "fanPressure", "waveTransmissive",
                   "advective", "prghTotalHydrostaticPressure", "outletMappedUniformInlet", "plenumPressure",
                   "codedFixedValue", "exprFixedValue", "mixed", "totalPressureCorrector", "syringePressure"}
WALL_FUNCS = re.compile(r"WallFunction$")


def _load(case, rel):
    p = os.path.join(case, rel)
    if not (os.path.exists(p) or os.path.exists(p + ".gz")):
        return None
    try:
        return fd.load(p if os.path.exists(p) else p + ".gz")
    except Exception:  # noqa
        return None


def _j(doc):
    return doc.to_json() if doc else {}


def validate(case, mesh_cache):
    out = []
    add = out.append
    cd = _load(case, "system/controlDict")
    if cd is None:
        add(issue("no-controldict", "error", "system/controlDict yok", "Her OpenFOAM vakası system/controlDict gerektirir.",
                  {"stage": "setup", "panel": "control", "file": "system/controlDict"},
                  fixes=[{"label": "Çözücü şablonu uygula", "kind": "navigate", "panel": "physics"}]))
        return out
    for d in (cd,):
        if d.errors:
            for e in d.errors[:3]:
                add(issue("syntax-cd", "error", "controlDict sözdizimi hatası", e["message"],
                          {"stage": "setup", "panel": "files", "file": "system/controlDict", "line": e["line"]}))
    app = cd.get_text(["application"], "")
    s = C.SOLVERS.get(app, {})
    fam = s.get("family", "other")
    steady = s.get("steady")
    if fam == "cht":
        import cht   # multi-region: fields, BCs and numerics live per region
        # the mesh dictionaries are shared with the single-region flow: a seed point outside the background box or a
        # missing surface file stops snappyHexMesh here too
        return (out + validate_snappy(case, _load(case, "system/snappyHexMeshDict"), _load(case, "system/blockMeshDict"), mesh_cache)
                + cht.validate(case))

    # ---- syntax of main dicts
    docs = {}
    for rel in ("system/fvSchemes", "system/fvSolution", "constant/turbulenceProperties", "constant/transportProperties",
                "constant/thermophysicalProperties", "system/blockMeshDict", "system/snappyHexMeshDict",
                "system/decomposeParDict", "system/setFieldsDict"):
        d = _load(case, rel)
        docs[rel] = d
        if d is not None and d.errors:
            for e in d.errors[:2]:
                add(issue("syntax", "error", f"Sözdizimi hatası: {rel}", e["message"],
                          {"stage": "setup", "panel": "files", "file": rel, "line": e["line"]}))
    for rel in ("system/fvSchemes", "system/fvSolution"):
        if docs[rel] is None:
            add(issue("missing-" + rel, "error", f"{rel} yok", f"{rel} dosyası olmadan çözücü çalışmaz.",
                      {"stage": "setup", "file": rel, "panel": "schemes" if "Schemes" in rel else "solution"},
                      fixes=[{"label": "Şablondan oluştur", "kind": "action", "action": "regenerate", "what": rel}]))

    # ---- mesh
    mesh = None
    try:
        mesh = mesh_cache.mesh(case)
    except FileNotFoundError:
        add(issue("no-mesh", "error", "Mesh yok", "constant/polyMesh bulunamadı. Mesh panelinden blockMesh/snappyHexMesh çalıştırın ya da mesh içe aktarın.",
                  {"stage": "mesh", "panel": "mesh"}, fixes=[{"label": "blockMesh çalıştır", "kind": "run", "steps": [{"app": "blockMesh"}]}]))
    except Exception as e:  # noqa
        add(issue("bad-mesh", "error", "Mesh okunamadı", str(e), {"stage": "mesh", "panel": "mesh"}))

    # ---- turbulence
    tp = _j(docs["constant/turbulenceProperties"])
    sim = fd.unquote(tp.get("simulationType", "laminar")) if tp else "laminar"
    model = None
    if sim == "RAS":
        model = (tp.get("RAS") or {}).get("RASModel") or (tp.get("RAS") or {}).get("model")
        if model and model not in C.RAS_MODELS:
            add(issue("unknown-ras", "warning", f"Tanınmayan RAS modeli: {model}", "Model adı katalogda yok (yazım hatası olabilir).",
                      {"stage": "setup", "panel": "physics", "file": "constant/turbulenceProperties", "path": ["RAS", "RASModel"]}))
    elif sim == "LES":
        model = (tp.get("LES") or {}).get("LESModel") or (tp.get("LES") or {}).get("model")
    needed_turb = T.turb_fields(sim, model) if (s.get("turb") or fam == "other") and sim != "laminar" else []
    needed_turb = [f for f in needed_turb if f not in ("R", "flm", "fmm")]

    # ---- initial fields
    t0 = "0" if os.path.isdir(os.path.join(case, "0")) else None
    if t0 is None:
        if os.path.isdir(os.path.join(case, "0.orig")):
            add(issue("no-0", "error", "0 klasörü yok (0.orig var)", "Başlangıç alanları 0.orig içinde. Çalıştırmadan önce 0 klasörüne kopyalanmalı.",
                      {"stage": "setup", "panel": "initial"}, fixes=[{"label": "0.orig → 0 kopyala", "kind": "action", "action": "restore0"}]))
            t0 = "0.orig"
        else:
            times = pm.time_dirs(case)
            if times:
                t0 = times[0]
            else:
                add(issue("no-0", "error", "Başlangıç alanları yok", "0 klasörü bulunamadı.", {"stage": "setup", "panel": "physics"},
                          fixes=[{"label": "Çözücü şablonunu uygula", "kind": "navigate", "panel": "physics"}]))
    required = T.solver_fields(app, sim, model) if s else []
    present = {}
    if t0:
        for f in pm.field_names(case, t0):
            present[f["name"]] = f["class"]
        for f in required:
            if f not in present:
                add(issue(f"missing-field-{f}", "error", f"Başlangıç alanı eksik: {f}",
                          f"{app} ({sim}{' ' + model if model else ''}) '{f}' alanını gerektiriyor ama {t0}/{f} yok.",
                          {"stage": "setup", "panel": "boundary", "field": f, "file": f"{t0}/{f}"},
                          fixes=[{"label": f"'{f}' alanını oluştur", "kind": "action", "action": "createField", "field": f}]))

    # ---- boundary conditions vs mesh patches
    pressure_fixed = False
    inlet_speed = None
    if mesh is not None and t0:
        patches = [b for b in mesh.boundary if b["type"] != "processor"]
        for fname, cls in present.items():
            doc = _load(case, f"{t0}/{fname}")
            if doc is None:
                continue
            if doc.errors:
                add(issue("syntax-field", "error", f"Sözdizimi hatası: {t0}/{fname}", doc.errors[0]["message"],
                          {"stage": "setup", "panel": "files", "file": f"{t0}/{fname}", "line": doc.errors[0]["line"]}))
                continue
            bf = doc.get(["boundaryField"]) or {}
            if not isinstance(bf, dict):
                continue
            internal = doc.value_head(["internalField"]) or ""
            if internal and not internal.strip().startswith("uniform") and not internal.strip().startswith("$") \
                    and any(isinstance(v, dict) and "$internalField" in v.values() for v in bf.values()):
                add(issue("internalfield-macro", "error", f"{fname}: liste iç alan + '$internalField' makrosu",
                          f"{t0}/{fname} iç alanı nonuniform (liste) ve bazı sınır koşulları 'value $internalField;' kullanıyor. "
                          "OpenFOAM v2606 bunu okurken 'compound has already been transferred' hatası verir (decomposePar/çözücü çöker).",
                          {"stage": "setup", "panel": "boundary", "field": fname, "file": f"{t0}/{fname}"},
                          fixes=[{"label": "Makroları somut değere çevir", "kind": "action", "action": "fixInternalMacros", "file": f"{t0}/{fname}"}]))
            dims = doc.get_text(["dimensions"], "")
            _check_dims(fname, dims, fam, add, t0)
            for b in patches:
                name = b["name"]
                entry = bf.get(name)
                if entry is None:
                    for k, v in bf.items():
                        if fd.key_matches(k, name) or k in b.get("inGroups", []) or (k.startswith('"') and name in k):
                            entry = v
                if entry is None:
                    role = T.guess_role(name, b["type"]) or ("wall" if b["type"] == "wall" else "outflow")
                    constraint = b["type"] in C.CONSTRAINT_TYPES
                    bc = T.bc_for_role(role, fname, fam, None, sim, model) if not constraint else {"type": b["type"]}
                    add(issue("missing-patch-bc", "info" if constraint else "error", f"{fname}: '{name}' için sınır koşulu yok",
                              f"Mesh'teki '{name}' ({b['type']}) yaması {t0}/{fname} içinde tanımlı değil."
                              + (" Kısıt tipli yamalar için OpenFOAM v2606 koşulu otomatik oluşturur; yine de açıkça yazmak önerilir." if constraint else ""),
                              {"stage": "setup", "panel": "boundary", "patch": name, "field": fname, "file": f"{t0}/{fname}",
                               "path": ["boundaryField", name], "focus": f"bc:{name}:{fname}"},
                              fixes=[{"label": f"{bc['type']} ekle", "kind": "dict", "file": f"{t0}/{fname}",
                                      "ops": [{"op": "set", "path": ["boundaryField", name], "value": bc}]}]))
                    continue
                if not isinstance(entry, dict):
                    continue
                typ = entry.get("type", "")
                ptype = b["type"]
                where = {"stage": "setup", "panel": "boundary", "patch": name, "field": fname, "file": f"{t0}/{fname}",
                         "path": ["boundaryField", name, "type"], "focus": f"bc:{name}:{fname}", "line": doc.line_of(["boundaryField", name])}
                known = known_bc_types()
                if typ and known and typ not in known and typ not in C.BC_TYPES and not typ.startswith("$") \
                        and typ not in _extra_known(case):
                    near = difflib.get_close_matches(typ, sorted(known | set(C.BC_TYPES)), 3, 0.6)
                    add(issue("unknown-bc", "warning", f"{fname}/{name}: tanınmayan tip '{typ}'",
                              f"'{typ}' bilinen sınır koşulu tipleri arasında yok; yazım hatası olabilir." +
                              (f" Bunu mu demek istediniz: {', '.join(near)}?" if near else ""), where,
                              fixes=[{"label": f"'{n}' yap", "kind": "dict", "file": f"{t0}/{fname}",
                                      "ops": [{"op": "set", "path": ["boundaryField", name, "type"], "value": n}]} for n in near[:2]]))
                # constraint consistency
                if ptype in ("empty", "wedge", "symmetryPlane", "symmetry", "cyclic", "cyclicAMI") and typ != ptype \
                        and not (ptype == "symmetry" and typ == "symmetryPlane"):
                    add(issue("constraint", "error", f"{fname}/{name}: '{typ}' ≠ yama tipi '{ptype}'",
                              f"'{name}' yamasının mesh tipi '{ptype}'; bu kısıt tipinde tüm alanlar '{ptype}' sınır koşulu kullanmalı.",
                              where, fixes=[{"label": f"'{ptype}' yap", "kind": "dict", "file": f"{t0}/{fname}",
                                             "ops": [{"op": "set", "path": ["boundaryField", name], "value": {"type": ptype}}]}]))
                    continue
                if typ in ("empty", "wedge", "symmetryPlane", "cyclic", "cyclicAMI") and ptype != typ and ptype not in ("symmetry",):
                    add(issue("constraint2", "error", f"{fname}/{name}: '{typ}' koşulu ama yama tipi '{ptype}'",
                              f"'{typ}' koşulu yalnızca mesh tipi '{typ}' olan yamada kullanılabilir.",
                              where, fixes=[{"label": f"Mesh yamasını '{typ}' yap", "kind": "patchType", "patch": name, "type": typ}]))
                if WALL_FUNCS.search(typ or "") and ptype != "wall" and not typ.startswith("alphat") and "alphat" not in typ:
                    add(issue("wf-nonwall", "error", f"{fname}/{name}: duvar fonksiyonu 'wall' olmayan yamada",
                              f"'{typ}' yalnızca mesh tipi 'wall' olan yamalarda çalışır; '{name}' tipi '{ptype}'.",
                              where, fixes=[{"label": f"'{name}' yamasını wall yap", "kind": "patchType", "patch": name, "type": "wall"}]))
                if typ in ("fixedValue", "inletOutlet", "calculated", "movingWallVelocity") and "value" not in entry \
                        and "inletValue" not in entry and typ != "calculated":
                    if typ == "fixedValue":
                        add(issue("bc-novalue", "error", f"{fname}/{name}: fixedValue için 'value' yok",
                                  "fixedValue koşulu bir 'value' girdisi ister.", where,
                                  fixes=[{"label": "value $internalField ekle", "kind": "dict", "file": f"{t0}/{fname}",
                                          "ops": [{"op": "set", "path": ["boundaryField", name, "value"], "value": "$internalField"}]}]))
                if typ == "inletOutlet" and "inletValue" not in entry:
                    add(issue("bc-noinletvalue", "error", f"{fname}/{name}: inletOutlet için 'inletValue' yok",
                              "inletOutlet geri akış değeri (inletValue) ister.", where,
                              fixes=[{"label": "inletValue $internalField ekle", "kind": "dict", "file": f"{t0}/{fname}",
                                      "ops": [{"op": "set", "path": ["boundaryField", name, "inletValue"], "value": "$internalField"}]}]))
                if fname in ("p", "p_rgh") and typ in PRESSURE_FIXING:
                    if not (fname == "p" and fam in ("buoy", "boussinesq", "vof")):
                        pressure_fixed = True
                if fname == "U" and typ in ("fixedValue", "movingWallVelocity", "uniformFixedValue") and isinstance(entry.get("value"), str):
                    v = T.parse_vec(entry["value"])
                    sp = math.sqrt(sum(x * x for x in v))
                    if sp > 0:
                        inlet_speed = max(inlet_speed or 0, sp)
                if fname == "U" and typ in ("flowRateInletVelocity", "surfaceNormalFixedValue", "freestreamVelocity"):
                    inlet_speed = inlet_speed or 1.0
                    if typ == "freestreamVelocity":
                        v = T.parse_vec(entry.get("freestreamValue", "(0 0 0)"))
                        inlet_speed = max(inlet_speed, math.sqrt(sum(x * x for x in v)))
                # zero turbulence at inlets
                if fname in ("k", "epsilon", "omega") and typ == "fixedValue":
                    val = T.fnum(entry.get("value", "1"), 1)
                    if val <= 0:
                        add(issue("turb-zero", "error", f"{fname}/{name}: giriş değeri sıfır",
                                  f"{fname}=0 türbülans modelinde sıfıra bölmeye yol açar (çökme).", where,
                                  fixes=[{"label": "Türbülans hesaplayıcıyı aç", "kind": "navigate", "panel": "initial"}]))
            # extra entries for nonexistent patches
            names = {b["name"] for b in patches}
            for k in bf:
                if not k.startswith('"') and not k.startswith("#") and not k.startswith("$") and k not in names \
                        and not any(k in b.get("inGroups", []) for b in patches):
                    add(issue("stale-bc", "info", f"{fname}: mesh'te olmayan yama '{k}'",
                              f"'{k}' için sınır koşulu tanımlı ama mesh'te böyle bir yama yok (eski isim olabilir). Zararsızdır.",
                              {"stage": "setup", "panel": "boundary", "field": fname, "file": f"{t0}/{fname}", "path": ["boundaryField", k]},
                              fixes=[{"label": "Kaldır", "kind": "dict", "file": f"{t0}/{fname}",
                                      "ops": [{"op": "delete", "path": ["boundaryField", k]}]}]))
            # internal field sanity for turbulence
            if fname in ("k", "epsilon", "omega", "nuTilda") and fname in needed_turb + ["nuTilda"]:
                v = doc.get_text(["internalField"], "")
                if v.startswith("uniform") and T.fnum(v, 1) <= 0 and fname != "nuTilda":
                    add(issue("turb-internal-zero", "error", f"{fname}: başlangıç değeri sıfır",
                              f"{fname} iç alanı 0. Türbülans modeli sıfıra bölme hatasıyla çöker.",
                              {"stage": "setup", "panel": "initial", "field": fname, "file": f"{t0}/{fname}", "path": ["internalField"]},
                              fixes=[{"label": "Türbülans hesaplayıcıyla doldur", "kind": "navigate", "panel": "initial"}]))

        # wall patches present? (wall distance)
        if needed_turb and not any(b["type"] == "wall" for b in patches):
            add(issue("no-walls", "info", "Hiç 'wall' tipli yama yok",
                      "Türbülans modeli duvar mesafesi kullanır; duvar olması gereken yamaların mesh tipi 'wall' olmalı.",
                      {"stage": "setup", "panel": "boundary"}))

    # ---- pressure reference
    sol = _j(docs["system/fvSolution"])
    algo = s.get("algo")
    if mesh is not None and algo in ("SIMPLE", "PIMPLE", "PISO") and fam not in ("laplacian", "scalar", "potential", "solid") \
            and not pressure_fixed and present:
        ad = sol.get(algo) or {}
        if not any(k in ad for k in ("pRefCell", "pRefPoint")):
            add(issue("pref", "error", "Basınç referansı yok",
                      "Hiçbir sınırda basınç sabitlenmemiş (kapalı alan). fvSolution → " + algo + " içinde pRefCell/pRefValue gerekli.",
                      {"stage": "setup", "panel": "solution", "file": "system/fvSolution", "path": [algo], "focus": f"solution:{algo}/pRefCell"},
                      fixes=[{"label": "pRefCell 0; pRefValue ekle", "kind": "dict", "file": "system/fvSolution",
                              "ops": [{"op": "set", "path": [algo, "pRefCell"], "value": "0"},
                                      {"op": "set", "path": [algo, "pRefValue"], "value": "100000" if fam in ("comp", "buoy") else "0"}]}]))

    # ---- schemes
    sch = _j(docs["system/fvSchemes"])
    if sch:
        ddt = (sch.get("ddtSchemes") or {}).get("default", "")
        if s:
            if steady and ddt and "steadyState" not in ddt and "localEuler" not in ddt:
                add(issue("ddt-steady", "warning", "Kararlı çözücüde zaman şeması",
                          f"{app} kararlı bir çözücü; ddtSchemes default 'steadyState' olmalı (şu an '{ddt}').",
                          {"stage": "setup", "panel": "schemes", "file": "system/fvSchemes", "path": ["ddtSchemes", "default"], "focus": "ddtSchemes:default"},
                          fixes=[{"label": "steadyState yap", "kind": "dict", "file": "system/fvSchemes",
                                  "ops": [{"op": "set", "path": ["ddtSchemes", "default"], "value": "steadyState"}]}]))
            if steady is False and "steadyState" in ddt:
                add(issue("ddt-transient", "error", "Geçici çözücüde steadyState",
                          f"{app} geçici (transient) bir çözücü; ddtSchemes 'Euler' veya 'backward' olmalı.",
                          {"stage": "setup", "panel": "schemes", "file": "system/fvSchemes", "path": ["ddtSchemes", "default"], "focus": "ddtSchemes:default"},
                          fixes=[{"label": "Euler yap", "kind": "dict", "file": "system/fvSchemes",
                                  "ops": [{"op": "set", "path": ["ddtSchemes", "default"], "value": "Euler"}]}]))
        div = sch.get("divSchemes") or {}
        if isinstance(div, dict) and div.get("default", "none") == "none" and s.get("template", True) is not False and s:
            ref = T.fv_schemes(app, sim, model or "kEpsilon")["divSchemes"]
            for term in ref:
                if term in ("default", "turbulence", "energy"):
                    continue
                if term in ("div(phi,e)", "div(phi,h)", "div(phi,Ekp)", "div(phid,p)", "div(phiv,p)", "div((phi|interpolate(rho)),p)"):
                    continue   # depend on energy variable/options
                if fd.lookup(div, term) is None:
                    sv = guess_scheme(term, bool(steady))
                    add(issue("missing-scheme", "error", f"Eksik şema: {term}",
                              f"{app} + {model or sim} için '{term}' terimi gerekli ama divSchemes içinde yok (default none).",
                              {"stage": "setup", "panel": "schemes", "file": "system/fvSchemes", "path": ["divSchemes", term], "focus": f"divSchemes:{term}"},
                              fixes=[{"label": f"{term} {sv} ekle", "kind": "dict", "file": "system/fvSchemes",
                                      "ops": [{"op": "set", "path": ["divSchemes", term], "value": sv}]}]))
        if needed_turb and "wallDist" not in sch:
            add(issue("missing-walldist", "error", "wallDist eksik", "Türbülans modelleri fvSchemes içinde wallDist { method meshWave; } ister.",
                      {"stage": "setup", "panel": "schemes", "file": "system/fvSchemes", "path": ["wallDist"]},
                      fixes=[{"label": "wallDist ekle", "kind": "dict", "file": "system/fvSchemes",
                              "ops": [{"op": "set", "path": ["wallDist", "method"], "value": "meshWave"}]}]))
        if steady:
            for term, v in (div.items() if isinstance(div, dict) else []):
                if term.startswith("div(phi,") and isinstance(v, str) and "Gauss" in v and not v.startswith("bounded") and not v.startswith("$"):
                    add(issue("unbounded", "info", f"{term}: 'bounded' önerilir",
                              "Kararlı sıkıştırılamaz çözümlerde konveksiyon terimleri 'bounded Gauss ...' ile daha kararlıdır.",
                              {"stage": "setup", "panel": "schemes", "file": "system/fvSchemes", "path": ["divSchemes", term], "focus": f"divSchemes:{term}"},
                              fixes=[{"label": "bounded ekle", "kind": "dict", "file": "system/fvSchemes",
                                      "ops": [{"op": "set", "path": ["divSchemes", term], "value": "bounded " + v}]}]))

    # ---- solution
    if sol and s:
        solvers = sol.get("solvers") or {}
        fields_solved = [f for f in required if f not in ("nut", "alphat") and not (f == "p" and fam in ("buoy", "boussinesq", "vof"))]
        if fam == "scalar":   # scalarTransportFoam only reads U (frozen flow field) and solves T
            fields_solved = [f for f in fields_solved if f != "U"]
        if fam in ("comp", "buoy"):
            fields_solved += ["h"]
        for f in fields_solved:
            if f == "T" and fam in ("comp", "buoy"):
                continue
            if f == "h":
                if fd.lookup(solvers, "h") is None and fd.lookup(solvers, "e") is None:
                    add(issue("missing-solver-h", "error", "Enerji (h/e) için çözücü yok", "fvSolution → solvers içinde h veya e yok.",
                              {"stage": "setup", "panel": "solution", "file": "system/fvSolution", "path": ["solvers"]}))
                continue
            if fd.lookup(solvers, f) is None:
                add(issue("missing-solver", "error", f"'{f}' için lineer çözücü yok",
                          f"fvSolution → solvers içinde '{f}' (ya da eşleşen regex) yok.",
                          {"stage": "setup", "panel": "solution", "file": "system/fvSolution", "path": ["solvers", f], "focus": f"solvers:{f}"},
                          fixes=[{"label": f"{f} çözücüsü ekle", "kind": "dict", "file": "system/fvSolution",
                                  "ops": [{"op": "set", "path": ["solvers", f], "value": _solver_for(f)}]}]))
            needs_final = algo == "PIMPLE" or (algo == "PISO" and f in ("p", "p_rgh"))
            if needs_final and f not in ("alpha.water",) and fd.lookup(solvers, f + "Final") is None:
                add(issue("missing-solver-final", "error", f"'{f}Final' çözücüsü yok",
                          f"{algo} son düzeltici adımında '{f}Final' arar.",
                          {"stage": "setup", "panel": "solution", "file": "system/fvSolution", "path": ["solvers", f + "Final"]},
                          fixes=[{"label": f"{f}Final ekle", "kind": "dict", "file": "system/fvSolution",
                                  "ops": [{"op": "set", "path": ["solvers", f + "Final"], "value": dict(_solver_for(f), relTol="0")}]}]))
            # asymmetric check
            ent = fd.lookup(solvers, f)
            if isinstance(ent, dict) and ent.get("solver") in ("PCG", "PPCG", "PPCR") and f not in ("p", "p_rgh", "pcorr", "Phi"):
                add(issue("pcg-asym", "error", f"'{f}' için PCG kullanılamaz",
                          "PCG yalnızca simetrik matrisler içindir; taşınım denklemleri asimetriktir.",
                          {"stage": "setup", "panel": "solution", "file": "system/fvSolution", "path": ["solvers", f, "solver"], "focus": f"solvers:{f}"},
                          fixes=[{"label": "PBiCGStab + DILU yap", "kind": "dict", "file": "system/fvSolution",
                                  "ops": [{"op": "set", "path": ["solvers", f, "solver"], "value": "PBiCGStab"},
                                          {"op": "set", "path": ["solvers", f, "preconditioner"], "value": "DILU"}]}]))
        if algo and algo in ("SIMPLE", "PIMPLE", "PISO") and algo not in sol:
            add(issue("missing-algo", "error", f"fvSolution içinde {algo} sözlüğü yok", f"{app} '{algo}' ayarlarını okur.",
                      {"stage": "setup", "panel": "solution", "file": "system/fvSolution", "path": [algo]},
                      fixes=[{"label": f"{algo} sözlüğü ekle", "kind": "dict", "file": "system/fvSolution",
                              "ops": [{"op": "set", "path": [algo, "nNonOrthogonalCorrectors"], "value": "0"}]}]))
        if steady and algo == "SIMPLE" and "relaxationFactors" not in sol and fam not in ("laplacian", "scalar"):
            add(issue("no-relax", "warning", "Gevşetme katsayıları yok",
                      "SIMPLE algoritması gevşetme olmadan genellikle ıraksar.",
                      {"stage": "setup", "panel": "solution", "file": "system/fvSolution", "path": ["relaxationFactors"]},
                      fixes=[{"label": "Önerilen gevşetmeyi ekle", "kind": "dict", "file": "system/fvSolution",
                              "ops": [{"op": "set", "path": ["relaxationFactors"], "value": {"fields": {"p": "0.3"}, "equations": {"U": "0.7", '".*"': "0.7"}}}]}]))

        # several regex keys in residualControl crash the Windows (mingw) runtime at exit (heap corruption) and hang it
        rcd = (sol.get(algo) or {}).get("residualControl") if algo else None
        if isinstance(rcd, dict):
            rx = [k for k in rcd if str(k).startswith('"') or "(" in str(k)]
            if len(rx) >= 2:
                fixes = []
                if '"(h|e)"' in rcd and fam in ("comp", "buoy"):
                    en = "e" if "nternal" in str((_j(docs["constant/thermophysicalProperties"]).get("thermoType") or {}).get("energy", "")) else "h"
                    fixes.append({"label": f"\"(h|e)\" yerine '{en}' yaz", "kind": "dict", "file": "system/fvSolution",
                                  "ops": [{"op": "delete", "path": [algo, "residualControl", '"(h|e)"']},
                                          {"op": "set", "path": [algo, "residualControl", en], "value": str(rcd['"(h|e)"'])}]})
                add(issue("residual-regex", "warning", f"residualControl içinde {len(rx)} regex anahtarı",
                          "Birden fazla düzenli ifadeli residualControl anahtarı (ör. \"(h|e)\" ve \"(k|omega)\") Windows çalışma ortamında "
                          "çözücü bitişinde çökmeye ve uzun beklemeye yol açıyor (çıkış kodu 0xC0000374). Enerji için tek bir alan adı (h ya da e) yazın.",
                          {"stage": "setup", "panel": "solution", "file": "system/fvSolution", "path": [algo, "residualControl"]},
                          fixes=fixes))

    # ---- control
    cdj = _j(cd)
    try:
        st, et = float(cdj.get("startTime", "0")), float(cdj.get("endTime", "0"))
        dt = float(cdj.get("deltaT", "1"))
        if et <= st and cdj.get("startFrom") == "startTime":
            add(issue("endtime", "error", "endTime ≤ startTime", "Çözücü hiç adım atmadan bitecek.",
                      {"stage": "setup", "panel": "control", "file": "system/controlDict", "path": ["endTime"], "focus": "control:endTime"}))
        if dt <= 0:
            add(issue("dt", "error", "deltaT ≤ 0", "Zaman adımı pozitif olmalı.", {"stage": "setup", "panel": "control", "focus": "control:deltaT"}))
        wc = cdj.get("writeControl", "timeStep")
        wi = float(cdj.get("writeInterval", "1"))
        nwrite = None
        if wc == "timeStep" and dt > 0 and wi > 0:
            nwrite = (et - st) / dt / wi
        elif wc in ("runTime", "adjustable", "adjustableRunTime") and wi > 0:
            nwrite = (et - st) / wi
        # will the final time be written?
        if et > st and wi > 0 and cdj.get("stopAt", "endTime") == "endTime":
            if wc == "timeStep" and dt > 0:
                nsteps = round((et - st) / dt)
                if nsteps > 0 and int(round(wi)) > 0 and nsteps % int(round(wi)) != 0:
                    good = max(d for d in range(1, int(round(wi)) + 1) if nsteps % d == 0)
                    add(issue("last-not-written", "warning", "Son zaman adımı yazılmayacak",
                              f"{nsteps} adım çözülecek ama sonuçlar her {int(round(wi))} adımda bir yazılıyor; son {nsteps % int(round(wi))} "
                              "adımın sonucu kaydedilmez (çözüm biter ama son durum diske yazılmaz).",
                              {"stage": "setup", "panel": "control", "file": "system/controlDict", "path": ["writeInterval"], "focus": "control:writeInterval"},
                              fixes=[{"label": f"writeInterval = {good}", "kind": "dict", "file": "system/controlDict",
                                      "ops": [{"op": "set", "path": ["writeInterval"], "value": str(good)}]},
                                     {"label": f"endTime = {st + math.ceil((et - st) / dt / wi) * wi * dt:g}", "kind": "dict", "file": "system/controlDict",
                                      "ops": [{"op": "set", "path": ["endTime"], "value": f"{st + math.ceil((et - st) / dt / wi) * wi * dt:g}"}]}]))
            elif wc in ("runTime", "adjustable", "adjustableRunTime"):
                q = (et - st) / wi
                if abs(q - round(q)) > 1e-6:
                    add(issue("last-not-written", "warning", "Son zaman yazılmayacak",
                              f"(endTime − startTime) / writeInterval = {q:.3g} tam sayı değil; endTime'daki sonuç yazılmaz.",
                              {"stage": "setup", "panel": "control", "file": "system/controlDict", "path": ["writeInterval"], "focus": "control:writeInterval"}))
        if nwrite and nwrite > 500 and cdj.get("purgeWrite", "0") == "0":
            add(issue("many-writes", "warning", f"Çok fazla sonuç yazılacak (~{int(nwrite)})",
                      "Disk ve süre maliyeti yüksek. writeInterval'ı artırın veya purgeWrite kullanın.",
                      {"stage": "setup", "panel": "control", "focus": "control:writeInterval"}))
        # Courant estimate
        if mesh is not None and not steady and inlet_speed and dt > 0 and cdj.get("adjustTimeStep", "no") not in ("yes", "on", "true"):
            mn, mx = mesh.bounds()
            vol = max(np.prod(np.maximum(np.array(mx) - np.array(mn), 1e-12)), 1e-30)
            dim = 2 if mesh.is2D() else 3
            if dim == 2:
                span = np.array(mx) - np.array(mn)
                span = np.sort(span)[1:]
                dx = math.sqrt(span[0] * span[1] / max(mesh.nCells, 1))
            else:
                dx = (vol / max(mesh.nCells, 1)) ** (1 / 3)
            dx_min = dx / 3.0
            co = inlet_speed * dt / max(dx_min, 1e-30)
            if co > (1.0 if algo == "PISO" else 5.0):
                add(issue("courant-est", "warning", f"Tahmini Courant sayısı yüksek (≈{co:.2g})",
                          f"U≈{inlet_speed:.3g} m/s, Δt={dt:g} s, tipik küçük hücre ≈{dx_min:.3g} m. "
                          f"Önerilen Δt ≈ {0.5 * dx_min / inlet_speed:.2g} s veya adjustTimeStep yes.",
                          {"stage": "setup", "panel": "control", "file": "system/controlDict", "path": ["deltaT"], "focus": "control:deltaT"},
                          fixes=[{"label": f"deltaT = {0.5 * dx_min / inlet_speed:.2g}", "kind": "dict", "file": "system/controlDict",
                                  "ops": [{"op": "set", "path": ["deltaT"], "value": f"{0.5 * dx_min / inlet_speed:.2g}"}]},
                                 {"label": "adjustTimeStep yes; maxCo 0.8", "kind": "dict", "file": "system/controlDict",
                                  "ops": [{"op": "set", "path": ["adjustTimeStep"], "value": "yes"}, {"op": "set", "path": ["maxCo"], "value": "0.8"}]}]))
    except (TypeError, ValueError):
        pass

    # ---- physical properties
    tr = _j(docs["constant/transportProperties"])
    if tr and fam in ("inc", "boussinesq", "ico"):
        nu = T.fnum(re.sub(r"\[.*?\]", "", str(tr.get("nu", "0"))).split()[-1] if tr.get("nu") else "0", 0)
        if nu <= 0:
            add(issue("nu", "error", "Viskozite tanımsız/sıfır", "transportProperties içinde nu pozitif olmalı.",
                      {"stage": "setup", "panel": "physics", "file": "constant/transportProperties", "path": ["nu"]}))
        elif nu > 0.1:
            add(issue("nu-big", "warning", f"nu çok büyük ({nu:g} m²/s)",
                      "Kinematik viskozite birimi m²/s'dir (hava ≈1.5e-5, su ≈1e-6). Dinamik viskozite (Pa·s) girilmiş olabilir.",
                      {"stage": "setup", "panel": "physics", "file": "constant/transportProperties", "path": ["nu"]}))
        elif mesh is not None and inlet_speed:
            mn, mx = mesh.bounds()
            L = max(np.array(mx) - np.array(mn))
            Re = inlet_speed * L / nu
            if sim == "laminar" and Re > 5e4:
                add(issue("re-laminar", "warning", f"Re ≈ {Re:.3g} ama akış laminer modelleniyor",
                          "Bu Reynolds sayısında akış büyük olasılıkla türbülanslıdır. Bir RAS modeli (kOmegaSST) seçmeyi düşünün.",
                          {"stage": "setup", "panel": "physics"}))
    # ---- parallel
    dp = _j(docs["system/decomposeParDict"])
    if dp:
        try:
            n = int(dp.get("numberOfSubdomains", "1"))
            if n > (os.cpu_count() or 1):
                add(issue("np", "warning", f"{n} alt bölge > {os.cpu_count()} çekirdek",
                      "Fiziksel çekirdekten fazla işlem verimsizdir.", {"stage": "setup", "panel": "parallel"}))
            if mesh is not None and n > 1 and mesh.nCells / n < 10000:
                rec = int(round(mesh.nCells / 30000))
                fx = [{"label": f"numberOfSubdomains = {rec}", "kind": "dict", "file": "system/decomposeParDict",
                       "ops": [{"op": "set", "path": ["numberOfSubdomains"], "value": str(rec)}]}] if rec >= 2 else                      [{"label": "Seri çalıştır (Çalıştır panelinde Paralel'i kapat)", "kind": "navigate", "panel": "run"}]
                add(issue("np-small", "warning", f"{n} alt bölge için mesh küçük ({mesh.nCells:,} hücre → işlemci başına ≈{mesh.nCells // n:,})",
                          "İşlemci başına ~20-50 bin hücre altında iletişim maliyeti hesaptan büyük olur; paralel çalıştırma seriden yavaş "
                          f"kalabilir. Bu mesh için önerilen ≤ {max(1, rec)} işlemci. Paralel çalıştıracaksanız numberOfSubdomains'i düşürün.",
                          {"stage": "setup", "panel": "parallel", "file": "system/decomposeParDict", "path": ["numberOfSubdomains"]}, fixes=fx))
            procs = [d for d in os.listdir(case) if re.match(r"processor\d+$", d)]
            if procs and len(procs) != n:
                add(issue("np-mismatch", "warning", f"processor klasörleri ({len(procs)}) ≠ numberOfSubdomains ({n})",
                          "Paralel çalıştırmadan önce decomposePar -force çalıştırın.", {"stage": "setup", "panel": "parallel"},
                          fixes=[{"label": "decomposePar -force", "kind": "run", "steps": [{"app": "decomposePar", "args": ["-force"]}]}]))
            if procs and mesh is not None:
                pmesh = os.path.join(case, "processor0", "constant", "polyMesh", "faces")
                if pm.exists(pmesh) and pm.mtime(pmesh) < pm.mtime(os.path.join(case, "constant", "polyMesh", "faces")):
                    add(issue("stale-decomp", "warning", "Ayrıştırılmış mesh eski",
                              "constant/polyMesh, processor* içindekinden daha yeni. Paralel çalıştırmadan önce yeniden decomposePar -force yapın.",
                              {"stage": "setup", "panel": "parallel"},
                              fixes=[{"label": "decomposePar -force", "kind": "run", "steps": [{"app": "decomposePar", "args": ["-force"]}]}]))
        except (ValueError, OSError):
            pass

    # ---- physics-level boundary condition suitability (warnings only, never blocking)
    if mesh is not None and t0:
        try:
            import bccheck
            import meshops
            ref = meshops.flow_reference(case)
            meas, mpath = meshops.read_yplus_results(case)
            if mpath and os.path.getmtime(os.path.join(case, mpath)) < pm.mtime(os.path.join(case, "constant/polyMesh/faces")):
                meas = None      # mesh changed after the last y+ evaluation
            out.extend(bccheck.check(case, mesh, t0, app, sim, model, ref.get("nu"), meas))
        except Exception as e:  # noqa
            add(issue("bccheck-fail", "info", "Sınır koşulu fizik kontrolü yapılamadı", str(e), {"stage": "setup"}))

    # ---- user-compiled libraries / solvers (libs loaded, built for this version, up to date)
    try:
        import userlibs
        if userlibs.get_env() is not None:
            out.extend(userlibs.check_case(userlibs.get_env(), case, t0, issue))
    except Exception as e:  # noqa
        add(issue("userlib-check-fail", "info", "Kendi kütüphane kontrolü yapılamadı", str(e), {"stage": "setup"}))

    # ---- snappy
    out.extend(validate_snappy(case, docs.get("system/snappyHexMeshDict"), docs.get("system/blockMeshDict"), mesh_cache))

    # ---- last checkMesh
    for log in ("logs/log.checkMesh", "log.checkMesh"):
        p = os.path.join(case, log)
        if os.path.exists(p) and (mesh is None or os.path.getmtime(p) >= pm.mtime(os.path.join(case, "constant/polyMesh/faces"))):
            import logparse
            import diagnose
            with open(p, errors="replace") as f:
                cm = logparse.parse_checkmesh(f.read())
            for it in diagnose.analyze_checkmesh(case, cm):
                if it["severity"] != "info":
                    out.append(it)
            break
    if not out or all(i["severity"] == "info" for i in out):
        out.append(issue("ok", "info", "Ön kontrol temiz", "Bilinen kurulum hatası bulunamadı. Çalıştırmaya hazır.", {"stage": "setup"}))
    return out


_KNOWN_BC = None
_EXTRA = {}


def _extra_known(case):
    """BC types added by user libraries and by the libraries the case loads (cached per controlDict state)."""
    try:
        import userlibs
        fe = userlibs.get_env()
        if fe is None:
            return set()
        cd = os.path.join(case, "system", "controlDict")
        key = (case, os.path.getmtime(cd) if os.path.exists(cd) else 0, userlibs.load_registry().get("scanned"))
        if _EXTRA.get(case, (None,))[0] != key:
            _EXTRA[case] = (key, set(userlibs.user_types()) | userlibs.types_for_case_libs(fe, case))
        return _EXTRA[case][1]
    except Exception:  # noqa
        return set()


def known_bc_types():
    """All boundary condition type names used anywhere in the installed tutorials (cached)."""
    global _KNOWN_BC
    if _KNOWN_BC is not None:
        return _KNOWN_BC
    tut = os.environ.get("FOAM_TUTORIALS") or ""
    try:
        import foamenv
        fe_t = foamenv.capture_env(foamenv.default_bashrc()).get("FOAM_TUTORIALS", tut)
        tut = fe_t or tut
    except Exception:  # noqa
        pass
    cache = os.path.join(os.path.expanduser("~"), ".myfoam", "bctypes.json")
    try:
        with open(cache) as f:
            d = json.load(f)
        if d.get("root") == tut:
            _KNOWN_BC = set(d["types"])
            return _KNOWN_BC
    except (OSError, ValueError):
        pass
    types = set()
    rx = re.compile(r"^\s+type\s+([\w:]+)\s*;", re.M)
    if tut and os.path.isdir(tut):
        for root, dirs, files in os.walk(tut):
            base = os.path.basename(root)
            if not (base in ("0", "0.orig") or base.startswith("0.") or "/0/" in root or "/0.orig/" in root):
                continue
            for fn in files:
                try:
                    with open(os.path.join(root, fn), errors="replace") as fh:
                        txt = fh.read(400000)
                except OSError:
                    continue
                if "boundaryField" in txt:
                    types.update(rx.findall(txt))
    types -= {"uniform", "table", "constant", "coded", "sine", "square", "polynomial", "csvFile", "tableFile"}
    try:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, "w") as f:
            json.dump({"root": tut, "types": sorted(types)}, f)
    except OSError:
        pass
    _KNOWN_BC = types
    return types


def _solver_for(f):
    if f in ("p", "p_rgh", "pcorr", "Phi"):
        return {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": "1e-06", "relTol": "0.05"}
    return {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-06", "relTol": "0.1"}


def _check_dims(fname, dims, fam, add, t0):
    if not dims:
        return
    d = " ".join(dims.strip("[]").split()[:5])
    exp = None
    if fname == "p":
        exp = "1 -1 -2 0 0" if fam in ("comp", "buoy") else ("0 2 -2 0 0" if fam in ("inc", "ico", "potential", "boussinesq") else None)
    elif fname == "U":
        exp = "0 1 -1 0 0"
    elif fname == "T":
        exp = "0 0 0 1 0"
    elif fname == "k":
        exp = "0 2 -2 0 0"
    elif fname == "epsilon":
        exp = "0 2 -3 0 0"
    elif fname == "omega":
        exp = "0 0 -1 0 0"
    elif fname in ("nut", "nuTilda"):
        exp = "0 2 -1 0 0"
    if exp and d != exp:
        add(issue("dims-" + fname, "error", f"{fname}: boyutlar hatalı",
                  f"{fname} için beklenen dimensions [{exp} 0 0], dosyada [{d} ...]. "
                  + ("Sıkıştırılamaz çözücülerde p kinematiktir (m²/s²)." if fname == "p" else ""),
                  {"stage": "setup", "panel": "boundary", "field": fname, "file": f"{t0}/{fname}", "path": ["dimensions"]},
                  fixes=[{"label": f"[{exp} 0 0] yap", "kind": "dict", "file": f"{t0}/{fname}",
                          "ops": [{"op": "set", "path": ["dimensions"], "value": f"[{exp} 0 0]"}]}]))


def validate_snappy(case, sh, bm, mesh_cache):
    out = []
    if sh is None:
        return out
    j = sh.to_json()
    geo = j.get("geometry") or {}
    tri = os.path.join(case, "constant", "triSurface")
    surf_files = []
    for k, v in geo.items():
        if not isinstance(v, dict):
            continue
        typ = v.get("type", "")
        if typ in ("triSurfaceMesh", "distributedTriSurfaceMesh") or (not typ and "." in k):
            fn = fd.unquote(v.get("file", k))
            surf_files.append(fn)
            if not os.path.exists(os.path.join(tri, fn)):
                out.append(issue("snappy-nostl", "error", f"Geometri dosyası yok: {fn}",
                                 f"snappyHexMeshDict → geometry '{k}' için constant/triSurface/{fn} bulunamadı.",
                                 {"stage": "mesh", "panel": "geometry", "file": "system/snappyHexMeshDict", "path": ["geometry", k]}))
    cmc = j.get("castellatedMeshControls") or {}
    feats = cmc.get("features") or []
    if isinstance(feats, list):
        for f in feats:
            if isinstance(f, dict) and f.get("file"):
                fn = fd.unquote(f["file"])
                if not os.path.exists(os.path.join(tri, fn)) and not os.path.exists(os.path.join(case, "constant", "extendedFeatureEdgeMesh", fn)):
                    out.append(issue("snappy-noemesh", "error", f"Kenar dosyası yok: {fn}",
                                     "Önce surfaceFeatureExtract çalıştırılmalı (ya da features listesinden kaldırın).",
                                     {"stage": "mesh", "panel": "mesh", "file": "system/snappyHexMeshDict", "path": ["castellatedMeshControls", "features"]},
                                     fixes=[{"label": "surfaceFeatureExtract çalıştır", "kind": "run", "steps": [{"app": "surfaceFeatureExtract"}]}]))
    loc = cmc.get("locationInMesh")
    multi = cmc.get("locationsInMesh")
    if loc and multi is not None:
        out.append(issue("snappy-loc-both", "error", "locationInMesh ve locationsInMesh birlikte tanımlı",
                         "snappyHexMesh ikisini birlikte kabul etmez ve durur. Çok bölgeli vakada yalnızca locationsInMesh (bölge noktaları) kalmalı.",
                         {"stage": "mesh", "panel": "mesh", "file": "system/snappyHexMeshDict",
                          "path": ["castellatedMeshControls", "locationInMesh"]},
                         fixes=[{"label": "locationInMesh satırını sil", "kind": "dict", "file": "system/snappyHexMeshDict",
                                 "ops": [{"op": "delete", "path": ["castellatedMeshControls", "locationInMesh"]}]}]))
    if multi is not None and not loc and bm is not None:
        try:
            bj = bm.to_json()
            verts = [T.parse_vec(x) for x in re.findall(r"\(([^()]*)\)", bj.get("vertices", ""))]
            sc = T.fnum(bj.get("scale", bj.get("convertToMeters", "1")), 1)
            pts = re.findall(r"\(\s*\(([^()]*)\)\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)", str(multi))
            if verts:
                v = np.array(verts) * sc
                mn, mx = v.min(0), v.max(0)
                bad = [name for xyz, name in pts if not np.all((np.array(T.parse_vec(xyz)) > mn) & (np.array(T.parse_vec(xyz)) < mx))]
                if bad:
                    out.append(issue("snappy-loc-outside", "error", "Bölge noktası arka plan mesh'inin dışında",
                                     f"{', '.join(bad)} bölgesinin noktası blockMesh kutusunun [{mn.tolist()} – {mx.tolist()}] dışında: "
                                     "bu bölge mesh'te oluşmaz. Arka plan kutusunu modele göre yeniden oluşturun ya da modeli yeniden dışa aktarın.",
                                     {"stage": "mesh", "panel": "mesh", "file": "system/snappyHexMeshDict",
                                      "path": ["castellatedMeshControls", "locationsInMesh"], "focus": "snappy"}))
        except Exception:  # noqa
            pass
    if loc and bm is not None:
        p = T.parse_vec(loc)
        try:
            bj = bm.to_json()
            verts = [T.parse_vec(x) for x in re.findall(r"\(([^()]*)\)", bj.get("vertices", ""))]
            sc = T.fnum(bj.get("scale", bj.get("convertToMeters", "1")), 1)
            if verts:
                v = np.array(verts) * sc
                mn, mx = v.min(0), v.max(0)
                if not np.all((np.array(p) > mn) & (np.array(p) < mx)):
                    out.append(issue("snappy-loc-outside", "error", "locationInMesh arka plan mesh'inin dışında",
                                     f"Nokta {p} blockMesh kutusunun [{mn.tolist()} – {mx.tolist()}] dışında.",
                                     {"stage": "mesh", "panel": "mesh", "file": "system/snappyHexMeshDict",
                                      "path": ["castellatedMeshControls", "locationInMesh"], "focus": "snappy:locationInMesh", "location": p},
                                     fixes=[{"label": "Konumu otomatik bul", "kind": "action", "action": "autoLocation"}]))
        except Exception:  # noqa
            pass
    return out
