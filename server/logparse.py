"""Incremental OpenFOAM log monitor: residuals, Courant, continuity, timing,
bounding, fieldMinMax locations, fatal errors, mesher progress."""

from __future__ import annotations

import re

R_TIME = re.compile(r"^Time = ([-+0-9.eE]+)s?\s*$")
R_RES = re.compile(r"^(?:\[\d+\]\s*)?(\w+):\s+Solving for (\S+), Initial residual = ([-+0-9.eEna]+), "
                   r"Final residual = ([-+0-9.eEna]+), No Iterations (\d+)")
R_CO = re.compile(r"^(Interface )?Courant Number mean: ([-+0-9.eE]+) max: ([-+0-9.eE]+)")
R_CO2 = re.compile(r"^Mean and max Courant Numbers = ([-+0-9.eE]+) ([-+0-9.eE]+)")
R_DT = re.compile(r"^deltaT = ([-+0-9.eE]+)")
R_CONT = re.compile(r"time step continuity errors : sum local = ([-+0-9.eE]+), global = ([-+0-9.eE]+), cumulative = ([-+0-9.eE]+)")
R_EXEC = re.compile(r"^ExecutionTime = ([-+0-9.eE]+) s\s+ClockTime = ([-+0-9.eE]+) s")
R_BOUND = re.compile(r"^bounding (\S+), min: ([-+0-9.eE]+) max: ([-+0-9.eE]+) average: ([-+0-9.eE]+)")
R_MINMAX = re.compile(r"^\s+(min|max)\((.+?)\) = ([-+0-9.eE]+) in cell (\d+) at location \(([^)]*)\)(?: on processor (\d+))?")
R_REGION = re.compile(r"^Solving for (?:fluid|solid) region (\S+)")
R_CONVERGED = re.compile(r"(SIMPLE|PIMPLE|PISO)?\s*solution converged in (\d+) iterations|reached convergence criteria")
R_FATAL = re.compile(r"--> FOAM FATAL (IO )?ERROR")
R_WARN = re.compile(r"--> FOAM Warning")
R_CELLS = re.compile(r"^\s*(?:nCells|cells):\s*(\d+)")
R_SNAPPY_PHASE = re.compile(r"^(Refinement phase|Surface refinement iteration|Shell refinement iteration|Snapping|Morph iteration|Layer addition|Adding \d+ layers|Doing final balancing|Mesh ([\w\s]+) in = )")
R_LAYER_ROW = re.compile(r"^(\S+)\s+(\d+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s*$")
R_SIGFPE = re.compile(r"(Floating point exception|sigFpe|Segmentation fault|sigSegv|Killed|Aborted)")
R_RANK = re.compile(r"^\[\d+\] ?")


class LogMonitor:
    """Feed lines with feed(); call snapshot() / delta() for UI updates."""

    MAX_POINTS = 200000

    def __init__(self, app=None):
        self.app = app
        self.times = []           # list of time values (one per "Time =")
        self.res = {}             # field -> list of [timeIndex, initialResidual]
        self.iters = {}           # field -> list of [timeIndex, nIterations]
        self.co = []              # [tIndex, mean, max]
        self.ico = []             # interface courant
        self.dt = []              # [tIndex, deltaT]
        self.cont = []            # [tIndex, local, global, cumulative]
        self.exec = []            # [tIndex, exec, clock]
        self.bounding = {}        # field -> count
        self.bounding_last = {}   # field -> (time, min, max)
        self.minmax = {}          # "max(mag(U))" -> latest {value, cell, loc, time}
        self.minmax_hist = {}     # same key -> [[t, value]]
        self.fatal = []           # list of {"start": line, "text": str}
        self.warnings = []        # list of {line, text}
        self.signals = []         # sigFpe etc {line, text}
        self.converged = None
        self.ended = False
        self.nlines = 0
        self.cells = None
        self.phase = None
        self.layer_table = []
        self.region = None
        self._seen = set()        # fields solved in current time step
        self._fatal_buf = None
        self._warn_buf = None
        self._in_layer_table = False
        self._d_mark = {"times": 0, "res": {}, "co": 0, "dt": 0, "cont": 0, "exec": 0}
        self.last_lines = []

    @property
    def tindex(self):
        return len(self.times) - 1

    def feed(self, chunk_lines):
        for line in chunk_lines:
            self._line(line.rstrip("\r\n"))

    def _line(self, line):
        self.nlines += 1
        ln = self.nlines
        if line.startswith("[") and "]" in line[:7]:
            m = R_RANK.match(line)
            if m:
                line = line[m.end():]
        if line.startswith("trapFpe") or line.startswith("fileModificationChecking"):
            return
        self.last_lines.append(line)
        if len(self.last_lines) > 60:
            del self.last_lines[:20]
        # fatal error block capture
        if self._fatal_buf is not None:
            self._fatal_buf.append(line)
            if line.startswith("FOAM exiting") or line.startswith("FOAM aborting") or len(self._fatal_buf) > 400:
                self.fatal.append({"line": self._fatal_start, "text": "\n".join(self._fatal_buf)})
                self._fatal_buf = None
            return
        if R_FATAL.search(line):
            self._fatal_buf = [line]
            self._fatal_start = ln
            return
        if self._warn_buf is not None:
            if line.strip() == "" and len(self._warn_buf) > 1:
                if len(self.warnings) < 200:
                    self.warnings.append({"line": self._warn_start, "text": "\n".join(self._warn_buf)})
                self._warn_buf = None
            else:
                self._warn_buf.append(line)
                if len(self._warn_buf) > 30:
                    self._warn_buf = None
            return
        if R_WARN.search(line):
            self._warn_buf = [line]
            self._warn_start = ln
            return
        if not line:
            return
        c0 = line[0]
        if c0 == "T":
            m = R_TIME.match(line)
            if m:
                try:
                    self.times.append(float(m.group(1)))
                except ValueError:
                    self.times.append(float(len(self.times)))
                self._seen = set()
                return
        m = R_RES.match(line)
        if m:
            solver, field = m.group(1), m.group(2)
            if solver == "diagonal":
                return
            if self.region:
                field = f"{field}@{self.region}"
            if field in self._seen:
                return
            self._seen.add(field)
            try:
                r0 = float(m.group(3))
            except ValueError:
                r0 = float("nan")
            ti = max(self.tindex, 0)
            self.res.setdefault(field, []).append([ti, r0])
            self.iters.setdefault(field, []).append([ti, int(m.group(5))])
            return
        if c0 in "CIM":
            m = R_CO.match(line)
            if m:
                target = self.ico if m.group(1) else self.co
                target.append([max(self.tindex + 1, 0), float(m.group(2)), float(m.group(3))])
                return
            m = R_CO2.match(line)
            if m:
                self.co.append([max(self.tindex + 1, 0), float(m.group(1)), float(m.group(2))])
                return
        if c0 == "d":
            m = R_DT.match(line)
            if m:
                self.dt.append([max(self.tindex + 1, 0), float(m.group(1))])
                return
        if c0 == "t":
            m = R_CONT.search(line)
            if m:
                self.cont.append([max(self.tindex, 0), float(m.group(1)), float(m.group(2)), float(m.group(3))])
                return
        if c0 == "E":
            m = R_EXEC.match(line)
            if m:
                self.exec.append([max(self.tindex, 0), float(m.group(1)), float(m.group(2))])
                return
            if line.strip() == "End":
                self.ended = True
                return
        if c0 == "b":
            m = R_BOUND.match(line)
            if m:
                f = m.group(1)
                self.bounding[f] = self.bounding.get(f, 0) + 1
                self.bounding_last[f] = {"time": self.times[-1] if self.times else None,
                                         "min": float(m.group(2)), "max": float(m.group(3)), "line": ln}
                return
        if c0 == " ":
            m = R_MINMAX.match(line)
            if m:
                key = f"{m.group(1)}({m.group(2)})"
                loc = [float(x) for x in m.group(5).split()]
                t = self.times[-1] if self.times else 0.0
                self.minmax[key] = {"value": float(m.group(3)), "cell": int(m.group(4)), "location": loc,
                                    "time": t, "proc": int(m.group(6)) if m.group(6) else None}
                h = self.minmax_hist.setdefault(key, [])
                h.append([t, float(m.group(3))])
                if len(h) > 5000:
                    del h[:1000]
                return
            if self._in_layer_table:
                mm = R_LAYER_ROW.match(line.strip())
                if mm:
                    self.layer_table.append({"patch": mm.group(1), "faces": int(mm.group(2)),
                                             "layers": float(mm.group(3)), "thickness": float(mm.group(4)),
                                             "percent": float(mm.group(5))})
                    return
        if line.startswith("Solving for ") and ("region" in line):
            m = R_REGION.match(line)
            if m:
                self.region = m.group(1)
                return
        m = R_SIGFPE.search(line)
        if m and ("#" in line or "exception" in line.lower() or "fault" in line.lower() or line.strip() in ("Killed", "Aborted")):
            if len(self.signals) < 50:
                self.signals.append({"line": ln, "text": line.strip()})
            return
        if "converged in" in line or "reached convergence criteria" in line:
            m = re.search(r"converged in (\d+)", line)
            self.converged = {"line": ln, "iterations": int(m.group(1)) if m else None, "text": line.strip()}
            return
        # meshers
        m = R_SNAPPY_PHASE.match(line)
        if m:
            self.phase = line.strip()[:80]
            return
        if line.startswith("patch") and "faces" in line and "layers" in line:
            self._in_layer_table = True
            self.layer_table = []
            return
        if self._in_layer_table and line.startswith("-----"):
            return
        if self._in_layer_table and not line.strip():
            self._in_layer_table = False
        m = R_CELLS.match(line)
        if m:
            self.cells = int(m.group(1))
            return
        if line.startswith("Mesh") and "cells:" in line:
            mm = re.search(r"cells:(\d+)", line.replace(" ", ""))
            if mm:
                self.cells = int(mm.group(1))

    def finish(self):
        if self._fatal_buf is not None:
            self.fatal.append({"line": self._fatal_start, "text": "\n".join(self._fatal_buf)})
            self._fatal_buf = None
        if self._warn_buf is not None:
            self.warnings.append({"line": self._warn_start, "text": "\n".join(self._warn_buf)})
            self._warn_buf = None

    # ------------------------------------------------------------------
    def snapshot(self, decimate=6000):
        def dec(lst):
            if len(lst) <= decimate:
                return lst
            step = len(lst) / decimate
            return [lst[int(i * step)] for i in range(decimate)] + [lst[-1]]
        return {
            "app": self.app, "times": dec(self.times) if len(self.times) <= decimate else None,
            "nTimes": len(self.times), "lastTime": self.times[-1] if self.times else None,
            "res": {k: dec(v) for k, v in self.res.items()},
            "co": dec(self.co), "ico": dec(self.ico), "dt": dec(self.dt), "cont": dec(self.cont),
            "exec": self.exec[-1] if self.exec else None,
            "bounding": self.bounding, "boundingLast": self.bounding_last,
            "minmax": self.minmax, "fatal": self.fatal[-3:], "warnings": self.warnings[-20:],
            "nWarnings": len(self.warnings), "signals": self.signals[-5:], "converged": self.converged,
            "ended": self.ended, "cells": self.cells, "phase": self.phase, "layers": self.layer_table,
            "timeValues": self._time_values(decimate),
        }

    def _time_values(self, decimate):
        # map tIndex -> time for x-axis in transient plots
        # kept complete (up to 300k steps): the residual points carry the real step index, so xOf(i) must be exact
        return self.times if len(self.times) <= 300000 else self.times[::len(self.times) // 300000 + 1]

    def delta(self):
        """Return new data since last delta() call (for live streaming)."""
        mk = self._d_mark
        out = {"lastTime": self.times[-1] if self.times else None, "nTimes": len(self.times)}
        nt = len(self.times)
        if nt > mk["times"]:
            out["times"] = [[i, self.times[i]] for i in range(mk["times"], nt)][-2000:]
            mk["times"] = nt
        res = {}
        for f, lst in self.res.items():
            a = mk["res"].get(f, 0)
            if len(lst) > a:
                res[f] = lst[a:][-2000:]
                mk["res"][f] = len(lst)
        if res:
            out["res"] = res
        for key in ("co", "dt", "cont"):
            lst = getattr(self, key)
            a = mk[key]
            if len(lst) > a:
                out[key] = lst[a:][-2000:]
                mk[key] = len(lst)
        if self.exec:
            out["exec"] = self.exec[-1]
        if self.minmax:
            out["minmax"] = self.minmax
        if self.bounding:
            out["bounding"] = self.bounding
        if self.phase:
            out["phase"] = self.phase
        if self.cells:
            out["cells"] = self.cells
        if self.fatal:
            out["fatal"] = self.fatal[-1:]
        return out


def parse_log_file(path, app=None, max_bytes=200_000_000):
    mon = LogMonitor(app)
    with open(path, "r", errors="replace") as f:
        mon.feed(f)
    mon.finish()
    return mon


# ---------------------------------------------------------------------------
# cached / incremental parsing of log files (a 40 MB log takes ~10 s to parse from scratch)
# ---------------------------------------------------------------------------
import os  # noqa: E402
import threading  # noqa: E402

_CACHE = {}          # path -> {"size", "mtime", "off", "mon"}
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 8


def _pending_snapshot(mon):
    snap = mon.snapshot()
    if mon._fatal_buf is not None:
        snap["fatal"] = (snap["fatal"] + [{"line": mon._fatal_start, "text": "\n".join(mon._fatal_buf)}])[-3:]
    if mon._warn_buf is not None:
        snap["warnings"] = (snap["warnings"] + [{"line": mon._warn_start, "text": "\n".join(mon._warn_buf)}])[-20:]
    return snap


def cached_snapshot(path, app=None):
    """Snapshot of a log file. Results are cached by (path, size, mtime); a log that only grew is continued from the
    byte offset where the previous parse stopped (complete lines only)."""
    st = os.stat(path)
    with _CACHE_LOCK:
        ent = _CACHE.get(path)
        if ent and (ent["app"] != app or st.st_size < ent["off"]):
            ent = None
        if ent is None:
            ent = {"size": -1, "mtime": 0, "off": 0, "mon": LogMonitor(app), "app": app, "lock": threading.Lock()}
            _CACHE[path] = ent
            while len(_CACHE) > _CACHE_MAX:
                _CACHE.pop(next(iter(_CACHE)))
        else:
            _CACHE[path] = _CACHE.pop(path)      # LRU
    with ent["lock"]:
        if ent["size"] != st.st_size or ent["mtime"] != st.st_mtime:
            with open(path, "rb") as f:
                f.seek(ent["off"])
                data = f.read()
            cut = data.rfind(b"\n") + 1
            if cut == 0 and data and not _is_live(st):
                cut = len(data)
            if cut:
                ent["mon"].feed(data[:cut].decode("utf-8", errors="replace").split("\n"))
                ent["off"] += cut
            ent["size"], ent["mtime"] = st.st_size, st.st_mtime
        return _pending_snapshot(ent["mon"])


def _is_live(st):
    import time
    return time.time() - st.st_mtime < 5


def log_segments(path):
    """Rotated siblings (log.X.5 ... log.X.1) followed by the log itself, oldest first."""
    segs = []
    for i in range(9, 0, -1):
        q = f"{path}.{i}"
        if os.path.isfile(q):
            segs.append(q)
    segs.append(path)
    return segs


def merge_snapshots(snaps, names=None):
    """Concatenate the snapshots of consecutive runs (resume) on one time axis."""
    out = dict(snaps[-1])
    off = 0
    tv, res, co, dt, cont, segs = [], {}, [], [], [], []
    for k, sn in enumerate(snaps):
        n = sn["nTimes"]
        tv.extend(sn["timeValues"] or [])
        for f, pts in sn["res"].items():
            res.setdefault(f, []).extend([[p[0] + off, p[1]] for p in pts])
        for src, dst in ((sn["co"], co), (sn["dt"], dt), (sn["cont"], cont)):
            dst.extend([[p[0] + off] + list(p[1:]) for p in src])
        segs.append({"name": names[k] if names else str(k), "nTimes": n, "index": off,
                     "t0": (sn["timeValues"] or [None])[0], "t1": sn["lastTime"]})
        off += n
    out.update({"res": res, "co": co, "dt": dt, "cont": cont, "timeValues": tv, "nTimes": off, "times": None,
                "segments": segs, "merged": True})
    return out


def parse_checkmesh(text):
    """Extract checkMesh statistics and failed checks."""
    out = {"ok": None, "failed": [], "warnings": [], "stats": {}}
    for k, pat in [
        ("points", r"points:\s+(\d+)"), ("faces", r"faces:\s+(\d+)"), ("internalFaces", r"internal faces:\s+(\d+)"),
        ("cells", r"cells:\s+(\d+)"), ("maxNonOrtho", r"Mesh non-orthogonality Max: ([-+0-9.eE]+)"),
        ("avgNonOrtho", r"non-orthogonality Max: [-+0-9.eE]+ average: ([-+0-9.eE]+)"),
        ("maxSkewness", r"Max skewness = ([-+0-9.eE]+)"), ("maxAspectRatio", r"Max aspect ratio = ([-+0-9.eE]+)"),
        ("minVolume", r"Min volume = ([-+0-9.eE]+)"), ("maxVolume", r"Max volume = ([-+0-9.eE]+)"),
        ("totalVolume", r"Total volume = ([-+0-9.eE]+)"), ("minFaceArea", r"Minimum face area = ([-+0-9.eE]+)"),
        ("hex", r"hexahedra:\s+(\d+)"), ("prism", r"prisms:\s+(\d+)"), ("tet", r"tetrahedra:\s+(\d+)"),
        ("poly", r"polyhedra:\s+(\d+)"), ("wedge", r"wedges:\s+(\d+)"), ("pyramid", r"pyramids:\s+(\d+)"),
    ]:
        m = re.search(pat, text)
        if m:
            v = m.group(1).rstrip(".")
            try:
                out["stats"][k] = float(v) if any(c in v for c in ".eE") else int(v)
            except ValueError:
                pass
    m = re.search(r"Overall domain bounding box \(([^)]*)\) \(([^)]*)\)", text)
    if m:
        out["stats"]["bounds"] = [[float(x) for x in m.group(1).split()], [float(x) for x in m.group(2).split()]]
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("***"):
            out["failed"].append(s)
        elif s.startswith("<<") or s.startswith("*Number of severely non-orthogonal") or "Number of severely" in s:
            out["warnings"].append(s)
    if "Mesh OK." in text:
        out["ok"] = True
    m = re.search(r"Failed (\d+) mesh checks", text)
    if m:
        out["ok"] = False
        out["nFailed"] = int(m.group(1))
    # written sets
    out["sets"] = re.findall(r"<<Writing (\d+) [\w\s-]+ to set (\w+)", text)
    return out
