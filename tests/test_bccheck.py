"""Deliberately broken BCs must produce the expected non-blocking warnings (and no errors).

Usage (inside WSL): python3 tests/test_bccheck.py [case]   (default ~/myFoam/cases/kure, copied to a temp dir)"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))

import bccheck  # noqa: E402
import foamdict as fd  # noqa: E402
import meshops as MO  # noqa: E402
import polymesh as pm  # noqa: E402
import validate  # noqa: E402

src = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/myFoam/cases/kure")
tmp = tempfile.mkdtemp(prefix="mf_bc_")
case = os.path.join(tmp, "case")
shutil.copytree(src, case, ignore=shutil.ignore_patterns("processor*", "postProcessing", "logs", ".myfoam", "[1-9]*"))


def edit(rel, ops):
    d = fd.load(os.path.join(case, rel))
    d.apply(ops)
    fd.save(d)


mesh = pm.Mesh(os.path.join(case, "constant", "polyMesh"))
ref = MO.flow_reference(case, mesh)


def ids():
    return {i["id"]: i for i in bccheck.check(case, mesh, "0", "simpleFoam", "RAS", "kOmegaSST", ref["nu"], None)}


base = ids()
print("baseline:", sorted(base))

# 1) inlet velocity pointing out of the domain
edit("0/U", [{"op": "set", "path": ["boundaryField", "inlet", "value"], "value": "uniform (-10 0 0)"}])
r = ids()
assert "bc-inlet-outward" in r, r.keys()
print("✓ inlet-outward:", r["bc-inlet-outward"]["fixes"][0]["label"])
edit("0/U", [{"op": "set", "path": ["boundaryField", "inlet", "value"], "value": "uniform (10 0 0)"}])

# 2) outlet both zeroGradient -> under-specified + mass imbalance (no pressure boundary)
edit("0/p", [{"op": "set", "path": ["boundaryField", "outlet"], "value": {"type": "zeroGradient"}}])
r = ids()
assert "bc-underspec" in r and "bc-mass-imbalance" in r, r.keys()
print("✓ underspec + mass imbalance")
edit("0/p", [{"op": "set", "path": ["boundaryField", "outlet"], "value": {"type": "fixedValue", "value": "uniform 0"}}])

# 3) over-specified inlet
edit("0/p", [{"op": "set", "path": ["boundaryField", "inlet"], "value": {"type": "fixedValue", "value": "uniform 0"}}])
assert "bc-overspec" in ids()
print("✓ overspec")
edit("0/p", [{"op": "set", "path": ["boundaryField", "inlet"], "value": {"type": "zeroGradient"}}])

# 4) wall: k fixedValue >0, omega zeroGradient, U zeroGradient
edit("0/k", [{"op": "set", "path": ["boundaryField", "kure"], "value": {"type": "fixedValue", "value": "uniform 1"}}])
edit("0/omega", [{"op": "set", "path": ["boundaryField", "kure"], "value": {"type": "zeroGradient"}}])
edit("0/U", [{"op": "set", "path": ["boundaryField", "kure"], "value": {"type": "zeroGradient"}}])
r = ids()
for k in ("bc-wall-k", "bc-wall-omega", "bc-wall-zerograd-u"):
    assert k in r, (k, r.keys())
print("✓ wall k / omega / U")

# 5) implausible inlet turbulence
edit("0/k", [{"op": "set", "path": ["boundaryField", "inlet"], "value": {"type": "fixedValue", "value": "uniform 500"}}])
edit("0/omega", [{"op": "set", "path": ["boundaryField", "inlet"], "value": {"type": "fixedValue", "value": "uniform 1e-6"}}])
r = ids()
assert "bc-k-intensity" in r and "bc-omega-ratio" in r, r.keys()
print("✓ turbulence plausibility:", r["bc-k-intensity"]["title"], "|", r["bc-omega-ratio"]["title"])

# 6) low-Re wall treatment on a coarse wall
edit("0/nut", [{"op": "set", "path": ["boundaryField", "kure"], "value": {"type": "nutLowReWallFunction", "value": "uniform 0"}}])
r = ids()
assert "bc-yplus-lowre-high" in r, r.keys()
print("✓ y+ mismatch:", r["bc-yplus-lowre-high"]["title"])

# everything is warning/info, never error
assert all(i["severity"] != "error" for i in r.values())

# the full validator includes them too
v = validate.validate(case, pm.MeshCache())
vid = {i["id"] for i in v}
assert "bc-yplus-lowre-high" in vid and "bc-wall-k" in vid
print("✓ validator integrates bc checks;", len(v), "issues")
shutil.rmtree(tmp)
print("OK")
