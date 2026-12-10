"""Routes of the "Son İşlem Fonksiyonları" panel (logic in postproc.py).

  GET  /api/post/catalog                     -> {groups, entries, solverFuncs}
  GET  /api/post/state?case=&region=         -> {funcs, settings, context: {times, fields, patches, walls, zones, bounds,
                                                 centre, application, solverOk, inControlDict, regions}}
  POST /api/post/save                        {case, funcs, settings?} -> {funcs, settings}
  POST /api/post/preview                     {case, func, region?} -> {func, mode, needs, outputs, text, controlText}
  POST /api/post/run                         {case, funcs?|ids?, times: {mode, value, zero}, region?,
                                              parallel: auto|serial|parallel, reconstruct?} -> {job, plan}
  GET  /api/post/last?case=&refresh=         -> {run, job, steps, result} of the latest run (outputs collected
                                                once the job has ended)
  GET  /api/post/table?case=&path=&fields=   -> normalised table {x, series:[{name, x, y}], nRows, meta} of a file
                                                under postProcessing/
  GET  /api/post/funcs?case=                 -> {funcs: [...]} installed configured functions (postProcess -list)
  GET  /api/post/funchint?name=              -> {name, description, args, call, text, file}
  POST /api/post/controldict                 {case, ids?|funcs?, region?, op: add|remove} -> {names}
"""
from __future__ import annotations

import os
import posixpath
import subprocess
import threading
import time

import foamdict as fd
import postproc as PP

TAIL_LINES = 40


def register(A):
    list_lock = threading.Lock()

    def err(e):
        return A.ApiError(400, str(e))

    def walls_of(boundary):
        # wall and coupled walls of multi-region cases (mappedWall)
        return [b["name"] for b in boundary if b.get("type") == "wall" or str(b.get("type", "")).endswith("Wall")]

    def mesh_info(c, region):
        """Boundary / bounds / cellZones of the (region) mesh; decomposed-only cases fall back to processor0."""
        out = {"patches": [], "bounds": None, "zones": []}
        m = None
        try:
            m = A.CACHE.mesh(c, None, region)
        except Exception:  # noqa
            m = None
        if m is None and os.path.isdir(os.path.join(c, "processor0")):
            try:
                m = A.CACHE.mesh(os.path.join(c, "processor0"), None, region)
            except Exception:  # noqa
                m = None
        if m is None:
            return out
        out["patches"] = [{"name": b["name"], "type": b.get("type", "patch")} for b in m.boundary
                          if not b["name"].startswith("procBoundary")]
        try:
            mn, mx = m.bounds()
            out["bounds"] = [[float(x) for x in mn], [float(x) for x in mx]]
        except Exception:  # noqa
            pass
        try:
            out["zones"] = [z["name"] for z in A.MO.list_zones_sets(m)["cellZones"] if not z.get("error")]
        except Exception:  # noqa
            pass
        return out

    def ctx_for(c, region, info=None):
        info = info or mesh_info(c, region)
        b = info["bounds"]
        ctx = {"region": region, "walls": walls_of(info["patches"])}
        if b:
            ctx["bounds"] = [[x - 1e-6 * (abs(x) + 1) for x in b[0]], [x + 1e-6 * (abs(x) + 1) for x in b[1]]]
            ctx["centre"] = [(b[0][i] + b[1][i]) / 2 for i in range(3)]
            ctx["lineStart"] = [b[0][0], ctx["centre"][1], ctx["centre"][2]]
            ctx["lineEnd"] = [b[1][0], ctx["centre"][1], ctx["centre"][2]]
        return ctx

    def application(c):
        try:
            return fd.load(os.path.join(c, "system", "controlDict")).get_text(["application"], "") or ""
        except Exception:  # noqa
            return ""

    def controldict_functions(c):
        """{names, calls} of the controlDict functions (objects and #includeFunc lines)."""
        try:
            data = fd.load(os.path.join(c, "system", "controlDict")).to_json()
        except Exception:  # noqa
            return {"names": [], "calls": []}
        fns = data.get("functions") if isinstance(data, dict) else None
        if not isinstance(fns, dict):
            return {"names": [], "calls": []}
        names = [k for k, v in fns.items() if not k.startswith("#") and isinstance(v, dict)]
        calls = [str(v).strip() for k, v in fns.items() if k.startswith("#includeFunc")]
        return {"names": names, "calls": calls}

    def clean_all(lst, ctx):
        out = []
        errs = []
        for f in lst:
            try:
                out.append(PP.clean(f, ctx))
            except PP.PostError as e:
                errs.append(str(e))
        if errs:
            raise A.ApiError(400, "Fonksiyon ayarlarında hata: " + " · ".join(errs), {"errors": errs})
        names = [f["name"] for f in out]
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            raise A.ApiError(400, f"Aynı ad birden çok fonksiyonda: {', '.join(dup)}")
        return out

    def pick(c, body):
        """The configured functions a request is about: body.funcs, else the saved list filtered by body.ids."""
        lst = body.get("funcs")
        if lst is None:
            lst = PP.load(c).get("funcs", [])
            ids = body.get("ids")
            if ids is not None:
                ids = set(map(str, ids))
                lst = [f for f in lst if str(f.get("id")) in ids or f.get("name") in ids]
        if not isinstance(lst, list):
            raise A.ApiError(400, "funcs bir liste olmalı")
        return lst

    def tail(c, log, n=TAIL_LINES):
        if not log:
            return ""
        try:
            p = A.CS.safe_join(c, "logs/" + os.path.basename(log))
            with open(p, "rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 60000))
                txt = f.read().decode("utf-8", errors="replace").replace("\r", "")
            return "\n".join(txt.splitlines()[-n:])
        except (OSError, PermissionError):
            return ""

    def field_classes(c, region, times, parallel):
        base = os.path.join(c, "processor0") if parallel and os.path.isdir(os.path.join(c, "processor0")) else c
        cls = {}
        for t in (times or [])[-3:]:
            rel = os.path.join(t, region) if region else t
            for f in PP.list_fields(base, rel):
                cls.setdefault(f["name"], f["class"])
        return cls

    # ------------------------------------------------------------------------------------------------------------
    @A.route("GET", "/api/post/catalog")
    def api_post_catalog(q, body):
        d = PP.catalog()
        d["solverFuncs"] = sorted(PP.SOLVER_FUNCS)
        return d

    @A.route("GET", "/api/post/state")
    def api_post_state(q, body):
        c = A.need_case(q)
        region = A.need_region(c, q)
        st = PP.load(c)
        ct = PP.case_times(c)
        info = mesh_info(c, region)
        ctx = ctx_for(c, region, info)
        # fields of the latest time (root, or processor0 when the newest data is only decomposed)
        latest_root = ct["root"][-1] if ct["root"] else None
        latest_proc = ct["proc"][-1] if ct["proc"] else None
        use_proc = latest_proc is not None and (latest_root is None or float(latest_proc) > float(latest_root))
        base, t = (os.path.join(c, "processor0"), latest_proc) if use_proc else (c, latest_root)
        fields = PP.list_fields(base, os.path.join(t, region) if region else t) if t else []
        app = application(c)
        regs = []
        try:
            if A.CH.is_multi_region(c):
                regs = A.CH.regions(c)
        except Exception:  # noqa
            regs = []
        return {"funcs": st.get("funcs", []), "settings": st.get("settings", {}),
                "context": {"times": ct, "fields": fields, "fieldsTime": t, "fieldsFrom": "processor0" if use_proc else "case",
                            "patches": info["patches"], "walls": ctx["walls"], "zones": info["zones"],
                            "bounds": info["bounds"], "centre": ctx.get("centre"), "application": app,
                            "solverOk": bool(app) and app in (A.FE.apps() or []), "region": region, "regions": regs,
                            "inControlDict": controldict_functions(c)}}

    @A.route("POST", "/api/post/save")
    def api_post_save(q, body):
        c = A.need_case(body)
        try:
            d = PP.save(c, body.get("funcs") or [], body.get("settings"))
        except PP.PostError as e:
            raise err(e)
        return {"funcs": d["funcs"], "settings": d.get("settings", {})}

    @A.route("POST", "/api/post/preview")
    def api_post_preview(q, body):
        c = A.need_case(body)
        region = A.need_region(c, body)
        ctx = ctx_for(c, region)
        try:
            f = PP.clean(body.get("func") or {}, ctx)
        except PP.PostError as e:
            return {"ok": False, "error": str(e)}
        mode = PP.mode_of(f)
        if f["kind"] == "func":
            text = f"-func {f['params']['func']}"
            ctl = f"#includeFunc {f['params']['func']}"
        else:
            text = fd._dict_body_top({"functions": PP.render(f, ctx)})
            ctl = fd._dict_body_top({"functions": PP.render(f, dict(ctx, controlDict=True))})
        return {"ok": True, "func": f, "mode": mode, "needs": PP.needs(f), "outputs": PP.predicted_fields(f),
                "foNames": PP.fo_names(f), "text": text, "controlText": ctl}

    @A.route("POST", "/api/post/run")
    def api_post_run(q, body):
        c = A.need_case(body)
        region = A.need_region(c, body)
        info = mesh_info(c, region)
        ctx = ctx_for(c, region, info)
        fns = [f for f in clean_all(pick(c, body), ctx) if f["enabled"]]
        if not fns:
            raise A.ApiError(400, "Çalıştırılacak etkin fonksiyon yok")
        opt = {"times": body.get("times") or {"mode": "latest"}, "parallel": body.get("parallel") or "auto",
               "reconstruct": body.get("reconstruct", True) is not False, "application": application(c)}
        if opt["parallel"] not in ("auto", "serial", "parallel"):
            raise A.ApiError(400, "parallel: auto, serial veya parallel")
        if any(PP.mode_of(f) == "solver" for f in fns):
            if not opt["application"]:
                raise A.ApiError(400, "controlDict'te application yok; çözücü gerektiren fonksiyonlar çalıştırılamaz")
            if opt["application"] not in (A.FE.apps() or []):
                raise A.ApiError(400, f"Çözücü bulunamadı: {opt['application']}")
        if A.JM.running_for(c):
            raise A.ApiError(409, "Bu vakada çalışan bir iş var; bitmesini bekleyin veya durdurun")
        try:
            pl = PP.plan(c, fns, opt, ctx)
        except PP.PostError as e:
            raise err(e)
        since = time.time()
        title = body.get("title") or f"Son işlem ({len(fns)} fonksiyon)"
        job = A.api_run({}, {"case": c, "steps": pl["steps"], "title": title, "meshReport": False})
        rec = {"version": 1, "jobId": job["id"], "since": since, "started": since, "region": region,
               "times": pl["times"], "parallel": pl["parallel"], "np": pl["np"], "funcs": fns,
               "warnings": pl["warnings"], "settings": {k: opt[k] for k in ("times", "parallel", "reconstruct")},
               "steps": [s.get("name") for s in pl["steps"]], "result": None}
        PP.save_last(c, rec)
        return {"job": job, "plan": {"steps": pl["steps"], "warnings": pl["warnings"], "parallel": pl["parallel"],
                                     "np": pl["np"], "times": pl["times"], "available": pl["available"]}}

    @A.route("GET", "/api/post/last")
    def api_post_last(q, body):
        c = A.need_case(q)
        rec = PP.load_last(c)
        if not rec:
            return {"run": None}
        j = A.JM.get(rec.get("jobId")) if rec.get("jobId") else None
        jinfo = j.info() if j else None
        running = bool(jinfo and jinfo["status"] in ("running", "queued"))
        steps = []
        if j:
            for s in j.steps:
                d = {"name": s.name, "app": s.app, "status": s.status, "rc": s.rc, "log": s.log}
                if s.status in ("failed", "stopped", "interrupted"):
                    d["tail"] = tail(c, s.log)
                steps.append(d)
        elif rec.get("stepsInfo"):
            steps = rec["stepsInfo"]
        res = rec.get("result")
        if not running and (res is None or q.get("refresh") == "1" or (jinfo and rec.get("collectedFor") != jinfo.get("ended"))):
            classes = field_classes(c, rec.get("region") or "", rec.get("times"), rec.get("parallel"))
            res = PP.collect(c, rec.get("since"), rec.get("funcs") or [], region=rec.get("region") or "",
                             times=rec.get("times"), parallel=bool(rec.get("parallel")), classes=classes)
            rec["result"] = res
            rec["collectedFor"] = jinfo.get("ended") if jinfo else rec.get("collectedFor")
            if steps:
                rec["stepsInfo"] = steps
            PP.save_last(c, rec)
        out = {k: v for k, v in rec.items() if k not in ("result", "stepsInfo")}
        return {"run": out, "job": jinfo, "running": running, "steps": steps, "result": None if running else res}

    @A.route("GET", "/api/post/table")
    def api_post_table(q, body):
        c = A.need_case(q)
        rel = posixpath.normpath(str(q.get("path") or "").replace("\\", "/").lstrip("/"))
        if not rel.startswith("postProcessing/") or ".." in rel.split("/"):
            raise A.ApiError(400, "Yalnızca postProcessing altındaki dosyalar okunabilir")
        p = A.CS.safe_join(c, rel)
        if not os.path.isfile(p):
            raise A.ApiError(404, f"{rel} yok")
        if os.path.getsize(p) > 64 * 1024 * 1024:
            raise A.ApiError(400, "Dosya çok büyük")
        ext = os.path.splitext(p)[1].lower()
        if ext in (".xy", ".csv"):
            fields = [x for x in str(q.get("fields") or "").split(",") if x]
            tdir = os.path.basename(os.path.dirname(p))
            cls = {}
            for base in (c, os.path.join(c, "processor0")):
                for f in PP.list_fields(base, tdir):
                    cls.setdefault(f["name"], f["class"])
            return PP.read_set(p, fields, cls)
        return PP.read_dat(p)

    @A.route("GET", "/api/post/funcs")
    def api_post_funcs(q, body):
        key = A.FE.project_dir or "?"
        with list_lock:
            if key in PP._LIST_CACHE:
                return {"funcs": PP._LIST_CACHE[key], "cached": True}
        c = q.get("case")
        cwd = A.need_case(q) if c else os.path.expanduser("~")
        try:
            r = subprocess.run(A.FE.resolve(["postProcess", "-list"]), cwd=cwd, env=dict(A.FE.env, FOAM_CASE=cwd),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=120,
                               **A.JB.no_window())
            funcs = PP.parse_list_output(r.stdout.decode("utf-8", errors="replace"))
        except (OSError, subprocess.TimeoutExpired) as e:
            raise A.ApiError(500, f"postProcess -list çalıştırılamadı: {e}")
        if funcs:
            with list_lock:
                PP._LIST_CACHE[key] = funcs
        return {"funcs": funcs, "cached": False}

    @A.route("GET", "/api/post/funchint")
    def api_post_funchint(q, body):
        etc = A.FE.env.get("FOAM_ETC") or os.path.join(A.FE.project_dir or "", "etc")
        h = PP.func_hint(etc, str(q.get("name") or "").split("(")[0].strip())
        if not h:
            raise A.ApiError(404, "Bu ad için yapılandırılmış fonksiyon dosyası yok")
        return h

    @A.route("POST", "/api/post/controldict")
    def api_post_controldict(q, body):
        c = A.need_case(body)
        region = A.need_region(c, body)
        op = body.get("op") or "add"
        if op not in ("add", "remove"):
            raise A.ApiError(400, "op: add veya remove")
        ctx = dict(ctx_for(c, region), controlDict=True)
        fns = clean_all(pick(c, body), ctx)
        if not fns:
            raise A.ApiError(400, "Fonksiyon seçilmedi")
        rel = "system/controlDict"
        p = A.CS.safe_join(c, rel)
        if not os.path.isfile(p):
            raise A.ApiError(404, "system/controlDict yok")
        A.CS.backup(c, rel)
        doc = fd.load(p)
        cur = doc.to_json() or {}
        if not isinstance(cur.get("functions"), dict):
            doc.set(["functions"], {})
            cur = doc.to_json() or {}
        fobj = cur.get("functions") or {}
        names = []
        for f in fns:
            if f["kind"] == "func":
                call = f["params"]["func"]
                # duplicate keys: foamdict addresses the n-th "#includeFunc" line as "#includeFunc@n" (1-based)
                occ = [k for k in fobj if k.startswith("#includeFunc")]
                hits = [i + 1 for i, k in enumerate(occ) if str(fobj[k]).strip() == call]
                if op == "add" and not hits:
                    doc.set(["functions", f"#includeFunc@{len(occ) + 1}"], call)
                elif op == "remove":
                    for n in reversed(hits):
                        doc.delete(["functions", f"#includeFunc@{n}"])
                fobj = (doc.to_json() or {}).get("functions") or {}
                names.append(call)
                continue
            for foname, d in PP.render(f, ctx).items():
                if op == "add":
                    doc.set(["functions", foname], d)
                elif foname in fobj:
                    doc.delete(["functions", foname])
                names.append(foname)
        fd.save(doc)
        return {"names": names, "inControlDict": controldict_functions(c)}
