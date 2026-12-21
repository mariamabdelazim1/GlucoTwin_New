import { readdir, readFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createPool, databaseMode, databaseSchema, databaseUrl } from '../db.mjs';
import { hardenSchemaObjects } from '../migration_security.mjs';

const directory = join(dirname(fileURLToPath(import.meta.url)), '..', 'migrations');
const useTest = process.argv.includes('--test');
const supabaseRehearsal = process.argv.includes('--supabase-rehearsal');
const through = process.argv.find((argument) => argument.startsWith('--through='))?.slice('--through='.length);
const mode = databaseMode();
const schema = databaseSchema();
const quotedSchema = `"${schema}"`;
const connectionString = databaseUrl({ test: useTest, migration: !useTest });
if (supabaseRehearsal) {
  const url = new URL(connectionString);
  if (mode !== 'local' || schema !== 'glucotwin' || !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname) ||
      !url.pathname.includes('_test')) {
    throw new Error('--supabase-rehearsal requires local mode, the glucotwin schema, a loopback host, and a `_test` database');
  }
}
const supabaseSecurity = mode === 'supabase' || supabaseRehearsal;
const pool = createPool({
  connectionString,
  migration: !useTest,
});

try {
  if (schema !== 'public') await pool.query(`CREATE SCHEMA IF NOT EXISTS ${quotedSchema}`);
  await pool.query(`CREATE TABLE IF NOT EXISTS ${quotedSchema}.schema_migrations (
    version text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
  )`);
  const applied = new Set((await pool.query(`SELECT version FROM ${quotedSchema}.schema_migrations`)).rows.map((row) => row.version));
  let files = (await readdir(directory)).filter((name) => /^\d+.*\.sql$/.test(name)).sort();
  if (through) {
    const index = files.indexOf(through);
    if (index < 0) throw new Error(`Unknown migration requested by --through: ${through}`);
    files = files.slice(0, index + 1);
  }
  for (const file of files) {
    if (applied.has(file)) continue;
    const sql = await readFile(join(directory, file), 'utf8');
    const client = await pool.connect();
    try {
      await client.query('BEGIN');
      await client.query(`SET LOCAL search_path TO ${quotedSchema}, public`);
      await client.query("SELECT set_config('glucotwin.supabase_mode', $1, true)", [supabaseSecurity ? 'on' : 'off']);
      await client.query(sql);
      if (supabaseSecurity) await hardenSchemaObjects(client, schema);
      await client.query(`INSERT INTO ${quotedSchema}.schema_migrations(version) VALUES ($1) ON CONFLICT DO NOTHING`, [file]);
      await client.query('COMMIT');
      console.log(`Applied migration ${file}`);
    } catch (error) {
      await client.query('ROLLBACK');
      throw error;
    } finally {
      client.release();
    }
  }
  console.log('Database migrations are current');
} finally {
  await pool.end();
}

