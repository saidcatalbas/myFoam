"""Engineering summary on the demo case kure (needs result time 200 in ~/myFoam/cases/kure)."""
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(__file__))
from _resultsutil import req, start_server, stop_server, wait_job, HOME_CASES  # noqa: E402


def main():
    srv = start_server()
    try:
        c = os.path.join(HOME_CASES, "kure")
        t = "200"
        refs = urllib.parse.quote(json.dumps({"rho": 1.2}))
        d = req("GET", f"/api/eng/summary?case={c}&time={t}&refs={refs}")
        fl = d["flow"]
        print("flow: Qin %.4f Qout %.4f net %.3g imbalance %.2e" % (fl["Qin"], fl["Qout"], fl["net"], fl["imbalance"]))
        assert fl["imbalance"] < 0.01, fl
        assert fl["inlets"] == ["inlet"] and fl["outlets"] == ["outlet"]
        assert abs(fl["mdotIn"] - 1.2 * fl["Qin"]) < 1e-6 * fl["Qin"]
        assert d["dp"] and d["dp"]["totalFlux"] is not None and d["dp"]["unit"] == "Pa"
        # kinematic p * rho: dp(static) in Pa = 1.2 * kinematic value
        d0 = req("GET", f"/api/eng/summary?case={c}&time={t}")
        assert abs(d["dp"]["static"] - 1.2 * d0["dp"]["static"]) < 1e-9 * max(1, abs(d["dp"]["static"]))
        wall = [r for r in d["patches"] if r["patch"] == "kure"][0]
        assert wall["yPlus"]["max"] > wall["yPlus"]["min"] > 0, wall
        assert d["forcesPreview"]["Cd"] > 0
        # flux field sum in field/stats
        fs = req("GET", f"/api/field/stats?case={c}&time={t}&field=phi")
        s = {p["patch"]: p["sum"] for p in fs["patches"]}
        assert abs(s["inlet"] + fl["Qin"]) < 1e-6 * fl["Qin"], s
        # OpenFOAM's own forces / forceCoeffs on the stored result
        r = req("POST", "/api/eng/forces", {"case": c, "time": t, "refs": {}})
        j = wait_job(req("POST", "/api/run", {"case": c, "meshReport": False, "steps": [r["step"]]})["id"], 120)
        assert j["status"] == "done", j
        d2 = req("GET", f"/api/eng/summary?case={c}&time={t}")
        sp = d2["openfoamSplit"]
        pc = d2["forcesPreview"]["Cd"]
        print("Cd preview (pressure) %.5f ; OpenFOAM pressure %.5f viscous %.5f total %.5f" % (pc, sp["Cd"]["pressure"], sp["Cd"]["viscous"], sp["Cd"]["total"]))
        assert abs(sp["Cd"]["pressure"] - pc) < 2e-3 * abs(pc), (sp["Cd"], pc)
        assert sp["Cd"]["viscous"] > 0
        print("ENG TEST OK")
    finally:
        stop_server(srv)


if __name__ == "__main__":
    main()
