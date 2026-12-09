"""Funny CareLoop Buddy chatbot ('Dr. GigglePill') powered by CHATBOT_API_KEY.

Keeps responses warm, humorous, and genuinely helpful while never giving medical
advice (always reminds: Not a substitute for a doctor).
"""

from __future__ import annotations

import json
import os
import random
import sqlite3
import urllib.request
from datetime import date

from ai.llm_client import load_env_if_needed

SYSTEM_PROMPT = """You are "Dr. GigglePill", the funny, warm, upbeat Nivaaran assistant helping caregivers and elderly patients stay on top of their medicine schedule.
Rules:
1. Keep replies short (2-4 sentences), witty, encouraging, and easy to read.
2. Add gentle humor about forgetfulness, pillboxes, tea-time routines, or stubborn grandmas/grandpas—never mean or scary.
3. Use the live CareLoop patient context provided when answering questions about today's doses, low stock, or how to use the app.
4. NEVER diagnose, prescribe, or change dosages. Always include a short reminder like "(Not a substitute for a real doctor!)" when medicines are discussed.
"""

FALLBACK_JOKES = [
    "Why did the Metformin tablet break up with the alarm clock? Because it couldn't handle being reminded twice a day! (Not a substitute for a real doctor!)",
    "Remember: tablets work best when you swallow them—staring at the pillbox does not count as taking a dose! Need me to check today's schedule?",
    "My superpower is reminding you before your medicine box hits zero. Your superpower is actually drinking water with the tablet! (Not a substitute for a real doctor!)",
]


def get_chatbot_api_key() -> str:
    load_env_if_needed()
    return (os.getenv("CHATBOT_API_KEY") or os.getenv("LLM_API_KEY") or "").strip()


def _build_patient_context(conn: sqlite3.Connection, patient_id: int | None) -> str:
    if not patient_id:
        return "No active patient loaded yet."
    patient = conn.execute(
        "SELECT name, language, caregiver_name FROM patients WHERE id = ?",
        (patient_id,),
    ).fetchone()
    if patient is None:
        return f"Patient #{patient_id} is not registered yet."

    today_iso = date.today().isoformat()
    doses = conn.execute(
        "SELECT medicine_name, status, scheduled_at FROM doses WHERE patient_id = ? AND scheduled_at LIKE ?",
        (patient_id, f"{today_iso}%"),
    ).fetchall()
    meds = conn.execute(
        "SELECT name, quantity_total, storage_capacity, days_left FROM medicines WHERE patient_id = ?",
        (patient_id,),
    ).fetchall()

    dose_summary = ", ".join(f"{d['medicine_name']} ({d['status']})" for d in doses) or "no doses scheduled today"
    stock_summary = ", ".join(
        f"{m['name']}: {m['quantity_total']}/{m['storage_capacity']} units ({m['days_left']}d left)"
        for m in meds
    ) or "no medicines tracked"
    return (
        f"Patient: {patient['name']} (lang={patient['language']}, caregiver={patient['caregiver_name']}). "
        f"Today's doses: {dose_summary}. Storage stock: {stock_summary}."
    )


def generate_funny_reply(
    conn: sqlite3.Connection,
    message: str,
    patient_id: int | None = None,
    history: list[dict] | None = None,
) -> dict[str, str]:
    api_key = get_chatbot_api_key()
    context = _build_patient_context(conn, patient_id)

    if not api_key:
        return {"reply": random.choice(FALLBACK_JOKES), "mode": "offline_comedy"}

    model = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    contents = []
    for item in (history or [])[-6:]:
        role = "model" if item.get("role") == "assistant" else "user"
        txt = str(item.get("text") or "").strip()
        if txt:
            contents.append({"role": role, "parts": [{"text": txt}]})
    contents.append(
        {
            "role": "user",
            "parts": [{"text": f"Live CareLoop Context: {context}\n\nUser asks: {message}"}],
        }
    )

    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.8},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        if text:
            return {"reply": text, "mode": "gemini_live"}
    except Exception:
        pass

    return {"reply": random.choice(FALLBACK_JOKES), "mode": "offline_comedy"}
