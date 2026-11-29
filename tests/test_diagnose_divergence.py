"""Divergence diagnosis test against a running server (default port 8642).
Creates a lid-driven cavity with a far too large time step and checks the
diagnostics engine reports divergence, Courant and a problem location."""
import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:" + (sys.argv[1] if len(sys.argv) > 1 else "8642")


def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=300) as resp:
        return json.loads(resp.read())


def wait(jid):
    while True:
        j = req("GET", f"/api/job?id={jid}")
        if j["status"] not in ("running", "queued"):
            return j
        time.sleep(0.5)


c = req("POST", "/api/cases/create", {"name": "diverge_test", "mode": "template", "solver": "icoFoam",
                                      "box": {"min": [0, 0, 0], "max": [0.1, 0.1, 0.01], "cells": [20, 20, 1],
                                              "patches": {"zmin": ["frontAndBack", "empty"], "zmax": ["frontAndBack", "empty"],
                                                          "ymax": ["movingWall", "wall"], "xmin": ["fixedWalls", "wall"],
                                                          "xmax": ["fixedWalls", "wall"], "ymin": ["fixedWalls", "wall"]}}})["path"]
try:
    j = wait(req("POST", "/api/run", {"case": c, "steps": [{"app": "blockMesh"}]})["id"])
    assert j["status"] == "done", j
    req("POST", "/api/template/roles", {"case": c, "roles": {"movingWall": "movingWall", "fixedWalls": "wall"},
                                        "params": {"movingWall": {"U": "(1 0 0)"}}})
    req("POST", "/api/dict/ops", {"case": c, "path": "system/controlDict", "ops": [
        {"op": "set", "path": ["deltaT"], "value": "0.4"}, {"op": "set", "path": ["endTime"], "value": "40"},
        {"op": "set", "path": ["writeInterval"], "value": "1"}]})
    v = req("POST", "/api/validate", {"case": c})
    print("PREFLIGHT:", [(i["severity"], i["title"]) for i in v["issues"]])
    j = wait(req("POST", "/api/run", {"case": c, "steps": [{"app": "icoFoam"}]})["id"])
    print("run status:", j["status"])
    d = req("POST", "/api/diagnose", {"case": c, "job": j["id"]})
    for i in d["issues"]:
        print(" -", i["severity"], i["title"])
        print("     ", i["message"][:400])
        w = i["where"]
        if w.get("location"):
            print("      location", w["location"], "near", w.get("nearPatch"))
        print("      fixes:", [f["label"] for f in i["fixes"]])
    ids = {i["id"] for i in d["issues"]}
    print("preflight ids:", sorted({i["id"] for i in v["issues"]}))
    assert "courant-est" in {i["id"] for i in v["issues"]}, "preflight should warn about Courant"
    assert "divergence" in ids or "courant" in ids, "divergence not detected"
    print("DIVERGENCE TEST OK")
finally:
    req("POST", "/api/cases/delete", {"case": c})

# silent native-Windows FPE crash (positive exit code, no FATAL/signal text in the log): synthetic monitor check
import os  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_results_diag_unit  # noqa: E402
test_results_diag_unit.test()

