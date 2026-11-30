// Writes backend/seeds/khc/expected_rpd.json from the Traces frontend's own rpdRules.js
// so tests/test_uk_rpd.py can prove exact parity.
//   node backend/scripts/make_expected_rpd.mjs
import { writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { traces } from './traces_import.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const seed = await traces('seed');
const { calc } = await traces('../utils/calc.js');
const { rpdFile, rpdInputsFromLines } = await traces('rpdRules');

const compById = Object.fromEntries(seed.skus.flatMap((s) => s.components.map((c) => [c.id, c])));
const res = calc();
const inputs = rpdInputsFromLines(res.lines, {
  orgId: '100482',
  size: 'L',
  period: '2026-H2',
  activity: 'SO',
  type: 'HH',
  share: 0.5,
  comp: (id) => compById[id],
});
const out = rpdFile(inputs);

const target = resolve(here, '../seeds/khc/expected_rpd.json');
writeFileSync(target, JSON.stringify(out, null, 1) + '\n');
console.log(`Wrote ${target}: ${out.rows.length} rows, ok=${out.ok}, errors=${out.errors.length}`);
