"""Standalone Telegram Bot message helper for CareLoop AI.

Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from environment / .env, or from
local settings file ai/.telegram_settings.json (never hardcoded).

Usage:
    TELEGRAM_BOT_TOKEN="..." python3 -m ai.telegram_helper --updates
    TELEGRAM_BOT_TOKEN="..." python3 -m ai.telegram_helper --chat-id 123456 --text "Time to take Metformin 500mg"

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from ai.llm_client import load_env_if_needed

DEFAULT_TELEGRAM_CONFIG_PATH = Path(__file__).resolve().parent / ".telegram_settings.json"


def get_telegram_config_path() -> Path:
    custom = os.getenv("AI_TELEGRAM_CONFIG_PATH", "").strip()
    return Path(custom) if custom else DEFAULT_TELEGRAM_CONFIG_PATH


def load_telegram_settings() -> dict:
    """Load locally saved Telegram settings from disk (if any)."""
    path = get_telegram_config_path()
    if not path.is_file():
        return {"token": "", "chat_id": ""}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {
            "token": str(data.get("token") or "").strip(),
            "chat_id": str(data.get("chat_id") or "").strip(),
        }
    except Exception:
        return {"token": "", "chat_id": ""}


def save_telegram_settings(token: str | None = None, chat_id: str | None = None) -> dict:
    """Save Telegram token / chat_id locally on disk only."""
    existing = load_telegram_settings()
    new_token = existing["token"] if token is None or not token.strip() else token.strip()
    new_chat_id = existing["chat_id"] if chat_id is None else str(chat_id).strip()
    payload = {"token": new_token, "chat_id": new_chat_id}
    path = get_telegram_config_path()
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def get_telegram_token() -> str:
    load_env_if_needed()
    env_tok = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if env_tok:
        return env_tok
    return load_telegram_settings().get("token", "")


def get_telegram_chat_id() -> str:
    load_env_if_needed()
    env_cid = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if env_cid:
        return env_cid
    return load_telegram_settings().get("chat_id", "")


def mask_token(token: str) -> str:
    if not token:
        return ""
    return f"...{token[-4:]}" if len(token) >= 4 else "****"


def send_telegram_message(chat_id: str, text: str, token: str | None = None) -> dict:
    """Send a Telegram message using Bot API sendMessage."""
    bot_token = (token or get_telegram_token()).strip()
    if not bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN is not set")
    target_chat = (str(chat_id).strip() or get_telegram_chat_id()).strip()
    if not target_chat:
        raise ValueError("chat_id is required")

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = json.dumps({"chat_id": target_chat, "text": text}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Telegram HTTP {exc.code}: {detail}") from exc


def get_bot_updates(token: str | None = None) -> list[dict]:
    """Fetch recent updates from Telegram getUpdates (to inspect user chat_id)."""
    bot_token = (token or get_telegram_token()).strip()
    if not bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN is not set")
    url = f"https://api.telegram.org/bot{bot_token}/getUpdates"
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Telegram HTTP {exc.code}: {detail}") from exc
    return list(data.get("result") or [])


def detect_latest_chat_id(token: str | None = None) -> dict | None:
    """Return latest chat_id and sender display name from getUpdates."""
    updates = get_bot_updates(token=token)
    for item in reversed(updates):
        msg = item.get("message") or item.get("edited_message") or item.get("callback_query", {}).get("message")
        if not isinstance(msg, dict):
            continue
        chat = msg.get("chat") or {}
        if "id" in chat:
            name = chat.get("first_name") or chat.get("username") or "Telegram User"
            return {"chat_id": str(chat["id"]), "name": str(name)}
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="CareLoop Telegram Bot helper")
    parser.add_argument("--chat-id", default=get_telegram_chat_id())
    parser.add_argument(
        "--text",
        default="CareLoop reminder: Time to take your medicine. (Not a substitute for a doctor.)",
    )
    parser.add_argument("--updates", action="store_true", help="Print recent getUpdates to find chat_id")
    args = parser.parse_args()

    if args.updates:
        updates = get_bot_updates()
        print(json.dumps(updates, indent=2))
        return

    res = send_telegram_message(args.chat_id, args.text)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
