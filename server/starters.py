"""Ready starter cases: complete, parametrised OpenFOAM cases for physics that needs more than the generic
templates (moving meshes, particles, combustion, cavitation, …).

A track registers its starters with register(); ext_starters.py serves them:
  GET  /api/starters                 -> {"starters": [listing…]}
  POST /api/starters/create          {name, starter, params} -> {path, summary, steps, notes}

build(case_dir, params) writes the whole case into an EMPTY directory and returns
  {"steps": [run steps for /api/run, e.g. {"app": "blockMesh"}, …], "notes": "Turkish text shown to the user"}.
"""
from __future__ import annotations

STARTERS = {}


class StarterError(Exception):
    pass


def register(sid, title, solver, cat, desc, params, build, **meta):
    """params: list of dict(key, label, default, unit='', kind='number'|'text'|'select', options=[[value, label]…],
    help='')."""
    if sid in STARTERS:
        raise StarterError(f"başlangıç vakası iki kez kaydedildi: {sid}")
    STARTERS[sid] = dict(id=sid, title=title, solver=solver, cat=cat, desc=desc, params=list(params or []),
                         build=build, **meta)
    return STARTERS[sid]


def listing():
    out = []
    for s in STARTERS.values():
        out.append({k: v for k, v in s.items() if k != "build"})
    out.sort(key=lambda s: (s.get("cat", ""), s.get("order", 100), s["title"]))
    return out


def values(sid, given):
    """Defaults merged with the user's values (unknown keys dropped)."""
    s = STARTERS.get(sid)
    if not s:
        raise StarterError(f"Bilinmeyen başlangıç vakası: {sid}")
    given = given or {}
    return {p["key"]: given.get(p["key"], p.get("default")) for p in s["params"]}
