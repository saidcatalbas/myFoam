"""
AI Simulation Dictation routes (auto-loaded by server/app.py as ext_ai.py).

  GET  /api/ai/config     -> current LLM connection config (API key masked) + presets + sample plans
  POST /api/ai/config     -> save LLM connection config (~/.myfoam/ai.json)
  POST /api/ai/models     -> list available models from configured OpenAI-compat / Bionic / Ollama server
  POST /api/ai/plan       -> natural-language prompt -> validated myfoam.plan.v1 JSON
  POST /api/ai/transcribe -> recorded audio (base64) -> text via local Whisper / OpenAI STT
  POST /api/ai/validate   -> validate plan (+ apply assumption overrides) without calling LLM
  POST /api/ai/prepare    -> create OpenFOAM case from validated plan
  POST /api/ai/setup_mesh -> write thin-wall-aware blockMesh + snappyHexMesh dicts, return meshing steps
  POST /api/ai/apply_bcs  -> map plan boundaries onto real patches/regions after meshing + preflight check
  POST /api/ai/summarize  -> compute T_out / delta-p / heat balance / forces + generate HTML & DOCX reports
"""
from __future__ import annotations

import base64

import aiexec as AX
import aillm as AL
import aispec as SP


def register(A):
    route, ApiError = A.route, A.ApiError

    def _wrap(fn):
        try:
            return fn()
        except AL.AiLlmError as e:
            raise ApiError(502, str(e))
        except (ValueError, KeyError, FileNotFoundError) as e:
            raise ApiError(400, str(e))

    @route("GET", "/api/ai/config")
    def api_ai_config(q, body):
        return {
            "config": AL.public_config(),
            "samples": SP.sample_plans(),
            "schema": SP.SCHEMA_ID,
        }

    @route("POST", "/api/ai/config")
    def api_ai_config_set(q, body):
        cfg = AL.save_config(body or {})
        return {"ok": True, "config": AL.public_config(cfg)}

    @route("POST", "/api/ai/models")
    def api_ai_models(q, body):
        return _wrap(lambda: {"models": AL.list_models(body or {})})

    @route("POST", "/api/ai/plan")
    def api_ai_plan(q, body):
        prompt = (body or {}).get("prompt") or ""
        cfg = (body or {}).get("config")
        return _wrap(lambda: AL.generate_plan(prompt, cfg))

    @route("POST", "/api/ai/transcribe")
    def api_ai_transcribe(q, body):
        b = body or {}
        b64 = str(b.get("audio") or "").strip()
        if not b64:
            raise ApiError(400, "audio (base64) is required")
        if "," in b64[:80]:
            b64 = b64.split(",", 1)[1]
        if len(b64) > 20 * 1024 * 1024:
            raise ApiError(413, "Audio payload exceeds 15 MB limit.")
        try:
            raw = base64.b64decode(b64, validate=False)
        except Exception as e:
            raise ApiError(400, f"Invalid base64 audio: {e}")
        return _wrap(lambda: AL.transcribe_audio(
            raw,
            filename=b.get("filename") or "dictation.webm",
            mime=b.get("mime") or "audio/webm",
            language=b.get("lang"),
            cfg_override=b.get("config"),
        ))

    @route("POST", "/api/ai/validate")
    def api_ai_validate(q, body):
        plan = (body or {}).get("plan")
        overrides = (body or {}).get("overrides")
        if overrides:
            plan = SP.apply_overrides(plan, overrides)
        return SP.validate_plan(plan)

    @route("POST", "/api/ai/prepare")
    def api_ai_prepare(q, body):
        plan = (body or {}).get("plan")
        overrides = (body or {}).get("overrides")
        if overrides:
            plan = SP.apply_overrides(plan, overrides)
        return _wrap(lambda: AX.prepare_case(A, plan))

    @route("POST", "/api/ai/setup_mesh")
    def api_ai_setup_mesh(q, body):
        c = A.need_case(body)
        return _wrap(lambda: AX.setup_mesh(A, c, (body or {}).get("plan")))

    @route("POST", "/api/ai/apply_bcs")
    def api_ai_apply_bcs(q, body):
        c = A.need_case(body)
        return _wrap(lambda: AX.apply_bcs(A, c, (body or {}).get("plan")))

    @route("POST", "/api/ai/summarize")
    def api_ai_summarize(q, body):
        c = A.need_case(body)
        lang = (body or {}).get("lang") or "en"
        make_report = bool((body or {}).get("report", True))
        return _wrap(lambda: AX.summarize(A, c, (body or {}).get("plan"), lang=lang, make_report=make_report))
