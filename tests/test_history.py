"""Case history (Geçmiş): set-up snapshots through the API. Starts its own server and checks
  1. create / list / diff / file diff of a labelled snapshot after edits (changed, added, removed files)
  2. automatic snapshots before a solver switch and a template regeneration (taken BEFORE the change), debounce, force
  3. restore all (files added since are removed, the current state is saved first) and undo of the restore
  4. single-file restore; snapshots with the mesh (constant/polyMesh) vs set-up-only snapshots
  5. the "snapshot" job step and the automatic snapshot before 0.orig -> 0 (restore0)
  6. pruning of automatic snapshots (pinned and manual ones stay), label update, delete, bad ids, paths outside the case
Run natively:  powershell -File tools\\test-native.ps1 -Sandbox <dir> -Port 8686 tests\\test_history.py
"""
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("MYFOAM_TEST_PORT") or 8686)
BASE = f"http://127.0.0.1:{PORT}/api/"
DEBOUNCE = 1.5          # server started with a short automatic-snapshot debounce (default 60 s)


class HttpError(RuntimeError):
    def __init__(self, code, text):
        super().__init__(f"{code}: {text}")
        self.code = code


def call(method, path, body=None, params=None, raw=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    ctype = "text/plain; charset=utf-8" if raw is not None else "application/json"
    r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": ctype})
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise HttpError(e.code, e.read().decode()[:2000]) from None


def expect_error(code, fn, *a, **kw):
    try:
        fn(*a, **kw)
    except HttpError as e:
        assert e.code == code, f"expected HTTP {code}, got {e.code}: {e}"
        return
    raise AssertionError(f"expected HTTP {code}")


def run(case, steps, title):
    j = call("POST", "run", {"case": case, "steps": steps, "title": title, "validate": False})
    while j["status"] in ("running", "queued"):
        time.sleep(0.5)
        j = call("GET", "job", params={"id": j["id"]})
    assert j["status"] == "done", f"{title}: {j['status']} {[s for s in j['steps'] if s['status'] != 'done']}"
    return j


def snaps(case):
    return call("GET", "snapshots", params={"case": case})["snapshots"]


def text(case, rel):
    return call("GET", "file", params={"case": case, "path": rel})["text"]


def exists(case, rel):
    return os.path.isfile(os.path.join(case, *rel.split("/")))


def main():
    env = dict(os.environ, MYFOAM_SNAPSHOT_DEBOUNCE=str(DEBOUNCE))
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "server", "app.py"), "--port", str(PORT)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    case = None
    try:
        for _ in range(150):
            try:
                call("GET", "env")
                break
            except Exception:  # noqa
                time.sleep(0.2)
        ext = call("GET", "ext")
        assert "ext_history" in ext["loaded"], ext
        r = call("POST", "cases/create", {"name": "test_history", "mode": "template", "solver": "simpleFoam", "simType": "RAS",
                                          "model": "kOmegaSST", "box": {"min": [0, 0, 0], "max": [1, 0.2, 0.1], "cells": [10, 4, 1]}})
        case = r["path"]
        assert snaps(case) == [], "a new case has no snapshots"

        # ---- 1. labelled snapshot, edits, diff
        s0 = call("POST", "snapshots/create", {"case": case, "label": "Başlangıç kurulumu"})["snapshot"]
        assert s0["label"] == "Başlangıç kurulumu" and not s0["auto"] and s0["nFiles"] >= 8, s0
        assert s0.get("app") == "simpleFoam", s0
        man = call("GET", "snapshots/diff", params={"case": case, "a": s0["id"]})
        assert man["files"] == [] and man["counts"]["same"] == s0["nFiles"], man
        call("POST", "dict/ops", {"case": case, "path": "system/controlDict", "ops": [{"op": "set", "path": ["endTime"], "value": "123"}]})
        call("POST", "file/delete", {"case": case, "path": "0/nut"})
        call("PUT", "file", params={"case": case, "path": "system/extraDict"}, raw=b"// test\na 1;\n")
        lst = snaps(case)
        assert lst[0]["id"] == s0["id"] and lst[0]["diffCurrent"] == {"added": 1, "removed": 1, "changed": 1}, lst[0]
        d = call("GET", "snapshots/diff", params={"case": case, "a": s0["id"], "b": "current"})
        st = {f["path"]: f["status"] for f in d["files"]}
        assert st == {"system/controlDict": "changed", "0/nut": "removed", "system/extraDict": "added"}, st
        fdf = call("GET", "snapshots/filediff", params={"case": case, "a": s0["id"], "b": "current", "path": "system/controlDict"})
        assert fdf["status"] == "changed" and "+endTime" in fdf["diff"].replace(" ", "") and "123" in fdf["diff"], fdf
        print("create / list / diff ok")

        # ---- 2. automatic snapshots before risky operations
        time.sleep(DEBOUNCE + 0.2)
        n0 = len(snaps(case))
        call("POST", "template/solver", {"case": case, "solver": "pimpleFoam", "simType": "RAS", "model": "kOmegaSST"})
        lst = snaps(case)
        assert len(lst) == n0 + 1 and lst[0]["auto"] and "simpleFoam → pimpleFoam" in lst[0]["label"], lst[0]
        sw = lst[0]
        assert sw.get("app") == "simpleFoam", "the automatic snapshot must be taken before the switch"
        fdf = call("GET", "snapshots/filediff", params={"case": case, "a": sw["id"], "b": "current", "path": "system/controlDict"})
        assert "-application" in fdf["diff"].replace(" ", "") and "pimpleFoam" in fdf["diff"], fdf["diff"][:800]
        call("POST", "template/solver", {"case": case, "solver": "simpleFoam", "simType": "RAS", "model": "kOmegaSST"})
        assert len(snaps(case)) == n0 + 1, "second switch inside the debounce interval must not take another snapshot"
        a1 = call("POST", "snapshots/auto", {"case": case, "reason": "x"})["snapshot"]
        assert a1 is None, "debounced"
        a2 = call("POST", "snapshots/auto", {"case": case, "reason": "zorla", "force": True})["snapshot"]
        assert a2 and a2["auto"] and a2["label"] == "zorla", a2
        assert a2.get("linked", 0) > 0, "unchanged files are hard links to the previous snapshot"
        time.sleep(DEBOUNCE + 0.2)
        call("POST", "template/case", {"case": case, "solver": "simpleFoam", "simType": "RAS", "model": "kOmegaSST"})
        assert snaps(case)[0]["label"] == "Şablon yenileme öncesi", snaps(case)[0]
        print("automatic snapshots (solver switch, template, debounce, force) ok")

        # ---- 3. restore all + undo  (the template regeneration above rewrote controlDict: edit again)
        call("POST", "dict/ops", {"case": case, "path": "system/controlDict", "ops": [{"op": "set", "path": ["endTime"], "value": "123"}]})
        call("POST", "file/delete", {"case": case, "path": "0/nut"})
        before = text(case, "system/controlDict")
        res = call("POST", "snapshots/restore", {"case": case, "id": s0["id"]})
        assert "system/controlDict" in res["restored"] and "0/nut" in res["restored"], res
        assert "system/extraDict" in res["removed"] and res["pre"], res
        assert not exists(case, "system/extraDict") and exists(case, "0/nut")
        assert "123" not in text(case, "system/controlDict")
        lst = snaps(case)
        assert lst[0]["id"] == res["pre"] and lst[0]["auto"] and lst[0]["label"].startswith("Geri yükleme öncesi"), lst[0]
        assert next(x for x in lst if x["id"] == s0["id"])["diffCurrent"] == {"added": 0, "removed": 0, "changed": 0}
        again = call("POST", "snapshots/restore", {"case": case, "id": s0["id"]})
        assert not again["restored"] and not again["removed"] and again["pre"] is None, "nothing to do: no extra snapshot"
        undo = call("POST", "snapshots/restore", {"case": case, "id": res["pre"]})
        assert text(case, "system/controlDict") == before and exists(case, "system/extraDict"), "undo of the restore"
        assert undo["pre"], undo
        u = snaps(case)[0]
        assert u["id"] == undo["pre"] and u["label"] == "Geri alma öncesi — Başlangıç kurulumu", u["label"]
        print("restore all + undo ok")

        # ---- 4. single file; mesh snapshots
        one = call("POST", "snapshots/restore", {"case": case, "id": s0["id"], "paths": ["system/controlDict"]})
        assert one["restored"] == ["system/controlDict"] and one["removed"] == [], one
        assert exists(case, "system/extraDict"), "other files untouched"
        one = call("POST", "snapshots/restore", {"case": case, "id": s0["id"], "paths": ["system/extraDict"]})
        assert one["removed"] == ["system/extraDict"] and not exists(case, "system/extraDict"), one
        run(case, [{"app": "blockMesh"}], "blockMesh")
        sm = call("POST", "snapshots/create", {"case": case, "label": "mesh ile", "includeMesh": True})["snapshot"]
        ss = call("POST", "snapshots/create", {"case": case, "label": "mesh olmadan"})["snapshot"]
        assert sm["includeMesh"] and sm["nFiles"] > ss["nFiles"] and sm.get("nCells") == 40, (sm, ss)
        btxt = text(case, "constant/polyMesh/boundary")
        call("PUT", "file", params={"case": case, "path": "constant/polyMesh/boundary"}, raw=(btxt + "\n// degisti\n").encode())
        dm = call("GET", "snapshots/diff", params={"case": case, "a": sm["id"]})
        ds = call("GET", "snapshots/diff", params={"case": case, "a": ss["id"]})
        assert [f["path"] for f in dm["files"]] == ["constant/polyMesh/boundary"], dm["files"]
        assert ds["files"] == [], "a set-up-only snapshot ignores the mesh"
        x = call("GET", "snapshots/diff", params={"case": case, "a": ss["id"], "b": sm["id"]})
        assert x["files"] == [], "snapshot vs snapshot with/without mesh compares the set-up only"
        rm = call("POST", "snapshots/restore", {"case": case, "id": sm["id"], "paths": ["constant/polyMesh/boundary"]})
        assert rm["restored"] == ["constant/polyMesh/boundary"] and rm["meshTouched"], rm
        assert "degisti" not in text(case, "constant/polyMesh/boundary")
        print("single-file restore + mesh snapshots ok")

        # ---- 5. job step + restore0 hook
        run(case, [{"fn": "snapshot", "reason": "İş adımı testi"}], "snapshot step")
        assert snaps(case)[0]["label"] == "İş adımı testi", snaps(case)[0]
        call("POST", "file/copy", {"case": case, "path": "0", "to": "0.orig"})
        call("POST", "dict/ops", {"case": case, "path": "0/U", "ops": [{"op": "set", "path": ["internalField"], "value": "uniform (7 0 0)"}]})
        time.sleep(DEBOUNCE + 0.2)
        run(case, [{"fn": "restore0"}], "restore0")
        s_r0 = snaps(case)[0]
        assert s_r0["label"] == "0.orig → 0 kopyalama öncesi", s_r0
        fdf = call("GET", "snapshots/filediff", params={"case": case, "a": s_r0["id"], "b": "current", "path": "0/U"})
        assert "(7 0 0)" in fdf["diff"], "the snapshot keeps the edited 0/U that restore0 overwrote"
        print("job step + restore0 snapshot ok")

        # ---- 6. prune, pin, update, delete, errors
        pin = call("POST", "snapshots/update", {"case": case, "id": s_r0["id"], "pinned": True, "label": "sabit"})["snapshot"]
        assert pin["pinned"] and pin["label"] == "sabit"
        for i in range(24):
            call("POST", "snapshots/auto", {"case": case, "reason": f"sel {i}", "force": True})
        lst = snaps(case)
        autos = [x for x in lst if x["auto"] and not x["pinned"]]
        keep = call("GET", "snapshots", params={"case": case})["keepAuto"]
        assert len(autos) == keep, (len(autos), keep)
        ids = {x["id"] for x in lst}
        assert s_r0["id"] in ids and s0["id"] in ids and sm["id"] in ids, "pinned and manual snapshots are never pruned"
        assert autos[0]["label"] == "sel 23"
        pr = call("POST", "snapshots/prune", {"case": case, "keep": 5})
        assert len(pr["removed"]) == keep - 5
        call("POST", "snapshots/delete", {"case": case, "id": s0["id"]})
        assert s0["id"] not in {x["id"] for x in snaps(case)}
        expect_error(404, call, "GET", "snapshots/diff", params={"case": case, "a": s0["id"]})
        expect_error(400, call, "GET", "snapshots/diff", params={"case": case, "a": "../../etc"})
        expect_error(400, call, "POST", "snapshots/restore", {"case": case, "id": "nope"})
        outside = os.path.join(os.path.dirname(case), "outside_history_test.txt")
        with open(outside, "w") as f:
            f.write("keep me")
        try:
            expect_error(403, call, "POST", "snapshots/restore", {"case": case, "id": sm["id"], "paths": ["../outside_history_test.txt"]})
            assert os.path.isfile(outside), "a path outside the case is never touched"
        finally:
            os.remove(outside)
        expect_error(404, call, "GET", "snapshots/filediff", params={"case": case, "a": sm["id"], "path": "../../x"})
        on_disk = os.path.join(case, ".myfoam", "snapshots")
        assert len([n for n in os.listdir(on_disk) if not n.startswith(".")]) == len(snaps(case)), "no stray folders"
        print("prune / pin / update / delete / errors ok")
        print("ALL OK")
    finally:
        if case:
            try:
                call("POST", "cases/delete", {"case": case})
            except Exception:  # noqa
                pass
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:  # noqa
            srv.kill()


if __name__ == "__main__":
    main()
