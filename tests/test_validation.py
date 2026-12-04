"""Validation library end to end (starts its own server):
  1. offline: Blasius shooting (f''(0) = 0.332057, eta99 = 4.91), grading helper, structured-grid extraction,
     zero-crossing Strouhal on a synthetic signal, reference tables complete
  2. GET /api/ext (ext_validation loaded), GET /api/validation/list
  3. for every requested library case: POST /api/validation/create {run: true} -> job (blockMesh, solver, evaluation)
     -> the stored evaluation (.myfoam/validation.json, GET /api/validation/status) must pass its tolerances
  4. POST /api/validation/evaluate gives the same verdict; POST /api/validation/run re-runs a case (results cleaned)

Default cases: cavity100 poiseuille blasius wall (all must PASS). Others (cylinder, bfs, cavity1000) on request:
  powershell -File tools\\test-native.ps1 -Sandbox <dir> -Port 8673 "tests\\test_validation.py cylinder bfs"
Requested non-default cases only report their numbers (their verdict is printed, not asserted).
Options: --keep (do not delete the created cases), --all (every library case).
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
sys.path.insert(0, os.path.join(HERE, "..", "server"))
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8673)
BASE = f"http://127.0.0.1:{PORT}/api/"
REQUIRED = ["cavity100", "poiseuille", "blasius", "wall"]
TIMEOUT = {"cylinder": 3600, "bfs": 3600, "cavity1000": 1800}


def call(method, path, body=None, params=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=600) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def wait_job(j, timeout):
    t0 = time.time()
    while j["status"] in ("running", "queued"):
        if time.time() - t0 > timeout:
            call("POST", "jobs/stop", {"id": j["id"], "mode": "kill"})
            raise AssertionError(f"{j['title']}: zaman aşımı ({timeout} s)")
        time.sleep(1.0)
        j = call("GET", "job", params={"id": j["id"]})
    return j, time.time() - t0


def offline_checks():
    import numpy as np
    import validation as V
    import validation_data as VD
    b = VD.blasius()
    assert abs(b["fpp0"] - 0.332057) < 2e-6, b["fpp0"]
    assert abs(b["eta99"] - 4.91) < 0.02, b["eta99"]
    assert abs(b["fp"][-1] - 1.0) < 1e-5
    # grading: 10 cells, first 0.01 over length 1 -> sum of the geometric series must be the length
    r = V._ratio(1.0, 10, 0.01, at_start=True)
    q = r ** (1 / 9)
    assert abs(0.01 * (q ** 10 - 1) / (q - 1) - 1.0) < 1e-9 and r > 1
    assert abs(V._ratio(1.0, 10, 0.1) - 1.0) < 1e-6
    assert V._ratio(1.0, 10, 0.01, at_start=False) < 1
    # reference tables
    for re_ in (100, 1000):
        assert len(VD.GHIA_U[re_]) == len(VD.GHIA_Y) == 17 and len(VD.GHIA_V[re_]) == len(VD.GHIA_X) == 17
    assert abs(VD.williamson_st(100) - 0.1643) < 1e-3
    qa, ti = VD.composite_wall(400, 300, 0.1, 205, 0.01, 16)
    assert abs(VD.composite_wall_T(0.1, 400, 300, 0.1, 205, 0.01, 16) - ti) < 1e-9 and 300 < ti < 400

    # zero crossings of a clean sine: St exactly recovered
    t = np.linspace(0, 100, 20001)
    y = 0.3 * np.sin(2 * np.pi * 0.165 * t) + 1.0
    zc = V.upward_crossings(t, y)
    assert abs(1 / np.diff(zc).mean() - 0.165) < 1e-4

    # structured extraction on a fake tensor mesh
    class M:
        def __init__(self):
            xs, ys = np.meshgrid([0.1, 0.3, 0.6], [0.2, 0.5])
            self._cc = np.c_[xs.ravel(), ys.ravel(), np.zeros(6)]

        def cell_centres(self):
            return self._cc

    m = M()
    vals = m._cc[:, 0] * 10 + m._cc[:, 1]
    xs, ys, A = V.structured(m, vals)
    assert A.shape == (2, 3) and abs(V.column_at(xs, A, 0.45)[1] - (4.5 + 0.5)) < 1e-12
    assert abs(V.row_at(ys, A, 0.35)[0] - (1 + 0.35)) < 1e-12
    print("offline checks ok")


def show(res):
    print(f"   verdict {res.get('verdict')}  (t = {res.get('time')}, cells {res.get('nCells')})")
    if res.get("error"):
        print("   ERROR:", res["error"])
    for m in res.get("metrics", []):
        v = m.get("value")
        vs = f"{v:.6g}" if isinstance(v, (int, float)) else str(v)
        if m["verdict"] == "info":
            print(f"     info  {m['label']}: {vs}  {m.get('note') or ''}")
        else:
            e = m.get("err")
            es = f"{e:.4g}" if isinstance(e, (int, float)) else "-"
            print(f"     {m['verdict']:<5} {m['label']}: {vs} (ref {m.get('ref')}) {m.get('errLabel')} = {es}  "
                  f"[{m.get('tolText')}]  {m.get('note') or ''}")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    keep = "--keep" in sys.argv
    offline_checks()
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    created = []
    failures = []
    try:
        for _ in range(150):
            try:
                call("GET", "env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        ext = call("GET", "ext")
        assert "ext_validation" in ext["loaded"], ext.get("errors", {}).get("ext_validation")
        lst = call("GET", "validation/list")
        ids = [c["id"] for c in lst["cases"]]
        assert set(REQUIRED) <= set(ids) and {"cylinder", "bfs"} <= set(ids), ids
        for c in lst["cases"]:
            assert c["citation"] and c["checks"] and c["mesh"] and c["runtime"] and c["tolerance"], c["id"]
        todo = ids if "--all" in sys.argv else (args or REQUIRED)
        for cid in todo:
            print(f"== {cid}")
            r = call("POST", "validation/create", {"id": cid, "run": True})
            case = r["path"]
            created.append(case)
            assert os.path.isfile(os.path.join(case, ".myfoam", "validation.json"))
            j, dt = wait_job(r["job"], TIMEOUT.get(cid, 900))
            print(f"   job {j['status']} in {dt:.0f} s: " + ", ".join(f"{s['name']}={s['status']}" for s in j["steps"]))
            st = call("GET", "validation/status", params={"case": case})
            res = st["result"] or {}
            show(res)
            if cid in REQUIRED:
                if j["status"] != "done":
                    failures.append(f"{cid}: iş {j['status']}")
                elif res.get("verdict") != "pass":
                    failures.append(f"{cid}: sonuç {res.get('verdict')} {res.get('error') or ''}")
        # re-evaluate and re-run on the cheapest case
        if "poiseuille" in todo and not failures:
            case = next(c for c in created if "poiseuille" in os.path.basename(c))
            ev = call("POST", "validation/evaluate", {"case": case})
            assert ev["verdict"] == "pass", ev
            lst = call("GET", "validation/list")
            inst = lst["instances"].get("poiseuille") or []
            assert any(os.path.normcase(i["path"]) == os.path.normcase(case) and i["verdict"] == "pass" for i in inst), inst
            rr = call("POST", "validation/run", {"case": case})
            assert rr["steps"][0]["fn"] == "clean", rr["steps"]
            j, dt = wait_job(rr["job"], 900)
            assert j["status"] == "done", j
            st = call("GET", "validation/status", params={"case": case})
            assert st["result"]["verdict"] == "pass" and st["result"]["evaluatedAt"] > ev["evaluatedAt"]
            print(f"re-evaluate + re-run ok ({dt:.0f} s)")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()
        if not keep:
            for c in created:
                shutil.rmtree(c, ignore_errors=True)
    if failures:
        print("FAILED:\n  " + "\n  ".join(failures))
        sys.exit(1)
    print("validation ok")


if __name__ == "__main__":
    main()
