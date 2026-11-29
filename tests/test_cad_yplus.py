"""CAD + post-meshing y+ report, end to end through the HTTP API (works natively on Windows and in WSL).

- blockMesh job gets an automatic "mesh özeti ve y+ tahmini" step whose log lists every wall with Δy₁ / y+
- /api/meshreport, /api/flowref (user reference speed when 0/U has no inlet value yet)
- /api/cad/* (save / list / model / export / surface / delete)
- CAD kernel (node, if installed): unit tests + fuzz, and OpenFOAM's surfaceCheck must call the exported
  boolean results closed
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("MYFOAM_APP_ROOT") or os.path.dirname(HERE)   # test another (e.g. extracted release) app dir
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8797)
BASE = f"http://127.0.0.1:{PORT}"


def req(method, path, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=180) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def q(s):
    return urllib.parse.quote(s, safe="")


def wait_job(jid, timeout=300):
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


def channel_stl():
    """Closed 2 × 0.5 × 0.5 box with named solids inlet (x=0), outlet (x=2), walls (rest), outward normals."""
    x0, y0, z0, x1, y1, z1 = 0, 0, 0, 2, 0.5, 0.5
    c = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = {"inlet": [(0, 4, 7, 3)], "outlet": [(1, 2, 6, 5)],
             "walls": [(0, 1, 5, 4), (3, 7, 6, 2), (0, 3, 2, 1), (4, 5, 6, 7)]}
    out = []
    for name, quads in faces.items():
        out.append(f"solid {name}")
        for a, b, cc, d in quads:
            for t in ((a, b, cc), (a, cc, d)):
                out.append("facet normal 0 0 0\nouter loop\n" + "".join("vertex %g %g %g\n" % c[i] for i in t) + "endloop\nendfacet")
        out.append(f"endsolid {name}")
    return "\n".join(out) + "\n"


def main():
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(ROOT, "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    case = None
    cases = []
    try:
        for _ in range(150):
            try:
                req("GET", "/api/env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        # --- y+ report after blockMesh ------------------------------------------------------------
        r = req("POST", "/api/cases/create", {"name": "cadYplusTest", "mode": "template", "solver": "simpleFoam",
                                               "simType": "RAS", "model": "kOmegaSST",
                                               "box": {"min": [0, 0, 0], "max": [1, 0.1, 0.01], "cells": [40, 20, 1],
                                                       "patches": {"zmin": ["frontAndBack", "empty"], "zmax": ["frontAndBack", "empty"]}}})
        case = r["path"]
        print("vaka:", case)
        job = req("POST", "/api/run", {"case": case, "steps": [{"app": "blockMesh"}, {"app": "checkMesh"}]})
        names = [s["name"] for s in job["steps"]]
        check(names[-1] == "mesh özeti ve y+ tahmini", f"rapor adımı eklendi: {names}")
        j = wait_job(job["id"])
        check(j["status"] == "done", f"mesh işi bitti ({j['status']})")
        log = req("GET", f"/api/file?case={q(case)}&path={q('logs/log.meshReport')}")["text"]
        print("  " + log.strip().replace("\n", "\n  "))
        check("Mesh hazır: 800 hücre" in log, "log hücre sayısını söylüyor")
        check("lowerWall" in log and "upperWall" in log, "log duvarları listeliyor")
        rep = req("GET", f"/api/meshreport?case={q(case)}")
        check(rep["exists"] and len(rep["walls"]) == 2, "meshreport iki duvar")
        w = rep["walls"][0]
        check(abs(w["hMean"] - 0.005) < 1e-6, f"Δy₁ = 0.1/20 = 0.005 m ({w['hMean']})")
        # template sets internalField (0 0 0) and no inlet value → U unknown until the user gives one
        if rep["U"] is None:
            check("yPlusMean" not in w, "U bilinmiyorken y+ uydurulmuyor")
        req("POST", "/api/flowref", {"case": case, "U": 2})
        rep = req("GET", f"/api/meshreport?case={q(case)}")
        w = rep["walls"][0]
        check(rep["U"] == 2 and rep["Usource"] == "kullanıcı girişi", "kullanıcı hızı kullanıldı")
        check(w["flow"] == "internal", "kanal duvarı iç akış olarak sınıflandı")
        # hand check: Re = 2*0.1/1.5e-5 (channel height) → Blasius Darcy f, Cf = f/4, uτ = U sqrt(Cf/2), y+ = (Δy/2) uτ/ν
        Re = 2 * 0.1 / 1.5e-5
        Cf = 0.316 * Re ** -0.25 / 4
        yp = 0.0025 * 2 * (Cf / 2) ** 0.5 / 1.5e-5
        check(abs(w["yPlusMean"] - yp) / yp < 1e-6, f"y+ ortalaması elle hesapla aynı ({w['yPlusMean']:.4g} ≈ {yp:.4g})")
        check(w["tone"] in ("ok", "warn", "error") and w["verdict"], f"değerlendirme: {w['verdict']} [{w['tone']}]")
        # inlet value takes precedence over the user value
        req("POST", "/api/template/roles", {"case": case, "roles": {"inlet": "velocityInlet", "outlet": "pressureOutlet",
                                                                     "lowerWall": "wall", "upperWall": "wall"},
                                             "params": {"inlet": {"U": "(5 0 0)"}}})
        rep = req("GET", f"/api/meshreport?case={q(case)}")
        check(abs(rep["U"] - 5) < 1e-12 and "inlet" in (rep["Usource"] or ""), f"giriş sınır koşulu öncelikli ({rep['Usource']})")
        job = req("POST", "/api/run", {"case": case, "steps": [{"app": "blockMesh"}], "title": "yeniden"})
        wait_job(job["id"])
        log = req("GET", f"/api/file?case={q(case)}&path={q('logs/log.meshReport')}")["text"]
        check("y+ ort" in log and "U = 5 m/s" in log, "yeni mesh raporu y+ değerini söylüyor")
        # no report step for a pure solver run
        job = req("POST", "/api/run", {"case": case, "steps": [{"app": "checkMesh"}]})
        check(all(s.get("fn") != "meshReport" for s in job["steps"]), "mesh üretmeyen işte rapor adımı yok")
        wait_job(job["id"])

        # --- CAD endpoints --------------------------------------------------------------------------
        model = {"version": 1, "name": "deneme", "seq": 1, "nodes": [{"id": "n1", "kind": "box", "name": "kutu1",
                 "params": {"size": [1, 1, 1]}, "tf": {"t": [0, 0, 0], "r": [0, 0, 0], "s": [1, 1, 1]}, "split": False, "regions": {}}]}
        req("POST", "/api/cad/save", {"case": case, "name": "deneme", "model": model})
        lst = req("GET", f"/api/cad/list?case={q(case)}")["models"]
        check([m["name"] for m in lst] == ["deneme"], "cad/list")
        check(req("GET", f"/api/cad/model?case={q(case)}&name=deneme")["model"]["nodes"][0]["kind"] == "box", "cad/model")
        stl = None
        node = shutil.which("node")
        tmp = tempfile.mkdtemp(prefix="myfoam-cad-")
        if node:
            p = subprocess.run([node, os.path.join(HERE, "cad", "test_kernel.mjs"), tmp], capture_output=True, text=True, encoding="utf-8")
            print(p.stdout[-1500:])
            check(p.returncode == 0, "CAD çekirdek testleri (node)")
            p = subprocess.run([node, os.path.join(HERE, "cad", "fuzz_kernel.mjs"), "200", "3"], capture_output=True, text=True, encoding="utf-8")
            print("  " + p.stdout.strip().splitlines()[-1])
            check(p.returncode == 0, "CAD fuzz: 200 rastgele boolean zinciri kapalı/manifold")
            with open(os.path.join(tmp, "stress_8_ops.stl"), encoding="ascii") as f:
                stl = f.read()
        else:
            print("  (node yok: çekirdek testleri atlandı)")
            stl = ("solid kutu1\n" + "".join(
                f"facet normal 0 0 0\nouter loop\nvertex {a}\nvertex {b}\nvertex {c}\nendloop\nendfacet\n" for a, b, c in [
                    ("0 0 0", "0 1 0", "1 0 0"), ("0 0 0", "1 0 0", "0 0 1"), ("0 0 0", "0 0 1", "0 1 0"), ("1 0 0", "0 1 0", "0 0 1")]) + "endsolid kutu1\n")
        r = req("POST", "/api/cad/export", {"case": case, "name": "deneme", "file": "cadpart", "stl": stl, "model": model})
        check(r["path"] == "constant/triSurface/cadpart.stl" and r["info"]["closed"], f"cad/export kapalı STL ({r['info']['nTriangles']} üçgen, {len(r['info']['regions'])} bölge)")
        s = req("GET", f"/api/cad/surface?case={q(case)}&path={q(r['path'])}")
        check(len(s["tris"]) == r["info"]["nTriangles"] and len(s["regions"]) == len(r["info"]["regions"]), "cad/surface tam hassasiyetli veri")
        job = req("POST", "/api/run", {"case": case, "steps": [{"app": "surfaceCheck", "args": [r["path"]]}]})
        j = wait_job(job["id"])
        sc = req("GET", f"/api/file?case={q(case)}&path={q('logs/log.surfaceCheck')}")["text"]
        check(j["status"] == "done" and "Surface is closed" in sc, "OpenFOAM surfaceCheck: 'Surface is closed'")
        check("Surface has no illegal triangles" in sc, "surfaceCheck: geçersiz üçgen yok")
        check("Number of zones (connected area with consistent normal) : 1" in sc, "surfaceCheck: normaller tutarlı (tek bölge)")
        req("POST", "/api/cad/delete", {"case": case, "name": "deneme"})
        check(not req("GET", f"/api/cad/list?case={q(case)}")["models"], "cad/delete")
        shutil.rmtree(tmp, ignore_errors=True)

        # --- snappy: CAD yüzey adları = yama adları, locationInMesh (otomatik / 3B tıklama / kontrol) -----
        case2 = req("POST", "/api/cases/create", {"name": "cadSnappyTest", "mode": "template", "solver": "simpleFoam",
                                                  "simType": "RAS", "model": "kOmegaSST"})["path"]
        cases.append(case2)
        r = req("POST", "/api/cad/export", {"case": case2, "name": "kanal", "file": "kanal", "stl": channel_stl(), "model": {"version": 1, "nodes": []}})
        check(r["info"]["closed"] and [x["name"] for x in r["info"]["regions"]] == ["inlet", "outlet", "walls"], "kanal STL: kapalı, 3 bölge")
        pad = 0.02
        req("POST", "/api/template/dict", {"case": case2, "kind": "blockMeshBox", "params": {
            "min": [-pad * 2, -pad * 0.5, -pad * 0.5], "max": [2 + pad * 2, 0.5 + pad * 0.5, 0.5 + pad * 0.5], "cells": [42, 11, 11],
            "patches": {k: ["background", "wall"] for k in ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax")}, "grading": [1, 1, 1]}})
        loc = req("POST", "/api/locate", {"case": case2, "mode": "internal", "files": ["kanal.stl"]})
        check(loc["check"]["inside"] == ["kanal.stl"] and loc["check"]["inBox"] is True, f"otomatik iç akış noktası kanalın içinde {loc['location']}")
        # 3B tıklama: alt duvarda (y=0) bir nokta, kamera aşağıdan +y'ye bakıyor
        pk = {"point": [1.0, 0.0, 0.25], "dir": [0, 1, 0]}
        li = req("POST", "/api/locate", {"case": case2, "mode": "internal", "files": ["kanal.stl"], "pick": pk})
        check(li["check"]["inside"] == ["kanal.stl"] and abs(li["location"][1] - 0.4873 * 0.5) < 1e-6,
              f"tıklama (iç akış): nokta duvarın arkasındaki kanal içinde {li['location']}")
        le = req("POST", "/api/locate", {"case": case2, "mode": "external", "files": ["kanal.stl"], "pick": pk})
        check(not le["check"]["inside"] and le["check"]["inBox"] and le["location"][1] < 0, f"tıklama (dış akış): nokta kanalın dışında, kutunun içinde {le['location']}")
        ck = req("POST", "/api/locate/check", {"case": case2, "point": [9, 9, 9], "files": ["kanal.stl"]})
        check(ck["inBox"] is False and not ck["inside"], "locate/check: kutu dışındaki nokta bildiriliyor")
        ck = req("POST", "/api/locate/check", {"case": case2, "point": "(1 0.25 0.25)", "files": ["kanal.stl"]})
        check(abs(ck["dist"] - 0.25) < 1e-9 and ck["h0"] > 0, f"locate/check: duvara uzaklık {ck['dist']}, arka plan hücresi {ck['h0']:.3g}")
        req("POST", "/api/template/dict", {"case": case2, "kind": "surfaceFeatureExtract", "params": {"files": ["kanal.stl"], "angle": 150}})
        req("POST", "/api/template/dict", {"case": case2, "kind": "snappy", "params": {
            "geometry": [{"file": "kanal.stl", "type": "triSurfaceMesh", "name": "kanal",
                          "regions": {r: {"name": r} for r in ("inlet", "outlet", "walls")}}],
            "refinementSurfaces": {"kanal": {"level": "(0 0)", "patchInfo": {"type": "wall"},
                                             "regions": {r: {"level": "(0 0)", "patchInfo": {"type": "patch"}} for r in ("inlet", "outlet")}}},
            "location": li["location"], "features": [{"file": '"kanal.eMesh"', "level": "0"}], "regions": {}, "layers": {}, "addLayers": False}})
        # autoLocation onarımı mevcut noktadan iç akışı anlamalı
        a = req("POST", "/api/action", {"case": case2, "action": "autoLocation"})
        ck = req("POST", "/api/locate/check", {"case": case2, "point": a["location"]})
        check(ck["inside"] == ["kanal.stl"], f"autoLocation: iç akış korunuyor {a['location']}")
        job = req("POST", "/api/run", {"case": case2, "steps": [{"app": "surfaceFeatureExtract"}, {"app": "blockMesh"},
                                                                {"app": "snappyHexMesh", "args": ["-overwrite"]}, {"app": "checkMesh", "allowFail": True}]})
        j = wait_job(job["id"], 900)
        check(j["status"] == "done", f"snappyHexMesh bitti ({j['status']})")
        bnd = req("GET", f"/api/file?case={q(case2)}&path={q('constant/polyMesh/boundary')}")["text"]
        import re
        pt = {m.group(1): m.group(2) for m in re.finditer(r"\n\s{4}(\w+)\s*\{[^}]*?type\s+(\w+);", bnd)}
        nf = {m.group(1): int(m.group(2)) for m in re.finditer(r"\n\s{4}(\w+)\s*\{[^}]*?nFaces\s+(\d+);", bnd)}
        print("  yamalar:", pt, nf)
        check(pt.get("inlet") == "patch" and pt.get("outlet") == "patch" and pt.get("walls") == "wall",
              "yama adları CAD bölge adlarıyla aynı (inlet/outlet patch, walls wall)")
        check(not any(k.startswith("kanal_") for k in pt), "snappy'nin <geometri>_<bölge> adı kullanılmadı")
        check(nf.get("inlet", 0) > 0 and nf.get("outlet", 0) > 0 and nf.get("walls", 0) > 0 and nf.get("background", 0) == 0,
              "giriş/çıkış/duvar yüzleri var, arka plan kutusu tamamen silindi (iç akış)")
        print("CAD + Y+ TESTİ GEÇTİ")
    finally:
        for c in [case] + cases:
            if not c:
                continue
            try:
                req("POST", "/api/cases/delete", {"case": c})
            except Exception:  # noqa
                pass
        srv.terminate()
        out = srv.stdout.read().decode(errors="replace")
        if "Traceback" in out:
            print("SUNUCU LOGU:\n", out[-4000:])


if __name__ == "__main__":
    import urllib.parse  # noqa: F401
    main()
