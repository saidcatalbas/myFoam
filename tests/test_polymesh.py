import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
import polymesh as pm  # noqa: E402

ROOT = os.path.expanduser("~/myFoam/testcases")


def check(case):
    t0 = time.time()
    cache = pm.MeshCache()
    m = cache.mesh(case)
    print(case, "load", round(time.time() - t0, 3), m.stats()["nCells"], m.stats()["faceSizes"])
    assert m.nCells == 12225, m.nCells
    assert m.nFaces == 49180
    assert len(m.points) == 25012
    assert [b["name"] for b in m.boundary] == ["inlet", "outlet", "upperWall", "lowerWall", "frontAndBack"]
    U = cache.field(case, "30", "U", m)
    p = cache.field(case, "30", "p", m)
    print(" U internal", U.internal.shape, "mag max", np.sqrt((U.internal ** 2).sum(1)).max(), "p range", p.internal.min(), p.internal.max())
    assert U.internal.shape == (12225, 3)
    assert U.patches["inlet"].shape == (30, 3)
    assert abs(U.patches["inlet"][0, 0] - 10) < 1e-9
    assert U.patches["frontAndBack"] is None
    assert p.patches["outlet"].shape == (57,)
    pmag = pm.Field.component(U.internal, "mag")
    t0 = time.time()
    pv = m.cell_to_point(pmag, {k: pm.Field.component(v, "mag") for k, v in U.patches.items() if v is not None})
    s = m.slice_plane([0.1, 0, 0], [1, 0, 0], pmag, pv)
    print(" slice", round(time.time() - t0, 3), "tris", len(s["indices"]) // 3, "pts", len(s["positions"]))
    s2 = m.slice_plane([0, 0, 0], [0, 0, 1], pmag, pv)
    print(" z-slice tris", len(s2["indices"]) // 3)
    mask = m.cell_mask_plane([0.1, 0, 0], [1, 0, 0], "crinkle")
    faces, fc = m.cellset_surface(mask, all_faces=True)
    print(" crinkle cells", mask.sum(), "faces", len(faces))
    b = m.patch("lowerWall")
    faces = np.arange(b["startFace"], b["startFace"] + b["nFaces"])
    pkg = m.surface_package(faces, face_vals=pm.Field.component(U.patches["lowerWall"], "mag"))
    print(" patch tris", len(pkg["indices"]) // 3, "edges", len(pkg["edges"]) // 2)
    cc = m.cell_centres()
    print(" cc range", cc.min(0), cc.max(0))


for c in ("pitzDaily", "pitzDailyBin"):
    check(os.path.join(ROOT, c))
print("OK")
