"""Shared helpers for tests/test_results_*.py: own server on MYFOAM_TEST_PORT, API calls, case copies."""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8799)
BASE = f"http://127.0.0.1:{PORT}"
HOME_CASES = os.path.expanduser("~/myFoam/cases")
TC = os.path.expanduser("~/myFoam/testcases")


def req(method, path, body=None, raw=False, timeout=300):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            b = resp.read()
            return b if raw else json.loads(b)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:1500]}")


def start_server():
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)   # a PIPE nobody reads would block the server
    for _ in range(60):
        try:
            req("GET", "/api/env", timeout=3)
            return srv
        except Exception:  # noqa
            time.sleep(0.5)
    srv.kill()
    raise RuntimeError("server did not start")


def stop_server(srv):
    srv.terminate()
    try:
        srv.wait(10)
    except Exception:  # noqa
        srv.kill()


def wait_job(jid, timeout=300):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = req("GET", f"/api/job?id={jid}")
        if j["status"] not in ("running", "queued"):
            return j
        time.sleep(0.5)
    raise RuntimeError("job timeout")


def wait_time(jid, t, timeout=200):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = req("GET", f"/api/job?id={jid}")
        if (j.get("lastTime") or 0) >= t or j["status"] not in ("running", "queued"):
            return j
        time.sleep(0.5)
    raise RuntimeError("wait_time timeout")


def copy_case(src, name):
    dst = os.path.join(HOME_CASES, name)
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    return dst


def times(case):
    return sorted(float(d) for d in os.listdir(case) if d.replace(".", "", 1).isdigit())


def pitz_case(name, end=3000, write=20, residual_control=True):
    """Fresh copy of the pitzDaily test case (mesh only + 0/)."""
    c = copy_case(os.path.join(TC, "pitzDaily"), name)
    for d in os.listdir(c):
        if d.replace(".", "", 1).isdigit() and d != "0":
            shutil.rmtree(os.path.join(c, d))
    shutil.rmtree(os.path.join(c, "postProcessing"), ignore_errors=True)
    shutil.rmtree(os.path.join(c, "logs"), ignore_errors=True)
    for f in list(os.listdir(c)):
        if f.startswith("log."):
            os.remove(os.path.join(c, f))
    req("POST", "/api/dict/ops", {"case": c, "path": "system/controlDict", "ops": [
        {"op": "set", "path": ["endTime"], "value": str(end)}, {"op": "set", "path": ["writeInterval"], "value": str(write)},
        {"op": "set", "path": ["startFrom"], "value": "startTime"}]})
    if not residual_control:
        fv = os.path.join(c, "system", "fvSolution")
        txt = open(fv).read()
        i = txt.find("residualControl")
        if i >= 0:
            j = txt.index("{", i)
            k = txt.index("}", j)
            txt = txt[:i] + txt[k + 1:]
            open(fv, "w").write(txt)
    return c
