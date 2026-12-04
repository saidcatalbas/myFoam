"""Routes of the case history (Geçmiş panel): set-up snapshots, diff and restore. Logic: snapshots.py.

  GET  /api/snapshots?case=                      list (newest first, with differences to the current state)
  POST /api/snapshots/create   {case, label, includeMesh}
  POST /api/snapshots/auto     {case, reason, force}        automatic snapshot (debounced unless force)
  GET  /api/snapshots/diff?case=&a=&b=           per-file differences (a, b: snapshot id or 'current')
  GET  /api/snapshots/filediff?case=&a=&b=&path= unified text diff of one file
  POST /api/snapshots/restore  {case, id, paths?}  all files, or only `paths`; saves the current state first
  POST /api/snapshots/update   {case, id, label?, pinned?}
  POST /api/snapshots/delete   {case, id}
  POST /api/snapshots/prune    {case, keep?}
Job step: {"fn": "snapshot", "reason": "..."} takes an automatic snapshot inside a job pipeline.
"""
from __future__ import annotations

import snapshots as SN


def register(A):
    def call(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except SN.SnapshotError as e:
            raise A.ApiError(e.status, str(e))

    def idle(c):
        j = A.JM.running_for(c)
        if j:
            raise A.ApiError(409, "Bu vakada çalışan bir iş var; geri yüklemeden önce durdurun ya da bitmesini bekleyin.")

    @A.route("GET", "/api/snapshots")
    def api_snapshots(q, body):
        c = A.need_case(q)
        return {"snapshots": call(SN.listing, c, q.get("status", "1") != "0"), "keepAuto": SN.KEEP_AUTO,
                "debounce": SN.DEBOUNCE_S}

    @A.route("POST", "/api/snapshots/create")
    def api_snapshots_create(q, body):
        c = A.need_case(body)
        s = call(SN.create, c, label=body.get("label") or "", reason=body.get("reason") or "", auto=False,
                 include_mesh=bool(body.get("includeMesh")))
        return {"snapshot": s}

    @A.route("POST", "/api/snapshots/auto")
    def api_snapshots_auto(q, body):
        c = A.need_case(body)
        s = SN.auto(c, body.get("reason") or "Otomatik", force=bool(body.get("force")),
                    include_mesh=bool(body.get("includeMesh")))
        return {"snapshot": s}

    @A.route("GET", "/api/snapshots/diff")
    def api_snapshots_diff(q, body):
        c = A.need_case(q)
        return call(SN.diff, c, q.get("a") or SN.CURRENT, q.get("b") or SN.CURRENT)

    @A.route("GET", "/api/snapshots/filediff")
    def api_snapshots_filediff(q, body):
        c = A.need_case(q)
        return call(SN.file_diff, c, q.get("a") or SN.CURRENT, q.get("b") or SN.CURRENT, q.get("path"))

    @A.route("POST", "/api/snapshots/restore")
    def api_snapshots_restore(q, body):
        c = A.need_case(body)
        idle(c)
        paths = body.get("paths")
        if paths is None and body.get("path"):
            paths = [body["path"]]
        res = call(SN.restore, c, body.get("id"), paths)
        A.CACHE.invalidate(c)
        return res

    @A.route("POST", "/api/snapshots/update")
    def api_snapshots_update(q, body):
        c = A.need_case(body)
        return {"snapshot": call(SN.update, c, body.get("id"), body.get("label"), body.get("pinned"))}

    @A.route("POST", "/api/snapshots/delete")
    def api_snapshots_delete(q, body):
        c = A.need_case(body)
        call(SN.delete, c, body.get("id"))
        return {"ok": True}

    @A.route("POST", "/api/snapshots/prune")
    def api_snapshots_prune(q, body):
        c = A.need_case(body)
        keep = body.get("keep")
        return {"removed": call(SN.prune, c, SN.KEEP_AUTO if keep is None else int(keep))}

    def _fn_snapshot(case, spec, out):
        s = SN.auto(case, spec.get("reason") or "İş öncesi", force=bool(spec.get("force", True)),
                    include_mesh=bool(spec.get("includeMesh")))
        out(f"[myFoam] anlık görüntü: {s['label']} ({s['nFiles']} dosya) — Geçmiş panelinden geri dönülebilir" if s
            else "[myFoam] anlık görüntü alınmadı (az önce alınmıştı)")

    A.JM.register_fn("snapshot", _fn_snapshot)
