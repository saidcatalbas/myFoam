"""Case report (HTML / DOCX), wall distribution along a cut (Cp) and signal spectrum (FFT).
  unit:  1. sigproc on synthetic sines: dominant frequency and amplitude, second peak, linear trend, uneven sampling,
            start time, Strouhal number, errors
         2. surfcut on the kure sphere with the potential-flow pressure p = 1/2 U^2 (1 - 9/4 sin^2 theta): points on the
            plane and on the sphere, one closed loop of length 2 pi r, ordered arc length, Cp extremes 1 and -1.25;
            off-centre plane, open chain on a flat patch, plane that misses the patch
         3. report.generate on a copy of kure (tr + en): HTML is self-contained (inline SVG chart, base64 images, no
            external resources, no home path), DOCX is a valid package (zip, every XML part parses, content types,
            relationships and their targets, r:embed ids, styles, unique drawing ids, PNG media, sectPr last)
  API:   4. own server on MYFOAM_TEST_PORT: ext_report loaded; info, charts, images (add / caption / delete / bad data),
            generate (client chart PNG) + html + download + delete, cut defaults, Cp on the solved field and on an
            analytic field written as a new time, signals + fft on a synthetic forceCoeffs table, error answers
Needs the demo case kure (result time 200) in ~/myFoam/cases (test-native.ps1 copies it into a sandbox).
Run natively:  powershell -ExecutionPolicy Bypass -File tools\\test-native.ps1 -Sandbox <dir> -Port 8669 tests\\test_report.py
"""
import base64
import html.parser
import json
import math
import os
import posixpath
import re
import shutil
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
sys.path.insert(0, HERE)
try:
    import winsupport  # noqa: F401  (native Windows runtime helpers, as in app.py)
except Exception:  # noqa
    pass
import polymesh as pm  # noqa: E402
import report as RPT  # noqa: E402
import reportplot as RP  # noqa: E402
import sigproc as SP  # noqa: E402
import surfcut as SC  # noqa: E402
from _resultsutil import req, start_server, stop_server, HOME_CASES  # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PNG_SIG = b"\x89PNG\r\n\x1a\n"
HOME = os.path.expanduser("~")
U_INF = 10.0


def close(a, b, tol, what):
    assert abs(a - b) <= tol, f"{what}: {a} vs {b} (tol {tol})"


# ------------------------------------------------------------------------------------------------ 1. FFT
def test_sigproc():
    t = np.arange(0, 10, 0.01)
    y = 2 + 0.5 * t + 1.5 * np.sin(2 * np.pi * 3.2 * t + 0.3) + 0.4 * np.sin(2 * np.pi * 11.0 * t)
    r = SP.spectrum(t, y)
    close(r["fDominant"], 3.2, 0.25 * r["df"], "dominant frequency")
    close(r["ampDominant"], 1.5, 0.05 * 1.5, "dominant amplitude")
    close(r["period"], 1 / 3.2, 0.01, "period")
    assert r["cycles"] > 25, r["cycles"]
    pk = sorted(r["peaks"], key=lambda p: -p["amp"])
    assert len(pk) >= 2, pk
    close(pk[1]["f"], 11.0, 0.3 * r["df"], "second peak")
    close(pk[1]["amp"], 0.4, 0.06 * 0.4, "second amplitude")
    assert r["resample"]["wasUniform"] and r["n"] == len(t), r["resample"]
    close(r["fs"], 100.0, 1e-6, "fs")
    # the linear trend must not leak into the low frequencies
    lo = [a for f, a in zip(r["f"], r["amp"]) if 0 < f < 1.5]
    assert max(lo) < 0.1, max(lo)
    # without detrending the trend shows up at the lowest frequencies
    r0 = SP.spectrum(t, y, detrend_mode="none", window="none")
    assert max(a for f, a in zip(r0["f"], r0["amp"]) if 0 < f < 0.5) > 0.3

    # uneven sampling (adaptive time step) and a start-up transient that the start time removes
    rng = np.random.default_rng(1)
    tu = np.cumsum(rng.uniform(0.004, 0.012, 2500))
    yu = 0.8 * np.sin(2 * np.pi * 5.0 * tu) + np.where(tu < 3, 20 * np.exp(-tu), 0)
    ru = SP.spectrum(tu, yu, t_start=3.0)
    assert not ru["resample"]["wasUniform"], ru["resample"]
    assert ru["tStart"] >= 3.0
    close(ru["fDominant"], 5.0, 0.5 * ru["df"], "uneven dominant frequency")
    close(ru["ampDominant"], 0.8, 0.08, "uneven amplitude")

    # Strouhal and the table helper
    close(SP.strouhal(2.0, 0.1, 10.0), 0.02, 1e-12, "St")
    assert SP.strouhal(2.0, 0.1, 0) is None
    tab = {"columns": [{"name": "Time", "values": list(t)}, {"name": "Cl", "values": list(y)}], "nRows": len(t)}
    tt, yy = SP.table_signal(tab, "Cl")
    assert len(tt) == len(t) and abs(yy[5] - y[5]) < 1e-12
    for bad in (lambda: SP.table_signal(tab, "nope"), lambda: SP.spectrum(t[:5], y[:5]), lambda: SP.spectrum(t, y, t_start=99)):
        try:
            bad()
        except SP.SignalError:
            continue
        raise AssertionError("SignalError expected")
    print("sigproc ok: f=%.4f (3.2) amp=%.4f (1.5); uneven f=%.4f (5.0)" % (r["fDominant"], r["ampDominant"], ru["fDominant"]))


# ------------------------------------------------------------------------------------------------ 2. Cp cut
def sphere(mesh):
    b = mesh.patch("kure")
    ids = np.unique(mesh.verts[mesh.offs[b["startFace"]]:mesh.offs[b["startFace"] + b["nFaces"]]])
    P = mesh.points[ids]
    c = (P.min(0) + P.max(0)) / 2
    r = float(np.linalg.norm(P - c, axis=1).mean())
    return b, c, r


def analytic_p(xyz, c, r):
    """Potential flow around a sphere, free stream U_INF in +x, kinematic p with p_inf = 0."""
    d = np.asarray(xyz) - c
    cos_t = -d[..., 0] / np.linalg.norm(d, axis=-1)
    return 0.5 * U_INF ** 2 * (1 - 2.25 * (1 - cos_t ** 2))


def test_surfcut(case):
    mesh = pm.MeshCache().mesh(case, "200")
    b, c, r = sphere(mesh)
    fc = mesh.face_centres()[b["startFace"]:b["startFace"] + b["nFaces"]]
    p = analytic_p(fc, c, r)
    res = SC.cut(mesh, "kure", c, [0, 0, 1], {"p": p}, axis=[-1, 0, 0])
    res = SC.add_coefficients(res, 0.0, U_INF, 1.0)
    P = res["points"]
    X = np.c_[P["x"], P["y"], P["z"]]
    assert res["n"] > 30, res["n"]
    assert np.abs(X[:, 2] - c[2]).max() < 1e-9 * max(1, r), "points on the plane"
    dist = np.linalg.norm(X - c, axis=1)
    assert np.abs(dist - r).max() < 0.03 * r, (dist.min() / r, dist.max() / r)
    assert len(res["chains"]) == 1 and res["chains"][0]["closed"], res["chains"]
    close(res["chains"][0]["length"], 2 * math.pi * r, 0.03 * 2 * math.pi * r, "loop length")
    s = np.array(P["s"])
    assert np.all(np.diff(s) > 0) and s[-1] < res["chains"][0]["length"], "arc length increases along the loop"
    cp = np.array(P["Cp"])
    assert res["q"] == 0.5 * U_INF ** 2
    assert cp.max() > 0.95 and cp.min() < -1.15, (cp.min(), cp.max())
    err = cp - analytic_p(X, c, r) / res["q"]
    assert np.sqrt(np.mean(err ** 2)) < 0.06 and np.abs(err).max() < 0.2, (np.sqrt(np.mean(err ** 2)), np.abs(err).max())
    k = int(np.argmax(cp))
    assert X[k, 0] < c[0] - 0.9 * r, "stagnation point upstream"
    # axis [-1 0 0] -> u = -x: largest u at the stagnation point
    assert abs(P["u"][k] - max(P["u"])) < 0.1 * r
    csv = SC.csv_text(res).splitlines()
    assert csv[0].split(",")[:2] == ["chain", "s"] and "Cp" in csv[0] and len(csv) == res["n"] + 1

    # off-centre plane: circle of radius r*sqrt(3)/2
    r2 = SC.cut(mesh, "kure", c + [0, 0, 0.5 * r], [0, 0, 1])
    assert len(r2["chains"]) == 1 and r2["chains"][0]["closed"]
    close(r2["chains"][0]["length"], 2 * math.pi * r * math.sqrt(0.75), 0.04 * 2 * math.pi * r, "off-centre loop")
    # a plane that misses the patch
    assert SC.cut(mesh, "kure", c + [0, 0, 2 * r], [0, 0, 1])["n"] == 0
    # flat inlet patch: one open straight chain across the inlet
    bi = mesh.patch("inlet")
    Pi = mesh.points[np.unique(mesh.verts[mesh.offs[bi["startFace"]]:mesh.offs[bi["startFace"] + bi["nFaces"]]])]
    bmin, bmax = Pi.min(0), Pi.max(0)
    ri = SC.cut(mesh, "inlet", (bmin + bmax) / 2, [0, 0, 1])
    assert len(ri["chains"]) == 1 and not ri["chains"][0]["closed"], ri["chains"]
    close(ri["chains"][0]["length"], bmax[1] - bmin[1], 1e-3 * (bmax[1] - bmin[1]), "inlet chain length")   # snapped corners
    try:
        SC.add_coefficients(res, 0, 0, 1)
        raise AssertionError("CutError expected for U=0")
    except SC.CutError:
        pass
    print("surfcut ok: %d points, loop %.4f (2 pi r = %.4f), Cp %.3f .. %.3f" %
          (res["n"], res["chains"][0]["length"], 2 * math.pi * r, cp.min(), cp.max()))
    return c, r


# ------------------------------------------------------------------------------------------------ 3. documents
class _Parser(html.parser.HTMLParser):
    VOID = {"meta", "img", "br", "hr", "link", "input", "col", "path", "line", "polyline", "rect", "circle", "stop", "use"}

    def __init__(self):
        super().__init__()
        self.stack, self.tags, self.srcs = [], {}, []

    def handle_starttag(self, tag, attrs):
        self.tags[tag] = self.tags.get(tag, 0) + 1
        a = dict(attrs)
        for k in ("src", "href"):
            if a.get(k):
                self.srcs.append(a[k])
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags[tag] = self.tags.get(tag, 0) + 1

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        assert self.stack and self.stack[-1] == tag, f"unbalanced </{tag}> (open: {self.stack[-5:]})"
        self.stack.pop()


def check_html(text, doc, n_images):
    assert text.startswith("<!DOCTYPE html>"), text[:40]
    p = _Parser()
    p.feed(text)
    p.close()
    assert not p.stack, p.stack
    assert all(s.startswith(("data:", "#")) for s in p.srcs), [s for s in p.srcs if not s.startswith(("data:", "#"))][:5]
    assert "<script" not in text.lower()
    for sec in doc["sections"]:
        assert html_escape(sec["title"]) in text, sec["title"]
    assert text.count("data:image/png;base64,") >= n_images
    assert HOME not in text and HOME.replace("\\", "/") not in text, "home path in the HTML report"
    return p.tags


def html_escape(s):
    import html as H
    return H.escape(s, quote=False)


def check_docx(path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        names = set(z.namelist())
        for need in ("[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml", "word/settings.xml",
                     "word/_rels/document.xml.rels", "docProps/core.xml", "docProps/app.xml"):
            assert need in names, need
        xml = {n: ET.fromstring(z.read(n)) for n in names if n.endswith((".xml", ".rels"))}
        ct = xml["[Content_Types].xml"]
        defaults = {e.get("Extension"): e.get("ContentType") for e in ct if e.tag.endswith("Default")}
        overrides = {e.get("PartName"): e.get("ContentType") for e in ct if e.tag.endswith("Override")}
        assert overrides.get("/word/document.xml") == "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml", overrides
        for n in names:
            assert ("/" + n) in overrides or n.rsplit(".", 1)[-1] in defaults, f"no content type for {n}"
        for rel_part, base in (("_rels/.rels", ""), ("word/_rels/document.xml.rels", "word")):
            for r in xml[rel_part]:
                if r.get("TargetMode") == "External":
                    continue
                tgt = r.get("Target").lstrip("/") if r.get("Target").startswith("/") else posixpath.normpath(posixpath.join(base, r.get("Target")))
                assert tgt in names, f"{rel_part}: missing target {tgt}"
        rels = {r.get("Id"): r for r in xml["word/_rels/document.xml.rels"]}
        doc = xml["word/document.xml"]
        used = [el.get(R + "embed") for el in doc.iter() if el.get(R + "embed")] + [el.get(R + "id") for el in doc.iter() if el.get(R + "id")]
        for i in used:
            assert i in rels, f"r:id {i} not in document.xml.rels"
        body = doc.find(W + "body")
        assert body is not None and body[-1].tag == W + "sectPr", "sectPr must be the last child of the body"
        styles = {s.get(W + "styleId") for s in xml["word/styles.xml"].iter(W + "style")}
        for tag in ("pStyle", "rStyle", "tblStyle"):
            for el in doc.iter(W + tag):
                assert el.get(W + "val") in styles, f"undefined style {el.get(W + 'val')}"
        dpr = [el.get("id") for el in doc.iter() if el.tag.endswith("}docPr")]
        assert len(dpr) == len(set(dpr)), "drawing ids must be unique"
        media = [n for n in names if n.startswith("word/media/")]
        for n in media:
            assert z.read(n)[:8] == PNG_SIG, n
        blips = [el for el in doc.iter() if el.tag.endswith("}blip")]
        assert len(blips) == len(media), (len(blips), len(media))
        for tbl in doc.iter(W + "tbl"):
            ncol = len(tbl.find(W + "tblGrid"))
            for tr in tbl.iter(W + "tr"):
                assert len(tr.findall(W + "tc")) <= ncol, "row with more cells than grid columns"
            assert ncol > 0
        text = "".join(el.text or "" for el in doc.iter(W + "t"))
        allxml = b"".join(z.read(n) for n in names if n.endswith((".xml", ".rels"))).decode("utf-8")
        assert HOME not in allxml and HOME.replace("\\", "/") not in allxml, "home path in the DOCX report"
        return text, len(media), len(list(doc.iter(W + "tbl")))


def test_documents(case):
    cache = pm.MeshCache()
    png = RP.png_encode(np.full((60, 90, 3), (40, 120, 200), np.uint8))
    RPT.add_image(case, "data:image/png;base64," + base64.b64encode(png).decode(), "Test görüntüsü", "view")
    out = {}
    for lang in ("tr", "en"):
        ctx = RPT.Ctx(case, cache, lang=lang, env={"version": "v2606"}, version="test")
        files, doc = RPT.generate(ctx, ("html", "docx"), notes="Not: deneme\nikinci satır", author="Test")
        ids = [s["id"] for s in doc["sections"]]
        for sid in RPT.SECTIONS:
            assert sid in ids, (sid, ids)
        errs = [b.get("text") for s in doc["sections"] for b in s["blocks"] if b.get("t") == "p" and b.get("style") == "error"]
        assert not errs, errs
        conv = next(s for s in doc["sections"] if s["id"] == "convergence")
        assert any(b["t"] == "img" for b in conv["blocks"]), "residual chart in the convergence section"
        paths = {f["kind"]: os.path.join(case, f["path"]) for f in files}
        with open(paths["html"], encoding="utf-8") as f:
            text = f.read()
        tags = check_html(text, doc, 1)
        assert tags.get("svg", 0) >= 1 and tags.get("table", 0) >= 5, tags
        dtext, nmedia, ntbl = check_docx(paths["docx"])
        assert nmedia >= 2 and ntbl >= 5, (nmedia, ntbl)
        for s in doc["sections"]:
            assert s["title"] in dtext, s["title"]
        assert "ikinci satır" in dtext and "Test görüntüsü" in dtext
        out[lang] = (doc, dtext)
        print(f"documents ok ({lang}): {len(doc['sections'])} sections, {nmedia} images, {ntbl} tables, "
              f"html {os.path.getsize(paths['html']) // 1024} KB, docx {os.path.getsize(paths['docx']) // 1024} KB")
    assert out["tr"][0]["sections"][1]["title"] != out["en"][0]["sections"][1]["title"], "language switch"
    assert "Boundary conditions" in out["en"][1] or "boundary conditions" in out["en"][1].lower()


# ------------------------------------------------------------------------------------------------ 4. API
def write_analytic_p(case, t, c, r):
    mesh = pm.MeshCache().mesh(case, "200")
    b = mesh.patch("kure")
    fc = mesh.face_centres()[b["startFace"]:b["startFace"] + b["nFaces"]]
    p = analytic_p(fc, c, r)
    os.makedirs(os.path.join(case, t), exist_ok=True)
    vals = "\n".join(repr(float(v)) for v in p)
    txt = ("FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       volScalarField;\n    object      p;\n}\n"
           "dimensions      [0 2 -2 0 0 0 0];\ninternalField   uniform 0;\nboundaryField\n{\n"
           "    inlet { type zeroGradient; }\n    outlet { type fixedValue; value uniform 0; }\n    sides { type zeroGradient; }\n"
           f"    kure\n    {{\n        type calculated;\n        value nonuniform List<scalar> {len(p)}\n(\n{vals}\n);\n    }}\n}}\n")
    with open(os.path.join(case, t, "p"), "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)


def write_coeffs(case):
    d = os.path.join(case, "postProcessing", "forceCoeffs1", "0")
    os.makedirs(d, exist_ok=True)
    t = np.arange(0.001, 4.0, 0.001)
    cl = 0.3 * np.sin(2 * np.pi * 4.0 * t) + 0.02 * np.sin(2 * np.pi * 8.0 * t)
    cd = 1.1 + 0.05 * np.sin(2 * np.pi * 8.0 * t)
    with open(os.path.join(d, "coefficient.dat"), "w", newline="\n") as f:
        f.write("# Force and moment coefficients\n# dragDir     : (1 0 0)\n# liftDir     : (0 1 0)\n#\n")
        f.write("# Time\tCd\tCs\tCl\tCmRoll\tCmPitch\tCmYaw\n")
        for i in range(len(t)):
            f.write(f"{t[i]:.6g}\t{cd[i]:.8g}\t0\t{cl[i]:.8g}\t0\t0\t0\n")
    return "postProcessing/forceCoeffs1/0/coefficient.dat"


def expect_error(code, fn):
    try:
        fn()
    except RuntimeError as e:
        assert f"-> {code}" in str(e), str(e)
        return
    raise AssertionError(f"HTTP {code} expected")


def q(case, **kw):
    return urllib.parse.urlencode({"case": case, **kw})


def test_api(case, c, r):
    ext = req("GET", "/api/ext")
    assert "ext_report" in ext["loaded"], ext
    assert not any("ext_report" in str(e) for e in (ext.get("errors") or [])), ext
    info = req("GET", f"/api/report/info?{q(case)}")
    av = {s["id"]: s["available"] for s in info["sections"]}
    assert av["convergence"] and av["results"] and av["mesh"], av
    ch = req("GET", f"/api/report/charts?{q(case, lang='en')}")["charts"]
    assert "residuals" in ch and ch["residuals"]["svg"].startswith("<svg"), list(ch)

    # images
    png = RP.png_encode(np.full((40, 64, 3), (200, 80, 40), np.uint8))
    data = "data:image/png;base64," + base64.b64encode(png).decode()
    n0 = len(req("GET", f"/api/report/images?{q(case)}")["images"])
    im = req("POST", "/api/report/image", {"case": case, "data": data, "caption": "Cp dağılımı", "kind": "plot"})
    f = im["image"]["file"]
    assert im["image"]["w"] == 64 and im["image"]["h"] == 40 and len(im["images"]) == n0 + 1, im
    got = req("GET", f"/api/download?{q(case, path='.myfoam/report/' + f)}", raw=True)
    assert got == png
    lst = req("POST", "/api/report/image/caption", {"case": case, "file": f, "caption": "yeni açıklama"})["images"]
    assert [x["caption"] for x in lst if x["file"] == f] == ["yeni açıklama"]
    expect_error(400, lambda: req("POST", "/api/report/image", {"case": case, "data": "bm90IGEgcG5n"}))
    expect_error(400, lambda: req("POST", "/api/report/image/delete", {"case": case, "file": "../../system/controlDict"}))

    # generate with a client-side chart PNG, open, download, delete
    chart = RP.png_encode(np.full((50, 100, 3), 255, np.uint8))
    g = req("POST", "/api/report/generate", {"case": case, "lang": "en", "formats": ["html", "docx"], "title": "API report",
                                             "sections": ["info", "convergence", "images"], "images": [f],
                                             "charts": {"residuals": base64.b64encode(chart).decode()}})
    assert [s["id"] for s in g["sections"]] == ["info", "convergence", "images"], g["sections"]
    kinds = {x["kind"]: x["file"] for x in g["files"]}
    assert set(kinds) == {"html", "docx"} and all("-report-" in x for x in kinds.values()), kinds
    h = req("GET", f"/api/report/html?{q(case, file=kinds['html'])}")
    assert "API report" in h["html"] and "yeni açıklama" in h["html"]
    raw = req("GET", f"/api/download?{q(case, path='report/' + kinds['docx'])}", raw=True)
    assert raw[:2] == b"PK"
    p = os.path.join(case, "report", kinds["docx"])
    dtext, nmedia, _ = check_docx(p)
    assert nmedia == 2, nmedia      # client chart + one image
    with zipfile.ZipFile(p) as z:
        assert chart in [z.read(n) for n in z.namelist() if n.startswith("word/media/")], "the client chart PNG is used"
    expect_error(400, lambda: req("GET", f"/api/report/html?{q(case, file='../system/controlDict')}"))
    left = req("POST", "/api/report/delete", {"case": case, "file": kinds["docx"]})["reports"]
    assert kinds["docx"] not in [x["file"] for x in left] and not os.path.exists(p)
    req("POST", "/api/report/image/delete", {"case": case, "file": f})
    assert f not in [x["file"] for x in req("GET", f"/api/report/images?{q(case)}")["images"]]

    # cut defaults and Cp on the solved field
    d = req("GET", f"/api/report/cut/defaults?{q(case, time='200')}")
    assert d["walls"] == ["kure"] and d["kinematic"] and d["rhoInf"] == 1.0 and abs(d["UInf"] - U_INF) < 1e-9, d
    assert d["pInf"] == 0.0 and "p" in d["fields"] and "kure" in d["patchBounds"], d
    body = {"case": case, "time": "200", "patch": "kure", "origin": list(map(float, c)), "normal": [0, 0, 1],
            "pInf": d["pInf"], "UInf": d["UInf"], "rhoInf": d["rhoInf"], "csv": True}
    res = req("POST", "/api/report/cut", body)
    cp = np.array(res["points"]["Cp"])
    k = int(np.argmax(cp))
    assert 0.9 < cp.max() < 1.2, cp.max()
    assert res["points"]["x"][k] < c[0] - 0.8 * r, "stagnation on the upstream side"
    assert cp.min() < -0.3 and res["kinematic"] and res["csv"].startswith("chain,s,"), (cp.min(), res["csv"][:40])
    if "yPlus" in res["points"]:
        assert min(res["points"]["yPlus"]) > 0
    print("API cut (solved field t=200): %d points, Cp %.3f .. %.3f" % (res["n"], cp.min(), cp.max()))

    # analytic field as time 300: Cp must follow 1 - 9/4 sin^2(theta)
    write_analytic_p(case, "300", c, r)
    res = req("POST", "/api/report/cut", {**body, "time": "300", "csv": False})
    P = res["points"]
    X = np.c_[P["x"], P["y"], P["z"]]
    err = np.array(P["Cp"]) - analytic_p(X, c, r) / (0.5 * U_INF ** 2)
    assert np.sqrt(np.mean(err ** 2)) < 0.06 and max(P["Cp"]) > 0.95 and min(P["Cp"]) < -1.15, (np.sqrt(np.mean(err ** 2)), max(P["Cp"]), min(P["Cp"]))
    assert "csv" not in res
    expect_error(400, lambda: req("POST", "/api/report/cut", {**body, "origin": [c[0], c[1], c[2] + 3 * r]}))
    expect_error(400, lambda: req("POST", "/api/report/cut", {**body, "patch": "nope"}))
    expect_error(400, lambda: req("POST", "/api/report/cut", {**body, "UInf": 0}))
    print("API cut (analytic field): rms error %.4f" % np.sqrt(np.mean(err ** 2)))

    # signals + fft
    rel = write_coeffs(case)
    sig = req("GET", f"/api/report/signals?{q(case)}")["signals"]
    it = next((s for s in sig if s["path"] == rel), None)
    assert it and "Cl" in it["columns"] and "Cd" in it["columns"], sig
    fr = req("POST", "/api/report/fft", {"case": case, "path": rel, "column": "Cl", "tStart": "0.5", "L": "0.1", "U": "10"})
    close(fr["fDominant"], 4.0, 0.3 * fr["df"], "fft route dominant")
    close(fr["ampDominant"], 0.3, 0.015, "fft route amplitude")
    close(fr["St"], 4.0 * 0.1 / 10, 0.002, "St")
    assert fr["tStart"] >= 0.5 and all("St" in p for p in fr["peaks"]) and len(fr["f"]) == len(fr["amp"])
    fd = req("POST", "/api/report/fft", {"case": case, "path": rel, "column": "Cd"})
    close(fd["fDominant"], 8.0, 0.3 * fd["df"], "Cd dominant")
    assert fd["St"] is None
    expect_error(400, lambda: req("POST", "/api/report/fft", {"case": case, "path": rel, "column": "nope"}))
    expect_error(400, lambda: req("POST", "/api/report/fft", {"case": case, "path": rel, "column": "Cl", "tStart": "abc"}))
    expect_error(404, lambda: req("POST", "/api/report/fft", {"case": case, "path": "postProcessing/none.dat", "column": "Cl"}))
    print("API fft ok: f=%.4f St=%.4f" % (fr["fDominant"], fr["St"]))

    # with a forceCoeffs table the convergence section gets a second chart (server-drawn when the client sends none)
    ch = req("GET", f"/api/report/charts?{q(case)}")["charts"]
    assert set(ch) == {"residuals", "coeffs"} and ch["coeffs"]["svg"].startswith("<svg"), list(ch)
    g = req("POST", "/api/report/generate", {"case": case, "formats": ["html", "docx"], "sections": ["convergence"],
                                             "charts": {"residuals": base64.b64encode(chart).decode()}})
    kinds = {x["kind"]: x["file"] for x in g["files"]}
    _, nmedia, _ = check_docx(os.path.join(case, "report", kinds["docx"]))
    assert nmedia == 2, nmedia
    h = req("GET", f"/api/report/html?{q(case, file=kinds['html'])}")["html"]
    assert h.count("<svg") == 2 and "forceCoeffs1" in h, h.count("<svg")
    print("API coefficient chart ok")


def main():
    src = os.path.join(HOME_CASES, "kure")
    assert os.path.isdir(os.path.join(src, "200")), "demo case kure with result time 200 needed"
    case = os.path.join(HOME_CASES, "report_test")
    shutil.rmtree(case, ignore_errors=True)
    shutil.copytree(src, case, ignore=shutil.ignore_patterns("report", ".myfoam", "processor*", "forceCoeffs*"))
    srv = None
    try:
        test_sigproc()
        c, r = test_surfcut(case)
        test_documents(case)
        srv = start_server()
        test_api(case, c, r)
        print("REPORT TEST OK")
    finally:
        if srv:
            stop_server(srv)
        shutil.rmtree(case, ignore_errors=True)


if __name__ == "__main__":
    main()
