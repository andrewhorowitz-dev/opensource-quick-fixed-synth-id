// Launcher smoke test: tag a sample asset through the npm bin launcher,
// then verify the tagged output against the same throwaway registry.
import { spawnSync } from 'node:child_process';
import { mkdtempSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const bin = path.join(root, 'bin', 'quick-fix-synth-id.js');
const work = mkdtempSync(path.join(tmpdir(), 'qfsid-smoke-'));
const registry = path.join(work, 'registry.json');
const asset = path.join(work, 'page.html');
const out = path.join(work, 'page.tagged.html');
writeFileSync(asset, '<p>Notes: {{FP_ANCHOR_1}}; {{FP_ANCHOR_2}}; {{FP_ANCHOR_3}}; {{FP_ANCHOR_4}}.</p>\n');

function run(args) {
  return spawnSync('node', [bin, ...args], { encoding: 'utf8' });
}
const tag = run(['tag', '--asset', asset, '--asset-id', 'smoke', '--version', '0.1.0', '--out', out, '--registry', registry]);
if (tag.status !== 0) { console.error('tag failed:', tag.stdout, tag.stderr); process.exit(1); }
const tagged = readFileSync(out, 'utf8');
if (tagged.includes('FP_ANCHOR')) { console.error('placeholders not substituted'); process.exit(1); }
const verify = run(['verify', '--file', out, '--registry', registry]);
if (verify.status !== 0) { console.error('verify failed:', verify.stdout, verify.stderr); process.exit(1); }
if (!/1\.0|0\.[5-9]/.test(verify.stdout)) { console.error('verify score unexpectedly low:', verify.stdout); process.exit(1); }
console.log('launcher smoke: OK');
