"""Ready starter cases for multiphysics solvers (track "mphys"): Lagrangian particles (MPPICFoam), laminar methane-air
counterflow flame (reactingFoam), cavitating venturi (interPhaseChangeFoam) and condensation in a vessel
(interCondensatingEvaporatingFoam).

Every builder writes a complete, small 2D case into an empty directory (registry: starters.py) and returns the run
steps. The generated dictionaries never use regex keys ("(a|b)", ".*"): the native Windows build of OpenFOAM crashes
on the second regex key it evaluates, so every patch / field is written by name.

register_all() is called by ext_mphys.py; SOLVER_INFO is merged into catalog.SOLVERS there.
"""
from __future__ import annotations

import math
import os

import foamdict as fd
import starters as ST

# ---------------------------------------------------------------------------
# catalog entries for the solvers these starters (and the tutorials of the same kind) use.
# family: lagrangian | reacting | cavitation | phaseChange (other code treats unknown families like 'other');
# 'fields' = fields the solver reads from 0/ AND solves with a linear solver (templates.solver_fields; validate.py checks
# that each exists in 0/ and has a solver + <name>Final entry, so read-only fields such as T of reactingFoam — it solves h —
# and the frozen U of the uncoupled parcel solvers are left out; lists checked against the v2606 tutorials).
# template=False: no generic template — the setup panels must not regenerate these cases.
# ---------------------------------------------------------------------------
FAMILIES = ("lagrangian", "reacting", "cavitation", "phaseChange")

SOLVER_INFO = {
    "MPPICFoam": dict(cat="Lagrangian", family="lagrangian", fields=["U.air", "p"],
                      desc="Yoğun/seyreltik parçacıklı akış: Euler sürekli faz + Lagrangian parseller (MPPIC çarpışma modelleri)."),
    "DPMFoam": dict(cat="Lagrangian", family="lagrangian", fields=["U.air", "p"],
                    desc="Ayrık parçacık modeli (DPM): sürekli faz hacim oranı ve iki yönlü momentum eşleşmesi."),
    "kinematicParcelFoam": dict(cat="Lagrangian", family="lagrangian", fields=["U", "p"],
                                desc="Sıkıştırılamaz akış + kinematik parseller (püskürtme, damlacık, toz)."),
    "icoUncoupledKinematicParcelFoam": dict(cat="Lagrangian", family="lagrangian", fields=[],
                                            desc="Hazır (donmuş) bir hız alanında parçacık izleme; akış çözülmez."),
    "uncoupledKinematicParcelFoam": dict(cat="Lagrangian", family="lagrangian", fields=[],
                                         desc="Hazır hız alanında tek yönlü parçacık izleme (türbülanslı akış alanı)."),
    "reactingParcelFoam": dict(cat="Lagrangian", family="lagrangian", fields=["U", "p_rgh"],
                               desc="Sıkıştırılabilir, reaksiyonlu akış + buharlaşan/reaksiyonlu parseller."),
    "sprayFoam": dict(cat="Lagrangian", family="lagrangian", fields=["U", "p"],
                      desc="Yakıt püskürtme ve yanma (sprey parselleri, kırılma modelleri)."),
    "reactingFoam": dict(cat="Yanma", family="reacting", fields=["U", "p"],
                         desc="Sıkıştırılabilir, çok bileşenli, kimyasal reaksiyonlu laminer/türbülanslı akış (yanma)."),
    "rhoReactingFoam": dict(cat="Yanma", family="reacting", fields=["U", "p"],
                            desc="Yoğunluk tabanlı termo ile reaksiyonlu akış (reactingFoam'un rho sürümü)."),
    "rhoReactingBuoyantFoam": dict(cat="Yanma", family="reacting", fields=["U", "p_rgh"],
                                   desc="Kaldırma kuvvetli reaksiyonlu akış (yangın, doğal taşınımlı alev)."),
    "XiFoam": dict(cat="Yanma", family="reacting", fields=["U", "p", "b"],
                   desc="Ön karışımlı / kısmi ön karışımlı türbülanslı yanma (Weller b-Xi modeli)."),
    "fireFoam": dict(cat="Yanma", family="reacting", fields=["U", "p_rgh"],
                     desc="Yangın ve difüzyon alevleri (LES, radyasyon, kaldırma kuvveti)."),
    "interPhaseChangeFoam": dict(cat="Çok fazlı", family="cavitation", fields=["U", "p_rgh"],
                                 desc="İki sıkıştırılamaz faz + faz değişimi (kavitasyon: Schnerr-Sauer, Kunz, Merkle)."),
    "cavitatingFoam": dict(cat="Çok fazlı", family="cavitation", fields=["U", "p", "rho"],
                           desc="Barotropik sıkıştırılabilir kavitasyon modeli (homojen denge)."),
    "interCondensatingEvaporatingFoam": dict(cat="Çok fazlı", family="phaseChange", fields=["U", "p_rgh", "T"],
                                             desc="Buharlaşma ve yoğuşma: iki faz (VOF) + enerji denklemi, doyma sıcaklığında faz değişimi."),
    "icoReactingMultiphaseInterFoam": dict(cat="Çok fazlı", family="phaseChange", fields=["U", "p_rgh", "T"],
                                           desc="Çok fazlı, faz değişimli (buharlaşma/yoğuşma/erime), reaksiyonlu VOF akışı."),
}
for _s in SOLVER_INFO.values():
    _s.update(steady=False, algo="PIMPLE", turb=False, template=False, mphys=True)


def catalog_entries():
    return {k: dict(v) for k, v in SOLVER_INFO.items()}


# ---------------------------------------------------------------------------
# small writers
# ---------------------------------------------------------------------------

def _g(x):
    """Compact OpenFOAM number."""
    x = float(x)
    if x == 0:
        return "0"
    s = f"{x:.6g}"
    return s


def _num(params, key, label, lo=None, hi=None):
    try:
        v = float(str(params.get(key)).replace(",", "."))
    except (TypeError, ValueError):
        raise ST.StarterError(f"{label}: sayı bekleniyor (değer: {params.get(key)!r})")
    if not math.isfinite(v) or (lo is not None and v < lo) or (hi is not None and v > hi):
        rng = f"{_g(lo) if lo is not None else '-∞'} … {_g(hi) if hi is not None else '∞'}"
        raise ST.StarterError(f"{label}: {_g(v)} geçerli aralığın dışında ({rng})")
    return v


def _write(case, rel, body, cls="dictionary", obj=None):
    loc = os.path.dirname(rel).replace("\\", "/")
    fd.write_text(os.path.join(case, rel), fd.new_file_text(obj or os.path.basename(rel), body, cls=cls, location=loc or None))


def _field(case, name, dims, internal, bcs, cls=None, loc="0"):
    cls = cls or ("volVectorField" if internal.replace("uniform", "").strip().startswith("(") else "volScalarField")
    out = [f"dimensions      {dims};", "", f"internalField   {internal};", "", "boundaryField", "{"]
    for patch, bc in bcs.items():
        out += [f"    {patch}", "    {"]
        out += [f"        {k:<15} {v};" for k, v in bc.items()]
        out += ["    }"]
    out.append("}")
    _write(case, f"{loc}/{name}", "\n".join(out), cls=cls)


def _dims(kind):
    return {"U": "[0 1 -1 0 0 0 0]", "p_kin": "[0 2 -2 0 0 0 0]", "p": "[1 -1 -2 0 0 0 0]", "T": "[0 0 0 1 0 0 0]",
            "1": "[0 0 0 0 0 0 0]", "alphat": "[1 -1 -1 0 0 0 0]", "Phi": "[0 2 -1 0 0 0 0]"}[kind]


def _vec(*v):
    return "(" + " ".join(_g(x) for x in v) + ")"


_SIDES = {"left": (0, 4, 7, 3), "right": (1, 2, 6, 5), "bottom": (0, 1, 5, 4), "top": (3, 7, 6, 2),
          "front": (0, 3, 2, 1), "back": (4, 5, 6, 7)}


def channel_mesh(xs, ybot, ytop, nx, ny, z0, z1, patches, ygrade=None, xgrade=None, scale=1.0):
    """blockMeshDict text of a 2D channel made of x segments (one cell thick in z).

    xs: x stations (len n+1); ybot/ytop: wall heights at the stations; nx: cells per segment; ny: cells across;
    patches: {name: (type, [(segment index or '*', side)])} with side in left/right/bottom/top/front/back
    ('*' = every segment). ygrade/xgrade: simpleGrading per segment (default 1)."""
    n = len(xs) - 1
    verts = []
    for i in range(n + 1):
        verts += [(xs[i], ybot[i], z0), (xs[i], ytop[i], z0), (xs[i], ybot[i], z1), (xs[i], ytop[i], z1)]

    def bv(j):
        b0, t0, b1, t1 = 4 * j, 4 * j + 1, 4 * j + 2, 4 * j + 3
        c0, u0, c1, u1 = 4 * (j + 1), 4 * (j + 1) + 1, 4 * (j + 1) + 2, 4 * (j + 1) + 3
        return [b0, c0, u0, t0, b1, c1, u1, t1]

    out = [f"scale   {_g(scale)};", "", "vertices", "("]
    out += [f"    ({_g(x)} {_g(y)} {_g(z)})" for x, y, z in verts]
    out += [");", "", "blocks", "("]
    for j in range(n):
        gx = (xgrade or [1] * n)[j]
        gy = (ygrade or [1] * n)[j] if isinstance(ygrade, (list, tuple)) else (ygrade or 1)
        out.append(f"    hex ({' '.join(str(v) for v in bv(j))}) ({nx[j]} {ny} 1) simpleGrading ({_g(gx)} {_g(gy)} 1)")
    out += [");", "", "edges", "(", ");", "", "boundary", "("]
    for name, (ptype, faces) in patches.items():
        out += [f"    {name}", "    {", f"        type {ptype};", "        faces", "        ("]
        for seg, side in faces:
            for j in (range(n) if seg == "*" else [seg]):
                v = bv(j)
                out.append("            (" + " ".join(str(v[k]) for k in _SIDES[side]) + ")")
        out += ["        );", "    }"]
    out += [");", "", "mergePatchPairs", "(", ");"]
    return "\n".join(out)


def _control(application, end, dt, write, adjust=None, fmt="ascii", extra=""):
    lines = [f"application     {application};", "", "startFrom       startTime;", "", "startTime       0;", "",
             "stopAt          endTime;", "", f"endTime         {_g(end)};", "", f"deltaT          {_g(dt)};", "",
             f"writeControl    {'adjustable' if adjust else 'runTime'};", "", f"writeInterval   {_g(write)};", "",
             "purgeWrite      0;", "", f"writeFormat     {fmt};", "", "writePrecision  8;", "",
             "writeCompression off;", "", "timeFormat      general;", "", "timePrecision   8;", "",
             "runTimeModifiable yes;"]
    if adjust:
        lines += ["", "adjustTimeStep  yes;", ""] + [f"{k:<15} {_g(v)};" for k, v in adjust.items()]
    if extra:
        lines += ["", extra.rstrip()]
    return "\n".join(lines)


def _solver_entry(name, solver="smoothSolver", tol="1e-6", rel="0.1", extra=None):
    d = {"solver": solver}
    if solver == "smoothSolver":
        d["smoother"] = "symGaussSeidel"
    elif solver == "GAMG":
        d["smoother"] = "GaussSeidel"
    elif solver == "PCG":
        d["preconditioner"] = "DIC"
    elif solver == "PBiCGStab":
        d["preconditioner"] = "DILU"
    d.update(tolerance=tol, relTol=rel)
    d.update(extra or {})
    return [f"    {name}", "    {"] + [f"        {k:<15} {v};" for k, v in d.items()] + ["    }"]


def _solvers(entries):
    out = ["solvers", "{"]
    for e in entries:
        out += _solver_entry(*e[:4], **({"extra": e[4]} if len(e) > 4 else {}))
    out.append("}")
    return "\n".join(out)


def _block(name, d):
    return "\n".join([name, "{"] + [f"    {k:<23} {v};" for k, v in d.items()] + ["}"])


# ===========================================================================
# 1) particle-laden channel (MPPICFoam)
# ===========================================================================

def build_particles(case, p):
    U = _num(p, "U", "Giriş hızı", 0.01, 100)
    d = _num(p, "d", "Parçacık çapı", 1, 5000) * 1e-6
    rho_p = _num(p, "rho", "Parçacık yoğunluğu", 1, 30000)
    mdot = _num(p, "mdot", "Parçacık kütle debisi", 0, 1000) * 1e-3          # g/s -> kg/s
    pps = _num(p, "pps", "Parsel sayısı", 10, 1e6)
    end = _num(p, "endTime", "Bitiş zamanı", 1e-4, 100)
    L, H, W = 0.2, 0.04, 0.004
    nx, ny = 50, 10
    dx = L / nx
    dt = min(0.2 * dx / U, end / 50)
    dt = float(f"{dt:.1g}")
    write = end / 10
    _write(case, "system/blockMeshDict", channel_mesh(
        [0, L], [0, 0], [H, H], [nx], ny, 0, W,
        {"inlet": ("patch", [(0, "left")]), "outlet": ("patch", [(0, "right")]),
         "walls": ("wall", [(0, "bottom"), (0, "top")]), "frontAndBack": ("empty", [(0, "front"), (0, "back")])}))
    _write(case, "system/controlDict", _control("MPPICFoam", end, dt, write))
    _write(case, "system/fvSchemes", "\n".join([
        _block("ddtSchemes", {"default": "Euler"}), "",
        _block("gradSchemes", {"default": "Gauss linear"}), "",
        _block("divSchemes", {"default": "none", "div(alphaPhi.air,U.air)": "Gauss linearUpwindV unlimited",
                              "div(((alpha.air*nuEff.air)*dev2(T(grad(U.air)))))": "Gauss linear"}), "",
        _block("laplacianSchemes", {"default": "Gauss linear corrected"}), "",
        _block("interpolationSchemes", {"default": "linear"}), "",
        _block("snGradSchemes", {"default": "corrected"})]))
    _write(case, "system/fvSolution", "\n".join([
        _solvers([("p", "GAMG", "1e-06", "0.01"), ("pFinal", "GAMG", "1e-06", "0"),
                  ("U.air", "smoothSolver", "1e-05", "0.1"), ("U.airFinal", "smoothSolver", "1e-05", "0")]), "",
        _block("PIMPLE", {"nOuterCorrectors": "1", "nCorrectors": "2", "momentumPredictor": "yes",
                          "nNonOrthogonalCorrectors": "0", "pRefCell": "0", "pRefValue": "0"})]))
    _write(case, "constant/g", "dimensions      [0 1 -2 0 0 0 0];\nvalue           (0 -9.81 0);", cls="uniformDimensionedVectorField")
    _write(case, "constant/transportProperties", "continuousPhase air;\n\nrho.air         1.2;\n\ntransportModel  Newtonian;\n\nnu              1.5e-05;")
    _write(case, "constant/turbulenceProperties.air", "simulationType  laminar;")
    sig = 0.1 * d
    _write(case, "constant/kinematicCloudProperties", f"""solution
{{
    active          true;
    coupled         true;
    transient       yes;
    cellValueSourceCorrection on;

    interpolationSchemes
    {{
        rho.air         cell;
        U.air           cellPoint;
        mu.air          cell;
        alpha.air       cell;
    }}

    averagingMethod basic;

    integrationSchemes
    {{
        U               Euler;
    }}

    sourceTerms
    {{
        schemes
        {{
            U               semiImplicit 1;
        }}
    }}
}}

constantProperties
{{
    rho0            {_g(rho_p)};
    alphaMax        0.9;
}}

subModels
{{
    particleForces
    {{
        WenYuDrag
        {{
            alphac          alpha.air;
        }}
        gravity;
    }}

    injectionModels
    {{
        inlet
        {{
            type            patchInjection;
            patch           inlet;
            parcelBasisType mass;
            U0              {_vec(U, 0, 0)};
            parcelsPerSecond {_g(pps)};
            flowRateProfile constant 1;
            massTotal       {_g(mdot * end)};
            SOI             0;
            duration        {_g(end)};
            sizeDistribution
            {{
                type            normal;
                normalDistribution
                {{
                    mu              {_g(d)};
                    sigma           {_g(sig)};
                    minValue        {_g(max(d - 3 * sig, 0.2 * d))};
                    maxValue        {_g(d + 3 * sig)};
                }}
            }}
        }}
    }}

    dispersionModel none;

    patchInteractionModel standardWallInteraction;

    standardWallInteractionCoeffs
    {{
        type            rebound;
        e               0.9;
        mu              0.1;
    }}

    surfaceFilmModel none;

    packingModel    none;

    dampingModel    none;

    isotropyModel   none;

    stochasticCollisionModel none;
}}

cloudFunctions
{{
}}""")
    _field(case, "U.air", _dims("U"), "uniform (0 0 0)", {
        "inlet": {"type": "fixedValue", "value": f"uniform {_vec(U, 0, 0)}"},
        "outlet": {"type": "inletOutlet", "phi": "phi.air", "inletValue": "uniform (0 0 0)", "value": "uniform (0 0 0)"},
        "walls": {"type": "noSlip"},
        "frontAndBack": {"type": "empty"}})
    _field(case, "p", _dims("p_kin"), "uniform 0", {
        "inlet": {"type": "fixedFluxPressure", "value": "uniform 0"},
        "outlet": {"type": "fixedValue", "value": "uniform 0"},
        "walls": {"type": "fixedFluxPressure", "value": "uniform 0"},
        "frontAndBack": {"type": "empty"}})
    n_inj = int(round(pps * end))
    return {"steps": [{"app": "blockMesh"}, {"app": "MPPICFoam"}],
            "notes": (f"20 cm × 4 cm kanal (2B, {nx * ny} hücre), hava {_g(U)} m/s. Giriş yamasından ortalama çapı "
                      f"{_g(d * 1e6)} µm (normal dağılım, σ = %10), yoğunluğu {_g(rho_p)} kg/m³ olan parçacıklar "
                      f"{_g(mdot * 1e3)} g/s debiyle püskürtülür (yaklaşık {n_inj} parsel). Yerçekimi −y yönünde. "
                      "Sonuçlar → Parçacıklar bölümünden parçacıklar çap ya da hıza göre renklendirilir. "
                      "Ayarlar: Fizik paneli → Parçacık bulutu (constant/kinematicCloudProperties).")}


# ===========================================================================
# 2) laminar methane-air counterflow flame (reactingFoam)
# ===========================================================================

_THERMO = {
    "O2": (31.9988, "O 2;", "5000", "( 3.69758 0.00061352 -1.25884e-07 1.77528e-11 -1.13644e-15 -1233.93 3.18917 )",
           "( 3.21294 0.00112749 -5.75615e-07 1.31388e-09 -8.76855e-13 -1005.25 6.03474 )"),
    "H2O": (18.0153, "O 1; H 2;", "5000", "( 2.67215 0.00305629 -8.73026e-07 1.201e-10 -6.39162e-15 -29899.2 6.86282 )",
            "( 3.38684 0.00347498 -6.3547e-06 6.96858e-09 -2.50659e-12 -30208.1 2.59023 )"),
    "CH4": (16.0428, "C 1; H 4;", "6000", "( 1.63543 0.0100844 -3.36924e-06 5.34973e-10 -3.15528e-14 -10005.6 9.9937 )",
            "( 5.14988 -0.013671 4.91801e-05 -4.84744e-08 1.66694e-11 -10246.6 -4.64132 )"),
    "CO2": (44.01, "C 1; O 2;", "5000", "( 4.45362 0.00314017 -1.27841e-06 2.394e-10 -1.66903e-14 -48967 -0.955396 )",
            "( 2.27572 0.00992207 -1.04091e-05 6.86669e-09 -2.11728e-12 -48373.1 10.1885 )"),
    "N2": (28.0134, "N 2;", "5000", "( 2.92664 0.00148798 -5.68476e-07 1.0097e-10 -6.75335e-15 -922.798 5.98053 )",
           "( 3.29868 0.00140824 -3.96322e-06 5.64152e-09 -2.44486e-12 -1020.9 3.95037 )"),
}


def _thermo_file():
    out = []
    for sp, (mw, el, thigh, hi, lo) in _THERMO.items():
        out.append(f"""{sp}
{{
    specie
    {{
        molWeight       {mw};
    }}
    elements
    {{
        {el}
    }}
    thermodynamics
    {{
        Tlow            200;
        Thigh           {thigh};
        Tcommon         1000;
        highCpCoeffs    {hi};
        lowCpCoeffs     {lo};
    }}
    transport
    {{
        As              1.67212e-06;
        Ts              170.672;
    }}
}}
""")
    return "\n".join(out)


def build_flame(case, p):
    Uf = _num(p, "Ufuel", "Yakıt hızı", 0.001, 10)
    Ua = _num(p, "Uair", "Hava hızı", 0.001, 10)
    Tf = _num(p, "Tfuel", "Yakıt sıcaklığı", 200, 1500)
    Ta = _num(p, "Tair", "Hava sıcaklığı", 200, 1500)
    Ti = _num(p, "Tign", "Ateşleme sıcaklığı", 300, 3000)
    end = _num(p, "endTime", "Bitiş zamanı", 1e-4, 100)
    L, H, W = 0.02, 0.02, 0.002
    nx, ny = 60, 24
    _write(case, "system/blockMeshDict", channel_mesh(
        [0, L], [-H / 2, -H / 2], [H / 2, H / 2], [nx], ny, -W / 2, W / 2,
        {"fuel": ("patch", [(0, "left")]), "air": ("patch", [(0, "right")]),
         "outlet": ("patch", [(0, "bottom"), (0, "top")]), "frontAndBack": ("empty", [(0, "front"), (0, "back")])}))
    _write(case, "system/controlDict", _control("reactingFoam", end, 1e-6, end / 10,
                                                adjust={"maxCo": 0.4, "maxDeltaT": end / 50}))
    _write(case, "system/fvSchemes", "\n".join([
        _block("ddtSchemes", {"default": "Euler"}), "",
        _block("gradSchemes", {"default": "Gauss linear"}), "",
        _block("divSchemes", {"default": "none", "div(phi,U)": "Gauss limitedLinearV 1",
                              "div(phi,Yi_h)": "Gauss limitedLinear 1", "div(phi,K)": "Gauss limitedLinear 1",
                              "div(phid,p)": "Gauss limitedLinear 1",
                              "div(((rho*nuEff)*dev2(T(grad(U)))))": "Gauss linear"}), "",
        _block("laplacianSchemes", {"default": "Gauss linear orthogonal"}), "",
        _block("interpolationSchemes", {"default": "linear"}), "",
        _block("snGradSchemes", {"default": "orthogonal"})]))
    yi = ("PBiCGStab", "1e-06", "0.1")
    _write(case, "system/fvSolution", "\n".join([
        _solvers([("rho", "diagonal", "0", "0"), ("rhoFinal", "diagonal", "0", "0"),
                  ("p", "PCG", "1e-06", "0.1"), ("pFinal", "PCG", "1e-06", "0"),
                  ("U",) + yi, ("UFinal", "PBiCGStab", "1e-06", "0"), ("h",) + yi, ("hFinal", "PBiCGStab", "1e-06", "0"),
                  ("Yi", "PBiCGStab", "1e-06", "0")]), "",
        _block("PIMPLE", {"momentumPredictor": "no", "nOuterCorrectors": "1", "nCorrectors": "2",
                          "nNonOrthogonalCorrectors": "0"})]))
    _write(case, "constant/turbulenceProperties", "simulationType  laminar;")
    _write(case, "constant/chemistryProperties", """chemistryType
{
    solver          EulerImplicit;
}

chemistry       on;

initialChemicalTimeStep 1e-07;

EulerImplicitCoeffs
{
    cTauChem        1;
    equilibriumRateLimiter off;
}

odeCoeffs
{
    solver          Rosenbrock34;
    absTol          1e-12;
    relTol          0.01;
}""")
    _write(case, "constant/combustionProperties", "combustionModel laminar;\n\nactive          true;\n\nlaminarCoeffs\n{\n}")
    _write(case, "constant/thermophysicalProperties", """thermoType
{
    type            hePsiThermo;
    mixture         reactingMixture;
    transport       sutherland;
    thermo          janaf;
    energy          sensibleEnthalpy;
    equationOfState perfectGas;
    specie          specie;
}

inertSpecie     N2;

chemistryReader foamChemistryReader;

foamChemistryFile "<constant>/reactions";

foamChemistryThermoFile "<constant>/thermo.compressibleGas";""")
    fd.write_text(os.path.join(case, "constant", "reactions"), """elements
(
O
C
H
N
);

species
(
    O2
    H2O
    CH4
    CO2
    N2
);

reactions
{
    methaneReaction
    {
        type            irreversibleArrheniusReaction;
        reaction        "CH4 + 2O2 = CO2 + 2H2O";
        A               5.2e16;
        beta            0;
        Ta              14906;
    }
}
""")
    _write(case, "constant/thermo.compressibleGas", _thermo_file())
    sides = {"frontAndBack": {"type": "empty"}}

    def species(name, yf, ya, internal):
        _field(case, name, _dims("1"), f"uniform {_g(internal)}", {
            "fuel": {"type": "fixedValue", "value": f"uniform {_g(yf)}"},
            "air": {"type": "fixedValue", "value": f"uniform {_g(ya)}"},
            "outlet": {"type": "inletOutlet", "inletValue": "uniform 0", "value": f"uniform {_g(internal)}"}, **sides})
    species("CH4", 1, 0, 0)
    species("O2", 0, 0.23, 0.23)
    species("N2", 0, 0.77, 0.77)
    species("H2O", 0, 0, 0)
    species("CO2", 0, 0, 0)
    species("Ydefault", 0, 0, 0)
    _field(case, "T", _dims("T"), f"uniform {_g(Ti)}", {
        "fuel": {"type": "fixedValue", "value": f"uniform {_g(Tf)}"},
        "air": {"type": "fixedValue", "value": f"uniform {_g(Ta)}"},
        "outlet": {"type": "inletOutlet", "inletValue": f"uniform {_g(min(Tf, Ta))}", "value": f"uniform {_g(min(Tf, Ta))}"}, **sides})
    _field(case, "U", _dims("U"), "uniform (0 0 0)", {
        "fuel": {"type": "fixedValue", "value": f"uniform {_vec(Uf, 0, 0)}"},
        "air": {"type": "fixedValue", "value": f"uniform {_vec(-Ua, 0, 0)}"},
        "outlet": {"type": "pressureInletOutletVelocity", "value": "uniform (0 0 0)"}, **sides})
    _field(case, "p", _dims("p"), "uniform 100000", {
        "fuel": {"type": "zeroGradient"}, "air": {"type": "zeroGradient"},
        "outlet": {"type": "totalPressure", "p0": "uniform 100000", "value": "uniform 100000"}, **sides})
    _field(case, "alphat", _dims("alphat"), "uniform 0", {
        "fuel": {"type": "fixedValue", "value": "uniform 0"}, "air": {"type": "fixedValue", "value": "uniform 0"},
        "outlet": {"type": "zeroGradient"}, **sides})
    return {"steps": [{"app": "blockMesh"}, {"app": "reactingFoam"}],
            "notes": (f"2 cm × 2 cm karşıt akışlı difüzyon alevi (2B, {nx * ny} hücre). Soldan metan ({_g(Uf)} m/s, {_g(Tf)} K), "
                      f"sağdan hava ({_g(Ua)} m/s, {_g(Ta)} K) girer; üst ve alt yamalar çıkıştır. Alan {_g(Ti)} K ile ateşlenir; "
                      "tek adımlı metan kimyası (CH4 + 2 O2 → CO2 + 2 H2O). Sonuçlar'da T, CO2 ve H2O alanlarına bakın. "
                      "Ayarlar: Fizik paneli → Yanma ve kimya.")}


# ===========================================================================
# 3) cavitating venturi (interPhaseChangeFoam)
# ===========================================================================

CAVITATION_MODELS = ("SchnerrSauer", "Kunz", "Merkle")


def build_cavitation(case, p):
    U = _num(p, "U", "Giriş hızı", 0.1, 100)
    pout = _num(p, "pOut", "Çıkış basıncı", 1000, 1e8)
    psat = _num(p, "pSat", "Buhar basıncı", 1, 1e7)
    end = _num(p, "endTime", "Bitiş zamanı", 1e-5, 10)
    model = str(p.get("model") or "SchnerrSauer")
    if model not in CAVITATION_MODELS:
        raise ST.StarterError(f"Bilinmeyen kavitasyon modeli: {model}")
    # half of a symmetric 2D venturi (bottom = symmetry plane): inlet 2 cm, contraction, 3 mm throat, diffuser
    Hin, Ht, W = 0.01, 0.004, 0.002
    xs = [0, 0.02, 0.03, 0.035, 0.065, 0.1]
    yt = [Hin, Hin, Ht, Ht, Hin, Hin]
    nx = [10, 10, 6, 24, 14]
    ny = 14
    Ut = U * Hin / Ht
    _write(case, "system/blockMeshDict", channel_mesh(
        xs, [0] * 6, yt, nx, ny, 0, W,
        {"inlet": ("patch", [(0, "left")]), "outlet": ("patch", [(4, "right")]),
         "walls": ("wall", [("*", "top")]), "axis": ("symmetryPlane", [("*", "bottom")]),
         "frontAndBack": ("empty", [("*", "front"), ("*", "back")])}))
    _write(case, "system/controlDict", _control("interPhaseChangeFoam", end, 1e-7, end / 10,
                                                adjust={"maxCo": 0.5, "maxAlphaCo": 0.5, "maxDeltaT": end / 100}))
    _write(case, "system/fvSchemes", "\n".join([
        _block("ddtSchemes", {"default": "Euler"}), "",
        _block("gradSchemes", {"default": "Gauss linear"}), "",
        _block("divSchemes", {"default": "none", "div(rhoPhi,U)": "Gauss linearUpwind grad(U)",
                              "div(phi,alpha)": "Gauss vanLeer", "div(phirb,alpha)": "Gauss linear",
                              "div(((rho*nuEff)*dev2(T(grad(U)))))": "Gauss linear"}), "",
        _block("laplacianSchemes", {"default": "Gauss linear corrected"}), "",
        _block("interpolationSchemes", {"default": "linear"}), "",
        _block("snGradSchemes", {"default": "corrected"})]))
    _write(case, "system/fvSolution", "\n".join([
        _solvers([(a, "smoothSolver", "1e-08", "0",
                   {"cAlpha": "0", "nAlphaCorr": "2", "nAlphaSubCycles": "1", "MULESCorr": "yes", "nLimiterIter": "5",
                    "maxIter": "10"}) for a in ("alpha.water", "alpha.waterFinal")] + [
                  ("U", "smoothSolver", "1e-06", "0"), ("UFinal", "smoothSolver", "1e-06", "0"),
                  ("p_rgh", "GAMG", "1e-08", "0.05", {"maxIter": "50"}), ("p_rghFinal", "GAMG", "1e-07", "0", {"maxIter": "50"}),
                  ("pcorr", "GAMG", "1e-07", "0"), ("pcorrFinal", "GAMG", "1e-07", "0"),
                  ("Phi", "GAMG", "1e-08", "0")]), "",
        _block("potentialFlow", {"nNonOrthogonalCorrectors": "3"}), "",
        _block("PIMPLE", {"momentumPredictor": "no", "nOuterCorrectors": "1", "nCorrectors": "3",
                          "nNonOrthogonalCorrectors": "0"})]))
    _write(case, "constant/g", "dimensions      [0 1 -2 0 0 0 0];\nvalue           (0 0 0);", cls="uniformDimensionedVectorField")
    _write(case, "constant/turbulenceProperties", "simulationType  laminar;")
    L = xs[-1]
    _write(case, "constant/transportProperties", f"""phases          (water vapour);

phaseChangeTwoPhaseMixture {model};

pSat            {_g(psat)};   // buhar (doyma) basıncı [Pa]

sigma           0.07;

water
{{
    transportModel  Newtonian;
    nu              9e-07;
    rho             1000;
}}

vapour
{{
    transportModel  Newtonian;
    nu              4.273e-04;
    rho             0.02308;
}}

KunzCoeffs
{{
    UInf            {_g(Ut)};
    tInf            {_g(L / Ut)};
    Cc              1000;
    Cv              1000;
}}

MerkleCoeffs
{{
    UInf            {_g(Ut)};
    tInf            {_g(L / Ut)};
    Cc              80;
    Cv              1e-03;
}}

SchnerrSauerCoeffs
{{
    n               1.6e+13;
    dNuc            2.0e-06;
    Cc              1;
    Cv              1;
}}""")
    e = {"frontAndBack": {"type": "empty"}, "axis": {"type": "symmetryPlane"}}
    _field(case, "U", _dims("U"), f"uniform {_vec(U, 0, 0)}", {
        "inlet": {"type": "fixedValue", "value": f"uniform {_vec(U, 0, 0)}"},
        "outlet": {"type": "pressureInletOutletVelocity", "value": f"uniform {_vec(U, 0, 0)}"},
        "walls": {"type": "noSlip"}, **e})
    _field(case, "p_rgh", _dims("p"), f"uniform {_g(pout)}", {
        "inlet": {"type": "zeroGradient"},
        "outlet": {"type": "fixedValue", "value": f"uniform {_g(pout)}"},
        "walls": {"type": "fixedFluxPressure", "value": f"uniform {_g(pout)}"}, **e})
    _field(case, "alpha.water", _dims("1"), "uniform 1", {
        "inlet": {"type": "fixedValue", "value": "uniform 1"},
        "outlet": {"type": "inletOutlet", "inletValue": "uniform 1", "value": "uniform 1"},
        "walls": {"type": "zeroGradient"}, **e})
    _field(case, "Phi", _dims("Phi"), "uniform 0", {
        "inlet": {"type": "zeroGradient"}, "outlet": {"type": "fixedValue", "value": "uniform 0"},
        "walls": {"type": "zeroGradient"}, **e})
    sigma = (pout - psat) / (0.5 * 1000 * Ut * Ut)
    return {"steps": [{"app": "blockMesh"}, {"app": "potentialFoam", "args": ["-pName", "p_rgh", "-writephi"]},
                      {"app": "interPhaseChangeFoam"}],
            "notes": (f"Simetrik 2B venturinin üst yarısı (alt sınır simetri düzlemi, {sum(nx) * ny} hücre): 2 cm giriş, "
                      f"8 mm boğaz. Su {_g(U)} m/s ile girer, boğazda ≈ {_g(Ut)} m/s; çıkış basıncı {_g(pout)} Pa, buhar basıncı "
                      f"{_g(psat)} Pa, model {model}. Kavitasyon sayısı σ = (p_çıkış − p_buhar)/(½ρU²_boğaz) ≈ {sigma:.2g}: "
                      "σ küçüldükçe boğaz ve difüzörde buhar bölgesi (alpha.water < 1) büyür. Akış potentialFoam ile başlatılır. "
                      "Ayarlar: Fizik paneli → Kavitasyon.")}


# ===========================================================================
# 4) condensation on a cold wall (interCondensatingEvaporatingFoam)
# ===========================================================================

def build_condensation(case, p):
    Tw = _num(p, "Twall", "Duvar sıcaklığı", 100, 2000)
    Ts = _num(p, "TSat", "Doyma sıcaklığı", 100, 2000)
    T0 = _num(p, "T0", "Başlangıç buhar sıcaklığı", 100, 2000)
    end = _num(p, "endTime", "Bitiş zamanı", 1e-4, 100)
    W, Hh, D = 0.002, 0.01, 0.01        # 2 mm wide, 10 mm high vessel (FC-72), as the OpenFOAM tutorial
    nx, ny = 24, 30
    _write(case, "system/blockMeshDict", channel_mesh(
        [0, W], [0, 0], [Hh, Hh], [nx], ny, 0, D,
        {"bottom": ("wall", [(0, "bottom")]), "top": ("patch", [(0, "top")]),
         "coldWall": ("wall", [(0, "left")]), "right": ("wall", [(0, "right")]),
         "frontAndBack": ("empty", [(0, "front"), (0, "back")])}, xgrade=[3]))
    _write(case, "system/controlDict", _control("interCondensatingEvaporatingFoam", end, 1e-5, end / 10,
                                                adjust={"maxCo": 1, "maxAlphaCo": 1, "maxDeltaT": end / 50}))
    _write(case, "system/fvSchemes", "\n".join([
        _block("ddtSchemes", {"default": "Euler"}), "",
        _block("gradSchemes", {"default": "Gauss linear"}), "",
        _block("divSchemes", {"default": "none", "div(rhoPhi,U)": "Gauss upwind", "div(rhoCpPhi,T)": "Gauss upwind",
                              "div(rhoPhi,K)": "Gauss upwind", "div(phi,alpha)": "Gauss vanLeer",
                              "div(phirb,alpha)": "Gauss linear",
                              "div(((rho*nuEff)*dev2(T(grad(U)))))": "Gauss linear",
                              "div((muEff*dev(T(grad(U)))))": "Gauss linear",
                              "div((interpolate(cp)*rhoPhi),T)": "Gauss upwind"}), "",
        _block("laplacianSchemes", {"default": "Gauss linear corrected"}), "",
        _block("interpolationSchemes", {"default": "linear"}), "",
        _block("snGradSchemes", {"default": "corrected"})]))
    _write(case, "system/fvSolution", "\n".join([
        _solvers([(a, "smoothSolver", "1e-08", "0",
                   {"cAlpha": "0", "nAlphaCorr": "2", "nAlphaSubCycles": "2", "MULESCorr": "yes", "nLimiterIter": "1"})
                  for a in ("alpha.liquid", "alpha.liquidFinal")] + [
                  ("U", "smoothSolver", "1e-07", "0"), ("UFinal", "smoothSolver", "1e-07", "0"),
                  ("p_rgh", "GAMG", "1e-08", "0.01", {"maxIter": "100"}), ("p_rghFinal", "GAMG", "1e-09", "0", {"maxIter": "300"}),
                  ("pcorr", "GAMG", "1e-08", "0"), ("pcorrFinal", "GAMG", "1e-08", "0"),
                  ("T", "smoothSolver", "1e-07", "0"), ("TFinal", "smoothSolver", "1e-07", "0")]), "",
        _block("PIMPLE", {"momentumPredictor": "false", "nOuterCorrectors": "1", "nCorrectors": "2",
                          "nNonOrthogonalCorrectors": "0"})]))
    _write(case, "constant/g", "dimensions      [0 1 -2 0 0 0 0];\nvalue           (0 -9.81 0);", cls="uniformDimensionedVectorField")
    _write(case, "constant/turbulenceProperties", "simulationType  laminar;")
    _write(case, "constant/thermophysicalProperties", f"TSat            {_g(Ts)};   // doyma sıcaklığı [K]")
    _write(case, "constant/phaseChangeProperties", "phaseChangeTwoPhaseModel constant;\n\nconstantCoeffs\n{\n    coeffC          150;\n    coeffE          150;\n}")
    _write(case, "constant/transportProperties", """phases          (liquid vapour);   // FC-72

sigma           0;

liquid
{
    transportModel  Newtonian;
    nu              2.64e-7;
    rho             1583.4;
    Cp              1.1072e3;
    Cv              1.1072e3;
    kappa           0.057;
    hf              0;
}

vapour
{
    transportModel  Newtonian;
    nu              5e-7;
    rho             14.9;
    Cp              895.2;
    Cv              870.4;
    kappa           0.01;
    hf              93.0e3;
}

Prt             0.7;""")
    e = {"frontAndBack": {"type": "empty"}}
    _field(case, "T", _dims("T"), f"uniform {_g(T0)}", {
        "bottom": {"type": "zeroGradient"},
        "top": {"type": "inletOutlet", "inletValue": f"uniform {_g(T0)}", "value": f"uniform {_g(T0)}"},
        "coldWall": {"type": "fixedValue", "value": f"uniform {_g(Tw)}"},
        "right": {"type": "zeroGradient"}, **e})
    _field(case, "U", _dims("U"), "uniform (0 0 0)", {
        "bottom": {"type": "noSlip"}, "top": {"type": "pressureInletOutletVelocity", "value": "uniform (0 0 0)"},
        "coldWall": {"type": "noSlip"}, "right": {"type": "noSlip"}, **e})
    _field(case, "alpha.liquid", _dims("1"), "uniform 0", {
        "bottom": {"type": "zeroGradient"},
        "top": {"type": "inletOutlet", "inletValue": "uniform 0", "value": "uniform 0"},
        "coldWall": {"type": "zeroGradient"}, "right": {"type": "zeroGradient"}, **e})
    _field(case, "p", _dims("p"), "uniform 100000", {k: {"type": "calculated", "value": "uniform 100000"}
                                                       for k in ("bottom", "top", "coldWall", "right")} | e)
    _field(case, "p_rgh", _dims("p"), "uniform 100000", {
        "bottom": {"type": "fixedFluxPressure", "value": "uniform 100000"},
        "top": {"type": "totalPressure", "p0": "uniform 100000", "value": "uniform 100000"},
        "coldWall": {"type": "fixedFluxPressure", "value": "uniform 100000"},
        "right": {"type": "fixedFluxPressure", "value": "uniform 100000"}, **e})
    return {"steps": [{"app": "blockMesh"}, {"app": "interCondensatingEvaporatingFoam"}],
            "notes": (f"2 mm × 10 mm kap (2B, {nx * ny} hücre), FC-72 buharı {_g(T0)} K, doyma sıcaklığı {_g(Ts)} K. "
                      f"Sol duvar (coldWall) {_g(Tw)} K: duvar doyma sıcaklığının altındaysa buhar yoğuşur ve sıvı film "
                      "(alpha.liquid) oluşur; üstündeyse sıvı buharlaşır. Üst yama atmosfere açıktır. "
                      "Ayarlar: Fizik paneli → Faz değişimi (constant/phaseChangeProperties, thermophysicalProperties).")}


# ===========================================================================

def register_all():
    if "mphys_particles" in ST.STARTERS:      # idempotent (tests import this module next to the server)
        return

    reg = ST.register
    reg("mphys_particles", "Parçacıklı kanal akışı", "MPPICFoam", "Lagrangian parçacık",
        "2B kanalda hava akışı ve girişten püskürtülen katı parçacıklar (Lagrangian parseller, sürükleme + yerçekimi, "
        "iki yönlü eşleşme). Parçacıklar Sonuçlar'da nokta olarak görünür.",
        [dict(key="U", label="Giriş hızı (hava)", default=2, unit="m/s"),
         dict(key="d", label="Ortalama parçacık çapı", default=100, unit="µm", help="Normal dağılım, standart sapma çapın %10'u."),
         dict(key="rho", label="Parçacık yoğunluğu", default=2500, unit="kg/m³", help="Kum ≈ 2500, su damlası 1000."),
         dict(key="mdot", label="Parçacık kütle debisi", default=0.5, unit="g/s"),
         dict(key="pps", label="Parsel sayısı", default=5000, unit="1/s",
              help="Saniyede püskürtülen hesaplama parseli; her parsel aynı çaplı birçok parçacığı temsil eder."),
         dict(key="endTime", label="Bitiş zamanı", default=0.2, unit="s")],
        build_particles, family="lagrangian", order=10, fields=["U.air", "alpha.air", "p"], icon="dots")
    reg("mphys_flame", "Metan–hava karşıt akış alevi", "reactingFoam", "Yanma",
        "2B laminer difüzyon alevi: soldan metan, sağdan hava; tek adımlı metan kimyası, ideal gaz, JANAF termo.",
        [dict(key="Ufuel", label="Yakıt hızı", default=0.1, unit="m/s"),
         dict(key="Uair", label="Hava hızı", default=0.1, unit="m/s"),
         dict(key="Tfuel", label="Yakıt sıcaklığı", default=293, unit="K"),
         dict(key="Tair", label="Hava sıcaklığı", default=293, unit="K"),
         dict(key="Tign", label="Ateşleme (başlangıç) sıcaklığı", default=2000, unit="K",
              help="İç alan bu sıcaklıkla başlar; alev kendini sürdürür."),
         dict(key="endTime", label="Bitiş zamanı", default=0.1, unit="s")],
        build_flame, family="reacting", order=20, fields=["T", "CH4", "O2", "CO2", "H2O", "U", "p"], icon="flask")
    reg("mphys_cavitation", "Kavitasyonlu venturi", "interPhaseChangeFoam", "Kavitasyon",
        "2B simetrik venturi: boğazda basınç buhar basıncının altına düşünce su buharlaşır (Schnerr-Sauer / Kunz / Merkle).",
        [dict(key="U", label="Giriş hızı (su)", default=8, unit="m/s"),
         dict(key="pOut", label="Çıkış basıncı", default=100000, unit="Pa"),
         dict(key="pSat", label="Buhar basıncı", default=2300, unit="Pa", help="Su 20 °C ≈ 2340 Pa."),
         dict(key="model", label="Kavitasyon modeli", default="SchnerrSauer", kind="select",
              options=[["SchnerrSauer", "Schnerr-Sauer"], ["Kunz", "Kunz"], ["Merkle", "Merkle"]]),
         dict(key="endTime", label="Bitiş zamanı", default=0.02, unit="s")],
        build_cavitation, family="cavitation", order=30, fields=["alpha.water", "p_rgh", "U"], icon="drop")
    reg("mphys_condensation", "Soğuk duvarda yoğuşma", "interCondensatingEvaporatingFoam",
        "Faz değişimi",
        "Buharla dolu küçük bir kap: doyma sıcaklığının altındaki duvarda buhar yoğuşur, sıvı film oluşur (VOF + enerji).",
        [dict(key="Twall", label="Soğuk duvar sıcaklığı", default=357, unit="K"),
         dict(key="TSat", label="Doyma sıcaklığı", default=367, unit="K", help="FC-72, 1 atm ≈ 329 K; öğretici değer 367 K."),
         dict(key="T0", label="Başlangıç buhar sıcaklığı", default=368, unit="K"),
         dict(key="endTime", label="Bitiş zamanı", default=0.5, unit="s")],
        build_condensation, family="phaseChange", order=40, fields=["alpha.liquid", "T", "U"], icon="drop")
