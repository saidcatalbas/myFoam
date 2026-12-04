"""Reference data of the validation library (server/validation.py).

Every table names its source. Only values that are copied from the cited tables or that follow from closed-form
solutions are stored here; where a quantity has no single accepted value (e.g. the mean drag of the 2-D cylinder at
Re = 100) the band is stated together with its origin.
"""
from __future__ import annotations

import math

# ---------------------------------------------------------------------------------------------------------------
# 1. Lid-driven cavity
#    U. Ghia, K. N. Ghia, C. T. Shin, "High-Re solutions for incompressible flow using the Navier-Stokes equations
#    and a multigrid method", J. Comput. Phys. 48 (1982) 387-411.
#    Table I : u-velocity along the vertical line through the geometric centre (x = 0.5), 129 x 129 grid.
#    Table II: v-velocity along the horizontal line through the geometric centre (y = 0.5).
#    Unit square, lid velocity 1 (all values are u/U_lid, v/U_lid; coordinates y/L, x/L).
# ---------------------------------------------------------------------------------------------------------------
GHIA_CITATION = ("U. Ghia, K. N. Ghia, C. T. Shin (1982), \"High-Re solutions for incompressible flow using the "
                 "Navier-Stokes equations and a multigrid method\", J. Comput. Phys. 48:387–411, Tablo I ve II.")

GHIA_Y = [1.0000, 0.9766, 0.9688, 0.9609, 0.9531, 0.8516, 0.7344, 0.6172, 0.5000, 0.4531, 0.2813, 0.1719,
          0.1016, 0.0703, 0.0625, 0.0547, 0.0000]
GHIA_U = {
    100: [1.00000, 0.84123, 0.78871, 0.73722, 0.68717, 0.23151, 0.00332, -0.13641, -0.20581, -0.21090, -0.15662,
          -0.10150, -0.06434, -0.04775, -0.04192, -0.03717, 0.00000],
    1000: [1.00000, 0.65928, 0.57492, 0.51117, 0.46604, 0.33304, 0.18719, 0.05702, -0.06080, -0.10648, -0.27805,
           -0.38289, -0.29730, -0.22220, -0.20196, -0.18109, 0.00000],
}
GHIA_X = [1.0000, 0.9688, 0.9609, 0.9531, 0.9453, 0.9063, 0.8594, 0.8047, 0.5000, 0.2344, 0.2266, 0.1563,
          0.0938, 0.0781, 0.0703, 0.0625, 0.0000]
GHIA_V = {
    100: [0.00000, -0.05906, -0.07391, -0.08864, -0.10313, -0.16914, -0.22445, -0.24533, 0.05454, 0.17527, 0.17507,
          0.16077, 0.12317, 0.10890, 0.10091, 0.09233, 0.00000],
    1000: [0.00000, -0.21388, -0.27669, -0.33714, -0.39188, -0.51550, -0.42665, -0.31966, 0.02526, 0.32235, 0.33075,
           0.37095, 0.32627, 0.30353, 0.29012, 0.27485, 0.00000],
}

# ---------------------------------------------------------------------------------------------------------------
# 2. Plane Poiseuille flow (closed form). Fully developed laminar flow between parallel plates of gap H:
#       u(y) = 6 U_mean (y/H)(1 - y/H),  u_max = 1.5 U_mean,  dp/dx = -12 mu U_mean / H^2
#    (e.g. F. M. White, Viscous Fluid Flow, 3rd ed., McGraw-Hill 2006, sec. 3-3).
# ---------------------------------------------------------------------------------------------------------------
POISEUILLE_CITATION = ("Analitik çözüm (düzlem Poiseuille akışı): u(y) = 6·U·(y/H)·(1−y/H), dp/dx = −12·μ·U/H²; "
                       "ör. F. M. White, Viscous Fluid Flow, 3. baskı, McGraw-Hill (2006), bölüm 3-3.")


def poiseuille_u(eta, u_mean=1.0):
    return 6.0 * u_mean * eta * (1.0 - eta)


def poiseuille_dpdx(nu, u_mean, h):
    """Kinematic pressure gradient (p/rho) of fully developed plane Poiseuille flow."""
    return -12.0 * nu * u_mean / (h * h)


# ---------------------------------------------------------------------------------------------------------------
# 3. Laminar flat plate: Blasius similarity solution f''' + 1/2 f f'' = 0, f(0) = f'(0) = 0, f'(inf) = 1,
#    eta = y sqrt(U / (nu x)), u/U = f'(eta). Solved here by shooting (f''(0) = 0.332057, Howarth 1938).
#    Local skin friction Cf = 2 f''(0) / sqrt(Re_x) = 0.664 / sqrt(Re_x).
# ---------------------------------------------------------------------------------------------------------------
BLASIUS_CITATION = ("H. Blasius (1908), \"Grenzschichten in Flüssigkeiten mit kleiner Reibung\", Z. Math. Phys. "
                    "56:1–37. Benzerlik çözümü burada atış yöntemiyle hesaplanır: f″(0) = 0.332057, "
                    "Cf = 0.664/√Re_x (L. Howarth 1938, Proc. R. Soc. Lond. A 164:547–579).")
BLASIUS_FPP0 = 0.332057

_blasius_cache = {}


def _blasius_rhs(f, fp, fpp):
    return fp, fpp, -0.5 * f * fpp


def _blasius_integrate(fpp0, eta_max=10.0, h=0.005, keep=False):
    f, fp, fpp = 0.0, 0.0, fpp0
    n = int(round(eta_max / h))
    out = [(0.0, f, fp, fpp)] if keep else None
    for i in range(n):
        k1 = _blasius_rhs(f, fp, fpp)
        k2 = _blasius_rhs(f + 0.5 * h * k1[0], fp + 0.5 * h * k1[1], fpp + 0.5 * h * k1[2])
        k3 = _blasius_rhs(f + 0.5 * h * k2[0], fp + 0.5 * h * k2[1], fpp + 0.5 * h * k2[2])
        k4 = _blasius_rhs(f + h * k3[0], fp + h * k3[1], fpp + h * k3[2])
        f += h / 6.0 * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0])
        fp += h / 6.0 * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1])
        fpp += h / 6.0 * (k1[2] + 2 * k2[2] + 2 * k3[2] + k4[2])
        if keep:
            out.append(((i + 1) * h, f, fp, fpp))
    return (fp, out) if keep else fp


def blasius(eta_max=10.0, h=0.005):
    """Blasius profile by shooting: returns {"fpp0", "eta": [...], "fp": [...], "f": [...], "eta99"}."""
    key = (eta_max, h)
    if key in _blasius_cache:
        return _blasius_cache[key]
    lo, hi = 0.2, 0.5            # f'(eta_max) - 1 changes sign in this bracket
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _blasius_integrate(mid, eta_max, h) > 1.0:
            hi = mid
        else:
            lo = mid
    fpp0 = 0.5 * (lo + hi)
    _, rows = _blasius_integrate(fpp0, eta_max, h, keep=True)
    eta = [r[0] for r in rows]
    fp = [r[2] for r in rows]
    eta99 = next((e for e, v in zip(eta, fp) if v >= 0.99), None)
    res = {"fpp0": fpp0, "eta": eta, "fp": fp, "f": [r[1] for r in rows], "eta99": eta99}
    _blasius_cache[key] = res
    return res


def blasius_cf(re_x):
    return 2.0 * BLASIUS_FPP0 / math.sqrt(re_x)


# ---------------------------------------------------------------------------------------------------------------
# 4. Circular cylinder, Re = 100 (2-D, laminar periodic shedding)
#    Strouhal number: C. H. K. Williamson, "Vortex dynamics in the cylinder wake", Annu. Rev. Fluid Mech. 28 (1996)
#    477-539; parallel-shedding fit of C. H. K. Williamson, Phys. Fluids 31 (1988) 2742:
#       St = -3.3265/Re + 0.1816 + 1.6e-4 Re   ->  St(100) = 0.164
#    Mean drag: no single experimental value for strictly 2-D flow; 2-D simulations give 1.32-1.35, e.g.
#    J. Park, K. Kwon, H. Choi, KSME Int. J. 12(6) (1998) 1200-1205: C_D = 1.33, St = 0.165 at Re = 100.
# ---------------------------------------------------------------------------------------------------------------
CYL_ST_CITATION = ("C. H. K. Williamson (1996), \"Vortex dynamics in the cylinder wake\", Annu. Rev. Fluid Mech. "
                   "28:477–539; paralel çözülme eğrisi St = −3.3265/Re + 0.1816 + 1.6·10⁻⁴·Re (Williamson 1988, "
                   "Phys. Fluids 31:2742) → Re = 100 için St ≈ 0.164; deney aralığı 0.164–0.166.")
CYL_CD_CITATION = ("Ortalama sürükleme için tek bir deney değeri yok; 2B sayısal çözümler 1.32–1.35 verir, ör. "
                   "J. Park, K. Kwon, H. Choi (1998), KSME Int. J. 12(6):1200–1205: C_D = 1.33 (Re = 100).")
CYL_ST_REF = 0.165
CYL_ST_BAND = (0.164, 0.166)
CYL_CD_REF = 1.33
CYL_CD_BAND = (1.32, 1.35)


def williamson_st(re):
    return -3.3265 / re + 0.1816 + 1.6e-4 * re


# ---------------------------------------------------------------------------------------------------------------
# 5. Backward-facing step (turbulent)
#    D. M. Driver, H. L. Seegmiller, "Features of a reattaching turbulent shear layer in divergent channel flow",
#    AIAA J. 23(2) (1985) 163-171. Straight upper wall (0 deg): expansion ratio 9/8, Re_h = 36000 (step height h,
#    reference velocity 44.2 m/s), reattachment x_r/h = 6.26 +- 0.10.
# ---------------------------------------------------------------------------------------------------------------
BFS_CITATION = ("D. M. Driver, H. L. Seegmiller (1985), \"Features of a reattaching turbulent shear layer in "
                "divergent channel flow\", AIAA J. 23(2):163–171: düz üst duvar, genişleme oranı 1.125, "
                "Re_h = 36 000, yeniden tutunma x_r/h = 6.26 ± 0.10.")
BFS_XR = 6.26
BFS_XR_UNC = 0.10
BFS_RE_H = 36000.0

# ---------------------------------------------------------------------------------------------------------------
# 6. Steady 1-D conduction through a two-layer (composite) wall (closed form, Fourier's law, series resistances):
#       q = (T1 - T2) / (L_A/k_A + L_B/k_B),  T_i = T1 - q L_A / k_A,  linear T in each layer
#    (e.g. F. P. Incropera, D. P. DeWitt, Fundamentals of Heat and Mass Transfer, sec. 3.1).
# ---------------------------------------------------------------------------------------------------------------
WALL_CITATION = ("Analitik çözüm (seri ısıl dirençler, Fourier yasası): q = (T₁ − T₂)/(L_A/k_A + L_B/k_B), "
                 "T_ara = T₁ − q·L_A/k_A; ör. F. P. Incropera, D. P. DeWitt, Fundamentals of Heat and Mass "
                 "Transfer, bölüm 3.1.")


def composite_wall(t1, t2, la, ka, lb, kb):
    q = (t1 - t2) / (la / ka + lb / kb)
    ti = t1 - q * la / ka
    return q, ti


def composite_wall_T(x, t1, t2, la, ka, lb, kb):
    """Analytic temperature at x (0 <= x <= la + lb), layer A first."""
    q, ti = composite_wall(t1, t2, la, ka, lb, kb)
    if x <= la:
        return t1 - q * x / ka
    return ti - q * (x - la) / kb
