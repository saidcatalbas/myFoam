"""Creates the reference test cases in ~/myFoam/testcases (Linux/WSL or native Windows).
Same cases as make_testcases.sh: pitzDaily (ascii, fieldMinMax) and pitzDailyBin (binary + compressed)."""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
import winsupport  # noqa: E402,F401
import foamenv  # noqa: E402
from jobs import no_window  # noqa: E402

FE = foamenv.FoamEnv()
ROOT = os.path.expanduser(os.path.join("~", "myFoam", "testcases"))


def run(case, *cmd, log=None, check=True):
    r = subprocess.run(FE.resolve(list(cmd)), cwd=case, env=FE.env, capture_output=True, text=True,
                       errors="replace", **no_window())
    if log:
        with open(os.path.join(case, log), "w") as f:
            f.write(r.stdout + r.stderr)
    if check and r.returncode != 0:
        raise SystemExit(f"{' '.join(cmd)} failed:\n{(r.stdout + r.stderr)[-2000:]}")


def fdset(case, entry, value):
    run(case, "foamDictionary", "system/controlDict", "-entry", entry, "-set", value)


def main():
    os.makedirs(ROOT, exist_ok=True)
    pd = os.path.join(ROOT, "pitzDaily")
    shutil.rmtree(pd, ignore_errors=True)
    shutil.copytree(os.path.join(FE.tutorials, "incompressible", "simpleFoam", "pitzDaily"), pd)
    fdset(pd, "endTime", "30")
    fdset(pd, "writeInterval", "10")
    fdset(pd, "functions", "{ minMaxDiag { type fieldMinMax; libs (fieldFunctionObjects); fields (U p); location true; "
                           "mode magnitude; log true; writeControl timeStep; writeInterval 1; } }")
    run(pd, "blockMesh", log="log.blockMesh")
    run(pd, "checkMesh", log="log.checkMesh", check=False)
    run(pd, "simpleFoam", log="log.simpleFoam")
    pb = os.path.join(ROOT, "pitzDailyBin")
    shutil.rmtree(pb, ignore_errors=True)
    shutil.copytree(pd, pb)
    for d in ("10", "20", "30", os.path.join("constant", "polyMesh")):
        shutil.rmtree(os.path.join(pb, d), ignore_errors=True)
    fdset(pb, "writeFormat", "binary")
    fdset(pb, "writeCompression", "on")
    run(pb, "blockMesh", log="log.blockMesh")
    run(pb, "simpleFoam", log="log.simpleFoam")
    print("DONE", sorted(os.listdir(pd)), sorted(os.listdir(pb)))


if __name__ == "__main__":
    main()
