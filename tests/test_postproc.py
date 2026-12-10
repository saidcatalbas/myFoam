"""Son İşlem Fonksiyonları (server/postproc.py + server/ext_post.py) with the native OpenFOAM build.

1. Unit: every catalog entry cleans and renders (postProcess dictionary and controlDict entry), unsafe input is refused,
   time arguments / time selection, table readers, postProcess -list parsing.
2. OpenFOAM accepts every rendered dictionary: all catalog entries (except the thermo-only ones) run in one job on a
   solved copy of the demo case "kure" (utility entries in one postProcess step, solver entries in one
   simpleFoam -postProcess step), and the same functions written into controlDict run with simpleFoam -postProcess.
3. End to end through the API: the collector finds the outputs (fields, tables, probes, sets, VTK surfaces / stream
   lines, histogram), inlet/outlet mass balance, table endpoint and its path checks, a time range with fieldAverage,
   and the parallel path on a decomposed-only copy (mpiexec + reconstructPar).

Needs ~/myFoam/cases/kure (solved; tools/test-native.ps1 puts a copy into the sandbox) or MYFOAM_KURE=<case>.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
import foamdict as fd  # noqa: E402
import polymesh as pm  # noqa: E402
import postproc as PP  # noqa: E402

PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8812)
BASE = f"http://127.0.0.1:{PORT}"
CASES = os.path.expanduser("~/myFoam/cases")
FAILS = []
THERMO = {e["id"] for e in PP.CATALOG if e.get("needsThermo")}


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        FAILS.append(msg)
    return cond


def req(method, path, body=None, params=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    headers = {"X-myFoam": "1"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {path} -> {e.code}: {txt[:3000]}")


def status_of(method, path, body=None, params=None):
    try:
        req(method, path, body, params)
        return 200
    except RuntimeError as e:
        m = re.search(r"-> (\d+):", str(e))
        return int(m.group(1)) if m else -1


def wait_job(jid, timeout=900):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = req("GET", "/api/job", params={"id": jid})
        if j["status"] not in ("running", "queued"):
            return j
        time.sleep(0.5)
    raise RuntimeError("job timeout")


# ---------------------------------------------------------------------------------------------------------------
# functions with test parameters
# ---------------------------------------------------------------------------------------------------------------
B = [[-2.5, -2.0, -2.0], [5.5, 2.0, 2.0]]            # kure bounds (sphere "kure" at the origin)


def defaults(e):
    return {p["k"]: json.loads(json.dumps(p["def"])) for p in e["params"] if p["def"] is not None}


OVERRIDES = {
    "add": {"fields": ["p", "p"]},
    "subtract": {"fields": ["p", "p"]},
    "exprField": {"field": "pTot2", "expression": "p + 0.5*magSqr(U)", "dimensions": "[0 2 -2 0 0 0 0]"},
    "pressure": {"mode": "staticCoeff", "UInf": [10, 0, 0], "rhoInf": 1.225},
    "forceCoeffs": {"magUInf": 10, "Aref": 0.785398, "lRef": 1},
    "surfaceFieldValue": {"patches": ["inlet", "outlet"], "operation": "sum", "fields": ["phi"]},
    "volFieldValue": {"operation": "volAverage", "fields": ["p", "U"]},
    "pressureDrop": {"patch1": "inlet", "patch2": "outlet"},
    "probes": {"fields": ["U", "p"], "points": [[-1.0, 0.5, 0.0], [1.5, 0.0, 0.0]]},
    "sets": {"fields": ["p", "U"], "lines": [{"name": "line1", "start": [-2.4, 0.7, 0], "end": [5.4, 0.7, 0], "nPoints": 100}]},
    "surfaces": {"fields": ["p", "U"], "surfaces": [{"name": "zcut", "kind": "cuttingPlane", "point": [1.5, 0, 0], "normal": [0, 0, 1]},
                                                    {"name": "p0", "kind": "isoSurface", "isoField": "p", "isoValue": 0},
                                                    {"name": "ball", "kind": "patch", "patches": ["kure"]}]},
    "streamLine": {"seed": "line", "start": [-2.3, -1.0, 0.05], "end": [-2.3, 1.0, 0.05], "nPoints": 20},
    "isoSurface": {"isoField": "p", "isoValue": 0, "fields": ["p", "U"]},
    "cuttingPlane": {"point": [1.5, 0, 0], "normal": [0, 1, 0], "fields": ["p", "U"]},
    "histogram": {"field": "p", "nBins": 30},
    "func": {"func": "flowRatePatch(name=outlet)", "mode": "utility"},
}


def test_func(e, name=None, **over):
    params = defaults(e)
    params.update(json.loads(json.dumps(OVERRIDES.get(e["id"], {}))))
    params.update(over)
    return {"id": f"t{e['id']}", "kind": e["id"], "name": name or f"t_{e['id']}", "enabled": True, "params": params}


def all_funcs():
    fns = [test_func(e) for e in PP.CATALOG if e["id"] not in THERMO]
    # a second variant of a few entries (other options)
    fns.append(test_func(PP.BY_ID["pressure"], name="t_pTotal", mode="total"))
    fns.append(test_func(PP.BY_ID["sets"], name="t_setsCsv", setFormat="csv", setType="midPoint"))
    fns.append(test_func(PP.BY_ID["func"], name="t_funcSolver", func="turbulenceFields(k)", mode="solver"))
    for f in fns:
        f["id"] = f["name"].replace("_", "")
    return fns


# ---------------------------------------------------------------------------------------------------------------
# 1. unit
# ---------------------------------------------------------------------------------------------------------------
def unit():
    print("== unit")
    ctx = {"centre": [1.5, 0, 0], "walls": ["kure"], "lineStart": [-2.5, 0, 0], "lineEnd": [5.5, 0, 0], "region": "",
           "bounds": B}
    for f in all_funcs() + [test_func(PP.BY_ID[k]) for k in THERMO]:
        try:
            c = PP.clean(f, ctx)
        except PP.PostError as ex:
            check(False, f"clean {f['name']}: {ex}")
            continue
        if c["kind"] == "func":
            check(PP.fo_names(c) == [c["params"]["func"]], f"fo_names of free -func {c['name']}")
            continue
        for cd in (False, True):
            d = PP.render(c, dict(ctx, controlDict=cd))
            txt = fd.new_file_text("x", {"functions": d}, location="system")
            back = (fd.loads(txt).to_json() or {}).get("functions") or {}
            ok = set(back) == set(d) and all(isinstance(v, dict) and v.get("type") for v in back.values())
            if cd:
                ok = ok and all(v.get("writeControl") for v in back.values())
            check(ok, f"render {c['name']} ({'controlDict' if cd else 'postProcess'}) -> {sorted(d)}")
        check(set(PP.render(c, ctx)) <= set(PP.fo_names(c)), f"fo_names cover the rendered objects of {c['name']}")
    # defaults that come from the mesh: walls for forces, centre for an empty plane point
    c = PP.clean({"kind": "forceCoeffs", "name": "fc"}, ctx)
    check(c["params"]["patches"] == ["kure"], "forceCoeffs patches default to the wall patches")
    c = PP.clean({"kind": "cuttingPlane", "name": "cp", "params": {"point": None}}, ctx)
    check(c["params"]["point"] == [1.5, 0, 0], "empty plane point = mesh centre")
    d = PP.render(PP.clean({"kind": "mag", "name": "m"}, ctx), dict(ctx, region="fluid"))
    check(d["m"].get("region") == "fluid", "region entry for multi-region cases")
    d = PP.render(PP.clean({"kind": "forceCoeffs", "name": "fc"}, ctx), ctx)["fc"]
    check(all(k in d for k in ("CofR", "liftDir", "dragDir", "magUInf", "lRef", "Aref")), "forceCoeffs keys as control.js writes them")
    # unsafe / invalid input is refused
    bad = [
        {"kind": "mag", "name": "1x"},
        {"kind": "mag", "name": "m", "params": {"field": "U;rm"}},
        {"kind": "mag", "name": "m", "params": {"field": "U }\n#include \"x\""}},
        {"kind": "exprField", "name": "e", "params": {"expression": "p + $x"}},
        {"kind": "exprField", "name": "e", "params": {"expression": "p\"; system"}},
        {"kind": "exprField", "name": "e", "params": {"expression": "p + (U"}},
        {"kind": "exprField", "name": "e", "params": {"dimensions": "[0 2 -2]"}},
        {"kind": "func", "name": "f", "params": {"func": "mag(U) #includeEtc"}},
        {"kind": "func", "name": "f", "params": {"func": "mag(U}"}},
        {"kind": "pressureDrop", "name": "d", "params": {"patch1": "inlet", "patch2": "inlet"}},
        {"kind": "add", "name": "a", "params": {"fields": ["p"]}},
        {"kind": "nope", "name": "n"},
        {"kind": "sets", "name": "s", "params": {"lines": [{"name": "a b", "start": [0, 0, 0], "end": [1, 0, 0]}]}},
        {"kind": "probes", "name": "p", "params": {"points": [["x", 0, 0]]}},
        {"kind": "probes", "name": "p", "params": {"points": []}},
        {"kind": "surfaceFieldValue", "name": "s", "params": {"patches": ["in let"]}},
        {"kind": "surfaceFieldValue", "name": "s", "params": {"patches": []}},
        {"kind": "pressure", "name": "p", "params": {"mode": "bogus"}},
        {"kind": "histogram", "name": "h", "params": {"nBins": -3}},
        {"kind": "surfaces", "name": "s", "params": {"surfaces": [{"name": "x", "kind": "sphere"}]}},
    ]
    for f in bad:
        try:
            PP.clean(f, ctx)
            check(False, f"refused: {json.dumps(f, ensure_ascii=False)[:90]}")
        except PP.PostError:
            check(True, f"refused: {json.dumps(f, ensure_ascii=False)[:90]}")
    # time options
    check(PP.time_args({"mode": "latest"}) == ["-latestTime"], "time: latest")
    check(PP.time_args({"mode": "time", "value": "200"}) == ["-time", "200"], "time: one")
    check(PP.time_args({"mode": "range", "value": "200:206"}) == ["-time", "200:206", "-noZero"], "time: range without 0")
    check(PP.time_args({"mode": "range", "value": "0:206", "zero": True}) == ["-time", "0:206"], "time: range with 0")
    check(PP.time_args({"mode": "list", "value": "202,206"}) == ["-time", "202,206", "-noZero"], "time: list")
    check(PP.time_args({"mode": "all"}) == ["-noZero"], "time: all without 0")
    av = ["0", "100", "200", "202"]
    check(PP.select_times(av, {"mode": "range", "value": "50:200"}) == ["100", "200"], "select range")
    check(PP.select_times(av, {"mode": "all"}) == ["100", "200", "202"], "select all (no 0)")
    check(PP.select_times(av, {"mode": "all", "zero": True}) == av, "select all with 0")
    check(PP.select_times(av, {"mode": "list", "value": "100,202"}) == ["100", "202"], "select list")
    check(PP.select_times(av, {"mode": "latest"}) == ["202"], "select latest")
    for bad_spec in ({"mode": "time", "value": "1;2"}, {"mode": "range", "value": "a:b"}, {"mode": "list", "value": "1,x"}):
        try:
            PP.time_args(bad_spec)
            check(False, f"bad time spec refused {bad_spec}")
        except PP.PostError:
            check(True, f"bad time spec refused {bad_spec}")
    # readers
    tmp = tempfile.mkdtemp(prefix="pp-unit-")
    try:
        p = os.path.join(tmp, "a.dat")
        with open(p, "w", newline="\n") as f:
            f.write("# Force\n# CofR : (0 0 0)\n# Time\tp\tU\n1\t1.5\t(3 4 0)\n2\t2.5\t(0 0 2)\n")
        t = PP.read_dat(p)
        names = [s["name"] for s in t["series"]]
        check(names == ["p", "U_x", "U_y", "U_z", "U_mag"] and t["series"][4]["y"] == [5.0, 2.0] and t["nRows"] == 2,
              f"read_dat vector columns {names}")
        p = os.path.join(tmp, "fieldMinMax.dat")
        with open(p, "w", newline="\n") as f:
            f.write("# Time field min location(min) max location(max)\n1 mag(U) 0 (1 2 2) 5 (4 5 6)\n1 p -1 (0 0 0) 2 (1 1 1)\n")
        t = PP.read_dat(p)
        names = [s["name"] for s in t["series"]]
        check("mag(U): min" in names and "p: max" in names and "mag(U): location(min)_mag" in names, f"read_dat text columns {names[:6]}")
        sm = PP.table_summary(t)
        check(sm and any(c["name"] == "p: min" and c["last"] == -1 for c in sm["columns"]), "table_summary last value")
        p = os.path.join(tmp, "wallShearStress.dat")
        with open(p, "w", newline="\n") as f:
            f.write("# Wall shear stress\n# Time patch min max\n1 wall (-6 -1 0) (-1 2 0)\n")
        names = [s["name"] for s in PP.read_dat(p)["series"]]
        check(names == ["wall: min_x", "wall: min_y", "wall: min_z", "wall: max_x", "wall: max_y", "wall: max_z"],
              f"read_dat: no magnitude of per-component min/max vectors {names}")
        p = os.path.join(tmp, "line1_p_U.xy")
        with open(p, "w", newline="\n") as f:
            f.write("0 1 1 0 0\n1 2 0 3 4\n")
        s = PP.read_set(p, ["U", "p"], {"U": "volVectorField", "p": "volScalarField"})
        names = [x["name"] for x in s["series"]]
        check(names == ["p", "U_x", "U_y", "U_z", "U_mag"] and s["series"][-1]["y"][-1] == 5.0, f"read_set raw {names}")
        out = "Available configured functionObjects:\n3\n(\nCourantNo\nflowRatePatch\nmag\n)\n"
        check(PP.parse_list_output(out) == ["CourantNo", "flowRatePatch", "mag"], "postProcess -list parsing")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------------------------------------------
# 2./3. OpenFOAM through the API
# ---------------------------------------------------------------------------------------------------------------
def kure_source():
    for p in (os.environ.get("MYFOAM_KURE"), os.path.join(CASES, "kure")):
        if p and os.path.isfile(os.path.join(p, "system", "controlDict")) and os.path.isdir(os.path.join(p, "200")):
            return p
    return None


def fresh(name):
    dst = os.path.join(CASES, name)
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(kure_source(), dst, ignore=shutil.ignore_patterns("postProcessing", ".myfoam", "myFoamPost*", "processor*"))
    return dst


ERR_RE = re.compile(r"FOAM FATAL|FatalError|FatalIOError|Unknown function type|Unknown function object|Cannot find")


def log_errors(case, steps):
    out = []
    for s in steps:
        p = os.path.join(case, "logs", s["log"]) if s.get("log") else None
        if not p or not os.path.isfile(p):
            continue
        with open(p, encoding="utf-8", errors="replace") as f:
            for ln in f:
                if ERR_RE.search(ln):
                    out.append(f"{s['log']}: {ln.strip()[:160]}")
    return out


def run_post(case, funcs, times=None, parallel="auto", reconstruct=True):
    r = req("POST", "/api/post/run", {"case": case, "funcs": funcs, "times": times or {"mode": "latest"},
                                      "parallel": parallel, "reconstruct": reconstruct})
    j = wait_job(r["job"]["id"])
    last = req("GET", "/api/post/last", params={"case": case})
    return r["plan"], j, last


def field_names(last):
    return {f["name"]: f for f in (last.get("result") or {}).get("fields", [])}


def by_fn(last, name):
    return ((last.get("result") or {}).get("byFunction") or {}).get(name) or {}


def col(item, name):
    for c in ((item or {}).get("summary") or {}).get("columns", []):
        if c["name"] == name:
            return c
    return None


def e2e_all():
    print("== all catalog entries on kure (postProcess + simpleFoam -postProcess)")
    case = fresh("t_post_all")
    st = req("GET", "/api/post/state", params={"case": case})
    ctx = st["context"]
    pn = {p["name"]: p["type"] for p in ctx["patches"]}
    check(pn.get("kure") == "wall" and "inlet" in pn and "outlet" in pn, f"state: patches {pn}")
    check(ctx["walls"] == ["kure"], "state: wall patches")
    check(ctx["application"] == "simpleFoam" and ctx["solverOk"], "state: solver found")
    check({"U", "p", "phi"} <= {f["name"] for f in ctx["fields"]}, "state: fields of the latest time (vol + surface)")
    check(ctx["times"]["root"][-1] == "200", "state: times")
    cat = req("GET", "/api/post/catalog")
    check(len(cat["entries"]) == len(PP.CATALOG) and cat["groups"], "catalog endpoint")
    fns = all_funcs()
    sv = req("POST", "/api/post/save", {"case": case, "funcs": fns, "settings": {"times": {"mode": "latest"}, "parallel": "auto"}})
    check(len(sv["funcs"]) == len(fns), "save: functions stored")
    with open(os.path.join(case, ".myfoam", "post.json"), "rb") as f:
        raw = f.read()
    check(b"\r\n" not in raw, "post.json written with LF line endings")
    pv = req("POST", "/api/post/preview", {"case": case, "func": {"kind": "exprField", "name": "e", "params": {"expression": "p $x"}}})
    check(pv["ok"] is False and pv["error"], "preview reports invalid parameters")
    pv = req("POST", "/api/post/preview", {"case": case, "func": test_func(PP.BY_ID["forceCoeffs"])})
    check(pv["ok"] and "forceCoeffs" in pv["text"] and pv["mode"] == "solver", "preview renders a dictionary")
    t0 = time.time()
    plan, job, last = run_post(case, fns)
    print(f"   job {job['status']} in {time.time() - t0:.0f} s; steps: {[s['name'] for s in plan['steps']]}")
    steps = last.get("steps") or []
    check(job["status"] == "done" and steps and all(s["status"] == "done" for s in steps),
          f"all steps succeeded {[(s['name'], s['status'], s['rc']) for s in steps]}")
    for s in steps:
        if s.get("tail"):
            print("   ---- tail of", s["name"], "\n" + s["tail"])
    apps = [s["app"] for s in plan["steps"]]
    check(apps == ["simpleFoam", "postProcess"], f"one solver step and one postProcess step {apps}")
    args = plan["steps"][1]["args"]
    check("-dict" in args and "system/myFoamPost" in args and "-fields" in args and "-latestTime" in args,
          f"postProcess arguments {args}")
    check("-funcs" in args and "(flowRatePatch(name=outlet))" in args, "free -func entry passed with -funcs")
    errs = log_errors(case, steps)
    check(not errs, f"no OpenFOAM errors in the logs {errs[:6]}")
    fl = field_names(last)
    for n in ("mag(U)", "Ux", "grad(p)", "div(phi)", "vorticity", "Q", "Lambda2", "enstrophy", "flowType", "Co", "Pe",
              "static(p)_coeff", "total(p)", "add(p,p)", "subtract(p,p)", "pTot2", "C", "V", "turbulenceProperties_k",
              "turbulenceProperties_R", "yPlus", "wallShearStress", "UMean", "pPrime2Mean"):
        check(n in fl and "200" in fl[n]["times"], f"field written: {n}")
    # tables
    inlet = by_fn(last, "t_surfaceFieldValue").get("tables") or []
    fin = [t for t in inlet if t["fo"].endswith("_inlet")]
    fout = [t for t in inlet if t["fo"].endswith("_outlet")]
    ci = col(fin[0], "sum(phi)") if fin else None
    co = col(fout[0], "sum(phi)") if fout else None
    check(ci and co and abs(ci["last"] + co["last"]) < 1e-3 * abs(ci["last"]),
          f"mass balance inlet {ci and ci['last']} + outlet {co and co['last']} = 0")
    vf = (by_fn(last, "t_volFieldValue").get("tables") or [None])[0]
    check(col(vf, "volAverage(p)") is not None and col(vf, "volAverage(U)_x") is not None, "volFieldValue table (volAverage p, U)")
    mm = (by_fn(last, "t_fieldMinMax").get("tables") or [None])[0]
    check(col(mm, "mag(U): max") and col(mm, "mag(U): max")["last"] > 5, "fieldMinMax max |U| with location")
    fc = by_fn(last, "t_forceCoeffs").get("tables") or []
    cd = next((col(t, "Cd") for t in fc if col(t, "Cd")), None)
    check(cd and 0.05 < cd["last"] < 2, f"forceCoeffs Cd = {cd and cd['last']}")
    fo = by_fn(last, "t_forces").get("tables") or []
    check(any(col(t, "total_x") for t in fo), "forces table (total_x)")
    yp = by_fn(last, "t_yPlus").get("tables") or []
    ypa = next((col(t, "kure: average") for t in yp if col(t, "kure: average")), None)
    check(ypa and 1 < ypa["last"] < 1000, f"yPlus table average {ypa and ypa['last']}")
    pdp = (by_fn(last, "t_pressureDrop").get("tables") or [None])[0]
    check(pdp and pdp.get("summary") and pdp["summary"]["columns"], "pressure drop table")
    fs = (by_fn(last, "t_fieldStatistics").get("tables") or [None])[0]
    check(fs and fs.get("summary") and fs["summary"]["columns"], "fieldStatistics table")
    fr = by_fn(last, "t_func").get("tables") or []
    check(any(col(t, "sum(phi)") for t in fr), "free -func flowRatePatch(name=outlet) table")
    hist = by_fn(last, "t_histogram").get("histograms") or []
    check(hist and col(hist[0], "dataCounts"), "histogram")
    pr = by_fn(last, "t_probes").get("probes") or []
    check({p["file"] for p in pr} >= {"U", "p"}, f"probes U, p {[p['file'] for p in pr]}")
    sets = by_fn(last, "t_sets").get("sets") or []
    check(sets and col(sets[0], "U_mag") and col(sets[0], "p"), f"line sample raw {[s['file'] for s in sets]}")
    sc = by_fn(last, "t_setsCsv").get("sets") or []
    check(sc and sc[0]["file"].endswith(".csv") and sc[0].get("summary"), f"line sample csv {[s['file'] for s in sc]}")
    vtk = {k: [v["file"] for v in by_fn(last, k).get("vtk") or []] for k in ("t_surfaces", "t_isoSurface", "t_cuttingPlane", "t_streamLine")}
    check({"zcut.vtp", "p0.vtp", "ball.vtp"} <= set(vtk["t_surfaces"]), f"surfaces VTK {vtk['t_surfaces']}")
    check(vtk["t_isoSurface"] and vtk["t_cuttingPlane"], f"iso surface / cutting plane VTK {vtk['t_isoSurface']} {vtk['t_cuttingPlane']}")
    check(vtk["t_streamLine"], f"stream lines VTK {vtk['t_streamLine']}")
    # the table endpoint and its path checks
    if fc:
        t = req("GET", "/api/post/table", params={"case": case, "path": fc[0]["path"]})
        check(any(s["name"] == "Cd" for s in t["series"]), "table endpoint: coefficient.dat")
    if sets:
        t = req("GET", "/api/post/table", params={"case": case, "path": sets[0]["path"], "fields": "p,U"})
        check(len(t["series"]) == 5 and t["nRows"] == 100, f"table endpoint: line sample {[s['name'] for s in t['series']]}")
    if sc:
        t = req("GET", "/api/post/table", params={"case": case, "path": sc[0]["path"], "fields": "p,U"})
        names = [s["name"] for s in t["series"]]
        check("p" in names and any(n.startswith("U") for n in names) and t["nRows"] > 10, f"table endpoint: csv line sample {names}")
    check(status_of("GET", "/api/post/table", params={"case": case, "path": "system/controlDict"}) == 400, "table endpoint refuses files outside postProcessing")
    check(status_of("GET", "/api/post/table", params={"case": case, "path": "postProcessing/../system/controlDict"}) in (400, 403),
          "table endpoint refuses ../")
    # VTK files load through the viewer endpoint
    if vtk["t_cuttingPlane"]:
        item = by_fn(last, "t_cuttingPlane")["vtk"][0]
        r = urllib.request.Request(BASE + "/api/viz/vtk?" + urllib.parse.urlencode({"case": case, "path": item["path"]}), headers={"X-myFoam": "1"})
        with urllib.request.urlopen(r, timeout=60) as resp:
            check(len(resp.read()) > 1000, "cutting plane loads in the 3D view (viz/vtk)")
    # outputs stay available after a server-side re-scan
    again = req("GET", "/api/post/last", params={"case": case, "refresh": "1"})
    check(len(field_names(again)) == len(fl), "re-scan finds the same fields")
    return case


def e2e_controldict(src_case):
    print("== the same functions written into controlDict (simpleFoam -postProcess runs them)")
    case = fresh("t_post_ctl")
    fns = all_funcs()
    r = req("POST", "/api/post/controldict", {"case": case, "funcs": fns, "op": "add"})
    names = r["inControlDict"]["names"]
    check({"t_mag", "t_forceCoeffs", "t_surfaceFieldValue_inlet", "t_probes"} <= set(names), f"controlDict functions {len(names)}")
    check("flowRatePatch(name=outlet)" in r["inControlDict"]["calls"], "free -func written as #includeFunc")
    check("myFoamMinMax" in names, "existing controlDict functions kept")
    with open(os.path.join(case, "system", "controlDict"), "rb") as f:
        check(b"\r\n" not in f.read(), "controlDict keeps LF line endings")
    j = req("POST", "/api/run", {"case": case, "steps": [{"app": "simpleFoam", "args": ["-postProcess", "-latestTime"]}], "title": "ctl"})
    j = wait_job(j["id"])
    check(j["status"] == "done", f"simpleFoam -postProcess with every function in controlDict: {j['status']}")
    errs = log_errors(case, j["steps"])
    check(not errs, f"no OpenFOAM errors {errs[:6]}")
    for n in ("mag(U)", "Q", "yPlus", "static(p)_coeff", "pTot2"):
        check(os.path.exists(os.path.join(case, "200", n)), f"controlDict run wrote {n}")
    check(os.path.isdir(os.path.join(case, "postProcessing", "t_forceCoeffs")), "controlDict run wrote forceCoeffs")
    r = req("POST", "/api/post/controldict", {"case": case, "funcs": fns, "op": "remove"})
    check(not [n for n in r["inControlDict"]["names"] if n.startswith("t_")] and not r["inControlDict"]["calls"],
          f"functions removed again {r['inControlDict']}")
    shutil.rmtree(case, ignore_errors=True)


def set_control(case, **kv):
    p = os.path.join(case, "system", "controlDict")
    d = fd.load(p)
    for k, v in kv.items():
        d.set([k], v)
    fd.save(d)


def e2e_range():
    print("== time range: a few more iterations, fieldAverage over 202:206")
    case = fresh("t_post_range")
    set_control(case, endTime="206", writeInterval="2", startFrom="latestTime")
    j = req("POST", "/api/run", {"case": case, "steps": [{"app": "simpleFoam"}], "title": "range"})
    j = wait_job(j["id"])
    times = sorted([d for d in os.listdir(case) if re.fullmatch(r"\d+", d)], key=int)
    check(j["status"] == "done" and times[-4:] == ["200", "202", "204", "206"], f"solver wrote {times}")
    fns = [test_func(PP.BY_ID["fieldAverage"], fields=["p"], base="iteration"), test_func(PP.BY_ID["mag"])]
    plan, job, last = run_post(case, fns, times={"mode": "range", "value": "202:206"})
    args = plan["steps"][0]["args"]
    check(job["status"] == "done" and plan["times"] == ["202", "204", "206"], f"range selected {plan['times']}")
    check("-time" in args and "202:206" in args and "-noZero" in args, f"range arguments {args}")
    fl = field_names(last)
    check("pMean" in fl and "206" in fl["pMean"]["times"], f"pMean written {fl.get('pMean')}")
    check("mag(U)" in fl and fl["mag(U)"]["times"] == ["202", "204", "206"], f"mag(U) at every selected time {fl.get('mag(U)')}")
    try:
        m = pm.Mesh(os.path.join(case, "constant", "polyMesh"))
        ps = [pm.Field(os.path.join(case, t, "p"), m).internal for t in ("202", "204", "206")]
        pmean = pm.Field(os.path.join(case, "206", "pMean"), m).internal
        err = float(np.max(np.abs(pmean - np.mean(ps, axis=0))))
        check(err < 1e-6 * max(1.0, float(np.max(np.abs(ps[-1])))), f"pMean = mean of p over the range (max error {err:.2e})")
    except Exception as ex:  # noqa
        check(False, f"pMean comparison: {ex}")
    plan, job, last = run_post(case, [test_func(PP.BY_ID["Q"])], times={"mode": "list", "value": "200,206"})
    fl = field_names(last)
    check(job["status"] == "done" and fl.get("Q", {}).get("times") == ["200", "206"], f"time list 200,206 {fl.get('Q')}")
    shutil.rmtree(case, ignore_errors=True)


def e2e_parallel():
    print("== parallel: decomposed-only latest time")
    case = fresh("t_post_par")
    j = req("POST", "/api/run", {"case": case, "steps": [{"app": "decomposePar", "args": ["-latestTime", "-force"]}], "title": "dec"})
    j = wait_job(j["id"])
    check(j["status"] == "done" and os.path.isdir(os.path.join(case, "processor0", "200")), "decomposePar -latestTime")
    shutil.rmtree(os.path.join(case, "200"))
    st = req("GET", "/api/post/state", params={"case": case})
    check(st["context"]["times"]["nProcs"] == 4 and st["context"]["fieldsFrom"] == "processor0", f"state sees processor data {st['context']['times']}")
    fns = [test_func(PP.BY_ID["mag"]), test_func(PP.BY_ID["Q"]), test_func(PP.BY_ID["yPlus"]),
           test_func(PP.BY_ID["surfaceFieldValue"]), test_func(PP.BY_ID["cuttingPlane"])]
    plan, job, last = run_post(case, fns)
    steps = last.get("steps") or []
    check(plan["parallel"] and plan["np"] == 4, f"auto mode chose parallel ({plan['np']} ranks)")
    check([s["app"] for s in plan["steps"]] == ["simpleFoam", "postProcess", "reconstructPar"] and all(s.get("parallel") for s in plan["steps"][:2]),
          f"steps {[(s['app'], s.get('np')) for s in plan['steps']]}")
    check(job["status"] == "done" and all(s["status"] == "done" for s in steps), f"parallel job {[(s['name'], s['status']) for s in steps]}")
    errs = log_errors(case, steps)
    check(not errs, f"no OpenFOAM errors {errs[:6]}")
    fl = field_names(last)
    for n in ("mag(U)", "Q", "yPlus"):
        f = fl.get(n) or {}
        check("processor0" in f.get("where", []) and "case" in f.get("where", []), f"{n} written in processor* and reconstructed {f.get('where')}")
        check(os.path.exists(os.path.join(case, "processor3", "200", n)), f"{n} in processor3/200")
    sfv = by_fn(last, "t_surfaceFieldValue").get("tables") or []
    ci = next((col(t, "sum(phi)") for t in sfv if t["fo"].endswith("_inlet")), None)
    check(ci and abs(ci["last"]) > 1, f"parallel surfaceFieldValue inlet flow {ci and ci['last']}")
    check(by_fn(last, "t_cuttingPlane").get("vtk"), "parallel cutting plane VTK")
    shutil.rmtree(case, ignore_errors=True)


def e2e_cht():
    src = next((p for p in (os.environ.get("MYFOAM_CHT"), os.path.join(CASES, "chtBlock"))
                if p and os.path.isfile(os.path.join(p, "constant", "regionProperties"))), None)
    if not src:
        print("== multi-region: SKIP (no solved ~/myFoam/cases/chtBlock; set MYFOAM_CHT)")
        return
    print("== multi-region (CHT): -region and the region entry")
    case = os.path.join(CASES, "t_post_cht")
    shutil.rmtree(case, ignore_errors=True)
    shutil.copytree(src, case, ignore=shutil.ignore_patterns("postProcessing", ".myfoam", "myFoamPost*", "processor*"))
    st = req("GET", "/api/post/state", params={"case": case, "region": "fluid"})
    ctx = st["context"]
    regs = [r["name"] for r in ctx["regions"]]
    check(len(regs) >= 2 and "fluid" in regs, f"state lists the regions {regs}")
    flow = [p["name"] for p in ctx["patches"] if p["type"] == "patch"]
    check({"T", "U"} <= {f["name"] for f in ctx["fields"]} and ctx["walls"], f"fluid region: fields, walls {ctx['walls']}, flow patches {flow}")
    fns = [test_func(PP.BY_ID["mag"]), test_func(PP.BY_ID["fieldMinMax"], fields=["T"]),
           test_func(PP.BY_ID["surfaceFieldValue"], patches=flow[:2]), test_func(PP.BY_ID["wallHeatFlux"])]
    r = req("POST", "/api/post/run", {"case": case, "region": "fluid", "funcs": fns, "times": {"mode": "latest"}})
    j = wait_job(r["job"]["id"])
    last = req("GET", "/api/post/last", params={"case": case})
    steps = last.get("steps") or []
    check(all(s["args"][-2:] == ["-region", "fluid"] for s in r["plan"]["steps"]), "every step gets -region fluid")
    check(j["status"] == "done" and all(s["status"] == "done" for s in steps), f"multi-region job {[(s['name'], s['status']) for s in steps]}")
    check(not log_errors(case, steps), "no OpenFOAM errors")
    fl = field_names(last)
    check("mag(U)" in fl and "wallHeatFlux" in fl, f"region fields found {sorted(fl)}")
    mm = (by_fn(last, "t_fieldMinMax").get("tables") or [None])[0]
    check(col(mm, "T: max") and col(mm, "T: max")["last"] > 300, "fieldMinMax T of the fluid region (postProcessing/fluid/…)")
    sv = by_fn(last, "t_surfaceFieldValue").get("tables") or []
    sums = [col(t, "sum(phi)")["last"] for t in sv if col(t, "sum(phi)")]
    check(len(sums) == 2 and abs(sum(sums)) < 1e-3 * max(abs(x) for x in sums), f"fluid mass balance {sums}")
    check(not (last.get("result") or {}).get("other"), "no outputs misfiled under other")
    r = req("POST", "/api/post/run", {"case": case, "region": "heater", "funcs": [test_func(PP.BY_ID["volFieldValue"], fields=["T"])]})
    j = wait_job(r["job"]["id"])
    last = req("GET", "/api/post/last", params={"case": case})
    vf = (by_fn(last, "t_volFieldValue").get("tables") or [None])[0]
    check(j["status"] == "done" and col(vf, "volAverage(T)") and col(vf, "volAverage(T)")["last"] > 300, "solid region volume average of T")
    shutil.rmtree(case, ignore_errors=True)


def e2e_funcs(case):
    print("== installed functions (postProcess -list) and argument hints")
    r = req("GET", "/api/post/funcs", params={"case": case})
    check(len(r["funcs"]) > 30 and "flowRatePatch" in r["funcs"] and "mag" in r["funcs"], f"postProcess -list: {len(r['funcs'])} functions")
    r2 = req("GET", "/api/post/funcs", params={"case": case})
    check(r2.get("cached") is True, "postProcess -list cached")
    h = req("GET", "/api/post/funchint", params={"name": "flowRatePatch"})
    check(any(a["name"] == "name" for a in h["args"]) and h["call"].startswith("flowRatePatch("), f"hint {h['call']}")
    check(status_of("GET", "/api/post/funchint", params={"name": "../../etc"}) == 404, "hint refuses odd names")
    # refused runs
    check(status_of("POST", "/api/post/run", {"case": case, "funcs": [{"kind": "mag", "name": "m", "params": {"field": "U;x"}}]}) == 400,
          "run refuses invalid functions")
    check(status_of("POST", "/api/post/run", {"case": case, "funcs": [test_func(PP.BY_ID["mag"])], "times": {"mode": "time", "value": "999"}}) == 400,
          "run refuses times without data")
    check(status_of("POST", "/api/post/run", {"case": case, "funcs": [test_func(PP.BY_ID["mag"])], "parallel": "parallel"}) == 400,
          "run refuses parallel on a case without processor*")


def main():
    unit()
    if not kure_source():
        print("SKIP OpenFOAM part: no solved ~/myFoam/cases/kure (set MYFOAM_KURE)")
        return 1 if FAILS else 0
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            try:
                req("GET", "/api/env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        ext = req("GET", "/api/ext")
        check("ext_post" in ext["loaded"], f"ext_post loaded {ext.get('errors', {}).get('ext_post', '')[:500]}")
        case = e2e_all()
        e2e_funcs(case)
        e2e_controldict(case)
        e2e_range()
        e2e_parallel()
        e2e_cht()
        shutil.rmtree(case, ignore_errors=True)
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()
    print(f"\n{len(FAILS)} failure(s)" if FAILS else "\nall post-processing checks passed")
    for f in FAILS:
        print("  -", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
