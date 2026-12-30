"""
Package the lightweight Phase 2 Colab training bundle (`myfoam_phase2_colab.zip`).

Upload this single ~150 KB zip to `Google Drive/myFoam-ai/myfoam_phase2_colab.zip` (or straight
into Colab's Files sidebar) and open `train_myfoam_qwen3_8b_colab.ipynb` in Colab Ultra (A100/H100).
"""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_ZIP = Path(__file__).resolve().parent / "myfoam_phase2_colab.zip"

FILES = [
    "server/aispec.py",
    "server/aillm.py",
    "server/catalog.py",
    "server/foamenv.py",
    "tools/ai_train/gen_dataset.py",
    "tools/ai_train/reward.py",
    "tools/ai_train/eval_benchmark.py",
    "tools/ai_train/paraphrase_hybrid.py",
    "tools/ai_train/eval_suite.jsonl",
    "tools/ai_train/train_myfoam_qwen3_8b_colab.ipynb",
]


def build_bundle(out_path=OUT_ZIP):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in FILES:
            p = ROOT / rel
            if not p.is_file():
                raise FileNotFoundError(f"Missing bundle file: {p}")
            zf.write(p, arcname=rel)
    print(f"Packed {len(FILES)} files -> {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")
    return out_path


if __name__ == "__main__":
    build_bundle()
