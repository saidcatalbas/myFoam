"""Update routes (Settings → "Güncellemeleri denetle"). Logic lives in updater.py.

  GET  /api/update/status    where the server runs from (exe / dev / source), no network
  POST /api/update/check     queries the release feed ONCE (user pressed the button)
  POST /api/update/install   downloads + verifies (SHA-256, size) + swaps myFoam.exe; body {tag} = the release shown
  POST /api/update/restart   the server exits with updater.RESTART_EXIT_CODE; myFoam.exe then restarts itself

POST only for everything that goes to the network or changes files: browsers must send the X-myFoam header for it
(CSRF guard in app.py), so another web page can't make myFoam download anything.
"""
from __future__ import annotations

import os
import threading

import updater as U

_lock = threading.Lock()


def register(A):
    def status_info():
        info = U.self_update_info(A.HERE)
        info.update(current=A.VERSION, feed=U.update_url(), automatic=False)
        return info

    @A.route("GET", "/api/update/status")
    def api_update_status(q, body):
        return status_info()

    @A.route("POST", "/api/update/check")
    def api_update_check(q, body):
        try:
            rel = U.fetch_release()
        except U.UpdateError as e:
            raise A.ApiError(502, f"Güncelleme denetlenemedi: {e}")
        res = U.summarize(rel, A.VERSION)
        res.update(status_info())
        return res

    @A.route("POST", "/api/update/install")
    def api_update_install(q, body):
        info = status_info()
        if not info["canInstall"]:
            raise A.ApiError(409, info.get("reason") or "Bu kurulumda otomatik güncelleme yapılamaz.")
        if not _lock.acquire(blocking=False):
            raise A.ApiError(409, "Bir güncelleme zaten indiriliyor.")
        try:
            # never trust what the page sends: fetch the release again and use only the feed's own data
            try:
                rel = U.fetch_release()
            except U.UpdateError as e:
                raise A.ApiError(502, f"Güncelleme denetlenemedi: {e}")
            s = U.summarize(rel, A.VERSION)
            want = str((body or {}).get("tag") or "")
            if want and want != s["tag"]:
                raise A.ApiError(409, f"Yayın değişti (şimdi {s['tag']}); yeniden denetleyin.")
            if not s["newer"]:
                raise A.ApiError(409, f"myFoam zaten güncel ({A.VERSION}).")
            if s["assetProblem"]:
                raise A.ApiError(409, s["assetProblem"])
            exe = info["exe"]
            try:
                tmp = U.download(U.pick_asset(rel), os.path.dirname(exe))
                old = U.install(tmp, exe)
            except U.UpdateError as e:
                raise A.ApiError(502, f"Güncelleme kurulamadı: {e}")
            print(f"[güncelleme] {A.VERSION} -> {s['latest']}: {exe} (eski: {old})", flush=True)
            return {"ok": True, "installed": s["latest"], "exe": exe, "old": old, "canRestart": info["canRestart"]}
        finally:
            _lock.release()

    @A.route("POST", "/api/update/restart")
    def api_update_restart(q, body):
        if not os.environ.get("MYFOAM_LAUNCHER_PID"):
            raise A.ApiError(409, "Yeniden başlatma yalnızca myFoam.exe ile mümkün: myFoam'u kapatıp yeniden açın.")
        busy = [j for j in A.JM.list() if j.get("status") in ("running", "queued")]
        if busy:
            raise A.ApiError(409, f"Çalışan {len(busy)} iş var: önce bitmelerini bekleyin ya da durdurun.")
        print("[güncelleme] yeniden başlatılıyor", flush=True)
        # answer first; the launcher sees the exit code and starts the (new) exe, which reuses this port
        threading.Timer(0.5, os._exit, args=(U.RESTART_EXIT_CODE,)).start()
        return {"ok": True, "restarting": True}
