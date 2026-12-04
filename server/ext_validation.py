"""Routes of the validation library (server/validation.py):

  GET  /api/validation/list                  -> {cases: [library…], instances: {id: [{path, name, created, result…}]}}
  POST /api/validation/create   {id, run?}   -> {path, summary, steps, title, job?}   new case in the cases root
  POST /api/validation/run      {case}       -> {job}            re-run a library case (earlier results cleaned)
  GET  /api/validation/status   ?case=       -> {meta, result, job}
  POST /api/validation/evaluate {case}       -> result           compare the written results with the reference again

Run steps are ordinary jobs (Run panel / console); the last step ("validationEvaluate") evaluates the result and
stores it in <case>/.myfoam/validation.json.
"""
from __future__ import annotations

import os
import shutil

import validation as V


def register(A):
    def _need_val(c):
        meta = V.load_meta(c)
        if not meta.get("id"):
            raise A.ApiError(400, "Bu vaka bir doğrulama vakası değil (.myfoam/validation.json yok).")
        return meta

    def _submit(path, steps, title):
        return A.api_run({}, {"case": path, "steps": steps, "title": title, "meshReport": False})

    def _job_of(c):
        j = A.JM.running_for(c)
        if j:
            return j.info()
        jobs = A.JM.list(c)
        return jobs[0] if jobs else None

    def _fn_evaluate(case, spec, out):
        res = V.evaluate(case)
        for line in V.summary_lines(res):
            out(line)
        A.CACHE.invalidate(case)

    def _fn_wall_fields(case, spec, out):
        V.wall_fields(case, out)
        A.CACHE.invalidate(case)

    A.JM.register_fn("validationEvaluate", _fn_evaluate)
    A.JM.register_fn("validationWallFields", _fn_wall_fields)

    @A.route("GET", "/api/validation/list")
    def api_validation_list(q, body):
        root = A.FE.settings["cases_root"]
        inst = {}
        for c in V.find_cases(root):
            r = c.get("result") or {}
            j = A.JM.running_for(c["path"])
            inst.setdefault(c["id"], []).append({
                "path": c["path"], "name": c["name"], "created": c["created"],
                "verdict": r.get("verdict"), "evaluatedAt": r.get("evaluatedAt"), "error": r.get("error"),
                "running": j.info() if j else None})
        return {"cases": V.listing(), "instances": inst, "root": root}

    @A.route("POST", "/api/validation/create")
    def api_validation_create(q, body):
        cid = str(body.get("id") or "")
        try:
            meta = V.get(cid)
        except V.ValidationError as e:
            raise A.ApiError(404, str(e))
        root = A.FE.settings["cases_root"]
        path = A.CS.unique_path(root, body.get("name") or f"dogrulama_{cid}")
        A.CS.create_blank(path)
        try:
            steps = V.build(path, cid)
        except Exception:
            shutil.rmtree(path, ignore_errors=True)
            raise
        A.remember(path)
        title = f"Doğrulama: {meta['title']}"
        out = {"path": path, "summary": A.CS.summary(path), "steps": steps, "title": title, "id": cid}
        if body.get("run"):
            out["job"] = _submit(path, steps, title)
        return out

    @A.route("POST", "/api/validation/run")
    def api_validation_run(q, body):
        c = A.need_case(body)
        meta = _need_val(c)
        try:
            steps = V.steps_for(c)
        except V.ValidationError as e:
            raise A.ApiError(400, str(e))
        title = f"Doğrulama: {meta.get('title') or meta['id']}"
        if not body.get("submit", True):
            return {"steps": steps, "title": title}
        return {"job": _submit(c, steps, title), "steps": steps, "title": title}

    @A.route("GET", "/api/validation/status")
    def api_validation_status(q, body):
        c = A.need_case(q)
        meta = _need_val(c)
        lib = V.CASES.get(meta["id"])
        return {"case": c, "name": os.path.basename(c), "id": meta["id"], "title": meta.get("title"),
                "created": meta.get("created"), "result": meta.get("result"), "job": _job_of(c),
                "library": {k: v for k, v in (lib or {}).items() if k not in ("build", "evaluate")}}

    @A.route("POST", "/api/validation/evaluate")
    def api_validation_evaluate(q, body):
        c = A.need_case(body)
        _need_val(c)
        if A.JM.running_for(c):
            raise A.ApiError(409, "Vaka hâlâ çalışıyor: iş bitince değerlendirilir.")
        return V.evaluate(c)
