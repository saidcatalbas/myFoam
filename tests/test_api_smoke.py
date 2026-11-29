"""End-to-end API smoke test (run inside WSL): starts the server, exercises endpoints."""
import json
import os
import shutil
import struct
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8799)
BASE = f"http://127.0.0.1:{PORT}"
TC = os.path.expanduser("~/myFoam/testcases")


def req(method, path, body=None, raw=False):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            b = resp.read()
            return b if raw else json.loads(b)
    except urllib.error.HTTPError as e:
        txt = e.read().decode()
        raise RuntimeError(f"{method} {path} -> {e.code}: {txt[:2000]}")


def unpack(b):
    n = struct.unpack("<I", b[:4])[0]
    hdr = json.loads(b[4:4 + n])
    return hdr


def wait_job(jid, timeout=300):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = req("GET", f"/api/job?id={jid}")
        if j["status"] not in ("running", "queued"):
            return j
        time.sleep(0.5)
    raise RuntimeError("job timeout")


def main():
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                req("GET", "/api/env")
                break
            except Exception:
                time.sleep(0.2)
        env = req("GET", "/api/env")
        print("env", env["version"], env["ok"], "apps", env["numApps"])
        cat = req("GET", "/api/catalog")
        print("catalog keys", len(cat), "BC types", len(cat["BC_TYPES"]))
        # work on a copy of pitzDaily
        case = os.path.join(TC, "apiPitz")
        shutil.rmtree(case, ignore_errors=True)
        shutil.copytree(os.path.join(TC, "pitzDaily"), case)
        r = req("POST", "/api/cases/open", {"path": case})
        print("open", r["summary"]["application"], r["summary"]["times"], r["summary"]["mesh"])
        d = req("GET", f"/api/dict?case={case}&path=system/fvSchemes")
        print("dict div(phi,U):", d["data"]["divSchemes"]["div(phi,U)"])
        req("POST", "/api/dict/ops", {"case": case, "path": "system/fvSchemes",
                                       "ops": [{"op": "set", "path": ["divSchemes", "div(phi,U)"], "value": "bounded Gauss upwind"}]})
        d = req("GET", f"/api/dict?case={case}&path=system/fvSchemes")
        assert d["data"]["divSchemes"]["div(phi,U)"] == "bounded Gauss upwind"
        h = req("GET", f"/api/history?case={case}&path=system/fvSchemes")
        print("history versions", len(h["versions"]))
        m = req("GET", f"/api/mesh?case={case}")
        print("mesh", m["nCells"], [p["name"] for p in m["patches"]], "2D", m["is2D"])
        b = req("GET", f"/api/viz/boundary?case={case}&time=latest&field=U&comp=mag", raw=True)
        hdr = unpack(b)
        print("boundary objs", len(hdr["objects"]), "range", hdr["meta"]["range"], "bytes", len(b))
        b = req("GET", f"/api/viz/slice?case={case}&time=latest&field=p&origin=0.1,0,0&normal=1,0,0", raw=True)
        print("slice", unpack(b)["meta"]["range"])
        b = req("GET", f"/api/viz/slice?case={case}&time=latest&field=p&origin=0.1,0,0&normal=1,0,0&mode=crinkle", raw=True)
        print("crinkle", unpack(b)["objects"][0].get("nCells"))
        b = req("GET", f"/api/viz/glyphs?case={case}&time=latest&field=U&origin=0,0,0&normal=0,0,1&max=500", raw=True)
        print("glyphs", unpack(b)["objects"][0]["buffers"]["positions"]["length"] // 3)
        st = req("GET", f"/api/field/stats?case={case}&time=latest&field=U")
        print("stats U", round(st["max"], 3), st["maxAt"]["near"])
        lp = req("GET", f"/api/lineplot?case={case}&time=latest&fields=U,p&start=0.05,-0.02,0&end=0.05,0.02,0&n=50")
        print("lineplot keys", list(lp["fields"].keys()))
        v = req("POST", "/api/validate", {"case": case})
        print("validate:", [(i["severity"], i["title"]) for i in v["issues"]], v["time"])
        pp = req("GET", f"/api/pp/list?case={case}")
        print("pp items", [x["path"] for x in pp["items"]][:5])
        if pp["items"]:
            t = req("GET", f"/api/pp/table?case={case}&path={pp['items'][0]['path']}")
            print("table cols", [c["name"] for c in t["columns"]][:8], t.get("nRows"))
        mon = req("GET", f"/api/log/monitor?case={case}&path=log.simpleFoam")
        print("log monitor fields", list(mon["res"].keys()), "minmax", list(mon["minmax"].keys()))

        # --- break the case and diagnose
        req("POST", "/api/dict/ops", {"case": case, "path": "system/fvSchemes",
                                       "ops": [{"op": "delete", "path": ["divSchemes", "div(phi,k)"]}]})
        req("POST", "/api/dict/ops", {"case": case, "path": "0/U",
                                       "ops": [{"op": "set", "path": ["boundaryField", "inlet", "type"], "value": "fixedValu"}]})
        v = req("POST", "/api/validate", {"case": case})
        print("validate broken:", [(i["severity"], i["title"]) for i in v["issues"] if i["severity"] != "info"])
        req("POST", "/api/cases/clean", {"case": case, "what": ["times", "logs", "postProcessing"]})
        job = req("POST", "/api/run", {"case": case, "steps": [{"app": "simpleFoam"}]})
        j = wait_job(job["id"])
        print("job status", j["status"])
        dg = req("POST", "/api/diagnose", {"case": case, "job": job["id"]})
        for i in dg["issues"]:
            print("  DIAG", i["severity"], i["title"], "|", i["where"].get("file"), i["where"].get("path"), i["where"].get("line"),
                  "| fixes:", [f["label"] for f in i["fixes"]])
        # apply first fix
        fx = dg["issues"][0]["fixes"]
        if fx and fx[0]["kind"] == "dict":
            req("POST", "/api/dict/ops", {"case": case, "path": fx[0]["file"], "ops": fx[0]["ops"]})
        job = req("POST", "/api/run", {"case": case, "steps": [{"app": "simpleFoam"}]})
        j = wait_job(job["id"])
        dg = req("POST", "/api/diagnose", {"case": case, "job": job["id"]})
        for i in dg["issues"]:
            print("  DIAG2", i["severity"], i["title"], "|", i["where"].get("file"), i["where"].get("path"),
                  "| fixes:", [f["label"] for f in i["fixes"]])
        # template case creation + blockMesh + run
        r = req("POST", "/api/cases/create", {"name": "apiTemplate", "mode": "template", "solver": "simpleFoam",
                                               "simType": "RAS", "model": "kOmegaSST",
                                               "box": {"min": [0, 0, 0], "max": [1, 0.1, 0.01], "cells": [60, 10, 1],
                                                       "patches": {"zmin": ["frontAndBack", "empty"], "zmax": ["frontAndBack", "empty"]}}})
        c2 = r["path"]
        job = req("POST", "/api/run", {"case": c2, "steps": [{"app": "blockMesh"}, {"app": "checkMesh"}]})
        j = wait_job(job["id"])
        print("template mesh job", j["status"])
        r = req("POST", "/api/template/roles", {"case": c2, "roles": {"inlet": "velocityInlet", "outlet": "pressureOutlet",
                                                                       "lowerWall": "wall", "upperWall": "wall"},
                                                 "params": {"inlet": {"U": "(2 0 0)"}}})
        print("roles updated", r["updated"])
        v = req("POST", "/api/validate", {"case": c2})
        print("validate template:", [(i["severity"], i["title"]) for i in v["issues"]])
        v = req("POST", "/api/validate", {"case": c2})
        req("POST", "/api/dict/ops", {"case": c2, "path": "system/controlDict", "ops": [{"op": "set", "path": ["endTime"], "value": "50"}]})
        v = req("POST", "/api/validate", {"case": c2})
        print("validate endTime=50/writeInterval=100:", [(i["id"], [f["label"] for f in i["fixes"]]) for i in v["issues"]])
        req("POST", "/api/dict/ops", {"case": c2, "path": "system/controlDict", "ops": [{"op": "set", "path": ["writeInterval"], "value": "10"}]})
        job = req("POST", "/api/run", {"case": c2, "steps": [{"app": "simpleFoam"}]})
        j = wait_job(job["id"])
        print("template run", j["status"], "last time", j.get("lastTime"))
        jj = req("GET", f"/api/job?id={job['id']}")
        print("monitor res fields", list(jj["monitor"]["res"].keys()))
        # parallel (continue from t=50 to 80 on 2 ranks)
        req("POST", "/api/dict/ops", {"case": c2, "path": "system/controlDict", "ops": [{"op": "set", "path": ["endTime"], "value": "80"}]})
        job = req("POST", "/api/run", {"case": c2, "steps": [{"app": "decomposePar", "args": ["-force"], "np": 2},
                                                              {"app": "simpleFoam", "np": 2, "parallel": True},
                                                              {"app": "reconstructPar", "args": ["-latestTime"]}]})
        j = wait_job(job["id"])
        print("parallel run", j["status"], [s["status"] for s in j["steps"]])
        req("POST", "/api/cases/delete", {"case": c2})
        print("SMOKE OK")
    finally:
        srv.terminate()
        out = srv.stdout.read().decode(errors="replace")
        if "Traceback" in out:
            print("SERVER LOG:\n", out[-4000:])


if __name__ == "__main__":
    main()
