# CareLoop Frontend (Member 4)

React + Vite + Tailwind caregiver web app for **CareLoop**, designed for caregivers managing medicines for elderly patients using basic keypad phones.

## Quick Start (Standalone or Connected)

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

App runs on **http://localhost:5173** and reads the backend base URL from `VITE_API_URL` (default `http://localhost:8000`).

If the backend is offline or unreachable, the frontend automatically runs in **Mock Mode** using `src/mock.js` so every screen works end-to-end without a server.

## Available Scripts

| Command | Purpose |
| --- | --- |
| `npm install` | Install dependencies |
| `npm run dev` | Start Vite dev server on port `5173` |
| `npm run build` | Build production bundle into `dist/` |
| `npm run preview` | Preview production build on port `5173` |
| `npm test` | Run standalone contract & mock-mode smoke tests |

## Pages

- **Setup (`/setup`)**: Caregiver registers the elderly patient's keypad phone + caregiver alert contacts (`POST /patients`) or loads demo data (`POST /demo/seed`).
- **Upload (`/upload`)**: Camera/file prescription upload (`POST /prescriptions/upload`) with photo preview, mobile card steppers, low-confidence highlighting, and confirm (`POST /prescriptions/confirm`).
- **Today (`/today`)**: Caregiver view of today's doses (`GET /doses/today`), call-patient logging (`POST /doses/{id}/respond`), and a collapsible **Patient Keypad Phone Simulator** (`1` Taken, `2` Later, `3` Skip, `9` Unwell, `0` Voice prompt).
- **Caregiver (`/dashboard`)**: Escalation follow-ups (`L0`–`L3`), one-tap call & log outcome, missed doses, refill alerts (`GET /alerts`), adherence breakdown (`GET /doses/history`), event timeline (`GET /events`), demo speed (`POST /demo/speed`), and 5-second auto-refresh.
- **Savings (`/savings`)**: Brand-to-generic lookup (`GET /generic?brand=`) with one-tap chips for the patient's scheduled medicines and a monthly spend (`₹`) savings estimator.
