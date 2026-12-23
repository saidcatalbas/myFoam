// myFoam CAD: 3B hizalama ve yaslama yardımcıları (DOM'suz, saf; node ile test edilir).
// Sınır kutuları bb = [[xmin, ymin, zmin], [xmax, ymax, zmax]] biçimindedir.

export const ALIGN_MODES = ['keep', 'min', 'center', 'max', 'before', 'after'];

/**
 * srcBB kutusunu refBB kutusuna göre hizalamak / yaslamak için gereken öteleme vektörü [dx, dy, dz].
 * opts = { x, y, z, gap } — her eksende:
 *   'keep' | null : değiştirme
 *   'min'         : alt sınırları hizala (src.min = ref.min)
 *   'center'      : merkezleri hizala
 *   'max'         : üst sınırları hizala (src.max = ref.max)
 *   'before'      : hedefin − tarafına yasla (src.max = ref.min − gap)
 *   'after'       : hedefin + tarafına yasla (src.min = ref.max + gap)
 */
export function alignDelta(srcBB, refBB, opts = {}) {
  const [smn, smx] = srcBB;
  const [rmn, rmx] = refBB;
  const gap = Number(opts.gap) || 0;
  const keys = ['x', 'y', 'z'];
  const d = [0, 0, 0];
  for (let i = 0; i < 3; i++) {
    const m = opts[keys[i]];
    if (!m || m === 'keep') continue;
    if (m === 'min') d[i] = rmn[i] - smn[i];
    else if (m === 'max') d[i] = rmx[i] - smx[i];
    else if (m === 'center') d[i] = (rmn[i] + rmx[i]) / 2 - (smn[i] + smx[i]) / 2;
    else if (m === 'before') d[i] = rmn[i] - gap - smx[i];
    else if (m === 'after') d[i] = rmx[i] + gap - smn[i];
  }
  return d.map((v) => (Math.abs(v) < 1e-12 ? 0 : +v.toPrecision(12)));
}

/** Orijin kutusu [[0,0,0],[0,0,0]] */
export const ORIGIN_BB = [[0, 0, 0], [0, 0, 0]];
