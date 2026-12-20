import { existsSync } from 'node:fs';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
const root = fileURLToPath(new URL('../', import.meta.url));
if (!existsSync(new URL('../certificates/localhost.pem', import.meta.url)) || !existsSync(new URL('../certificates/localhost-key.pem', import.meta.url))) {
  console.error('Run npm run tls:setup before starting the HTTPS API.'); process.exit(1);
}
const child = spawn('uv', ['run', '--project', 'backend', '--locked', 'python', '-m', 'uvicorn', 'app.main:app',
  '--app-dir', 'backend', '--env-file', 'backend/.env', '--host', 'localhost', '--port', '8000', '--no-proxy-headers', '--reload', '--reload-dir', 'backend/app',
  '--ssl-certfile', 'certificates/localhost.pem', '--ssl-keyfile', 'certificates/localhost-key.pem', ...process.argv.slice(2)], { cwd: root, stdio: 'inherit' });
child.on('error', error => { console.error(error.message); process.exit(1); });
child.on('exit', code => process.exit(code ?? 1));
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal));
