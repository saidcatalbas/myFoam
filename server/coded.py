"""Coded (dynamicCode) entries: codedFixedValue/codedMixed BCs, `coded` function objects and coded fvOptions.

OpenFOAM compiles these itself the first time the entry is read. myFoam edits the C++ blocks (#{ … #}), offers
ready snippets, test-compiles without running the solver, and maps g++ errors back to the user's own lines.

Line mapping: OpenFOAM prefixes each block with `#line <line of the key> "<file>/<dict path>"`, where the block starts
with the remainder of the `#{` line. myFoam shows the block without that (empty) first line, so an error reported at
line R belongs to editor line R - keyLine.
"""

from __future__ import annotations

import os
import re
import textwrap

import foamdict as fd

BC_TYPES = {"codedFixedValue", "codedMixed"}
FVOPT_TYPES = {"scalarCodedSource", "vectorCodedSource", "tensorCodedSource", "symmTensorCodedSource", "sphericalTensorCodedSource"}
CODE_KEYS = {
    "bc": ["code", "codeInclude", "localCode", "codeOptions", "codeLibs"],
    "fo": ["codeExecute", "codeWrite", "codeRead", "codeEnd", "codeData", "codeInclude", "codeOptions", "codeLibs"],
    "fvOption": ["codeAddSup", "codeCorrect", "codeConstrain", "codeInclude", "codeOptions", "codeLibs"],
}
KEY_HELP = {
    "code": "updateCoeffs() içinde her adımda çalışır. Değeri operator==(…) ile atayın (codedMixed: refValue(), refGrad(), valueFraction()).",
    "codeInclude": "Ek #include satırları (ör. #include \"fvCFD.H\").",
    "localCode": "Yardımcı fonksiyonlar (sınıf dışında, ad alanı içinde).",
    "codeOptions": "Derleyici seçenekleri (Make/options EXE_INC gibi): -I$(LIB_SRC)/meshTools/lnInclude",
    "codeLibs": "Bağlanacak kütüphaneler (Make/options LIB_LIBS gibi): -lmeshTools",
    "codeExecute": "Her execute adımında (varsayılan: her zaman adımı) çalışır.",
    "codeWrite": "Her yazma zamanında çalışır.",
    "codeRead": "Sözlük okunduğunda (başta ve değişiklikte) çalışır.",
    "codeEnd": "Çalıştırma bittiğinde bir kez çalışır.",
    "codeData": "Sınıf üyesi değişken bildirimleri (ör. scalar toplam_;).",
    "codeAddSup": "Denkleme kaynak ekler: eqn (fvMatrix) ve fieldi kullanılabilir. Hacimsel kaynak S için: eqn += S*mesh_.V() değil, eqn.source() -= S*V.",
    "codeCorrect": "Çözümden sonra alanı düzeltmek için (genellikle boş).",
    "codeConstrain": "Denklemi çözmeden önce kısıtlamak için (genellikle boş).",
}

SNIPPETS = {
    "bc": [
        {"id": "parabolic", "label": "Parabolik giriş profili (kanal/boru)", "field": "vector", "key": "code", "text": """\
// Parabolik hız profili: U(y) = Umax * (1 - (y - yc)^2 / h^2)
const scalar Umax = 1.0;      // maksimum hız [m/s]
const scalar yc = 0.0;        // kanal ortası [m]
const scalar h = 0.05;        // yarı yükseklik [m]
const vectorField& Cf = patch().Cf();
vectorField Up(Cf.size(), Zero);
forAll(Cf, i)
{
    const scalar eta = (Cf[i].y() - yc)/h;
    Up[i] = vector(Umax*max(0.0, 1.0 - sqr(eta)), 0, 0);
}
operator==(Up);"""},
        {"id": "ramp", "label": "Zamanla rampa (yumuşak başlangıç)", "field": "vector", "key": "code", "text": """\
// Değer 0'dan hedefe tRamp saniyede doğrusal yükselir
const scalar t = this->db().time().value();
const scalar tRamp = 1.0;              // rampa süresi [s]
const vector Utarget(10, 0, 0);        // hedef hız [m/s]
operator==(min(t/tRamp, 1.0)*Utarget);"""},
        {"id": "pulse", "label": "Sinüzoidal pulsasyon (skaler, ör. basınç)", "field": "scalar", "key": "code", "text": """\
// p(t) = p0 + A sin(2 pi f t)
const scalar t = this->db().time().value();
const scalar p0 = 0;       // ortalama değer
const scalar A = 10;       // genlik
const scalar f = 5;        // frekans [Hz]
operator==(p0 + A*sin(constant::mathematical::twoPi*f*t));"""},
        {"id": "pulseVec", "label": "Sinüzoidal pulsasyon (vektör hız)", "field": "vector", "key": "code", "text": """\
const scalar t = this->db().time().value();
const vector U0(1, 0, 0);          // ortalama hız
const scalar amp = 0.2;            // bağıl genlik
const scalar f = 2;                // frekans [Hz]
operator==(U0*(1 + amp*sin(constant::mathematical::twoPi*f*t)));"""},
        {"id": "radial", "label": "Merkez etrafında dönen akış (girdap girişi)", "field": "vector", "key": "code", "text": """\
const vector axis(0, 0, 1);        // dönme ekseni
const point origin(0, 0, 0);       // eksen noktası
const scalar omega = 10;           // açısal hız [rad/s]
const scalar Uax = 2;              // eksenel hız [m/s]
const vectorField r(patch().Cf() - origin);
operator==(omega*(axis ^ r) + Uax*axis);"""},
        {"id": "fromField", "label": "Başka bir alandan değer okuma (ör. T'ye bağlı)", "field": "any", "key": "code", "text": """\
// Aynı yamadaki başka bir alanın değeri
const fvPatchScalarField& Tp = patch().lookupPatchField<volScalarField, scalar>("T");
// Örnek: sıcaklığa bağlı değer
operator==(1e-3*(Tp - 300));"""},
        {"id": "mixedConv", "label": "codedMixed: taşınım (Robin) koşulu", "field": "scalar", "key": "code", "text": """\
// q = h (Tinf - T)  →  mixed: refValue = Tinf, valueFraction = h/(h + k*deltaCoeffs)
const scalar hc = 10;        // ısı taşınım katsayısı [W/m2K]
const scalar Tinf = 300;     // ortam sıcaklığı [K]
const scalar kappa = 0.6;    // iletim katsayısı [W/mK]
const scalarField& dc = patch().deltaCoeffs();
this->refValue() = Tinf;
this->refGrad() = 0;
this->valueFraction() = hc/(hc + kappa*dc);"""},
    ],
    "fo": [
        {"id": "maxU", "label": "Her adımda maksimum hızı yaz", "key": "codeExecute", "text": """\
const volVectorField& U = mesh().lookupObject<volVectorField>("U");
Info<< "max|U| = " << max(mag(U)).value() << endl;"""},
        {"id": "avgP", "label": "Hacim ortalamalı basınç", "key": "codeExecute", "text": """\
const volScalarField& p = mesh().lookupObject<volScalarField>("p");
const scalar pAvg = gSum(p.primitiveField()*mesh().V())/gSum(mesh().V());
Info<< "hacim ortalaması p = " << pAvg << endl;"""},
        {"id": "flux", "label": "Yama debisi (phi toplamı)", "key": "codeExecute", "text": """\
const surfaceScalarField& phi = mesh().lookupObject<surfaceScalarField>("phi");
const label patchi = mesh().boundaryMesh().findPatchID("outlet");   // yama adı
if (patchi >= 0)
{
    Info<< "outlet debisi = " << gSum(phi.boundaryField()[patchi]) << endl;
}"""},
        {"id": "writeField", "label": "Yeni alan hesapla ve yaz (ör. |U|²)", "key": "codeWrite", "text": """\
const volVectorField& U = mesh().lookupObject<volVectorField>("U");
volScalarField magSqrU
(
    IOobject("magSqrU", mesh().time().timeName(), mesh(), IOobject::NO_READ, IOobject::NO_WRITE),
    magSqr(U)
);
magSqrU.write();"""},
    ],
    "fvOption": [
        {"id": "heat", "label": "Sabit hacimsel ısı kaynağı (h veya T denklemi)", "key": "codeAddSup", "text": """\
// Hacimsel kaynak S [W/m3 (h) veya K/s (T)] — OpenFOAM kuralı: eqn.source() = -S*V
const scalar S = 1e3;
const scalarField& V = mesh_.V();
scalarField& src = eqn.source();
src -= S*V;"""},
        {"id": "timeHeat", "label": "Zamana bağlı ısı kaynağı", "key": "codeAddSup", "text": """\
const scalar t = mesh_.time().value();
const scalar S = 1e3*(1 + sin(constant::mathematical::twoPi*0.5*t));
eqn.source() -= S*mesh_.V();"""},
        {"id": "body", "label": "Hacim kuvveti (U denklemi, vectorCodedSource)", "key": "codeAddSup", "text": """\
// Birim kütle başına sabit kuvvet f [m/s2]
const vector f(1, 0, 0);
eqn.source() -= f*mesh_.V();"""},
    ],
}


# ---------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------

def _first_time(case):
    if os.path.isdir(os.path.join(case, "0")):
        return "0"
    import polymesh as pm
    t = pm.time_dirs(case)
    return t[0] if t else None


def _vol_fields(case, t):
    out = []
    d = os.path.join(case, t)
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        p = os.path.join(d, f)
        try:
            with open(p, "rb") as fh:
                head = fh.read(1500).decode("latin-1")
        except OSError:
            continue
        if re.search(r"class\s+vol\w+Field\s*;", head):
            out.append(f)
    return out


def strip_block(v):
    """'#{\\n   code\\n  #}' → dedented code (empty first line removed)."""
    if not isinstance(v, str):
        return ""
    s = v.strip()
    if s.startswith("#{"):
        s = s[2:]
    if s.endswith("#}"):
        s = s[:-2]
    lines = s.split("\n")
    if lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines.pop()
    return textwrap.dedent("\n".join(lines))


def make_block(code, indent):
    body = textwrap.indent(code.rstrip() + "\n", indent + "    ") if code.strip() else ""
    return "#{\n" + body + indent + "#}"


def _kind_of(typ, rel):
    if typ in BC_TYPES:
        return "bc"
    if typ in FVOPT_TYPES or (rel.endswith(("fvOptions", "fvModels", "fvConstraints")) and "Coded" in typ):
        return "fvOption"
    if typ == "coded":
        return "fo"
    return None


def list_entries(case):
    out = []
    t0 = _first_time(case)
    if t0:
        zd = os.path.join(case, t0)
        for f in sorted(os.listdir(zd)):
            p = os.path.join(zd, f)
            if not os.path.isfile(p) or os.path.getsize(p) > 20_000_000:
                continue
            try:
                txt = open(p, errors="replace").read()
            except OSError:
                continue
            if not re.search(r"\bcoded(FixedValue|Mixed)\b", txt):
                continue
            doc = fd.loads(txt)
            bf = doc.get(["boundaryField"], {}) or {}
            for patch, e in bf.items():
                if isinstance(e, dict) and e.get("type") in BC_TYPES:
                    out.append({"kind": "bc", "file": f"{t0}/{f}", "path": ["boundaryField", patch], "type": e["type"],
                                "name": e.get("name") or patch, "field": f, "patch": patch,
                                "keys": [k for k in CODE_KEYS["bc"] if k in e]})
    cd = os.path.join(case, "system", "controlDict")
    if os.path.exists(cd):
        doc = fd.load(cd)
        funcs = doc.get(["functions"], {}) or {}
        if isinstance(funcs, dict):
            for name, e in funcs.items():
                if isinstance(e, dict) and e.get("type") == "coded":
                    out.append({"kind": "fo", "file": "system/controlDict", "path": ["functions", name], "type": "coded",
                                "name": e.get("name") or name, "keys": [k for k in CODE_KEYS["fo"] if k in e]})
    for rel in ("constant/fvOptions", "system/fvOptions"):
        p = os.path.join(case, rel)
        if os.path.exists(p):
            d = fd.load(p).to_json() or {}
            for name, e in d.items():
                if isinstance(e, dict) and _kind_of(e.get("type", ""), rel) == "fvOption":
                    out.append({"kind": "fvOption", "file": rel, "path": [name], "type": e["type"], "name": e.get("name") or name,
                                "keys": [k for k in CODE_KEYS["fvOption"] if k in e]})
    return out


def read_entry(case, rel, path):
    p = os.path.join(case, rel)
    doc = fd.load(p)
    e = doc.get(path, None)
    if not isinstance(e, dict):
        raise ValueError(f"{rel}: {'/'.join(map(str, path))} bulunamadı")
    kind = _kind_of(e.get("type", ""), rel) or ("bc" if path and path[0] == "boundaryField" else "fo")
    codes = {}
    for k in CODE_KEYS[kind]:
        if k in e:
            codes[k] = strip_block(doc.get_text(path + [k], ""))
    other = {k: v for k, v in e.items() if k not in CODE_KEYS[kind] and isinstance(v, str)}
    return {"kind": kind, "type": e.get("type"), "name": e.get("name"), "codes": codes, "keys": CODE_KEYS[kind],
            "other": other, "help": {k: KEY_HELP.get(k, "") for k in CODE_KEYS[kind]}}


def write_entry(case, rel, path, codes, extra=None):
    p = os.path.join(case, rel)
    doc = fd.load(p)
    e = doc.get(path, None)
    if not isinstance(e, dict):
        raise ValueError(f"{rel}: {'/'.join(map(str, path))} bulunamadı")
    line = doc.line_of(path) or 1
    lines = doc.text.split("\n")
    ind = re.match(r"\s*", lines[line - 1] if line - 1 < len(lines) else "").group(0) + "    "
    for k, v in (extra or {}).items():
        doc.set(path + [k], v)
    for k, code in codes.items():
        if code is None or not str(code).strip():
            if k in e and k not in ("code", "codeExecute", "codeAddSup"):
                doc.delete(path + [k])
            continue
        doc.set(path + [k], make_block(str(code), ind))
    fd.save(doc)
    return read_entry(case, rel, path)


def create_entry(case, kind, opts):
    """New coded BC / function object / fvOption with a starter snippet."""
    name = re.sub(r"\W", "", opts.get("name") or "")
    if not re.fullmatch(r"[A-Za-z_]\w{0,60}", name):
        raise ValueError("Ad harfle başlamalı; yalnızca harf/rakam/_")
    if kind == "bc":
        t0 = _first_time(case)
        field, patch = opts["field"], opts["patch"]
        rel = f"{t0}/{field}"
        vec = opts.get("vector", True)
        snip = opts.get("snippet")
        code = next((s["text"] for s in SNIPPETS["bc"] if s["id"] == snip), None) or \
            ("operator==(vector(1, 0, 0));" if vec else "operator==(0);")
        typ = "codedMixed" if snip == "mixedConv" else "codedFixedValue"
        value = "uniform (0 0 0)" if vec else "uniform 0"
        ent = {"type": typ, "value": value, "name": name}
        if typ == "codedMixed":
            ent.update({"refValue": value, "refGradient": "uniform 0", "valueFraction": "uniform 1"})
        doc = fd.load(os.path.join(case, rel))
        doc.set(["boundaryField", patch], ent)
        fd.save(doc)
        write_entry(case, rel, ["boundaryField", patch], {"code": code})
        return {"file": rel, "path": ["boundaryField", patch]}
    if kind == "fo":
        rel = "system/controlDict"
        snip = next((s for s in SNIPPETS["fo"] if s["id"] == opts.get("snippet")), SNIPPETS["fo"][0])
        doc = fd.load(os.path.join(case, rel))
        doc.set(["functions", name], {"type": "coded", "libs": "(utilityFunctionObjects)", "name": name,
                                      "writeControl": opts.get("writeControl", "timeStep")})
        fd.save(doc)
        write_entry(case, rel, ["functions", name], {snip["key"]: snip["text"]})
        return {"file": rel, "path": ["functions", name]}
    if kind == "fvOption":
        rel = "constant/fvOptions" if not os.path.exists(os.path.join(case, "system/fvOptions")) else "system/fvOptions"
        p = os.path.join(case, rel)
        if not os.path.exists(p):
            fd.write_text(p, fd.new_file_text("fvOptions", {}, location=rel.split("/")[0]))
        snip = next((s for s in SNIPPETS["fvOption"] if s["id"] == opts.get("snippet")), SNIPPETS["fvOption"][0])
        typ = "vectorCodedSource" if snip["id"] == "body" or opts.get("vector") else "scalarCodedSource"
        fields = opts.get("fields") or ("(U)" if typ == "vectorCodedSource" else "(T)")
        doc = fd.load(p)
        ent = {"type": typ, "selectionMode": "all", "fields": fields, "name": name}
        if opts.get("cellZone"):
            ent.update(selectionMode="cellZone", cellZone=opts["cellZone"])
        doc.set([name], ent)
        fd.save(doc)
        write_entry(case, rel, [name], {"codeInclude": "", "codeCorrect": "// alan düzeltmesi yok",
                                        "codeAddSup": snip["text"], "codeConstrain": "// kısıt yok"})
        return {"file": rel, "path": [name]}
    raise ValueError("Bilinmeyen tür")


# ---------------------------------------------------------------------------------------------
# test compile
# ---------------------------------------------------------------------------------------------

TEST_DICT = "system/myFoam.codedTest"


def test_steps(case, rel, path, app=None):
    """Job steps that make OpenFOAM compile one coded entry without running the case."""
    info = read_entry(case, rel, path)
    if info["kind"] == "bc":
        t0 = rel.split("/")[0]
        if not os.path.isdir(os.path.join(case, t0)) or t0.endswith(".orig"):
            raise ValueError("Kodlu koşulu denemek için zaman dizini (0) gerekli — önce 0.orig → 0 kopyalayın.")
        field = rel.split("/")[-1]
        return [{"app": "postProcess", "args": ["-func", f"mag({field})", "-time", t0], "name": "kodlu BC derlemesi",
                 "log": "log.codedTest", "allowFail": True},
                {"fn": "codedCleanup", "name": "temizlik", "files": [f"{t0}/mag({field})"]}]
    if info["kind"] == "fo":
        doc = fd.load(os.path.join(case, rel))
        _, _, entry = doc.resolve(path)
        raw = doc.text[entry.start:entry.end]
        text = fd.new_file_text("myFoam.codedTest", {}, location="system").rstrip() + "\n\nfunctions\n{\n    " + raw + "\n}\n"
        fd.write_text(os.path.join(case, TEST_DICT), text)
        t = _first_time(case) or "0"
        flds = _vol_fields(case, t)
        return [{"app": "postProcess", "args": ["-dict", TEST_DICT, "-time", t] + (["-fields", "(" + " ".join(flds) + ")"] if flds else []),
                 "name": "kodlu FO derlemesi",
                 "log": "log.codedTest", "allowFail": True}]          # TEST_DICT is removed after error mapping
    if not app:
        raise ValueError("fvOption denemesi için controlDict application gerekli")
    return [{"app": app, "args": ["-dry-run"], "name": "kodlu fvOption derlemesi (-dry-run, 1 adım)",
             "log": "log.codedTest", "allowFail": True}]


RX_ERR = re.compile(r"^(?P<file>(?:[A-Za-z]:)?[^\s:][^:\n]*?):(?P<line>\d+):(?:(?P<col>\d+):)? (?P<sev>fatal error|error|warning): (?P<msg>.*)$", re.M)


def map_errors(case, log_text, rel, path):
    """g++ diagnostics from a coded compile → [{key, line (editor), fileLine, col, severity, message, explain}]."""
    import devtools
    real_rel, real_path = rel, path
    out = []
    docs = {}
    for m in RX_ERR.finditer(log_text):
        f = m.group("file").replace("\\", "/")
        frel = None
        cn = case.replace("\\", "/").rstrip("/")
        if f.startswith("/") or re.match(r"^[A-Za-z]:/", f):
            # absolute: Linux path, or C:/… on native Windows (compared case-insensitively there)
            inside = f.lower().startswith(cn.lower() + "/") if os.name == "nt" else f.startswith(cn + "/")
            if not inside:
                continue
            parts = f[len(cn) + 1:].split("/")
            # longest existing file prefix
            for i in range(len(parts), 0, -1):
                cand = "/".join(parts[:i])
                if os.path.isfile(os.path.join(case, cand)):
                    frel, dpath = cand, parts[i:]
                    break
        elif f.startswith("functions/"):
            # coded function objects name their #line source by the dictionary path only ("functions/<name>")
            dpath = f.split("/")
            frel = TEST_DICT if os.path.isfile(os.path.join(case, TEST_DICT)) else "system/controlDict"
        if frel is None or not dpath:
            continue
        if frel not in docs:
            try:
                docs[frel] = fd.load(os.path.join(case, frel))
            except Exception:  # noqa
                continue
        doc = docs[frel]
        R = int(m.group("line"))
        best = None
        kind = "fo" if frel == TEST_DICT else None
        for k in sum(CODE_KEYS.values(), []):
            kl = doc.line_of(dpath + [k]) if dpath else None
            if kl is None:
                continue
            txt = doc.get_text(dpath + [k], "") or ""
            n = txt.count("\n") + 1
            if kl <= R <= kl + n and (best is None or kl > best[1]):
                best = (k, kl, txt)
        if not best:
            continue
        k, kl, txt = best
        ed_line = max(1, R - kl)
        same_entry = (frel == real_rel and dpath == [str(x) for x in real_path]) or \
            (kind == "fo" and dpath[-1:] == [str(real_path[-1])])
        show_rel, show_doc, show_path = frel, doc, dpath
        if kind == "fo" and same_entry:
            show_rel, show_path = real_rel, [str(x) for x in real_path]
            show_doc = docs.setdefault(real_rel, fd.load(os.path.join(case, real_rel)))
        skl = show_doc.line_of(show_path + [k]) or kl
        boff = show_doc.text.find("#{", _offset_of_line(show_doc.text, skl))
        bracket_line = show_doc.text.count("\n", 0, boff) + 1 if boff >= 0 else skl
        out.append({"key": k, "line": ed_line, "fileLine": bracket_line + ed_line, "file": show_rel,
                    "path": show_path, "col": int(m.group("col") or 0),
                    "severity": "warning" if m.group("sev") == "warning" else "error", "message": m.group("msg").strip(),
                    "explain": devtools._explain(m.group("msg")), "sameEntry": same_entry})
    errs = [e for e in out if e["severity"] == "error"]
    status = "ok"
    if errs:
        status = "error"
    elif re.search(r"Failed wmake|make: \*\*\*", log_text):
        status = "fatal"          # compile failed without a parsable g++ line (e.g. link error)
    elif "should not be executed by someone with administrator rights" in log_text:
        status = "blocked"        # OpenFOAM's Windows build refuses all dynamicCode (isAdministrator() is always true)
    elif re.search(r"FOAM FATAL", log_text):
        status = "runtime"        # compiled fine; the trial run itself stopped (missing field, bad value …)
    tail = ""
    if status in ("fatal", "runtime", "blocked"):
        m = re.search(r"--> FOAM FATAL[^\n]*\n(?:.*\n){0,12}", log_text)
        tail = m.group(0) if m else log_text[-1500:]
    compiled = re.findall(r"Using dynamicCode for ([^\n]+)", log_text)
    return {"status": status, "errors": out, "fatal": tail, "compiled": compiled}


def _offset_of_line(text, line):
    off = 0
    for _ in range(line - 1):
        off = text.find("\n", off) + 1
        if off == 0:
            return len(text)
    return off
