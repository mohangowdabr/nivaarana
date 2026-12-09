# Nivaaran — AWS Deployment Requirements & Guide

> **Disclaimer:** Not a substitute for a doctor. Nivaaran reminds and reports schedules only.

Nivaaran is packaged as a **single unified web service** (`backend.server` on port `8000` / `$PORT`) that serves both the built React + GSAP frontend (`frontend/dist`) and all REST + AI endpoints from one origin.

---

## 1. AWS Compute & Service Options

### Option A: AWS App Runner (1-Click GitHub Deploy via `apprunner.yaml`)
1. Connect your GitHub repository (`mohangowdabr/Hackathon`, branch `main`) in **AWS App Runner**.
2. Choose **Use a configuration file** (`apprunner.yaml` is already at the root — Python 3.12 runtime, port `8000`, pre-built `frontend/dist`).
3. Set Health Check protocol = `HTTP`, path = `/health`.
4. Add environment variables from `.env.example` (`LLM_API_KEY`, `CHATBOT_API_KEY`, `CARELOOP_AUTH_SECRET`, optional `TELEGRAM_BOT_TOKEN` / `TWILIO_*`).
5. Deploy — App Runner automatically provisions an HTTPS URL (`https://*.awsapprunner.com`), enabling browser microphone **Voice Commands** (`SpeechRecognition`) and PWA support immediately.

### Option B: Amazon EC2 + Docker Compose + HTTPS (Caddy)
- **Instance**: `t3.small` (2 vCPU, 2 GB RAM) or `t3.micro` (1 GB RAM) on Ubuntu 24.04 LTS.
- **Storage**: 15–20 GB gp3 EBS volume (`./data:/app/data` persists SQLite `careloop.db` + Telegram config).
- **Security Group Inbound Rules**:
  - `22` (TCP): SSH from your IP
  - `80` (TCP) & `443` (TCP): `0.0.0.0/0` (HTTPS required for microphone access outside localhost)
  - `8000` (TCP, optional for direct testing)

```bash
# 1. Install Docker & Docker Compose
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2
sudo usermod -aG docker $USER

# 2. Clone repo & create .env from .env.example
git clone https://github.com/mohangowdabr/Hackathon.git Nivaaran && cd Nivaaran
cp .env.example .env
# Edit .env and add your keys + strong CARELOOP_AUTH_SECRET

# 3. Build & start unified container on port 8000
docker compose up -d --build
```

Enable free automatic HTTPS with Caddy:
```bash
sudo apt-get install -y caddy
printf "nivaaran.yourdomain.com {\n    reverse_proxy localhost:8000\n}\n" | sudo tee /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

### Option C: Amazon ECS / Fargate (via `Dockerfile` + ECR)
- Build & push `Dockerfile` to **Amazon ECR** (includes Docker `HEALTHCHECK` on `/health`).
- Set Container Port = `8000` and Health Check path = `/health`.
- Attach Amazon EFS at `/app/data` with `CARELOOP_DB_PATH=/app/data/careloop.db` for persistent storage across container restarts.

---

## 2. Environment Variables (`.env` / AWS Secrets Manager / App Runner Env)

| Variable | Required? | Purpose |
| --- | --- | --- |
| `LLM_API_KEY` | Recommended | Gemini (`AIza...` / `AQ....`) or OpenAI (`sk-...`) key for prescription Vision OCR & reply interpretation |
| `CHATBOT_API_KEY` | Optional (falls back to `LLM_API_KEY`) | Gemini key powering the Dr. GigglePill assistant |
| `CARELOOP_AUTH_SECRET` | **Required in prod** | Random 32+ char secret for signing caregiver auth tokens |
| `CARELOOP_DB_PATH` | Recommended | Persistent SQLite path (e.g. `/app/data/careloop.db`) |
| `AI_TELEGRAM_CONFIG_PATH` | Recommended | Persistent Telegram config path (e.g. `/app/data/telegram_settings.json`) |
| `TELEGRAM_BOT_TOKEN` | Optional | Bot token from `@BotFather` (or set via Setup UI) |
| `TELEGRAM_CHAT_ID` | Optional | Telegram chat ID (or auto-detect in Setup UI) |
| `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` / `TWILIO_FROM_NUMBER` | Optional | Live carrier PSTN voice calls & SMS |
| `FAST2SMS_API_KEY` | Optional | Live Indian carrier SMS dispatch via Fast2SMS |
| `SMS_WEBHOOK_URL` | Optional | Custom SMS HTTP webhook endpoint |
