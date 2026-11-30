"""Generate a small 2D case for every templated solver and run it briefly.
Run inside WSL:  python3 tests/test_templates_run.py [solver ...]"""
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
import catalog as C  # noqa: E402
import foamdict as fd  # noqa: E402
import foamenv  # noqa: E402
import polymesh as pm  # noqa: E402
import templates as T  # noqa: E402

NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}   # no console flashes on Windows
ROOT = os.path.expanduser("~/myFoam/testcases/templates")
fe = foamenv.FoamEnv()
ENV = fe.env


def run(case, *cmd):
    env = dict(ENV, PWD=case)
    r = subprocess.run(fe.resolve(list(cmd), env), cwd=case, env=env, capture_output=True, text=True, errors="replace",
                       **NO_WINDOW)
    with open(os.path.join(case, "log." + cmd[0]), "w", encoding="utf-8", errors="replace") as f:
        f.write(r.stdout + r.stderr)
    return r.returncode, r.stdout + r.stderr


def make(solver, sim="RAS", model="kOmegaSST", io=False):
    """io=True: buoyant/boussinesq families get an inlet/outlet channel (pressure outlet) instead of a closed cavity."""
    case = os.path.join(ROOT, f"{solver}_{sim}_{model}" + ("_io" if io else ""))
    shutil.rmtree(case, ignore_errors=True)
    os.makedirs(os.path.join(case, "system"))
    fam = T.family(solver)
    if fam == "vof" or (fam in ("buoy", "boussinesq") and not io):
        patches = {"xmin": ("leftWall", "wall"), "xmax": ("rightWall", "wall"), "ymin": ("lowerWall", "wall"),
                   "ymax": ("atmosphere" if fam == "vof" else "upperWall", "patch" if fam == "vof" else "wall"),
                   "zmin": ("frontAndBack", "empty"), "zmax": ("frontAndBack", "empty")}
        bm = T.block_mesh_box((0, 0, 0), (0.5, 0.5, 0.02), (25, 25, 1), patches)
    else:
        patches = {"zmin": ("frontAndBack", "empty"), "zmax": ("frontAndBack", "empty")}
        bm = T.block_mesh_box((0, 0, 0), (1, 0.2, 0.02), (50, 10, 1), patches)
    fd.write_text(os.path.join(case, "system/blockMeshDict"), fd.new_file_text("blockMeshDict", bm, location="system"))
    # need a controlDict for blockMesh
    fd.write_text(os.path.join(case, "system/controlDict"), fd.new_file_text("controlDict", T.control_dict(solver)))
    rc, out = run(case, "blockMesh")
    if rc:
        return case, "blockMesh", out[-1500:]
    os.remove(os.path.join(case, "system/controlDict"))
    mesh = pm.Mesh(os.path.join(case, "constant/polyMesh"))
    roles = {}
    rp = {}
    if fam in ("buoy", "boussinesq") and io:
        rp = {"inlet": {"U": "(1 0 0)", "T": "300"}, "outlet": {"p": "100000" if fam == "buoy" else "0", "T": "300"}}
    elif fam in ("buoy", "boussinesq"):
        roles = {"leftWall": "wall", "rightWall": "wall", "lowerWall": "wall", "upperWall": "wall"}
        rp = {"leftWall": {"thermal": "fixedT", "T": "310"}, "rightWall": {"thermal": "fixedT", "T": "290"}}
    if fam == "vof":
        roles = {"atmosphere": "atmosphere"}
    if fam == "laplacian":
        roles = {"inlet": "wall", "outlet": "wall"}
        rp = {"inlet": {"thermal": "fixedT", "T": "400"}}
    if fam in ("inc", "comp", "ico", "potential", "scalar"):
        rp = {"inlet": {"U": "(1 0 0)" if fam != "comp" else "(50 0 0)", "T": "300"}, "outlet": {"p": "0" if fam != "comp" else "100000"}}
    T.write_case(case, solver, sim, model, patches=mesh.boundary, roles=roles, role_params=rp, overwrite=True,
                 nu="1e-05" if fam != "vof" else "1e-06")
    # shorten run
    cd = fd.load(os.path.join(case, "system/controlDict"))
    s = C.SOLVERS[solver]
    if s["steady"]:
        cd.set(["endTime"], "20")
        cd.set(["writeInterval"], "10")
    else:
        cd.set(["endTime"], "0.01" if fam != "solid" else "2")
        cd.set(["deltaT"], "0.001" if fam not in ("comp",) else "1e-5")
        cd.set(["writeInterval"], "0.005")
        cd.set(["writeControl"], "adjustable" if s.get("family") not in ("ico", "laplacian", "scalar", "solid") else "runTime")
    fd.save(cd)
    if fam == "vof":
        rc, out = run(case, "setFields")
        if rc:
            return case, "setFields", out[-1500:]
    args = [solver]
    rc, out = run(case, *args)
    if rc:
        return case, solver, out[-2500:]
    return case, None, out[-300:]


def main():
    sel = [a for a in sys.argv[1:] if not a.startswith("--")]
    combos = []
    for name, s in C.SOLVERS.items():
        if s.get("template") is False or s.get("multiRegion"):
            continue          # multi-region (CHT) templates need regions: tests/test_cht.py covers them
        if sel and name not in sel:
            continue
        if s.get("turb"):
            combos.append((name, "RAS", "kOmegaSST"))
            if name in ("simpleFoam",):
                combos += [(name, "RAS", "kEpsilon"), (name, "RAS", "SpalartAllmaras"), (name, "RAS", "realizableKE"),
                           (name, "laminar", None)]
            if name == "pimpleFoam":
                combos += [(name, "LES", "WALE"), (name, "LES", "kEqn")]
        else:
            combos.append((name, "laminar", None))
    # open-boundary variants (pressure outlet) of the buoyant / Boussinesq families
    for name in ("buoyantSimpleFoam", "buoyantPimpleFoam", "buoyantBoussinesqSimpleFoam", "buoyantBoussinesqPimpleFoam"):
        if name in C.SOLVERS and (not sel or name in sel):
            combos.append((name, "RAS", "kOmegaSST", True))
    fails = 0
    for c in combos:
        t0 = time.time()
        case, stage, out = make(*c)
        if stage:
            fails += 1
            print(f"FAIL {c} at {stage} ({time.time()-t0:.1f}s)\n{out}\n" + "-" * 70)
        else:
            print(f"ok   {c} ({time.time()-t0:.1f}s)")
    print("fails", fails, "of", len(combos))


if __name__ == "__main__":
    main()
