import { createRealtime, rawSql } from '@neon/realtime/server';
import { createRealtimeClient } from '@neon/realtime/client';
import { Client } from 'pg';

const dbUrl = process.env.DATABASE_URL;
const realtimeUrl = process.env.NEON_REALTIME_URL;
const realtimeSecret = process.env.NEON_REALTIME_SECRET;

if (!dbUrl || !realtimeUrl || !realtimeSecret) {
  console.error('Missing required env vars (DATABASE_URL, NEON_REALTIME_URL, NEON_REALTIME_SECRET)');
  process.exit(1);
}

const pgClient = new Client({ connectionString: dbUrl, ssl: { rejectUnauthorized: false } });
await pgClient.connect();

// 1. Create a small table with a primary key (non-destructive)
await pgClient.query(`
  CREATE TABLE IF NOT EXISTS realtime_demo_events (
    id SERIAL PRIMARY KEY,
    message TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
  )
`);

// 2. Seal the query on the server
const realtime = createRealtime({ secret: realtimeSecret, db: 'neondb' });
const sealedQuery = await realtime.seal({
  query: rawSql('SELECT id, message, created_at FROM realtime_demo_events ORDER BY id DESC LIMIT 10', [])
});

// 3. Subscribe on the client
const client = createRealtimeClient({ url: realtimeUrl });
const testMessage = `HIT Dashboard Live Event @ ${new Date().toISOString()}`;

let initialReceived = false;
await new Promise((resolve, reject) => {
  const timeout = setTimeout(() => reject(new Error('Timed out waiting for live query update')), 15000);

  const sub = client.subscribe(sealedQuery);
  sub.onUpdate(async () => {
    const snap = sub.getSnapshot();
    const rows = snap?.rows ?? [];
    console.log('onUpdate:', snap?.status, 'rows:', rows.length);
    if (!initialReceived && snap?.status === 'live') {
      initialReceived = true;
      console.log('Initial live snapshot received:', rows.length, 'row(s)');
      // 4. Insert a real row into Postgres
      await pgClient.query('INSERT INTO realtime_demo_events (message) VALUES ($1)', [testMessage]);
    } else if (initialReceived) {
      const match = rows.find((r) => r.message === testMessage);
      if (match) {
        console.log('Live update received by subscriber:', match);
        clearTimeout(timeout);
        sub.unsubscribe();
        resolve();
      }
    }
  });
  sub.onStateChange((state) => {
    if (state?.status === 'error') {
      console.error('Realtime error:', state.error);
      clearTimeout(timeout);
      reject(state.error);
    }
  });
});

await pgClient.end();
process.exit(0);
