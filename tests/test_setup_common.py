"""Shared helpers for tests/test_setup_*.py (HTTP client against a private server instance, channel case builder)."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("MYFOAM_APP_ROOT") or os.path.dirname(HERE)
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8797)
BASE = f"http://127.0.0.1:{PORT}"
CHANNEL = {"min": [0, 0, 0], "max": [2, 0.5, 0.05], "cells": [40, 10, 1],
           "patches": {"xmin": ["inlet", "patch"], "xmax": ["outlet", "patch"], "ymin": ["walls", "wall"], "ymax": ["walls", "wall"],
                       "zmin": ["frontAndBack", "empty"], "zmax": ["frontAndBack", "empty"]}}


def req(method, path, body=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        if raw:
            return {"_err": e.code, "body": e.read().decode()[:500]}
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:800]}")


def q(s):
    return urllib.parse.quote(s, safe="")


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ok:", msg)


class Server:
    def __enter__(self):
        self.p = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(ROOT, "server", "app.py"), "--port", str(PORT)],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        for _ in range(200):
            try:
                req("GET", "/api/env")
                return self
            except Exception:  # noqa
                time.sleep(0.2)
        raise RuntimeError("server did not start")

    def __exit__(self, *a):
        self.p.terminate()
        try:
            self.p.wait(10)
        except Exception:  # noqa
            self.p.kill()


def wait_job(jid, timeout=240):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = req("GET", f"/api/job?id={jid}")
        if j["status"] not in ("running", "queued"):
            return j
        time.sleep(0.4)
    req("POST", "/api/jobs/stop", {"id": jid})
    raise RuntimeError("job timeout")


def make_case(name, solver, sim="RAS", model="kOmegaSST", box=None, roles=None, params=None, **kw):
    r = req("POST", "/api/cases/create", dict({"name": name, "mode": "template", "solver": solver, "simType": sim, "model": model,
                                              "box": box or CHANNEL}, **kw))
    c = r["path"]
    j = wait_job(req("POST", "/api/run", {"case": c, "steps": [{"app": "blockMesh"}], "meshReport": False})["id"])
    assert j["status"] == "done", j
    req("POST", "/api/template/roles", {"case": c, "roles": roles or {}, "params": params or {}})
    return c


def ops(c, path, o):
    return req("POST", "/api/dict/ops", {"case": c, "path": path, "ops": o})


def clean_times(c):
    for d in os.listdir(c):
        if re.fullmatch(r"[0-9.e+-]+", d) and d != "0":
            shutil.rmtree(os.path.join(c, d), ignore_errors=True)


def short_run(c, solver, steady, n=10):
    """Run a few iterations / 0.02 s from scratch; returns the finished job."""
    clean_times(c)
    o = [{"op": "set", "path": ["startFrom"], "value": "startTime"}]
    if steady:
        o += [{"op": "set", "path": ["endTime"], "value": str(n)}, {"op": "set", "path": ["writeInterval"], "value": str(n)}]
    else:
        o += [{"op": "set", "path": ["endTime"], "value": "0.02"}, {"op": "set", "path": ["writeInterval"], "value": "0.01"}]
    ops(c, "system/controlDict", o)
    return wait_job(req("POST", "/api/run", {"case": c, "steps": [{"app": solver}], "meshReport": False})["id"])


def read(c, rel):
    with open(os.path.join(c, rel), encoding="utf-8", errors="replace") as f:
        return f.read()


def block(text, patch):
    m = re.search(r"\b" + re.escape(patch) + r"\s*\{([^}]*)\}", text)
    return " ".join(m.group(1).split()) if m else None


def issue_ids(c):
    v = req("POST", "/api/validate", {"case": c})["issues"]
    b = req("POST", "/api/bc/check", {"case": c})["issues"]
    return {i["id"]: i for i in v + b}
