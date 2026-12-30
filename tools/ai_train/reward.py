"""
Deterministic verifiable reward & scoring engine for myFoam Phase 2 (GRPO RL + Evaluation Benchmark).

Reuses `server/aispec.py:validate_plan()` and `server/aillm.py:extract_json()` verbatim so training
rewards match production validation 1-to-1.

Provides:
  - score_response(raw_text, expected_plan) -> detailed dict with dense reward in [-1.0, +1.0]
  - trl_format_reward(completions, **kwargs) -> list[float]   (for TRL GRPOTrainer)
  - trl_schema_reward(completions, **kwargs) -> list[float]   (for TRL GRPOTrainer)
  - trl_accuracy_reward(completions, expected, **kwargs) -> list[float] (for TRL GRPOTrainer)
  - trl_combined_reward(completions, expected, **kwargs) -> list[float] (all-in-one GRPO reward)
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "server") not in sys.path:
    sys.path.insert(0, str(ROOT / "server"))

import aillm as AL  # noqa: E402
import aispec as SP  # noqa: E402


def _close(a, b, rtol=0.025, atol=1e-6):
    try:
        fa, fb = float(a), float(b)
        if not (math.isfinite(fa) and math.isfinite(fb)):
            return False
        return abs(fa - fb) <= max(atol, rtol * max(abs(fa), abs(fb)))
    except (TypeError, ValueError):
        return False


def _extract_completion_text(comp):
    """Support both TRL plain-string completions and chat-message list completions."""
    if isinstance(comp, str):
        return comp
    if isinstance(comp, list) and comp:
        last = comp[-1]
        if isinstance(last, dict):
            return str(last.get("content") or "")
        return str(last)
    if isinstance(comp, dict):
        return str(comp.get("content") or "")
    return str(comp or "")


def _score_params(pred_g, exp_g):
    """Compare geometry parameters with SI unit sensitivity (catches mm-vs-m mistakes)."""
    if pred_g.get("kind") != exp_g.get("kind"):
        return 0.0
    pp = pred_g.get("params") or {}
    ep = exp_g.get("params") or {}
    # Keys that matter physically (ignore tessellation counts n, m, nt, te)
    IGNORE = {"n", "m", "nt", "te", "r"}
    keys = [k for k in ep.keys() if k not in IGNORE]
    if not keys:
        return 1.0
    hits = 0.0
    for k in keys:
        ev = ep[k]
        pv = pp.get(k)
        if isinstance(ev, bool):
            hits += 1.0 if bool(pv) == ev else 0.0
        elif isinstance(ev, str):
            hits += 1.0 if str(pv or "").strip().lower() == ev.strip().lower() else 0.0
        elif isinstance(ev, (int, float)):
            if _close(pv, ev, rtol=0.03, atol=1e-5):
                hits += 1.0
            elif _close(pv, ev, rtol=0.15, atol=1e-4):
                hits += 0.5  # close assumption (e.g. bend R = 1.5*D vs 1.6*D)
    return hits / len(keys)


def _score_layers(pred_g, exp_g):
    """Compare concentric CHT solid layers (count, inner-to-outer order, material, thickness)."""
    pl = pred_g.get("layers") or []
    el = exp_g.get("layers") or []
    if not el and not pl:
        return 1.0
    if not el and pl:
        return 0.0
    if el and not pl:
        return 0.0
    n = max(len(pl), len(el))
    score = 0.0
    for i in range(min(len(pl), len(el))):
        a, b = pl[i], el[i]
        s = 0.0
        if a.get("material") == b.get("material"):
            s += 0.5
        if _close(a.get("thickness"), b.get("thickness"), rtol=0.03, atol=1e-6):
            s += 0.5
        elif _close(a.get("thickness"), b.get("thickness"), rtol=0.10, atol=1e-5):
            s += 0.25
        score += s
    return score / n


def _score_physics(pred_p, exp_p):
    checks = []
    checks.append(1.0 if pred_p.get("mode") == exp_p.get("mode") else 0.0)
    checks.append(1.0 if pred_p.get("fluid") == exp_p.get("fluid") else 0.0)
    checks.append(1.0 if bool(pred_p.get("steady")) == bool(exp_p.get("steady")) else 0.0)
    checks.append(1.0 if pred_p.get("turbulence") == exp_p.get("turbulence") else 0.3)
    if exp_p.get("mode") in ("cht", "buoyant"):
        checks.append(1.0 if _close(pred_p.get("T0"), exp_p.get("T0"), rtol=0.005, atol=1.5) else 0.0)
    return sum(checks) / len(checks)


def _score_boundaries(pred_b, exp_b):
    if not exp_b:
        return 1.0
    score = 0.0
    for pname, espec in exp_b.items():
        pspec = pred_b.get(pname)
        if not isinstance(pspec, dict):
            continue
        s = 0.0
        erole = espec.get("role")
        prole = pspec.get("role")
        if prole == erole:
            s += 0.45
        elif {prole, erole} <= {"normalVelocityInlet", "velocityInlet", "flowRateInlet"}:
            s += 0.25
        # Numeric BC fields
        num_keys = [k for k in ("Un", "Q", "T", "Ta", "h", "q", "p") if k in espec]
        if "U" in espec and isinstance(espec["U"], list):
            p_u = pspec.get("U")
            if isinstance(p_u, list) and len(p_u) == 3 and all(_close(p_u[i], espec["U"][i], rtol=0.05, atol=0.02) for i in range(3)):
                s += 0.55
            elif pspec.get("Un") is not None and _close(pspec["Un"], math.sqrt(sum(x * x for x in espec["U"])), rtol=0.05, atol=0.02):
                s += 0.4
        elif num_keys:
            sub = 0.0
            for k in num_keys:
                tol = 1.5 if k in ("T", "Ta") else (0.15 if k == "h" else 0.04)
                rtol = 0.005 if k in ("T", "Ta") else (0.15 if k == "h" else 0.04)
                if _close(pspec.get(k), espec[k], rtol=rtol, atol=tol):
                    sub += 1.0
            s += 0.55 * (sub / len(num_keys))
        else:
            # Role-only BC (e.g. solidAdiabatic, slipWall, adiabatic wall)
            if prole == erole:
                s += 0.55
                if "thermal" in espec and pspec.get("thermal") != espec.get("thermal"):
                    s -= 0.35
        score += max(0.0, s)
    return score / len(exp_b)


def _score_assumptions(pred_plan, exp_plan):
    ea = exp_plan.get("assumptions") or []
    pa = pred_plan.get("assumptions") or []
    ekeys = {a.get("key") for a in ea if isinstance(a, dict) and a.get("key")}
    pkeys = {a.get("key") for a in pa if isinstance(a, dict) and a.get("key")}
    if not ekeys:
        # Prompt was complete; don't hallucinate many assumptions
        return 1.0 if len(pkeys) == 0 else max(0.4, 1.0 - 0.25 * len(pkeys))
    recall = len(ekeys & pkeys) / len(ekeys)
    # Also reward having valid dotted keys & non-empty labels even if key naming differs slightly
    if recall < 1.0 and len(pkeys) >= len(ekeys):
        recall = max(recall, 0.5 * min(1.0, len(pkeys) / len(ekeys)))
    return recall


def _score_outputs(pred_plan, exp_plan):
    eo = set(exp_plan.get("outputs") or [])
    po = set(pred_plan.get("outputs") or [])
    if not eo:
        return 1.0
    if not po:
        return 0.0
    return len(eo & po) / len(eo | po)


def score_response(raw_text, expected_plan=None):
    """Score a raw LLM completion string against `aispec.validate_plan` and optional `expected_plan`."""
    txt = str(raw_text or "").strip()
    clean_json = txt.startswith("{") and txt.endswith("}")
    try:
        parsed = AL.extract_json(txt)
    except AL.AiLlmError as e:
        return {
            "parse_ok": False, "valid_ok": False, "clean_json": False, "strict_pass": False,
            "errors": [str(e)], "warnings": [],
            "kind_ok": False, "params_score": 0.0, "layers_score": 0.0, "physics_score": 0.0,
            "bc_score": 0.0, "assumptions_score": 0.0, "outputs_score": 0.0,
            "total_reward": -1.0, "plan": None,
        }

    vr = SP.validate_plan(parsed)
    if not vr["ok"]:
        # Partial credit for parseable JSON, minus penalty proportional to error count
        pen = min(0.6, 0.15 * len(vr["errors"]))
        return {
            "parse_ok": True, "valid_ok": False, "clean_json": clean_json, "strict_pass": False,
            "errors": vr["errors"], "warnings": vr["warnings"],
            "kind_ok": False, "params_score": 0.0, "layers_score": 0.0, "physics_score": 0.0,
            "bc_score": 0.0, "assumptions_score": 0.0, "outputs_score": 0.0,
            "total_reward": round(-0.2 - pen + (0.05 if clean_json else 0.0), 4),
            "plan": None,
        }

    plan = vr["plan"]
    # Base positive reward for schema-valid plan without warnings
    fmt_bonus = 0.05 if clean_json else 0.0
    warn_pen = min(0.10, 0.03 * len(vr["warnings"]))
    if expected_plan is None:
        return {
            "parse_ok": True, "valid_ok": True, "clean_json": clean_json, "strict_pass": True,
            "errors": [], "warnings": vr["warnings"],
            "kind_ok": True, "params_score": 1.0, "layers_score": 1.0, "physics_score": 1.0,
            "bc_score": 1.0, "assumptions_score": 1.0, "outputs_score": 1.0,
            "total_reward": round(0.85 + fmt_bonus - warn_pen, 4),
            "plan": plan,
        }

    if isinstance(expected_plan, str):
        expected_plan = json.loads(expected_plan)

    kind_ok = plan["geometry"]["kind"] == expected_plan["geometry"]["kind"]
    p_sc = _score_params(plan["geometry"], expected_plan["geometry"])
    l_sc = _score_layers(plan["geometry"], expected_plan["geometry"])
    ph_sc = _score_physics(plan["physics"], expected_plan["physics"])
    bc_sc = _score_boundaries(plan["boundaries"], expected_plan["boundaries"])
    as_sc = _score_assumptions(plan, expected_plan)
    out_sc = _score_outputs(plan, expected_plan)

    # Dense weighted accuracy score in [0, 1]
    acc = (
        0.15 * (1.0 if kind_ok else 0.0)
        + 0.22 * p_sc
        + 0.18 * l_sc
        + 0.15 * ph_sc
        + 0.18 * bc_sc
        + 0.08 * as_sc
        + 0.04 * out_sc
    )
    # Map valid plan into [0.10, 1.00]
    reward = 0.10 + 0.85 * acc + fmt_bonus - warn_pen
    reward = max(-1.0, min(1.0, round(reward, 4)))

    strict_pass = bool(
        kind_ok
        and p_sc >= 0.85
        and l_sc >= 0.90
        and ph_sc >= 0.80
        and bc_sc >= 0.75
    )
    return {
        "parse_ok": True,
        "valid_ok": True,
        "clean_json": clean_json,
        "strict_pass": strict_pass,
        "errors": [],
        "warnings": vr["warnings"],
        "kind_ok": kind_ok,
        "params_score": round(p_sc, 4),
        "layers_score": round(l_sc, 4),
        "physics_score": round(ph_sc, 4),
        "bc_score": round(bc_sc, 4),
        "assumptions_score": round(as_sc, 4),
        "outputs_score": round(out_sc, 4),
        "total_reward": reward,
        "plan": plan,
    }


# ---------------------------------------------------------------------------
# TRL GRPOTrainer compatible reward functions
# ---------------------------------------------------------------------------

def trl_format_reward(completions, **kwargs):
    """+0.25 for pure JSON without markdown/chatter, +0.10 for extractable JSON, -0.50 otherwise."""
    out = []
    for c in completions:
        txt = _extract_completion_text(c).strip()
        if txt.startswith("{") and txt.endswith("}"):
            try:
                if isinstance(json.loads(txt), dict):
                    out.append(0.25)
                    continue
            except ValueError:
                pass
        try:
            AL.extract_json(txt)
            out.append(0.10)
        except AL.AiLlmError:
            out.append(-0.50)
    return out


def trl_schema_reward(completions, **kwargs):
    """+0.50 for passing aispec.validate_plan() cleanly (minus minor warning penalty), -0.50 if invalid."""
    out = []
    for c in completions:
        txt = _extract_completion_text(c)
        try:
            vr = SP.validate_plan(AL.extract_json(txt))
            if vr["ok"]:
                out.append(max(0.25, 0.50 - 0.05 * len(vr["warnings"])))
            else:
                out.append(max(-0.50, -0.15 * len(vr["errors"])))
        except AL.AiLlmError:
            out.append(-0.50)
    return out


def trl_accuracy_reward(completions, expected=None, **kwargs):
    """Physics, geometry, layer, BC, and assumption fidelity reward against reference plan."""
    exps = expected if isinstance(expected, list) else [expected] * len(completions)
    out = []
    for c, exp in zip(completions, exps):
        sc = score_response(_extract_completion_text(c), exp)
        out.append(sc["total_reward"])
    return out


def trl_combined_reward(completions, expected=None, **kwargs):
    """Single all-in-one dense reward in [-1.0, +1.0] for TRL GRPOTrainer."""
    return trl_accuracy_reward(completions, expected=expected, **kwargs)
