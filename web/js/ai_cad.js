// myFoam — deterministic CAD generator from a validated `myfoam.plan.v1` JSON plan.
// Pure ES module (no DOM): works both in the browser UI and in Node.js tests / verifiers.
import {
  newModel, newNode, Evaluator, setPart, regionSurface, namedMesh, toMesh, regionExport,
  addTunnel, bounds, word, presetRegions, sliceDefault,
} from './cad/model.js';
import { buildPackage } from './cad/package.js';

function makeBaseNode(m, kind, params, name, regions = {}, extra = {}) {
  const P = { ...params };
  if (kind === 'bend') {
    const r = P.r ?? (P.D ? P.D / 2 : 0.01);
    return newNode(m, 'bend', {
      name,
      params: { R: P.R, r, angle: P.angle ?? 90, n: P.n ?? 24, m: P.m ?? 16, Lin: P.Lin ?? 0.12, Lout: P.Lout ?? 0.12 },
      regions, ...extra,
    });
  }
  if (kind === 'pipe') {
    return newNode(m, 'pipe', { name, params: { D: P.D, L: P.L, n: P.n ?? 32 }, regions, ...extra });
  }
  if (kind === 'coil') {
    return newNode(m, 'coil', {
      name,
      params: { Rc: P.Rc, D: P.D, pitch: P.pitch, turns: P.turns, Lin: P.Lin ?? 0.05, Lout: P.Lout ?? 0.05, n: P.n ?? 20, nt: P.nt ?? 20 },
      regions, ...extra,
    });
  }
  if (kind === 'venturi') {
    return newNode(m, 'venturi', {
      name,
      params: { D1: P.D1, d: P.d, D2: P.D2, L1: P.L1, Lc: P.Lc, Lt: P.Lt, Ld: P.Ld, L2: P.L2, n: P.n ?? 36 },
      regions, ...extra,
    });
  }
  if (kind === 'transition') {
    return newNode(m, 'transition', {
      name,
      params: {
        inShape: P.inShape || 'circle', outShape: P.outShape || 'rect',
        D1: P.D1, W1: P.W1, H1: P.H1, D2: P.D2, W2: P.W2, H2: P.H2,
        L: P.L, Lin: P.Lin ?? 0.1, Lout: P.Lout ?? 0.1, dy: P.dy ?? 0, dz: P.dz ?? 0, n: P.n ?? 32,
      },
      regions, ...extra,
    });
  }
  if (kind === 'tee') {
    return newNode(m, 'tee', {
      name,
      params: { D: P.D, L: P.L, d: P.d, Lb: P.Lb, angle: P.angle ?? 90, pos: P.pos ?? 0.5, branch: P.branch || 'inlet', n: P.n ?? 32 },
      regions, ...extra,
    });
  }
  if (kind === 'manifold') {
    return newNode(m, 'manifold', {
      name,
      params: { D: P.D, L: P.L, d: P.d, Lb: P.Lb, nb: P.nb ?? 4, endCap: P.endCap !== false, branch: P.branch || 'outlet', n: P.n ?? 24 },
      regions, ...extra,
    });
  }
  if (kind === 'naca') {
    return newNode(m, 'naca', {
      name,
      params: { code: String(P.code || '0012'), c: P.c ?? 1, span: P.span ?? 0.2, aoa: P.aoa ?? 0, te: P.te ?? 0.4, n: P.n ?? 60 },
      regions, ...extra,
    });
  }
  if (kind === 'heatsink') {
    return newNode(m, 'heatsink', {
      name,
      params: { W: P.W, Lx: P.Lx, tb: P.tb, nf: P.nf, tf: P.tf, hf: P.hf },
      regions, ...extra,
    });
  }
  if (kind === 'cylinder') {
    const r = P.r ?? (P.D ? P.D / 2 : 0.05);
    return newNode(m, 'cylinder', { name, params: { r, h: P.L ?? P.h ?? 0.2, n: P.n ?? 32, axis: 'z' }, regions, ...extra });
  }
  if (kind === 'box') {
    return newNode(m, 'box', { name, params: { size: [P.Lx ?? 0.1, P.Ly ?? 0.1, P.Lz ?? 0.1] }, regions, ...extra });
  }
  if (kind === 'sphere') {
    const r = P.r ?? (P.D ? P.D / 2 : 0.05);
    return newNode(m, 'sphere', { name, params: { r, n: 24, m: 16 }, regions, ...extra });
  }
  throw new Error(`Unsupported CAD geometry kind: ${kind}`);
}

/** Expand a geometry's radial/wall dimensions outward by `dr` for concentric solid CHT layers. */
function expandedParams(kind, baseParams, dr) {
  const P = { ...baseParams };
  if (kind === 'bend') {
    const r0 = P.r ?? (P.D ? P.D / 2 : 0.01);
    P.r = r0 + dr;
    P.D = 2 * P.r;
  } else if (kind === 'pipe' || kind === 'coil') {
    P.D = (P.D ?? 0.02) + 2 * dr;
  } else if (kind === 'cylinder') {
    const r0 = P.r ?? (P.D ? P.D / 2 : 0.05);
    P.r = r0 + dr;
    P.D = 2 * P.r;
  } else if (kind === 'box') {
    P.Lx = (P.Lx ?? 0.1) + 2 * dr;
    P.Ly = (P.Ly ?? 0.1) + 2 * dr;
    P.Lz = (P.Lz ?? 0.1) + 2 * dr;
  }
  return P;
}

/**
 * Build a myFoam CAD model and export payload from a validated `myfoam.plan.v1` plan.
 * Returns:
 *   { kind: 'regions' | 'single', modelName, model, exportPayload, stats }
 */
export function buildCadFromPlan(plan) {
  const g = plan.geometry;
  const ph = plan.physics;
  const m = newModel('m');
  const stem = word(plan.caseName || g.kind || 'ai_model');
  const layers = g.layers || [];
  const ev = new Evaluator();

  // Case 1: Concentric multi-layer CHT (e.g., L-pipe with SS304 wall + copper coating)
  if (layers.length > 0) {
    const fluidName = word(ph.fluid || 'fluid');
    // Cumulative outward offsets from inner fluid boundary
    const offsets = [];
    let acc = 0;
    for (const lay of layers) {
      acc += Number(lay.thickness);
      offsets.push({ ...lay, dr: acc });
    }
    const children = [];
    const partMeta = [];
    // Add solid layers OUTERMOST first so each inner body carves cleanly out of the outer one in partition
    for (let i = offsets.length - 1; i >= 0; i--) {
      const lay = offsets[i];
      const isOutermost = i === offsets.length - 1;
      const wallName = isOutermost ? 'outer_wall' : `${word(lay.name)}_wall`;
      const endName = `${word(lay.name)}_ends`;
      const regs = (g.kind === 'bend' || g.kind === 'pipe' || g.kind === 'coil')
        ? { inlet: endName, outlet: endName, wall: wallName }
        : (g.kind === 'cylinder' ? { top: endName, bottom: endName, side: wallName }
          : { xmin: wallName, xmax: wallName, ymin: wallName, ymax: wallName, zmin: wallName, zmax: wallName });
      const node = makeBaseNode(m, g.kind, expandedParams(g.kind, g.params, lay.dr), word(lay.name), regs, { split: g.kind === 'box' || g.kind === 'cylinder' });
      children.push(node.id);
      partMeta.push({ id: node.id, name: word(lay.name), kind: 'solid', material: lay.material, power: lay.power || 0, T0: lay.T0 || ph.T0 || 293.15 });
    }
    // Innermost fluid body (highest priority in partition)
    const fluidRegs = (g.kind === 'bend' || g.kind === 'pipe' || g.kind === 'coil')
      ? { inlet: 'inlet', outlet: 'outlet', wall: `${fluidName}_wall` }
      : { xmin: 'inlet', xmax: 'outlet' };
    const fluidNode = makeBaseNode(m, g.kind, g.params, fluidName, fluidRegs);
    children.push(fluidNode.id);
    partMeta.push({ id: fluidNode.id, name: fluidName, kind: 'fluid', material: ph.fluid, power: 0, T0: ph.T0 || 293.15 });

    const part = newNode(m, 'partition', { name: `${stem}_regions`, children });
    for (const pm of partMeta) setPart(m, part.id, pm.id, { name: pm.name, kind: pm.kind });

    const RS = regionSurface(m, ev);
    if (RS.blockers.length) throw new Error('Multi-region CAD blockers: ' + RS.blockers.join('; '));
    const named = namedMesh(m, toMesh(RS.surface));
    const exp = regionExport(m, RS, named, stem);
    // Attach material, power, T0 onto each exported region so /api/cad/export_regions preserves them
    const byName = new Map(partMeta.map((x) => [x.name, x]));
    const regions = exp.regions.map((r) => {
      const info = byName.get(r.name) || {};
      return { ...r, material: info.material, power: info.power || 0, T0: info.T0 || ph.T0 || 293.15 };
    });
    return {
      kind: 'regions',
      modelName: stem,
      model: m,
      exportPayload: {
        name: stem,
        file: `${stem}.stl`,
        stl: exp.stl,
        regions,
        interfaces: exp.interfaces,
      },
      stats: {
        nTriangles: named.nTriangles,
        regions: regions.map((r) => ({ name: r.name, kind: r.kind, gap: r.gap, patches: r.patches })),
        interfaces: exp.interfaces,
      },
    };
  }

  // Case 2: Heatsink CHT inside a fluid channel
  if (g.kind === 'heatsink' && ph.mode === 'cht') {
    const hs = makeBaseNode(m, 'heatsink', g.params, 'heatsink', { base: 'outer_wall', fins: 'fins' });
    const bb = bounds(ev.solid(m, hs.id));
    const Lx = bb[1][0] - bb[0][0], Ly = bb[1][1] - bb[0][1], Lz = bb[1][2] - bb[0][2];
    const dom = g.domain || {};
    const lo = [bb[0][0] - (dom.up ?? 1.5) * Lx, bb[0][1] - (dom.side ?? 0.5) * Ly, bb[0][2]];
    const hi = [bb[1][0] + (dom.down ?? 3.0) * Lx, bb[1][1] + (dom.side ?? 0.5) * Ly, bb[1][2] + (dom.top ?? 1.5) * Lz];
    const fluidName = word(ph.fluid || 'air');
    const ch = newNode(m, 'box', {
      name: fluidName,
      params: { size: hi.map((x, i) => x - lo[i]) },
      tf: { t: hi.map((x, i) => (x + lo[i]) / 2), r: [0, 0, 0], s: [1, 1, 1] },
      split: true,
      regions: { xmin: 'inlet', xmax: 'outlet', ymin: 'walls', ymax: 'walls', zmin: 'bottom', zmax: 'top' },
    });
    const part = newNode(m, 'partition', { name: `${stem}_regions`, children: [ch.id, hs.id] });
    setPart(m, part.id, ch.id, { name: fluidName, kind: 'fluid' });
    setPart(m, part.id, hs.id, { name: 'heatsink', kind: 'solid' });
    const RS = regionSurface(m, ev);
    if (RS.blockers.length) throw new Error('Heatsink CHT blockers: ' + RS.blockers.join('; '));
    const named = namedMesh(m, toMesh(RS.surface));
    const exp = regionExport(m, RS, named, stem);
    const regions = exp.regions.map((r) => ({
      ...r,
      material: r.kind === 'fluid' ? ph.fluid : (g.params.material || 'aluminium'),
      power: r.kind === 'solid' ? Number(g.params.power || 0) : 0,
      T0: ph.T0 || 293.15,
    }));
    return {
      kind: 'regions',
      modelName: stem,
      model: m,
      exportPayload: { name: stem, file: `${stem}.stl`, stl: exp.stl, regions, interfaces: exp.interfaces },
      stats: { nTriangles: named.nTriangles, regions: regions.map((r) => ({ name: r.name, kind: r.kind, gap: r.gap, patches: r.patches })), interfaces: exp.interfaces },
    };
  }

  // Case 3: Single-region (internal CFD shape OR external body + tunnel/domain)
  const regs = presetRegions(g.kind, g.params);
  const body = makeBaseNode(m, g.kind, g.params, stem, regs, { split: Object.keys(regs).length > 0 });
  if (g.domain) {
    const bb = bounds(ev.solid(m, body.id));
    const dom = { ...g.domain };
    if (dom.twoD && !(dom.T > 0)) {
      const Lxy = Math.max(bb[1][0] - bb[0][0], bb[1][1] - bb[0][1]);
      const Hz = bb[1][2] - bb[0][2];
      dom.T = sliceDefault(Lxy, Hz);
    }
    addTunnel(m, [body.id], bb, dom);
  }
  const pkg = buildPackage(m, ev, { file: stem });
  if (pkg.errors && pkg.errors.length) {
    throw new Error('CAD packaging errors: ' + pkg.errors.join('; '));
  }
  return {
    kind: 'single',
    modelName: stem,
    model: m,
    exportPayload: {
      name: stem,
      file: `${stem}.stl`,
      stl: pkg.stl,
      twoD: pkg.twoD || null,
      zones: (pkg.zones || []).map(({ node, ...z }) => z),
    },
    stats: {
      nTriangles: pkg.info.nTriangles,
      closed: pkg.info.nOpen === 0,
      twoD: !!pkg.twoD,
      regions: pkg.info.patches,
    },
  };
}
