"""Solver / model switch keeps the user's set-up: time block, inlet-derived turbulence, pressure class, backups.
Usage: python tests/test_setup_switch.py   (MYFOAM_TEST_PORT)"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_setup_common import *  # noqa: E402,F401,F403


def val(text, patch, key):
    b = block(text, patch) or ""
    m = re.search(key + r"\s+([^;]+);", b)
    return m.group(1).strip() if m else None


with Server():
    c = make_case("setupSwitch", "simpleFoam", roles={"inlet": "velocityInlet", "outlet": "pressureOutlet", "walls": "wall"},
                  params={"inlet": {"U": "(3 0 0)", "I": "0.05", "L": "0.01"}})
    check("(3 0 0)" in read(c, "0/U"), "inlet U = 3 m/s")
    # 1) steady -> transient: time block reset
    r = req("POST", "/api/template/solver", {"case": c, "solver": "pimpleFoam", "simType": "RAS", "model": "kOmegaSST"})
    cd = read(c, "system/controlDict")
    check(r["timeBlockReset"] and re.search(r"adjustTimeStep\s+yes", cd) and re.search(r"maxCo\s+0\.9", cd), "pimpleFoam: adjustTimeStep yes / maxCo")
    check(not re.search(r"deltaT\s+1;", cd), "pimpleFoam: deltaT no longer 1")
    j = short_run(c, "pimpleFoam", False)
    check(j["status"] == "done", "pimpleFoam runs")
    # 2) model switch: epsilon derived from the real inlet (U=3, I=5%, L=1 cm -> 0.1019), omega removed with backup
    r = req("POST", "/api/template/solver", {"case": c, "solver": "pimpleFoam", "simType": "RAS", "model": "kEpsilon"})
    eps = float(val(read(c, "0/epsilon"), "inlet", "value").split()[-1])
    k = 1.5 * (3 * 0.05) ** 2
    exp = 0.09 ** 0.75 * k ** 1.5 / 0.01
    check(abs(eps - exp) / exp < 0.05, f"epsilon inlet from case U ({eps:.4g} ~ {exp:.4g})")
    check("0/omega" in r["removed"] and not os.path.exists(os.path.join(c, "0/omega")), "omega removed")
    hist = os.path.join(c, ".myfoam", "history")
    check(os.path.isdir(hist) and any("omega" in d for d in os.listdir(hist)), "omega backed up")
    check("system/fvSolution" in r["replaced"], "fvSolution replacement reported")
    # 3) incompressible -> buoyantPimpleFoam: pressure class change
    r = req("POST", "/api/template/solver", {"case": c, "solver": "buoyantPimpleFoam", "simType": "RAS", "model": "kOmegaSST"})
    check("[1 -1 -2" in read(c, "0/p"), "p regenerated in Pa")
    check("0/p" in r["replaced"] and "0/p_rgh" in r["created"] and "0/T" in r["created"], f"replaced/created lists {r['replaced']} {r['created']}")
    check(val(read(c, "0/U"), "inlet", "value") == "uniform (3 0 0)", "user U kept")
    check(val(read(c, "0/p_rgh"), "outlet", "p") == "uniform 100000", "outlet pressure converted to 1e5 Pa")
    ids = issue_ids(c)
    check("dims-p" not in ids and "bc-abs-pressure" not in ids, f"no pressure dimension / abs warnings ({sorted(ids)})")
    j = short_run(c, "buoyantPimpleFoam", False)
    check(j["status"] == "done", "buoyantPimpleFoam runs after switch")
    # 4) -> rhoPimpleFoam
    r = req("POST", "/api/template/solver", {"case": c, "solver": "rhoPimpleFoam", "simType": "RAS", "model": "kOmegaSST"})
    j = short_run(c, "rhoPimpleFoam", False)
    check(j["status"] == "done", "rhoPimpleFoam runs after switch")
    # 5) -> simpleFoam (transient -> steady): time block reset again, p back to kinematic
    r = req("POST", "/api/template/solver", {"case": c, "solver": "simpleFoam", "simType": "RAS", "model": "kOmegaSST"})
    cd = read(c, "system/controlDict")
    check("[0 2 -2" in read(c, "0/p"), "p back to kinematic")
    check(not re.search(r"adjustTimeStep", cd) and re.search(r"deltaT\s+1;", cd), "steady time block")
    check(val(read(c, "0/p"), "outlet", "value") in ("uniform 0",), "outlet p back to 0")
    j = short_run(c, "simpleFoam", True)
    check(j["status"] == "done", "simpleFoam runs after switching back")
print("OK")
