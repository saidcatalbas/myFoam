"""cfMesh end to end (real OpenFOAM): the Mesh panel's cfMesh section writes system/meshDict and runs a mesher +
checkMesh. A closed box STL with named solids (inlet, outlet, walls) is meshed by every cfMesh mesher the environment
has (cartesianMesh, tetMesh, pMesh); each must give "Mesh OK", cells and the STL's patch names.

Without cfMesh (cartesianMesh not among the environment's applications) the test prints SKIP and passes.

    tools\\test-native.ps1 -Sandbox <dir> -Port 8671 tests\\test_cfmesh.py      (Windows package runtime)
    py -3 tests/test_cfmesh.py                                                 (Linux / WSL with OpenFOAM)
"""
from __future__ import annotations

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
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8671)
BASE = f"http://127.0.0.1:{PORT}/api/"
MESHERS = ["cartesianMesh", "tetMesh", "pMesh"]
FAILS = []


def check(cond, msg):
    if cond:
        print("ok:", msg)
    else:
        print("FAIL:", msg)
        FAILS.append(msg)


def call(method, path, body=None, params=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def wait_job(jid, timeout=600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = call("GET", "job", params={"id": jid})
        if j["status"] not in ("running", "queued", "pending"):
            return j
        time.sleep(0.5)
    raise RuntimeError("job timeout")


def box_stl(mn=(0, 0, 0), mx=(1, 0.5, 0.5)):
    """Closed box, outward normals, as a multi-solid ASCII STL: x=x0 inlet, x=x1 outlet, the other four faces walls."""
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    P = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    quads = {"inlet": [(0, 4, 7, 3)], "outlet": [(1, 2, 6, 5)],
             "walls": [(0, 1, 5, 4), (3, 7, 6, 2), (0, 3, 2, 1), (4, 5, 6, 7)]}
    out = []
    for r, qs in quads.items():
        out.append(f"solid {r}")
        for q in qs:
            for tri in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                out.append("  facet normal 0 0 0\n    outer loop")
                for i in tri:
                    out.append("      vertex %.9g %.9g %.9g" % P[i])
                out.append("    endloop\n  endfacet")
        out.append(f"endsolid {r}")
    return "\n".join(out) + "\n"


def main():
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    case = None
    try:
        for _ in range(150):
            try:
                env = call("GET", "env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        apps = env.get("apps") or []
        if "cartesianMesh" not in apps:
            print("SKIP: cfMesh yok (cartesianMesh bu ortamda bulunamadı)")
            return
        case = call("POST", "cases/create", {"name": "test_cfmesh", "mode": "blank", "solver": "simpleFoam"})["path"]
        call("POST", "cad/export", {"case": case, "file": "kutu", "stl": box_stl()})
        check(os.path.isfile(os.path.join(case, "constant", "triSurface", "kutu.stl")), "kutu.stl yazıldı")
        # the same meshDict the Mesh panel's cfMesh section writes
        content = {"surfaceFile": '"constant/triSurface/kutu.stl"', "maxCellSize": "0.1", "boundaryCellSize": "0.05"}
        call("POST", "template/dict", {"case": case, "kind": "meshDict", "params": {"content": content}})
        check(os.path.isfile(os.path.join(case, "system", "meshDict")), "system/meshDict yazıldı")
        for m in MESHERS:
            if m not in apps:
                print(f"skip: {m} bu pakette yok")
                continue
            t0 = time.time()
            j = call("POST", "run", {"case": case, "steps": [{"app": m}, {"app": "checkMesh", "allowFail": True}]})
            j = wait_job(j["id"])
            check(j["status"] == "done", f"{m}: iş bitti ({j['status']}, {time.time() - t0:.1f} s)")
            log = os.path.join(case, "logs", "log.checkMesh")
            text = open(log, encoding="utf-8", errors="replace").read() if os.path.isfile(log) else ""
            check("Mesh OK" in text, f"{m}: checkMesh 'Mesh OK'")
            mesh = call("GET", "mesh", params={"case": case})
            names = {p["name"] for p in mesh.get("patches", [])}
            check(mesh.get("exists") and mesh.get("nCells", 0) > 0 and {"inlet", "outlet", "walls"} <= names,
                  f"{m}: {mesh.get('nCells')} hücre, yamalar {sorted(names)}")
            # the mesh summary computes cell geometry from owner/neighbour (cfMesh writes neighbour per face, -1 at
            # boundary faces)
            rep = call("GET", "meshreport", params={"case": case})
            check(isinstance(rep, dict) and not rep.get("error"), f"{m}: mesh özeti ({sorted(rep)[:6]})")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()
        if case:
            shutil.rmtree(case, ignore_errors=True)


if __name__ == "__main__":
    main()
    print(f"\n{len(FAILS)} FAIL" if FAILS else "\nALL OK")
    sys.exit(1 if FAILS else 0)
