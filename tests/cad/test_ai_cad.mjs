// Tests web/js/ai_cad.js — deterministic CAD generation from myfoam.plan.v1 plans
import assert from 'node:assert/strict';
import { buildCadFromPlan } from '../../web/js/ai_cad.js';

let passed = 0;
function test(name, fn) {
  fn();
  passed++;
  console.log('ok  ', name);
}

test('3-layer L-pipe CHT (water + 2mm SS304 + 1.5mm copper)', () => {
  const plan = {
    schema: 'myfoam.plan.v1',
    caseName: 'l_pipe_ss304_copper',
    physics: { mode: 'cht', steady: true, turbulence: 'RAS', turbModel: 'kOmegaSST', fluid: 'water', T0: 293.15 },
    geometry: {
      kind: 'bend', units: 'm',
      params: { D: 0.02, r: 0.01, R: 0.03, angle: 90, Lin: 0.12, Lout: 0.12, n: 24, m: 16 },
      layers: [
        { name: 'ss304', thickness: 0.002, material: 'ss304' },
        { name: 'copper', thickness: 0.0015, material: 'copper' },
      ],
      domain: null,
    },
  };
  const out = buildCadFromPlan(plan);
  assert.equal(out.kind, 'regions');
  assert.equal(out.exportPayload.regions.length, 3);
  const byName = Object.fromEntries(out.exportPayload.regions.map((r) => [r.name, r]));
  assert.equal(byName.water.kind, 'fluid');
  assert.equal(byName.ss304.kind, 'solid');
  assert.equal(byName.copper.kind, 'solid');
  assert.equal(byName.ss304.material, 'ss304');
  assert.equal(byName.copper.material, 'copper');
  assert.ok(byName.water.point && byName.water.point.length === 3);
  assert.ok(byName.ss304.point && byName.ss304.point.length === 3);
  assert.ok(byName.copper.point && byName.copper.point.length === 3);
  assert.ok(byName.copper.gap > 0.0012 && byName.copper.gap < 0.0018, `copper gap=${byName.copper.gap}`);
  assert.ok(byName.ss304.gap > 0.0017 && byName.ss304.gap < 0.0023, `ss304 gap=${byName.ss304.gap}`);
  assert.ok(byName.water.patches.includes('inlet') && byName.water.patches.includes('outlet'));
  assert.ok(byName.copper.patches.includes('outer_wall'));
  assert.equal(out.exportPayload.interfaces.length, 2);
  assert.ok(out.exportPayload.stl.startsWith('solid '));
});

test('single-region Venturi internal flow', () => {
  const plan = {
    schema: 'myfoam.plan.v1',
    caseName: 'venturi_test',
    physics: { mode: 'incompressible', steady: true, turbulence: 'RAS', turbModel: 'kOmegaSST', fluid: 'water' },
    geometry: {
      kind: 'venturi', units: 'm',
      params: { D1: 0.1, d: 0.05, D2: 0.1, L1: 0.15, Lc: 0.12, Lt: 0.05, Ld: 0.2, L2: 0.25, n: 24 },
      layers: [], domain: null,
    },
  };
  const out = buildCadFromPlan(plan);
  assert.equal(out.kind, 'single');
  assert.equal(out.stats.closed, true);
  assert.equal(out.stats.twoD, false);
  assert.ok(out.stats.regions.includes('inlet') && out.stats.regions.includes('outlet'));
});

test('NACA 0012 2D external flow domain', () => {
  const plan = {
    schema: 'myfoam.plan.v1',
    caseName: 'naca_2d_test',
    physics: { mode: 'incompressible', steady: true, turbulence: 'RAS', turbModel: 'kOmegaSST', fluid: 'air' },
    geometry: {
      kind: 'naca', units: 'm',
      params: { code: '0012', c: 1.0, span: 0.1, aoa: 6, te: 0.4, n: 40 },
      layers: [],
      domain: { mode: 'external', twoD: true, up: 3, down: 6, top: 3, bottom: 3, side: 3 },
    },
  };
  const out = buildCadFromPlan(plan);
  assert.equal(out.kind, 'single');
  assert.equal(out.stats.closed, true);
  assert.equal(out.stats.twoD, true);
  assert.ok(out.exportPayload.twoD && out.exportPayload.twoD.z1 > out.exportPayload.twoD.z0);
});

test('heatsink CHT in fluid channel', () => {
  const plan = {
    schema: 'myfoam.plan.v1',
    caseName: 'hs_cht',
    physics: { mode: 'cht', steady: true, turbulence: 'RAS', turbModel: 'kOmegaSST', fluid: 'air', T0: 300 },
    geometry: {
      kind: 'heatsink', units: 'm',
      params: { W: 0.06, Lx: 0.06, tb: 0.005, nf: 5, tf: 0.002, hf: 0.02, material: 'aluminium', power: 25 },
      layers: [],
      domain: { mode: 'external', up: 1.0, down: 2.0, side: 0.5, top: 1.0 },
    },
  };
  const out = buildCadFromPlan(plan);
  assert.equal(out.kind, 'regions');
  assert.equal(out.exportPayload.regions.length, 2);
  assert.ok(out.exportPayload.interfaces.length >= 1);
});

console.log(`ALL ${passed} AI CAD TESTS PASSED`);
