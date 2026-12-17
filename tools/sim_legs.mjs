#!/usr/bin/env node
// Launcher for tools/sim_legs.ts (the Node autopilot leg simulator; usage there):
// bundles it with the game's planner and controller through esbuild into a temp
// file and runs it with the same arguments.
//   node tools/sim_legs.mjs <mission> [a,b,c;d,e] [--max N] [--min-m M] [--json FILE]
import { build } from 'esbuild';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const dir = mkdtempSync(join(tmpdir(), 'sim-legs-'));
const outfile = join(dir, 'sim_legs.mjs');
try {
  await build({
    entryPoints: [join(root, 'tools/sim_legs.ts')],
    bundle: true,
    platform: 'node',
    format: 'esm',
    outfile,
    nodePaths: [join(root, 'node_modules')],
    logLevel: 'warning',
    // the vehicles' model loaders are dynamic imports the simulator never calls
    external: ['./gltfModel', './model', './lrvModel'],
  });
  process.env.SIM_ROOT = root;
  await import(pathToFileURL(outfile).href);
} finally {
  rmSync(dir, { recursive: true, force: true });
}
