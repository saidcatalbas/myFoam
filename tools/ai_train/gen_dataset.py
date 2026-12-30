"""
Deterministic verified TR + EN CFD/CHT dataset generator for myFoam Phase 2 (Qwen3-8B SFT + GRPO).

Generates:
  - tools/ai_train/data/train.jsonl        (default 4,800 SFT + repair conversations)
  - tools/ai_train/data/val.jsonl          (default 300 held-out conversations)
  - tools/ai_train/data/test.jsonl         (default 300 held-out conversations)
  - tools/ai_train/data/grpo_prompts.jsonl (default 1,200 diverse prompts + reference specs for GRPO RL)
  - tools/ai_train/eval_suite.jsonl        (60 curated gold benchmark prompts tracked in git)

Every single target plan is strictly validated through `server/aispec.py:validate_plan()` before being
written, guaranteeing 100% schema & physics consistency. Every prompt uses the EXACT same system prompt
as `server/aillm.py:system_prompt()`.

Usage:
  py -3 tools/ai_train/gen_dataset.py
  py -3 tools/ai_train/gen_dataset.py --n-train 4800 --n-val 300 --n-test 300 --seed 42
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

import aillm as AL  # noqa: E402
import aispec as SP  # noqa: E402
import catalog as C  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent / "data"
EVAL_GOLD_PATH = Path(__file__).resolve().parent / "eval_suite.jsonl"

# ---------------------------------------------------------------------------
# Multilingual vocabulary & natural unit/number formatting helpers
# ---------------------------------------------------------------------------

MAT_NAMES = {
    "ss304": {
        "tr": ["SS304", "304 paslanmaz çelik", "paslanmaz 304", "AISI 304 paslanmaz", "paslanmaz celik 304"],
        "en": ["SS304", "304 stainless steel", "AISI 304 stainless", "stainless steel 304"],
    },
    "ss316": {
        "tr": ["SS316", "316 paslanmaz çelik", "AISI 316", "316L paslanmaz"],
        "en": ["SS316", "316 stainless steel", "AISI 316L", "stainless 316"],
    },
    "copper": {
        "tr": ["bakır", "bakir", "Cu", "saf bakır"],
        "en": ["copper", "Cu", "pure copper"],
    },
    "aluminium": {
        "tr": ["alüminyum", "aluminyum", "Al", "alüminyum alaşım"],
        "en": ["aluminium", "aluminum", "Al"],
    },
    "steel": {
        "tr": ["karbon çeliği", "çelik", "celik", "karbon çelik"],
        "en": ["carbon steel", "steel", "mild steel"],
    },
    "brass": {
        "tr": ["pirinç", "pirinc", "sarı pirinç"],
        "en": ["brass", "yellow brass"],
    },
    "titanium": {
        "tr": ["titanyum", "Ti"],
        "en": ["titanium", "Ti"],
    },
    "insulation": {
        "tr": ["yalıtım", "yalitim", "taş yünü yalıtım", "ısı yalıtımı", "izolasyon"],
        "en": ["insulation", "rockwool insulation", "thermal insulation", "mineral wool"],
    },
    "plastic": {
        "tr": ["plastik", "ABS plastik", "polimer", "PVC plastik"],
        "en": ["plastic", "ABS plastic", "polymer"],
    },
    "glass": {
        "tr": ["cam", "borosilikat cam"],
        "en": ["glass", "borosilicate glass"],
    },
    "silicon": {
        "tr": ["silisyum", "Si"],
        "en": ["silicon", "Si"],
    },
    "concrete": {
        "tr": ["beton"],
        "en": ["concrete"],
    },
    "fr4": {
        "tr": ["FR4", "PCB (FR4)"],
        "en": ["FR4", "PCB FR4"],
    },
}

FLUID_NAMES = {
    "water": {"tr": ["su", "sıvı su", "soğutma suyu"], "en": ["water", "liquid water", "cooling water"]},
    "air": {"tr": ["hava", "ortam havası", "kuru hava"], "en": ["air", "ambient air", "dry air"]},
}

# Spoken-number dictionary for realistic ASR / voice-dictation prompts
TR_SPOKEN_NUMS = {
    1: "bir", 1.5: "bir buçuk", 2: "iki", 2.5: "iki buçuk", 3: "üç", 4: "dört",
    5: "beş", 6: "altı", 8: "sekiz", 10: "on", 12: "on iki", 15: "on beş",
    20: "yirmi", 25: "yirmi beş", 30: "otuz", 40: "kırk", 45: "kırk beş",
    50: "elli", 60: "altmış", 65: "altmış beş", 70: "yetmiş", 80: "seksen",
    90: "doksan", 100: "yüz", 120: "yüz yirmi", 150: "yüz elli", 200: "iki yüz",
}
EN_SPOKEN_NUMS = {
    1: "one", 1.5: "one and a half", 2: "two", 2.5: "two and a half", 3: "three", 4: "four",
    5: "five", 6: "six", 8: "eight", 10: "ten", 12: "twelve", 15: "fifteen",
    20: "twenty", 25: "twenty five", 30: "thirty", 40: "forty", 45: "forty five",
    50: "fifty", 60: "sixty", 65: "sixty five", 70: "seventy", 80: "eighty",
    90: "ninety", 100: "one hundred", 120: "one hundred twenty", 150: "one hundred fifty",
}


def _fmt_num(x, digits=3):
    if abs(x - round(x)) < 1e-6:
        return str(int(round(x)))
    return f"{x:.{digits}f}".rstrip("0").rstrip(".")


def _maybe_spoken(rng, val, lang, spoken_prob=0.14):
    if rng.random() < spoken_prob:
        table = TR_SPOKEN_NUMS if lang == "tr" else EN_SPOKEN_NUMS
        for k, word in table.items():
            if abs(val - k) < 1e-6:
                return word
    return _fmt_num(val)


def fmt_len(rng, meters, lang, allow_spoken=False):
    """Format a length in meters as mm, cm, or m naturally."""
    sp = 0.16 if allow_spoken else 0.0
    if meters < 0.015:
        v = round(meters * 1000.0, 3)
        u = rng.choice(["mm", "milimetre", "milim"] if (lang == "tr" and allow_spoken) else ["mm"])
        return f"{_maybe_spoken(rng, v, lang, sp)} {u}"
    if meters < 0.45:
        choice = rng.choice(["mm", "cm", "cm", "m"])
        if choice == "mm":
            v = round(meters * 1000.0, 2)
            return f"{_maybe_spoken(rng, v, lang, sp)} mm"
        if choice == "cm":
            v = round(meters * 100.0, 2)
            u = rng.choice(["cm", "santim", "santimetre"] if (lang == "tr" and allow_spoken) else ["cm"])
            return f"{_maybe_spoken(rng, v, lang, sp)} {u}"
        return f"{_fmt_num(meters, 4)} m"
    choice = rng.choice(["m", "m", "cm", "mm"])
    if choice == "m":
        return f"{_fmt_num(meters, 3)} m"
    if choice == "cm":
        return f"{_fmt_num(meters * 100.0, 1)} cm"
    return f"{_fmt_num(meters * 1000.0, 0)} mm"


def fmt_temp(rng, kelvin, lang, allow_spoken=False):
    c = round(kelvin - 273.15, 2)
    sp = 0.15 if allow_spoken else 0.0
    if abs(c - 20.0) < 0.05 and rng.random() < 0.35:
        return rng.choice(["oda sıcaklığında", "oda sıcaklığı (20 °C)"] if lang == "tr" else ["at room temperature", "room temperature (20 °C)"])
    if rng.random() < 0.15:
        return f"{_fmt_num(kelvin, 2)} K"
    if lang == "tr":
        unit = rng.choice(["°C", "derece", "C", "°C"])
    else:
        unit = rng.choice(["°C", "C", "degrees C", "°C"])
    return f"{_maybe_spoken(rng, c, lang, sp)} {unit}"


def fmt_flow(rng, U, D, lang):
    """Either express flow as velocity (m/s) or volumetric flow rate (L/min, m3/h) returning (text, bc_dict)."""
    area = math.pi * (D / 2.0) ** 2
    if rng.random() < 0.28:
        q_m3s = U * area
        if q_m3s * 60000.0 >= 0.5 and q_m3s * 60000.0 <= 500.0 and rng.random() < 0.7:
            lpm = round(q_m3s * 60000.0, 2)
            q_exact = round(lpm / 60000.0, 8)
            u_lbl = rng.choice(["L/dk", "litre/dakika", "L/min"] if lang == "tr" else ["L/min", "LPM", "liters per minute"])
            return f"{_fmt_num(lpm, 2)} {u_lbl}", {"role": "flowRateInlet", "Q": q_exact}
        m3h = round(q_m3s * 3600.0, 2)
        if m3h >= 0.05:
            q_exact = round(m3h / 3600.0, 8)
            u_lbl = rng.choice(["m³/saat", "m3/h"] if lang == "tr" else ["m³/h", "m3/h"])
            return f"{_fmt_num(m3h, 2)} {u_lbl}", {"role": "flowRateInlet", "Q": q_exact}
    return f"{_fmt_num(U, 3)} m/s", {"role": "normalVelocityInlet", "Un": round(U, 4)}


def pick_mat(rng, mat, lang):
    return rng.choice(MAT_NAMES[mat][lang])


def pick_fluid(rng, fl, lang):
    return rng.choice(FLUID_NAMES[fl][lang])


def _de_turkify(text):
    """Simulate keyboard/ASR input without Turkish diacritics."""
    return text.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))


def _maybe_asr_noise(rng, text, lang):
    """Occasionally inject realistic voice-dictation characteristics (lowercase start, fewer commas, no diacritics)."""
    r = rng.random()
    if r < 0.12 and lang == "tr":
        text = _de_turkify(text)
    if rng.random() < 0.10:
        text = text.replace(";", ",").replace("°C", " C")
        if text and text[0].isupper() and not text[:3].isupper():
            text = text[0].lower() + text[1:]
    return text


def _turb_for_re(re_val):
    if re_val < 2300.0:
        return "laminar", None
    return "RAS", "kOmegaSST"


def _canonicalize(plan):
    vr = SP.validate_plan(plan)
    if not vr["ok"]:
        raise ValueError(f"Generated invalid plan: {vr['errors']}\n{json.dumps(plan, indent=2)}")
    return vr["plan"]


def _assump(key, label, unit, value, reason):
    return {"key": key, "label": label, "unit": unit, "value": value, "reason": reason}


# ---------------------------------------------------------------------------
# Scenario generators (all 13 geometry kinds)
# ---------------------------------------------------------------------------

def gen_bend(rng, lang):
    spoken = rng.random() < 0.30
    fluid = rng.choices(["water", "air"], weights=[0.78, 0.22])[0]
    n_layers = rng.choices([0, 1, 2, 3], weights=[0.20, 0.30, 0.42, 0.08])[0]
    D = rng.choice([0.012, 0.016, 0.02, 0.025, 0.032, 0.04, 0.05, 0.08, 0.1])
    angle = rng.choices([90, 45, 60, 120, 180], weights=[0.65, 0.12, 0.08, 0.05, 0.10])[0]
    Lin = rng.choice([0.08, 0.1, 0.12, 0.15, 0.2, 0.25, 0.3, 0.4])
    Lout = Lin if rng.random() < 0.72 else rng.choice([0.08, 0.12, 0.15, 0.2, 0.3, 0.4])

    layer_specs = []
    if n_layers > 0:
        pipe_mats = ["ss304", "ss316", "steel", "copper", "aluminium", "brass", "titanium", "plastic"]
        coat_mats = ["copper", "insulation", "aluminium", "plastic", "steel", "brass"]
        m1 = rng.choice(pipe_mats)
        t1 = rng.choice([0.001, 0.0015, 0.002, 0.0025, 0.003, 0.004, 0.005])
        layer_specs.append({"name": m1, "thickness": t1, "material": m1})
        if n_layers >= 2:
            m2 = rng.choice([m for m in coat_mats if m != m1])
            t2 = rng.choice([0.001, 0.0015, 0.002, 0.003, 0.005, 0.008, 0.01])
            layer_specs.append({"name": m2, "thickness": t2, "material": m2})
        if n_layers >= 3:
            m3 = rng.choice([m for m in ["insulation", "plastic", "aluminium", "steel"] if m not in (m1, m2)])
            t3 = rng.choice([0.0015, 0.002, 0.004, 0.006])
            layer_specs.append({"name": m3, "thickness": t3, "material": m3})

    tot_wall = sum(x["thickness"] for x in layer_specs)
    r_out = D / 2.0 + tot_wall
    omit_D = rng.random() < 0.28
    omit_R = rng.random() < 0.65
    omit_U = rng.random() < 0.30
    omit_h = n_layers > 0 and rng.random() < 0.45

    if omit_D:
        D = 0.02
        r_out = D / 2.0 + tot_wall
    R = round(max(1.5 * D, r_out * 1.6), 4) if omit_R else round(max(r_out * 1.5, rng.choice([1.5, 2.0, 2.5, 3.0]) * D), 4)

    U = (0.5 if fluid == "water" else 5.0) if omit_U else (
        rng.choice([0.2, 0.3, 0.5, 0.8, 1.0, 1.5, 2.0, 3.0]) if fluid == "water"
        else rng.choice([2.0, 4.0, 5.0, 8.0, 10.0, 15.0, 20.0])
    )
    T_in = rng.choice([283.15, 288.15, 293.15, 298.15, 303.15, 313.15, 333.15, 353.15])
    T_amb = rng.choice([278.15, 293.15, 298.15, 313.15, 323.15, 338.15, 353.15, 373.15])
    if abs(T_amb - T_in) < 10.0:
        T_amb = T_in + rng.choice([35.0, 45.0, -25.0])
    T_amb = max(268.15, T_amb)

    h_amb = 15.0 if omit_h else rng.choice([8.0, 10.0, 15.0, 20.0, 25.0, 40.0, 60.0, 100.0])
    outer_bc_type = "solidConvection" if n_layers > 0 else "wall"
    if n_layers > 0 and rng.random() < 0.18:
        outer_bc_type = rng.choice(["solidFixedT", "solidHeatFlux"])
        omit_h = False

    re_val = U * D / SP.FLUID_PROPS[fluid]["nu"]
    turb, tmod = _turb_for_re(re_val)

    flow_txt, in_bc = (None, {"role": "normalVelocityInlet", "Un": U}) if omit_U else fmt_flow(rng, U, D, lang)
    in_bc["T"] = T_in
    in_bc["I"] = 0.05

    bcs = {"inlet": in_bc, "outlet": {"role": "pressureOutlet", "p": 0.0, "T": T_in}}
    q_flux = rng.choice([500.0, 1000.0, 2500.0, 5000.0])
    if n_layers > 0:
        if outer_bc_type == "solidConvection":
            bcs["outer_wall"] = {"role": "solidConvection", "h": h_amb, "Ta": T_amb}
        elif outer_bc_type == "solidFixedT":
            bcs["outer_wall"] = {"role": "solidFixedT", "T": T_amb}
        else:
            bcs["outer_wall"] = {"role": "solidHeatFlux", "q": q_flux}
        bcs["ends"] = {"role": "solidAdiabatic"}
    else:
        if rng.random() < 0.35:
            bcs["wall"] = {"role": "wall", "thermal": "fixedT", "T": T_amb}
        else:
            bcs["wall"] = {"role": "wall", "thermal": "adiabatic"}

    assumptions = []
    if omit_D:
        assumptions.append(_assump("geometry.params.D", "Pipe inner diameter", "m", D, "Inner diameter not specified; assumed 20 mm."))
    if omit_R:
        assumptions.append(_assump("geometry.params.R", "Bend centerline radius", "m", R, f"Bend radius not specified; assumed {R*1000:.1f} mm."))
    if omit_U:
        assumptions.append(_assump("boundaries.inlet.Un", f"{fluid.capitalize()} inlet velocity", "m/s", U, f"Flow velocity/rate not specified; assumed {U} m/s."))
    if omit_h and outer_bc_type == "solidConvection":
        assumptions.append(_assump("boundaries.outer_wall.h", "Ambient convection coefficient h", "W/(m^2*K)", h_amb, f"Outer heat transfer coefficient not specified; assumed {h_amb} W/(m^2*K)."))

    mode = "cht" if n_layers > 0 else ("buoyant" if bcs.get("wall", {}).get("thermal") == "fixedT" else "incompressible")
    outputs = ["T_out", "pressure_drop", "heat_balance", "report"] if mode == "cht" else (
        ["T_out", "pressure_drop", "report"] if mode == "buoyant" else ["pressure_drop", "report"]
    )
    end_t = 200 if mode == "cht" else 250

    case_name = f"bend_{int(angle)}_{'_'.join(x['material'] for x in layer_specs) if layer_specs else fluid}"
    lay_desc = " + ".join(f"{x['thickness']*1000:.1f} mm {x['material']}" for x in layer_specs)
    summary = (
        f"{int(angle)}° elbow ({Lin*100:.0f}/{Lout*100:.0f} cm legs, D={D*1000:.0f} mm)"
        + (f" with {lay_desc}" if lay_desc else "")
        + f", {fluid} at {T_in-273.15:.0f} °C."
    )

    plan = _canonicalize({
        "schema": SP.SCHEMA_ID,
        "caseName": case_name,
        "summary": summary,
        "geometry": {
            "kind": "bend",
            "units": "m",
            "params": {"D": D, "R": R, "angle": angle, "Lin": Lin, "Lout": Lout},
            "layers": layer_specs,
            "domain": None,
        },
        "physics": {
            "mode": mode, "steady": True, "turbulence": turb, "turbModel": tmod,
            "fluid": fluid, "gravity": [0.0, 0.0, 0.0], "endTime": end_t, "T0": T_in,
        },
        "boundaries": bcs,
        "mesh": {"quality": "fast", "layers": False},
        "outputs": outputs,
        "assumptions": assumptions,
    })

    # Natural prompt construction (TR or EN, varied style)
    fl_s = pick_fluid(rng, fluid, lang)
    leg_s = (
        f"uzunlukları {fmt_len(rng, Lin, 'tr', spoken)}" if Lin == Lout
        else f"giriş kolu {fmt_len(rng, Lin, 'tr', spoken)}, çıkış kolu {fmt_len(rng, Lout, 'tr', spoken)}"
    ) if lang == "tr" else (
        f"{fmt_len(rng, Lin, 'en', spoken)} legs" if Lin == Lout
        else f"inlet leg {fmt_len(rng, Lin, 'en', spoken)} and outlet leg {fmt_len(rng, Lout, 'en', spoken)}"
    )

    if lang == "tr":
        bend_nm = "L boru" if angle == 90 else (f"{int(angle)} derece dirsek boru" if angle != 180 else "U dönüşlü (180 derece) boru")
        parts = []
        if n_layers == 0:
            parts.append(f"{bend_nm}, {leg_s}" + ("" if omit_D else f", iç çapı {fmt_len(rng, D, 'tr', spoken)}") + ("" if omit_R else f", dirsek yarıçapı {fmt_len(rng, R, 'tr', spoken)}"))
        elif n_layers == 1:
            l0 = layer_specs[0]
            parts.append(f"Et kalınlığı {fmt_len(rng, l0['thickness'], 'tr', spoken)} olan {pick_mat(rng, l0['material'], 'tr')} bir {bend_nm}, {leg_s}" + ("" if omit_D else f", iç çap {fmt_len(rng, D, 'tr', spoken)}") + ("" if omit_R else f", büküm yarıçapı {fmt_len(rng, R, 'tr', spoken)}"))
        elif n_layers == 2:
            l0, l1 = layer_specs[0], layer_specs[1]
            parts.append(
                rng.choice([
                    f"Et kalınlığı {fmt_len(rng, l0['thickness'], 'tr', spoken)} olan bir {bend_nm} ({leg_s}). Boru malzemesi {pick_mat(rng, l0['material'], 'tr')}, borunun dışını saran {fmt_len(rng, l1['thickness'], 'tr', spoken)} kaplama ise {pick_mat(rng, l1['material'], 'tr')}" + ("" if omit_D else f". İç çap {fmt_len(rng, D, 'tr', spoken)}") + ("" if omit_R else f", dirsek yarıçapı {fmt_len(rng, R, 'tr', spoken)}"),
                    f"{int(angle)}° {bend_nm}: {leg_s}" + ("" if omit_D else f", D={fmt_len(rng, D, 'tr')}") + ("" if omit_R else f", R={fmt_len(rng, R, 'tr')}") + f"; iç duvar {fmt_len(rng, l0['thickness'], 'tr', spoken)} {pick_mat(rng, l0['material'], 'tr')}, dış kaplama {fmt_len(rng, l1['thickness'], 'tr', spoken)} {pick_mat(rng, l1['material'], 'tr')}",
                ])
            )
        else:
            l0, l1, l2 = layer_specs
            parts.append(f"Üç katmanlı {bend_nm} ({leg_s}" + ("" if omit_D else f", iç çap {fmt_len(rng, D, 'tr')}") + ("" if omit_R else f", R={fmt_len(rng, R, 'tr')}") + f"): iç boru {fmt_len(rng, l0['thickness'], 'tr')} {pick_mat(rng, l0['material'], 'tr')}, orta katman {fmt_len(rng, l1['thickness'], 'tr')} {pick_mat(rng, l1['material'], 'tr')}, en dışta {fmt_len(rng, l2['thickness'], 'tr')} {pick_mat(rng, l2['material'], 'tr')}")

        if omit_U:
            parts.append(f"İçinden {fmt_temp(rng, T_in, 'tr', spoken)} {fl_s} akıyor")
        else:
            parts.append(f"İçinden {fmt_temp(rng, T_in, 'tr', spoken)} sıcaklıkta {flow_txt} ile {fl_s} geçiyor")

        if n_layers > 0:
            if outer_bc_type == "solidConvection":
                h_txt = "" if omit_h else f" (h = {_fmt_num(h_amb)} W/m²K)"
                parts.append(f"Dış ortam sıcaklığı {fmt_temp(rng, T_amb, 'tr', spoken)}{h_txt}")
            elif outer_bc_type == "solidFixedT":
                parts.append(f"Dış yüzey sabit {fmt_temp(rng, T_amb, 'tr', spoken)} sıcaklıkta tutuluyor")
            else:
                parts.append(f"Dış yüzeye {_fmt_num(q_flux)} W/m² sabit ısı akısı uygulanıyor")
        elif mode == "buoyant":
            parts.append(f"Boru duvarı sabit {fmt_temp(rng, T_amb, 'tr', spoken)} sıcaklıkta")

        ask = rng.choice([
            "Çıkış sıcaklığını ve basınç düşüşlerini bilmek istiyorum.",
            "Çıkış sıcaklığı, basınç kaybı ve ısı geçişini hesaplayıp raporla.",
            "Basınç düşüşünü ve outlet sıcaklığını çıkar.",
        ] if mode != "incompressible" else [
            "Basınç düşüşünü hesapla ve rapor oluştur.",
            "Dirsekteki toplam basınç kaybı ne kadar olur?",
        ])
        parts.append(ask)
        prompt = ". ".join(p.rstrip(".") for p in parts)
    else:
        bend_nm = "L-pipe" if angle == 90 else (f"{int(angle)}-degree elbow pipe" if angle != 180 else "180-degree U-bend pipe")
        parts = []
        if n_layers == 0:
            parts.append(f"A {bend_nm} with {leg_s}" + ("" if omit_D else f", inner diameter {fmt_len(rng, D, 'en', spoken)}") + ("" if omit_R else f", bend radius {fmt_len(rng, R, 'en', spoken)}"))
        elif n_layers == 1:
            l0 = layer_specs[0]
            parts.append(f"A {bend_nm} ({leg_s}" + ("" if omit_D else f", ID {fmt_len(rng, D, 'en', spoken)}") + ("" if omit_R else f", R={fmt_len(rng, R, 'en')}") + f") with a {fmt_len(rng, l0['thickness'], 'en', spoken)} {pick_mat(rng, l0['material'], 'en')} wall")
        elif n_layers == 2:
            l0, l1 = layer_specs[0], layer_specs[1]
            parts.append(f"A {bend_nm} with {leg_s}" + ("" if omit_D else f" and {fmt_len(rng, D, 'en', spoken)} bore") + ("" if omit_R else f", centerline radius {fmt_len(rng, R, 'en')}") + f": {fmt_len(rng, l0['thickness'], 'en', spoken)} {pick_mat(rng, l0['material'], 'en')} pipe wrapped in a {fmt_len(rng, l1['thickness'], 'en', spoken)} {pick_mat(rng, l1['material'], 'en')} outer layer")
        else:
            l0, l1, l2 = layer_specs
            parts.append(f"Three-layer {bend_nm} ({leg_s}" + ("" if omit_D else f", ID {fmt_len(rng, D, 'en')}") + ("" if omit_R else f", R={fmt_len(rng, R, 'en')}") + f"): inner {fmt_len(rng, l0['thickness'], 'en')} {pick_mat(rng, l0['material'], 'en')}, middle {fmt_len(rng, l1['thickness'], 'en')} {pick_mat(rng, l1['material'], 'en')}, outer {fmt_len(rng, l2['thickness'], 'en')} {pick_mat(rng, l2['material'], 'en')}")

        if omit_U:
            parts.append(f"{fl_s.capitalize()} flows inside at {fmt_temp(rng, T_in, 'en', spoken)}")
        else:
            parts.append(f"{fl_s.capitalize()} enters at {fmt_temp(rng, T_in, 'en', spoken)} with {flow_txt}")

        if n_layers > 0:
            if outer_bc_type == "solidConvection":
                h_txt = "" if omit_h else f" with h={_fmt_num(h_amb)} W/(m^2*K)"
                parts.append(f"Ambient temperature outside is {fmt_temp(rng, T_amb, 'en', spoken)}{h_txt}")
            elif outer_bc_type == "solidFixedT":
                parts.append(f"Outer surface is held at {fmt_temp(rng, T_amb, 'en', spoken)}")
            else:
                parts.append(f"Constant heat flux of {_fmt_num(q_flux)} W/m^2 on outer wall")
        elif mode == "buoyant":
            parts.append(f"Pipe wall temperature is fixed at {fmt_temp(rng, T_amb, 'en', spoken)}")

        ask = rng.choice([
            "Find the outlet temperature and pressure drop.",
            "Calculate outlet temperature, pressure drop, and heat balance, and generate a report.",
        ] if mode != "incompressible" else [
            "Compute the pressure drop across the elbow and produce a report.",
        ])
        parts.append(ask)
        prompt = ". ".join(p.rstrip(".") for p in parts)

    return _maybe_asr_noise(rng, prompt, lang), plan, "bend"


def gen_pipe(rng, lang):
    spoken = rng.random() < 0.25
    fluid = rng.choices(["water", "air"], weights=[0.7, 0.3])[0]
    n_layers = rng.choices([0, 1, 2], weights=[0.35, 0.35, 0.30])[0]
    D = rng.choice([0.01, 0.015, 0.02, 0.025, 0.04, 0.05, 0.08, 0.1])
    L = rng.choice([0.15, 0.25, 0.3, 0.5, 0.8, 1.0, 1.5])
    layer_specs = []
    if n_layers >= 1:
        m1 = rng.choice(["ss304", "ss316", "steel", "copper", "aluminium", "brass", "plastic"])
        t1 = rng.choice([0.0015, 0.002, 0.003, 0.004, 0.005])
        layer_specs.append({"name": m1, "thickness": t1, "material": m1})
    if n_layers >= 2:
        m2 = rng.choice([m for m in ["insulation", "copper", "aluminium", "plastic", "glass"] if m != layer_specs[0]["material"]])
        t2 = rng.choice([0.002, 0.005, 0.008, 0.01, 0.015])
        layer_specs.append({"name": m2, "thickness": t2, "material": m2})

    omit_U = rng.random() < 0.25
    omit_h = n_layers > 0 and rng.random() < 0.45
    U = (0.5 if fluid == "water" else 5.0) if omit_U else (
        rng.choice([0.15, 0.4, 0.8, 1.2, 2.0, 3.0]) if fluid == "water" else rng.choice([1.5, 4.0, 8.0, 12.0, 20.0])
    )
    T_in = rng.choice([288.15, 293.15, 313.15, 333.15, 353.15])
    T_amb = rng.choice([278.15, 293.15, 298.15, 333.15, 363.15])
    if abs(T_amb - T_in) < 10.0:
        T_amb = max(273.15, T_in + rng.choice([40.0, -30.0]))
    h_amb = 15.0 if omit_h else rng.choice([10.0, 15.0, 25.0, 50.0, 120.0])

    re_val = U * D / SP.FLUID_PROPS[fluid]["nu"]
    turb, tmod = _turb_for_re(re_val)
    flow_txt, in_bc = (None, {"role": "normalVelocityInlet", "Un": U}) if omit_U else fmt_flow(rng, U, D, lang)
    in_bc["T"] = T_in
    in_bc["I"] = 0.05

    bcs = {"inlet": in_bc, "outlet": {"role": "pressureOutlet", "p": 0.0, "T": T_in}}
    if n_layers > 0:
        bcs["outer_wall"] = {"role": "solidConvection", "h": h_amb, "Ta": T_amb}
        bcs["ends"] = {"role": "solidAdiabatic"}
        mode = "cht"
        outputs = ["T_out", "pressure_drop", "heat_balance", "report"]
    else:
        heated = rng.random() < 0.4
        if heated:
            q_val = rng.choice([1000.0, 3000.0, 8000.0])
            bcs["wall"] = {"role": "wall", "thermal": "heatFlux", "q": q_val}
            mode = "buoyant"
            outputs = ["T_out", "pressure_drop", "report"]
        else:
            bcs["wall"] = {"role": "wall", "thermal": "adiabatic"}
            mode = "incompressible"
            outputs = ["pressure_drop", "report"]

    assumptions = []
    if omit_U:
        assumptions.append(_assump("boundaries.inlet.Un", f"{fluid.capitalize()} inlet velocity", "m/s", U, f"Flow velocity not given; assumed {U} m/s."))
    if omit_h:
        assumptions.append(_assump("boundaries.outer_wall.h", "Ambient convection coefficient h", "W/(m^2*K)", h_amb, f"Outer convection h not given; assumed {h_amb} W/(m^2*K)."))

    plan = _canonicalize({
        "schema": SP.SCHEMA_ID,
        "caseName": f"pipe_{'_'.join(x['material'] for x in layer_specs) if layer_specs else fluid}",
        "summary": f"Straight pipe (L={L} m, D={D*1000:.0f} mm) with {fluid}" + (f" and {len(layer_specs)} solid layer(s)." if layer_specs else "."),
        "geometry": {"kind": "pipe", "units": "m", "params": {"D": D, "L": L}, "layers": layer_specs, "domain": None},
        "physics": {"mode": mode, "steady": True, "turbulence": turb, "turbModel": tmod, "fluid": fluid, "gravity": [0.0, 0.0, 0.0], "endTime": 200, "T0": T_in},
        "boundaries": bcs,
        "mesh": {"quality": "fast", "layers": False},
        "outputs": outputs,
        "assumptions": assumptions,
    })

    fl_s = pick_fluid(rng, fluid, lang)
    if lang == "tr":
        layer_desc = ""
        if n_layers == 1:
            l0 = layer_specs[0]
            layer_desc = f", et kalınlığı {fmt_len(rng, l0['thickness'], 'tr', spoken)} {pick_mat(rng, l0['material'], 'tr')}"
        elif n_layers == 2:
            l0, l1 = layer_specs
            layer_desc = f", iç duvar {fmt_len(rng, l0['thickness'], 'tr', spoken)} {pick_mat(rng, l0['material'], 'tr')}, dışı {fmt_len(rng, l1['thickness'], 'tr', spoken)} {pick_mat(rng, l1['material'], 'tr')} kaplı"
        fl_part = f"{fmt_temp(rng, T_in, 'tr', spoken)} {fl_s}" if omit_U else f"{fmt_temp(rng, T_in, 'tr', spoken)} sıcaklıkta {flow_txt} debili/hızlı {fl_s}"
        if n_layers > 0:
            bc_part = f"Dış ortam {fmt_temp(rng, T_amb, 'tr', spoken)}" + ("" if omit_h else f" ve taşınım katsayısı h={_fmt_num(h_amb)} W/m²K")
            ask = "Çıkış sıcaklığını, ısı kaybını/kazancını ve basınç düşüşünü hesapla."
        elif mode == "buoyant":
            bc_part = f"Boru çeperinden {_fmt_num(bcs['wall']['q'])} W/m² sabit ısı akısı veriliyor"
            ask = "Çıkış sıcaklığı ve basınç düşüşünü bul."
        else:
            bc_part = "Boru duvarı adyabatik"
            ask = "Boru boyunca basınç düşüşünü hesapla."
        prompt = f"Uzunluğu {fmt_len(rng, L, 'tr', spoken)}, iç çapı {fmt_len(rng, D, 'tr', spoken)} düz boru{layer_desc}. İçinden {fl_part} akıyor. {bc_part}. {ask}"
    else:
        layer_desc = ""
        if n_layers == 1:
            l0 = layer_specs[0]
            layer_desc = f" with {fmt_len(rng, l0['thickness'], 'en', spoken)} {pick_mat(rng, l0['material'], 'en')} wall"
        elif n_layers == 2:
            l0, l1 = layer_specs
            layer_desc = f" with {fmt_len(rng, l0['thickness'], 'en', spoken)} {pick_mat(rng, l0['material'], 'en')} inner wall and {fmt_len(rng, l1['thickness'], 'en', spoken)} {pick_mat(rng, l1['material'], 'en')} outer layer"
        fl_part = f"{fl_s} at {fmt_temp(rng, T_in, 'en', spoken)}" if omit_U else f"{fl_s} at {fmt_temp(rng, T_in, 'en', spoken)} ({flow_txt})"
        if n_layers > 0:
            bc_part = f"Outside ambient is {fmt_temp(rng, T_amb, 'en', spoken)}" + ("" if omit_h else f" (h={_fmt_num(h_amb)} W/m²K)")
            ask = "Compute outlet temperature, heat transfer, and pressure drop."
        elif mode == "buoyant":
            bc_part = f"Wall heat flux is {_fmt_num(bcs['wall']['q'])} W/m²"
            ask = "Compute outlet temperature and pressure drop."
        else:
            bc_part = "Adiabatic wall"
            ask = "Compute pressure drop."
        prompt = f"Straight pipe of length {fmt_len(rng, L, 'en', spoken)} and inner diameter {fmt_len(rng, D, 'en', spoken)}{layer_desc}. Internal flow of {fl_part}. {bc_part}. {ask}"

    return _maybe_asr_noise(rng, prompt, lang), plan, "pipe"


def gen_coil(rng, lang):
    fluid = rng.choices(["water", "air"], weights=[0.85, 0.15])[0]
    n_layers = rng.choices([0, 1, 2], weights=[0.35, 0.45, 0.20])[0]
    D = rng.choice([0.012, 0.016, 0.02, 0.025])
    Rc = round(rng.choice([0.06, 0.08, 0.1, 0.12]), 3)
    pitch = round(max(D * 2.2, rng.choice([0.035, 0.04, 0.05, 0.06])), 3)
    turns = rng.choice([1.5, 2.0, 2.5, 3.0, 4.0])
    Lin = rng.choice([0.04, 0.05, 0.08])
    Lout = Lin

    layer_specs = []
    if n_layers >= 1:
        m1 = rng.choice(["copper", "ss304", "ss316", "aluminium", "titanium"])
        t1 = rng.choice([0.0015, 0.002, 0.0025])
        layer_specs.append({"name": m1, "thickness": t1, "material": m1})
    if n_layers >= 2:
        m2 = rng.choice([m for m in ["copper", "insulation", "aluminium"] if m != layer_specs[0]["material"]])
        t2 = rng.choice([0.0015, 0.002, 0.003])
        layer_specs.append({"name": m2, "thickness": t2, "material": m2})

    U = rng.choice([0.3, 0.5, 0.8, 1.2, 1.8]) if fluid == "water" else rng.choice([4.0, 8.0, 12.0])
    T_in = rng.choice([288.15, 293.15, 333.15, 353.15])
    T_amb = 343.15 if T_in < 310 else 293.15
    omit_h = n_layers > 0 and rng.random() < 0.5
    h_amb = 25.0 if omit_h else rng.choice([20.0, 50.0, 100.0, 200.0])

    re_val = U * D / SP.FLUID_PROPS[fluid]["nu"]
    turb, tmod = _turb_for_re(re_val)
    flow_txt, in_bc = fmt_flow(rng, U, D, lang)
    in_bc.update(T=T_in, I=0.05)

    bcs = {"inlet": in_bc, "outlet": {"role": "pressureOutlet", "p": 0.0, "T": T_in}}
    assumptions = []
    if n_layers > 0:
        bcs["outer_wall"] = {"role": "solidConvection", "h": h_amb, "Ta": T_amb}
        bcs["ends"] = {"role": "solidAdiabatic"}
        mode = "cht"
        outputs = ["T_out", "pressure_drop", "heat_balance", "report"]
        if omit_h:
            assumptions.append(_assump("boundaries.outer_wall.h", "Outer convection coefficient h", "W/(m^2*K)", h_amb, "External convection coefficient not specified; assumed 25 W/(m^2*K)."))
    else:
        bcs["wall"] = {"role": "wall", "thermal": "adiabatic"}
        mode = "incompressible"
        outputs = ["pressure_drop", "report"]

    plan = _canonicalize({
        "schema": SP.SCHEMA_ID,
        "caseName": f"coil_{int(turns)}t_{layer_specs[0]['material'] if layer_specs else fluid}",
        "summary": f"Helical coil ({turns} turns, D={D*1000:.0f} mm, Rc={Rc*1000:.0f} mm) with {fluid}.",
        "geometry": {"kind": "coil", "units": "m", "params": {"D": D, "Rc": Rc, "pitch": pitch, "turns": turns, "Lin": Lin, "Lout": Lout}, "layers": layer_specs, "domain": None},
        "physics": {"mode": mode, "steady": True, "turbulence": turb, "turbModel": tmod, "fluid": fluid, "gravity": [0.0, 0.0, 0.0], "endTime": 200, "T0": T_in},
        "boundaries": bcs,
        "mesh": {"quality": "fast", "layers": False},
        "outputs": outputs,
        "assumptions": assumptions,
    })

    fl_s = pick_fluid(rng, fluid, lang)
    if lang == "tr":
        ls = "" if not layer_specs else " (" + " + ".join(f"{fmt_len(rng, x['thickness'], 'tr')} {pick_mat(rng, x['material'], 'tr')}" for x in layer_specs) + " cidarlı)"
        ext = f"Dış ortam {fmt_temp(rng, T_amb, 'tr')}" + ("" if omit_h else f", h={_fmt_num(h_amb)} W/m²K") if n_layers else "Duvarlar adyabatik"
        prompt = f"Helisel serpantin ısı değiştirici{ls}: boru iç çapı {fmt_len(rng, D, 'tr')}, sarım yarıçapı {fmt_len(rng, Rc, 'tr')}, hatve {fmt_len(rng, pitch, 'tr')}, {_fmt_num(turns)} sarım, giriş-çıkış düz boyları {fmt_len(rng, Lin, 'tr')}. İçinden {fmt_temp(rng, T_in, 'tr')} {fl_s} {flow_txt} ile geçiyor. {ext}. Çıkış sıcaklığı ve basınç kaybını hesapla."
    else:
        ls = "" if not layer_specs else " with " + " + ".join(f"{fmt_len(rng, x['thickness'], 'en')} {pick_mat(rng, x['material'], 'en')}" for x in layer_specs)
        ext = f"Outside bath/air at {fmt_temp(rng, T_amb, 'en')}" + ("" if omit_h else f", h={_fmt_num(h_amb)} W/m²K") if n_layers else "Adiabatic walls"
        prompt = f"Helical coil{ls}: tube ID {fmt_len(rng, D, 'en')}, coil radius {fmt_len(rng, Rc, 'en')}, pitch {fmt_len(rng, pitch, 'en')}, {_fmt_num(turns)} turns, {fmt_len(rng, Lin, 'en')} inlet/outlet stubs. {fl_s.capitalize()} at {fmt_temp(rng, T_in, 'en')} flows at {flow_txt}. {ext}. Compute outlet temperature and pressure drop."
    return _maybe_asr_noise(rng, prompt, lang), plan, "coil"


def gen_heatsink(rng, lang):
    mat = rng.choice(["aluminium", "copper", "brass"])
    W = rng.choice([0.05, 0.06, 0.08, 0.1, 0.12])
    Lx = rng.choice([0.05, 0.08, 0.1, 0.12])
    tb = rng.choice([0.004, 0.005, 0.006, 0.008])
    nf = rng.choice([5, 6, 7, 8, 10])
    tf = rng.choice([0.0015, 0.002, 0.0025, 0.003])
    while nf * tf >= 0.7 * W:
        nf -= 1
    hf = rng.choice([0.015, 0.02, 0.025, 0.035, 0.04])
    power = rng.choice([10.0, 20.0, 35.0, 50.0, 75.0, 100.0, 150.0])
    omit_U = rng.random() < 0.3
    U = 2.0 if omit_U else rng.choice([0.8, 1.5, 2.0, 3.0, 5.0, 8.0])
    T_in = rng.choice([293.15, 298.15, 303.15, 313.15])

    assumptions = []
    if omit_U:
        assumptions.append(_assump("boundaries.inlet.U", "Cooling air velocity", "m/s", [U, 0.0, 0.0], f"Airflow velocity not specified; assumed {U} m/s forced convection."))

    plan = _canonicalize({
        "schema": SP.SCHEMA_ID,
        "caseName": f"heatsink_{mat}_{int(power)}w",
        "summary": f"{mat.capitalize()} {nf}-fin heatsink ({W*1000:.0f}x{Lx*1000:.0f} mm) with {power:.0f} W heat load in {U} m/s air.",
        "geometry": {
            "kind": "heatsink", "units": "m",
            "params": {"W": W, "Lx": Lx, "tb": tb, "nf": nf, "tf": tf, "hf": hf, "material": mat, "power": power},
            "layers": [],
            "domain": {"mode": "external", "twoD": False, "up": 1.5, "down": 3.0, "side": 0.6, "top": 1.2, "bottom": 0.0, "ground": True},
        },
        "physics": {"mode": "cht", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST", "fluid": "air", "gravity": [0.0, 0.0, 0.0], "endTime": 250, "T0": T_in},
        "boundaries": {
            "inlet": {"role": "velocityInlet", "U": [U, 0.0, 0.0], "T": T_in, "I": 0.05},
            "outlet": {"role": "pressureOutlet", "p": 0.0, "T": T_in},
            "walls": {"role": "slipWall"},
        },
        "mesh": {"quality": "fast", "layers": False},
        "outputs": ["T_out", "heat_balance", "pressure_drop", "report"],
        "assumptions": assumptions,
    })

    if lang == "tr":
        u_part = f"{fmt_temp(rng, T_in, 'tr')} ortam havası üfleniyor" if omit_U else f"{fmt_temp(rng, T_in, 'tr')} sıcaklıkta {_fmt_num(U)} m/s hava üfleniyor"
        prompt = f"{pick_mat(rng, mat, 'tr')} kanatçıklı soğutucu (heatsink) analizi: taban {fmt_len(rng, W, 'tr')} × {fmt_len(rng, Lx, 'tr')}, taban kalınlığı {fmt_len(rng, tb, 'tr')}, {nf} adet {fmt_len(rng, tf, 'tr')} kalınlıkta ve {fmt_len(rng, hf, 'tr')} yükseklikte kanatçık. Isıl güç {_fmt_num(power)} W. Üzerinden {u_part}. Maksimum soğutucu sıcaklığını ve ısı dengesini hesapla."
    else:
        u_part = f"cooled by {fmt_temp(rng, T_in, 'en')} air" if omit_U else f"cooled by {fmt_temp(rng, T_in, 'en')} air at {_fmt_num(U)} m/s"
        prompt = f"{pick_mat(rng, mat, 'en').capitalize()} finned heatsink: base {fmt_len(rng, W, 'en')} x {fmt_len(rng, Lx, 'en')}, base thickness {fmt_len(rng, tb, 'en')}, {nf} fins ({fmt_len(rng, tf, 'en')} thick, {fmt_len(rng, hf, 'en')} tall), {_fmt_num(power)} W heat load, {u_part}. Find peak solid temperature, outlet air temperature, and heat balance."
    return _maybe_asr_noise(rng, prompt, lang), plan, "heatsink"


def gen_venturi(rng, lang):
    fluid = rng.choices(["water", "air"], weights=[0.7, 0.3])[0]
    D1 = rng.choice([0.04, 0.05, 0.08, 0.1, 0.15, 0.2])
    ratio = rng.choice([0.4, 0.5, 0.6, 0.65])
    d = round(D1 * ratio, 4)
    D2 = D1 if rng.random() < 0.8 else round(D1 * rng.choice([0.85, 1.1]), 4)
    U = rng.choice([0.5, 1.0, 1.5, 2.0, 3.0]) if fluid == "water" else rng.choice([3.0, 5.0, 10.0, 15.0])
    flow_txt, in_bc = fmt_flow(rng, U, D1, lang)
    in_bc["I"] = 0.05
    re_val = U * D1 / SP.FLUID_PROPS[fluid]["nu"]
    turb, tmod = _turb_for_re(re_val)

    plan = _canonicalize({
        "schema": SP.SCHEMA_ID,
        "caseName": f"venturi_{fluid}_{int(D1*1000)}to{int(d*1000)}",
        "summary": f"Venturi meter ({D1*1000:.0f} -> {d*1000:.0f} -> {D2*1000:.0f} mm) with {fluid}.",
        "geometry": {"kind": "venturi", "units": "m", "params": {"D1": D1, "d": d, "D2": D2}, "layers": [], "domain": None},
        "physics": {"mode": "incompressible", "steady": True, "turbulence": turb, "turbModel": tmod, "fluid": fluid, "gravity": [0.0, 0.0, 0.0], "endTime": 300},
        "boundaries": {"inlet": in_bc, "outlet": {"role": "pressureOutlet", "p": 0.0}, "wall": {"role": "wall", "thermal": "adiabatic"}},
        "mesh": {"quality": "fast", "layers": False},
        "outputs": ["pressure_drop", "report"],
        "assumptions": [],
    })

    fl_s = pick_fluid(rng, fluid, lang)
    if lang == "tr":
        d2_s = "" if D2 == D1 else f", çıkış çapı {fmt_len(rng, D2, 'tr')}"
        prompt = f"Giriş çapı {fmt_len(rng, D1, 'tr')}, boğaz çapı {fmt_len(rng, d, 'tr')}{d2_s} olan bir venturi tüpünden {flow_txt} ile {fl_s} akıyor. Basınç düşüşünü ve hız dağılımını hesapla."
    else:
        d2_s = "" if D2 == D1 else f", outlet diameter {fmt_len(rng, D2, 'en')}"
        prompt = f"Venturi nozzle with inlet diameter {fmt_len(rng, D1, 'en')}, throat diameter {fmt_len(rng, d, 'en')}{d2_s}, {fl_s} entering at {flow_txt}. Compute the pressure drop and generate a report."
    return _maybe_asr_noise(rng, prompt, lang), plan, "venturi"


def gen_naca(rng, lang):
    code = rng.choice(["0012", "0015", "0009", "2412", "4412", "4415", "2312"])
    c = rng.choice([0.15, 0.2, 0.3, 0.5, 1.0, 1.5])
    aoa = rng.choice([-2.0, 0.0, 2.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0])
    two_d = rng.random() < 0.82
    span = round(0.2 * c if two_d else rng.choice([1.0, 2.0, 3.0]) * c, 3)
    U = rng.choice([10.0, 15.0, 20.0, 25.0, 30.0, 40.0, 50.0])
    re_val = U * c / SP.FLUID_PROPS["air"]["nu"]
    turb, tmod = _turb_for_re(re_val)

    plan = _canonicalize({
        "schema": SP.SCHEMA_ID,
        "caseName": f"naca_{code}_aoa{int(aoa)}_{'2d' if two_d else '3d'}",
        "summary": f"{'2D' if two_d else '3D'} NACA {code} airfoil (c={c} m, AoA={aoa}°) in {U} m/s air.",
        "geometry": {
            "kind": "naca", "units": "m",
            "params": {"code": code, "c": c, "span": span, "aoa": aoa},
            "layers": [],
            "domain": {"mode": "external", "twoD": two_d, "up": 5.0, "down": 12.0, "side": 5.0, "top": 5.0, "bottom": 5.0},
        },
        "physics": {"mode": "incompressible", "steady": True, "turbulence": turb, "turbModel": tmod, "fluid": "air", "gravity": [0.0, 0.0, 0.0], "endTime": 400},
        "boundaries": {
            "inlet": {"role": "velocityInlet", "U": [U, 0.0, 0.0], "I": 0.01},
            "outlet": {"role": "pressureOutlet", "p": 0.0},
            "walls": {"role": "slipWall"},
            "wall": {"role": "wall", "thermal": "adiabatic"},
        },
        "mesh": {"quality": "fast", "layers": False},
        "outputs": ["forces", "yplus", "report"],
        "assumptions": [],
    })

    if lang == "tr":
        dim = "2B" if two_d else f"3B (kanat açıklığı {fmt_len(rng, span, 'tr')})"
        prompt = f"NACA {code} kanat profili ({dim}, veter uzunluğu {fmt_len(rng, c, 'tr')}, hücum açısı {_fmt_num(aoa)}°): {_fmt_num(U)} m/s hava akışında taşıma (Cl) ve sürükleme (Cd) katsayılarını ve y+ değerlerini hesapla."
    else:
        dim = "2D" if two_d else f"3D (span {fmt_len(rng, span, 'en')})"
        prompt = f"{dim} NACA {code} airfoil with chord {fmt_len(rng, c, 'en')} at {_fmt_num(aoa)} deg angle of attack in {_fmt_num(U)} m/s airflow. Compute lift and drag coefficients (Cl, Cd), y+, and report."
    return _maybe_asr_noise(rng, prompt, lang), plan, "naca"


def gen_channel(rng, lang):
    fluid = rng.choices(["air", "water"], weights=[0.55, 0.45])[0]
    two_d = rng.random() < 0.55
    H = rng.choice([0.02, 0.04, 0.05, 0.1, 0.2])
    W = rng.choice([0.05, 0.1, 0.2, 0.3])
    L = round(rng.choice([5, 8, 10, 15]) * H, 3)
    U = rng.choice([0.05, 0.2, 0.5, 1.5, 3.0]) if fluid == "water" else rng.choice([0.5, 2.0, 5.0, 10.0, 15.0])
    dh = 2.0 * W * H / (W + H) if not two_d else 2.0 * H
    re_val = U * dh / SP.FLUID_PROPS[fluid]["nu"]
    turb, tmod = _turb_for_re(re_val)
    thermal = rng.random() < 0.4
    T_in = 293.15
    T_w = rng.choice([323.15, 343.15, 363.15])
    mode = "buoyant" if thermal else "incompressible"
    bcs = {
        "inlet": {"role": "velocityInlet", "U": [U, 0.0, 0.0], "I": 0.05, **({"T": T_in} if thermal else {})},
        "outlet": {"role": "pressureOutlet", "p": 0.0, **({"T": T_in} if thermal else {})},
        "wall": {"role": "wall", "thermal": "fixedT", "T": T_w} if thermal else {"role": "wall", "thermal": "adiabatic"},
    }
    outputs = ["T_out", "pressure_drop", "report"] if thermal else ["pressure_drop", "report"]
    plan = _canonicalize({
        "schema": SP.SCHEMA_ID,
        "caseName": f"channel_{'2d' if two_d else '3d'}_{fluid}",
        "summary": f"{'2D' if two_d else '3D'} rectangular channel ({L}x{W}x{H} m) with {fluid} at {U} m/s.",
        "geometry": {"kind": "channel", "units": "m", "params": {"L": L, "W": W, "H": H, "twoD": two_d}, "layers": [], "domain": None},
        "physics": {"mode": mode, "steady": True, "turbulence": turb, "turbModel": tmod, "fluid": fluid, "gravity": [0.0, 0.0, 0.0], "endTime": 250, "T0": T_in},
        "boundaries": bcs,
        "mesh": {"quality": "fast", "layers": False},
        "outputs": outputs,
        "assumptions": [],
    })
    fl_s = pick_fluid(rng, fluid, lang)
    if lang == "tr":
        dim = f"2B dikdörtgen kanal (boy {fmt_len(rng, L, 'tr')}, genişlik {fmt_len(rng, W, 'tr')}, yükseklik {fmt_len(rng, H, 'tr')})" if two_d else f"3B dikdörtgen kanal ({fmt_len(rng, L, 'tr')} × {fmt_len(rng, W, 'tr')} × {fmt_len(rng, H, 'tr')})"
        th = f", duvarlar {fmt_temp(rng, T_w, 'tr')} sabit sıcaklıkta" if thermal else ""
        prompt = f"{dim}: içinden {_fmt_num(U)} m/s hızla {fmt_temp(rng, T_in, 'tr') if thermal else ''} {fl_s} akıyor{th}. Basınç düşüşünü" + (" ve çıkış sıcaklığını" if thermal else "") + " hesapla."
    else:
        dim = f"2D rectangular channel (L={fmt_len(rng, L, 'en')}, W={fmt_len(rng, W, 'en')}, H={fmt_len(rng, H, 'en')})" if two_d else f"3D rectangular duct ({fmt_len(rng, L, 'en')} x {fmt_len(rng, W, 'en')} x {fmt_len(rng, H, 'en')})"
        th = f", walls at {fmt_temp(rng, T_w, 'en')}" if thermal else ""
        prompt = f"{dim} with {fl_s} entering at {_fmt_num(U)} m/s" + (f" ({fmt_temp(rng, T_in, 'en')})" if thermal else "") + f"{th}. Compute pressure drop" + (" and outlet temperature." if thermal else ".")
    return _maybe_asr_noise(rng, prompt, lang), plan, "channel"


def gen_external_body(rng, lang, kind):
    fluid = rng.choices(["air", "water"], weights=[0.8, 0.2])[0]
    two_d = (kind in ("cylinder", "box")) and (rng.random() < 0.65)
    steady = True
    if kind == "cylinder":
        D = rng.choice([0.02, 0.05, 0.08, 0.1, 0.2])
        L = round(D * (0.5 if two_d else rng.choice([2.0, 3.0, 4.0])), 3)
        params = {"D": D, "L": L}
        char_len = D
    elif kind == "sphere":
        D = rng.choice([0.02, 0.05, 0.1, 0.15, 0.2])
        params = {"D": D}
        char_len = D
        two_d = False
    else:  # box
        Lx = rng.choice([0.05, 0.1, 0.2, 0.5])
        Ly = rng.choice([0.05, 0.1, 0.2, 0.3])
        Lz = round(Ly * (0.5 if two_d else rng.choice([1.0, 2.0])), 3)
        params = {"Lx": Lx, "Ly": Ly, "Lz": Lz}
        char_len = Lx

    U = rng.choice([0.02, 0.1, 0.5, 2.0, 5.0, 10.0, 20.0]) if fluid == "air" else rng.choice([0.05, 0.2, 0.5, 1.0, 2.0])
    re_val = U * char_len / SP.FLUID_PROPS[fluid]["nu"]
    turb, tmod = _turb_for_re(re_val)
    if kind == "cylinder" and two_d and 50 <= re_val <= 300 and rng.random() < 0.5:
        steady = False

    plan = _canonicalize({
        "schema": SP.SCHEMA_ID,
        "caseName": f"ext_{kind}_{'2d' if two_d else '3d'}_{fluid}",
        "summary": f"External {'2D' if two_d else '3D'} {fluid} flow around a {kind} at {U} m/s.",
        "geometry": {
            "kind": kind, "units": "m", "params": params, "layers": [],
            "domain": {"mode": "external", "twoD": two_d, "up": 4.0, "down": 10.0, "side": 4.0, "top": 4.0, "bottom": 4.0},
        },
        "physics": {"mode": "incompressible", "steady": steady, "turbulence": turb, "turbModel": tmod, "fluid": fluid, "gravity": [0.0, 0.0, 0.0], "endTime": 300 if steady else 2.0},
        "boundaries": {
            "inlet": {"role": "velocityInlet", "U": [U, 0.0, 0.0], "I": 0.02},
            "outlet": {"role": "pressureOutlet", "p": 0.0},
            "walls": {"role": "slipWall"},
            "wall": {"role": "wall", "thermal": "adiabatic"},
        },
        "mesh": {"quality": "fast", "layers": False},
        "outputs": ["forces", "report"],
        "assumptions": [],
    })

    fl_s = pick_fluid(rng, fluid, lang)
    if lang == "tr":
        if kind == "cylinder":
            tr_k = f"çapı {fmt_len(rng, params['D'], 'tr')} silindir"
        elif kind == "sphere":
            tr_k = f"çapı {fmt_len(rng, params['D'], 'tr')} küre"
        else:
            tr_k = f"{fmt_len(rng, params['Lx'], 'tr')}×{fmt_len(rng, params['Ly'], 'tr')}×{fmt_len(rng, params['Lz'], 'tr')} dikdörtgen blok"
        dim = "2B" if two_d else "3B"
        tr_t = "zamana bağlı (transient) " if not steady else ""
        prompt = f"{dim} {tr_t}dış akış: {tr_k} etrafında {_fmt_num(U)} m/s {fl_s} akışı. Sürükleme kuvveti (Cd) ve kaldırma kuvvetini hesapla."
    else:
        en_k = f"sphere of diameter {fmt_len(rng, params['D'], 'en')}" if kind == "sphere" else (
            f"cylinder of diameter {fmt_len(rng, params['D'], 'en')}" if kind == "cylinder" else
            f"rectangular block ({fmt_len(rng, params['Lx'], 'en')} x {fmt_len(rng, params['Ly'], 'en')} x {fmt_len(rng, params['Lz'], 'en')})"
        )
        dim = "2D" if two_d else "3D"
        en_t = "transient " if not steady else ""
        prompt = f"External {dim} {en_t}{fl_s} flow around a {en_k} at {_fmt_num(U)} m/s. Compute drag and lift forces (Cd, Cl) and generate a report."
    return _maybe_asr_noise(rng, prompt, lang), plan, kind


def gen_tee_manifold_transition(rng, lang, kind):
    fluid = rng.choices(["water", "air"], weights=[0.6, 0.4])[0]
    U = rng.choice([0.5, 1.0, 1.5, 2.5]) if fluid == "water" else rng.choice([3.0, 6.0, 10.0, 15.0])
    if kind == "tee":
        D = rng.choice([0.05, 0.08, 0.1, 0.15])
        d = round(D * rng.choice([0.5, 0.6, 0.75, 1.0]), 4)
        L = round(D * 6.0, 3)
        Lb = round(D * 2.5, 3)
        ang = rng.choice([45.0, 60.0, 90.0, 120.0])
        params = {"D": D, "d": d, "L": L, "Lb": Lb, "angle": ang, "pos": 0.5, "branch": "outlet"}
        bcs = {"inlet": {"role": "normalVelocityInlet", "Un": U, "I": 0.05}, "outlet": {"role": "pressureOutlet", "p": 0.0},
               "branches": {"role": "pressureOutlet", "p": 0.0}, "wall": {"role": "wall", "thermal": "adiabatic"}}
        char_d = D
    elif kind == "manifold":
        D = rng.choice([0.08, 0.1, 0.12, 0.15])
        d = round(D * rng.choice([0.3, 0.4, 0.5]), 4)
        nb = rng.choice([3, 4, 5, 6])
        L = round(max(0.5, nb * d * 3.5), 3)
        Lb = round(D * 2.0, 3)
        params = {"D": D, "d": d, "L": L, "Lb": Lb, "nb": nb, "endCap": True, "branch": "outlet"}
        bcs = {"inlet": {"role": "normalVelocityInlet", "Un": U, "I": 0.05}, "branches": {"role": "pressureOutlet", "p": 0.0},
               "wall": {"role": "wall", "thermal": "adiabatic"}}
        char_d = D
    else:  # transition
        in_s = rng.choice(["circle", "rect"])
        out_s = "rect" if in_s == "circle" else rng.choice(["circle", "rect"])
        D1 = rng.choice([0.08, 0.1, 0.15])
        W2 = round(D1 * rng.choice([1.4, 1.8, 2.0]), 3)
        H2 = round(D1 * rng.choice([1.0, 1.2, 1.5]), 3)
        L = round(D1 * 3.0, 3)
        params = {"inShape": in_s, "outShape": out_s, "D1": D1, "W1": D1, "H1": D1, "D2": W2, "W2": W2, "H2": H2, "L": L, "Lin": round(D1, 3), "Lout": round(D1, 3)}
        bcs = {"inlet": {"role": "normalVelocityInlet", "Un": U, "I": 0.05}, "outlet": {"role": "pressureOutlet", "p": 0.0},
               "wall": {"role": "wall", "thermal": "adiabatic"}}
        char_d = D1

    re_val = U * char_d / SP.FLUID_PROPS[fluid]["nu"]
    turb, tmod = _turb_for_re(re_val)
    plan = _canonicalize({
        "schema": SP.SCHEMA_ID,
        "caseName": f"{kind}_{fluid}",
        "summary": f"{kind.capitalize()} internal {fluid} flow at {U} m/s.",
        "geometry": {"kind": kind, "units": "m", "params": params, "layers": [], "domain": None},
        "physics": {"mode": "incompressible", "steady": True, "turbulence": turb, "turbModel": tmod, "fluid": fluid, "gravity": [0.0, 0.0, 0.0], "endTime": 250},
        "boundaries": bcs,
        "mesh": {"quality": "fast", "layers": False},
        "outputs": ["pressure_drop", "report"],
        "assumptions": [],
    })

    fl_s = pick_fluid(rng, fluid, lang)
    if lang == "tr":
        if kind == "tee":
            prompt = f"Ana boru çapı {fmt_len(rng, params['D'], 'tr')}, yan dal çapı {fmt_len(rng, params['d'], 'tr')}, dal açısı {int(params['angle'])}° olan T/Y bağlantı parçası (ana boy {fmt_len(rng, params['L'], 'tr')}, dal boyu {fmt_len(rng, params['Lb'], 'tr')}). Girişten {_fmt_num(U)} m/s {fl_s} geliyor. Basınç düşüşünü hesapla."
        elif kind == "manifold":
            prompt = f"Ana gövde çapı {fmt_len(rng, params['D'], 'tr')}, boyu {fmt_len(rng, params['L'], 'tr')}, {params['nb']} adet {fmt_len(rng, params['d'], 'tr')} çaplı çıkış dallı (dal boyu {fmt_len(rng, params['Lb'], 'tr')}, ucu kapalı) dağıtım manifoldu. {_fmt_num(U)} m/s {fl_s} girişinde basınç düşüşünü hesapla."
        else:
            prompt = f"Girişi {'dairesel' if params['inShape']=='circle' else 'dikdörtgen'} ({fmt_len(rng, params['D1'], 'tr')}), çıkışı {'dairesel' if params['outShape']=='circle' else 'dikdörtgen'} ({fmt_len(rng, params['W2'], 'tr')}×{fmt_len(rng, params['H2'], 'tr')}), geçiş boyu {fmt_len(rng, params['L'], 'tr')} olan difüzör/geçiş kanalında {_fmt_num(U)} m/s {fl_s} akışı. Basınç düşüşünü bul."
    else:
        if kind == "tee":
            prompt = f"{int(params['angle'])}-degree tee junction: main pipe {fmt_len(rng, params['D'], 'en')} (length {fmt_len(rng, params['L'], 'en')}), branch {fmt_len(rng, params['d'], 'en')} (length {fmt_len(rng, params['Lb'], 'en')}), {fl_s} inlet at {_fmt_num(U)} m/s. Compute pressure drop."
        elif kind == "manifold":
            prompt = f"Distribution manifold: header {fmt_len(rng, params['D'], 'en')} x {fmt_len(rng, params['L'], 'en')}, {params['nb']} outlet branches of {fmt_len(rng, params['d'], 'en')} (length {fmt_len(rng, params['Lb'], 'en')}, closed end). {fl_s.capitalize()} enters at {_fmt_num(U)} m/s. Compute pressure drop."
        else:
            prompt = f"Transition duct from {params['inShape']} ({fmt_len(rng, params['D1'], 'en')}) to {params['outShape']} ({fmt_len(rng, params['W2'], 'en')} x {fmt_len(rng, params['H2'], 'en')}), transition length {fmt_len(rng, params['L'], 'en')}, {fl_s} at {_fmt_num(U)} m/s. Compute pressure drop."
    return _maybe_asr_noise(rng, prompt, lang), plan, kind


# ---------------------------------------------------------------------------
# Validation-repair pair generator (teaches 1-shot self-correction!)
# ---------------------------------------------------------------------------

def make_repair_conversation(rng, sys_prompt, prompt, valid_plan):
    """Corrupt a valid plan with realistic LLM mistakes, run validate_plan(), and build a 2-turn repair example."""
    bad = copy.deepcopy(valid_plan)
    bug_type = rng.choice(["bad_kind", "bad_material", "bad_role", "neg_dim", "bad_naca"])
    if bug_type == "bad_kind":
        bad["geometry"]["kind"] = rng.choice(["elbow", "l_pipe", "airfoil", "duct"])
    elif bug_type == "bad_material" and bad["geometry"].get("layers"):
        bad["geometry"]["layers"][0]["material"] = rng.choice(["inox304", "unobtainium", "cu_pure"])
    elif bug_type == "bad_role" and bad.get("boundaries"):
        k0 = next(iter(bad["boundaries"]))
        bad["boundaries"][k0]["role"] = rng.choice(["fixedVelocity", "convection", "inletVelocity"])
    elif bug_type == "neg_dim":
        bad["physics"]["endTime"] = -50
    else:
        bad["geometry"]["kind"] = "naca"
        bad["geometry"]["params"] = {"code": "12", "c": -1}

    vr = SP.validate_plan(bad)
    if vr["ok"]:
        # Force an error reliably
        bad["physics"]["mode"] = "thermal_cht"
        vr = SP.validate_plan(bad)
    assert not vr["ok"] and vr["errors"]

    fix_msg = (
        "The JSON plan failed validation with these errors:\n- "
        + "\n- ".join(vr["errors"])
        + "\nReturn ONLY the corrected valid JSON object matching myfoam.plan.v1."
    )
    return {
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": json.dumps(bad, ensure_ascii=False)},
            {"role": "user", "content": fix_msg},
            {"role": "assistant", "content": json.dumps(valid_plan, ensure_ascii=False)},
        ],
        "meta": {"kind": valid_plan["geometry"]["kind"], "repair": True, "bug": bug_type},
    }


def generate_one(rng):
    lang = "tr" if rng.random() < 0.55 else "en"
    cat = rng.choices(
        ["bend", "pipe", "coil", "heatsink", "venturi", "naca", "channel", "cylinder", "box", "sphere", "tee", "manifold", "transition"],
        weights=[20, 14, 8, 10, 7, 8, 8, 6, 5, 4, 4, 3, 3],
    )[0]
    if cat == "bend":
        return gen_bend(rng, lang) + (lang,)
    if cat == "pipe":
        return gen_pipe(rng, lang) + (lang,)
    if cat == "coil":
        return gen_coil(rng, lang) + (lang,)
    if cat == "heatsink":
        return gen_heatsink(rng, lang) + (lang,)
    if cat == "venturi":
        return gen_venturi(rng, lang) + (lang,)
    if cat == "naca":
        return gen_naca(rng, lang) + (lang,)
    if cat == "channel":
        return gen_channel(rng, lang) + (lang,)
    if cat in ("cylinder", "box", "sphere"):
        return gen_external_body(rng, lang, cat) + (lang,)
    return gen_tee_manifold_transition(rng, lang, cat) + (lang,)


def build_gold_eval_suite(sys_prompt, seed=2026):
    """Build 60 curated gold evaluation cases: exact user L-pipe + balanced TR/EN coverage across all 13 kinds."""
    rng = random.Random(seed)
    items = []

    # 1. User's exact L-pipe benchmark prompt + English equivalent + spoken ASR equivalent
    s0 = SP.sample_plans()[0]
    p0 = _canonicalize(s0["plan"])
    items.append({"id": "gold_user_lpipe_tr", "lang": "tr", "category": "bend_cht_2layer", "prompt": s0["prompt"], "expected": p0})
    items.append({
        "id": "gold_user_lpipe_tr_asr",
        "lang": "tr",
        "category": "bend_cht_2layer_spoken",
        "prompt": "et kalinligi iki milimetre olan bir L borunun uzunluklari on iki santim boru malzemesi ss304 disini saran bir bucuk milim kaplama ise bakir icinden oda sicakliginda su akiyor dis ortam sicakligi altmis bes derece cikis sicakligini ve basinc dususlerini bilmek istiyorum",
        "expected": p0,
    })
    items.append({
        "id": "gold_user_lpipe_en",
        "lang": "en",
        "category": "bend_cht_2layer",
        "prompt": "An L-pipe with 12 cm legs and 2 mm SS304 wall thickness, wrapped with a 1.5 mm copper outer coating. Room-temperature water flows inside, ambient temperature outside is 65 C. I want to know the outlet temperature and pressure drop.",
        "expected": p0,
    })

    # 2. Other built-in samples
    for s in SP.sample_plans()[1:]:
        items.append({"id": f"gold_{s['id']}", "lang": "en", "category": s["plan"]["geometry"]["kind"], "prompt": s["prompt"], "expected": _canonicalize(s["plan"])})

    # 3. Balanced deterministic coverage of all 13 geometry kinds in both TR and EN
    all_kinds = ["bend", "pipe", "coil", "heatsink", "venturi", "naca", "channel", "cylinder", "box", "sphere", "tee", "manifold", "transition"]
    idx = 0
    while len(items) < 60:
        kind = all_kinds[idx % len(all_kinds)]
        lang = "tr" if (idx % 2 == 0) else "en"
        idx += 1
        if kind == "bend":
            pr, pl, _ = gen_bend(rng, lang)
        elif kind == "pipe":
            pr, pl, _ = gen_pipe(rng, lang)
        elif kind == "coil":
            pr, pl, _ = gen_coil(rng, lang)
        elif kind == "heatsink":
            pr, pl, _ = gen_heatsink(rng, lang)
        elif kind == "venturi":
            pr, pl, _ = gen_venturi(rng, lang)
        elif kind == "naca":
            pr, pl, _ = gen_naca(rng, lang)
        elif kind == "channel":
            pr, pl, _ = gen_channel(rng, lang)
        elif kind in ("cylinder", "box", "sphere"):
            pr, pl, _ = gen_external_body(rng, lang, kind)
        else:
            pr, pl, _ = gen_tee_manifold_transition(rng, lang, kind)
        items.append({"id": f"gold_{len(items)+1:02d}_{kind}_{lang}", "lang": lang, "category": kind, "prompt": pr, "expected": pl})

    return items


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser(description="Generate verified TR+EN myFoam Phase 2 dataset.")
    ap.add_argument("--n-train", type=int, default=4800)
    ap.add_argument("--n-val", type=int, default=300)
    ap.add_argument("--n-test", type=int, default=300)
    ap.add_argument("--n-grpo", type=int, default=1200)
    ap.add_argument("--repair-frac", type=float, default=0.08, help="Fraction of train samples that are 2-turn validation-repair examples")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    ap.add_argument("--gold-out", type=Path, default=EVAL_GOLD_PATH)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    sys_prompt = AL.system_prompt()

    def _make_split(n, include_repair=False):
        rows = []
        n_rep = int(round(n * args.repair_frac)) if include_repair else 0
        for i in range(n):
            prompt, plan, kind, lang = generate_one(rng)
            if i < n_rep:
                rows.append(make_repair_conversation(rng, sys_prompt, prompt, plan))
            else:
                rows.append({
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": prompt},
                        {"role": "assistant", "content": json.dumps(plan, ensure_ascii=False)},
                    ],
                    "meta": {"kind": kind, "lang": lang, "mode": plan["physics"]["mode"], "n_layers": len(plan["geometry"]["layers"]), "n_assumptions": len(plan["assumptions"])},
                })
        rng.shuffle(rows)
        return rows

    train_rows = _make_split(args.n_train, include_repair=True)
    val_rows = _make_split(args.n_val, include_repair=False)
    test_rows = _make_split(args.n_test, include_repair=False)

    grpo_rows = []
    for _ in range(args.n_grpo):
        prompt, plan, kind, lang = generate_one(rng)
        grpo_rows.append({
            "prompt": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": prompt},
            ],
            "expected": plan,
            "meta": {"kind": kind, "lang": lang, "mode": plan["physics"]["mode"]},
        })

    gold_rows = build_gold_eval_suite(sys_prompt, seed=args.seed + 1000)

    write_jsonl(args.out_dir / "train.jsonl", train_rows)
    write_jsonl(args.out_dir / "val.jsonl", val_rows)
    write_jsonl(args.out_dir / "test.jsonl", test_rows)
    write_jsonl(args.out_dir / "grpo_prompts.jsonl", grpo_rows)
    write_jsonl(args.gold_out, gold_rows)

    # Print summary statistics
    by_kind = {}
    by_lang = {"tr": 0, "en": 0}
    cht_count = 0
    for r in train_rows:
        m = r["meta"]
        by_kind[m["kind"]] = by_kind.get(m["kind"], 0) + 1
        if "lang" in m:
            by_lang[m["lang"]] = by_lang.get(m["lang"], 0) + 1
        if m.get("mode") == "cht":
            cht_count += 1
    print(f"Generated verified dataset -> {args.out_dir}")
    print(f"  train={len(train_rows)} (CHT={cht_count}, TR={by_lang['tr']}, EN={by_lang['en']}, repair={sum(1 for r in train_rows if r['meta'].get('repair'))})")
    print(f"  val={len(val_rows)}, test={len(test_rows)}, grpo={len(grpo_rows)}, gold_eval={len(gold_rows)}")
    print(f"  kinds ({len(by_kind)}): " + ", ".join(f"{k}:{v}" for k, v in sorted(by_kind.items())))


if __name__ == "__main__":
    main()
