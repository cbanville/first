/**
 * Simple migration runner — reads schema.sql and executes it.
 * Usage: npm run db:migrate
 */
import 'dotenv/config';
import fs from 'fs';
import path from 'path';
import { pool } from './index';

async function migrate() {
  const sql = fs.readFileSync(path.join(__dirname, 'schema.sql'), 'utf8');
  console.log('Running migrations…');
  await pool.query(sql);
  console.log('Done.');
  await pool.end();
}

migrate().catch((err) => {
  console.error('Migration failed:', err);
  process.exit(1);
});
