// myFoam — backend API client
const enc = encodeURIComponent;

export class ApiError extends Error {
  constructor(status, msg, data) { super(msg); this.status = status; this.data = data; }
}

async function handle(r) {
  const ct = r.headers.get('content-type') || '';
  if (!r.ok) {
    let data = null;
    try { data = ct.includes('json') ? await r.json() : { error: await r.text() }; } catch { data = { error: r.statusText }; }
    throw new ApiError(r.status, (data && data.error) || r.statusText, data);
  }
  if (ct.includes('application/octet-stream')) return decodePackage(await r.arrayBuffer());
  if (ct.includes('json')) return r.json();
  return r.text();
}

function qs(params) {
  const parts = [];
  for (const [k, v] of Object.entries(params || {})) {
    if (v === undefined || v === null || v === '') continue;
    parts.push(`${enc(k)}=${enc(Array.isArray(v) ? v.join(',') : v)}`);
  }
  return parts.length ? '?' + parts.join('&') : '';
}

// every API call carries X-myFoam: the server refuses browser writes without it (CSRF guard; other sites
// cannot add a custom header without a CORS preflight, which the server never grants)
const UI = { 'X-myFoam': '1' };

export const api = {
  get: (path, params, opts = {}) => fetch('/api/' + path + qs(params), { signal: opts.signal, headers: UI }).then(handle),
  post: (path, body) => fetch('/api/' + path, {
    method: 'POST', headers: { ...UI, 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
  }).then(handle),
  put: (path, params, text) => fetch('/api/' + path + qs(params), {
    method: 'PUT', headers: { ...UI, 'Content-Type': 'text/plain; charset=utf-8' }, body: text,
  }).then(handle),
  upload(caseDir, dest, file, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('PUT', '/api/upload' + qs({ case: caseDir, dest }));
      xhr.setRequestHeader('X-myFoam', '1');
      xhr.upload.onprogress = (e) => onProgress && e.lengthComputable && onProgress(e.loaded / e.total);
      xhr.onload = () => {
        let d = null;
        try { d = JSON.parse(xhr.responseText); } catch { d = { error: xhr.responseText }; }
        if (xhr.status >= 200 && xhr.status < 300) resolve(d); else reject(new ApiError(xhr.status, d.error || 'yükleme hatası', d));
      };
      xhr.onerror = () => reject(new ApiError(0, 'ağ hatası'));
      xhr.send(file);
    });
  },
  downloadUrl: (caseDir, path) => '/api/download' + qs({ case: caseDir, path }),
  zipUrl: (caseDir, what) => '/api/zip' + qs({ case: caseDir, what }),
};

/** Decode the binary viz package: [u32 hdrLen][json][buffers] */
export function decodePackage(buf) {
  const dv = new DataView(buf);
  const n = dv.getUint32(0, true);
  const hdr = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
  const base = 4 + n;
  for (const o of hdr.objects) {
    for (const [k, b] of Object.entries(o.buffers || {})) {
      o[k] = b.type === 'f32' ? new Float32Array(buf, base + b.offset, b.length) : new Uint32Array(buf, base + b.offset, b.length);
    }
    delete o.buffers;
  }
  return hdr;
}

/** Server-sent events with auto reconnect. */
export function connectEvents(onEvent, onState) {
  let es = null;
  let closed = false;
  const open = () => {
    es = new EventSource('/api/events');
    es.onopen = () => onState && onState(true);
    es.onerror = () => { onState && onState(false); };
    es.onmessage = (m) => {
      try { onEvent(JSON.parse(m.data)); } catch (e) { console.warn('event parse', e); }
    };
  };
  open();
  return { close() { closed = true; es && es.close(); } };
}

// ---- dictionary helpers -----------------------------------------------------
export const dict = {
  get: (caseDir, path) => api.get('dict', { case: caseDir, path }),
  ops: (caseDir, path, ops, create) => api.post('dict/ops', { case: caseDir, path, ops, create }),
  set: (caseDir, path, keyPath, value, create) => api.post('dict/ops', { case: caseDir, path, ops: [{ op: 'set', path: keyPath, value }], create }),
  del: (caseDir, path, keyPath) => api.post('dict/ops', { case: caseDir, path, ops: [{ op: 'delete', path: keyPath }] }),
  write: (caseDir, path, content, object, cls, location) => api.post('dict/write', { case: caseDir, path, content, object, class: cls, location }),
};
