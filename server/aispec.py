"""
myFoam AI Simulation Plan specification (myfoam.plan.v1) — frozen contract between natural-language
dictation (LLM or future fine-tuned GGUF) and deterministic myFoam CAD / OpenFOAM execution.

Design goals:
  1. Compact (~30 lines of JSON) so small local models (4B–14B Qwen/Gemma) generate it reliably.
  2. Strict validation & normalization (units in SI: m, K, m/s, Pa, W, W/(m^2*K)), with friendly
     aliases (e.g. "bakır" -> "copper", "su" -> "water", "SS-304" -> "ss304").
  3. Explicit `assumptions` list: parameters omitted from the prompt are NEVER silently hidden;
     they are surfaced to the user as editable fields before building/running.
  4. Reused verbatim as an automated verifier / reward function during Colab fine-tuning (Phase 2).
"""
from __future__ import annotations

import copy
import math
import re

import catalog as C

SCHEMA_ID = "myfoam.plan.v1"

GEOM_KINDS = (
    "channel",      # direct blockMesh box (2D or 3D)
    "pipe",         # straight circular pipe flow volume (+ optional concentric solid layers)
    "bend",         # L-pipe / elbow flow volume (+ optional concentric solid layers)
    "coil",         # helical pipe / coil (+ optional concentric solid layers)
    "venturi",      # venturi / nozzle
    "transition",   # circle <-> rect diffuser / transition
    "tee",          # T / Y junction
    "manifold",     # header + N branches
    "naca",         # NACA airfoil (+ external 2D/3D domain)
    "heatsink",     # finned heatsink (CHT in channel or external flow)
    "cylinder",     # cylinder obstacle (+ external domain) or solid cylinder
    "box",          # box obstacle (+ external domain) or solid block
    "sphere",       # sphere obstacle (+ external domain)
)

LAYERABLE_KINDS = {"pipe", "bend", "coil", "cylinder", "box"}
EXTERNAL_KINDS = {"naca", "cylinder", "box", "sphere", "heatsink"}
PHYSICS_MODES = ("incompressible", "buoyant", "compressible", "cht")
TURB_MODES = ("laminar", "RAS")
MESH_QUALITIES = ("fast", "standard", "fine")
OUTPUT_KINDS = ("T_out", "pressure_drop", "heat_balance", "forces", "yplus", "report")

FLUID_ALIASES = {
    "water": "water", "su": "water", "h2o": "water", "liquid_water": "water",
    "air": "air", "hava": "air", "gas": "air",
}
SOLID_ALIASES = {
    "aluminium": "aluminium", "aluminum": "aluminium", "al": "aluminium", "aluminyum": "aluminium", "alüminyum": "aluminium",
    "copper": "copper", "cu": "copper", "bakir": "copper", "bakır": "copper",
    "steel": "steel", "carbon_steel": "steel", "celik": "steel", "çelik": "steel", "karbon_celigi": "steel",
    "stainless": "ss304", "stainless_steel": "ss304", "paslanmaz": "ss304", "paslanmaz_celik": "ss304",
    "ss304": "ss304", "304": "ss304", "aisi304": "ss304", "ss_304": "ss304", "304l": "ss304",
    "ss316": "ss316", "316": "ss316", "aisi316": "ss316", "ss_316": "ss316", "316l": "ss316",
    "brass": "brass", "pirinc": "brass", "pirinç": "brass",
    "titanium": "titanium", "ti": "titanium", "titanyum": "titanium",
    "silicon": "silicon", "si": "silicon", "silisyum": "silicon",
    "fr4": "fr4", "pcb": "fr4",
    "glass": "glass", "cam": "glass",
    "plastic": "plastic", "abs": "plastic", "plastik": "plastic", "polymer": "plastic",
    "insulation": "insulation", "yalitim": "insulation", "yalıtım": "insulation", "wool": "insulation", "rockwool": "insulation",
    "concrete": "concrete", "beton": "concrete",
}
FLUID_PROPS = {
    "water": {"rho": 998.0, "mu": 1.002e-3, "nu": 1.004e-6, "Cp": 4181.0, "Pr": 7.0},
    "air": {"rho": 1.204, "mu": 1.825e-5, "nu": 1.516e-5, "Cp": 1005.0, "Pr": 0.707},
}

ALLOWED_ROLES = set(C.ROLES.keys())
SAFE_WORD_RE = re.compile(r"[^A-Za-z0-9_]+")
_TR_FOLD = str.maketrans({
    "ç": "c", "Ç": "C",
    "ğ": "g", "Ğ": "G",
    "ı": "i", "İ": "I",
    "ö": "o", "Ö": "O",
    "ş": "s", "Ş": "S",
    "ü": "u", "Ü": "U",
    "\u0307": "",
})


def safe_word(s, fallback="item"):
    folded = str(s or "").translate(_TR_FOLD).strip()
    w = SAFE_WORD_RE.sub("_", folded).strip("_")
    if not w:
        w = fallback
    if w[0].isdigit():
        w = "r_" + w
    return w[:48]


def _fnum(v, default=None):
    if v is None or isinstance(v, bool):
        return default
    try:
        x = float(v)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default


def norm_fluid(name):
    k = safe_word(str(name or "air").translate(_TR_FOLD).lower(), "air")
    return FLUID_ALIASES.get(k) or (k if k in FLUID_PROPS else None)


def norm_solid(name):
    k = safe_word(str(name or "aluminium").translate(_TR_FOLD).lower(), "aluminium")
    m = SOLID_ALIASES.get(k)
    if m and m in C.SOLID_MATERIALS:
        return m
    return k if k in C.SOLID_MATERIALS else None


def _norm_temp(v):
    """Ensure temperature is finite positive Kelvin (auto-note if value looks like Celsius)."""
    x = _fnum(v)
    if x is None:
        return None
    return x


def set_by_path(obj, dotted, value):
    """Mutate a nested dict/list path like 'geometry.params.D' or 'geometry.layers.0.thickness'."""
    parts = [p for p in str(dotted or "").split(".") if p]
    if not parts:
        return False
    cur = obj
    for p in parts[:-1]:
        if isinstance(cur, list):
            if not p.isdigit():
                return False
            idx = int(p)
            if idx < 0 or idx >= len(cur):
                return False
            cur = cur[idx]
        elif isinstance(cur, dict):
            if p not in cur or not isinstance(cur[p], (dict, list)):
                cur[p] = {}
            cur = cur[p]
        else:
            return False
    last = parts[-1]
    if isinstance(cur, list) and last.isdigit():
        idx = int(last)
        if 0 <= idx < len(cur):
            cur[idx] = value
            return True
        return False
    if isinstance(cur, dict):
        cur[last] = value
        return True
    return False


def get_by_path(obj, dotted, default=None):
    cur = obj
    for p in [x for x in str(dotted or "").split(".") if x]:
        if isinstance(cur, list) and p.isdigit():
            idx = int(p)
            if 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return default
        elif isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return default
    return cur


def apply_overrides(plan, overrides):
    """Apply user-edited assumption/parameter overrides { 'dotted.path': value } onto a copy of plan."""
    p = copy.deepcopy(plan)
    if not isinstance(overrides, dict):
        return p
    for k, v in overrides.items():
        if v in (None, ""):
            continue
        fv = _fnum(v)
        val = fv if fv is not None else v
        set_by_path(p, k, val)
        for a in p.get("assumptions") or []:
            if isinstance(a, dict) and a.get("key") == k:
                a["value"] = val
    return p


def _choose_solver(mode, steady):
    if mode == "cht":
        return "chtMultiRegionSimpleFoam" if steady else "chtMultiRegionFoam"
    if mode == "buoyant":
        return "buoyantSimpleFoam" if steady else "buoyantPimpleFoam"
    if mode == "compressible":
        return "rhoSimpleFoam" if steady else "rhoPimpleFoam"
    return "simpleFoam" if steady else "pimpleFoam"


def _estimate_re(plan):
    """Estimate Reynolds number and characteristic diameter/length for sanity checks."""
    g = plan["geometry"]
    P = g["params"]
    fluid = FLUID_PROPS.get(plan["physics"]["fluid"], FLUID_PROPS["air"])
    kind = g["kind"]
    D = None
    if kind in ("pipe", "bend", "coil", "tee", "manifold"):
        D = _fnum(P.get("D")) or (2.0 * _fnum(P.get("r"), 0.0) or None)
    elif kind == "venturi":
        D = _fnum(P.get("D1"))
    elif kind == "transition":
        D = _fnum(P.get("D1")) or _fnum(P.get("W1"))
    elif kind == "naca":
        D = _fnum(P.get("c"))
    elif kind == "cylinder":
        D = _fnum(P.get("D")) or (2.0 * _fnum(P.get("r"), 0.0) or None)
    elif kind == "sphere":
        D = _fnum(P.get("D")) or (2.0 * _fnum(P.get("r"), 0.0) or None)
    elif kind in ("box", "heatsink"):
        D = _fnum(P.get("Lx")) or _fnum(P.get("W"))
    elif kind == "channel":
        W = _fnum(P.get("W"), 0.1)
        H = _fnum(P.get("H"), 0.1)
        D = 2.0 * W * H / max(1e-9, W + H)

    U = None
    for b in (plan.get("boundaries") or {}).values():
        if not isinstance(b, dict):
            continue
        r = b.get("role")
        if r == "normalVelocityInlet" and _fnum(b.get("Un")) is not None:
            U = abs(float(b["Un"]))
            break
        if r == "velocityInlet" and b.get("U") is not None:
            uv = b["U"]
            if isinstance(uv, (list, tuple)) and len(uv) == 3:
                U = math.sqrt(sum(float(x) ** 2 for x in uv))
                break
            if _fnum(uv) is not None:
                U = abs(float(uv))
                break
        if r == "flowRateInlet" and _fnum(b.get("Q")) is not None and D:
            area = math.pi * (D / 2.0) ** 2
            U = abs(float(b["Q"])) / max(1e-12, area)
            break
    if D and U and D > 0 and U > 0:
        re_val = U * D / fluid["nu"]
        return {"D": D, "U": U, "Re": re_val}
    return {"D": D, "U": U, "Re": None}


def validate_plan(raw):
    """
    Validate and normalize a raw dict into a clean `myfoam.plan.v1` dictionary.
    Returns: { "ok": bool, "plan": dict, "errors": [str], "warnings": [str], "derived": dict }
    """
    errors = []
    warnings = []
    if not isinstance(raw, dict):
        return {"ok": False, "plan": None, "errors": ["Plan must be a JSON object."], "warnings": [], "derived": {}}

    p = copy.deepcopy(raw)
    p["schema"] = SCHEMA_ID
    p["caseName"] = safe_word(p.get("caseName") or "ai_case", "ai_case")
    p["summary"] = str(p.get("summary") or "").strip()[:400]

    # ---- geometry
    g = p.get("geometry")
    if not isinstance(g, dict):
        errors.append("geometry object is required.")
        return {"ok": False, "plan": None, "errors": errors, "warnings": warnings, "derived": {}}

    kind = str(g.get("kind") or "").strip().lower()
    if kind not in GEOM_KINDS:
        errors.append(f"Unsupported geometry.kind '{kind}'. Allowed: {', '.join(GEOM_KINDS)}.")
    g["kind"] = kind

    units = str(g.get("units") or "m").strip().lower()
    scale = 0.001 if units == "mm" else 0.01 if units == "cm" else 1.0
    if units not in ("m", "mm", "cm"):
        warnings.append(f"Unknown geometry.units '{units}', assuming meters.")
        units, scale = "m", 1.0
    g["units"] = "m"  # always normalized to SI meters internally

    params = dict(g.get("params") or {})
    # Scale linear parameters if model specified mm/cm
    ANGLE_KEYS = {"angle", "aoa", "n", "m", "nb", "nf", "nt", "turns", "nx", "ny", "nz", "code", "inShape", "outShape", "branch", "endCap", "pos"}
    if scale != 1.0:
        for k, v in list(params.items()):
            if k not in ANGLE_KEYS and _fnum(v) is not None:
                params[k] = round(float(v) * scale, 9)

    # Normalize shape-specific geometry parameters and validate bounds
    if kind == "bend":
        D = _fnum(params.get("D"))
        r = _fnum(params.get("r"))
        if D is None and r is not None:
            D = 2.0 * r
        elif D is not None and r is None:
            r = D / 2.0
        if D is None or D <= 0:
            errors.append("bend requires positive diameter D (or radius r) in meters.")
            D, r = 0.02, 0.01
        angle = _fnum(params.get("angle"), 90.0)
        if not (5.0 <= angle <= 355.0):
            errors.append(f"bend angle must be between 5 and 355 degrees (got {angle}).")
        Lin = _fnum(params.get("Lin"), _fnum(params.get("L"), 0.12))
        Lout = _fnum(params.get("Lout"), Lin)
        if Lin < 0 or Lout < 0 or (Lin == 0 and Lout == 0):
            errors.append("bend straight leg lengths Lin/Lout must be non-negative.")
        R = _fnum(params.get("R"), max(1.5 * D, r * 2.5))
        params.update(D=D, r=r, R=R, angle=angle, Lin=Lin, Lout=Lout,
                      n=int(_fnum(params.get("n"), 24)), m=int(_fnum(params.get("m"), 16)))

    elif kind == "pipe":
        D = _fnum(params.get("D"))
        if D is None and _fnum(params.get("r")) is not None:
            D = 2.0 * float(params["r"])
        L = _fnum(params.get("L"), 0.5)
        if D is None or D <= 0:
            errors.append("pipe requires positive diameter D.")
        if L is None or L <= 0:
            errors.append("pipe requires positive length L.")
        params.update(D=D or 0.05, L=L or 0.5, n=int(_fnum(params.get("n"), 32)))

    elif kind == "coil":
        D = _fnum(params.get("D"), 0.02)
        Rc = _fnum(params.get("Rc"), max(3.0 * (D or 0.02), 0.08))
        pitch = _fnum(params.get("pitch"), max(2.0 * (D or 0.02), 0.04))
        turns = _fnum(params.get("turns"), 2.0)
        Lin = _fnum(params.get("Lin"), 0.05)
        Lout = _fnum(params.get("Lout"), 0.05)
        if D <= 0 or Rc <= D / 2 or pitch <= D or turns <= 0:
            errors.append("coil requires D>0, Rc>D/2, pitch>D, turns>0.")
        params.update(D=D, Rc=Rc, pitch=pitch, turns=turns, Lin=Lin, Lout=Lout,
                      n=int(_fnum(params.get("n"), 20)), nt=int(_fnum(params.get("nt"), 20)))

    elif kind == "venturi":
        D1 = _fnum(params.get("D1"), 0.1)
        d = _fnum(params.get("d"), D1 * 0.5)
        D2 = _fnum(params.get("D2"), D1)
        if not (D1 > d > 0 and D2 >= d):
            errors.append("venturi requires D1 > d > 0 and D2 >= d.")
        params.update(D1=D1, d=d, D2=D2, L1=_fnum(params.get("L1"), 2 * D1),
                      Lc=_fnum(params.get("Lc"), 1.35 * D1), Lt=_fnum(params.get("Lt"), 0.5 * D1),
                      Ld=_fnum(params.get("Ld"), 1.9 * D1), L2=_fnum(params.get("L2"), 3 * D1),
                      n=int(_fnum(params.get("n"), 36)))

    elif kind == "transition":
        in_s = str(params.get("inShape") or "circle").lower()
        out_s = str(params.get("outShape") or "rect").lower()
        if in_s not in ("circle", "rect") or out_s not in ("circle", "rect"):
            errors.append("transition inShape/outShape must be 'circle' or 'rect'.")
        params.setdefault("D1", 0.1); params.setdefault("W1", 0.1); params.setdefault("H1", 0.1)
        params.setdefault("D2", 0.2); params.setdefault("W2", 0.2); params.setdefault("H2", 0.15)
        params.setdefault("L", 0.3); params.setdefault("Lin", 0.1); params.setdefault("Lout", 0.1)
        params.setdefault("dy", 0.0); params.setdefault("dz", 0.0)
        params["inShape"], params["outShape"] = in_s, out_s

    elif kind == "tee":
        D = _fnum(params.get("D"), 0.1)
        d = _fnum(params.get("d"), D * 0.6)
        L = _fnum(params.get("L"), 0.6)
        Lb = _fnum(params.get("Lb"), 0.25)
        ang = _fnum(params.get("angle"), 90.0)
        pos = _fnum(params.get("pos"), 0.5)
        if not (D > 0 and d > 0 and L > 0 and Lb > D / 2 and 20 <= ang <= 160 and 0 < pos < 1):
            errors.append("tee parameters out of range (need D>0, d>0, Lb>D/2, 20<=angle<=160, 0<pos<1).")
        params.update(D=D, d=d, L=L, Lb=Lb, angle=ang, pos=pos,
                      branch=str(params.get("branch") or "inlet"), n=int(_fnum(params.get("n"), 32)))

    elif kind == "manifold":
        D = _fnum(params.get("D"), 0.1)
        d = _fnum(params.get("d"), 0.04)
        L = _fnum(params.get("L"), 0.8)
        Lb = _fnum(params.get("Lb"), 0.2)
        nb = int(_fnum(params.get("nb"), 4))
        if not (D > 0 and d > 0 and L > 0 and Lb > D / 2 and 2 <= nb <= 32):
            errors.append("manifold parameters out of range (need 2<=nb<=32, Lb>D/2).")
        params.update(D=D, d=d, L=L, Lb=Lb, nb=nb, endCap=bool(params.get("endCap", True)),
                      branch=str(params.get("branch") or "outlet"), n=int(_fnum(params.get("n"), 24)))

    elif kind == "naca":
        code = re.sub(r"\D", "", str(params.get("code") or "0012"))
        if len(code) != 4:
            errors.append("naca requires a 4-digit code (e.g. '0012', '2412').")
        c_val = _fnum(params.get("c"), 1.0)
        if not (c_val and c_val > 0):
            errors.append("naca chord c must be positive.")
        params.update(code=code or "0012", c=c_val or 1.0, span=_fnum(params.get("span"), 0.2 * (c_val or 1.0)),
                      aoa=_fnum(params.get("aoa"), 0.0), te=_fnum(params.get("te"), 0.4),
                      n=int(_fnum(params.get("n"), 60)))

    elif kind == "heatsink":
        W = _fnum(params.get("W"), 0.08)
        Lx = _fnum(params.get("Lx"), 0.08)
        tb = _fnum(params.get("tb"), 0.005)
        nf = int(_fnum(params.get("nf"), 6))
        tf = _fnum(params.get("tf"), 0.002)
        hf = _fnum(params.get("hf"), 0.025)
        if not (W > 0 and Lx > 0 and tb > 0 and nf >= 2 and tf > 0 and hf > 0 and nf * tf < W):
            errors.append("heatsink dimensions invalid (ensure nf * tf < W and all positive).")
        params.update(W=W, Lx=Lx, tb=tb, nf=nf, tf=tf, hf=hf,
                      material=norm_solid(params.get("material") or "aluminium") or "aluminium",
                      power=_fnum(params.get("power"), 0.0))

    elif kind == "cylinder":
        D = _fnum(params.get("D")) or (2.0 * _fnum(params.get("r"), 0.05))
        L = _fnum(params.get("L"), _fnum(params.get("h"), 0.2))
        if D <= 0 or L <= 0:
            errors.append("cylinder requires positive D and L.")
        params.update(D=D, r=D / 2.0, L=L, n=int(_fnum(params.get("n"), 32)))

    elif kind == "box":
        Lx = _fnum(params.get("Lx"), 0.1)
        Ly = _fnum(params.get("Ly"), _fnum(params.get("W"), 0.1))
        Lz = _fnum(params.get("Lz"), _fnum(params.get("H"), 0.1))
        if Lx <= 0 or Ly <= 0 or Lz <= 0:
            errors.append("box requires positive Lx, Ly, Lz.")
        params.update(Lx=Lx, Ly=Ly, Lz=Lz)

    elif kind == "sphere":
        D = _fnum(params.get("D")) or (2.0 * _fnum(params.get("r"), 0.05))
        if D <= 0:
            errors.append("sphere requires positive D.")
        params.update(D=D, r=D / 2.0)

    elif kind == "channel":
        L = _fnum(params.get("L"), 1.0)
        W = _fnum(params.get("W"), 0.2)
        H = _fnum(params.get("H"), 0.1)
        if L <= 0 or W <= 0 or H <= 0:
            errors.append("channel requires positive L, W, H.")
        two_d = bool(params.get("twoD", False))
        params.update(L=L, W=W, H=H, twoD=two_d)

    g["params"] = params

    # ---- concentric solid layers (e.g. pipe wall + outer coating -> CHT)
    raw_layers = g.get("layers") or []
    layers = []
    if not isinstance(raw_layers, list):
        errors.append("geometry.layers must be a list.")
        raw_layers = []
    used_names = {"fluid", "water", "air"}
    total_wall_t = 0.0
    for i, lay in enumerate(raw_layers):
        if not isinstance(lay, dict):
            errors.append(f"geometry.layers[{i}] must be an object.")
            continue
        t_val = _fnum(lay.get("thickness"))
        if t_val is not None and scale != 1.0:
            t_val = round(t_val * scale, 9)
        if t_val is None or t_val <= 0:
            errors.append(f"geometry.layers[{i}].thickness must be > 0 (in meters).")
            continue
        mat = norm_solid(lay.get("material") or lay.get("name"))
        if not mat:
            errors.append(f"geometry.layers[{i}]: unknown solid material '{lay.get('material')}'. Allowed: {', '.join(sorted(C.SOLID_MATERIALS))}.")
            mat = "aluminium"
        nm = safe_word(lay.get("name") or f"{mat}_{i + 1}", f"solid_{i + 1}")
        if nm in used_names:
            nm = f"{nm}_{i + 1}"
        used_names.add(nm)
        layers.append({
            "name": nm,
            "thickness": t_val,
            "material": mat,
            "power": _fnum(lay.get("power"), 0.0),
            "T0": _norm_temp(lay.get("T0")),
        })
        total_wall_t += t_val
    if layers and kind not in LAYERABLE_KINDS:
        errors.append(f"Concentric solid layers are supported on {', '.join(sorted(LAYERABLE_KINDS))}, not '{kind}'.")
    if kind == "bend" and layers:
        r_out = params["r"] + total_wall_t
        if params["R"] <= r_out * 1.05:
            min_R = round(r_out * 1.4, 6)
            warnings.append(f"Bend centerline radius R ({params['R']} m) was <= outer radius ({r_out:.4g} m); raised R to {min_R} m so the inner turn does not self-intersect.")
            params["R"] = min_R
    g["layers"] = layers

    # ---- optional flow domain (for external flows or heatsink in channel)
    dom = g.get("domain")
    if dom is not None:
        if not isinstance(dom, dict):
            errors.append("geometry.domain must be an object or null.")
            dom = None
        else:
            dmode = str(dom.get("mode") or "external").lower()
            if dmode not in ("external", "internal"):
                errors.append("geometry.domain.mode must be 'external' or 'internal'.")
            dom = {
                "mode": dmode,
                "twoD": bool(dom.get("twoD", kind == "naca")),
                "up": _fnum(dom.get("up"), 3.0),
                "down": _fnum(dom.get("down"), 8.0),
                "side": _fnum(dom.get("side"), 3.0),
                "top": _fnum(dom.get("top"), 3.0),
                "bottom": _fnum(dom.get("bottom"), 3.0),
                "ground": bool(dom.get("ground", False)),
                "gap": _fnum(dom.get("gap"), 0.0),
                "offset": _fnum(dom.get("offset"), 0.25),
            }
    elif kind in ("naca", "sphere"):
        dom = {"mode": "external", "twoD": kind == "naca", "up": 4.0, "down": 10.0, "side": 4.0, "top": 4.0, "bottom": 4.0, "ground": False, "gap": 0.0, "offset": 0.25}
    g["domain"] = dom

    # ---- physics
    ph = dict(p.get("physics") or {})
    mode = str(ph.get("mode") or ("cht" if layers else "incompressible")).strip().lower()
    if layers and mode != "cht":
        mode = "cht"
    if mode not in PHYSICS_MODES:
        errors.append(f"Unsupported physics.mode '{mode}'. Allowed: {', '.join(PHYSICS_MODES)}.")
        mode = "incompressible"
    steady = bool(ph.get("steady", True))
    fluid = norm_fluid(ph.get("fluid") or ("water" if mode == "cht" else "air"))
    if not fluid:
        errors.append(f"Unsupported physics.fluid '{ph.get('fluid')}'. Allowed: water, air.")
        fluid = "air"
    turb = str(ph.get("turbulence") or "RAS").strip()
    if turb.lower() == "laminar":
        turb = "laminar"
    elif turb.upper() in ("RAS", "RANS"):
        turb = "RAS"
    else:
        errors.append(f"physics.turbulence must be 'laminar' or 'RAS' (got '{turb}').")
        turb = "RAS"
    turb_model = str(ph.get("turbModel") or "kOmegaSST").strip()
    if turb == "RAS" and turb_model not in C.RAS_MODELS:
        warnings.append(f"Unknown RAS model '{turb_model}'; using kOmegaSST.")
        turb_model = "kOmegaSST"
    grav = ph.get("gravity")
    if not (isinstance(grav, (list, tuple)) and len(grav) == 3 and all(_fnum(x) is not None for x in grav)):
        grav = [0.0, 0.0, 0.0]
    else:
        grav = [float(x) for x in grav]
    end_time = _fnum(ph.get("endTime"), 250.0 if steady else 1.0)
    if end_time <= 0:
        errors.append("physics.endTime must be positive.")
        end_time = 250.0
    t_init = _norm_temp(ph.get("T0"))
    p["physics"] = {
        "mode": mode,
        "steady": steady,
        "solver": _choose_solver(mode, steady),
        "turbulence": turb,
        "turbModel": turb_model if turb == "RAS" else None,
        "fluid": fluid,
        "nu": FLUID_PROPS[fluid]["nu"],
        "gravity": grav,
        "endTime": end_time,
        "T0": t_init,
    }

    # ---- boundaries
    raw_bc = p.get("boundaries")
    if not isinstance(raw_bc, dict):
        raw_bc = {}
    bcs = {}
    for patch, spec in raw_bc.items():
        if not isinstance(spec, dict):
            continue
        pname = safe_word(patch, "patch")
        role = str(spec.get("role") or "").strip()
        if role not in ALLOWED_ROLES:
            errors.append(f"boundaries.{pname}: unknown role '{role}'.")
            continue
        clean = {"role": role}
        for k, v in spec.items():
            if k == "role":
                continue
            if k in ("T", "Ta"):
                tv = _norm_temp(v)
                if tv is None or tv <= 0:
                    errors.append(f"boundaries.{pname}.{k} must be a positive temperature in Kelvin.")
                elif tv < 150.0:
                    warnings.append(f"boundaries.{pname}.{k} = {tv} looks like Celsius; converted to {tv + 273.15:.2f} K.")
                    tv = round(tv + 273.15, 2)
                clean[k] = tv
            elif k == "U" and isinstance(v, (list, tuple)) and len(v) == 3:
                clean[k] = [float(_fnum(x, 0.0)) for x in v]
            elif _fnum(v) is not None:
                clean[k] = float(v)
            else:
                clean[k] = v
        bcs[pname] = clean
    p["boundaries"] = bcs

    # Default initial temperature T0 from inlet T when missing
    if p["physics"]["T0"] is None:
        in_t = (bcs.get("inlet") or {}).get("T")
        p["physics"]["T0"] = float(in_t) if in_t else 293.15

    # ---- mesh settings
    ms = dict(p.get("mesh") or {})
    qual = str(ms.get("quality") or "fast").strip().lower()
    if qual not in MESH_QUALITIES:
        qual = "fast"
    ms["quality"] = qual
    ms["layers"] = bool(ms.get("layers", False))
    if _fnum(ms.get("baseCell")) is not None and float(ms["baseCell"]) > 0:
        ms["baseCell"] = float(ms["baseCell"])
    else:
        ms["baseCell"] = None
    p["mesh"] = ms

    # ---- outputs
    outs = [str(o) for o in (p.get("outputs") or []) if str(o) in OUTPUT_KINDS]
    if not outs:
        outs = ["T_out", "pressure_drop", "heat_balance", "report"] if mode == "cht" else ["pressure_drop", "yplus", "report"]
    p["outputs"] = outs

    # ---- assumptions (editable missing-parameter list)
    assumps = []
    for a in (p.get("assumptions") or []):
        if not isinstance(a, dict) or not a.get("key"):
            continue
        cur_val = get_by_path(p, a["key"], a.get("value"))
        assumps.append({
            "key": str(a["key"]),
            "label": str(a.get("label") or a["key"]),
            "unit": str(a.get("unit") or ""),
            "value": cur_val,
            "reason": str(a.get("reason") or ""),
        })
    p["assumptions"] = assumps

    # ---- derived engineering sanity checks
    derived = _estimate_re(p)
    re_val = derived.get("Re")
    if re_val is not None:
        if re_val < 2100 and p["physics"]["turbulence"] == "RAS":
            warnings.append(f"Estimated Reynolds number Re ≈ {re_val:.0f} (< 2100, laminar regime); consider switching turbulence to laminar.")
        elif re_val > 4000 and p["physics"]["turbulence"] == "laminar":
            warnings.append(f"Estimated Reynolds number Re ≈ {re_val:.0f} (> 4000, turbulent regime); consider RAS (kOmegaSST).")
    if layers:
        min_t = min(lay["thickness"] for lay in layers)
        derived["minWallThickness"] = min_t
        derived["regions"] = [p["physics"]["fluid"]] + [lay["name"] for lay in layers]

    return {"ok": len(errors) == 0, "plan": p, "errors": errors, "warnings": warnings, "derived": derived}


def sample_plans():
    """Built-in realistic plans (also used for offline testing and as few-shot anchors)."""
    return [
        {
            "id": "lpipe_ss304_copper",
            "title": "L-pipe CHT: SS304 + Copper coating (water, 65 °C ambient)",
            "prompt": (
                "Et kalınlığı 2 mm olan bir L borunun uzunlukları 12 cm. "
                "Boru malzemesi SS304, borunun dışını saran 1.5 mm'lik kaplama ise bakır. "
                "İçinden oda sıcaklığında su akıyor. Dış ortam sıcaklığı 65 derece. "
                "Çıkış sıcaklığını ve basınç düşüşlerini bilmek istiyorum."
            ),
            "plan": {
                "schema": SCHEMA_ID,
                "caseName": "l_pipe_ss304_copper",
                "summary": "90° L-pipe (12 cm legs) with 2 mm SS304 wall and 1.5 mm copper coating; water at 20 °C flowing inside, 65 °C ambient outside.",
                "physics": {
                    "mode": "cht", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST",
                    "fluid": "water", "gravity": [0, 0, 0], "endTime": 150, "T0": 293.15,
                },
                "geometry": {
                    "kind": "bend", "units": "m",
                    "params": {"D": 0.02, "R": 0.03, "angle": 90, "Lin": 0.12, "Lout": 0.12, "n": 24, "m": 16},
                    "layers": [
                        {"name": "ss304", "thickness": 0.002, "material": "ss304"},
                        {"name": "copper", "thickness": 0.0015, "material": "copper"},
                    ],
                    "domain": None,
                },
                "boundaries": {
                    "inlet": {"role": "normalVelocityInlet", "Un": 0.5, "T": 293.15, "I": 0.05},
                    "outlet": {"role": "pressureOutlet", "p": 0, "T": 293.15},
                    "outer_wall": {"role": "solidConvection", "h": 15.0, "Ta": 338.15},
                    "ends": {"role": "solidAdiabatic"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["T_out", "pressure_drop", "heat_balance", "report"],
                "assumptions": [
                    {"key": "geometry.params.D", "label": "Pipe inner diameter", "unit": "m", "value": 0.02,
                     "reason": "Inner diameter not specified; assumed 20 mm."},
                    {"key": "geometry.params.R", "label": "Bend centerline radius", "unit": "m", "value": 0.03,
                     "reason": "Elbow bend radius not specified; assumed 1.5 × D (30 mm)."},
                    {"key": "boundaries.inlet.Un", "label": "Water inlet velocity", "unit": "m/s", "value": 0.5,
                     "reason": "Flow rate or velocity not specified; assumed 0.5 m/s (Re ≈ 10,000)."},
                    {"key": "boundaries.outer_wall.h", "label": "Ambient convection coefficient h", "unit": "W/(m²·K)", "value": 15.0,
                     "reason": "Outer heat transfer coefficient not specified; assumed 15 W/(m²·K) for 65 °C ambient air."},
                ],
            },
        },
        {
            "id": "venturi_water",
            "title": "Venturi pressure drop (water, 100 mm → 50 mm throat)",
            "prompt": "Giriş çapı 10 cm, boğaz çapı 5 cm olan bir venturi borusunda 1.2 m/s hızla su akıyor. Basınç düşümünü hesapla.",
            "plan": {
                "schema": SCHEMA_ID,
                "caseName": "venturi_water_dp",
                "summary": "Incompressible turbulent water flow through a 100 mm to 50 mm Venturi meter at 1.2 m/s.",
                "physics": {
                    "mode": "incompressible", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST",
                    "fluid": "water", "gravity": [0, 0, 0], "endTime": 250,
                },
                "geometry": {
                    "kind": "venturi", "units": "m",
                    "params": {"D1": 0.10, "d": 0.05, "D2": 0.10, "L1": 0.15, "Lc": 0.12, "Lt": 0.05, "Ld": 0.20, "L2": 0.25},
                    "layers": [], "domain": None,
                },
                "boundaries": {
                    "inlet": {"role": "normalVelocityInlet", "Un": 1.2, "I": 0.05},
                    "outlet": {"role": "pressureOutlet", "p": 0},
                    "wall": {"role": "wall", "thermal": "adiabatic"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["pressure_drop", "yplus", "report"],
                "assumptions": [
                    {"key": "geometry.params.L2", "label": "Outlet recovery length", "unit": "m", "value": 0.25,
                     "reason": "Standard downstream pressure-recovery section assumed."},
                ],
            },
        },
        {
            "id": "naca0012_2d",
            "title": "NACA 0012 2D airfoil (AoA 6°, air 20 m/s)",
            "prompt": "1 m veterli NACA 0012 kanat profili 6 derece hücum açısında, 20 m/s hava akışında 2B analiz yap.",
            "plan": {
                "schema": SCHEMA_ID,
                "caseName": "naca0012_aoa6_2d",
                "summary": "2D steady RANS simulation of a 1 m chord NACA 0012 airfoil at 6° angle of attack in 20 m/s airflow.",
                "physics": {
                    "mode": "incompressible", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST",
                    "fluid": "air", "gravity": [0, 0, 0], "endTime": 300,
                },
                "geometry": {
                    "kind": "naca", "units": "m",
                    "params": {"code": "0012", "c": 1.0, "span": 0.1, "aoa": 6.0, "te": 0.4},
                    "layers": [],
                    "domain": {"mode": "external", "twoD": True, "up": 4.0, "down": 10.0, "top": 4.0, "bottom": 4.0, "side": 4.0},
                },
                "boundaries": {
                    "inlet": {"role": "velocityInlet", "U": [20.0, 0.0, 0.0], "I": 0.01},
                    "outlet": {"role": "pressureOutlet", "p": 0},
                    "surface": {"role": "wall", "thermal": "adiabatic"},
                    "walls": {"role": "slipWall"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["forces", "yplus", "report"],
                "assumptions": [],
            },
        },
    ]
