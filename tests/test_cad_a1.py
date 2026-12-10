"""CAD / Geometri additions (agent A1): version history, multi-file export, surface backup + restore, node feature/bench tests.

Runs through the HTTP API like test_cad_yplus.py (native Windows and WSL).
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("MYFOAM_APP_ROOT") or os.path.dirname(HERE)
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8798)
BASE = f"http://127.0.0.1:{PORT}"


def req(method, path, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=180) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:2000]}")


def q(s):
    return urllib.parse.quote(s, safe="")


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ok:", msg)


def tiny_stl(name="a", s=1.0):
    v = [(0, 0, 0), (s, 0, 0), (0, s, 0), (0, 0, s)]
    tris = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    out = [f"solid {name}"]
    for t in tris:
        out.append("facet normal 0 0 0\nouter loop\n" + "".join("vertex %g %g %g\n" % v[i] for i in t) + "endloop\nendfacet")
    out.append(f"endsolid {name}")
    return "\n".join(out) + "\n"


def main():
    srv = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(ROOT, "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    case = None
    try:
        for _ in range(150):
            try:
                req("GET", "/api/env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        r = req("POST", "/api/cases/create", {"name": "cadA1Test", "mode": "template", "solver": "simpleFoam", "simType": "RAS", "model": "kOmegaSST",
                                               "box": {"min": [0, 0, 0], "max": [1, 0.1, 0.01], "cells": [4, 2, 1]}})
        case = r["path"]
        model = {"version": 1, "name": "m", "seq": 1, "nodes": [{"id": "n1", "kind": "box", "name": "kutu1", "params": {"size": [1, 1, 1]},
                                                                 "tf": {"t": [0, 0, 0], "r": [0, 0, 0], "s": [1, 1, 1]}, "split": False, "regions": {}, "hidden": False}]}
        # --- version history: first save creates a version, a second one within 5 min does not, a save point always does
        req("POST", "/api/cad/save", {"case": case, "name": "m", "model": model})
        h = req("GET", f"/api/cad/history?case={q(case)}&name=m")["versions"]
        check(len(h) == 1, f"ilk kayıt bir sürüm üretti ({len(h)})")
        model["nodes"][0]["params"]["size"] = [2, 1, 1]
        req("POST", "/api/cad/save", {"case": case, "name": "m", "model": model})
        check(len(req("GET", f"/api/cad/history?case={q(case)}&name=m")["versions"]) == 1, "5 dakika içinde otomatik sürüm yok (kısıtlama)")
        time.sleep(0.01)
        req("POST", "/api/cad/save", {"case": case, "name": "m", "model": model, "checkpoint": True, "label": "iki metre"})
        h = req("GET", f"/api/cad/history?case={q(case)}&name=m")["versions"]
        check(len(h) == 2 and h[0]["checkpoint"] and h[0]["label"] == "iki metre", f"kaydet noktası etiketli sürüm ({h[0]})")
        old = req("GET", f"/api/cad/history_model?case={q(case)}&name=m&id={q(h[1]['id'])}")["model"]
        check(old["nodes"][0]["params"]["size"] == [1, 1, 1], "eski sürümün içeriği geri okunabiliyor")
        for i in range(14):
            req("POST", "/api/cad/save", {"case": case, "name": "m", "model": model, "checkpoint": True, "label": f"n{i}"})
            time.sleep(0.003)
        h = req("GET", f"/api/cad/history?case={q(case)}&name=m")["versions"]
        check(len(h) == 10, f"sürüm sayısı 10 ile sınırlı ({len(h)})")
        check("m" in [x["name"] for x in req("GET", f"/api/cad/list?case={q(case)}")["models"]], "cad/list .history klasörünü model saymıyor")

        # --- multi-file export
        r = req("POST", "/api/cad/export_parts", {"case": case, "name": "m", "model": model,
                                                   "parts": [{"file": "govde_a", "stl": tiny_stl("a")}, {"file": "tunel_b", "stl": tiny_stl("b", 2)}]})
        check([x["file"] for x in r["files"]] == ["govde_a.stl", "tunel_b.stl"] and all(x["info"]["closed"] for x in r["files"]), "export_parts iki kapalı STL yazdı")
        try:
            req("POST", "/api/cad/export_parts", {"case": case, "parts": [{"file": "x", "stl": "bos"}]})
            check(False, "geçersiz STL reddedilmeli")
        except RuntimeError as e:
            check("400" in str(e), "geçersiz STL 400")

        # --- surface backup + restore through the generic history API
        p = "constant/triSurface/govde_a.stl"
        check(req("POST", "/api/surface/backup", {"case": case, "path": p})["ok"], "surface/backup yedek aldı")
        try:
            req("POST", "/api/surface/backup", {"case": case, "path": "system/controlDict"})
            check(False, "triSurface dışı yedek reddedilmeli")
        except RuntimeError as e:
            check("400" in str(e), "triSurface dışı yol 400")
        b0 = req("GET", f"/api/surface/info?case={q(case)}&path={q(p)}")["bounds"]
        job = req("POST", "/api/run", {"case": case, "steps": [{"app": "surfaceTransformPoints", "args": ["-scale", "(0.5 0.5 0.5)", p, p]}]})
        for _ in range(100):
            j = req("GET", f"/api/job?id={job['id']}")
            if j["status"] not in ("running", "queued"):
                break
            time.sleep(0.3)
        b1 = req("GET", f"/api/surface/info?case={q(case)}&path={q(p)}")["bounds"]
        check(abs(b1[1][0] - 0.5 * b0[1][0]) < 1e-6, f"ölçekleme uygulandı ({b0[1][0]} → {b1[1][0]})")
        vs = req("GET", f"/api/history?case={q(case)}&path={q(p)}")["versions"]
        check(len(vs) >= 1, "geri alınacak yedek listede")
        req("POST", "/api/history/restore", {"case": case, "path": p, "id": vs[0]["id"]})
        b2 = req("GET", f"/api/surface/info?case={q(case)}&path={q(p)}")["bounds"]
        check(abs(b2[1][0] - b0[1][0]) < 1e-6, "yedekten geri yüklendi (özgün boyut)")

        # --- node tests
        node = shutil.which("node")
        if node:
            for f, args in (("test_kernel.mjs", []), ("test_features.mjs", []), ("test_partition.mjs", []), ("bench_kernel.mjs", []), ("fuzz_kernel.mjs", ["300", "7"])):
                pr = subprocess.run([node, os.path.join(HERE, "cad", f)] + args, capture_output=True, text=True, encoding="utf-8")
                print("   " + (pr.stdout.strip().splitlines() or [""])[-1])
                check(pr.returncode == 0, f"node {f}")
        else:
            print("  (node yok: CAD node testleri atlandı)")
        print("TÜM A1 TESTLERİ GEÇTİ")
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
