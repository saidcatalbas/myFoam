"""Remote runs (SSH, optionally SLURM / PBS): routes and job steps. The logic lives in remote.py.

Routes
  GET  /api/remote/profiles               profiles (~/.myfoam/remote.json), ssh client, defaults
  POST /api/remote/profiles/save          {profile, oldName?}
  POST /api/remote/profiles/delete        {name}
  POST /api/remote/test                   {profile: name | object}           connection + OpenFOAM check
  POST /api/remote/script                 {case, profile, np?, solver?, remoteName?, includeMesh?}  run script preview
  POST /api/remote/submit                 same body (+ fresh)                 job: upload -> submit
  GET  /api/remote/jobs?case=             remote job records of the case (<case>/.myfoam/remote.json)
  POST /api/remote/status                 {case, id}                          state, log tail, residuals
  POST /api/remote/cancel                 {case, id}
  POST /api/remote/download               {case, id, times: latest|all, mesh?}   job: download results
  POST /api/remote/forget                 {case, id}                          drop the local record only
Job steps (A.JM.register_fn): remoteUpload, remoteSubmit, remoteDownload
A new submission into the same remote folder marks the older records of that folder "superseded": their status, cancel
and download are no longer answered from the folder (it holds the new run).
"""
from __future__ import annotations

import functools
import os
import time

import remote as RM


def register(A):
    def guard(fn):
        @functools.wraps(fn)
        def w(q, body):
            try:
                return fn(q, body or {})
            except RM.RemoteError as e:
                raise A.ApiError(400, e.msg, {"hint": e.hint, "detail": e.detail})
        return w

    def prof_from(body):
        p = body.get("profile")
        if isinstance(p, dict):
            return RM.normalize_profile(p)
        return RM.get_profile(str(p or ""))

    def case_info(c):
        try:
            solver = A.CS.summary(c).get("application")
        except Exception:  # noqa
            solver = None
        return {"name": RM.safe_name(os.path.basename(os.path.normpath(c))), "solver": solver,
                "hasMesh": RM.has_mesh(c), "regions": RM.regions(c), "meshSteps": [n for n, _ in RM.mesh_steps(c)]}

    def plan(c, body):
        prof = prof_from(body)
        info = case_info(c)
        solver = str(body.get("solver") or info["solver"] or "")
        if not solver:
            raise RM.RemoteError("Vakada çözücü yok (system/controlDict → application)")
        np_ = RM._int(body.get("np"), 1, 100000, "İşlemci sayısı", default=prof["np"])
        name = RM.safe_name(body.get("remoteName") or info["name"])
        rdir = RM.rjoin(prof["workdir"], name)
        want_mesh = body.get("includeMesh")
        include_mesh = info["hasMesh"] and (True if want_mesh is None else bool(want_mesh))
        mesh = [] if include_mesh else RM.mesh_steps(c)
        if not include_mesh and info["regions"]:
            raise RM.RemoteError("Çok bölgeli (CHT) vakada mesh yerelde hazırlanıp bölgelere ayrılmalı ve yüklenmeli")
        if not include_mesh and not mesh:
            raise RM.RemoteError("Vakada mesh yok ve uzakta mesh üretecek sözlük de yok (blockMeshDict / snappyHexMeshDict)")
        script = RM.build_run_script(prof, rdir, solver, np_, mesh, bool(info["regions"]), name, f"myFoam {A.VERSION}")
        return prof, {"profile": prof["name"], "remoteDir": rdir, "remoteName": name, "solver": solver, "np": np_,
                      "includeMesh": include_mesh, "meshSteps": [m[0] for m in mesh], "allRegions": bool(info["regions"]),
                      "scheduler": prof["scheduler"], "transport": RM.describe(prof), "script": script}

    def sync_decompose(case, n, out):
        """numberOfSubdomains = n in system/decomposeParDict (and the regions' own dicts), like local parallel runs."""
        for d in ["system"] + [os.path.join("system", r) for r in RM.regions(case)]:
            p = os.path.join(case, d, "decomposeParDict")
            rel = d.replace(os.sep, "/") + "/decomposeParDict"
            if not os.path.exists(p):
                if d == "system":
                    A.fd.write_text(p, A.fd.new_file_text("decomposeParDict", A.T.decompose_dict(n), location="system"))
                    out(f"[uzak] {rel} oluşturuldu ({n} parça, scotch)")
                continue
            doc = A.fd.load(p)
            changed = False
            if doc.get_text(["numberOfSubdomains"]) != str(n):
                doc.set(["numberOfSubdomains"], str(n))
                changed = True
            method = doc.get_text(["method"], "scotch")
            if method in ("simple", "hierarchical"):
                nn = doc.get_text(["coeffs", "n"]) or doc.get_text([method + "Coeffs", "n"]) or ""
                prod = 1
                for x in (nn.strip("()").split() if nn else []):
                    prod *= int(float(x))
                if prod != n:
                    doc.set(["method"], "scotch")
                    changed = True
            if changed:
                A.fd.save(doc)
                out(f"[uzak] {rel}: numberOfSubdomains = {n}")

    def live(rec):
        if rec.get("supersededBy"):
            raise RM.RemoteError("Bu kaydın uzak klasörü daha sonraki bir gönderimde yeniden kullanıldı",
                                 hint="yeni kaydı kullanın; bu kayıt yalnızca geçmiş içindir")
        return rec

    # ---- job steps -------------------------------------------------------------------------------------------
    def spec_body(spec):
        return {"profile": spec.get("profile"), "solver": spec.get("solver"), "np": spec.get("remoteNp"),
                "remoteName": spec.get("remoteName"), "includeMesh": spec.get("includeMesh")}

    def fn_upload(case, spec, out):
        prof, p = plan(case, spec_body(spec))
        out(f"[uzak] bağlantı: {p['transport']}")
        if p["np"] > 1:
            sync_decompose(case, p["np"], out)
        if p["meshSteps"]:
            out(f"[uzak] mesh uzakta üretilecek: {', '.join(p['meshSteps'])}")
        RM.upload(prof, case, p["remoteDir"], include_mesh=p["includeMesh"], fresh=spec.get("fresh", True), out=out)

    def fn_submit(case, spec, out):
        prof, p = plan(case, spec_body(spec))
        jid = RM.submit(prof, p["remoteDir"], p["script"])
        rec = RM.new_record(case, profile=prof["name"], prof=prof, host=prof["host"] or p["transport"],
                            remoteDir=p["remoteDir"], scheduler=prof["scheduler"], jobId=jid, solver=p["solver"],
                            np=p["np"], includeMesh=p["includeMesh"], meshOnRemote=bool(p["meshSteps"]))
        for old in RM.load_records(case):
            # the remote folder now holds the new run: older records of it must not show or download its files
            if old["id"] != rec["id"] and old.get("remoteDir") == rec["remoteDir"] and old.get("host") == rec["host"]                     and not old.get("supersededBy"):
                RM.update_record(case, old["id"], supersededBy=rec["id"], state="superseded")
        kind = {"none": "süreç", "slurm": "SLURM işi", "pbs": "PBS işi"}[prof["scheduler"]]
        out(f"[uzak] başlatıldı: {kind} {jid} · {p['remoteDir']} (kayıt {rec['id']})")

    def fn_download(case, spec, out):
        rec = live(RM.get_record(case, spec.get("id", "")))
        prof = RM.profile_for(rec)
        mesh = spec.get("mesh")
        if mesh is None:
            mesh = bool(rec.get("meshOnRemote")) or not RM.has_mesh(case)
        st = RM.download(prof, case, rec["remoteDir"], "all" if spec.get("times") == "all" else "latest", bool(mesh), out)
        A.CACHE.invalidate(case)
        RM.update_record(case, rec["id"], downloaded=time.time(), downloadedTimes=st["times"])

    A.JM.register_fn("remoteUpload", fn_upload)
    A.JM.register_fn("remoteSubmit", fn_submit)
    A.JM.register_fn("remoteDownload", fn_download)

    def submit_job(c, steps, title):
        try:
            return A.JM.submit(c, steps, title).info()
        except RuntimeError as e:
            raise A.ApiError(409, str(e))

    # ---- routes ----------------------------------------------------------------------------------------------
    @A.route("GET", "/api/remote/profiles")
    @guard
    def api_profiles(q, body):
        return {"profiles": RM.load_profiles(), "ssh": RM.ssh_exe(),
                "defaults": {"bashrc": RM.DEFAULT_BASHRC, "workdir": RM.DEFAULT_WORKDIR, "mpirun": RM.DEFAULT_MPI, "port": 22}}

    @A.route("POST", "/api/remote/profiles/save")
    @guard
    def api_profile_save(q, body):
        p = RM.save_profile(body.get("profile") or {}, body.get("oldName"))
        return {"profile": p, "profiles": RM.load_profiles()}

    @A.route("POST", "/api/remote/profiles/delete")
    @guard
    def api_profile_delete(q, body):
        return {"deleted": RM.delete_profile(str(body.get("name") or "")), "profiles": RM.load_profiles()}

    @A.route("POST", "/api/remote/test")
    @guard
    def api_test(q, body):
        return RM.test_connection(prof_from(body))

    @A.route("POST", "/api/remote/script")
    @guard
    def api_script(q, body):
        _, p = plan(A.need_case(body), body)
        return p

    @A.route("POST", "/api/remote/submit")
    @guard
    def api_submit(q, body):
        c = A.need_case(body)
        prof, p = plan(c, body)
        busy = [r for r in RM.load_records(c) if r.get("remoteDir") == p["remoteDir"] and r.get("profile") == prof["name"]
                and r.get("state") in RM.ACTIVE]
        if busy and not body.get("force"):
            raise RM.RemoteError(f"Bu uzak klasörde bitmemiş bir iş var ({busy[-1].get('jobId')}, {p['remoteDir']})",
                                 hint="önce durumunu yenileyin ya da iptal edin, ya da başka bir uzak ad seçin")
        spec = {"profile": prof["name"], "remoteName": p["remoteName"], "solver": p["solver"], "remoteNp": p["np"],
                "includeMesh": p["includeMesh"], "fresh": body.get("fresh", True) is not False}
        steps = [{"fn": "remoteUpload", "name": "uzak: yükle", **spec}, {"fn": "remoteSubmit", "name": "uzak: başlat", **spec}]
        return submit_job(c, steps, f"Uzakta çalıştır: {prof['name']} → {p['remoteDir']}")

    @A.route("GET", "/api/remote/jobs")
    @guard
    def api_jobs(q, body):
        c = A.need_case(q)
        jobs = [{k: v for k, v in r.items() if k != "prof"} for r in reversed(RM.load_records(c))]
        return {"jobs": jobs, "case": case_info(c)}

    @A.route("POST", "/api/remote/status")
    @guard
    def api_status(q, body):
        c = A.need_case(body)
        rec = RM.get_record(c, str(body.get("id") or ""))
        if rec.get("supersededBy"):
            return {"state": "superseded", "job": {k: v for k, v in rec.items() if k != "prof"},
                    "tail": "Bu kaydın uzak klasörü daha sonraki bir gönderimde yeniden kullanıldı; güncel durum ve sonuçlar yeni kayıttadır."}
        st = RM.status(RM.profile_for(rec), c, rec)
        upd = {"state": st["state"], "lastCheck": time.time()}
        if st.get("latestTime"):
            upd["latestTime"] = st["latestTime"]
        if st.get("step"):
            upd["step"] = st["step"]
        if st["state"] in RM.TERMINAL and not rec.get("ended"):
            upd["ended"] = time.time()
        rec = RM.update_record(c, rec["id"], **upd)
        return {**st, "job": {k: v for k, v in rec.items() if k != "prof"}}

    @A.route("POST", "/api/remote/cancel")
    @guard
    def api_cancel(q, body):
        c = A.need_case(body)
        rec = live(RM.get_record(c, str(body.get("id") or "")))
        r = RM.cancel(RM.profile_for(rec), rec)
        rec = RM.update_record(c, rec["id"], state="cancelled", ended=time.time())
        return {**r, "job": {k: v for k, v in rec.items() if k != "prof"}}

    @A.route("POST", "/api/remote/download")
    @guard
    def api_download(q, body):
        c = A.need_case(body)
        rec = live(RM.get_record(c, str(body.get("id") or "")))
        RM.profile_for(rec)
        times = "all" if body.get("times") == "all" else "latest"
        mesh = body.get("mesh")
        steps = [{"fn": "remoteDownload", "name": "uzak: sonuçları indir", "id": rec["id"], "times": times,
                  "mesh": None if mesh is None else bool(mesh)}]
        return submit_job(c, steps, f"Uzak sonuçları indir: {rec['remoteDir']}")

    @A.route("POST", "/api/remote/forget")
    @guard
    def api_forget(q, body):
        c = A.need_case(body)
        return {"forgotten": RM.forget_record(c, str(body.get("id") or ""))}
