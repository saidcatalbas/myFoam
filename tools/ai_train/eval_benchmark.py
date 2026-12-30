"""
Automated benchmark runner for myFoam Simulation Dictation models.

Evaluates ANY OpenAI-compatible / Bionic / Ollama / LM Studio / llama-server / vLLM model on the
60-case TR + EN gold evaluation suite (`tools/ai_train/eval_suite.jsonl`), measuring:
  - First-shot JSON parse rate & `validate_plan()` pass rate
  - 1-shot validation-repair recovery rate (matching production `aillm.generate_plan`)
  - Strict physical accuracy (geometry, dimensions, CHT layers, physics, BCs, assumptions)
  - Optional Node CAD buildability (`web/js/ai_cad.js`)
  - Mean latency & before/after delta comparison (`--compare baseline.json`)

Usage:
  py -3 tools/ai_train/eval_benchmark.py --base-url http://127.0.0.1:7903/v1 --model qwen3:8b --api-key YOUR_KEY
  py -3 tools/ai_train/eval_benchmark.py --base-url http://127.0.0.1:11434/v1 --model myfoam-qwen3-8b --compare baseline.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import aillm as AL  # noqa: E402
import reward as RW  # noqa: E402

DEFAULT_SUITE = Path(__file__).resolve().parent / "eval_suite.jsonl"


def load_suite(path, limit=0):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows[:limit] if limit > 0 else rows


def check_cad_batch(plans):
    """Run web/js/ai_cad.js in one Node subprocess over a list of valid plans -> list[bool|None]."""
    code = """
import fs from 'node:fs';
import { buildCadFromPlan } from './web/js/ai_cad.js';
const items = JSON.parse(fs.readFileSync(0, 'utf8'));
const res = items.map((p) => {
  if (!p) return false;
  if (p.geometry && p.geometry.kind === 'channel') return true;
  try {
    const out = buildCadFromPlan(p);
    return !!(out && out.stats && out.stats.nTriangles > 0);
  } catch {
    return false;
  }
});
process.stdout.write(JSON.stringify(res));
"""
    try:
        r = subprocess.run(
            ["node", "--input-type=module", "-e", code],
            input=json.dumps(plans),
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        return json.loads(r.stdout)
    except Exception:  # noqa
        return [None] * len(plans)


def evaluate_endpoint(base_url, model, api_key="", suite_path=DEFAULT_SUITE, limit=0, allow_repair=True, temperature=0.0, check_cad=True, timeout=120):
    suite = load_suite(suite_path, limit=limit)
    sys_prompt = AL.system_prompt()
    base = AL._clean_base(base_url)

    records = []
    t_start = time.time()
    for i, item in enumerate(suite, 1):
        prompt = item["prompt"]
        exp = item["expected"]
        msgs = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": prompt},
        ]
        t0 = time.time()
        repaired = False
        err_net = None
        raw1 = ""
        try:
            raw1, _ = AL._chat_once(base, model, msgs, api_key=api_key, timeout=timeout, temperature=temperature, json_mode=True)
            sc1 = RW.score_response(raw1, exp)
            sc_final = sc1
            if allow_repair and not sc1["valid_ok"]:
                fix_msg = (
                    "The JSON plan failed validation with these errors:\n- "
                    + "\n- ".join(sc1["errors"])
                    + "\nReturn ONLY the corrected valid JSON object matching myfoam.plan.v1."
                )
                msgs2 = msgs + [{"role": "assistant", "content": raw1}, {"role": "user", "content": fix_msg}]
                raw2, _ = AL._chat_once(base, model, msgs2, api_key=api_key, timeout=timeout, temperature=0.0, json_mode=True)
                sc_final = RW.score_response(raw2, exp)
                repaired = True
        except Exception as e:  # noqa
            err_net = str(e)
            sc1 = RW.score_response("", exp)
            sc_final = sc1
        dt = round(time.time() - t0, 2)
        rec = {
            "id": item["id"],
            "lang": item.get("lang", "en"),
            "category": item.get("category", exp["geometry"]["kind"]),
            "latency_s": dt,
            "first_shot_valid": sc1["valid_ok"],
            "first_shot_strict": sc1["strict_pass"],
            "repaired": repaired,
            "final_valid": sc_final["valid_ok"],
            "final_strict": sc_final["strict_pass"],
            "reward": sc_final["total_reward"],
            "kind_ok": sc_final["kind_ok"],
            "params_score": sc_final["params_score"],
            "layers_score": sc_final["layers_score"],
            "physics_score": sc_final["physics_score"],
            "bc_score": sc_final["bc_score"],
            "assumptions_score": sc_final["assumptions_score"],
            "errors": sc_final["errors"] or ([err_net] if err_net else []),
            "plan": sc_final["plan"],
        }
        records.append(rec)
        mark = "PASS" if rec["final_strict"] else ("VAL " if rec["final_valid"] else "FAIL")
        print(f"[{i:02d}/{len(suite):02d}] {mark} r={rec['reward']:+.2f} {dt:4.1f}s  {rec['id']}" + (" (repaired)" if repaired else ""), flush=True)

    cad_results = check_cad_batch([r["plan"] for r in records]) if check_cad else [None] * len(records)
    for r, cok in zip(records, cad_results):
        r["cad_ok"] = cok
        r.pop("plan", None)

    n = max(1, len(records))
    summary = {
        "model": model,
        "baseUrl": base_url,
        "n": len(records),
        "elapsed_s": round(time.time() - t_start, 1),
        "mean_latency_s": round(sum(r["latency_s"] for r in records) / n, 2),
        "first_shot_valid_pct": round(100.0 * sum(1 for r in records if r["first_shot_valid"]) / n, 1),
        "final_valid_pct": round(100.0 * sum(1 for r in records if r["final_valid"]) / n, 1),
        "first_shot_strict_pct": round(100.0 * sum(1 for r in records if r["first_shot_strict"]) / n, 1),
        "final_strict_pct": round(100.0 * sum(1 for r in records if r["final_strict"]) / n, 1),
        "cad_ok_pct": round(100.0 * sum(1 for r in records if r["cad_ok"] is True) / n, 1) if any(r["cad_ok"] is not None for r in records) else None,
        "mean_reward": round(sum(r["reward"] for r in records) / n, 4),
        "mean_params": round(sum(r["params_score"] for r in records) / n, 4),
        "mean_layers": round(sum(r["layers_score"] for r in records) / n, 4),
        "mean_physics": round(sum(r["physics_score"] for r in records) / n, 4),
        "mean_bc": round(sum(r["bc_score"] for r in records) / n, 4),
        "mean_assumptions": round(sum(r["assumptions_score"] for r in records) / n, 4),
        "by_lang": {},
    }
    for lang in ("tr", "en"):
        sub = [r for r in records if r["lang"] == lang]
        if sub:
            summary["by_lang"][lang] = {
                "n": len(sub),
                "valid_pct": round(100.0 * sum(1 for r in sub if r["final_valid"]) / len(sub), 1),
                "strict_pct": round(100.0 * sum(1 for r in sub if r["final_strict"]) / len(sub), 1),
                "mean_reward": round(sum(r["reward"] for r in sub) / len(sub), 4),
            }
    return {"summary": summary, "records": records}


def print_report(res, compare=None):
    s = res["summary"]
    print("\n" + "=" * 72)
    print(f"myFoam AI Benchmark — {s['model']} ({s['n']} cases, {s['elapsed_s']}s, avg {s['mean_latency_s']}s/case)")
    print("=" * 72)
    rows = [
        ("First-shot valid (%)", s["first_shot_valid_pct"], compare["summary"]["first_shot_valid_pct"] if compare else None),
        ("After 1-shot repair valid (%)", s["final_valid_pct"], compare["summary"]["final_valid_pct"] if compare else None),
        ("First-shot strict physics (%)", s["first_shot_strict_pct"], compare["summary"]["first_shot_strict_pct"] if compare else None),
        ("Final strict physics (%)", s["final_strict_pct"], compare["summary"]["final_strict_pct"] if compare else None),
        ("CAD buildable (%)", s["cad_ok_pct"], compare["summary"].get("cad_ok_pct") if compare else None),
        ("Mean GRPO reward (-1..+1)", s["mean_reward"], compare["summary"]["mean_reward"] if compare else None),
        ("  Geometry params", s["mean_params"], compare["summary"]["mean_params"] if compare else None),
        ("  CHT solid layers", s["mean_layers"], compare["summary"]["mean_layers"] if compare else None),
        ("  Physics & solver", s["mean_physics"], compare["summary"]["mean_physics"] if compare else None),
        ("  Boundary conditions", s["mean_bc"], compare["summary"]["mean_bc"] if compare else None),
        ("  Explicit assumptions", s["mean_assumptions"], compare["summary"]["mean_assumptions"] if compare else None),
    ]
    for label, val, base_v in rows:
        if val is None:
            continue
        delta = f"  (vs {base_v}: {val - base_v:+.2f})" if base_v is not None else ""
        print(f"  {label:<32} {val:>8}{delta}")
    for lang, ls in s["by_lang"].items():
        print(f"  [{lang.upper()}] n={ls['n']:2d}  valid={ls['valid_pct']:5.1f}%  strict={ls['strict_pct']:5.1f}%  reward={ls['mean_reward']:+.3f}")


def main():
    ap = argparse.ArgumentParser(description="Benchmark an LLM endpoint on myFoam gold eval suite.")
    ap.add_argument("--base-url", required=True, help="OpenAI-compatible / Bionic / Ollama base URL (e.g. http://127.0.0.1:11434/v1)")
    ap.add_argument("--model", required=True, help="Model ID")
    ap.add_argument("--api-key", default="", help="Optional Bearer API key")
    ap.add_argument("--suite", type=Path, default=DEFAULT_SUITE)
    ap.add_argument("--limit", type=int, default=0, help="Evaluate only first N cases (0 = all 60)")
    ap.add_argument("--no-repair", action="store_true")
    ap.add_argument("--no-cad", action="store_true")
    ap.add_argument("--out", type=Path, default=None, help="Write JSON results to file")
    ap.add_argument("--compare", type=Path, default=None, help="Compare against a baseline JSON report")
    args = ap.parse_args()

    res = evaluate_endpoint(
        args.base_url, args.model, api_key=args.api_key, suite_path=args.suite,
        limit=args.limit, allow_repair=not args.no_repair, check_cad=not args.no_cad,
    )
    cmp_data = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare and args.compare.exists() else None
    print_report(res, compare=cmp_data)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Saved report -> {args.out}")


if __name__ == "__main__":
    main()
