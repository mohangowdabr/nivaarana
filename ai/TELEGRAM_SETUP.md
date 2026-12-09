# CareLoop Telegram Bot & Multi-Device Subdomain Setup Guide

> **Disclaimer:** Not a substitute for a doctor.

## 1. Telegram Bot Setup (Using `ai/telegram_helper.py`)

Never hardcode your bot token in source code. Put it in your `.env` file (or export it in your shell):

```env
TELEGRAM_BOT_TOKEN=<your-telegram-bot-token>
TELEGRAM_CHAT_ID=<your-telegram-user-id>
```

### Step-by-Step
1. Open Telegram and message `/start` to your bot so the bot is allowed to message your user ID.
2. Verify your user `chat_id` (optional):
   ```bash
   TELEGRAM_BOT_TOKEN="<your-telegram-bot-token>" ai/.venv/bin/python -m ai.telegram_helper --updates
   ```
3. Send a test reminder message:
   ```bash
   TELEGRAM_BOT_TOKEN="<your-telegram-bot-token>" ai/.venv/bin/python -m ai.telegram_helper \
     --chat-id "<your-telegram-user-id>" \
     --text "CareLoop: Time to take Metformin 500mg. (Not a substitute for a doctor.)"
   ```

---

## 2. Share Localhost Across Devices & Teammates (Subdomain)

`ai/demo_server.py` binds `0.0.0.0:8001` by default:

### Option A: Same Wi-Fi / LAN (Mobile, Tablet, Laptop)
1. Find your Mac's local IP: `ipconfig getifaddr en0`
2. Open `http://<your-mac-ip>:8001` on any phone, tablet, or laptop on the same Wi-Fi.

### Option B: Public Subdomain for Teammates Anywhere (`localtunnel` via `npx`)
With the server running on port `8001`, run this in a second terminal:
```bash
npx localtunnel --port 8001 --subdomain careloop-demo
```
This gives you a public HTTPS URL (`https://careloop-demo.loca.lt`) that works across all devices and networks.
*(If prompted on first visit, localtunnel asks for the host's public IP once as a tunnel password.)*
