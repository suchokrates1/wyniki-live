// Starts the series-host Flask stack. Paths work on Windows and Unix; no shell env prefix.
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scripts = path.dirname(fileURLToPath(import.meta.url));
const frontend = path.resolve(scripts, '..');
const root = path.resolve(frontend, '..');
const win = process.platform === 'win32';
const candidates = [
  path.join(root, '.venv', win ? 'Scripts' : 'bin', win ? 'python.exe' : 'python'),
  path.join(root, 'venv', win ? 'Scripts' : 'bin', win ? 'python.exe' : 'python'),
];
const python = candidates.find((file) => existsSync(file)) || (win ? 'python' : 'python3');
const port = process.env.SERIES_HOST_PORT || '18831';
const child = spawn(python, [path.join(root, 'scripts', 'series_host_e2e.py')], {
  cwd: root,
  stdio: 'inherit',
  env: { ...process.env, SERIES_HOST_PORT: String(port), PYTHONPATH: root },
});
child.on('exit', (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  process.exit(code ?? 1);
});
