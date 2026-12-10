"""Job runner: executes OpenFOAM utilities/solvers (serial or MPI) as pipelines,
streams logs and parsed monitor data to subscribers (SSE)."""

from __future__ import annotations

import itertools
import json
import os
import queue
import re
import shlex
import shutil
import signal
import subprocess
import threading
import time

import foamdict as fd
import logparse


class EventBus:
    def __init__(self):
        self.lock = threading.Lock()
        self.subs = set()

    def subscribe(self):
        q = queue.Queue(maxsize=2000)
        with self.lock:
            self.subs.add(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            self.subs.discard(q)

    def publish(self, ev):
        try:
            data = json.dumps(ev, separators=(",", ":"), default=str, allow_nan=False)
        except ValueError:
            data = json.dumps(ev, separators=(",", ":"), default=str).replace("NaN", "null").replace("-Infinity", "null").replace("Infinity", "null")
        with self.lock:
            subs = list(self.subs)
        for q in subs:
            try:
                q.put_nowait(data)
            except queue.Full:
                pass


BUS = EventBus()
_ids = itertools.count(1)

SOLVER_LIKE_SUFFIX = ("Foam",)
RECONSTRUCT_APPS = ("reconstructPar", "reconstructParMesh")
KEEP_LOGS = 5
JOB_FILE = os.path.join("logs", ".job.json")


def norm_case(c):
    """Comparable key for a case path (slashes, case, trailing separators)."""
    return os.path.normcase(os.path.abspath(c)) if c else c


def pid_alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            code = ctypes.c_ulong()
            ok = k.GetExitCodeProcess(h, ctypes.byref(code))
            k.CloseHandle(h)
            return bool(ok) and code.value == 259          # STILL_ACTIVE
        except Exception:  # noqa
            return False
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def proc_start_time(pid):
    """Creation time of a live process (Windows FILETIME / Linux clock ticks since boot), or None.

    Stored next to the pid in logs/.job.json: a pid alone could be reused by, or forged to point at, an unrelated
    process, which a re-attached "Stop" would then kill."""
    if not pid:
        return None
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return None
            ft = [wintypes.FILETIME() for _ in range(4)]
            ok = k.GetProcessTimes(h, *[ctypes.byref(x) for x in ft])
            k.CloseHandle(h)
            return (ft[0].dwHighDateTime << 32 | ft[0].dwLowDateTime) if ok else None
        except Exception:  # noqa
            return None
    try:
        with open(f"/proc/{int(pid)}/stat", encoding="utf-8", errors="replace") as f:
            return int(f.read().rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def kill_pid(pid):
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            pass
        return
    try:
        os.killpg(int(pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            os.kill(int(pid), signal.SIGTERM)
        except OSError:
            pass


def log_name_for(app, args, fn=None):
    """Log file name of a step. Post-processing runs of a solver (-postProcess / -func) must not overwrite the
    solver's own log (its residual history)."""
    if not app:
        return f"log.{fn}"
    args = [str(a) for a in (args or [])]
    if app.endswith("Foam") and ("-postProcess" in args or "-func" in args):
        func = ""
        if "-func" in args and args.index("-func") + 1 < len(args):
            func = re.sub(r"\W+", "_", args[args.index("-func") + 1].split("(")[0]).strip("_")
        elif "-dict" in args and args.index("-dict") + 1 < len(args):
            func = re.sub(r"\W+", "_", os.path.basename(args[args.index("-dict") + 1])).strip("_")
        return f"log.{app}.pp-{func}" if func else f"log.{app}.pp"
    return f"log.{app}"


def rotate_log(path, keep=KEEP_LOGS):
    """log.X -> log.X.1 (older ones shift up, only `keep` are kept)."""
    try:
        if not os.path.isfile(path) or os.path.getsize(path) < 200:
            return
        for i in range(keep, 0, -1):
            src = path if i == 1 else f"{path}.{i - 1}"
            dst = f"{path}.{i}"
            if os.path.exists(src):
                if i == keep and os.path.exists(dst):
                    os.remove(dst)
                os.replace(src, dst)
    except OSError:
        pass


def time_max(dirs):
    best = None
    for d in dirs or []:
        try:
            v = float(d)
        except ValueError:
            continue
        best = v if best is None or v > best else best
    return best


def processors_ahead(case):
    """True when processor*/ holds a time newer than anything reconstructed in the case root."""
    import polymesh
    proc = polymesh.time_dirs(os.path.join(case, "processor0")) if os.path.isdir(os.path.join(case, "processor0")) else []
    pt = time_max(proc)
    rt = time_max(polymesh.time_dirs(case))
    return pt is not None and (rt is None or pt > rt), pt, rt


class Step:
    def __init__(self, spec):
        self.spec = spec
        self.name = spec.get("name") or spec.get("app") or spec.get("fn", "step")
        self.app = spec.get("app")
        self.args = spec.get("args", [])
        if isinstance(self.args, str):
            self.args = shlex.split(self.args)
        self.np = int(spec.get("np") or 1)
        self.parallel = bool(spec.get("parallel")) and self.np > 1
        self.fn = spec.get("fn")
        self.log = spec.get("log") or log_name_for(self.app, self.args, self.fn)
        self.status = "pending"
        self.rc = None
        self.started = None
        self.ended = None
        self.monitor = logparse.LogMonitor(self.app)
        self.allow_fail = bool(spec.get("allowFail"))

    def info(self):
        return {"name": self.name, "app": self.app, "args": self.args, "np": self.np, "parallel": self.parallel,
                "fn": self.fn, "log": self.log, "status": self.status, "rc": self.rc,
                "started": self.started, "ended": self.ended, "note": getattr(self, "note", None)}


class Job:
    def __init__(self, mgr, case, steps, title=None):
        self.id = f"j{next(_ids)}"
        self.mgr = mgr
        self.case = case
        self.title = title or " → ".join(s.get("name") or s.get("app") or s.get("fn") for s in steps)
        self.steps = [Step(s) for s in steps]
        self.status = "queued"
        self.created = time.time()
        self.started = None
        self.ended = None
        self.current = -1
        self.proc = None
        self.stop_mode = None
        self.lock = threading.Lock()
        self.tail = []            # last lines of current step
        self.end_time = None
        self.start_time = None
        self.error = None
        self.orphan = False        # re-attached after a server restart (no process handle)
        self.pid = None
        self._orig_stopAt = None

    def info(self, full=False):
        d = {"id": self.id, "case": self.case, "title": self.title, "status": self.status,
             "created": self.created, "started": self.started, "ended": self.ended, "current": self.current,
             "steps": [s.info() for s in self.steps], "error": self.error,
             "endTime": self.end_time, "startTime": self.start_time, "orphan": self.orphan, "pid": self.pid}
        cur = self.cur_step()
        if cur is not None:
            m = cur.monitor
            d["lastTime"] = m.times[-1] if m.times else None
            d["phase"] = m.phase
            d["exec"] = m.exec[-1] if m.exec else None
        if full:
            d["monitor"] = cur.monitor.snapshot() if cur else None
        return d

    def cur_step(self):
        if 0 <= self.current < len(self.steps):
            return self.steps[self.current]
        return None


class JobManager:
    def __init__(self, foamenv):
        self.fe = foamenv
        self.jobs = {}
        self.order = []
        self.lock = threading.Lock()
        self.fns = {}
        self._recovered = set()

    def register_fn(self, name, fn):
        self.fns[name] = fn

    # ------------------------------------------------------------------
    # persisted state (logs/.job.json): lets a restarted server notice interrupted / still-running jobs
    def _persist(self, job):
        try:
            if job.pid and getattr(job, "pid_start", None) is None:
                job.pid_start = proc_start_time(job.pid)
            d = {"id": job.id, "title": job.title, "status": job.status, "hostPid": os.getpid(), "pid": job.pid,
                 "pidStart": getattr(job, "pid_start", None) if job.pid else None,
                 "current": job.current, "started": job.started, "ended": job.ended, "stopAtOrig": job._orig_stopAt,
                 "created": job.created, "endTime": job.end_time, "startTime": job.start_time,
                 "steps": [{"spec": s.spec, "status": s.status, "rc": s.rc, "started": s.started, "ended": s.ended,
                            "log": s.log} for s in job.steps]}
            p = os.path.join(job.case, JOB_FILE)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, default=str)
            os.replace(tmp, p)
        except Exception:  # noqa
            pass

    def _pub(self, job, final=False):
        self._persist(job)
        ev = {"type": "job", "job": job.info()}
        if final:
            ev["final"] = True
        BUS.publish(ev)

    @staticmethod
    def fix_leftover_stopat(case):
        """A crashed server can leave `stopAt writeNow` behind, which makes the next run stop at once."""
        try:
            cd = os.path.join(case, "system", "controlDict")
            doc = fd.load(cd)
            if doc.get_text(["stopAt"], "") == "writeNow":
                doc.set(["stopAt"], "endTime")
                fd.save(doc)
                return True
        except Exception:  # noqa
            pass
        return False

    def recover(self, case):
        """Look at logs/.job.json of a case once per server run: a job of an earlier server is either still alive
        (re-attach: it blocks a second run and can be stopped) or interrupted."""
        key = norm_case(case)
        if key in self._recovered:
            return
        self._recovered.add(key)
        p = os.path.join(case, JOB_FILE)
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if d.get("status") not in ("running", "queued") or d.get("hostPid") == os.getpid():
            return
        try:
            job = Job(self, case, [s["spec"] for s in d["steps"]], d.get("title"))
        except Exception:  # noqa
            return
        job.created = d.get("created") or job.created
        job.started, job.current = d.get("started"), d.get("current", -1)
        job.end_time, job.start_time = d.get("endTime"), d.get("startTime")
        job.pid = d.get("pid")
        job.pid_start = d.get("pidStart")
        job._orig_stopAt = d.get("stopAtOrig")
        for st, sd in zip(job.steps, d["steps"]):
            st.status, st.rc, st.started, st.ended = sd.get("status", "pending"), sd.get("rc"), sd.get("started"), sd.get("ended")
            st.log = sd.get("log") or st.log
        # re-attach only to the very process this file recorded (same pid AND same creation time)
        alive = (pid_alive(job.pid) and job.pid != os.getpid() and job.pid_start is not None
                 and proc_start_time(job.pid) == job.pid_start)
        if not alive:
            job.pid = None
        with self.lock:
            self.jobs[job.id] = job
            self.order.append(job.id)
        if alive:
            job.orphan = True
            job.status = "running"
            threading.Thread(target=self._watch_orphan, args=(job,), daemon=True).start()
        else:
            self._finish_interrupted(job)
        self._persist(job)

    def _finish_interrupted(self, job):
        for st in job.steps:
            if st.status in ("running", "pending"):
                st.status = "interrupted" if st.status == "running" else "skipped"
        job.status = "interrupted"
        job.ended = job.ended or time.time()
        job.error = "Sunucu yeniden başlatıldı / süreç beklenmedik şekilde sonlandı; iş yarıda kaldı."
        self._restore_stopat(job)
        self.fix_leftover_stopat(job.case)

    def _watch_orphan(self, job):
        """Re-attached job: follow its log file until the process is gone."""
        st = job.cur_step()
        logp = os.path.join(job.case, "logs", st.log) if st else None
        pos = 0
        pending = ""
        while pid_alive(job.pid):
            try:
                if logp and os.path.isfile(logp):
                    with open(logp, "rb") as f:
                        f.seek(pos)
                        data = f.read(4_000_000)
                    if data:
                        pos += len(data)
                        pending += data.decode("utf-8", errors="replace")
                        lines = pending.split("\n")
                        pending = lines.pop()
                        st.monitor.feed(lines)
                        BUS.publish({"type": "monitor", "job": job.id, "step": job.current, "data": st.monitor.delta()})
            except OSError:
                pass
            time.sleep(1.0)
        if st:
            st.monitor.finish()
            st.status = "stopped" if job.stop_mode else "done"
            st.ended = time.time()
        job.orphan = False
        job.ended = time.time()
        job.status = "stopped" if job.stop_mode else "interrupted"
        job.error = "Sunucu yeniden başlatılmıştı; iş bağımsız tamamlandı. Kalan adımlar (ör. reconstructPar) çalıştırılmadı."
        for x in job.steps:
            if x.status == "pending":
                x.status = "skipped"
        self._restore_stopat(job)
        self._pub(job, final=True)

    def _restore_stopat(self, job):
        if job._orig_stopAt:
            try:
                cd = os.path.join(job.case, "system", "controlDict")
                doc = fd.load(cd)
                doc.set(["stopAt"], job._orig_stopAt)
                fd.save(doc)
            except Exception:  # noqa
                pass
            job._orig_stopAt = None

    # ------------------------------------------------------------------
    def submit(self, case, steps, title=None):
        self.recover(case)
        key = norm_case(case)
        job = Job(self, case, steps, title)
        with self.lock:
            # one running job per case
            for j in self.jobs.values():
                if norm_case(j.case) == key and j.status in ("running", "queued"):
                    raise RuntimeError(f"Bu vakada zaten çalışan bir iş var ({j.title}{', pid ' + str(j.pid) if j.pid else ''}"
                                       f"{' — önceki sunucudan kalma' if j.orphan else ''}). İkinci bir çözücü başlatılmaz: "
                                       "önce 'Yaz ve durdur' veya 'Öldür' ile durdurun.")
            self.jobs[job.id] = job
            self.order.append(job.id)
            if len(self.order) > 200:
                old = self.order.pop(0)
                self.jobs.pop(old, None)
        fixed = self.fix_leftover_stopat(case)
        t = threading.Thread(target=self._run, args=(job,), daemon=True)
        t.start()
        self._pub(job)
        if fixed:
            BUS.publish({"type": "log", "job": job.id, "step": 0,
                         "text": "[myFoam] controlDict'te önceki oturumdan kalan 'stopAt writeNow' bulundu → endTime yapıldı\n"})
        return job

    def list(self, case=None):
        if case:
            self.recover(case)
        with self.lock:
            js = [self.jobs[i] for i in reversed(self.order) if i in self.jobs]
        if case:
            key = norm_case(case)
            js = [j for j in js if norm_case(j.case) == key]
        return [j.info() for j in js]

    def get(self, jid):
        return self.jobs.get(jid)

    def running_for(self, case):
        self.recover(case)
        key = norm_case(case)
        for j in self.jobs.values():
            if norm_case(j.case) == key and j.status in ("running", "queued"):
                return j
        return None

    @staticmethod
    def _save_noticeably(doc, path):
        """Save controlDict so a running solver notices it. OpenFOAM (timeStamp file monitoring) only treats a file as
        modified when its mtime is more than fileModificationSkew (10 s by default) newer than the one it last read: a
        writeNow written within 10 s of the previous controlDict edit (e.g. right after the run started) was never
        seen and the solver ran on until the kill timeout. Push the mtime past that window."""
        try:
            prev = os.path.getmtime(path)
        except OSError:
            prev = 0.0
        fd.save(doc)
        try:
            t = max(time.time(), prev + 12.0)
            os.utime(path, (t, t))
        except OSError:
            pass

    # ------------------------------------------------------------------
    def stop(self, jid, mode="write"):
        job = self.jobs.get(jid)
        if not job:
            return False
        job.stop_mode = mode
        step = job.cur_step()
        proc = job.proc
        if job.orphan:
            # re-attached job: no process handle, only a pid
            if mode == "write" and step is not None and step.app and step.app.endswith("Foam"):
                try:
                    cd = os.path.join(job.case, "system", "controlDict")
                    doc = fd.load(cd)
                    if not job._orig_stopAt:
                        cur = doc.get_text(["stopAt"], "endTime")
                        job._orig_stopAt = cur if cur != "writeNow" else "endTime"
                    doc.set(["stopAt"], "writeNow")
                    self._save_noticeably(doc, cd)
                    self._persist(job)
                    pid = job.pid
                    threading.Thread(target=lambda: (time.sleep(60), pid_alive(pid) and kill_pid(pid)), daemon=True).start()
                    return True
                except Exception:  # noqa
                    pass
            kill_pid(job.pid)
            return True
        if mode == "write" and step is not None and step.app and step.app.endswith("Foam") and proc is not None:
            # graceful: ask solver to write and stop (runTimeModifiable)
            try:
                cd = os.path.join(job.case, "system", "controlDict")
                doc = fd.load(cd)
                if not job._orig_stopAt:   # a second click must not remember "writeNow" as the original value
                    cur = doc.get_text(["stopAt"], "endTime")
                    job._orig_stopAt = cur if cur != "writeNow" else "endTime"
                doc.set(["stopAt"], "writeNow")
                self._save_noticeably(doc, cd)
                self._persist(job)
                BUS.publish({"type": "log", "job": job.id, "text": "\n[myFoam] stopAt writeNow ayarlandı — çözücü bir sonraki adımda yazıp duracak...\n"})
                threading.Thread(target=self._kill_later, args=(job, proc, 60), daemon=True).start()
                return True
            except Exception as e:  # noqa
                BUS.publish({"type": "log", "job": job.id, "text": f"\n[myFoam] writeNow ayarlanamadı ({e}); işlem sonlandırılıyor\n"})
        self._terminate(proc)
        return True

    def _kill_later(self, job, proc, timeout):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if proc.poll() is not None:
                return
            time.sleep(0.5)
        self._terminate(proc)

    @staticmethod
    def _terminate(proc):
        if proc is None or proc.poll() is not None:
            return
        if os.name == "nt":
            # Ctrl-Break to the process group (OpenFOAM writes nothing on it, but exits cleanly), then kill the tree
            try:
                os.kill(proc.pid, signal.CTRL_BREAK_EVENT)
            except (OSError, AttributeError):
                pass
            for _ in range(30):
                if proc.poll() is not None:
                    return
                time.sleep(0.1)
            try:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=20,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.TimeoutExpired):
                pass
            try:
                proc.kill()
            except OSError:
                pass
            return
        try:
            os.killpg(proc.pid, signal.SIGINT)
        except (ProcessLookupError, PermissionError):
            pass
        for _ in range(30):
            if proc.poll() is not None:
                return
            time.sleep(0.1)
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        for _ in range(30):
            if proc.poll() is not None:
                return
            time.sleep(0.1)
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    # ------------------------------------------------------------------
    def _run(self, job: Job):
        job.status = "running"
        job.started = time.time()
        logs_dir = os.path.join(job.case, "logs")
        os.makedirs(logs_dir, exist_ok=True)
        self._pub(job)
        self._sync_decomposition(job)
        self._sync_region_decomposition(job)
        ok = True
        for i, step in enumerate(job.steps):
            # after "write and stop" of a parallel solver the results are still in processor*: reconstruct them anyway
            wants_recon = (job.stop_mode == "write" and step.app in RECONSTRUCT_APPS
                           and any(x.parallel and x.status in ("done", "stopped") for x in job.steps[:i]))
            if job.stop_mode and not wants_recon:
                step.status = "skipped"
                continue
            job.current = i
            if step.app == "decomposePar" and step.spec.get("smart"):
                skip, note = self._smart_decompose(job, step)
                if skip:
                    step.status, step.note = "skipped", note
                    self._emit(job, f"[myFoam] {note}\n")
                    self._pub(job)
                    continue
            step.status = "running"
            step.started = time.time()
            self._pub(job)
            try:
                if step.fn:
                    rc = self._run_fn(job, step, logs_dir)
                else:
                    rc = self._run_proc(job, step, logs_dir)
            except Exception as e:  # noqa
                rc = -1
                job.error = f"{step.name}: {e}"
                self._emit(job, f"\n[myFoam] HATA: {e}\n")
            step.rc = rc
            step.ended = time.time()
            step.monitor.finish()
            if rc == 0:
                step.status = "done"
            elif job.stop_mode and not wants_recon:
                step.status = "stopped"
            else:
                step.status = "failed"
            self._pub(job)
            # a write-stopped solver that had to be killed (rc != 0) still leaves its last writes in processor*:
            # keep going so the reconstruct step can run (all other steps are skipped by the stop check above)
            if rc != 0 and not step.allow_fail and not (job.stop_mode == "write" and step.status == "stopped"):
                ok = False
                break
        # restore stopAt if modified
        self._restore_stopat(job)
        job.ended = time.time()
        if job.stop_mode:
            job.status = "stopped"
        else:
            job.status = "done" if ok else "failed"
        self._pub(job, final=True)

    def _smart_decompose(self, job, step):
        """Resume safety: never wipe processor* times that are newer than the reconstructed ones."""
        try:
            sf = fd.load(os.path.join(job.case, "system", "controlDict")).get_text(["startFrom"], "startTime")
        except Exception:  # noqa
            sf = "startTime"
        if sf != "latestTime":
            return False, None
        ahead, pt, rt = processors_ahead(job.case)
        nproc = len([d for d in os.listdir(job.case) if re.fullmatch(r"processor\d+", d)])
        if ahead and nproc == step.np:
            return True, (f"processor* içinde t={pt:g} var (birleştirilmiş en son zaman: {rt if rt is not None else 'yok'}): "
                          "yeniden ayrıştırma atlandı, kaldığı yerden devam edilecek")
        if rt and rt > 0 and "-latestTime" not in step.args:
            step.args = list(step.args) + ["-latestTime"]
        return False, None

    def _sync_decomposition(self, job):
        """Make decomposeParDict agree with the requested number of MPI ranks."""
        par = [s for s in job.steps if s.parallel]
        nreq = [int(s.spec.get("np")) for s in job.steps if s.app == "decomposePar" and s.spec.get("np")]
        n = par[0].np if par else (nreq[0] if nreq else None)
        if not n:
            return
        p = os.path.join(job.case, "system", "decomposeParDict")
        try:
            if not os.path.exists(p):
                import templates
                fd.write_text(p, fd.new_file_text("decomposeParDict", templates.decompose_dict(n), location="system"))
                self._emit(job, f"[myFoam] decomposeParDict oluşturuldu ({n} parça, scotch)\n")
                return
            doc = fd.load(p)
            changed = False
            if doc.get_text(["numberOfSubdomains"]) != str(n):
                doc.set(["numberOfSubdomains"], str(n))
                changed = True
            method = doc.get_text(["method"], "scotch")
            if method in ("simple", "hierarchical"):
                nn = doc.get_text(["coeffs", "n"]) or doc.get_text([method + "Coeffs", "n"]) or ""
                nums = [int(float(x)) for x in nn.strip("()").split()] if nn else []
                prod = 1
                for x in nums:
                    prod *= x
                if prod != n:
                    doc.set(["method"], "scotch")
                    changed = True
                    self._emit(job, f"[myFoam] {method} bölme sayıları ({nn}) {n} ile uyuşmuyor → method scotch yapıldı\n")
            if changed:
                fd.save(doc)
                self._emit(job, f"[myFoam] decomposeParDict numberOfSubdomains = {n}\n")
        except Exception as e:  # noqa
            self._emit(job, f"[myFoam] decomposeParDict güncellenemedi: {e}\n")

    def _sync_region_decomposition(self, job):
        """Multi-region case: decomposePar -allRegions wants a decomposeParDict in every system/<region> folder."""
        if not any(s.parallel or s.app in ("decomposePar", "redistributePar") for s in job.steps):
            return
        try:
            import cht
            names = cht.sync_decompose(job.case)
            if names:
                self._emit(job, "[myFoam] bölge decomposeParDict dosyaları yazıldı: " + ", ".join(names) + "\n")
        except Exception as e:  # noqa
            self._emit(job, f"[myFoam] bölge decomposeParDict dosyaları yazılamadı: {e}\n")

    def _emit(self, job, text):
        BUS.publish({"type": "log", "job": job.id, "step": job.current, "text": text})

    def _run_fn(self, job, step, logs_dir):
        fn = self.fns.get(step.fn)
        if not fn:
            raise RuntimeError(f"bilinmeyen işlem {step.fn}")
        logp = os.path.join(logs_dir, step.log)
        with open(logp, "w") as lf:
            def out(msg):
                lf.write(msg + "\n")
                lf.flush()
                step.monitor.feed([msg])
                self._emit(job, msg + "\n")
            fn(job.case, step.spec, out)
        return 0

    def _command(self, step):
        exe = step.app
        if step.parallel:
            if os.name == "nt":
                import foamenv
                mpiexec = shutil.which("mpiexec", path=foamenv.mpi_env(self.fe.env).get("PATH", "")) or "mpiexec"
                full = self.fe.resolve([exe])[0]
                # single machine: shared memory only (no TCP listeners → no firewall prompt), busy-poll progress
                return [mpiexec, "-n", str(step.np), "-env", "MSMPI_DISABLE_SOCK", "1",
                        "-env", "MSMPI_PROGRESS_SPIN_LIMIT", "100000000", full, "-parallel"] + list(step.args)
            mpirun = shutil.which("mpirun", path=self.fe.env.get("PATH", "")) or "mpirun"
            cmd = [mpirun, "-np", str(step.np), "--oversubscribe", exe, "-parallel"] + list(step.args)
            if os.geteuid() == 0:
                cmd.insert(1, "--allow-run-as-root")
            return cmd
        return self.fe.resolve([exe] + list(step.args))

    def _run_proc(self, job, step, logs_dir):
        cmd = self._command(step)
        logp = os.path.join(logs_dir, step.log)
        # read time controls for progress reporting
        if step.app and step.app.endswith("Foam"):
            try:
                doc = fd.load(os.path.join(job.case, "system", "controlDict"))
                job.end_time = float(doc.get_text(["endTime"], "nan"))
                job.start_time = float(doc.get_text(["startTime"], "0"))
                if doc.get_text(["startFrom"], "") == "latestTime":
                    import polymesh
                    tds = polymesh.time_dirs(job.case) or polymesh.time_dirs(os.path.join(job.case, "processor0"))
                    if tds:
                        job.start_time = float(tds[-1])
                BUS.publish({"type": "job", "job": job.info()})
            except Exception:  # noqa
                pass
        # keep earlier solver logs (resume / rerun) so the residual history is not lost
        if step.app and step.app.endswith("Foam") and "-postProcess" not in step.args and not step.spec.get("log"):
            rotate_log(logp)
        header = f"[myFoam] $ {' '.join(shlex.quote(c) for c in cmd)}\n[myFoam] dizin: {job.case}\n"
        self._emit(job, header)
        import foamenv
        env = dict(foamenv.mpi_env(self.fe.env) if step.parallel else self.fe.env)
        env["FOAM_CASE"] = job.case
        env["PWD"] = job.case
        with open(logp, "wb") as lf:
            lf.write(header.encode())
            proc = subprocess.Popen(cmd, cwd=job.case, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, bufsize=0, **popen_group())
            job.proc = proc
            job.pid = proc.pid
            job.pid_start = proc_start_time(proc.pid)
            self._persist(job)
            buf = []
            pending = ""
            last_flush = time.time()
            last_delta = 0
            fd_ = proc.stdout.fileno()
            while True:
                try:
                    chunk = os.read(fd_, 65536)
                except OSError:
                    chunk = b""
                if not chunk:
                    break
                lf.write(chunk)
                text = chunk.decode("utf-8", errors="replace")
                buf.append(text)
                pending += text
                if "\n" in pending:
                    lines = pending.split("\n")
                    pending = lines.pop()
                    step.monitor.feed(lines)
                now = time.time()
                if now - last_flush > 0.2:
                    lf.flush()
                    self._emit(job, "".join(buf))
                    buf = []
                    last_flush = now
                    if now - last_delta > 0.5:
                        BUS.publish({"type": "monitor", "job": job.id, "step": job.current, "data": step.monitor.delta()})
                        last_delta = now
            if pending:
                step.monitor.feed([pending])
            rc = proc.wait()
            if buf:
                self._emit(job, "".join(buf))
            BUS.publish({"type": "monitor", "job": job.id, "step": job.current, "data": step.monitor.delta()})
            tail = f"\n[myFoam] {step.name} bitti (çıkış kodu {rc}, {time.time() - step.started:.1f} s)\n"
            lf.write(tail.encode())
            self._emit(job, tail)
        job.proc = None
        job.pid = None
        if rc < 0:
            step.monitor.signals.append({"line": step.monitor.nlines, "text": f"Signal {-rc} ({_signame(-rc)})"})
        return rc


def popen_group():
    """Popen kwargs: own process group (stoppable as a whole), no console window on Windows."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {"start_new_session": True}


def no_window():
    """Popen/run kwargs that keep a console window from flashing up on Windows."""
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}


def _signame(n):
    try:
        return signal.Signals(n).name
    except ValueError:
        return str(n)
