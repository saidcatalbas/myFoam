"""Tests for meshops / bccheck on a real case (needs a meshed case; default ~/myFoam/cases/kure).

Usage (inside WSL):  python3 tests/test_meshops.py [case]
Creates a temporary copy, so the original case is not modified."""
import os
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))

import bccheck  # noqa: E402
import foamenv  # noqa: E402
import meshops as MO  # noqa: E402
import polymesh as pm  # noqa: E402
import surfaces as SF  # noqa: E402

src = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/myFoam/cases/kure")
tmp = tempfile.mkdtemp(prefix="mf_meshops_")
case = os.path.join(tmp, "case")
shutil.copytree(src, case, ignore=shutil.ignore_patterns("processor*", "postProcessing", "logs", ".myfoam"))
for d in os.listdir(case):
    try:
        if float(d) > 0:
            shutil.rmtree(os.path.join(case, d))
    except ValueError:
        pass

mesh = pm.Mesh(os.path.join(case, "constant", "polyMesh"))
print("cells", mesh.nCells)

# geometry helpers
t = time.time()
sf = mesh.face_areas()
vol = mesh.cell_volumes()
print(f"face areas + volumes {time.time() - t:.2f}s; total volume {vol.sum():.4g}; min vol {vol.min():.3g}")
assert (vol > 0).all(), "negative cell volume"
mn, mx = mesh.bounds()
box_vol = np.prod(np.array(mx) - np.array(mn))
print("bbox volume", box_vol)

# closed surface inside test vs brute force
tri = os.path.join(case, "constant", "triSurface")
stl = [f for f in os.listdir(tri) if f.lower().endswith(".stl")][0]
surf = SF.read_any(os.path.join(tri, stl))
rng = np.random.default_rng(0)
smn, smx = np.array(surf.bounds()[0]), np.array(surf.bounds()[1])
pts = smn + (smx - smn) * (rng.random((3000, 3)) * 1.4 - 0.2)
t = time.time()
fast = MO.inside_surface(surf, pts)
tf = time.time() - t
t = time.time()
slow = surf.inside(pts)
ts = time.time() - t
print(f"inside: fast {tf:.3f}s slow {ts:.3f}s agree {np.mean(fast == slow) * 100:.2f}%  inside={fast.sum()}")
assert np.mean(fast == slow) > 0.995

# selection ops
cc = mesh.cell_centres()
c0 = (smn + smx) / 2
R = float(np.max(smx - smn))
ops = [{"action": "new", "source": "sphereToCell", "params": {"origin": f"({c0[0]} {c0[1]} {c0[2]})", "radius": str(2 * R)}},
       {"action": "subtract", "source": "boxToCell", "params": {"min": f"({c0[0]} -1e9 -1e9)", "max": "(1e9 1e9 1e9)"}}]
m = MO.apply_ops(case, mesh, ops)
ref = (np.linalg.norm(cc - c0, axis=1) <= 2 * R) & ~(cc[:, 0] >= c0[0])
assert (m == ref).all(), "sphere-box mismatch"
print("sphere-box selection", m.sum())
m2 = MO.apply_ops(case, mesh, [{"action": "new", "source": "patchToCell", "params": {"patch": "kure"}},
                               {"action": "add", "source": "haloToCell", "params": {"steps": 2}}])
m1 = MO.apply_ops(case, mesh, [{"action": "new", "source": "patchToCell", "params": {"patch": "kure"}}])
print("patch cells", m1.sum(), "after halo 2", m2.sum())
assert m2.sum() > m1.sum()
mf = MO.apply_ops(case, mesh, [{"action": "new", "source": "patchToFace", "params": {"patch": "kure"}},
                               {"action": "subset", "source": "boxToFace", "params": {"min": f"({c0[0]} -1e9 -1e9)", "max": "(1e9 1e9 1e9)"}}], "face")
print("half sphere faces", mf.sum())
acts = MO.toposet_actions("sel", ops)
print(acts)

# run topoSet for real and read back the zone
FE = foamenv.FoamEnv()
acts.append({"name": "selZone", "type": "cellZoneSet", "action": "new", "source": "setToCellZone", "set": "sel"})
acts.append({"name": "selFaces", "type": "faceZoneSet", "action": "new", "source": "cellToFaceZone", "set": "sel"})
rel = MO.write_toposet(case, acts)
r = subprocess.run(FE.resolve(["topoSet", "-dict", rel]), cwd=case, env=FE.env, capture_output=True, text=True, errors="replace")
print(r.stdout[-600:])
assert r.returncode == 0, r.stderr[-2000:]
z = MO.list_zones_sets(mesh)
print(z)
lab = MO.zone_labels(mesh, "cellZones", "selZone")["labels"]
assert len(lab) == m.sum() and set(lab.tolist()) == set(np.nonzero(m)[0].tolist()), "topoSet result differs from preview"
fz = MO.zone_labels(mesh, "faceZones", "selFaces")
assert len(fz["labels"]) > 0 and len(fz.get("flip", [])) == len(fz["labels"])
print("topoSet matches preview ✓; faceZone faces", len(fz["labels"]))

# searchableSurfaceToCell parity with OpenFOAM
rel = MO.write_toposet(case, MO.toposet_actions("inSurf", [{"action": "new", "source": "searchableSurfaceToCell", "params": {"surfaceName": stl}},
                                                          ]))
r = subprocess.run(FE.resolve(["topoSet", "-dict", rel]), cwd=case, env=FE.env, capture_output=True, text=True, errors="replace")
assert r.returncode == 0, r.stdout[-2000:]
cls, lab = MO.set_labels(mesh, "inSurf")
mine = MO.apply_ops(case, mesh, [{"action": "new", "source": "searchableSurfaceToCell", "params": {"surfaceName": stl}}])
print("searchableSurfaceToCell OpenFOAM", len(lab), "mine", mine.sum())
assert abs(len(lab) - mine.sum()) <= max(2, 0.01 * len(lab))

# wall stats / y+ estimate
ws = MO.wall_stats(mesh)
for w in ws:
    print("wall", w["patch"], "h mean", w["hMean"], "min", w["hMin"])
ref = MO.flow_reference(case, mesh)
print("flowref", ref)
est = MO.estimate_yplus(mesh, ref["U"] or 1.0, ref["nu"] or 1.5e-5)
print("y+ estimate", [(e["patch"], round(e["yPlusMean"], 2)) for e in est])

issues = bccheck.check(case, mesh, "0", "simpleFoam", "RAS", "kOmegaSST", ref["nu"], None)
for i in issues:
    print(" ", i["severity"], i["id"], i["title"])
shutil.rmtree(tmp)
print("OK")
