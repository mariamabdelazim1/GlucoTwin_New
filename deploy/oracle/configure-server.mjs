import { randomBytes } from 'node:crypto';
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';

if (process.getuid?.() !== 0) throw new Error('Run this script with sudo.');
const [linxHost, apiHost] = process.argv.slice(2);
for (const host of [linxHost, apiHost]) {
  if (!host || !/^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$/i.test(host) || host.includes('..')) {
    throw new Error('Supply a LinX hostname and an API hostname, without scheme or path.');
  }
}
mkdirSync('/etc/glucotwin', { recursive: true, mode: 0o700 });
for (const name of ['api.env', 'postgres.env', 'hosts.env']) {
  if (existsSync(`/etc/glucotwin/${name}`)) throw new Error(`${name} already exists; refusing to replace deployment secrets.`);
}
const password = randomBytes(24).toString('hex');
const token = randomBytes(48).toString('hex');
writeFileSync('/etc/glucotwin/postgres.env',
  `POSTGRES_USER=glucotwin\nPOSTGRES_DB=glucotwin\nPOSTGRES_PASSWORD=${password}\n`, { mode: 0o600 });
writeFileSync('/etc/glucotwin/api.env', [
  `DATABASE_URL=postgresql://glucotwin:${password}@127.0.0.1:5432/glucotwin`,
  `TOKEN_SECRET=${token}`,
  'SYNC_HOST=127.0.0.1',
  'SYNC_PORT=8787',
  'LINX_TUNNEL_PORT=8788',
  `LINX_UPLOAD_BASE_URL=https://${linxHost}`,
  'CORS_ORIGIN=http://127.0.0.1:5173',
  'LINX_UPLOAD_SAMPLE_LOG=0',
  'LINX_UPLOAD_DIAGNOSTICS=0',
  '',
].join('\n'), { mode: 0o600 });
writeFileSync('/etc/glucotwin/hosts.env', `LINX_HOST=${linxHost}\nAPI_HOST=${apiHost}\n`, { mode: 0o600 });
console.log('Created root-only deployment environment files. No existing secrets were replaced.');
