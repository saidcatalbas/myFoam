"""Performance / correctness of nearest-cell search, large-mesh viz routes and the cached log monitor (1M-cell box)."""
import os
import re
import shutil
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
from _resultsutil import req, start_server, stop_server, wait_job, HOME_CASES  # noqa: E402
import polymesh as pm  # noqa: E402

BM = """FoamFile
{
    version 2.0; format ascii; class dictionary; object blockMeshDict;
}
convertToMeters 1;
vertices ( (0 0 0) (1 0 0) (1 1 0) (0 1 0) (0 0 1) (1 0 1) (1 1 1) (0 1 1) );
blocks ( hex (0 1 2 3 4 5 6 7) (%d %d %d) simpleGrading (1 1 1) );
edges ();
boundary
(
 inlet { type patch; faces ( (0 4 7 3) ); }
 outlet { type patch; faces ( (1 2 6 5) ); }
 walls { type wall; faces ( (0 1 5 4) (3 7 6 2) (0 3 2 1) (4 5 6 7) ); }
);
"""
CD = "FoamFile\n{\n    version 2.0; format ascii; class dictionary; object controlDict;\n}\napplication simpleFoam; startFrom startTime; startTime 0; stopAt endTime; endTime 1; deltaT 1; writeControl timeStep; writeInterval 1;\n"


def timed(path):
    t = time.time()
    r = req("GET", path, raw=True)
    return time.time() - t, r


def main():
    n = int(os.environ.get("MF_PERF_N", "100"))
    srv = start_server()
    c = os.path.join(HOME_CASES, "t_a4_big")
    try:
        shutil.rmtree(c, ignore_errors=True)
        os.makedirs(os.path.join(c, "system"))
        os.makedirs(os.path.join(c, "0"))
        open(os.path.join(c, "system", "blockMeshDict"), "w").write(BM % (n, n, n))
        open(os.path.join(c, "system", "controlDict"), "w").write(CD)
        hdr = "FoamFile\n{\n    version 2.0; format ascii; class dictionary; object %s;\n}\n"
        open(os.path.join(c, "system", "fvSchemes"), "w").write(
            hdr % "fvSchemes" + "ddtSchemes{default steadyState;}\ngradSchemes{default Gauss linear;}\n"
            "divSchemes{default none;}\nlaplacianSchemes{default Gauss linear corrected;}\n"
            "interpolationSchemes{default linear;}\nsnGradSchemes{default corrected;}\n")
        open(os.path.join(c, "system", "fvSolution"), "w").write(hdr % "fvSolution" + "solvers{}\n")
        j = wait_job(req("POST", "/api/run", {"case": c, "meshReport": False, "steps": [
            {"app": "blockMesh"}, {"app": "postProcess", "args": ["-func", "writeCellCentres", "-time", "0"]}]})["id"], 300)
        assert j["status"] == "done", j

        # --- nearest-cell search: exact vs brute force, and fast
        mesh = pm.MeshCache().mesh(c, "0")
        cc = mesh.cell_centres()
        rng = np.random.default_rng(1)
        pts = np.vstack([rng.uniform(-0.2, 1.2, (150, 3)), np.array([[0.5, 0.5, 0.5], [0, 0, 0], [1, 1, 1]])])
        t0 = time.time()
        idx, dist = mesh.nearest_cells(pts)
        t_grid = time.time() - t0
        for k in range(0, len(pts), 7):
            d = ((cc - pts[k]) ** 2).sum(1)
            assert abs(np.sqrt(d.min()) - dist[k]) < 1e-12, (k, np.sqrt(d.min()), dist[k])
        print("nearest_cells %d pts: %.2fs" % (len(pts), t_grid))

        # --- routes (first call includes mesh geometry)
        res = {}
        res["lineplot"], _ = timed(f"/api/lineplot?case={c}&time=0&start=0,0.5,0.5&end=1,0.5,0.5&n=200&fields=C")
        res["lineplot2"], _ = timed(f"/api/lineplot?case={c}&time=0&start=0,0.4,0.5&end=1,0.5,0.5&n=200&fields=C")
        res["clip"], _ = timed(f"/api/viz/slice?case={c}&time=0&field=C&comp=mag&origin=0.5,0.5,0.5&normal=0,0,1&mode=clip")
        res["slice"], _ = timed(f"/api/viz/slice?case={c}&time=0&field=C&comp=mag&origin=0.5,0.5,0.5&normal=0,0,1&mode=slice")
        res["boundary"], _ = timed(f"/api/viz/boundary?case={c}&time=0&field=C&comp=mag&smooth=1")
        res["probe"], _ = timed(f"/api/probe?case={c}&time=0&point=0.3,0.3,0.3&fields=C")
        print({k: round(v, 2) for k, v in res.items()})
        if n >= 100:
            # first call pays mesh load + cell geometry (shared by everything); later calls must be interactive
            assert res["lineplot2"] < 3 and res["clip"] < 4 and res["probe"] < 3 and res["lineplot"] < 60, res
    finally:
        stop_server(srv)
        shutil.rmtree(c, ignore_errors=True)

    # --- log monitor: big log is parsed once, then served from cache
    srv = start_server()
    try:
        c2 = os.path.join(HOME_CASES, "t_a4_biglog")
        shutil.rmtree(c2, ignore_errors=True)
        os.makedirs(os.path.join(c2, "logs"))
        os.makedirs(os.path.join(c2, "system"))
        open(os.path.join(c2, "system", "controlDict"), "w").write(CD)
        blk = []
        for i in range(1, 20001):
            blk.append(f"Time = {i}\n\nsmoothSolver:  Solving for Ux, Initial residual = {1 / i:.4e}, Final residual = 1e-06, No Iterations 2\n"
                       f"GAMG:  Solving for p, Initial residual = {0.5 / i:.4e}, Final residual = 1e-06, No Iterations 4\nExecutionTime = {i} s  ClockTime = {i} s\n\n")
        text = "Starting time loop\n\n" + "".join(blk)
        lp = os.path.join(c2, "logs", "log.simpleFoam")
        open(lp, "w").write(text)
        t1, a = timed(f"/api/log/monitor?case={c2}&path=logs/log.simpleFoam")
        t2, b = timed(f"/api/log/monitor?case={c2}&path=logs/log.simpleFoam")
        # growing log continues from the byte offset
        with open(lp, "a") as f:
            f.write("Time = 20001\n\nsmoothSolver:  Solving for Ux, Initial residual = 1e-05, Final residual = 1e-06, No Iterations 2\n")
        t3, c3 = timed(f"/api/log/monitor?case={c2}&path=logs/log.simpleFoam")
        import json
        n1, n3 = json.loads(a)["nTimes"], json.loads(c3)["nTimes"]
        print("log monitor %.0f KB: first %.2fs cached %.3fs incremental %.3fs nTimes %d -> %d" % (len(text) / 1024, t1, t2, t3, n1, n3))
        assert n1 == 20000 and n3 == 20001 and t2 < t1 / 3 + 0.05 and t3 < t1 / 2 + 0.05
        print("PERF TEST OK")
    finally:
        stop_server(srv)
        shutil.rmtree(os.path.join(HOME_CASES, "t_a4_biglog"), ignore_errors=True)


if __name__ == "__main__":
    main()
