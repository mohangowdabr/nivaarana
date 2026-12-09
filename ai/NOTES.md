# CareLoop AI (`ai/`) — Assumptions & Notes

> **Disclaimer:** Not a substitute for a doctor. Do not give medical advice; only remind and report.

1. **Package Init Filename (`ai/__init__.py`)**
   - The spec text contained `ai/_init_.py` (single underscores). Standard Python requires `ai/__init__.py` (double underscores) for `from ai.api import ...` to resolve as a package. Created `ai/__init__.py`.

2. **LLM Provider via `LLM_API_KEY`**
   - Because only `LLM_API_KEY` is defined in the shared `.env` contract (no provider variable), `ai/llm_client.py` auto-detects OpenAI keys (`sk-...` -> `gpt-4o-mini`) and defaults all other keys (e.g., Google AI Studio `AIza...` / `AQ....`) to Gemini (`gemini-3.5-flash-lite`).
   - Uses Python's standard library `urllib.request` so the package works even in minimal environments without installing extra HTTP/LLM SDKs.

3. **Supported `mime_type` Inputs**
   - `extract_prescription` supports image MIME types (`image/jpeg`, `image/png`, `image/webp`), `application/pdf` (via Gemini inlineData), and `text/plain` (used by text stand-ins in `ai/samples/`).

4. **Unreadable Fields & Confidence**
   - To satisfy `"Unreadable fields should have low confidence, never guessed values"` while strictly preserving the Medicine JSON schema:
     - Unreadable strings (`name`, `strength`, `dose_per_intake`) default to `""`.
     - Unreadable ints (`frequency_per_day`, `duration_days`, `quantity_total`) default to `0`.
     - Unreadable `times` defaults to `[]`; unclear `food_timing` defaults to `"any"`.
     - `confidence` is capped (`<= 0.25` if `name` is unreadable, `<= 0.40` if 2+ fields are unreadable).

5. **`predict_refill` Formula**
   - Computes `days_supply = quantity_total // frequency_per_day` and returns `(parsed_start_date + timedelta(days=days_supply)).isoformat()`.
   - If `frequency_per_day <= 0`, falls back to `len(medicine["times"])`. If `quantity_total <= 0`, falls back to `duration_days`. Invalid `start_date` defaults to `date.today()`.

6. **Reply Interpreter Precedence**
   - Rule checks run in safety-first order: `unwell` -> `later` -> `skipped` (including negations like `"not taken"`, `"nahi li"`, `"tegedukondilla"`) -> `taken` -> `unclear` (LLM fallback only when `unclear` and `LLM_API_KEY` is set).

7. **Standalone Localhost Demo (`ai/demo_server.py`)**
   - Runs on `127.0.0.1:8001` by default (instead of `8000` or `5173`) so it does not collide with Member 2's backend (`8000`) or Member 4's frontend (`5173`). Uses stdlib `http.server` + `sqlite3` (`ai/careloop_ai.db`, overridable via `AI_DB_PATH`) with zero external frameworks.
   - Refill alerts store parsed medicines in SQLite table `refills` and expose `GET /api/refill-alerts` (`days_left <= 7`) plus Schedule H/H1 `"Rx required"` tagging.
