const portPattern = /^\d+$/;

export function hostedRuntime(env = process.env) {
  return env.NODE_ENV === 'production' || String(env.DATABASE_MODE || '').toLowerCase() === 'supabase';
}

function portValue(raw, name) {
  if (!portPattern.test(String(raw))) throw new Error(`${name} must be an integer from 1 to 65535`);
  const value = Number(raw);
  if (!Number.isSafeInteger(value) || value < 1 || value > 65_535) {
    throw new Error(`${name} must be an integer from 1 to 65535`);
  }
  return value;
}

export function serverBinding(env = process.env) {
  const hosted = hostedRuntime(env);
  const portName = env.PORT ? 'PORT' : 'SYNC_PORT';
  const port = portValue(env.PORT || env.SYNC_PORT || '8787', portName);
  return { port, host: hosted ? '0.0.0.0' : (env.SYNC_HOST || '127.0.0.1') };
}

export function configuredCorsOrigin(env = process.env) {
  const value = env.CORS_ORIGIN?.trim();
  if (!value) {
    if (hostedRuntime(env)) throw new Error('CORS_ORIGIN is required in hosted mode');
    return '*';
  }
  if (hostedRuntime(env) && value === '*') throw new Error('CORS_ORIGIN must be explicit in hosted mode');
  if (value === '*') return value;
  let url;
  try { url = new URL(value); }
  catch { throw new Error('CORS_ORIGIN must be an HTTP(S) origin'); }
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
    throw new Error('CORS_ORIGIN must be an HTTP(S) origin with no path, query, credentials, or fragment');
  }
  return url.origin;
}

export function configuredTokenSecret(env = process.env) {
  const value = env.TOKEN_SECRET;
  if (!value) {
    if (hostedRuntime(env)) throw new Error('TOKEN_SECRET is required in hosted mode');
    return null;
  }
  if (hostedRuntime(env) && (Buffer.byteLength(value) < 32 || value === 'replace-with-at-least-32-random-bytes')) {
    throw new Error('TOKEN_SECRET must be a generated value containing at least 32 bytes in hosted mode');
  }
  return Buffer.from(value);
}

export function linxDiagnosticEnabled(name, env = process.env) {
  return !hostedRuntime(env) && env[name] === '1';
}
