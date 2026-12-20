import { existsSync } from 'node:fs';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
const require = createRequire(import.meta.url);
const root = fileURLToPath(new URL('../', import.meta.url));
if (!existsSync(new URL('../certificates/localhost.pem', import.meta.url)) || !existsSync(new URL('../certificates/localhost-key.pem', import.meta.url))) {
  console.error('Generate the localhost TLS files first: uv run --project backend --locked python backend/scripts/create_dev_cert.py');
  process.exit(1);
}
const child = spawn(process.execPath, [require.resolve('next/dist/bin/next'), 'dev', '--hostname', 'localhost', '--port', '3000',
  '--experimental-https', '--experimental-https-cert', 'certificates/localhost.pem', '--experimental-https-key', 'certificates/localhost-key.pem', ...process.argv.slice(2)],
  { cwd: root, stdio: 'inherit' });
child.on('exit', code => process.exit(code ?? 1));
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal));
