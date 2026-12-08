#!/usr/bin/env node
// Quick Fix Synth ID — npm launcher.
// The reference tool is the dependency-free Python script bundled in
// ../tools/tag_release.py; this launcher finds a Python 3 interpreter,
// forwards all arguments to it, and propagates its exit code.
'use strict';
const { spawnSync } = require('child_process');
const path = require('path');

const tool = path.join(__dirname, '..', 'tools', 'tag_release.py');
const args = [tool, ...process.argv.slice(2)];

for (const candidate of ['python3', 'python']) {
  const res = spawnSync(candidate, args, { stdio: 'inherit' });
  if (res.error && res.error.code === 'ENOENT') continue;
  if (res.error) {
    console.error(`quick-fix-synth-id: failed to launch ${candidate}: ${res.error.message}`);
    process.exit(1);
  }
  process.exit(res.status === null ? 1 : res.status);
}
console.error('quick-fix-synth-id: Python 3 is required but no python3/python was found on PATH.');
process.exit(127);
