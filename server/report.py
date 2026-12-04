"""One-click case report: collects case information, mesh statistics, boundary conditions, physical properties,
numerics, convergence and results into a list of document blocks and writes them as a self-contained HTML file
(base64 images / inline SVG, printable to PDF) or as a DOCX written with the standard library only
(zipfile + WordprocessingML: headings, paragraphs, tables, images with relationships and content types).

The report text follows the UI language: Turkish (default) or English — both string sets live here, because the
browser-side translator cannot translate files.

Blocks (plain dicts):  {"t": "h1"|"h2"|"h3", "text"} · {"t": "p", "text", "style": None|"muted"|"ok"|"warn"|"error"}
· {"t": "kv", "rows": [(k, v)]} · {"t": "table", "head": [..], "rows": [[..]], "num": {col indexes}}
· {"t": "img", "png": bytes|None, "svg": str|None, "caption", "legend": [(name, color)]}
"""

from __future__ import annotations

import base64
import datetime as _dt
import html
import json
import math
import os
import re
import time
import zipfile
from xml.sax.saxutils import escape as _xesc

import numpy as np

import foamdict as fd
import polymesh as pm
import reportplot as RP

try:
    import privacy as _privacy

    def scrub(s):
        return _privacy.scrub_text(s)
except Exception:  # noqa  (module added in 1.8; never block a report on it)
    def scrub(s):
        return s

SECTIONS = ["info", "mesh", "bc", "props", "numerics", "convergence", "results", "images"]
IMG_DIR = ".myfoam/report"
OUT_DIR = "report"
INFO_FIELDS = {"cellLevel", "pointLevel", "nSurfaceLayers", "thickness", "thicknessFraction", "layerThickness", "cellZone",
               "processorID", "cellDist", "nonOrthoAngle", "skewness", "cellVolume", "cellAspectRatio", "faceWeight",
               "cellShapes", "minPyrVolume", "minTetVolume", "cellDeterminant", "cellRegion", "wallDistance",
               "refinementLevel", "cellToRegion"}
FIELD_ORDER = ["U", "p", "p_rgh", "T", "k", "omega", "epsilon", "nut", "nuTilda", "alphat", "alpha.water", "h", "e"]
PATCH_ONLY = {"phi", "yPlus", "wallShearStress", "wallHeatFlux", "wallGradU"}     # fields with meaningful values on walls only


class ReportError(Exception):
    pass


# =============================================================================================
# strings (Turkish = source, English = translation)
# =============================================================================================

TXT = {
    "tr": {
        "doc_title": "Vaka raporu", "case": "Vaka", "generated": "Oluşturulma", "by": "Hazırlayan", "contents": "İçindekiler",
        "sec_info": "Vaka bilgisi", "sec_mesh": "Geometri ve mesh", "sec_bc": "Sınır koşulları",
        "sec_props": "Fiziksel özellikler", "sec_numerics": "Sayısal şemalar ve çözücü ayarları",
        "sec_convergence": "Yakınsama", "sec_results": "Sonuçlar", "sec_images": "Görüntüler", "notes": "Notlar",
        "section_failed": "Bu bölüm oluşturulamadı: {0}",
        "solver": "Çözücü", "steady": "kararlı", "transient": "geçici", "turbulence": "Türbülans", "laminar": "laminer",
        "of_version": "OpenFOAM sürümü", "mf_version": "myFoam sürümü", "date": "Rapor tarihi", "times": "Zaman dizinleri",
        "latest": "Son zaman", "none": "yok", "exec_time": "Çözüm süresi", "clock": "duvar saati", "regions": "Bölgeler",
        "fluid": "akışkan", "solid": "katı", "parallel": "Paralel", "processors": "{0} işlemci",
        "time_control": "Zaman kontrolü", "end_time": "bitiş", "dt": "Δt", "write": "yazma", "max_co": "maks Co",
        "category": "Kategori", "multi_region": "Çok bölgeli (CHT)",
        "cells": "Hücre", "faces": "Yüz", "points": "Nokta", "patches": "Yama", "bounds": "Sınır kutusu", "extent": "Boyutlar",
        "face_types": "Yüz tipleri", "mesh_2d": "2B mesh (empty yamalar)", "yes": "evet", "no": "hayır",
        "patch": "Yama", "type": "Tip", "nfaces": "Yüz sayısı", "area": "Alan [m²]", "no_mesh": "Mesh yok.",
        "checkmesh": "checkMesh", "cm_ok": "Mesh OK", "cm_failed": "{0} kontrol başarısız", "cm_stale": "(log mesh'ten eski)",
        "max_nonortho": "maks non-ortogonallik", "avg_nonortho": "ort. non-ortogonallik", "max_skew": "maks çarpıklık",
        "max_ar": "maks en-boy oranı", "min_vol": "min hacim", "cell_types": "Hücre tipleri", "no_checkmesh": "checkMesh logu yok (Mesh → Kalite → checkMesh).",
        "yplus": "y+ (duvarlar)", "yplus_est": "Tahmini y+ (düz levha / kanal korelasyonu, U = {0} m/s)",
        "dy1": "Δy₁ ort. [m]", "yp_mean": "y+ ort.", "yp_range": "y+ min – maks", "verdict": "Değerlendirme",
        "yplus_meas": "Ölçülen y+ ({0})", "min": "min", "max": "maks", "mean": "ort.",
        "region": "Bölge", "kind": "Tür",
        "internal": "iç alan", "bc_dir": "Kaynak: {0}", "no_fields": "Alan dosyası yok.",
        "props_transport": "Taşınım", "props_thermo": "Termofiziksel özellikler", "props_g": "Yerçekimi g",
        "props_turb": "Türbülans modeli", "props_extra": "Ek modeller", "props_ref": "Referans değerler",
        "ref_U": "Referans hız U", "ref_nu": "Kinematik viskozite ν", "ref_L": "Referans uzunluk L", "ref_Re": "Reynolds sayısı Re = UL/ν",
        "material": "Malzeme", "heat": "Isı üretimi [W]", "no_props": "Özellik dosyası bulunamadı.",
        "schemes": "Ayrıklaştırma şemaları (fvSchemes)", "term": "Terim", "scheme": "Şema",
        "linsolvers": "Lineer çözücüler (fvSolution)", "field": "Alan", "lsolver": "Çözücü", "precond": "Ön koşul / yumuşatıcı",
        "tol": "tolerance", "reltol": "relTol", "algo": "Algoritma ({0})", "relax": "Gevşetme katsayıları",
        "control": "Zaman ve yazma (controlDict)", "functions": "Fonksiyon nesneleri", "decomp": "Paralel ayrıştırma",
        "region_numerics": "Bölge: {0}",
        "no_log": "Çözücü logu yok — vaka henüz çalıştırılmamış.", "log": "Log",
        "n_steps": "Adım sayısı", "last_time": "Son zaman", "co_max": "Son Courant (ort / maks)",
        "residuals": "Residual geçmişi", "res_x": "zaman / iterasyon", "res_y": "başlangıç residual (log)",
        "res_caption": "Başlangıç residual'ları ({0}); kesik çizgiler residualControl hedefleridir.",
        "res_axes": "Yatay eksen: zaman / iterasyon; dikey eksen: başlangıç residual (logaritmik).",
        "first": "ilk", "last": "son", "decades": "düşüş [dekad]", "target": "hedef", "met": "sağlandı",
        "monitored": "İzlenen büyüklükler", "quantity": "Büyüklük", "win_mean": "son pencere ort.", "drift": "sapma",
        "settled": "oturdu", "coeffs": "Kuvvet katsayıları ({0})", "coeff_y": "katsayı",
        "v_converged": "Yakınsadı: residualControl ölçütleri {0} iterasyonda sağlandı.",
        "v_diverged": "Çözücü ıraksadı veya çöktü{0}.", "v_running": "Çözücü hâlâ çalışıyor ({0} adım).",
        "v_transient": "Geçici (transient) çözüm: residual tek başına yakınsama ölçütü değildir.",
        "v_targets": "Residual hedefleri sağlandı (son değerler hedefin altında).",
        "v_notconv": "Yakınsamadı: {0} residual'ı {1}, hedef {2}.",
        "v_nocontrol": "residualControl tanımlı değil; residual en çok {0} dekad düştü.",
        "v_nores": "Residual verisi yok.", "v_exit": " (çıkış kodu {0})",
        "mon_ok": "İzlenen büyüklükler oturdu.", "mon_bad": "İzlenen büyüklükler henüz oturmadı: {0}.",
        "stalled": "Residual'lar son aşamada düşmüyor (durağan).",
        "res_time": "Değerlendirilen zaman: {0}", "flow_balance": "Debi dengesi", "q_in": "Giren debi Q", "q_out": "Çıkan debi Q",
        "imbalance": "Dengesizlik", "mdot_in": "Giren kütle debisi", "inlets": "Girişler", "outlets": "Çıkışlar",
        "dp": "Basınç düşümü (giriş → çıkış)", "dp_static": "statik", "dp_total": "toplam", "dp_flux": "debi ağırlıklı",
        "patch_table": "Yama ortalamaları", "Q": "Debi Q [m³/s]", "pavg": "p ort.", "ptavg": "p_t ort.", "Uavg": "|U| ort. [m/s]",
        "Tavg": "T ort. [K]", "forces": "Kuvvetler ve katsayılar", "of_forces": "OpenFOAM forces/forceCoeffs (viskoz dahil)",
        "preview": "Yalnızca basınç kuvveti (ön izleme; viskoz kısım yok)", "total": "toplam", "pressure": "basınç", "viscous": "viskoz",
        "ref_vals": "Referans değerler", "rho": "Yoğunluk ρ", "magU": "|U∞|", "Aref": "Aref", "lRef": "lRef",
        "kinematic": "kinematik (p/ρ)", "field_stats": "Alan istatistikleri (hücre değerleri)", "no_results": "Sonuç zamanı yok (yalnızca başlangıç koşulları).",
        "cht_temp": "Bölge sıcaklıkları", "Tmin": "T min [K]", "Tmax": "T maks [K]", "Tmean": "T ort. [K]", "dT": "ΔT [K]",
        "no_images": "Seçili görüntü yok.", "figure": "Şekil {0}", "unit_kin": "m²/s² (kinematik)",
        "note_kin": "Basınç kinematiktir (p/ρ). Pa için raporda yoğunluk ρ girin.",
        "legend": "Seriler", "force_kin": "N/ρ (kinematik)",
    },
    "en": {
        "doc_title": "Case report", "case": "Case", "generated": "Generated", "by": "Prepared by", "contents": "Contents",
        "sec_info": "Case information", "sec_mesh": "Geometry and mesh", "sec_bc": "Boundary conditions",
        "sec_props": "Physical properties", "sec_numerics": "Numerical schemes and solver settings",
        "sec_convergence": "Convergence", "sec_results": "Results", "sec_images": "Images", "notes": "Notes",
        "section_failed": "This section could not be created: {0}",
        "solver": "Solver", "steady": "steady", "transient": "transient", "turbulence": "Turbulence", "laminar": "laminar",
        "of_version": "OpenFOAM version", "mf_version": "myFoam version", "date": "Report date", "times": "Time directories",
        "latest": "Latest time", "none": "none", "exec_time": "Run time", "clock": "wall clock", "regions": "Regions",
        "fluid": "fluid", "solid": "solid", "parallel": "Parallel", "processors": "{0} processors",
        "time_control": "Time control", "end_time": "end", "dt": "Δt", "write": "write", "max_co": "max Co",
        "category": "Category", "multi_region": "Multi-region (CHT)",
        "cells": "Cells", "faces": "Faces", "points": "Points", "patches": "Patches", "bounds": "Bounding box", "extent": "Extent",
        "face_types": "Face types", "mesh_2d": "2D mesh (empty patches)", "yes": "yes", "no": "no",
        "patch": "Patch", "type": "Type", "nfaces": "Faces", "area": "Area [m²]", "no_mesh": "No mesh.",
        "checkmesh": "checkMesh", "cm_ok": "Mesh OK", "cm_failed": "{0} checks failed", "cm_stale": "(log older than the mesh)",
        "max_nonortho": "max non-orthogonality", "avg_nonortho": "avg non-orthogonality", "max_skew": "max skewness",
        "max_ar": "max aspect ratio", "min_vol": "min volume", "cell_types": "Cell types", "no_checkmesh": "No checkMesh log (Mesh → Quality → checkMesh).",
        "yplus": "y+ (walls)", "yplus_est": "Estimated y+ (flat plate / channel correlation, U = {0} m/s)",
        "dy1": "mean Δy₁ [m]", "yp_mean": "mean y+", "yp_range": "y+ min – max", "verdict": "Assessment",
        "yplus_meas": "Measured y+ ({0})", "min": "min", "max": "max", "mean": "mean",
        "region": "Region", "kind": "Kind",
        "internal": "internal field", "bc_dir": "Source: {0}", "no_fields": "No field files.",
        "props_transport": "Transport", "props_thermo": "Thermophysical properties", "props_g": "Gravity g",
        "props_turb": "Turbulence model", "props_extra": "Additional models", "props_ref": "Reference values",
        "ref_U": "Reference velocity U", "ref_nu": "Kinematic viscosity ν", "ref_L": "Reference length L", "ref_Re": "Reynolds number Re = UL/ν",
        "material": "Material", "heat": "Heat generation [W]", "no_props": "No property files found.",
        "schemes": "Discretisation schemes (fvSchemes)", "term": "Term", "scheme": "Scheme",
        "linsolvers": "Linear solvers (fvSolution)", "field": "Field", "lsolver": "Solver", "precond": "Preconditioner / smoother",
        "tol": "tolerance", "reltol": "relTol", "algo": "Algorithm ({0})", "relax": "Relaxation factors",
        "control": "Time and output (controlDict)", "functions": "Function objects", "decomp": "Parallel decomposition",
        "region_numerics": "Region: {0}",
        "no_log": "No solver log — the case has not been run yet.", "log": "Log",
        "n_steps": "Steps", "last_time": "Last time", "co_max": "Last Courant (mean / max)",
        "residuals": "Residual history", "res_x": "time / iteration", "res_y": "initial residual (log)",
        "res_caption": "Initial residuals ({0}); dashed lines are the residualControl targets.",
        "res_axes": "Horizontal axis: time / iteration; vertical axis: initial residual (logarithmic).",
        "first": "first", "last": "last", "decades": "drop [decades]", "target": "target", "met": "met",
        "monitored": "Monitored quantities", "quantity": "Quantity", "win_mean": "last-window mean", "drift": "drift",
        "settled": "settled", "coeffs": "Force coefficients ({0})", "coeff_y": "coefficient",
        "v_converged": "Converged: the residualControl criteria were met after {0} iterations.",
        "v_diverged": "The solver diverged or crashed{0}.", "v_running": "The solver is still running ({0} steps).",
        "v_transient": "Transient solution: residuals alone are not a convergence criterion.",
        "v_targets": "Residual targets were met (last values below the targets).",
        "v_notconv": "Not converged: {0} residual is {1}, target {2}.",
        "v_nocontrol": "No residualControl defined; the residuals dropped by up to {0} decades.",
        "v_nores": "No residual data.", "v_exit": " (exit code {0})",
        "mon_ok": "The monitored quantities have settled.", "mon_bad": "The monitored quantities have not settled yet: {0}.",
        "stalled": "The residuals stopped dropping in the last part of the run (stalled).",
        "res_time": "Evaluated time: {0}", "flow_balance": "Flow balance", "q_in": "Inflow Q", "q_out": "Outflow Q",
        "imbalance": "Imbalance", "mdot_in": "Inflow mass flow", "inlets": "Inlets", "outlets": "Outlets",
        "dp": "Pressure drop (inlet → outlet)", "dp_static": "static", "dp_total": "total", "dp_flux": "flow-weighted",
        "patch_table": "Patch averages", "Q": "Flow Q [m³/s]", "pavg": "mean p", "ptavg": "mean p_t", "Uavg": "mean |U| [m/s]",
        "Tavg": "mean T [K]", "forces": "Forces and coefficients", "of_forces": "OpenFOAM forces/forceCoeffs (incl. viscous)",
        "preview": "Pressure force only (preview; no viscous part)", "total": "total", "pressure": "pressure", "viscous": "viscous",
        "ref_vals": "Reference values", "rho": "Density ρ", "magU": "|U∞|", "Aref": "Aref", "lRef": "lRef",
        "kinematic": "kinematic (p/ρ)", "field_stats": "Field statistics (cell values)", "no_results": "No result time (initial conditions only).",
        "cht_temp": "Region temperatures", "Tmin": "T min [K]", "Tmax": "T max [K]", "Tmean": "T mean [K]", "dT": "ΔT [K]",
        "no_images": "No images selected.", "figure": "Figure {0}", "unit_kin": "m²/s² (kinematic)",
        "note_kin": "The pressure is kinematic (p/ρ). Enter the density ρ in the report options for Pa.",
        "legend": "Series", "force_kin": "N/ρ (kinematic)",
    },
}

# y+ verdicts of meshops.yplus_verdict (Turkish) -> English
_YPLUS_EN = {
    "log-law duvar fonksiyonu için düşük": "too low for a log-law wall function (should be ≥30)",
    "tampon bölge (duvar fonksiyonu için sınırda)": "buffer layer (borderline for wall functions)",
    "duvar fonksiyonu için uygun (30–300)": "suitable for wall functions (30–300)",
    "çok yüksek (>300) → duvar yakınını inceltin": "too high (>300): refine near the wall",
    "düşük-Re (duvara kadar) çözüm için uygun (y+≈1)": "suitable for low-Re (wall-resolved) modelling (y+≈1)",
    "düşük-Re için sınırda": "borderline for low-Re modelling (aim for ≤1)",
    "düşük-Re için yüksek": "too high for low-Re modelling (needs y+≈1)",
    "y+≈1: viskoz alt tabaka çözülüyor": "y+≈1: viscous sublayer resolved (ideal for low-Re / SST)",
    "viskoz alt tabaka (y+<5)": "viscous sublayer (y+<5)",
    "tampon bölge (5–30)": "buffer layer (5–30): nutUSpaldingWallFunction recommended",
    "log bölgesi (30–300)": "log layer (30–300): suitable for wall functions",
    "çok yüksek (>300): duvar yakınını inceltin": "too high (>300): refine near the wall",
}


class Ctx:
    def __init__(self, case, cache, lang="tr", time_=None, refs=None, env=None, version="", running=False, rc=None):
        self.case = case
        self.cache = cache
        self.lang = "en" if lang == "en" else "tr"
        self.time = time_
        self.refs = refs or {}
        self.env = env or {}
        self.version = version
        self.running = running
        self.rc = rc
        self.fig = 0
        self._summary = None
        self._mon = None

    def t(self, key, *args):
        s = TXT[self.lang].get(key) or TXT["tr"].get(key) or key
        return s.format(*args) if args else s

    def summary(self):
        if self._summary is None:
            import cases as CS
            self._summary = CS.summary(self.case)
        return self._summary


# =============================================================================================
# small helpers
# =============================================================================================

def H(level, text):
    return {"t": f"h{level}", "text": text}


def P(text, style=None):
    return {"t": "p", "text": text, "style": style}


def KV(rows):
    return {"t": "kv", "rows": [(k, v) for k, v in rows if v not in (None, "")]}


def TABLE(head, rows, num=()):
    return {"t": "table", "head": head, "rows": rows, "num": set(num)}


def g(v, d=4):
    """Compact number: None -> '—'."""
    if v is None:
        return "—"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    try:
        v = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not math.isfinite(v):
        return "—"
    if v == 0:
        return "0"
    a = abs(v)
    if a >= 1e6 or a < 1e-3:
        m, e = f"{v:.{max(0, d - 1)}e}".split("e")
        if "." in m:
            m = m.rstrip("0").rstrip(".")
        return f"{m}e{int(e)}"
    s = f"{v:.{d}g}"
    return s


def intfmt(n):
    try:
        return f"{int(n):,}".replace(",", " ")
    except (TypeError, ValueError):
        return "—"


def vec(v, d=4):
    if v is None:
        return "—"
    return "(" + " ".join(g(x, d) for x in v) + ")"


def unq(s):
    return fd.unquote(s) if isinstance(s, str) else s


def strip_dims(v):
    """'[0 2 -1 0 0 0 0] 1e-05' -> '1e-05'; 'nu [0 2 -1 0 0 0 0] 1e-05' -> '1e-05'."""
    if not isinstance(v, str):
        return v
    s = re.sub(r"\[[^\]]*\]", " ", v).strip()
    parts = s.split()
    if len(parts) == 2 and re.fullmatch(r"[A-Za-z_]\w*", parts[0]) and re.fullmatch(r"[-+0-9.eE]+", parts[1]):
        s = parts[1]
    return re.sub(r"\s+", " ", s)


def _load_json(path):
    try:
        return fd.load(path).to_json()
    except Exception:  # noqa
        return None


def flatten(d, prefix="", depth=3, limit=40):
    """Primitive entries of a parsed dictionary as (dotted key, text)."""
    out = []

    def rec(x, pre, lvl):
        if len(out) >= limit:
            return
        if isinstance(x, dict):
            if "$big" in x:
                out.append((pre, str(x["$big"])[:60]))
                return
            for k, v in x.items():
                if k.startswith("__") or k == "FoamFile" or k.startswith("#"):
                    continue
                key = f"{pre}.{unq(k)}" if pre else unq(k)
                if isinstance(v, (dict, list)) and lvl < depth:
                    rec(v, key, lvl + 1)
                elif isinstance(v, str):
                    out.append((key, strip_dims(v)[:120]))
        elif isinstance(x, list):
            txt = " ".join(str(i) for i in x if isinstance(i, str))
            if txt:
                out.append((pre, txt[:120]))
    rec(d, prefix, 0)
    return out


def _times(case):
    return pm.time_dirs(case)


def _latest(ctx):
    ts = _times(ctx.case)
    if ctx.time not in (None, "", "latest") and ctx.time in ts:
        return ctx.time
    return ts[-1] if ts else None


def _regions(ctx):
    """[{name, kind, split}] of a multi-region case ([] for single-region)."""
    s = ctx.summary()
    return (s.get("cht") or {}).get("regions") or []


def _field_files(d):
    if not os.path.isdir(d):
        return []
    out = []
    for f in os.listdir(d):
        p = os.path.join(d, f)
        if not os.path.isfile(p) or f.startswith(".") or f in INFO_FIELDS or f.endswith((".orig", ".bak", "~")):
            continue
        try:
            with open(p, "rb") as fh:
                head = fh.read(2000)
        except OSError:
            continue
        if b"FoamFile" in head and re.search(rb"class\s+\w*(Field|field)", head):
            out.append(f)
    return sorted(out, key=lambda f: (FIELD_ORDER.index(f) if f in FIELD_ORDER else 99, f))


# =============================================================================================
# solver log / convergence data (shared by the report and the chart route)
# =============================================================================================

def solver_log(case, app=None):
    """Path of the main solver log (logs/log.<app> or log.<app>), else the newest log.*Foam."""
    import cases as CS
    if app is None:
        try:
            app = fd.load(os.path.join(case, "system", "controlDict")).get_text(["application"])
        except Exception:  # noqa
            app = None
    for rel in ([f"logs/log.{app}", f"log.{app}"] if app else []):
        p = os.path.join(case, rel)
        if os.path.isfile(p) and os.path.getsize(p) > 0:
            return p, app
    logs = [x for x in CS.list_logs(case) if re.fullmatch(r"log\.\w+Foam", x["name"])]
    if logs:
        x = logs[0]
        return os.path.join(case, x["path"]), x["name"][4:]
    return None, app


def pp_residual_monitor(case):
    """LogMonitor filled from the newest solverInfo / residuals table of postProcessing (columns '<field>_initial'),
    for cases whose solver log is missing or was overwritten. (None, None) when there is none."""
    import cases as CS
    import logparse
    items = [i for i in CS.list_postprocessing(case) if i["kind"] == "data" and re.match(r"(solverInfo|residuals)", i["file"])]
    if not items:
        return None, None
    it = max(items, key=lambda i: (i["mtime"], i["size"]))
    p = os.path.join(case, it["path"])
    try:
        tab = CS.read_table(p)
    except Exception:  # noqa
        return None, None
    cols = tab.get("columns") or []
    if len(cols) < 2:
        return None, None
    mon = logparse.LogMonitor(None)
    mon.times = [v if isinstance(v, (int, float)) else float("nan") for v in cols[0]["values"]]
    for c in cols[1:]:
        if not c["name"].endswith("_initial"):
            continue
        pts = [[i, v] for i, v in enumerate(c["values"]) if isinstance(v, (int, float)) and v == v and v > 0]
        if pts:
            mon.res[c["name"][:-len("_initial")]] = pts
    return (mon, p) if mon.res else (None, None)


def monitor(case, app=None):
    """(LogMonitor, path, app) of the solver log (or, when the log has no residuals, of the postProcessing
    solverInfo table); LogMonitor is None when there is neither."""
    import logparse
    p, app = solver_log(case, app)
    mon = None
    if p:
        try:
            logparse.cached_snapshot(p, app)              # warm / continue the shared incremental cache
            ent = logparse._CACHE.get(p)
            if ent and ent.get("mon") is not None:
                mon = ent["mon"]
        except Exception:  # noqa
            mon = None
        if mon is None:
            mon = logparse.parse_log_file(p, app)
    if mon is None or not mon.res:
        pmon, pp = pp_residual_monitor(case)
        if pmon is not None:     # (the log without residuals is usually a later -postProcess run: nothing to keep)
            return pmon, pp, app
    if mon is None:
        return None, None, app
    return mon, p, app


def residual_series(mon):
    tv = mon.times
    out = []
    for f, pts in mon.res.items():
        if not pts:
            continue
        x = [tv[i] if 0 <= i < len(tv) else i for i, _ in pts]
        y = [v for _, v in pts]
        out.append({"name": f, "x": x, "y": y})
    return out


def coeff_table(case):
    """Newest forceCoeffs coefficient table -> (fo, [{name, x, y}]) with Cd / Cl / Cm, or (None, [])."""
    import cases as CS
    items = [i for i in CS.list_postprocessing(case) if i["kind"] == "data" and re.search(r"coefficient", i["file"], re.I)]
    if not items:
        return None, []
    it = max(items, key=lambda i: i["mtime"])
    try:
        t = CS.read_table(os.path.join(case, it["path"]))
    except Exception:  # noqa
        return None, []
    cols = t.get("columns") or []
    if len(cols) < 2:
        return None, []
    x = cols[0]["values"]
    out = []
    for c in cols[1:]:
        if re.fullmatch(r"(Cd|Cl|Cs|CmPitch|Cm)", c["name"]):
            out.append({"name": c["name"], "x": x, "y": [v if isinstance(v, (int, float)) else float("nan") for v in c["values"]]})
    return it["fo"], out[:4]


def charts(case, lang="tr", app=None):
    """Charts of a report as {id: {svg, series, title, logy, hlines, caption}} (also served to the UI, which rasterises
    the SVG for DOCX reports)."""
    import convergence as CV
    ctx = Ctx(case, None, lang)
    out = {}
    mon, path, app = monitor(case, app)
    if mon is not None and mon.res:
        ser = residual_series(mon)
        targets = CV.residual_targets(case)
        hl = []
        seen = set()
        for s in ser:
            tg = CV.target_for(targets, s["name"])
            if tg is not None and tg not in seen:
                seen.add(tg)
                hl.append({"y": tg, "label": f"{s['name']} {g(tg)}"})
        svg = RP.svg_chart(ser, ctx.t("residuals"), ctx.t("res_x"), ctx.t("res_y"), logy=True, hlines=hl)
        out["residuals"] = {"svg": svg, "series": ser, "logy": True, "hlines": hl,
                            "caption": ctx.t("res_caption", os.path.basename(path))}
    fo, cser = coeff_table(case)
    if cser:
        svg = RP.svg_chart(cser, ctx.t("coeffs", fo), "t", ctx.t("coeff_y"))
        out["coeffs"] = {"svg": svg, "series": cser, "logy": False, "hlines": [], "caption": ctx.t("coeffs", fo)}
    return out


# =============================================================================================
# sections
# =============================================================================================

def sec_info(ctx):
    import catalog as C
    s = ctx.summary()
    app = s.get("application") or "—"
    info = C.SOLVERS.get(app) or {}
    kind = ctx.t("steady") if info.get("steady") else (ctx.t("transient") if info else "")
    algo = info.get("algo") or ""
    solver = app + (f" — {kind}" if kind else "") + (f", {algo}" if algo else "")
    rows = [(ctx.t("case"), s.get("name")), (ctx.t("solver"), solver)]
    if ctx.lang == "tr" and info.get("desc"):
        rows.append(("", info["desc"]))
    sim = s.get("simulationType")
    if sim:
        rows.append((ctx.t("turbulence"), ctx.t("laminar") if sim == "laminar" else f"{sim} — {s.get('model') or '?'}"))
    regs = _regions(ctx)
    if regs:
        rows.append((ctx.t("regions"), ", ".join(f"{r['name']} ({ctx.t('solid') if r.get('kind') == 'solid' else ctx.t('fluid')})" for r in regs)))
    rows.append((ctx.t("of_version"), str(ctx.env.get("version") or "—")))
    rows.append((ctx.t("mf_version"), ctx.version or "—"))
    rows.append((ctx.t("date"), _dt.datetime.now().strftime("%Y-%m-%d %H:%M")))
    ts = s.get("times") or []
    rows.append((ctx.t("times"), f"{len(ts)}" + (f" ({ts[0]} … {ts[-1]})" if ts else "")))
    c = s.get("control") or {}
    tc = []
    for k, lab in (("endTime", "end_time"), ("deltaT", "dt"), ("writeInterval", "write")):
        if c.get(k):
            tc.append(f"{ctx.t(lab)} {unq(c[k])}")
    if str(c.get("adjustTimeStep", "")).lower() in ("yes", "true", "on") and c.get("maxCo"):
        tc.append(f"{ctx.t('max_co')} {c['maxCo']}")
    if tc:
        rows.append((ctx.t("time_control"), ", ".join(tc)))
    if s.get("processors"):
        rows.append((ctx.t("parallel"), ctx.t("processors", len(s["processors"]))))
    mon, _, _ = monitor(ctx.case, s.get("application"))
    if mon is not None and mon.exec:
        rows.append((ctx.t("exec_time"), f"{g(mon.exec[-1][1])} s ({ctx.t('clock')} {g(mon.exec[-1][2])} s)"))
    return [KV(rows)]


def _mesh_blocks(ctx, mesh, title_level=3):
    st = mesh.stats()
    b0, b1 = st["bounds"]
    ext = [b1[i] - b0[i] for i in range(3)]
    fs = st["faceSizes"]
    rows = [(ctx.t("cells"), intfmt(st["nCells"])), (ctx.t("faces"), intfmt(st["nFaces"])), (ctx.t("points"), intfmt(st["nPoints"])),
            (ctx.t("patches"), str(len(mesh.boundary))), (ctx.t("bounds"), f"{vec(b0)} – {vec(b1)} m"),
            (ctx.t("extent"), " × ".join(g(x) for x in ext) + " m"),
            (ctx.t("face_types"), f"tri {intfmt(fs['tri'])}, quad {intfmt(fs['quad'])}, poly {intfmt(fs['poly'])}")]
    if mesh.is2D():
        rows.append((ctx.t("mesh_2d"), ctx.t("yes")))
    out = [KV(rows)]
    Sf = mesh.face_areas()
    prow = []
    for b in mesh.boundary:
        a, c = b["startFace"], b["startFace"] + b["nFaces"]
        area = float(np.linalg.norm(Sf[a:c], axis=1).sum()) if b["nFaces"] else 0.0
        prow.append([b["name"], b["type"], intfmt(b["nFaces"]), g(area)])
    out.append(TABLE([ctx.t("patch"), ctx.t("type"), ctx.t("nfaces"), ctx.t("area")], prow, num=(2, 3)))
    return out


def sec_mesh(ctx):
    import logparse
    import meshops as MO
    out = []
    try:
        mesh = ctx.cache.mesh(ctx.case)
    except FileNotFoundError:
        mesh = None
    regs = [r for r in _regions(ctx) if r.get("split")]
    if mesh is None and not regs:
        return [P(ctx.t("no_mesh"), "muted")]
    if mesh is not None:
        out += _mesh_blocks(ctx, mesh)
    for r in regs:
        try:
            rm = ctx.cache.mesh(ctx.case, None, r["name"])
        except FileNotFoundError:
            continue
        out.append(H(3, f"{ctx.t('region')}: {r['name']} ({ctx.t('solid') if r.get('kind') == 'solid' else ctx.t('fluid')})"))
        out += _mesh_blocks(ctx, rm)
    # checkMesh
    out.append(H(3, ctx.t("checkmesh")))
    cm_path = next((os.path.join(ctx.case, r) for r in ("logs/log.checkMesh", "log.checkMesh") if os.path.isfile(os.path.join(ctx.case, r))), None)
    if cm_path:
        with open(cm_path, errors="replace") as f:
            cm = logparse.parse_checkmesh(f.read())
        stx = cm.get("stats", {})
        res = ctx.t("cm_ok") if cm.get("ok") else (ctx.t("cm_failed", cm.get("nFailed", "?")) if cm.get("ok") is False else "?")
        faces = os.path.join(ctx.case, "constant", "polyMesh", "faces")
        if pm.exists(faces) and pm.mtime(faces) > os.path.getmtime(cm_path) + 1:
            res += " " + ctx.t("cm_stale")
        types = ", ".join(f"{k} {intfmt(stx[k])}" for k in ("hex", "prism", "wedge", "pyramid", "tet", "poly") if stx.get(k))
        out.append(KV([(ctx.t("checkmesh"), res), (ctx.t("max_nonortho"), g(stx.get("maxNonOrtho")) + "°" if stx.get("maxNonOrtho") is not None else None),
                       (ctx.t("avg_nonortho"), g(stx.get("avgNonOrtho")) + "°" if stx.get("avgNonOrtho") is not None else None),
                       (ctx.t("max_skew"), g(stx.get("maxSkewness")) if stx.get("maxSkewness") is not None else None),
                       (ctx.t("max_ar"), g(stx.get("maxAspectRatio")) if stx.get("maxAspectRatio") is not None else None),
                       (ctx.t("min_vol"), g(stx.get("minVolume")) + " m³" if stx.get("minVolume") is not None else None),
                       (ctx.t("cell_types"), types)]))
        for line in (cm.get("failed") or [])[:6]:
            out.append(P(line, "warn"))
    else:
        out.append(P(ctx.t("no_checkmesh"), "muted"))
    # y+
    if mesh is not None:
        try:
            rep = MO.mesh_report(ctx.case, mesh)
        except Exception:  # noqa
            rep = None
        walls = (rep or {}).get("walls") or []
        if walls:
            out.append(H(3, ctx.t("yplus")))
            if rep.get("U"):
                out.append(P(ctx.t("yplus_est", g(rep["U"])), "muted"))
            rows = []
            for w in walls:
                verdict = w.get("verdict") or ""
                if ctx.lang == "en" and verdict:
                    verdict = next((v for k, v in _YPLUS_EN.items() if verdict.startswith(k)), {"ok": "OK", "warn": "borderline", "error": "unsuitable"}.get(w.get("tone"), ""))
                rows.append([w["patch"], g(w.get("hMean")), g(w.get("yPlusMean")),
                             f"{g(w.get('yPlusMin'))} – {g(w.get('yPlusMax'))}" if w.get("yPlusMin") is not None else "—", verdict])
            out.append(TABLE([ctx.t("patch"), ctx.t("dy1"), ctx.t("yp_mean"), ctx.t("yp_range"), ctx.t("verdict")], rows, num=(1, 2)))
        best, rel = MO.read_yplus_results(ctx.case)
        if best:
            out.append(P(ctx.t("yplus_meas", rel), "muted"))
            out.append(TABLE([ctx.t("patch"), ctx.t("min"), ctx.t("mean"), ctx.t("max")],
                             [[k, g(v["min"]), g(v["avg"]), g(v["max"])] for k, v in sorted(best.items())], num=(1, 2, 3)))
    return out


_BC_KEYS = ("inletValue", "uniformValue", "p0", "volumetricFlowRate", "massFlowRate", "meanVelocity", "flowRate", "gradient",
            "refValue", "q", "Q", "h", "Ta", "T0", "freestreamValue", "tangentialVelocity", "omega", "rpm")
_BC_PLACEHOLDER = ("calculated", "zeroGradient", "fixedFluxPressure", "inletOutlet", "outletInlet", "empty", "symmetry",
                   "symmetryPlane", "wedge", "cyclic", "cyclicAMI", "noSlip", "slip", "processor")


def _short(v):
    if isinstance(v, dict):
        return "nonuniform" if "$big" in v else "{…}"
    v = str(v).strip()
    if v.startswith("uniform"):
        v = v[len("uniform"):].strip()
    elif v.startswith("nonuniform"):
        v = "nonuniform"
    return v if len(v) <= 40 else v[:37] + "…"


def _bc_value(bc):
    """Short text of one boundary condition entry: 'type value'."""
    if not isinstance(bc, dict):
        return str(bc)[:60] if bc else "—"
    typ = unq(str(bc.get("type", "?")))
    for k in _BC_KEYS:
        if bc.get(k) is not None:
            v = _short(bc[k])
            return f"{typ} {v}" if k in ("inletValue", "uniformValue") else f"{typ} {k} {v}"
    if bc.get("value") is not None and typ not in _BC_PLACEHOLDER and "WallFunction" not in typ and "::" not in typ:
        return f"{typ} {_short(bc['value'])}"
    return typ


def _bc_table(ctx, tdir, mesh_boundary):
    files = _field_files(tdir)
    if not files:
        return [P(ctx.t("no_fields"), "muted")]
    docs = {}
    internal = {}
    for f in files:
        j = _load_json(os.path.join(tdir, f))
        if not isinstance(j, dict):
            continue
        docs[f] = j.get("boundaryField") or {}
        iv = j.get("internalField")
        if isinstance(iv, str):
            iv = iv.strip()
            internal[f] = iv[len("uniform"):].strip() if iv.startswith("uniform") else ("nonuniform" if iv.startswith("nonuniform") else iv[:40])
        elif isinstance(iv, dict):
            internal[f] = "nonuniform"
    fields = [f for f in files if f in docs]
    rows = []
    for b in mesh_boundary:
        nm = b["name"]
        if b["type"] in ("processor", "processorCyclic"):
            continue
        row = [nm, b["type"]]
        for f in fields:
            bf = docs[f]
            bc = bf.get(nm)
            if bc is None:
                for k, v in bf.items():
                    if isinstance(v, dict) and (fd.key_matches(k, nm) or unq(k) in (b.get("inGroups") or [])):
                        bc = v
            row.append(_bc_value(bc) if bc is not None else "—")
        rows.append(row)
    rows.append([f"({ctx.t('internal')})", ""] + [internal.get(f, "—") for f in fields])
    return [P(ctx.t("bc_dir", os.path.relpath(tdir, ctx.case).replace(os.sep, "/")), "muted"),
            TABLE([ctx.t("patch"), ctx.t("type")] + fields, rows)]


def _zero_dir(case, sub=""):
    for d in ("0", "0.orig"):
        p = os.path.join(case, d, sub) if sub else os.path.join(case, d)
        if os.path.isdir(p) and _field_files(p):
            return p
    ts = pm.time_dirs(case)
    if ts:
        p = os.path.join(case, ts[0], sub) if sub else os.path.join(case, ts[0])
        if os.path.isdir(p):
            return p
    return None


def sec_bc(ctx):
    regs = _regions(ctx)
    out = []
    if regs:
        for r in regs:
            out.append(H(3, f"{ctx.t('region')}: {r['name']} ({ctx.t('solid') if r.get('kind') == 'solid' else ctx.t('fluid')})"))
            d = _zero_dir(ctx.case, r["name"])
            bpath = os.path.join(ctx.case, "constant", r["name"], "polyMesh", "boundary")
            if not d or not pm.exists(bpath):
                out.append(P(ctx.t("no_fields"), "muted"))
                continue
            out += _bc_table(ctx, d, pm.read_boundary(bpath))
        return out
    d = _zero_dir(ctx.case)
    bpath = os.path.join(ctx.case, "constant", "polyMesh", "boundary")
    if not d or not pm.exists(bpath):
        return [P(ctx.t("no_fields"), "muted")]
    return _bc_table(ctx, d, pm.read_boundary(bpath))


def _props_dir(ctx, cdir, title=None):
    out = []
    if title:
        out.append(H(3, title))
    found = False
    tr = _load_json(os.path.join(cdir, "transportProperties"))
    if isinstance(tr, dict) and tr:
        found = True
        out.append(H(4 if title else 3, ctx.t("props_transport")))
        out.append(KV(flatten(tr, depth=2, limit=30)))
    for fn in ("thermophysicalProperties", "physicalProperties"):
        th = _load_json(os.path.join(cdir, fn))
        if isinstance(th, dict) and th:
            found = True
            out.append(H(4 if title else 3, ctx.t("props_thermo") + f" ({fn})"))
            out.append(KV(flatten(th, depth=4, limit=40)))
    gj = _load_json(os.path.join(cdir, "g"))
    if isinstance(gj, dict) and gj.get("value"):
        found = True
        out.append(KV([(ctx.t("props_g"), strip_dims(gj["value"]) + " m/s²")]))
    for fn in ("turbulenceProperties", "momentumTransport"):
        tp = _load_json(os.path.join(cdir, fn))
        if isinstance(tp, dict) and tp:
            found = True
            out.append(H(4 if title else 3, ctx.t("props_turb") + f" ({fn})"))
            out.append(KV(flatten(tp, depth=2, limit=20)))
            break
    extra = []
    for fn in ("MRFProperties", "fvOptions", "fvModels", "porosityProperties", "radiationProperties", "dynamicMeshDict", "SRFProperties"):
        j = _load_json(os.path.join(cdir, fn))
        if isinstance(j, dict) and j:
            names = [unq(k) for k, v in j.items() if isinstance(v, dict) and not k.startswith("__")]
            extra.append((fn, ", ".join(names[:8]) or "✓"))
    if extra:
        found = True
        out.append(H(4 if title else 3, ctx.t("props_extra")))
        out.append(KV(extra))
    return out, found


def sec_props(ctx):
    import meshops as MO
    out, found = _props_dir(ctx, os.path.join(ctx.case, "constant"))
    regs = _regions(ctx)
    meta = {}
    if regs:
        try:
            import cht as CH
            meta = {k: v for k, v in (CH.load_meta(ctx.case).get("regions") or {}).items() if isinstance(v, dict)}
        except Exception:  # noqa
            meta = {}
    for r in regs:
        sub, f2 = _props_dir(ctx, os.path.join(ctx.case, "constant", r["name"]),
                             f"{ctx.t('region')}: {r['name']} ({ctx.t('solid') if r.get('kind') == 'solid' else ctx.t('fluid')})")
        m = meta.get(r["name"]) or {}
        extra = [(ctx.t("material"), m.get("material")), (ctx.t("heat"), g(m.get("power")) if m.get("power") else None)]
        if any(v for _, v in extra):
            sub.insert(1, KV(extra))
        out += sub
        found = found or f2
    if not regs:
        try:
            try:
                mesh = ctx.cache.mesh(ctx.case)
            except FileNotFoundError:
                mesh = None
            ref = MO.flow_reference(ctx.case, mesh)
            U, nu, L = ref.get("U"), ref.get("nu"), ref.get("L")
            rows = [(ctx.t("ref_U"), f"{g(U)} m/s" + (f" ({ref['Usource']})" if ref.get("Usource") else "") if U else None),
                    (ctx.t("ref_nu"), f"{g(nu)} m²/s" if nu else None),
                    (ctx.t("ref_L"), f"{g(L)} m" if L else None),
                    (ctx.t("ref_Re"), g(U * L / nu, 3) if (U and L and nu) else None)]
            if any(v for _, v in rows):
                out.append(H(3, ctx.t("props_ref")))
                out.append(KV(rows))
        except Exception:  # noqa
            pass
    if not found and not out:
        return [P(ctx.t("no_props"), "muted")]
    return out


def _numerics_dir(ctx, sdir, level=3):
    out = []
    sch = _load_json(os.path.join(sdir, "fvSchemes"))
    if isinstance(sch, dict) and sch:
        rows = []
        for cat in ("ddtSchemes", "gradSchemes", "divSchemes", "laplacianSchemes", "interpolationSchemes", "snGradSchemes", "wallDist", "fluxRequired"):
            d = sch.get(cat)
            if not isinstance(d, dict):
                continue
            for k, v in d.items():
                if k.startswith("__"):
                    continue
                if isinstance(v, str):
                    rows.append([cat, unq(k), v[:80]])
        if rows:
            out.append(H(level, ctx.t("schemes")))
            out.append(TABLE([ctx.t("category"), ctx.t("term"), ctx.t("scheme")], rows))
    sol = _load_json(os.path.join(sdir, "fvSolution"))
    if isinstance(sol, dict) and sol:
        rows = []
        for k, v in (sol.get("solvers") or {}).items():
            if not isinstance(v, dict) or k.startswith("__"):
                continue
            pre = v.get("preconditioner") or v.get("smoother") or ""
            if isinstance(pre, dict):
                pre = pre.get("preconditioner") or "…"
            solver = v.get("solver") or next((x for x in v if x.startswith("$")), "—")
            rows.append([unq(k), unq(str(solver)), unq(str(pre)),
                         str(v.get("tolerance", "—")), str(v.get("relTol", "—"))])
        if rows:
            out.append(H(level, ctx.t("linsolvers")))
            out.append(TABLE([ctx.t("field"), ctx.t("lsolver"), ctx.t("precond"), ctx.t("tol"), ctx.t("reltol")], rows, num=(3, 4)))
        for algo in ("SIMPLE", "PIMPLE", "PISO", "potentialFlow"):
            d = sol.get(algo)
            if isinstance(d, dict):
                kv = []
                for k, v in d.items():
                    if k.startswith("__"):
                        continue
                    if isinstance(v, str):
                        kv.append((k, v[:80]))
                    elif isinstance(v, dict):
                        kv.append((k, ", ".join(f"{unq(a)} {b if isinstance(b, str) else '…'}" for a, b in v.items() if not a.startswith("__"))[:160]))
                out.append(H(level, ctx.t("algo", algo)))
                out.append(KV(kv))
        rf = sol.get("relaxationFactors")
        if isinstance(rf, dict) and rf:
            kv = []
            for k, v in rf.items():
                if isinstance(v, dict):
                    kv.append((k, ", ".join(f"{unq(a)} {b}" for a, b in v.items() if isinstance(b, str))[:160]))
                elif isinstance(v, str):
                    kv.append((unq(k), v))
            out.append(H(level, ctx.t("relax")))
            out.append(KV(kv))
    return out


def sec_numerics(ctx):
    sysd = os.path.join(ctx.case, "system")
    out = _numerics_dir(ctx, sysd)
    cd = _load_json(os.path.join(sysd, "controlDict"))
    if isinstance(cd, dict):
        kv = [(k, unq(cd[k])) for k in ("startFrom", "startTime", "stopAt", "endTime", "deltaT", "writeControl", "writeInterval",
                                         "writeFormat", "adjustTimeStep", "maxCo", "maxDeltaT") if isinstance(cd.get(k), str)]
        out.append(H(3, ctx.t("control")))
        out.append(KV(kv))
        fns = cd.get("functions")
        if isinstance(fns, dict):
            items = []
            for k, v in fns.items():
                if k.startswith("__"):
                    continue
                if isinstance(v, dict):
                    items.append(f"{unq(k)} ({unq(str(v.get('type', '?')))})")
                elif k.startswith("#"):
                    items.append(f"{k} {v}" if isinstance(v, str) else k)
            if items:
                out.append(KV([(ctx.t("functions"), ", ".join(items)[:600])]))
    if ctx.summary().get("processors") or os.path.isfile(os.path.join(sysd, "decomposeParDict")):
        dp = _load_json(os.path.join(sysd, "decomposeParDict"))
        if isinstance(dp, dict):
            out.append(KV([(ctx.t("decomp"), f"{dp.get('numberOfSubdomains', '?')} × {unq(str(dp.get('method', '?')))}")]))
    for r in _regions(ctx):
        rd = os.path.join(sysd, r["name"])
        if os.path.isdir(rd):
            out.append(H(3, ctx.t("region_numerics", r["name"])))
            out += _numerics_dir(ctx, rd, level=4)
    return out


def verdict_text(ctx, cv, mon):
    v = cv.get("verdict")
    n = cv.get("nIterations")
    if v == "diverged":
        txt = ctx.t("v_diverged", ctx.t("v_exit", ctx.rc) if ctx.rc not in (None, 0) else "")
    elif v == "converged":
        txt = ctx.t("v_converged", cv.get("iterations") or n)
    elif v == "running":
        txt = ctx.t("v_running", n)
    elif v == "transient":
        txt = ctx.t("v_transient")
    elif v == "targets-met":
        txt = ctx.t("v_targets")
    else:
        fields = cv.get("fields") or []
        bad = [f for f in fields if f.get("met") is False]
        dec = [f["decades"] for f in fields if f.get("decades") is not None]
        if bad:
            b = max(bad, key=lambda x: x["last"] / (x["target"] or 1))
            txt = ctx.t("v_notconv", b["field"], g(b["last"], 2), g(b["target"]))
        elif dec:
            txt = ctx.t("v_nocontrol", f"{max(dec):.1f}")
        else:
            txt = ctx.t("v_nores")
        if any(f.get("stalled") for f in fields):
            txt += " " + ctx.t("stalled")
    mons = cv.get("monitored") or []
    if mons and v in ("converged", "transient", "not-converged", "targets-met"):
        bad = [m["name"] for m in mons if not m["settled"]]
        txt += " " + (ctx.t("mon_ok") if not bad else ctx.t("mon_bad", ", ".join(bad[:3])))
    return txt, cv.get("level") or "info"


def sec_convergence(ctx, chart_png=None):
    import convergence as CV
    s = ctx.summary()
    mon, path, app = monitor(ctx.case, s.get("application"))
    if mon is None:
        return [P(ctx.t("no_log"), "muted")]
    cv = CV.summary(ctx.case, mon, app, running=ctx.running, rc=ctx.rc)
    txt, level = verdict_text(ctx, cv, mon)
    out = [P(txt, {"ok": "ok", "warn": "warn", "error": "error"}.get(level))]
    rows = [(ctx.t("log"), os.path.relpath(path, ctx.case).replace(os.sep, "/")), (ctx.t("n_steps"), str(len(mon.times))),
            (ctx.t("last_time"), g(mon.times[-1], 6) if mon.times else None)]
    if mon.co:
        rows.append((ctx.t("co_max"), f"{g(mon.co[-1][1], 3)} / {g(mon.co[-1][2], 3)}"))
    if mon.exec:
        rows.append((ctx.t("exec_time"), f"{g(mon.exec[-1][1])} s"))
    out.append(KV(rows))
    ch = charts(ctx.case, ctx.lang, app)
    for cid in ("residuals", "coeffs"):
        c = ch.get(cid)
        if not c:
            continue
        png = (chart_png or {}).get(cid)
        fallback = png is None
        if fallback:
            png = RP.png_chart(c["series"], logy=c["logy"], hlines=c["hlines"])
        cap = c["caption"] + (" " + ctx.t("res_axes") if fallback and cid == "residuals" else "")
        out.append({"t": "img", "png": png, "svg": c["svg"], "caption": cap,
                    "legend": [(s["name"], RP.color(i)) for i, s in enumerate(c["series"])] if fallback else None})
        if cid == "residuals":
            frows = [[f["field"], g(f["first"], 3), g(f["last"], 3), g(f["decades"], 3) if f["decades"] is not None else "—",
                      g(f["target"]) if f.get("target") is not None else "—",
                      "—" if f.get("met") is None else (ctx.t("yes") if f["met"] else ctx.t("no"))] for f in cv.get("fields") or []]
            if frows:
                out.append(TABLE([ctx.t("field"), ctx.t("first"), ctx.t("last"), ctx.t("decades"), ctx.t("target"), ctx.t("met")],
                                 frows, num=(1, 2, 3, 4)))
    mons = cv.get("monitored") or []
    if mons:
        out.append(H(3, ctx.t("monitored")))
        out.append(TABLE([ctx.t("quantity"), ctx.t("last"), ctx.t("win_mean"), ctx.t("drift"), ctx.t("settled")],
                         [[f"{m['name']} ({m['fo']})", g(m["last"], 5), g(m["mean"], 5), f"{m['drift'] * 100:.2g} %",
                           ctx.t("yes") if m["settled"] else ctx.t("no")] for m in mons], num=(1, 2, 3)))
    return out


def _stats(arr):
    a = np.asarray(arr, float)
    if a.ndim == 2:
        a = np.linalg.norm(a, axis=1)
    a = a[np.isfinite(a)]
    if not len(a):
        return None
    return float(a.min()), float(a.max()), float(a.mean())


def sec_results(ctx):
    import results_eng as RE
    t = _latest(ctx)
    ts = _times(ctx.case)
    if not t or (len(ts) <= 1 and t in ("0", "0.orig")):
        return [P(ctx.t("no_results"), "muted")]
    out = [P(ctx.t("res_time", t), "muted")]
    regs = [r for r in _regions(ctx) if r.get("split")]
    if regs:
        rows = []
        for r in regs:
            try:
                m = ctx.cache.mesh(ctx.case, t, r["name"])
                f = ctx.cache.field(ctx.case, t, "T", m, r["name"])
                st = _stats(f.internal)
            except (FileNotFoundError, OSError, ValueError):
                st = None
            kind = ctx.t("solid") if r.get("kind") == "solid" else ctx.t("fluid")
            rows.append([r["name"], kind] + ([g(st[0], 5), g(st[1], 5), g(st[2], 5), g(st[1] - st[0], 4)] if st else ["—"] * 4))
        out.append(H(3, ctx.t("cht_temp")))
        out.append(TABLE([ctx.t("region"), ctx.t("kind"), ctx.t("Tmin"), ctx.t("Tmax"), ctx.t("Tmean"), ctx.t("dT")], rows, num=(2, 3, 4, 5)))
        return out
    try:
        es = RE.summary(ctx.case, t, ctx.cache, ctx.refs)
    except FileNotFoundError:
        return [P(ctx.t("no_mesh"), "muted")]
    fl = es["flow"]
    pu = es.get("pUnit") or "Pa"
    if es.get("kinematicP") and not es["ref"].get("rho"):
        pu = ctx.t("unit_kin")
    if fl.get("inlets") or fl.get("outlets"):
        out.append(H(3, ctx.t("flow_balance")))
        rows = [(ctx.t("inlets"), ", ".join(fl["inlets"]) or "—"), (ctx.t("outlets"), ", ".join(fl["outlets"]) or "—"),
                (ctx.t("q_in"), f"{g(fl.get('Qin'), 5)} m³/s"), (ctx.t("q_out"), f"{g(fl.get('Qout'), 5)} m³/s"),
                (ctx.t("imbalance"), f"{fl['imbalance'] * 100:.3g} %" if fl.get("imbalance") is not None else None),
                (ctx.t("mdot_in"), f"{g(fl.get('mdotIn'), 5)} kg/s" if fl.get("mdotIn") is not None else None)]
        out.append(KV(rows))
    dp = es.get("dp")
    if dp:
        out.append(H(3, ctx.t("dp")))
        out.append(KV([(f"{ctx.t('dp_static')} [{pu}]", g(dp.get("static"), 5)), (f"{ctx.t('dp_total')} [{pu}]", g(dp.get("total"), 5)),
                       (f"{ctx.t('dp_total')}, {ctx.t('dp_flux')} [{pu}]", g(dp.get("totalFlux"), 5))]))
    rows = []
    for r in es["patches"]:
        yp = r.get("yPlus")
        rows.append([r["patch"], r["type"], g(r["area"]), g(r.get("Q"), 4), g(r.get("p"), 4), g(r.get("pt"), 4), g(r.get("Umag"), 4),
                     g(r.get("T"), 5) if r.get("T") is not None else "—", g(yp["avg"], 3) if yp else "—"])
    out.append(H(3, ctx.t("patch_table")))
    out.append(TABLE([ctx.t("patch"), ctx.t("type"), ctx.t("area"), ctx.t("Q"), f"{ctx.t('pavg')} [{pu}]", f"{ctx.t('ptavg')} [{pu}]",
                      ctx.t("Uavg"), ctx.t("Tavg"), "y+"], rows, num=(2, 3, 4, 5, 6, 7, 8)))
    ref = es["ref"]
    split = es.get("openfoamSplit")
    fp = es.get("forcesPreview")
    if fp and "kinematik" in str(fp.get("unit")):
        fp = dict(fp, unit=ctx.t("force_kin"))
    if split or fp:
        out.append(H(3, ctx.t("forces")))
        if split:
            out.append(P(ctx.t("of_forces"), "muted"))
            out.append(TABLE(["", ctx.t("total"), ctx.t("pressure"), ctx.t("viscous")],
                             [["Cd"] + [g(split["Cd"][k], 4) for k in ("total", "pressure", "viscous")],
                              ["Cl"] + [g(split["Cl"][k], 4) for k in ("total", "pressure", "viscous")],
                              [f"F_drag [{fp['unit'] if fp else 'N'}]"] + [g(split["drag"][k], 4) for k in ("total", "pressure", "viscous")]],
                             num=(1, 2, 3)))
        elif fp:
            out.append(P(ctx.t("preview"), "muted"))
            out.append(KV([("Cd", g(fp.get("Cd"), 4)), ("Cl", g(fp.get("Cl"), 4)), ("Cm", g(fp.get("Cm"), 4)),
                           (f"F [{fp.get('unit')}]", vec(fp.get("F")))]))
        out.append(KV([(ctx.t("rho"), f"{g(ref.get('rho'))} kg/m³" if ref.get("rho") else ctx.t("kinematic")),
                       (ctx.t("magU"), f"{g(ref.get('magUInf'))} m/s"), (ctx.t("Aref"), f"{g(ref.get('Aref'))} m²" if ref.get("Aref") else None),
                       (ctx.t("lRef"), f"{g(ref.get('lRef'))} m" if ref.get("lRef") else None),
                       (ctx.t("patches"), ", ".join(ref.get("wallPatches") or []))]))
    if es.get("kinematicP") and not ref.get("rho"):
        out.append(P(ctx.t("note_kin"), "muted"))
    # field statistics
    try:
        mesh = ctx.cache.mesh(ctx.case, t)
        rows = []
        for name in [f for f in _field_files(os.path.join(ctx.case, t)) if f not in PATCH_ONLY][:12]:
            try:
                f = ctx.cache.field(ctx.case, t, name, mesh)
            except (FileNotFoundError, OSError, ValueError):
                continue
            if f.internal is None or not f.cls.startswith("vol") or f.ncomp not in (1, 3):
                continue
            st = _stats(f.internal)
            if st:
                rows.append([name + (" (|·|)" if f.ncomp == 3 else ""), g(st[0], 5), g(st[1], 5), g(st[2], 5)])
        if rows:
            out.append(H(3, ctx.t("field_stats")))
            out.append(TABLE([ctx.t("field"), ctx.t("min"), ctx.t("max"), ctx.t("mean")], rows, num=(1, 2, 3)))
    except FileNotFoundError:
        pass
    return out


# =============================================================================================
# images (snapshots of the 3D view / plots, stored under <case>/.myfoam/report/)
# =============================================================================================

def img_dir(case):
    return os.path.join(case, *IMG_DIR.split("/"))


def _index_path(case):
    return os.path.join(img_dir(case), "images.json")


def list_images(case):
    try:
        with open(_index_path(case), encoding="utf-8") as f:
            items = json.load(f)
    except (OSError, ValueError):
        items = []
    out = [it for it in items if isinstance(it, dict) and os.path.isfile(os.path.join(img_dir(case), str(it.get("file", ""))))]
    return out


def _save_index(case, items):
    os.makedirs(img_dir(case), exist_ok=True)
    tmp = _index_path(case) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _index_path(case))


def decode_png(data):
    """base64 / data URL -> PNG bytes (validated)."""
    if isinstance(data, str):
        if data.startswith("data:"):
            data = data.split(",", 1)[-1]
        try:
            data = base64.b64decode(data, validate=False)
        except (ValueError, TypeError):
            raise ReportError("invalid base64 image")
    if not isinstance(data, (bytes, bytearray)) or RP.png_size(bytes(data)) is None:
        raise ReportError("not a PNG image")
    if len(data) > 40 << 20:
        raise ReportError("image too large")
    return bytes(data)


def add_image(case, data, caption="", kind="view"):
    png = decode_png(data)
    os.makedirs(img_dir(case), exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"img-{stamp}-{int(time.time() * 1000) % 1000:03d}.png"
    k = 1
    while os.path.exists(os.path.join(img_dir(case), name)):
        name = f"img-{stamp}-{k}.png"
        k += 1
    with open(os.path.join(img_dir(case), name), "wb") as f:
        f.write(png)
    w, h = RP.png_size(png)
    items = list_images(case)
    it = {"file": name, "caption": str(caption or "")[:300], "kind": kind if kind in ("view", "plot", "other") else "other",
          "created": time.time(), "w": w, "h": h, "size": len(png)}
    items.append(it)
    _save_index(case, items)
    return it


def _safe_img(name):
    name = os.path.basename(str(name or ""))
    if not re.fullmatch(r"[\w.-]+\.png", name):
        raise ReportError(f"invalid image name: {name}")
    return name


def delete_image(case, name):
    name = _safe_img(name)
    p = os.path.join(img_dir(case), name)
    if os.path.isfile(p):
        os.remove(p)
    _save_index(case, [it for it in list_images(case) if it.get("file") != name])
    return list_images(case)


def set_caption(case, name, caption):
    name = _safe_img(name)
    items = list_images(case)
    for it in items:
        if it.get("file") == name:
            it["caption"] = str(caption or "")[:300]
    _save_index(case, items)
    return items


def read_image(case, name):
    with open(os.path.join(img_dir(case), _safe_img(name)), "rb") as f:
        return f.read()


def sec_images(ctx, files=None):
    items = list_images(ctx.case)
    if files is not None:
        order = {f: i for i, f in enumerate(files)}
        items = sorted([it for it in items if it["file"] in order], key=lambda it: order[it["file"]])
    if not items:
        return [P(ctx.t("no_images"), "muted")]
    out = []
    for it in items:
        try:
            png = read_image(ctx.case, it["file"])
        except (OSError, ReportError):
            continue
        out.append({"t": "img", "png": png, "svg": None, "caption": it.get("caption") or ""})
    return out


# =============================================================================================
# build
# =============================================================================================

def build(ctx, sections=None, title=None, author=None, notes=None, images=None, chart_png=None):
    """Document blocks of the report."""
    sections = [s for s in (sections or SECTIONS) if s in SECTIONS]
    s = ctx.summary()
    doc = {"title": title or f"{ctx.t('doc_title')}: {s.get('name')}", "case": s.get("name"), "lang": ctx.lang,
           "meta": [(ctx.t("case"), s.get("name")), (ctx.t("generated"), _dt.datetime.now().strftime("%Y-%m-%d %H:%M")),
                    (ctx.t("solver"), s.get("application") or "—"), ("OpenFOAM", str(ctx.env.get("version") or "—")),
                    ("myFoam", ctx.version or "—")] + ([(ctx.t("by"), author)] if author else []),
           "sections": []}
    funcs = {"info": sec_info, "mesh": sec_mesh, "bc": sec_bc, "props": sec_props, "numerics": sec_numerics,
             "convergence": lambda c: sec_convergence(c, chart_png), "results": sec_results,
             "images": lambda c: sec_images(c, images)}
    if notes and str(notes).strip():
        doc["sections"].append({"id": "notes", "title": ctx.t("notes"), "blocks": [P(x) for x in str(notes).strip().split("\n") if x.strip()]})
    for sid in sections:
        try:
            blocks = funcs[sid](ctx)
        except Exception as e:  # noqa  (a broken section never stops the report)
            import traceback
            traceback.print_exc()
            blocks = [P(ctx.t("section_failed", f"{type(e).__name__}: {e}"), "error")]
        doc["sections"].append({"id": sid, "title": ctx.t("sec_" + sid), "blocks": blocks})
    # figure numbers
    n = 0
    for sec in doc["sections"]:
        for b in sec["blocks"]:
            if b["t"] == "img":
                n += 1
                b["num"] = n
                b["label"] = ctx.t("figure", n)
    return doc


# =============================================================================================
# HTML
# =============================================================================================

CSS = """
*{box-sizing:border-box}
body{font-family:"Segoe UI",Calibri,Arial,Helvetica,sans-serif;font-size:10.5pt;color:#1f2937;margin:0;background:#f3f4f6}
.page{max-width:900px;margin:24px auto;background:#fff;padding:36px 48px;box-shadow:0 1px 4px rgba(0,0,0,.12)}
h1{font-size:22pt;margin:0 0 6px;color:#1e3a5f}
h2{font-size:15pt;margin:28px 0 10px;padding-bottom:4px;border-bottom:2px solid #1e3a5f;color:#1e3a5f}
h3{font-size:12pt;margin:18px 0 6px;color:#1e3a5f}
h4{font-size:11pt;margin:12px 0 4px;color:#374151}
p{margin:6px 0;line-height:1.45}
.muted{color:#6b7280;font-size:9.5pt}
.box{padding:8px 12px;border-radius:4px;border-left:4px solid}
.ok{background:#ecfdf3;border-color:#16a34a}.warn{background:#fffbeb;border-color:#d97706}.error{background:#fef2f2;border-color:#dc2626}
table{border-collapse:collapse;width:100%;margin:6px 0 10px;font-size:9.5pt;page-break-inside:auto}
th,td{border:1px solid #d1d5db;padding:3px 6px;text-align:left;vertical-align:top}
th{background:#e5e7eb;font-weight:600}
tr{page-break-inside:avoid}
td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
table.kv td:first-child{width:32%;color:#374151;background:#f9fafb}
figure{margin:12px 0;text-align:center;page-break-inside:avoid}
figure img,figure svg{max-width:100%;height:auto;border:1px solid #e5e7eb}
figcaption{font-size:9pt;color:#4b5563;margin-top:4px}
.meta{margin:4px 0 16px}
.toc{columns:2;font-size:10pt;margin:0 0 8px;padding-left:20px}
.toc a{color:#1e3a5f;text-decoration:none}
.lg{display:inline-block;margin:0 10px 0 0;font-size:9pt}.lg i{display:inline-block;width:18px;height:3px;vertical-align:middle;margin-right:4px}
@media print{body{background:#fff}.page{box-shadow:none;margin:0;max-width:none;padding:0}h2{page-break-after:avoid}h3{page-break-after:avoid}}
@page{size:A4;margin:16mm 15mm}
"""


def _he(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def _html_blocks(blocks):
    o = []
    for b in blocks:
        t = b["t"]
        if t in ("h1", "h2", "h3", "h4"):
            lvl = int(t[1])
            o.append(f"<h{lvl}>{_he(b['text'])}</h{lvl}>")
        elif t == "p":
            st = b.get("style")
            cls = f' class="box {st}"' if st in ("ok", "warn", "error") else (' class="muted"' if st == "muted" else "")
            o.append(f"<p{cls}>{_he(b['text'])}</p>")
        elif t == "kv":
            if not b["rows"]:
                continue
            o.append('<table class="kv">' + "".join(f"<tr><td>{_he(k)}</td><td>{_he(v)}</td></tr>" for k, v in b["rows"]) + "</table>")
        elif t == "table":
            num = b.get("num") or set()
            o.append("<table><thead><tr>" + "".join(f"<th>{_he(x)}</th>" for x in b["head"]) + "</tr></thead><tbody>")
            for r in b["rows"]:
                o.append("<tr>" + "".join(f'<td class="num">{_he(x)}</td>' if i in num else f"<td>{_he(x)}</td>" for i, x in enumerate(r)) + "</tr>")
            o.append("</tbody></table>")
        elif t == "img":
            if b.get("svg"):
                body = b["svg"]
            elif b.get("png"):
                body = f'<img alt="{_he(b.get("caption"))}" src="data:image/png;base64,{base64.b64encode(b["png"]).decode()}">'
            else:
                continue
            cap = f"{b.get('label', '')}: {b.get('caption') or ''}".strip(": ")
            o.append(f"<figure>{body}<figcaption>{_he(cap)}</figcaption></figure>")
    return "\n".join(o)


def render_html(doc):
    lang = doc.get("lang", "tr")
    o = [f'<!DOCTYPE html>\n<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
         f"<title>{_he(doc['title'])}</title><meta name=\"generator\" content=\"myFoam\"><style>{CSS}</style></head><body><div class=\"page\">",
         f"<h1>{_he(doc['title'])}</h1>",
         '<table class="kv meta">' + "".join(f"<tr><td>{_he(k)}</td><td>{_he(v)}</td></tr>" for k, v in doc["meta"]) + "</table>"]
    if len(doc["sections"]) > 1:
        o.append(f"<h3>{_he(TXT[lang]['contents'])}</h3><ol class=\"toc\">" +
                 "".join(f'<li><a href="#s-{_he(s["id"])}">{_he(s["title"])}</a></li>' for s in doc["sections"]) + "</ol>")
    for s in doc["sections"]:
        o.append(f'<h2 id="s-{_he(s["id"])}">{_he(s["title"])}</h2>')
        o.append(_html_blocks(s["blocks"]))
    o.append("</div></body></html>\n")
    return scrub("\n".join(o))


# =============================================================================================
# DOCX (WordprocessingML, standard library only)
# =============================================================================================

NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
PAGE_W = 11906      # A4, twips
PAGE_H = 16838
MARGIN = 1134       # 2 cm
TEXT_W = PAGE_W - 2 * MARGIN
EMU_PER_PX = 9525   # 96 dpi
MAX_IMG_EMU = int(TEXT_W / 1440 * 914400)


def _x(s):
    return _xesc(_BAD_XML.sub("", str(s if s is not None else "")))


def _run(text, bold=False, color=None, size=None, italic=False):
    rpr = ""
    if bold or color or size or italic:
        rpr = "<w:rPr>" + ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "") + \
              (f'<w:color w:val="{color}"/>' if color else "") + (f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>' if size else "") + "</w:rPr>"
    parts = str(text if text is not None else "").split("\n")
    body = '<w:br/>'.join(f'<w:t xml:space="preserve">{_x(p)}</w:t>' for p in parts)
    return f"<w:r>{rpr}{body}</w:r>"


def _para(text="", style=None, runs=None, align=None, shade=None, border=None, keep_next=False):
    ppr = ""
    if style or align or shade or border or keep_next:
        ppr = "<w:pPr>" + (f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:keepNext/>" if keep_next else "") + \
              (f'<w:pBdr><w:left w:val="single" w:sz="24" w:space="6" w:color="{border}"/></w:pBdr>' if border else "") + \
              (f'<w:shd w:val="clear" w:color="auto" w:fill="{shade}"/>' if shade else "") + \
              (f'<w:jc w:val="{align}"/>' if align else "") + "</w:pPr>"
    return f"<w:p>{ppr}{runs if runs is not None else (_run(text) if text else '')}</w:p>"


def _col_widths(head, rows, total=TEXT_W):
    n = len(head)
    if n == 0:
        return []
    CH, PAD = 95, 190          # twips per character of 8.5 pt table text (bold header), cell margins
    cols = [[str(head[i])] + [str(r[i]) if i < len(r) else "" for r in rows[:200]] for i in range(n)]
    # a column is at least as wide as its longest word (no "patc|h" breaks), the rest goes by text length
    mins = [min(max([len(w) for s in c for w in s.split()] + [3]), 24) * CH + PAD for c in cols]
    want = [min(max(max(len(s) for s in c), 4), 40) * CH + PAD for c in cols]
    if sum(mins) >= total:
        k = total / sum(mins)
        return [int(m * k) for m in mins]
    extra = total - sum(mins)
    gain = [max(0, w - m) for w, m in zip(want, mins)]
    g = sum(gain)
    if g >= extra:
        w = [m + extra * x / g for m, x in zip(mins, gain)]
    else:
        rest = extra - g
        sw = sum(want)
        w = [wn + rest * wn / sw for wn in want]
    return [int(x) for x in w]


def _table(head, rows, num=(), kv=False):
    widths = _col_widths(head if head else ["", ""], rows) if not kv else [int(TEXT_W * 0.34), TEXT_W - int(TEXT_W * 0.34)]
    o = ['<w:tbl><w:tblPr><w:tblStyle w:val="ReportTable"/><w:tblW w:w="5000" w:type="pct"/>'
         '<w:tblLayout w:type="fixed"/><w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/></w:tblPr>',
         "<w:tblGrid>" + "".join(f'<w:gridCol w:w="{w}"/>' for w in widths) + "</w:tblGrid>"]

    def cell(txt, w, header=False, right=False, fill=None):
        tcpr = f'<w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>' + (f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else "") + "</w:tcPr>"
        return f"<w:tc>{tcpr}{_para(runs=_run(txt, bold=header), style='TableText', align='right' if right else None)}</w:tc>"
    if head and not kv:
        o.append('<w:tr><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>' + "".join(cell(h, widths[i], True, fill="E5E7EB") for i, h in enumerate(head)) + "</w:tr>")
    for r in rows:
        cells = []
        for i in range(len(widths)):
            v = r[i] if i < len(r) else ""
            cells.append(cell(v, widths[i], right=(i in num), fill="F3F4F6" if kv and i == 0 else None))
        o.append('<w:tr><w:trPr><w:cantSplit/></w:trPr>' + "".join(cells) + "</w:tr>")
    o.append("</w:tbl>")
    o.append(_para(style="Spacer"))
    return "".join(o)


def _drawing(rid, pid, name, cx, cy):
    return (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
            f'<wp:effectExtent l="0" t="0" r="0" b="0"/><wp:docPr id="{pid}" name="{_x(name)}"/>'
            '<wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/></wp:cNvGraphicFramePr>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:nvPicPr><pic:cNvPr id="{pid}" name="{_x(name)}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')


STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/><w:sz w:val="20"/><w:szCs w:val="20"/><w:lang w:val="{LANG}" w:eastAsia="{LANG}" w:bidi="ar-SA"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:after="80" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:spacing w:after="160"/></w:pPr><w:rPr><w:b/><w:color w:val="1E3A5F"/><w:sz w:val="44"/><w:szCs w:val="44"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:qFormat/><w:pPr><w:keepNext/><w:keepLines/><w:pBdr><w:bottom w:val="single" w:sz="12" w:space="2" w:color="1E3A5F"/></w:pBdr><w:spacing w:before="360" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:color w:val="1E3A5F"/><w:sz w:val="30"/><w:szCs w:val="30"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:unhideWhenUsed/><w:qFormat/><w:pPr><w:keepNext/><w:keepLines/><w:spacing w:before="240" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:color w:val="1E3A5F"/><w:sz w:val="24"/><w:szCs w:val="24"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:unhideWhenUsed/><w:qFormat/><w:pPr><w:keepNext/><w:keepLines/><w:spacing w:before="160" w:after="60"/><w:outlineLvl w:val="2"/></w:pPr><w:rPr><w:b/><w:color w:val="374151"/><w:sz w:val="21"/><w:szCs w:val="21"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="caption"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="35"/><w:unhideWhenUsed/><w:qFormat/><w:pPr><w:jc w:val="center"/><w:spacing w:after="200"/></w:pPr><w:rPr><w:i/><w:color w:val="4B5563"/><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr></w:style>
<w:style w:type="paragraph" w:customStyle="1" w:styleId="Muted"><w:name w:val="Muted"/><w:basedOn w:val="Normal"/><w:rPr><w:color w:val="6B7280"/><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr></w:style>
<w:style w:type="paragraph" w:customStyle="1" w:styleId="TableText"><w:name w:val="Table Text"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:rPr><w:sz w:val="17"/><w:szCs w:val="17"/></w:rPr></w:style>
<w:style w:type="paragraph" w:customStyle="1" w:styleId="Spacer"><w:name w:val="Spacer"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:before="0" w:after="60" w:line="120" w:lineRule="exact"/></w:pPr><w:rPr><w:sz w:val="8"/></w:rPr></w:style>
<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:uiPriority w:val="99"/><w:semiHidden/><w:unhideWhenUsed/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
<w:style w:type="table" w:customStyle="1" w:styleId="ReportTable"><w:name w:val="Report Table"/><w:basedOn w:val="TableNormal"/><w:tblPr><w:tblBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="C7CCD4"/><w:left w:val="single" w:sz="4" w:space="0" w:color="C7CCD4"/><w:bottom w:val="single" w:sz="4" w:space="0" w:color="C7CCD4"/><w:right w:val="single" w:sz="4" w:space="0" w:color="C7CCD4"/><w:insideH w:val="single" w:sz="4" w:space="0" w:color="C7CCD4"/><w:insideV w:val="single" w:sz="4" w:space="0" w:color="C7CCD4"/></w:tblBorders><w:tblCellMar><w:top w:w="28" w:type="dxa"/><w:left w:w="72" w:type="dxa"/><w:bottom w:w="28" w:type="dxa"/><w:right w:w="72" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
</w:styles>
"""

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Default Extension="png" ContentType="image/png"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>
"""

ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>
"""

SETTINGS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:defaultTabStop w:val="708"/><w:characterSpacingControl w:val="doNotCompress"/><w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>
"""


def render_docx(doc, path):
    """Write the report as a .docx file (returns the path)."""
    lang = doc.get("lang", "tr")
    media = []          # (zip name, bytes)
    rels = [('rIdStyles', "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles", "styles.xml"),
            ('rIdSettings', "http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings", "settings.xml")]
    body = [_para(doc["title"], style="Title"), _table(None, [[k, v] for k, v in doc["meta"]], kv=True)]
    pid = 0

    def blocks_xml(blocks):
        nonlocal pid
        o = []
        for b in blocks:
            t = b["t"]
            if t in ("h1", "h2", "h3", "h4"):
                lvl = {"h1": 1, "h2": 1, "h3": 2, "h4": 3}[t]
                o.append(_para(b["text"], style=f"Heading{lvl}"))
            elif t == "p":
                st = b.get("style")
                if st in ("ok", "warn", "error"):
                    fill, line = {"ok": ("ECFDF3", "16A34A"), "warn": ("FFFBEB", "D97706"), "error": ("FEF2F2", "DC2626")}[st]
                    o.append(_para(b["text"], shade=fill, border=line))
                else:
                    o.append(_para(b["text"], style="Muted" if st == "muted" else None))
            elif t == "kv":
                if b["rows"]:
                    o.append(_table(None, [[k, v] for k, v in b["rows"]], kv=True))
            elif t == "table":
                o.append(_table(b["head"], b["rows"], b.get("num") or ()))
            elif t == "img":
                png = b.get("png")
                sz = RP.png_size(png) if png else None
                if not sz:
                    continue
                pid += 1
                name = f"image{pid}.png"
                rid = f"rIdImg{pid}"
                media.append((f"word/media/{name}", png))
                rels.append((rid, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image", f"media/{name}"))
                w, h = sz
                cx = min(MAX_IMG_EMU, w * EMU_PER_PX)
                cy = int(cx * h / max(w, 1))
                maxh = int(0.55 * (PAGE_H - 2 * MARGIN) / 1440 * 914400)
                if cy > maxh:
                    cx, cy = int(cx * maxh / cy), maxh
                o.append(_para(runs=_drawing(rid, pid, name, int(cx), int(cy)), align="center", keep_next=True))
                if b.get("legend"):
                    runs = "".join(_run("━━ ", color=c.lstrip("#").upper(), bold=True) + _run(f"{n}    ") for n, c in b["legend"])
                    o.append(_para(runs=runs, align="center"))
                cap = f"{b.get('label', '')}: {b.get('caption') or ''}".strip(": ")
                o.append(_para(cap, style="Caption"))
        return o

    for s in doc["sections"]:
        body.append(_para(s["title"], style="Heading1"))
        body += blocks_xml(s["blocks"])
    sect = (f'<w:sectPr><w:pgSz w:w="{PAGE_W}" w:h="{PAGE_H}"/>'
            f'<w:pgMar w:top="{MARGIN}" w:right="{MARGIN}" w:bottom="{MARGIN}" w:left="{MARGIN}" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>')
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                f'<w:document xmlns:w="{NS_W}" xmlns:r="{NS_R}" '
                'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                "<w:body>" + "".join(body) + sect + "</w:body></w:document>")
    doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(f'<Relationship Id="{i}" Type="{t}" Target="{tg}"/>' for i, t, tg in rels) + "</Relationships>")
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f"<dc:title>{_x(doc['title'])}</dc:title><dc:creator>myFoam</dc:creator><dc:language>{'en-US' if lang == 'en' else 'tr-TR'}</dc:language>"
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified>'
            "</cp:coreProperties>")
    app = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
           'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><Application>myFoam</Application></Properties>')
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", ROOT_RELS)
        z.writestr("docProps/core.xml", scrub(core))
        z.writestr("docProps/app.xml", app)
        z.writestr("word/document.xml", scrub(document))
        z.writestr("word/styles.xml", STYLES_XML.replace("{LANG}", "en-US" if lang == "en" else "tr-TR"))
        z.writestr("word/settings.xml", SETTINGS_XML)
        z.writestr("word/_rels/document.xml.rels", doc_rels)
        for name, data in media:
            z.writestr(name, data, compress_type=zipfile.ZIP_STORED)
    os.replace(tmp, path)
    return path


# =============================================================================================
# files
# =============================================================================================

def out_dir(case):
    return os.path.join(case, OUT_DIR)


def list_reports(case):
    d = out_dir(case)
    if not os.path.isdir(d):
        return []
    out = []
    for f in os.listdir(d):
        p = os.path.join(d, f)
        if os.path.isfile(p) and f.lower().endswith((".html", ".docx")):
            out.append({"file": f, "path": f"{OUT_DIR}/{f}", "size": os.path.getsize(p), "mtime": os.path.getmtime(p),
                        "kind": "docx" if f.lower().endswith(".docx") else "html"})
    out.sort(key=lambda x: -x["mtime"])
    return out


def safe_report(name):
    name = os.path.basename(str(name or ""))
    if not re.fullmatch(r"[\w.() -]+\.(html|docx)", name, re.I):
        raise ReportError(f"invalid report name: {name}")
    return name


def generate(ctx, formats=("html", "docx"), base=None, **kw):
    """Build the report and write the requested formats into <case>/report/. Returns [{file, path, size, kind}]."""
    doc = build(ctx, **kw)
    os.makedirs(out_dir(ctx.case), exist_ok=True)
    stem = base or (f"{doc['case']}-" + ("report" if ctx.lang == "en" else "rapor") + "-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    stem = re.sub(r"[^\w.() -]+", "_", stem)[:120]
    files = []
    if "html" in formats:
        p = os.path.join(out_dir(ctx.case), stem + ".html")
        txt = render_html(doc)
        with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        os.replace(p + ".tmp", p)
        files.append(p)
    if "docx" in formats:
        p = os.path.join(out_dir(ctx.case), stem + ".docx")
        render_docx(doc, p)
        files.append(p)
    res = [{"file": os.path.basename(p), "path": f"{OUT_DIR}/{os.path.basename(p)}", "size": os.path.getsize(p),
            "kind": os.path.splitext(p)[1][1:]} for p in files]
    return res, doc
