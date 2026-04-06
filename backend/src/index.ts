import 'dotenv/config';
import express from 'express';
import cors from 'cors';

import authRouter from './routes/auth';
import playsRouter from './routes/plays';
import usersRouter from './routes/users';
import tripsRouter from './routes/trips';
import { authenticate } from './middleware/authenticate';

const app = express();
const PORT = process.env.PORT ?? 3000;

// ── Middleware ───────────────────────────────────────────────────────────────
app.use(cors({ origin: true, credentials: true }));
app.use(express.json());

// ── Public routes ────────────────────────────────────────────────────────────
app.use('/api/auth', authRouter);

// ── Protected routes (require valid access token) ────────────────────────────
app.use('/api/plays', authenticate, playsRouter);
app.use('/api/users', authenticate, usersRouter);
app.use('/api/trips', authenticate, tripsRouter);

// ── Health check ─────────────────────────────────────────────────────────────
app.get('/health', (_req, res) => res.json({ status: 'ok' }));

app.listen(PORT, () => {
  console.log(`SoundMap API running on port ${PORT}`);
});

export default app;
