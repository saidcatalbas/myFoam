"""Set-up guard rails: absolute-pressure / temperature rules, residualControl regex rule, Boussinesq open boundaries,
scalarTransportFoam false positives, role guessing table, calculator input validation, parallel size warning.
Usage: python tests/test_setup_rules.py   (MYFOAM_TEST_PORT)"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
from test_setup_common import *  # noqa: E402,F401,F403
import templates as T  # noqa: E402

# ---- role guessing: one table for server + JS (JS asks /api/template/guessroles) -------------------------------------
TABLE = [("inlet", "patch", "velocityInlet"), ("Inlet_1", "patch", "velocityInlet"), ("in", "patch", "velocityInlet"),
         ("outlet", "patch", "pressureOutlet"), ("out", "patch", "pressureOutlet"), ("pipe_outlet", "patch", "pressureOutlet"),
         ("top", "patch", "slipWall"), ("top", "wall", "wall"), ("sides", "patch", "slipWall"), ("farfield", "patch", "freestream"),
         ("atmosphere", "patch", "atmosphere"), ("walls", "wall", "wall"), ("obstacle", "wall", "wall"),
         ("frontAndBack", "empty", "empty"), ("sym1", "patch", "symmetry"), ("window", "patch", None), ("inner", "wall", "wall")]
for n, t, want in TABLE:
    got = T.guess_role(n, t)
    check(got == want, f"guess_role({n!r}, {t}) = {got}")
check(T.guess_role("window", "patch", "wall") == "wall", "default role for unknown patch is wall")

with Server():
    # ---- F1: absolute pressure / temperature ---------------------------------------------------------------------
    c = make_case("setupRulesBuoy", "buoyantPimpleFoam",
                  roles={"inlet": "velocityInlet", "outlet": "pressureOutlet", "walls": "wall"},
                  params={"inlet": {"U": "(1 0 0)", "T": "300"}, "outlet": {"p": "0", "T": "300"}})   # what the panel used to send
    ids = issue_ids(c)
    check("bc-abs-pressure" in ids, "p_rgh = 0 Pa on a buoyant solver is flagged")
    fx = ids["bc-abs-pressure"]["fixes"][0]
    req("POST", "/api/dict/ops", {"case": c, "path": fx["file"], "ops": fx["ops"]})
    check("bc-abs-pressure" not in issue_ids(c), "one-click fix to 1e5 Pa clears it")
    ops(c, "0/T", [{"op": "set", "path": ["boundaryField", "inlet", "value"], "value": "uniform -5"}])
    check("bc-temperature" in issue_ids(c), "T <= 0 K is flagged")
    # incompressible solvers must not be flagged for p = 0
    c2 = make_case("setupRulesInc", "simpleFoam", roles={"inlet": "velocityInlet", "outlet": "pressureOutlet", "walls": "wall"})
    check("bc-abs-pressure" not in issue_ids(c2), "kinematic p = 0 on simpleFoam is fine")

    # ---- F2: steady compressible template writes a literal energy key and runs fast with exit code 0 ----------------
    c3 = make_case("setupRulesRho", "rhoSimpleFoam", roles={"inlet": "velocityInlet", "outlet": "pressureOutlet", "walls": "wall"},
                   params={"inlet": {"U": "(20 0 0)"}})
    fv = read(c3, "system/fvSolution")
    rc = re.search(r"residualControl\s*\{([^}]*)\}", fv).group(1)
    check('"(h|e)"' not in rc and re.search(r"\bh\b", rc), "residualControl uses literal h")
    check("residual-regex" not in issue_ids(c3), "template passes the regex rule")
    t0 = time.time()
    j = short_run(c3, "rhoSimpleFoam", True, 5)
    check(j["status"] == "done" and time.time() - t0 < 60, f"rhoSimpleFoam exits 0 quickly ({time.time() - t0:.0f} s)")
    ops(c3, "system/fvSolution", [{"op": "delete", "path": ["SIMPLE", "residualControl", "h"]},
                                  {"op": "set", "path": ["SIMPLE", "residualControl", '"(h|e)"'], "value": "1e-4"},
                                  {"op": "set", "path": ["SIMPLE", "residualControl", '"(k|omega)"'], "value": "1e-4"}])
    ids = issue_ids(c3)
    check("residual-regex" in ids and ids["residual-regex"]["fixes"], "two regex residualControl keys are flagged with a fix")
    fx = ids["residual-regex"]["fixes"][0]
    req("POST", "/api/dict/ops", {"case": c3, "path": fx["file"], "ops": fx["ops"]})
    check("residual-regex" not in issue_ids(c3), "fix removes the regex pair")

    # ---- F3: Boussinesq with open boundaries ----------------------------------------------------------------------
    c4 = make_case("setupRulesBouss", "buoyantBoussinesqSimpleFoam",
                   roles={"inlet": "velocityInlet", "outlet": "pressureOutlet", "walls": "wall"}, params={"inlet": {"U": "(0.5 0 0)"}})
    check(block(read(c4, "0/p_rgh"), "outlet").startswith("type fixedValue"), "Boussinesq outlet p_rgh = fixedValue (kinematic)")
    j = short_run(c4, "buoyantBoussinesqSimpleFoam", True, 10)
    check(j["status"] == "done", "Boussinesq inlet/outlet case runs")

    # ---- F6: scalarTransportFoam has no U solver / no pressure ----------------------------------------------------
    c5 = make_case("setupRulesScalar", "scalarTransportFoam", "laminar", None,
                   roles={"inlet": "velocityInlet", "outlet": "pressureOutlet", "walls": "wall"})
    ids = issue_ids(c5)
    check("missing-solver" not in ids and "bc-mass-imbalance" not in ids, f"scalar: no false positives ({sorted(ids)})")

    # ---- F7: calculator input + hydraulic diameter + guessroles ---------------------------------------------------
    r = req("POST", "/api/calc/turbulence", {"U": "abc"}, raw=True)
    check(r.get("_err") == 400, "calculator: non-numeric input -> 400")
    r = req("POST", "/api/calc/turbulence", {"U": 10, "L": -1}, raw=True)
    check(r.get("_err") == 400, "calculator: negative length -> 400")
    r = req("POST", "/api/calc/turbulence", {"U": 10, "I": 0.05, "Dh": 1.0})
    check(abs(r["L"] - 0.07) < 1e-12, "calculator: L = 0.07 Dh")
    h = req("GET", f"/api/calc/hydraulic?case={q(c)}")
    check(h["found"] and h["patch"] == "inlet" and abs(h["Dh"] - 1.0) < 1e-6, f"2-D channel Dh = 2 x height ({h})")
    g = req("GET", f"/api/template/guessroles?case={q(c)}")["roles"]
    check(g == {"inlet": "velocityInlet", "outlet": "pressureOutlet", "walls": "wall"}, f"guessroles route {g}")
    # default L of the role application follows the inlet size (0.07 Dh = 0.07), not the old fixed 0.01
    req("POST", "/api/template/roles", {"case": c2, "roles": {"inlet": "velocityInlet"}, "params": {"inlet": {"U": "(10 0 0)", "I": "0.05"}}})
    k = 1.5 * (10 * 0.05) ** 2
    om = k ** 0.5 / (0.09 ** 0.25 * 0.07)
    got = float(re.search(r"uniform\s+([0-9.e+-]+)", block(read(c2, "0/omega"), "inlet")).group(1))
    check(abs(got - om) / om < 0.02, f"omega inlet uses L = 0.07 Dh ({got:.4g} ~ {om:.4g})")

    # ---- F8: too many sub-domains for a small mesh ----------------------------------------------------------------
    ids = issue_ids(c2)
    check("np-small" in ids, "np = 4 on a 400-cell mesh is flagged")
print("OK")
