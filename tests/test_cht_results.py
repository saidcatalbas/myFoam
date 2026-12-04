"""CHT result tools and thermal radiation, end to end (starts its own server):
  1. unit: boundary-normal gradient of mixed / fixedGradient / zeroGradient conditions, radiation dictionaries
  2. channel + 1 W aluminium block (no gravity, upwind energy: converges in a few hundred iterations)
  3. /api/cht/balance: system balance closes (< 2 %), both sides of the interface agree, the 1 W source leaves
     the block and the domain (enthalpy flux at the outlet), default Tref = inlet temperature, default L = hydraulic
     diameter of the inlet, h / Nu > 0; user Tref / L are applied
  4. /api/cht/fluxfield writes qWall in both regions: +1 W through the interface seen from either side
  5. /api/cht/radiation: defaults (opening 1, wall 0.9, interface = solid material), P1 without absorption refused,
     fvDOM written (fields, qr couplings, solver entries), the case validates, runs, the balance still closes and
     the heater is clearly cooler than without radiation; switching radiation off removes the fields again
  6. transient solver: the balance reports the heat stored between the last two written times
Run natively:  powershell -File tools\\test-native.ps1 -Sandbox <dir> -Port 8662 tests\\test_cht_results.py
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8662)
BASE = f"http://127.0.0.1:{PORT}/api/"


class HttpError(RuntimeError):
    def __init__(self, code, text):
        super().__init__(f"{code}: {text}")
        self.code = code


def call(method, path, body=None, params=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=900) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise HttpError(e.code, f"{method} {path}: {e.read().decode()[:2000]}")


def run(case, steps, title):
    t0 = time.time()
    j = call("POST", "run", {"case": case, "steps": steps, "title": title})
    while j["status"] in ("running", "queued"):
        time.sleep(1)
        j = call("GET", "job", params={"id": j["id"]})
    bad = [s for s in j["steps"] if s["status"] not in ("done", "skipped")]
    assert j["status"] == "done", f"{title}: {j['status']} {bad}"
    print(f"  {title}: {time.time() - t0:.0f} s")
    return j


def check_units():
    import cht_balance as B
    import cht_radiation as RAD
    tc, tp, dc = np.array([300.0, 310.0]), np.array([305.0, 305.0]), np.array([100.0, 100.0])
    mixed = {"refValue": np.array([320.0, 320.0]), "valueFraction": np.array([1.0, 0.5]),
             "refGradient": np.array([0.0, 40.0])}
    g = B._sn_grad(tp, tc, dc, "compressible::turbulentTemperatureRadCoupledMixed", mixed)
    assert np.allclose(g, [2000.0, 0.5 * 10 * 100 + 0.5 * 40]), g
    assert np.allclose(B._sn_grad(tp, tc, dc, "fixedGradient", {"gradient": np.array([7.0, 8.0])}), [7, 8])
    assert np.allclose(B._sn_grad(tp, tc, dc, "zeroGradient", None), 0)
    assert np.allclose(B._sn_grad(tp, tc, dc, "fixedValue", None), [500.0, -500.0])
    d = RAD.radiation_properties("fvDOM", 0, 2, 2)
    assert d["radiationModel"] == "fvDOM" and d["solverFreq"] == "1" and d["absorptionEmissionModel"] == "none"
    d = RAD.radiation_properties("P1", 0.5)
    assert d["constantAbsorptionEmissionCoeffs"]["absorptivity"].endswith(" 0.5")
    assert RAD.radiation_properties("none") == {"radiation": "off", "radiationModel": "none"}
    bp = RAD.boundary_properties({"wall1": 0.8})
    assert bp == {"wall1": {"type": "lookup", "emissivity": "0.8", "absorptivity": "0.8", "transmissivity": "0"}}
    print("units ok")


def new_case(name):
    r = call("POST", "cases/create", {
        "name": name, "mode": "template", "solver": "chtMultiRegionSimpleFoam", "simType": "laminar",
        "regions": [{"name": "fluid", "kind": "fluid", "material": "air"},
                    {"name": "heater", "kind": "solid", "material": "aluminium", "power": 1}],
        "box": {"min": [0, 0, 0], "max": [0.2, 0.04, 0.02], "cells": [40, 8, 4],
                "patches": {"xmin": ["inlet", "patch"], "xmax": ["outlet", "patch"], "ymin": ["bottom", "wall"],
                            "ymax": ["top", "wall"], "zmin": ["front", "wall"], "zmax": ["back", "wall"]}},
        "solidBoxes": {"heater": {"min": [0.05, 0, 0], "max": [0.08, 0.01, 0.02]}}})
    case = r["path"]
    st = call("GET", "cht", params={"case": case})
    run(case, [{"app": "blockMesh"}, {"app": "topoSet"}] + st["splitSteps"], "mesh+split")
    call("POST", "template/roles", {"case": case, "region": "fluid", "roles": {"inlet": "velocityInlet", "outlet": "pressureOutlet"},
                                    "params": {"inlet": {"U": "(0.1 0 0)", "T": "300"}, "outlet": {"p": "100000"}}})
    # forced convection only, first-order energy: a steady state the SIMPLE loop reaches in a few hundred iterations
    call("POST", "dict/ops", {"case": case, "path": "constant/g", "ops": [{"op": "set", "path": ["value"], "value": "(0 0 0)"}]})
    call("POST", "dict/ops", {"case": case, "path": "system/fluid/fvSchemes", "ops": [
        {"op": "set", "path": ["divSchemes", "energy"], "value": "bounded Gauss upwind"}]})
    return case


def set_end(case, end, write=None):
    call("POST", "dict/ops", {"case": case, "path": "system/controlDict", "ops": [
        {"op": "set", "path": ["endTime"], "value": str(end)}, {"op": "set", "path": ["writeInterval"], "value": str(write or end)}]})


def errors(case):
    return [i for i in call("POST", "validate", {"case": case})["issues"] if i["severity"] == "error"]


def region(b, name):
    return next(g for g in b["regions"] if g["name"] == name)


def patch(b, reg, name):
    return next(p for p in b["patches"] if p["region"] == reg and p["patch"] == name)


def check_balance(case):
    b = call("GET", "cht/balance", params={"case": case, "time": "latest"})
    bal = b["balance"]
    print(f"  balance: in {bal['in']:.5f} W, out {bal['out']:.5f} W, {bal['pct']:.4f} % ({bal['verdict']})")
    assert b["steady"] and b["time"] == "800", b["time"]
    assert bal["verdict"] == "ok" and abs(bal["pct"]) < 2.0, bal
    h = region(b, "heater")
    f = region(b, "fluid")
    assert abs(h["power"] - 1.0) < 1e-6, h["power"]
    assert abs(-h["Qboundary"] - 1.0) < 0.02, h["Qboundary"]          # 1 W leaves the block ...
    assert abs(f["convOut"] - 1.0) < 0.02, f["convOut"]                # ... and the domain with the air
    assert abs(h["residual"]) < 0.02 and abs(f["residual"]) < 0.02
    assert h["Tmax"] > 320 and h["Tmin"] > 301, h
    x, y, z = h["maxAt"]
    assert 0.05 <= x <= 0.08 and 0 <= y <= 0.01 and 0 <= z <= 0.02, h["maxAt"]
    i = b["interfaces"]
    assert len(i) == 1 and i[0]["from"] == "heater" and i[0]["to"] == "fluid", i
    assert abs(i[0]["Qfrom"] - 1.0) < 0.02 and i[0]["mismatchPct"] < 1.0, i
    assert b["TrefSource"] == "inlet" and abs(b["Tref"] - 300) < 1e-6, (b["Tref"], b["TrefSource"])
    assert b["LSource"] == "inlet:fluid/inlet" and abs(b["L"] - 4 * 0.04 * 0.02 / 0.12) < 1e-6, (b["L"], b["LSource"])
    fi = patch(b, "fluid", "fluid_to_heater")
    assert fi["class"] == "interface" and fi["h"] > 0 and fi["Nu"] > 0, fi
    assert abs(fi["Nu"] - fi["h"] * b["L"] / f["kappa"]) < 1e-9
    assert abs(fi["qMean"] * fi["area"] - fi["Q"]) < 1e-9
    assert "h" not in patch(b, "fluid", "top"), "adiabatic wall has no h"
    assert any(it["what"] == "flow" and it["patch"] == "outlet" and it["W"] < 0 for it in bal["items"])
    # user reference temperature and length
    u = call("GET", "cht/balance", params={"case": case, "time": "latest", "Tref": "310", "L": "0.05"})
    fu = patch(u, "fluid", "fluid_to_heater")
    assert u["TrefSource"] == "user" and u["Tref"] == 310 and u["LSource"] == "user" and u["L"] == 0.05
    assert abs(fu["h"] - fi["Q"] / fi["area"] / (fi["Tw"] - 310)) < 1e-9 * abs(fu["h"])
    try:
        call("GET", "cht/balance", params={"case": case, "L": "-1"})
        raise AssertionError("negative L accepted")
    except HttpError as e:
        assert e.code == 400
    print(f"  heater Tmax {h['Tmax']:.2f} K, h {fi['h']:.3f} W/m2K, Nu {fi['Nu']:.3f}")
    return b


def check_flux_field(case):
    import polymesh as pm
    r = call("POST", "cht/fluxfield", {"case": case, "time": "latest"})
    assert r["field"] == "qWall" and sorted(r["written"]) == ["800/fluid/qWall", "800/heater/qWall"], r
    c = pm.MeshCache()
    tot = {}
    for reg, p in (("fluid", "fluid_to_heater"), ("heater", "heater_to_fluid")):
        m = c.mesh(case, "800", reg)
        q = c.field(case, "800", "qWall", m, reg)
        b = m.patch(p)
        fi = np.arange(b["startFace"], b["startFace"] + b["nFaces"])
        tot[reg] = float((np.asarray(q.patches[p], float) * np.linalg.norm(m.face_areas()[fi], axis=1)).sum())
    assert abs(tot["fluid"] - 1.0) < 0.02 and abs(tot["heater"] - 1.0) < 0.02, tot
    flds = call("GET", "fields", params={"case": case, "time": "800", "region": "heater"})["fields"]["800"]
    assert any(f["name"] == "qWall" for f in flds)
    print(f"  qWall through the interface: fluid side {tot['fluid']:.5f} W, solid side {tot['heater']:.5f} W")


def check_radiation(case, t_norad):
    st = call("GET", "cht/radiation", params={"case": case})
    reg = st["regions"][0]
    assert reg["name"] == "fluid" and reg["model"] == "none", reg
    em = {p["patch"]: p for p in reg["patches"]}
    assert em["inlet"]["default"] == 1.0 and em["top"]["default"] == 0.9 and em["fluid_to_heater"]["default"] == 0.05, em
    assert em["fluid_to_heater"]["nbr"] == "heater" and em["fluid_to_heater"]["class"] == "interface"
    assert st["solidEmissivity"]["heater"] == 0.05 and st["finishes"]
    try:
        call("POST", "cht/radiation", {"case": case, "region": "fluid", "model": "P1", "absorption": 0})
        raise AssertionError("P1 without absorption accepted")
    except HttpError as e:
        assert e.code == 400
    try:
        call("POST", "cht/radiation", {"case": case, "region": "heater", "model": "fvDOM"})
        raise AssertionError("radiation in a solid accepted")
    except HttpError as e:
        assert e.code == 400
    call("POST", "cases/clean", {"case": case, "what": ["times", "postProcessing"]})
    r = call("POST", "cht/radiation", {"case": case, "region": "fluid", "model": "fvDOM",
                                       "emissivity": {"fluid_to_heater": 0.8}})
    for f in ("constant/fluid/radiationProperties", "constant/fluid/boundaryRadiationProperties", "0/fluid/IDefault",
              "0/fluid/qr", "0/fluid/T", "0/heater/T", "system/fluid/fvSolution", "system/fluid/fvSchemes"):
        assert f in r["changed"], (f, r["changed"])
    reg = r["regions"][0]
    assert reg["model"] == "fvDOM" and reg["solverFreq"] == 1
    assert {p["patch"]: p["emissivity"] for p in reg["patches"]}["fluid_to_heater"] == 0.8
    T = call("GET", "dict", params={"case": case, "path": "0/fluid/T"})["data"]["boundaryField"]["fluid_to_heater"]
    Th = call("GET", "dict", params={"case": case, "path": "0/heater/T"})["data"]["boundaryField"]["heater_to_fluid"]
    assert T["qr"] == "qr" and Th["qrNbr"] == "qr", (T, Th)
    I = call("GET", "dict", params={"case": case, "path": "0/fluid/IDefault"})["data"]["boundaryField"]
    assert I["top"]["type"] == "greyDiffusiveRadiation" and I["inlet"]["type"] == "greyDiffusiveRadiation"
    sol = call("GET", "dict", params={"case": case, "path": "system/fluid/fvSolution"})["data"]["solvers"]
    assert "Ii" in sol
    assert not errors(case), errors(case)
    set_end(case, 1000)
    run(case, [{"app": "chtMultiRegionSimpleFoam"}], "steady, fvDOM radiation")
    b = call("GET", "cht/balance", params={"case": case, "time": "latest"})
    bal = b["balance"]
    h = region(b, "heater")
    fi = patch(b, "fluid", "fluid_to_heater")
    print(f"  radiation: heater Tmax {h['Tmax']:.2f} K (without {t_norad:.2f} K), balance {bal['pct']:.4f} %, "
          f"interface radiation {fi['Qrad']:.4f} W of {fi['Q']:.4f} W")
    assert b["time"] == "1000" and b["radiation"], b["time"]
    assert abs(bal["pct"]) < 3.0, bal
    assert abs(-h["Qboundary"] - 1.0) < 0.03, h["Qboundary"]
    assert 0.1 < fi["Qrad"] < 0.9, fi                        # part of the 1 W leaves the block as radiation
    assert h["Tmax"] < t_norad - 20, (h["Tmax"], t_norad)      # and the block runs clearly cooler
    assert b["interfaces"][0]["mismatchPct"] < 2, b["interfaces"]
    # radiation off: fields of the initial time go, couplings fall back
    call("POST", "cases/clean", {"case": case, "what": ["times", "postProcessing"]})
    r = call("POST", "cht/radiation", {"case": case, "region": "fluid", "model": "none"})
    assert "0/fluid/IDefault (silindi)" in r["changed"] and "0/fluid/qr (silindi)" in r["changed"], r["changed"]
    T = call("GET", "dict", params={"case": case, "path": "0/fluid/T"})["data"]["boundaryField"]["fluid_to_heater"]
    assert T["qr"] == "none", T
    assert r["regions"][0]["model"] == "none"
    assert not errors(case), errors(case)


def check_transient(case):
    call("POST", "template/solver", {"case": case, "solver": "chtMultiRegionFoam"})
    call("POST", "cases/clean", {"case": case, "what": ["times", "processors", "postProcessing"]})
    set_end(case, "0.02", "0.01")
    run(case, [{"app": "chtMultiRegionFoam"}], "transient")
    b = call("GET", "cht/balance", params={"case": case, "time": "0.02"})
    s = b["balance"]["storage"]
    assert not b["steady"] and s and s["from"] == "0.01" and s["W"] > 0, b["balance"]
    print(f"  transient: heat stored {s['W']:.4f} W between 0.01 and 0.02 s")


def main():
    check_units()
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
        assert "ext_cht" in call("GET", "ext")["loaded"]
        case = new_case("test_cht_results")
        assert not errors(case), errors(case)
        set_end(case, 800)
        run(case, [{"app": "chtMultiRegionSimpleFoam"}], "steady, no radiation")
        b = check_balance(case)
        check_flux_field(case)
        check_radiation(case, region(b, "heater")["Tmax"])
        check_transient(case)
        print("cht results ok")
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
