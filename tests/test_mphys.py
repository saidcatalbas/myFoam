"""Multiphysics starters end to end (track "mphys"): starts its own server and checks
  1. unit: Lagrangian 'positions' parsing (ascii and v2606 binary), 'coordinates' cell labels, size distribution
     coefficients, catalog families of the added solvers (templates.solver_fields uses their field lists)
  2. each ready case is created via POST /api/starters/create, meshed and run to a short endTime natively:
       particles (MPPICFoam)            -> parcels present (GET /api/mphys/particles, binary package decoded)
       flame (reactingFoam, CH4/air)    -> T max > 1500 K, CO2 produced
       cavitation (interPhaseChangeFoam) -> vapour present (alpha.water min < 0.99)
       condensation (interCondensatingEvaporatingFoam) -> liquid formed (alpha.liquid max > 0)
  3. pre-flight (validate) has no errors for every starter
  4. GET /api/mphys/setup lists the editable sections; POST /api/mphys/set switches the size distribution
     (coefficients created), the cavitation model (coefficients created) and pSat; bad input is refused
Run natively:  powershell -File tools\\test-native.ps1 -Sandbox <dir> -Port 8682 tests\\test_mphys.py
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8682)
BASE = f"http://127.0.0.1:{PORT}/api/"

HDR = ('FoamFile\n{{\n    version     2.0;\n    format      {fmt};\n    arch        "LSB;label=32;scalar=64";\n'
       '    class       {cls};\n    location    "0.1/lagrangian/kinematicCloud";\n    object      {obj};\n}}\n\n')


def call(method, path, body=None, params=None, raw=False):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=900) as resp:
            b = resp.read()
            return b if raw else json.loads(b)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def call_err(method, path, body=None):
    try:
        call(method, path, body)
    except RuntimeError as e:
        return str(e)
    return None


def unpack(b):
    """Decode app.pack(): <u32 header length> <json header> <buffers>."""
    n = struct.unpack("<I", b[:4])[0]
    hdr = json.loads(b[4:4 + n])
    base = 4 + n
    objs = []
    for o in hdr["objects"]:
        for k, m in o.pop("buffers").items():
            dt = "<f4" if m["type"] == "f32" else "<u4"
            o[k] = np.frombuffer(b, dtype=dt, count=m["length"], offset=base + m["offset"])
        objs.append(o)
    return objs, hdr["meta"]


def run(case, steps, title):
    j = call("POST", "run", {"case": case, "steps": steps, "title": title})
    while j["status"] in ("running", "queued"):
        time.sleep(1)
        j = call("GET", "job", params={"id": j["id"]})
    bad = [s for s in j["steps"] if s["status"] not in ("done", "skipped")]
    assert j["status"] == "done", f"{title}: {j['status']} {bad}"
    return j


# ---------------------------------------------------------------------------
# 1) unit checks
# ---------------------------------------------------------------------------

def check_units():
    import mphys as M
    import starters_mphys as SM
    import catalog as C
    import templates as T
    d = tempfile.mkdtemp()
    try:
        pts = np.array([[0.1, 0.02, 0.001], [0.15, -0.01, 0.002], [1e-3, 3.5, -2.0]])
        cells = np.array([4, 17, 0])
        # ascii positions
        p = os.path.join(d, "positions")
        with open(p, "w", newline="\n") as f:
            f.write(HDR.format(fmt="ascii", cls="Cloud<basicKinematicCollidingParcel>", obj="positions"))
            f.write("3\n(\n" + "".join(f"({x!r} {y!r} {z!r}) {c}\n" for (x, y, z), c in zip(pts, cells)) + ")\n")
        xs, cs = M.parse_positions(p)
        assert np.allclose(xs, pts) and list(cs) == list(cells), (xs, cs)
        # binary positions as v2606 writes them: '(' 3*float64 int32 ')' '\n' per particle
        with open(p, "wb") as f:
            f.write(HDR.format(fmt="binary", cls="Cloud<basicKinematicCollidingParcel>", obj="positions").encode())
            f.write(b"3\n(\n")
            for (x, y, z), c in zip(pts, cells):
                f.write(b"(" + struct.pack("<3di", x, y, z, int(c)) + b")\n")
            f.write(b")\n")
        xs, cs = M.parse_positions(p)
        assert np.allclose(xs, pts) and list(cs) == list(cells), (xs, cs)
        # empty cloud
        with open(p, "w", newline="\n") as f:
            f.write(HDR.format(fmt="ascii", cls="Cloud<basicKinematicCollidingParcel>", obj="positions") + "0()\n")
        assert M.parse_positions(p)[0].shape == (0, 3)
        # barycentric coordinates -> cell labels
        c = os.path.join(d, "coordinates")
        with open(c, "w", newline="\n") as f:
            f.write(HDR.format(fmt="ascii", cls="Cloud<basicKinematicCollidingParcel>", obj="coordinates"))
            f.write("2\n(\n(0.25 0.25 0.25 0.25) 12 3 1\n(1 0 0 0) 40 7 2\n)\n")
        assert list(M.parse_coordinates_cells(c)) == [12, 40]
    finally:
        shutil.rmtree(d, ignore_errors=True)
    for kind in M.SIZE_DISTRIBUTIONS:
        co = M.size_distribution_coeffs(kind, 1e-4)
        assert co and all(float(v) > 0 for v in co.values()), (kind, co)
    # catalog: the added solvers carry families and their solved fields drive templates.solver_fields
    for app, info in SM.catalog_entries().items():
        C.SOLVERS.setdefault(app, info)
    assert M.family("MPPICFoam") == "lagrangian" and M.family("reactingFoam") == "reacting"
    assert M.family("interPhaseChangeFoam") == "cavitation" and M.family("interCondensatingEvaporatingFoam") == "phaseChange"
    assert M.family("noSuchFoam") == "other"
    assert T.solver_fields("MPPICFoam") == ["U.air", "p"]
    assert "T" not in T.solver_fields("reactingFoam"), "reactingFoam solves h, T must not need a linear solver"
    print("units ok")


# ---------------------------------------------------------------------------
# 2-4) starters through the API
# ---------------------------------------------------------------------------

def stats(case, field, comp="mag"):
    return call("GET", "field/stats", params={"case": case, "time": "latest", "field": field, "comp": comp})


def create(sid, name, params):
    r = call("POST", "starters/create", {"name": name, "starter": sid, "params": params})
    assert r["path"] and r["steps"], r
    return r


def preflight(case, label):
    v = call("POST", "validate", {"case": case})
    errs = [(i.get("id"), i["title"]) for i in v["issues"] if i["severity"] == "error"]
    assert not errs, f"{label}: {errs}"


def section(setup, sid):
    for s in setup["sections"]:
        if s["id"] == sid or s["id"].startswith(sid):
            return s
    raise AssertionError(f"section {sid} missing: {[s['id'] for s in setup['sections']]}")


def item(sec, path_tail):
    for it in sec["items"]:
        if it.get("path") and it["path"][-len(path_tail):] == path_tail:
            return it
    raise AssertionError(f"item {path_tail} missing in {sec['id']}")


def check_particles(cases):
    r = create("mphys_particles", "test_mphys_particles", {"endTime": 0.05, "U": 1, "d": 100, "mdot": 0.5, "pps": 5000})
    c = r["path"]
    cases.append(c)
    run(c, r["steps"][:1], "particles mesh")
    preflight(c, "particles")
    info = call("GET", "mphys/info", params={"case": c})
    assert info["family"] == "lagrangian" and info["mphys"] and info["application"] == "MPPICFoam", info
    st = call("GET", "mphys/setup", params={"case": c})
    cloud = section(st, "cloud:")
    sd = item(cloud, ["sizeDistribution", "type"])
    assert sd["value"] == "normal", sd
    # switch the size distribution: coefficients of the new kind are derived from the mean diameter
    r2 = call("POST", "mphys/set", {"case": c, "changes": [{"file": sd["file"], "path": sd["path"], "value": "RosinRammler"}]})
    sd2 = item(section(r2["setup"], "cloud:"), ["sizeDistribution", "type"])
    lam = item(section(r2["setup"], "cloud:"), ["RosinRammlerDistribution", "lambda"])
    assert sd2["value"] == "RosinRammler" and abs(float(lam["value"]) - 1e-4) < 1e-9, (sd2, lam)
    r2 = call("POST", "mphys/set", {"case": c, "changes": [{"file": sd["file"], "path": sd["path"], "value": "normal"}]})
    assert item(section(r2["setup"], "cloud:"), ["sizeDistribution", "type"])["value"] == "normal"
    # refused: file not exposed, value with ';'
    assert "400" in (call_err("POST", "mphys/set", {"case": c, "changes": [{"file": "system/controlDict", "path": ["endTime"], "value": "1"}]}) or "")
    assert "400" in (call_err("POST", "mphys/set", {"case": c, "changes": [{"file": sd["file"], "path": ["x"], "value": "1; y 2"}]}) or "")
    run(c, r["steps"][1:], "particles run")
    info = call("GET", "mphys/info", params={"case": c})
    assert info["clouds"], info
    b = call("GET", "mphys/particles", params={"case": c, "time": "latest", "color": "d"}, raw=True)
    objs, meta = unpack(b)
    assert meta["cloud"] == "kinematicCloud" and meta["n"] > 10, meta
    o = objs[0]
    assert o["kind"] == "points" and len(o["positions"]) == 3 * meta["n"] and len(o["scalars"]) == meta["n"]
    xyz = o["positions"].reshape(-1, 3)
    assert xyz[:, 0].min() >= -1e-6 and xyz[:, 0].max() <= 0.2 + 1e-6 and xyz[:, 1].max() <= 0.04 + 1e-6, meta["stats"]
    assert 0.5e-4 < meta["stats"]["dMean"] < 1.5e-4, meta["stats"]
    _, meta2 = unpack(call("GET", "mphys/particles", params={"case": c, "time": "latest", "color": "U"}, raw=True))
    assert meta2["field"] == "U" and meta2["range"][1] > 0, meta2
    print(f"particles ok: {meta['n']} parcels, d mean {meta['stats']['dMean']:.3g} m")


def check_flame(cases):
    r = create("mphys_flame", "test_mphys_flame", {"endTime": 0.02})
    c = r["path"]
    cases.append(c)
    run(c, r["steps"][:1], "flame mesh")
    preflight(c, "flame")
    st = call("GET", "mphys/setup", params={"case": c})
    assert item(section(st, "combustion"), ["combustionModel"])["value"] == "laminar"
    assert section(st, "reactions")["items"], "one-step CH4 reaction listed"
    run(c, r["steps"][1:], "flame run")
    t = stats(c, "T")
    co2 = stats(c, "CO2")
    assert t["max"] > 1500, t
    assert co2["max"] > 0.01, co2
    print(f"flame ok: T max {t['max']:.0f} K, CO2 max {co2['max']:.3f}")


def check_cavitation(cases):
    r = create("mphys_cavitation", "test_mphys_cavitation", {"endTime": 0.005})
    c = r["path"]
    cases.append(c)
    run(c, r["steps"][:1], "cavitation mesh")
    preflight(c, "cavitation")
    st = call("GET", "mphys/setup", params={"case": c})
    cav = section(st, "cavitation")
    model, psat = item(cav, ["phaseChangeTwoPhaseMixture"]), item(cav, ["pSat"])
    assert model["value"] == "SchnerrSauer" and float(psat["value"]) == 2300, (model, psat)
    # switching the model creates its coefficients; switch back and change pSat
    r2 = call("POST", "mphys/set", {"case": c, "changes": [{"file": model["file"], "path": model["path"], "value": "Kunz"}]})
    assert item(section(r2["setup"], "cavitation"), ["KunzCoeffs", "Cc"])["value"]
    r2 = call("POST", "mphys/set", {"case": c, "changes": [{"file": model["file"], "path": model["path"], "value": "SchnerrSauer"},
                                                           {"file": psat["file"], "path": psat["path"], "value": "3000"}]})
    cav = section(r2["setup"], "cavitation")
    assert item(cav, ["phaseChangeTwoPhaseMixture"])["value"] == "SchnerrSauer" and float(item(cav, ["pSat"])["value"]) == 3000
    run(c, r["steps"][1:], "cavitation run")
    a = stats(c, "alpha.water")
    assert a["min"] < 0.99, f"no vapour: {a}"
    print(f"cavitation ok: alpha.water min {a['min']:.3g}")


def check_condensation(cases):
    r = create("mphys_condensation", "test_mphys_condensation", {"endTime": 0.1})
    c = r["path"]
    cases.append(c)
    run(c, r["steps"][:1], "condensation mesh")
    preflight(c, "condensation")
    st = call("GET", "mphys/setup", params={"case": c})
    pc = section(st, "phaseChange")
    assert float(item(pc, ["TSat"])["value"]) == 367, pc
    run(c, r["steps"][1:], "condensation run")
    a = stats(c, "alpha.liquid")
    assert a["max"] > 1e-3, f"no condensate: {a}"
    print(f"condensation ok: alpha.liquid max {a['max']:.3g}")


def main():
    check_units()
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    cases = []
    try:
        for _ in range(150):
            try:
                call("GET", "env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        ext = call("GET", "ext")
        assert "ext_mphys" in ext["loaded"], ext
        sts = {s["id"] for s in call("GET", "starters")["starters"]}
        assert {"mphys_particles", "mphys_flame", "mphys_cavitation", "mphys_condensation"} <= sts, sts
        check_particles(cases)
        check_flame(cases)
        check_cavitation(cases)
        check_condensation(cases)
        print("mphys ok")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()
        for c in cases:
            if c and os.path.isdir(c):
                shutil.rmtree(c, ignore_errors=True)


if __name__ == "__main__":
    main()
