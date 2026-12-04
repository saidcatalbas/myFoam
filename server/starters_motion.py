"""Moving-mesh starter cases (registered from ext_motion.py into starters.STARTERS).

Every case is generated from scratch (blockMesh dictionaries are computed here, so the parameters really change the
geometry/motion) and runs with the bundled native OpenFOAM v2606:

  motion_mixerAMI        2D stirred vessel: rotor cellZone turning inside a stator, sliding cyclicAMI interface,
                         dynamicMotionSolverFvMesh + solidBody rotatingMotion, pimpleFoam (laminar)
  motion_oscCylinder     cylinder in a channel oscillating across the flow; the mesh deforms around it
                         (displacementLaplacian, oscillatingDisplacement), pimpleFoam (laminar)
  motion_oversetCylinder overset (chimera): a cylinder mesh moving through a background channel mesh,
                         dynamicOversetFvMesh + multiSolidBodyMotionSolver, overPimpleDyMFoam (laminar)
  motion_vivCylinder     spring-mounted cylinder free to move across a channel flow (vortex-induced vibration):
                         sixDoFRigidBodyMotion (line + orientation constraints, linearSpring), pimpleFoam (laminar)

Generated dictionaries use literal keys only (no "(U|p)"-style regex keys: the native Windows build crashes on the
second regex key it evaluates).
"""
from __future__ import annotations

import math
import os

import foamdict as fd
import motionsetup as MS
import starters as ST

CAT = "Hareketli mesh"

# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def _n(x):
    """Compact number text for dictionaries."""
    x = float(x)
    if x == int(x) and abs(x) < 1e12:
        return str(int(x))
    return f"{x:.8g}"


def _v(*xs):
    return "(" + " ".join(_n(x) for x in xs) + ")"


def num(p, key, lo, hi, label=None):
    """Parameter as a float inside [lo, hi] (StarterError with a Turkish message otherwise)."""
    raw = p.get(key)
    try:
        x = float(str(raw).replace(",", ".").strip())
    except (TypeError, ValueError):
        raise ST.StarterError(f"{label or key}: sayı bekleniyordu, '{raw}' verildi")
    if not math.isfinite(x) or x < lo or x > hi:
        raise ST.StarterError(f"{label or key}: {_n(lo)} … {_n(hi)} aralığında olmalı (verilen {_n(x)})")
    return x


def write(case, rel, obj, body, cls="dictionary"):
    path = os.path.join(case, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    loc = os.path.dirname(rel).replace("\\", "/")
    text = fd.new_file_text(obj, body, cls=cls, location=loc or None)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _write_raw(case, rel, text):
    path = os.path.join(case, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def field(case, name, cls, dims, internal, bcs):
    """0/<name>: bcs = [(patch, {key: value-text})] in order."""
    lines = [f"dimensions      {dims};", "", f"internalField   {internal};", "", "boundaryField", "{"]
    for patch, ent in bcs:
        lines.append(f"    {patch}")
        lines.append("    {")
        for k, v in ent.items():
            lines.append(f"        {k:<15} {v};")
        lines.append("    }")
        lines.append("")
    if lines[-1] == "":
        lines.pop()
    lines.append("}")
    write(case, f"0/{name}", name, "\n".join(lines), cls=cls)


def block_text(d, ind="    "):
    """Nested {key: value} -> dictionary text (values are text; dict values become sub-dictionaries)."""
    out = []
    for k, v in d.items():
        if isinstance(v, dict):
            if out:
                out.append("")
            out.append(f"{ind}{k}")
            out.append(f"{ind}{{")
            out.append(block_text(v, ind + "    "))
            out.append(f"{ind}}}")
        elif v == "":
            out.append(f"{ind}{k};")
        else:
            out.append(f"{ind}{k:<15} {v};")
    return "\n".join(out)


def control_dict(app, end, dt, write_int, max_co=0.5, max_dt=None, libs=None, fields="(U p)", extra="", fos=""):
    lines = []
    if libs:
        lines.append(f"libs            ({' '.join(libs)});\n")
    lines += [
        f"application     {app};", "",
        "startFrom       latestTime;", "",
        "startTime       0;", "",
        "stopAt          endTime;", "",
        f"endTime         {_n(end)};", "",
        f"deltaT          {_n(dt)};", "",
        "writeControl    adjustable;", "",
        f"writeInterval   {_n(write_int)};", "",
        "purgeWrite      0;", "",
        "writeFormat     ascii;", "",
        "writePrecision  8;", "",
        "writeCompression off;", "",
        "timeFormat      general;", "",
        "timePrecision   6;", "",
        "runTimeModifiable true;", "",
        "adjustTimeStep  yes;", "",
        f"maxCo           {_n(max_co)};", "",
        f"maxDeltaT       {_n(max_dt if max_dt else write_int)};", "",
    ]
    if extra:
        lines += [extra, ""]
    lines += [
        "functions", "{",
        "    myFoamMinMax",
        "    {",
        "        type            fieldMinMax;",
        "        libs            (fieldFunctionObjects);",
        f"        fields          {fields};",
        "        location        true;",
        "        mode            magnitude;",
        "        log             true;",
        "        writeControl    timeStep;",
        "        writeInterval   1;",
        "    }", "",
        "    myFoamResiduals",
        "    {",
        "        type            solverInfo;",
        "        libs            (utilityFunctionObjects);",
        "        fields          (U p);",
        "        writeResidualFields no;",
        "    }",
    ]
    if fos:
        lines += ["", fos]
    lines.append("}")
    return "\n".join(lines)


def laminar_props(case, nu):
    write(case, "constant/transportProperties", "transportProperties",
          f"transportModel  Newtonian;\n\nnu              {_n(nu)};")
    write(case, "constant/turbulenceProperties", "turbulenceProperties", "simulationType  laminar;")


def write_intervals(end, n):
    """Write interval that divides endTime into n equal parts (endTime itself is then written)."""
    n = max(1, int(round(n)))
    return end / n


# ---------------------------------------------------------------------------
# blockMesh writer for 2D (one cell thick) meshes built from quadrilateral blocks
# ---------------------------------------------------------------------------

# outward faces of a block hex (0 1 2 3 bottom, 4 5 6 7 top; local x: 0->1, y: 1->2, z: 0->4)
HEX_FACES = {"x0": (0, 4, 7, 3), "x1": (1, 2, 6, 5), "y0": (0, 1, 5, 4), "y1": (3, 7, 6, 2),
             "z0": (0, 3, 2, 1), "z1": (4, 5, 6, 7)}


class Blocks2D:
    """Blocks in the x-y plane extruded between z0 and z1. A 'point' is a (bottom, top) vertex label pair; points
    are never merged by position, so two points at the same place make a baffle / non-conformal interface."""

    def __init__(self, z0, z1):
        self.z0, self.z1 = z0, z1
        self.verts = []
        self.blocks = []          # (labels[8], zone, (n1, n2), grading text)
        self.edges = {}           # (a, b) -> midpoint (x, y, z)
        self.patches = {}         # name -> [dict(type=…, …), [faces]]
        self.order = []

    def point(self, x, y):
        self.verts.append((x, y, self.z0))
        self.verts.append((x, y, self.z1))
        return (len(self.verts) - 2, len(self.verts) - 1)

    def polar(self, r, a):
        return self.point(r * math.cos(a), r * math.sin(a))

    def hex(self, q, n1, n2, zone=None, grading=(1, 1)):
        """q: four points p0 p1 p2 p3 counter-clockwise seen from +z. n1 cells along p0->p1, n2 along p1->p2."""
        labels = [p[0] for p in q] + [p[1] for p in q]
        self.blocks.append((labels, zone, (int(n1), int(n2)), grading))
        return len(self.blocks) - 1

    def arc(self, pa, pb, mx, my):
        for k, z in ((0, self.z0), (1, self.z1)):
            key = (pa[k], pb[k])
            if key in self.edges or key[::-1] in self.edges:
                continue
            self.edges[key] = (mx, my, z)

    def polar_arc(self, pa, pb, r, a):
        self.arc(pa, pb, r * math.cos(a), r * math.sin(a))

    def patch(self, name, ptype, **extra):
        if name not in self.patches:
            self.patches[name] = [dict(type=ptype, **extra), []]
            self.order.append(name)

    def face(self, name, block, side):
        labels = self.blocks[block][0]
        self.patches[name][1].append(tuple(labels[i] for i in HEX_FACES[side]))

    def text(self, note=""):
        out = []
        if note:
            out.append("// " + note.replace("\n", "\n// "))
            out.append("")
        out.append("scale   1;")
        out.append("")
        out.append("vertices")
        out.append("(")
        for i, (x, y, z) in enumerate(self.verts):
            out.append(f"    ({x:.9g} {y:.9g} {z:.9g})    // {i}")
        out.append(");")
        out.append("")
        out.append("blocks")
        out.append("(")
        for labels, zone, (n1, n2), (g1, g2) in self.blocks:
            out.append(f"    hex ({' '.join(map(str, labels))}){(' ' + zone) if zone else ''} ({n1} {n2} 1) "
                       f"simpleGrading ({_n(g1)} {_n(g2)} 1)")
        out.append(");")
        out.append("")
        out.append("edges")
        out.append("(")
        for (a, b), (x, y, z) in self.edges.items():
            out.append(f"    arc {a} {b} ({x:.9g} {y:.9g} {z:.9g})")
        out.append(");")
        out.append("")
        out.append("boundary")
        out.append("(")
        for name in self.order:
            info, faces = self.patches[name]
            out.append(f"    {name}")
            out.append("    {")
            for k, v in info.items():
                out.append(f"        {k:<15} {v};")
            out.append("        faces")
            out.append("        (")
            for f in faces:
                out.append(f"            ({' '.join(map(str, f))})")
            out.append("        );")
            out.append("    }")
        out.append(");")
        return "\n".join(out)

    def ncells(self):
        return sum(n1 * n2 for _, _, (n1, n2), _ in self.blocks)


def _ogrid(B, R, a, nc, nr, gr, zone=None, outer_circle=False):
    """Four O-grid blocks around a circle of radius R centred at the origin, out to a square of half-size a (or a
    circle of radius a when outer_circle). Returns (blocks, inner points, outer points) with points at 45°+k·90°."""
    angs = [math.pi / 4 + k * math.pi / 2 for k in range(4)]
    inner = [B.polar(R, t) for t in angs]
    if outer_circle:
        outer = [B.polar(a, t) for t in angs]
    else:
        outer = [B.point(a * math.copysign(1, math.cos(t)), a * math.copysign(1, math.sin(t))) for t in angs]
    blocks = []
    for k in range(4):
        k2 = (k + 1) % 4
        # p0 circle(θk) -> p1 outer(θk) -> p2 outer(θk+1) -> p3 circle(θk+1): radial x, angular y (counter-clockwise)
        b = B.hex([inner[k], outer[k], outer[k2], inner[k2]], nr, nc, zone, (gr, 1))
        mid = angs[k] + math.pi / 4
        B.polar_arc(inner[k], inner[k2], R, mid)
        if outer_circle:
            B.polar_arc(outer[k], outer[k2], a, mid)
        blocks.append(b)
    return blocks, inner, outer


# ---------------------------------------------------------------------------
# a) 2D mixer with a sliding (cyclicAMI) rotor
# ---------------------------------------------------------------------------

def build_mixer(case, p):
    rpm = num(p, "rpm", 1, 3000, "Devir hızı")
    nb = int(round(num(p, "blades", 2, 12, "Kanat sayısı")))
    nu = num(p, "nu", 1e-8, 10, "Kinematik viskozite")
    revs = num(p, "revs", 0.02, 200, "Benzetim süresi (tur)")
    nbaf = int(round(num(p, "baffles", 0, 8, "Tank perdesi sayısı")))
    if nbaf not in (0, 2, 4, 6, 8):
        raise ST.StarterError("Tank perdesi sayısı 0, 2, 4, 6 ya da 8 olmalı")
    # geometry [m]: hub, blade tip, sliding interface, baffle tip, tank; slab thickness
    r, rb, ri, Rb, R, h = 0.02, 0.05, 0.06, 0.07, 0.10, 0.01
    omega = rpm * 2 * math.pi / 60.0
    M = 2 * nb                           # rotor sectors (a blade on every other sector line)
    Ms = 8 if nbaf <= 4 else 2 * nbaf    # stator sectors
    step_s = Ms // nbaf if nbaf else 0
    NA = 96                              # cells around the circumference
    na, ns = max(2, round(NA / M)), max(2, round(NA / Ms))
    n1, n2, n3, n4 = 12, 4, 4, 12        # radial cells: hub->tip, tip->AMI, AMI->baffle tip, baffle tip->tank
    B = Blocks2D(0.0, h)
    phi = [2 * math.pi * j / M for j in range(M)]
    psi = [2 * math.pi * k / Ms + math.pi / Ms for k in range(Ms)]
    blade = [j % 2 == 0 for j in range(M)]
    baffle = [bool(step_s) and k % step_s == 0 for k in range(Ms)]
    hub = [B.polar(r, a) for a in phi]
    hub_s = [B.polar(r, a) if blade[j] else None for j, a in enumerate(phi)]
    tip = [B.polar(rb, a) for a in phi]
    ami_r = [B.polar(ri, a) for a in phi]
    ami_s = [B.polar(ri, a) for a in psi]
    btip = [B.polar(Rb, a) for a in psi]
    tank = [B.polar(R, a) for a in psi]
    tank_s = [B.polar(R, a) if baffle[k] else None for k, a in enumerate(psi)]
    for name, t, extra in (("rotor", "wall", {}), ("stator", "wall", {}),
                           ("AMI1", "cyclicAMI", {"neighbourPatch": "AMI2", "transform": "noOrdering"}),
                           ("AMI2", "cyclicAMI", {"neighbourPatch": "AMI1", "transform": "noOrdering"}),
                           ("frontAndBack", "empty", {})):
        B.patch(name, t, **extra)
    for j in range(M):
        j2 = (j + 1) % M
        mid = phi[j] + math.pi / M
        p0 = hub_s[j] if blade[j] else hub[j]
        b1 = B.hex([p0, tip[j], tip[j2], hub[j2]], n1, na, "rotor")
        B.polar_arc(p0, hub[j2], r, mid)
        B.polar_arc(tip[j], tip[j2], rb, mid)
        B.face("rotor", b1, "x0")
        if blade[j]:
            B.face("rotor", b1, "y0")
        if blade[j2]:
            B.face("rotor", b1, "y1")
        b2 = B.hex([tip[j], ami_r[j], ami_r[j2], tip[j2]], n2, na, "rotor")
        B.polar_arc(ami_r[j], ami_r[j2], ri, mid)
        B.face("AMI1", b2, "x1")
        for b in (b1, b2):
            B.face("frontAndBack", b, "z0")
            B.face("frontAndBack", b, "z1")
    for k in range(Ms):
        k2 = (k + 1) % Ms
        mid = psi[k] + math.pi / Ms
        b3 = B.hex([ami_s[k], btip[k], btip[k2], ami_s[k2]], n3, ns)
        B.polar_arc(ami_s[k], ami_s[k2], ri, mid)
        B.polar_arc(btip[k], btip[k2], Rb, mid)
        B.face("AMI2", b3, "x0")
        p1 = tank_s[k] if baffle[k] else tank[k]
        b4 = B.hex([btip[k], p1, tank[k2], btip[k2]], n4, ns)
        B.polar_arc(p1, tank[k2], R, mid)
        B.face("stator", b4, "x1")
        if baffle[k]:
            B.face("stator", b4, "y0")
        if baffle[k2]:
            B.face("stator", b4, "y1")
        for b in (b3, b4):
            B.face("frontAndBack", b, "z0")
            B.face("frontAndBack", b, "z1")
    write(case, "system/blockMeshDict", "blockMeshDict",
          B.text(f"myFoam: 2B karıştırıcı — {nb} kanat, {nbaf} tank perdesi; rotor cellZone + cyclicAMI kayan arayüz"))

    period = 60.0 / rpm
    end = revs * period
    dx = ri * 2 * math.pi / (M * na)
    dt0 = 0.2 * dx / max(omega * ri, 1e-9)
    wi = write_intervals(end, max(1, revs * 12))
    write(case, "system/controlDict", "controlDict", control_dict("pimpleFoam", end, dt0, wi, max_co=0.5))
    write(case, "system/fvSchemes", "fvSchemes", block_text({
        "ddtSchemes": {"default": "Euler"},
        "gradSchemes": {"default": "Gauss linear"},
        "divSchemes": {"default": "none", "div(phi,U)": "Gauss linearUpwind grad(U)",
                       "div((nuEff*dev2(T(grad(U)))))": "Gauss linear", "div(div(phi,U))": "Gauss linear"},
        "laplacianSchemes": {"default": "Gauss linear corrected"},
        "interpolationSchemes": {"default": "linear"},
        "snGradSchemes": {"default": "corrected"},
    }, ""))
    write(case, "system/fvSolution", "fvSolution", block_text({
        "solvers": {
            "pcorr": {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": "0.02", "relTol": "0"},
            "pcorrFinal": {"$pcorr": "", "relTol": "0"},
            "p": {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": "1e-06", "relTol": "0.01"},
            "pFinal": {"$p": "", "relTol": "0"},
            "U": {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-06", "relTol": "0.1"},
            "UFinal": {"$U": "", "relTol": "0"},
        },
        "PIMPLE": {"correctPhi": "yes", "nOuterCorrectors": "2", "nCorrectors": "2",
                   "nNonOrthogonalCorrectors": "0", "pRefCell": "0", "pRefValue": "0"},
    }, ""))
    _write_raw(case, "constant/dynamicMeshDict", MS.build_text(case, {
        "mode": "solidBody", "zone": "rotor", "function": "rotatingMotion", "origin": "(0 0 0)", "axis": "(0 0 1)",
        "rpm": rpm}))
    laminar_props(case, nu)
    field(case, "U", "volVectorField", "[0 1 -1 0 0 0 0]", "uniform (0 0 0)", [
        ("rotor", {"type": "movingWallVelocity", "value": "uniform (0 0 0)"}),
        ("stator", {"type": "noSlip"}),
        ("AMI1", {"type": "cyclicAMI", "value": "uniform (0 0 0)"}),
        ("AMI2", {"type": "cyclicAMI", "value": "uniform (0 0 0)"}),
        ("frontAndBack", {"type": "empty"})])
    field(case, "p", "volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0", [
        ("rotor", {"type": "zeroGradient"}),
        ("stator", {"type": "zeroGradient"}),
        ("AMI1", {"type": "cyclicAMI", "value": "uniform 0"}),
        ("AMI2", {"type": "cyclicAMI", "value": "uniform 0"}),
        ("frontAndBack", {"type": "empty"})])
    tip_u = omega * rb
    re = tip_u * 2 * rb / nu
    notes = (f"2B karıştırma tankı: {nb} kanatlı rotor {_n(rpm)} dev/dk (ω = {omega:.4g} rad/s) ile döner; "
             f"kanat ucu hızı {tip_u:.3g} m/s, Re ≈ {re:.3g} (kanat çapı ile). Rotor hücreleri 'rotor' cellZone'unda "
             f"katı cisim olarak döner (constant/dynamicMeshDict: solidBody, rotatingMotion); rotor ile tank arasındaki "
             f"AMI1/AMI2 yamaları cyclicAMI kayan arayüzüdür. Mesh {B.ncells()} hücre, laminer pimpleFoam; "
             f"benzetim {_n(revs)} tur = {end:.4g} s, her turda 12 kayıt. Sonuçlar'da zaman kaydırıcısı dönen mesh'i "
             f"gösterir. Devir hızı ve dönme ekseni Fizik → Hareketli mesh bölümünden değiştirilebilir.")
    return {"steps": [{"app": "blockMesh"}, {"app": "checkMesh", "allowFail": True}, {"app": "pimpleFoam"}],
            "notes": notes}


# ---------------------------------------------------------------------------
# b) prescribed mesh deformation: cylinder oscillating across a channel flow
# ---------------------------------------------------------------------------

def _graded_count(L, d, g):
    """Number of cells over a length L with a total expansion ratio g so that the smallest cell is about d."""
    if g <= 1.0001:
        return max(1, round(L / d))
    for n in range(2, 400):
        r = g ** (1.0 / (n - 1))
        if L * (r - 1) / (r ** n - 1) <= d * 1.15:
            return n
    return 400


def _cylinder_box(B, R, a, xs, ys, nc, nr, gr, nxl, nxr, nyb, nyt, gl=0.25, grr=4.0, gb=0.25, gt=4.0, zone=None):
    """O-grid around a cylinder (radius R, square half-size a) plus 8 rectangular blocks out to the box
    xs=(x0, x1), ys=(y0, y1). Returns (o-grid blocks, outer blocks {(i, j): block})."""
    og, inner, outer = _ogrid(B, R, a, nc, nr, gr, zone)
    x0, x1 = xs
    y0, y1 = ys
    X = [x0, -a, a, x1]
    Y = [y0, -a, a, y1]
    # outer[k] is the square corner at 45°+k·90°: (a,a) (-a,a) (-a,-a) (a,-a)
    corner = {(2, 2): outer[0], (1, 2): outer[1], (1, 1): outer[2], (2, 1): outer[3]}
    P = {}
    for i in range(4):
        for j in range(4):
            P[(i, j)] = corner.get((i, j)) or B.point(X[i], Y[j])
    ncol = [nxl, nc, nxr]
    nrow = [nyb, nc, nyt]
    gcol = [gl, 1, grr]
    grow = [gb, 1, gt]
    blocks = {}
    for i in range(3):
        for j in range(3):
            if (i, j) == (1, 1):
                continue
            blocks[(i, j)] = B.hex([P[(i, j)], P[(i + 1, j)], P[(i + 1, j + 1)], P[(i, j + 1)]], ncol[i], nrow[j],
                                   zone, (gcol[i], grow[j]))
    return og, blocks


CYL_D, CYL_H = 0.1, 0.01        # cylinder diameter and 2D mesh thickness of the channel-cylinder starters
CYL_DX = 0.1 * (4 ** (1 / 19) - 1) / (4 ** (20 / 19) - 1)   # first O-grid cell height (20 cells, grading 4 over 0.1 m)


def _channel_cylinder(case, note):
    """Channel (-0.6..1.6 × -0.6..0.6) with a D = 0.1 m cylinder at the origin: O-grid + 8 outer blocks.
    Patches cylinder (wall), inlet, outlet, top, bottom, frontAndBack (empty). Returns the Blocks2D."""
    R, a = CYL_D / 2, 0.15
    B = Blocks2D(0.0, CYL_H)
    og, outer = _cylinder_box(B, R, a, (-0.6, 1.6), (-0.6, 0.6), nc=16, nr=20, gr=4.0, nxl=12, nxr=40, nyb=12, nyt=12)
    for name, t in (("cylinder", "wall"), ("inlet", "patch"), ("outlet", "patch"), ("top", "patch"), ("bottom", "patch"),
                    ("frontAndBack", "empty")):
        B.patch(name, t)
    for b in og:
        B.face("cylinder", b, "x0")
    for j in range(3):
        B.face("inlet", outer[(0, j)], "x0")
        B.face("outlet", outer[(2, j)], "x1")
    for i in range(3):
        B.face("bottom", outer[(i, 0)], "y0")
        B.face("top", outer[(i, 2)], "y1")
    for b in og + list(outer.values()):
        B.face("frontAndBack", b, "z0")
        B.face("frontAndBack", b, "z1")
    write(case, "system/blockMeshDict", "blockMeshDict", B.text(note))
    return B


def _cyl_numerics(case, n_outer=1, laplacian=True):
    """fvSchemes / fvSolution of the channel-cylinder starters (laminar pimpleFoam on a moving mesh)."""
    write(case, "system/fvSchemes", "fvSchemes", block_text({
        "ddtSchemes": {"default": "Euler"},
        "gradSchemes": {"default": "Gauss linear"},
        "divSchemes": {"default": "none", "div(phi,U)": "Gauss linearUpwind grad(U)",
                       "div((nuEff*dev2(T(grad(U)))))": "Gauss linear", "div(div(phi,U))": "Gauss linear"},
        "laplacianSchemes": {"default": "Gauss linear corrected"},
        "interpolationSchemes": {"default": "linear"},
        "snGradSchemes": {"default": "corrected"},
    }, ""))
    solvers = {}
    if laplacian:
        solvers["cellDisplacement"] = {"solver": "PCG", "preconditioner": "DIC", "tolerance": "1e-06", "relTol": "0",
                                       "maxIter": "200"}
        solvers["cellDisplacementFinal"] = {"$cellDisplacement": ""}
    solvers.update({
        "pcorr": {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": "0.01", "relTol": "0"},
        "pcorrFinal": {"$pcorr": "", "relTol": "0"},
        "p": {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": "1e-06", "relTol": "0.01"},
        "pFinal": {"$p": "", "relTol": "0"},
        "U": {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-06", "relTol": "0.1"},
        "UFinal": {"$U": "", "relTol": "0"},
    })
    write(case, "system/fvSolution", "fvSolution", block_text({
        "solvers": solvers,
        "PIMPLE": {"correctPhi": "yes", "moveMeshOuterCorrectors": "no", "nOuterCorrectors": str(n_outer),
                   "nCorrectors": "2", "nNonOrthogonalCorrectors": "1"},
    }, ""))


def _cyl_flow(case, U, nu):
    """Laminar transport + U/p of the channel-cylinder starters (uniform inflow U, slip side walls)."""
    laminar_props(case, nu)
    far = [("inlet", {"type": "fixedValue", "value": f"uniform ({_n(U)} 0 0)"}),
           ("outlet", {"type": "inletOutlet", "inletValue": "uniform (0 0 0)", "value": f"uniform ({_n(U)} 0 0)"}),
           ("top", {"type": "slip"}), ("bottom", {"type": "slip"})]
    field(case, "U", "volVectorField", "[0 1 -1 0 0 0 0]", f"uniform ({_n(U)} 0 0)",
          [("cylinder", {"type": "movingWallVelocity", "value": "uniform (0 0 0)"})] + far +
          [("frontAndBack", {"type": "empty"})])
    field(case, "p", "volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0", [
        ("cylinder", {"type": "zeroGradient"}), ("inlet", {"type": "zeroGradient"}),
        ("outlet", {"type": "fixedValue", "value": "uniform 0"}), ("top", {"type": "zeroGradient"}),
        ("bottom", {"type": "zeroGradient"}), ("frontAndBack", {"type": "empty"})])


def build_osc_cylinder(case, p):
    U = num(p, "U", 0, 50, "Giriş hızı")
    nu = num(p, "nu", 1e-8, 10, "Kinematik viskozite")
    A = num(p, "amp", 0, 0.08, "Genlik")
    f = num(p, "freq", 0, 100, "Frekans")
    end = num(p, "endTime", 0.001, 1000, "Bitiş zamanı")
    D = CYL_D
    B = _channel_cylinder(case, "myFoam: kanalda silindir (O-grid); silindir yamasının noktaları salınır, mesh şekil değiştirir")
    omega = 2 * math.pi * f
    vmax = max(U + A * omega, 1e-6)
    dx = CYL_DX
    dt0 = min(0.2 * dx / vmax, end / 50)
    nw = 40 if f <= 0 else max(1, min(400, round(end * f * 10)))
    wi = write_intervals(end, nw)
    write(case, "system/controlDict", "controlDict", control_dict("pimpleFoam", end, dt0, wi, max_co=0.7))
    _cyl_numerics(case, n_outer=1, laplacian=True)
    write(case, "constant/dynamicMeshDict", "dynamicMeshDict", "\n".join([
        "dynamicFvMesh   dynamicMotionSolverFvMesh;", "",
        "motionSolverLibs (fvMotionSolvers);", "",
        "motionSolver    displacementLaplacian;", "",
        "// mesh stiffer near the cylinder: cells there move with it, the far field absorbs the deformation",
        "diffusivity     quadratic inverseDistance 1(cylinder);",
    ]))
    _cyl_flow(case, U, nu)
    zero = {"type": "fixedValue", "value": "uniform (0 0 0)"}
    field(case, "pointDisplacement", "pointVectorField", "[0 1 0 0 0 0 0]", "uniform (0 0 0)", [
        ("cylinder", {"type": "oscillatingDisplacement", "amplitude": f"(0 {_n(A)} 0)", "omega": _n(round(omega, 6)),
                      "value": "uniform (0 0 0)"}),
        ("inlet", zero), ("outlet", zero), ("top", zero), ("bottom", zero), ("frontAndBack", {"type": "empty"})])
    re = U * D / nu
    st = f" Serbest silindirin girdap kopma frekansı (St ≈ 0.2) yaklaşık {0.2 * U / D:.3g} Hz." if U > 0 else ""
    notes = (f"Kanal akışında silindir (D = {_n(D)} m) akışa dik yönde salınır: y = {_n(A)}·sin(2π·{_n(f)}·t) m. "
             f"Silindir yamasının noktaları pointDisplacement'taki oscillatingDisplacement ile hareket eder, iç noktalar "
             f"displacementLaplacian ile çözülür (mesh şekil değiştirir, topoloji aynı kalır). Re = {re:.3g}.{st} "
             f"Mesh {B.ncells()} hücre, laminer pimpleFoam, bitiş {_n(end)} s. Genlik, silindir ile O-grid sınırı "
             f"arasındaki 0.1 m'lik halkanın yarısını geçmemeli; daha büyük hareket için bindirmeli (overset) "
             f"başlangıç vakasını kullanın.")
    return {"steps": [{"app": "blockMesh"}, {"app": "checkMesh", "allowFail": True}, {"app": "pimpleFoam"}],
            "notes": notes}


# ---------------------------------------------------------------------------
# d) 6-DoF: spring-mounted cylinder, free to move across the flow (vortex-induced vibration)
# ---------------------------------------------------------------------------

def _fo_lines(name, entries):
    out = [f"    {name}", "    {"]
    out += [f"        {k:<15} {v};" for k, v in entries]
    return out + ["    }"]


def build_viv_cylinder(case, p):
    U = num(p, "U", 0.001, 20, "Giriş hızı")
    nu = num(p, "nu", 1e-8, 10, "Kinematik viskozite")
    mstar = num(p, "mstar", 0.5, 1000, "Kütle oranı")
    ur = num(p, "Ur", 0.5, 100, "İndirgenmiş hız")
    zeta = num(p, "zeta", 0, 2, "Sönüm oranı")
    end = num(p, "endTime", 0.001, 1000, "Bitiş zamanı")
    D, h = CYL_D, CYL_H
    R, zc = D / 2, h / 2
    B = _channel_cylinder(case, "myFoam: kanalda yaylı silindir (O-grid); silindir akış kuvvetleriyle y yönünde "
                                "serbestçe hareket eder, mesh çevresinde şekil değiştirir")
    fn = U / (ur * D)                                  # natural frequency from the reduced velocity
    wn = 2 * math.pi * fn
    m = mstar * (math.pi * D * D / 4) * h              # kinematic: rho = rhoInf = 1, so m* = m / (rho V)
    k = m * wn * wn
    c = 2 * zeta * m * wn
    v0 = 0.05 * U                                      # small kick across the flow: breaks the symmetry early
    fs = 0.2 * U / D
    nw = max(10, min(200, round(end * max(fn, fs) * 4)))
    wi = write_intervals(end, nw)
    dt0 = min(0.2 * CYL_DX / (1.5 * U), end / 50)
    fos = _fo_lines("myFoamBody", [("type", "sixDoFRigidBodyState"), ("libs", "(sixDoFRigidBodyState)"),
                                   ("angleFormat", "degrees")]) + [""] + \
        _fo_lines("myFoamForceCoeffs", [
            ("type", "forceCoeffs"), ("libs", "(forces)"), ("writeControl", "timeStep"), ("writeInterval", "1"),
            ("patches", "(cylinder)"), ("rho", "rhoInf"), ("rhoInf", "1"), ("CofR", f"(0 0 {_n(zc)})"),
            ("liftDir", "(0 1 0)"), ("dragDir", "(1 0 0)"), ("pitchAxis", "(0 0 1)"), ("magUInf", _n(U)),
            ("lRef", _n(D)), ("Aref", _n(D * h))])
    write(case, "system/controlDict", "controlDict",
          control_dict("pimpleFoam", end, dt0, wi, max_co=0.7, fos="\n".join(fos)))
    _cyl_numerics(case, n_outer=1, laplacian=False)
    g = lambda x: f"{x:.8g}"                           # noqa: E731
    write(case, "constant/dynamicMeshDict", "dynamicMeshDict", "\n".join([
        "dynamicFvMesh   dynamicMotionSolverFvMesh;", "",
        "motionSolverLibs (sixDoFRigidBodyMotion);", "",
        "motionSolver    sixDoFRigidBodyMotion;", "",
        "// cylinder points move rigidly up to innerDistance, the motion fades out linearly until outerDistance",
        "patches         (cylinder);",
        "innerDistance   0.03;",
        "outerDistance   0.45;", "",
        f"// m* = {_n(mstar)}, U_r = U/(f_n D) = {_n(ur)}, f_n = {fn:.4g} Hz, zeta = {_n(zeta)}",
        f"mass            {g(m)};",
        f"centreOfMass    (0 0 {_n(zc)});",
        f"momentOfInertia ({g(m * (3 * R * R + h * h) / 12)} {g(m * (3 * R * R + h * h) / 12)} {g(m * R * R / 2)});",
        f"velocity        (0 {g(v0)} 0);",
        "g               (0 0 0);",
        "rho             rhoInf;",
        "rhoInf          1;",
        "report          on;", "",
        "solver", "{", "    type            Newmark;", "}", "",
        "constraints", "{",
        "    crossFlow", "    {",
        "        sixDoFRigidBodyMotionConstraint line;",
        f"        centreOfRotation (0 0 {_n(zc)});",
        "        direction       (0 1 0);",
        "    }", "",
        "    noRotation", "    {",
        "        sixDoFRigidBodyMotionConstraint orientation;",
        "    }",
        "}", "",
        "restraints", "{",
        "    spring", "    {",
        "        sixDoFRigidBodyMotionRestraint linearSpring;",
        f"        anchor          (0 0 {_n(zc)});",
        f"        refAttachmentPt (0 0 {_n(zc)});",
        f"        stiffness       {g(k)};",
        f"        damping         {g(c)};",
        "        restLength      0;",
        "    }",
        "}",
    ]))
    _cyl_flow(case, U, nu)
    zero = {"type": "fixedValue", "value": "uniform (0 0 0)"}
    field(case, "pointDisplacement", "pointVectorField", "[0 1 0 0 0 0 0]", "uniform (0 0 0)", [
        ("cylinder", {"type": "calculated", "value": "uniform (0 0 0)"}),
        ("inlet", zero), ("outlet", zero), ("top", zero), ("bottom", zero), ("frontAndBack", {"type": "empty"})])
    re = U * D / nu
    notes = (f"Kanal akışında yaya bağlı silindir (D = {_n(D)} m) yalnızca akışa dik (y) yönde serbest; hareketi "
             f"akış kuvvetlerinden 6 serbestlik dereceli katı cisim denklemiyle (sixDoFRigidBodyMotion) hesaplanır, "
             f"dönme ve x yönü kısıtlıdır. Re = {re:.3g}, kütle oranı m* = {_n(mstar)}, indirgenmiş hız "
             f"U_r = {_n(ur)} → doğal frekans f_n = {fn:.3g} Hz (yay katılığı {k:.3g} N/m; ρ = 1 kg/m³ ve "
             f"{_n(h)} m kalınlığındaki 2B dilim için); "
             f"girdap kopma frekansı (St ≈ 0.2) yaklaşık {fs:.3g} Hz. İkisi yakınsa (U_r ≈ 5–7) kilitlenme ve büyük "
             f"genlik beklenir. Başlangıçta küçük bir itki ({v0:.3g} m/s) simetriyi bozar. Konum ve hız "
             f"postProcessing/myFoamBody, Cd/Cl postProcessing/myFoamForceCoeffs içine yazılır (Grafikler paneli). "
             f"Mesh {B.ncells()} hücre, laminer pimpleFoam, bitiş {_n(end)} s.")
    return {"steps": [{"app": "blockMesh"}, {"app": "checkMesh", "allowFail": True}, {"app": "pimpleFoam"}],
            "notes": notes}


# ---------------------------------------------------------------------------
# c) overset: a cylinder mesh moving through a background mesh
# ---------------------------------------------------------------------------

def build_overset(case, p):
    U = num(p, "U", 0, 20, "Giriş hızı")
    nu = num(p, "nu", 1e-8, 10, "Kinematik viskozite")
    A = num(p, "amp", 0, 0.3, "Genlik")
    f = num(p, "freq", 0, 50, "Frekans")
    end = num(p, "endTime", 0.001, 1000, "Bitiş zamanı")
    D, R, Ro = 0.1, 0.05, 0.12
    h = 0.01
    dxb = 0.0125
    # background: a 3x3 block grid, uniform cells (about the size of the outer cells of the body mesh) in the band the
    # body sweeps through, graded towards inlet / outlet / top / bottom
    yb = A + Ro + 0.06
    X = [-0.6, -0.22, 0.5, 1.4]
    Y = [-max(0.5, yb + 0.25), -yb, yb, max(0.5, yb + 0.25)]
    g = 4.0
    ncol = [_graded_count(X[1] - X[0], dxb, g), max(1, round((X[2] - X[1]) / dxb)), _graded_count(X[3] - X[2], dxb, g)]
    nrow = [_graded_count(Y[1] - Y[0], dxb, g), max(1, round((Y[2] - Y[1]) / dxb)), _graded_count(Y[3] - Y[2], dxb, g)]
    gcol, grow = [1 / g, 1, g], [1 / g, 1, g]
    B = Blocks2D(0.0, h)
    P = {(i, j): B.point(X[i], Y[j]) for i in range(4) for j in range(4)}
    bg = {}
    for i in range(3):
        for j in range(3):
            bg[(i, j)] = B.hex([P[(i, j)], P[(i + 1, j)], P[(i + 1, j + 1)], P[(i, j + 1)]], ncol[i], nrow[j],
                               "background", (gcol[i], grow[j]))
    # body mesh: O-grid ring between the cylinder and a circle of radius Ro (its outer boundary is the overset patch)
    og, inner, outer = _ogrid(B, R, Ro, nc=16, nr=12, gr=2.5, zone="movingZone", outer_circle=True)
    for name, t in (("cylinder", "wall"), ("overset", "overset"), ("inlet", "patch"), ("outlet", "patch"),
                    ("top", "patch"), ("bottom", "patch"), ("frontAndBack", "empty")):
        B.patch(name, t)
    for b in og:
        B.face("cylinder", b, "x0")
        B.face("overset", b, "x1")
    for j in range(3):
        B.face("inlet", bg[(0, j)], "x0")
        B.face("outlet", bg[(2, j)], "x1")
    for i in range(3):
        B.face("bottom", bg[(i, 0)], "y0")
        B.face("top", bg[(i, 2)], "y1")
    for b in list(bg.values()) + og:
        B.face("frontAndBack", b, "z0")
        B.face("frontAndBack", b, "z1")
    write(case, "system/blockMeshDict", "blockMeshDict",
          B.text("myFoam: bindirmeli (overset) mesh — arka plan kanal + silindir halkası (movingZone)"))
    write(case, "system/setFieldsDict", "setFieldsDict", "\n".join([
        "defaultFieldValues", "(", "    volScalarFieldValue zoneID 0", ");", "",
        "regions", "(",
        "    zoneToCell", "    {", "        zone    movingZone;", "        fieldValues", "        (",
        "            volScalarFieldValue zoneID 1", "        );", "    }", ");"]))
    omega = 2 * math.pi * f
    vmax = max(U + A * omega, 1e-6)
    dr = (Ro - R) * (2.5 ** (1 / 11) - 1) / (2.5 ** (12 / 11) - 1)
    dt0 = min(0.2 * dr / vmax, end / 50)
    nw = 40 if f <= 0 else max(1, min(400, round(end * f * 10)))
    wi = write_intervals(end, nw)
    write(case, "system/controlDict", "controlDict",
          control_dict("overPimpleDyMFoam", end, dt0, wi, max_co=0.8, libs=["overset", "fvMotionSolvers"]))
    write(case, "system/fvSchemes", "fvSchemes", block_text({
        "ddtSchemes": {"default": "Euler"},
        "gradSchemes": {"default": "Gauss linear"},
        "divSchemes": {"default": "none", "div(phi,U)": "Gauss limitedLinearV 1",
                       "div((nuEff*dev2(T(grad(U)))))": "Gauss linear", "div(div(phi,U))": "Gauss linear"},
        "laplacianSchemes": {"default": "Gauss linear corrected"},
        "interpolationSchemes": {"default": "linear"},
        "snGradSchemes": {"default": "corrected"},
        "oversetInterpolation": {"method": "inverseDistance"},
        "fluxRequired": {"default": "no", "pcorr": "", "p": ""},
    }, ""))
    write(case, "system/fvSolution", "fvSolution", block_text({
        "solvers": {
            "p": {"solver": "PBiCGStab", "preconditioner": "DILU", "tolerance": "1e-06", "relTol": "0.01"},
            "pFinal": {"$p": "", "relTol": "0"},
            "pcorr": {"solver": "PBiCGStab", "preconditioner": "DILU", "tolerance": "1e-06", "relTol": "0"},
            "pcorrFinal": {"$pcorr": "", "relTol": "0"},
            "U": {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": "1e-06", "relTol": "0"},
            "UFinal": {"$U": "", "relTol": "0"},
        },
        "PIMPLE": {"momentumPredictor": "false", "nOuterCorrectors": "1", "nCorrectors": "2",
                   "nNonOrthogonalCorrectors": "0", "oversetAdjustPhi": "true"},
    }, ""))
    if A > 0 and f > 0:
        spec = {"function": "oscillatingLinearMotion", "amplitude": f"(0 {_n(A)} 0)", "freq": f}
    else:
        spec = {"function": "linearMotion", "velocity": "(0 0 0)"}
    _write_raw(case, "constant/dynamicMeshDict", MS.build_text(case, dict(spec, mode="overset", zone="movingZone"),
                                                               state={"entries": []}))
    laminar_props(case, nu)
    ov = ("overset", {"type": "overset"})
    fb = ("frontAndBack", {"type": "empty"})
    field(case, "U", "volVectorField", "[0 1 -1 0 0 0 0]", f"uniform ({_n(U)} 0 0)", [
        ov, ("cylinder", {"type": "movingWallVelocity", "value": "uniform (0 0 0)"}),
        ("inlet", {"type": "fixedValue", "value": f"uniform ({_n(U)} 0 0)"}),
        ("outlet", {"type": "inletOutlet", "inletValue": "uniform (0 0 0)", "value": f"uniform ({_n(U)} 0 0)"}),
        ("top", {"type": "slip"}), ("bottom", {"type": "slip"}), fb])
    field(case, "p", "volScalarField", "[0 2 -2 0 0 0 0]", "uniform 0", [
        ov, ("cylinder", {"type": "zeroGradient"}), ("inlet", {"type": "zeroGradient"}),
        ("outlet", {"type": "fixedValue", "value": "uniform 0"}), ("top", {"type": "zeroGradient"}),
        ("bottom", {"type": "zeroGradient"}), fb])
    zg = {"type": "zeroGradient"}
    field(case, "zoneID", "volScalarField", "[0 0 0 0 0 0 0]", "uniform 0", [
        ov, ("cylinder", zg), ("inlet", zg), ("outlet", zg), ("top", zg), ("bottom", zg), fb])
    re = max(U, A * omega) * D / nu
    notes = (f"Bindirmeli (overset/chimera) mesh: silindiri saran halka mesh'i ('movingZone', zoneID = 1) arka plan "
             f"kanal mesh'inin (zoneID = 0) üzerinde katı cisim olarak hareket eder: y = {_n(A)}·sin(2π·{_n(f)}·t) m. "
             f"Halka mesh'i deforme olmaz; iki mesh arasındaki değerler her adımda inverseDistance ile aktarılır, "
             f"silindirin altında kalan arka plan hücreleri delik (hole) olur. Giriş hızı {_n(U)} m/s, Re ≈ {re:.3g}. "
             f"Mesh {B.ncells()} hücre, laminer overPimpleDyMFoam, bitiş {_n(end)} s. Adımlar: blockMesh → setFields "
             f"(zoneID) → çözücü. Sonuçlar'da 'cellTypes' alanı hesaplanan (0), aktarılan (1) ve delik (2) hücreleri "
             f"gösterir.")
    return {"steps": [{"app": "blockMesh"}, {"app": "checkMesh", "allowFail": True}, {"app": "setFields"},
                      {"app": "overPimpleDyMFoam"}],
            "notes": notes}


# ---------------------------------------------------------------------------
# registration
# ---------------------------------------------------------------------------

def register_all():
    ST.register(
        "motion_mixerAMI", "Karıştırıcı — kayan mesh (AMI)", "pimpleFoam", CAT,
        "2B karıştırma tankı: kanatlı rotor bölgesi katı cisim olarak döner, tankla arasındaki dairesel cyclicAMI "
        "arayüzünde kayar. Dönen makineler (pompa, fan, karıştırıcı) için temel kurgu.",
        [dict(key="rpm", label="Devir hızı", default=60, unit="dev/dk"),
         dict(key="blades", label="Kanat sayısı", default=4, help="2 … 12"),
         dict(key="baffles", label="Tank perdesi sayısı", default=4, kind="select",
              options=[[0, "yok"], [2, "2"], [4, "4"], [6, "6"], [8, "8"]]),
         dict(key="nu", label="Kinematik viskozite ν", default=1e-05, unit="m²/s", help="Su ≈ 1e-06, hava ≈ 1.5e-05"),
         dict(key="revs", label="Benzetim süresi", default=2, unit="tur", help="Rotorun döneceği tur sayısı")],
        build_mixer, order=10, motion="solidBody", icon="refresh")
    ST.register(
        "motion_oscCylinder", "Salınan silindir — mesh deformasyonu", "pimpleFoam", CAT,
        "Kanal akışında akışa dik salınan silindir. Silindir yüzeyinin hareketi verilir, iç mesh noktaları "
        "displacementLaplacian ile yeniden dağıtılır (yapı–akış etkileşimi ve kilitlenme için temel kurgu).",
        [dict(key="U", label="Giriş hızı", default=1, unit="m/s"),
         dict(key="nu", label="Kinematik viskozite ν", default=0.001, unit="m²/s", help="D = 0.1 m; Re = U·D/ν"),
         dict(key="amp", label="Salınım genliği", default=0.02, unit="m", help="En çok 0.08 m (silindir yarıçapı 0.05 m)"),
         dict(key="freq", label="Salınım frekansı", default=1.5, unit="Hz"),
         dict(key="endTime", label="Bitiş zamanı", default=2, unit="s")],
        build_osc_cylinder, order=20, motion="displacementLaplacian", icon="cylinder")
    ST.register(
        "motion_oversetCylinder", "Bindirmeli mesh (overset) — hareketli silindir", "overPimpleDyMFoam", CAT,
        "Silindiri saran ayrı bir mesh, arka plan kanal mesh'inin üzerinde katı cisim olarak hareket eder; "
        "mesh bozulmadan büyük genlikli hareket mümkündür (overPimpleDyMFoam).",
        [dict(key="U", label="Giriş hızı", default=0.5, unit="m/s"),
         dict(key="nu", label="Kinematik viskozite ν", default=0.0005, unit="m²/s", help="D = 0.1 m"),
         dict(key="amp", label="Salınım genliği", default=0.15, unit="m", help="Arka plan yarı yüksekliği 0.5 m; en çok 0.3 m"),
         dict(key="freq", label="Salınım frekansı", default=0.5, unit="Hz"),
         dict(key="endTime", label="Bitiş zamanı", default=2, unit="s")],
        build_overset, order=30, motion="overset", icon="layers")
    ST.register(
        "motion_vivCylinder", "Yaylı silindir — akış kaynaklı titreşim (6-DoF)", "pimpleFoam", CAT,
        "Yaya bağlı silindir akışa dik yönde serbestçe titreşir; hareket akış kuvvetlerinden 6 serbestlik dereceli "
        "katı cisim çözücüsüyle (sixDoFRigidBodyMotion) hesaplanır, mesh cismin çevresinde deforme olur.",
        [dict(key="U", label="Giriş hızı", default=1, unit="m/s"),
         dict(key="nu", label="Kinematik viskozite ν", default=0.001, unit="m²/s", help="D = 0.1 m; Re = U·D/ν"),
         dict(key="mstar", label="Kütle oranı m*", default=5, help="m* = m / (ρ·π·D²/4) — cisim kütlesinin yer değiştirdiği akışkan kütlesine oranı; 0.5 … 1000"),
         dict(key="Ur", label="İndirgenmiş hız U_r", default=5, help="U_r = U / (f_n·D); f_n yayın doğal frekansı. Kilitlenme U_r ≈ 5–7"),
         dict(key="zeta", label="Sönüm oranı ζ", default=0, help="0 = sönümsüz; 0 … 2"),
         dict(key="endTime", label="Bitiş zamanı", default=10, unit="s")],
        build_viv_cylinder, order=40, motion="sixDoF", icon="target")
