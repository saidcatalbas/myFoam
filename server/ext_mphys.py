"""Routes of the multiphysics track (particles, combustion, cavitation, phase change).

  GET  /api/mphys/info       ?case=                       -> {application, family, mphys, clouds: {time: [cloud…]}}
  GET  /api/mphys/particles  ?case=&time=&cloud=&color=d&max=200000  -> binary points package (+ meta)
  GET  /api/mphys/setup      ?case=                       -> {application, family, sections: [{title, file, items}]}
  POST /api/mphys/set        {case, changes: [{file, path, value}]}  -> {done, setup}

Also: the solvers of these families are added to the catalog (family lagrangian | reacting | cavitation | phaseChange,
template=False) and the ready starter cases are registered (starters_mphys.py).
"""
from __future__ import annotations

import mphys as M
import starters_mphys as SM


def register(A):
    for app, info in SM.catalog_entries().items():
        if app not in A.C.SOLVERS:
            A.C.SOLVERS[app] = info
    SM.register_all()

    @A.route("GET", "/api/mphys/info")
    def api_mphys_info(q, body):
        c = A.need_case(q)
        app = M.case_app(c)
        fam = M.family(app)
        return {"application": app, "family": fam, "mphys": fam in M.FAMILIES, "clouds": M.cloud_times(c)}

    @A.route("GET", "/api/mphys/particles")
    def api_mphys_particles(q, body):
        c = A.need_case(q)
        t = A.resolve_time(c, q.get("time"))
        if t is None:
            raise A.ApiError(404, "Zaman klasörü yok")
        try:
            mx = max(100, min(2_000_000, int(q.get("max") or 200000)))
        except ValueError:
            mx = 200000
        try:
            obj, meta = M.cloud_package(c, t, q.get("cloud") or None, q.get("color", "d"), mx,
                                        mesh_loader=lambda: A.CACHE.mesh(c, t, ""))
        except M.MphysError as e:
            raise A.ApiError(400, str(e))
        return ("bin", A.pack([obj] if obj else [], A._sanitize(meta)))

    @A.route("GET", "/api/mphys/setup")
    def api_mphys_setup(q, body):
        return M.setup(A.need_case(q))

    @A.route("POST", "/api/mphys/set")
    def api_mphys_set(q, body):
        c = A.need_case(body)
        try:
            done = M.apply(c, body.get("changes") or [], backup=lambda rel: A.CS.backup(c, rel))
        except M.MphysError as e:
            raise A.ApiError(400, str(e))
        except (KeyError, ValueError) as e:
            raise A.ApiError(400, f"Düzenleme uygulanamadı: {e}")
        return {"done": done, "setup": M.setup(c)}
