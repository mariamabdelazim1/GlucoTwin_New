import { createServer, request } from 'node:http';
import { linxUploadRoute } from '../linx_upload.mjs';

const port = Number(process.env.LINX_TUNNEL_PORT || 8788);
const apiPort = Number(process.env.SYNC_PORT || 8787);

createServer((incoming, outgoing) => {
  let url;
  try { url = new URL(incoming.url, 'http://localhost'); }
  catch { outgoing.writeHead(400).end(); return; }
  const route = linxUploadRoute(incoming.method, url.pathname);
  if (!route) {
    const family = url.pathname.match(/^\/api\/v[1-3](?=\/|$)/)?.[0] ?? 'other path';
    console.log(`LinX proxy returned 404 for ${incoming.method} ${family}`);
    outgoing.writeHead(404).end();
    return;
  }
  const headers = {};
  for (const name of ['api-secret', 'content-length', 'content-type']) {
    if (incoming.headers[name] !== undefined) headers[name] = incoming.headers[name];
  }
  const api = request({ hostname: '127.0.0.1', port: apiPort, method: incoming.method, path: url.pathname, headers }, (response) => {
    const diagnostic = response.headers['x-linx-diagnostic'];
    console.log(`LinX ${route} returned ${response.statusCode}${diagnostic ? ` (${diagnostic})` : ''}`);
    outgoing.writeHead(response.statusCode, { 'Content-Type': 'application/json' });
    response.pipe(outgoing);
  });
  api.on('error', () => {
    if (outgoing.headersSent) outgoing.destroy();
    else outgoing.writeHead(502).end();
  });
  outgoing.on('close', () => api.destroy());
  incoming.pipe(api);
}).listen(port, '127.0.0.1', () => console.log(`LinX upload proxy listening on 127.0.0.1:${port}`));
