// myFoam — Simulation Dictation (Phase 1): natural language -> validated JSON plan -> confirm assumptions
// -> deterministic CAD build + mesh + BCs + solver run + engineering summary & HTML/DOCX report.
import { api } from './api.js';
import { S, openCase, refreshSummary, refreshMesh, runSteps, waitJob } from './store.js';
import { h, btn, icon, toast, modal, clear, input, select, fmt, badge } from './ui.js';
import { navigate } from './actions.js';
import { getLang, locale, t } from './i18n.js';
import { buildCadFromPlan } from './ai_cad.js';

/** Top bar button to open the Simulation Dictation modal. */
export function dictateButton() {
  return h('button.btn.sm.ghost.ai-btn', {
    type: 'button',
    title: 'Simülasyon diktesi (Ctrl+K): metinden CAD, mesh, çözüm ve rapor',
    onclick: () => openDictateModal(),
  }, icon('terminal', 14), h('span', 'Dikte'));
}

export async function openDictateModal() {
  let cfgData;
  try {
    cfgData = await api.get('ai/config');
  } catch (e) {
    toast(`AI modülü yüklenemedi: ${e.message}`, 'error');
    return;
  }
  const cfg = { ...(cfgData.config || {}) };
  const presets = cfg.presets || [];
  const sttPresets = cfg.sttPresets || [];
  const samples = cfgData.samples || [];

  const st = {
    cfgOpen: !cfg.model,
    models: cfg.model ? [cfg.model] : [],
    prompt: '',
    jsonOpen: false,
    plan: null,
    warnings: [],
    derived: {},
    overrides: {},
    busy: false,
    activeJobId: null,
    steps: [],
    result: null,
    casePath: null,
    recording: false,
    transcribing: false,
    recSec: 0,
    recTimer: null,
    interim: '',
    mediaRec: null,
    mediaStream: null,
    speechRec: null,
    chunks: [],
  };

  const root = h('div.ai-modal');
  const connBar = h('div.ai-conn');
  const cfgBox = h('div.ai-cfg');
  const promptBox = h('div.ai-stage');
  const planBox = h('div.ai-stage');
  const execBox = h('div.ai-stage');
  root.append(connBar, cfgBox, promptBox, planBox, execBox);

  const stopVoice = (cancel = false) => {
    if (st.recTimer) { clearInterval(st.recTimer); st.recTimer = null; }
    if (st.speechRec) {
      const sr = st.speechRec;
      st.speechRec = null;
      try { if (cancel) sr.abort(); else sr.stop(); } catch { /* ignore */ }
    }
    if (st.mediaRec) {
      const mr = st.mediaRec;
      st.mediaRec = null;
      if (cancel) mr.onstop = null;
      try { if (mr.state !== 'inactive') mr.stop(); } catch { /* ignore */ }
    }
    if (st.mediaStream && cancel) {
      for (const tr of st.mediaStream.getTracks()) tr.stop();
      st.mediaStream = null;
    }
    st.recording = false;
    st.interim = '';
    if (!cancel) renderPrompt();
  };

  const m = modal({ title: 'Simülasyon Diktesi', body: root, wide: true, onClose: () => stopVoice(true) });

  // ---- Connection summary bar & collapsible LLM settings (Bionic / Ollama / LM Studio / llama-server)
  function renderConn() {
    clear(connBar);
    const label = cfg.model
      ? `${(cfg.baseUrl || '').replace(/^https?:\/\//, '')} · ${cfg.model}`
      : 'Yerel veya uzak model yapılandırılmadı';
    connBar.append(
      h('span.ai-conn-dot', { class: cfg.model ? 'on' : '' }),
      h('span.ai-conn-label.mono', label),
      h('span.grow'),
      btn(st.cfgOpen ? 'Ayarları gizle' : 'Model bağlantısı', () => { st.cfgOpen = !st.cfgOpen; renderConn(); renderCfg(); }, { small: true, ghost: true, icon: 'gear' }),
    );
  }

  function renderCfg() {
    clear(cfgBox);
    cfgBox.hidden = !st.cfgOpen;
    if (!st.cfgOpen) return;

    const urlIn = input(cfg.baseUrl || '', (v) => { cfg.baseUrl = v.trim(); }, { placeholder: 'http://127.0.0.1:7903/v1', cls: 'mono' });
    const keyIn = h('input.inp.mono', {
      type: 'password',
      value: cfg.hasApiKey ? '__KEEP__' : '',
      placeholder: cfg.hasApiKey ? 'Kayıtlı (değiştirmek için yazın)' : 'İsteğe bağlı Bearer API anahtarı',
    });
    keyIn.addEventListener('change', () => { cfg.apiKey = keyIn.value; });

    const modelWrap = h('span.hstack.grow');
    const drawModelCtl = () => {
      clear(modelWrap);
      if (st.models.length) {
        const opts = st.models.map((x) => [x, x]);
        if (cfg.model && !st.models.includes(cfg.model)) opts.unshift([cfg.model, cfg.model]);
        modelWrap.append(select(opts, cfg.model || st.models[0], (v) => { cfg.model = v; renderConn(); }, { cls: 'mono' }));
        if (!cfg.model) cfg.model = st.models[0];
      } else {
        modelWrap.append(input(cfg.model || '', (v) => { cfg.model = v.trim(); renderConn(); }, { placeholder: 'ör. qwen2.5:14b, gemma3:12b', cls: 'mono' }));
      }
    };
    drawModelCtl();

    const presetSel = select(
      presets.map((p) => [p.id, p.label]),
      cfg.preset || 'bionic',
      (id) => {
        cfg.preset = id;
        const p = presets.find((x) => x.id === id);
        if (p) { cfg.baseUrl = p.baseUrl; urlIn.value = p.baseUrl; }
      },
    );

    const fetchModels = async () => {
      cfg.baseUrl = urlIn.value.trim();
      const body = { baseUrl: cfg.baseUrl, apiKey: keyIn.value || (cfg.hasApiKey ? '__KEEP__' : '') };
      const r = await api.post('ai/models', body);
      st.models = r.models || [];
      if (!st.models.length) {
        toast('Sunucu model listesi döndürmedi; model adını elle yazabilirsiniz.', 'warn');
      } else {
        if (!cfg.model || !st.models.includes(cfg.model)) cfg.model = st.models[0];
        toast(`${st.models.length} model bulundu`, 'ok');
      }
      drawModelCtl();
      renderConn();
    };

    const sttModeSel = select(
      [['browser', 'Tarayıcı mikrofonu (Web Speech)'], ['whisper', 'Yerel Whisper / OpenAI STT']],
      cfg.sttMode || 'browser',
      (v) => { cfg.sttMode = v; renderCfg(); },
    );
    const sttLangSel = select(
      [['auto', 'Otomatik (TR / EN)'], ['tr', 'Türkçe (tr)'], ['en', 'İngilizce (en)']],
      cfg.sttLang || 'auto',
      (v) => { cfg.sttLang = v; },
    );
    const sttUrlIn = input(cfg.sttUrl || 'http://127.0.0.1:8081/v1', (v) => { cfg.sttUrl = v.trim(); }, { placeholder: 'http://127.0.0.1:8081/v1', cls: 'mono' });
    const sttModelIn = input(cfg.sttModel || 'whisper-1', (v) => { cfg.sttModel = v.trim(); }, { placeholder: 'whisper-1 / large-v3', cls: 'mono' });
    const sttKeyIn = h('input.inp.mono', {
      type: 'password',
      value: cfg.hasSttApiKey ? '__KEEP__' : '',
      placeholder: cfg.hasSttApiKey ? 'Kayıtlı (değiştirmek için yazın)' : 'İsteğe bağlı STT API anahtarı',
    });
    const sttPresetSel = select(
      sttPresets.map((p) => [p.id, p.label]),
      cfg.sttPreset || 'whisper_cpp',
      (id) => {
        cfg.sttPreset = id;
        const p = sttPresets.find((x) => x.id === id);
        if (p) {
          cfg.sttUrl = p.sttUrl; sttUrlIn.value = p.sttUrl;
          cfg.sttModel = p.sttModel; sttModelIn.value = p.sttModel;
        }
      },
    );

    const saveCfg = async () => {
      cfg.baseUrl = urlIn.value.trim();
      const payload = {
        preset: cfg.preset,
        baseUrl: cfg.baseUrl,
        model: cfg.model,
        apiKey: keyIn.value === '' && cfg.hasApiKey ? '' : (keyIn.value || '__KEEP__'),
        timeout: cfg.timeout || 120,
        sttMode: cfg.sttMode || 'browser',
        sttPreset: cfg.sttPreset || 'whisper_cpp',
        sttUrl: sttUrlIn.value.trim(),
        sttModel: sttModelIn.value.trim(),
        sttApiKey: sttKeyIn.value === '' && cfg.hasSttApiKey ? '' : (sttKeyIn.value || '__KEEP__'),
        sttLang: cfg.sttLang || 'auto',
      };
      const r = await api.post('ai/config', payload);
      Object.assign(cfg, r.config || {});
      st.cfgOpen = false;
      renderConn();
      renderCfg();
      toast('Model bağlantısı kaydedildi', 'ok');
    };

    cfgBox.append(
      h('div.form',
        h('label.row', h('span.row-label', 'Sunucu önayarı'), h('span.row-ctl', presetSel)),
        h('label.row', h('span.row-label', 'OpenAI / Ollama URL'), h('span.row-ctl', urlIn)),
        h('label.row', h('span.row-label', 'API anahtarı'), h('span.row-ctl', keyIn)),
        h('label.row', h('span.row-label', 'Model'), h('span.row-ctl', modelWrap, btn('Modelleri getir', fetchModels, { small: true, icon: 'refresh' }))),
        h('div.ai-cfg-sep'),
        h('label.row', h('span.row-label', 'Sesli dikte (STT)'), h('span.row-ctl', sttModeSel, sttLangSel)),
        cfg.sttMode === 'whisper' ? h('label.row', h('span.row-label', 'Whisper önayarı'), h('span.row-ctl', sttPresetSel)) : null,
        cfg.sttMode === 'whisper' ? h('label.row', h('span.row-label', 'Whisper URL'), h('span.row-ctl', sttUrlIn)) : null,
        cfg.sttMode === 'whisper' ? h('label.row', h('span.row-label', 'Whisper modeli'), h('span.row-ctl', sttModelIn)) : null,
        cfg.sttMode === 'whisper' ? h('label.row', h('span.row-label', 'STT API anahtarı'), h('span.row-ctl', sttKeyIn)) : null,
      ),
      h('div.hstack', { style: { marginTop: '8px', justifyContent: 'space-between' } },
        h('span.faint', 'Bionic, Ollama, LM Studio, llama-server (GGUF) ve yerel Whisper ile çalışır.'),
        btn('Bağlantıyı kaydet', saveCfg, { small: true, primary: true })),
    );
  }

  // ---- Prompt input + sample loader + raw JSON editor
  function renderPrompt() {
    clear(promptBox);
    const ta = h('textarea.inp.ai-prompt', {
      rows: 4,
      value: st.prompt,
      placeholder: t('Örnek: Et kalınlığı 2 mm olan bir L borunun uzunlukları 12 cm. Boru malzemesi SS304, dışını saran 1.5 mm kaplama bakır. İçinden oda sıcaklığında su akıyor, dış ortam 65 derece. Çıkış sıcaklığını ve basınç düşüşünü hesapla.'),
    });
    ta.addEventListener('input', () => { st.prompt = ta.value; });

    const sampleOpts = [['', 'Hazır örnek yükle…'], ...samples.map((s) => [s.id, s.title])];
    const sampleSel = select(sampleOpts, '', async (id) => {
      const s = samples.find((x) => x.id === id);
      if (!s) return;
      st.prompt = s.prompt;
      ta.value = s.prompt;
      // Validate built-in sample plan immediately so the user can also test offline without an LLM
      const vr = await api.post('ai/validate', { plan: s.plan });
      if (vr.ok) {
        st.plan = vr.plan;
        st.warnings = vr.warnings || [];
        st.derived = vr.derived || {};
        st.overrides = {};
        st.result = null;
        st.cfgOpen = false;
        renderConn();
        renderCfg();
        renderPlan();
        renderExec();
      }
      sampleSel.value = '';
    }, { cls: 'sm' });

    const genPlan = async () => {
      if (!ta.value.trim()) { toast('Önce simülasyon tanımını yazın.', 'warn'); return; }
      const r = await api.post('ai/plan', { prompt: ta.value.trim() });
      st.plan = r.plan;
      st.warnings = r.warnings || [];
      st.derived = r.derived || {};
      st.overrides = {};
      st.result = null;
      st.cfgOpen = false;
      renderConn();
      renderCfg();
      toast(r.repaired ? `Plan üretildi (${r.model}, otomatik düzeltildi)` : `Plan üretildi (${r.model})`, 'ok');
      renderPlan();
      renderExec();
    };

    const appendTranscript = (txt) => {
      const clean = String(txt || '').trim();
      if (!clean) return;
      st.prompt = st.prompt.trim() ? `${st.prompt.trim()} ${clean}` : clean;
      ta.value = st.prompt;
    };

    const toggleVoice = async () => {
      if (st.recording) {
        stopVoice(false);
        return;
      }
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      const useWhisper = cfg.sttMode === 'whisper' || !SR;

      if (!useWhisper && SR) {
        const sr = new SR();
        const prefLang = cfg.sttLang && cfg.sttLang !== 'auto' ? cfg.sttLang : getLang();
        sr.lang = prefLang === 'tr' ? 'tr-TR' : prefLang === 'de' ? 'de-DE' : prefLang === 'es' ? 'es-ES' : prefLang === 'zh' ? 'zh-CN' : 'en-US';
        sr.continuous = true;
        sr.interimResults = true;
        st.speechRec = sr;
        st.recording = true;
        st.recSec = 0;
        st.interim = '';
        st.recTimer = setInterval(() => { st.recSec += 1; renderPrompt(); }, 1000);
        sr.onresult = (ev) => {
          let interim = '';
          for (let i = ev.resultIndex; i < ev.results.length; i++) {
            const tr = ev.results[i][0].transcript;
            if (ev.results[i].isFinal) appendTranscript(tr);
            else interim += tr;
          }
          st.interim = interim;
          const vEl = promptBox.querySelector('.ai-voice-status');
          if (vEl) vEl.textContent = interim || `${t('Dinleniyor')}…`;
        };
        sr.onerror = (ev) => {
          toast(`Mikrofon hatası: ${ev.error || 'unknown'}`, 'error');
          stopVoice(true);
          renderPrompt();
        };
        sr.onend = () => {
          if (st.recording) stopVoice(false);
        };
        try {
          sr.start();
          renderPrompt();
        } catch (e) {
          toast(`Ses tanıma başlatılamadı: ${e.message}`, 'error');
          stopVoice(true);
        }
        return;
      }

      // Local Whisper / OpenAI-compatible STT via MediaRecorder
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        toast('Bu tarayıcıda mikrofon erişimi desteklenmiyor.', 'error');
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        st.mediaStream = stream;
        const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus'
          : (MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '');
        const mr = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
        st.mediaRec = mr;
        st.chunks = [];
        st.recording = true;
        st.recSec = 0;
        st.recTimer = setInterval(() => { st.recSec += 1; renderPrompt(); }, 1000);
        mr.ondataavailable = (ev) => { if (ev.data && ev.data.size > 0) st.chunks.push(ev.data); };
        mr.onstop = async () => {
          if (st.mediaStream) {
            for (const tr of st.mediaStream.getTracks()) tr.stop();
            st.mediaStream = null;
          }
          const blob = new Blob(st.chunks, { type: mr.mimeType || 'audio/webm' });
          st.chunks = [];
          if (!blob.size) return;
          st.transcribing = true;
          renderPrompt();
          try {
            const b64 = await new Promise((resolve, reject) => {
              const rd = new FileReader();
              rd.onload = () => resolve(String(rd.result || ''));
              rd.onerror = reject;
              rd.readAsDataURL(blob);
            });
            const ext = (mr.mimeType || '').includes('mp4') ? 'm4a' : (mr.mimeType || '').includes('ogg') ? 'ogg' : 'webm';
            const res = await api.post('ai/transcribe', {
              audio: b64,
              mime: mr.mimeType || 'audio/webm',
              filename: `dictation.${ext}`,
              lang: cfg.sttLang || 'auto',
            });
            appendTranscript(res.text);
            toast('Ses metne çevrildi', 'ok');
          } catch (e) {
            toast(`Whisper çeviri hatası: ${e.message}`, 'error', 8000);
          } finally {
            st.transcribing = false;
            renderPrompt();
          }
        };
        mr.start();
        renderPrompt();
      } catch (e) {
        toast(`Mikrofon açılamadı: ${e.message}`, 'error');
        stopVoice(true);
      }
    };

    const fmtSec = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
    const micBtn = btn(
      st.recording ? `${t('Durdur')} (${fmtSec(st.recSec)})` : (st.transcribing ? t('Çevriliyor…') : t('Sesle dikte')),
      toggleVoice,
      {
        small: true,
        icon: st.recording ? 'stop' : 'mic',
        cls: st.recording ? 'ai-mic-active' : '',
        disabled: st.busy || st.transcribing,
      },
    );

    promptBox.append(
      h('div.ai-sec-head',
        h('span.ai-eyebrow', '1 · SİMÜLASYON TANIMI'),
        h('span.grow'),
        sampleSel,
        btn(st.jsonOpen ? 'JSON gizle' : 'JSON düzenle', () => { st.jsonOpen = !st.jsonOpen; renderPlan(); }, { small: true, ghost: true, icon: 'code' })),
      ta,
      h('div.hstack', { style: { marginTop: '8px', gap: '8px' } },
        micBtn,
        st.recording || st.transcribing
          ? h('span.ai-voice-status.faint', st.transcribing ? t('Whisper ile metne çevriliyor…') : (st.interim || `${t('Dinleniyor')}…`))
          : null,
        h('span.grow'),
        btn('Plan oluştur', genPlan, { primary: !st.plan, small: true, icon: 'arrow', disabled: st.recording || st.transcribing })),
    );
  }

  // ---- Plan review, assumptions confirmation, and editable mesh quality / iterations
  function renderPlan() {
    clear(planBox);
    if (!st.plan && !st.jsonOpen) return;

    if (st.jsonOpen) {
      const jta = h('textarea.inp.mono', { rows: 12, value: st.plan ? JSON.stringify(st.plan, null, 2) : '' });
      planBox.append(
        h('div.ai-sec-head', h('span.ai-eyebrow', 'HAM JSON PLAN (myfoam.plan.v1)')),
        jta,
        h('div.btn-row.end', btn('JSON doğrula ve uygula', async () => {
          let parsed;
          try { parsed = JSON.parse(jta.value); } catch (e) { toast(`JSON hatası: ${e.message}`, 'error'); return; }
          const vr = await api.post('ai/validate', { plan: parsed });
          if (!vr.ok) { toast((vr.errors || []).join('; '), 'error', 9000); return; }
          st.plan = vr.plan;
          st.warnings = vr.warnings || [];
          st.derived = vr.derived || {};
          st.overrides = {};
          st.jsonOpen = false;
          renderPlan();
          toast('Plan doğrulandı', 'ok');
        }, { small: true })),
      );
      if (!st.plan) return;
    }

    const p = st.plan;
    const g = p.geometry;
    const ph = p.physics;
    const layers = g.layers || [];
    const layerTxt = layers.length
      ? `${ph.fluid} (${t('akışkan')}) + ` + layers.map((l) => `${l.name} (${fmt(l.thickness * 1000, 3)} mm, ${l.material})`).join(' + ')
      : `${ph.fluid} (${t('tek bölge')})`;
    const bcTxt = Object.entries(p.boundaries || {}).map(([k, v]) => {
      const extras = Object.entries(v).filter(([kk]) => kk !== 'role').map(([kk, vv]) => `${kk}=${Array.isArray(vv) ? `(${vv.join(' ')})` : vv}`).join(', ');
      return `${k}: ${v.role}${extras ? ` (${extras})` : ''}`;
    }).join(' · ');

    const qualSel = select([['fast', 'Hızlı (kaba)'], ['standard', 'Standart'], ['fine', 'İnce']], p.mesh.quality || 'fast', (v) => {
      p.mesh.quality = v;
    }, { cls: 'sm' });
    const iterIn = input(String(ph.endTime || 150), (v) => {
      const n = Number(v);
      if (n > 0) ph.endTime = n;
    }, { type: 'number', cls: 'num sm' });
    iterIn.style.width = '88px';

    const kv = h('div.kv',
      h('span', 'Vaka / Çözücü'), h('span', `${p.caseName} · ${ph.solver} (${ph.turbulence}${ph.turbModel ? ' / ' + ph.turbModel : ''})`),
      h('span', 'Geometri'), h('span', `${g.kind} · ${JSON.stringify(g.params)}`),
      h('span', 'Bölgeler / Malzeme'), h('span', layerTxt),
      h('span', 'Sınır koşulları'), h('span', bcTxt || '—'),
      st.derived && st.derived.Re ? h('span', 'Tahmini Re') : null,
      st.derived && st.derived.Re ? h('span', `Re ≈ ${Math.round(st.derived.Re).toLocaleString(locale())} (D=${fmt(st.derived.D, 3)} m, U=${fmt(st.derived.U, 3)} m/s)`) : null,
    );

    planBox.append(
      h('div.ai-sec-head', h('span.ai-eyebrow', '2 · PLAN VE VARSAYIMLAR'), badge(ph.mode.toUpperCase(), 'info')),
      p.summary ? h('p.ai-summary', p.summary) : null,
      kv,
    );

    // Editable assumptions box (missing parameters explicitly confirmed by user)
    if (p.assumptions && p.assumptions.length) {
      const aForm = h('div.ai-assump-list');
      for (const a of p.assumptions) {
        const valIn = input(String(st.overrides[a.key] ?? a.value ?? ''), async (v) => {
          st.overrides[a.key] = v;
          const vr = await api.post('ai/validate', { plan: st.plan, overrides: st.overrides });
          if (vr.ok) {
            st.plan = vr.plan;
            st.warnings = vr.warnings || [];
            st.derived = vr.derived || {};
            st.overrides = {};
            renderPlan();
          } else {
            toast((vr.errors || []).join('; '), 'error', 7000);
          }
        }, { cls: 'num sm' });
        valIn.style.width = '104px';
        aForm.append(h('div.ai-assump-row',
          h('div.ai-assump-meta',
            h('b', a.label),
            a.reason ? h('span.faint', a.reason) : null),
          h('div.hstack', valIn, a.unit ? h('span.unit', a.unit) : null)));
      }
      planBox.append(h('div.warn-box.ai-assump',
        h('div.ai-assump-title', 'Metinde belirtilmeyen parametreler (onaylayın veya değiştirin)'),
        aForm));
    }

    for (const w of st.warnings) planBox.append(h('div.warn-box', w));

    planBox.append(
      h('div.hstack', { style: { marginTop: '10px', flexWrap: 'wrap', gap: '12px' } },
        h('label.hstack', h('span.muted', 'Mesh kalitesi:'), qualSel),
        h('label.hstack', h('span.muted', ph.steady ? 'İterasyon:' : 'Bitiş süresi [s]:'), iterIn),
        h('span.grow'),
        btn('Yalnızca kur ve meshle', () => executePlan({ runSolver: false }), { small: true, disabled: st.busy }),
        btn('Kur, meshle, çöz ve raporla', () => executePlan({ runSolver: true }), { primary: true, small: true, icon: 'play', disabled: st.busy })),
    );
  }

  // ---- Pipeline execution & live step status + final results summary
  function setStep(idx, status, detail = '') {
    if (st.steps[idx]) {
      st.steps[idx].status = status;
      if (detail !== undefined) st.steps[idx].detail = detail;
      renderExec();
    }
  }

  async function executePlan({ runSolver }) {
    if (!st.plan || st.busy) return;
    st.busy = true;
    st.result = null;
    st.activeJobId = null;
    st.steps = [
      { label: 'Vaka ve CAD geometrisi', status: 'pending', detail: '' },
      { label: 'Mesh ve bölgelere ayırma', status: 'pending', detail: '' },
      { label: 'Sınır koşulları ve ön kontrol', status: 'pending', detail: '' },
      ...(runSolver ? [
        { label: `Çözücü (${st.plan.physics.solver})`, status: 'pending', detail: '' },
        { label: 'Sonuç özeti ve rapor', status: 'pending', detail: '' },
      ] : []),
    ];
    renderPlan();
    renderExec();

    try {
      // 1. Prepare case + build & export CAD geometry
      setStep(0, 'running', 'Vaka oluşturuluyor…');
      const prep = await api.post('ai/prepare', { plan: st.plan, overrides: st.overrides });
      const casePath = prep.case;
      st.casePath = casePath;
      st.plan = prep.plan;
      await openCase(casePath);

      if (prep.needsCad) {
        setStep(0, 'running', '3B CAD modeli ve STL üretiliyor…');
        const built = buildCadFromPlan(st.plan);
        await api.post('cad/save', { case: casePath, name: built.modelName, model: built.model });
        if (built.kind === 'regions') {
          await api.post('cad/export_regions', { case: casePath, ...built.exportPayload });
          setStep(0, 'done', `${built.stats.regions.length} bölge, ${built.stats.interfaces.length} arayüz (${built.stats.nTriangles.toLocaleString()} üçgen)`);
        } else {
          await api.post('cad/export', { case: casePath, ...built.exportPayload });
          setStep(0, 'done', `${built.stats.nTriangles.toLocaleString()} üçgen${built.stats.twoD ? ' (2B)' : ''}`);
        }
      } else {
        setStep(0, 'done', 'Doğrudan blockMesh kanalı');
      }

      // 2. Setup mesh dicts + run meshing & splitting job
      setStep(1, 'running', 'Mesh sözlükleri yazılıyor…');
      const ms = await api.post('ai/setup_mesh', { case: casePath, plan: st.plan });
      const sz = ms.sizing || {};
      const meshHint = sz.cells ? `arka plan ${sz.cells.join('×')}${sz.level != null ? `, L=${sz.level}` : ''}` : ms.mode;
      setStep(1, 'running', `Çalışıyor (${meshHint})…`);
      const mJob = await runSteps(ms.steps, `AI mesh: ${st.plan.caseName}`);
      st.activeJobId = mJob.id;
      const mRes = await waitJob(mJob.id);
      st.activeJobId = null;
      if (mRes.status !== 'done') {
        setStep(1, 'failed', `Mesh işi başarısız (${mRes.status}) — konsolu ve Teşhis panelini inceleyin.`);
        throw new Error(`Mesh job ended with status: ${mRes.status}`);
      }
      await refreshSummary();
      await refreshMesh();
      setStep(1, 'done', `Tamamlandı (${meshHint})`);

      // 3. Apply BCs & preflight validation
      setStep(2, 'running', 'Sınır koşulları yazılıyor…');
      const bc = await api.post('ai/apply_bcs', { case: casePath, plan: st.plan });
      const nErr = (bc.issues || []).filter((i) => i.severity === 'error').length;
      const nWarn = (bc.issues || []).filter((i) => i.severity === 'warning').length;
      setStep(2, nErr ? 'warn' : 'done', `${Object.keys(bc.applied || {}).length} bölge/yama grubu · ön kontrol: ${nErr} hata, ${nWarn} uyarı`);

      if (!runSolver) {
        toast('Vaka kuruldu ve meshlendi. Sınır koşullarını inceleyip çalıştırabilirsiniz.', 'ok', 6000);
        navigate('boundary');
        return;
      }

      // 4. Solve
      setStep(3, 'running', `${st.plan.physics.solver} çalışıyor (konsoldan canlı izleyebilirsiniz)…`);
      const sJob = await runSteps(bc.runSteps, `AI çözüm: ${st.plan.caseName}`);
      st.activeJobId = sJob.id;
      const sRes = await waitJob(sJob.id);
      st.activeJobId = null;
      if (sRes.status !== 'done') {
        setStep(3, 'failed', `Çözüm durdu (${sRes.status}) — Teşhis panelini inceleyin.`);
        throw new Error(`Solver job ended with status: ${sRes.status}`);
      }
      await refreshSummary();
      setStep(3, 'done', 'Çözüm tamamlandı');

      // 5. Summarize engineering metrics + generate HTML & DOCX report
      setStep(4, 'running', 'Sonuçlar hesaplanıyor ve rapor üretiliyor…');
      const sum = await api.post('ai/summarize', { case: casePath, plan: st.plan, lang: getLang(), report: true });
      st.result = sum;
      setStep(4, 'done', `t = ${sum.time} · ${(sum.reports || []).length} rapor`);
      toast('Simülasyon ve rapor tamamlandı', 'ok', 6000);
    } catch (e) {
      toast(e.message || String(e), 'error', 9000);
    } finally {
      st.busy = false;
      st.activeJobId = null;
      renderPlan();
      renderExec();
    }
  }

  function renderExec() {
    clear(execBox);
    if (!st.steps.length && !st.result) return;

    const list = h('div.step-list');
    st.steps.forEach((s, idx) => {
      const cls = s.status === 'done' ? 'done' : s.status === 'running' ? 'running' : s.status === 'failed' ? 'failed' : '';
      const mark = s.status === 'running' ? h('span.spinner') : h('span.cad-step-n', s.status === 'done' ? icon('check', 11) : String(idx + 1));
      list.append(h('div.step', { class: cls },
        mark,
        h('div.grow', h('div.step-name', s.label), s.detail ? h('div.step-desc', s.detail) : null)));
    });

    execBox.append(
      h('div.ai-sec-head',
        h('span.ai-eyebrow', '3 · YÜRÜTME VE SONUÇLAR'),
        h('span.grow'),
        st.activeJobId ? btn('Durdur', () => api.post('jobs/stop', { id: st.activeJobId, mode: 'write' }), { small: true, danger: true, icon: 'stop' }) : null),
      list,
    );

    if (st.result) {
      const mx = st.result.metrics || {};
      const stats = [];
      const addStat = (label, val) => { if (val !== null && val !== undefined) stats.push(h('div.stat', h('div.v', val), h('div.l', label))); };
      if (mx.T_out_C != null) addStat('T_out', `${mx.T_out_C.toFixed(2)} °C`);
      if (mx.T_in_C != null) addStat('T_in', `${mx.T_in_C.toFixed(2)} °C`);
      if (mx.deltaT_K != null) addStat('ΔT', `${mx.deltaT_K >= 0 ? '+' : ''}${mx.deltaT_K.toFixed(2)} K`);
      if (mx.dp_static_Pa != null) addStat('Δp (statik)', `${fmt(mx.dp_static_Pa, 4)} ${mx.pUnit || 'Pa'}`);
      if (mx.dp_total_Pa != null) addStat('Δp (toplam)', `${fmt(mx.dp_total_Pa, 4)} ${mx.pUnit || 'Pa'}`);
      if (mx.heatTransfer_W != null) addStat('Isı geçişi Q', `${fmt(mx.heatTransfer_W, 4)} W`);
      if (mx.energyImbalance_pct != null) addStat('Enerji dengesi', `${mx.energyImbalance_pct.toFixed(2)} %`);
      if (mx.Cd != null) addStat('Cd', fmt(mx.Cd, 4));
      if (mx.Cl != null) addStat('Cl', fmt(mx.Cl, 4));
      if (mx.yPlus_max != null) addStat('y+ maks', fmt(mx.yPlus_max, 3));
      for (const sr of mx.solidRegions || []) {
        addStat(`${sr.name} T_maks`, `${sr.Tmax_C.toFixed(1)} °C`);
      }

      if (stats.length) execBox.append(h('div.stat-grid', { style: { marginTop: '10px' } }, ...stats));
      const acts = h('div.btn-row', { style: { marginTop: '10px' } },
        btn('3B Sonuçları aç', () => { m.close(); navigate('results'); }, { small: true, primary: true, icon: 'eye' }),
        btn('CAD modelini aç', () => { m.close(); navigate('cad'); }, { small: true, icon: 'cad' }),
      );
      for (const rf of st.result.reports || []) {
        const rel = typeof rf === 'string' ? rf : rf.path;
        const kind = (typeof rf === 'string' ? (rf.toLowerCase().endsWith('.docx') ? 'docx' : 'html') : rf.kind || 'html').toUpperCase();
        acts.append(btn(`Rapor (${kind})`, () => window.open(`/api/download?case=${encodeURIComponent(st.casePath)}&path=${encodeURIComponent(rel)}`), { small: true, icon: 'download' }));
      }
      execBox.append(acts);
    }
  }

  renderConn();
  renderCfg();
  renderPrompt();
}
