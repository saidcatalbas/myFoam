"""Routes of the "report" track: case reports (HTML / DOCX), report images, wall distributions along a cut (Cp, Cf)
and signal spectra (FFT) of postProcessing tables. Logic lives in report.py, surfcut.py and sigproc.py."""
from __future__ import annotations

import os
import re

import numpy as np

import report as RPT
import sigproc as SP
import surfcut as SC

CUT_FIELDS = ("p", "wallShearStress", "wallHeatFlux", "yPlus", "T")


def register(A):
    def ctx_for(c, body):
        j = A.JM.running_for(c)
        return RPT.Ctx(c, A.CACHE, lang=body.get("lang") or "tr", time_=body.get("time"), refs=body.get("refs") or {},
                       env={"version": getattr(A.FE, "version", "?")}, version=A.VERSION, running=bool(j))

    def wrap(fn):
        try:
            return fn()
        except (RPT.ReportError, SC.CutError, SP.SignalError) as e:
            raise A.ApiError(400, str(e))

    # ------------------------------------------------------------------ report
    @A.route("GET", "/api/report/info")
    def api_report_info(q, body):
        c = A.need_case(q)
        s = A.CS.summary(c)
        log, _ = RPT.solver_log(c, s.get("application"))
        times = s.get("times") or []
        has_mesh = A.pm.exists(os.path.join(c, "constant", "polyMesh", "faces")) or bool((s.get("cht") or {}).get("regions"))
        avail = {"info": True, "mesh": has_mesh, "bc": True, "props": True, "numerics": True,
                 "convergence": bool(log), "results": len(times) > 1 or (len(times) == 1 and times[0] != "0"), "images": True}
        return {"sections": [{"id": k, "available": avail[k]} for k in RPT.SECTIONS], "images": RPT.list_images(c),
                "reports": RPT.list_reports(c), "log": os.path.relpath(log, c).replace(os.sep, "/") if log else None,
                "times": times, "multiRegion": bool((s.get("cht") or {}).get("regions"))}

    @A.route("GET", "/api/report/charts")
    def api_report_charts(q, body):
        c = A.need_case(q)
        ch = RPT.charts(c, q.get("lang") or "tr")
        return {"charts": {k: {"svg": v["svg"], "caption": v["caption"]} for k, v in ch.items()}}

    @A.route("POST", "/api/report/image")
    def api_report_image(q, body):
        c = A.need_case(body)
        return wrap(lambda: {"image": RPT.add_image(c, body.get("data") or "", body.get("caption") or "", body.get("kind") or "view"),
                             "images": RPT.list_images(c)})

    @A.route("POST", "/api/report/image/delete")
    def api_report_image_delete(q, body):
        c = A.need_case(body)
        return wrap(lambda: {"images": RPT.delete_image(c, body.get("file"))})

    @A.route("POST", "/api/report/image/caption")
    def api_report_image_caption(q, body):
        c = A.need_case(body)
        return wrap(lambda: {"images": RPT.set_caption(c, body.get("file"), body.get("caption"))})

    @A.route("GET", "/api/report/images")
    def api_report_images(q, body):
        return {"images": RPT.list_images(A.need_case(q))}

    @A.route("POST", "/api/report/generate")
    def api_report_generate(q, body):
        c = A.need_case(body)
        ctx = ctx_for(c, body)
        formats = [f for f in (body.get("formats") or ["html", "docx"]) if f in ("html", "docx")] or ["html"]
        chart_png = {}
        for k, v in (body.get("charts") or {}).items():
            try:
                chart_png[str(k)] = RPT.decode_png(v)
            except RPT.ReportError:
                pass
        def run():
            files, doc = RPT.generate(ctx, formats, sections=body.get("sections"), title=(body.get("title") or "").strip() or None,
                                      author=(body.get("author") or "").strip() or None, notes=body.get("notes"),
                                      images=body.get("images"), chart_png=chart_png)
            return {"files": files, "reports": RPT.list_reports(c),
                    "sections": [{"id": s["id"], "title": s["title"], "blocks": len(s["blocks"])} for s in doc["sections"]]}
        return wrap(run)

    @A.route("GET", "/api/report/files")
    def api_report_files(q, body):
        return {"reports": RPT.list_reports(A.need_case(q))}

    @A.route("GET", "/api/report/html")
    def api_report_html(q, body):
        c = A.need_case(q)
        name = wrap(lambda: RPT.safe_report(q.get("file")))
        p = os.path.join(RPT.out_dir(c), name)
        if not name.lower().endswith(".html") or not os.path.isfile(p):
            raise A.ApiError(404, "Rapor bulunamadı")
        with open(p, encoding="utf-8", errors="replace") as f:
            return {"file": name, "html": f.read()}

    @A.route("POST", "/api/report/delete")
    def api_report_delete(q, body):
        c = A.need_case(body)
        name = wrap(lambda: RPT.safe_report(body.get("file")))
        p = os.path.join(RPT.out_dir(c), name)
        if os.path.isfile(p):
            os.remove(p)
        return {"reports": RPT.list_reports(c)}

    # ------------------------------------------------------------------ wall distribution along a cut
    def _kinematic(fld):
        import results_eng as RE
        return bool(fld is not None and RE._kinematic_p(RE._dims(fld.dims)))

    @A.route("GET", "/api/report/cut/defaults")
    def api_cut_defaults(q, body):
        import meshops as MO
        import results_eng as RE
        c = A.need_case(q)
        region = A.need_region(c, q)
        t = A.resolve_time(c, q.get("time"))
        try:
            mesh = A.CACHE.mesh(c, t, region)
        except FileNotFoundError:
            raise A.ApiError(404, "Mesh yok")
        walls = [b["name"] for b in mesh.boundary if b["type"] == "wall" and b["nFaces"] > 0]
        p = A.load_field(c, t, "p", mesh, region)
        kin = _kinematic(p)
        p_inf = None
        if p is not None:
            vals = [p.patches[b["name"]] for b in mesh.boundary
                    if p.patch_types.get(b["name"]) == "fixedValue" and p.patches.get(b["name"]) is not None and len(p.patches[b["name"]])]
            if vals:
                p_inf = float(np.mean(np.concatenate(vals)))
        if p_inf is None:
            p_inf = 0.0 if (kin or p is None) else 1e5
        try:
            ref = MO.flow_reference(c, mesh)
        except Exception:  # noqa
            ref = {}
        rho = 1.0 if kin else (RE.find_rho(c) or 1.2)
        bmin, bmax = np.array(mesh.points.min(0)), np.array(mesh.points.max(0))
        ext = bmax - bmin
        normal = [0.0, 0.0, 1.0]
        if mesh.is2D():
            normal = np.eye(3)[int(np.argmin(ext))].tolist()
        origin = ((bmin + bmax) / 2).tolist()
        bodies = {}
        for w in walls:
            b = mesh.patch(w)
            ids = mesh.verts[mesh.offs[b["startFace"]]:mesh.offs[b["startFace"] + b["nFaces"]]]
            P = mesh.points[np.unique(ids)]
            bodies[w] = {"min": P.min(0).tolist(), "max": P.max(0).tolist(), "centre": ((P.min(0) + P.max(0)) / 2).tolist()}
        fields = [f for f in CUT_FIELDS if os.path.exists(os.path.join(c, str(t), region, f))]
        return {"time": t, "walls": walls, "pInf": p_inf, "UInf": float(ref.get("U") or 1.0), "rhoInf": rho, "kinematic": kin,
                "normal": normal, "origin": origin, "bounds": [bmin.tolist(), bmax.tolist()], "patchBounds": bodies, "fields": fields}

    @A.route("POST", "/api/report/cut")
    def api_cut(q, body):
        c = A.need_case(body)
        region = A.need_region(c, body)
        t = A.resolve_time(c, body.get("time"))
        patch = body.get("patch") or ""
        try:
            mesh = A.CACHE.mesh(c, t, region)
        except FileNotFoundError:
            raise A.ApiError(404, "Mesh yok")
        if not mesh.patch(patch):
            raise A.ApiError(400, f"Yama bulunamadı: {patch}")
        origin = A.parse_vec3(body.get("origin") if not isinstance(body.get("origin"), list) else ",".join(map(str, body["origin"])))
        normal = A.parse_vec3(body.get("normal") if not isinstance(body.get("normal"), list) else ",".join(map(str, body["normal"])))
        if origin is None or normal is None:
            raise A.ApiError(400, "origin ve normal üç bileşenli olmalı")
        axis = body.get("axis")
        values, kin = {}, False
        for name in CUT_FIELDS:
            f = A.load_field(c, t, name, mesh, region)
            if f is None:
                continue
            if name == "p":
                kin = _kinematic(f)
            values[name] = f.patches.get(patch)

        def ref(k, default):
            v = body.get(k)
            return default if v is None or v == "" else float(v)

        def run():
            res = SC.cut(mesh, patch, origin, normal, values, axis=axis)
            if res["n"] == 0:
                raise SC.CutError("Düzlem bu yamayı kesmiyor")
            try:
                refs = ref("pInf", 0.0), ref("UInf", 1.0), ref("rhoInf", 1.0)
            except (TypeError, ValueError):
                raise SC.CutError("pInf, UInf, rhoInf sayı olmalı")
            res = SC.add_coefficients(res, *refs)
            res.update({"time": t, "patch": patch, "region": region, "kinematic": kin, "fields": list(values)})
            if body.get("csv"):
                res["csv"] = SC.csv_text(res)
            return res
        return wrap(run)

    # ------------------------------------------------------------------ signal spectrum (FFT)
    @A.route("POST", "/api/report/fft")
    def api_fft(q, body):
        import convergence as CV
        c = A.need_case(body)
        p = A.CS.safe_join(c, body.get("path") or "")
        if not os.path.isfile(p):
            raise A.ApiError(404, "Dosya yok")

        def num(k):
            v = body.get(k)
            if v in (None, ""):
                return None
            try:
                return float(v)
            except (TypeError, ValueError):
                raise SP.SignalError(f"{k} sayı olmalı")

        def run():
            tab = CV._table(p)
            t, y = SP.table_signal(tab, body.get("column") or "")
            res = SP.spectrum(t, y, t_start=num("tStart"), t_end=num("tEnd"), detrend_mode=body.get("detrend") or "linear",
                              window=body.get("window") or "hann")
            L, U = num("L"), num("U")
            res["St"] = SP.strouhal(res["fDominant"], L, U) if (res.get("fDominant") and L and U) else None
            for pk in res["peaks"]:
                pk["St"] = SP.strouhal(pk["f"], L, U) if (L and U) else None
            res["column"] = body.get("column")
            res["path"] = os.path.relpath(p, c).replace(os.sep, "/")
            res["tRange"] = [float(np.nanmin(t)), float(np.nanmax(t))] if len(t) else None
            return res
        return wrap(run)

    @A.route("GET", "/api/report/signals")
    def api_signals(q, body):
        """postProcessing tables that hold time series (probes, forces, forceCoeffs …) with their column names."""
        import convergence as CV
        c = A.need_case(q)
        out = []
        for it in A.CS.list_postprocessing(c):
            if it["kind"] != "data" or it["size"] > 200 << 20:
                continue
            if not re.search(r"(probe|force|coefficient|fieldMinMax|surfaceFieldValue|volFieldValue|\.dat$)", it["path"], re.I):
                continue
            try:
                tab = CV._table(os.path.join(c, it["path"]))
            except Exception:  # noqa
                continue
            cols = tab.get("columns") or []
            if len(cols) < 2 or tab.get("nRows", 0) < 8:
                continue
            out.append({"path": it["path"].replace(os.sep, "/"), "fo": it["fo"], "file": it["file"], "nRows": tab.get("nRows"),
                        "columns": [x["name"] for x in cols[1:]][:200], "time": cols[0]["name"]})
            if len(out) >= 60:
                break
        return {"signals": out}
