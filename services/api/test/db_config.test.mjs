import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { databaseSchema, databaseUrl, poolConfiguration } from '../db.mjs';
import {
  configuredCorsOrigin, configuredTokenSecret, linxDiagnosticEnabled, serverBinding,
} from '../runtime_config.mjs';

const certificate = '-----BEGIN CERTIFICATE-----\nTEST-ONLY-CERTIFICATE\n-----END CERTIFICATE-----';
const runtimeUrl = 'postgresql://glucotwin_app.project:runtime@aws-0-region.pooler.supabase.com:5432/postgres';
const migrationUrl = 'postgresql://postgres.project:migration@aws-0-region.pooler.supabase.com:5432/postgres';
const seedFile = fileURLToPath(new URL('../scripts/seed.mjs', import.meta.url));

test('local database configuration preserves Docker defaults', () => {
  const env = { DATABASE_MODE: 'local', DATABASE_URL: 'postgresql://glucotwin:local@127.0.0.1:5432/glucotwin' };
  const config = poolConfiguration({ env });
  assert.equal(databaseSchema(env), 'public');
  assert.equal(config.max, 10);
  assert.equal(config.connectionTimeoutMillis, 5_000);
  assert.equal(config.idleTimeoutMillis, 10_000);
  assert.equal(config.options, '-c search_path=public');
  assert.equal(config.ssl, undefined);
});

test('Supabase configuration uses separate URLs, verified TLS, private schema, and a three-connection pool', () => {
  const env = {
    DATABASE_MODE: 'supabase', DATABASE_URL: runtimeUrl, MIGRATION_DATABASE_URL: migrationUrl,
    SUPABASE_CA_CERT: certificate,
  };
  assert.equal(databaseUrl({ env }), runtimeUrl);
  assert.equal(databaseUrl({ env, migration: true }), migrationUrl);
  assert.equal(databaseSchema(env), 'glucotwin');
  const config = poolConfiguration({ env });
  assert.equal(config.max, 3);
  assert.equal(config.connectionTimeoutMillis, 10_000);
  assert.equal(config.idleTimeoutMillis, 30_000);
  assert.equal(config.options, '-c search_path=glucotwin,public');
  assert.deepEqual(config.ssl, { ca: `${certificate}\n`, rejectUnauthorized: true });
  assert.equal(config.keepAlive, true);
});

test('Supabase configuration rejects transaction pooling, missing CA, URL TLS overrides, and unsafe pool settings', () => {
  const base = { DATABASE_MODE: 'supabase', DATABASE_URL: runtimeUrl, MIGRATION_DATABASE_URL: migrationUrl, SUPABASE_CA_CERT: certificate };
  assert.throws(() => poolConfiguration({ env: { ...base, DATABASE_URL: runtimeUrl.replace(':5432/', ':6543/') } }), /port 5432/);
  assert.throws(() => poolConfiguration({ env: { ...base, SUPABASE_CA_CERT: '' } }), /PEM certificate/);
  assert.throws(() => poolConfiguration({ env: { ...base, DATABASE_URL: `${runtimeUrl}?sslmode=require` } }), /Remove sslmode/);
  assert.throws(() => poolConfiguration({ env: { ...base, DB_POOL_SIZE: '0' } }), /DB_POOL_SIZE/);
  assert.throws(() => poolConfiguration({ env: { ...base, DB_CONNECT_TIMEOUT_MS: 'forever' } }), /DB_CONNECT_TIMEOUT_MS/);
  assert.throws(() => poolConfiguration({ env: { ...base, DB_IDLE_TIMEOUT_MS: '999999' } }), /DB_IDLE_TIMEOUT_MS/);
});

test('hosted runtime requires persistent secrets and explicit CORS and binds Render PORT publicly', () => {
  const env = {
    NODE_ENV: 'production', DATABASE_MODE: 'supabase', PORT: '10000',
    TOKEN_SECRET: '0123456789abcdef0123456789abcdef', CORS_ORIGIN: 'https://app.example.test',
    LINX_UPLOAD_SAMPLE_LOG: '1', LINX_UPLOAD_DIAGNOSTICS: '1',
  };
  assert.deepEqual(serverBinding(env), { host: '0.0.0.0', port: 10_000 });
  assert.equal(configuredCorsOrigin(env), 'https://app.example.test');
  assert.equal(configuredTokenSecret(env).toString(), env.TOKEN_SECRET);
  assert.equal(linxDiagnosticEnabled('LINX_UPLOAD_SAMPLE_LOG', env), false);
  assert.equal(linxDiagnosticEnabled('LINX_UPLOAD_DIAGNOSTICS', env), false);
  assert.throws(() => configuredTokenSecret({ ...env, TOKEN_SECRET: '' }), /TOKEN_SECRET is required/);
  assert.throws(() => configuredTokenSecret({ ...env, TOKEN_SECRET: 'short' }), /at least 32 bytes/);
  assert.throws(() => configuredTokenSecret({ ...env, TOKEN_SECRET: 'replace-with-at-least-32-random-bytes' }), /generated value/);
  assert.throws(() => configuredCorsOrigin({ ...env, CORS_ORIGIN: '' }), /CORS_ORIGIN is required/);
  assert.throws(() => configuredCorsOrigin({ ...env, CORS_ORIGIN: '*' }), /must be explicit/);
});

test('development seeding is refused before any hosted database connection is attempted', () => {
  const result = spawnSync(process.execPath, [seedFile], {
    env: { ...process.env, DATABASE_MODE: 'supabase', DATABASE_URL: '', MIGRATION_DATABASE_URL: '' },
    encoding: 'utf8',
  });
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /Refusing to seed when DATABASE_MODE=supabase/);
  assert.doesNotMatch(result.stderr, /DATABASE_URL is required|MIGRATION_DATABASE_URL is required/);
});
