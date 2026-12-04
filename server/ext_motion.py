"""Moving meshes (track "physics"):
  * ready starter cases (starters_motion.py): sliding AMI mixer, deforming mesh around an oscillating cylinder,
    overset cylinder — served by ext_starters.py (GET /api/starters, POST /api/starters/create)
  * catalog additions: overPimpleDyMFoam, the overset patch / BC type, moving-mesh boundary roles
  * GET/POST /api/motion: constant/dynamicMeshDict of an open case for the Physics panel's "Hareketli mesh" section
"""
from __future__ import annotations

import os

import motionsetup as MS
import starters as ST
import starters_motion as SM


def _catalog(A):
    C = A.C
    C.SOLVERS.setdefault("overPimpleDyMFoam", dict(
        cat="Sıkıştırılamaz", family="inc", steady=False, algo="PIMPLE", turb=True, template=False, overset=True,
        desc="Bindirmeli (overset) mesh ile sıkıştırılamaz, geçici akış: hareketli bileşen mesh'i arka plan mesh'inin "
             "üzerinde hareket eder (constant/dynamicMeshDict: dynamicOversetFvMesh)."))
    C.PATCH_TYPES.setdefault("overset", "Bindirmeli mesh sınırı (overset)")
    C.CONSTRAINT_TYPES.add("overset")
    C.BC_TYPES.setdefault("overset", dict(fields="any", cat="kısıt", params=[],
                                          desc="Bindirmeli (overset) mesh sınırı: değerler diğer mesh'ten aktarılır "
                                               "(yama tipi overset)."))
    wall_params = [list(p) for p in C.ROLES.get("wall", {}).get("params", [])]
    C.ROLES.setdefault("movingMeshWall", {
        "label": "Mesh ile hareket eden duvar", "icon": "⟲", "patchType": "wall", "params": wall_params})
    C.ROLES.setdefault("oversetPatch", {"label": "Bindirmeli mesh sınırı (overset)", "icon": "◎", "patchType": "overset",
                                        "params": []})


def _patch_templates(A):
    """Boundary conditions of the two new roles (templates.bc_for_role knows only the classic ones)."""
    T = A.T
    orig = T.bc_for_role
    if getattr(orig, "_motion", False):
        return

    def bc_for_role(role, field, fam, params=None, *a, **k):
        if role == "oversetPatch":
            return {"type": "overset"}
        if role == "movingMeshWall":
            if field == "U":
                # the wall moves with the mesh: the fluid takes the wall velocity computed from the mesh motion
                return {"type": "movingWallVelocity", "value": "uniform (0 0 0)"}
            return orig("wall", field, fam, params, *a, **k)
        return orig(role, field, fam, params, *a, **k)

    bc_for_role._motion = True
    T.bc_for_role = bc_for_role


def _motion_active(case):
    try:
        st = MS.read_state(case)
    except Exception:  # noqa
        return False
    return st.get("kind") not in ("none", "error", "refine")


def _wrap_guess_roles(A):
    """In a moving-mesh case walls get the moving-wall role (movingWallVelocity is exact for walls that move with the
    mesh and the same as noSlip for walls that do not)."""
    key = ("GET", "/api/template/guessroles")
    orig = A.ROUTES.get(key)
    if not orig or getattr(orig, "_motion", False):
        return

    def guess(q, body):
        r = orig(q, body)
        try:
            if not q.get("region") and isinstance(r, dict) and _motion_active(A.need_case(q)):
                r["roles"] = {k: ("movingMeshWall" if v == "wall" else v) for k, v in (r.get("roles") or {}).items()}
        except Exception:  # noqa
            pass
        return r

    guess._motion = True
    A.ROUTES[key] = guess


def register(A):
    if "motion_mixerAMI" not in ST.STARTERS:
        SM.register_all()
    _catalog(A)
    _patch_templates(A)
    _wrap_guess_roles(A)

    def state(c):
        try:
            mesh = A.CACHE.mesh(c)
        except FileNotFoundError:
            mesh = None
        app = A.DG.case_app(c)
        s = A.C.SOLVERS.get(app) or {}
        st = MS.read_state(c, mesh, app, s.get("steady"))
        st["functions"] = list(MS.FUNCTIONS)
        return st, mesh

    @A.route("GET", "/api/motion")
    def api_motion(q, body):
        c = A.need_case(q)
        return state(c)[0]

    @A.route("POST", "/api/motion")
    def api_motion_set(q, body):
        """body: {case, mode: none|solidBody|overset, zone, function, origin, axis, rpm, freq, amplitude, velocity}"""
        c = A.need_case(body)
        st, mesh = state(c)
        mode = body.get("mode") or "solidBody"
        if mode == "overset" and not st.get("overset"):
            raise A.ApiError(400, "Bu vaka bindirmeli (overset) mesh kullanmıyor; overset kurulumu için "
                                  "'Hazır başlangıç vakaları' içindeki overset örneğinden başlayın.")
        if mode == "solidBody" and st.get("overset"):
            mode = "overset"
        try:
            text = MS.build_text(c, dict(body, mode=mode), st, mesh)
        except MS.MotionError as e:
            raise A.ApiError(400, str(e))
        path = os.path.join(c, *MS.DICT.split("/"))
        if os.path.exists(path):
            A.CS.backup(c, MS.DICT)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        out = state(c)[0]
        out["written"] = MS.DICT
        return out
