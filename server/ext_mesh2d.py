"""Routes of the 2D case from a CAD slice. Logic: mesh2d.py.

  GET  /api/mesh2d?case=              {record, active, dicts}
  POST /api/mesh2d/setup {case, h0?}  background box inside the slice + extrudeMeshDict → {mn, mx, cells, thickness, h0}
Job step: {"fn": "mesh2DEmpty"} turns front / back into empty patches after extrudeMesh.
The record itself is written / cleared by /api/cad/export (app.py).
"""
from __future__ import annotations

import mesh2d as M2
import snapshots as SNAP


def register(A):
    @A.route("GET", "/api/mesh2d")
    def api_mesh2d(q, body):
        return M2.status(A.need_case(q))

    @A.route("POST", "/api/mesh2d/setup")
    def api_mesh2d_setup(q, body):
        c = A.need_case(body)
        if A.JM.running_for(c):
            raise A.ApiError(409, "Vakada çalışan bir iş var: bitmesini bekleyin ya da durdurun")
        try:
            SNAP.auto(c, "2B mesh kurulumu öncesi")
            return M2.setup(c, body.get("h0"))
        except M2.Mesh2DError as e:
            raise A.ApiError(400, str(e))

    def _fn_empty(case, spec, out):
        try:
            M2.fn_empty(case, spec, out, info_fields=A.INFO_FIELDS)
        finally:
            A.CACHE.invalidate(case)

    A.JM.register_fn("mesh2DEmpty", _fn_empty)
