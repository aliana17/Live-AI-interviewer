import { readFileSync } from 'node:fs';
import { createServer } from 'node:https';
import { fileURLToPath } from 'node:url';
import next from 'next';
const root = fileURLToPath(new URL('../', import.meta.url));
const port = Number(process.env.PORT || 3000);
const app = next({ dev: false, dir: root, hostname: 'localhost', port });
await app.prepare();
const server = createServer({ minVersion: 'TLSv1.2', key: readFileSync(new URL('../certificates/localhost-key.pem', import.meta.url)),
  cert: readFileSync(new URL('../certificates/localhost.pem', import.meta.url)) }, app.getRequestHandler());
server.listen(port, 'localhost', () => console.log(`Interview Coach: https://localhost:${port}`));
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => server.close(() => process.exit(0)));
