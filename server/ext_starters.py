"""Routes for ready starter cases (registry in starters.py; starters are registered by other ext_* modules)."""
from __future__ import annotations

import shutil

import starters as ST


def register(A):
    @A.route("GET", "/api/starters")
    def api_starters(q, body):
        return {"starters": ST.listing()}

    @A.route("POST", "/api/starters/create")
    def api_starters_create(q, body):
        sid = body.get("starter") or ""
        try:
            vals = ST.values(sid, body.get("params"))
        except ST.StarterError as e:
            raise A.ApiError(404, str(e))
        s = ST.STARTERS[sid]
        root = A.FE.settings["cases_root"]
        path = A.CS.unique_path(root, body.get("name") or sid)
        A.CS.create_blank(path)
        try:
            res = s["build"](path, vals) or {}
        except ST.StarterError as e:
            shutil.rmtree(path, ignore_errors=True)
            raise A.ApiError(400, str(e))
        except Exception:
            shutil.rmtree(path, ignore_errors=True)
            raise
        A.remember(path)
        return {"path": path, "summary": A.CS.summary(path), "steps": res.get("steps", []),
                "notes": res.get("notes", ""), "starter": sid, "params": vals}
