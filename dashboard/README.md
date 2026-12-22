# ClinicAI Admin Dashboard (React + TypeScript + Vite)

Bilingual (English / हिंदी) admin panel for clinic staff, owners and platform admins.
Panels follow `docs/10 §10.4`: Overview, Live Calls, Appointments, Patient Lookup
(with full call + appointment history + change trail), Call Logs, Handoff Queue,
Analytics, and Settings.

## Run locally

```bash
# Terminal 1 — API (from repo root)
python -m uvicorn src.app.main:app --reload

# Terminal 2 — dashboard
cd dashboard
npm install
npm run dev        # http://127.0.0.1:5173
```

Vite proxies `/v1` and `/health` to `http://127.0.0.1:8000` (see `vite.config.ts`).
For production: `npm run build` → serve `dist/` behind your gateway.

## Notes
- `npm install` and `dist/` are gitignored.
- Language toggle switches all UI labels; patient voice language is stored per call.
- Recording playback is intentionally omitted until consent gating is wired to object storage (doc 10 §10.7).
