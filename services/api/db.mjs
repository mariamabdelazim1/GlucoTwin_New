import pg from 'pg';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const { Pool } = pg;
const rootEnvironment = fileURLToPath(new URL('../../.env', import.meta.url));
if (existsSync(rootEnvironment) && typeof process.loadEnvFile === 'function') process.loadEnvFile(rootEnvironment);

const identifierPattern = /^[a-z_][a-z0-9_]*$/;
const tlsQueryParameters = ['sslmode', 'sslcert', 'sslkey', 'sslrootcert', 'options'];

export function databaseMode(env = process.env) {
  const mode = String(env.DATABASE_MODE || 'local').trim().toLowerCase();
  if (!['local', 'supabase'].includes(mode)) throw new Error('DATABASE_MODE must be `local` or `supabase`');
  return mode;
}

export function databaseSchema(env = process.env) {
  const mode = databaseMode(env);
  const schema = String(env.DATABASE_SCHEMA || (mode === 'supabase' ? 'glucotwin' : 'public')).trim();
  if (!identifierPattern.test(schema)) throw new Error('DATABASE_SCHEMA must be a lowercase PostgreSQL identifier');
  if (mode === 'supabase' && schema !== 'glucotwin') {
    throw new Error('Supabase mode requires DATABASE_SCHEMA=glucotwin');
  }
  return schema;
}

export function databaseUrl({ test = false, migration = false, env = process.env } = {}) {
  const mode = databaseMode(env);
  let name;
  if (test) name = 'TEST_DATABASE_URL';
  else if (migration && mode === 'supabase') name = 'MIGRATION_DATABASE_URL';
  else if (migration && env.MIGRATION_DATABASE_URL) name = 'MIGRATION_DATABASE_URL';
  else name = 'DATABASE_URL';
  const value = env[name];
  if (!value) throw new Error(`${name} is required; PostgreSQL persistence has no JSON fallback`);
  let parsed;
  try { parsed = new URL(value); }
  catch { throw new Error(`${name} must be a valid PostgreSQL connection URL`); }
  if (!['postgres:', 'postgresql:'].includes(parsed.protocol)) throw new Error(`${name} must use postgresql://`);
  if (test && !parsed.pathname.includes('_test')) {
    throw new Error('TEST_DATABASE_URL must name a dedicated database containing `_test`');
  }
  return value;
}

function integerSetting(env, name, fallback, { minimum, maximum }) {
  const raw = env[name];
  if (raw === undefined || raw === '') return fallback;
  if (!/^\d+$/.test(String(raw))) throw new Error(`${name} must be an integer between ${minimum} and ${maximum}`);
  const value = Number(raw);
  if (!Number.isSafeInteger(value) || value < minimum || value > maximum) {
    throw new Error(`${name} must be an integer between ${minimum} and ${maximum}`);
  }
  return value;
}

function supabaseCertificate(env) {
  const inline = env.SUPABASE_CA_CERT?.replace(/\\n/g, '\n').trim();
  const path = env.SUPABASE_CA_CERT_PATH?.trim();
  if (inline && path) throw new Error('Set only one of SUPABASE_CA_CERT and SUPABASE_CA_CERT_PATH');
  let certificate = inline;
  if (path) {
    try { certificate = readFileSync(path, 'utf8').trim(); }
    catch { throw new Error('SUPABASE_CA_CERT_PATH could not be read'); }
  }
  if (!certificate || !certificate.includes('-----BEGIN CERTIFICATE-----') || !certificate.includes('-----END CERTIFICATE-----')) {
    throw new Error('Supabase mode requires a PEM certificate in SUPABASE_CA_CERT or SUPABASE_CA_CERT_PATH');
  }
  return `${certificate}\n`;
}

export function poolConfiguration({
  test = false,
  migration = false,
  connectionString,
  env = process.env,
} = {}) {
  connectionString ||= databaseUrl({ test, migration, env });
  const mode = databaseMode(env);
  const schema = databaseSchema(env);
  const parsed = new URL(connectionString);
  const config = {
    connectionString,
    max: integerSetting(env, 'DB_POOL_SIZE', mode === 'supabase' ? 3 : 10, { minimum: 1, maximum: 20 }),
    connectionTimeoutMillis: integerSetting(env, 'DB_CONNECT_TIMEOUT_MS', mode === 'supabase' ? 10_000 : 5_000,
      { minimum: 100, maximum: 60_000 }),
    idleTimeoutMillis: integerSetting(env, 'DB_IDLE_TIMEOUT_MS', mode === 'supabase' ? 30_000 : 10_000,
      { minimum: 1_000, maximum: 300_000 }),
    application_name: migration ? 'glucotwin-migrations' : 'glucotwin-api',
  };
  if (!parsed.searchParams.has('options')) {
    config.options = schema === 'public' ? '-c search_path=public' : `-c search_path=${schema},public`;
  }
  if (mode === 'supabase') {
    if (parsed.port !== '5432') throw new Error('Supabase Session Pooler URLs must use port 5432');
    if (!parsed.hostname.endsWith('.pooler.supabase.com')) {
      throw new Error('Supabase mode requires the Session Pooler hostname copied from the Supabase Connect dialog');
    }
    for (const parameter of tlsQueryParameters) {
      if (parsed.searchParams.has(parameter)) {
        throw new Error(`Remove ${parameter} from the Supabase URL; TLS and search_path are configured explicitly`);
      }
    }
    config.ssl = { ca: supabaseCertificate(env), rejectUnauthorized: true };
    config.keepAlive = true;
  }
  return config;
}

export function createPool(options = {}) {
  const pool = new Pool(poolConfiguration(options));
  pool.on('error', (error) => console.error('Unexpected PostgreSQL pool error:', error.message));
  return pool;
}

export async function withTransaction(pool, callback) {
  const client = await pool.connect();
  try {
    await client.query('BEGIN');
    const result = await callback(client);
    await client.query('COMMIT');
    return result;
  } catch (error) {
    await client.query('ROLLBACK');
    throw error;
  } finally {
    client.release();
  }
}

export async function assertDatabaseReady(pool) {
  await pool.query('SELECT 1');
  const result = await pool.query("SELECT to_regclass('users') AS users_table");
  if (!result.rows[0].users_table) {
    throw new Error('Database is reachable but migrations are missing; run npm run db:migrate');
  }
}

