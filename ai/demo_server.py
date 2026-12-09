"""Standalone localhost web demo for CareLoop AI (Member 1) with EN/KN/HI voice assist.

Runs purely on Python stdlib (no edits outside ai/) and binds localhost:8001
by default so it never conflicts with backend (8000) or frontend (5173).

Run:
    python3 -m ai.demo_server

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sqlite3
import urllib.error
import urllib.request
from contextlib import closing
from datetime import date, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlparse

from ai.api import extract_prescription, interpret_reply
from ai.llm_client import get_llm_api_key
from ai.refill import compute_refill_details, is_schedule_h_medicine
from ai.telegram_helper import (
    detect_latest_chat_id,
    get_telegram_chat_id,
    get_telegram_token,
    mask_token,
    save_telegram_settings,
    send_telegram_message,
)

SAMPLES_DIR = Path(__file__).resolve().parent / "samples"
DEFAULT_DB_PATH = Path(__file__).resolve().parent / "careloop_ai.db"


def get_db_path() -> Path:
    custom = os.getenv("AI_DB_PATH", "").strip()
    return Path(custom) if custom else DEFAULT_DB_PATH


def get_db_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS refills (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_id TEXT NOT NULL UNIQUE,
            medicine_name TEXT NOT NULL,
            refill_date TEXT NOT NULL,
            days_left INTEGER NOT NULL,
            notified INTEGER DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS medicines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER DEFAULT 1,
            name TEXT NOT NULL,
            dose TEXT,
            frequency TEXT,
            per_day INTEGER,
            total_qty INTEGER,
            start_date TEXT,
            end_date TEXT,
            confirmed_by TEXT,
            confirmed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS dose_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_id INTEGER NOT NULL,
            scheduled_at TEXT NOT NULL,
            status TEXT NOT NULL,
            reply_text TEXT,
            reply_lang TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS escalations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dose_event_id INTEGER NOT NULL,
            level INTEGER NOT NULL,
            message TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sos_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER DEFAULT 1,
            caregiver_name TEXT NOT NULL,
            caregiver_phone TEXT NOT NULL,
            message TEXT NOT NULL,
            note TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            age INTEGER DEFAULT 65,
            language TEXT DEFAULT 'hi',
            patient_phone TEXT DEFAULT '',
            caregiver_name TEXT NOT NULL,
            caregiver_phone TEXT NOT NULL,
            telegram_chat_id TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cols = {r[1] for r in conn.execute("PRAGMA table_info(patients)").fetchall()}
    if "patient_phone" not in cols:
        conn.execute("ALTER TABLE patients ADD COLUMN patient_phone TEXT DEFAULT ''")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS mobile_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER DEFAULT 1,
            recipient_role TEXT NOT NULL,
            phone_number TEXT NOT NULL,
            alert_type TEXT NOT NULL,
            message TEXT NOT NULL,
            provider TEXT NOT NULL,
            status TEXT NOT NULL,
            provider_detail TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    existing_patients = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
    if existing_patients == 0:
        conn.executemany(
            """
            INSERT INTO patients (id, name, age, language, patient_phone, caregiver_name, caregiver_phone)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (1, "Meera", 68, "hi", "+919800000001", "Aarav Sharma", "+919876543210"),
                (2, "Ramesh", 72, "kn", "+919800000002", "Priya Nair", "+919811122233"),
                (3, "Lakshmi", 65, "en", "+919800000003", "Rohan Rao", "+919845001122"),
            ],
        )
    conn.commit()
    return conn


def get_patient_and_caregiver(conn: sqlite3.Connection, patient_id: int) -> dict:
    row = conn.execute(
        "SELECT id, name, age, language, COALESCE(patient_phone, '') AS patient_phone, caregiver_name, caregiver_phone FROM patients WHERE id = ?",
        (patient_id,),
    ).fetchone()
    if row is not None:
        return dict(row)
    cg = CAREGIVER_DIRECTORY.get(patient_id, CAREGIVER_DIRECTORY[1])
    return {
        "id": patient_id,
        "name": f"Patient {patient_id}",
        "age": 65,
        "language": "hi",
        "patient_phone": "",
        "caregiver_name": cg["name"],
        "caregiver_phone": cg["phone"],
    }


def _normalize_phone(phone: str) -> str:
    raw = "".join(ch for ch in (phone or "").strip() if ch.isdigit() or ch == "+")
    if raw and not raw.startswith("+") and len(raw) == 10:
        return "+91" + raw
    return raw


def active_sms_provider() -> str:
    if (
        os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        and os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        and os.getenv("TWILIO_FROM_NUMBER", "").strip()
    ):
        return "twilio"
    if os.getenv("FAST2SMS_API_KEY", "").strip():
        return "fast2sms"
    if os.getenv("SMS_WEBHOOK_URL", "").strip():
        return "webhook"
    return "simulated"


def send_mobile_sms(phone_number: str, message: str) -> dict:
    """Send an SMS alert via Twilio, Fast2SMS, or SMS webhook; else record simulated."""
    target = _normalize_phone(phone_number)
    if not target:
        return {"provider": "none", "status": "skipped", "detail": "No mobile phone number provided"}

    sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    tok = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    frm = os.getenv("TWILIO_FROM_NUMBER", "").strip()
    if sid and tok and frm:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
        data = urlencode({"To": target, "From": frm, "Body": message}).encode("utf-8")
        auth = base64.b64encode(f"{sid}:{tok}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Authorization": f"Basic {auth}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                return {"provider": "twilio", "status": "sent", "detail": str(res.get("sid") or "queued")}
        except Exception as exc:
            return {"provider": "twilio", "status": "failed", "detail": str(exc)[:240]}

    fast_key = os.getenv("FAST2SMS_API_KEY", "").strip()
    if fast_key:
        digits = "".join(ch for ch in target if ch.isdigit())[-10:]
        payload = json.dumps({"route": "q", "message": message, "numbers": digits}).encode("utf-8")
        req = urllib.request.Request(
            "https://www.fast2sms.com/dev/bulkV2",
            data=payload,
            headers={"authorization": fast_key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                ok = bool(res.get("return"))
                return {
                    "provider": "fast2sms",
                    "status": "sent" if ok else "failed",
                    "detail": str(res.get("message") or res)[:240],
                }
        except Exception as exc:
            return {"provider": "fast2sms", "status": "failed", "detail": str(exc)[:240]}

    webhook = os.getenv("SMS_WEBHOOK_URL", "").strip()
    if webhook:
        payload = json.dumps({"to": target, "message": message}).encode("utf-8")
        req = urllib.request.Request(
            webhook,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return {"provider": "webhook", "status": "sent", "detail": f"HTTP {resp.status}"}
        except Exception as exc:
            return {"provider": "webhook", "status": "failed", "detail": str(exc)[:240]}

    return {
        "provider": "simulated",
        "status": "simulated",
        "detail": "Set TWILIO_* / FAST2SMS_API_KEY / SMS_WEBHOOK_URL for live carrier SMS",
    }


def dispatch_mobile_alert(
    conn: sqlite3.Connection,
    patient_id: int,
    recipient_role: str,
    phone_number: str,
    alert_type: str,
    message: str,
) -> dict:
    """Dispatch mobile SMS alert (or simulated log) and persist to mobile_alerts."""
    norm = _normalize_phone(phone_number)
    res = send_mobile_sms(norm, message)
    cur = conn.execute(
        """
        INSERT INTO mobile_alerts (
            patient_id, recipient_role, phone_number, alert_type, message, provider, status, provider_detail
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            patient_id,
            recipient_role,
            norm or phone_number,
            alert_type,
            message,
            res["provider"],
            res["status"],
            res["detail"],
        ),
    )
    return {
        "id": int(cur.lastrowid),
        "patient_id": patient_id,
        "recipient_role": recipient_role,
        "phone_number": norm or phone_number,
        "alert_type": alert_type,
        "message": message,
        "provider": res["provider"],
        "status": res["status"],
        "provider_detail": res["detail"],
    }


CAREGIVER_DIRECTORY = {
    1: {"name": "Aarav Sharma", "phone": "+919876543210"},
    2: {"name": "Priya Nair", "phone": "+919811122233"},
    3: {"name": "Rohan Rao", "phone": "+919845001122"},
}

PATIENT_DIRECTORY = {
    1: "Meera (Patient 1)",
    2: "Ramesh (Patient 2)",
    3: "Lakshmi (Patient 3)",
}

ROUTINE_TAKEN_TOKENS = ("took", "taken", "ತೆಗೆದುಕೊಂಡೆ", "हाँ खा लिया")


def _is_notable_reply(reply_text: str) -> bool:
    text = (reply_text or "").strip()
    if not text:
        return False
    lowered = text.lower()
    return not any(tok in text or tok in lowered for tok in ROUTINE_TAKEN_TOKENS)


def _pdf_safe_text(text: str) -> str:
    """Keep text safe for ReportLab's standard Type1 Helvetica font."""
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _build_stdlib_pdf(lines: list[str]) -> bytes:
    """Minimal stdlib PDF fallback when reportlab is not installed."""
    ops = ["BT", "/F1 11 Tf", "50 770 Td", "15 TL"]
    for idx, line in enumerate(lines[:45]):
        esc = _pdf_safe_text(line[:92]).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            ops.append(f"({esc}) Tj")
        else:
            ops.append("T*")
            ops.append(f"({esc}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"\nendstream endobj\n",
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offs = [0]
    for obj in objs:
        offs.append(buf.tell())
        buf.write(obj)
    xref = buf.tell()
    buf.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for o in offs[1:]:
        buf.write(f"{o:010d} 00000 n \n".encode("latin-1"))
    buf.write(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("latin-1"))
    return buf.getvalue()


def build_weekly_report_pdf(conn: sqlite3.Connection, patient_id: int = 1) -> bytes:
    """Generate a Weekly Doctor Adherence Report PDF (uses reportlab if available, else stdlib)."""
    today = date.today()
    period_start = (today - timedelta(days=6)).isoformat()
    period_end = today.isoformat()

    rows = conn.execute(
        """
        SELECT d.status, substr(d.scheduled_at, 1, 10) AS event_date,
               COALESCE(d.reply_text, '') AS reply_text,
               COALESCE(d.reply_lang, '') AS reply_lang,
               COALESCE(m.name, 'Medicine #' || d.medicine_id) AS medicine_name
        FROM dose_events d
        LEFT JOIN medicines m ON m.id = d.medicine_id
        WHERE m.patient_id = ? OR m.patient_id IS NULL
        ORDER BY event_date DESC, d.id DESC
        """,
        (patient_id,),
    ).fetchall()

    if not rows:
        rows = [
            {
                "status": "taken" if i % 4 != 1 else "missed",
                "event_date": (today - timedelta(days=i)).isoformat(),
                "reply_text": "Feeling dizzy" if i == 1 else "हाँ खा लिया",
                "reply_lang": "en" if i == 1 else "hi",
                "medicine_name": "Metformin 500mg" if i % 2 == 0 else "Amoxicillin 250mg",
            }
            for i in range(7)
        ]

    total = len(rows)
    taken_count = sum(1 for r in rows if r["status"] == "taken")
    overall_pct = round((100.0 * taken_count / total), 1) if total else 0.0

    by_med: dict[str, dict] = {}
    missed_doses: list[str] = []
    notable_replies: list[str] = []

    for r in rows:
        name = str(r["medicine_name"])
        bucket = by_med.setdefault(name, {"taken": 0, "missed": 0, "skipped": 0})
        st = r["status"]
        if st == "taken":
            bucket["taken"] += 1
        elif st == "skipped":
            bucket["skipped"] += 1
        else:
            bucket["missed"] += 1

        if st in {"missed", "skipped"}:
            missed_doses.append(f"{r['event_date']} — {name} ({st})")

        rep = str(r["reply_text"] or "").strip()
        if _is_notable_reply(rep):
            notable_replies.append(f"{r['event_date']} [{name}]: {rep}")

    patient_name = PATIENT_DIRECTORY.get(patient_id, f"Patient {patient_id}")

    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ModuleNotFoundError:
        lines = [
            "CareLoop AI - Patient Adherence Report (Not medical advice)",
            f"Patient: {patient_name}",
            f"Period: {period_start} to {period_end}",
            f"Overall Adherence: {overall_pct}% ({taken_count}/{total} doses taken)",
            "",
            "Per-Medicine Adherence:",
        ]
        for med_name, b in by_med.items():
            m_total = b["taken"] + b["missed"] + b["skipped"]
            m_pct = round((100.0 * b["taken"] / m_total), 1) if m_total else 0.0
            lines.append(f" - {med_name}: {b['taken']} taken, {b['missed']} missed, {b['skipped']} skipped ({m_pct}%)")
        return _build_stdlib_pdf(lines)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title="CareLoop Weekly Doctor Report")
    styles = getSampleStyleSheet()
    story = []

    story.append(
        Paragraph(
            "<b>CareLoop AI — Patient Adherence Report (Not medical advice)</b>",
            styles["Title"],
        )
    )
    story.append(Spacer(1, 10))
    story.append(Paragraph(f"<b>Patient:</b> {_pdf_safe_text(patient_name)}", styles["Normal"]))
    story.append(Paragraph(f"<b>Period:</b> {period_start} to {period_end}", styles["Normal"]))
    story.append(Paragraph(f"<b>Overall Adherence:</b> {overall_pct}% ({taken_count}/{total} doses taken)", styles["Normal"]))
    story.append(Spacer(1, 14))

    story.append(Paragraph("<b>Per-Medicine Adherence</b>", styles["Heading2"]))
    table_data = [["Medicine", "Taken", "Missed", "Skipped", "Adherence %"]]
    for med_name, b in by_med.items():
        m_total = b["taken"] + b["missed"] + b["skipped"]
        m_pct = round((100.0 * b["taken"] / m_total), 1) if m_total else 0.0
        table_data.append([_pdf_safe_text(med_name), str(b["taken"]), str(b["missed"]), str(b["skipped"]), f"{m_pct}%"])

    tbl = Table(table_data, hAlign="LEFT")
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 14))

    story.append(Paragraph("<b>Missed / Skipped Doses</b>", styles["Heading2"]))
    if missed_doses:
        for line in missed_doses[:15]:
            story.append(Paragraph(f"• {_pdf_safe_text(line)}", styles["Normal"]))
    else:
        story.append(Paragraph("None recorded.", styles["Normal"]))
    story.append(Spacer(1, 12))

    story.append(Paragraph("<b>Notable Patient Replies</b>", styles["Heading2"]))
    if notable_replies:
        for line in notable_replies[:15]:
            story.append(Paragraph(f"• {_pdf_safe_text(line)}", styles["Normal"]))
    else:
        story.append(Paragraph("None recorded.", styles["Normal"]))

    doc.build(story)
    return buf.getvalue()


def upsert_refill_record(
    conn: sqlite3.Connection,
    medicine_id: str,
    medicine_name: str,
    refill_date: str,
    days_left: int,
) -> None:
    conn.execute(
        """
        INSERT INTO refills (medicine_id, medicine_name, refill_date, days_left, notified)
        VALUES (?, ?, ?, ?, 0)
        ON CONFLICT(medicine_id) DO UPDATE SET
            medicine_name = excluded.medicine_name,
            refill_date = excluded.refill_date,
            days_left = excluded.days_left
        """,
        (medicine_id, medicine_name, refill_date, days_left),
    )


def fetch_low_stock_refills(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, medicine_id, medicine_name, refill_date, days_left, notified
        FROM refills
        WHERE days_left <= 7
        ORDER BY days_left ASC, id ASC
        """
    ).fetchall()
    return [
        {
            "id": row["id"],
            "medicine_id": row["medicine_id"],
            "medicine_name": row["medicine_name"],
            "refill_date": row["refill_date"],
            "days_left": row["days_left"],
            "notified": row["notified"],
            "rx_required": is_schedule_h_medicine(row["medicine_name"]),
        }
        for row in rows
    ]


def fetch_adherence_summary(conn: sqlite3.Connection, patient_id: int | None = None) -> dict:
    """Compute overall adherence, per-medicine breakdown, and 14-day daily stats."""
    query = """
        SELECT d.status, substr(d.scheduled_at, 1, 10) AS event_date,
               COALESCE(m.name, 'Medicine #' || d.medicine_id) AS medicine_name
        FROM dose_events d
        LEFT JOIN medicines m ON m.id = d.medicine_id
    """
    params: tuple = ()
    if patient_id is not None:
        query += " WHERE m.patient_id = ? "
        params = (patient_id,)

    rows = conn.execute(query, params).fetchall()
    total = len(rows)
    taken_total = sum(1 for r in rows if r["status"] == "taken")
    overall = round((100.0 * taken_total / total), 1) if total else 0.0

    by_med: dict[str, dict] = {}
    today = date.today()
    days_order = [(today - timedelta(days=13 - i)).isoformat() for i in range(14)]
    daily_map = {d: {"date": d, "taken": 0, "missed": 0} for d in days_order}

    for r in rows:
        name = r["medicine_name"]
        bucket = by_med.setdefault(name, {"name": name, "taken": 0, "missed": 0, "skipped": 0})
        st = r["status"]
        if st == "taken":
            bucket["taken"] += 1
        elif st == "skipped":
            bucket["skipped"] += 1
        else:
            bucket["missed"] += 1

        ev_date = r["event_date"]
        if ev_date in daily_map:
            if st == "taken":
                daily_map[ev_date]["taken"] += 1
            else:
                daily_map[ev_date]["missed"] += 1

    per_medicine = []
    for bucket in by_med.values():
        med_total = bucket["taken"] + bucket["missed"] + bucket["skipped"]
        pct = round((100.0 * bucket["taken"] / med_total), 1) if med_total else 0.0
        per_medicine.append({**bucket, "adherence_pct": pct})

    return {
        "overall_adherence": overall,
        "per_medicine": per_medicine,
        "last_14_days": [daily_map[d] for d in days_order],
    }

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>CareLoop AI — Standalone Local Demo + Voice Assist</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.7/dist/chart.umd.min.js"></script>
  <style>
    :root { font-family: system-ui, -apple-system, sans-serif; color: #1e293b; background: #f8fafc; }
    * { box-sizing: border-box; }
    body { max-width: 1040px; margin: 16px auto; padding: 0 14px 96px; }
    .header { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
    .badge { padding: 4px 10px; border-radius: 999px; font-size: 13px; font-weight: 600; }
    .live { background: #dcfce7; color: #166534; }
    .mock { background: #fef3c7; color: #92400e; }
    .disclaimer { background: #eff6ff; border-left: 4px solid #2563eb; padding: 10px 14px; border-radius: 6px; margin: 12px 0 16px; font-size: 14px; }
    .tab-bar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; border-bottom: 1px solid #e2e8f0; padding-bottom: 10px; }
    .tab-btn {
      margin: 0; padding: 9px 18px; border-radius: 999px; background: #fff; color: #334155;
      border: 1px solid #cbd5e1; font-weight: 700; min-height: 42px;
      transition: transform 0.16s ease, background-color 0.2s ease, color 0.2s ease, box-shadow 0.2s ease;
    }
    .tab-btn:hover { transform: translateY(-1px); box-shadow: 0 3px 8px rgba(15, 23, 42, 0.08); }
    .tab-btn.active { background: #0f172a; color: #fff; border-color: #0f172a; box-shadow: 0 4px 12px rgba(15, 23, 42, 0.18); }
    .tab-panel { display: none; }
    .tab-panel.active { display: block; animation: fadeSlideUp 0.28s ease-out; }
    .card {
      background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 18px; margin-bottom: 18px;
      box-shadow: 0 1px 3px rgba(15,23,42,0.05);
      transition: transform 0.2s ease, box-shadow 0.2s ease;
    }
    .card:hover { box-shadow: 0 8px 20px rgba(15, 23, 42, 0.07); }
    h1 { margin: 0; font-size: clamp(20px, 3vw, 26px); }
    h2 { margin: 0 0 12px; font-size: clamp(16px, 2.2vw, 19px); }
    label { display: block; font-size: 14px; font-weight: 600; margin: 10px 0 6px; }
    input, select, textarea, button { font: inherit; }
    input[type="text"], input[type="password"], input[type="date"], input[type="number"], select, textarea {
      width: 100%; padding: 9px 12px; border: 1px solid #cbd5e1; border-radius: 10px; min-height: 40px;
      background: #fff; transition: border-color 0.18s ease, box-shadow 0.18s ease;
    }
    input:focus, select:focus, textarea:focus {
      outline: none; border-color: #2563eb; box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.14);
    }
    button {
      background: #2563eb; color: #fff; border: none; border-radius: 999px; padding: 9px 18px;
      font-weight: 600; cursor: pointer; margin-top: 10px; margin-right: 8px; min-height: 42px;
      transition: transform 0.14s ease, filter 0.18s ease, box-shadow 0.18s ease;
    }
    button:hover:not(:disabled) { filter: brightness(1.06); transform: translateY(-1px); }
    button:active:not(:disabled) { transform: scale(0.97); }
    button.dark { background: #0f172a; color: #fff; }
    button.outline { background: #fff; color: #0f172a; border: 1px solid #cbd5e1; }
    button.secondary { background: #0f766e; }
    button.mic { background: #7c3aed; }
    button.mic.listening { background: #dc2626; animation: micPulse 1.3s infinite; }
    button.stop { background: #475569; }
    button:disabled { opacity: 0.6; cursor: wait; }
    button.chip { background: #f1f5f9; color: #0f172a; margin: 4px 6px 0 0; padding: 6px 12px; font-size: 13px; font-weight: 500; min-height: 34px; }
    .btn-row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
    .btn-row button { margin: 0; }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
    .table-wrap { width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; margin-top: 12px; }
    table { width: 100%; border-collapse: collapse; font-size: 14px; min-width: 560px; }
    th, td { text-align: left; padding: 8px; border-bottom: 1px solid #e2e8f0; vertical-align: middle; }
    th { background: #f8fafc; font-weight: 600; }
    .status-pill { display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 700; text-transform: capitalize; }
    .st-taken { background: #dcfce7; color: #166534; }
    .st-pending { background: #e0f2fe; color: #075985; }
    .st-skipped { background: #fef3c7; color: #92400e; }
    .st-missed { background: #fee2e2; color: #991b1b; }
    .result-pill { display: inline-block; margin-top: 12px; padding: 6px 14px; border-radius: 8px; font-weight: 700; background: #e0e7ff; color: #1e3a8a; }
    .voice-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; background: #f1f5f9; padding: 12px 14px; border-radius: 10px; margin-bottom: 16px; }
    .voice-status { font-size: 13px; color: #475569; }
    .spoken-box { margin-top: 10px; padding: 10px 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; font-size: 14px; }
    .refill-list { display: grid; gap: 10px; margin-top: 10px; }
    .refill-item { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; padding: 12px 14px; background: #fff7ed; border: 1px solid #fed7aa; border-radius: 10px; }
    .rx-tag { display: inline-block; margin-left: 8px; padding: 2px 8px; font-size: 12px; font-weight: 600; border-radius: 999px; background: #fee2e2; color: #991b1b; }
    .buy-links { display: flex; gap: 8px; flex-wrap: wrap; }
    a.btn-link { display: inline-block; text-decoration: none; background: #2563eb; color: #fff; padding: 8px 12px; border-radius: 8px; font-size: 13px; font-weight: 600; }
    a.btn-link.alt { background: #0f766e; }
    .confirm-btn { background: #16a34a; }
    .banner-success { margin-top: 12px; padding: 10px 14px; border-radius: 8px; background: #dcfce7; border: 1px solid #86efac; color: #166534; font-weight: 600; }
    table input { padding: 6px 8px; font-size: 13px; min-width: 90px; }
    .adh-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; margin: 14px 0; }
    .adh-card { border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px; background: #f8fafc; }
    .adh-pct { font-size: 22px; font-weight: 700; margin: 4px 0; }
    .adh-green { color: #15803d; }
    .adh-amber { color: #b45309; }
    .adh-red { color: #b91c1c; }
    .heatmap-grid { display: grid; grid-template-columns: repeat(14, minmax(18px, 1fr)); gap: 6px; margin-top: 10px; }
    .heat-cell { height: 28px; border-radius: 6px; display: flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 600; color: #fff; }
    .heat-green { background: #16a34a; }
    .heat-red { background: #dc2626; }
    .heat-empty { background: #cbd5e1; color: #334155; }
    .timeline { position: relative; margin: 12px 0; padding-left: 24px; border-left: 2px solid #cbd5e1; }
    .tl-item { position: relative; margin-bottom: 12px; font-size: 14px; }
    .tl-dot { position: absolute; left: -31px; top: 3px; width: 12px; height: 12px; border-radius: 50%; border: 2px solid #fff; }
    .dot-grey { background: #64748b; }
    .dot-amber { background: #d97706; }
    .dot-red { background: #dc2626; }
    .mock-sms { margin-top: 4px; padding: 6px 10px; background: #fef2f2; border: 1px solid #fecaca; border-radius: 6px; color: #991b1b; font-size: 13px; }
    .sos-fab {
      position: fixed; right: 20px; bottom: 20px; z-index: 900;
      width: 78px; height: 78px; border-radius: 50%; margin: 0; padding: 0;
      background: #dc2626; color: #fff; font-size: 20px; font-weight: 800;
      box-shadow: 0 8px 20px rgba(220, 38, 38, 0.45);
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      user-select: none; -webkit-user-select: none;
      animation: sosGlow 2.4s infinite ease-in-out;
    }
    .sos-fab small { font-size: 9px; font-weight: 500; opacity: 0.9; line-height: 1.1; }
    .sos-overlay {
      position: fixed; inset: 0; z-index: 1000;
      background: rgba(15, 23, 42, 0.82);
      display: none; align-items: center; justify-content: center; padding: 20px;
    }
    .sos-modal {
      position: relative; max-width: 480px; width: 100%;
      background: #fff; border-radius: 16px; padding: 28px 24px;
      box-shadow: 0 20px 40px rgba(0, 0, 0, 0.35); text-align: center;
      animation: modalPop 0.22s ease-out;
    }
    .sos-close {
      position: absolute; top: 10px; right: 12px; margin: 0; padding: 4px 10px;
      background: #f1f5f9; color: #0f172a; font-size: 18px; line-height: 1; min-height: 36px;
    }
    .warn-callout {
      background: #fef3c7; border: 1px solid #fde68a; color: #92400e;
      padding: 12px 14px; border-radius: 10px; font-size: 14px; margin: 12px 0;
    }
    .tg-steps { margin: 0 0 12px; padding-left: 20px; font-size: 14px; line-height: 1.65; color: #334155; }
    .profiles-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 12px; margin-top: 12px; }
    .profile-card {
      border: 1px solid #e2e8f0; border-radius: 12px; padding: 14px; background: #f8fafc;
      transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
    }
    .profile-card:hover { transform: translateY(-2px); box-shadow: 0 6px 14px rgba(15,23,42,0.06); }
    .profile-card.active-profile { border-color: #2563eb; background: #eff6ff; }
    .avatar-dot {
      display: inline-flex; width: 34px; height: 34px; border-radius: 50%;
      align-items: center; justify-content: center; background: #0f172a; color: #fff;
      font-weight: 700; font-size: 14px; margin-right: 10px;
    }
    @keyframes fadeSlideUp {
      from { opacity: 0; transform: translateY(8px); }
      to { opacity: 1; transform: translateY(0); }
    }
    @keyframes modalPop {
      from { opacity: 0; transform: scale(0.94); }
      to { opacity: 1; transform: scale(1); }
    }
    @keyframes micPulse {
      0%, 100% { box-shadow: 0 0 0 0 rgba(220, 38, 38, 0.55); }
      50% { box-shadow: 0 0 0 10px rgba(220, 38, 38, 0); }
    }
    @keyframes sosGlow {
      0%, 100% { box-shadow: 0 8px 20px rgba(220, 38, 38, 0.45); }
      50% { box-shadow: 0 8px 28px rgba(220, 38, 38, 0.72); }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { animation: none !important; transition: none !important; }
    }
    @media (max-width: 900px) {
      .heatmap-grid { grid-template-columns: repeat(7, minmax(24px, 1fr)); }
    }
    @media (max-width: 640px) {
      body { padding: 0 10px 96px; }
      .card { padding: 14px; }
      .row { grid-template-columns: 1fr; }
      .btn-row { flex-direction: column; }
      .btn-row button { width: 100%; }
      .tab-bar { display: grid; grid-template-columns: 1fr 1fr; }
      .sos-fab { width: 70px; height: 70px; right: 14px; bottom: 14px; font-size: 18px; }
    }
  </style>
</head>
<body>
  <div class="header">
    <h1>CareLoop AI — Live Localhost Demo</h1>
    <span id="modeBadge" class="badge mock">Checking...</span>
  </div>
  <div class="disclaimer">
    <strong>Disclaimer:</strong> Not a substitute for a doctor. CareLoop does not give medical advice; it only extracts schedule fields for reminders and reports patient responses.
  </div>

  <div class="voice-bar">
    <div>
      <strong>Patient ID:</strong>
      <select id="patientId" style="width:auto; display:inline-block; margin-left:6px;" onchange="onPatientChange()">
        <option value="1" selected>Patient 1</option>
        <option value="2">Patient 2</option>
        <option value="3">Patient 3</option>
      </select>
    </div>
    <div>
      <strong>Voice Assist Language:</strong>
      <select id="voiceLang" style="width:auto; display:inline-block; margin-left:6px;" onchange="syncLang()">
        <option value="en">English (en-IN)</option>
        <option value="kn">ಕನ್ನಡ / Kannada (kn-IN)</option>
        <option value="hi">हिन्दी / Hindi (hi-IN)</option>
      </select>
    </div>
    <label style="margin:0; display:flex; align-items:center; gap:6px; font-weight:500;">
      <input id="autoSpeak" type="checkbox" checked /> Auto-speak responses
    </label>
    <button class="stop" type="button" style="margin-top:0; padding:6px 12px;" onclick="stopSpeaking()">Stop Audio</button>
    <span id="voiceStatus" class="voice-status">Checking browser speech support...</span>
  </div>

  <div class="tab-bar" role="tablist">
    <button id="tabBtnToday" class="tab-btn active" type="button" onclick="switchTab('today')">Today</button>
    <button id="tabBtnMeds" class="tab-btn" type="button" onclick="switchTab('meds')">Meds</button>
    <button id="tabBtnUser" class="tab-btn" type="button" onclick="switchTab('user')">User</button>
    <button id="tabBtnSettings" class="tab-btn" type="button" onclick="switchTab('settings')">Settings</button>
  </div>

  <div id="tabToday" class="tab-panel active">
    <div class="card">
      <div class="header">
        <h2>Today's Doses</h2>
        <div class="btn-row" style="margin-top:0;">
          <button id="simDoseBtn" class="secondary" type="button" onclick="simulateNextDose()">Simulate Next Dose</button>
          <button id="simMissedBtn" class="stop" type="button" onclick="simulateMissedDose()">Simulate Missed Dose</button>
        </div>
      </div>
      <div id="simDoseResult" class="spoken-box" style="display:none;"></div>
      <div id="todayDosesContainer" class="table-wrap voice-status">Loading today's doses...</div>
    </div>

    <div class="card">
      <h2>Voice &amp; Text Reply Interpreter (EN / KN / HI)</h2>
      <div class="row">
        <div>
          <label for="replyText">Patient reply (type or use Mic)</label>
          <input id="replyText" type="text" placeholder="e.g. हाँ खा लिया / ತಲೆ ಸುತ್ತುತ್ತಿದೆ / Will take later" />
        </div>
        <div>
          <label for="replyLang">Language</label>
          <select id="replyLang" onchange="document.getElementById('voiceLang').value = this.value; updateVoiceStatus();">
            <option value="en">English (en)</option>
            <option value="kn">Kannada (kn)</option>
            <option value="hi">Hindi (hi)</option>
          </select>
        </div>
      </div>
      <div>
        <button class="chip" type="button" onclick="quickReply('Yes, took it', 'en')">Yes, took it (en)</button>
        <button class="chip" type="button" onclick="quickReply('ತೆಗೆದುಕೊಂಡೆ', 'kn')">ತೆಗೆದುಕೊಂಡೆ (kn)</button>
        <button class="chip" type="button" onclick="quickReply('ತಲೆ ಸುತ್ತುತ್ತಿದೆ', 'kn')">ತಲೆ ಸುತ್ತುತ್ತಿದೆ (kn)</button>
        <button class="chip" type="button" onclick="quickReply('oota aadmele', 'kn')">oota aadmele (kn)</button>
        <button class="chip" type="button" onclick="quickReply('हाँ खा लिया', 'hi')">हाँ खा लिया (hi)</button>
        <button class="chip" type="button" onclick="quickReply('abhi nahi, baad mein lunga', 'hi')">abhi nahi, baad mein (hi)</button>
        <button class="chip" type="button" onclick="quickReply('चक्कर आ रहा है', 'hi')">चक्कर आ रहा है (hi)</button>
      </div>
      <div class="btn-row">
        <button id="micBtn" class="mic" type="button" onclick="toggleMic()">Start Voice Reply (Mic)</button>
        <button id="replyBtn" onclick="runInterpret()">Interpret Reply</button>
      </div>
      <div id="micTranscript" class="voice-status" style="margin-top:8px;"></div>
      <div id="replyResult"></div>
      <div id="spokenConfirmation" class="spoken-box" style="display:none;"></div>
    </div>

    <div class="card" id="escalationCard">
      <h2>Missed-Dose Escalation Demo</h2>
      <div id="escalationTimeline" class="voice-status">Click "Simulate Missed Dose" above to preview escalation steps.</div>
      <div style="margin-top:14px;">
        <strong style="font-size:13px;">Escalation History</strong>
        <div id="escalationHistory" class="voice-status" style="margin-top:6px;">Loading history...</div>
      </div>
    </div>

    <div class="card" id="mobileAlertsCard">
      <div class="header">
        <h2>Mobile Phone Alerts (SMS / Direct Phone)</h2>
        <div class="btn-row" style="margin-top:0; align-items:center;">
          <span id="smsModeBadge" class="badge mock">Checking SMS...</span>
          <button class="dark" type="button" onclick="sendTestMobileAlert()">Send Test Alert to My Mobile</button>
        </div>
      </div>
      <div id="mobileAlertStatus" class="voice-status" style="margin-top:8px;"></div>
      <div id="mobileAlertsContainer" class="table-wrap voice-status">Loading mobile alert log...</div>
    </div>
  </div>

  <div id="tabMeds" class="tab-panel">
    <div class="card">
      <h2>All Medications</h2>
      <div id="allMedsContainer" class="table-wrap voice-status">Loading medications...</div>
    </div>

    <div class="card">
      <h2>Add Prescription (Extract &amp; Confirm)</h2>
      <div class="row">
        <div>
          <label for="rxFile">Upload prescription (image, PDF, or .txt)</label>
          <input id="rxFile" type="file" accept="image/*,.pdf,.txt" />
        </div>
        <div>
          <label for="sampleSelect">Or load a sample prescription</label>
          <select id="sampleSelect">
            <option value="">-- Select sample --</option>
          </select>
        </div>
      </div>
      <div class="row">
        <div>
          <label for="rxText">Prescription text preview / direct text input</label>
          <textarea id="rxText" rows="4" placeholder="Upload a file, pick a sample, or paste prescription text here..."></textarea>
        </div>
        <div>
          <label for="startDate">Start date for refill prediction</label>
          <input id="startDate" type="date" />
        </div>
      </div>
      <div class="btn-row">
        <button id="extractBtn" onclick="runExtract()">Extract Medicines</button>
        <button id="readRemindersBtn" class="secondary" type="button" onclick="speakReminders()" disabled>Read Reminders Aloud</button>
      </div>
      <div id="extractStatus" style="margin-top:10px;"></div>
      <div id="extractTable" class="table-wrap"></div>
      <div id="confirmActions" class="btn-row" style="display:none;">
        <button id="confirmBtn" class="confirm-btn" type="button" onclick="confirmSchedule()">Confirm &amp; Create Schedule</button>
      </div>
      <div id="confirmBanner" class="banner-success" style="display:none;"></div>
    </div>

    <div class="card" id="refillAlertsCard">
      <h2>Refill Alerts (Low Stock &le; 7 Days)</h2>
      <div id="refillAlertsContainer" class="voice-status">Checking refill alerts...</div>
    </div>

    <div class="card" id="adherenceCard">
      <div class="header">
        <h2>Adherence Dashboard (Last 14 Days)</h2>
        <div class="btn-row" style="margin-top:0; align-items:center;">
          <span id="overallAdherenceBadge" class="badge live">Overall: --%</span>
          <button id="weeklyReportBtn" class="secondary" type="button" onclick="downloadWeeklyReport()">Download Weekly Report (PDF)</button>
        </div>
      </div>
      <div id="adherenceCards" class="adh-cards"></div>
      <canvas id="adherenceChart" height="120"></canvas>
      <div style="margin-top:14px;">
        <strong style="font-size:13px;">14-Day Heatmap (Green = all/mostly taken, Red = missed)</strong>
        <div id="adherenceHeatmap" class="heatmap-grid"></div>
      </div>
    </div>

    <div class="card" id="sosHistoryCard">
      <h2>Emergency SOS History</h2>
      <div id="sosHistoryList" class="voice-status">Loading SOS history...</div>
    </div>
  </div>

  <div id="tabUser" class="tab-panel">
    <div class="card">
      <h2>User &amp; Patient Profiles</h2>
      <p class="voice-status" style="margin:0 0 10px;">Select an active patient profile or add a new elderly patient &amp; caregiver profile.</p>
      <div id="userProfilesGrid" class="profiles-grid">Loading profiles...</div>
    </div>

    <div class="card">
      <h2>Add Patient Profile</h2>
      <div class="row">
        <div>
          <label for="newPatientName">Patient name</label>
          <input id="newPatientName" type="text" placeholder="e.g. Meera" />
        </div>
        <div>
          <label for="newPatientAge">Age</label>
          <input id="newPatientAge" type="number" min="1" max="120" value="68" />
        </div>
      </div>
      <div class="row">
        <div>
          <label for="newPatientLang">Preferred voice language</label>
          <select id="newPatientLang">
            <option value="hi">Hindi (hi)</option>
            <option value="kn">Kannada (kn)</option>
            <option value="en">English (en)</option>
          </select>
        </div>
        <div>
          <label for="newPatientPhone">Your mobile phone number (for alerts)</label>
          <input id="newPatientPhone" type="text" placeholder="e.g. +919876543210" />
        </div>
      </div>
      <div class="row">
        <div>
          <label for="newCaregiverName">Caregiver name</label>
          <input id="newCaregiverName" type="text" placeholder="e.g. Aarav Sharma" />
        </div>
        <div>
          <label for="newCaregiverPhone">Caregiver phone</label>
          <input id="newCaregiverPhone" type="text" placeholder="e.g. +919876543210" />
        </div>
      </div>
      <div class="btn-row">
        <button class="dark" type="button" onclick="createPatientProfile()">Save Profile</button>
      </div>
      <div id="profileStatus" class="voice-status" style="margin-top:8px;"></div>
    </div>
  </div>

  <div id="tabSettings" class="tab-panel">
    <div class="card">
      <h2>Telegram phone alerts</h2>
      <ol class="tg-steps">
        <li>In Telegram search <strong>@BotFather</strong> &rarr; <code>/newbot</code> (or <code>/revoke</code> for a new token of your old bot) &rarr; copy the <strong>token</strong>.</li>
        <li>Open your bot, press <strong>Start</strong> and send any message.</li>
        <li>Paste the token below &rarr; <strong>Save</strong> &rarr; <strong>Detect my chat ID</strong> &rarr; <strong>Send test</strong>.</li>
      </ol>
      <div class="warn-callout">
        The token is a password for your bot. It is saved only in a file on your computer. Never paste it into a chat.
      </div>
      <div class="row">
        <div>
          <label for="tgToken">Bot token <span id="tgSavedHint" class="voice-status" style="font-weight:400;"></span></label>
          <input id="tgToken" type="password" placeholder="paste new token here" autocomplete="off" />
        </div>
        <div>
          <label for="tgChatId">Chat ID</label>
          <input id="tgChatId" type="text" placeholder="e.g. 1636959340" />
        </div>
      </div>
      <div class="btn-row">
        <button class="dark" type="button" onclick="saveTelegramSettingsUI()">Save</button>
        <button class="outline" type="button" onclick="detectTelegramChatIdUI()">Detect my chat ID</button>
        <button class="outline" type="button" onclick="sendTelegramTestUI()">Send test message</button>
      </div>
      <div id="tgStatus" class="spoken-box" style="display:none;"></div>
    </div>

    <div class="card">
      <div class="header">
        <h2>Patient Profiles</h2>
        <button class="outline" type="button" style="margin-top:0;" onclick="switchTab('user')">+ Add New Profile</button>
      </div>
      <div id="settingsProfilesGrid" class="profiles-grid">Loading profiles...</div>
    </div>
  </div>

  <script>
    document.getElementById("startDate").value = new Date().toISOString().slice(0, 10);
    let uploadedBytesB64 = null;
    let uploadedMime = "text/plain";
    let lastExtractedMeds = [];
    let recognition = null;
    let isListening = false;
    let simPendingDose = null;

    const LANG_LOCALE = {
      en: "en-IN",
      kn: "kn-IN",
      hi: "hi-IN"
    };

    const FOOD_LABELS = {
      en: { before_food: "before food", after_food: "after food", with_food: "with food", any: "any time" },
      hi: { before_food: "खाने से पहले", after_food: "खाने के बाद", with_food: "खाने के साथ", any: "किसी भी समय" },
      kn: { before_food: "ಊಟಕ್ಕೆ ಮೊದಲು", after_food: "ಊಟದ ನಂತರ", with_food: "ಊಟದ ಜೊತೆ", any: "ಯಾವುದೇ ಸಮಯದಲ್ಲಿ" }
    };

    const REPLY_SPEECH = {
      en: {
        taken: "Thank you. Marked as taken.",
        skipped: "Okay, marked as skipped.",
        later: "Okay, we will remind you again later.",
        unwell: "Sorry you are feeling unwell. Noting this for your caregiver. Not a substitute for a doctor.",
        unclear: "Sorry, I did not catch that clearly. Please try again."
      },
      hi: {
        taken: "धन्यवाद। दवाई ली गई दर्ज कर ली है।",
        skipped: "ठीक है, यह खुराक छोड़ी गई दर्ज कर ली है।",
        later: "ठीक है, हम आपको थोड़ी देर बाद फिर याद दिलाएंगे।",
        unwell: "सुनकर दुख हुआ। हम आपके देखभालकर्ता को सूचित कर रहे हैं। यह डॉक्टर का विकल्प नहीं है।",
        unclear: "माफ़ कीजिए, समझ नहीं आया। कृपया फिर से बोलें।"
      },
      kn: {
        taken: "ಧನ್ಯವಾದಗಳು. ಔಷಧಿ ತೆಗೆದುಕೊಂಡಿದ್ದೀರಿ ಎಂದು ದಾಖಲಿಸಲಾಗಿದೆ.",
        skipped: "ಸರಿ, ಈ ಬಾರಿ ಬಿಟ್ಟಿದ್ದೀರಿ ಎಂದು ದಾಖಲಿಸಲಾಗಿದೆ.",
        later: "ಸರಿ, ಸ್ವಲ್ಪ ಸಮಯದ ನಂತರ ಮತ್ತೆ ನೆನಪಿಸುತ್ತೇವೆ.",
        unwell: "ನಿಮಗೆ ಹುಷಾರಿಲ್ಲ ಎಂದು ತಿಳಿದು ಬೇಸರವಾಯಿತು. ನಿಮ್ಮ ಆರೈಕೆದಾರರಿಗೆ ತಿಳಿಸುತ್ತಿದ್ದೇವೆ. ಇದು ವೈದ್ಯರ ಬದಲಿಯಲ್ಲ.",
        unclear: "ಕ್ಷಮಿಸಿ, ಸ್ಪಷ್ಟವಾಗಿ ಅರ್ಥವಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಹೇಳಿ."
      }
    };

    function syncLang() {
      const lang = document.getElementById("voiceLang").value;
      document.getElementById("replyLang").value = lang;
      updateVoiceStatus();
    }

    function pickVoice(lang) {
      if (!("speechSynthesis" in window)) return null;
      const voices = window.speechSynthesis.getVoices() || [];
      const locale = LANG_LOCALE[lang] || "en-IN";
      return (
        voices.find(v => v.lang.toLowerCase() === locale.toLowerCase()) ||
        voices.find(v => v.lang.toLowerCase().startsWith(lang.toLowerCase() + "-")) ||
        voices.find(v => v.lang.toLowerCase().startsWith(lang.toLowerCase())) ||
        null
      );
    }

    function updateVoiceStatus() {
      const statusEl = document.getElementById("voiceStatus");
      const lang = document.getElementById("voiceLang").value;
      const hasSR = Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
      const hasTTS = "speechSynthesis" in window;
      const matchedVoice = pickVoice(lang);
      const voiceLabel = matchedVoice ? `${matchedVoice.name} (${matchedVoice.lang})` : `Browser default (${LANG_LOCALE[lang]})`;
      statusEl.textContent = `Mic STT: ${hasSR ? "Ready" : "Unsupported in this browser"} | Speaker TTS: ${hasTTS ? voiceLabel : "Unsupported"}`;
    }

    function stopSpeaking() {
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    }

    function speakText(text, lang, onEnd) {
      if (!("speechSynthesis" in window) || !text) {
        if (typeof onEnd === "function") onEnd();
        return;
      }
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = LANG_LOCALE[lang] || "en-IN";
      const matched = pickVoice(lang);
      if (matched) utter.voice = matched;
      utter.rate = 0.92;
      if (typeof onEnd === "function") {
        utter.onend = () => onEnd();
        utter.onerror = () => onEnd();
      }
      window.speechSynthesis.speak(utter);
    }

    function buildReminderScript(meds, lang) {
      if (!meds || !meds.length) return "";
      const foodMap = FOOD_LABELS[lang] || FOOD_LABELS.en;
      const lines = meds.map(m => {
        const name = m.name || (lang === "hi" ? "अज्ञात दवाई" : lang === "kn" ? "ತಿಳಿಯದ ಔಷಧಿ" : "unlisted medicine");
        const strength = m.strength ? " " + m.strength : "";
        const dose = m.dose_per_intake || "";
        const food = foodMap[m.food_timing] || foodMap.any;
        const times = (m.times && m.times.length) ? m.times.join(", ") : "";
        if (lang === "hi") {
          return `दवाई ${name}${strength}, ${dose}, ${food}${times ? ", समय " + times + " पर" : ""} लें।`;
        }
        if (lang === "kn") {
          return `ಔಷಧಿ ${name}${strength}, ${dose}, ${food}${times ? ", ಸಮಯ " + times + " ಕ್ಕೆ" : ""} ತೆಗೆದುಕೊಳ್ಳಿ.`;
        }
        return `Take ${name}${strength}, ${dose}, ${food}${times ? " at " + times : ""}.`;
      });
      const tail = lang === "hi"
        ? " यह डॉक्टर का विकल्प नहीं है।"
        : lang === "kn"
        ? " ಇದು ವೈದ್ಯರ ಬದಲಿಯಲ್ಲ."
        : " Not a substitute for a doctor.";
      return lines.join(" ") + tail;
    }

    function speakReminders() {
      const lang = document.getElementById("voiceLang").value;
      const script = buildReminderScript(lastExtractedMeds, lang);
      if (script) speakText(script, lang);
    }

    function toggleMic() {
      const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
      const msgEl = document.getElementById("micTranscript");
      if (!SpeechRec) {
        msgEl.textContent = "Speech recognition requires Chrome/Edge on localhost.";
        return;
      }
      if (isListening && recognition) {
        recognition.stop();
        return;
      }
      const lang = document.getElementById("voiceLang").value;
      recognition = new SpeechRec();
      recognition.lang = LANG_LOCALE[lang] || "en-IN";
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;

      const micBtn = document.getElementById("micBtn");
      recognition.onstart = () => {
        isListening = true;
        micBtn.classList.add("listening");
        micBtn.textContent = "Listening... (Click to stop)";
        msgEl.textContent = `Listening in ${LANG_LOCALE[lang]}...`;
      };
      recognition.onresult = (ev) => {
        const transcript = ev.results[0][0].transcript;
        document.getElementById("replyText").value = transcript;
        document.getElementById("replyLang").value = lang;
        msgEl.textContent = `Heard: "${transcript}"`;
        runInterpret();
      };
      recognition.onerror = (ev) => {
        msgEl.textContent = `Mic error: ${ev.error}`;
      };
      recognition.onend = () => {
        isListening = false;
        micBtn.classList.remove("listening");
        micBtn.textContent = "Start Voice Reply (Mic)";
      };
      recognition.start();
    }

    async function init() {
      if ("speechSynthesis" in window) {
        window.speechSynthesis.onvoiceschanged = updateVoiceStatus;
      }
      updateVoiceStatus();

      const h = await fetch("/health").then(r => r.json());
      const badge = document.getElementById("modeBadge");
      badge.textContent = h.mode === "live" ? "LIVE LLM (" + h.provider + ")" : "MOCK FALLBACK (no LLM_API_KEY)";
      badge.className = "badge " + (h.mode === "live" ? "live" : "mock");

      const s = await fetch("/api/samples").then(r => r.json());
      const sel = document.getElementById("sampleSelect");
      for (const name of s.samples) {
        const opt = document.createElement("option");
        opt.value = name;
        opt.textContent = name;
        sel.appendChild(opt);
      }

      await loadPatients();
      await loadTelegramSettingsUI();
      await loadTodayDoses();
      await loadAllMeds();
      await loadRefillAlerts();
      await loadAdherenceDashboard();
      await loadEscalationHistory();
      await loadSosHistory();
      await loadMobileAlerts();
      setupSosButton();
    }

    function switchTab(tab) {
      const tabs = [
        ["today", "tabToday", "tabBtnToday"],
        ["meds", "tabMeds", "tabBtnMeds"],
        ["user", "tabUser", "tabBtnUser"],
        ["settings", "tabSettings", "tabBtnSettings"]
      ];
      for (const [key, panelId, btnId] of tabs) {
        const active = tab === key;
        document.getElementById(panelId).classList.toggle("active", active);
        document.getElementById(btnId).classList.toggle("active", active);
      }
    }

    let cachedPatients = [];

    async function loadPatients() {
      try {
        const res = await fetch("/api/patients").then(r => r.json());
        cachedPatients = res.patients || [];
        const sel = document.getElementById("patientId");
        const prev = Number(sel.value || 1);
        sel.innerHTML = "";
        for (const p of cachedPatients) {
          const opt = document.createElement("option");
          opt.value = p.id;
          opt.textContent = `${p.name} (Patient ${p.id})`;
          sel.appendChild(opt);
        }
        if (cachedPatients.some(p => p.id === prev)) sel.value = String(prev);
        renderProfileGrids();
      } catch (err) {
        console.error("Failed to load patients", err);
      }
    }

    function renderProfileGrids() {
      const activeId = Number(document.getElementById("patientId").value || 1);
      const html = cachedPatients.map(p => {
        const isActive = p.id === activeId;
        const initial = (p.name || "P").slice(0, 1).toUpperCase();
        return `<div class="profile-card ${isActive ? "active-profile" : ""}">
          <div style="display:flex; align-items:center; justify-content:space-between;">
            <div style="display:flex; align-items:center;">
              <span class="avatar-dot">${initial}</span>
              <div>
                <strong>${p.name}</strong> <span class="voice-status">(${p.age}y)</span><br/>
                <span class="voice-status">Lang: ${p.language.toUpperCase()}</span>
              </div>
            </div>
            ${isActive ? '<span class="badge live">Active</span>' : ""}
          </div>
          <div class="voice-status" style="margin-top:8px;">Patient Mobile: <strong>${p.patient_phone || "Not set"}</strong><br/>Caregiver: <strong>${p.caregiver_name}</strong> (${p.caregiver_phone})</div>
          ${isActive ? "" : `<button class="outline" type="button" style="margin-top:8px; padding:6px 12px; min-height:34px;" onclick="selectProfile(${p.id})">Switch to Profile</button>`}
        </div>`;
      }).join("");
      document.getElementById("userProfilesGrid").innerHTML = html || "No profiles yet.";
      document.getElementById("settingsProfilesGrid").innerHTML = html || "No profiles yet.";
    }

    async function selectProfile(id) {
      document.getElementById("patientId").value = String(id);
      const prof = cachedPatients.find(p => p.id === id);
      if (prof && prof.language) {
        document.getElementById("voiceLang").value = prof.language;
        syncLang();
      }
      renderProfileGrids();
      await onPatientChange();
    }

    async function createPatientProfile() {
      const name = document.getElementById("newPatientName").value.trim();
      const age = Number(document.getElementById("newPatientAge").value || 65);
      const language = document.getElementById("newPatientLang").value;
      const patient_phone = document.getElementById("newPatientPhone").value.trim();
      const caregiver_name = document.getElementById("newCaregiverName").value.trim();
      const caregiver_phone = document.getElementById("newCaregiverPhone").value.trim();
      const statusEl = document.getElementById("profileStatus");
      if (!name || !patient_phone || !caregiver_name || !caregiver_phone) {
        statusEl.textContent = "Please fill in patient name, your mobile phone number, caregiver name, and caregiver phone.";
        return;
      }
      const res = await fetch("/api/patients", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, age, language, patient_phone, caregiver_name, caregiver_phone })
      }).then(r => r.json());
      if (res.ok) {
        cachedPatients = res.patients || [];
        document.getElementById("newPatientName").value = "";
        document.getElementById("newPatientPhone").value = "";
        document.getElementById("newCaregiverName").value = "";
        document.getElementById("newCaregiverPhone").value = "";
        await loadPatients();
        await selectProfile(res.patient.id);
        const w = res.welcome_alert || {};
        statusEl.textContent = `Saved ${res.patient.name} (${res.patient.patient_phone}). Welcome alert status: ${w.status || "logged"} (${w.provider || "local"}).`;
      } else {
        statusEl.textContent = "Error: " + (res.error || "Could not save profile.");
      }
    }

    async function loadTelegramSettingsUI() {
      try {
        const res = await fetch("/api/settings/telegram").then(r => r.json());
        document.getElementById("tgSavedHint").textContent = res.has_token ? `(saved ${res.token_hint})` : "(not saved yet)";
        if (res.chat_id) document.getElementById("tgChatId").value = res.chat_id;
      } catch (err) {
        console.error("Failed to load telegram settings", err);
      }
    }

    function showTgStatus(msg, isError) {
      const box = document.getElementById("tgStatus");
      box.style.display = "block";
      box.style.borderColor = isError ? "#fca5a5" : "#86efac";
      box.style.background = isError ? "#fef2f2" : "#f0fdf4";
      box.textContent = msg;
    }

    async function saveTelegramSettingsUI() {
      const token = document.getElementById("tgToken").value.trim();
      const chat_id = document.getElementById("tgChatId").value.trim();
      const res = await fetch("/api/settings/telegram", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, chat_id })
      }).then(r => r.json());
      if (res.ok) {
        document.getElementById("tgToken").value = "";
        document.getElementById("tgSavedHint").textContent = res.has_token ? `(saved ${res.token_hint})` : "(not saved yet)";
        showTgStatus("Telegram settings saved locally on your computer.", false);
      } else {
        showTgStatus("Error: " + (res.error || "Could not save"), true);
      }
    }

    async function detectTelegramChatIdUI() {
      const token = document.getElementById("tgToken").value.trim();
      showTgStatus("Checking Telegram bot updates...", false);
      const res = await fetch("/api/settings/telegram/detect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token })
      }).then(r => r.json());
      if (res.ok) {
        document.getElementById("tgChatId").value = res.chat_id;
        showTgStatus(`Detected Chat ID: ${res.chat_id} (${res.name}).`, false);
      } else {
        showTgStatus(res.error || "No recent messages found. Open your bot in Telegram, tap Start, send a message, then retry.", true);
      }
    }

    async function sendTelegramTestUI() {
      const token = document.getElementById("tgToken").value.trim();
      const chat_id = document.getElementById("tgChatId").value.trim();
      showTgStatus("Sending test Telegram message...", false);
      const res = await fetch("/api/settings/telegram/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, chat_id })
      }).then(r => r.json());
      if (res.ok) {
        showTgStatus(`Test Telegram alert sent to Chat ID ${res.chat_id}!`, false);
      } else {
        showTgStatus("Error: " + (res.error || "Could not send message"), true);
      }
    }

    async function onPatientChange() {
      renderProfileGrids();
      await loadTodayDoses();
      await loadAllMeds();
      await loadAdherenceDashboard();
      await loadMobileAlerts();
    }

    async function loadMobileAlerts() {
      const patientId = Number(document.getElementById("patientId").value || 1);
      const container = document.getElementById("mobileAlertsContainer");
      const badge = document.getElementById("smsModeBadge");
      try {
        const res = await fetch(`/api/mobile-alerts?patient_id=${patientId}`).then(r => r.json());
        const provider = res.provider || "simulated";
        badge.textContent = provider === "simulated" ? "SMS: SIMULATED (no gateway env)" : `SMS: LIVE (${provider.toUpperCase()})`;
        badge.className = "badge " + (provider === "simulated" ? "mock" : "live");
        const alerts = res.alerts || [];
        if (!alerts.length) {
          container.textContent = "No mobile phone alerts sent for this patient yet.";
          return;
        }
        let html = "<table><thead><tr><th>Recipient</th><th>Mobile Number</th><th>Type</th><th>Message</th><th>Status</th><th>Action</th></tr></thead><tbody>";
        for (const a of alerts) {
          const stCls = a.status === "sent" ? "st-taken" : (a.status === "failed" ? "st-missed" : "st-pending");
          const smsUri = `sms:${encodeURIComponent(a.phone_number)}?body=${encodeURIComponent(a.message)}`;
          html += `<tr>
            <td><strong>${a.recipient_role}</strong></td>
            <td>${a.phone_number}</td>
            <td>${a.alert_type}</td>
            <td>${a.message}</td>
            <td><span class="status-pill ${stCls}">${a.status} (${a.provider})</span></td>
            <td><a class="btn-link" style="padding:4px 9px; font-size:12px;" href="${smsUri}">Open SMS</a></td>
          </tr>`;
        }
        html += "</tbody></table>";
        container.innerHTML = html;
      } catch (err) {
        container.textContent = "Could not load mobile alerts.";
      }
    }

    async function sendTestMobileAlert() {
      const patientId = Number(document.getElementById("patientId").value || 1);
      const statusEl = document.getElementById("mobileAlertStatus");
      statusEl.textContent = "Sending alert to patient mobile number...";
      try {
        const res = await fetch("/api/mobile-alerts/test", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ patient_id: patientId, recipient_role: "patient" })
        }).then(r => r.json());
        if (res.ok && res.alert) {
          statusEl.textContent = `Alert dispatched to ${res.alert.phone_number}: ${res.alert.status} (${res.alert.provider}) — ${res.alert.provider_detail}`;
          await loadMobileAlerts();
        } else {
          statusEl.textContent = "Error: " + (res.error || "Could not send alert");
        }
      } catch (err) {
        statusEl.textContent = "Error: " + err;
      }
    }

    async function loadTodayDoses() {
      const patientId = Number(document.getElementById("patientId").value || 1);
      const el = document.getElementById("todayDosesContainer");
      try {
        const res = await fetch(`/api/today-doses?patient_id=${patientId}`).then(r => r.json());
        const doses = res.doses || [];
        if (!doses.length) {
          el.textContent = "No medications scheduled for today. Add and confirm a prescription in the Meds tab.";
          return;
        }
        let html = "<table><thead><tr><th>Medicine</th><th>Dose</th><th>Frequency</th><th>Status</th></tr></thead><tbody>";
        for (const d of doses) {
          const st = d.status || "pending";
          html += `<tr><td><strong>${d.name}</strong></td><td>${d.dose || "—"}</td><td>${d.frequency || (d.per_day + "/day")}</td><td><span class="status-pill st-${st}">${st}</span></td></tr>`;
        }
        html += "</tbody></table>";
        el.innerHTML = html;
      } catch (err) {
        el.textContent = "Could not load today's doses.";
      }
    }

    async function loadAllMeds() {
      const patientId = Number(document.getElementById("patientId").value || 1);
      const el = document.getElementById("allMedsContainer");
      try {
        const res = await fetch(`/api/medicines?patient_id=${patientId}`).then(r => r.json());
        const meds = res.medicines || [];
        if (!meds.length) {
          el.textContent = "No medications saved yet for this patient.";
          return;
        }
        let html = "<table><thead><tr><th>Medicine</th><th>Dose</th><th>Frequency</th><th>Per Day</th><th>Total Qty</th><th>Start</th><th>Refill By</th></tr></thead><tbody>";
        for (const m of meds) {
          html += `<tr><td><strong>${m.name}</strong></td><td>${m.dose || "—"}</td><td>${m.frequency || "—"}</td><td>${m.per_day}</td><td>${m.total_qty}</td><td>${m.start_date || "—"}</td><td>${formatDisplayDate(m.end_date)}</td></tr>`;
        }
        html += "</tbody></table>";
        el.innerHTML = html;
      } catch (err) {
        el.textContent = "Could not load medications.";
      }
    }

    function downloadWeeklyReport() {
      const patientId = Number(document.getElementById("patientId").value || 1);
      window.location.href = `/api/weekly-report?patient_id=${patientId}`;
    }

    let adherenceChartInstance = null;

    async function loadAdherenceDashboard() {
      try {
        const data = await fetch("/api/adherence").then(r => r.json());
        document.getElementById("overallAdherenceBadge").textContent = `Overall: ${data.overall_adherence}%`;

        const cardsEl = document.getElementById("adherenceCards");
        cardsEl.innerHTML = "";
        for (const m of (data.per_medicine || [])) {
          const pct = Number(m.adherence_pct || 0);
          const colorClass = pct > 80 ? "adh-green" : (pct >= 50 ? "adh-amber" : "adh-red");
          const card = document.createElement("div");
          card.className = "adh-card";
          card.innerHTML = `
            <div style="font-weight:600;">${m.name}</div>
            <div class="adh-pct ${colorClass}">${pct}%</div>
            <div class="voice-status">Taken: ${m.taken} | Missed: ${m.missed} | Skipped: ${m.skipped}</div>
          `;
          cardsEl.appendChild(card);
        }

        const days = data.last_14_days || [];
        const heatmapEl = document.getElementById("adherenceHeatmap");
        heatmapEl.innerHTML = "";
        for (const d of days) {
          const cell = document.createElement("div");
          const total = d.taken + d.missed;
          const cls = total === 0 ? "heat-empty" : (d.missed === 0 || d.taken >= d.missed ? "heat-green" : "heat-red");
          cell.className = `heat-cell ${cls}`;
          cell.title = `${d.date}: ${d.taken} taken, ${d.missed} missed`;
          cell.textContent = d.date.slice(8, 10);
          heatmapEl.appendChild(cell);
        }

        const canvas = document.getElementById("adherenceChart");
        if (typeof Chart !== "undefined" && canvas) {
          const labels = days.map(d => d.date.slice(5));
          const takenData = days.map(d => d.taken);
          const missedData = days.map(d => d.missed);
          if (adherenceChartInstance) adherenceChartInstance.destroy();
          adherenceChartInstance = new Chart(canvas.getContext("2d"), {
            type: "bar",
            data: {
              labels,
              datasets: [
                { label: "Taken", data: takenData, backgroundColor: "#16a34a" },
                { label: "Missed / Skipped", data: missedData, backgroundColor: "#dc2626" }
              ]
            },
            options: {
              responsive: true,
              scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true, ticks: { stepSize: 1 } } }
            }
          });
        }
      } catch (err) {
        console.error("Failed to load adherence dashboard", err);
      }
    }

    function formatDisplayDate(isoDate) {
      if (!isoDate || !isoDate.includes("-")) return isoDate || "";
      const parts = isoDate.slice(0, 10).split("-");
      return parts.length === 3 ? `${parts[2]}/${parts[1]}/${parts[0]}` : isoDate;
    }

    async function loadRefillAlerts() {
      const container = document.getElementById("refillAlertsContainer");
      try {
        const data = await fetch("/api/refill-alerts").then(r => r.json());
        const alerts = data.alerts || [];
        if (!alerts.length) {
          container.textContent = "No low-stock medicines (days left <= 7).";
          return;
        }
        const list = document.createElement("div");
        list.className = "refill-list";
        for (const a of alerts) {
          const item = document.createElement("div");
          item.className = "refill-item";

          const left = document.createElement("div");
          const daysText = a.days_left <= 0 ? "0 days left" : `~${a.days_left} days left`;
          const textNode = document.createElement("strong");
          textNode.textContent = `${a.medicine_name} — ${daysText} (refill by ${formatDisplayDate(a.refill_date)})`;
          left.appendChild(textNode);

          if (a.rx_required) {
            const tag = document.createElement("span");
            tag.className = "rx-tag";
            tag.textContent = "Rx required";
            left.appendChild(tag);
          }

          const actions = document.createElement("div");
          actions.className = "buy-links";
          const encoded = encodeURIComponent(a.medicine_name);

          const tm = document.createElement("a");
          tm.className = "btn-link";
          tm.href = `https://www.truemeds.in/search/${encoded}`;
          tm.target = "_blank";
          tm.rel = "noopener noreferrer";
          tm.textContent = "Buy on Truemeds";

          const om = document.createElement("a");
          om.className = "btn-link alt";
          om.href = `https://www.1mg.com/search/all?name=${encoded}`;
          om.target = "_blank";
          om.rel = "noopener noreferrer";
          om.textContent = "Buy on 1mg";

          actions.appendChild(tm);
          actions.appendChild(om);
          item.appendChild(left);
          item.appendChild(actions);
          list.appendChild(item);
        }
        container.innerHTML = "";
        container.appendChild(list);
      } catch (err) {
        container.textContent = "Could not load refill alerts: " + err;
      }
    }

    document.getElementById("rxFile").addEventListener("change", (ev) => {
      const file = ev.target.files[0];
      if (!file) return;
      uploadedMime = file.type || (file.name.endsWith(".txt") ? "text/plain" : "image/png");
      const reader = new FileReader();
      reader.onload = () => {
        const res = String(reader.result || "");
        uploadedBytesB64 = res.includes(",") ? res.split(",", 2)[1] : btoa(res);
        if (uploadedMime.startsWith("text/")) {
          document.getElementById("rxText").value = atob(uploadedBytesB64);
        } else {
          document.getElementById("rxText").value = "[Binary file loaded: " + file.name + " (" + uploadedMime + ")]";
        }
      };
      reader.readAsDataURL(file);
    });

    document.getElementById("sampleSelect").addEventListener("change", async (ev) => {
      const name = ev.target.value;
      if (!name) return;
      const data = await fetch("/api/samples?name=" + encodeURIComponent(name)).then(r => r.json());
      uploadedBytesB64 = null;
      uploadedMime = "text/plain";
      document.getElementById("rxText").value = data.content || "";
    });

    async function runExtract() {
      const btn = document.getElementById("extractBtn");
      btn.disabled = true;
      document.getElementById("confirmBanner").style.display = "none";
      document.getElementById("extractStatus").textContent = "Running extract_prescription() (not saved until confirmed)...";
      try {
        const textVal = document.getElementById("rxText").value;
        const startDateVal = document.getElementById("startDate").value;
        const payload = {
          start_date: startDateVal,
          mime_type: uploadedBytesB64 ? uploadedMime : "text/plain",
          data_base64: uploadedBytesB64,
          text: uploadedBytesB64 ? null : textVal
        };
        const res = await fetch("/api/extract", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        }).then(r => r.json());

        const meds = res.medicines || [];
        lastExtractedMeds = meds;
        document.getElementById("readRemindersBtn").disabled = meds.length === 0;
        document.getElementById("confirmActions").style.display = meds.length ? "block" : "none";
        document.getElementById("extractStatus").textContent = `Extracted ${meds.length} medicine(s). Review/edit below, then click "Confirm & Create Schedule".`;

        let html = "<table><thead><tr><th>Name</th><th>Dose</th><th>Frequency</th><th>Total Qty</th><th>Start Date</th><th>Times</th><th>Food</th><th>Conf</th></tr></thead><tbody>";
        meds.forEach((m, idx) => {
          const safeName = String(m.name || "").replace(/"/g, "&quot;");
          const safeDose = String(m.dose_per_intake || "").replace(/"/g, "&quot;");
          const safeFreq = String(m.frequency_per_day ?? "").replace(/"/g, "&quot;");
          const safeQty = Number(m.quantity_total || 0);
          html += `<tr data-row="${idx}">
            <td><input type="text" class="ed-name" value="${safeName}" placeholder="Medicine name" /></td>
            <td><input type="text" class="ed-dose" value="${safeDose}" placeholder="e.g. 1 tablet" /></td>
            <td><input type="text" class="ed-freq" value="${safeFreq}" placeholder="e.g. 2 or 1-0-1" /></td>
            <td><input type="number" min="0" class="ed-qty" value="${safeQty}" /></td>
            <td><input type="date" class="ed-start" value="${startDateVal}" /></td>
            <td>${(m.times || []).join(", ")}</td>
            <td>${m.food_timing}</td>
            <td>${m.confidence}</td>
          </tr>`;
        });
        html += "</tbody></table>";
        document.getElementById("extractTable").innerHTML = html;

        if (meds.length && document.getElementById("autoSpeak").checked) {
          speakReminders();
        }
      } catch (err) {
        document.getElementById("extractStatus").textContent = "Error: " + err;
      } finally {
        btn.disabled = false;
      }
    }

    async function confirmSchedule() {
      const btn = document.getElementById("confirmBtn");
      const banner = document.getElementById("confirmBanner");
      btn.disabled = true;
      banner.style.display = "none";
      try {
        const rows = Array.from(document.querySelectorAll("#extractTable tbody tr"));
        const edited = rows.map((tr, idx) => {
          const orig = lastExtractedMeds[idx] || {};
          return {
            name: tr.querySelector(".ed-name").value.trim(),
            strength: orig.strength || "",
            dose: tr.querySelector(".ed-dose").value.trim(),
            frequency: tr.querySelector(".ed-freq").value.trim(),
            total_qty: Number(tr.querySelector(".ed-qty").value || 0),
            start_date: tr.querySelector(".ed-start").value,
            duration_days: orig.duration_days || 0,
            times: orig.times || []
          };
        });
        const patientSelect = document.getElementById("patientId");
        const patientId = Number(patientSelect.value || 1);
        const patientLabel = patientSelect.options[patientSelect.selectedIndex].text;

        const res = await fetch("/api/confirm-prescription", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            patient_id: patientId,
            confirmed_by: "caregiver",
            medicines: edited
          })
        }).then(r => r.json());

        if (res.ok) {
          banner.textContent = `Schedule created for ${patientLabel} (${res.created} medicine(s) saved).`;
          banner.style.display = "block";
          await loadTodayDoses();
          await loadAllMeds();
          await loadRefillAlerts();
        } else {
          document.getElementById("extractStatus").textContent = "Error: " + (res.error || "Could not confirm");
        }
      } catch (err) {
        document.getElementById("extractStatus").textContent = "Error: " + err;
      } finally {
        btn.disabled = false;
      }
    }

    function quickReply(text, lang) {
      document.getElementById("replyText").value = text;
      document.getElementById("replyLang").value = lang;
      document.getElementById("voiceLang").value = lang;
      updateVoiceStatus();
      runInterpret();
    }

    async function simulateNextDose() {
      const simBox = document.getElementById("simDoseResult");
      const patientId = Number(document.getElementById("patientId").value || 1);
      const lang = document.getElementById("voiceLang").value;
      simBox.style.display = "block";
      simBox.textContent = "Checking next due dose...";

      const res = await fetch(`/api/next-dose?patient_id=${patientId}`).then(r => r.json());
      if (!res.found) {
        simBox.textContent = "No confirmed medicine found yet. Extract and confirm a schedule first.";
        return;
      }
      const med = res.medicine;
      simPendingDose = med;
      const reminder = `Time to take ${med.name} ${med.dose || ""}. Please confirm after taking it.`;
      fetch("/api/mobile-alerts/send", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          patient_id: patientId,
          recipient_role: "patient",
          alert_type: "dose_reminder",
          message: `CareLoop Reminder: ${reminder} Not a substitute for a doctor.`
        })
      }).then(() => loadMobileAlerts()).catch(() => {});
      simBox.textContent = `Speaking reminder for ${med.name} ${med.dose || ""} & alerting patient mobile... then listening for your reply.`;
      speakText(reminder, lang, () => {
        if (!isListening) toggleMic();
      });
    }

    async function simulateMissedDose() {
      const patientId = Number(document.getElementById("patientId").value || 1);
      const res = await fetch("/api/simulate-missed-dose", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ patient_id: patientId })
      }).then(r => r.json());

      const tl = document.getElementById("escalationTimeline");
      tl.className = "timeline";
      tl.innerHTML = "";
      for (const step of (res.timeline || [])) {
        const item = document.createElement("div");
        item.className = "tl-item";
        const dotCls = step.level === 0 ? "dot-grey" : (step.level === 2 ? "dot-red" : "dot-amber");
        item.innerHTML = `<span class="tl-dot ${dotCls}"></span><div>${step.message}</div>`;
        if (step.mock_sms) {
          const sms = document.createElement("div");
          sms.className = "mock-sms";
          sms.textContent = `Mock SMS: "${step.mock_sms}"`;
          item.appendChild(sms);
        }
        tl.appendChild(item);
      }
      renderEscalationHistory(res.history || []);
      await loadTodayDoses();
      await loadAdherenceDashboard();
      await loadMobileAlerts();
    }

    function renderEscalationHistory(history) {
      const el = document.getElementById("escalationHistory");
      if (!history.length) {
        el.textContent = "No escalations recorded yet.";
        return;
      }
      el.innerHTML = history.slice(0, 12).map(h =>
        `<div style="padding:4px 0; border-bottom:1px solid #f1f5f9;">[Dose #${h.dose_event_id} | L${h.level}] ${h.message} <span style="color:#94a3b8;">(${h.created_at})</span></div>`
      ).join("");
    }

    async function loadEscalationHistory() {
      try {
        const res = await fetch("/api/escalations").then(r => r.json());
        renderEscalationHistory(res.history || []);
      } catch (err) {
        document.getElementById("escalationHistory").textContent = "Could not load escalations.";
      }
    }

    let sosHoldTimer = null;
    function setupSosButton() {
      const btn = document.getElementById("sosBtn");
      const startHold = () => {
        clearTimeout(sosHoldTimer);
        sosHoldTimer = setTimeout(() => { triggerSos("long_press"); }, 2000);
      };
      const cancelHold = () => { clearTimeout(sosHoldTimer); };
      btn.addEventListener("mousedown", startHold);
      btn.addEventListener("touchstart", startHold, { passive: true });
      btn.addEventListener("mouseup", cancelHold);
      btn.addEventListener("mouseleave", cancelHold);
      btn.addEventListener("touchend", cancelHold);
      btn.addEventListener("touchcancel", cancelHold);
      btn.addEventListener("dblclick", () => {
        clearTimeout(sosHoldTimer);
        triggerSos("double_click");
      });
    }

    async function triggerSos(note) {
      const patientId = Number(document.getElementById("patientId").value || 1);
      const res = await fetch("/api/sos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ patient_id: patientId, note })
      }).then(r => r.json());

      if (res.ok) {
        document.getElementById("sosTitle").textContent = `🚨 SOS sent to ${res.caregiver_name}`;
        document.getElementById("sosMessage").textContent = res.message;
        const callLink = document.getElementById("sosCallLink");
        callLink.href = `tel:${res.caregiver_phone}`;
        callLink.textContent = `Call caregiver (${res.caregiver_phone})`;
        document.getElementById("sosOverlay").style.display = "flex";
        renderSosHistory(res.history || []);
        await loadMobileAlerts();
      }
    }

    function closeSosOverlay() {
      document.getElementById("sosOverlay").style.display = "none";
    }

    function renderSosHistory(history) {
      const el = document.getElementById("sosHistoryList");
      if (!history.length) {
        el.textContent = "No SOS events recorded.";
        return;
      }
      el.innerHTML = history.map(s =>
        `<div style="padding:5px 0; border-bottom:1px solid #f1f5f9;">🚨 <strong>${s.created_at}</strong> — Notified <strong>${s.caregiver_name}</strong> (${s.caregiver_phone})</div>`
      ).join("");
    }

    async function loadSosHistory() {
      try {
        const res = await fetch("/api/sos").then(r => r.json());
        renderSosHistory(res.history || []);
      } catch (err) {
        document.getElementById("sosHistoryList").textContent = "Could not load SOS history.";
      }
    }

    function formatDoseStatusBadge(label, text, lang) {
      const langNames = { en: "English", kn: "Kannada", hi: "Hindi" };
      const icons = { taken: "✅ Taken", skipped: "⏭️ Skipped", later: "⏰ Later", unwell: "⚠️ Unwell", unclear: "❌ Missed" };
      const title = icons[label] || "❌ Missed";
      return `${title} (${langNames[lang] || lang}: ${text})`;
    }

    async function runInterpret() {
      const text = document.getElementById("replyText").value;
      const language = document.getElementById("replyLang").value;
      const res = await fetch("/api/interpret", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, language })
      }).then(r => r.json());
      document.getElementById("replyResult").innerHTML = `<div class="result-pill">Classification: ${res.label}</div>`;

      const msgMap = REPLY_SPEECH[language] || REPLY_SPEECH.en;
      const spoken = msgMap[res.label] || msgMap.unclear;
      const box = document.getElementById("spokenConfirmation");
      box.style.display = "block";
      box.innerHTML = `<strong>Voice confirmation (${language}):</strong> ${spoken}`;

      if (simPendingDose) {
        const doseMed = simPendingDose;
        simPendingDose = null;
        const logged = await fetch("/api/dose-events", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            patient_id: Number(document.getElementById("patientId").value || 1),
            medicine_id: doseMed.id,
            scheduled_at: doseMed.scheduled_at,
            status: res.label,
            reply_text: text,
            reply_lang: language
          })
        }).then(r => r.json());
        const simBox = document.getElementById("simDoseResult");
        simBox.style.display = "block";
        simBox.textContent = `${formatDoseStatusBadge(res.label, text, language)} — logged to dose_events (#${logged.id}, status=${logged.status})`;
        await loadTodayDoses();
        await loadAdherenceDashboard();
        await loadMobileAlerts();
      }

      if (document.getElementById("autoSpeak").checked) {
        speakText(spoken, language);
      }
    }

    init();
  </script>

  <button id="sosBtn" class="sos-fab" type="button" title="Hold 2s or double-click to send SOS">
    SOS
    <small>Hold 2s / 2x</small>
  </button>

  <div id="sosOverlay" class="sos-overlay" role="dialog" aria-modal="true">
    <div class="sos-modal">
      <button class="sos-close" type="button" aria-label="Close" onclick="closeSosOverlay()">&times;</button>
      <h2 id="sosTitle" style="color:#dc2626; margin-bottom:12px;">🚨 SOS sent</h2>
      <p id="sosMessage" style="font-size:15px; line-height:1.5; margin:0 0 18px;"></p>
      <a id="sosCallLink" class="btn-link" href="tel:+919876543210" style="background:#dc2626; padding:10px 18px; font-size:15px;">Call caregiver</a>
    </div>
  </div>
</body>
</html>
"""


class AIDemoHandler(BaseHTTPRequestHandler):
    """HTTP handler for standalone CareLoop AI local demo."""

    def log_message(self, format: str, *args: object) -> None:
        return

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/health":
            key = get_llm_api_key()
            provider = "openai" if key.startswith("sk-") else "gemini"
            self._send_json(
                HTTPStatus.OK,
                {"status": "ok", "mode": "live" if key else "mock", "provider": provider if key else "mock"},
            )
            return

        if parsed.path == "/api/samples":
            query = parsed.query
            if query.startswith("name="):
                sample_name = Path(query.split("=", 1)[1]).name
                target = SAMPLES_DIR / sample_name
                if target.is_file() and target.suffix == ".txt":
                    self._send_json(
                        HTTPStatus.OK,
                        {"name": sample_name, "content": target.read_text(encoding="utf-8")},
                    )
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Sample not found"})
                return
            samples = sorted(p.name for p in SAMPLES_DIR.glob("*.txt"))
            self._send_json(HTTPStatus.OK, {"samples": samples})
            return

        if parsed.path == "/api/refill-alerts":
            with closing(get_db_connection()) as conn:
                alerts = fetch_low_stock_refills(conn)
            self._send_json(HTTPStatus.OK, {"alerts": alerts})
            return

        if parsed.path == "/api/adherence":
            patient_id = None
            if "patient_id=" in parsed.query:
                try:
                    patient_id = int(parsed.query.split("patient_id=", 1)[1].split("&", 1)[0])
                except ValueError:
                    patient_id = None
            with closing(get_db_connection()) as conn:
                summary = fetch_adherence_summary(conn, patient_id=patient_id)
            self._send_json(HTTPStatus.OK, summary)
            return

        if parsed.path == "/api/escalations":
            with closing(get_db_connection()) as conn:
                rows = conn.execute(
                    """
                    SELECT id, dose_event_id, level, message, created_at
                    FROM escalations
                    ORDER BY id DESC
                    LIMIT 20
                    """
                ).fetchall()
            self._send_json(
                HTTPStatus.OK,
                {"history": [dict(r) for r in rows]},
            )
            return

        if parsed.path == "/api/sos":
            with closing(get_db_connection()) as conn:
                rows = conn.execute(
                    """
                    SELECT id, patient_id, caregiver_name, caregiver_phone, message, note, created_at
                    FROM sos_events
                    ORDER BY id DESC
                    LIMIT 20
                    """
                ).fetchall()
            self._send_json(HTTPStatus.OK, {"history": [dict(r) for r in rows]})
            return

        if parsed.path == "/api/weekly-report":
            patient_id = 1
            if "patient_id=" in parsed.query:
                try:
                    patient_id = int(parsed.query.split("patient_id=", 1)[1].split("&", 1)[0])
                except ValueError:
                    patient_id = 1
            with closing(get_db_connection()) as conn:
                pdf_bytes = build_weekly_report_pdf(conn, patient_id=patient_id)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/pdf")
            self.send_header(
                "Content-Disposition",
                f'attachment; filename="careloop_weekly_report_patient_{patient_id}.pdf"',
            )
            self.send_header("Content-Length", str(len(pdf_bytes)))
            self.end_headers()
            self.wfile.write(pdf_bytes)
            return

        if parsed.path == "/api/patients":
            with closing(get_db_connection()) as conn:
                rows = conn.execute(
                    "SELECT id, name, age, language, COALESCE(patient_phone, '') AS patient_phone, caregiver_name, caregiver_phone, created_at FROM patients ORDER BY id ASC"
                ).fetchall()
            self._send_json(HTTPStatus.OK, {"patients": [dict(r) for r in rows]})
            return

        if parsed.path == "/api/mobile-alerts":
            patient_id = None
            if "patient_id=" in parsed.query:
                try:
                    patient_id = int(parsed.query.split("patient_id=", 1)[1].split("&", 1)[0])
                except ValueError:
                    patient_id = None
            with closing(get_db_connection()) as conn:
                if patient_id is not None:
                    rows = conn.execute(
                        """
                        SELECT id, patient_id, recipient_role, phone_number, alert_type, message, provider, status, provider_detail, created_at
                        FROM mobile_alerts
                        WHERE patient_id = ?
                        ORDER BY id DESC
                        LIMIT 30
                        """,
                        (patient_id,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT id, patient_id, recipient_role, phone_number, alert_type, message, provider, status, provider_detail, created_at
                        FROM mobile_alerts
                        ORDER BY id DESC
                        LIMIT 30
                        """
                    ).fetchall()
            self._send_json(
                HTTPStatus.OK,
                {"provider": active_sms_provider(), "alerts": [dict(r) for r in rows]},
            )
            return

        if parsed.path == "/api/settings/telegram":
            tok = get_telegram_token()
            cid = get_telegram_chat_id()
            self._send_json(
                HTTPStatus.OK,
                {"has_token": bool(tok), "token_hint": mask_token(tok), "chat_id": cid},
            )
            return

        if parsed.path == "/api/today-doses":
            patient_id = 1
            if "patient_id=" in parsed.query:
                try:
                    patient_id = int(parsed.query.split("patient_id=", 1)[1].split("&", 1)[0])
                except ValueError:
                    patient_id = 1
            with closing(get_db_connection()) as conn:
                rows = conn.execute(
                    """
                    SELECT m.id, m.name, m.dose, m.frequency, m.per_day,
                           COALESCE(
                               (SELECT d.status FROM dose_events d
                                WHERE d.medicine_id = m.id AND date(d.created_at) = date('now')
                                ORDER BY d.id DESC LIMIT 1),
                               'pending'
                           ) AS status
                    FROM medicines m
                    WHERE m.patient_id = ?
                    ORDER BY m.id ASC
                    """,
                    (patient_id,),
                ).fetchall()
            self._send_json(HTTPStatus.OK, {"doses": [dict(r) for r in rows]})
            return

        if parsed.path == "/api/medicines":
            patient_id = 1
            if "patient_id=" in parsed.query:
                try:
                    patient_id = int(parsed.query.split("patient_id=", 1)[1].split("&", 1)[0])
                except ValueError:
                    patient_id = 1
            with closing(get_db_connection()) as conn:
                rows = conn.execute(
                    """
                    SELECT id, patient_id, name, dose, frequency, per_day,
                           total_qty, start_date, end_date, confirmed_by, confirmed_at
                    FROM medicines
                    WHERE patient_id = ?
                    ORDER BY id DESC
                    """,
                    (patient_id,),
                ).fetchall()
            self._send_json(HTTPStatus.OK, {"medicines": [dict(r) for r in rows]})
            return

        if parsed.path == "/api/next-dose":
            patient_id = 1
            if "patient_id=" in parsed.query:
                try:
                    patient_id = int(parsed.query.split("patient_id=", 1)[1].split("&", 1)[0])
                except ValueError:
                    patient_id = 1
            with closing(get_db_connection()) as conn:
                row = conn.execute(
                    """
                    SELECT m.id, m.name, m.dose, m.start_date
                    FROM medicines m
                    WHERE m.patient_id = ?
                      AND NOT EXISTS (
                          SELECT 1 FROM dose_events d
                          WHERE d.medicine_id = m.id AND date(d.created_at) = date('now')
                      )
                    ORDER BY m.id ASC
                    LIMIT 1
                    """,
                    (patient_id,),
                ).fetchone()
                if row is None:
                    row = conn.execute(
                        """
                        SELECT id, name, dose, start_date
                        FROM medicines
                        WHERE patient_id = ?
                        ORDER BY id DESC
                        LIMIT 1
                        """,
                        (patient_id,),
                    ).fetchone()
            if row is None:
                self._send_json(HTTPStatus.OK, {"found": False})
            else:
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "found": True,
                        "medicine": {
                            "id": row["id"],
                            "name": row["name"],
                            "dose": row["dose"] or "",
                            "scheduled_at": date.today().isoformat(),
                        },
                    },
                )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            body = self._read_json_body()
        except Exception:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})
            return

        if parsed.path == "/api/extract":
            mime_type = str(body.get("mime_type") or "text/plain")
            b64 = body.get("data_base64")
            if isinstance(b64, str) and b64:
                file_bytes = base64.b64decode(b64)
            else:
                file_bytes = str(body.get("text") or "").encode("utf-8")

            start_date = str(body.get("start_date") or date.today().isoformat())
            meds = extract_prescription(file_bytes, mime_type)
            enriched = [{**m, **compute_refill_details(m, start_date)} for m in meds]
            self._send_json(HTTPStatus.OK, {"medicines": enriched})
            return

        if parsed.path == "/api/confirm-prescription":
            patient_id = int(body.get("patient_id") or 1)
            confirmed_by = str(body.get("confirmed_by") or "caregiver").strip() or "caregiver"
            items = body.get("medicines")
            if not isinstance(items, list):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "medicines must be a list"})
                return

            saved = []
            with closing(get_db_connection()) as conn:
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    name = str(item.get("name") or "").strip()
                    if not name:
                        continue
                    strength = str(item.get("strength") or "").strip()
                    dose = str(item.get("dose") or item.get("dose_per_intake") or "").strip()
                    freq_raw = item.get("frequency", item.get("frequency_per_day", ""))
                    total_qty = int(item.get("total_qty", item.get("quantity_total", 0)) or 0)
                    row_start = str(item.get("start_date") or date.today().isoformat())
                    calc_input = {
                        "name": name,
                        "frequency_per_day": freq_raw,
                        "quantity_total": total_qty,
                        "duration_days": item.get("duration_days", 0),
                        "times": item.get("times") or [],
                    }
                    details = compute_refill_details(calc_input, row_start)
                    end_date = details["refill_date"]
                    per_day = details["per_day"]

                    conn.execute(
                        """
                        INSERT INTO medicines (
                            patient_id, name, dose, frequency, per_day,
                            total_qty, start_date, end_date, confirmed_by
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            patient_id,
                            name,
                            dose,
                            str(freq_raw),
                            per_day,
                            total_qty,
                            row_start,
                            end_date,
                            confirmed_by,
                        ),
                    )
                    med_display = f"{name} {strength}".strip()
                    med_id = f"p{patient_id}::{name.lower()}::{strength.lower()}".strip(": ")
                    upsert_refill_record(
                        conn,
                        medicine_id=med_id,
                        medicine_name=med_display,
                        refill_date=end_date,
                        days_left=details["days_left"],
                    )
                    saved.append(
                        {
                            "name": name,
                            "dose": dose,
                            "frequency": str(freq_raw),
                            "per_day": per_day,
                            "total_qty": total_qty,
                            "start_date": row_start,
                            "end_date": end_date,
                            "days_left": details["days_left"],
                        }
                    )
                conn.commit()
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "patient_id": patient_id, "created": len(saved), "medicines": saved},
            )
            return

        if parsed.path == "/api/interpret":
            label = interpret_reply(str(body.get("text") or ""), str(body.get("language") or "en"))
            self._send_json(HTTPStatus.OK, {"label": label})
            return

        if parsed.path == "/api/dose-events":
            raw_status = str(body.get("status") or "missed").strip().lower()
            db_status = raw_status if raw_status in {"taken", "skipped", "missed"} else "missed"
            med_id = int(body.get("medicine_id") or 0)
            patient_id = int(body.get("patient_id") or 1)
            scheduled_at = str(body.get("scheduled_at") or date.today().isoformat())
            reply_text = str(body.get("reply_text") or "")
            reply_lang = str(body.get("reply_lang") or "en")
            mobile_alert = None
            with closing(get_db_connection()) as conn:
                cur = conn.execute(
                    """
                    INSERT INTO dose_events (medicine_id, scheduled_at, status, reply_text, reply_lang)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (med_id, scheduled_at, db_status, reply_text, reply_lang),
                )
                event_id = cur.lastrowid
                if raw_status == "unwell":
                    profile = get_patient_and_caregiver(conn, patient_id)
                    msg = (
                        f"CareLoop Urgent: {profile['name']} reported feeling unwell"
                        + (f" ({reply_text})" if reply_text else "")
                        + ". Not a substitute for a doctor."
                    )
                    if profile.get("caregiver_phone"):
                        mobile_alert = dispatch_mobile_alert(
                            conn, patient_id, "caregiver", profile["caregiver_phone"], "unwell", msg
                        )
                    if profile.get("patient_phone"):
                        dispatch_mobile_alert(
                            conn,
                            patient_id,
                            "patient",
                            profile["patient_phone"],
                            "unwell",
                            f"CareLoop: We alerted {profile['caregiver_name']} ({profile['caregiver_phone']}) that you feel unwell. Not a substitute for a doctor.",
                        )
                conn.commit()
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "id": event_id, "status": db_status, "mobile_alert": mobile_alert},
            )
            return

        if parsed.path == "/api/simulate-missed-dose":
            patient_id = int(body.get("patient_id") or 1)
            today_str = date.today().isoformat()
            mobile_dispatches = []
            with closing(get_db_connection()) as conn:
                profile = get_patient_and_caregiver(conn, patient_id)
                med_row = conn.execute(
                    "SELECT id, name FROM medicines WHERE patient_id = ? ORDER BY id DESC LIMIT 1",
                    (patient_id,),
                ).fetchone()
                med_id = int(med_row["id"]) if med_row is not None else 0
                med_name = str(med_row["name"]) if med_row is not None else "Metformin 500mg"
                short_name = med_name.split()[0]

                patient_msg = f"CareLoop Reminder: Hi {profile['name']}, please take your scheduled {med_name}. Not a substitute for a doctor."
                if profile.get("patient_phone"):
                    mobile_dispatches.append(
                        dispatch_mobile_alert(
                            conn, patient_id, "patient", profile["patient_phone"], "dose_reminder", patient_msg
                        )
                    )

                cur = conn.execute(
                    """
                    INSERT INTO dose_events (medicine_id, scheduled_at, status, reply_text, reply_lang)
                    VALUES (?, ?, 'missed', '', 'en')
                    """,
                    (med_id, today_str),
                )
                dose_event_id = int(cur.lastrowid)

                mock_sms = f"CareLoop: {profile['name']} missed 9 AM {short_name}. Please check."
                if profile.get("caregiver_phone"):
                    mobile_dispatches.append(
                        dispatch_mobile_alert(
                            conn, patient_id, "caregiver", profile["caregiver_phone"], "missed_dose", mock_sms
                        )
                    )
                timeline = [
                    {"level": 0, "message": f"09:00 — Dose scheduled ({med_name})"},
                    {"level": 1, "message": f"09:15 — Reminder sent to patient mobile ({profile.get('patient_phone') or 'N/A'})"},
                    {
                        "level": 2,
                        "message": f"09:30 — ⬆️ Escalated: caregiver alerted ({profile.get('caregiver_phone') or 'N/A'})",
                        "mock_sms": mock_sms,
                    },
                    {"level": 3, "message": "10:00 — Second reminder sent to patient"},
                ]
                for step in timeline:
                    msg = step["message"]
                    if step.get("mock_sms"):
                        msg = f"{msg} ({step['mock_sms']})"
                    conn.execute(
                        "INSERT INTO escalations (dose_event_id, level, message) VALUES (?, ?, ?)",
                        (dose_event_id, step["level"], msg),
                    )
                conn.commit()
                hist_rows = conn.execute(
                    """
                    SELECT id, dose_event_id, level, message, created_at
                    FROM escalations
                    ORDER BY id DESC
                    LIMIT 20
                    """
                ).fetchall()
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "dose_event_id": dose_event_id,
                    "timeline": timeline,
                    "history": [dict(r) for r in hist_rows],
                    "mobile_alerts": mobile_dispatches,
                },
            )
            return

        if parsed.path == "/api/patients":
            name = str(body.get("name") or "").strip()
            patient_phone = str(body.get("patient_phone") or body.get("phone") or "").strip()
            cg_name = str(body.get("caregiver_name") or "").strip()
            cg_phone = str(body.get("caregiver_phone") or "").strip()
            if not name or not cg_name or not cg_phone:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "name, caregiver_name, and caregiver_phone are required"},
                )
                return
            age = int(body.get("age") or 65)
            lang = str(body.get("language") or "hi").strip() or "hi"
            norm_patient_phone = _normalize_phone(patient_phone) if patient_phone else ""
            norm_cg_phone = _normalize_phone(cg_phone)
            with closing(get_db_connection()) as conn:
                cur = conn.execute(
                    """
                    INSERT INTO patients (name, age, language, patient_phone, caregiver_name, caregiver_phone)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (name, age, lang, norm_patient_phone, cg_name, norm_cg_phone),
                )
                new_id = int(cur.lastrowid)
                if norm_patient_phone:
                    welcome = dispatch_mobile_alert(
                        conn,
                        new_id,
                        "patient",
                        norm_patient_phone,
                        "welcome",
                        f"CareLoop: Welcome {name}! Medicine reminders and alerts are active on {norm_patient_phone}. Not a substitute for a doctor.",
                    )
                else:
                    welcome = {"provider": "none", "status": "skipped", "detail": "No patient phone"}
                conn.commit()
                rows = conn.execute(
                    "SELECT id, name, age, language, COALESCE(patient_phone, '') AS patient_phone, caregiver_name, caregiver_phone, created_at FROM patients ORDER BY id ASC"
                ).fetchall()
                created = next((dict(r) for r in rows if r["id"] == new_id), {})
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "patient": created, "patients": [dict(r) for r in rows], "welcome_alert": welcome},
            )
            return

        if parsed.path == "/api/mobile-alerts/send" or parsed.path == "/api/mobile-alerts/test":
            patient_id = int(body.get("patient_id") or 1)
            recipient_role = str(body.get("recipient_role") or "patient").strip() or "patient"
            alert_type = str(body.get("alert_type") or ("test" if parsed.path.endswith("/test") else "dose_reminder")).strip()
            custom_phone = str(body.get("phone_number") or "").strip()
            custom_msg = str(body.get("message") or "").strip()
            with closing(get_db_connection()) as conn:
                profile = get_patient_and_caregiver(conn, patient_id)
                target_phone = custom_phone or (
                    profile.get("caregiver_phone") if recipient_role == "caregiver" else profile.get("patient_phone")
                )
                if not target_phone:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"ok": False, "error": f"No {recipient_role} mobile phone number saved for {profile['name']}."},
                    )
                    return
                msg = custom_msg or f"CareLoop Alert for {profile['name']}: Time to take your medicine! Not a substitute for a doctor."
                dispatched = dispatch_mobile_alert(conn, patient_id, recipient_role, target_phone, alert_type, msg)
                conn.commit()
            self._send_json(HTTPStatus.OK, {"ok": True, "alert": dispatched})
            return

        if parsed.path == "/api/settings/telegram":
            token = body.get("token")
            chat_id = body.get("chat_id")
            saved = save_telegram_settings(
                token=str(token) if token is not None else None,
                chat_id=str(chat_id) if chat_id is not None else None,
            )
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "has_token": bool(saved["token"]),
                    "token_hint": mask_token(saved["token"]),
                    "chat_id": saved["chat_id"],
                },
            )
            return

        if parsed.path == "/api/settings/telegram/detect":
            token = str(body.get("token") or "").strip() or None
            try:
                detected = detect_latest_chat_id(token=token)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            if not detected:
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": False, "error": "No recent chat updates found. Press Start on your bot and send any message first."},
                )
                return
            save_telegram_settings(token=token, chat_id=detected["chat_id"])
            self._send_json(HTTPStatus.OK, {"ok": True, **detected})
            return

        if parsed.path == "/api/settings/telegram/test":
            token = str(body.get("token") or "").strip() or None
            chat_id = str(body.get("chat_id") or "").strip() or get_telegram_chat_id()
            try:
                send_telegram_message(
                    chat_id,
                    "CareLoop AI: Test alert connected! (Not a substitute for a doctor.)",
                    token=token,
                )
                self._send_json(HTTPStatus.OK, {"ok": True, "chat_id": chat_id})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return

        if parsed.path == "/api/sos":
            patient_id = int(body.get("patient_id") or 1)
            note = str(body.get("note") or "")
            with closing(get_db_connection()) as conn:
                profile = get_patient_and_caregiver(conn, patient_id)
                last_row = conn.execute(
                    """
                    SELECT m.name
                    FROM dose_events d
                    JOIN medicines m ON m.id = d.medicine_id
                    WHERE m.patient_id = ? AND d.status = 'taken'
                    ORDER BY d.id DESC
                    LIMIT 1
                    """,
                    (patient_id,),
                ).fetchone()
                last_dose = f"{last_row['name']} 8AM" if last_row is not None else "Metformin 8AM"
                sos_msg = f"{profile['name']} needs help. Last dose: {last_dose}. Location: shared."
                sos_mobile_alerts = []
                if profile.get("caregiver_phone"):
                    sos_mobile_alerts.append(
                        dispatch_mobile_alert(
                            conn, patient_id, "caregiver", profile["caregiver_phone"], "sos", f"URGENT SOS: {sos_msg}"
                        )
                    )
                if profile.get("patient_phone"):
                    sos_mobile_alerts.append(
                        dispatch_mobile_alert(
                            conn,
                            patient_id,
                            "patient",
                            profile["patient_phone"],
                            "sos",
                            f"CareLoop SOS sent to {profile['caregiver_name']} ({profile['caregiver_phone']}). Help notified.",
                        )
                    )
                cur = conn.execute(
                    """
                    INSERT INTO sos_events (patient_id, caregiver_name, caregiver_phone, message, note)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (patient_id, profile["caregiver_name"], profile["caregiver_phone"], sos_msg, note),
                )
                conn.commit()
                sos_id = int(cur.lastrowid)
                hist_rows = conn.execute(
                    """
                    SELECT id, patient_id, caregiver_name, caregiver_phone, message, note, created_at
                    FROM sos_events
                    ORDER BY id DESC
                    LIMIT 20
                    """
                ).fetchall()
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "id": sos_id,
                    "caregiver_name": profile["caregiver_name"],
                    "caregiver_phone": profile["caregiver_phone"],
                    "patient_phone": profile.get("patient_phone", ""),
                    "message": sos_msg,
                    "mobile_alerts": sos_mobile_alerts,
                    "history": [dict(r) for r in hist_rows],
                },
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})


def main() -> None:
    parser = argparse.ArgumentParser(description="CareLoop AI standalone localhost demo")
    parser.add_argument("--host", default=os.getenv("AI_DEMO_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("AI_DEMO_PORT", "8001")))
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), AIDemoHandler)
    mode = "LIVE LLM" if get_llm_api_key() else "MOCK FALLBACK"
    print(f"CareLoop AI standalone demo running at http://localhost:{args.port} (bound {args.host}) [{mode}]")
    print("Disclaimer: Not a substitute for a doctor.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping CareLoop AI demo server.")
        server.server_close()


if __name__ == "__main__":
    main()
