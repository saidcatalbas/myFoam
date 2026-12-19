"""Routes of the zone bodies sent from CAD. Logic: cadzones.py.

  GET  /api/cadzones?case=          {record, files, summary}
  POST /api/cadzones/apply {case}   rewrite the zone dictionaries from the record → {notes}
Job step: {"fn": "cadZonesCheck"} logs the cell count of each recorded cellZone (after topoSet).
The record itself is written / cleared by /api/cad/export, /api/cad/export_parts and /api/cad/export_regions (app.py).
"""
from __future__ import annotations

import cadzones as CZ


def register(A):
    @A.route("GET", "/api/cadzones")
    def api_cadzones(q, body):
        c = A.need_case(q)
        rec = CZ.load(c)
        return {"record": rec, "files": CZ.zone_files(c, rec), "summary": CZ.summary(c)}

    @A.route("POST", "/api/cadzones/apply")
    def api_cadzones_apply(q, body):
        c = A.need_case(body)
        if A.JM.running_for(c):
            raise A.ApiError(409, "Vakada çalışan bir iş var: bitmesini bekleyin ya da durdurun")
        try:
            return {"notes": CZ.write_dicts(c)}
        except ValueError as e:
            raise A.ApiError(400, str(e))

    A.JM.register_fn("cadZonesCheck", CZ.fn_check)
