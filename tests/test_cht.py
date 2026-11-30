"""Conjugate heat transfer (multi-region) end to end: starts its own server and checks
  1. region path mapping (server/cht.py region_path)
  2. a new CHT case from the template: channel + heated solid block (blockMesh + topoSet zones)
  3. mesh -> rest zone -> splitMeshRegions -> region fields; interfaces coupled; pre-flight clean
  4. roles on a fluid region, turbulence switch of the fluid region (fields added)
  5. chtMultiRegionSimpleFoam runs; the heated block is warmer than the inlet air; probe/lineplot cross regions
  6. switch to chtMultiRegionFoam (transient) and a short run
  7. tutorial repair: empty (lost symlink) files are refilled from sibling regions
Run natively:  powershell -File tools\\test-native.ps1 -Sandbox <dir> -Port 8812 tests\\test_cht.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8812)
BASE = f"http://127.0.0.1:{PORT}/api/"


def call(method, path, body=None, params=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=600) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def run(case, steps, title):
    j = call("POST", "run", {"case": case, "steps": steps, "title": title})
    while j["status"] in ("running", "queued"):
        time.sleep(1)
        j = call("GET", "job", params={"id": j["id"]})
    bad = [s for s in j["steps"] if s["status"] not in ("done", "skipped")]
    assert j["status"] == "done", f"{title}: {j['status']} {bad}"
    return j


def check_paths():
    import cht
    rp = cht.region_path
    assert rp("0/T", "heater") == "0/heater/T"
    assert rp("0.orig/U", "air") == "0.orig/air/U"
    assert rp("100/T", "air") == "100/air/T"
    assert rp("system/fvSchemes", "air") == "system/air/fvSchemes"
    assert rp("system/controlDict", "air") == "system/controlDict"
    assert rp("constant/g", "air") == "constant/g"
    assert rp("constant/thermophysicalProperties", "air") == "constant/air/thermophysicalProperties"
    assert rp("constant/polyMesh/boundary", "air") == "constant/air/polyMesh/boundary"
    assert rp("0/heater/T", "air", ["heater", "air"]) == "0/heater/T"
    assert rp("0/T", "") == "0/T"
    print("region paths ok")


def check_tutorialfix():
    import tutorialfix
    d = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(d, "system", "a"))
        os.makedirs(os.path.join(d, "system", "b"))
        os.makedirs(os.path.join(d, "system", "s"))
        os.makedirs(os.path.join(d, "constant"))
        with open(os.path.join(d, "constant", "regionProperties"), "w") as f:
            f.write("regions ( fluid (a b) solid (s) );\n")
        with open(os.path.join(d, "system", "a", "fvSchemes"), "w") as f:
            f.write("fluid schemes\n")
        with open(os.path.join(d, "system", "s", "fvSchemes"), "w") as f:
            f.write("solid schemes\n")
        open(os.path.join(d, "system", "b", "fvSchemes"), "w").close()          # lost link
        fixed, left = tutorialfix.repair(d)
        with open(os.path.join(d, "system", "b", "fvSchemes")) as f:
            assert f.read() == "fluid schemes\n", "b must copy the fluid region a, not the solid s"
        assert len(fixed) == 1 and not left
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("tutorial repair ok")


def main():
    check_paths()
    check_tutorialfix()
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    case = None
    try:
        for _ in range(150):
            try:
                call("GET", "env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        r = call("POST", "cases/create", {
            "name": "test_cht", "mode": "template", "solver": "chtMultiRegionSimpleFoam", "simType": "laminar",
            "regions": [{"name": "fluid", "kind": "fluid", "material": "air"},
                        {"name": "heater", "kind": "solid", "material": "aluminium", "power": 1}],
            "box": {"min": [0, 0, 0], "max": [0.2, 0.04, 0.02], "cells": [40, 8, 4],
                    "patches": {"xmin": ["inlet", "patch"], "xmax": ["outlet", "patch"], "ymin": ["bottom", "wall"],
                                "ymax": ["top", "wall"], "zmin": ["front", "wall"], "zmax": ["back", "wall"]}},
            "solidBoxes": {"heater": {"min": [0.05, 0, 0], "max": [0.08, 0.01, 0.02]}}})
        case = r["path"]
        assert r["summary"].get("cht"), "summary must carry the region list"
        st = call("GET", "cht", params={"case": case})
        assert [x["name"] for x in st["regions"]] == ["fluid", "heater"] and st["rest"] == "fluid"
        run(case, [{"app": "blockMesh"}, {"app": "topoSet"}] + st["splitSteps"], "mesh+split")
        st = call("GET", "cht", params={"case": case})
        assert st["split"] and st["unzoned"] == 0, st
        reg = {x["name"]: x for x in st["regions"]}
        assert reg["fluid"]["interfaces"] == ["fluid_to_heater"] and reg["heater"]["interfaces"] == ["heater_to_fluid"]
        assert {"T", "U", "p", "p_rgh"} <= set(reg["fluid"]["fields"]) and {"T", "p"} <= set(reg["heater"]["fields"])
        T = call("GET", "dict", params={"case": case, "path": "0/heater/T"})["data"]["boundaryField"]["heater_to_fluid"]
        assert "Coupled" in T["type"] and T["kappaMethod"] == "solidThermo", T
        fo = call("GET", "dict", params={"case": case, "path": "system/heater/fvOptions"})
        assert fo["exists"] and "heater_heatSource" in fo["data"], "1 W heat source"
        call("POST", "template/roles", {"case": case, "region": "fluid", "roles": {"inlet": "velocityInlet", "outlet": "pressureOutlet"},
                                        "params": {"inlet": {"U": "(0.5 0 0)", "T": "300"}, "outlet": {"p": "100000"}}})
        v = call("POST", "validate", {"case": case})
        assert not [i for i in v["issues"] if i["severity"] == "error"], v["issues"]
        # turbulence of the fluid region: k/omega/nut/alphat appear in 0/fluid only
        call("POST", "template/solver", {"case": case, "solver": "chtMultiRegionSimpleFoam", "simType": "RAS",
                                         "model": "kOmegaSST", "region": "fluid"})
        st = call("GET", "cht", params={"case": case})
        reg = {x["name"]: x for x in st["regions"]}
        assert {"k", "omega", "nut", "alphat"} <= set(reg["fluid"]["fields"]) and "k" not in reg["heater"]["fields"]
        call("POST", "dict/ops", {"case": case, "path": "system/controlDict", "ops": [
            {"op": "set", "path": ["endTime"], "value": "60"}, {"op": "set", "path": ["writeInterval"], "value": "60"}]})
        run(case, [{"app": "chtMultiRegionSimpleFoam"}], "steady")
        tf = call("GET", "field/stats", params={"case": case, "time": "latest", "field": "T", "region": "fluid"})
        th = call("GET", "field/stats", params={"case": case, "time": "latest", "field": "T", "region": "heater"})
        assert abs(tf["min"] - 300) < 1 and th["min"] > 301, (tf["min"], th["min"])
        pr = call("GET", "probe", params={"case": case, "time": "latest", "point": "0.065,0.005,0.01", "fields": "T"})
        assert pr["region"] == "heater", pr
        lp = call("GET", "lineplot", params={"case": case, "time": "latest", "start": "0.065,0.001,0.01",
                                             "end": "0.065,0.039,0.01", "n": 10, "fields": "T,U"})
        assert lp["regions"][0] == "heater" and lp["regions"][-1] == "fluid", lp["regions"]
        assert lp["fields"]["U_mag"][0] is None and lp["fields"]["T"][0] > lp["fields"]["T"][-1]
        # transient
        r = call("POST", "template/solver", {"case": case, "solver": "chtMultiRegionFoam"})
        assert r["timeBlockReset"] and "system/heater/fvSolution" in r["changed"]
        call("POST", "cases/clean", {"case": case, "what": ["times", "processors", "postProcessing"]})
        call("POST", "dict/ops", {"case": case, "path": "system/controlDict", "ops": [
            {"op": "set", "path": ["endTime"], "value": "0.02"}, {"op": "set", "path": ["writeInterval"], "value": "0.01"}]})
        run(case, [{"app": "chtMultiRegionFoam"}], "transient")
        assert "0.02" in call("GET", "case", params={"case": case})["times"]
        print("cht ok")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()
        if case and os.path.isdir(case):
            shutil.rmtree(case, ignore_errors=True)


if __name__ == "__main__":
    main()
