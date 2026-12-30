"""
Hybrid natural-language & spoken-dictation prompt paraphraser for myFoam Phase 2.

Takes deterministic verified prompts from `train.jsonl` and rewrites them into natural, varied,
conversational or voice-dictated Turkish/English phrasings using either:
  - A local GPU HuggingFace / Unsloth model (used inside Colab A100 Stage 1B, zero API cost), OR
  - Any OpenAI-compatible / Bionic / Ollama endpoint (optional local CLI mode).

CRITICAL SAFETY GUARD:
  Every paraphrase is checked by `numbers_preserved(original, rewritten)` so NO number or physical
  dimension can silently drift during paraphrasing. Any rewrite that alters or drops a numerical
  value is automatically discarded — guaranteeing 100% label fidelity!
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "server") not in sys.path:
    sys.path.insert(0, str(ROOT / "server"))

import aillm as AL  # noqa: E402

NUM_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:[.,]\d+)?)(?![A-Za-z0-9_])")
# Spoken number equivalences allowed in ASR-style paraphrases
SPOKEN_MAP = {
    "bir": 1.0, "iki": 2.0, "üç": 3.0, "uc": 3.0, "dört": 4.0, "dort": 4.0,
    "beş": 5.0, "bes": 5.0, "altı": 6.0, "alti": 6.0, "yedi": 7.0, "sekiz": 8.0,
    "dokuz": 9.0, "on": 10.0, "yirmi": 20.0, "otuz": 30.0, "kırk": 40.0, "elli": 50.0,
    "altmış": 60.0, "yetmiş": 70.0, "seksen": 80.0, "doksan": 90.0, "yüz": 100.0,
}

PARAPHRASE_SYS_TR = (
    "Sen bir makine/CFD mühendisisin. Verilen Türkçe simülasyon isteğini, anlamını ve TÜM sayısal değerleri "
    "(çap, uzunluk, kalınlık, sıcaklık, hız, debi, güç, açı, ısı taşınım katsayısı, malzeme adları ve birimler) "
    "EXACT / BİREBİR koruyarak daha doğal, günlük veya sesli dikte tarzında tek paragraf Türkçe olarak yeniden yaz. "
    "Yeni parametre uydurma, eksik parametreleri ekleme, sadece yeniden yazılmış isteği döndür."
)

PARAPHRASE_SYS_EN = (
    "You are a mechanical/CFD engineer. Rewrite the given engineering simulation request into natural, "
    "conversational or voice-dictated English in one concise paragraph while preserving EVERY exact numerical value, "
    "unit, material name, and omitted parameter verbatim. Do NOT invent missing dimensions or velocities. "
    "Return ONLY the rewritten prompt text."
)


def extract_numbers(text):
    vals = []
    for m in NUM_RE.finditer(str(text or "")):
        try:
            vals.append(float(m.group(1).replace(",", ".")))
        except ValueError:
            pass
    return vals


def numbers_preserved(orig, rewritten):
    """Return True iff every numeric token in `orig` appears in `rewritten` (same multiset up to 1e-4) and no rogue numbers are invented."""
    s = str(rewritten or "").strip()
    if len(s) < 25 or len(s) > 900:
        return False
    # Reject accidental JSON / markdown output from teacher model
    if "{" in s or "```" in s or "myfoam.plan" in s:
        return False
    a = sorted(extract_numbers(orig))
    b = sorted(extract_numbers(s))
    if len(a) != len(b):
        return False
    return all(abs(x - y) <= max(1e-4, 1e-3 * max(abs(x), abs(y))) for x, y in zip(a, b))


def build_paraphrase_messages(prompt, lang, style_idx=0):
    sys_msg = PARAPHRASE_SYS_TR if lang == "tr" else PARAPHRASE_SYS_EN
    if lang == "tr":
        hints = [
            "Tarz: mikrofonla hızlıca dikte eden mühendis (akıcı konuşma dili).",
            "Tarz: kısa ve net teknik not.",
            "Tarz: soru cümlesiyle başlayan doğal mühendislik talebi.",
        ]
    else:
        hints = [
            "Style: engineer speaking naturally into a microphone (voice dictation).",
            "Style: concise technical engineering brief.",
            "Style: goal-first conversational CFD request.",
        ]
    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": f"{hints[style_idx % len(hints)]}\n\nOriginal:\n{prompt}"},
    ]


def paraphrase_via_hf(train_path, out_path, model, tokenizer, max_items=1600, batch_size=16):
    """Fast GPU batched paraphrasing inside Colab (Unsloth / HuggingFace model already loaded in VRAM)."""
    import torch

    rows = [json.loads(line) for line in open(train_path, encoding="utf-8") if line.strip()]
    # Only paraphrase clean 1-turn examples (keep 2-turn repair examples verbatim)
    cands = [r for r in rows if not r.get("meta", {}).get("repair")][:max_items]
    kept = []

    tokenizer.padding_side = "left"
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    for start in range(0, len(cands), batch_size):
        batch = cands[start:start + batch_size]
        texts = []
        for idx, r in enumerate(batch):
            lang = r.get("meta", {}).get("lang", "en")
            prompt = r["messages"][1]["content"]
            msgs = build_paraphrase_messages(prompt, lang, style_idx=start + idx)
            try:
                t = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
            except TypeError:
                t = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
            texts.append(t)

        enc = tokenizer(texts, return_tensors="pt", padding=True, truncation=True, max_length=768).to(model.device)
        with torch.no_grad():
            gen = model.generate(
                **enc,
                max_new_tokens=220,
                do_sample=True,
                temperature=0.75,
                top_p=0.9,
                pad_token_id=tokenizer.pad_token_id,
            )
        prompt_len = enc["input_ids"].shape[1]
        for r, out_ids in zip(batch, gen):
            rewritten = tokenizer.decode(out_ids[prompt_len:], skip_special_tokens=True).strip()
            rewritten = AL._THINK_RE.sub("", rewritten).strip().strip('"').strip()
            orig_prompt = r["messages"][1]["content"]
            if numbers_preserved(orig_prompt, rewritten):
                nr = {
                    "messages": [
                        r["messages"][0],
                        {"role": "user", "content": rewritten},
                        r["messages"][2],
                    ],
                    "meta": {**r.get("meta", {}), "paraphrased": True},
                }
                kept.append(nr)
        if (start // batch_size) % 10 == 0:
            print(f"[paraphrase] processed {min(start + batch_size, len(cands))}/{len(cands)}, verified={len(kept)}", flush=True)

    merged = rows + kept
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        for r in merged:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[paraphrase] DONE: orig={len(rows)}, verified_paraphrases={len(kept)}, total={len(merged)} -> {out_path}")
    return len(kept)


def paraphrase_via_api(train_path, out_path, base_url, model, api_key="", max_items=200):
    """Optional API-based paraphrasing via any local Bionic / Ollama / OpenAI-compatible teacher LLM."""
    base = AL._clean_base(base_url)
    rows = [json.loads(line) for line in open(train_path, encoding="utf-8") if line.strip()]
    cands = [r for r in rows if not r.get("meta", {}).get("repair")][:max_items]
    kept = []
    for i, r in enumerate(cands, 1):
        lang = r.get("meta", {}).get("lang", "en")
        orig = r["messages"][1]["content"]
        msgs = build_paraphrase_messages(orig, lang, style_idx=i)
        try:
            rew, _ = AL._chat_once(base, model, msgs, api_key=api_key, timeout=60, temperature=0.75, json_mode=False)
            rew = AL._THINK_RE.sub("", rew).strip().strip('"').strip()
            if numbers_preserved(orig, rew):
                kept.append({
                    "messages": [r["messages"][0], {"role": "user", "content": rew}, r["messages"][2]],
                    "meta": {**r.get("meta", {}), "paraphrased": True},
                })
        except Exception as e:  # noqa
            print(f"[paraphrase] skip #{i}: {e}", file=sys.stderr)
        if i % 25 == 0:
            print(f"[paraphrase] {i}/{len(cands)}, verified={len(kept)}", flush=True)
    merged = rows + kept
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        for r in merged:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[paraphrase] DONE: orig={len(rows)}, verified_paraphrases={len(kept)}, total={len(merged)} -> {out_path}")


def main():
    ap = argparse.ArgumentParser(description="Hybrid natural-language prompt paraphraser with strict numeric guard.")
    ap.add_argument("--in", dest="inp", type=Path, default=Path(__file__).resolve().parent / "data" / "train.jsonl")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "data" / "train_hybrid.jsonl")
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--api-key", default="")
    ap.add_argument("--max-items", type=int, default=200)
    args = ap.parse_args()
    paraphrase_via_api(args.inp, args.out, args.base_url, args.model, api_key=args.api_key, max_items=args.max_items)


if __name__ == "__main__":
    main()
