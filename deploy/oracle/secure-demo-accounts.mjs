import { randomBytes } from 'node:crypto';
import { writeFileSync } from 'node:fs';

if (process.getuid?.() !== 0) throw new Error('Run with sudo and the API environment file.');
const { createPool, withTransaction } = await import('/opt/glucotwin/source/services/api/db.mjs');
const { passwordHash, validPassword } = await import('/opt/glucotwin/source/services/api/lib.mjs');
const pool = createPool();
try {
  const changed = [];
  await withTransaction(pool, async (db) => {
    const { rows } = await db.query('SELECT id,password_hash FROM users WHERE id=ANY($1::text[]) FOR UPDATE',
      [['DR-001', 'DR-002', 'DR-003', 'DR-004', 'omar-hassan']]);
    for (const row of rows) {
      if (!validPassword('password', row.password_hash)) continue;
      const password = randomBytes(24).toString('base64url');
      changed.push({ id: row.id, password });
      await db.query('UPDATE users SET password_hash=$2 WHERE id=$1', [row.id, passwordHash(password)]);
    }
    // Write recovery credentials before committing the password changes.
    if (changed.length) writeFileSync(`/etc/glucotwin/demo-credentials-${Date.now()}.json`,
      JSON.stringify(changed, null, 2) + '\n', { mode: 0o600 });
  });
  console.log(`Replaced documented public passwords on ${changed.length} seeded demo accounts in the cloud copy. Other accounts were unchanged.`);
} finally {
  await pool.end();
}
