"""Validation library: classic verification / validation cases with reference data.

Each library case
  * writes a complete, small OpenFOAM case into an empty directory (build),
  * runs as an ordinary job pipeline (steps for /api/run; the last step evaluates the result),
  * extracts the quantities of interest from the written fields / postProcessing tables with numpy (evaluate),
  * compares them with the reference (server/validation_data.py) and gives a pass / warn / fail verdict with the
    tolerance stated next to every metric.

The case remembers its library id and the last evaluation in <case>/.myfoam/validation.json.
Routes: server/ext_validation.py.
"""
from __future__ import annotations

import json
import math
import os
import time

import numpy as np

import foamdict as fd
import polymesh as pm
import validation_data as VD

META = os.path.join(".myfoam", "validation.json")
EVAL_STEP = {"fn": "validationEvaluate", "name": "doğrulama: referansla karşılaştır"}
CLEAN_STEP = {"fn": "clean", "what": ["times", "postProcessing"], "name": "önceki sonuçları temizle"}


class ValidationError(Exception):
    pass


# =================================================================================================================
# small writers
# =================================================================================================================

def _num(x):
    if isinstance(x, str):
        return x
    if x == int(x) and abs(x) < 1e15:
        return str(int(x))
    return f"{x:.10g}"


def _write(case, rel, obj, body, cls="dictionary"):
    p = os.path.join(case, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd.write_text(p, fd.new_file_text(obj, body, cls=cls, location=os.path.dirname(rel).replace(os.sep, "/")))


def _ratio(length, n, d, at_start=True):
    """blockMesh expansion ratio (last/first cell) of n geometric cells over `length` whose cell at the start
    (at_start) or at the end of the segment has size d."""
    if n <= 1:
        return 1.0

    def total(q):
        return d * n if abs(q - 1.0) < 1e-12 else d * (q ** n - 1.0) / (q - 1.0)

    lo, hi = 1e-6, 10.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if total(mid) > length:
            hi = mid
        else:
            lo = mid
    q = 0.5 * (lo + hi)          # growth factor away from the small (d) end
    r = q ** (n - 1)
    return r if at_start else 1.0 / r


HEX_FACE = {"xmin": (0, 4, 7, 3), "xmax": (1, 2, 6, 5), "ymin": (0, 1, 5, 4), "ymax": (3, 7, 6, 2),
            "zmin": (0, 3, 2, 1), "zmax": (4, 5, 6, 7)}


def _face(hexv, side):
    return [hexv[k] for k in HEX_FACE[side]]


def _bmd_text(verts, blocks, patches, edges=()):
    """blockMeshDict body. blocks: [(hexv[8], (nx, ny, nz), (gx, gy, gz))]; patches: [(name, type, [face…])]."""
    out = ["scale   1;", "", "vertices", "("]
    out += [f"    ({_num(x)} {_num(y)} {_num(z)})    // {i}" for i, (x, y, z) in enumerate(verts)]
    out += [");", "", "blocks", "("]
    for hexv, n, g in blocks:
        out.append(f"    hex ({' '.join(map(str, hexv))}) ({n[0]} {n[1]} {n[2]}) "
                   f"simpleGrading ({' '.join(_num(round(x, 8)) for x in g)})")
    out += [");", "", "edges", "("]
    out += [f"    {e}" for e in edges]
    out += [");", "", "boundary", "("]
    for name, typ, faces in patches:
        if not faces:
            continue
        out += [f"    {name}", "    {", f"        type {typ};", "        faces", "        ("]
        out += [f"            ({' '.join(map(str, f))})" for f in faces]
        out += ["        );", "    }"]
    out += [");", "", "mergePatchPairs", "(", ");"]
    return "\n".join(out)


def grid2d(xb, xseg, yb, yseg, dz, patch_types, patch_of, mask=None):
    """2-D multi-block tensor grid (one cell thick, front/back 'frontAndBack' empty).
    xb/yb: breakpoints; xseg/yseg: [(cells, expansion ratio)] per segment; mask(i, j): block exists;
    patch_of(side, i, j): patch name of an outer face; patch_types: {name: type}."""
    nx, ny = len(xb) - 1, len(yb) - 1
    mask = mask or (lambda i, j: True)
    used = sorted({(i + a, j + b) for i in range(nx) for j in range(ny) if mask(i, j) for a in (0, 1) for b in (0, 1)},
                  key=lambda p: (p[1], p[0]))
    vid, verts = {}, []
    for k, z in enumerate((0.0, dz)):
        for (i, j) in used:
            vid[(i, j, k)] = len(verts)
            verts.append((xb[i], yb[j], z))
    blocks = []
    faces = {name: [] for name in patch_types}
    faces.setdefault("frontAndBack", [])
    for j in range(ny):
        for i in range(nx):
            if not mask(i, j):
                continue
            hv = [vid[(i, j, 0)], vid[(i + 1, j, 0)], vid[(i + 1, j + 1, 0)], vid[(i, j + 1, 0)],
                  vid[(i, j, 1)], vid[(i + 1, j, 1)], vid[(i + 1, j + 1, 1)], vid[(i, j + 1, 1)]]
            blocks.append((hv, (xseg[i][0], yseg[j][0], 1), (xseg[i][1], yseg[j][1], 1)))
            for side, (ni, nj) in (("xmin", (i - 1, j)), ("xmax", (i + 1, j)), ("ymin", (i, j - 1)), ("ymax", (i, j + 1))):
                if 0 <= ni < nx and 0 <= nj < ny and mask(ni, nj):
                    continue
                faces[patch_of(side, i, j)].append(_face(hv, side))
            faces["frontAndBack"] += [_face(hv, "zmin"), _face(hv, "zmax")]
    types = dict(patch_types)
    types.setdefault("frontAndBack", "empty")
    return _bmd_text(verts, blocks, [(n, types[n], faces[n]) for n in types])


def _field(case, name, cls, dims, internal, bf, loc="0"):
    lines = [f"dimensions      {dims};", "", f"internalField   {internal};", "", "boundaryField", "{"]
    for patch, ent in bf.items():
        lines.append(f"    {patch}")
        lines.append("    {")
        for k, v in ent.items():
            lines.append(f"        {k:<15} {v};")
        lines.append("    }")
    lines.append("}")
    _write(case, f"{loc}/{name}", name, "\n".join(lines), cls=cls)


def _control(app, end, dt, write_ctl, write_int, extra="", functions=""):
    return f"""application     {app};
startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         {_num(end)};
deltaT          {_num(dt)};
writeControl    {write_ctl};
writeInterval   {_num(write_int)};
purgeWrite      0;
writeFormat     ascii;
writePrecision  10;
writeCompression off;
timeFormat      general;
timePrecision   8;
runTimeModifiable true;
{extra}
functions
{{
{functions}
}}"""


def _residuals_fo(fields):
    return f"""    myFoamResiduals
    {{
        type            solverInfo;
        libs            (utilityFunctionObjects);
        fields          ({' '.join(fields)});
        writeResidualFields no;
    }}"""


def _laminar(case, nu):
    _write(case, "constant/transportProperties", "transportProperties",
           f"transportModel  Newtonian;\n\nnu              {_num(nu)};")
    _write(case, "constant/turbulenceProperties", "turbulenceProperties", "simulationType  laminar;")


STEADY_SCHEMES = """ddtSchemes
{
    default         steadyState;
}

gradSchemes
{
    default         Gauss linear;
}

divSchemes
{
    default         none;
    div(phi,U)      bounded Gauss linearUpwind grad(U);
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}

laplacianSchemes
{
    default         Gauss linear corrected;
}

interpolationSchemes
{
    default         linear;
}

snGradSchemes
{
    default         corrected;
}"""


def _simple_solution(p_res, u_res, extra_solvers="", extra_res="", extra_relax=""):
    # literal keys only: the native Windows runtime crashes on the second regex key it evaluates
    return f"""solvers
{{
    p
    {{
        solver          GAMG;
        smoother        GaussSeidel;
        tolerance       1e-09;
        relTol          0.05;
    }}
    U
    {{
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-10;
        relTol          0.1;
    }}
{extra_solvers}
}}

SIMPLE
{{
    nNonOrthogonalCorrectors 0;
    consistent      yes;
    residualControl
    {{
        p               {p_res};
        U               {u_res};
{extra_res}
    }}
}}

relaxationFactors
{{
    equations
    {{
        U               0.9;
{extra_relax}
    }}
}}"""


# =================================================================================================================
# meta / results on disk
# =================================================================================================================

def load_meta(case):
    try:
        with open(os.path.join(case, META), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_meta(case, meta):
    p = os.path.join(case, META)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1, default=_json_default)
    os.replace(tmp, p)


def _json_default(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o) if np.isfinite(o) else None
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def _clean_json(o):
    """Replace NaN / inf by None and numpy scalars by Python numbers (JSON for the browser)."""
    if isinstance(o, dict):
        return {k: _clean_json(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean_json(v) for v in o]
    if isinstance(o, np.ndarray):
        return _clean_json(o.tolist())
    if isinstance(o, (np.floating, float)):
        v = float(o)
        return v if math.isfinite(v) else None
    if isinstance(o, np.integer):
        return int(o)
    return o


# =================================================================================================================
# reading results
# =================================================================================================================

def time_dirs(case, region=""):
    out = []
    for t in pm.time_dirs(case):
        if t == "0":
            continue
        d = os.path.join(case, t, region) if region else os.path.join(case, t)
        if os.path.isdir(d):
            out.append(t)
    return out


def latest_time(case, region=""):
    ts = time_dirs(case, region)
    if not ts:
        raise ValidationError("Sonuç yok: çözücü henüz bir zaman adımı yazmamış (önce vakayı çalıştırın).")
    return ts[-1]


def read_mesh(case, region=""):
    d = os.path.join(case, "constant", region, "polyMesh") if region else os.path.join(case, "constant", "polyMesh")
    if not pm.exists(os.path.join(d, "faces")):
        raise ValidationError(f"Mesh bulunamadı: {os.path.relpath(d, case)}")
    return pm.Mesh(d)


def read_field(case, t, name, mesh, region=""):
    p = os.path.join(case, t, region, name) if region else os.path.join(case, t, name)
    if not pm.exists(p):
        raise ValidationError(f"Alan bulunamadı: {t}/{(region + '/') if region else ''}{name}")
    return pm.Field(p, mesh)


def structured(mesh, values, ndigits=9):
    """Cell values of a 2-D tensor-product (multi-block) mesh as a grid: xs, ys, A[j, i] (NaN where no cell)."""
    cc = mesh.cell_centres()
    kx = np.round(cc[:, 0], ndigits)
    ky = np.round(cc[:, 1], ndigits)
    xs, ix = np.unique(kx, return_inverse=True)
    ys, iy = np.unique(ky, return_inverse=True)
    vals = np.asarray(values, dtype=float)
    shape = (len(ys), len(xs)) + vals.shape[1:]
    A = np.full(shape, np.nan)
    A[iy, ix] = vals
    return xs, ys, A


def column_at(xs, A, x0):
    """Values on the line x = x0, linearly interpolated between the neighbouring cell columns."""
    i = int(np.clip(np.searchsorted(xs, x0), 1, len(xs) - 1))
    w = (x0 - xs[i - 1]) / (xs[i] - xs[i - 1])
    return (1.0 - w) * A[:, i - 1] + w * A[:, i]


def row_at(ys, A, y0):
    j = int(np.clip(np.searchsorted(ys, y0), 1, len(ys) - 1))
    w = (y0 - ys[j - 1]) / (ys[j] - ys[j - 1])
    return (1.0 - w) * A[j - 1, :] + w * A[j, :]


def read_dat(path):
    """postProcessing table -> (names, 2-D array). Column names from the last '#' line before the data."""
    names, rows = [], []
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            s = ln.strip()
            if not s:
                continue
            if s.startswith("#"):
                if not rows:
                    names = s.lstrip("#").split()
                continue
            try:
                rows.append([float(x) for x in s.replace("(", " ").replace(")", " ").split()])
            except ValueError:
                continue
    if not rows:
        return names, np.zeros((0, len(names)))
    n = min(len(r) for r in rows)
    return names, np.array([r[:n] for r in rows])


# =================================================================================================================
# verdicts
# =================================================================================================================

RANK = {"pass": 0, "warn": 1, "fail": 2, "info": -1}


def metric(key, label, value, ref, err, tol_pass, tol_warn, unit="", err_label="", tol_text="", note="", digits=4):
    """One compared quantity. err is compared with tol_pass / tol_warn (same unit as err)."""
    if err is None or not np.isfinite(err):
        verdict = "fail"
    else:
        verdict = "pass" if err <= tol_pass else ("warn" if err <= tol_warn else "fail")
    return {"key": key, "label": label, "value": value, "ref": ref, "unit": unit, "err": err, "errLabel": err_label,
            "tolPass": tol_pass, "tolWarn": tol_warn, "tolText": tol_text, "verdict": verdict, "note": note,
            "digits": digits, "rel": "%" in tol_text}     # rel: err is a fraction shown as a percentage


def info(key, label, value, unit="", note="", digits=4):
    return {"key": key, "label": label, "value": value, "unit": unit, "verdict": "info", "note": note, "digits": digits}


def overall(metrics):
    v = [m["verdict"] for m in metrics if m["verdict"] != "info"]
    if not v:
        return "fail"
    return max(v, key=lambda x: RANK[x])


def series(name, x, y, ref=False, dash=None):
    return {"name": name, "x": np.asarray(x, float).tolist(), "y": np.asarray(y, float).tolist(), "ref": bool(ref),
            "dash": dash}


def pct(a):
    return f"%{a:g}"


# =================================================================================================================
# 1. lid-driven cavity
# =================================================================================================================

def build_cavity(case, re=100, n=64):
    nu = 1.0 / re
    patch_types = {"movingWall": "wall", "fixedWalls": "wall"}
    bm = grid2d([0, 1], [(n, 1)], [0, 1], [(n, 1)], 0.1, patch_types,
                lambda side, i, j: "movingWall" if side == "ymax" else "fixedWalls")
    _write(case, "system/blockMeshDict", "blockMeshDict", bm)
    if re <= 100:
        app, dt, end, wint = "icoFoam", 0.005, 20, 1000
        _write(case, "constant/transportProperties", "transportProperties", f"nu              {_num(nu)};")
        _write(case, "system/controlDict", "controlDict", _control(app, end, dt, "timeStep", wint))
        _write(case, "system/fvSchemes", "fvSchemes", """ddtSchemes
{
    default         Euler;
}

gradSchemes
{
    default         Gauss linear;
}

divSchemes
{
    default         none;
    div(phi,U)      Gauss linear;
}

laplacianSchemes
{
    default         Gauss linear orthogonal;
}

interpolationSchemes
{
    default         linear;
}

snGradSchemes
{
    default         orthogonal;
}""")
        _write(case, "system/fvSolution", "fvSolution", """solvers
{
    p
    {
        solver          PCG;
        preconditioner  DIC;
        tolerance       1e-07;
        relTol          0.05;
    }
    pFinal
    {
        solver          PCG;
        preconditioner  DIC;
        tolerance       1e-07;
        relTol          0;
    }
    U
    {
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-07;
        relTol          0;
    }
}

PISO
{
    nCorrectors     2;
    nNonOrthogonalCorrectors 0;
    pRefCell        0;
    pRefValue       0;
}""")
    else:
        app = "simpleFoam"
        _laminar(case, nu)
        _write(case, "system/controlDict", "controlDict",
               _control(app, 6000, 1, "timeStep", 6000, functions=_residuals_fo(["U", "p"])))
        _write(case, "system/fvSchemes", "fvSchemes", STEADY_SCHEMES)
        sol = _simple_solution("1e-06", "1e-07").replace("    nNonOrthogonalCorrectors 0;",
                                                          "    nNonOrthogonalCorrectors 0;\n    pRefCell        0;\n"
                                                          "    pRefValue       0;")
        _write(case, "system/fvSolution", "fvSolution", sol)
    _field(case, "U", "volVectorField", "[0 1 -1 0 0 0 0]", "uniform (0 0 0)",
           {"movingWall": {"type": "fixedValue", "value": "uniform (1 0 0)"}, "fixedWalls": {"type": "noSlip"},
            "frontAndBack": {"type": "empty"}})
    _field(case, "p", "volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0",
           {"movingWall": {"type": "zeroGradient"}, "fixedWalls": {"type": "zeroGradient"},
            "frontAndBack": {"type": "empty"}})
    return [CLEAN_STEP, {"app": "blockMesh"}, {"app": app}, EVAL_STEP]


def _cavity_profiles(case, t, mesh):
    U = read_field(case, t, "U", mesh).internal
    xs, ys, A = structured(mesh, U)
    u_c = column_at(xs, A[..., 0], 0.5)          # u on x = 0.5 at the cell-centre heights
    v_c = row_at(ys, A[..., 1], 0.5)             # v on y = 0.5 at the cell-centre abscissae
    yy = np.concatenate([[0.0], ys, [1.0]])
    uu = np.concatenate([[0.0], u_c, [1.0]])
    xx = np.concatenate([[0.0], xs, [1.0]])
    vv = np.concatenate([[0.0], v_c, [0.0]])
    return yy, uu, xx, vv


def eval_cavity(case, re=100):
    mesh = read_mesh(case)
    t = latest_time(case)
    yy, uu, xx, vv = _cavity_profiles(case, t, mesh)
    gy, gu = np.array(VD.GHIA_Y), np.array(VD.GHIA_U[re])
    gx, gv = np.array(VD.GHIA_X), np.array(VD.GHIA_V[re])
    inner_u = (gy > 0) & (gy < 1)
    inner_v = (gx > 0) & (gx < 1)
    su = np.interp(gy, yy, uu)
    sv = np.interp(gx, xx, vv)
    du = np.abs(su - gu)[inner_u]
    dv = np.abs(sv - gv)[inner_v]
    tp, tw = (0.02, 0.05) if re <= 100 else (0.03, 0.06)
    tol = f"|Δ|/U_kapak ≤ {tp:g} geçti, ≤ {tw:g} uyarı"
    metrics = [
        metric("u", "u(y) dikey merkez çizgisinde (x = 0.5), en büyük sapma", float(du.max()), None, float(du.max()),
               tp, tw, err_label="max |u − u_Ghia| / U", tol_text=tol,
               note=f"RMS {np.sqrt(np.mean(du ** 2)):.4f}; 15 iç nokta"),
        metric("v", "v(x) yatay merkez çizgisinde (y = 0.5), en büyük sapma", float(dv.max()), None, float(dv.max()),
               tp, tw, err_label="max |v − v_Ghia| / U", tol_text=tol,
               note=f"RMS {np.sqrt(np.mean(dv ** 2)):.4f}; 15 iç nokta"),
    ]
    i_min = int(np.argmin(uu))
    metrics.append(info("umin", "u_min (dikey merkez çizgisi)", float(uu[i_min]),
                        note=f"y = {yy[i_min]:.4f}; Ghia: {gu.min():.5f} (y = {gy[np.argmin(gu)]:.4f})"))
    notes = []
    ts = time_dirs(case)
    if len(ts) >= 2:
        y2, u2, x2, v2 = _cavity_profiles(case, ts[-2], mesh)
        ch = max(float(np.max(np.abs(u2 - uu))), float(np.max(np.abs(v2 - vv))))
        metrics.append(info("steady", f"Durağanlık: t = {ts[-2]} → {t} arasında en büyük değişim", ch,
                            note="0.001'den küçükse akış durağan kabul edilir"))
        if ch > 1e-3:
            notes.append("Merkez çizgisi hızları son iki yazım arasında hâlâ değişiyor: endTime artırılabilir.")
    plots = [
        {"id": "u", "title": "u hızı, dikey merkez çizgisi (x = 0.5)", "xLabel": "y / L", "yLabel": "u / U_kapak",
         "series": [series("myFoam (OpenFOAM)", yy, uu), series("Ghia vd. (1982)", gy[::-1], gu[::-1], ref=True)]},
        {"id": "v", "title": "v hızı, yatay merkez çizgisi (y = 0.5)", "xLabel": "x / L", "yLabel": "v / U_kapak",
         "series": [series("myFoam (OpenFOAM)", xx, vv), series("Ghia vd. (1982)", gx[::-1], gv[::-1], ref=True)]},
    ]
    tables = [{"title": "Tablo I: u(y), x = 0.5", "head": ["y", "Ghia u", "myFoam u", "fark"],
               "rows": [[gy[k], gu[k], su[k], su[k] - gu[k]] for k in range(len(gy))]},
              {"title": "Tablo II: v(x), y = 0.5", "head": ["x", "Ghia v", "myFoam v", "fark"],
               "rows": [[gx[k], gv[k], sv[k], sv[k] - gv[k]] for k in range(len(gx))]}]
    return {"time": t, "metrics": metrics, "plots": plots, "tables": tables, "notes": notes, "nCells": mesh.nCells}


# =================================================================================================================
# 2. plane Poiseuille flow
# =================================================================================================================

POIS = {"H": 1.0, "L": 10.0, "U": 1.0, "nu": 0.1, "nx": 100, "ny": 30, "xProfile": 8.0, "fit": (4.0, 9.0)}


def build_poiseuille(case):
    P = POIS
    pt = {"inlet": "patch", "outlet": "patch", "walls": "wall"}
    bm = grid2d([0, P["L"]], [(P["nx"], 1)], [0, P["H"]], [(P["ny"], 1)], 0.1 * P["H"], pt,
                lambda s, i, j: {"xmin": "inlet", "xmax": "outlet"}.get(s, "walls"))
    _write(case, "system/blockMeshDict", "blockMeshDict", bm)
    _laminar(case, P["nu"])
    _write(case, "system/controlDict", "controlDict",
           _control("simpleFoam", 3000, 1, "timeStep", 3000, functions=_residuals_fo(["U", "p"])))
    _write(case, "system/fvSchemes", "fvSchemes", STEADY_SCHEMES)
    _write(case, "system/fvSolution", "fvSolution", _simple_solution("1e-07", "1e-08"))
    _field(case, "U", "volVectorField", "[0 1 -1 0 0 0 0]", "uniform (0 0 0)",
           {"inlet": {"type": "fixedValue", "value": f"uniform ({_num(P['U'])} 0 0)"},
            "outlet": {"type": "zeroGradient"}, "walls": {"type": "noSlip"}, "frontAndBack": {"type": "empty"}})
    _field(case, "p", "volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0",
           {"inlet": {"type": "zeroGradient"}, "outlet": {"type": "fixedValue", "value": "uniform 0"},
            "walls": {"type": "zeroGradient"}, "frontAndBack": {"type": "empty"}})
    return [CLEAN_STEP, {"app": "blockMesh"}, {"app": "simpleFoam"}, EVAL_STEP]


def eval_poiseuille(case):
    P = POIS
    mesh = read_mesh(case)
    t = latest_time(case)
    U = read_field(case, t, "U", mesh).internal
    p = read_field(case, t, "p", mesh).internal
    xs, ys, A = structured(mesh, U)
    _, _, Pg = structured(mesh, p)
    H, Um = P["H"], P["U"]
    u_prof = column_at(xs, A[..., 0], P["xProfile"])
    eta = ys / H
    u_an = VD.poiseuille_u(eta, Um)
    err_u = float(np.max(np.abs(u_prof - u_an)) / (1.5 * Um))
    p_cl = row_at(ys, Pg, 0.5 * H)
    sel = (xs >= P["fit"][0]) & (xs <= P["fit"][1])
    slope = float(np.polyfit(xs[sel], p_cl[sel], 1)[0])
    g_an = VD.poiseuille_dpdx(P["nu"], Um, H)
    err_g = abs(slope - g_an) / abs(g_an)
    c2, c1, c0 = np.polyfit(eta, u_prof, 2)           # the discrete solution is a parabola: its apex
    umax = float(c0 - c1 * c1 / (4.0 * c2))
    widths = np.diff(np.concatenate([[0.0], 0.5 * (ys[:-1] + ys[1:]), [H]]))
    q = float(np.sum(u_prof * widths))                 # finite-volume flow rate of the section
    metrics = [
        metric("profile", f"Hız profili x = {P['xProfile']:g}·H'de, en büyük sapma", err_u, None, err_u, 0.01, 0.03,
               err_label="max |u − u_analitik| / u_max", tol_text="≤ 0.01 geçti, ≤ 0.03 uyarı"),
        metric("dpdx", "Basınç gradyanı dp/dx (kinematik, p/ρ)", slope, g_an, err_g, 0.01, 0.03,
               err_label="|Δ| / |dp/dx|", tol_text="göreli hata ≤ %1 geçti, ≤ %3 uyarı",
               note=f"x = {P['fit'][0]:g}–{P['fit'][1]:g} aralığında merkez çizgisi basıncına doğru uydurma"),
        metric("umax", "u_max / U_ort", umax / Um, 1.5, abs(umax / Um - 1.5) / 1.5, 0.01, 0.03,
               err_label="göreli hata", tol_text="≤ %1 geçti, ≤ %3 uyarı",
               note="hücre değerlerine uydurulan parabolün tepe noktası"),
        info("flow", "Debi (profil integrali) / (U_ort·H)", q / (Um * H), note="süreklilik denetimi, 1 olmalı"),
    ]
    xa = np.linspace(0, P["L"], 41)
    plots = [
        {"id": "u", "title": f"Hız profili, x = {P['xProfile']:g}·H", "xLabel": "y / H", "yLabel": "u / U_ort",
         "series": [series("myFoam (OpenFOAM)", eta, u_prof / Um),
                    series("Analitik: 6η(1−η)", np.linspace(0, 1, 101), VD.poiseuille_u(np.linspace(0, 1, 101)), ref=True)]},
        {"id": "p", "title": "Merkez çizgisi basıncı (kinematik)", "xLabel": "x / H", "yLabel": "p / ρ",
         "series": [series("myFoam (OpenFOAM)", xs / H, p_cl),
                    series("Analitik gelişmiş akış: −12νU/H²·(x − L)", xa / H, g_an * (xa - P["L"]), ref=True)]},
    ]
    return {"time": t, "metrics": metrics, "plots": plots, "tables": [], "notes": [
        "Girişte düzgün hız verilir; profil girişten yaklaşık 1–2·H sonra gelişir. Karşılaştırma gelişmiş bölgede yapılır."],
        "nCells": mesh.nCells}


# =================================================================================================================
# 3. laminar flat plate (Blasius)
# =================================================================================================================

BLAS = {"U": 1.0, "nu": 1e-5, "L": 1.0, "up": 0.2, "H": 0.1, "nxUp": 20, "nxPlate": 100, "ny": 60, "dy0": 2e-4,
        "dx0": 2.5e-3, "xProfile": 0.5, "cfRange": (0.1, 0.9)}


def build_blasius(case):
    B = BLAS
    rx_plate = _ratio(B["L"], B["nxPlate"], B["dx0"], at_start=True)
    rx_up = _ratio(B["up"], B["nxUp"], B["dx0"] * 1.2, at_start=False)
    ry = _ratio(B["H"], B["ny"], B["dy0"], at_start=True)
    pt = {"inlet": "patch", "outlet": "patch", "top": "patch", "symmetryFront": "symmetryPlane", "plate": "wall"}

    def patch_of(side, i, j):
        if side == "xmin":
            return "inlet"
        if side == "xmax":
            return "outlet"
        if side == "ymax":
            return "top"
        return "symmetryFront" if i == 0 else "plate"

    bm = grid2d([-B["up"], 0, B["L"]], [(B["nxUp"], rx_up), (B["nxPlate"], rx_plate)], [0, B["H"]],
                [(B["ny"], ry)], 0.01, pt, patch_of)
    _write(case, "system/blockMeshDict", "blockMeshDict", bm)
    _laminar(case, B["nu"])
    _write(case, "system/controlDict", "controlDict",
           _control("simpleFoam", 4000, 1, "timeStep", 4000, functions=_residuals_fo(["U", "p"])))
    _write(case, "system/fvSchemes", "fvSchemes", STEADY_SCHEMES)
    _write(case, "system/fvSolution", "fvSolution", _simple_solution("1e-06", "1e-07"))
    u = f"uniform ({_num(B['U'])} 0 0)"
    _field(case, "U", "volVectorField", "[0 1 -1 0 0 0 0]", u,
           {"inlet": {"type": "fixedValue", "value": u}, "outlet": {"type": "zeroGradient"},
            "top": {"type": "zeroGradient"}, "symmetryFront": {"type": "symmetryPlane"},
            "plate": {"type": "noSlip"}, "frontAndBack": {"type": "empty"}})
    _field(case, "p", "volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0",
           {"inlet": {"type": "zeroGradient"}, "outlet": {"type": "fixedValue", "value": "uniform 0"},
            "top": {"type": "fixedValue", "value": "uniform 0"}, "symmetryFront": {"type": "symmetryPlane"},
            "plate": {"type": "zeroGradient"}, "frontAndBack": {"type": "empty"}})
    return [CLEAN_STEP, {"app": "blockMesh"}, {"app": "simpleFoam"}, EVAL_STEP]


def wall_profile(mesh, U, patch, nu):
    """Plate faces: x of the face centre, nu * du_t/dn from the first cell (laminar wall shear / rho)."""
    b = mesh.patch(patch)
    if not b or not b["nFaces"]:
        raise ValidationError(f"Yama bulunamadı: {patch}")
    f = np.arange(b["startFace"], b["startFace"] + b["nFaces"])
    fc = mesh.face_centres()[f]
    sf = mesh.face_areas()[f]
    n = sf / np.linalg.norm(sf, axis=1)[:, None]
    own = mesh.owner[f]
    cc = mesh.cell_centres()[own]
    d = np.abs(np.einsum("ij,ij->i", cc - fc, n))
    ut = U[own] - np.einsum("ij,ij->i", U[own], n)[:, None] * n
    order = np.argsort(fc[:, 0])
    return fc[order, 0], (nu * ut[:, 0] / d)[order], d[order], ut[order, 0]


def eval_blasius(case):
    B = BLAS
    mesh = read_mesh(case)
    t = latest_time(case)
    U = read_field(case, t, "U", mesh).internal
    x, tau, _, _ = wall_profile(mesh, U, "plate", B["nu"])
    Ue = B["U"]
    rex = Ue * x / B["nu"]
    cf = 2.0 * tau / Ue ** 2
    cf_b = 2.0 * VD.BLASIUS_FPP0 / np.sqrt(np.maximum(rex, 1e-30))
    sel = (x >= B["cfRange"][0] * B["L"]) & (x <= B["cfRange"][1] * B["L"])
    rel = np.abs(cf[sel] - cf_b[sel]) / cf_b[sel]
    xs, ys, A = structured(mesh, U)
    x0 = B["xProfile"] * B["L"]
    u0 = column_at(xs, A[..., 0], x0) / Ue
    eta = ys * math.sqrt(Ue / (B["nu"] * x0))
    bl = VD.blasius()
    f_ref = np.interp(eta, bl["eta"], bl["fp"])
    sel_p = eta <= 8.0
    err_p = float(np.max(np.abs(u0[sel_p] - f_ref[sel_p])))
    k = int(np.argmin(np.abs(x - x0)))
    metrics = [
        metric("cf", f"Yerel sürtünme katsayısı Cf, x/L = {B['cfRange'][0]:g}–{B['cfRange'][1]:g} ortalama sapma",
               float(np.mean(rel)), None, float(np.mean(rel)), 0.03, 0.06, err_label="ortalama |Cf − Cf_Blasius| / Cf_Blasius",
               tol_text="≤ %3 geçti, ≤ %6 uyarı", note=f"en büyük göreli sapma %{100 * rel.max():.2f}"),
        metric("cf05", f"Cf·√Re_x (x/L = {x[k]:.3f})", float(cf[k] * math.sqrt(rex[k])), 0.664,
               abs(cf[k] * math.sqrt(rex[k]) - 0.664) / 0.664, 0.03, 0.06, err_label="göreli hata",
               tol_text="≤ %3 geçti, ≤ %6 uyarı"),
        metric("profile", f"u/U profili, x = {x0:g} (Re_x = {Ue * x0 / B['nu']:.3g}), en büyük sapma", err_p, None,
               err_p, 0.02, 0.05, err_label="max |u/U − f′(η)|, η ≤ 8", tol_text="≤ 0.02 geçti, ≤ 0.05 uyarı"),
        info("fpp0", "Blasius f″(0) (Python atış çözümü)", bl["fpp0"], note="beklenen 0.332057"),
    ]
    xx = np.linspace(0.05 * B["L"], B["L"], 200)
    show = x >= 0.05 * B["L"]               # Cf is singular at the leading edge: keep the plot readable
    plots = [
        {"id": "cf", "title": "Yerel sürtünme katsayısı", "xLabel": "x / L", "yLabel": "Cf",
         "series": [series("myFoam (OpenFOAM)", x[show], cf[show]),
                    series("Blasius: 0.664/√Re_x", xx, 0.664 / np.sqrt(Ue * xx / B["nu"]), ref=True)],
         "vlines": [{"x": B["cfRange"][0] * B["L"], "label": "karşılaştırma aralığı"},
                    {"x": B["cfRange"][1] * B["L"], "label": ""}]},
        {"id": "u", "title": f"Hız profili, x = {x0:g} (benzerlik değişkeni)", "xLabel": "η = y·√(U/(ν·x))",
         "yLabel": "u / U",
         "series": [series("myFoam (OpenFOAM)", eta[sel_p], u0[sel_p]),
                    series("Blasius f′(η)", [e for e in bl["eta"] if e <= 8.0], bl["fp"][:len([e for e in bl["eta"] if e <= 8.0])], ref=True)]},
    ]
    return {"time": t, "metrics": metrics, "plots": plots, "tables": [], "notes": [
        "Ön kenarın yakınında (x/L < 0.1) Navier–Stokes çözümü sınır tabaka yaklaşımından ayrılır; bu bölge "
        "karşılaştırmaya alınmaz."], "nCells": mesh.nCells}


# =================================================================================================================
# 4. circular cylinder, Re = 100
# =================================================================================================================

CYL = {"D": 1.0, "U": 1.0, "nu": 0.01, "a": 2.0, "Xu": 15.0, "Xd": 25.0, "Yh": 15.0, "Nc": 40, "Nr": 32,
       "Nu": 24, "Nd": 60, "Nt": 24, "dr0": 0.0125, "end": 150.0, "window": 60.0, "kick": (3.0, 4.0)}


def build_cylinder(case):
    C = CYL
    R, a = 0.5 * C["D"], C["a"]
    dz = C["D"]
    edge = 2.0 * a / C["Nc"]
    gr = _ratio(a - R, C["Nr"], C["dr0"], at_start=True)
    gu = _ratio(C["Xu"] - a, C["Nu"], edge, at_start=False)
    gd = _ratio(C["Xd"] - a, C["Nd"], edge, at_start=True)
    gt = _ratio(C["Yh"] - a, C["Nt"], edge, at_start=True)
    gb = 1.0 / gt
    X = [-C["Xu"], -a, a, C["Xd"]]
    Y = [-C["Yh"], -a, a, C["Yh"]]
    pts2 = {}
    for i in range(4):
        for j in range(4):
            pts2[("P", i, j)] = (X[i], Y[j])
    angles = [-45.0, 45.0, 135.0, 225.0]
    for q, th in enumerate(angles):
        pts2[("C", q)] = (R * math.cos(math.radians(th)), R * math.sin(math.radians(th)))
    keys = list(pts2)
    verts = [(pts2[k][0], pts2[k][1], 0.0) for k in keys] + [(pts2[k][0], pts2[k][1], dz) for k in keys]
    idx = {k: n for n, k in enumerate(keys)}
    off = len(keys)

    def hexv(*ks):
        b = [idx[k] for k in ks]
        return b + [x + off for x in b]

    P = lambda i, j: ("P", i, j)  # noqa: E731
    Cq = lambda q: ("C", q)       # noqa: E731
    blocks, patches = [], {"inlet": [], "outlet": [], "top": [], "bottom": [], "cylinder": [], "frontAndBack": []}
    # O-grid: radial (local x) from the cylinder to the square, circumferential (local y) counter-clockwise
    ring = [(Cq(0), P(2, 1), P(2, 2), Cq(1)), (Cq(1), P(2, 2), P(1, 2), Cq(2)),
            (Cq(2), P(1, 2), P(1, 1), Cq(3)), (Cq(3), P(1, 1), P(2, 1), Cq(0))]
    for r in ring:
        hv = hexv(*r)
        blocks.append((hv, (C["Nr"], C["Nc"], 1), (gr, 1, 1)))
        patches["cylinder"].append(_face(hv, "xmin"))
        patches["frontAndBack"] += [_face(hv, "zmin"), _face(hv, "zmax")]
    nx = [C["Nu"], C["Nc"], C["Nd"]]
    ny = [C["Nt"], C["Nc"], C["Nt"]]
    gx = [gu, 1.0, gd]
    gy = [gb, 1.0, gt]
    for j in range(3):
        for i in range(3):
            if i == 1 and j == 1:
                continue
            hv = hexv(P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1))
            blocks.append((hv, (nx[i], ny[j], 1), (gx[i], gy[j], 1)))
            if i == 0:
                patches["inlet"].append(_face(hv, "xmin"))
            if i == 2:
                patches["outlet"].append(_face(hv, "xmax"))
            if j == 0:
                patches["bottom"].append(_face(hv, "ymin"))
            if j == 2:
                patches["top"].append(_face(hv, "ymax"))
            patches["frontAndBack"] += [_face(hv, "zmin"), _face(hv, "zmax")]
    edges = []
    for q in range(4):
        th = math.radians(angles[q] + 45.0)
        m = (R * math.cos(th), R * math.sin(th))
        for z, o in ((0.0, 0), (dz, off)):
            edges.append(f"arc {idx[Cq(q)] + o} {idx[Cq((q + 1) % 4)] + o} ({_num(round(m[0], 12))} "
                         f"{_num(round(m[1], 12))} {_num(z)})")
    types = {"inlet": "patch", "outlet": "patch", "top": "symmetryPlane", "bottom": "symmetryPlane",
             "cylinder": "wall", "frontAndBack": "empty"}
    _write(case, "system/blockMeshDict", "blockMeshDict",
           _bmd_text(verts, blocks, [(n, types[n], f) for n, f in patches.items()], edges))
    _laminar(case, C["nu"])
    fo = f"""    forceCoeffs
    {{
        type            forceCoeffs;
        libs            (forces);
        writeControl    timeStep;
        writeInterval   1;
        log             false;
        patches         (cylinder);
        rho             rhoInf;
        rhoInf          1;
        CofR            (0 0 0);
        liftDir         (0 1 0);
        dragDir         (1 0 0);
        pitchAxis       (0 0 1);
        magUInf         {_num(C['U'])};
        lRef            {_num(C['D'])};
        Aref            {_num(C['D'] * dz)};
    }}
{_residuals_fo(["U", "p"])}"""
    _write(case, "system/controlDict", "controlDict",
           _control("pimpleFoam", C["end"], 0.002, "adjustable", 25,
                    extra="adjustTimeStep  yes;\nmaxCo           0.8;\nmaxDeltaT       0.02;", functions=fo))
    _write(case, "system/fvSchemes", "fvSchemes", """ddtSchemes
{
    default         backward;
}

gradSchemes
{
    default         Gauss linear;
}

divSchemes
{
    default         none;
    div(phi,U)      Gauss linearUpwind grad(U);
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}

laplacianSchemes
{
    default         Gauss linear corrected;
}

interpolationSchemes
{
    default         linear;
}

snGradSchemes
{
    default         corrected;
}""")
    _write(case, "system/fvSolution", "fvSolution", """solvers
{
    p
    {
        solver          GAMG;
        smoother        GaussSeidel;
        tolerance       1e-06;
        relTol          0.01;
    }
    pFinal
    {
        solver          GAMG;
        smoother        GaussSeidel;
        tolerance       1e-07;
        relTol          0;
    }
    U
    {
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-07;
        relTol          0;
    }
    UFinal
    {
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-07;
        relTol          0;
    }
}

PIMPLE
{
    momentumPredictor yes;
    nOuterCorrectors 1;
    nCorrectors     2;
    nNonOrthogonalCorrectors 1;
}""")
    k0, k1 = C["kick"]
    _field(case, "U", "volVectorField", "[0 1 -1 0 0 0 0]", f"uniform ({_num(C['U'])} 0 0)",
           {"inlet": {"type": "uniformFixedValue",
                      # a short transverse gust starts the shedding early (symmetric flow would wait for round-off)
                      "uniformValue": f"table ((0 (1 0 0)) ({_num(k0 - 1)} (1 0 0)) ({_num(k0)} (1 0.3 0)) "
                                      f"({_num(k1)} (1 0.3 0)) ({_num(k1 + 1)} (1 0 0)) (1e6 (1 0 0)))",
                      "value": f"uniform ({_num(C['U'])} 0 0)"},
            "outlet": {"type": "inletOutlet", "inletValue": "uniform (0 0 0)", "value": f"uniform ({_num(C['U'])} 0 0)"},
            "top": {"type": "symmetryPlane"}, "bottom": {"type": "symmetryPlane"},
            "cylinder": {"type": "noSlip"}, "frontAndBack": {"type": "empty"}})
    _field(case, "p", "volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0",
           {"inlet": {"type": "zeroGradient"}, "outlet": {"type": "fixedValue", "value": "uniform 0"},
            "top": {"type": "symmetryPlane"}, "bottom": {"type": "symmetryPlane"},
            "cylinder": {"type": "zeroGradient"}, "frontAndBack": {"type": "empty"}})
    return [CLEAN_STEP, {"app": "blockMesh"}, {"app": "pimpleFoam"}, EVAL_STEP]


def force_history(case, fo="forceCoeffs"):
    base = os.path.join(case, "postProcessing", fo)
    if not os.path.isdir(base):
        raise ValidationError("postProcessing/forceCoeffs yok: çözücü kuvvet katsayılarını yazmamış.")
    chunks, names = [], None

    def tnum(s):
        try:
            return float(s)
        except ValueError:
            return -1.0

    for t in sorted(os.listdir(base), key=tnum):
        for fn in ("coefficient.dat", "forceCoeffs.dat"):
            p = os.path.join(base, t, fn)
            if os.path.exists(p):
                nm, arr = read_dat(p)
                if len(arr):
                    names = nm
                    chunks.append(arr)
    if not chunks or not names:
        raise ValidationError("forceCoeffs tablosu boş.")
    arr = np.concatenate(chunks)
    col = {n: i for i, n in enumerate(names)}
    if "Cd" not in col or "Cl" not in col:
        raise ValidationError(f"forceCoeffs sütunları beklenenden farklı: {' '.join(names)}")
    t = arr[:, col.get("Time", 0)]
    order = np.argsort(t, kind="stable")
    t = t[order]
    keep = np.concatenate([np.diff(t) > 0, [True]])        # restarted runs: keep the last value of each time
    return t[keep], arr[order][keep][:, col["Cd"]], arr[order][keep][:, col["Cl"]]


def upward_crossings(t, y):
    """Times where y crosses its mean upwards (linear interpolation)."""
    s = y - y.mean()
    i = np.nonzero((s[:-1] < 0) & (s[1:] >= 0))[0]
    return t[i] - s[i] * (t[i + 1] - t[i]) / (s[i + 1] - s[i])


def eval_cylinder(case):
    C = CYL
    t, cd, cl = force_history(case)
    if len(t) < 50:
        raise ValidationError("Kuvvet geçmişi çok kısa.")
    t_end = float(t[-1])
    w0 = max(t_end - C["window"], 0.4 * t_end)
    sel = t >= w0
    tw, cdw, clw = t[sel], cd[sel], cl[sel]
    amp = 0.5 * float(clw.max() - clw.min())
    notes = []
    metrics = []
    plots = []
    zc = upward_crossings(tw, clw)
    if amp < 0.05 or len(zc) < 4:
        metrics.append(metric("st", "Strouhal sayısı St = f·D/U", None, VD.CYL_ST_REF, None, 0.03, 0.06,
                              err_label="göreli hata", tol_text="≤ %3 geçti, ≤ %6 uyarı",
                              note="girdap kopması oluşmadı ya da analiz penceresinde 3'ten az periyot var"))
        st = None
        cd_mean = float(cdw.mean())
    else:
        periods = np.diff(zc)
        T = float(periods.mean())
        st = C["D"] / (C["U"] * T)
        m = (tw >= zc[0]) & (tw <= zc[-1])          # integer number of periods
        cd_mean = float(np.trapezoid(cdw[m], tw[m]) / (zc[-1] - zc[0])) if hasattr(np, "trapezoid") else \
            float(np.trapz(cdw[m], tw[m]) / (zc[-1] - zc[0]))
        spread = float(periods.std() / T) if len(periods) > 1 else 0.0
        metrics.append(metric("st", "Strouhal sayısı St = f·D/U", st, VD.CYL_ST_REF, abs(st - VD.CYL_ST_REF) / VD.CYL_ST_REF,
                              0.03, 0.06, err_label="|St − 0.165| / 0.165", tol_text="≤ %3 geçti, ≤ %6 uyarı",
                              note=f"{len(periods)} periyot (Cl'nin yukarı sıfır geçişlerinden), periyot sapması "
                                   f"%{100 * spread:.2f}; Williamson eğrisi St(100) = {VD.williamson_st(100):.4f}",
                              digits=4))
        if spread > 0.02:
            notes.append("Periyotlar hâlâ değişiyor: girdap kopması tam oturmamış olabilir (endTime artırılabilir).")
    metrics.append(metric("cd", "Ortalama sürükleme katsayısı C̄_D", cd_mean, VD.CYL_CD_REF,
                          abs(cd_mean - VD.CYL_CD_REF) / VD.CYL_CD_REF, 0.05, 0.10, err_label="|C̄_D − 1.33| / 1.33",
                          tol_text="≤ %5 geçti, ≤ %10 uyarı (2B çözümlerin yayılımı 1.32–1.35)"))
    metrics.append(info("clamp", "Kaldırma genliği C_L'", amp, note="bilgi amaçlı (referans karşılaştırması yok)"))
    metrics.append(info("window", "Analiz penceresi", f"t = {w0:.1f} – {t_end:.1f}", note="D/U birimiyle"))
    # spectrum of Cl in the window (display): uniform resampling, Hann window, zero padding
    spec_x, spec_y = [], []
    if len(tw) > 16 and tw[-1] > tw[0]:
        dt = float(np.median(np.diff(tw)))
        tu = np.arange(tw[0], tw[-1], dt)
        cu = np.interp(tu, tw, clw)
        cu = (cu - cu.mean()) * np.hanning(len(cu))
        nfft = 1 << int(math.ceil(math.log2(len(cu) * 8)))
        sp = np.abs(np.fft.rfft(cu, nfft))
        fr = np.fft.rfftfreq(nfft, dt) * C["D"] / C["U"]
        m = fr <= 0.5
        spec_x, spec_y = fr[m], sp[m] / (sp[m].max() or 1.0)
    every = max(1, len(t) // 3000)
    plots.append({"id": "cl", "title": "Kaldırma ve sürükleme katsayıları", "xLabel": "t·U/D", "yLabel": "C_L, C_D",
                  "series": [series("C_L", t[::every], cl[::every]), series("C_D", t[::every], cd[::every])],
                  "vlines": [{"x": w0, "label": "analiz başlangıcı"}]})
    if len(spec_x):
        plots.append({"id": "fft", "title": "C_L spektrumu", "xLabel": "St = f·D/U", "yLabel": "genlik (normalize)",
                      "series": [series("myFoam (OpenFOAM)", spec_x, spec_y)],
                      "vlines": [{"x": VD.CYL_ST_REF, "label": "Williamson St ≈ 0.165"}]})
    return {"time": f"{t_end:g}", "metrics": metrics, "plots": plots, "tables": [], "notes": notes,
            "nCells": _ncells(case)}


def _ncells(case, region=""):
    try:
        return read_mesh(case, region).nCells
    except Exception:  # noqa
        return None


# =================================================================================================================
# 5. backward-facing step (Driver & Seegmiller 1985), k-omega SST
# =================================================================================================================

BFS = {"h": 1.0, "U": 1.0, "Lu": 84.0, "Ld": 30.0, "Hup": 8.0, "nxUp": 60, "nxDown": 150, "dxStep": 0.04,
       "dyWall": 0.02, "I": 0.01, "Lt": 0.1}


def build_bfs(case):
    B = BFS
    h = B["h"]
    nu = B["U"] * h / VD.BFS_RE_H
    top = h + B["Hup"]
    mid = h + 0.5 * B["Hup"]
    rx_up = _ratio(B["Lu"], B["nxUp"], B["dxStep"] * 1.5, at_start=False)
    rx_dn = _ratio(B["Ld"], B["nxDown"], B["dxStep"], at_start=True)
    ny0, ny1, ny2, ny3 = 12, 10, 34, 28
    seg_y = [(ny0, _ratio(0.5 * h, ny0, B["dyWall"], True)), (ny1, _ratio(0.5 * h, ny1, B["dyWall"] * 1.5, False)),
             (ny2, _ratio(mid - h, ny2, B["dyWall"] * 1.5, True)), (ny3, _ratio(top - mid, ny3, B["dyWall"], False))]
    pt = {"inlet": "patch", "outlet": "patch", "top": "wall", "bottom": "wall", "stepWall": "wall"}

    def patch_of(side, i, j):
        if side == "xmin":
            return "inlet" if i == 0 else "stepWall"
        if side == "xmax":
            return "outlet"
        if side == "ymax":
            return "top"
        return "bottom" if i == 1 else "stepWall"

    bm = grid2d([-B["Lu"], 0.0, B["Ld"]], [(B["nxUp"], rx_up), (B["nxDown"], rx_dn)],
                [0.0, 0.5 * h, h, mid, top], seg_y, 0.1, pt, patch_of, mask=lambda i, j: not (i == 0 and j <= 1))
    _write(case, "system/blockMeshDict", "blockMeshDict", bm)
    _write(case, "constant/transportProperties", "transportProperties",
           f"transportModel  Newtonian;\n\nnu              {_num(nu)};")
    _write(case, "constant/turbulenceProperties", "turbulenceProperties",
           "simulationType  RAS;\n\nRAS\n{\n    RASModel        kOmegaSST;\n    turbulence      on;\n    printCoeffs     on;\n}")
    _write(case, "system/controlDict", "controlDict",
           _control("simpleFoam", 4000, 1, "timeStep", 4000, functions=_residuals_fo(["U", "p", "k", "omega"])))
    _write(case, "system/fvSchemes", "fvSchemes", STEADY_SCHEMES.replace(
        "    div((nuEff*dev2(T(grad(U))))) Gauss linear;",
        "    div(phi,k)      bounded Gauss limitedLinear 1;\n    div(phi,omega)  bounded Gauss limitedLinear 1;\n"
        "    div((nuEff*dev2(T(grad(U))))) Gauss linear;") + "\n\nwallDist\n{\n    method          meshWave;\n}")
    extra_solvers = """    k
    {
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-10;
        relTol          0.1;
    }
    omega
    {
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-10;
        relTol          0.1;
    }"""
    _write(case, "system/fvSolution", "fvSolution",
           _simple_solution("1e-05", "1e-06", extra_solvers, "        k               1e-06;\n        omega           1e-06;",
                            "        k               0.7;\n        omega           0.7;"))
    k = 1.5 * (B["I"] * B["U"]) ** 2
    om = math.sqrt(k) / (0.09 ** 0.25 * B["Lt"] * h)
    walls = ("top", "bottom", "stepWall")
    u0 = f"uniform ({_num(B['U'])} 0 0)"
    _field(case, "U", "volVectorField", "[0 1 -1 0 0 0 0]", u0,
           dict({"inlet": {"type": "fixedValue", "value": u0},
                 "outlet": {"type": "inletOutlet", "inletValue": "uniform (0 0 0)", "value": u0},
                 "frontAndBack": {"type": "empty"}}, **{w: {"type": "noSlip"} for w in walls}))
    _field(case, "p", "volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0",
           dict({"inlet": {"type": "zeroGradient"}, "outlet": {"type": "fixedValue", "value": "uniform 0"},
                 "frontAndBack": {"type": "empty"}}, **{w: {"type": "zeroGradient"} for w in walls}))
    _field(case, "k", "volScalarField", "[0 2 -2 0 0 0 0]", f"uniform {k:.6g}",
           dict({"inlet": {"type": "fixedValue", "value": f"uniform {k:.6g}"},
                 "outlet": {"type": "inletOutlet", "inletValue": f"uniform {k:.6g}", "value": f"uniform {k:.6g}"},
                 "frontAndBack": {"type": "empty"}},
                **{w: {"type": "kqRWallFunction", "value": f"uniform {k:.6g}"} for w in walls}))
    _field(case, "omega", "volScalarField", "[0 0 -1 0 0 0 0]", f"uniform {om:.6g}",
           dict({"inlet": {"type": "fixedValue", "value": f"uniform {om:.6g}"},
                 "outlet": {"type": "inletOutlet", "inletValue": f"uniform {om:.6g}", "value": f"uniform {om:.6g}"},
                 "frontAndBack": {"type": "empty"}},
                **{w: {"type": "omegaWallFunction", "value": f"uniform {om:.6g}"} for w in walls}))
    _field(case, "nut", "volScalarField", "[0 2 -1 0 0 0 0]", "uniform 0",
           dict({"inlet": {"type": "calculated", "value": "uniform 0"},
                 "outlet": {"type": "calculated", "value": "uniform 0"}, "frontAndBack": {"type": "empty"}},
                **{w: {"type": "nutUSpaldingWallFunction", "value": "uniform 0"} for w in walls}))
    return [CLEAN_STEP, {"app": "blockMesh"}, {"app": "simpleFoam"}, EVAL_STEP]


def eval_bfs(case):
    B = BFS
    h = B["h"]
    mesh = read_mesh(case)
    t = latest_time(case)
    U = read_field(case, t, "U", mesh).internal
    nu = B["U"] * h / VD.BFS_RE_H
    x, tau, _, ut = wall_profile(mesh, U, "bottom", nu)
    s = np.sign(ut)
    i = np.nonzero((s[:-1] < 0) & (s[1:] > 0))[0]
    notes = []
    if not len(i):
        xr = None
        notes.append("Alt duvarda geri akış bulunamadı (u hiç negatif olmadı).")
    else:
        k = i[-1]
        xr = float(x[k] - ut[k] * (x[k + 1] - x[k]) / (ut[k + 1] - ut[k])) / h
    err = abs(xr - VD.BFS_XR) / VD.BFS_XR if xr is not None else None
    # nut from the solver: wall shear with the turbulent viscosity at the wall (for the plot only)
    try:
        nut_w = read_field(case, t, "nut", mesh).patches.get("bottom")
        b = mesh.patch("bottom")
        f = np.arange(b["startFace"], b["startFace"] + b["nFaces"])
        order = np.argsort(mesh.face_centres()[f][:, 0])
        cf = 2.0 * tau * (1.0 + np.asarray(nut_w)[order] / nu) / B["U"] ** 2
    except Exception:  # noqa
        cf = 2.0 * tau / B["U"] ** 2
    metrics = [
        metric("xr", "Yeniden tutunma uzunluğu x_r / h", xr, VD.BFS_XR, err, 0.05, 0.10,
               err_label="|x_r − 6.26| / 6.26",
               tol_text="≤ %5 geçti, ≤ %10 uyarı (deney belirsizliği ±0.10; RANS model belirsizliği daha büyüktür)"),
        info("model", "Türbülans modeli", "k-ω SST, duvar fonksiyonlu (Spalding)", note=f"Re_h = {VD.BFS_RE_H:.0f}"),
    ]
    sel = x > -1e9
    plots = [{"id": "cf", "title": "Alt duvar sürtünme katsayısı (basamaktan sonra)", "xLabel": "x / h", "yLabel": "C_f",
              "series": [series("myFoam (OpenFOAM)", x[sel] / h, cf[sel])],
              "hlines": [{"y": 0.0, "label": ""}],
              "vlines": ([{"x": xr, "label": f"myFoam x_r/h = {xr:.2f}"}] if xr is not None else []) +
                        [{"x": VD.BFS_XR, "label": "Driver & Seegmiller 6.26"}]}]
    return {"time": t, "metrics": metrics, "plots": plots, "tables": [], "notes": notes, "nCells": mesh.nCells}


# =================================================================================================================
# 6. two-layer wall: steady conduction through two solid regions (chtMultiRegionSimpleFoam)
# =================================================================================================================

WALL = {"A": {"name": "katmanA", "material": "aluminium", "L": 0.1, "n": 50},
        "B": {"name": "katmanB", "material": "stainless", "L": 0.01, "n": 20},
        "T1": 400.0, "T2": 300.0, "end": 400}


def _kappa(material):
    import catalog as C
    return float(C.SOLID_MATERIALS[material]["kappa"])


def build_wall(case):
    import cht as CH
    W = WALL
    A, B = W["A"], W["B"]
    regs = [{"name": A["name"], "kind": "solid", "material": A["material"], "T0": 0.5 * (W["T1"] + W["T2"])},
            {"name": B["name"], "kind": "solid", "material": B["material"], "T0": 0.5 * (W["T1"] + W["T2"])}]
    xa = A["L"]
    CH.write_case(case, "chtMultiRegionSimpleFoam", regs, sim="laminar", model=None, np_=2,
                  solid_boxes={A["name"]: ([-1, -1, -1], [xa, 1, 1]), B["name"]: ([xa, -1, -1], [1, 1, 1])})
    pt = {"left": "patch", "right": "patch", "sides": "empty"}
    bm = grid2d([0.0, xa, xa + B["L"]], [(A["n"], 1), (B["n"], 1)], [0.0, 0.01], [(1, 1)], 0.01, pt,
                lambda s, i, j: {"xmin": "left", "xmax": "right"}.get(s, "sides"))
    _write(case, "system/blockMeshDict", "blockMeshDict", bm)
    funcs = "\n".join(f"""    T_{r['name']}
    {{
        type            fieldMinMax;
        libs            (fieldFunctionObjects);
        region          {r['name']};
        fields          (T);
        log             true;
        writeControl    timeStep;
        writeInterval   1;
    }}""" for r in regs)
    _write(case, "system/controlDict", "controlDict",
           _control("chtMultiRegionSimpleFoam", W["end"], 1, "timeStep", W["end"], functions=funcs))
    for r in regs:
        _write(case, f"system/{r['name']}/fvSolution", "fvSolution", """solvers
{
    h
    {
        solver          PCG;
        preconditioner  DIC;
        tolerance       1e-12;
        relTol          0;
    }
    hFinal
    {
        solver          PCG;
        preconditioner  DIC;
        tolerance       1e-12;
        relTol          0;
    }
}

SIMPLE
{
    nNonOrthogonalCorrectors 0;
}

relaxationFactors
{
    equations
    {
        h               1;
    }
}""")
    return [CLEAN_STEP, {"app": "blockMesh"}, {"app": "topoSet"},
            {"app": "splitMeshRegions", "args": ["-cellZonesOnly", "-overwrite"]},
            {"fn": "validationWallFields", "name": "bölge alanları: sabit sıcaklıklı yüzler ve arayüz"},
            {"app": "chtMultiRegionSimpleFoam"}, EVAL_STEP]


def wall_fields(case, out=print):
    """Fields of the two layers: fixed temperatures on the outer faces, thermally coupled interface."""
    import cht as CH
    W = WALL
    a, b = W["A"]["name"], W["B"]["name"]
    rep = CH.setup_fields(case, roles={a: {"left": "solidFixedT"}, b: {"right": "solidFixedT"}},
                          params={a: {"left": {"T": W["T1"]}}, b: {"right": {"T": W["T2"]}}})
    for n, r in rep.items():
        if "skipped" in r:
            raise ValidationError(f"{n}: {r['skipped']}")
        out(f"[myFoam] {n}: alanlar {', '.join(r['created']) or '-'}")


def eval_wall(case):
    W = WALL
    A, B = W["A"], W["B"]
    ka, kb = _kappa(A["material"]), _kappa(B["material"])
    q_an, ti_an = VD.composite_wall(W["T1"], W["T2"], A["L"], ka, B["L"], kb)
    dT = W["T1"] - W["T2"]
    xs_all, T_all, xi, ti_sim = [], [], None, []
    t = latest_time(case, A["name"])
    for r in (A, B):
        mesh = read_mesh(case, r["name"])
        fld = read_field(case, t, "T", mesh, r["name"])
        xs_all.append(mesh.cell_centres()[:, 0])
        T_all.append(np.asarray(fld.internal, float))
        other = B["name"] if r is A else A["name"]
        iv = fld.patches.get(f"{r['name']}_to_{other}")
        if iv is not None and len(iv):
            ti_sim.append(float(np.mean(iv)))
    x = np.concatenate(xs_all)
    Ts = np.concatenate(T_all)
    order = np.argsort(x)
    x, Ts = x[order], Ts[order]
    T_an = np.array([VD.composite_wall_T(v, W["T1"], W["T2"], A["L"], ka, B["L"], kb) for v in x])
    err_max = float(np.max(np.abs(Ts - T_an)) / dT)
    # interface temperature: coupled patch values (both sides) or the linear extrapolation of the layer profiles
    if ti_sim:
        ti = float(np.mean(ti_sim))
    else:
        ia = x < A["L"]
        ti = float(np.polyval(np.polyfit(x[ia], Ts[ia], 1), A["L"]))
    ia = x < A["L"]
    qa = -ka * float(np.polyfit(x[ia], Ts[ia], 1)[0])
    qb = -kb * float(np.polyfit(x[~ia], Ts[~ia], 1)[0])
    metrics = [
        metric("ti", "Arayüz sıcaklığı T_ara", ti, ti_an, abs(ti - ti_an) / dT, 0.002, 0.01, unit="K",
               err_label="|T_ara − T_analitik| / (T₁ − T₂)", tol_text="≤ %0.2 geçti, ≤ %1 uyarı",
               note="bağlı arayüz yamasındaki (…_to_…) değer", digits=6),
        metric("tmax", "Sıcaklık profili, en büyük sapma", err_max, None, err_max, 0.002, 0.01,
               err_label="max |T − T_analitik| / (T₁ − T₂)", tol_text="≤ %0.2 geçti, ≤ %1 uyarı"),
        metric("qa", f"Isı akısı q, katman A ({A['material']})", qa, q_an, abs(qa - q_an) / q_an, 0.005, 0.02,
               unit="W/m²", err_label="göreli hata", tol_text="≤ %0.5 geçti, ≤ %2 uyarı", digits=6),
        metric("qb", f"Isı akısı q, katman B ({B['material']})", qb, q_an, abs(qb - q_an) / q_an, 0.005, 0.02,
               unit="W/m²", err_label="göreli hata", tol_text="≤ %0.5 geçti, ≤ %2 uyarı", digits=6),
        info("k", "İletkenlikler k_A / k_B", f"{ka:g} / {kb:g} W/(m·K)"),
    ]
    xa = np.array([0.0, A["L"], A["L"] + B["L"]])
    plots = [{"id": "T", "title": "Sıcaklık dağılımı (iki katmanlı duvar)", "xLabel": "x [m]", "yLabel": "T [K]",
              "series": [series("myFoam (OpenFOAM)", x, Ts),
                         series("Analitik (seri dirençler)", xa, [W["T1"], ti_an, W["T2"]], ref=True)],
              "vlines": [{"x": A["L"], "label": "arayüz"}]}]
    return {"time": t, "metrics": metrics, "plots": plots, "tables": [], "notes": [],
            "nCells": int(len(x))}


# =================================================================================================================
# library
# =================================================================================================================

CASES = {}


def _reg(cid, **kw):
    kw["id"] = cid
    CASES[cid] = kw


_reg("cavity100", order=1, title="Kapak tahrikli kavite, Re = 100", solver="icoFoam",
     checks="2B laminer, durağan hâle gelen geçici çözüm. Kare kavitede dikey merkez çizgisindeki u ve yatay merkez "
            "çizgisindeki v hızları Ghia vd. (1982) çok ızgaralı çözümünün tablo değerleriyle karşılaştırılır "
            "(sayısal şema doğruluğu, basınç–hız bağlaşımı).",
     citation=VD.GHIA_CITATION, mesh="64 × 64 düzgün (4 096 hücre, 2B)", runtime="~1 dk (1 çekirdek)",
     tolerance="u ve v: en büyük |Δ|/U_kapak ≤ 0.02 geçti, ≤ 0.05 uyarı",
     setup="L = 1, U_kapak = 1, ν = 0.01 → Re = 100; icoFoam, Euler, Δt = 0.005, t = 20'ye kadar",
     build=lambda c: build_cavity(c, 100, 64), evaluate=lambda c: eval_cavity(c, 100))
_reg("cavity1000", order=2, title="Kapak tahrikli kavite, Re = 1000 (isteğe bağlı)", solver="simpleFoam",
     checks="Aynı geometri Re = 1000'de: daha ince duvar tabakaları ve köşe girdapları; durağan SIMPLEC çözümü "
            "Ghia vd. (1982) Re = 1000 sütunlarıyla karşılaştırılır.",
     citation=VD.GHIA_CITATION, mesh="128 × 128 düzgün (16 384 hücre, 2B)", runtime="~1–2 dk (1 çekirdek)",
     tolerance="u ve v: en büyük |Δ|/U_kapak ≤ 0.03 geçti, ≤ 0.06 uyarı",
     setup="L = 1, U_kapak = 1, ν = 0.001 → Re = 1000; simpleFoam (laminer, SIMPLEC), linearUpwind",
     build=lambda c: build_cavity(c, 1000, 128), evaluate=lambda c: eval_cavity(c, 1000))
_reg("poiseuille", order=3, title="Düzlem Poiseuille akışı (iki levha arası)", solver="simpleFoam",
     checks="Laminer kanal akışı: düzgün girişten gelişen akışın parabolik hız profili ve basınç gradyanı "
            "analitik çözümle karşılaştırılır (viskoz terimler, duvar koşulu, süreklilik).",
     citation=VD.POISEUILLE_CITATION, mesh="100 × 30 (3 000 hücre, 2B)", runtime="~5 s (1 çekirdek)",
     tolerance="profil: max |Δu|/u_max ≤ 0.01 geçti, ≤ 0.03 uyarı; dp/dx ve u_max: göreli hata ≤ %1 geçti, ≤ %3 uyarı",
     setup="H = 1, L = 10·H, U_ort = 1, ν = 0.1 → Re_H = 10; simpleFoam (laminer)",
     build=build_poiseuille, evaluate=eval_poiseuille)
_reg("blasius", order=4, title="Laminer düz levha (Blasius)", solver="simpleFoam",
     checks="Sıfır basınç gradyanlı laminer sınır tabaka: yerel sürtünme katsayısı Cf = 0.664/√Re_x ve "
            "x = 0.5·L'deki benzerlik profili u/U(η), Python'da atış yöntemiyle çözülen Blasius denklemiyle "
            "karşılaştırılır.",
     citation=VD.BLASIUS_CITATION, mesh="120 × 60, duvara sıkıştırılmış (7 200 hücre, 2B)",
     runtime="~10–20 s (1 çekirdek)",
     tolerance="Cf: ortalama göreli sapma ≤ %3 geçti, ≤ %6 uyarı (x/L = 0.1–0.9); profil: max |Δ(u/U)| ≤ 0.02 geçti, ≤ 0.05 uyarı",
     setup="U = 1, L = 1, ν = 1e−5 → Re_L = 10⁵; levha önünde 0.2·L simetri bölgesi, üst sınır açık (p = 0)",
     build=build_blasius, evaluate=eval_blasius)
_reg("cylinder", order=5, title="Silindir etrafında akış, Re = 100 (girdap kopması)", solver="pimpleFoam",
     checks="2B laminer, zamana bağlı: Kármán girdap yolu. forceCoeffs'in C_L geçmişinden Strouhal sayısı "
            "(sıfır geçişleri) ve ortalama C_D hesaplanır.",
     citation=[VD.CYL_ST_CITATION, VD.CYL_CD_CITATION], mesh="O-ızgara + 8 blok (14 432 hücre, 2B)",
     runtime="~15–25 dk (1 çekirdek)", long=True,
     tolerance="St: göreli hata ≤ %3 geçti, ≤ %6 uyarı (referans 0.165); C̄_D: ≤ %5 geçti, ≤ %10 uyarı (referans 1.33)",
     setup="D = 1, U = 1, ν = 0.01; alan −15D…25D × ±15D; t = 150 D/U, son 60 D/U analiz edilir; "
           "t = 3–4 arası kısa bir yanal hız darbesi kopmayı başlatır",
     build=build_cylinder, evaluate=eval_cylinder)
_reg("bfs", order=6, title="Geriye bakan basamak, türbülanslı (Driver & Seegmiller)", solver="simpleFoam",
     checks="2B RANS (k-ω SST, duvar fonksiyonu): basamak arkasındaki ayrılma kabarcığının yeniden tutunma "
            "uzunluğu, alt duvardaki kayma gerilmesinin işaret değiştirdiği noktadan bulunur.",
     citation=VD.BFS_CITATION, mesh="6 blok (16 320 hücre, 2B)", runtime="~6 dk (1 çekirdek, 4 000 iterasyon)", long=True,
     tolerance="x_r/h: göreli hata ≤ %5 geçti, ≤ %10 uyarı",
     setup="h = 1, U = 1, Re_h = 36 000; giriş kanalı 84·h (sınır tabakası basamağa ≈1.5·h kalınlıkta ulaşır), "
           "basamak sonrası 30·h",
     build=build_bfs, evaluate=eval_bfs)
_reg("wall", order=7, title="İki katmanlı duvarda ısı iletimi (CHT)", solver="chtMultiRegionSimpleFoam",
     checks="İki katı bölge (alüminyum 0.1 m + paslanmaz çelik 0.01 m), dış yüzler 400 K ve 300 K: arayüz "
            "sıcaklığı, doğrusal profiller ve ısı akısı analitik seri direnç çözümüyle karşılaştırılır "
            "(bölgelere ayırma ve ısıl bağlı arayüz koşulu).",
     citation=VD.WALL_CITATION, mesh="1B, 50 + 20 hücre (iki bölge)", runtime="~5 s (1 çekirdek)",
     tolerance="T_ara ve profil: |Δ|/(T₁−T₂) ≤ %0.2 geçti, ≤ %1 uyarı; ısı akısı: ≤ %0.5 geçti, ≤ %2 uyarı",
     setup="k_A = 205, k_B = 16 W/(m·K); topoSet kutuları → splitMeshRegions → chtMultiRegionSimpleFoam",
     build=build_wall, evaluate=eval_wall)


def listing():
    out = []
    for c in sorted(CASES.values(), key=lambda c: c["order"]):
        out.append({k: v for k, v in c.items() if k not in ("build", "evaluate")})
    return out


def get(cid):
    c = CASES.get(cid)
    if not c:
        raise ValidationError(f"Bilinmeyen doğrulama vakası: {cid}")
    return c


def build(case, cid):
    """Write the case into an (empty) directory; returns the run steps."""
    c = get(cid)
    steps = c["build"](case)
    meta = load_meta(case)
    meta.update({"id": cid, "title": c["title"], "created": meta.get("created") or time.time(), "result": None,
                 "steps": steps})
    save_meta(case, meta)
    return steps


def steps_for(case):
    """Run steps of an existing library case (re-run): the case files are kept, earlier results are cleaned first."""
    meta = load_meta(case)
    if not meta.get("id"):
        raise ValidationError("Bu vaka bir doğrulama vakası değil (.myfoam/validation.json yok).")
    get(meta["id"])
    steps = meta.get("steps")
    if not steps:
        raise ValidationError("Çalıştırma adımları kayıtlı değil: vakayı kütüphaneden yeniden oluşturun.")
    return [dict(s) for s in steps]


def evaluate(case, save=True):
    meta = load_meta(case)
    cid = meta.get("id")
    if not cid:
        raise ValidationError("Bu vaka bir doğrulama vakası değil (.myfoam/validation.json yok).")
    c = get(cid)
    try:
        res = c["evaluate"](case)
        res["verdict"] = overall(res["metrics"])
    except ValidationError as e:
        res = {"error": str(e), "verdict": "fail", "metrics": [], "plots": [], "tables": [], "notes": []}
    res["id"] = cid
    res["evaluatedAt"] = time.time()
    res = _clean_json(res)
    if save:
        meta["result"] = res
        save_meta(case, meta)
    return res


VERDICT_TEXT = {"pass": "GEÇTİ", "warn": "UYARI", "fail": "KALDI", "info": ""}


def summary_lines(res):
    """Plain-text report for the job log."""
    if res.get("error"):
        return [f"[myFoam] Doğrulama değerlendirilemedi: {res['error']}"]
    lines = [f"[myFoam] Doğrulama sonucu: {VERDICT_TEXT.get(res.get('verdict'), '?')} (t = {res.get('time')})"]
    for m in res.get("metrics", []):
        v = m.get("value")
        vs = f"{v:.6g}" if isinstance(v, (int, float)) else str(v)
        if m["verdict"] == "info":
            lines.append(f"[myFoam]   {m['label']}: {vs}")
            continue
        ref = m.get("ref")
        rs = f", referans {ref:.6g}" if isinstance(ref, (int, float)) else ""
        es = f"{m['err']:.4g}" if isinstance(m.get("err"), (int, float)) else "—"
        lines.append(f"[myFoam]   {VERDICT_TEXT[m['verdict']]:<6} {m['label']}: {vs}{rs}; {m.get('errLabel', '')} = {es}"
                     f" ({m.get('tolText', '')})")
    for n in res.get("notes", []):
        lines.append(f"[myFoam]   not: {n}")
    return lines


def find_cases(root):
    """Library cases under the cases root: [{path, name, id, created, result}] (newest first)."""
    out = []
    try:
        ents = list(os.scandir(root))
    except OSError:
        return out
    for e in ents:
        if not e.is_dir():
            continue
        p = os.path.join(e.path, META)
        if not os.path.exists(p):
            continue
        m = load_meta(e.path)
        if not m.get("id"):
            continue
        out.append({"path": e.path, "name": e.name, "id": m["id"], "created": m.get("created") or 0,
                    "result": m.get("result")})
    out.sort(key=lambda x: -(x["created"] or 0))
    return out
