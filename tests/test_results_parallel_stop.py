"""Parallel write-and-stop: reconstruct still runs; resume never wipes newer processor* times; leftover stopAt fix;
log rotation on resume; persisted job file; second job refused."""
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _resultsutil import req, start_server, stop_server, wait_job, wait_time, pitz_case, times  # noqa: E402


def first_time(log):
    with open(log, errors="replace") as f:
        for ln in f:
            m = re.match(r"Time = ([0-9.eE+-]+)\s*$", ln)
            if m:
                return float(m.group(1))


def main():
    srv = start_server()
    try:
        # --- A: write-stop of a parallel run still reconstructs
        c = pitz_case("t_a4_pstop", residual_control=False)
        steps = [{"app": "decomposePar", "args": ["-force"], "np": 2}, {"app": "simpleFoam", "parallel": True, "np": 2},
                 {"app": "reconstructPar", "args": ["-latestTime"]}]
        j = req("POST", "/api/run", {"case": c, "steps": steps, "meshReport": False})
        wait_time(j["id"], 12)
        assert req("POST", "/api/jobs/stop", {"id": j["id"], "mode": "write"})["ok"]
        j = wait_job(j["id"], 120)
        st = [s["status"] for s in j["steps"]]
        print("A steps:", st)
        assert j["status"] == "stopped" and st[2] == "done", st
        assert times(c)[-1] > 0, times(c)
        assert "writeNow" not in open(os.path.join(c, "system", "controlDict")).read()
        assert os.path.isfile(os.path.join(c, "logs", ".job.json"))

        # --- B: results only in processor*, then resume must not wipe them
        c2 = pitz_case("t_a4_pres", residual_control=False)
        j = req("POST", "/api/run", {"case": c2, "meshReport": False, "steps": steps[:2]})
        wait_time(j["id"], 12)
        req("POST", "/api/jobs/stop", {"id": j["id"], "mode": "write"})
        j = wait_job(j["id"], 120)
        assert times(c2) == [0.0], times(c2)
        pt = max(float(d) for d in os.listdir(os.path.join(c2, "processor0")) if d.replace(".", "", 1).isdigit())
        sm = req("GET", "/api/case?case=" + c2)
        assert pt > 0 and str(int(pt)) in sm["processorTimes"], (pt, sm["processorTimes"])
        req("POST", "/api/dict/ops", {"case": c2, "path": "system/controlDict", "ops": [
            {"op": "set", "path": ["startFrom"], "value": "latestTime"}, {"op": "set", "path": ["endTime"], "value": str(int(pt) + 4)},
            # writeInterval 1: with 2, an odd stop time pt makes pt + 4 a non-write step (steady runs never write a
            # final time that is not a multiple of writeInterval), so the test depended on when the stop landed
            {"op": "set", "path": ["writeInterval"], "value": "1"}]})
        j = req("POST", "/api/run", {"case": c2, "meshReport": False, "steps": [
            {"app": "decomposePar", "args": ["-force"], "np": 2, "smart": True}, {"app": "simpleFoam", "parallel": True, "np": 2},
            {"app": "reconstructPar", "args": ["-latestTime"]}]})
        j = wait_job(j["id"], 180)
        st = [s["status"] for s in j["steps"]]
        ft = first_time(os.path.join(c2, "logs", "log.simpleFoam"))
        print("B steps:", st, "resumed from t =", ft, "processor time was", pt)
        assert st[0] == "skipped" and j["status"] == "done", (st, j.get("error"))
        assert ft > pt
        assert times(c2)[-1] == pt + 4, times(c2)
        assert os.path.isfile(os.path.join(c2, "logs", "log.simpleFoam.1")), "previous solver log not rotated"

        # --- C: leftover stopAt writeNow from a crashed server is repaired on submit
        req("POST", "/api/dict/ops", {"case": c2, "path": "system/controlDict", "ops": [{"op": "set", "path": ["stopAt"], "value": "writeNow"}]})
        j = req("POST", "/api/run", {"case": c2, "meshReport": False, "steps": [{"app": "checkMesh"}]})
        wait_job(j["id"], 60)
        assert "writeNow" not in open(os.path.join(c2, "system", "controlDict")).read()

        # --- D: a second job in the same case is refused whatever the path spelling
        req("POST", "/api/dict/ops", {"case": c2, "path": "system/controlDict", "ops": [
            {"op": "set", "path": ["endTime"], "value": "3000"}, {"op": "set", "path": ["startFrom"], "value": "startTime"}]})
        j = req("POST", "/api/run", {"case": c2, "meshReport": False, "steps": [{"app": "simpleFoam"}]})
        try:
            req("POST", "/api/run", {"case": c2.replace("\\", "/"), "meshReport": False, "steps": [{"app": "checkMesh"}]})
            raise AssertionError("second job accepted")
        except RuntimeError as e:
            assert "409" in str(e) and "zaten çalışan" in str(e), e
        assert req("GET", "/api/jobs?case=" + c2.replace("\\", "/"))["jobs"], "list with other slash style is empty"
        req("POST", "/api/jobs/stop", {"id": j["id"], "mode": "kill"})
        wait_job(j["id"], 60)
        print("PARALLEL STOP TEST OK")
    finally:
        stop_server(srv)
        for n in ("t_a4_pstop", "t_a4_pres"):
            shutil.rmtree(os.path.join(os.path.expanduser("~/myFoam/cases"), n), ignore_errors=True)


if __name__ == "__main__":
    main()
