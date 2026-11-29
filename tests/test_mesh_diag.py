"""Mesh diagnostics (server/meshdiag.py) end to end: snappy log parsing, wrong-region / leak detection against the
user's intent, cell-count estimate vs real meshes, parallel snappy (-copyZero) = serial cell count, run history,
decomposePar patchField diagnosis, surface signedVolume/inverted. Small meshes only.

    python tests/test_mesh_diag.py            (port from MYFOAM_TEST_PORT, default 8798)
"""
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("MYFOAM_APP_ROOT") or os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "server"))
sys.path.insert(0, HERE)
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8798)
BASE = f"http://127.0.0.1:{PORT}"


def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:1500]}")


def q(s):
    return urllib.parse.quote(s, safe="")


def wait_job(jid, timeout=600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = req("GET", f"/api/job?id={jid}")
        if j["status"] not in ("running", "queued"):
            return j
        time.sleep(0.4)
    raise RuntimeError("job timeout")


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ok:", msg)


def icosphere(r=0.5, sub=2):
    t = (1 + 5 ** .5) / 2
    v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6),
         (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    v = [tuple(x / math.sqrt(sum(y * y for y in p)) for x in p) for p in v]
    for _ in range(sub):
        cache = {}
        nf = []

        def mid(a, b):
            k = (min(a, b), max(a, b))
            if k not in cache:
                m = [(v[a][i] + v[b][i]) / 2 for i in range(3)]
                n = math.sqrt(sum(x * x for x in m))
                v.append(tuple(x / n for x in m))
                cache[k] = len(v) - 1
            return cache[k]
        for a, b, c in f:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        f = nf
    return [tuple(tuple(r * x for x in v[i]) for i in tri) for tri in f]


def tri_stl(name, tris):
    out = [f"solid {name}"]
    for t in tris:
        out.append("facet normal 0 0 0\nouter loop\n" + "".join("vertex %.9g %.9g %.9g\n" % p for p in t) + "endloop\nendfacet")
    out.append(f"endsolid {name}")
    return "\n".join(out) + "\n"


SNAPPY_LOG = """Initial mesh : cells:525  faces:2000  points:700
Surface refinement iteration 0
------------------------------
Determined cells to refine in = 0.01 s
Selected for refinement : 0 cells (out of 525)
Stopping refining since too few cells selected.
Mesh refined in = 1.5 s
Mesh snapped in = 2.5 s
Layer specification as
patch  faces    layers avg thickness[m]
                       near-wall overall
-----  -----    ------ --------- -------
walls 12053    3      0.00579   0.0193

Extruding 11746 out of 12053 faces (97.452916%). Removed extrusion at 0 faces.
Added 30420 out of 36159 cells (84.128433%).
patch  faces        layers        overall thickness
                target   mesh     [m]       [%]
-----  -----    -----    ----     ---       ---
walls 12053    3        2.52     0.0131    59.7
inlet  100    3        0     0    0

Layers added in = 9.5 s.
Checking final mesh ...
Checking faces in error :
    non-orthogonality > 65  degrees                        : 0
    faces with skewness > 4   (internal) or 20  (boundary) : 3
Finished meshing with 3 illegal faces
Finished meshing in = 14.2 s.
"""

CUBE = [((0, 0, 0), (0, 1, 0), (1, 1, 0)), ((0, 0, 0), (1, 1, 0), (1, 0, 0)), ((0, 0, 1), (1, 0, 1), (1, 1, 1)), ((0, 0, 1), (1, 1, 1), (0, 1, 1)),
        ((0, 0, 0), (1, 0, 0), (1, 0, 1)), ((0, 0, 0), (1, 0, 1), (0, 0, 1)), ((0, 1, 0), (0, 1, 1), (1, 1, 1)), ((0, 1, 0), (1, 1, 1), (1, 1, 0)),
        ((0, 0, 0), (0, 0, 1), (0, 1, 1)), ((0, 0, 0), (0, 1, 1), (0, 1, 0)), ((1, 0, 0), (1, 1, 0), (1, 1, 1)), ((1, 0, 0), (1, 1, 1), (1, 0, 1))]


def unit():
    import meshdiag as MD
    import surfaces as SF
    s = MD.parse_snappy(SNAPPY_LOG)
    check(s["initialCells"] == 525 and s["surfIter0"] == (0, 525), "parse: ilk yüzey turunda 0 hücre seçildi")
    check(abs(s["extruded"]["pct"] - 97.45) < 0.01 and abs(s["added"]["pct"] - 84.13) < 0.01, "parse: katmanlanan yüz / eklenen hücre yüzdeleri")
    check([r["patch"] for r in s["layers"]] == ["walls", "inlet"] and abs(s["layers"][0]["percent"] - 59.7) < 1e-9, "parse: katman tablosu")
    check(abs(s["nearWall"]["walls"]["nearWall"] - 0.00579) < 1e-12, "parse: ilk hücre kalınlığı (log)")
    check(len(s["quality"]) == 1 and s["quality"][0]["n"] == 3 and s["illegal"] == 3, "parse: son kalite hataları")
    check(s["phases"]["total"] == 14.2 and s["phases"]["snap"] == 2.5, "parse: aşama süreleri")
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "logs"))
    os.makedirs(os.path.join(d, "system"))
    with open(os.path.join(d, "system", "snappyHexMeshDict"), "w") as f:
        f.write("addLayers true;\n")
    with open(os.path.join(d, "logs", "log.snappyHexMesh"), "w") as f:
        f.write(SNAPPY_LOG)
    ids = [i["id"] for i in MD.analyze(d, "snappyHexMesh")]
    for want in ("snappy-no-surface-cells", "snappy-layer-coverage", "snappy-zero-layers", "snappy-quality"):
        check(want in ids, f"analyze: {want}")
    MD.set_intent(d, "external")
    r = MD.region_check(d, [0, 0, 0], [1, 1, 1], [0, 0, 0], [1, 1, 1], [-5, -5, -5], [10, 5, 5])
    check(r and r["id"] == "snappy-region" and r["fixes"][0]["mode"] == "external", "region: dış akış, mesh yalnız gövdede → snappy-region + düzelt")
    check(MD.region_check(d, [-5, -5, -5], [10, 5, 5], [0, 0, 0], [1, 1, 1], [-5, -5, -5], [10, 5, 5]) is None, "region: normal dış akış uyarı vermiyor")
    MD.set_intent(d, "internal")
    r = MD.region_check(d, [-0.04, -0.01, -0.01], [2.04, .51, .51], [0, 0, 0], [2, .5, .5], mesh_volume=0.56, surf_volume=0.5)
    check(r and r["id"] == "snappy-leak", "leak: mesh hacmi geometriden %12 büyük → snappy-leak")
    check(MD.region_check(d, [0, 0, 0], [2, .5, .5], [0, 0, 0], [2, .5, .5], mesh_volume=0.4999, surf_volume=0.5) is None, "leak: sağlıklı iç akış uyarı vermiyor")
    p = os.path.join(d, "cube.stl")
    with open(p, "w") as f:
        f.write(tri_stl("cube", CUBE))
    i = SF.read_any(p).info()
    check(i["closed"] and abs(i["signedVolume"] - 1) < 1e-9 and not i["inverted"] and abs(i["volume"] - 1) < 1e-9, f"yüzey: dışa bakan küp signedVolume={i['signedVolume']}")
    with open(p, "w") as f:
        f.write(tri_stl("cube", [(a, c, b) for a, b, c in CUBE]))
    i = SF.read_any(p).info()
    check(i["inverted"] and i["signedVolume"] < 0 and i["volume"] > 0, "yüzey: ters çevrilmiş küp inverted=True, volume pozitif kalıyor")
    check(abs(SF.read_any(p).feature_length(150) - 12) < 1e-9, "yüzey: küpün 12 keskin kenarı = 12 m")
    sd = [{"area": 3.14, "volume": 0.52, "edgeLength": 0.0}]
    bg = {"mn": [-2.5, -2, -2], "mx": [5.5, 2, 2], "cells": [67, 33, 33]}
    a = MD.estimate(sd, 2, 3, 0, 3, 0, bg, "external")["cells"]
    b = MD.estimate(sd, 3, 4, 0, 3, 0, bg, "external")["cells"]
    check(b > a, f"tahmin: seviye artınca hücre artıyor ({a} → {b})")


def case_with(name):
    return req("POST", "/api/cases/create", {"name": name, "mode": "template", "solver": "simpleFoam", "simType": "RAS", "model": "kOmegaSST"})["path"]


def write_snappy(case, files, level, location, layers, intent, bgpad, region_names=None):
    info = req("GET", f"/api/surface/info?case={q(case)}&path={q('constant/triSurface/' + files[0])}")
    mn, mx = info["bounds"]
    span = [mx[i] - mn[i] for i in range(3)]
    if intent == "external":
        a = [mn[0] - 2 * max(span), mn[1] - 1.5 * max(span), mn[2] - 1.5 * max(span)]
        b = [mx[0] + 4 * max(span), mx[1] + 1.5 * max(span), mx[2] + 1.5 * max(span)]
        pat = {k: ["inlet" if k == "xmin" else "outlet" if k == "xmax" else "sides", "patch"] for k in ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax")}
        size = 0.25
    else:
        a = [mn[i] - bgpad * max(span) for i in range(3)]
        b = [mx[i] + bgpad * max(span) for i in range(3)]
        pat = {k: ["background", "wall"] for k in ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax")}
        size = 0.1
    cells = [max(1, round((b[i] - a[i]) / size)) for i in range(3)]
    req("POST", "/api/template/dict", {"case": case, "kind": "blockMeshBox", "params": {"min": a, "max": b, "cells": cells, "patches": pat, "grading": [1, 1, 1]}})
    nm = files[0].rsplit(".", 1)[0]
    geom = {"file": files[0], "type": "triSurfaceMesh", "name": nm}
    rs = {"level": level, "patchInfo": {"type": "wall"}}
    lay = {}
    if region_names:
        geom["regions"] = {r: {"name": r} for r in region_names}
        rs["regions"] = {r: {"level": level, "patchInfo": {"type": "patch"}} for r in region_names if r in ("inlet", "outlet")}
        if layers:
            lay = {"walls": {"nSurfaceLayers": layers}}
    elif layers:
        lay = {f'"{nm}.*"': {"nSurfaceLayers": layers}}
    req("POST", "/api/template/dict", {"case": case, "kind": "snappy", "params": {
        "geometry": [geom], "refinementSurfaces": {nm: rs}, "location": location, "features": [], "regions": {}, "layers": lay, "addLayers": bool(layers)}})
    req("POST", "/api/mesh/intent", {"case": case, "mode": intent})


def mesh_job(case, parallel=False, np_=2):
    steps = [{"app": "blockMesh"}]
    if parallel:
        steps += [{"app": "decomposePar", "args": ["-force", "-copyZero"], "np": np_},
                  {"app": "snappyHexMesh", "args": ["-overwrite"], "parallel": True, "np": np_}, {"app": "reconstructParMesh", "args": ["-constant"]}]
    else:
        steps += [{"app": "snappyHexMesh", "args": ["-overwrite"], "allowFail": True}]
    steps += [{"app": "checkMesh", "allowFail": True}]
    return wait_job(req("POST", "/api/run", {"case": case, "steps": steps, "title": "test"})["id"], 900)


def ncells(case):
    return req("GET", f"/api/meshreport?case={q(case)}")["nCells"]


def main():
    unit()
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(ROOT, "server", "app.py"), "--port", str(PORT)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    cases = []
    try:
        for _ in range(150):
            try:
                req("GET", "/api/env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        from test_cad_yplus import channel_stl
        # --- tiny internal channel: serial, history, diag, estimate ----------------------------------------
        ch = case_with("meshDiagChan")
        cases.append(ch)
        r = req("POST", "/api/cad/export", {"case": ch, "name": "kanal", "file": "kanal", "stl": channel_stl(), "model": {"version": 1, "nodes": []}})
        check(r["info"]["closed"] and not r["info"]["inverted"] and r["info"]["signedVolume"] > 0, "surface/info: signedVolume>0, inverted=False")
        loc = [1.0, 0.25, 0.25]
        write_snappy(ch, ["kanal.stl"], "(1 1)", loc, 2, "internal", 0.02, region_names=["inlet", "outlet", "walls"])
        # decomposePar without -copyZero fails on the template's 0/ fields -> mesh-decompose-fields issue
        wait_job(req("POST", "/api/run", {"case": ch, "steps": [{"app": "blockMesh"}]})["id"])
        j = wait_job(req("POST", "/api/run", {"case": ch, "steps": [{"app": "decomposePar", "args": ["-force"], "np": 2, "allowFail": True}]})["id"])
        if j["steps"][-1]["status"] == "failed" or "Cannot find patchField" in req("GET", f"/api/file?case={q(ch)}&path={q('logs/log.decomposePar')}")["text"]:
            dg = req("POST", "/api/diagnose", {"case": ch, "job": j["id"]})
            check(any(i["id"] == "mesh-decompose-fields" for i in dg["issues"]), "diagnose: paralel decomposePar alan uyuşmazlığı 'mesh-decompose-fields'")
        j = mesh_job(ch)
        check(j["status"] == "done", f"seri snappy bitti ({j['status']})")
        n_serial = ncells(ch)
        d = req("GET", f"/api/mesh/diag?case={q(ch)}")
        rows = d["layers"]["rows"]
        check(rows and rows[0]["patch"] == "walls" and rows[0]["faces"] > 0 and d["layers"]["extruded"],
              f"mesh/diag: katman tablosu {rows[0]['patch']} %{rows[0]['percent']}, katmanlanan yüz %{d['layers']['extruded']['pct']:.0f}")
        check(d["walls"] and d["walls"][0]["hMin"] <= d["walls"][0]["hMax"], "mesh/diag: duvar Δy₁ min–maks")
        check(d["region"] is None, "sağlıklı iç akış: bölge/sızıntı uyarısı yok")
        check(len(d["history"]) >= 1 and d["history"][-1]["cells"] == n_serial, f"önceki denemeler kaydı ({d['history'][-1]['cells']} hücre)")
        est = req("POST", "/api/mesh/estimate", {"case": ch, "fromDict": True})
        ratio = est["cells"] / n_serial
        check(0.4 <= ratio <= 2.5, f"tahmin / gerçek (kanal) = {est['cells']} / {n_serial} = {ratio:.2f}")
        jp = mesh_job(ch, parallel=True, np_=2)
        check(jp["status"] == "done", f"paralel snappy (np 2, -copyZero) bitti ({jp['status']})")
        n_par = ncells(ch)
        check(abs(n_par - n_serial) <= 0.02 * n_serial, f"paralel hücre sayısı seri ile aynı ({n_par} vs {n_serial})")
        check(len(req("GET", f"/api/mesh/diag?case={q(ch)}")["history"]) >= 2, "iki deneme geçmişte")
        # --- leak: outlet cap missing (internal intent) ------------------------------------------------------
        lk = case_with("meshDiagLeak")
        cases.append(lk)
        stl = re.sub(r"solid outlet.*?endsolid outlet\n", "", channel_stl(), flags=re.S)
        req("POST", "/api/cad/export", {"case": lk, "name": "kanal", "file": "kanal", "stl": stl, "model": {"version": 1, "nodes": []}})
        write_snappy(lk, ["kanal.stl"], "(1 1)", loc, 0, "internal", 0.05)
        mesh_job(lk)
        d = req("GET", f"/api/mesh/diag?case={q(lk)}")
        check(d["region"] and d["region"]["id"] == "snappy-leak", f"açık yüzey: sızıntı bulundu ({d['region'] and d['region']['id']})")
        # --- wrong region: external intent, point inside the sphere ------------------------------------------
        sp = case_with("meshDiagSphere")
        cases.append(sp)
        req("POST", "/api/cad/export", {"case": sp, "name": "kure", "file": "kure", "stl": tri_stl("kure", icosphere(0.5, 2)), "model": {"version": 1, "nodes": []}})
        write_snappy(sp, ["kure.stl"], "(1 2)", [0.0123, 0.0211, 0.0317], 0, "external", 0)
        ck = req("POST", "/api/locate/check", {"case": sp, "point": [0.0123, 0.0211, 0.0317]})
        check(ck["intent"] == "external" and ck["intentMismatch"] is True, "locate/check: nokta dış akış seçimiyle çelişiyor (kırmızı çip)")
        mesh_job(sp)
        d = req("GET", f"/api/mesh/diag?case={q(sp)}")
        check(d["region"] and d["region"]["id"] == "snappy-region", f"yanlış bölge: {d['region'] and d['region']['title']}")
        fix = d["region"]["fixes"][0]
        a = req("POST", "/api/action", {"case": sp, "action": fix["action"], "params": fix})
        ck = req("POST", "/api/locate/check", {"case": sp, "point": a["location"]})
        check(not ck["inside"] and not ck["intentMismatch"], f"düzeltme: nokta artık gövdenin dışında {a['location']}")
        mesh_job(sp)
        d = req("GET", f"/api/mesh/diag?case={q(sp)}")
        check(d["region"] is None, "düzeltmeden sonra bölge uyarısı yok")
        n_sp = ncells(sp)
        est = req("POST", "/api/mesh/estimate", {"case": sp, "fromDict": True, "mode": "external"})
        check(0.4 <= est["cells"] / n_sp <= 2.5, f"tahmin / gerçek (küre) = {est['cells']} / {n_sp} = {est['cells'] / n_sp:.2f}")
        # --- checkMesh bad-cell sets are readable and drawable (header says binary, body is text on this runtime) ---
        bc = case_with("meshDiagBad")
        cases.append(bc)
        verts = ["(0 0 0)", "(1 0 0)", "(1 1 0)", "(0 1 0)", "(6 0 1)", "(7 0 1)", "(7 1 1)", "(6 1 1)"]
        bm = ("FoamFile\n{\n version 2.0;\n format ascii;\n class dictionary;\n object blockMeshDict;\n}\nconvertToMeters 1;\nvertices\n(\n"
              + "\n".join(verts) + "\n);\nblocks\n(\n hex (0 1 2 3 4 5 6 7) (10 10 10) simpleGrading (1 1 1)\n);\nboundary\n(\n walls\n {\n  type wall;\n"
              "  faces ((0 4 7 3)(1 2 6 5)(0 1 5 4)(3 7 6 2)(0 3 2 1)(4 5 6 7));\n }\n);\n")
        with open(os.path.join(bc, "system", "blockMeshDict"), "w") as f:
            f.write(bm)
        wait_job(req("POST", "/api/run", {"case": bc, "steps": [{"app": "blockMesh"}, {"app": "checkMesh", "args": ["-writeSets", "vtk"], "allowFail": True}]})["id"])
        sets = req("GET", f"/api/mesh?case={q(bc)}").get("sets") or []
        check("nonOrthoFaces" in sets, f"checkMesh kümeleri listede {sets}")
        import struct
        with urllib.request.urlopen(BASE + f"/api/viz/set?case={q(bc)}&name=nonOrthoFaces") as resp:
            raw = resp.read()
        hl = struct.unpack("<I", raw[:4])[0]
        pk = json.loads(raw[4:4 + hl])
        check(pk["objects"][0]["nFaces"] == 1800 and pk["meta"]["centre"] is not None, f"kötü hücre kümesi çiziliyor ({pk['objects'][0]['nFaces']} yüz)")
        print("MESH DIAG TESTİ GEÇTİ")
    finally:
        for c in cases:
            try:
                req("POST", "/api/cases/delete", {"case": c})
            except Exception:  # noqa
                pass
        srv.terminate()
        out = srv.stdout.read().decode(errors="replace")
        if "Traceback" in out:
            print("SUNUCU LOGU:\n", out[-4000:])


if __name__ == "__main__":
    main()
