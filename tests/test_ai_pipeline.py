"""Unit and end-to-end native OpenFOAM integration tests for myFoam Simulation Dictation (Phase 1).

  py -3 tests/test_ai_pipeline.py --unit      # fast unit tests (spec, aliases, mock OpenAI/Ollama + repair)
  powershell -File tools/test-native.ps1 ... tests/test_ai_pipeline.py  # full real OpenFOAM 3-layer L-pipe CHT!
"""
from __future__ import annotations

import http.server
import json
import os
import pathlib
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

import aillm as AL  # noqa: E402
import aispec as SP  # noqa: E402


def run_unit():
    # 1. Sample plans all validate cleanly
    samples = SP.sample_plans()
    assert len(samples) >= 3
    for s in samples:
        vr = SP.validate_plan(s["plan"])
        assert vr["ok"], f"{s['id']} failed: {vr['errors']}"
    print("ok   all built-in sample plans valid")

    # 2. Alias normalization + Celsius -> Kelvin + mm scaling + bend R guard
    raw = {
        "caseName": "L Boru Test!",
        "physics": {"mode": "incompressible", "fluid": "su", "turbulence": "RAS", "endTime": 100},
        "geometry": {
            "kind": "bend", "units": "mm",
            "params": {"D": 20, "R": 12, "angle": 90, "Lin": 120, "Lout": 120},
            "layers": [
                {"name": "boru", "thickness": 2.0, "material": "SS-304"},
                {"name": "kaplama", "thickness": 1.5, "material": "bakır"},
            ],
        },
        "boundaries": {
            "inlet": {"role": "normalVelocityInlet", "Un": 0.5, "T": 20},
            "outlet": {"role": "pressureOutlet", "p": 0},
            "outer_wall": {"role": "solidConvection", "h": 15, "Ta": 65},
        },
        "assumptions": [{"key": "geometry.params.D", "label": "Inner diameter", "unit": "m", "value": 0.02}],
    }
    vr = SP.validate_plan(raw)
    assert vr["ok"], vr["errors"]
    p = vr["plan"]
    assert p["physics"]["mode"] == "cht", "layers must auto-promote mode to cht"
    assert p["physics"]["solver"] == "chtMultiRegionSimpleFoam"
    assert p["physics"]["fluid"] == "water"
    assert abs(p["geometry"]["params"]["D"] - 0.02) < 1e-9
    assert abs(p["geometry"]["params"]["Lin"] - 0.12) < 1e-9
    assert p["geometry"]["params"]["R"] > 0.0135, "bend R guard must lift self-intersecting R"
    assert [l["material"] for l in p["geometry"]["layers"]] == ["ss304", "copper"]
    assert abs(p["boundaries"]["inlet"]["T"] - 293.15) < 1e-6
    assert abs(p["boundaries"]["outer_wall"]["Ta"] - 338.15) < 1e-6
    print("ok   aliases, mm->m, C->K, auto-CHT, and bend-R guard")

    # 3. Override application
    p2 = SP.apply_overrides(p, {"geometry.params.D": 0.025, "boundaries.inlet.Un": 1.2})
    vr2 = SP.validate_plan(p2)
    assert vr2["ok"]
    assert abs(vr2["plan"]["geometry"]["params"]["D"] - 0.025) < 1e-9
    assert abs(vr2["plan"]["boundaries"]["inlet"]["Un"] - 1.2) < 1e-9
    assert abs(vr2["plan"]["assumptions"][0]["value"] - 0.025) < 1e-9
    print("ok   assumption overrides update plan + assumptions")

    # 4. Invalid plan rejected cleanly
    bad = SP.validate_plan({"geometry": {"kind": "spaceship"}, "physics": {}})
    assert not bad["ok"] and len(bad["errors"]) >= 1
    print("ok   invalid plan rejected:", bad["errors"][0])

    # 5. JSON extraction handles <think> blocks + markdown fences
    tricky = '<think>Let me think about {not json}...</think>\n```json\n{"schema": "myfoam.plan.v1", "caseName": "ok"}\n```'
    ex = AL.extract_json(tricky)
    assert ex["caseName"] == "ok"
    print("ok   extract_json strips <think> and code fences")

    # 6. Mock OpenAI-compatible HTTP server (Bionic / llama-server / Ollama /v1) + auto-repair test
    calls = {"chat": 0}
    good_plan = samples[0]["plan"]

    class MockHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            if self.path.endswith("/models"):
                body = json.dumps({"data": [{"id": "qwen2.5:14b"}, {"id": "gemma3:12b"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0"))
            raw_b = self.rfile.read(n)
            if self.path.endswith("/audio/transcriptions"):
                calls["stt"] = calls.get("stt", 0) + 1
                assert b'name="file"' in raw_b and b'name="model"' in raw_b
                assert b"FAKE_AUDIO_BYTES" in raw_b
                assert self.headers.get("Authorization") == "Bearer test-stt-key"
                body = json.dumps({"text": "2 mm SS304 L boru 1.5 mm bakır kaplama"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
            calls["chat"] += 1
            if calls["chat"] == 1:
                # First reply intentionally has an invalid geometry kind to test 1-shot auto-repair!
                bad_reply = {"geometry": {"kind": "bad_shape"}, "physics": {"mode": "cht"}}
                txt = "<think>planning...</think>" + json.dumps(bad_reply)
            else:
                txt = json.dumps(good_plan)
            body = json.dumps({"choices": [{"message": {"content": txt}}], "usage": {"total_tokens": 200}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.HTTPServer(("127.0.0.1", 0), MockHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        base = f"http://127.0.0.1:{port}/v1"
        models = AL.list_models({"baseUrl": base})
        assert models == ["gemma3:12b", "qwen2.5:14b"], models
        res = AL.generate_plan("2 mm SS304 L boru, 1.5 mm bakır kaplama", {"baseUrl": base, "model": "qwen2.5:14b"})
        assert res["repaired"] is True and calls["chat"] == 2
        assert res["plan"]["physics"]["solver"] == "chtMultiRegionSimpleFoam"
        print("ok   mock OpenAI/Bionic list_models + 1-shot auto-repair generate_plan")

        # 7. Mock Whisper /v1/audio/transcriptions STT test
        stt = AL.transcribe_audio(
            b"FAKE_AUDIO_BYTES",
            filename="clip.webm",
            mime="audio/webm",
            language="tr",
            cfg_override={"sttUrl": base, "sttModel": "whisper-1", "sttApiKey": "test-stt-key"},
        )
        assert calls.get("stt") == 1 and "SS304" in stt["text"]
        print("ok   mock Whisper /v1/audio/transcriptions multipart STT")

        # 8. Phase 2 GRPO reward verifier + hybrid paraphrase numeric guard + benchmark + Colab notebook AST check
        sys.path.insert(0, str(ROOT / "tools" / "ai_train"))
        import ast
        import eval_benchmark as EB
        import paraphrase_hybrid as PH
        import reward as RW

        exp0 = SP.validate_plan(good_plan)["plan"]
        assert RW.score_response(json.dumps(exp0), exp0)["total_reward"] == 1.0
        assert RW.score_response("not json", exp0)["total_reward"] == -1.0
        assert RW.trl_combined_reward([[{"role": "assistant", "content": json.dumps(exp0)}]], expected=[exp0]) == [1.0]
        assert PH.numbers_preserved("2 mm SS304, 1.5 mm copper, 65 C", "65 C ambient with 1.5 mm copper over 2 mm SS304")
        assert not PH.numbers_preserved("2 mm SS304, 1.5 mm copper, 65 C", "65 C ambient with 2.5 mm copper over 2 mm SS304")

        ev = EB.evaluate_endpoint(base, "qwen2.5:14b", limit=2, allow_repair=False, check_cad=False)
        assert ev["summary"]["n"] == 2 and ev["summary"]["final_valid_pct"] == 100.0

        nb = json.loads((ROOT / "tools" / "ai_train" / "train_myfoam_qwen3_8b_colab.ipynb").read_text(encoding="utf-8"))
        assert nb["nbformat"] == 4 and len(nb["cells"]) >= 8
        for ci, cell in enumerate(nb["cells"]):
            if cell["cell_type"] == "code":
                lines = [l if not l.lstrip().startswith(("!", "%")) else "pass" for l in "".join(cell["source"]).splitlines()]
                ast.parse("\n".join(lines))
        print("ok   Phase 2 reward verifier, paraphrase guard, eval benchmark, and Colab notebook AST")
    finally:
        srv.shutdown()

    print("ALL AI UNIT TESTS PASSED")


def _req(base, method, path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"X-myFoam": "1"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode("utf-8"))


def _wait_job(base, jid, timeout=300):
    t0 = time.time()
    while time.time() - t0 < timeout:
        jobs = _req(base, "GET", "/api/jobs")["jobs"]
        j = next((x for x in jobs if x["id"] == jid), None)
        if j and j["status"] not in ("queued", "running"):
            return j
        time.sleep(0.6)
    raise TimeoutError(f"Job {jid} timed out")


def run_native_e2e(base):
    """End-to-end real OpenFOAM test: 3-layer SS304 + Copper L-pipe CHT from plan -> CAD -> mesh -> solve -> report."""
    # Start from the exact user L-pipe sample, tuned to 40 iterations for fast CI verification
    plan = SP.sample_plans()[0]["plan"]
    plan["caseName"] = "ai_e2e_lpipe"
    plan["physics"]["endTime"] = 40
    plan["mesh"]["quality"] = "fast"

    # 1. Prepare case
    prep = _req(base, "POST", "/api/ai/prepare", {"plan": plan})
    case = prep["case"]
    assert prep["needsCad"] is True
    print("ok   ai/prepare:", case)

    # 2. Build multi-region CAD via web/js/ai_cad.js in Node and export via /api/cad/export_regions
    pkg_json = ROOT / "web" / "package.json"
    created_pkg = not pkg_json.exists()
    try:
        if created_pkg:
            pkg_json.write_text('{"type":"module"}\n', encoding="utf-8")
        node_code = (
            "import { buildCadFromPlan } from './web/js/ai_cad.js';"
            f"const out = buildCadFromPlan({json.dumps(prep['plan'])});"
            "process.stdout.write(JSON.stringify(out));"
        )
        r = subprocess.run(["node", "--input-type=module", "-e", node_code], cwd=str(ROOT), capture_output=True, text=True, check=True)
        built = json.loads(r.stdout)
    finally:
        if created_pkg and pkg_json.exists():
            pkg_json.unlink()

    _req(base, "POST", "/api/cad/save", {"case": case, "name": built["modelName"], "model": built["model"]})
    exp = _req(base, "POST", "/api/cad/export_regions", {"case": case, **built["exportPayload"]})
    assert exp["ok"]
    print(f"ok   CAD multi-region export: {len(built['stats']['regions'])} regions, {len(built['stats']['interfaces'])} interfaces")

    # 3. Setup mesh + run meshing & region splitting
    ms = _req(base, "POST", "/api/ai/setup_mesh", {"case": case, "plan": prep["plan"]})
    assert ms["mode"] == "cht"
    print("ok   ai/setup_mesh:", ms["sizing"]["cells"], "L=", ms["sizing"]["level"])
    mjob = _req(base, "POST", "/api/run", {"case": case, "steps": ms["steps"], "title": "ai e2e mesh"})
    mres = _wait_job(base, mjob["id"], timeout=360)
    assert mres["status"] == "done", f"Mesh failed: {mres}"
    print("ok   mesh + splitMeshRegions + chtFields + chtCheck done")

    # 4. Apply boundary conditions + preflight
    bc = _req(base, "POST", "/api/ai/apply_bcs", {"case": case, "plan": prep["plan"]})
    assert bc["ok"]
    errs = [i for i in bc["issues"] if i["severity"] == "error"]
    assert not errs, f"Preflight errors: {errs}"
    print("ok   ai/apply_bcs:", bc["applied"])

    # 5. Solve chtMultiRegionSimpleFoam
    sjob = _req(base, "POST", "/api/run", {"case": case, "steps": bc["runSteps"], "title": "ai e2e solve"})
    sres = _wait_job(base, sjob["id"], timeout=360)
    assert sres["status"] == "done", f"Solver failed: {sres}"
    print("ok   chtMultiRegionSimpleFoam solved")

    # 6. Summarize results & verify T_out, delta-p, heat balance, and HTML + DOCX reports
    sum_res = _req(base, "POST", "/api/ai/summarize", {"case": case, "plan": prep["plan"], "lang": "en", "report": True})
    mx = sum_res["metrics"]
    print("ok   summary metrics:", json.dumps(mx, indent=2))
    assert mx.get("T_in_C") is not None and mx.get("T_out_C") is not None
    assert mx["T_out_C"] >= mx["T_in_C"], f"Expected water warming (65C ambient): T_in={mx['T_in_C']}, T_out={mx['T_out_C']}"
    assert mx.get("dp_static_Pa") is not None and mx["dp_static_Pa"] > 0, f"Expected positive pressure drop: {mx.get('dp_static_Pa')}"
    assert len(sum_res.get("reports") or []) == 2, f"Expected HTML+DOCX reports: {sum_res.get('reports')}"
    for rf in sum_res["reports"]:
        rp = os.path.join(case, rf["path"])
        assert os.path.isfile(rp) and os.path.getsize(rp) > 500, f"Missing report file: {rp}"
    print("ALL END-TO-END NATIVE L-PIPE CHT TESTS PASSED!")


if __name__ == "__main__":
    if "--unit" in sys.argv:
        run_unit()
    else:
        run_unit()
        port = int(os.environ.get("MYFOAM_TEST_PORT") or 8848)
        base = f"http://127.0.0.1:{port}"
        srv = subprocess.Popen([sys.executable, str(ROOT / "server" / "app.py"), "--port", str(port)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            # Wait for server ready
            for _ in range(60):
                try:
                    _req(base, "GET", "/api/env")
                    break
                except Exception:
                    time.sleep(0.25)
            run_native_e2e(base)
        finally:
            srv.terminate()
            try:
                srv.wait(timeout=5)
            except Exception:
                srv.kill()
