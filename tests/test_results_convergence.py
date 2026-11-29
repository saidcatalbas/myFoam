"""Convergence summary (api_job.convergence), log monitor cache/merge, log naming for -postProcess steps."""
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from _resultsutil import req, start_server, stop_server, wait_job, pitz_case  # noqa: E402


def main():
    srv = start_server()
    try:
        # --- converging steady run (pitzDaily has residualControl p 1e-2, U 1e-3, k/eps 1e-3)
        c = pitz_case("t_a4_conv", end=1000, write=1000)
        j = req("POST", "/api/run", {"case": c, "meshReport": False, "steps": [{"app": "simpleFoam"}]})
        j = wait_job(j["id"], 200)
        d = req("GET", "/api/job?id=" + j["id"])
        cv = d["convergence"]
        print("converged:", cv["verdict"], cv["iterations"], cv["text"])
        assert cv["verdict"] == "converged" and cv["converged"] and 200 < cv["iterations"] < 400, cv
        tg = {f["field"]: f["target"] for f in cv["fields"]}
        assert tg["p"] == 0.01 and tg["Ux"] == 0.001 and tg["epsilon"] == 0.001, tg
        assert all(f["decades"] > 1 for f in cv["fields"]), cv["fields"]

        # --- post-processing run of the solver must not overwrite the solver log
        log = os.path.join(c, "logs", "log.simpleFoam")
        size0 = os.path.getsize(log)
        j2 = req("POST", "/api/run", {"case": c, "meshReport": False, "steps": [{"app": "simpleFoam", "args": ["-postProcess", "-func", "yPlus", "-latestTime"]}]})
        wait_job(j2["id"], 100)
        assert os.path.getsize(log) == size0, "solver log was overwritten by -postProcess"
        assert os.path.isfile(os.path.join(c, "logs", "log.simpleFoam.pp-yPlus"))

        # --- cached log monitor: second call is much faster; merged segments after a rerun
        t0 = time.time()
        m1 = req("GET", "/api/log/monitor?case=" + c + "&path=logs/log.simpleFoam")
        t1 = time.time()
        m2 = req("GET", "/api/log/monitor?case=" + c + "&path=logs/log.simpleFoam")
        t2 = time.time()
        print("monitor first %.3fs cached %.3fs" % (t1 - t0, t2 - t1))
        assert m1["nTimes"] == m2["nTimes"] > 200 and m1["nSegments"] == 1
        j3 = req("POST", "/api/run", {"case": c, "meshReport": False, "steps": [{"app": "simpleFoam"}]})
        wait_job(j3["id"], 200)
        m3 = req("GET", "/api/log/monitor?case=" + c + "&path=logs/log.simpleFoam&merge=1")
        assert m3["nSegments"] == 2 and m3["merged"] and m3["nTimes"] == 2 * m1["nTimes"], (m3["nSegments"], m3["nTimes"])
        assert len(m3["timeValues"]) == m3["nTimes"]

        # --- diverging run: solver dies on Windows with no message in the log
        c2 = pitz_case("t_a4_div", end=50, write=50, residual_control=False)
        fv = os.path.join(c2, "system", "fvSolution")
        t = open(fv).read().replace("0.9;", "1.0;")
        open(fv, "w").write(t)
        fs = os.path.join(c2, "system", "fvSchemes")
        t = open(fs).read().replace("bounded Gauss linearUpwind grad(U)", "bounded Gauss linear")
        open(fs, "w").write(t)
        j4 = wait_job(req("POST", "/api/run", {"case": c2, "meshReport": False, "steps": [{"app": "simpleFoam"}]})["id"], 100)
        d4 = req("GET", "/api/job?id=" + j4["id"])
        print("diverging run:", j4["status"], d4["convergence"]["verdict"], d4["convergence"]["text"])
        if j4["status"] == "failed":
            assert d4["convergence"]["verdict"] == "diverged"
            dg = req("POST", "/api/diagnose", {"case": c2, "job": j4["id"]})
            assert any(i["id"] == "divergence" for i in dg["issues"]), dg
        print("CONVERGENCE TEST OK")
    finally:
        stop_server(srv)
        for n in ("t_a4_conv", "t_a4_div"):
            shutil.rmtree(os.path.join(os.path.expanduser("~/myFoam/cases"), n), ignore_errors=True)


if __name__ == "__main__":
    main()
