"""Outbound agent call, SMS/Twilio/Fast2SMS, and Telegram two-way reminder dispatcher.

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.parse
import urllib.request

from ai.demo_server import active_sms_provider, send_mobile_sms
from ai.telegram_helper import (
    get_bot_updates,
    get_telegram_chat_id,
    get_telegram_token,
    send_telegram_message,
)
from backend.db import record_mobile_alert
from backend.languages import interpret_multilingual_reply

CALL_TEMPLATES = {
    "en": "Hello {name}. This is Nivaaran calling. Please take your {med} ({dose}){food}. Press 1 if taken, 2 for later, 3 to skip, or 9 if unwell.",
    "hi": "Namaste {name} ji. Nivaaran ki taraf se reminder hai. Apni {med} ({dose}){food} lene ka samay ho gaya hai. 1 dabayein (le li), 2 (baad mein), 3 (chhodna), ya 9 (tabiyat kharab).",
    "kn": "Namaskara {name}. Nivaaran ninda kare. Nimma {med} ({dose}){food} tegedukolluva samaya aagide. 1 otti (tegedukonde), 2 (aamele), 3 (beda), 9 (husharilla).",
    "ta": "Vanakkam {name}. Nivaaran azhaippu. Ungal {med} ({dose}){food} edukkavum. 1 (eduthen), 2 (appram), 3 (vendaam), 9 (udambu sari illai).",
    "te": "Namaskaram {name}. Nivaaran call. Mee {med} ({dose}){food} vesukondi. 1 (vesukunna), 2 (taruvata), 3 (vaddu), 9 (baagoledu).",
    "ml": "Namaskaram {name}. Nivaaran call. Ningalude {med} ({dose}){food} kazhikkan samayamayi. 1 (kazhichu), 2 (pinne), 3 (venda), 9 (sukhamilla).",
    "mr": "Namaskar {name}. Nivaaran call. Tumchi {med} ({dose}){food} ghenyachi vel zali ahe. 1 (ghetli), 2 (nantar), 3 (nako), 9 (bare vatat nahi).",
    "bn": "Nomoshkar {name}. Nivaaran theke phone. Apnar {med} ({dose}){food} khawar shomoy hoyeche. 1 (kheyechi), 2 (pore), 3 (na), 9 (shorir kharap).",
    "gu": "Namaste {name}. Nivaaran call. Tamari {med} ({dose}){food} levano samay thayo chhe. 1 (lidhi), 2 (pachhi), 3 (nahi), 9 (tabiyat kharab).",
    "pa": "Sat Sri Akal {name}. Nivaaran vallon call. Tuhadi {med} ({dose}){food} lain da sama ho gaya hai. 1 (le layi), 2 (baad vich), 3 (nahi), 9 (tabiyat kharab).",
    "or": "Namaskar {name}. Nivaaran ru phone. Apananka {med} ({dose}){food} khaibara samaya hela. 1 (khaichi), 2 (pare), 3 (na), 9 (deha bhala nahi).",
    "ur": "Assalam-o-Alaikum {name}. Nivaaran ki call. Apni {med} ({dose}){food} lene ka waqt ho gaya hai. 1 (le li), 2 (baad mein), 3 (nahi), 9 (tabiyat kharab).",
}


def build_patient_reminder_script(
    patient_name: str,
    medicine_name: str,
    dose_per_intake: str,
    language: str = "hi",
    food_timing: str = "any",
    pill_note: str = "",
) -> str:
    tpl = CALL_TEMPLATES.get((language or "en").strip().lower(), CALL_TEMPLATES["en"])
    food_map = {
        "before_food": " before food",
        "after_food": " after food",
        "with_food": " with food",
        "any": "",
    }
    food_str = food_map.get(food_timing, "")
    script = tpl.format(
        name=patient_name or "Patient",
        med=medicine_name,
        dose=dose_per_intake,
        food=food_str,
    )
    if pill_note:
        script += f" ({pill_note})"
    return script


def _try_call_and_sms(to_phone: str, script: str) -> tuple[list[str], dict]:
    """Place a Twilio voice call (if configured) and dispatch mobile SMS."""
    if not to_phone:
        return [], {"provider": "none", "status": "skipped", "detail": "No phone number"}

    delivered: list[str] = []
    sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    from_num = os.getenv("TWILIO_FROM_NUMBER", "").strip()

    if sid and token and from_num:
        auth_hdr = "Basic " + base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
        try:
            safe_xml = (
                script.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
            twiml = f"<Response><Say>{safe_xml}</Say></Response>"
            data = urllib.parse.urlencode(
                {"To": to_phone, "From": from_num, "Twiml": twiml}
            ).encode("utf-8")
            req = urllib.request.Request(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
                data=data,
                headers={"Authorization": auth_hdr},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=12):
                delivered.append("twilio_voice_call")
        except Exception:
            pass

    sms_res = send_mobile_sms(to_phone, script)
    if sms_res.get("status") == "sent":
        delivered.append(f"{sms_res['provider']}_sms")

    return delivered, sms_res


def dispatch_agent_call_and_message(patient: dict, dose: dict, conn=None) -> dict:
    """Trigger agent voice/message call to patient via Twilio/Fast2SMS + Telegram + browser voice script."""
    script = build_patient_reminder_script(
        patient_name=patient.get("name") or "Patient",
        medicine_name=dose.get("medicine_name") or "Medicine",
        dose_per_intake=dose.get("dose_per_intake") or "1 tablet",
        language=patient.get("language") or "hi",
        food_timing=dose.get("food_timing") or "any",
        pill_note=dose.get("pill_note") or "",
    )

    delivered_via: list[str] = []
    phone = str(patient.get("phone") or "").strip()
    sms_res = {"provider": "none", "status": "skipped", "detail": "No phone"}
    if phone:
        sms_delivered, sms_res = _try_call_and_sms(phone, script)
        delivered_via.extend(sms_delivered)
        if conn is not None:
            record_mobile_alert(
                conn,
                int(patient.get("id") or 1),
                "patient",
                phone,
                "dose_reminder",
                script,
                sms_res.get("provider", "simulated"),
                sms_res.get("status", "simulated"),
                sms_res.get("detail", ""),
            )
            conn.commit()

    tg_token = get_telegram_token()
    targets = [
        str(patient.get("telegram_chat_id") or "").strip(),
        str(patient.get("caregiver_telegram_chat_id") or "").strip(),
        get_telegram_chat_id(),
    ]
    unique_targets = [t for t in dict.fromkeys(targets) if t]
    if tg_token and unique_targets:
        tg_text = (
            f"Nivaaran Agent Call & Reminder (Dose #{dose['id']})\n"
            f"Patient: {patient.get('name') or 'Patient'} ({phone or 'Keypad Phone'})\n\n"
            f"{script}\n\n"
            "Reply directly here with 1 (Taken), 2 (Later), 3 (Skip), 9 (Unwell), or text.\n"
            "Not a substitute for a doctor."
        )
        try:
            send_telegram_message(unique_targets[0], tg_text, token=tg_token)
            delivered_via.append(f"telegram:{unique_targets[0]}")
        except Exception:
            pass

    delivered_via.append("agent_voice_script")
    return {
        "ok": True,
        "dose_id": dose["id"],
        "script": script,
        "language": patient.get("language") or "hi",
        "patient_phone": phone,
        "sms_status": sms_res,
        "delivered_via": delivered_via,
    }


def dispatch_caretaker_refill_alert(patient: dict, medicine: dict, alert_message: str, conn=None) -> dict:
    """Send refill/order alert message directly to the caretaker via Telegram and/or SMS."""
    caregiver_name = str(patient.get("caregiver_name") or "Caregiver").strip()
    caregiver_phone = str(patient.get("caregiver_phone") or "").strip()
    patient_name = str(patient.get("name") or "Patient").strip()
    med_display = f"{medicine.get('name', 'Medicine')} {medicine.get('strength', '')}".strip()

    full_msg = (
        f"Nivaaran Refill Alert for {caregiver_name} ({patient_name}):\n"
        f"{alert_message}\n"
        f"Direct order: https://www.1mg.com/search/all?name={urllib.parse.quote(med_display)}"
    )

    delivered_via: list[str] = []

    if caregiver_phone:
        sms_res = send_mobile_sms(caregiver_phone, full_msg)
        if sms_res.get("status") == "sent":
            delivered_via.append(f"{sms_res['provider']}_sms:{caregiver_phone}")
        if conn is not None:
            record_mobile_alert(
                conn,
                int(patient.get("id") or medicine.get("patient_id") or 1),
                "caregiver",
                caregiver_phone,
                "refill",
                full_msg,
                sms_res.get("provider", "simulated"),
                sms_res.get("status", "simulated"),
                sms_res.get("detail", ""),
            )

    tg_token = get_telegram_token()
    targets = [
        str(patient.get("caregiver_telegram_chat_id") or "").strip(),
        get_telegram_chat_id(),
    ]
    unique_targets = [t for t in dict.fromkeys(targets) if t]
    if tg_token and unique_targets:
        try:
            send_telegram_message(unique_targets[0], full_msg, token=tg_token)
            delivered_via.append(f"telegram:{unique_targets[0]}")
        except Exception:
            pass

    delivered_via.append("caregiver_dashboard_alert")
    return {
        "ok": True,
        "caregiver_name": caregiver_name,
        "caregiver_phone": caregiver_phone,
        "medicine_name": med_display,
        "message": full_msg,
        "delivered_via": delivered_via,
    }


def poll_telegram_replies(conn, patient_id: int | None = None) -> list[dict]:
    """Fetch recent Telegram messages and apply any unread dose replies."""
    token = get_telegram_token()
    if not token:
        return []

    updates = get_bot_updates(token=token)
    applied: list[dict] = []

    conn.execute(
        "CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    row = conn.execute("SELECT value FROM app_meta WHERE key = 'tg_last_update_id'").fetchone()
    last_id = int(row["value"]) if row else 0
    max_seen = last_id

    for item in updates:
        uid = int(item.get("update_id") or 0)
        if uid <= last_id:
            continue
        max_seen = max(max_seen, uid)
        msg = item.get("message") or item.get("edited_message")
        if not isinstance(msg, dict):
            continue
        text = str(msg.get("text") or "").strip()
        if not text or text.startswith("/"):
            continue
        chat_id = str((msg.get("chat") or {}).get("id") or "").strip()

        # 1. If the user swiped-to-reply to a specific "Dose #102" message, match exact dose ID
        target_dose_id = None
        replied_msg = msg.get("reply_to_message") or {}
        if isinstance(replied_msg, dict):
            m = re.search(r"Dose\s*#(\d+)", str(replied_msg.get("text") or ""), re.IGNORECASE)
            if m:
                target_dose_id = int(m.group(1))

        dose_row = None
        if target_dose_id is not None:
            dose_row = conn.execute(
                """
                SELECT d.id, d.patient_id, d.medicine_id, d.medicine_name, d.status, p.language
                FROM doses d
                LEFT JOIN patients p ON p.id = d.patient_id
                WHERE d.id = ?
                """,
                (target_dose_id,),
            ).fetchone()

        # 2. Otherwise match active sent/pending dose prioritizing active patient_id and chat_id
        if dose_row is None:
            dose_row = conn.execute(
                """
                SELECT d.id, d.patient_id, d.medicine_id, d.medicine_name, d.status, p.language
                FROM doses d
                LEFT JOIN patients p ON p.id = d.patient_id
                WHERE d.status IN ('sent', 'pending')
                ORDER BY
                    CASE WHEN ? IS NOT NULL AND d.patient_id = ? THEN 0 ELSE 1 END,
                    CASE WHEN p.telegram_chat_id = ? OR p.caregiver_telegram_chat_id = ? THEN 0 ELSE 1 END,
                    CASE WHEN d.status = 'sent' THEN 0 ELSE 1 END,
                    d.id DESC
                LIMIT 1
                """,
                (patient_id, patient_id, chat_id, chat_id),
            ).fetchone()

        if dose_row is None:
            continue

        label = interpret_multilingual_reply(text, dose_row["language"] or "hi")
        if label == "unclear":
            continue

        next_status = {"later": "pending", "unwell": "skipped", "taken": "taken", "skipped": "skipped"}[label]
        event_type = {"later": "DOSE_LATER", "unwell": "PATIENT_UNWELL", "taken": "DOSE_TAKEN", "skipped": "DOSE_SKIPPED"}[label]
        reply_note = f"Telegram '{text}' -> {label.upper()}"

        conn.execute(
            "UPDATE doses SET status = ?, escalation_stage = 0, last_reply = ? WHERE id = ?",
            (next_status, reply_note, dose_row["id"]),
        )
        conn.execute(
            "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, datetime('now'), ?, ?)",
            (
                dose_row["patient_id"],
                event_type,
                f"Telegram reply for dose #{dose_row['id']} ({dose_row['medicine_name']}): '{text}' -> {label}",
            ),
        )
        if label == "unwell":
            conn.execute(
                "INSERT INTO alerts (patient_id, type, message, created_at) VALUES (?, 'missed_dose', ?, datetime('now'))",
                (dose_row["patient_id"], f"Patient replied via Telegram feeling unwell ({text}) for {dose_row['medicine_name']}."),
            )

        applied.append(
            {
                "dose_id": dose_row["id"],
                "patient_id": dose_row["patient_id"],
                "medicine": dose_row["medicine_name"],
                "text": text,
                "interpreted": label,
            }
        )

        try:
            send_telegram_message(
                chat_id,
                f"Nivaaran logged Dose #{dose_row['id']} ({dose_row['medicine_name']}) -> {label.upper()}.",
                token=token,
            )
        except Exception:
            pass

    if max_seen > last_id:
        conn.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('tg_last_update_id', ?)",
            (str(max_seen),),
        )
        conn.commit()

    return applied
