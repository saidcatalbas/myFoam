"""
End-to-end Voice Dictation Benchmark: Audio (.mp3/.wav) -> Whisper STT -> myFoam LLM -> reward.py + CAD check!

Tests the complete real spoken pipeline on the 10 ElevenLabs audio clips (5 TR + 5 EN):
  1. Sends each MP3 to local Whisper / OpenAI STT (`/v1/audio/transcriptions`)
  2. Sends the transcribed text to your fine-tuned `myfoam-qwen3-8b` (via Ollama / llama-server / Bionic)
  3. Scores the resulting `myfoam.plan.v1` JSON with `reward.py` AND builds 3D CAD via `web/js/ai_cad.js`!

Usage:
  py -3 tools/ai_train/eval_voice_tests.py \\
    --stt-url http://127.0.0.1:8081/v1 --stt-model whisper-1 \\
    --llm-url http://127.0.0.1:11434/v1 --llm-model myfoam-qwen3-8b
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import aillm as AL  # noqa: E402
import eval_benchmark as EB  # noqa: E402
import reward as RW  # noqa: E402

DEFAULT_MANIFEST = Path(__file__).resolve().parent / "voice_tests" / "voice_suite.json"


def main():
    ap = argparse.ArgumentParser(description="End-to-end Voice -> Whisper STT -> myFoam LLM -> CAD benchmark.")
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--stt-url", required=True, help="Local Whisper / OpenAI STT URL (e.g. http://127.0.0.1:8081/v1)")
    ap.add_argument("--stt-model", default="whisper-1")
    ap.add_argument("--stt-key", default="")
    ap.add_argument("--llm-url", required=True, help="LLM URL (e.g. http://127.0.0.1:11434/v1)")
    ap.add_argument("--llm-model", required=True, help="LLM model ID (e.g. myfoam-qwen3-8b)")
    ap.add_argument("--llm-key", default="")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    cases = json.loads(args.manifest.read_text(encoding="utf-8"))
    audio_dir = args.manifest.parent
    results = []
    plans = []

    for i, c in enumerate(cases, 1):
        mp3 = audio_dir / c["audio_file"]
        if not mp3.is_file():
            raise FileNotFoundError(f"Missing audio file: {mp3}. Generate MP3s first with gen_voice_tests.py.")
        t0 = time.time()
        stt = AL.transcribe_audio(
            mp3.read_bytes(),
            filename=mp3.name,
            mime="audio/mpeg",
            language=c["lang"],
            cfg_override={"sttUrl": args.stt_url, "sttModel": args.stt_model, "sttApiKey": args.stt_key},
        )
        t_stt = round(time.time() - t0, 2)

        t1 = time.time()
        try:
            gen = AL.generate_plan(stt["text"], {"baseUrl": args.llm_url, "model": args.llm_model, "apiKey": args.llm_key, "temperature": 0.0})
            sc = RW.score_response(json.dumps(gen["plan"]), c["expected"])
            repaired = gen["repaired"]
            plan = gen["plan"]
        except Exception as e:  # noqa
            sc = RW.score_response("", c["expected"])
            sc["errors"] = [str(e)]
            repaired = False
            plan = None
        t_llm = round(time.time() - t1, 2)
        plans.append(plan)
        rec = {
            "id": c["id"], "lang": c["lang"], "title": c["title"],
            "stt_s": t_stt, "llm_s": t_llm, "repaired": repaired,
            "transcript": stt["text"],
            "valid_ok": sc["valid_ok"], "strict_pass": sc["strict_pass"], "reward": sc["total_reward"],
            "params": sc["params_score"], "layers": sc["layers_score"],
            "physics": sc["physics_score"], "bc": sc["bc_score"], "assumptions": sc["assumptions_score"],
            "errors": sc["errors"],
        }
        results.append(rec)
        mark = "PASS" if rec["strict_pass"] else ("VAL " if rec["valid_ok"] else "FAIL")
        print(f"[{i:02d}/10] {mark} r={rec['reward']:+.2f} stt={t_stt}s llm={t_llm}s | {c['title']}")
        print(f"        STT: {stt['text'][:115]}")

    cad_oks = EB.check_cad_batch(plans)
    for r, cok in zip(results, cad_oks):
        r["cad_ok"] = cok

    n = len(results)
    print("\n" + "=" * 72)
    print(f"VOICE END-TO-END SUMMARY ({args.llm_model} + {args.stt_model}, n={n})")
    print(f"  Valid plan   : {sum(r['valid_ok'] for r in results)}/{n} ({100*sum(r['valid_ok'] for r in results)/n:.0f}%)")
    print(f"  Strict pass  : {sum(r['strict_pass'] for r in results)}/{n} ({100*sum(r['strict_pass'] for r in results)/n:.0f}%)")
    print(f"  CAD buildable: {sum(bool(r['cad_ok']) for r in results)}/{n} ({100*sum(bool(r['cad_ok']) for r in results)/n:.0f}%)")
    print(f"  Mean reward  : {sum(r['reward'] for r in results)/n:+.3f}")
    print("=" * 72)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
