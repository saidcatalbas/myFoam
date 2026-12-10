"""
Diagnostics engine: turns OpenFOAM log output into located, explained issues
with one-click fixes.

Issue schema
------------
{
  id, severity: error|warning|info, title, message,
  where: {stage, file, path[], line, lineTo, patch, field, panel, focus, location[x,y,z], nearPatch, logLine},
  evidence: str, suggestions: [str], fixes: [ {label, kind:'dict'|'run'|'navigate'|'action', ...} ]
}
"""

from __future__ import annotations

import difflib
import math
import os
import re

import numpy as np

import catalog as C
import foamdict as fd
import meshdiag
import templates as T

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

PANEL_OF_FILE = {
    "system/fvSchemes": "schemes", "system/fvSolution": "solution", "system/controlDict": "control",
    "system/blockMeshDict": "mesh", "system/snappyHexMeshDict": "mesh", "system/decomposeParDict": "parallel",
    "system/setFieldsDict": "initial", "system/surfaceFeatureExtractDict": "geometry", "system/topoSetDict": "mesh",
    "constant/turbulenceProperties": "physics", "constant/transportProperties": "physics",
    "constant/thermophysicalProperties": "physics", "constant/g": "physics", "constant/polyMesh/boundary": "boundary",
    "constant/momentumTransport": "physics", "constant/physicalProperties": "physics", "constant/fvOptions": "physics",
    "system/fvOptions": "physics", "constant/dynamicMeshDict": "physics",
}



def _user_type(typ):
    try:
        import userlibs
        return userlibs.user_types().get(typ)
    except Exception:  # noqa
        return None

def issue(id_, severity, title, message, where=None, evidence=None, suggestions=None, fixes=None):
    return {"id": id_, "severity": severity, "title": title, "message": message, "where": where or {},
            "evidence": evidence, "suggestions": suggestions or [], "fixes": fixes or []}


def split_foam_path(case, raw):
    """'/case/system/fvSchemes/divSchemes' -> ('system/fvSchemes', ['divSchemes'])."""
    if not raw:
        return None, []
    p = raw.strip().strip('"')
    if p.startswith(case):
        p = p[len(case):].lstrip("/")
    elif p.startswith("/"):
        # outside case (e.g. etc files)
        parts = p.split("/")
        for i in range(len(parts), 0, -1):
            cand = "/".join(parts[:i])
            if os.path.isfile(cand):
                return cand, parts[i:]
        return p, []
    parts = [x for x in p.split("/") if x]
    for i in range(len(parts), 0, -1):
        cand = "/".join(parts[:i])
        if os.path.isfile(os.path.join(case, cand)) or os.path.isfile(os.path.join(case, cand + ".gz")):
            return cand, parts[i:]
    # processor dirs
    return "/".join(parts), []


def panel_for(file):
    if not file:
        return None
    if file in PANEL_OF_FILE:
        return PANEL_OF_FILE[file]
    if re.match(r"^(processor\d+/)?[-+0-9.eE]+(\.orig)?/", file) or file.startswith("0.orig/") or file.startswith("0/"):
        return "boundary"
    if file.startswith("constant/triSurface"):
        return "geometry"
    return "files"


def closest(word, options, n=3):
    return difflib.get_close_matches(word, options, n=n, cutoff=0.5)


def parse_valid_list(text):
    """Extract 'Valid ... are : N ( a b c )' lists from an OpenFOAM message."""
    m = re.search(r"Valid [^:\n]*:\s*\n?\s*(\d+)\s*\(\s*(.*?)\)\s*\n", text, re.S)
    if not m:
        m = re.search(r"Valid [^\n]*\n+\s*(\d+)\s*\n?\(\s*(.*?)\n\)", text, re.S)
    if not m:
        return []
    return [w for w in re.split(r"\s+", m.group(2).strip()) if w and not w.startswith("//")]


def parse_fatal(text):
    """Split a FOAM FATAL block into components."""
    lines = text.splitlines()
    head = lines[0] if lines else ""
    io = "IO ERROR" in head
    body = []
    file_ = None
    line_from = line_to = None
    func = None
    src = None
    for ln in lines[1:]:
        s = ln.strip()
        m = re.match(r"file:\s*(\S+?)(?:\s+(?:at|from)\s+line\s+(\d+)(?:\s+to\s+(?:line\s+)?(\d+))?)?\.?$", s)
        if m:
            file_ = m.group(1)
            if m.group(2):
                line_from = int(m.group(2))
                line_to = int(m.group(3)) if m.group(3) else line_from
            continue
        if s.startswith("From "):
            func = s[5:]
            continue
        if s.startswith("in file "):
            src = s[8:]
            continue
        if s.startswith("FOAM exiting") or s.startswith("FOAM aborting"):
            continue
        body.append(ln)
    msg = "\n".join(body).strip()
    return {"io": io, "message": msg, "file": file_, "line": line_from, "lineTo": line_to, "function": func,
            "source": src, "raw": text}


def guess_scheme(term, steady=True):
    b = "bounded " if steady else ""
    t = term.replace(" ", "")
    if t.startswith("div(phi,U)") or t.startswith("div(rhoPhi,U)"):
        return f"{b}Gauss linearUpwind grad(U)"
    if t == "div(div(phi,U))":       # potentialFoam -writep: divergence of a volVectorField, no flux -> never bounded
        return "Gauss linear"
    if "dev2" in t or "dev(" in t or t.startswith("div(tau") or t in ("div(R)", "div(sigmaD)", "div(nonlinearStress)"):
        return "Gauss linear"
    if t.startswith("div(phi,alpha"):
        return "Gauss vanLeer"
    if t.startswith("div(phirb,alpha"):
        return "Gauss linear"
    if t.startswith("div(phid,p)") or t.startswith("div(phiv,p)") or "interpolate(rho)" in t:
        return "Gauss limitedLinear 1"
    if t.startswith("div(phi,K)") or t.startswith("div(phi,Ekp)"):
        return f"{b}Gauss linear" if not steady else "bounded Gauss upwind"
    if t.startswith("div("):
        return f"{b}Gauss limitedLinear 1"
    if t.startswith("laplacian"):
        return "Gauss linear corrected"
    if t.startswith("grad"):
        return "Gauss linear"
    if t.startswith("interpolate") or t.startswith("reconstruct"):
        return "linear"
    return "Gauss linear"


SCHEME_SECTION_GUESS = {"div": "divSchemes", "laplacian": "laplacianSchemes", "grad": "gradSchemes",
                        "interpolate": "interpolationSchemes", "snGrad": "snGradSchemes", "ddt": "ddtSchemes"}


def solver_fix_for(field, transient):
    base = field[:-5] if field.endswith("Final") else field
    if base in ("p", "p_rgh", "pcorr", "Phi", "pFinal", "p_rghFinal") or base.startswith("pcorr"):
        d = {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": "1e-06", "relTol": "0.05"}
    elif base.startswith("rho"):
        d = {"solver": "diagonal"}
    else:
        d = {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-06", "relTol": "0.1"}
    if field.endswith("Final") and "relTol" in d:
        d["relTol"] = "0"
    return d


def case_app(case):
    try:
        return fd.load(os.path.join(case, "system", "controlDict")).get_text(["application"])
    except Exception:  # noqa
        return None


def is_steady(case):
    try:
        doc = fd.load(os.path.join(case, "system", "fvSchemes"))
        return "steadyState" in (doc.get_text(["ddtSchemes", "default"]) or "")
    except Exception:  # noqa
        return False


def first_time_dir(case):
    for d in ("0", "0.orig"):
        if os.path.isdir(os.path.join(case, d)):
            return d
    return "0"


# ---------------------------------------------------------------------------
# fatal error rules
# ---------------------------------------------------------------------------

INFO_FIELD_NAMES = {"cellLevel", "pointLevel", "nSurfaceLayers", "thickness", "thicknessFraction", "layerThickness", "cellZone",
                    "processorID", "cellDist", "refinementLevel"}


def analyze_fatal(case, fatal_text, app=None, log_line=None):
    F = parse_fatal(fatal_text)
    msg = F["message"]
    file_rel, dpath = split_foam_path(case, F["file"]) if F["file"] else (None, [])
    where = {"stage": "run", "file": file_rel, "path": dpath, "line": F["line"], "lineTo": F["lineTo"],
             "panel": panel_for(file_rel), "logLine": log_line}
    evidence = msg[:1500]
    out = []
    steady = is_steady(case)

    # --- coded entries refused by the OpenFOAM Windows build -----------------------
    if "should not be executed by someone with administrator rights" in msg:
        out.append(issue("coded-blocked-windows", "error", "Kodlu (coded) girdi Windows'ta çalıştırılamıyor",
                         "OpenFOAM'un Windows sürümü, kodlu sınır koşullarını, fonksiyon nesnelerini ve fvOption'ları "
                         "(codedFixedValue, coded, codedSource …) ve systemCall'u her kullanıcı için güvenlik gerekçesiyle "
                         "reddeder: bu sürümde 'yönetici mi?' denetimi her zaman 'evet' döner. Aynı kodu derlenmiş bir "
                         "kütüphane olarak kullanabilirsiniz.",
                         dict(where, panel="dev"), evidence,
                         suggestions=["Derleyici → Yeni proje → Sınır koşulu (foamNewBC) ya da Fonksiyon nesnesi: kodu oraya "
                                      "taşıyın, derleyin; myFoam kütüphaneyi controlDict 'libs' listesine ekler ve tipi "
                                      "Sınır Koşulları panelinde 'Kendi derlediklerim' altında gösterir.",
                                      "Kodlu girdiler WSL modunda (myFoam.ini: mode=wsl) Linux'taki gibi çalışır."]))
        return out

    # --- missing entry / keyword --------------------------------------------------
    m = re.search(r"(?:Entry|keyword) '?([^'\s]+(?:\s[^'\s]+)*?)'? (?:not found|is undefined) in dictionary \"([^\"]+)\"", msg)
    if m:
        key, dpath_raw = m.group(1), m.group(2)
        frel, sub = split_foam_path(case, dpath_raw)
        w = dict(where, file=frel or file_rel, path=sub + [key], panel=panel_for(frel or file_rel))
        if frel == "system/fvSchemes":
            section = sub[0] if sub else next((v for k, v in SCHEME_SECTION_GUESS.items() if key.startswith(k)), "divSchemes")
            if section == "wallDist":
                out.append(issue("missing-walldist", "error", "wallDist yöntemi eksik",
                                 "Türbülans modeli duvar mesafesine ihtiyaç duyuyor ama fvSchemes içinde 'wallDist { method ...; }' yok.",
                                 dict(w, focus="wallDist"), evidence,
                                 fixes=[{"label": "wallDist { method meshWave; } ekle", "kind": "dict", "file": "system/fvSchemes",
                                         "ops": [{"op": "set", "path": ["wallDist", "method"], "value": "meshWave"}]}]))
                return out
            sch = guess_scheme(key, steady)
            out.append(issue("missing-scheme", "error", f"Eksik ayrıklaştırma şeması: {key}",
                             f"Çözücü '{key}' terimi için bir şema arıyor fakat system/fvSchemes → {section} içinde bulunamadı "
                             f"(ve 'default none' olduğu için varsayılan da yok). Bu, seçilen çözücü/türbülans modeli ile "
                             f"şemalar uyumsuz olduğunda olur.",
                             dict(w, path=[section, key], focus=f"{section}:{key}"), evidence,
                             suggestions=[f"Önerilen: {key}  {sch};", "Kararlı (steady) çözümlerde konveksiyon terimleri için 'bounded' önekini kullanın."],
                             fixes=[{"label": f"'{key}  {sch}' ekle", "kind": "dict", "file": "system/fvSchemes",
                                     "ops": [{"op": "set", "path": [section, key], "value": sch}]}]))
            return out
        if frel == "system/fvSolution":
            if sub and sub[0] == "solvers" or "solvers" in dpath_raw:
                transient = not steady
                fx = solver_fix_for(key, transient)
                out.append(issue("missing-solver", "error", f"'{key}' için lineer çözücü tanımlı değil",
                                 f"fvSolution → solvers içinde '{key}' alanı için çözücü ayarı yok. "
                                 + ("PIMPLE/PISO çözücüleri son düzeltici için '<alan>Final' girdisi ister." if key.endswith("Final") else ""),
                                 dict(w, path=["solvers", key], focus=f"solvers:{key}"), evidence,
                                 fixes=[{"label": f"'{key}' çözücüsünü ekle", "kind": "dict", "file": "system/fvSolution",
                                         "ops": [{"op": "set", "path": ["solvers", key], "value": fx}]}]))
                return out
            sec = sub[0] if sub else None
            defaults = {"nNonOrthogonalCorrectors": "0", "nCorrectors": "2", "nOuterCorrectors": "1", "momentumPredictor": "yes",
                        "pRefCell": "0", "pRefValue": "0", "nAlphaCorr": "2", "nAlphaSubCycles": "1", "cAlpha": "1"}
            fixes = []
            if sec and key in defaults:
                fixes.append({"label": f"{sec}/{key} = {defaults[key]} ekle", "kind": "dict", "file": "system/fvSolution",
                              "ops": [{"op": "set", "path": sub + [key], "value": defaults[key]}]})
            out.append(issue("missing-solution-entry", "error", f"fvSolution girdisi eksik: {'/'.join(sub + [key])}",
                             f"Çözücü fvSolution içinde '{key}' değerini bekliyor ('{'/'.join(sub) or 'kök'}' altında).",
                             dict(w, focus=f"solution:{'/'.join(sub + [key])}"), evidence, fixes=fixes))
            return out
        if frel and re.match(r"^[-+0-9.eE]+$", frel.split("/")[0]) and "boundaryField" in sub:
            fld = frel.split("/")[-1]
            patch = sub[sub.index("boundaryField") + 1] if len(sub) > sub.index("boundaryField") + 1 else None
            fixes = []
            if key == "value":
                cls_vec = fld in ("U", "D")
                fixes.append({"label": f"{patch}: value ekle", "kind": "dict", "file": frel,
                              "ops": [{"op": "set", "path": ["boundaryField", patch, "value"], "value": "$internalField" if True else ""}]})
            out.append(issue("missing-bc-param", "error", f"{fld} / {patch}: '{key}' parametresi eksik",
                             f"'{patch}' yamasındaki sınır koşulu '{key}' parametresini istiyor. Bu tip için gerekli tüm parametreleri girin.",
                             dict(w, field=fld, patch=patch, panel="boundary", focus=f"bc:{patch}:{fld}"), evidence, fixes=fixes))
            return out
        if frel == "system/controlDict":
            out.append(issue("missing-control", "error", f"controlDict girdisi eksik: {key}",
                             f"system/controlDict içinde '{key}' tanımlanmalı.", dict(w, focus=f"control:{key}"), evidence))
            return out
        out.append(issue("missing-entry", "error", f"'{key}' girdisi bulunamadı",
                         f"{frel or dpath_raw} sözlüğünde '{'/'.join(sub + [key])}' bekleniyordu ama yok.",
                         w, evidence))
        return out

    # --- missing patch field ---------------------------------------------------------
    m = re.search(r"Cannot find patchField entry for (\S+)", msg)
    if m:
        patch = m.group(1)
        fld = (file_rel or "").split("/")[-1] if file_rel else None
        role = T.guess_role(patch, "wall" if "wall" in patch.lower() else "patch") or "wall"
        fixes = []
        if fld and len((file_rel or "").split("/")) == 3 and os.path.exists(os.path.join(case, "constant", "regionProperties")):
            # multi-region (0/<region>/<field>): complete every region; coupling patches get the thermal coupling
            fixes.append({"label": "Bölge alanlarını tamamla (arayüzler ısıl bağlı)", "kind": "action", "action": "chtFields"})
        elif fld:
            fam = T.family(case_app(case) or "simpleFoam")
            bc = T.bc_for_role(role, fld, fam)
            fixes.append({"label": f"'{patch}' için {bc['type']} ekle ({C.ROLES.get(role, {}).get('label', role)})", "kind": "dict",
                          "file": file_rel, "ops": [{"op": "set", "path": ["boundaryField", patch], "value": bc}]})
        out.append(issue("missing-patch-bc", "error", f"{fld}: '{patch}' yaması için sınır koşulu yok",
                         f"Mesh'te '{patch}' adlı bir yama var ama {file_rel} dosyasının boundaryField bölümünde karşılığı yok. "
                         "Mesh yeniden oluşturulduğunda (snappy/import) yama adları değişmiş olabilir.",
                         dict(where, field=fld, patch=patch, panel="boundary", focus=f"bc:{patch}:{fld}"), evidence,
                         suggestions=["Sınır Koşulları panelinde yamaya bir rol atayın — tüm alanlar otomatik doldurulur."],
                         fixes=fixes))
        return out

    # --- unknown patchField type ------------------------------------------------------
    m = re.search(r"Unknown patchField type (\S+) for patch(?: type (\S+)| (\S+))?(?: of field (\S+))?", msg)
    if m:
        typ = m.group(1)
        patch = m.group(3)
        if (not patch or patch == "type") and "boundaryField" in dpath and len(dpath) > dpath.index("boundaryField") + 1:
            patch = dpath[dpath.index("boundaryField") + 1]
        fld = m.group(4) or (file_rel or "").split("/")[-1]
        u = _user_type(typ)
        if u:
            out.append(issue("unknown-bc-userlib", "error", f"'{typ}' için lib{u['lib']}.so yüklenmemiş",
                             f"'{typ}' sizin derlediğiniz lib{u['lib']}.so kütüphanesinde tanımlı, ama controlDict 'libs' listesinde "
                             f"yok; çözücü bu tipi tanımıyor.",
                             dict(where, field=fld, patch=patch, panel="boundary", focus=f"bc:{patch}:{fld}"), evidence,
                             fixes=[{"label": f"libs listesine lib{u['lib']}.so ekle", "kind": "action", "action": "ensureLibs", "libs": [u["lib"]]}]))
            return out
        valid = parse_valid_list(msg)
        near = closest(typ, valid or list(C.BC_TYPES))
        fixes = [{"label": f"Tipi '{n}' yap", "kind": "dict", "file": file_rel,
                  "ops": [{"op": "set", "path": ["boundaryField", patch, "type"], "value": n}]} for n in near[:2]]
        extra = ""
        if typ.startswith("compressible::") or "alphat" in typ:
            extra = " Sıkıştırılamaz/Boussinesq çözücülerde 'alphatJayatillekeWallFunction', sıkıştırılabilirde 'compressible::alphatWallFunction' kullanılır."
        out.append(issue("unknown-bc", "error", f"Bilinmeyen sınır koşulu tipi: {typ}",
                         f"'{patch}' yamasında ({fld}) '{typ}' tipi bu çözücü/alan için tanınmıyor. Yazım hatası olabilir "
                         f"veya bu tip ilgili kütüphane yüklenmeden kullanılamaz.{extra}",
                         dict(where, field=fld, patch=patch, panel="boundary", focus=f"bc:{patch}:{fld}"), evidence,
                         suggestions=[f"Bunu mu demek istediniz: {', '.join(near)}"] if near else [], fixes=fixes))
        return out

    # --- constraint type mismatch ----------------------------------------------------
    m = re.search(r"patch type '(\w+)' not constraint type '(\w+)'\s*\n?\s*for patch (\S+) of field (\S+)", msg)
    if m:
        ptype, ctype, patch, fld = m.groups()
        fixes = [{"label": f"{fld}/{patch} tipini '{ptype}' yap", "kind": "dict", "file": file_rel or f"0/{fld}",
                  "ops": [{"op": "set", "path": ["boundaryField", patch], "value": {"type": ptype}}]}] if ptype in C.CONSTRAINT_TYPES else []
        fixes.append({"label": f"Mesh yamasını '{ctype}' tipine çevir (boundary)", "kind": "patchType", "patch": patch, "type": ctype})
        out.append(issue("constraint-mismatch", "error", f"Yama/BC tip uyumsuzluğu: {patch}",
                         f"'{patch}' yamasının mesh tipi '{ptype}', ama {fld} alanında '{ctype}' kısıt koşulu kullanılmış. "
                         f"Kısıt koşulları (empty, symmetryPlane, wedge, cyclic) mesh yama tipiyle birebir eşleşmeli. "
                         f"2B durumlarda ön/arka yamaların mesh tipi 'empty' olmalıdır.",
                         dict(where, field=fld, patch=patch, panel="boundary", focus=f"bc:{patch}:{fld}"), evidence, fixes=fixes))
        return out

    m = re.search(r"(?:Patch type for patch|patch) (\S+) must be wall|Invalid wall function specification", msg)
    if m:
        patch = m.group(1) if m.group(1) else None
        fld = (file_rel or "").split("/")[-1]
        out.append(issue("wallfunction-nonwall", "error", f"Duvar fonksiyonu duvar olmayan yamada: {patch or ''}",
                         "Duvar fonksiyonu tipindeki sınır koşulları (nutkWallFunction, epsilonWallFunction, ...) yalnızca "
                         "mesh tipi 'wall' olan yamalarda kullanılabilir.",
                         dict(where, patch=patch, field=fld, panel="boundary"), evidence,
                         fixes=[{"label": f"'{patch}' mesh tipini wall yap", "kind": "patchType", "patch": patch, "type": "wall"}] if patch else []))
        return out

    # --- unknown model/type with valid list ------------------------------------------
    m = re.search(r"Unknown (asymmetric matrix solver|symmetric matrix solver|[\w ]*?) (?:type )?(\S+)\s*\n", msg + "\n")
    if m and ("Valid" in msg or "Unknown asymmetric" in msg):
        what, name = m.group(1).strip(), m.group(2).strip()
        valid = parse_valid_list(msg)
        near = closest(name, valid)
        text = f"'{name}' geçerli bir {what} değil."
        sugg = []
        fixes = []
        if what.startswith("asymmetric matrix solver"):
            text = (f"'{name}' yalnızca simetrik matrisler (basınç denklemi) için kullanılabilir. Hız, türbülans ve enerji "
                    "denklemleri asimetrik matris üretir; bunlar için PBiCGStab, smoothSolver veya GAMG kullanın.")
            sugg.append("U, k, epsilon, omega, T, h için: solver PBiCGStab; preconditioner DILU;  ya da  solver smoothSolver; smoother symGaussSeidel;")
        elif near:
            sugg.append(f"Bunu mu demek istediniz: {', '.join(near)}")
        if file_rel and dpath and near and not what.startswith("asym"):
            fixes.append({"label": f"'{near[0]}' olarak düzelt", "kind": "replaceValue", "file": file_rel, "from": name, "to": near[0]})
        if valid and len(valid) < 80:
            sugg.append("Geçerli seçenekler: " + ", ".join(valid[:60]))
        out.append(issue("unknown-type", "error", f"Bilinmeyen {what}: {name}", text, where, evidence, sugg, fixes))
        return out

    m = re.search(r"Unknown (?:discretisation|interpolation|div|laplacian|grad|snGrad|ddt) scheme (\S+)", msg)
    if m:
        name = m.group(1)
        valid = parse_valid_list(msg)
        near = closest(name, valid)
        out.append(issue("unknown-scheme", "error", f"Bilinmeyen şema: {name}",
                         f"fvSchemes içindeki '{name}' bu terim için geçerli değil.", dict(where, panel="schemes"), evidence,
                         [f"Bunu mu demek istediniz: {', '.join(near)}"] if near else []))
        return out

    # --- pressure reference ----------------------------------------------------------
    m = re.search(r"Unable to set reference cell for field (\S+)", msg)
    if m:
        fld = m.group(1)
        app = app or case_app(case)
        algo = C.SOLVERS.get(app or "", {}).get("algo", "SIMPLE")
        if algo not in ("SIMPLE", "PIMPLE", "PISO"):
            algo = "SIMPLE"
        out.append(issue("pref", "error", f"Basınç referansı gerekli ({fld})",
                         "Hiçbir sınırda basınç sabitlenmemiş (kapalı alan ya da tüm sınırlar hız/duvar). Bu durumda basınç "
                         "seviyesi belirsizdir; fvSolution içinde bir referans hücre ve değer verilmelidir.",
                         dict(where, file="system/fvSolution", path=[algo], panel="solution", focus=f"solution:{algo}/pRefCell"),
                         evidence, ["Çıkış varsa, çıkışa basınç (fixedValue) koşulu vermek daha doğrudur."],
                         [{"label": f"{algo}: pRefCell 0; pRefValue 0 ekle", "kind": "dict", "file": "system/fvSolution",
                           "ops": [{"op": "set", "path": [algo, "pRefCell"], "value": "0"},
                                   {"op": "set", "path": [algo, "pRefValue"], "value": "100000" if T.family(app or "") in ("comp", "buoy") else "0"}]}]))
        return out

    # --- missing files -----------------------------------------------------------------
    m = re.search(r"(?:cannot find file|Cannot open file|Cannot find file)\s*\"?([^\"\n]+?)\"?(?:\s+in directory\s+\"?([^\"\n]+?)\"?)?\s*(?:\n|$)", msg, re.I)
    if m:
        fpath = (m.group(1) or "").strip()
        dirp = (m.group(2) or "").strip()
        full = os.path.join(dirp, fpath) if dirp else fpath
        rel = full[len(case) + 1:] if full.startswith(case) else full
        fixes = []
        title = f"Dosya bulunamadı: {rel}"
        text = "Gerekli bir dosya eksik."
        sugg = []
        if "polyMesh" in full or fpath in ("points", "faces", "owner", "neighbour", "boundary"):
            title = "Mesh bulunamadı"
            text = "constant/polyMesh içinde mesh yok. Önce mesh oluşturun (blockMesh / snappyHexMesh) veya bir mesh içe aktarın."
            fixes.append({"label": "blockMesh çalıştır", "kind": "run", "steps": [{"app": "blockMesh"}]})
            where = dict(where, stage="mesh", panel="mesh")
        elif re.match(r"^0/|/0/", rel + "/") or rel.startswith("0/"):
            fld = rel.split("/")[-1]
            text = f"Başlangıç alanı '{fld}' eksik. Seçilen çözücü/türbülans modeli bu alanı gerektiriyor."
            if os.path.isdir(os.path.join(case, "0.orig")) and os.path.exists(os.path.join(case, "0.orig", fld)):
                fixes.append({"label": "0.orig klasöründen geri yükle", "kind": "action", "action": "restore0"})
            fixes.append({"label": f"'{fld}' alanını şablondan oluştur", "kind": "action", "action": "createField", "field": fld})
            where = dict(where, panel="boundary", field=fld, stage="setup")
        elif "processor" in full:
            text = "Paralel çalıştırma için vaka ayrıştırılmamış (processor* klasörleri yok ya da eksik)."
            fixes.append({"label": "decomposePar -force çalıştır", "kind": "run", "steps": [{"app": "decomposePar", "args": ["-force"]}]})
            where = dict(where, panel="parallel")
        elif "triSurface" in full:
            text = "snappyHexMesh/surfaceFeatureExtract'in istediği geometri dosyası constant/triSurface içinde yok."
            sugg.append("Geometri panelinden STL yükleyin ya da snappyHexMeshDict → geometry içindeki dosya adını düzeltin.")
            where = dict(where, panel="geometry")
            if fpath.endswith(".eMesh"):
                text = "Kenar özellik dosyası (.eMesh) yok: önce surfaceFeatureExtract çalıştırılmalı."
                fixes.append({"label": "surfaceFeatureExtract çalıştır", "kind": "run", "steps": [{"app": "surfaceFeatureExtract"}]})
        out.append(issue("missing-file", "error", title, text, dict(where, file=rel), evidence, sugg, fixes))
        return out

    # --- field not loaded / not present ------------------------------------------------------
    m = re.search(r"Cannot find (?:scalar/vector )?field (\S+)", msg)
    if m:
        fld = m.group(1)
        out.append(issue("field-not-found", "error", f"'{fld}' alanı bulunamadı",
                         f"İstenen zamanda '{fld}' alanı yok ya da yüklenmedi. postProcess fonksiyonları için alanlar '-fields ({fld})' ile "
                         "önceden yüklenmelidir; ayrıca seçilen zaman klasöründe dosyanın varlığını kontrol edin (paralel çözümde reconstructPar "
                         "yapılmamış olabilir).", dict(where, field=fld, panel="results"), evidence,
                         fixes=[{"label": "reconstructPar çalıştır", "kind": "run", "steps": [{"app": "reconstructPar"}]}]))
        return out

    # --- field file sized for another mesh ------------------------------------------------
    m = re.search(r"Size (\d+) is not equal to the expected length (\d+)", msg)
    if m:
        got, exp = int(m.group(1)), int(m.group(2))
        fld = (file_rel or "").split("/")[1] if file_rel and "/" in file_rel else (file_rel or "")
        tdir = (file_rel or "0/").split("/")[0]
        info = fld in INFO_FIELD_NAMES
        fixes = []
        if info:
            fixes.append({"label": "Mesh bilgi alanlarını (cellLevel, nSurfaceLayers…) sil", "kind": "action", "action": "deleteInfoFields", "time": tdir})
        if os.path.isdir(os.path.join(case, "0.orig")):
            fixes.append({"label": "0.orig → 0 kopyala (alanları sıfırla)", "kind": "action", "action": "restore0"})
        if not info and file_rel and dpath == ["internalField"]:
            fixes.append({"label": "İç alanı uniform değere çevir (giriş değeri ya da sıfır)", "kind": "action",
                          "action": "uniformInternal", "file": file_rel})
        out.append(issue("field-size-mismatch", "error", f"{fld}: alan boyutu mesh ile uyuşmuyor ({got} ≠ {exp})",
                         (f"{file_rel} içindeki liste {got} değer içeriyor ama mesh {exp} eleman bekliyor. Alan dosyası başka (eski) bir "
                          "mesh için yazılmış: mesh yeniden oluşturulduktan sonra eski sonuç/bilgi alanları kalmış. Bu dosya "
                          "snappyHexMesh'in yazdığı bir bilgi alanı; silinmesi güvenlidir.") if info else
                         (f"{file_rel} içindeki liste {got} değer içeriyor ama mesh {exp} eleman bekliyor. Alan dosyası başka (eski) bir "
                          "mesh için yazılmış (ör. önceki mesh'te potentialFoam, setFields ya da bir çözüm tarafından). İç alanı uniform "
                          "bir değerle yeniden oluşturun (Başlangıç panelinde \"Uniform yap\") ya da mapFields ile yeni mesh'e aktarın."),
                         dict(where, field=fld, panel="mesh" if info else ("initial" if dpath == ["internalField"] else "boundary")), evidence,
                         fixes=fixes))
        return out

    # --- $internalField macro with a nonuniform list --------------------------------------
    if "compound has already been transferred" in msg:
        fld = (file_rel or "").split("/")[-1]
        info = fld in ("cellLevel", "pointLevel", "nSurfaceLayers", "thickness", "thicknessFraction")
        fixes = [{"label": "$internalField girdilerini somut değere çevir", "kind": "action", "action": "fixInternalMacros", "file": file_rel}]
        if info:
            fixes.append({"label": "Mesh bilgi alanlarını (cellLevel, nSurfaceLayers…) sil", "kind": "action", "action": "deleteInfoFields",
                          "time": (file_rel or "0/").split("/")[0]})
        out.append(issue("internalfield-macro", "error", f"{fld}: '$internalField' makrosu liste (nonuniform) iç alanla kullanılmış",
                         f"{file_rel} dosyasında bir sınır koşulu 'value $internalField;' kullanıyor, fakat iç alan 'nonuniform List<...>' "
                         "(setFields, mapFields, potentialFoam veya mesh aracı tarafından yazılmış). OpenFOAM bir liste değerini makroyla iki "
                         "kez kopyalayamaz ve bu hatayı verir. Makroyu somut bir değerle ('uniform 0') değiştirmek yeterlidir; çözücü bu "
                         "değeri ilk adımda zaten yeniden hesaplar." +
                         (" Bu dosya snappyHexMesh'in yazdığı bir bilgi alanı; çözüm için gerekli değildir, silinebilir." if info else ""),
                         dict(where, field=fld, panel="boundary"), evidence, fixes=fixes))
        return out

    # --- syntax errors -----------------------------------------------------------------
    m = re.search(r"ill defined primitiveEntry starting at keyword '([^']+)' on line (\d+) and ending at line (\d+)", msg)
    if m:
        key, l1, l2 = m.group(1), int(m.group(2)), int(m.group(3))
        out.append(issue("syntax-semicolon", "error", f"Sözdizimi hatası: '{key}' girdisi bozuk",
                         f"'{key}' girdisi {l1}. satırda başlıyor ama {l2}. satıra kadar düzgün bitmiyor. Büyük olasılıkla ';' eksik "
                         "ya da parantez/süslü parantez dengesiz.", dict(where, line=l1, lineTo=l2, panel="files"), evidence))
        return out
    if re.search(r"Expected a '[)}]'|Unexpected end of input|wrong token type|Attempt to read beyond EOF|Bad token|"
                 r"premature end|unexpected punctuation|Duplicate entry|duplicate entry|Missing '[}\]]'|parse error", msg, re.I):
        out.append(issue("syntax", "error", "Sözdizimi hatası", "Sözlük dosyası okunamadı (parantez, ';' veya tırnak hatası). "
                         "Belirtilen satırın çevresini kontrol edin.", dict(where, panel="files"), evidence))
        return out

    # --- dimensions ---------------------------------------------------------------------
    if re.search(r"[Dd]imensions? .*(?:!=|differ|incompatible)|Different dimensions for", msg):
        out.append(issue("dimensions", "error", "Boyut (birim) uyumsuzluğu",
                         "İki terimin fiziksel boyutları uyuşmuyor. En sık neden: sıkıştırılamaz çözücülerde p kinematiktir "
                         "[0 2 -2 0 0 0 0] (Pa/ρ), sıkıştırılabilir/buoyant çözücülerde ise Pa'dır [1 -1 -2 0 0 0 0]. Ayrıca alphat, "
                         "nut gibi alanların dimensions satırını kontrol edin.", dict(where, panel="boundary"), evidence))
        return out

    # --- object registry -----------------------------------------------------------------
    m = re.search(r"request for (\w+) (\S+) from objectRegistry (\S+) failed", msg)
    if m:
        typ, name = m.group(1), m.group(2)
        hint = ""
        if name in ("nut", "k", "epsilon", "omega", "alphat"):
            hint = " Türbülans alanı eksik ya da türbülans modeli bu alanı oluşturmuyor (ör. laminer çözümde k istenmesi)."
        if name == "phi" or name.startswith("rho"):
            hint = " Fonksiyon nesnesi (ör. forces) yanlış çözücüyle ya da eksik rho ayarıyla çalışıyor olabilir: sıkıştırılamazda rho rhoInf; rhoInf 1.225; kullanın."
        out.append(issue("registry", "error", f"'{name}' nesnesi bulunamadı",
                         f"{typ} tipinde '{name}' nesnesine erişilmeye çalışıldı ama bellekte yok.{hint}", where, evidence))
        return out

    # --- parallel ---------------------------------------------------------------------------
    m = re.search(r"decomposeParDict\"? specifies (\d+) processors but job was started with (\d+) ranks", msg)
    if m:
        a, b = m.groups()
        out.append(issue("decomp-ranks", "error", f"decomposeParDict {a} parça, çalıştırma {b} işlemci",
                         f"system/decomposeParDict numberOfSubdomains = {a}, fakat mpirun -np {b} ile başlatıldı. İkisi aynı olmalı "
                         "ve decomposePar bu sayıyla yeniden çalıştırılmalı.",
                         dict(where, panel="parallel", file="system/decomposeParDict", path=["numberOfSubdomains"]), evidence,
                         fixes=[{"label": f"{b} parçaya yeniden ayrıştır", "kind": "action", "action": "decompose", "np": int(b)}]))
        return out
    m = re.search(r"number of processor directories = (\d+) is not equal to the number of processors = (\d+)", msg, re.I)
    if m:
        a, b = m.groups()
        out.append(issue("decomp-mismatch", "error", "Ayrıştırma sayısı uyuşmuyor",
                         f"Vaka {a} parçaya ayrılmış ama {b} işlemciyle çalıştırılıyor.", dict(where, panel="parallel"), evidence,
                         fixes=[{"label": f"decomposePar -force ({b} parça)", "kind": "action", "action": "decompose", "np": int(b)}]))
        return out
    if "already decomposed" in msg.lower() or "Case is already decomposed" in msg:
        out.append(issue("already-decomposed", "warning", "Vaka zaten ayrıştırılmış", "decomposePar'ı -force ile çalıştırın.",
                         dict(where, panel="parallel"), evidence,
                         fixes=[{"label": "decomposePar -force", "kind": "run", "steps": [{"app": "decomposePar", "args": ["-force"]}]}]))
        return out

    # --- snappy / meshing ---------------------------------------------------------------------
    m = re.search(r"(?:Point|location) \(([^)]*)\) is not inside the mesh|locationInMesh.*(?:outside|not inside)", msg)
    if m or "is not inside the mesh or on a face or edge" in msg:
        out.append(issue("snappy-location", "error", "locationInMesh mesh dışında",
                         "snappyHexMeshDict → locationInMesh noktası arka plan (blockMesh) kutusunun dışında ya da bir yüzün/kenarın "
                         "tam üzerinde. Nokta akışkan bölgesinin içinde ve bir hücre yüzeyine denk gelmeyecek şekilde (ör. 0.0123 gibi "
                         "rastgele ofsetle) seçilmeli.", dict(where, stage="mesh", panel="mesh", file="system/snappyHexMeshDict",
                                                              path=["castellatedMeshControls", "locationInMesh"], focus="snappy:locationInMesh"),
                         evidence, fixes=[{"label": "Konumu otomatik bul", "kind": "action", "action": "autoLocation"}]))
        return out
    if re.search(r"(Inconsistent number of faces between block pair|does not have neighbour cell|inward-pointing|negative volume|"
                 r"Block \d+ .*(inside-out|has inward))", msg, re.I):
        out.append(issue("blockmesh-topology", "error", "blockMesh blok tanımı hatalı",
                         "Blok köşe sıralaması (sağ el kuralı) ya da yüz tanımları tutarsız. Köşeler alt yüzde saat yönünün tersine, "
                         "sonra üst yüzde aynı sırayla verilmelidir; ortak yüzler aynı köşe numaralarını kullanmalıdır.",
                         dict(where, stage="mesh", panel="mesh", file="system/blockMeshDict"), evidence))
        return out

    # --- function objects / libs --------------------------------------------------------------
    m = re.search(r"Unknown (?:function|fvOption|fv::option|RASModel|LESModel|[\w:]*Model) type (\S+)", msg)
    if m and _user_type(m.group(1)):
        u = _user_type(m.group(1))
        out.append(issue("unknown-userlib", "error", f"'{m.group(1)}' için lib{u['lib']}.so yüklenmemiş",
                         f"'{m.group(1)}' sizin derlediğiniz lib{u['lib']}.so içinde; kütüphane 'libs' ile yüklenmeden kullanılamaz.",
                         dict(where, panel="control"), evidence,
                         fixes=[{"label": f"libs listesine lib{u['lib']}.so ekle", "kind": "action", "action": "ensureLibs", "libs": [u["lib"]]}]))
        return out
    m = re.search(r"Unknown function type (\S+)", msg)
    if m:
        name = m.group(1)
        valid = parse_valid_list(msg)
        near = closest(name, valid)
        out.append(issue("unknown-fo", "error", f"Bilinmeyen fonksiyon nesnesi: {name}",
                         "controlDict → functions içinde tanımsız bir fonksiyon nesnesi tipi var ya da gerekli kütüphane 'libs' ile yüklenmemiş.",
                         dict(where, panel="control"), evidence, [f"Bunu mu demek istediniz: {', '.join(near)}"] if near else []))
        return out
    m = re.search(r"Could not load \"?([^\"\n]+)\"?", msg)
    if m:
        out.append(issue("lib-load", "warning", f"Kütüphane yüklenemedi: {m.group(1)}",
                         "libs (...) içindeki kütüphane adı yanlış ya da kurulu değil.", where, evidence))
        return out

    # --- thermo -----------------------------------------------------------------------------------
    if re.search(r"Maximum number of iterations exceeded", msg) and ("thermo" in (F["function"] or "") or "T(" in msg or "species" in (F["function"] or "")):
        out.append(issue("thermo-T", "error", "Sıcaklık hesaplanamadı (enerji denklemi ıraksadı)",
                         "Enerjiden sıcaklığa dönüşüm yakınsamadı: çözüm ıraksıyor ya da negatif/çok büyük sıcaklıklar oluştu. "
                         "Genellikle çok büyük zaman adımı, kötü başlangıç alanı ya da hatalı enerji sınır koşulundan kaynaklanır.",
                         dict(where, panel="solution"), evidence,
                         ["Zaman adımını / maxCo'yu düşürün", "Enerji (h/e) için gevşetme katsayısını 0.5-0.7'ye çekin",
                          "Kararlı çözümde 1. derece (upwind) şemalarla başlayın", "T sınır koşullarını ve başlangıç değerini kontrol edin"]))
        return out
    if re.search(r"Maximum number of iterations exceeded", msg):
        out.append(issue("maxiter", "error", "Yinelemeli işlem yakınsamadı",
                         "Bir iç döngü (ör. lineer çözücü veya MULES) azami iterasyona ulaştı; büyük olasılıkla çözüm ıraksıyor.",
                         where, evidence))
        return out
    m = re.search(r"Negative initial temperature|negative (?:temperature|density)|T0: ([-0-9.eE]+)", msg)
    if m:
        out.append(issue("negative-T", "error", "Negatif sıcaklık / yoğunluk", "Çözüm fiziksel olmayan değerlere ulaştı (ıraksama).",
                         where, evidence))
        return out

    # generic
    first = msg.splitlines()[0] if msg else "Bilinmeyen hata"
    out.append(issue("fatal", "error", "OpenFOAM ölümcül hata", first + (f" (dosya: {file_rel})" if file_rel else ""),
                     where, evidence))
    return out


# ---------------------------------------------------------------------------
# divergence / run-time behaviour analysis
# ---------------------------------------------------------------------------

def analyze_run(case, mon, rc, app=None, mesh_cache=None):
    """mon: LogMonitor (complete or partial)."""
    app = app or mon.app
    out = meshdiag.analyze(case, app, mon)   # snappy / mesh-specific issues (server/meshdiag.py)
    # fatal errors
    for f in mon.fatal[-2:]:
        out.extend(analyze_fatal(case, f["text"], app, f["line"]))
    crashed = bool(mon.signals) or (rc is not None and rc < 0)
    sig = mon.signals[-1]["text"] if mon.signals else (f"signal {-rc}" if rc and rc < 0 else "")
    # native Windows: an FPE/abort of a solver exits with a positive code (3, 0xC00000xx...) and prints nothing
    # into the log, so neither a FATAL block nor a signal line exists. Treat it as a crash.
    unexpected = (not crashed and not mon.fatal and rc is not None and rc > 0 and bool(app) and app.endswith("Foam")
                  and rc not in (137,))
    if unexpected:
        crashed = True
        sig = f"çıkış kodu {rc}" + (f" = 0x{rc:X}" if rc > 255 else "")
    if (rc in (137, -9) or "Killed" in sig) and not mon.fatal:
        out.append(issue("oom", "error", "İşlem sonlandırıldı (bellek yetersiz olabilir)",
                         "Süreç SIGKILL ile öldürüldü. WSL/Linux bellek yetersizliğinde (OOM) bunu yapar. Hücre sayısını azaltın, "
                         "paralel çalıştırın ya da WSL bellek sınırını (.wslconfig) artırın." if os.name != "nt" else
                         "Süreç dışarıdan sonlandırıldı (bellek yetersizliği olabilir). Hücre sayısını azaltın ya da diğer "
                         "programları kapatın.", {"stage": "run", "panel": "run"}))
        return out
    diverged = crashed and ("Floating point" in sig or "sigFpe" in sig or "SIGFPE" in sig or "FPE" in sig
                            or any("sigFpe" in s["text"] for s in mon.signals))
    res_info = residual_analysis(mon)
    if diverged or (crashed and not mon.fatal):
        out.append(divergence_issue(case, mon, res_info, app, mesh_cache, sig, exit_code=rc if unexpected else None))
    elif res_info.get("diverging"):
        out.append(divergence_issue(case, mon, res_info, app, mesh_cache, None, warning=True))
    # Courant
    if mon.co:
        comax = max(x[2] for x in mon.co[-50:])
        fam = T.family(app or "")
        algo = C.SOLVERS.get(app or "", {}).get("algo")
        lim = 1.0 if algo == "PISO" or app in ("icoFoam", "pisoFoam") else 5.0
        if comax > lim:
            out.append(issue("courant", "warning" if not diverged else "error", f"Courant sayısı yüksek (maks {comax:.3g})",
                             f"{app or 'Çözücü'} için Courant sayısı {lim:g} altında tutulmalı. Yüksek Courant ıraksamaya ve "
                             "doğruluk kaybına yol açar.", {"stage": "run", "panel": "control", "file": "system/controlDict",
                                                           "path": ["deltaT"], "focus": "control:deltaT"},
                             suggestions=["deltaT'yi azaltın", "adjustTimeStep yes; maxCo 0.5-0.9; kullanın",
                                          "Yüksek hızlı bölgedeki küçük hücreleri kontrol edin"],
                             fixes=[{"label": "deltaT'yi yarıya indir", "kind": "action", "action": "halveDeltaT"},
                                    {"label": "adjustTimeStep + maxCo 0.8", "kind": "dict", "file": "system/controlDict",
                                     "ops": [{"op": "set", "path": ["adjustTimeStep"], "value": "yes"},
                                             {"op": "set", "path": ["maxCo"], "value": "0.8"}]}]))
    # bounding
    for f, n in mon.bounding.items():
        if n >= 5:
            last = mon.bounding_last.get(f, {})
            out.append(issue(f"bounding-{f}", "warning", f"'{f}' sınırlandırılıyor ({n} kez)",
                             f"'{f}' alanında negatif değerler oluşuyor ve OpenFOAM bunları kırpıyor (bounding). Son: min {last.get('min')}. "
                             "Başlangıçta birkaç kez normaldir; sürekli oluyorsa türbülans çözümü sağlıksızdır.",
                             {"stage": "run", "panel": "schemes", "field": f, "logLine": last.get("line")},
                             suggestions=["Türbülans terimleri için 'bounded Gauss upwind' ile başlayın",
                                          "Giriş k/ε/ω değerlerini türbülans hesaplayıcıyla kontrol edin",
                                          "Mesh kalitesini (çarpıklık, ortogonalsizlik) kontrol edin",
                                          f"'{f}' için gevşetme katsayısını 0.5-0.7'ye düşürün"]))
    # continuity
    if len(mon.cont) > 30:
        last = mon.cont[-1]
        if abs(last[1]) > 1e-2:
            out.append(issue("continuity", "warning", "Süreklilik hatası yüksek",
                             f"Zaman adımı süreklilik hatası (sum local = {last[1]:.3g}) yüksek. Basınç denklemi yeterince çözülmüyor.",
                             {"stage": "run", "panel": "solution"},
                             suggestions=["Basınç toleransını küçültün (1e-6..1e-7)", "nNonOrthogonalCorrectors 1-2 yapın (kötü mesh)",
                                          "PIMPLE'da nCorrectors'ı artırın"]))
    # steady convergence
    if mon.ended and C.SOLVERS.get(app or "", {}).get("steady") and not mon.converged and res_info.get("last"):
        worst = max(res_info["last"].items(), key=lambda kv: kv[1])
        if worst[1] > 1e-3:
            out.append(issue("not-converged", "info", "Çözüm yakınsamadan bitti",
                             f"endTime'a ulaşıldı ama residualControl kriterleri sağlanmadı. En yüksek son residual: {worst[0]} = {worst[1]:.2g}.",
                             {"stage": "run", "panel": "control"},
                             suggestions=["endTime'ı artırıp latestTime'dan devam edin", "Kuvvet/debi gibi büyüklüklerin oturup oturmadığını grafikten izleyin",
                                          "Gevşetme katsayılarını ve şemaları gözden geçirin"]))
    if mon.converged:
        out.append(issue("converged", "info", "Çözüm yakınsadı", mon.converged["text"], {"stage": "run", "logLine": mon.converged["line"]}))
    # snappy layer coverage
    if mon.layer_table and not any(i["id"] == "snappy-layer-coverage" for i in out):
        bad = [r for r in mon.layer_table if r["percent"] < 80 and r["faces"] > 0]
        if bad:
            out.append(issue("layers", "warning", "Sınır tabakası kapsaması düşük",
                             "snappyHexMesh şu yamalarda istenen katmanları büyük ölçüde ekleyemedi: " +
                             ", ".join(f"{r['patch']} (%{r['percent']:.0f})" for r in bad),
                             {"stage": "mesh", "panel": "mesh", "focus": "snappy:layers"},
                             suggestions=["featureAngle'ı artırın (ör. 120-180)", "relativeSizes true ile finalLayerThickness 0.3-0.5 deneyin",
                                          "minThickness'ı azaltın", "maxThicknessToMedialRatio'yu 0.5'e çıkarın",
                                          "nRelaxIter ve nLayerIter'ı artırın", "meshQualityControls'u (relaxed) gevşetin"]))
    if any("No times selected" in w["text"] for w in mon.warnings):
        out.append(issue("no-times", "warning", "İşlenecek zaman bulunamadı (No times selected)",
                         "Bu araç (ör. reconstructPar) işlenecek bir zaman klasörü bulamadı. Genellikle çözücü yeni bir sonuç yazmadığında olur: "
                         "endTime, writeInterval'ın tam katı değilse son durum diske yazılmaz. reconstructPar ayrıca varsayılan olarak 0 zamanını atlar.",
                         {"stage": "run", "panel": "control", "file": "system/controlDict", "path": ["writeInterval"]},
                         suggestions=["Kontrol panelinde writeInterval'ı endTime'ın böleni yapın", "Çalışırken 'Yaz ve durdur' ile sonucu kaydedin"]))
    if mon.warnings:
        fw = [w for w in mon.warnings if "PWD is not the cwd" not in w["text"] and "allowSystemOperations" not in w["text"]]
        if fw:
            first = fw[0]["text"].splitlines()
            out.append(issue("warnings", "info", f"{len(fw)} OpenFOAM uyarısı",
                             " ".join(x.strip() for x in first[1:4])[:400], {"stage": "run", "logLine": fw[0]["line"]}))
    return out


def residual_analysis(mon):
    info = {"last": {}, "diverging": False, "firstBad": None, "worst": None}
    for f, lst in mon.res.items():
        if not lst:
            continue
        vals = np.array([x[1] for x in lst], float)
        info["last"][f] = float(vals[-1])
        if np.isnan(vals).any():
            i0 = int(np.nonzero(np.isnan(vals))[0][0])
            info["diverging"] = True
            info["firstBad"] = {"field": f, "tIndex": lst[i0][0], "time": mon.times[lst[i0][0]] if lst[i0][0] < len(mon.times) else None,
                                "value": float("nan")}
            continue
        if len(vals) > 20:
            pos = vals[vals > 0]
            floor = max(float(pos.min()) if len(pos) else 1e-12, 1e-12)
            mn = np.maximum(np.minimum.accumulate(vals), floor)
            ratio = vals / mn
            # a genuine blow-up: residual grows by >1e3 from its best value AND stays large
            idx = np.nonzero(((ratio > 1e3) & (vals > 0.1)) | (vals > 10))[0]
            if len(idx) and (vals[-1] > 0.1 or vals[-1] > 1e3 * mn[-1]):
                i0 = int(idx[0])
                t = lst[i0][0]
                if info["firstBad"] is None or t < info["firstBad"]["tIndex"]:
                    info["firstBad"] = {"field": f, "tIndex": t, "time": mon.times[t] if t < len(mon.times) else None,
                                        "value": float(vals[i0])}
                info["diverging"] = True
    return info


def divergence_issue(case, mon, res_info, app, mesh_cache, sig, warning=False, exit_code=None):
    where = {"stage": "run", "panel": "run"}
    lines = []
    sugg = []
    t_last = mon.times[-1] if mon.times else None
    no_iter = exit_code is not None and not mon.times
    if exit_code is not None:
        if no_iter:
            lines.append(f"Çözücü ilk zaman adımı tamamlanmadan çöktü (çıkış kodu {exit_code}); logda hata mesajı yok.")
            lines.append("Windows'ta bu genellikle kayan nokta istisnasıdır (sıfıra bölme / taşma): başlangıç alanları veya sınır koşulları "
                         "fiziksel değil (sıfır k/ε/ω, sıfır uzunluk ölçeği, uyumsuz değer).")
            sugg.append("Başlangıç ve sınır koşullarını (özellikle k, epsilon/omega, nut, T, p) ve birimlerini kontrol edin.")
            sugg.append("Ön kontrol/Teşhis panelindeki sınır koşulu uyarılarına bakın; gerekirse potentialFoam ile başlayın.")
        else:
            lines.append(f"Çözücü beklenmedik şekilde çöktü (çıkış kodu {exit_code}) — {t_last} zamanında, logda hata mesajı yok. "
                         "Windows'ta bu genellikle kayan nokta istisnasıdır, yani çözüm ıraksamıştır.")
    elif sig:
        lines.append(f"Çözücü {t_last if t_last is not None else '?'} zamanında çöktü ({sig}).")
    else:
        lines.append("Residual'lar hızla büyüyor — çözüm ıraksama eğiliminde.")
    fb = res_info.get("firstBad")
    if fb:
        lines.append(f"İlk sapma: '{fb['field']}' residual'ı t={fb['time']} civarında patladı (değer {fb['value']:.3g}).")
        where["field"] = fb["field"]
    # stack trace hints (only from real stack frames of a crash)
    if sig and exit_code is None:
        stack = "\n".join(l for l in mon.last_lines if l.lstrip().startswith("#")) + " ".join(s["text"] for s in mon.signals)
        # the last solver line before the crash tells which equation was being solved
        last_solve = next((l for l in reversed(mon.last_lines) if "Solving for" in l), "")
        mm = re.search(r"Solving for (\S+),", last_solve)
        if re.search(r"GAMG|PCG|PBiCG|pEqn|p_rgh|Pstream", stack) or (mm and mm.group(1).startswith("p")):
            lines.append("Çökme basınç denklemi çözülürken oldu.")
        elif mm:
            lines.append(f"Çökmeden hemen önce '{mm.group(1)}' denklemi çözülüyordu.")
        if re.search(r"kEpsilon|kOmega|SpalartAllmaras|nutk|WallFunction|TurbulenceModels|divide", stack):
            lines.append("Çökme türbülans modeli içinde oldu (çoğunlukla k/ε/ω'nın sıfır veya negatif olması → sıfıra bölme).")
            sugg.append("k, epsilon/omega başlangıç ve giriş değerlerinin sıfırdan büyük olduğundan emin olun (türbülans hesaplayıcı).")
        if re.search(r"thermo|species|heThermo", stack):
            lines.append("Çökme termofiziksel hesaplamada oldu (negatif T/ρ).")
    # Courant
    if mon.co:
        comax = mon.co[-1][2]
        if comax > 1:
            lines.append(f"Son Courant sayısı maks = {comax:.3g}.")
            sugg.append("Zaman adımını küçültün / maxCo'yu 0.5'e düşürün.")
    # location of extremes
    loc = None
    for key in ("max(mag(U))", "max(U)", "min(p)", "max(p)", "min(p_rgh)", "max(p_rgh)"):
        if key in mon.minmax:
            mm = mon.minmax[key]
            loc = {"key": key, **mm}
            break
    if loc is None:
        loc = extreme_from_fields(case, mesh_cache)
    if loc:
        near = nearest_patch(case, loc["location"], mesh_cache)
        where.update({"location": loc["location"], "cell": loc.get("cell")})
        txt = f"Sorunlu bölge: {loc['key']} = {loc['value']:.4g}, hücre {loc.get('cell')} konumu ({', '.join(f'{x:.4g}' for x in loc['location'])})"
        if near:
            where["nearPatch"] = near["patch"]
            txt += f" — en yakın sınır '{near['patch']}' ({near['distance']:.3g} m)."
        lines.append(txt)
        sugg.append("3B görünümde işaretli konuma bakın: bu bölgedeki hücre kalitesini (checkMesh) ve yakındaki sınır koşulunu kontrol edin.")
    sugg += ["Önce 1. derece (upwind) şemalarla başlayıp sonra 2. dereceye geçin (Şemalar → 'Kararlı' preset)",
             "Kararlı çözümde gevşetme katsayılarını düşürün (U 0.5-0.7, p 0.3)",
             "checkMesh ile mesh kalitesini denetleyin; yüksek ortogonalsizlikte laplacian 'limited corrected 0.33' kullanın",
             "potentialFoam ile başlangıç alanı oluşturun"]
    fixes = [{"label": "Kararlı (1. derece) şemalara geç", "kind": "action", "action": "schemesPreset", "preset": "robust"},
             {"label": "checkMesh çalıştır", "kind": "run", "steps": [{"app": "checkMesh", "args": ["-allGeometry", "-allTopology", "-writeSets", "vtk"]}]}]
    if mon.co and max(x[2] for x in mon.co[-20:]) > 1 and not C.SOLVERS.get(app or "", {}).get("steady"):
        fixes.insert(0, {"label": "deltaT'yi yarıya indir", "kind": "action", "action": "halveDeltaT"})
        fixes.insert(1, {"label": "adjustTimeStep yes; maxCo 0.5", "kind": "dict", "file": "system/controlDict",
                         "ops": [{"op": "set", "path": ["adjustTimeStep"], "value": "yes"}, {"op": "set", "path": ["maxCo"], "value": "0.5"}]})
    if loc:
        fixes.insert(0, {"label": "Konumu 3B görünümde göster", "kind": "action", "action": "showLocation", "location": loc["location"]})
    title = ("Çözüm ıraksadı" if not warning else "Iraksama belirtisi")
    if exit_code is not None:
        title = f"Çözücü beklenmedik şekilde çöktü (çıkış kodu {exit_code})"
    return issue("divergence", "warning" if warning else "error", title,
                 " ".join(lines), where, "\n".join(mon.last_lines[-25:]), sugg, fixes)


def extreme_from_fields(case, mesh_cache):
    if mesh_cache is None:
        return None
    try:
        import polymesh as pm
        times = pm.time_dirs(case)
        if not times:
            return None
        t = times[-1]
        mesh = mesh_cache.mesh(case)
        for name in ("U",):
            if os.path.exists(os.path.join(case, t, name)) or os.path.exists(os.path.join(case, t, name + ".gz")):
                f = mesh_cache.field(case, t, name, mesh)
                mag = np.sqrt((f.internal ** 2).sum(1)) if f.internal.ndim == 2 else np.abs(f.internal)
                i = int(np.argmax(mag))
                cc = mesh.cell_centres()[i]
                return {"key": f"max(mag({name})) @t={t}", "value": float(mag[i]), "cell": i, "location": cc.tolist()}
    except Exception:  # noqa
        return None
    return None


def nearest_patch(case, loc, mesh_cache):
    if mesh_cache is None or loc is None:
        return None
    try:
        mesh = mesh_cache.mesh(case)
        fc = mesh.face_centres()
        best = None
        p = np.asarray(loc, float)
        for b in mesh.boundary:
            if b["nFaces"] == 0 or b["type"] in ("empty", "processor"):
                continue
            c = fc[b["startFace"]:b["startFace"] + b["nFaces"]]
            d = float(np.min(np.linalg.norm(c - p, axis=1)))
            if best is None or d < best["distance"]:
                best = {"patch": b["name"], "distance": d}
        return best
    except Exception:  # noqa
        return None


# ---------------------------------------------------------------------------
# checkMesh interpretation
# ---------------------------------------------------------------------------

def analyze_checkmesh(case, cm):
    out = []
    s = cm.get("stats", {})
    no = s.get("maxNonOrtho")
    if no is not None:
        if no > 80:
            out.append(issue("cm-nonortho", "error", f"Çok yüksek ortogonalsizlik ({no:.1f}°)",
                             "80° üzeri ortogonalsizlik çözümü kararsız kılar. Mesh'i iyileştirin; olmuyorsa laplacian/snGrad şemalarını "
                             "'limited corrected 0.33' yapın ve nNonOrthogonalCorrectors 2-3 kullanın.",
                             {"stage": "mesh", "panel": "mesh"},
                             fixes=[{"label": "Şemaları kötü mesh'e uyarla", "kind": "action", "action": "nonOrthoFix"}]))
        elif no > 70:
            out.append(issue("cm-nonortho", "warning", f"Yüksek ortogonalsizlik ({no:.1f}°)",
                             "70° üzeri için: laplacian 'Gauss linear limited corrected 0.5', snGrad 'limited corrected 0.5', "
                             "nNonOrthogonalCorrectors 1-2 önerilir.", {"stage": "mesh", "panel": "schemes"},
                             fixes=[{"label": "Şemaları kötü mesh'e uyarla", "kind": "action", "action": "nonOrthoFix"}]))
    sk = s.get("maxSkewness")
    if sk is not None and sk > 4:
        out.append(issue("cm-skew", "warning" if sk < 20 else "error", f"Yüksek çarpıklık ({sk:.2f})",
                         "Çarpık hücreler interpolasyon hatası üretir. Gradyan şeması olarak 'cellLimited Gauss linear 1' kullanın; "
                         "snappy'de maxInternalSkewness/maxBoundarySkewness değerlerini sıkılaştırın.",
                         {"stage": "mesh", "panel": "mesh"}))
    ar = s.get("maxAspectRatio")
    if ar is not None and ar > 1000:
        out.append(issue("cm-ar", "info", f"Yüksek en-boy oranı ({ar:.0f})",
                         "Sınır tabakası hücrelerinde normaldir; çekirdek akış bölgesinde ise çözümü yavaşlatır.", {"stage": "mesh"}))
    mv = s.get("minVolume")
    if mv is not None and mv <= 0:
        out.append(issue("cm-negvol", "error", "Negatif/sıfır hacimli hücre",
                         "Mesh geçersiz: negatif hacimli hücreler var. Mesh yeniden oluşturulmalı (blockMesh köşe sırası, snappy kalite ayarları).",
                         {"stage": "mesh", "panel": "mesh"}))
    for f in cm.get("failed", []):
        out.append(issue("cm-failed", "error" if "negative" in f.lower() or "wrong" in f.lower() else "warning",
                         "checkMesh: " + f.strip("* ").split(".")[0][:80], f, {"stage": "mesh", "panel": "mesh"}))
    if cm.get("ok"):
        out.append(issue("cm-ok", "info", "Mesh kontrolü başarılı", "checkMesh tüm testleri geçti.", {"stage": "mesh"}))
    if cm.get("sets"):
        out.append(issue("cm-sets", "info", "Sorunlu hücre/yüz kümeleri yazıldı",
                         "checkMesh sorunlu elemanları kümeler halinde yazdı; Mesh panelinde 3B olarak görüntüleyebilirsiniz: " +
                         ", ".join(f"{n} ({c})" for c, n in cm["sets"]), {"stage": "mesh", "panel": "mesh"}))
    return out
