"""Moving meshes end to end: starts its own server and checks
  1. unit: motionsetup.build_text -> read_state round trip; Blocks2D face orientation; starter parameter checks
  2. /api/ext loads ext_motion; /api/starters lists the moving-mesh starters; catalog additions (overPimpleDyMFoam,
     overset patch/BC, moving-mesh roles)
  3. every moving-mesh starter: create via /api/starters/create, run its steps with a short endTime, the solver
     finishes, time directories exist, <time>/polyMesh/points is written and differs from constant/polyMesh/points,
     and the Results API (viz/boundary) serves the moved geometry at the last time
  4. /api/motion: read the solid-body / overset / deforming set-ups, change rpm / amplitude, bad zone -> 400,
     moving-wall role guess + roles -> movingWallVelocity
Run natively:  powershell -File tools\\test-native.ps1 -Sandbox <dir> -Port 8678 tests\\test_motion.py
"""
import json
import os
import re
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
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8678)
BASE = f"http://127.0.0.1:{PORT}/api/"
KEEP = "--keep" in sys.argv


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


def expect_error(method, path, body, code=400):
    try:
        call(method, path, body)
    except RuntimeError as e:
        assert f"-> {code}" in str(e), e
        return str(e)
    raise AssertionError(f"{path} should fail with {code}")


def run(case, steps, title):
    j = call("POST", "run", {"case": case, "steps": steps, "title": title})
    while j["status"] in ("running", "queued"):
        time.sleep(1)
        j = call("GET", "job", params={"id": j["id"]})
    bad = [(s.get("name"), s["status"]) for s in j["steps"] if s["status"] not in ("done", "skipped")]
    assert j["status"] == "done", f"{title}: {j['status']} {bad}"
    return j


def unpack(buf):
    """/api/viz/* binary package -> (meta, [objects with numpy arrays])."""
    n = struct.unpack("<I", buf[:4])[0]
    hdr = json.loads(buf[4:4 + n])
    data = buf[4 + n:]
    objs = []
    for o in hdr["objects"]:
        o = dict(o)
        for k, b in o.pop("buffers").items():
            dt = "<f4" if b["type"] == "f32" else "<u4"
            o[k] = np.frombuffer(data, dtype=dt, count=b["length"], offset=b["offset"])
        objs.append(o)
    return hdr["meta"], objs


def set_end(case, end):
    p = os.path.join(case, "system", "controlDict")
    with open(p, encoding="utf-8") as f:
        txt = f.read()
    txt = re.sub(r"(?m)^endTime\s+[^;]+;", f"endTime         {end};", txt, count=1)
    txt = re.sub(r"(?m)^writeInterval\s+[^;]+;", f"writeInterval   {end / 2};", txt, count=1)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)


# ---------------------------------------------------------------------------
def check_units():
    import motionsetup as MS
    import starters_motion as SM
    import foamdict as fd
    d = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(d, "constant"))
        txt = MS.build_text(d, {"mode": "solidBody", "zone": "rotor", "function": "rotatingMotion",
                                "origin": "(0.1 0 0)", "axis": "(0 0 2)", "rpm": 120})
        with open(os.path.join(d, "constant", "dynamicMeshDict"), "w", encoding="utf-8") as f:
            f.write(txt)
        st = MS.read_state(d)
        e = st["entries"][0]
        assert st["kind"] == "solidBody" and e["zone"] == "rotor" and e["function"] == "rotatingMotion", st
        assert abs(e["parsed"]["rpm"] - 120) < 1e-6 and e["parsed"]["origin"] == [0.1, 0, 0], e
        txt = MS.build_text(d, {"mode": "overset", "zone": "b", "function": "oscillatingLinearMotion",
                                "amplitude": "(0 0.2 0)", "freq": 2},
                            state={"entries": [{"zone": "a", "function": "linearMotion", "coeffs": {"velocity": "(1 0 0)"}}]})
        with open(os.path.join(d, "constant", "dynamicMeshDict"), "w", encoding="utf-8") as f:
            f.write(txt)
        st = MS.read_state(d)
        z = {x["zone"]: x for x in st["entries"]}
        assert st["kind"] == "overset" and st["overset"], st
        assert z["a"]["function"] == "linearMotion" and abs(z["b"]["parsed"]["freq"] - 2) < 1e-9, st
        for bad in ({"mode": "solidBody", "function": "rotatingMotion", "axis": "(0 0 0)", "origin": "(0 0 0)", "rpm": 1},
                    {"mode": "solidBody", "function": "nope"}, {"mode": "solidBody", "zone": "a b", "function": "linearMotion",
                                                                 "velocity": "(1 0 0)"}):
            try:
                MS.build_text(d, bad)
                raise AssertionError(f"must fail: {bad}")
            except MS.MotionError:
                pass
        # outward faces of a unit block
        B = SM.Blocks2D(0, 1)
        q = [B.point(0, 0), B.point(1, 0), B.point(1, 1), B.point(0, 1)]
        b = B.hex(q, 1, 1)
        V = np.array(B.verts)
        lab = B.blocks[b][0]
        for side, n_exp in (("x0", (-1, 0, 0)), ("x1", (1, 0, 0)), ("y0", (0, -1, 0)), ("y1", (0, 1, 0)), ("z0", (0, 0, -1)),
                            ("z1", (0, 0, 1))):
            f = [V[lab[i]] for i in SM.HEX_FACES[side]]
            n = np.cross(f[1] - f[0], f[2] - f[1])
            assert np.allclose(n / np.linalg.norm(n), n_exp), (side, n)
        # parameter range check
        try:
            SM.build_mixer(d, {"rpm": 60, "blades": 1, "nu": 1e-5, "revs": 1, "baffles": 4})
            raise AssertionError("1 blade must be rejected")
        except SM.ST.StarterError:
            pass
        assert fd  # noqa
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("units ok")


def points(path):
    import polymesh as pm
    return pm.read_list_file(path, 3, np.float64)[1]


def check_starter(sid, params, end, solver, patch, expect_kind):
    r = call("POST", "starters/create", {"name": "test_" + sid, "starter": sid, "params": params})
    case = r["path"]
    assert r["steps"] and r["steps"][-1]["app"] == solver, r["steps"]
    assert r["notes"] and r["summary"]["application"] == solver, r
    set_end(case, end)
    st = call("GET", "motion", params={"case": case})
    t0 = time.time()
    j = run(case, r["steps"], sid)
    log = [s for s in j["steps"] if s.get("app") == solver or s.get("name") == solver]
    assert log, j["steps"]
    times = call("GET", "fields", params={"case": case})["times"]
    assert len(times) >= 2 and abs(float(times[-1]) - end) < 1e-6 * max(1, end), times
    last = times[-1]
    p0 = points(os.path.join(case, "constant", "polyMesh", "points"))
    pl = points(os.path.join(case, last, "polyMesh", "points"))
    moved = float(np.abs(pl - p0).max())
    assert p0.shape == pl.shape and moved > 1e-6, (sid, moved)
    # Results: the boundary package of the last time carries the moved points
    _, o0 = unpack(call("GET", "viz/boundary", params={"case": case, "time": times[0], "field": "", "edges": "0"}, raw=True))
    meta, ol = unpack(call("GET", "viz/boundary", params={"case": case, "time": last, "field": "U", "edges": "0"}, raw=True))
    a = next(o for o in o0 if o["name"] == patch)["positions"]
    b = next(o for o in ol if o["name"] == patch)["positions"]
    assert a.shape == b.shape and float(np.abs(a - b).max()) > 1e-6, f"{sid}: Results show the static mesh at t={last}"
    assert meta["range"] is not None
    m = call("GET", "mesh", params={"case": case, "time": last})
    assert m["exists"] and m["nCells"] == call("GET", "mesh", params={"case": case})["nCells"]
    st = call("GET", "motion", params={"case": case})
    assert st["kind"] == expect_kind, (sid, st["kind"])
    errs = [i["title"] for i in call("POST", "validate", {"case": case})["issues"] if i.get("severity") == "error"]
    assert not errs, f"{sid}: preflight errors {errs}"
    print(f"{sid}: {solver} ok ({time.time() - t0:.0f} s, {len(times)} zaman, en büyük nokta hareketi {moved:.3g} m)")
    return case, st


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
        assert "ext_motion" in ext["loaded"] and "ext_motion" not in ext["errors"], ext
        ids = {s["id"]: s for s in call("GET", "starters")["starters"]}
        for sid in ("motion_mixerAMI", "motion_oscCylinder", "motion_oversetCylinder", "motion_vivCylinder"):
            assert sid in ids and ids[sid]["cat"] == "Hareketli mesh" and ids[sid]["params"], sid
        cat = call("GET", "catalog")
        assert cat["SOLVERS"]["overPimpleDyMFoam"]["family"] == "inc"
        assert "movingMeshWall" in cat["ROLES"] and cat["ROLES"]["oversetPatch"]["patchType"] == "overset"
        assert "overset" in cat["BC_TYPES"]
        expect_error("POST", "starters/create", {"name": "x", "starter": "motion_mixerAMI", "params": {"blades": 40}})

        # a) sliding mesh (AMI)
        case, st = check_starter("motion_mixerAMI", {"rpm": 120, "blades": 3, "baffles": 2, "nu": 1e-5, "revs": 1}, 0.05,
                                 "pimpleFoam", "rotor", "solidBody")
        cases.append(case)
        e = st["entries"][0]
        assert e["zone"] == "rotor" and abs(e["parsed"]["rpm"] - 120) < 1e-6, e
        ami = {p["name"]: p for p in st["patches"] if p["type"] == "cyclicAMI"}
        assert ami["AMI1"]["neighbourPatch"] == "AMI2" and ami["AMI1"]["nFaces"] > 0, st["patches"]
        z = {x["name"]: x for x in st["cellZones"]}
        assert z["rotor"]["nCells"] > 0 and np.allclose(z["rotor"]["centre"][:2], [0, 0], atol=1e-3), z
        assert st["axis2D"] == [0, 0, 1], st["axis2D"]
        st2 = call("POST", "motion", {"case": case, "mode": "solidBody", "zone": "rotor", "function": "rotatingMotion",
                                      "origin": "(0 0 0)", "axis": "(0 0 1)", "rpm": -30})
        assert abs(st2["entries"][0]["parsed"]["rpm"] + 30) < 1e-6 and st2["written"] == "constant/dynamicMeshDict"
        msg = expect_error("POST", "motion", {"case": case, "mode": "solidBody", "zone": "yok", "function": "rotatingMotion",
                                              "origin": "(0 0 0)", "axis": "(0 0 1)", "rpm": 1})
        assert "cellZone" in msg
        hist = call("GET", "history", params={"case": case, "path": "constant/dynamicMeshDict"})["versions"]
        assert hist, "the previous dynamicMeshDict must be backed up"
        roles = call("GET", "template/guessroles", params={"case": case})["roles"]
        assert roles.get("rotor") == "movingMeshWall" and roles.get("stator") == "movingMeshWall", roles
        call("POST", "template/roles", {"case": case, "roles": {"stator": "movingMeshWall"}})
        U = call("GET", "dict", params={"case": case, "path": "0/U"})["data"]["boundaryField"]
        assert U["stator"]["type"] == "movingWallVelocity" and U["AMI1"]["type"] == "cyclicAMI", U
        # switching the motion off writes a static mesh dictionary
        st3 = call("POST", "motion", {"case": case, "mode": "none"})
        assert st3["kind"] == "none" and st3["dynamicFvMesh"] == "staticFvMesh", st3

        # b) prescribed deformation
        case, st = check_starter("motion_oscCylinder", {"U": 1, "nu": 0.001, "amp": 0.03, "freq": 5, "endTime": 2}, 0.05,
                                 "pimpleFoam", "cylinder", "deform")
        cases.append(case)
        mv = {m["patch"]: m for m in st["moving"]}
        assert mv["cylinder"]["type"] == "oscillatingDisplacement" and "0.03" in mv["cylinder"]["amplitude"], st["moving"]

        # c) overset
        case, st = check_starter("motion_oversetCylinder", {"U": 0.5, "nu": 5e-4, "amp": 0.1, "freq": 5, "endTime": 2}, 0.03,
                                 "overPimpleDyMFoam", "cylinder", "overset")
        cases.append(case)
        e = {x["zone"]: x for x in st["entries"]}["movingZone"]
        assert e["function"] == "oscillatingLinearMotion" and abs(e["parsed"]["freq"] - 5) < 1e-6, e
        assert any(p["type"] == "overset" for p in st["patches"])
        st2 = call("POST", "motion", {"case": case, "mode": "overset", "zone": "movingZone", "function": "oscillatingLinearMotion",
                                      "amplitude": "(0 0.05 0)", "freq": 1})
        e = {x["zone"]: x for x in st2["entries"]}["movingZone"]
        assert st2["overset"] and e["parsed"]["amplitude"] == [0, 0.05, 0], e
        times = call("GET", "fields", params={"case": case})["times"]
        flds = [f["name"] for f in call("GET", "fields", params={"case": case, "time": times[-1]})["fields"][times[-1]]]
        assert "cellTypes" in flds and "zoneID" in flds, flds

        # d) 6-DoF: spring-mounted cylinder; the motion comes from the flow forces
        case, st = check_starter("motion_vivCylinder", {"U": 1, "nu": 0.001, "mstar": 5, "Ur": 5, "zeta": 0.05, "endTime": 10},
                                 0.1, "pimpleFoam", "cylinder", "sixDoF")
        cases.append(case)
        assert float(st["sixDoF"]["mass"]) > 0 and "cylinder" in str(st["sixDoF"]["patches"]), st["sixDoF"]
        dat = os.path.join(case, "postProcessing", "myFoamBody", "0", "sixDoFRigidBodyState.dat")
        rows = [ln for ln in open(dat, encoding="utf-8") if ln.strip() and not ln.startswith("#")]
        ys = [float(ln.split("(")[2].split()[1]) for ln in rows]      # centreOfMass y
        assert len(rows) > 5 and max(abs(y) for y in ys) > 1e-5, ys[-3:]
        assert os.path.isfile(os.path.join(case, "postProcessing", "myFoamForceCoeffs", "0", "coefficient.dat"))
        expect_error("POST", "starters/create", {"name": "x", "starter": "motion_vivCylinder", "params": {"mstar": 0}})
        print("motion API ok")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()
        if not KEEP:
            for c in cases:
                shutil.rmtree(c, ignore_errors=True)
    print("OK test_motion")


if __name__ == "__main__":
    main()
