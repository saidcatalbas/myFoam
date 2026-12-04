"""CHT result tools and thermal radiation (routes; the logic lives in cht_balance.py and cht_radiation.py).

GET  /api/cht/balance     ?case&time&Tref&L   heat balance, interface heat, h / Nu, hot spots
POST /api/cht/fluxfield   {case, time}          write <time>/<region>/qWall (wall heat flux for colouring)
GET  /api/cht/radiation   ?case                 radiation model and surface emissivities per fluid region
POST /api/cht/radiation   {case, region, model, emissivity{patch: e}, absorption, nPhi, nTheta, solverFreq}
"""
from __future__ import annotations

import cht_balance as BAL
import cht_radiation as RAD


def register(A):
    route, ApiError = A.route, A.ApiError

    def _num(q, key):
        v = (q or {}).get(key)
        if v in (None, ""):
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            raise ApiError(400, f"{key} sayı olmalı")

    @route("GET", "/api/cht/balance")
    def api_cht_balance(q, body):
        c = A.need_case(q)
        if not A.CH.is_multi_region(c):
            raise ApiError(400, "Bu vaka çok bölgeli (CHT) değil")
        t = A.resolve_time(c, q.get("time"))
        if t is None:
            raise ApiError(404, "Sonuç zamanı yok")
        L = _num(q, "L")
        if L is not None and L <= 0:
            raise ApiError(400, "L pozitif olmalı")
        try:
            return BAL.compute(c, t, A.CACHE, tref=_num(q, "Tref"), length=L)
        except FileNotFoundError as e:
            raise ApiError(404, str(e))

    @route("POST", "/api/cht/fluxfield")
    def api_cht_fluxfield(q, body):
        c = A.need_case(body)
        t = A.resolve_time(c, body.get("time"))
        if t is None or t in ("0", "0.orig"):
            raise ApiError(400, "Isı akısı için bir sonuç zamanı gerekli")
        written = BAL.write_flux_field(c, t, A.CACHE)
        if not written:
            raise ApiError(404, f"t={t} için bölge sıcaklık alanı yok")
        return {"ok": True, "time": t, "field": BAL.FIELD_NAME, "written": written}

    @route("GET", "/api/cht/radiation")
    def api_cht_radiation(q, body):
        c = A.need_case(q)
        return RAD.status(c)

    @route("POST", "/api/cht/radiation")
    def api_cht_radiation_set(q, body):
        c = A.need_case(body)
        region = A.need_region(c, body)
        if not region:
            raise ApiError(400, "region gerekli")
        try:
            changed = RAD.apply(c, region, body.get("model", "none"), body.get("emissivity") or {},
                                body.get("absorption", 0), body.get("nPhi", 2), body.get("nTheta", 2),
                                body.get("solverFreq", 1), backup=lambda rel: A.CS.backup(c, rel))
        except RAD.RadError as e:
            raise ApiError(400, str(e))
        A.CACHE.invalidate(c)
        return dict(RAD.status(c), changed=changed)
