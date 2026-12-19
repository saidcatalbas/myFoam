"""Case / dictionary generators. All functions return JSON trees understood by
foamdict.new_file_text (dict -> dictionary, str -> raw value)."""

from __future__ import annotations

import math
import os
import re

import catalog as C
import foamdict as fd

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def vec(v):
    if isinstance(v, str):
        v = v.strip()
        if v.startswith("("):
            return v
        parts = v.replace(",", " ").split()
        return "(" + " ".join(parts) + ")"
    return "(" + " ".join(fmt(x) for x in v) + ")"


def fmt(x):
    if isinstance(x, str):
        return x
    if x == 0:
        return "0"
    if abs(x) >= 1e5 or abs(x) < 1e-3:
        s = f"{x:.6g}"
    else:
        s = f"{x:.6g}"
    return s


def parse_vec(s, default=(0.0, 0.0, 0.0)):
    try:
        nums = [float(x) for x in re.findall(r"[-+0-9.eE]+", str(s))]
        if len(nums) >= 3:
            return nums[:3]
        if len(nums) == 1:
            return [nums[0], 0.0, 0.0]
    except ValueError:
        pass
    return list(default)


def fnum(s, default=0.0):
    try:
        return float(str(s).replace("uniform", "").strip())
    except (TypeError, ValueError):
        return default


def family(solver):
    return C.SOLVERS.get(solver, {}).get("family", "other")


def turb_fields(sim_type, model):
    if sim_type == "RAS":
        return list(C.RAS_MODELS.get(model, {}).get("fields", ["k", "epsilon", "nut"]))
    if sim_type == "LES":
        return list(C.LES_MODELS.get(model, {}).get("fields", ["nut"]))
    return []


def turbulence_values(U, I=0.05, L=0.01, nu=1.5e-5, Cmu=0.09):
    """Inlet turbulence quantities from intensity and length scale."""
    U = max(abs(U), 1e-6)
    k = 1.5 * (U * I) ** 2
    eps = Cmu ** 0.75 * k ** 1.5 / max(L, 1e-12)
    omega = math.sqrt(k) / (Cmu ** 0.25 * max(L, 1e-12))
    nut = Cmu * k * k / max(eps, 1e-30)
    nuTilda = math.sqrt(1.5) * U * I * L
    return {"k": k, "epsilon": eps, "omega": omega, "nut": nut, "nuTilda": max(nuTilda, 3 * nu),
            "ReThetat": 1000.0, "gammaInt": 1.0, "v2": 2.0 / 3.0 * k, "f": 0.0, "kt": k, "kl": 0.0}


def first_cell_height(U, L, nu, yplus=1.0, rho=1.0):
    """Flat-plate estimate of first cell height for target y+."""
    Re = max(U * L / nu, 1.0)
    cf = 0.026 / Re ** (1.0 / 7.0)
    tau = 0.5 * cf * rho * U * U
    ut = math.sqrt(tau / rho)
    y = yplus * nu / max(ut, 1e-12)
    return {"Re": Re, "Cf": cf, "tauW": tau, "uTau": ut, "y": y}


# ---------------------------------------------------------------------------
# field definitions per family
# ---------------------------------------------------------------------------

def solver_fields(solver, sim_type="laminar", model=None, energy="h"):
    if "fields" in C.SOLVERS.get(solver, {}):   # solvers added by ext_* modules list the fields they read
        return list(C.SOLVERS[solver]["fields"])
    fam = family(solver)
    tf = turb_fields(sim_type, model) if C.SOLVERS.get(solver, {}).get("turb") else []
    tf = [f for f in tf if f not in ("R", "flm", "fmm")]
    if fam in ("inc",):
        return ["U", "p"] + tf
    if fam == "ico":
        return ["U", "p"]
    if fam == "potential":
        return ["U", "p"]
    if fam == "comp":
        return ["U", "p", "T"] + tf + (["alphat"] if tf else [])
    if fam == "buoy":
        return ["U", "p", "p_rgh", "T"] + tf + (["alphat"] if tf else [])
    if fam == "boussinesq":
        return ["U", "p", "p_rgh", "T"] + tf + (["alphat"] if tf else [])
    if fam == "vof":
        return ["U", "p_rgh", "alpha.water"] + tf
    if fam == "scalar":
        return ["U", "T"]
    if fam == "laplacian":
        return ["T"]
    if fam == "solid":
        return ["D", "T"]
    return ["U", "p"] + tf


def field_spec(name, fam):
    cls = "volVectorField" if name in ("U", "D") else "volScalarField"
    internal = "uniform (0 0 0)" if cls == "volVectorField" else "uniform 0"
    if name == "p":
        dims = C.DIM["p"] if fam in ("comp", "buoy") else C.DIM["p_kin"]
        internal = "uniform 100000" if fam in ("comp", "buoy") else "uniform 0"
    elif name == "p_rgh":
        dims = C.DIM["p"] if fam in ("buoy", "vof") else C.DIM["p_kin"]
        internal = "uniform 100000" if fam == "buoy" else "uniform 0"
    elif name == "alphat":
        dims = C.DIM["alphat"] if fam in ("comp", "buoy") else C.DIM["alphat_kin"]
    elif name == "T":
        dims = C.DIM["T"]
        internal = "uniform 300"
    elif name.startswith("alpha."):
        dims = C.DIM["alpha"]
    else:
        dims = C.DIM.get(name, C.DIM["none"])
    return {"class": cls, "dims": dims, "internal": internal}


# ---------------------------------------------------------------------------
# boundary conditions from roles
# ---------------------------------------------------------------------------

def _u(v):
    return f"uniform {v}" if not str(v).startswith(("uniform", "nonuniform", "$")) else str(v)


def bc_for_role(role, field, fam, params=None, sim_type="laminar", model=None, wall="wallFunction", nu=1e-5):
    """Return BC dict for a given field on a patch with role."""
    p = dict(params or {})
    is_vec = field in ("U", "D")
    U = parse_vec(p.get("U", "(10 0 0)"))
    Umag = math.sqrt(sum(x * x for x in U))
    if role == "normalVelocityInlet":
        Umag = abs(fnum(p.get("Un", 10)))
    if role in ("flowRateInlet", "pressureInlet"):
        Umag = abs(fnum(p.get("Uref", 1)))
    I = fnum(p.get("I", 0.05), 0.05)
    L = fnum(p.get("L", 0.01), 0.01)
    tv = turbulence_values(Umag, I, L, nu)
    T = fmt(fnum(p.get("T", 300), 300))
    comp = fam in ("comp", "buoy")
    p_out = fnum(p.get("p", 100000 if comp else 0), 100000 if comp else 0)
    p0 = fnum(p.get("p0", 100000 if comp else 0), 100000 if comp else 0)
    alpha = fmt(fnum(p.get("alpha", 1), 1))
    thermal = p.get("thermal", "adiabatic")

    # constraint roles: identical for all fields
    if role in ("symmetry",):
        return {"type": "symmetryPlane"}
    if role in ("empty", "wedge"):
        return {"type": role}

    turbf = field in ("k", "epsilon", "omega", "nut", "nuTilda", "v2", "f", "ReThetat", "gammaInt", "kl", "kt")
    if role == "slipWall":
        if field == "U":
            return {"type": "slip"}
        if field == "p_rgh":
            return {"type": "fixedFluxPressure", "value": "$internalField"}
        if field in ("nut", "alphat"):
            return {"type": "calculated", "value": "uniform 0"}
        if field == "p" and fam in ("buoy", "boussinesq", "vof"):
            return {"type": "calculated", "value": "$internalField"}
        return {"type": "zeroGradient"}
    walls = role in ("wall", "movingWall", "rotatingWall")
    inlet = role in ("velocityInlet", "normalVelocityInlet", "flowRateInlet", "pressureInlet")
    outlet = role in ("pressureOutlet", "outflow", "atmosphere")

    # ---- velocity
    if field == "U":
        if role == "velocityInlet":
            return {"type": "fixedValue", "value": _u(vec(U))}
        if role == "normalVelocityInlet":
            return {"type": "surfaceNormalFixedValue", "refValue": f"uniform {fmt(-Umag)}", "value": "uniform (0 0 0)"}
        if role == "flowRateInlet":
            return {"type": "flowRateInletVelocity", "volumetricFlowRate": fmt(fnum(p.get("Q", 0.01))),
                    "extrapolateProfile": "false", "value": "uniform (0 0 0)"} if fam not in ("comp", "buoy") else \
                {"type": "flowRateInletVelocity", "massFlowRate": fmt(fnum(p.get("Q", 0.01))), "rhoInlet": "1.2",
                 "value": "uniform (0 0 0)"}
        if role == "pressureInlet":
            return {"type": "pressureInletOutletVelocity", "value": "uniform (0 0 0)"}
        if role in ("pressureOutlet", "outflow"):
            return {"type": "inletOutlet", "inletValue": "uniform (0 0 0)", "value": "uniform (0 0 0)"} if role == "pressureOutlet" \
                else {"type": "zeroGradient"}
        if role == "atmosphere":
            return {"type": "pressureInletOutletVelocity", "value": "uniform (0 0 0)"}
        if role == "freestream":
            return {"type": "freestreamVelocity", "freestreamValue": _u(vec(U))}
        if role == "wall":
            return {"type": "noSlip"}
        if role == "movingWall":
            return {"type": "movingWallVelocity", "value": _u(vec(U))}
        if role == "rotatingWall":
            return {"type": "rotatingWallVelocity", "origin": vec(p.get("origin", "(0 0 0)")), "axis": vec(p.get("axis", "(0 0 1)")),
                    "omega": fmt(fnum(p.get("omega", 100))), "value": "uniform (0 0 0)"}
        if role == "slipWall":
            return {"type": "slip"}
    # ---- pressure
    if field in ("p", "p_rgh"):
        buoyant = fam in ("buoy", "boussinesq", "vof")
        if field == "p" and buoyant:
            # p is derived from p_rgh
            if fam == "vof":
                return {"type": "calculated", "value": "$internalField"}
            return {"type": "calculated", "value": "$internalField"}
        if inlet and role != "pressureInlet":
            return {"type": "fixedFluxPressure", "value": "$internalField"} if field == "p_rgh" else {"type": "zeroGradient"}
        if role == "pressureInlet":
            if field == "p_rgh":
                if fam == "boussinesq":   # kinematic p_rgh, no rho field: prgh* BCs would fail to look up rho
                    return {"type": "totalPressure", "p0": f"uniform {fmt(p0)}", "value": "$internalField"}
                return {"type": "prghTotalPressure", "p0": f"uniform {fmt(p0)}", "value": "$internalField"}
            return {"type": "totalPressure", "p0": f"uniform {fmt(p0)}", "value": "$internalField"}
        if role == "pressureOutlet":
            if field == "p_rgh":
                if fam == "boussinesq":
                    return {"type": "fixedValue", "value": f"uniform {fmt(p_out)}"}
                return {"type": "prghPressure", "p": f"uniform {fmt(p_out)}", "value": "$internalField"}
            return {"type": "fixedValue", "value": f"uniform {fmt(p_out)}"}
        if role == "atmosphere":
            if field == "p_rgh":
                return {"type": "totalPressure", "p0": f"uniform {fmt(p0)}", "value": "$internalField"}
            return {"type": "totalPressure", "p0": f"uniform {fmt(p0)}", "value": "$internalField"}
        if role == "outflow":
            return {"type": "zeroGradient"}
        if role == "freestream":
            return {"type": "freestreamPressure", "freestreamValue": f"uniform {fmt(p_out)}"}
        if walls:
            return {"type": "fixedFluxPressure", "value": "$internalField"} if field == "p_rgh" else {"type": "zeroGradient"}
    # ---- temperature
    if field == "T":
        if inlet:
            return {"type": "fixedValue", "value": f"uniform {T}"}
        if outlet or role == "freestream":
            return {"type": "inletOutlet", "inletValue": f"uniform {T}", "value": f"uniform {T}"}
        if walls:
            if thermal == "fixedT":
                return {"type": "fixedValue", "value": f"uniform {T}"}
            if thermal == "heatFlux" and fam in ("comp", "buoy"):
                return {"type": "externalWallHeatFluxTemperature", "mode": "flux", "q": f"uniform {fmt(fnum(p.get('q', 1000)))}",
                        "kappaMethod": "fluidThermo", "value": f"uniform {T}"}
            if thermal == "heatFlux":
                # Boussinesq/kinematic: gradient = q / (rho*Cp*alphaEff) approx -> leave as fixedGradient placeholder
                return {"type": "fixedGradient", "gradient": "uniform 0"}
            return {"type": "zeroGradient"}
    # ---- alpha (VOF)
    if field.startswith("alpha.") and field != "alphat":
        if inlet:
            return {"type": "fixedValue", "value": f"uniform {alpha}"}
        if outlet or role == "freestream":
            return {"type": "inletOutlet", "inletValue": "uniform 0", "value": "uniform 0"}
        if walls:
            ca = str(p.get("contactAngle", "")).strip()
            if ca:
                return {"type": "constantAlphaContactAngle", "theta0": ca, "limit": "gradient", "value": "uniform 0"}
            return {"type": "zeroGradient"}
    # ---- alphat
    if field == "alphat":
        if walls:
            if fam in ("comp", "buoy"):
                return {"type": "compressible::alphatWallFunction", "Prt": "0.85", "value": "uniform 0"}
            return {"type": "alphatJayatillekeWallFunction", "Prt": "0.85", "value": "uniform 0"}
        return {"type": "calculated", "value": "uniform 0"}
    # ---- turbulence
    if turbf:
        val = tv.get(field, 0.0)
        if field == "nut":
            if walls and sim_type == "RAS":
                return {"type": C.WALL_TREATMENTS.get(wall, C.WALL_TREATMENTS["wallFunction"])["nut"], "value": "uniform 0"}
            if walls and sim_type == "LES":
                return {"type": "nutUSpaldingWallFunction", "value": "uniform 0"} if wall != "lowRe" else {"type": "zeroGradient"}
            return {"type": "calculated", "value": "uniform 0"}
        if walls:
            if field == "k":
                if sim_type == "LES" or wall == "lowRe":
                    return {"type": "fixedValue", "value": "uniform 0"} if wall == "lowRe" else {"type": "zeroGradient"}
                return {"type": "kqRWallFunction", "value": "$internalField"}
            if field == "epsilon":
                if wall == "lowRe" and model == "LaunderSharmaKE":
                    return {"type": "fixedValue", "value": "uniform 1e-10"}
                return {"type": "epsilonWallFunction", "value": "$internalField"}
            if field == "omega":
                return {"type": "omegaWallFunction", "value": "$internalField"}
            if field == "nuTilda":
                return {"type": "fixedValue", "value": "uniform 0"}
            if field == "v2":
                return {"type": "v2WallFunction", "value": "$internalField"}
            if field == "f":
                return {"type": "fWallFunction", "value": "$internalField"}
            if field in ("ReThetat", "gammaInt"):
                return {"type": "zeroGradient"}
            if field in ("kl", "kt"):
                return {"type": "fixedValue", "value": "uniform 0"}
        if inlet or role == "freestream":
            if role == "freestream":
                return {"type": "inletOutlet", "inletValue": f"uniform {fmt(val)}", "value": f"uniform {fmt(val)}"}
            return {"type": "fixedValue", "value": f"uniform {fmt(val)}"}
        if outlet:
            if role == "outflow":
                return {"type": "zeroGradient"}
            return {"type": "inletOutlet", "inletValue": f"uniform {fmt(val)}", "value": f"uniform {fmt(val)}"}
    # ---- generic fallbacks
    if field == "D":
        return {"type": "tractionDisplacement", "traction": "uniform (0 0 0)", "pressure": "uniform 0", "value": "uniform (0 0 0)"}
    if inlet:
        return {"type": "fixedValue", "value": "$internalField"}
    return {"type": "zeroGradient"}


def guess_role(name, ptype, default=None):
    """Role from the patch name and mesh type (single source of truth, also used by the boundary panel via
    /api/template/guessroles). default: role returned when nothing matches (None keeps 'unknown')."""
    n = name.lower()
    if ptype == "empty":
        return "empty"
    if ptype == "wedge":
        return "wedge"
    if ptype in ("symmetryPlane", "symmetry"):
        return "symmetry"
    if ptype in ("cyclic", "cyclicAMI", "cyclicSlip", "processor") or ptype.startswith("cyclic"):
        return None
    if re.search(r"(^|[_\-.])(front|back)(and|_)?(back)?$|frontandback|frontback", n):
        return "empty" if ptype == "empty" else ("symmetry" if "sym" in n else default)
    if re.search(r"inlet|inflow|giris|(^|[_\-.])in\d*($|[_\-.])", n):
        return "velocityInlet"
    if re.search(r"outlet|outflow|cikis|(^|[_\-.])out\d*($|[_\-.])", n):
        return "pressureOutlet"
    if "atmos" in n:
        return "atmosphere"
    if "sym" in n:
        return "symmetry"
    if re.search(r"farfield|freestream|(^|[_\-.])far($|[_\-.])", n):
        return "freestream"
    if re.fullmatch(r"(sides?|top|bottom|tunnel\w*)", n) and ptype != "wall":
        return "slipWall"
    if ptype == "wall" or "wall" in n or "duvar" in n:
        return "wall"
    return default


# ---------------------------------------------------------------------------
# dictionaries
# ---------------------------------------------------------------------------

def control_dict(solver, opts=None):
    o = opts or {}
    s = C.SOLVERS.get(solver, {})
    steady = s.get("steady", False)
    fam = s.get("family")
    d = {"application": solver, "startFrom": "latestTime", "startTime": "0", "stopAt": "endTime"}
    if steady:
        d.update({"endTime": o.get("endTime", "1000"), "deltaT": "1", "writeControl": "timeStep",
                  "writeInterval": o.get("writeInterval", "100")})
    else:
        d.update({"endTime": o.get("endTime", "1"), "deltaT": o.get("deltaT", "0.001"),
                  "writeControl": "adjustable" if fam not in ("ico",) else "timeStep",
                  "writeInterval": o.get("writeInterval", "0.05" if fam != "ico" else "50")})
    d.update({"purgeWrite": "0", "writeFormat": o.get("writeFormat", "binary"), "writePrecision": "8",
              "writeCompression": "off", "timeFormat": "general", "timePrecision": "6", "runTimeModifiable": "true"})
    if not steady and fam not in ("ico", "laplacian", "scalar", "solid"):
        mco = "0.5" if fam == "vof" else ("0.2" if solver == "rhoCentralFoam" else "0.9")   # explicit density-based solver
        d.update({"adjustTimeStep": "yes", "maxCo": o.get("maxCo", mco), "maxDeltaT": "1"})
        if fam == "vof":
            d["maxAlphaCo"] = "0.5"
    funcs = {}
    if fam in ("inc", "comp", "buoy", "boussinesq", "vof", "ico"):
        fields = "(U p)" if fam not in ("buoy", "vof", "boussinesq") else "(U p_rgh)"
        funcs["myFoamMinMax"] = {"type": "fieldMinMax", "libs": "(fieldFunctionObjects)", "fields": fields,
                                 "location": "true", "mode": "magnitude", "log": "true",
                                 "writeControl": "timeStep", "writeInterval": "1"}
        sf = solver_fields(solver, "RAS" if s.get("turb") else "laminar", "kEpsilon")
        res_fields = [f for f in sf if f not in ("nut", "alphat", "p" if fam in ("buoy", "boussinesq") else "")]
        funcs["myFoamResiduals"] = {"type": "solverInfo", "libs": "(utilityFunctionObjects)",
                                    "fields": "(" + " ".join(res_fields) + ")", "writeResidualFields": "no"}
    d["functions"] = funcs
    return d


def turbulence_properties(sim_type="RAS", model="kOmegaSST", delta="cubeRootVol"):
    if sim_type == "laminar":
        return {"simulationType": "laminar"}
    if sim_type == "RAS":
        return {"simulationType": "RAS", "RAS": {"RASModel": model, "turbulence": "on", "printCoeffs": "on"}}
    d = {"simulationType": "LES", "LES": {"LESModel": model, "turbulence": "on", "printCoeffs": "on", "delta": delta}}
    if delta == "cubeRootVol":
        d["LES"]["cubeRootVolCoeffs"] = {"deltaCoeff": "1"}
    elif delta == "vanDriest":
        d["LES"]["vanDriestCoeffs"] = {"delta": "cubeRootVol", "cubeRootVolCoeffs": {"deltaCoeff": "1"},
                                       "Aplus": "26", "Cdelta": "0.158"}
    elif delta == "smooth":
        d["LES"]["smoothCoeffs"] = {"delta": "cubeRootVol", "cubeRootVolCoeffs": {"deltaCoeff": "1"}, "maxDeltaRatio": "1.1"}
    elif delta == "maxDeltaxyz":
        d["LES"]["maxDeltaxyzCoeffs"] = {"deltaCoeff": "2"}
    return d


def fv_schemes(solver, sim_type="RAS", model="kOmegaSST", preset="balanced", energy="h"):
    fam = family(solver)
    s = C.SOLVERS.get(solver, {})
    steady = s.get("steady", False)
    P = C.SCHEME_PRESETS.get(preset, C.SCHEME_PRESETS["balanced"])
    b = (lambda x: x) if steady else (lambda x: x.replace("bounded ", ""))
    tfs = [f for f in turb_fields(sim_type, model) if f not in ("nut",)] if s.get("turb") else []
    ddt = "steadyState" if steady else ("Euler" if fam in ("vof", "comp", "buoy") or preset == "robust" else "backward")
    if fam == "solid":
        return {"d2dt2Schemes": {"default": "steadyState"}, "ddtSchemes": {"default": "Euler"},
                "gradSchemes": {"default": "leastSquares", "grad(D)": "leastSquares", "grad(T)": "leastSquares"},
                "divSchemes": {"default": "none", "div(sigmaD)": "Gauss linear"},
                "laplacianSchemes": {"default": "none", "laplacian(DD,D)": "Gauss linear corrected", "laplacian(DT,T)": "Gauss linear corrected"},
                "interpolationSchemes": {"default": "linear"}, "snGradSchemes": {"default": "none"}}
    if solver == "rhoCentralFoam":
        d = {"fluxScheme": "Kurganov", "ddtSchemes": {"default": "Euler"}, "gradSchemes": {"default": "Gauss linear"},
             "divSchemes": {"default": "none", "div(tauMC)": "Gauss linear"},
             "laplacianSchemes": {"default": "Gauss linear corrected"},
             "interpolationSchemes": {"default": "linear", "reconstruct(rho)": "vanLeer", "reconstruct(U)": "vanLeerV",
                                      "reconstruct(T)": "vanLeer"},
             "snGradSchemes": {"default": "corrected"}}
        if tfs:
            d["divSchemes"]["turbulence"] = "Gauss upwind"
            for f in tfs:
                d["divSchemes"][f"div(phi,{f})"] = "$turbulence"
            d["divSchemes"]["div(((rho*nuEff)*dev2(T(grad(U)))))"] = "Gauss linear"
            d["wallDist"] = {"method": "meshWave"}
        return d
    div = {"default": "none"}
    if fam in ("inc", "ico", "potential"):
        div["div(phi,U)"] = b(P["U"]) if fam != "ico" else "Gauss linear"
        div["div(div(phi,U))"] = "Gauss linear"     # potentialFoam -writep (offered by the Run panel)
    elif fam in ("comp", "buoy"):
        div["div(phi,U)"] = b(P["U"])
        div["energy"] = b(P["scalar"])
        div["div(phi,h)"] = "$energy"
        div["div(phi,e)"] = "$energy"
        div["div(phi,K)"] = "$energy"
        div["div(phi,Ekp)"] = "$energy"
        if fam == "comp":
            div["div(phid,p)"] = "Gauss upwind" if steady else "Gauss limitedLinear 1"
            div["div(phiv,p)"] = "Gauss limitedLinear 1"
            div["div((phi|interpolate(rho)),p)"] = "Gauss upwind"
    elif fam == "boussinesq":
        div["div(phi,U)"] = b(P["U"])
        div["div(phi,T)"] = b(P["scalar"])
    elif fam == "vof":
        div["div(rhoPhi,U)"] = "Gauss linearUpwind grad(U)"
        div["div(phi,alpha)"] = "Gauss vanLeer"
        div["div(phirb,alpha)"] = "Gauss linear"
    elif fam == "scalar":
        div["div(phi,T)"] = "Gauss linearUpwind grad(T)"
    if tfs:
        div["turbulence"] = b(P["turb"])
        for f in tfs:
            if f == "R":
                div["div(phi,R)"] = "$turbulence"
                div["div(R)"] = "Gauss linear"
            else:
                div[f"div(phi,{f})"] = "$turbulence"
        if model in ("LienCubicKE", "ShihQuadraticKE"):
            div["div(nonlinearStress)"] = "Gauss linear"
    if fam in ("inc", "boussinesq"):
        div["div((nuEff*dev2(T(grad(U)))))"] = "Gauss linear"
    if fam in ("comp", "buoy", "vof"):
        div["div(((rho*nuEff)*dev2(T(grad(U)))))"] = "Gauss linear"
    if fam in ("laplacian",):
        div = {"default": "none"}
    grad = {"default": P["grad"] if fam not in ("vof", "ico", "laplacian", "scalar") else "Gauss linear"}
    d = {"ddtSchemes": {"default": ddt}, "gradSchemes": grad, "divSchemes": div,
         "laplacianSchemes": {"default": P["lap"]}, "interpolationSchemes": {"default": "linear"},
         "snGradSchemes": {"default": P["sn"]}}
    if tfs and fam not in ("laplacian", "scalar"):
        d["wallDist"] = {"method": "meshWave"}
    if fam == "potential":
        d["fluxRequired"] = {"default": "no", "p": "yes", "Phi": "yes"}
    return d


def fv_solution(solver, sim_type="RAS", model="kOmegaSST", energy="h"):
    fam = family(solver)
    s = C.SOLVERS.get(solver, {})
    steady = s.get("steady", False)
    tfs = [f for f in turb_fields(sim_type, model) if f not in ("nut",)] if s.get("turb") else []
    trans = ["U"] + tfs
    if fam in ("comp", "buoy"):
        trans = ["U", "h", "e"] + tfs
    if fam == "boussinesq":
        trans = ["U", "T"] + tfs
    rx = "(" + "|".join(trans) + ")"
    sol = {}
    if solver == "rhoCentralFoam":
        return {"solvers": {'"(rho|rhoU|rhoE)"': {"solver": "diagonal"},
                            "U": {"solver": "smoothSolver", "smoother": "GaussSeidel", "nSweeps": "2", "tolerance": "1e-09", "relTol": "0.01"},
                            "h": {"$U": "", "tolerance": "1e-10", "relTol": "0"},
                            "e": {"$U": "", "tolerance": "1e-10", "relTol": "0"},
                            '"(k|epsilon|omega|nuTilda)"': {"solver": "smoothSolver", "smoother": "GaussSeidel", "nSweeps": "2",
                                                            "tolerance": "1e-09", "relTol": "0.01"}}}
    if fam == "solid":
        return {"solvers": {'"(D|T)"': {"solver": "GAMG", "tolerance": "1e-06", "relTol": "0.9", "smoother": "GaussSeidel", "nCellsInCoarsestLevel": "20"}},
                "stressAnalysis": {"compactNormalStress": "yes", "nCorrectors": "1", "D": "1e-06"}}
    if fam == "laplacian":
        return {"solvers": {"T": {"solver": "PCG", "preconditioner": "DIC", "tolerance": "1e-06", "relTol": "0"}},
                "SIMPLE": {"nNonOrthogonalCorrectors": "2"}}
    if fam == "scalar":
        return {"solvers": {"T": {"solver": "PBiCGStab", "preconditioner": "DILU", "tolerance": "1e-06", "relTol": "0"}},
                "SIMPLE": {"nNonOrthogonalCorrectors": "0"}}
    if fam == "potential":
        return {"solvers": {"Phi": {"solver": "GAMG", "smoother": "DIC", "tolerance": "1e-06", "relTol": "0.01"},
                            "p": {"$Phi": ""}},
                "potentialFlow": {"nNonOrthogonalCorrectors": "3"}}
    pname = "p_rgh" if fam in ("buoy", "boussinesq", "vof") else "p"
    if steady:
        sol[pname] = {"solver": "GAMG", "smoother": "GaussSeidel" if fam != "buoy" else "DICGaussSeidel",
                      "tolerance": "1e-07", "relTol": "0.01" if fam in ("buoy", "boussinesq") else "0.1"}
        sol[f'"{rx}"'] = {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-07", "relTol": "0.1"}
        if fam in ("comp", "buoy"):
            sol['"rho.*"'] = {"solver": "diagonal"}
            sol[f'"{rx}"'] = {"solver": "PBiCGStab", "preconditioner": "DILU", "tolerance": "1e-07", "relTol": "0.1"}
        sol["Phi"] = {"$" + pname: ""}
        algo = {"nNonOrthogonalCorrectors": "0"}
        if fam == "inc":
            algo["consistent"] = "yes"
        if fam == "comp":
            algo.update({"consistent": "yes", "transonic": "no", "pMinFactor": "0.1", "pMaxFactor": "2"})
        if fam in ("buoy", "boussinesq"):
            algo["momentumPredictor"] = "no"
        rc = {pname: "1e-4", "U": "1e-4"}
        if fam in ("comp", "buoy"):
            # literal key: with two regex keys in residualControl the mingw runtime crashes at exit (heap corruption)
            rc["e" if energy == "e" else "h"] = "1e-4"
        if fam == "boussinesq":
            rc["T"] = "1e-4"
        if tfs:
            rc['"(' + "|".join(tfs) + ')"'] = "1e-4"
        algo["residualControl"] = rc
        d = {"solvers": sol, "SIMPLE": algo, "potentialFlow": {"nNonOrthogonalCorrectors": "5"}}
        if fam == "inc":
            d["relaxationFactors"] = {"equations": {"U": "0.9", '".*"': "0.9"}}
        elif fam == "comp":
            d["relaxationFactors"] = {"fields": {"p": "1", "rho": "1"}, "equations": {"U": "0.9", '"(h|e)"': "0.8", '".*"': "0.9"}}
        elif fam == "buoy":
            d["relaxationFactors"] = {"fields": {"rho": "1.0", "p_rgh": "0.7"},
                                      "equations": {"U": "0.3", '"(h|e)"': "0.3", '".*"': "0.7"}}
        elif fam == "boussinesq":
            d["relaxationFactors"] = {"fields": {"p_rgh": "0.7"}, "equations": {"U": "0.2", "T": "0.5", '".*"': "0.5"}}
        return d
    # transient
    if fam == "ico":
        return {"solvers": {"p": {"solver": "PCG", "preconditioner": "DIC", "tolerance": "1e-06", "relTol": "0.05"},
                            "pFinal": {"$p": "", "relTol": "0"},
                            "U": {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-05", "relTol": "0"}},
                "PISO": {"nCorrectors": "2", "nNonOrthogonalCorrectors": "0", "pRefCell": "0", "pRefValue": "0"}}
    if fam == "vof":
        alpha = "alpha.water"
        return {"solvers": {
            f'"{alpha}.*"': {"nAlphaCorr": "2", "nAlphaSubCycles": "1", "cAlpha": "1", "MULESCorr": "yes", "nLimiterIter": "5",
                             "solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-8", "relTol": "0"},
            '"pcorr.*"': {"solver": "PCG", "preconditioner": "DIC", "tolerance": "1e-5", "relTol": "0"},
            "p_rgh": {"solver": "PCG", "preconditioner": "DIC", "tolerance": "1e-07", "relTol": "0.05"},
            "p_rghFinal": {"$p_rgh": "", "relTol": "0"},
            f'"{rx}.*"': {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-06", "relTol": "0"}},
            "PIMPLE": {"momentumPredictor": "no", "nOuterCorrectors": "1", "nCorrectors": "3", "nNonOrthogonalCorrectors": "0"},
            "relaxationFactors": {"equations": {'".*"': "1"}}}
    sol[pname] = {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": "1e-06", "relTol": "0.01"}
    sol[pname + "Final"] = {"$" + pname: "", "relTol": "0"}
    sol[f'"{rx}"'] = {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-06", "relTol": "0.1"}
    sol[f'"{rx}Final"'] = {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-06", "relTol": "0"}
    if fam in ("comp", "buoy"):
        sol['"rho.*"'] = {"solver": "diagonal"}
    algo_name = "PISO" if C.SOLVERS.get(solver, {}).get("algo") == "PISO" else "PIMPLE"
    algo = {"nCorrectors": "2", "nNonOrthogonalCorrectors": "0"}
    if algo_name == "PIMPLE":
        algo = {"momentumPredictor": "yes", "nOuterCorrectors": "1", "nCorrectors": "2", "nNonOrthogonalCorrectors": "0"}
        if fam == "comp":
            algo["transonic"] = "no"
    else:
        algo.update({"pRefCell": "0", "pRefValue": "0"})
    d = {"solvers": sol, algo_name: algo, "relaxationFactors": {"equations": {'".*"': "1"}}}
    return d


def transport_properties(fam, nu="1.5e-05", model="Newtonian", extra=None):
    if fam == "vof":
        return {"phases": "(water air)",
                "water": {"transportModel": "Newtonian", "nu": "1e-06", "rho": "1000"},
                "air": {"transportModel": "Newtonian", "nu": "1.48e-05", "rho": "1"},
                "sigma": "0.07"}
    if fam == "scalar":
        return {"DT": "0.01"}
    if fam == "laplacian":
        return {"DT": "4e-05"}
    d = {"transportModel": model, "nu": nu}
    if fam == "boussinesq":
        d.update({"beta": "3e-03", "TRef": "300", "Pr": "0.9", "Prt": "0.7"})
    if extra:
        d.update(extra)
    return d


def thermophysical(preset="air"):
    p = C.THERMO_PRESETS.get(preset, C.THERMO_PRESETS["air"])
    return {"thermoType": dict(p["thermoType"]), "mixture": {k: dict(v) for k, v in p["mixture"].items()}}


def decompose_dict(n=4, method="scotch"):
    d = {"numberOfSubdomains": str(n), "method": method}
    if method in ("simple", "hierarchical"):
        d["coeffs"] = {"n": f"({n} 1 1)"}
        if method == "hierarchical":
            d["coeffs"]["order"] = "xyz"
    return d


def block_mesh_box(mn, mx, cells, patches=None, grading=(1, 1, 1), scale=1):
    """Single-block box. patches: dict face->(name,type) for xmin,xmax,ymin,ymax,zmin,zmax."""
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    pts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = {"xmin": "(0 4 7 3)", "xmax": "(1 2 6 5)", "ymin": "(0 1 5 4)", "ymax": "(3 7 6 2)",
             "zmin": "(0 3 2 1)", "zmax": "(4 5 6 7)"}
    default = {"xmin": ("inlet", "patch"), "xmax": ("outlet", "patch"), "ymin": ("lowerWall", "wall"),
               "ymax": ("upperWall", "wall"), "zmin": ("front", "patch"), "zmax": ("back", "patch")}
    pt = dict(default)
    if patches:
        pt.update({k: tuple(v) for k, v in patches.items()})
    groups = {}
    for face, (name, typ) in pt.items():
        groups.setdefault(name, {"type": typ, "faces": []})
        groups[name]["faces"].append(faces[face])
    boundary = []
    for name, g in groups.items():
        boundary.append({"__name__": name, "type": g["type"], "faces": "(" + " ".join(g["faces"]) + ")"})
    return {
        "scale": fmt(scale),
        "vertices": "(\n" + "\n".join(f"    ({fmt(p[0])} {fmt(p[1])} {fmt(p[2])})" for p in pts) + "\n)",
        "blocks": f"(\n    hex (0 1 2 3 4 5 6 7) ({int(cells[0])} {int(cells[1])} {int(cells[2])}) simpleGrading ({' '.join(g if isinstance(g, str) else fmt(g) for g in grading)})\n)",
        "edges": "()",
        "boundary": boundary,
        "mergePatchPairs": "()",
    }


def snappy_dict(geometry, refinement_surfaces, location, features=None, regions=None, layers=None,
                castellated=True, snap=True, add_layers=False, max_global=2000000, n_between=3,
                resolve_angle=30, quality_include=True, layer_params=None, snap_controls=None):
    geo = {}
    for g in geometry:
        geo[g["file"] if g.get("type", "triSurfaceMesh") == "triSurfaceMesh" else g["name"]] = \
            {k: v for k, v in g.items() if k not in ("file",)}
    d = {
        "castellatedMesh": "true" if castellated else "false",
        "snap": "true" if snap else "false",
        "addLayers": "true" if add_layers else "false",
        "geometry": geo,
        "castellatedMeshControls": {
            "maxLocalCells": "100000000", "maxGlobalCells": str(max_global), "minRefinementCells": "10",
            "maxLoadUnbalance": "0.10", "nCellsBetweenLevels": str(n_between),
            "features": features or [],
            "refinementSurfaces": refinement_surfaces,
            "resolveFeatureAngle": str(resolve_angle),
            "refinementRegions": regions or {},
            "locationInMesh": vec(location),
            "allowFreeStandingZoneFaces": "true",
        },
        "snapControls": {"nSmoothPatch": "3", "tolerance": "2.0", "nSolveIter": "50", "nRelaxIter": "5",
                         "nFeatureSnapIter": "10", "implicitFeatureSnap": "false", "explicitFeatureSnap": "true",
                         "multiRegionFeatureSnap": "false"},
        "addLayersControls": {
            "relativeSizes": "true", "layers": layers or {}, "expansionRatio": "1.2",
            "finalLayerThickness": "0.5", "minThickness": "0.1", "nGrow": "0", "featureAngle": "120",
            "slipFeatureAngle": "30", "nRelaxIter": "5", "nSmoothSurfaceNormals": "1", "nSmoothNormals": "3",
            "nSmoothThickness": "10", "maxFaceThicknessRatio": "0.5", "maxThicknessToMedialRatio": "0.3",
            "minMedialAxisAngle": "90", "nBufferCellsNoExtrude": "0", "nLayerIter": "50",
        },
        "meshQualityControls": mesh_quality(),
        "writeFlags": "(scalarLevels layerSets layerFields)",
        "mergeTolerance": "1e-6",
    }
    if layer_params:   # optional overrides of addLayersControls (e.g. absolute firstLayerThickness from a target y+)
        d["addLayersControls"].update({k: str(v) for k, v in layer_params.items()})
        for k in [k for k, v in layer_params.items() if v is None]:
            d["addLayersControls"].pop(k, None)
    if snap_controls:  # e.g. 2D slice: no feature edges, implicit feature snapping
        d["snapControls"].update({k: str(v) for k, v in snap_controls.items() if k in d["snapControls"]})
    return d


def mesh_quality():
    return {"maxNonOrtho": "65", "maxBoundarySkewness": "20", "maxInternalSkewness": "4", "maxConcave": "80",
            "minVol": "1e-13", "minTetQuality": "1e-15", "minArea": "-1", "minTwist": "0.02", "minDeterminant": "0.001",
            "minFaceWeight": "0.05", "minVolRatio": "0.01", "minTriangleTwist": "-1", "nSmoothScale": "4",
            "errorReduction": "0.75", "relaxed": {"maxNonOrtho": "75"}}


def feature_extract_dict(files, angle=150):
    d = {}
    for f in files:
        d[f] = {"extractionMethod": "extractFromSurface", "includedAngle": str(angle),
                "subsetFeatures": {"nonManifoldEdges": "no", "openEdges": "yes"}, "writeObj": "no"}
    return d


def set_fields_dict(defaults, regions):
    return {"defaultFieldValues": defaults, "regions": regions}


# ---------------------------------------------------------------------------
# whole-case generation
# ---------------------------------------------------------------------------

def field_file(name, fam, boundary=None, internal=None):
    spec = field_spec(name, fam)
    content = {"dimensions": spec["dims"], "internalField": internal or spec["internal"], "boundaryField": boundary or {}}
    return fd.new_file_text(name, content, cls=spec["class"], location="0")


def write_case(case, solver, sim_type="RAS", model="kOmegaSST", wall="wallFunction", preset="balanced",
               thermo="air", nu="1.5e-05", patches=None, roles=None, role_params=None, np_=4, overwrite=False):
    """Create/overwrite case dictionaries for a solver. patches: list of mesh boundary dicts."""
    fam = family(solver)
    s = C.SOLVERS.get(solver, {})
    if not s.get("turb"):
        sim_type = "laminar"
    if solver in ("sonicFoam", "rhoCentralFoam") and thermo in ("air", "airSutherland"):
        thermo = "airPsi"
    written = []

    def w(rel, obj, content, cls="dictionary", loc=None):
        p = os.path.join(case, rel)
        if os.path.exists(p) and not overwrite:
            return
        os.makedirs(os.path.dirname(p), exist_ok=True)
        fd.write_text(p, fd.new_file_text(obj, content, cls=cls, location=loc))
        written.append(rel)

    w("system/controlDict", "controlDict", control_dict(solver), loc="system")
    w("system/fvSchemes", "fvSchemes", fv_schemes(solver, sim_type, model, preset), loc="system")
    en = "e" if "nternal" in str(C.THERMO_PRESETS.get(thermo, {}).get("thermoType", {}).get("energy", "")) else "h"
    w("system/fvSolution", "fvSolution", fv_solution(solver, sim_type, model, en), loc="system")
    w("system/decomposeParDict", "decomposeParDict", decompose_dict(np_), loc="system")
    if fam in ("inc", "ico", "boussinesq", "vof", "scalar", "laplacian"):
        tp = transport_properties(fam, nu)
        if fam == "ico":
            tp = {"nu": nu}
        w("constant/transportProperties", "transportProperties", tp, loc="constant")
    if fam in ("comp", "buoy"):
        w("constant/thermophysicalProperties", "thermophysicalProperties", thermophysical(thermo), loc="constant")
    if fam in ("buoy", "boussinesq", "vof"):
        w("constant/g", "g", {"dimensions": "[0 1 -2 0 0 0 0]", "value": "(0 -9.81 0)"}, cls="uniformDimensionedVectorField", loc="constant")
    if s.get("turb") or fam in ("comp", "buoy", "boussinesq", "vof", "inc"):
        w("constant/turbulenceProperties", "turbulenceProperties", turbulence_properties(sim_type, model), loc="constant")
    if fam == "solid":
        w("constant/mechanicalProperties", "mechanicalProperties",
          {"rho": {"type": "uniform", "value": "7854"}, "nu": {"type": "uniform", "value": "0.3"},
           "E": {"type": "uniform", "value": "2e+11"}, "planeStress": "no"}, loc="constant")
        w("constant/thermalProperties", "thermalProperties",
          {"C": {"type": "uniform", "value": "434"}, "k": {"type": "uniform", "value": "60.5"},
           "alpha": {"type": "uniform", "value": "1.1e-05"}, "thermalStress": "no"}, loc="constant")
    if fam == "vof":
        w("system/setFieldsDict", "setFieldsDict",
          {"defaultFieldValues": "(volScalarFieldValue alpha.water 0)",
           "regions": [{"__name__": "boxToCell", "box": "(-1e6 -1e6 -1e6) (1e6 0 1e6)",
                        "fieldValues": "(volScalarFieldValue alpha.water 1)"}]}, loc="system")
    # fields
    fields = solver_fields(solver, sim_type, model)
    roles = roles or {}
    role_params = role_params or {}
    nu_f = fnum(nu, 1.5e-5)
    inlet_U = None
    for pname, r in roles.items():
        if r in ("velocityInlet", "freestream") and role_params.get(pname, {}).get("U"):
            inlet_U = parse_vec(role_params[pname]["U"])
    for f in fields:
        bnd = {}
        for b in patches or []:
            if b["type"] == "processor":
                continue
            role = roles.get(b["name"]) or guess_role(b["name"], b["type"])
            if b["type"] in C.CONSTRAINT_TYPES:
                bnd[b["name"]] = {"type": b["type"] if b["type"] != "symmetry" else "symmetry"}
                continue
            if role is None:
                role = "wall" if b["type"] == "wall" else "outflow"
            bnd[b["name"]] = bc_for_role(role, f, fam, role_params.get(b["name"]), sim_type, model, wall, nu_f)
        internal = None
        if f in ("k", "epsilon", "omega", "nuTilda", "ReThetat", "gammaInt", "v2", "f", "kt", "kl"):
            Uref = math.sqrt(sum(x * x for x in inlet_U)) if inlet_U else 1.0
            tv = turbulence_values(Uref, 0.05, 0.01 if inlet_U else 0.05, nu_f)
            internal = f"uniform {fmt(tv[f])}"
        if f == "U" and inlet_U and fam in ("inc", "comp") and any(r == "freestream" for r in roles.values()):
            internal = f"uniform {vec(inlet_U)}"
        rel = os.path.join("0", f)
        p = os.path.join(case, rel)
        if os.path.exists(p) and not overwrite:
            continue
        os.makedirs(os.path.dirname(p), exist_ok=True)
        fd.write_text(p, field_file(f, fam, bnd, internal))
        written.append(rel)
    # closed domain => pressure reference
    if patches:
        ensure_pressure_reference(case, solver, roles, patches)
    return written


FIXED_P_ROLES = ("pressureOutlet", "pressureInlet", "atmosphere", "freestream")


def ensure_pressure_reference(case, solver, roles, patches):
    fam = family(solver)
    if fam in ("laplacian", "scalar", "solid", "potential"):
        return False
    has_fixed = False
    for b in patches:
        r = (roles or {}).get(b["name"]) or guess_role(b["name"], b["type"])
        if r in FIXED_P_ROLES:
            has_fixed = True
    algo = C.SOLVERS.get(solver, {}).get("algo")
    if algo not in ("SIMPLE", "PIMPLE", "PISO"):
        return False
    p = os.path.join(case, "system", "fvSolution")
    if not os.path.exists(p):
        return False
    doc = fd.load(p)
    if has_fixed:
        return False
    if doc.get([algo, "pRefCell"]) is None and doc.get([algo, "pRefPoint"]) is None:
        doc.set([algo, "pRefCell"], "0")
        doc.set([algo, "pRefValue"], "100000" if fam in ("comp", "buoy") else "0")
        fd.save(doc)
        return True
    return False
