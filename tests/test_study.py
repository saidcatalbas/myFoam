"""Parametric studies, mesh independence (GCI) and case comparison (server/study.py, server/ext_study.py).

  1. GCI math (Celik et al. 2008): synthetic phi(h) = phi0 + C h^p with constant and non-constant refinement ratios
     (exact p and phi0 recovery, asymptotic ratio = phi1/phi2), Celik's Table 1 example (x_r/H column),
     convergence classification (oscillatory / divergence), verdict texts
  2. blockMesh refinement: counts scaled, grading kept, $variables, one-cell direction of a 2-D case kept
  3. value editing (dimensions kept, vector magnitude / component), nonuniform fields of a re-meshed variant
  4. server (own process): cavity (icoFoam) — parametric study lid velocity x viscosity (4 variants, 2 at a time) run
     as normal jobs, results (residuals, |U| max, point value), base case untouched, study.json persists;
     3-mesh GCI study (coarsened 20 -> 13 -> 9 cells); comparison endpoints; stop of a running study; delete
Run natively:  powershell -File tools\\test-native.ps1 -Sandbox <dir> -Port 8665 tests\\test_study.py
               (add --unit to run parts 1-3 only)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
import winsupport  # noqa: E402,F401
import study as SD  # noqa: E402

PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8665)
BASE = f"http://127.0.0.1:{PORT}/api/"


def close(a, b, rel=1e-9, abs_=0.0):
    return abs(a - b) <= max(rel * max(abs(a), abs(b)), abs_)


# ---------------------------------------------------------------------------------------------------------------------
def check_gci():
    # constant ratio r = 1.5, p = 2
    phi0, C, p = 1.25, 0.4, 2.0
    hs = [0.02, 0.03, 0.045]
    ph = [phi0 + C * h ** p for h in hs]
    r = SD.gci3(hs, ph)
    assert r["type"] == "monotone" and r["s"] == 1, r
    assert close(r["p"], p, 1e-9), r["p"]
    assert close(r["phi_ext21"], phi0, 1e-12), r["phi_ext21"]
    assert close(r["asymptotic"], ph[0] / ph[1], 1e-9), (r["asymptotic"], ph[0] / ph[1])
    assert close(r["gci21"], 1.25 * abs((ph[0] - ph[1]) / ph[0]) / (1.5 ** p - 1), 1e-12)
    # non-constant ratios (r21 = 1.37, r32 = 1.54), negative C, fractional p; input order does not matter
    phi0, C, p = 2.5, -0.8, 1.7
    hs = [0.01, 0.0137, 0.0137 * 1.54]
    ph = [phi0 + C * h ** p for h in hs]
    r = SD.gci3(hs[::-1], ph[::-1])
    assert r["h"][0] == hs[0] and close(r["r21"], 1.37) and close(r["r32"], 1.54)
    assert close(r["p"], p, 1e-8), r["p"]
    assert close(r["phi_ext21"], phi0, 1e-10), r["phi_ext21"]
    assert close(r["eext21"], abs(C * hs[0] ** p / phi0), 1e-8), r["eext21"]
    assert close(r["asymptotic"], ph[0] / ph[1], 1e-8)
    # strongly different ratios: the fixed-point iteration may not settle, the bracketing fallback must
    for p_ in (0.8, 1.0, 2.0, 3.2):
        hs = [1.0, 1.31, 1.31 * 2.9]
        ph = [3.0 + 2.0 * h ** p_ for h in hs]
        r = SD.gci3(hs, ph)
        assert close(r["p"], p_, 1e-7), (p_, r["p"], r.get("pMethod"))
        assert close(r["phi_ext21"], 3.0, 1e-7), r["phi_ext21"]
    # Celik et al. (2008) Table 1, column phi = x_r/H: N = 18000, 8000, 4500 (2-D), phi = 6.063, 5.972, 5.863
    # -> p = 1.53, phi_ext21 = 6.1685, e_a21 = 1.5 %, e_ext21 = 1.7 %, GCI_fine21 = 2.2 %
    hs = [(1.0 / n) ** 0.5 for n in (18000, 8000, 4500)]
    r = SD.gci3(hs, [6.063, 5.972, 5.863])
    assert close(r["r21"], 1.5) and close(r["r32"], 4 / 3)
    assert abs(r["p"] - 1.53) < 0.01, r["p"]
    assert abs(r["phi_ext21"] - 6.1685) < 0.001, r["phi_ext21"]
    assert abs(r["ea21"] - 0.015) < 0.0005 and abs(r["eext21"] - 0.017) < 0.0005 and abs(r["gci21"] - 0.022) < 0.0005, r
    lvl, txt = SD.gci_verdict(r, "x_r/H")
    assert lvl == "ok" and "GCI %2.17" in txt and "asimptotik bölgede" in txt, txt
    # classification
    assert SD.gci3([1, 1.5, 2.25], [1.0, 1.02, 0.99])["type"] == "oscillatory"
    assert SD.gci3([1, 1.5, 2.25], [1.0, 1.01, 1.015])["type"] == "monotone-divergence"
    assert SD.gci3([1, 1.5, 2.25], [1.0, 0.95, 0.97])["type"] == "oscillatory-divergence"
    assert SD.gci_verdict(SD.gci3([1, 1.5, 2.25], [1.0, 1.01, 1.015]))[0] == "error"
    assert SD.gci_verdict(SD.gci3([1, 1.5, 2.25], [1.0, 1.02, 0.99]))[0] == "warn"
    ex = SD.gci3([1, 2, 4], [5.0, 5.0, 5.0])
    assert ex["type"] == "exact" and ex["gci21"] == 0 and SD.gci_verdict(ex)[0] == "ok"
    small = SD.gci3([1, 1.2, 1.44], [1 + 0.1, 1 + 0.1 * 1.2 ** 2, 1 + 0.1 * 1.44 ** 2])
    assert any("1.3" in w for w in small["warnings"]) and close(small["p"], 2.0, 1e-8)
    for bad in ([1, 1, 2], [0, 1, 2]):
        try:
            SD.gci3(bad, [1, 2, 3])
            raise AssertionError("identical/zero h must be rejected")
        except SD.StudyError:
            pass
    assert SD.gci_factors(1.5, 3, "fine") == [1.0, 1 / 1.5, 1 / 2.25]
    assert SD.gci_factors(2, 3, "coarse") == [4.0, 2.0, 1.0]
    assert SD.gci_factors(1.5, 4, "medium")[1] == 1.0
    print("GCI math ok")


BMD = """FoamFile { version 2.0; format ascii; class dictionary; object blockMeshDict; }
scale 0.1;
nx 20; // cells in x
ny 10;
vertices ( (0 0 0) (1 0 0) (1 1 0) (0 1 0) (0 0 0.1) (1 0 0.1) (1 1 0.1) (0 1 0.1)
           (2 0 0) (2 1 0) (2 0 0.1) (2 1 0.1) );
blocks
(
    hex (0 1 2 3 4 5 6 7) ($nx $ny 1) simpleGrading (1 2 1)   // left
    hex (1 8 9 2 5 10 11 6) zoneB
    (15 $ny 1)
    simpleGrading ((0.5 0.5 3) (0.5 0.5 0.333) 1 1)
);
boundary ( fb { type empty; faces ( (0 3 2 1) (4 5 6 7) (1 2 9 8) (5 10 11 6) ); } );
"""


def check_blockmesh():
    d = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(d, "system"))
        p = os.path.join(d, "system", "blockMeshDict")
        with open(p, "w") as f:
            f.write(BMD)
        info = SD.blockmesh_info(d)
        assert info["blocks"] == [[20, 10, 1], [15, 10, 1]] and info["twoD"] and info["cells"] == 350, info
        assert SD.blockmesh_estimate(info, 1.5) == 30 * 15 + 22 * 15, SD.blockmesh_estimate(info, 1.5)
        r = SD.scale_blockmesh(d, 1.5)
        assert r["cellsAfter"] == 30 * 15 + 22 * 15 and r["cellsBefore"] == 350, r
        txt = open(p).read()
        assert "nx 30; // cells in x" in txt and "ny 15;" in txt, txt
        assert "($nx $ny 1) simpleGrading (1 2 1)   // left" in txt
        assert "(22 $ny 1)" in txt and "simpleGrading ((0.5 0.5 3) (0.5 0.5 0.333) 1 1)" in txt, txt
        assert SD.blockmesh_info(d)["cells"] == r["cellsAfter"]
        # 3-D: one-cell directions are refined too; #calc counts are refused
        with open(p, "w") as f:
            f.write(BMD.replace("type empty", "type patch").replace("nx 20;", 'nx #calc "2*10";'))
        try:
            SD.blockmesh_info(d)
            raise AssertionError("#calc must be refused")
        except SD.StudyError as e:
            assert "#calc" in str(e)
        with open(p, "w") as f:
            f.write(BMD.replace("type empty", "type patch"))
        SD.scale_blockmesh(d, 2)
        assert SD.blockmesh_info(d)["blocks"] == [[40, 20, 2], [30, 20, 2]]
        # scoped macros ($/domain/xCells, $:domain.yCells) and aliases (nz $ny) are followed to the integer they name
        with open(p, "w") as f:
            f.write(BMD.replace("type empty", "type patch").replace("nx 20;", "domain { xCells 20; yCells 6; }\nnx $/domain/xCells;")
                    .replace("ny 10;", "ny $:domain.yCells;\nnz $ny;").replace("($nx $ny 1)", "($nx $ny $nz)"))
        info = SD.blockmesh_info(d)
        assert info["blocks"] == [[20, 6, 6], [15, 6, 1]] and sorted(info["vars"]) == ["domain/xCells", "domain/yCells"], info
        SD.scale_blockmesh(d, 1.5)
        txt = open(p).read()
        assert "xCells 30;" in txt and "yCells 9;" in txt and "nz $ny;" in txt and "nx $/domain/xCells;" in txt, txt
        assert SD.blockmesh_info(d)["blocks"] == [[30, 9, 9], [22, 9, 2]]
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("blockMesh refinement ok")


FIELD = """FoamFile { version 2.0; format ascii; class volVectorField; object U; }
dimensions [0 1 -1 0 0 0 0];
internalField nonuniform List<vector> 3((1 0 0) (2 0 0) (3 0 0));
boundaryField
{
    inlet { type fixedValue; value uniform (3 4 0); }
    wall  { type noSlip; }
    out   { type inletOutlet; inletValue uniform (0 0 0); value nonuniform List<vector> 2((1 1 0) (3 3 0)); }
}
"""


def check_values():
    t = SD.new_value_text
    assert t("nu [0 2 -1 0 0 0 0] 1e-05", 0.02) == "nu [0 2 -1 0 0 0 0] 0.02"
    assert t("[0 2 -1 0 0 0 0] 1e-05", 3e-6) == "[0 2 -1 0 0 0 0] 3e-06"
    assert t("uniform 0", 101325) == "uniform 101325"
    assert t("uniform (3 4 0)", 10, "magnitude") == "uniform (6 8 0)"
    assert t("uniform (1 0 0)", 7, "y") == "uniform (1 7 0)"
    assert t("constant 0.1", 0.25) == "constant 0.25"
    assert t("anything", "table ((0 1) (1 2))", "raw") == "table ((0 1) (1 2))"
    try:
        t("uniform (0 0 0)", 2, "magnitude")
        raise AssertionError("zero vector magnitude must fail")
    except SD.StudyError:
        pass
    d = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(d, "0"))
        with open(os.path.join(d, "0", "U"), "w") as f:
            f.write(FIELD)
        with open(os.path.join(d, "0", "phi"), "w") as f:
            f.write("FoamFile { class surfaceScalarField; object phi; }\ninternalField nonuniform List<scalar> 2(1 2);\n")
        notes = SD.uniformize_fields(d)
        txt = open(os.path.join(d, "0", "U")).read()
        assert "internalField uniform (2 0 0);" in txt, txt
        assert "value uniform (2 2 0);" in txt and "value uniform (3 4 0);" in txt and "inletValue uniform (0 0 0);" in txt, txt
        assert not os.path.exists(os.path.join(d, "0", "phi")) and len(notes) == 2, notes
        # parameter editing on a field file keeps everything else
        p = {"kind": "bc", "field": "U", "patch": "inlet", "key": "value", "mode": "magnitude"}
        SD.apply_param(d, p, 1)
        assert "value uniform (0.6 0.8 0);" in open(os.path.join(d, "0", "U")).read()
    finally:
        shutil.rmtree(d, ignore_errors=True)
    vs = SD._values({"start": 1, "end": 100, "count": 3, "log": True})
    assert vs == [1.0, 10.0, 100.0], vs
    assert SD._values("1, 2.5;4") == [1.0, 2.5, 4.0]
    print("value editing ok")


# ---------------------------------------------------------------------------------------------------------------------
def call(method, path, body=None, params=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def wait_study(d, timeout=240):
    t0 = time.time()
    while True:
        st = call("GET", "study", params={"dir": d})
        if not st["live"]["running"] and st["status"] != "running":
            return st
        if time.time() - t0 > timeout:
            raise AssertionError(f"study did not finish: {st['status']} {[v['status'] for v in st['variants']]}")
        time.sleep(1)


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def check_server():
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    made = []
    ok = False
    try:
        for _ in range(150):
            try:
                call("GET", "env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        ext = call("GET", "ext")
        assert "ext_study" in ext["loaded"], ext
        r = call("POST", "cases/create", {"name": "test_study_cavity", "mode": "tutorial",
                                          "tutorial": "incompressible/icoFoam/cavity/cavity"})
        case = r["path"]
        made.append(case)
        B = os.path.basename(case)  # test_study_cavity (or _2 ... when a failed run kept one)
        u0 = read(os.path.join(case, "0", "U"))
        tp0 = read(os.path.join(case, "constant", "transportProperties"))

        # ---- options and preview
        o = call("GET", "study/options", params={"case": case})
        U = next(f for f in o["fields"] if f["name"] == "U")
        assert U["patches"]["movingWall"]["keys"]["value"] == "uniform (1 0 0)", U
        assert o["viscosity"]["file"] == "constant/transportProperties" and o["meshKind"] == "blockMesh"
        assert o["blockMesh"]["cells"] == 400 and o["blockMesh"]["twoD"]
        defn = {"case": case, "kind": "param", "mode": "factorial", "parallel": 2,
                "params": [{"kind": "bc", "field": "U", "patch": "movingWall", "values": "1, 2"},
                           {"kind": "nu", "values": [0.01, 0.02]}],
                "points": [{"field": "U", "comp": "x", "point": [0.05, 0.08, 0.005]}]}
        pv = call("POST", "study/preview", defn)
        assert pv["n"] == 4 and pv["params"][0]["mode"] == "magnitude" and pv["params"][1]["baseValue"] == 0.01, pv
        assert [v["dir"] for v in pv["variants"]][0] == B + "__U_1__nu_0.01", pv["variants"]
        bad = dict(defn, params=[{"kind": "dict", "file": "system/fvSolution", "path": "PISO/nope", "values": "1"}])
        try:
            call("POST", "study/preview", bad)
            raise AssertionError("missing entry must be rejected")
        except RuntimeError as e:
            assert "400" in str(e) and "nope" in str(e), e

        # ---- parametric study: 4 variants, 2 at a time, as normal jobs
        t0 = time.time()
        st = call("POST", "study/create", defn)
        sdir = st["dir"]
        made.append(sdir)
        assert os.path.basename(sdir) == B + "_study" and os.path.isfile(os.path.join(sdir, "study.json"))
        assert all(not v["exists"] for v in st["variants"])
        call("POST", "study/run", {"dir": sdir})
        seen_jobs = set()
        for _ in range(30):
            js = call("GET", "jobs")["jobs"]
            seen_jobs |= {j["case"] for j in js if B + "_study" in j["case"]}
            running = [j for j in js if j["status"] in ("running", "queued") and B + "_study" in j["case"]]
            assert len(running) <= 2, "at most 2 variants at a time"
            if len(seen_jobs) >= 2:
                break
            time.sleep(0.5)
        st = wait_study(sdir)
        print(f"  parametric study (4 variants) {time.time() - t0:.1f} s")
        assert st["status"] == "done", (st["status"], [(v["status"], v.get("error")) for v in st["variants"]])
        assert all(v["status"] == "done" for v in st["variants"]), [(v["dir"], v["status"], v.get("error")) for v in st["variants"]]
        by = {v["dir"]: v for v in st["variants"]}
        v11, v21 = by[B + "__U_1__nu_0.01"], by[B + "__U_2__nu_0.01"]
        v22 = by[B + "__U_2__nu_0.02"]
        m11, m21 = v11["results"]["metrics"], v21["results"]["metrics"]
        for k in ("res:Ux", "res:p", "field:U:max", "pt:pt1", "mesh:nCells", "run:iterations", "run:wall"):
            assert k in m11, (k, sorted(m11))
        assert m11["mesh:nCells"] == 400 and m11["run:iterations"] >= 100
        assert 1.6 < m21["field:U:max"] / m11["field:U:max"] < 2.4, (m11["field:U:max"], m21["field:U:max"])
        assert m11["pt:pt1"] > 0 and m21["pt:pt1"] > m11["pt:pt1"], (m11["pt:pt1"], m21["pt:pt1"])
        assert v11["results"]["convergence"]["verdict"] == "transient", v11["results"]["convergence"]
        assert st["metricsMeta"]["pt:pt1"]["group"] == "Nokta ölçümleri"
        p22 = v22["path"]
        assert "value           uniform (2 0 0);" in read(os.path.join(p22, "0", "U")) or "uniform (2 0 0)" in read(os.path.join(p22, "0", "U"))
        assert "nu              0.02;" in read(os.path.join(p22, "constant", "transportProperties")) \
            or "0.02" in read(os.path.join(p22, "constant", "transportProperties"))
        assert read(os.path.join(case, "0", "U")) == u0 and read(os.path.join(case, "constant", "transportProperties")) == tp0, \
            "base case must not change"
        assert not [d for d in os.listdir(case) if d not in ("0", "constant", "system", "logs") and not d.startswith(".")], os.listdir(case)
        assert os.path.isfile(os.path.join(p22, "logs", "log.icoFoam")) and os.path.isdir(os.path.join(p22, "0.5"))
        jobs = call("GET", "jobs", params={"case": p22})["jobs"]
        assert jobs and jobs[0]["status"] == "done" and jobs[0]["title"].startswith("Çalışma"), jobs[:1]
        lst = call("GET", "study/list", params={"case": case})
        assert [s["dir"] for s in lst["studies"]] == [sdir] and lst["studies"][0]["nDone"] == 4
        vl = call("GET", "study/list", params={"case": p22})
        assert vl["variantOf"] and os.path.normcase(vl["variantOf"]["study"]) == os.path.normcase(sdir), vl
        saved = json.loads(read(os.path.join(sdir, "study.json")))
        assert saved["status"] == "done" and saved["variants"][0]["results"]["metrics"]["mesh:nCells"] == 400

        # ---- re-collect with a second point
        st2 = call("POST", "study/collect", {"dir": sdir, "points": [{"field": "U", "comp": "x", "point": [0.05, 0.08, 0.005]},
                                                                    {"field": "p", "comp": "", "point": [0.05, 0.05, 0.005]}]})
        assert all("pt:pt2" in v["results"]["metrics"] for v in st2["variants"])

        # ---- comparison (read-only)
        cand = call("GET", "compare/candidates", params={"case": case})
        assert len(cand["variants"]) == 4 and cand["active"]["path"] == os.path.normpath(case)
        res = call("POST", "compare/residuals", {"cases": [v11["path"], v21["path"]]})
        assert all("Ux" in c["fields"] and len(c["fields"]["Ux"]["x"]) > 50 for c in res["cases"]), res["cases"][0].get("error")
        eng = call("POST", "compare/eng", {"cases": [v11["path"], v21["path"]]})
        assert eng["cases"][1]["metrics"]["field:U:max"] > eng["cases"][0]["metrics"]["field:U:max"]
        flds = call("POST", "compare/fields", {"cases": [v11["path"], v21["path"]]})["fields"]
        assert "U" in flds and "p" in flds, flds
        ln = call("POST", "compare/line", {"cases": [v11["path"], v21["path"]], "start": "0.05,0,0.005", "end": "0.05,0.1,0.005",
                                           "n": 50, "fields": "U"})
        assert all(len(c["fields"]["U_x"]) == 50 for c in ln["cases"])
        df = call("POST", "compare/diff", {"a": v11["path"], "b": v21["path"], "field": "U"})
        assert df["sameMesh"] and df["stats"]["mag"]["rms"] > 0 and df["stats"]["x"]["max"] > 0, df
        same = call("POST", "compare/diff", {"a": v11["path"], "b": v11["path"], "field": "p"})
        assert same["sameMesh"] and same["stats"][""]["rms"] == 0

        # ---- mesh independence: current mesh = finest, two coarser meshes (r = 1.5: 20 -> 13 -> 9)
        t0 = time.time()
        g = call("POST", "study/create", {"case": case, "kind": "gci", "gci": {"ratio": 1.5, "n": 3, "base": "fine"},
                                          "points": [{"field": "U", "comp": "x", "point": [0.05, 0.08, 0.005]}]})
        gdir = g["dir"]
        made.append(gdir)
        assert [v["cellsEstimate"] for v in g["variants"]] == [400, 169, 81], [v["cellsEstimate"] for v in g["variants"]]
        call("POST", "study/run", {"dir": gdir})
        g = wait_study(gdir)
        print(f"  GCI study (3 meshes) {time.time() - t0:.1f} s")
        assert all(v["status"] == "done" for v in g["variants"]), [(v["dir"], v["status"], v.get("error")) for v in g["variants"]]
        assert [v["results"]["metrics"]["mesh:nCells"] for v in g["variants"]] == [400, 169, 81]
        assert "13 13 1" in read(os.path.join(g["variants"][1]["path"], "system", "blockMeshDict"))
        rep = call("POST", "study/gci", {"dir": gdir, "metric": "pt:pt1"})
        G = rep["gci"]
        assert [m["N"] for m in rep["meshes"]] == [400, 169, 81] and rep["meshes"][0]["dim"] == 2
        assert close(G["r21"], 20 / 13, 1e-6) and close(G["r32"], 13 / 9, 1e-6), (G["r21"], G["r32"])
        assert G["type"] in ("monotone", "oscillatory", "monotone-divergence", "oscillatory-divergence") and G["text"], G
        if G["type"] == "monotone":
            assert G["p"] > 0 and G["gci21"] > 0 and G["phi_ext21"] is not None
        print(f"  GCI U_x(0.05,0.08): {G['type']}, p={G.get('p')}, GCI21={G.get('gci21')} — {G['text']}")
        rep2 = call("POST", "study/gci", {"dir": gdir, "probe": {"field": "p", "comp": "", "point": [0.05, 0.05, 0.005]}})
        assert rep2["gci"]["text"] and len(rep2["meshes"]) == 3
        assert sorted(s["kind"] for s in call("GET", "study/list", params={"case": case})["studies"]) == ["gci", "param"]
        df = call("POST", "compare/diff", {"a": g["variants"][0]["path"], "b": g["variants"][1]["path"], "field": "U"})
        assert df["sameMesh"] is False, df

        # ---- stop a running study (endTime raised through a dictionary parameter; a blockMeshDict entry re-meshes)
        s3 = call("POST", "study/create", {"case": case, "params": [{"kind": "dict", "file": "system/controlDict", "path": "endTime",
                                                                       "values": "500"},
                                                                      {"kind": "dict", "file": "system/blockMeshDict", "path": "scale",
                                                                       "values": "0.2"}]})
        made.append(s3["dir"])
        call("POST", "study/run", {"dir": s3["dir"]})
        for _ in range(60):
            v = call("GET", "study", params={"dir": s3["dir"]})["variants"][0]
            if v["status"] == "running" and (v.get("jobInfo") or {}).get("lastTime"):
                break
            time.sleep(0.5)
        try:
            call("POST", "study/run", {"dir": s3["dir"]})
            raise AssertionError("second run of a running study must be refused")
        except RuntimeError as e:
            assert "409" in str(e)
        call("POST", "study/stop", {"dir": s3["dir"], "mode": "kill"})
        s3s = wait_study(s3["dir"], 90)
        assert s3s["status"] == "stopped" and s3s["variants"][0]["status"] in ("stopped", "failed"), s3s["variants"][0]
        assert "500" in read(os.path.join(s3s["variants"][0]["path"], "system", "controlDict"))
        steps = [x["name"] for x in call("GET", "jobs", params={"case": s3s["variants"][0]["path"]})["jobs"][0]["steps"]]
        assert "blockMesh" in steps, steps
        assert re.search(r"\bscale\s+0\.2;", read(os.path.join(s3s["variants"][0]["path"], "system", "blockMeshDict")))
        call("POST", "study/delete", {"dir": s3["dir"]})
        assert not os.path.exists(s3["dir"])
        made.remove(s3["dir"])
        ok = True
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()
        if ok:
            for d in made:
                shutil.rmtree(d, ignore_errors=True)
        else:
            print("kept for inspection:", made)
    print("server: parametric study, GCI study, comparison, stop ok")


if __name__ == "__main__":
    check_gci()
    check_blockmesh()
    check_values()
    if "--unit" not in sys.argv:
        check_server()
    print("ALL OK")
