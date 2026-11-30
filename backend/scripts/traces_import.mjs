// Imports the Traces frontend's data modules (src/data/*.js) in Node.
//
// Those files are written for the browser bundler, so three things are added here:
//   - relative imports without an extension resolve to ".js" (then ".jsx"), as Vite does;
//   - ".jsx" files are compiled with the frontend's own compiler (rolldown, from its node_modules);
//   - a minimal `window` / `localStorage` (empty), since the demo's state stores touch them on load.
// Used by make_traces_data.mjs (make_khc_seed.mjs reads seed.js directly). Needs `npm ci` in the frontend.

import { register } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
export const FRONTEND = resolve(here, '../../EPR-PPWR-KHC-frontend-main');
export const FRONTEND_DATA = resolve(FRONTEND, 'src/data');

const rolldown = pathToFileURL(resolve(FRONTEND, 'node_modules/rolldown/dist/experimental-index.mjs')).href;
const hook = `
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
export async function resolve(spec, ctx, next) {
  try { return await next(spec, ctx); }
  catch (e) {
    if (spec.startsWith('.') && !/\\.[a-z]+$/.test(spec)) {
      try { return await next(spec + '.js', ctx); } catch { return next(spec + '.jsx', ctx); }
    }
    throw e;
  }
}
export async function load(url, ctx, next) {
  if (!url.endsWith('.jsx')) return next(url, ctx);
  const { transformSync } = await import(${JSON.stringify(rolldown)});
  const path = fileURLToPath(url);
  const out = transformSync(path, readFileSync(path, 'utf8'), { lang: 'jsx', jsx: { runtime: 'automatic' } });
  return { format: 'module', source: out.code, shortCircuit: true };
}`;
register(`data:text/javascript,${encodeURIComponent(hook)}`);

const memory = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
};
globalThis.localStorage ??= memory();
globalThis.sessionStorage ??= memory();
globalThis.window ??= Object.assign(globalThis, { addEventListener() {}, removeEventListener() {}, location: { origin: '' } });

// The exports of one data module, e.g. await traces('seed') or traces('docI18n.jsx').
// The data files import each other in a cycle (dpSources ↔ dpRequests ↔ dpConnections) that only
// loads cleanly when dpSources comes first, as it does in the app; so it is always loaded first.
let first;
export async function traces(name) {
  first ??= import(pathToFileURL(resolve(FRONTEND_DATA, 'dpSources.js')).href);
  await first;
  const file = /\.jsx?$/.test(name) ? name : `${name}.js`;
  return import(pathToFileURL(resolve(FRONTEND_DATA, file)).href);
}
