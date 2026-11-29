"""Unit checks for run diagnosis without a server: silent native-Windows FPE crash (positive rc, no FATAL)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
import diagnose as DG  # noqa: E402
import logparse  # noqa: E402

LOG = """Starting time loop

Time = 1

smoothSolver:  Solving for Ux, Initial residual = 1, Final residual = 0.07, No Iterations 1
smoothSolver:  Solving for Uy, Initial residual = 1, Final residual = 0.06, No Iterations 2
"""


def mon_of(text, app="simpleFoam"):
    m = logparse.LogMonitor(app)
    m.feed(text.split("\n"))
    m.finish()
    return m


def test():
    for rc in (3, 0xC0000094, 0xC0000005):
        d = DG.analyze_run("nowhere", mon_of(LOG), rc, "simpleFoam", None)
        div = [i for i in d if i["id"] == "divergence"]
        assert div and div[0]["severity"] == "error", (rc, d)
        assert f"çıkış kodu {rc}" in div[0]["title"], div[0]["title"]
    # no iteration finished -> initial/boundary condition hint
    d = DG.analyze_run("nowhere", mon_of("Starting time loop\n"), 3, "simpleFoam", None)
    div = [i for i in d if i["id"] == "divergence"]
    assert div and "ilk zaman adımı" in div[0]["message"] and any("sınır koşul" in s.lower() for s in div[0]["suggestions"]), d
    # clean exit and tools with plain failure codes are not reported as crashes
    assert not [i for i in DG.analyze_run("nowhere", mon_of(LOG), 0, "simpleFoam", None) if i["id"] == "divergence"]
    assert not [i for i in DG.analyze_run("nowhere", mon_of(LOG, "blockMesh"), 1, "blockMesh", None) if i["id"] == "divergence"]
    print("OK")


if __name__ == "__main__":
    test()
