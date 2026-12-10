"""OpenFOAM post-processing functions without writing dictionaries ("Son İşlem Fonksiyonları" panel).

* CATALOG / GROUPS      — every supported function: parameter form (types, defaults, units, help), the fields it
                          needs, whether it runs inside the solver (`<solver> -postProcess`: it needs the
                          turbulence / thermo model) or with the `postProcess` utility, and what it produces.
* clean(fn, ctx)        — validates one configured function ({id, kind, name, enabled, params}); raises PostError.
* render(fn, ctx)       — function-object dictionaries {foName: {...}} (JSON tree for foamdict) of one function.
* plan(case, fns, opt)  — writes system/myFoamPost (utility) and system/myFoamPostSolver (solver) and returns the
                          job steps: solver step first (its outputs can feed the utility functions), then postProcess,
                          optional reconstructPar for decomposed-only cases, then the collector step.
* collect(case, ...)    — what a run produced: new/updated volume fields per time, postProcessing tables (with
                          last / mean values), sets, probes, VTK surfaces / streamlines, histograms, failed steps.
* load / save           — the per-case function list (<case>/.myfoam/post.json).

Native-Windows rules kept here: no regex keys in generated dictionaries (the mingw runtime crashes on the second
regex it evaluates), no coded function objects, `libs (name)` with plain library names.
"""
from __future__ import annotations

import gzip
import json
import math
import os
import re
import time

import foamdict as fd

POST_DICT = "system/myFoamPost"
SOLVER_DICT = "system/myFoamPostSolver"
STATE_FILE = os.path.join(".myfoam", "post.json")
LAST_FILE = os.path.join(".myfoam", "post-last.json")


class PostError(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------
# catalog
# ---------------------------------------------------------------------------------------------------------------

def P(k, label, typ, default=None, unit=None, help=None, **kw):
    d = {"k": k, "label": label, "type": typ, "def": default}
    if unit:
        d["unit"] = unit
    if help:
        d["help"] = help
    d.update(kw)
    return d


GROUPS = [
    {"id": "fields", "label": "Türetilmiş alanlar",
     "help": "Hız ve basınçtan yeni hacim alanları üretir; zaman klasörlerine yazılır ve Sonuçlar panelinde görünür."},
    {"id": "wall", "label": "Duvar ve ısı büyüklükleri",
     "help": "Türbülans/ısıl modele ihtiyaç duyar: çözücü '-postProcess' kipinde çalıştırılır."},
    {"id": "forces", "label": "Kuvvetler",
     "help": "Seçili duvarlardaki basınç ve viskoz kuvvetler, katsayılar (Cd, Cl, Cm)."},
    {"id": "stats", "label": "İntegraller ve istatistikler",
     "help": "Debi, yüzey/hacim ortalamaları, basınç düşümü, min/maks, histogram, zaman ortalaması."},
    {"id": "sampling", "label": "Örnekleme",
     "help": "Noktalarda (prob), çizgiler boyunca (grafik) veya yüzeylerde (VTK) değer okuma."},
    {"id": "viz", "label": "Görselleştirme (3B)",
     "help": "Akım çizgileri, eş-değer yüzeyleri ve kesit düzlemleri; VTK olarak yazılır, 3B görünümde açılır."},
    {"id": "any", "label": "Herhangi bir OpenFOAM fonksiyonu",
     "help": "postProcess -func ile kurulu OpenFOAM'un yapılandırılmış fonksiyonlarından birini çalıştırır."},
]

_U = P("U", "Hız alanı", "field", "U", cls="vector")
_FIELDS_UP = P("fields", "Alanlar", "fields", ["U", "p"], help="Örneklenecek / yazılacak alanlar.")
_PATCHES_WALL = P("patches", "Yamalar", "patches", None, help="Boş bırakılırsa tüm duvar yamaları.", wall=True)
_RHO = P("rho", "Yoğunluk", "select", "rhoInf", opts=[["rhoInf", "rhoInf (sıkıştırılamaz: sabit ρ∞)"], ["rho", "rho (alan)"]],
         help="Sıkıştırılamaz çözücülerde basınç kinematiktir (p/ρ): rhoInf ile gerçek yoğunluk verilir.")
_RHOINF = P("rhoInf", "ρ∞", "scalar", 1.225, unit="kg/m³", when={"rho": "rhoInf"})

CATALOG = [
    # ---- derived fields -------------------------------------------------------------------------------------
    {"id": "mag", "group": "fields", "label": "Büyüklük |a|", "mode": "utility", "produces": "field",
     "help": "Bir alanın büyüklüğü, ör. hız büyüklüğü mag(U).", "out": "mag(<alan>)",
     "params": [P("field", "Alan", "field", "U")]},
    {"id": "components", "group": "fields", "label": "Bileşenler (x, y, z)", "mode": "utility", "produces": "field",
     "help": "Vektör/tensör alanını bileşenlerine ayırır (Ux, Uy, Uz).", "out": "<alan>x, <alan>y, <alan>z",
     "params": [P("field", "Alan", "field", "U", cls="vector")]},
    {"id": "grad", "group": "fields", "label": "Gradyan ∇a", "mode": "utility", "produces": "field",
     "help": "Skaler alanın gradyanı (vektör) veya vektör alanın gradyanı (tensör).", "out": "grad(<alan>)",
     "params": [P("field", "Alan", "field", "p")]},
    {"id": "div", "group": "fields", "label": "Diverjans ∇·a", "mode": "utility", "produces": "field",
     "help": "Akı (phi) veya vektör alanın diverjansı; süreklilik denetimi için div(phi).", "out": "div(<alan>)",
     "params": [P("field", "Alan", "field", "phi", help="phi: yüz akısı (yüzey alanı), U: hacim alanı.")]},
    {"id": "vorticity", "group": "fields", "label": "Girdaplılık ω = ∇×U", "mode": "utility", "produces": "field",
     "help": "Hız alanının rotasyoneli.", "out": "vorticity", "params": [_U]},
    {"id": "Q", "group": "fields", "label": "Q-kriteri", "mode": "utility", "produces": "field",
     "help": "Girdap yapılarını gösterir: Q > 0 dönmenin şekil değiştirmeye baskın olduğu bölgeler.", "out": "Q",
     "params": [_U]},
    {"id": "Lambda2", "group": "fields", "label": "λ2 kriteri", "mode": "utility", "produces": "field",
     "help": "Girdap çekirdekleri λ2 < 0 bölgeleridir (Jeong–Hussain).", "out": "Lambda2", "params": [_U]},
    {"id": "enstrophy", "group": "fields", "label": "Enstrofi ½|ω|²", "mode": "utility", "produces": "field",
     "help": "Girdaplılık büyüklüğünün karesinin yarısı.", "out": "enstrophy", "params": [_U]},
    {"id": "flowType", "group": "fields", "label": "Akış tipi", "mode": "utility", "produces": "field",
     "help": "-1 saf dönme, 0 basit kayma, 1 saf uzama.", "out": "flowType", "params": [_U]},
    {"id": "streamFunction", "group": "fields", "label": "Akım fonksiyonu ψ (2B)", "mode": "utility", "produces": "field",
     "help": "İki boyutlu akışlarda akım fonksiyonu (nokta alanı).", "out": "streamFunction",
     "params": [P("phi", "Akı alanı", "field", "phi", cls="surface")]},
    {"id": "CourantNo", "group": "fields", "label": "Courant sayısı", "mode": "utility", "produces": "field",
     "help": "Hücre Courant sayısı Co = |U|Δt/Δx (yüz akısından).", "out": "Co",
     "params": [P("phi", "Akı alanı", "field", "phi", cls="surface")]},
    {"id": "PecletNo", "group": "fields", "label": "Peclet sayısı", "mode": "solver", "produces": "field",
     "help": "Yüz Peclet sayısı (taşınım/yayınım); viskoziteyi modelden okur.", "out": "Pe",
     "params": [P("phi", "Akı alanı", "field", "phi", cls="surface")]},
    {"id": "MachNo", "group": "fields", "label": "Mach sayısı", "mode": "solver", "produces": "field",
     "help": "Yalnızca sıkıştırılabilir (termofiziksel modelli) çözücüler.", "out": "Ma", "needsThermo": True,
     "params": [_U]},
    {"id": "pressure", "group": "fields", "label": "Basınç: statik/toplam, Cp/Cp0", "mode": "utility", "produces": "field",
     "help": "Statik veya toplam basınç ve basınç katsayıları; kinematik basınç rhoInf ile ölçeklenir.",
     "out": "static(p), total(p), static(p)_coeff …",
     "params": [P("mode", "Hesap", "select", "staticCoeff",
                  opts=[["static", "Statik basınç"], ["total", "Toplam basınç p0 = p + ½ρ|U|²"],
                        ["staticCoeff", "Basınç katsayısı Cp"], ["totalCoeff", "Toplam basınç katsayısı Cp0"],
                        ["isentropic", "İzantropik basınç (sıkıştırılabilir)"]]),
                P("field", "Basınç alanı", "field", "p", cls="scalar"), _U, _RHO, _RHOINF,
                P("pRef", "Referans basınç pRef", "scalar", 0, unit="Pa", help="Toplam/statik basınca eklenir."),
                P("pInf", "Serbest akış basıncı p∞", "scalar", 0, unit="Pa", when={"mode": ["staticCoeff", "totalCoeff"]}),
                P("UInf", "Serbest akış hızı U∞", "vector", [10, 0, 0], unit="m/s", when={"mode": ["staticCoeff", "totalCoeff"]})]},
    {"id": "add", "group": "fields", "label": "Toplama a + b", "mode": "utility", "produces": "field",
     "help": "Aynı tipteki alanları toplar.", "out": "add(a,b)",
     "params": [P("fields", "Alanlar (en az 2)", "fields", [], min=2)]},
    {"id": "subtract", "group": "fields", "label": "Çıkarma a − b", "mode": "utility", "produces": "field",
     "help": "İlk alandan diğerlerini çıkarır (aynı tip).", "out": "subtract(a,b)",
     "params": [P("fields", "Alanlar (en az 2)", "fields", [], min=2)]},
    {"id": "exprField", "group": "fields", "label": "İfade ile alan (exprField)", "mode": "utility", "produces": "field",
     "help": "Kendi formülünüzle yeni alan: ör. p + 0.5*magSqr(U), mag(U)/10, pos().x().",
     "out": "<ad>",
     "params": [P("field", "Yeni alan adı", "word", "pTotal"),
                P("expression", "İfade", "expr", "p + 0.5*magSqr(U)",
                  help="OpenFOAM ifade dili: alan adları, + - * /, mag(), magSqr(), sqrt(), pos(), vol(), "
                       "karşılaştırma ve ?: … Tırnak, $, # ve ; kullanılamaz."),
                P("dimensions", "Boyut", "dims", "", help="Boş = boyutsuz. Ör. [0 2 -2 0 0 0 0] (kinematik basınç)."),
                P("readFields", "Okunacak alanlar", "fields", ["U", "p"],
                  help="İfadede geçen alanlar (postProcess kipinde önceden okunur).")]},
    {"id": "writeCellCentres", "group": "fields", "label": "Hücre merkezleri", "mode": "utility", "produces": "field",
     "help": "Hücre merkezlerini alan olarak yazar (C, Cx, Cy, Cz).", "out": "C, Cx, Cy, Cz", "params": []},
    {"id": "writeCellVolumes", "group": "fields", "label": "Hücre hacimleri", "mode": "utility", "produces": "field",
     "help": "Hücre hacimlerini alan olarak yazar (V).", "out": "V", "params": []},
    {"id": "turbulenceFields", "group": "fields", "label": "Türbülans alanları", "mode": "solver", "produces": "field",
     "help": "Türbülans modelinin büyüklüklerini alan olarak yazar (k, ε, ω, νt, νeff, R, I, L …).",
     "out": "turbulenceProperties_k …",
     "params": [P("fields", "Büyüklükler", "multi", ["k", "nut"],
                  opts=[["k", "k"], ["epsilon", "ε (epsilon)"], ["omega", "ω (omega)"], ["nut", "νt (nut)"],
                        ["nuEff", "νeff"], ["nuTilda", "ν̃ (nuTilda)"], ["R", "Reynolds gerilmesi R"],
                        ["devReff", "devReff"], ["L", "Uzunluk ölçeği L"], ["I", "Türbülans yoğunluğu I"],
                        ["mut", "μt (sıkıştırılabilir)"], ["muEff", "μeff (sıkıştırılabilir)"],
                        ["alphat", "αt (sıkıştırılabilir)"], ["alphaEff", "αeff (sıkıştırılabilir)"],
                        ["devRhoReff", "devRhoReff (sıkıştırılabilir)"]])]},
    {"id": "R", "group": "fields", "label": "Reynolds gerilme tensörü R", "mode": "solver", "produces": "field",
     "help": "Türbülans modelinden Reynolds gerilmesi (simetrik tensör).", "out": "turbulenceProperties_R",
     "params": []},
    # ---- wall --------------------------------------------------------------------------------------------------
    {"id": "yPlus", "group": "wall", "label": "y+", "mode": "solver", "produces": "field",
     "help": "Duvardaki ilk hücrenin boyutsuz uzaklığı; duvar fonksiyonu için 30–300, düşük-Re için ≈1.",
     "out": "yPlus (+ yPlus.dat tablo)", "params": []},
    {"id": "wallShearStress", "group": "wall", "label": "Duvar kayma gerilmesi τw", "mode": "solver", "produces": "field",
     "help": "Duvar kayma gerilmesi vektörü (sıkıştırılamazda kinematik, m²/s²).",
     "out": "wallShearStress (+ tablo)", "params": [_PATCHES_WALL]},
    {"id": "wallHeatFlux", "group": "wall", "label": "Duvar ısı akısı q", "mode": "solver", "produces": "field",
     "help": "Duvarlardaki ısı akısı [W/m²]; termofiziksel model gerekir.", "out": "wallHeatFlux (+ tablo)",
     "needsThermo": True, "params": [_PATCHES_WALL, P("qr", "Işınım akısı alanı", "word", "qr",
                                                      help="Işınım yoksa olduğu gibi bırakın.")]},
    {"id": "heatTransferCoeff", "group": "wall", "label": "Isı taşınım katsayısı h", "mode": "solver", "produces": "field",
     "help": "h = q / (Tw − Tref) seçili yamalarda; termofiziksel model gerekir.", "out": "heatTransferCoeff(T)",
     "needsThermo": True,
     "params": [P("field", "Sıcaklık alanı", "field", "T", cls="scalar"), _PATCHES_WALL,
                P("htcModel", "Model", "select", "fixedReferenceTemperature",
                  opts=[["fixedReferenceTemperature", "Sabit referans sıcaklık Tref"],
                        ["localReferenceTemperature", "Yerel (komşu hücre) sıcaklığı"]]),
                P("TRef", "Tref", "scalar", 293.15, unit="K", when={"htcModel": "fixedReferenceTemperature"})]},
    # ---- forces ------------------------------------------------------------------------------------------------
    {"id": "forces", "group": "forces", "label": "Kuvvet ve moment", "mode": "solver", "produces": "table",
     "help": "Seçili yamalardaki basınç + viskoz kuvvet ve moment [N, N·m].", "out": "force.dat, moment.dat",
     "params": [_PATCHES_WALL, _RHO, _RHOINF, P("CofR", "Moment merkezi", "vector", [0, 0, 0], unit="m"),
                P("pRef", "Referans basınç", "scalar", 0, unit="Pa")]},
    {"id": "forceCoeffs", "group": "forces", "label": "Kuvvet katsayıları Cd, Cl, Cm", "mode": "solver", "produces": "table",
     "help": "Sürükleme/kaldırma/moment katsayıları; referans hız, alan ve uzunluk gerekir.", "out": "coefficient.dat",
     "params": [_PATCHES_WALL,
                P("magUInf", "|U∞|", "scalar", 10, unit="m/s"),
                P("Aref", "Referans alan Aref", "scalar", 1, unit="m²", help="Sürükleme için ön kesit alanı, kanat için kanat alanı."),
                P("lRef", "Referans uzunluk lRef", "scalar", 1, unit="m", help="Moment katsayıları için (ör. veter)."),
                P("dragDir", "Sürükleme yönü", "vector", [1, 0, 0]),
                P("liftDir", "Kaldırma yönü", "vector", [0, 1, 0], help="Sürükleme yönüne dik olmalı."),
                P("CofR", "Moment merkezi", "vector", [0, 0, 0], unit="m"),
                _RHO, P("rhoInf", "ρ∞", "scalar", 1.225, unit="kg/m³"),
                P("coefficients", "Katsayılar", "multi", ["Cd", "Cl", "CmPitch"],
                  opts=[["Cd", "Cd"], ["Cl", "Cl"], ["Cs", "Cs (yan kuvvet)"], ["CmPitch", "Cm (yunuslama)"],
                        ["CmRoll", "Cm (yuvarlanma)"], ["CmYaw", "Cm (sapma)"]])]},
    # ---- integrals and statistics ------------------------------------------------------------------------------
    {"id": "surfaceFieldValue", "group": "stats", "label": "Yama değeri (debi, ortalama, min/maks)", "mode": "utility",
     "produces": "table", "help": "Her yama için ayrı: phi + toplam = debi; alan-ağırlıklı ortalama; min/maks.",
     "out": "surfaceFieldValue.dat (yama başına)",
     "params": [P("patches", "Yamalar", "patches", None, help="Seçilen her yama için ayrı bir tablo yazılır.", flow=True),
                P("operation", "İşlem", "select", "sum",
                  opts=[["sum", "Toplam (phi ile debi)"], ["areaAverage", "Alan-ağırlıklı ortalama"],
                        ["weightedAreaAverage", "Debi-ağırlıklı alan ortalaması (phi)"],
                        ["areaIntegrate", "Alan integrali"], ["average", "Aritmetik ortalama"], ["min", "Minimum"],
                        ["max", "Maksimum"], ["sumMag", "|toplam|"], ["areaNormalIntegrate", "Normal integral (vektör)"],
                        ["uniformity", "Düzgünlük indeksi"], ["CoV", "Değişim katsayısı"]]),
                P("fields", "Alanlar", "fields", ["phi"], help="Debi için phi; ortalama için p, U, T …")]},
    {"id": "volFieldValue", "group": "stats", "label": "Hacim değeri (ortalama, integral)", "mode": "utility",
     "produces": "table", "help": "Tüm alan veya bir hücre bölgesi üzerinde hacim ortalaması / integrali.",
     "out": "volFieldValue.dat",
     "params": [P("operation", "İşlem", "select", "volAverage",
                  opts=[["volAverage", "Hacim-ağırlıklı ortalama"], ["volIntegrate", "Hacim integrali"],
                        ["average", "Aritmetik ortalama"], ["sum", "Toplam"], ["min", "Minimum"], ["max", "Maksimum"],
                        ["CoV", "Değişim katsayısı"]]),
                P("fields", "Alanlar", "fields", ["p", "U"]),
                P("zone", "Hücre bölgesi", "zone", "", help="Boş = tüm hacim.")]},
    {"id": "pressureDrop", "group": "stats", "label": "Basınç düşümü (iki yama arası)", "mode": "utility",
     "produces": "table", "help": "Yama 1 ortalaması − yama 2 ortalaması (multiFieldValue, subtract).",
     "out": "multiFieldValue.dat",
     "params": [P("field", "Alan", "field", "p", cls="scalar", help="p, p_rgh veya total(p) (önce Basınç fonksiyonu)."),
                P("patch1", "Yama 1 (giriş)", "patch", "", role="inlet"),
                P("patch2", "Yama 2 (çıkış)", "patch", "", role="outlet"),
                P("operation", "Ortalama", "select", "areaAverage",
                  opts=[["areaAverage", "Alan-ağırlıklı"], ["weightedAreaAverage", "Debi-ağırlıklı (phi)"]])]},
    {"id": "fieldMinMax", "group": "stats", "label": "Min / maks (konumlu)", "mode": "utility", "produces": "table",
     "help": "Alanların minimum ve maksimum değeri ve konumu.", "out": "fieldMinMax.dat",
     "params": [P("fields", "Alanlar", "fields", ["U", "p"]),
                P("mode", "Kip", "select", "magnitude", opts=[["magnitude", "Büyüklük"], ["component", "Bileşen bileşen"]]),
                P("location", "Konum yaz", "bool", True)]},
    {"id": "fieldStatistics", "group": "stats", "label": "Alan istatistikleri (ortalama, varyans)", "mode": "utility",
     "produces": "table", "help": "Min, maks, ortalama ve varyans; hacim-ağırlıklı ortalama seçilebilir.",
     "out": "fieldStatistics.dat",
     "params": [P("fields", "Alanlar", "fields", ["p"]),
                P("statistics", "İstatistikler", "multi", ["min", "max", "mean", "variance"],
                  opts=[["min", "min"], ["max", "maks"], ["mean", "ortalama"], ["variance", "varyans"]]),
                P("mean", "Ortalama tipi", "select", "volumetric",
                  opts=[["volumetric", "Hacim-ağırlıklı"], ["arithmetic", "Aritmetik"]]),
                P("mode", "Kip", "select", "component",
                  opts=[["component", "Bileşen bileşen (skalerde işaretli değer)"], ["magnitude", "Büyüklük"]])]},
    {"id": "histogram", "group": "stats", "label": "Histogram", "mode": "utility", "produces": "histogram",
     "help": "Bir skaler alanın hücre değerlerinin dağılımı (eşit genişlikli kutular).", "out": "histogram.dat",
     "params": [P("field", "Alan", "field", "p", cls="scalar", help="Vektör için önce Büyüklük, ör. mag(U)."),
                P("nBins", "Kutu sayısı", "int", 40),
                P("min", "Alt sınır", "scalar", None, help="Boş = alanın minimumu."),
                P("max", "Üst sınır", "scalar", None, help="Boş = alanın maksimumu.")]},
    {"id": "fieldAverage", "group": "stats", "label": "Zaman ortalaması", "mode": "utility", "produces": "field",
     "help": "Seçili zamanlar boyunca ortalama (ve RMS) alanlar: UMean, UPrime2Mean … Zaman aralığı seçin.",
     "out": "<alan>Mean, <alan>Prime2Mean",
     "params": [P("fields", "Alanlar", "fields", ["U", "p"]),
                P("prime2Mean", "Varyans (Prime2Mean)", "bool", True),
                P("base", "Ağırlık", "select", "iteration",
                  opts=[["iteration", "Her zaman eşit (postProcess için önerilir)"], ["time", "Zaman adımıyla"]])]},
    # ---- sampling ----------------------------------------------------------------------------------------------
    {"id": "probes", "group": "sampling", "label": "Prob noktaları", "mode": "utility", "produces": "probe",
     "help": "Noktalardaki değerler (en yakın hücre); zaman serisi tablosu.", "out": "postProcessing/<ad>/<t>/<alan>",
     "params": [_FIELDS_UP, P("points", "Noktalar", "points", [[0, 0, 0]], help="3B görünümden seçilebilir.")]},
    {"id": "sets", "group": "sampling", "label": "Çizgi grafikleri (sets)", "mode": "utility", "produces": "set",
     "help": "Bir veya daha çok çizgi boyunca değerler.", "out": "<çizgi>_<alanlar>.xy / .csv",
     "params": [_FIELDS_UP,
                P("lines", "Çizgiler", "lines", [{"name": "line1", "start": None, "end": None, "nPoints": 100}]),
                P("setType", "Örnekleme", "select", "uniform",
                  opts=[["uniform", "Düzgün (nPoints nokta)"], ["midPoint", "Hücre yüz orta noktaları"],
                        ["midPointAndFace", "Orta nokta + yüzler"], ["face", "Yüz kesişimleri"]]),
                P("setFormat", "Biçim", "select", "raw", opts=[["raw", "raw (.xy)"], ["csv", "csv"]])]},
    {"id": "surfaces", "group": "sampling", "label": "Yüzeyler (kesit, eş-yüzey, yama)", "mode": "utility",
     "produces": "vtk", "help": "Kesit düzlemleri, eş-değer yüzeyleri ve yamalar üzerinde alanlar (VTK).",
     "out": "postProcessing/<ad>/<t>/<yüzey>.vtp",
     "params": [_FIELDS_UP,
                P("surfaces", "Yüzeyler", "surfaces", [{"name": "plane1", "kind": "cuttingPlane", "point": None,
                                                         "normal": [0, 0, 1]}])]},
    # ---- visualisation -----------------------------------------------------------------------------------------
    {"id": "streamLine", "group": "viz", "label": "Akım çizgileri", "mode": "utility", "produces": "vtk",
     "help": "Tohum çizgisi veya noktalarından başlayan akım çizgileri (VTK).",
     "out": "postProcessing/sets/<ad>/<t>/*.vtp",
     "params": [_U, P("fields", "Taşınan alanlar", "fields", ["U", "p"]),
                P("seed", "Tohum", "select", "line", opts=[["line", "Çizgi (eşit aralıklı)"], ["points", "Noktalar"]]),
                P("start", "Çizgi başlangıcı", "vector", None, unit="m", when={"seed": "line"}),
                P("end", "Çizgi bitişi", "vector", None, unit="m", when={"seed": "line"}),
                P("nPoints", "Tohum sayısı", "int", 30, when={"seed": "line"}),
                P("points", "Tohum noktaları", "points", [], when={"seed": "points"}),
                P("direction", "Yön", "select", "forward",
                  opts=[["forward", "İleri"], ["backward", "Geri"], ["bidirectional", "İki yönlü"]]),
                P("lifeTime", "Ömür (adım)", "int", 10000),
                P("nSubCycle", "Hücre başına adım", "int", 5)]},
    {"id": "isoSurface", "group": "viz", "label": "Eş-değer yüzeyi", "mode": "utility", "produces": "vtk",
     "help": "Bir skaler alanın sabit değer yüzeyi (ör. Q = 100, p = 0).", "out": "postProcessing/<ad>/<t>/iso.vtp",
     "params": [P("isoField", "Alan", "field", "p", cls="scalar"), P("isoValue", "Değer", "scalar", 0),
                P("fields", "Yüzeyde gösterilecek alanlar", "fields", ["p", "U"])]},
    {"id": "cuttingPlane", "group": "viz", "label": "Kesit düzlemi", "mode": "utility", "produces": "vtk",
     "help": "Düzlem kesiti üzerinde alanlar (VTK).", "out": "postProcessing/<ad>/<t>/plane.vtp",
     "params": [P("point", "Nokta", "vector", None, unit="m"), P("normal", "Normal", "vector", [0, 0, 1]),
                P("fields", "Alanlar", "fields", ["p", "U"])]},
    # ---- any function ------------------------------------------------------------------------------------------
    {"id": "func", "group": "any", "label": "Serbest -func", "mode": "utility", "produces": "any",
     "help": "Kurulu OpenFOAM'daki yapılandırılmış fonksiyonlardan biri, ör. flowRatePatch(name=outlet).",
     "out": "fonksiyona bağlı",
     "params": [P("func", "Fonksiyon", "func", "mag(U)", help="Ad(argümanlar) biçiminde; liste kurulu OpenFOAM'dan okunur."),
                P("mode", "Çalıştırma", "select", "utility",
                  opts=[["utility", "postProcess (alanları diskten okur)"],
                        ["solver", "Çözücü -postProcess (türbülans/termo modeli gerekir)"]])]},
]

BY_ID = {e["id"]: e for e in CATALOG}

# library of each function object type
LIBS = {"forces": "forces", "forceCoeffs": "forces", "probes": "sampling", "sets": "sampling", "surfaces": "sampling"}

# known functions that need the solver (turbulence / thermo model) when given as a free -func
SOLVER_FUNCS = {"yPlus", "wallShearStress", "wallHeatFlux", "turbulenceFields", "R", "heatTransferCoeff", "MachNo",
                "PecletNo", "forcesIncompressible", "forceCoeffsIncompressible", "forcesCompressible",
                "forceCoeffsCompressible", "XiReactionRate", "totalPressureCompressible"}


def catalog():
    return {"groups": GROUPS, "entries": CATALOG}


# ---------------------------------------------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------------------------------------------

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,47}$")
# words: field / patch / zone names; parentheses and commas allowed (mag(U), add(U1,U2)), never ; { } # $ " \ space
WORD_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:()+\-,]{0,95}$")
NUM_RE = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$")
DIMS_RE = re.compile(r"^\[\s*(-?\d+(\.\d+)?\s+){6}-?\d+(\.\d+)?\s*\]$")
EXPR_BAD = re.compile(r"[\"\\$#;{}\n\r`]")
FUNC_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\(.*\))?$")
FUNC_BAD = re.compile(r"[\"\\$#;{}\n\r`]")


def _balanced(s):
    d = 0
    for ch in s:
        if ch == "(":
            d += 1
        elif ch == ")":
            d -= 1
            if d < 0:
                return False
    return d == 0


def _word(v, what, allow_empty=False):
    s = str(v if v is not None else "").strip()
    if not s and allow_empty:
        return ""
    if not WORD_RE.match(s) or not _balanced(s):
        raise PostError(f"{what}: geçersiz ad '{s}'")
    return s


def _num(v, what, allow_empty=False, integer=False):
    if v is None or (isinstance(v, str) and not v.strip()):
        if allow_empty:
            return None
        raise PostError(f"{what}: sayı gerekli")
    if isinstance(v, bool):
        raise PostError(f"{what}: sayı gerekli")
    if isinstance(v, (int, float)):
        x = float(v)
    else:
        s = str(v).strip()
        if not NUM_RE.match(s):
            raise PostError(f"{what}: geçersiz sayı '{s}'")
        x = float(s)
    if not math.isfinite(x):
        raise PostError(f"{what}: geçersiz sayı")
    if integer:
        if x != int(x):
            raise PostError(f"{what}: tam sayı gerekli")
        return int(x)
    return x


def _vec(v, what, allow_empty=False):
    if v is None or v == "" or v == []:
        if allow_empty:
            return None
        raise PostError(f"{what}: vektör gerekli")
    if isinstance(v, str):
        parts = v.replace("(", " ").replace(")", " ").replace(",", " ").split()
    else:
        parts = list(v)
    if len(parts) != 3:
        raise PostError(f"{what}: üç bileşen gerekli")
    return [_num(x, what) for x in parts]


def _list(v):
    if v is None or v == "":
        return []
    if isinstance(v, str):
        return [x for x in v.replace("(", " ").replace(")", " ").replace(",", " ").split() if x]
    return list(v)


def fmt_num(x):
    if x is None:
        return None
    if isinstance(x, int) or (x == int(x) and abs(x) < 1e15):
        return str(int(x))
    return repr(float(x))


def fmt_vec(v):
    return "(" + " ".join(fmt_num(x) for x in v) + ")"


def _visible(p, vals):
    w = p.get("when")
    if not w:
        return True
    for k, want in w.items():
        cur = vals.get(k)
        if isinstance(want, list):
            if cur not in want:
                return False
        elif cur != want:
            return False
    return True


def clean(fn, ctx=None):
    """Validated copy of a configured function; raises PostError with a Turkish message."""
    ctx = ctx or {}
    if not isinstance(fn, dict):
        raise PostError("fonksiyon tanımı geçersiz")
    kind = fn.get("kind")
    e = BY_ID.get(kind)
    if not e:
        raise PostError(f"bilinmeyen fonksiyon türü: {kind}")
    name = str(fn.get("name") or kind).strip()
    if not NAME_RE.match(name):
        raise PostError(f"'{name}': ad harfle başlamalı, yalnızca harf, rakam ve _ içermeli (en çok 48)")
    raw = fn.get("params") or {}
    if not isinstance(raw, dict):
        raise PostError(f"{name}: parametreler geçersiz")
    vals = {}
    # first pass: selects (they decide which conditional parameters apply)
    for p in e["params"]:
        if p["type"] == "select":
            v = raw.get(p["k"], p["def"])
            allowed = [o[0] for o in p["opts"]]
            if v not in allowed:
                raise PostError(f"{name}: {p['label']}: geçersiz seçim '{v}'")
            vals[p["k"]] = v
    for p in e["params"]:
        k, t = p["k"], p["type"]
        if t == "select":
            continue
        if not _visible(p, vals):
            continue
        what = f"{name}: {p['label']}"
        v = raw.get(k, p["def"])
        if t in ("field", "word"):
            vals[k] = _word(v, what, allow_empty=False)
        elif t == "zone":
            vals[k] = _word(v, what, allow_empty=True)
        elif t == "patch":
            vals[k] = _word(v, what)
        elif t in ("fields", "patches"):
            lst = [_word(x, what) for x in _list(v)]
            if t == "fields" and not lst and p.get("min", 1) > 0 and kind not in ("add", "subtract"):
                raise PostError(f"{what}: en az bir alan seçin")
            if p.get("min") and len(lst) < p["min"]:
                raise PostError(f"{what}: en az {p['min']} alan gerekli")
            if t == "patches" and not lst and p.get("flow"):
                raise PostError(f"{what}: en az bir yama seçin")
            vals[k] = lst
        elif t == "multi":
            allowed = [o[0] for o in p["opts"]]
            lst = [x for x in _list(v)]
            bad = [x for x in lst if x not in allowed]
            if bad:
                raise PostError(f"{what}: geçersiz seçim {bad}")
            if not lst:
                raise PostError(f"{what}: en az birini seçin")
            vals[k] = lst
        elif t == "scalar":
            vals[k] = _num(v, what, allow_empty=p["def"] is None)
        elif t == "int":
            n = _num(v, what, integer=True)
            if n < 1:
                raise PostError(f"{what}: pozitif olmalı")
            vals[k] = n
        elif t == "bool":
            vals[k] = v in (True, "true", "on", "yes", 1, "1")
        elif t == "vector":
            dflt = p["def"]
            if (v is None or v == "") and dflt is None:
                v = ctx.get("centre")
            vals[k] = _vec(v, what)
        elif t == "points":
            pts = v if isinstance(v, list) else []
            vals[k] = [_vec(x, what) for x in pts]
            if not vals[k]:
                raise PostError(f"{what}: en az bir nokta gerekli")
        elif t == "expr":
            s = str(v or "").strip()
            if not s:
                raise PostError(f"{what}: ifade boş")
            if EXPR_BAD.search(s) or len(s) > 400 or not _balanced(s):
                raise PostError(f"{what}: ifadede tırnak, $, #, ;, {{ }} kullanılamaz ve parantezler dengeli olmalı")
            vals[k] = s
        elif t == "dims":
            s = str(v or "").strip()
            if s and not DIMS_RE.match(s):
                raise PostError(f"{what}: boyut [kg m s K mol A cd] biçiminde 7 sayı olmalı")
            vals[k] = s
        elif t == "func":
            s = str(v or "").strip()
            if not s or FUNC_BAD.search(s) or not FUNC_RE.match(s) or not _balanced(s) or len(s) > 300:
                raise PostError(f"{what}: Ad(argümanlar) biçiminde olmalı; tırnak, $, #, ;, {{ }} kullanılamaz")
            vals[k] = s
        elif t == "lines":
            lines = v if isinstance(v, list) else []
            out = []
            seen = set()
            for i, ln in enumerate(lines):
                if not isinstance(ln, dict):
                    continue
                nm = str(ln.get("name") or f"line{i + 1}")
                if not NAME_RE.match(nm) or nm in seen:
                    raise PostError(f"{what}: çizgi adı '{nm}' geçersiz veya yinelenmiş")
                seen.add(nm)
                out.append({"name": nm, "start": _vec(ln.get("start") or ctx.get("lineStart"), what),
                            "end": _vec(ln.get("end") or ctx.get("lineEnd"), what),
                            "nPoints": _num(ln.get("nPoints") or 100, what, integer=True)})
            if not out:
                raise PostError(f"{what}: en az bir çizgi gerekli")
            vals[k] = out
        elif t == "surfaces":
            surfs = v if isinstance(v, list) else []
            out = []
            seen = set()
            for i, s in enumerate(surfs):
                if not isinstance(s, dict):
                    continue
                nm = str(s.get("name") or f"surface{i + 1}")
                if not NAME_RE.match(nm) or nm in seen:
                    raise PostError(f"{what}: yüzey adı '{nm}' geçersiz veya yinelenmiş")
                seen.add(nm)
                sk = s.get("kind") or "cuttingPlane"
                if sk == "cuttingPlane":
                    out.append({"name": nm, "kind": sk, "point": _vec(s.get("point") or ctx.get("centre"), what),
                                "normal": _vec(s.get("normal") or [0, 0, 1], what)})
                elif sk == "isoSurface":
                    out.append({"name": nm, "kind": sk, "isoField": _word(s.get("isoField") or "p", what),
                                "isoValue": _num(s.get("isoValue") if s.get("isoValue") not in (None, "") else 0, what)})
                elif sk == "patch":
                    pl = [_word(x, what) for x in _list(s.get("patches"))]
                    if not pl:
                        raise PostError(f"{what}: '{nm}' için yama seçin")
                    out.append({"name": nm, "kind": sk, "patches": pl})
                else:
                    raise PostError(f"{what}: bilinmeyen yüzey tipi {sk}")
            if not out:
                raise PostError(f"{what}: en az bir yüzey gerekli")
            vals[k] = out
        else:
            raise PostError(f"{what}: bilinmeyen parametre tipi {t}")
    if kind in ("forceCoeffs", "forces", "wallShearStress", "wallHeatFlux", "heatTransferCoeff") and not vals.get("patches"):
        walls = ctx.get("walls") or []
        if not walls and kind in ("forceCoeffs", "forces", "heatTransferCoeff"):
            raise PostError(f"{name}: duvar yaması yok; yama seçin")
        if kind in ("forceCoeffs", "forces", "heatTransferCoeff"):
            vals["patches"] = list(walls)
    if kind == "pressureDrop" and vals.get("patch1") == vals.get("patch2"):
        raise PostError(f"{name}: iki farklı yama seçin")
    return {"id": str(fn.get("id") or name), "kind": kind, "name": name, "enabled": fn.get("enabled", True) is not False,
            "params": vals}


# ---------------------------------------------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------------------------------------------

def _wl(lst):
    """OpenFOAM word list text."""
    return "(" + " ".join(lst) + ")"


def mode_of(fn):
    if fn["kind"] == "func":
        return fn["params"].get("mode", "utility")
    return BY_ID[fn["kind"]]["mode"]


def fo_names(fn):
    """Function-object names a configured function renders to (postProcessing/<name> directories)."""
    k, p, n = fn["kind"], fn["params"], fn["name"]
    if k == "surfaceFieldValue" and len(p.get("patches") or []) > 1:
        return [f"{n}_{x}" for x in p["patches"]]
    if k == "pressureDrop":
        return [n, f"{n}_region1", f"{n}_region2"]
    if k == "func":
        return [p["func"]]      # a -func object is named by its call string
    return [n]


def render(fn, ctx=None):
    """{foName: dictionary} of a cleaned function. ctx: {region, controlDict: bool, bounds: [[min],[max]]}."""
    ctx = ctx or {}
    k, p, n = fn["kind"], fn["params"], fn["name"]
    if k == "func":
        return {}
    lib = LIBS.get(k, "fieldFunctionObjects")
    table = BY_ID[k]["produces"] in ("table", "histogram", "probe")

    def base(typ, libname=None):
        d = {"type": typ, "libs": f"({libname or lib})"}
        if ctx.get("region"):
            d["region"] = ctx["region"]
        return d

    def finish(d):
        if ctx.get("controlDict"):
            if table:
                d.setdefault("writeControl", "timeStep")
                d.setdefault("writeInterval", "1")
            else:
                d.setdefault("writeControl", "writeTime")
        return d

    out = {}
    if k in ("mag", "components", "grad", "div"):
        d = base(k)
        d["field"] = p["field"]
        out[n] = d
    elif k in ("vorticity", "Q", "Lambda2", "enstrophy", "flowType", "MachNo"):
        d = base(k)
        if p.get("U", "U") != "U":
            d["field"] = p["U"]
        out[n] = d
    elif k in ("streamFunction", "CourantNo", "PecletNo"):
        d = base(k)
        if p.get("phi", "phi") != "phi":
            d["phi"] = p["phi"]
        out[n] = d
    elif k == "pressure":
        d = base("pressure")
        d["mode"] = p["mode"]
        d["field"] = p["field"]
        if p.get("U", "U") != "U":
            d["U"] = p["U"]
        d["rho"] = p["rho"]
        if p["rho"] == "rhoInf":
            d["rhoInf"] = fmt_num(p["rhoInf"])
        d["pRef"] = fmt_num(p.get("pRef") or 0)
        if p["mode"] in ("staticCoeff", "totalCoeff"):
            d["pInf"] = fmt_num(p["pInf"])
            d["UInf"] = fmt_vec(p["UInf"])
        out[n] = d
    elif k in ("add", "subtract"):
        d = base(k)
        d["fields"] = _wl(p["fields"])
        out[n] = d
    elif k == "exprField":
        d = base("exprField")
        d["field"] = p["field"]
        d["expression"] = '"' + p["expression"] + '"'
        d["action"] = "new"
        d["autowrite"] = "true"
        if p.get("dimensions"):
            d["dimensions"] = p["dimensions"]
        if p.get("readFields") and not ctx.get("controlDict"):
            d["readFields"] = _wl(p["readFields"])
        out[n] = d
    elif k in ("writeCellCentres", "writeCellVolumes", "yPlus"):
        out[n] = base(k)
    elif k == "turbulenceFields":
        d = base("turbulenceFields")
        d["fields"] = _wl(p["fields"])
        out[n] = d
    elif k == "R":
        d = base("turbulenceFields")
        d["fields"] = "(R)"
        out[n] = d
    elif k in ("wallShearStress", "wallHeatFlux"):
        d = base(k)
        if p.get("patches"):
            d["patches"] = _wl(p["patches"])
        if k == "wallHeatFlux" and p.get("qr") and p["qr"] != "qr":
            d["qr"] = p["qr"]
        out[n] = d
    elif k == "heatTransferCoeff":
        d = base("heatTransferCoeff")
        d["field"] = p["field"]
        d["patches"] = _wl(p["patches"])
        d["htcModel"] = p["htcModel"]
        if p["htcModel"] == "fixedReferenceTemperature":
            d["TRef"] = fmt_num(p["TRef"])
        out[n] = d
    elif k in ("forces", "forceCoeffs"):
        d = base(k)
        d["patches"] = _wl(p["patches"])
        d["rho"] = p["rho"]
        d["rhoInf"] = fmt_num(p.get("rhoInf") or 1.225)
        d["CofR"] = fmt_vec(p["CofR"])
        if k == "forces":
            if p.get("pRef"):
                d["pRef"] = fmt_num(p["pRef"])
        else:
            # v2606: with CofR the axes come from liftDir (e3) and dragDir (e1); same keys as the Control panel
            d["liftDir"] = fmt_vec(p["liftDir"])
            d["dragDir"] = fmt_vec(p["dragDir"])
            d["magUInf"] = fmt_num(p["magUInf"])
            d["lRef"] = fmt_num(p["lRef"])
            d["Aref"] = fmt_num(p["Aref"])
            d["coefficients"] = _wl(p["coefficients"])
        d["log"] = "true"
        out[n] = d
    elif k == "surfaceFieldValue":
        for patch, foname in zip(p["patches"], fo_names(fn)):
            d = base("surfaceFieldValue")
            d.update({"regionType": "patch", "name": patch, "operation": p["operation"], "fields": _wl(p["fields"]),
                      "writeFields": "false", "log": "true"})
            if p["operation"] == "weightedAreaAverage":
                d["weightField"] = "phi"
            out[foname] = finish(d)
        return out
    elif k == "volFieldValue":
        d = base("volFieldValue")
        if p.get("zone"):
            d["regionType"] = "cellZone"
            d["name"] = p["zone"]
        else:
            d["regionType"] = "all"
        d.update({"operation": p["operation"], "fields": _wl(p["fields"]), "writeFields": "false", "log": "true"})
        out[n] = d
    elif k == "pressureDrop":
        d = base("multiFieldValue")
        d["operation"] = "subtract"
        subs = {}
        for key, patch in (("region1", p["patch1"]), ("region2", p["patch2"])):
            s = {"type": "surfaceFieldValue", "libs": "(fieldFunctionObjects)", "regionType": "patch", "name": patch,
                 "operation": p["operation"], "fields": f"({p['field']})", "writeFields": "false", "log": "false"}
            if ctx.get("region"):
                s["region"] = ctx["region"]
            if p["operation"] == "weightedAreaAverage":
                s["weightField"] = "phi"
            subs[key] = s
        d["functions"] = subs
        d["log"] = "true"
        out[n] = d
    elif k == "fieldMinMax":
        d = base("fieldMinMax")
        d.update({"fields": _wl(p["fields"]), "mode": p["mode"], "location": "true" if p["location"] else "false",
                  "log": "true"})
        out[n] = d
    elif k == "fieldStatistics":
        d = base("fieldStatistics")
        d.update({"fields": _wl(p["fields"]), "statistics": _wl(p["statistics"]), "mean": p["mean"],
                  "mode": p.get("mode", "component"), "log": "true"})
        out[n] = d
    elif k == "histogram":
        d = base("histogram")
        d.update({"field": p["field"], "model": "equalBinWidth", "nBins": str(p["nBins"])})
        if p.get("min") is not None:
            d["min"] = fmt_num(p["min"])
        if p.get("max") is not None:
            d["max"] = fmt_num(p["max"])
        out[n] = d
    elif k == "fieldAverage":
        d = base("fieldAverage")
        items = []
        for f in p["fields"]:
            items.append({"__name__": f, "mean": "on", "prime2Mean": "on" if p.get("prime2Mean") else "off",
                          "base": p.get("base", "iteration")})
        d["fields"] = items
        out[n] = d
    elif k == "probes":
        d = base("probes")
        d["fields"] = _wl(p["fields"])
        d["probeLocations"] = "(" + " ".join(fmt_vec(x) for x in p["points"]) + ")"
        out[n] = d
    elif k == "sets":
        d = base("sets")
        d.update({"setFormat": p["setFormat"], "interpolationScheme": "cellPoint", "fields": _wl(p["fields"])})
        d["sets"] = {ln["name"]: {"type": p["setType"], "axis": "distance", "start": fmt_vec(ln["start"]),
                                  "end": fmt_vec(ln["end"]), "nPoints": str(ln["nPoints"])} for ln in p["lines"]}
        out[n] = d
    elif k in ("surfaces", "isoSurface", "cuttingPlane"):
        d = base("surfaces", "sampling")
        d.update({"surfaceFormat": "vtk", "interpolationScheme": "cellPoint", "fields": _wl(p["fields"])})
        if k == "surfaces":
            surfs = p["surfaces"]
        elif k == "isoSurface":
            surfs = [{"name": "iso", "kind": "isoSurface", "isoField": p["isoField"], "isoValue": p["isoValue"]}]
        else:
            surfs = [{"name": "plane", "kind": "cuttingPlane", "point": p["point"], "normal": p["normal"]}]
        sd = {}
        for s in surfs:
            if s["kind"] == "cuttingPlane":
                sd[s["name"]] = {"type": "cuttingPlane", "planeType": "pointAndNormal",
                                 "pointAndNormalDict": {"point": fmt_vec(s["point"]), "normal": fmt_vec(s["normal"])},
                                 "interpolate": "true"}
            elif s["kind"] == "isoSurface":
                sd[s["name"]] = {"type": "isoSurface", "isoField": s["isoField"], "isoValue": fmt_num(s["isoValue"]),
                                 "interpolate": "true"}
            else:
                sd[s["name"]] = {"type": "patch", "patches": _wl(s["patches"]), "interpolate": "true"}
        d["surfaces"] = sd
        out[n] = d
    elif k == "streamLine":
        d = base("streamLine")
        d.update({"setFormat": "vtk", "U": p.get("U", "U"), "direction": p["direction"], "fields": _wl(p["fields"]),
                  "lifeTime": str(p["lifeTime"]), "nSubCycle": str(p["nSubCycle"]), "cloud": f"{n}Tracks"})
        if ctx.get("bounds"):
            b = ctx["bounds"]
            d["bounds"] = f"{fmt_vec(b[0])} {fmt_vec(b[1])}"
        if p["seed"] == "line":
            d["seedSampleSet"] = {"type": "uniform", "axis": "distance", "start": fmt_vec(p["start"]),
                                  "end": fmt_vec(p["end"]), "nPoints": str(p["nPoints"])}
        else:
            d["seedSampleSet"] = {"type": "cloud", "axis": "xyz",
                                  "points": "(" + " ".join(fmt_vec(x) for x in p["points"]) + ")"}
        out[n] = d
    else:
        raise PostError(f"{n}: işlenemeyen tür {k}")
    return {kk: finish(v) for kk, v in out.items()}


def needs(fn):
    """Input fields a function reads from disk (postProcess utility -fields)."""
    k, p = fn["kind"], fn["params"]
    if k in ("mag", "components", "grad", "div"):
        return [p["field"]]
    if k in ("vorticity", "Q", "Lambda2", "enstrophy", "flowType", "MachNo"):
        return [p.get("U", "U")]
    if k in ("streamFunction", "CourantNo", "PecletNo"):
        return [p.get("phi", "phi")]
    if k == "pressure":
        r = [p["field"], p.get("U", "U")]
        return r + (["rho"] if p["rho"] == "rho" else [])
    if k in ("add", "subtract"):
        return list(p["fields"])
    if k == "exprField":
        return list(p.get("readFields") or [])
    if k in ("surfaceFieldValue", "volFieldValue", "fieldMinMax", "fieldStatistics", "fieldAverage", "probes", "sets"):
        r = list(p["fields"])
        if k == "surfaceFieldValue" and p["operation"] == "weightedAreaAverage":
            r.append("phi")
        return r
    if k == "pressureDrop":
        return [p["field"]] + (["phi"] if p["operation"] == "weightedAreaAverage" else [])
    if k == "histogram":
        return [p["field"]]
    if k == "surfaces":
        r = list(p["fields"])
        for s in p["surfaces"]:
            if s["kind"] == "isoSurface":
                r.append(s["isoField"])
        return r
    if k == "isoSurface":
        return list(p["fields"]) + [p["isoField"]]
    if k == "cuttingPlane":
        return list(p["fields"])
    if k == "streamLine":
        return list(p["fields"]) + [p.get("U", "U")]
    if k in ("forces", "forceCoeffs"):
        return ["p", "U"] + (["rho"] if p.get("rho") == "rho" else [])
    return []


def predicted_fields(fn):
    """Volume fields a function is expected to write (lets a later utility function read them)."""
    k, p = fn["kind"], fn["params"]
    m = {"vorticity": ["vorticity"], "Q": ["Q"], "Lambda2": ["Lambda2"], "enstrophy": ["enstrophy"],
         "flowType": ["flowType"], "CourantNo": ["Co"], "PecletNo": ["Pe"], "MachNo": ["Ma"], "yPlus": ["yPlus"],
         "wallShearStress": ["wallShearStress"], "wallHeatFlux": ["wallHeatFlux"], "writeCellVolumes": ["V"],
         "writeCellCentres": ["C", "Cx", "Cy", "Cz"]}
    if k in m:
        return m[k]
    if k in ("mag", "grad", "div"):
        return [f"{k}({p['field']})"]
    if k == "components":
        return [p["field"] + c for c in "xyz"]
    if k == "pressure":
        base_ = {"static": "static", "total": "total", "isentropic": "isentropic", "staticCoeff": "static",
                 "totalCoeff": "total"}[p["mode"]]
        r = f"{base_}({p['field']})"
        return [r + "_coeff" if p["mode"].endswith("Coeff") else r]
    if k in ("add", "subtract"):
        return [f"{k}({','.join(p['fields'])})"]
    if k == "exprField":
        return [p["field"]]
    if k == "turbulenceFields":
        return [f"turbulenceProperties_{x}" for x in p["fields"]]
    if k == "R":
        return ["turbulenceProperties_R"]
    if k == "heatTransferCoeff":
        return [f"heatTransferCoeff({p['field']})"]
    if k == "fieldAverage":
        r = []
        for f in p["fields"]:
            r.append(f + "Mean")
            if p.get("prime2Mean"):
                r.append(f + "Prime2Mean")
        return r
    return []


# ---------------------------------------------------------------------------------------------------------------
# case inspection
# ---------------------------------------------------------------------------------------------------------------

FIELD_CLASS_RE = re.compile(rb"class\s+(\w+)\s*;")


def list_fields(case, rel_dir):
    """Fields (vol, surface, point) of a time directory: [{name, class}]."""
    d = os.path.join(case, rel_dir)
    out = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for n in names:
        p = os.path.join(d, n)
        if n.startswith(".") or not os.path.isfile(p):
            continue
        try:
            with (gzip.open(p, "rb") if n.endswith(".gz") else open(p, "rb")) as f:
                head = f.read(1500)
        except OSError:
            continue
        m = FIELD_CLASS_RE.search(head)
        if m and m.group(1).decode().endswith("Field") and m.group(1)[:3] in (b"vol", b"sur", b"poi"):
            out.append({"name": n[:-3] if n.endswith(".gz") else n, "class": m.group(1).decode()})
    return out


def _time_dirs(d):
    out = []
    try:
        names = os.listdir(d)
    except OSError:
        return out
    for n in names:
        try:
            v = float(n)
        except ValueError:
            continue
        if os.path.isdir(os.path.join(d, n)):
            out.append((v, n))
    out.sort()
    return [n for _, n in out]


def processor_dirs(case):
    return sorted((d for d in os.listdir(case) if re.fullmatch(r"processor\d+", d) and os.path.isdir(os.path.join(case, d))),
                  key=lambda x: int(x[9:]))


def case_times(case):
    """{'root': [...], 'proc': [...], 'nProcs': n}."""
    procs = processor_dirs(case)
    return {"root": _time_dirs(case), "proc": _time_dirs(os.path.join(case, procs[0])) if procs else [],
            "nProcs": len(procs)}


def _tnum(t):
    try:
        return float(t)
    except (TypeError, ValueError):
        return None


def _same_time(a, b):
    x, y = _tnum(a), _tnum(b)
    return x is not None and y is not None and abs(x - y) <= 1e-9 * max(1.0, abs(x), abs(y))


RANGE_RE = re.compile(r"^\s*([-+]?[\d.eE+-]*)\s*:\s*([-+]?[\d.eE+-]*)\s*$")


def select_times(available, spec):
    """Times of `available` picked by a time selection {mode, value, zero}."""
    spec = spec or {}
    mode = spec.get("mode", "latest")
    zero = bool(spec.get("zero"))
    av = list(available)
    if mode == "latest":
        return av[-1:] if av else []
    if mode == "time":
        v = str(spec.get("value") or "")
        return [t for t in av if _same_time(t, v)]
    if mode == "all":
        sel = av
    elif mode == "range":
        m = RANGE_RE.match(str(spec.get("value") or ""))
        if not m:
            raise PostError("Zaman aralığı a:b biçiminde olmalı (ör. 100:500, :200, 300:)")
        lo = _tnum(m.group(1)) if m.group(1) else -math.inf
        hi = _tnum(m.group(2)) if m.group(2) else math.inf
        if lo is None or hi is None:
            raise PostError("Zaman aralığı a:b biçiminde olmalı (ör. 100:500, :200, 300:)")
        sel = [t for t in av if lo - 1e-12 <= float(t) <= hi + 1e-12]
    elif mode == "list":
        want = [x for x in re.split(r"[\s,;]+", str(spec.get("value") or "")) if x]
        for w in want:
            if _tnum(w) is None:
                raise PostError(f"Zaman listesinde geçersiz değer: {w}")
        sel = [t for t in av if any(_same_time(t, w) for w in want)]
    else:
        raise PostError(f"bilinmeyen zaman seçimi: {mode}")
    if not zero:
        sel = [t for t in sel if _tnum(t) != 0]
    return sel


def time_args(spec):
    """postProcess time options of a selection."""
    spec = spec or {}
    mode = spec.get("mode", "latest")
    if mode == "latest":
        return ["-latestTime"]
    if mode == "time":
        v = str(spec.get("value") or "")
        if _tnum(v) is None:
            raise PostError("Geçerli bir zaman seçin")
        return ["-time", v]
    args = []
    if mode == "range":
        m = RANGE_RE.match(str(spec.get("value") or ""))
        if not m or (m.group(1) and _tnum(m.group(1)) is None) or (m.group(2) and _tnum(m.group(2)) is None):
            raise PostError("Zaman aralığı a:b biçiminde olmalı (ör. 100:500, :200, 300:)")
        args = ["-time", f"{m.group(1)}:{m.group(2)}"]
    elif mode == "list":
        want = [x for x in re.split(r"[\s,;]+", str(spec.get("value") or "")) if x]
        if not want or any(_tnum(w) is None for w in want):
            raise PostError("Zaman listesi sayılardan oluşmalı (ör. 100, 200, 300)")
        args = ["-time", ",".join(want)]
    if not spec.get("zero"):
        args.append("-noZero")
    return args


# ---------------------------------------------------------------------------------------------------------------
# planning
# ---------------------------------------------------------------------------------------------------------------

def write_dict(case, rel, functions):
    p = os.path.join(case, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    txt = fd.new_file_text(os.path.basename(rel), {"functions": functions}, location="system")
    fd.write_text(p, txt)
    return p


def plan(case, fns, opt, ctx):
    """Write the dictionaries and build the job steps.

    fns: cleaned, enabled functions. opt: {times: spec, region, parallel: 'auto'|'serial'|'parallel',
    reconstruct: bool, application}. ctx: {region, bounds, walls}. Returns {steps, warnings, parallel, times, ...}."""
    region = ctx.get("region") or ""
    warnings = []
    ct = case_times(case)
    spec = opt.get("times") or {"mode": "latest"}
    par_mode = opt.get("parallel") or "auto"
    root_sel = select_times(ct["root"], spec)
    proc_sel = select_times(ct["proc"], spec) if ct["nProcs"] else []
    if par_mode == "parallel":
        if not ct["nProcs"]:
            raise PostError("Vaka ayrıştırılmamış (processor* yok); paralel çalıştırılamaz")
        parallel = True
    elif par_mode == "serial":
        parallel = False
    else:
        # decomposed-only: the selected times exist in processor* but not (all) in the case root
        parallel = bool(ct["nProcs"] > 1 and proc_sel and any(not any(_same_time(t, r) for r in root_sel) for t in proc_sel))
    sel = proc_sel if parallel else root_sel
    if not sel:
        raise PostError("Seçilen zamanlarda veri yok" + (" (processor* klasörlerinde)" if parallel else ""))
    targs = time_args(spec)
    rargs = ["-region", region] if region else []

    # fields available at the selected times (union)
    base_dir = os.path.join(case, "processor0") if parallel else case
    avail = {}
    for t in sel:
        rel = os.path.join(t, region) if region else t
        for f in list_fields(base_dir, rel):
            avail.setdefault(f["name"], f["class"])

    solver_fns = [f for f in fns if mode_of(f) == "solver"]
    util_fns = [f for f in fns if mode_of(f) != "solver"]
    steps = []
    dicts = {}
    np_ = ct["nProcs"] if parallel else 1
    par = {"parallel": True, "np": np_} if parallel else {}
    app = opt.get("application") or ""
    predicted = set()

    def funcs_arg(lst):
        fl = [f["params"]["func"] for f in lst if f["kind"] == "func"]
        return ["-funcs", "(" + " ".join(fl) + ")"] if fl else []

    if solver_fns:
        if not app:
            raise PostError("Çözücü bilinmiyor (controlDict application); çözücü gerektiren fonksiyonlar çalıştırılamaz")
        functions = {}
        for f in solver_fns:
            functions.update(render(f, ctx))
            predicted.update(predicted_fields(f))
        if functions:
            write_dict(case, SOLVER_DICT, functions)
            dicts[SOLVER_DICT] = functions
        args = ["-postProcess"] + (["-dict", SOLVER_DICT] if functions else []) + funcs_arg(solver_fns) + targs + rargs
        steps.append({"app": app, "args": args, "name": f"{app} -postProcess ({len(solver_fns)} fonksiyon)",
                      "allowFail": bool(util_fns), **par})
    if util_fns:
        functions = {}
        need = []
        for f in util_fns:
            functions.update(render(f, ctx))
            for x in needs(f):
                if x not in need:
                    need.append(x)
        missing = [x for x in need if x not in avail and x not in predicted]
        load = [x for x in need if x in avail or x in predicted]
        if missing:
            warnings.append({"fields": missing, "msg": "Seçili zamanlarda bulunmayan alanlar okunmayacak"})
        if functions:
            write_dict(case, POST_DICT, functions)
            dicts[POST_DICT] = functions
        args = (["-dict", POST_DICT] if functions else []) + funcs_arg(util_fns)
        if load:
            args += ["-fields", _wl(load)]
        args += targs + rargs
        steps.append({"app": "postProcess", "args": args, "name": f"postProcess ({len(util_fns)} fonksiyon)", **par})
    if parallel and opt.get("reconstruct", True):
        steps.append({"app": "reconstructPar", "args": [x for x in targs if x != "-noZero"] + rargs + (["-noZero"] if "-noZero" in targs else []),
                      "name": "reconstructPar (yeni alanları birleştir)", "allowFail": True})
    return {"steps": steps, "warnings": warnings, "parallel": parallel, "np": np_, "times": sel, "dicts": dicts,
            "available": sorted(avail)}


# ---------------------------------------------------------------------------------------------------------------
# outputs
# ---------------------------------------------------------------------------------------------------------------

VTK_EXT = (".vtk", ".vtp", ".vtu")
NCOMP = {"Scalar": 1, "Vector": 3, "SphericalTensor": 1, "SymmTensor": 6, "Tensor": 9}
_TOK_RE = re.compile(r"[^\s()]+(?:\([^()]*\))?|\([^()]*\)")


def _float(s):
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _ncomp(cls):
    for k in ("SphericalTensor", "SymmTensor", "Tensor", "Vector", "Scalar"):
        if k in (cls or ""):
            return NCOMP[k]
    return 1


def _series_add(series, order, name, x, y):
    s = series.get(name)
    if s is None:
        s = series[name] = {"name": name, "x": [], "y": []}
        order.append(name)
    s["x"].append(x)
    s["y"].append(y)


_EXTREMUM_RE = re.compile(r"^(min|max)(\(|$)", re.I)


def read_dat(path, max_rows=100000):
    """Normalised postProcessing table: {x, series: [{name, x, y}], nRows, meta}.

    Handles OpenFOAM's .dat files (tab- or space-separated, vectors '(a b c)' → name_x/_y/_z/_mag) and tables with a
    text column (fieldMinMax 'field', yPlus 'patch'): every text value gets its own series ('p: min', 'kure: max')."""
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    header = None
    meta = []
    rows = []
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#"):
            if rows:
                continue
            body = s.lstrip("#").strip()
            if ":" in body and not body.lower().startswith(("time", "probe")):
                meta.append(body)
            if body:
                header = body
            continue
        rows.append(s)
        if len(rows) >= max_rows:
            break
    if not rows:
        return {"x": None, "series": [], "nRows": 0, "meta": meta}
    names = header.split() if header else []
    if names and names[0].lower() == "probe":
        names = []
    series = {}
    order = []
    for r in rows:
        toks = [t.strip() for t in _TOK_RE.findall(r)]
        if not toks:
            continue
        x = _float(toks[0])
        if x is None:
            continue
        cat = []
        vi = 0
        for i, t in enumerate(toks[1:], start=1):
            nm = names[i] if i < len(names) else f"c{i}"
            if t.startswith("("):
                comps = [_float(c) for c in t[1:-1].split()]
                if len(comps) == 3:
                    for c, v in zip("xyz", comps):
                        _series_add(series, order, f"{': '.join(cat + [nm])}_{c}", x, v)
                    # |v| of a value vector; not of min/max columns, which OpenFOAM writes per component
                    # (wallShearStress, fieldMinMax mode component): their magnitude belongs to no face
                    if all(v is not None for v in comps) and not _EXTREMUM_RE.match(nm):
                        _series_add(series, order, f"{': '.join(cat + [nm])}_mag", x, math.sqrt(sum(v * v for v in comps)))
                else:
                    for j, v in enumerate(comps):
                        _series_add(series, order, f"{': '.join(cat + [nm])}_{j}", x, v)
                continue
            v = _float(t)
            if v is None:
                cat.append(t)          # text column (field / patch name)
                continue
            _series_add(series, order, ": ".join(cat + [nm]) if cat else nm, x, v)
            vi += 1
    xname = names[0] if names else "Time"
    return {"x": xname, "series": [series[n] for n in order], "nRows": len(rows), "meta": meta[:12]}


def read_set(path, fields=None, classes=None):
    """A sets file (raw .xy without header, or .csv with header) → {x: 'distance', series}.

    Raw files name their columns only through the file name (<set>_<f1>_<f2>.xy, scalars before vectors); the
    function's field list and their classes resolve it."""
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = [x.strip() for x in f.read().splitlines() if x.strip()]
    if not lines:
        return {"x": "distance", "series": [], "nRows": 0}
    if path.lower().endswith(".csv"):
        head = [h.strip() for h in lines[0].split(",")]
        data = [[_float(c) for c in ln.split(",")] for ln in lines[1:]]
        cols = head
    else:
        data = [[_float(c) for c in ln.split()] for ln in lines if not ln.startswith("#")]
        ncol = len(data[0]) if data else 0
        cols = None
        stem = os.path.splitext(os.path.basename(path))[0]
        if fields:
            # order of the fields in the file name; then expand by component count
            present = []
            rest = stem
            for f in sorted(fields, key=len, reverse=True):
                pos = rest.find("_" + f)
                if pos >= 0:
                    present.append((pos, f))
            present.sort()
            fl = [f for _, f in present]
            exp = []
            for f in fl:
                n = _ncomp((classes or {}).get(f, "volScalarField"))
                exp += [f] if n == 1 else [f"{f}_{c}" for c in ("xyz" if n == 3 else range(n))]
            if 1 + len(exp) == ncol:
                cols = ["distance"] + [str(c) for c in exp]
        if cols is None:
            cols = ["distance"] + [f"c{i}" for i in range(1, ncol)]
    xi = 0
    series = []
    for i, c in enumerate(cols):
        if i == xi:
            continue
        series.append({"name": c, "x": [r[xi] for r in data if len(r) > i], "y": [r[i] for r in data if len(r) > i]})
    # vector magnitude for sets (|U| along the line)
    names = [s["name"] for s in series]
    for s in list(series):
        if s["name"].endswith("_x"):
            b = s["name"][:-2]
            if b + "_y" in names and b + "_z" in names:
                ys = [series[names.index(b + c)]["y"] for c in ("_x", "_y", "_z")]
                mag = [math.sqrt(a * a + b2 * b2 + c * c) if None not in (a, b2, c) else None for a, b2, c in zip(*ys)]
                series.append({"name": b + "_mag", "x": s["x"], "y": mag})
    return {"x": cols[xi], "series": series, "nRows": len(data)}


def table_summary(t, max_series=40):
    """Last / mean / min / max of every series of a normalised table."""
    if not t or not t.get("series"):
        return None
    # distinct x values (several rows share one time in fieldMinMax / yPlus / histogram tables)
    nx = max((len(set(x for x in s["x"] if x is not None)) for s in t["series"]), default=0)
    out = {"x": t.get("x"), "nRows": t.get("nRows", 0), "nX": nx, "columns": []}
    for s in t["series"][:max_series]:
        v = [y for y in s["y"] if isinstance(y, (int, float)) and math.isfinite(y)]
        if not v:
            continue
        out["columns"].append({"name": s["name"], "last": v[-1], "mean": sum(v) / len(v), "min": min(v), "max": max(v),
                               "n": len(v)})
    return out


def owners_of(fns):
    """{postProcessing directory name: configured-function name}."""
    m = {}
    for f in fns:
        for fo in fo_names(f):
            m[fo] = f["name"]
    return m


def _owner(parts, owners):
    if not parts:
        return None
    if parts[0] == "sets" and len(parts) > 2 and parts[1] in owners:
        return owners[parts[1]]
    return owners.get(parts[0])


def collect(case, since, fns, region="", times=None, parallel=False, classes=None):
    """Outputs written since `since` (epoch seconds) by the configured functions `fns` (cleaned).

    Returns {fields: [{name, class, times, where}], byFunction: {name: {tables, sets, probes, vtk, histograms}},
    other: [...]} ; tables / probes / histograms carry a `summary` (last, mean, min, max per column)."""
    since = float(since or 0) - 2.0
    owners = owners_of(fns)
    kinds = {f["name"]: f["kind"] for f in fns}
    fparams = {f["name"]: f["params"] for f in fns}
    res = {"fields": [], "byFunction": {f["name"]: {"tables": [], "sets": [], "probes": [], "vtk": [], "histograms": []}
                                         for f in fns}, "other": []}
    # ---- volume fields: case root; for decomposed-only (parallel) runs processor0 decides what is new — a
    # reconstructPar afterwards rewrites every field of that time in the root, old ones included
    seen = {}
    if parallel and os.path.isdir(os.path.join(case, "processor0")):
        bases = [("processor0", os.path.join(case, "processor0"))]
    else:
        bases = [("case", case)]
    for where, b in bases:
        for t in _time_dirs(b):
            if times is not None and not any(_same_time(t, x) for x in times):
                continue
            rel = os.path.join(t, region) if region else t
            for f in list_fields(b, rel):
                p = os.path.join(b, rel, f["name"])
                try:
                    mt = os.path.getmtime(p if os.path.exists(p) else p + ".gz")
                except OSError:
                    continue
                if mt < since:
                    continue
                e = seen.get(f["name"])
                if not e:
                    e = seen[f["name"]] = {"name": f["name"], "class": f["class"], "times": [], "where": []}
                    res["fields"].append(e)
                if t not in e["times"]:
                    e["times"].append(t)
                if where not in e["where"]:
                    e["where"].append(where)
    for e in res["fields"]:
        e["times"].sort(key=lambda x: _tnum(x) or 0)
        if bases[0][0] == "processor0":
            # reconstructed into the case root as well?
            if all(os.path.exists(os.path.join(case, t, region, e["name"]) if region else os.path.join(case, t, e["name"]))
                   for t in e["times"]):
                e["where"].append("case")
    # ---- postProcessing (multi-region function objects write to postProcessing/<region>/…)
    roots = [os.path.join(case, "postProcessing")]
    if region:
        roots.append(os.path.join(case, "postProcessing", region))
    for r0 in roots:
        if not os.path.isdir(r0):
            continue
        for dp, dirs, files in os.walk(r0):
            for fn in files:
                p = os.path.join(dp, fn)
                try:
                    mt = os.path.getmtime(p)
                except OSError:
                    continue
                if mt < since:
                    continue
                parts = os.path.relpath(p, r0).replace(os.sep, "/").split("/")
                if region and r0 == roots[0] and parts[0] == region:
                    continue    # walked again from postProcessing/<region>
                owner = _owner(parts, owners)
                rel = os.path.relpath(p, case).replace(os.sep, "/")
                ext = os.path.splitext(fn)[1].lower()
                item = {"path": rel, "file": fn, "fo": parts[1] if parts[0] == "sets" and len(parts) > 2 else parts[0],
                        "time": parts[-2] if len(parts) >= 3 else None, "size": os.path.getsize(p), "mtime": mt}
                if owner is None:
                    res["other"].append(item)
                    continue
                bucket = res["byFunction"][owner]
                kind = kinds.get(owner)
                if ext in VTK_EXT:
                    bucket["vtk"].append(item)
                elif kind == "probes":
                    bucket["probes"].append(item)
                elif kind == "sets" or ext in (".xy", ".csv"):
                    bucket["sets"].append(item)
                elif kind == "histogram":
                    bucket["histograms"].append(item)
                else:
                    bucket["tables"].append(item)
    for n, b in res["byFunction"].items():
        for key in ("tables", "sets", "probes", "vtk", "histograms"):
            b[key].sort(key=lambda x: (x["fo"] != n, x["fo"], _tnum(x["time"]) or 0, x["file"]))
        for it in b["tables"] + b["probes"] + b["histograms"]:
            try:
                s = table_summary(read_dat(os.path.join(case, it["path"])))
            except (OSError, ValueError):
                s = None
            if s:
                it["summary"] = s
        for it in b["sets"]:
            try:
                s = table_summary(read_set(os.path.join(case, it["path"]), fparams[n].get("fields"), classes))
            except (OSError, ValueError, IndexError):
                s = None
            if s:
                it["summary"] = s
    return res


# ---------------------------------------------------------------------------------------------------------------
# per-case state
# ---------------------------------------------------------------------------------------------------------------

def _json_write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load(case):
    p = os.path.join(case, STATE_FILE)
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            d.setdefault("funcs", [])
            return d
    except (OSError, ValueError):
        pass
    return {"version": 1, "funcs": [], "settings": {}}


def save(case, funcs, settings=None):
    """Store the function list (each function validated; invalid parameter values are kept for editing)."""
    out = []
    ids = set()
    for f in funcs or []:
        if not isinstance(f, dict) or f.get("kind") not in BY_ID:
            continue
        name = str(f.get("name") or f["kind"])
        if not NAME_RE.match(name):
            raise PostError(f"'{name}': ad harfle başlamalı, yalnızca harf, rakam ve _ içermeli")
        fid = str(f.get("id") or name)[:40]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", fid) or fid in ids:
            raise PostError("fonksiyon kimliği geçersiz veya yinelenmiş")
        ids.add(fid)
        params = f.get("params") if isinstance(f.get("params"), dict) else {}
        txt = json.dumps(params)
        if len(txt) > 200000:
            raise PostError(f"{name}: parametreler çok büyük")
        out.append({"id": fid, "kind": f["kind"], "name": name, "enabled": f.get("enabled", True) is not False,
                    "params": params})
    names = [f["name"] for f in out]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise PostError(f"Aynı ad birden çok fonksiyonda: {', '.join(sorted(dup))}")
    d = load(case)
    d["version"] = 1
    d["funcs"] = out
    if isinstance(settings, dict):
        d["settings"] = {k: settings[k] for k in ("times", "parallel", "reconstruct") if k in settings}
    _json_write(os.path.join(case, STATE_FILE), d)
    return d


def save_last(case, data):
    _json_write(os.path.join(case, LAST_FILE), data)


def load_last(case):
    try:
        with open(os.path.join(case, LAST_FILE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------------------------------------------
# installed OpenFOAM functions (postProcess -list) and their argument hints
# ---------------------------------------------------------------------------------------------------------------

_LIST_CACHE = {}


def parse_list_output(text):
    m = re.search(r"Available configured functionObjects:\s*\d+\s*\((.*?)\)", text, re.S)
    if not m:
        return []
    return [x.strip() for x in m.group(1).split() if x.strip()]


def func_file(etc, name):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name or ""):
        return None
    root = os.path.join(etc, "caseDicts", "postProcessing")
    for dp, dirs, files in os.walk(root):
        if name in files:
            return os.path.join(dp, name)
    return None


PLACE_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s+(.*<[^>]+>.*?);?\s*$")


def func_hint(etc, name):
    """Description and arguments of a configured function (from $FOAM_ETC/caseDicts/postProcessing)."""
    p = func_file(etc, name)
    if not p:
        return None
    with open(p, encoding="utf-8", errors="replace") as f:
        text = f.read()
    desc = ""
    m = re.search(r"Description\s*\n(.*?)\n\s*\\\*-+", text, re.S)
    if m:
        desc = " ".join(x.strip() for x in m.group(1).splitlines() if x.strip())
    body = text.split("\\*---------------------------------------------------------------------------*/", 1)[-1]
    args = []
    for ln in body.splitlines():
        s = ln.strip()
        if not s or s.startswith(("//", "#")):
            continue
        mm = PLACE_RE.match(s)
        if mm:
            args.append({"name": mm.group(1), "placeholder": mm.group(2).strip().rstrip(";").strip()})
    if not args:
        call = name
    elif len(args) == 1 and args[0]["name"] in ("field", "fields"):
        call = f"{name}({args[0]['placeholder']})"
    else:
        call = f"{name}(" + ", ".join(f"{a['name']}={a['placeholder']}" for a in args) + ")"
    body_lines = [x for x in body.splitlines() if x.strip() and not x.startswith("// *")]
    return {"name": name, "file": os.path.relpath(p, etc).replace(os.sep, "/"), "description": desc, "args": args,
            "call": call, "text": "\n".join(body_lines[:60])}
