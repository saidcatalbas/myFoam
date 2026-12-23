"""Routes of the parametric study / mesh independence (GCI) / case comparison track (logic in study.py).

Study (folder next to the base case, see study.py):
  GET  /api/study/list?case=               studies of a case (also the study a variant case belongs to)
  GET  /api/study?dir=                     definition, variants, status, results (+ live job state)
  GET  /api/study/options?case=&region=    what can be varied: fields/patches/keys, viscosity, CHT heat sources, blockMesh
  POST /api/study/entry                    {case, file, path} -> current value of a dictionary entry
  POST /api/study/preview                  {case, kind, params, mode, gci, …} -> planned variants (nothing written)
  POST /api/study/create                   same body -> new study folder + study.json
  POST /api/study/geometry                 {study, gid, package} -> stores the CAD package of one geometry (kind 'cad')
  GET  /api/study/cadmodel?dir=            -> {model}: the sent CAD model the study's geometries are generated from
  POST /api/study/run                      {dir, parallel?, only?: [ids], rerun?} -> runs variants as normal jobs
  POST /api/study/stop                     {dir, mode: write|kill}
  POST /api/study/collect                  {dir, points?, refs?} -> recompute results from the variant folders
  POST /api/study/gci                      {dir, metric | probe:{field, comp, point}} -> Celik GCI report
  POST /api/study/delete                   {dir} -> study folder (with its variants) to the trash
Comparison (read-only, never writes into the compared cases):
  GET  /api/compare/candidates?case=       active case, its study variants, other cases
  POST /api/compare/residuals              {cases}
  POST /api/compare/eng                    {cases, refs?}
  POST /api/compare/fields                 {cases} -> fields present in every case (latest time)
  POST /api/compare/line                   {cases, start, end, n, fields}
  POST /api/compare/diff                   {a, b, field, region?}
"""
from __future__ import annotations

import json
import os

import study as SD


def register(A):
    def hooks():
        def submit(case, steps, title):
            j = A.api_run({}, {"case": case, "steps": steps, "title": title})
            return j["id"]
        try:
            apps = A.FE.apps()
        except Exception:  # noqa
            apps = None
        return SD.Hooks(submit=submit, job=A.JM.get, running_for=A.JM.running_for,
                        stop=lambda jid, mode: A.JM.stop(jid, mode), apps=apps)

    def need_study(q):
        d = q.get("dir")
        if not d:
            raise A.ApiError(400, "dir parametresi gerekli")
        d = os.path.normpath(d)
        if not SD.is_study_dir(d):
            raise A.ApiError(404, f"Çalışma bulunamadı: {d}")
        return d

    def err(e):
        return A.ApiError(400, str(e))

    # ---------------------------------------------------------------------------------------------------------------
    @A.route("GET", "/api/study/list")
    def api_study_list(q, body):
        c = A.need_case(q)
        out = []
        for d in SD.studies_for(c):
            try:
                st = SD.live_view(SD.load(d), hooks())
            except SD.StudyError:
                continue
            vs = st["variants"]
            out.append({"dir": d, "name": st.get("name"), "kind": st.get("kind"), "status": st.get("status"),
                        "base": st.get("base"), "created": st.get("created"), "nVariants": len(vs),
                        "nDone": sum(1 for v in vs if v["status"] == "done"),
                        "nFailed": sum(1 for v in vs if v["status"] == "failed")})
        vo = SD.variant_of(c)
        return {"studies": out, "variantOf": vo}

    @A.route("GET", "/api/study")
    def api_study(q, body):
        d = need_study(q)
        return SD.live_view(SD.load(d), hooks())

    @A.route("GET", "/api/study/options")
    def api_study_options(q, body):
        c = A.need_case(q)
        region = A.need_region(c, q)
        sub = f"{region}/" if region else ""
        zdir = next((z for z in ("0", "0.orig") if os.path.isdir(os.path.join(c, z, region) if region else os.path.join(c, z))), None)
        fields = []
        if zdir:
            for f in A.pm.field_names(c, f"{zdir}/{region}" if region else zdir):
                if f["name"] in A.INFO_FIELDS:
                    continue
                ent = {"name": f["name"], "class": f["class"], "patches": {}}
                try:
                    doc = A.fd.load(os.path.join(c, zdir, sub + f["name"]))
                    for pn in doc.entry_keys(["boundaryField"]):
                        keys = {}
                        for k in doc.entry_keys(["boundaryField", pn]):
                            if k == "type":
                                continue
                            t = doc.value_head(["boundaryField", pn, k], 120)
                            if t is not None and not t.startswith("nonuniform") and SD.NUM_RE.search(t):
                                keys[k] = doc.get_text(["boundaryField", pn, k]) if len(t) <= 120 else t
                        ent["patches"][pn] = {"type": doc.value_head(["boundaryField", pn, "type"], 60), "keys": keys}
                except Exception:  # noqa
                    pass
                fields.append(ent)
        visc = SD.viscosity_entry(c, region)
        out = {"region": region, "zeroDir": zdir, "fields": fields,
               "viscosity": {"file": visc[0], "path": visc[1], "text": visc[2]} if visc else None,
               "meshKind": SD.mesh_kind(c), "cht": [], "files": []}
        try:
            out["blockMesh"] = SD.blockmesh_info(c)
        except SD.StudyError as e:
            out["blockMeshError"] = str(e)
        if A.CH.is_multi_region(c):
            meta = A.CH.load_meta(c)
            for r in A.CH.regions(c):
                out["cht"].append({"name": r["name"], "kind": r["kind"],
                                   "power": float(((meta.get("regions") or {}).get(r["name"]) or {}).get("power") or 0)})
        for d in ("system", "constant"):
            base = os.path.join(c, d)
            for dp, dirs, files in os.walk(base):
                dirs[:] = [x for x in dirs if x not in ("polyMesh", "triSurface", "extendedFeatureEdgeMesh")]
                for fn in files:
                    if fn.startswith(".") or fn.endswith((".gz", ".stl", ".obj", ".orig", ".bak")):
                        continue
                    out["files"].append(os.path.relpath(os.path.join(dp, fn), c))
        out["files"].sort()
        try:
            out["application"] = A.fd.load(os.path.join(c, "system", "controlDict")).get_text(["application"])
        except Exception:  # noqa
            out["application"] = None
        out["hasForcesDict"] = os.path.isfile(os.path.join(c, "system", "myFoamEng_forces"))
        # CAD models with named parameters (kind 'cad'): the one sent last first. A sent model offers the parameters
        # of the copy it was sent as (the study is built from that); 'changed': it was edited after the send.
        cad = []
        cdir = os.path.join(c, "cad")

        def read(p):
            try:
                with open(p, encoding="utf-8") as f:
                    m = json.load(f)
                return m if isinstance(m, dict) else None
            except (OSError, ValueError):
                return None

        def strip(m):
            return {k: v for k, v in m.items() if k != "exported"}

        for fn in sorted(os.listdir(cdir)) if os.path.isdir(cdir) else []:
            if not fn.endswith(".json"):
                continue
            live = read(os.path.join(cdir, fn))
            if live is None:
                continue
            sent = read(SD.sent_model_path(c, fn[:-5])) if SD.CAD_MODEL.fullmatch(fn[:-5]) else None
            m = sent or live
            pvals = SD.resolve_cad_params(m.get("params") or [])
            pars = [{"name": q.get("name"), "expr": q.get("expr"), "value": pvals.get(q.get("name"))}
                    for q in (m.get("params") or []) if isinstance(q, dict) and q.get("name")]
            ex = m.get("exported") if sent and isinstance(m.get("exported"), dict) else {}
            if pars:
                cad.append({"model": fn[:-5], "params": pars, "exported": ex.get("file"),
                            "changed": bool(sent) and strip(live) != strip(sent),
                            "mtime": os.path.getmtime(os.path.join(cdir, fn))})
        cad.sort(key=lambda x: (not x["exported"], -x["mtime"]))
        out["cad"] = cad
        return out

    @A.route("POST", "/api/study/entry")
    def api_study_entry(q, body):
        c = A.need_case(body)
        rel = str(body.get("file") or "")
        p = A.CS.safe_join(c, rel)
        if not os.path.isfile(p):
            raise A.ApiError(404, f"{rel} yok")
        doc = A.fd.load(p)
        path = SD.split_keypath(body.get("path"))
        txt = doc.get_text(path)
        sub = doc.entry_keys(path) if txt is None else []
        return {"exists": txt is not None or bool(sub), "text": txt, "keys": sub, "number": SD.numeric_of(txt) if txt else None,
                "vector": bool(txt and SD.VEC_RE.search(txt))}

    @A.route("POST", "/api/study/preview")
    def api_study_preview(q, body):
        c = A.need_case(body)
        try:
            st = SD.plan(c, body)
        except SD.StudyError as e:
            raise err(e)
        return {"kind": st["kind"], "params": st.get("params"), "variants": st["variants"], "gci": st.get("gci"),
                "baseCells": st.get("baseCells"), "n": len(st["variants"]), "geometries": st.get("geometries")}

    @A.route("POST", "/api/study/create")
    def api_study_create(q, body):
        c = A.need_case(body)
        try:
            st = SD.create(c, body)
        except SD.StudyError as e:
            raise err(e)
        return SD.live_view(st, hooks())

    @A.route("GET", "/api/study/cadmodel")
    def api_study_cadmodel(q, body):
        """The CAD model the study's geometries are generated from (frozen at create)."""
        d = need_study(q)
        try:
            return {"model": SD.cad_model(d)}
        except SD.StudyError as e:
            raise err(e)

    @A.route("POST", "/api/study/geometry")
    def api_study_geometry(q, body):
        d = need_study({"dir": body.get("study") or body.get("dir")})
        if SD.runner_for(d):
            raise A.ApiError(409, "Çalışma çalışırken geometri yüklenemez")
        try:
            g = SD.put_geometry(d, str(body.get("gid") or ""), body.get("package"))
        except SD.StudyError as e:
            raise err(e)
        return {"geometry": g, "missing": SD.missing_geometries(SD.load(d))}

    @A.route("POST", "/api/study/run")
    def api_study_run(q, body):
        d = need_study(body)
        st = SD.load(d)
        if not os.path.isdir(st["base"]):
            raise A.ApiError(404, f"Temel vaka bulunamadı: {st['base']}")
        par = body.get("parallel")
        if par is not None:
            par = max(1, min(8, int(par)))
            SD.update(d, lambda s: s.update(parallel=par))
        try:
            SD.Runner.start_for(d, hooks(), parallel=par, only=body.get("only"), rerun=bool(body.get("rerun")))
        except SD.StudyError as e:
            raise A.ApiError(409, str(e))
        return SD.live_view(SD.load(d), hooks())

    @A.route("POST", "/api/study/stop")
    def api_study_stop(q, body):
        d = need_study(body)
        mode = body.get("mode") or "write"
        r = SD.runner_for(d)
        if r:
            r.request_stop(mode)
        else:
            # no runner (e.g. after a restart): stop the variants' jobs that are still alive
            st = SD.load(d)
            for v in st["variants"]:
                j = A.JM.running_for(SD.variant_dir(st, v)) if v["status"] == "running" else None
                if j is not None:
                    A.JM.stop(j.id, mode)
        return {"ok": True}

    @A.route("POST", "/api/study/collect")
    def api_study_collect(q, body):
        d = need_study(body)
        if SD.runner_for(d):
            raise A.ApiError(409, "Çalışma çalışırken sonuçlar yeniden toplanamaz")
        if "points" in body or "refs" in body:
            try:
                pts = SD.normalise_points(body.get("points") or []) if "points" in body else None
            except SD.StudyError as e:
                raise err(e)

            def upd(s):
                if pts is not None:
                    s["points"] = pts
                if "refs" in body:
                    s["refs"] = body.get("refs") or {}
            SD.update(d, upd)
        st = SD.load(d)
        for v in st["variants"]:
            path = SD.variant_dir(st, v)
            if not os.path.isdir(path) or v["status"] in ("pending",):
                continue
            wall = (v.get("results") or {}).get("metrics", {}).get("run:wall")
            try:
                res = SD.collect(path, None, v.get("app"), None, st.get("refs"), st.get("points"), wall)
            except Exception as e:  # noqa
                res = {"metrics": {}, "meta": {}, "error": str(e)}
            SD.update(d, lambda s, vid=v["id"], res=res: SD._set_v(s, vid, results=res))
        return SD.live_view(SD.load(d), hooks())

    @A.route("POST", "/api/study/gci")
    def api_study_gci(q, body):
        d = need_study(body)
        st = SD.load(d)
        probe = body.get("probe")
        try:
            if probe:
                probe = SD.normalise_points([probe])[0]
            name = body.get("name") or (probe["label"] if probe else None)
            if not name and body.get("metric"):
                meta = SD.live_view(st)["metricsMeta"].get(body["metric"]) or {}
                name = meta.get("label")
            return SD.gci_report(st, body.get("metric"), probe, name)
        except SD.StudyError as e:
            raise err(e)

    @A.route("POST", "/api/study/delete")
    def api_study_delete(q, body):
        d = need_study(body)
        if SD.runner_for(d):
            raise A.ApiError(409, "Çalışan bir çalışma silinemez; önce durdurun")
        st = SD.load(d)
        for v in st["variants"]:
            if A.JM.running_for(SD.variant_dir(st, v)):
                raise A.ApiError(409, f"{v['dir']} için çalışan bir iş var")
        dst = A.CS.trash(d)
        for v in st["variants"]:
            A.CACHE.invalidate(SD.variant_dir(st, v))
        return {"ok": True, "trash": dst}

    # ---------------------------------------------------------------------------------------------------------------
    # comparison
    @A.route("GET", "/api/compare/candidates")
    def api_compare_candidates(q, body):
        c = os.path.normpath(q["case"]) if q.get("case") else None
        out = {"active": None, "variants": [], "cases": []}
        if c and os.path.isdir(c):
            out["active"] = {"path": c, "name": os.path.basename(c), "hasResults": SD.has_results(c)}
            vo = SD.variant_of(c)
            base = c
            if vo:
                try:
                    base = SD.load(vo["study"])["base"]
                    out["base"] = {"path": base, "name": os.path.basename(base)}
                except SD.StudyError:
                    pass
            for d in SD.studies_for(base) + ([vo["study"]] if vo and vo["study"] not in SD.studies_for(base) else []):
                try:
                    st = SD.load(d)
                except SD.StudyError:
                    continue
                for v in st["variants"]:
                    p = SD.variant_dir(st, v)
                    if os.path.isdir(p):
                        out["variants"].append({"path": p, "name": v["dir"], "label": v.get("label"), "study": st.get("name"),
                                                "status": v["status"], "ended": v.get("ended")})
        root = A.FE.settings["cases_root"]
        for it in A.CS.list_cases(root, A.FE.settings.get("recent", [])):
            out["cases"].append({"path": os.path.normpath(it["path"]), "name": it["name"], "latestTime": it.get("latestTime")})
        return out

    def need_cases(body, lo=1, hi=4):
        cs = body.get("cases") or []
        if not (lo <= len(cs) <= hi):
            raise A.ApiError(400, f"{lo}–{hi} vaka seçin")
        return [A.need_case({"case": x}) for x in cs]

    @A.route("POST", "/api/compare/residuals")
    def api_compare_residuals(q, body):
        cs = need_cases(body)
        return {"cases": [dict(SD.residual_history(c), case=c, name=os.path.basename(c)) for c in cs]}

    @A.route("POST", "/api/compare/eng")
    def api_compare_eng(q, body):
        cs = need_cases(body)
        out, meta = [], {}
        for c in cs:
            ts = A.pm.time_dirs(c)
            t = ts[-1] if ts else None
            ent = {"case": c, "name": os.path.basename(c), "time": t, "metrics": {}}
            if t is None or (len(ts) == 1 and float(t) == 0):
                ent["error"] = "Sonuç yok"
            else:
                try:
                    if A.CH.is_multi_region(c):
                        m, mm = {}, {}
                    else:
                        m, mm, _ = SD.eng_metrics(c, t, SD.cache(), body.get("refs") or {})
                    a, b = SD.field_metrics(c, t, SD.cache())
                    m.update(a)
                    mm.update(b)
                    fm, fmm = SD.fo_metrics(c)
                    m.update(fm)
                    mm.update(fmm)
                    ent["metrics"] = m
                    meta.update(mm)
                except Exception as e:  # noqa
                    ent["error"] = str(e)
                info = A.CS.mesh_header_info(c) or {}
                if info.get("nCells"):
                    ent["metrics"]["mesh:nCells"] = info["nCells"]
                    meta["mesh:nCells"] = {"label": "Hücre sayısı", "group": "Mesh", "unit": ""}
            out.append(ent)
        return SD._clean_nan({"cases": out, "meta": meta})

    @A.route("POST", "/api/compare/fields")
    def api_compare_fields(q, body):
        cs = need_cases(body)
        return {"fields": [f for f in SD.common_fields(cs) if f not in A.INFO_FIELDS]}

    @A.route("POST", "/api/compare/line")
    def api_compare_line(q, body):
        cs = need_cases(body)
        out = []
        for c in cs:
            try:
                r = A.api_lineplot({"case": c, "time": body.get("time") or "latest", "start": body["start"], "end": body["end"],
                                    "n": body.get("n", 200), "fields": body.get("fields") or "U"}, None)
                out.append({"case": c, "name": os.path.basename(c), **r})
            except A.ApiError as e:
                out.append({"case": c, "name": os.path.basename(c), "error": e.msg})
            except Exception as e:  # noqa
                out.append({"case": c, "name": os.path.basename(c), "error": str(e)})
        return {"cases": out}

    @A.route("POST", "/api/compare/diff")
    def api_compare_diff(q, body):
        a = A.need_case({"case": body.get("a")})
        b = A.need_case({"case": body.get("b")})
        if not body.get("field"):
            raise A.ApiError(400, "alan seçin")
        try:
            return SD.diff_stats(a, b, body["field"], body.get("timeA"), body.get("timeB"), body.get("region") or "")
        except FileNotFoundError as e:
            raise A.ApiError(404, str(e))
