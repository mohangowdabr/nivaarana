"""Shared LLM HTTP client and environment loader for CareLoop AI.

Uses Python standard library (urllib) so the package works cleanly without
heavy SDK dependencies. Supports Google Gemini and OpenAI keys via LLM_API_KEY.

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import urllib.error
import urllib.request
from pathlib import Path

logger = logging.getLogger(__name__)

_ENV_LOADED = False


def load_env_if_needed() -> None:
    """Load environment variables from .env if LLM_API_KEY is not already set."""
    global _ENV_LOADED
    if _ENV_LOADED or os.getenv("LLM_API_KEY"):
        _ENV_LOADED = True
        return

    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv()
        if not os.getenv("LLM_API_KEY"):
            parent_env = Path(__file__).resolve().parent.parent / ".env"
            if parent_env.is_file():
                load_dotenv(parent_env)
        _ENV_LOADED = True
        return
    except ImportError:
        pass

    candidate_paths = [
        Path.cwd() / ".env",
        Path(__file__).resolve().parent / ".env",
        Path(__file__).resolve().parent.parent / ".env",
    ]
    for env_path in candidate_paths:
        if not env_path.is_file():
            continue
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
        except OSError as exc:
            logger.warning("Could not read %s: %s", env_path, exc)
    _ENV_LOADED = True


def get_llm_api_key() -> str:
    """Return LLM_API_KEY from environment (or empty string if missing)."""
    load_env_if_needed()
    return os.getenv("LLM_API_KEY", "").strip()


def _detect_provider(api_key: str) -> str:
    """Infer LLM provider from key prefix; default to gemini."""
    if api_key.startswith("sk-"):
        return "openai"
    return "gemini"


def _post_json(url: str, payload: dict, headers: dict[str, str], timeout: int = 45) -> dict:
    """Send an HTTP POST JSON request and return the parsed JSON response."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"HTTP {exc.code} from LLM API: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error calling LLM API: {exc.reason}") from exc


def call_llm(
    system_prompt: str,
    user_prompt: str,
    file_bytes: bytes | None = None,
    mime_type: str | None = None,
    timeout: int = 45,
) -> str:
    """Call the configured vision/text LLM and return raw text output."""
    api_key = get_llm_api_key()
    if not api_key:
        raise ValueError("LLM_API_KEY is not set")

    provider = _detect_provider(api_key)
    if provider == "openai":
        return _call_openai(api_key, system_prompt, user_prompt, file_bytes, mime_type, timeout)
    return _call_gemini(api_key, system_prompt, user_prompt, file_bytes, mime_type, timeout)


def _call_gemini(
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    file_bytes: bytes | None,
    mime_type: str | None,
    timeout: int,
) -> str:
    model = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )

    parts: list[dict] = [{"text": user_prompt}]
    if file_bytes and mime_type:
        if mime_type.startswith("text/"):
            decoded = file_bytes.decode("utf-8", errors="replace")
            parts.append({"text": f"\nPrescription text:\n{decoded}"})
        else:
            b64 = base64.b64encode(file_bytes).decode("ascii")
            parts.append({"inlineData": {"mimeType": mime_type, "data": b64}})

    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": 0.1},
    }
    headers = {"Content-Type": "application/json"}
    resp = _post_json(url, payload, headers, timeout=timeout)

    candidates = resp.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Gemini returned no candidates: {resp}")
    content_parts = candidates[0].get("content", {}).get("parts", [])
    text_chunks = [p.get("text", "") for p in content_parts if "text" in p]
    result = "".join(text_chunks).strip()
    if not result:
        raise RuntimeError("Gemini returned empty text")
    return result


def _call_openai(
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    file_bytes: bytes | None,
    mime_type: str | None,
    timeout: int,
) -> str:
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    url = "https://api.openai.com/v1/chat/completions"

    user_content: str | list[dict]
    if file_bytes and mime_type:
        if mime_type.startswith("text/"):
            decoded = file_bytes.decode("utf-8", errors="replace")
            user_content = f"{user_prompt}\n\nPrescription text:\n{decoded}"
        elif mime_type.startswith("image/"):
            b64 = base64.b64encode(file_bytes).decode("ascii")
            user_content = [
                {"type": "text", "text": user_prompt},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                },
            ]
        else:
            raise ValueError(f"OpenAI vision endpoint does not support mime_type={mime_type}")
    else:
        user_content = user_prompt

    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    resp = _post_json(url, payload, headers, timeout=timeout)
    choices = resp.get("choices") or []
    if not choices:
        raise RuntimeError(f"OpenAI returned no choices: {resp}")
    result = (choices[0].get("message", {}).get("content") or "").strip()
    if not result:
        raise RuntimeError("OpenAI returned empty content")
    return result
