"""
Local & OpenAI-compatible LLM client for myFoam Simulation Dictation.

Works with:
  - Bionic / BionicGPT (OpenAI-compatible /v1 endpoint + optional Bearer token)
  - Ollama (native /api/chat & /api/tags, or /v1)
  - LM Studio (http://127.0.0.1:1234/v1)
  - llama-server / local GGUF (http://127.0.0.1:8080/v1 — ready for Phase 2 fine-tuned GGUF)
  - Any custom OpenAI-compatible endpoint

Strict privacy: ZERO network calls happen automatically on startup. Calls are made ONLY when
the user explicitly clicks "Fetch models" or "Generate plan".
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
import uuid

import aispec as SP
import catalog as C
import foamenv

CONFIG_FILE = os.path.join(foamenv.CONF_DIR, "ai.json")

PRESETS = [
    {"id": "bionic", "label": "Bionic / Custom OpenAI", "baseUrl": "http://127.0.0.1:7903/v1", "protocol": "openai"},
    {"id": "ollama", "label": "Ollama (localhost:11434)", "baseUrl": "http://127.0.0.1:11434/v1", "protocol": "openai"},
    {"id": "lmstudio", "label": "LM Studio (localhost:1234)", "baseUrl": "http://127.0.0.1:1234/v1", "protocol": "openai"},
    {"id": "llama", "label": "llama-server / GGUF (localhost:8080)", "baseUrl": "http://127.0.0.1:8080/v1", "protocol": "openai"},
]

STT_PRESETS = [
    {"id": "whisper_cpp", "label": "whisper.cpp server (localhost:8081)", "sttUrl": "http://127.0.0.1:8081/v1", "sttModel": "whisper-1"},
    {"id": "speaches", "label": "Speaches / faster-whisper (localhost:8000)", "sttUrl": "http://127.0.0.1:8000/v1", "sttModel": "Systran/faster-whisper-large-v3"},
    {"id": "bionic_stt", "label": "Bionic / Custom OpenAI Whisper", "sttUrl": "http://127.0.0.1:7903/v1", "sttModel": "whisper-1"},
]

DEFAULT_CONFIG = {
    "preset": "ollama",
    "baseUrl": "http://127.0.0.1:11434/v1",
    "model": "",
    "apiKey": "",
    "timeout": 120,
    "temperature": 0.1,
    "sttMode": "browser",
    "sttPreset": "whisper_cpp",
    "sttUrl": "http://127.0.0.1:8081/v1",
    "sttModel": "whisper-1",
    "sttApiKey": "",
    "sttLang": "auto",
}


class AiLlmError(RuntimeError):
    pass


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            cfg.update({k: d[k] for k in DEFAULT_CONFIG if k in d})
    except (OSError, ValueError):
        pass
    return cfg


def save_config(patch):
    cfg = load_config()
    if isinstance(patch, dict):
        for k in DEFAULT_CONFIG:
            if k not in patch:
                continue
            v = patch[k]
            if k in ("apiKey", "sttApiKey") and v == "__KEEP__":
                continue
            if k == "timeout":
                cfg[k] = max(10, min(600, int(float(v))))
            elif k == "temperature":
                cfg[k] = max(0.0, min(1.0, float(v)))
            else:
                cfg[k] = str(v or "").strip()
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1, ensure_ascii=False)
    return cfg


def public_config(cfg=None):
    c = dict(cfg or load_config())
    has_key = bool(c.get("apiKey"))
    has_stt_key = bool(c.get("sttApiKey"))
    c["apiKey"] = ""
    c["sttApiKey"] = ""
    c["hasApiKey"] = has_key
    c["hasSttApiKey"] = has_stt_key
    c["presets"] = PRESETS
    c["sttPresets"] = STT_PRESETS
    return c


def _http_json(url, payload=None, api_key="", timeout=60):
    headers = {"Accept": "application/json", "User-Agent": "myFoam-AI/1.0"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:  # noqa
            pass
        raise AiLlmError(f"HTTP {e.code} from {url}: {body or e.reason}")
    except urllib.error.URLError as e:
        raise AiLlmError(f"Could not connect to {url}: {e.reason}")
    except TimeoutError:
        raise AiLlmError(f"Request timed out after {timeout}s ({url})")
    except ValueError as e:
        raise AiLlmError(f"Invalid JSON response from {url}: {e}")


def _clean_base(url):
    u = str(url or "").strip().rstrip("/")
    if not u:
        raise AiLlmError("Model server URL is empty. Configure it in AI settings.")
    if not re.match(r"^https?://", u, re.I):
        u = "http://" + u
    return u


def _is_ollama_native(base):
    return ":11434" in base and not base.endswith("/v1")


def list_models(cfg=None):
    """Fetch available model IDs from an OpenAI-compatible (/models) or Ollama (/api/tags) server."""
    c = dict(load_config(), **(cfg or {}))
    base = _clean_base(c.get("baseUrl"))
    key = c.get("apiKey") or ""
    if key == "__KEEP__":
        key = load_config().get("apiKey") or ""
    timeout = min(20, int(c.get("timeout") or 30))

    if _is_ollama_native(base):
        j = _http_json(base + "/api/tags", None, key, timeout)
        models = [m.get("name") for m in (j.get("models") or []) if m.get("name")]
        return sorted(set(models))

    # Try OpenAI /models first; fall back to Ollama /api/tags if base ends in /v1 on port 11434
    try:
        j = _http_json(base + "/models", None, key, timeout)
        items = j.get("data") if isinstance(j, dict) else (j if isinstance(j, list) else [])
        models = [m.get("id") or m.get("name") for m in (items or []) if isinstance(m, dict) and (m.get("id") or m.get("name"))]
        if models:
            return sorted(set(models))
    except AiLlmError:
        if base.endswith("/v1"):
            try:
                j = _http_json(base[:-3] + "/api/tags", None, key, timeout)
                models = [m.get("name") for m in (j.get("models") or []) if m.get("name")]
                if models:
                    return sorted(set(models))
            except AiLlmError:
                pass
        raise
    return []


def _chat_once(base, model, messages, api_key="", timeout=120, temperature=0.1, json_mode=True):
    if _is_ollama_native(base):
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if json_mode:
            payload["format"] = "json"
        j = _http_json(base + "/api/chat", payload, api_key, timeout)
        content = ((j.get("message") or {}).get("content") or "").strip()
        return content, {"eval_count": j.get("eval_count"), "prompt_eval_count": j.get("prompt_eval_count")}

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    try:
        j = _http_json(base + "/chat/completions", payload, api_key, timeout)
    except AiLlmError as e:
        # Some OpenAI-compatible servers reject response_format; retry cleanly without it.
        if json_mode and ("400" in str(e) or "422" in str(e) or "response_format" in str(e).lower()):
            payload.pop("response_format", None)
            j = _http_json(base + "/chat/completions", payload, api_key, timeout)
        else:
            raise
    choices = j.get("choices") or []
    if not choices:
        raise AiLlmError("Model returned an empty choices array.")
    msg = choices[0].get("message") or {}
    content = (msg.get("content") or "").strip()
    return content, j.get("usage") or {}


_THINK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.I)


def extract_json(text):
    """Extract the first valid JSON object from an LLM response (handles <think> blocks and code fences)."""
    s = _THINK_RE.sub("", str(text or "")).strip()
    m = _FENCE_RE.search(s)
    if m:
        s = m.group(1).strip()
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except ValueError:
        pass
    # Brace-balanced scan for the outermost JSON object
    start = s.find("{")
    while start >= 0:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(s)):
            ch = s[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            obj = json.loads(s[start:i + 1])
                            if isinstance(obj, dict):
                                return obj
                        except ValueError:
                            break
        start = s.find("{", start + 1)
    raise AiLlmError("Model response did not contain a valid JSON object.")


def system_prompt():
    """Compact system prompt encoding the frozen myfoam.plan.v1 specification."""
    solids = ", ".join(sorted(C.SOLID_MATERIALS.keys()))
    ex = SP.sample_plans()[0]["plan"]
    return (
        "You convert engineering CFD/heat-transfer descriptions (Turkish or English) into a strict JSON plan "
        f"matching schema '{SP.SCHEMA_ID}' for myFoam (OpenFOAM v2606).\n"
        "Respond with ONLY one valid JSON object. No markdown, no explanations outside JSON.\n\n"
        "RULES:\n"
        "1. ALL dimensions in SI meters (m), temperatures in Kelvin (K: C + 273.15), velocities in m/s, "
        "heat transfer coefficient h in W/(m^2*K), pressure in Pa.\n"
        "2. Allowed geometry.kind: " + ", ".join(SP.GEOM_KINDS) + ".\n"
        "   - pipe: {D, L} | bend (L-pipe/elbow): {D, R, angle, Lin, Lout} | coil: {D, Rc, pitch, turns, Lin, Lout}\n"
        "   - venturi: {D1, d, D2, L1, Lc, Lt, Ld, L2} | transition: {inShape, outShape, D1, W1, H1, D2, W2, H2, L, Lin, Lout}\n"
        "   - tee: {D, d, L, Lb, angle, pos} | manifold: {D, d, L, Lb, nb, endCap} | naca: {code, c, span, aoa, te}\n"
        "   - heatsink: {W, Lx, tb, nf, tf, hf, material, power} | channel: {L, W, H, twoD} | cylinder: {D, L} | box: {Lx, Ly, Lz} | sphere: {D}\n"
        "3. Concentric solid pipe/coating walls go in geometry.layers (ordered INNER to OUTER), e.g.:\n"
        "   [{\"name\": \"ss304\", \"thickness\": 0.002, \"material\": \"ss304\"}, {\"name\": \"copper\", \"thickness\": 0.0015, \"material\": \"copper\"}].\n"
        "   Whenever geometry.layers is non-empty, set physics.mode = \"cht\".\n"
        "4. Allowed fluids: water, air. Allowed solid materials: " + solids + ".\n"
        "5. Allowed physics.mode: incompressible, buoyant, compressible, cht. physics.turbulence: RAS or laminar.\n"
        "6. Boundary patch names & roles:\n"
        "   - Fluid patches: inlet (normalVelocityInlet {Un, T, I} | velocityInlet {U:[ux,uy,uz], T, I} | flowRateInlet {Q, T, I}), "
        "outlet (pressureOutlet {p, T}), wall (wall {thermal:'adiabatic'|'fixedT'|'heatFlux', T, q}), walls (slipWall).\n"
        "   - Outer solid surface of layered CHT geometry is named 'outer_wall' and end rings are 'ends': "
        "use solidConvection {h, Ta}, solidFixedT {T}, solidHeatFlux {q}, or solidAdiabatic.\n"
        "7. NEVER silently invent missing engineering parameters! Whenever the user omits a required value "
        "(such as pipe inner diameter, flow velocity/rate, bend radius, or ambient h), choose a reasonable "
        "default in the JSON AND record it in the 'assumptions' array with exact dotted 'key', 'label', 'unit', 'value', 'reason'.\n"
        "8. outputs subset of: T_out, pressure_drop, heat_balance, forces, yplus, report.\n\n"
        "EXAMPLE OUTPUT:\n"
        + json.dumps(ex, ensure_ascii=False)
    )


def generate_plan(prompt_text, cfg_override=None):
    """Call configured LLM to produce a validated `myfoam.plan.v1` dict, with 1 automatic validation-repair pass."""
    text = str(prompt_text or "").strip()
    if not text:
        raise AiLlmError("Prompt is empty.")
    cfg = load_config()
    if isinstance(cfg_override, dict):
        for k, v in cfg_override.items():
            if v not in (None, "", "__KEEP__"):
                cfg[k] = v
    base = _clean_base(cfg.get("baseUrl"))
    model = str(cfg.get("model") or "").strip()
    if not model:
        # Try picking first model if user didn't pick yet
        avail = list_models(cfg)
        if not avail:
            raise AiLlmError("No model selected and none reported by the server. Pick a model in AI settings.")
        model = avail[0]
    api_key = cfg.get("apiKey") or ""
    timeout = int(cfg.get("timeout") or 120)
    temp = float(cfg.get("temperature") if cfg.get("temperature") is not None else 0.1)

    messages = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": text},
    ]
    raw_content, usage = _chat_once(base, model, messages, api_key=api_key, timeout=timeout, temperature=temp, json_mode=True)
    repaired = False
    try:
        parsed = extract_json(raw_content)
        res = SP.validate_plan(parsed)
    except AiLlmError as e:
        res = {"ok": False, "errors": [str(e)], "warnings": [], "plan": None, "derived": {}}

    if not res["ok"]:
        # One self-correction pass feeding exact schema/physics errors back to the model
        fix_prompt = (
            "The JSON plan failed validation with these errors:\n- "
            + "\n- ".join(res["errors"])
            + "\nReturn ONLY the corrected valid JSON object matching myfoam.plan.v1."
        )
        messages.append({"role": "assistant", "content": raw_content})
        messages.append({"role": "user", "content": fix_prompt})
        raw_content2, usage2 = _chat_once(base, model, messages, api_key=api_key, timeout=timeout, temperature=0.0, json_mode=True)
        parsed2 = extract_json(raw_content2)
        res = SP.validate_plan(parsed2)
        repaired = True
        if usage2:
            usage = usage2
        if not res["ok"]:
            raise AiLlmError("Model produced an invalid plan after retry: " + "; ".join(res["errors"]))

    return {
        "plan": res["plan"],
        "warnings": res["warnings"],
        "derived": res["derived"],
        "model": model,
        "repaired": repaired,
        "usage": usage,
    }


def _encode_multipart(fields, file_field, filename, mime, data):
    """Build RFC 2046 multipart/form-data payload using pure stdlib."""
    boundary = "----myFoamBoundary" + uuid.uuid4().hex
    buf = bytearray()
    for k, v in fields:
        if v in (None, ""):
            continue
        buf.extend(f"--{boundary}\r\n".encode("ascii"))
        buf.extend(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
        buf.extend(f"{v}\r\n".encode("utf-8"))
    safe_fn = re.sub(r'["\r\n\\]', "_", str(filename or "dictation.webm"))
    safe_mime = re.sub(r'[\r\n]', "", str(mime or "audio/webm"))
    buf.extend(f"--{boundary}\r\n".encode("ascii"))
    buf.extend(f'Content-Disposition: form-data; name="{file_field}"; filename="{safe_fn}"\r\n'.encode("utf-8"))
    buf.extend(f"Content-Type: {safe_mime}\r\n\r\n".encode("ascii"))
    buf.extend(data)
    buf.extend(f"\r\n--{boundary}--\r\n".encode("ascii"))
    return f"multipart/form-data; boundary={boundary}", bytes(buf)


def transcribe_audio(audio_bytes, filename="dictation.webm", mime="audio/webm", language=None, cfg_override=None):
    """Transcribe recorded audio via a local Whisper / OpenAI-compatible `/v1/audio/transcriptions` server."""
    if not audio_bytes:
        raise AiLlmError("Recorded audio is empty.")
    cfg = load_config()
    if isinstance(cfg_override, dict):
        for k, v in cfg_override.items():
            if v not in (None, "", "__KEEP__"):
                cfg[k] = v
    base = _clean_base(cfg.get("sttUrl"))
    model = str(cfg.get("sttModel") or "whisper-1").strip()
    key = cfg.get("sttApiKey") or ""
    if key == "__KEEP__":
        key = load_config().get("sttApiKey") or ""
    if not key and base == _clean_base(cfg.get("baseUrl") or "http://127.0.0.1:1"):
        key = cfg.get("apiKey") or ""
    lang = str(language or cfg.get("sttLang") or "auto").strip().lower()
    if lang in ("auto", ""):
        lang = None
    timeout = min(180, int(cfg.get("timeout") or 120))

    # Support both OpenAI-compatible /v1/audio/transcriptions and native whisper.cpp /inference
    url = base if base.endswith("/inference") or base.endswith("/audio/transcriptions") else (base + "/audio/transcriptions")
    fields = [("model", model), ("response_format", "json")]
    if lang:
        fields.append(("language", lang))
    ctype, payload = _encode_multipart(fields, "file", filename, mime, audio_bytes)

    headers = {"Content-Type": ctype, "Accept": "application/json", "User-Agent": "myFoam-AI/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:  # noqa
            pass
        raise AiLlmError(f"STT HTTP {e.code} from {url}: {body or e.reason}")
    except urllib.error.URLError as e:
        raise AiLlmError(f"Could not connect to STT server {url}: {e.reason}")
    except TimeoutError:
        raise AiLlmError(f"STT request timed out after {timeout}s ({url})")

    text = raw
    try:
        j = json.loads(raw)
        if isinstance(j, dict):
            text = str(j.get("text") or "").strip()
    except ValueError:
        text = raw.strip()
    if not text:
        raise AiLlmError("Speech server returned empty text.")
    return {"text": text, "model": model, "mode": "whisper"}
