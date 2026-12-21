const identifierPattern = /^[a-z_][a-z0-9_]*$/;
const restrictedRoles = ['anon', 'authenticated', 'service_role'];

export async function hardenSchemaObjects(db, schema) {
  if (!identifierPattern.test(schema)) throw new Error('Cannot harden objects in an invalid schema');
  const quotedSchema = `"${schema}"`;
  const roleNames = ['glucotwin_app', ...restrictedRoles];
  const existingRoles = new Set((await db.query(
    'SELECT rolname FROM pg_roles WHERE rolname=ANY($1::text[])', [roleNames]
  )).rows.map((row) => row.rolname));

  await db.query(`REVOKE ALL ON ALL TABLES IN SCHEMA ${quotedSchema} FROM PUBLIC`);
  await db.query(`REVOKE ALL ON ALL SEQUENCES IN SCHEMA ${quotedSchema} FROM PUBLIC`);
  await db.query(`REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA ${quotedSchema} FROM PUBLIC`);
  for (const role of restrictedRoles) {
    if (!existingRoles.has(role)) continue;
    await db.query(`REVOKE ALL ON ALL TABLES IN SCHEMA ${quotedSchema} FROM "${role}"`);
    await db.query(`REVOKE ALL ON ALL SEQUENCES IN SCHEMA ${quotedSchema} FROM "${role}"`);
    await db.query(`REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA ${quotedSchema} FROM "${role}"`);
  }

  if (existingRoles.has('glucotwin_app')) {
    const tables = await db.query(`SELECT c.relname, format('%I.%I', n.nspname, c.relname) AS identity
      FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname=$1 AND c.relkind IN ('r','p') ORDER BY c.relname`, [schema]);
    for (const row of tables.rows) {
      const table = row.identity;
      await db.query(`ALTER TABLE ${table} ENABLE ROW LEVEL SECURITY`);
      await db.query(`REVOKE ALL ON TABLE ${table} FROM glucotwin_app`);
      if (row.relname === 'schema_migrations') continue;
      await db.query(`GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE ${table} TO glucotwin_app`);
      const policy = await db.query(`SELECT 1 FROM pg_policies
        WHERE schemaname=$1 AND tablename=$2 AND policyname='glucotwin_app_server_access'`, [schema, row.relname]);
      if (!policy.rowCount) {
        await db.query(`CREATE POLICY glucotwin_app_server_access ON ${table}
          FOR ALL TO glucotwin_app USING (true) WITH CHECK (true)`);
      }
    }
    await db.query(`REVOKE ALL ON ALL SEQUENCES IN SCHEMA ${quotedSchema} FROM glucotwin_app`);
    await db.query(`GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA ${quotedSchema} TO glucotwin_app`);
    await db.query(`REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA ${quotedSchema} FROM glucotwin_app`);
  }

  const functions = await db.query(`SELECT format('%I.%I(%s)', n.nspname, p.proname,
      pg_get_function_identity_arguments(p.oid)) AS identity
    FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname=$1`, [schema]);
  for (const row of functions.rows) {
    await db.query(`ALTER FUNCTION ${row.identity} SET search_path TO ${quotedSchema}, pg_temp`);
  }
}
