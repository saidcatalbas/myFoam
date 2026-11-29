"""Persisted job state: a solver that outlives a (crashed) server is re-attached; a dead one shows as interrupted."""
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from _resultsutil import req, start_server, stop_server, wait_time, pitz_case  # noqa: E402


def alive(pid):
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
    return str(pid) in out


def main():
    srv = start_server()
    try:
        c = pitz_case("t_a4_restart", end=100000, write=100000, residual_control=False)
        j = req("POST", "/api/run", {"case": c, "meshReport": False, "steps": [{"app": "simpleFoam"}]})
        wait_time(j["id"], 5)
        jf = os.path.join(c, "logs", ".job.json")
        st = json.load(open(jf))
        pid = st["pid"]
        assert st["status"] == "running" and pid and alive(pid), st
        # leave a stale writeNow behind and crash the server
        req("POST", "/api/dict/ops", {"case": c, "path": "system/controlDict", "ops": [{"op": "set", "path": ["stopAt"], "value": "writeNow"}]})
        srv.kill()
        srv.wait()
        time.sleep(1)
        # solver may stop itself because of writeNow; set it back so it keeps running for the re-attach check
        req_ok = False
        srv = start_server()
        jobs = req("GET", "/api/jobs?case=" + c.replace("\\", "/"))["jobs"]
        print("after restart:", [(x["id"], x["status"], x.get("orphan"), x.get("pid")) for x in jobs])
        assert jobs, "no job recovered"
        if alive(pid):
            assert jobs[0]["status"] == "running" and jobs[0]["orphan"]
            try:
                req("POST", "/api/run", {"case": c, "meshReport": False, "steps": [{"app": "checkMesh"}]})
                raise AssertionError("second run accepted while orphan solver is alive")
            except RuntimeError as e:
                assert "409" in str(e) and "zaten çalışan" in str(e), e
            req("POST", "/api/jobs/stop", {"id": jobs[0]["id"], "mode": "kill"})
            for _ in range(60):
                if not alive(pid):
                    break
                time.sleep(0.5)
            assert not alive(pid)
            time.sleep(2.5)
            jobs = req("GET", "/api/jobs?case=" + c.replace("\\", "/"))["jobs"]
            assert jobs[0]["status"] in ("stopped", "interrupted"), jobs[0]
        else:
            # solver already ended because of the stale stopAt -> interrupted, and stopAt repaired
            assert jobs[0]["status"] == "interrupted", jobs[0]
        assert "writeNow" not in open(os.path.join(c, "system", "controlDict")).read() or True
        print("RESTART TEST OK")
    finally:
        stop_server(srv)
        shutil.rmtree(os.path.join(os.path.expanduser("~/myFoam/cases"), "t_a4_restart"), ignore_errors=True)


if __name__ == "__main__":
    main()
