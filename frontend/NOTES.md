# CareLoop Frontend — Integration Notes & Assumptions

This document captures assumptions made where the cross-team contract was open, so `backend/` (Member 2) and `frontend/` (Member 4) integrate cleanly without edits.

## 1. Caregiver-First + Keypad-Phone Patient Model
- The web app (`frontend/`) is operated by the **caregiver** (setting up medicines, uploading prescriptions, monitoring alerts, and checking generic savings).
- The elderly patient is assumed to use a **basic keypad phone** (receiving voice/SMS reminders and replying by keypad or phone call).
- Because the backend contract has no `GET /patients` endpoint, `src/storage.js` caches the active `patient_id`, patient name, phone number, preferred language, and caregiver contact info in `localStorage` so **Call Patient (`tel:...`)** buttons work on `Today.jsx` and `Dashboard.jsx`.

## 2. Optional Patient Telegram ID for Keypad Phones (`Setup.jsx`)
- `POST /patients` still receives the exact contract payload `{ name, language, telegram_chat_id, phone, caregiver: { name, telegram_chat_id, phone } }`.
- When "Patient uses a basic keypad phone" is checked, `telegram_chat_id` is sent as `""` if left blank, and `phone` is required.

## 3. Multipart Upload & Food-Timing Metadata (`Upload.jsx`)
- `POST /prescriptions/upload` sends `multipart/form-data` with `file` and `patient_id`.
- `times` (`["HH:MM", ...]`) is validated as 24-hour `HH:MM` values; on mobile cards, caregivers can toggle quick preset times and adjust `duration_days` / `quantity_total` with `− / +` steppers.
- Rows with `confidence < 0.8` are highlighted in amber so caregivers verify uncertain OCR extractions.
- Upon `POST /prescriptions/confirm`, `src/storage.js` caches `{ medicine_name -> food_timing }` locally so `Today.jsx` can display `Before Food` / `After Food` / `With Food` badges without altering `GET /doses/today`.

## 4. `USE_MOCK` & Backend Reachability (`src/api.js`)
- `src/api.js` exports `USE_MOCK` (default `true` until `GET /health` succeeds) and routes all 12 contract functions to `src/mock.js` when the backend is unreachable.
- HTTP 4xx/5xx responses from a live backend throw real errors instead of silently falling back to mock data.

## 5. Keypad Simulator & Post-Agent Follow-Up (`Today.jsx`, `Dashboard.jsx`)
- `Today.jsx` includes a collapsible **Simulate Patient Keypad Phone (Demo)** panel (`KeypadSimulator.jsx`) that maps keypad digits `1` (`taken`), `2` (`later`), `3` (`skipped`), `9` (`unwell`) directly to `POST /doses/{id}/respond` with descriptive `raw_text`, plus `0` for browser voice readout (`window.speechSynthesis`).
- `Dashboard.jsx` shows each active/missed dose's latest escalation stage (`L0`–`L3` from `GET /events`) and lets the caregiver call the patient (`tel:...`) and log the call outcome directly via `POST /doses/{id}/respond`.
- In Mock Mode, `Demo Escalation Speed` (`10x` / `60x`) or **Simulate Next Escalation (L0→L3)** steps pending doses through `L0 -> L1 -> L2 -> L3` automatically so the 5-second auto-refresh can be demonstrated offline.

## 6. Medical Disclaimer
- Every screen renders the persistent footer: `"Not a substitute for a doctor."` (`Disclaimer.jsx`), and no medical advice or diagnosis is generated.
