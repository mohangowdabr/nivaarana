# CareLoop AI Package (`ai/`) — Member 1

> **Disclaimer:** Not a substitute for a doctor. CareLoop does not give medical advice; it only extracts schedule fields for reminders and reports patient responses.

## Structure
- `ai/__init__.py` — Package exports
- `ai/api.py` — Exact public contract:
  - `extract_prescription(file_bytes: bytes, mime_type: str) -> list[dict]`
  - `interpret_reply(text: str, language: str) -> str`
  - `predict_refill(medicine: dict, start_date: str) -> str`
- `ai/extractor.py` — Vision/text LLM extraction, Medicine JSON validation, 1 retry on bad JSON, fallback to `mock.py`
- `ai/interpreter.py` — Keyword-first classifier for English, Hindi (Devanagari + Hinglish), and Kannada (script + Kanglish), with LLM fallback
- `ai/refill.py` — Runs-out ISO date calculation from `quantity_total`, `frequency_per_day`, and `start_date`
- `ai/prompts.py` — Centralized prompt templates
- `ai/llm_client.py` — Shared `.env` loader and stdlib HTTP client (supports Gemini and OpenAI keys)
- `ai/mock.py` — Deterministic mock medicines when `LLM_API_KEY` is missing or an API call fails
- `ai/samples/` — 6 sample prescriptions + `expected.json`
- `ai/eval.py` — Sample evaluation script printing field-level accuracy

## Setup
From the parent `careloop/` directory:

```bash
pip install -r ai/requirements.txt
```

Set `LLM_API_KEY` in the shared `.env` or shell environment (optional; without it, `ai` runs cleanly in mock fallback mode):

```bash
export LLM_API_KEY="your-api-key"
```

## Exact Run & Test Commands
Run from the `careloop/` root directory:

1. **Run unit tests (works offline without `LLM_API_KEY`):**
   ```bash
   python3 -m unittest ai.test_ai -v
   ```

2. **Run sample evaluation (prints field-level accuracy):**
   ```bash
   python3 -m ai.eval
   ```

3. **Smoke-test the exact backend import contract:**
   ```bash
   python3 -c "from ai.api import extract_prescription, interpret_reply, predict_refill; print(extract_prescription(b'demo', 'image/jpeg')); print(interpret_reply('हाँ ले लिया', 'hi')); print(predict_refill({'quantity_total': 60, 'frequency_per_day': 2}, '2026-12-01'))"
   ```

4. **Run standalone interactive localhost demo (port `8001` to avoid conflicts with backend `8000` and frontend `5173`):**
   ```bash
   python3 -m ai.demo_server
   ```
   Then open `http://127.0.0.1:8001` in your browser.
