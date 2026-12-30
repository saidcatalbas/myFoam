"""
10 full-featured voice dictation test cases (5 Turkish + 5 English) with verified ground-truth
`myfoam.plan.v1` JSON targets and ElevenLabs (`eleven_multilingual_v2`) audio synthesis.

Usage:
  # 1. Validate all 10 scripts + expected plans and write manifest JSON (works offline, no API key needed):
  py -3 tools/ai_train/gen_voice_tests.py --manifest-only

  # 2. Generate all 10 studio-quality MP3s via ElevenLabs API:
  $env:ELEVENLABS_API_KEY = "sk_..."
  py -3 tools/ai_train/gen_voice_tests.py

  # 3. Optional custom voice IDs (defaults use ElevenLabs premade multilingual voices):
  py -3 tools/ai_train/gen_voice_tests.py --tr-voice <VOICE_ID> --en-voice <VOICE_ID>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

import aispec as SP  # noqa: E402

OUT_DIR = ROOT / "tools" / "ai_train" / "voice_tests"
MANIFEST_PATH = OUT_DIR / "voice_suite.json"

# Premade ElevenLabs voices that work cleanly with `eleven_multilingual_v2` (both TR and EN)
DEFAULT_TR_VOICE = "pNInz6obpgDQGcFmaJgB"  # Adam (clear technical voice on multilingual v2)
DEFAULT_EN_VOICE = "21m00Tcm4TlvDq8ikWAM"  # Rachel (clear technical voice on multilingual v2)


def build_voice_cases():
    """Return 10 rich TR/EN voice test cases with strictly validated ground-truth plans."""
    cases = [
        # ---------------- 5 TURKISH ----------------
        {
            "id": "tr_01_lpipe_ss304_copper",
            "lang": "tr",
            "title": "TR-1: 2 katmanlı SS304 + Bakır L-boru CHT (eksik varsayımlı)",
            "difficulty": "hard",
            "text": (
                "Merhaba, et kalınlığı 2 milimetre olan 90 derecelik bir L boru kurmak istiyorum. "
                "İki kolun uzunluğu da 12 santimetre. Borunun malzemesi 304 paslanmaz çelik, "
                "dışını saran 1.5 milimetrelik kaplama ise bakır olacak. İçinden oda sıcaklığında su akıyor, "
                "dış ortam sıcaklığı ise 65 derece. Çıkış sıcaklığını, basınç düşüşlerini ve ısı dengesini hesaplayıp rapor çıkar."
            ),
            "expected": SP.sample_plans()[0]["plan"],
        },
        {
            "id": "tr_02_lpipe_3layer_insulated_lpm",
            "lang": "tr",
            "title": "TR-2: 3 katmanlı asimetrik CHT dirsek + L/dk debi",
            "difficulty": "very_hard",
            "text": (
                "Üç katmanlı 90 derece sıcak su dirsek borusu analizi yapalım. "
                "İç çap 25 milimetre, dirsek merkez yarıçapı 60 milimetre, giriş kolu 18 santimetre, çıkış kolu 30 santimetre. "
                "En içte 2.5 milimetre 316 paslanmaz çelik boru, onun üstünde 2 milimetre bakır ara katman, "
                "en dışta da 8 milimetre taş yünü ısı yalıtımı var. "
                "İçinden 80 derecede dakikada 18 litre su geçiyor. "
                "Dış ortam sıcaklığı 10 derece ve dış taşınım katsayısı 20 watt bölü metrekare kelvin. "
                "Çıkış sıcaklığını, ısı kaybını ve toplam basınç düşümünü hesapla."
            ),
            "expected": {
                "schema": SP.SCHEMA_ID,
                "caseName": "bend_90_ss316_copper_insulation",
                "summary": "3-layer 90° elbow (18/30 cm legs, D=25 mm): 2.5 mm SS316 + 2 mm copper + 8 mm insulation; 80 °C water at 18 L/min, 10 °C ambient (h=20).",
                "geometry": {
                    "kind": "bend", "units": "m",
                    "params": {"D": 0.025, "R": 0.06, "angle": 90, "Lin": 0.18, "Lout": 0.30},
                    "layers": [
                        {"name": "ss316", "thickness": 0.0025, "material": "ss316"},
                        {"name": "copper", "thickness": 0.002, "material": "copper"},
                        {"name": "insulation", "thickness": 0.008, "material": "insulation"},
                    ],
                    "domain": None,
                },
                "physics": {
                    "mode": "cht", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST",
                    "fluid": "water", "gravity": [0, 0, 0], "endTime": 200, "T0": 353.15,
                },
                "boundaries": {
                    "inlet": {"role": "flowRateInlet", "Q": 0.0003, "T": 353.15, "I": 0.05},
                    "outlet": {"role": "pressureOutlet", "p": 0, "T": 353.15},
                    "outer_wall": {"role": "solidConvection", "h": 20.0, "Ta": 283.15},
                    "ends": {"role": "solidAdiabatic"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["T_out", "pressure_drop", "heat_balance", "report"],
                "assumptions": [],
            },
        },
        {
            "id": "tr_03_coil_copper_cht",
            "lang": "tr",
            "title": "TR-3: Helisel bakır serpantin ısı değiştirici CHT",
            "difficulty": "very_hard",
            "text": (
                "Bir helisel serpantin ısı değiştirici simüle et. Boru iç çapı 16 milimetre, cidar kalınlığı 1.5 milimetre saf bakır. "
                "Sarım yarıçapı 8 santimetre, hatve 4 santimetre, toplam 3 sarım olacak, giriş ve çıkış düz boyları 5 santimetre. "
                "İçinden 15 derece soğutma suyu saniyede 0.8 metre hızla geçiyor. "
                "Dış ortam 70 derecede ama dış taşınım katsayısını sen makul bir değer varsay. "
                "Çıkış sıcaklığı, ısı geçişi ve basınç düşüşünü ver."
            ),
            "expected": {
                "schema": SP.SCHEMA_ID,
                "caseName": "coil_3t_copper",
                "summary": "3-turn copper helical coil (D=16 mm, 1.5 mm copper wall, Rc=80 mm, pitch=40 mm); 15 °C water at 0.8 m/s in 70 °C ambient.",
                "geometry": {
                    "kind": "coil", "units": "m",
                    "params": {"D": 0.016, "Rc": 0.08, "pitch": 0.04, "turns": 3.0, "Lin": 0.05, "Lout": 0.05},
                    "layers": [{"name": "copper", "thickness": 0.0015, "material": "copper"}],
                    "domain": None,
                },
                "physics": {
                    "mode": "cht", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST",
                    "fluid": "water", "gravity": [0, 0, 0], "endTime": 200, "T0": 288.15,
                },
                "boundaries": {
                    "inlet": {"role": "normalVelocityInlet", "Un": 0.8, "T": 288.15, "I": 0.05},
                    "outlet": {"role": "pressureOutlet", "p": 0, "T": 288.15},
                    "outer_wall": {"role": "solidConvection", "h": 25.0, "Ta": 343.15},
                    "ends": {"role": "solidAdiabatic"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["T_out", "pressure_drop", "heat_balance", "report"],
                "assumptions": [
                    {"key": "boundaries.outer_wall.h", "label": "Outer convection coefficient h", "unit": "W/(m^2*K)", "value": 25.0, "reason": "External heat transfer coefficient not specified; assumed 25 W/(m^2*K)."},
                ],
            },
        },
        {
            "id": "tr_04_heatsink_al_85w",
            "lang": "tr",
            "title": "TR-4: Alüminyum 8 kanatçıklı 85 W soğutucu CHT",
            "difficulty": "hard",
            "text": (
                "Elektronik güç modülü için alüminyum kanatçıklı soğutucu analizi kur. "
                "Taban genişliği 10 santimetre, uzunluğu 12 santimetre, taban kalınlığı 6 milimetre. "
                "Üzerinde 8 adet, 2 milimetre kalınlığında ve 35 milimetre yüksekliğinde kanatçık var. "
                "Isıl güç 85 watt. Üzerinden 30 derece ortam havası saniyede 3.5 metre hızla üfleniyor. "
                "Maksimum soğutucu sıcaklığını, çıkış hava sıcaklığını, ısı dengesini ve basınç düşüşünü raporla."
            ),
            "expected": {
                "schema": SP.SCHEMA_ID,
                "caseName": "heatsink_aluminium_85w",
                "summary": "Aluminium 8-fin heatsink (100x120 mm, 85 W) cooled by 30 °C air at 3.5 m/s.",
                "geometry": {
                    "kind": "heatsink", "units": "m",
                    "params": {"W": 0.10, "Lx": 0.12, "tb": 0.006, "nf": 8, "tf": 0.002, "hf": 0.035, "material": "aluminium", "power": 85.0},
                    "layers": [],
                    "domain": {"mode": "external", "twoD": False, "up": 1.5, "down": 3.0, "side": 0.6, "top": 1.2, "bottom": 0.0, "ground": True},
                },
                "physics": {
                    "mode": "cht", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST",
                    "fluid": "air", "gravity": [0, 0, 0], "endTime": 250, "T0": 303.15,
                },
                "boundaries": {
                    "inlet": {"role": "velocityInlet", "U": [3.5, 0.0, 0.0], "T": 303.15, "I": 0.05},
                    "outlet": {"role": "pressureOutlet", "p": 0, "T": 303.15},
                    "walls": {"role": "slipWall"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["T_out", "heat_balance", "pressure_drop", "report"],
                "assumptions": [],
            },
        },
        {
            "id": "tr_05_manifold_6branch",
            "lang": "tr",
            "title": "TR-5: 6 dallı kapalı uçlu su dağıtım manifoldu",
            "difficulty": "medium",
            "text": (
                "Altı çıkışlı bir su dağıtım manifoldu modelle. Ana gövde çapı 12 santimetre, toplam uzunluğu 1.2 metre ve son ucu kapalı olacak. "
                "Yanlarda 40 milimetre çaplı ve 20 santimetre uzunluğunda 6 adet çıkış dalı bulunuyor. "
                "Girişten saniyede 1.5 metre hızla su veriliyor. Manifold boyunca basınç düşüşünü hesaplayıp rapor oluştur."
            ),
            "expected": {
                "schema": SP.SCHEMA_ID,
                "caseName": "manifold_water_6",
                "summary": "6-branch closed-end water distribution manifold (D=120 mm, L=1.2 m, d=40 mm) at 1.5 m/s.",
                "geometry": {
                    "kind": "manifold", "units": "m",
                    "params": {"D": 0.12, "d": 0.04, "L": 1.2, "Lb": 0.20, "nb": 6, "endCap": True, "branch": "outlet"},
                    "layers": [], "domain": None,
                },
                "physics": {
                    "mode": "incompressible", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST",
                    "fluid": "water", "gravity": [0, 0, 0], "endTime": 250,
                },
                "boundaries": {
                    "inlet": {"role": "normalVelocityInlet", "Un": 1.5, "I": 0.05},
                    "branches": {"role": "pressureOutlet", "p": 0},
                    "wall": {"role": "wall", "thermal": "adiabatic"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["pressure_drop", "report"],
                "assumptions": [],
            },
        },
        # ---------------- 5 ENGLISH ----------------
        {
            "id": "en_01_lpipe_ss304_copper",
            "lang": "en",
            "title": "EN-1: 2-layer SS304 + Copper L-pipe CHT (missing assumptions)",
            "difficulty": "hard",
            "text": (
                "Set up a 90-degree L-pipe conjugate heat transfer simulation. "
                "Both straight legs are 12 centimeters long, with a 2 millimeter stainless steel 304 pipe wall "
                "wrapped in a 1.5 millimeter outer copper coating. Room-temperature water flows inside, "
                "and the outside ambient air is at 65 degrees Celsius. "
                "Calculate the outlet temperature, pressure drop, and heat balance, and generate a report."
            ),
            "expected": SP.sample_plans()[0]["plan"],
        },
        {
            "id": "en_02_pipe_steel_insulation_m3h",
            "lang": "en",
            "title": "EN-2: Insulated carbon steel hot-water pipe (m³/h flow)",
            "difficulty": "very_hard",
            "text": (
                "Simulate a straight 1.5 meter hot water pipe with a 50 millimeter inner diameter. "
                "The pipe wall is 4 millimeters thick carbon steel, covered outside by 15 millimeters of rockwool insulation. "
                "Hot water at 85 degrees Celsius enters at a volumetric flow rate of 7.2 cubic meters per hour. "
                "Outside air is at 5 degrees Celsius with a convection coefficient of 12 watts per square meter kelvin. "
                "Compute the outlet temperature, heat transfer, and pressure drop."
            ),
            "expected": {
                "schema": SP.SCHEMA_ID,
                "caseName": "pipe_steel_insulation",
                "summary": "Straight 1.5 m insulated pipe (D=50 mm): 4 mm steel + 15 mm insulation; 85 °C water at 7.2 m³/h, 5 °C ambient (h=12).",
                "geometry": {
                    "kind": "pipe", "units": "m",
                    "params": {"D": 0.05, "L": 1.5},
                    "layers": [
                        {"name": "steel", "thickness": 0.004, "material": "steel"},
                        {"name": "insulation", "thickness": 0.015, "material": "insulation"},
                    ],
                    "domain": None,
                },
                "physics": {
                    "mode": "cht", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST",
                    "fluid": "water", "gravity": [0, 0, 0], "endTime": 200, "T0": 358.15,
                },
                "boundaries": {
                    "inlet": {"role": "flowRateInlet", "Q": 0.002, "T": 358.15, "I": 0.05},
                    "outlet": {"role": "pressureOutlet", "p": 0, "T": 358.15},
                    "outer_wall": {"role": "solidConvection", "h": 12.0, "Ta": 278.15},
                    "ends": {"role": "solidAdiabatic"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["T_out", "pressure_drop", "heat_balance", "report"],
                "assumptions": [],
            },
        },
        {
            "id": "en_03_naca2412_2d_aero",
            "lang": "en",
            "title": "EN-3: 2D NACA 2412 airfoil at 8° AoA",
            "difficulty": "medium",
            "text": (
                "Run a 2D steady aerodynamic simulation around a NACA 2412 airfoil with a 0.5 meter chord length "
                "at 8 degrees angle of attack. Airflow velocity is 30 meters per second. "
                "Compute lift and drag coefficients, y-plus, and generate an engineering report."
            ),
            "expected": {
                "schema": SP.SCHEMA_ID,
                "caseName": "naca_2412_aoa8_2d",
                "summary": "2D NACA 2412 airfoil (c=0.5 m, AoA=8°) in 30 m/s air.",
                "geometry": {
                    "kind": "naca", "units": "m",
                    "params": {"code": "2412", "c": 0.5, "span": 0.1, "aoa": 8.0},
                    "layers": [],
                    "domain": {"mode": "external", "twoD": True, "up": 5.0, "down": 12.0, "side": 5.0, "top": 5.0, "bottom": 5.0},
                },
                "physics": {
                    "mode": "incompressible", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST",
                    "fluid": "air", "gravity": [0, 0, 0], "endTime": 400,
                },
                "boundaries": {
                    "inlet": {"role": "velocityInlet", "U": [30.0, 0.0, 0.0], "I": 0.01},
                    "outlet": {"role": "pressureOutlet", "p": 0},
                    "walls": {"role": "slipWall"},
                    "wall": {"role": "wall", "thermal": "adiabatic"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["forces", "yplus", "report"],
                "assumptions": [],
            },
        },
        {
            "id": "en_04_venturi_lpm",
            "lang": "en",
            "title": "EN-4: Asymmetric Venturi water nozzle (180 L/min)",
            "difficulty": "hard",
            "text": (
                "Build a water Venturi nozzle with a 100 millimeter inlet diameter, a 45 millimeter throat diameter, "
                "and a 90 millimeter outlet diameter. Water enters at 180 liters per minute. "
                "Compute the pressure drop across the Venturi and generate a report."
            ),
            "expected": {
                "schema": SP.SCHEMA_ID,
                "caseName": "venturi_water_100_45_90",
                "summary": "Water Venturi nozzle (100 -> 45 -> 90 mm) at 180 L/min.",
                "geometry": {
                    "kind": "venturi", "units": "m",
                    "params": {"D1": 0.10, "d": 0.045, "D2": 0.09},
                    "layers": [], "domain": None,
                },
                "physics": {
                    "mode": "incompressible", "steady": True, "turbulence": "RAS", "turbModel": "kOmegaSST",
                    "fluid": "water", "gravity": [0, 0, 0], "endTime": 300,
                },
                "boundaries": {
                    "inlet": {"role": "flowRateInlet", "Q": 0.003, "I": 0.05},
                    "outlet": {"role": "pressureOutlet", "p": 0},
                    "wall": {"role": "wall", "thermal": "adiabatic"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["pressure_drop", "report"],
                "assumptions": [],
            },
        },
        {
            "id": "en_05_cylinder_2d_transient",
            "lang": "en",
            "title": "EN-5: 2D transient laminar cylinder vortex shedding",
            "difficulty": "hard",
            "text": (
                "Create a 2D transient laminar external flow simulation around a circular cylinder "
                "with a 20 millimeter diameter in air at 0.12 meters per second. "
                "Compute drag and lift forces and produce a report."
            ),
            "expected": {
                "schema": SP.SCHEMA_ID,
                "caseName": "ext_cylinder_2d_air",
                "summary": "2D transient laminar airflow around a 20 mm cylinder at 0.12 m/s (Re ≈ 158).",
                "geometry": {
                    "kind": "cylinder", "units": "m",
                    "params": {"D": 0.02, "L": 0.01},
                    "layers": [],
                    "domain": {"mode": "external", "twoD": True, "up": 4.0, "down": 10.0, "side": 4.0, "top": 4.0, "bottom": 4.0},
                },
                "physics": {
                    "mode": "incompressible", "steady": False, "turbulence": "laminar", "turbModel": None,
                    "fluid": "air", "gravity": [0, 0, 0], "endTime": 2.0,
                },
                "boundaries": {
                    "inlet": {"role": "velocityInlet", "U": [0.12, 0.0, 0.0], "I": 0.02},
                    "outlet": {"role": "pressureOutlet", "p": 0},
                    "walls": {"role": "slipWall"},
                    "wall": {"role": "wall", "thermal": "adiabatic"},
                },
                "mesh": {"quality": "fast", "layers": False},
                "outputs": ["forces", "report"],
                "assumptions": [],
            },
        },
    ]

    # Strictly normalize & verify every single ground-truth plan!
    for c in cases:
        vr = SP.validate_plan(c["expected"])
        assert vr["ok"], f"{c['id']} invalid expected plan: {vr['errors']}"
        c["expected"] = vr["plan"]
        c["audio_file"] = f"{c['id']}.mp3"
    return cases


def synthesize_elevenlabs(text, voice_id, api_key, out_mp3, model_id="eleven_multilingual_v2"):
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    payload = {
        "text": text,
        "model_id": model_id,
        "voice_settings": {"stability": 0.55, "similarity_boost": 0.75, "style": 0.15, "use_speaker_boost": True},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"ElevenLabs HTTP {e.code}: {body}") from e
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    out_mp3.write_bytes(data)
    return len(data)


def _load_dotenv(path):
    """Silently load KEY=VALUE pairs from a .env file into os.environ (without overwriting existing vars)."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def main():
    _load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser(description="Generate 10 TR/EN voice test MP3s via ElevenLabs.")
    ap.add_argument("--manifest-only", action="store_true", help="Only validate and write voice_suite.json (no API calls)")
    ap.add_argument("--api-key", default=os.environ.get("ELEVENLABS_API_KEY", ""))
    ap.add_argument("--tr-voice", default=DEFAULT_TR_VOICE)
    ap.add_argument("--en-voice", default=DEFAULT_EN_VOICE)
    ap.add_argument("--model-id", default="eleven_multilingual_v2")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = ap.parse_args()

    cases = build_voice_cases()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    manifest = args.out_dir / "voice_suite.json"
    manifest.write_text(json.dumps(cases, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Validated & saved 10 voice test cases (5 TR + 5 EN) -> {manifest}")

    if args.manifest_only:
        return

    if not args.api_key:
        print("ERROR: ELEVENLABS_API_KEY is not set. Export ELEVENLABS_API_KEY or pass --api-key.", file=sys.stderr)
        sys.exit(2)

    for i, c in enumerate(cases, 1):
        vid = args.tr_voice if c["lang"] == "tr" else args.en_voice
        out_mp3 = args.out_dir / c["audio_file"]
        nbytes = synthesize_elevenlabs(c["text"], vid, args.api_key, out_mp3, model_id=args.model_id)
        print(f"[{i:02d}/10] OK {out_mp3.name} ({nbytes / 1024:.1f} KB) — {c['title']}")


if __name__ == "__main__":
    main()
