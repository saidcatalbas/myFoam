"""2D case from CAD end to end with real OpenFOAM: a cylinder in a 2D flow domain (slice thickness 0.02) built in the
CAD kernel, exported with its z range (/api/cad/export twoD), set up for 2D (/api/mesh2d/setup), meshed with the
dictionaries the snappy wizard writes in 2D mode (blockMesh → snappyHexMesh with layers → extrudeMesh → front / back
empty → checkMesh), boundary roles applied and a few simpleFoam iterations run.

    python tests/test_cad_2d.py            (port from MYFOAM_TEST_PORT, default 8812)

Runs through the HTTP API (native Windows and WSL). Needs node (CAD kernel) and OpenFOAM.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("MYFOAM_APP_ROOT") or os.path.dirname(HERE)
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8812)
BASE = f"http://127.0.0.1:{PORT}"
sys.path.insert(0, os.path.join(ROOT, "server"))
import foamdict as fd  # noqa: E402
import polymesh as pm  # noqa: E402


def req(method, path, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def q(s):
    return urllib.parse.quote(s, safe="")


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ok:", msg)


def run(case, steps, timeout=1200):
    job = req("POST", "/api/run", {"case": case, "steps": steps})
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = req("GET", f"/api/job?id={job['id']}")
        if j["status"] not in ("running", "queued"):
            return j
        time.sleep(1.0)
    raise AssertionError("iş zaman aşımına uğradı")


def read(case, rel):
    return req("GET", f"/api/file?case={q(case)}&path={q(rel)}")["text"]


def payload():
    node = shutil.which("node")
    if not node:
        return None
    pr = subprocess.run([node, os.path.join(HERE, "cad", "make_2d.mjs")], capture_output=True, text=True, encoding="utf-8")
    if pr.returncode != 0:
        raise RuntimeError(pr.stderr[-2000:])
    return json.loads(pr.stdout)


def snappy_params(r, location):
    """What the wizard writes in 2D mode (mesh.js snappyWizard): the cap-free copy only, far field and inlet / outlet
    at level (0 0) as patches, layers on the body, no feature edges, implicit feature snapping."""
    nm = r["surface"][:-4]
    coarse = {n: {"level": "(0 0)", "patchInfo": {"type": "patch"}} for n in r["regions"] if n in ("inlet", "outlet", "sides")}
    return {"geometry": [{"file": r["surface"], "type": "triSurfaceMesh", "name": nm,
                          "regions": {n: {"name": n} for n in r["regions"]}}],
            "refinementSurfaces": {nm: {"level": "(2 3)", "patchInfo": {"type": "wall"}, "regions": coarse}},
            "location": location, "features": [], "regions": {}, "layers": {"cylinder": {"nSurfaceLayers": 3}},
            "addLayers": True, "snapControls": {"explicitFeatureSnap": "false", "implicitFeatureSnap": "true"}}


def main():
    pay = payload()
    if pay is None:
        print("  (node yok: 2B CAD testi atlandı)")
        print("2B CAD TESTİ GEÇTİ")
        return
    check(pay["twoD"] and pay["nOpen"] == 0 and pay["nNonManifold"] == 0, "CAD çekirdeği: 2B akış alanı kapalı")
    check(sorted(pay["regions"]) == ["back", "cylinder", "front", "inlet", "outlet", "sides"], f"yüz adları {pay['regions']}")
    z0, z1 = pay["z0"], pay["z1"]
    check(abs((z1 - z0) - 0.02) < 1e-9, f"dilim kalınlığı 0.02 ({z0} … {z1})")
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(ROOT, "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    cases = []
    try:
        for _ in range(150):
            try:
                req("GET", "/api/env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        case = req("POST", "/api/cases/create", {"name": "cad2dTest", "mode": "template", "solver": "simpleFoam", "simType": "RAS",
                                                   "model": "kOmegaSST", "box": {"min": [0, 0, 0], "max": [1, 0.1, 0.1], "cells": [4, 2, 2]}})["path"]
        cases.append(case)
        req("POST", "/api/cad/export", {"case": case, "name": "kanal2d", "file": "kanal2d", "stl": pay["stl"], "twoD": {"z0": z0, "z1": z1}})
        st = req("GET", f"/api/mesh2d?case={q(case)}")
        check(st["record"] and st["active"] and not st["dicts"], f"2B kaydı yazıldı: {st}")
        r = req("POST", "/api/mesh2d/setup", {"case": case})
        check(r["thickness"] > 0 and r["cells"][2] == 2 and r["mn"][2] == z1, f"2B arka plan kutusu dilimin üstünde: {r}")
        loc = req("POST", "/api/locate", {"case": case, "mode": "internal", "files": ["kanal2d.stl"]})
        check(loc["check"]["inside"] and loc["check"]["inBox"] and r["mn"][2] < loc["location"][2] < r["mx"][2],
              f"locationInMesh kutuda, dilimin akış alanında: {loc['location']}")
        req("POST", "/api/template/dict", {"case": case, "kind": "snappy", "params": snappy_params(r, loc["location"])})
        req("POST", "/api/mesh/intent", {"case": case, "mode": "internal"})

        j = run(case, [{"app": "blockMesh"}, {"app": "snappyHexMesh", "args": ["-overwrite"]},
                       {"app": "extrudeMesh", "name": "extrudeMesh (2B)"}, {"fn": "mesh2DEmpty", "name": "2B: front / back → empty"},
                       {"app": "checkMesh", "allowFail": True}])
        check(j["status"] == "done", f"mesh işi bitti ({j['status']}: {j.get('error')}; adımlar {[(s.get('name') or s.get('app') or s.get('fn'), s.get('status')) for s in j['steps']]})")
        mesh = req("GET", f"/api/mesh?case={q(case)}")
        check(mesh.get("exists") and mesh.get("is2D"), f"mesh özeti 2B ({mesh.get('nCells')} hücre)")
        m = pm.Mesh(os.path.join(case, "constant", "polyMesh"))
        zs = sorted({round(float(z), 9) for z in m.points[:, 2]})
        check(len(zs) == 2 and abs(zs[0] - z0) < 1e-6 and abs(zs[1] - z1) < 1e-6, f"noktaların z'si tam iki değer, dilimin kendisi: {zs}")
        pt = {x["name"]: x for x in mesh["patches"]}
        check(pt["front"]["type"] == "empty" and pt["back"]["type"] == "empty", f"front / back empty: { {n: x['type'] for n, x in pt.items()} }")
        check(pt["cylinder"]["type"] == "wall" and all(n in pt for n in ("inlet", "outlet", "sides")), "öbür yamalar yerinde")
        check(pt["front"]["nFaces"] == pt["back"]["nFaces"] == mesh["nCells"], f"front / back yüz sayısı = hücre sayısı ({mesh['nCells']})")
        log = read(case, "logs/log.checkMesh")
        check("Mesh OK" in log and "2 geometric" in log.replace("(non-empty/wedge) ", ""), "checkMesh: Mesh OK, 2 geometrik yön")
        lay = read(case, "logs/log.snappyHexMesh")
        check("cylinder" in lay.split("overall thickness")[-1][:400], "snappy silindire katman ekledi (katman özeti)")
        check(not os.path.isdir(os.path.join(case, "0", "polyMesh")), "0/polyMesh kalmadı")
        n_serial = mesh["nCells"]

        # --- the same model sent again (same slice): the set-up and the tuned dict stay, no wizard run
        req("POST", "/api/cad/export", {"case": case, "name": "kanal2d", "file": "kanal2d", "stl": pay["stl"], "twoD": {"z0": z0, "z1": z1}})
        st = req("GET", f"/api/mesh2d?case={q(case)}")
        check(st["dicts"] and os.path.isfile(os.path.join(case, "constant", "triSurface", "kanal2d_2d.stl")),
              f"aynı model yeniden gönderilince 2B kurulum korundu: {st}")
        # --- re-mesh in parallel (np 2) as the Mesh panel builds it: extrudeMesh after reconstructParMesh
        j = run(case, [{"app": "blockMesh"}, {"app": "decomposePar", "args": ["-force", "-copyZero"], "np": 2},
                       {"app": "snappyHexMesh", "args": ["-overwrite"], "parallel": True, "np": 2},
                       {"app": "reconstructParMesh", "args": ["-constant"]},
                       {"app": "extrudeMesh", "name": "extrudeMesh (2B)"}, {"fn": "mesh2DEmpty", "name": "2B: front / back → empty"},
                       {"app": "checkMesh", "allowFail": True}])
        check(j["status"] == "done", f"paralel 2B mesh işi bitti ({j['status']}: {j.get('error')}; adımlar {[(s.get('name') or s.get('app') or s.get('fn'), s.get('status')) for s in j['steps']]})")
        mesh = req("GET", f"/api/mesh?case={q(case)}")
        m = pm.Mesh(os.path.join(case, "constant", "polyMesh"))
        zs = sorted({round(float(z), 9) for z in m.points[:, 2]})
        check(mesh.get("is2D") and len(zs) == 2 and abs(zs[0] - z0) < 1e-6 and abs(zs[1] - z1) < 1e-6,
              f"paralel: 2B mesh, noktaların z'si dilimin kendisi: {zs}")
        pt = {x["name"]: x for x in mesh["patches"]}
        check(pt["front"]["type"] == "empty" and pt["front"]["nFaces"] == pt["back"]["nFaces"] == mesh["nCells"],
              f"paralel: front / back empty, yüz sayısı = hücre sayısı ({mesh['nCells']})")
        check(abs(mesh["nCells"] - n_serial) <= 0.1 * n_serial, f"paralel hücre sayısı seriye yakın: {mesh['nCells']} / {n_serial}")
        log = read(case, "logs/log.checkMesh")
        check("Mesh OK" in log and "2 geometric" in log.replace("(non-empty/wedge) ", ""), "paralel: checkMesh Mesh OK, 2 geometrik yön")
        check(not os.path.isdir(os.path.join(case, "0", "polyMesh")), "paralel: 0/polyMesh kalmadı")

        # --- boundary roles: front / back stay empty (constraint) in every field
        roles = req("GET", f"/api/template/guessroles?case={q(case)}")["roles"]
        check("front" not in roles and "back" not in roles, f"empty yamalar rol listesinde yok (kısıt): {roles}")
        roles.update({"inlet": "velocityInlet", "outlet": "pressureOutlet", "cylinder": "wall"})
        req("POST", "/api/template/roles", {"case": case, "roles": roles, "params": {"inlet": {"U": "(1 0 0)"}}})
        for fld in ("U", "p", "k", "omega", "nut"):
            d = fd.load(os.path.join(case, "0", fld))
            check(d.get(["boundaryField", "front", "type"]) == "empty" and d.get(["boundaryField", "back", "type"]) == "empty",
                  f"0/{fld}: front / back empty")
        req("POST", "/api/dict/ops", {"case": case, "path": "system/controlDict", "ops": [
            {"op": "set", "path": ["endTime"], "value": "5"}, {"op": "set", "path": ["writeInterval"], "value": "5"}]})
        j = run(case, [{"app": "simpleFoam"}])
        check(j["status"] == "done", f"simpleFoam 2B mesh'te 5 adım ({j['status']}: {j.get('error')})")
        check(os.path.isdir(os.path.join(case, "5")), "5 zaman klasörü yazıldı")
        print("2B CAD TESTİ GEÇTİ")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()
        for c in cases:
            if os.path.isdir(c) and not os.environ.get("MYFOAM_TEST_KEEP"):
                shutil.rmtree(c, ignore_errors=True)


if __name__ == "__main__":
    main()
