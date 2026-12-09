"""Combined CareLoop Backend + Unified Web Server.

Exposes the CareLoop REST API and, when frontend/dist is built, also serves
the React SPA from the same origin (ideal for single-server AWS deployment).

Run:
    python -m backend.server

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import argparse
import os
import threading
import time
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from ai.demo_server import active_sms_provider, send_mobile_sms
from ai.llm_client import get_llm_api_key
from ai.telegram_helper import (
    detect_latest_chat_id,
    get_telegram_chat_id,
    get_telegram_token,
    mask_token,
    save_telegram_settings,
    send_telegram_message,
)
from backend.chatbot import generate_funny_reply, get_chatbot_api_key
from backend.db import (
    advance_escalation_once,
    authenticate_user,
    confirm_prescription_records,
    create_patient_record,
    create_sos_record,
    decrement_medicine_stock_on_taken,
    delete_medicine_record,
    delete_patient_record,
    ensure_demo_user,
    get_connection,
    increment_medicine_stock_on_undo,
    list_medicines,
    list_mobile_alerts,
    list_patients,
    list_sos_events,
    mark_medicine_ordered,
    record_agent_call,
    record_mobile_alert,
    register_user,
    resolve_sos_record,
    restock_medicine_record,
    seed_demo_data,
    update_patient_record,
    verify_auth_token,
)
from backend.generics import find_duplicate_salts, lookup_generic
from backend.languages import SUPPORTED_LANGUAGES, interpret_multilingual_reply
from backend.notifier import (
    dispatch_agent_call_and_message,
    dispatch_caretaker_refill_alert,
    poll_telegram_replies,
)
from backend.ocr_extractor import extract_prescription_smart
from backend.pdf_report import build_patient_weekly_pdf

EXT_TO_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
}

DIRECT_STATUSES = {"taken", "skipped", "later", "unwell", "pending", "undo"}
FRONTEND_DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"

_speed_lock = threading.Lock()
_demo_speed_factor = 1.0
_speed_thread_started = False


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _infer_mime_type(filename: str, content_type: str | None) -> str:
    ct = (content_type or "").strip().lower()
    if ct and ct != "application/octet-stream":
        return ct
    ext = Path(filename or "").suffix.lower()
    return EXT_TO_MIME.get(ext, "image/jpeg")


def _maybe_notify_caregiver_telegram(chat_id: str, message: str) -> bool:
    """Best-effort Telegram caregiver alert when credentials exist; never raises."""
    try:
        token = get_telegram_token()
        target_chat = (chat_id or get_telegram_chat_id()).strip()
        if token and target_chat:
            send_telegram_message(target_chat, message, token=token)
            return True
    except Exception:
        pass
    return False


def _escalation_loop() -> None:
    while True:
        with _speed_lock:
            factor = _demo_speed_factor
        if factor <= 1:
            time.sleep(1.0)
            continue
        interval = 3.0 if factor >= 60 else 6.0
        try:
            with closing(get_connection()) as conn:
                advance_escalation_once(conn)
        except Exception:
            pass
        time.sleep(interval)


def _ensure_escalation_thread() -> None:
    global _speed_thread_started
    with _speed_lock:
        if not _speed_thread_started:
            t = threading.Thread(target=_escalation_loop, daemon=True, name="careloop-escalation")
            t.start()
            _speed_thread_started = True


# --- Health & Languages ---

async def health(request: Request) -> JSONResponse:
    ai_mode = "live" if get_llm_api_key() else "mock"
    chatbot_mode = "live" if get_chatbot_api_key() else "mock"
    return JSONResponse(
        {
            "status": "ok",
            "ai_mode": ai_mode,
            "chatbot_mode": chatbot_mode,
            "service": "careloop-backend",
            "languages": len(SUPPORTED_LANGUAGES),
        }
    )


async def get_languages(request: Request) -> JSONResponse:
    return JSONResponse({"languages": SUPPORTED_LANGUAGES})


# --- Auth Endpoints ---

async def auth_register(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)
    name = str(payload.get("name") or "").strip()
    email = str(payload.get("email") or "").strip()
    password = str(payload.get("password") or "")
    if not email or len(password) < 4:
        return JSONResponse({"detail": "Valid email and password (4+ chars) required"}, status_code=400)
    with closing(get_connection()) as conn:
        try:
            result = register_user(conn, name or "Caregiver", email, password)
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=409)
    return JSONResponse(result)


async def auth_login(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)
    email = str(payload.get("email") or "").strip()
    password = str(payload.get("password") or "")
    with closing(get_connection()) as conn:
        result = authenticate_user(conn, email, password)
    if result is None:
        return JSONResponse({"detail": "Invalid email or password"}, status_code=401)
    return JSONResponse(result)


async def auth_demo(request: Request) -> JSONResponse:
    with closing(get_connection()) as conn:
        result = ensure_demo_user(conn)
    return JSONResponse(result)


async def auth_me(request: Request) -> JSONResponse:
    auth_hdr = request.headers.get("authorization", "")
    token = auth_hdr.replace("Bearer ", "").strip() if auth_hdr.lower().startswith("bearer ") else ""
    user = verify_auth_token(token)
    if not user:
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    return JSONResponse({"user": user})


# --- Patients & Prescriptions ---

async def get_patients(request: Request) -> JSONResponse:
    with closing(get_connection()) as conn:
        return JSONResponse(list_patients(conn))


async def create_patient(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)

    name = str(payload.get("name") or "").strip()
    if not name:
        return JSONResponse({"detail": "Patient name is required"}, status_code=400)

    with closing(get_connection()) as conn:
        patient_id = create_patient_record(conn, payload)
    return JSONResponse({"patient_id": patient_id})


async def update_patient(request: Request) -> JSONResponse:
    patient_id = int(request.path_params["patient_id"])
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)

    with closing(get_connection()) as conn:
        updated = update_patient_record(conn, patient_id, payload)
        if updated is None:
            return JSONResponse({"detail": f"Patient #{patient_id} not found"}, status_code=404)
    return JSONResponse({"ok": True, "patient": updated})


async def delete_patient(request: Request) -> JSONResponse:
    patient_id = int(request.path_params["patient_id"])
    with closing(get_connection()) as conn:
        deleted = delete_patient_record(conn, patient_id)
        if not deleted:
            return JSONResponse({"detail": f"Patient #{patient_id} not found"}, status_code=404)
    return JSONResponse({"ok": True})


async def upload_prescription(request: Request) -> JSONResponse:
    try:
        form = await request.form()
    except Exception:
        return JSONResponse({"detail": "Expected multipart/form-data"}, status_code=400)

    uploaded = form.get("file")
    if uploaded is None or not hasattr(uploaded, "read"):
        return JSONResponse({"detail": "Missing prescription file"}, status_code=400)

    try:
        file_bytes = await uploaded.read()
    finally:
        await uploaded.close()
    if not file_bytes:
        return JSONResponse({"detail": "Uploaded file is empty"}, status_code=400)

    filename = getattr(uploaded, "filename", "") or ""
    mime_type = _infer_mime_type(filename, getattr(uploaded, "content_type", None))
    medicines, source, ocr_text = extract_prescription_smart(file_bytes, mime_type)

    raw_pid = form.get("patient_id")
    if raw_pid is not None and str(raw_pid).strip().isdigit():
        pid = int(str(raw_pid).strip())
        with closing(get_connection()) as conn:
            conn.execute(
                "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
                (
                    pid,
                    _now_iso(),
                    "PRESCRIPTION_EXTRACTED",
                    f"Extracted {len(medicines)} medicine(s) via {source} from {filename or mime_type}.",
                ),
            )
            conn.commit()

    return JSONResponse(
        {
            "medicines": medicines,
            "extraction_source": source,
            "ocr_text": ocr_text,
        }
    )


async def check_duplicate_salts(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)

    names = [str(n or "").strip() for n in (payload.get("names") or []) if str(n or "").strip()]
    raw_pid = payload.get("patient_id")
    existing_names: list[str] = []
    if raw_pid is not None and str(raw_pid).strip().isdigit():
        with closing(get_connection()) as conn:
            rows = conn.execute(
                "SELECT name FROM medicines WHERE patient_id = ?",
                (int(str(raw_pid).strip()),),
            ).fetchall()
            existing_names = [r["name"] for r in rows]

    duplicates = find_duplicate_salts(names, existing_names)
    return JSONResponse({"duplicates": duplicates})


async def confirm_prescription(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)

    raw_pid = payload.get("patient_id")
    medicines = payload.get("medicines")
    if raw_pid is None or not isinstance(medicines, list) or len(medicines) == 0:
        return JSONResponse(
            {"detail": "patient_id and non-empty medicines list are required"},
            status_code=400,
        )

    pid = int(raw_pid)
    with closing(get_connection()) as conn:
        created_doses, urgent_msgs = confirm_prescription_records(conn, pid, medicines)
        patient_row = conn.execute(
            "SELECT id, name, caregiver_name, caregiver_phone, caregiver_telegram_chat_id FROM patients WHERE id = ?",
            (pid,),
        ).fetchone()
        meds = list_medicines(conn, pid)
        patient_dict = dict(patient_row) if patient_row else {"id": pid, "name": f"Patient #{pid}", "caregiver_name": "Caregiver"}
        for msg in urgent_msgs:
            matched_med = next((m for m in meds if m["name"].lower() in msg.lower()), {"name": "Medicine", "strength": "", "patient_id": pid})
            dispatch_caretaker_refill_alert(patient_dict, matched_med, msg, conn=conn)
        conn.commit()

    return JSONResponse({"created_doses": created_doses})


async def get_medicines(request: Request) -> JSONResponse:
    raw_pid = request.query_params.get("patient_id", "").strip()
    if not raw_pid.isdigit():
        return JSONResponse({"detail": "Valid patient_id query parameter is required"}, status_code=400)
    with closing(get_connection()) as conn:
        return JSONResponse(list_medicines(conn, int(raw_pid)))


async def order_medicine(request: Request) -> JSONResponse:
    medicine_id = int(request.path_params["medicine_id"])
    with closing(get_connection()) as conn:
        updated = mark_medicine_ordered(conn, medicine_id)
        if updated is None:
            return JSONResponse({"detail": f"Medicine #{medicine_id} not found"}, status_code=404)
    return JSONResponse({"ok": True, "medicine": updated})


async def restock_medicine(request: Request) -> JSONResponse:
    medicine_id = int(request.path_params["medicine_id"])
    add_qty = 30
    try:
        payload = await request.json()
        if isinstance(payload, dict) and payload.get("add_quantity"):
            add_qty = int(payload["add_quantity"])
    except Exception:
        pass

    with closing(get_connection()) as conn:
        updated = restock_medicine_record(conn, medicine_id, add_qty)
        if updated is None:
            return JSONResponse({"detail": f"Medicine #{medicine_id} not found"}, status_code=404)
    return JSONResponse({"ok": True, "medicine": updated})


async def remove_medicine(request: Request) -> JSONResponse:
    medicine_id = int(request.path_params["medicine_id"])
    with closing(get_connection()) as conn:
        deleted = delete_medicine_record(conn, medicine_id)
        if not deleted:
            return JSONResponse({"detail": f"Medicine #{medicine_id} not found"}, status_code=404)
    return JSONResponse({"ok": True})


async def notify_caretaker_medicine_refill(request: Request) -> JSONResponse:
    medicine_id = int(request.path_params["medicine_id"])
    with closing(get_connection()) as conn:
        med = conn.execute("SELECT * FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
        if med is None:
            return JSONResponse({"detail": f"Medicine #{medicine_id} not found"}, status_code=404)
        patient = conn.execute("SELECT * FROM patients WHERE id = ?", (med["patient_id"],)).fetchone()
        patient_dict = dict(patient) if patient else {"name": f"Patient #{med['patient_id']}", "caregiver_name": "Caregiver"}
        med_dict = dict(med)
        display_name = f"{med_dict['name']} {med_dict['strength']}".strip()
        msg = (
            f"REFILL ALERT ({med_dict['days_left']}d left): {display_name} has "
            f"{med_dict['quantity_total']}/{med_dict['storage_capacity']} units left "
            f"(runs out {med_dict['refill_date'] or 'soon'}). Please order refill."
        )
        now = _now_iso()
        conn.execute(
            "DELETE FROM alerts WHERE patient_id = ? AND type = 'refill' AND message LIKE ?",
            (med_dict["patient_id"], f"%{med_dict['name']}%"),
        )
        conn.execute(
            "INSERT INTO alerts (patient_id, type, message, created_at) VALUES (?, 'refill', ?, ?)",
            (med_dict["patient_id"], msg, now),
        )
        result = dispatch_caretaker_refill_alert(patient_dict, med_dict, msg, conn=conn)
        conn.execute(
            "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
            (
                med_dict["patient_id"],
                now,
                "REFILL_CARETAKER_ALERT",
                f"Sent refill alert for {display_name} to caretaker {result['caregiver_name']} via {', '.join(result['delivered_via'])}.",
            ),
        )
        conn.commit()
    return JSONResponse(result)


async def notify_caretaker_all_refills(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    raw_pid = payload.get("patient_id") or request.query_params.get("patient_id", "1")
    if not str(raw_pid).strip().isdigit():
        return JSONResponse({"detail": "Valid patient_id is required"}, status_code=400)
    pid = int(str(raw_pid).strip())

    with closing(get_connection()) as conn:
        patient = conn.execute("SELECT * FROM patients WHERE id = ?", (pid,)).fetchone()
        patient_dict = dict(patient) if patient else {"name": f"Patient #{pid}", "caregiver_name": "Caregiver"}
        meds = [m for m in list_medicines(conn, pid) if int(m["days_left"]) <= 7]
        if not meds:
            meds = list_medicines(conn, pid)[:1]
        sent = []
        now = _now_iso()
        for m in meds:
            display_name = f"{m['name']} {m['strength']}".strip()
            msg = (
                f"REFILL ALERT ({m['days_left']}d left): {display_name} has "
                f"{m['quantity_total']}/{m['storage_capacity']} units left "
                f"(runs out {m['refill_date'] or 'soon'}). Please order refill."
            )
            res = dispatch_caretaker_refill_alert(patient_dict, m, msg, conn=conn)
            conn.execute(
                "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
                (
                    pid,
                    now,
                    "REFILL_CARETAKER_ALERT",
                    f"Sent refill alert for {display_name} to caretaker {res['caregiver_name']} via {', '.join(res['delivered_via'])}.",
                ),
            )
            sent.append(res)
        conn.commit()
    return JSONResponse({"ok": True, "count": len(sent), "alerts": sent})


# --- Doses, Agent Calls & Responses ---

async def get_today_doses(request: Request) -> JSONResponse:
    raw_pid = request.query_params.get("patient_id", "").strip()
    if not raw_pid.isdigit():
        return JSONResponse({"detail": "Valid patient_id query parameter is required"}, status_code=400)

    patient_id = int(raw_pid)
    today_iso = date.today().isoformat()
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT id, medicine_id, medicine_name, dose_per_intake,
                   food_timing, pill_note, rx_required, last_reply, scheduled_at, status
            FROM doses
            WHERE patient_id = ? AND scheduled_at LIKE ?
            ORDER BY scheduled_at ASC, id ASC
            """,
            (patient_id, f"{today_iso}%"),
        ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["rx_required"] = bool(item["rx_required"])
        result.append(item)
    return JSONResponse(result)


async def get_dose_history(request: Request) -> JSONResponse:
    raw_pid = request.query_params.get("patient_id", "").strip()
    if not raw_pid.isdigit():
        return JSONResponse({"detail": "Valid patient_id query parameter is required"}, status_code=400)

    patient_id = int(raw_pid)
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT id, medicine_id, medicine_name, dose_per_intake,
                   food_timing, pill_note, rx_required, last_reply, scheduled_at, status
            FROM doses
            WHERE patient_id = ?
            ORDER BY scheduled_at DESC, id DESC
            """,
            (patient_id,),
        ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["rx_required"] = bool(item["rx_required"])
        result.append(item)
    return JSONResponse(result)


async def call_patient_for_dose(request: Request) -> JSONResponse:
    dose_id = int(request.path_params["dose_id"])
    with closing(get_connection()) as conn:
        info = record_agent_call(conn, dose_id)
        if info is None:
            return JSONResponse({"detail": f"Dose #{dose_id} not found"}, status_code=404)
        patient, dose = info
        result = dispatch_agent_call_and_message(patient, dose, conn=conn)
    return JSONResponse(result)


async def poll_telegram_replies_endpoint(request: Request) -> JSONResponse:
    raw_pid = request.query_params.get("patient_id", "").strip()
    if not raw_pid:
        try:
            body = await request.json()
            raw_pid = str(body.get("patient_id") or "").strip()
        except Exception:
            raw_pid = ""
    pid = int(raw_pid) if raw_pid.isdigit() else None
    with closing(get_connection()) as conn:
        try:
            applied = poll_telegram_replies(conn, patient_id=pid)
        except Exception as exc:
            return JSONResponse({"ok": False, "detail": str(exc), "applied": []}, status_code=400)
    return JSONResponse({"ok": True, "applied": applied})


async def respond_to_dose(request: Request) -> JSONResponse:
    dose_id = int(request.path_params["dose_id"])
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)

    raw_status = str(payload.get("status") or "").strip().lower()
    raw_text = str(payload.get("raw_text") or "").strip()
    is_auto = raw_status not in DIRECT_STATUSES

    urgent_order_msg: str | None = None
    cg_chat = ""

    with closing(get_connection()) as conn:
        row = conn.execute(
            """
            SELECT d.id, d.patient_id, d.medicine_id, d.medicine_name, d.status,
                   p.language, p.name AS patient_name, p.caregiver_telegram_chat_id
            FROM doses d
            LEFT JOIN patients p ON p.id = d.patient_id
            WHERE d.id = ?
            """,
            (dose_id,),
        ).fetchone()
        if row is None:
            return JSONResponse({"detail": f"Dose #{dose_id} not found"}, status_code=404)

        language = (row["language"] or "en").strip()
        cg_chat = row["caregiver_telegram_chat_id"] or ""
        if not is_auto:
            interpreted = raw_status
        else:
            text_to_parse = raw_text or raw_status
            interpreted = interpret_multilingual_reply(text_to_parse, language)

        if interpreted in {"pending", "undo"}:
            next_status = "pending"
            event_type = "DOSE_UNDO"
        elif interpreted == "later":
            next_status = "pending"
            event_type = "DOSE_LATER"
        elif interpreted == "unwell":
            next_status = "skipped"
            event_type = "PATIENT_UNWELL"
        elif interpreted == "taken":
            next_status = "taken"
            event_type = "DOSE_TAKEN"
        elif interpreted == "skipped":
            next_status = "skipped"
            event_type = "DOSE_SKIPPED"
        else:
            next_status = row["status"]
            event_type = "DOSE_UNCLEAR"

        now = _now_iso()
        reply_note = (
            ""
            if interpreted in {"pending", "undo"}
            else (
                f"{raw_text} ({interpreted})"
                if raw_text
                else f"Logged: {interpreted}"
            )
        )
        conn.execute(
            "UPDATE doses SET status = ?, escalation_stage = 0, last_reply = ? WHERE id = ?",
            (next_status, reply_note, dose_id),
        )

        if interpreted == "taken" and row["status"] != "taken":
            urgent_order_msg = decrement_medicine_stock_on_taken(conn, row["medicine_id"])
        elif interpreted in {"pending", "undo"} and row["status"] == "taken":
            increment_medicine_stock_on_undo(conn, row["medicine_id"])

        patient_id = int(row["patient_id"])
        med_name = row["medicine_name"]
        suffix = f" — {raw_text}" if raw_text else "."
        conn.execute(
            "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
            (
                patient_id,
                now,
                event_type,
                f"Dose #{dose_id} ({med_name}) updated to {interpreted}{suffix}",
            ),
        )

        if interpreted == "unwell":
            alert_msg = (
                f"Patient reported feeling unwell for {med_name}"
                f"{f' ({raw_text})' if raw_text else ''}. Please call patient."
            )
            conn.execute(
                "INSERT INTO alerts (patient_id, type, message, created_at) VALUES (?, ?, ?, ?)",
                (patient_id, "missed_dose", alert_msg, now),
            )
            _maybe_notify_caregiver_telegram(
                cg_chat,
                f"Nivaaran Alert ({row['patient_name'] or 'Patient'}): {alert_msg}",
            )

        conn.commit()

    if urgent_order_msg:
        with closing(get_connection()) as conn:
            p_row = conn.execute(
                "SELECT id, name, caregiver_name, caregiver_phone, caregiver_telegram_chat_id FROM patients WHERE id = ?",
                (patient_id,),
            ).fetchone()
            p_dict = dict(p_row) if p_row else {"id": patient_id, "name": f"Patient #{patient_id}", "caregiver_name": "Caregiver"}
            res = dispatch_caretaker_refill_alert(p_dict, {"name": med_name, "strength": "", "patient_id": patient_id}, urgent_order_msg, conn=conn)
            conn.execute(
                "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
                (
                    patient_id,
                    _now_iso(),
                    "REFILL_CARETAKER_ALERT",
                    f"Auto-sent 2-3 day refill alert to caretaker {res['caregiver_name']} via {', '.join(res['delivered_via'])}.",
                ),
            )
            conn.commit()

    if is_auto:
        return JSONResponse({"ok": True, "interpreted": interpreted})
    return JSONResponse({"ok": True})


# --- SOS, Reports, Settings, Chat, Alerts ---

async def get_sos(request: Request) -> JSONResponse:
    raw_pid = request.query_params.get("patient_id", "").strip()
    if not raw_pid.isdigit():
        return JSONResponse({"detail": "Valid patient_id query parameter is required"}, status_code=400)
    with closing(get_connection()) as conn:
        return JSONResponse(list_sos_events(conn, int(raw_pid)))


async def trigger_sos(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)
    raw_pid = payload.get("patient_id") or 1
    if not str(raw_pid).strip().isdigit():
        return JSONResponse({"detail": "Valid patient_id is required"}, status_code=400)
    note = str(payload.get("note") or "").strip()

    with closing(get_connection()) as conn:
        result = create_sos_record(conn, int(str(raw_pid).strip()), note)
    _maybe_notify_caregiver_telegram(
        result.get("caregiver_telegram_chat_id") or "",
        result["message"],
    )
    return JSONResponse(result)


async def resolve_sos(request: Request) -> JSONResponse:
    sos_id = int(request.path_params["sos_id"])
    with closing(get_connection()) as conn:
        ok = resolve_sos_record(conn, sos_id)
        if not ok:
            return JSONResponse({"detail": f"SOS #{sos_id} not found"}, status_code=404)
    return JSONResponse({"ok": True})


async def download_weekly_report(request: Request) -> Response:
    raw_pid = request.query_params.get("patient_id", "").strip()
    if not raw_pid.isdigit():
        return JSONResponse({"detail": "Valid patient_id query parameter is required"}, status_code=400)
    pid = int(raw_pid)
    with closing(get_connection()) as conn:
        pdf_bytes = build_patient_weekly_pdf(conn, pid)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="careloop-report-patient-{pid}.pdf"'
        },
    )


async def get_llm_settings(request: Request) -> JSONResponse:
    key = get_llm_api_key()
    provider = "openai" if key.startswith("sk-") else ("gemini" if key else "none")
    return JSONResponse(
        {
            "configured": bool(key),
            "provider": provider,
            "key_hint": mask_token(key) if key else "",
        }
    )


async def save_llm_settings(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)
    api_key = str(payload.get("api_key") or "").strip()
    if not api_key:
        return JSONResponse({"detail": "LLM API key is required"}, status_code=400)

    os.environ["LLM_API_KEY"] = api_key
    env_path = Path(__file__).resolve().parent.parent / ".env"
    existing_lines = []
    if env_path.is_file():
        existing_lines = [
            ln
            for ln in env_path.read_text(encoding="utf-8").splitlines()
            if not ln.strip().startswith("LLM_API_KEY=")
        ]
    existing_lines.append(f"LLM_API_KEY={api_key}")
    env_path.write_text("\n".join(existing_lines) + "\n", encoding="utf-8")

    provider = "openai" if api_key.startswith("sk-") else "gemini"
    return JSONResponse(
        {
            "ok": True,
            "configured": True,
            "provider": provider,
            "key_hint": mask_token(api_key),
        }
    )


async def get_telegram_settings(request: Request) -> JSONResponse:
    token = get_telegram_token()
    chat_id = get_telegram_chat_id()
    return JSONResponse(
        {
            "has_token": bool(token),
            "token_hint": mask_token(token),
            "chat_id": chat_id,
        }
    )


async def update_telegram_settings(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)
    token = payload.get("token")
    chat_id = payload.get("chat_id")
    saved = save_telegram_settings(
        token=str(token) if token is not None else None,
        chat_id=str(chat_id) if chat_id is not None else None,
    )
    return JSONResponse(
        {
            "ok": True,
            "has_token": bool(saved["token"]),
            "token_hint": mask_token(saved["token"]),
            "chat_id": saved["chat_id"],
        }
    )


async def detect_telegram_chat(request: Request) -> JSONResponse:
    token = ""
    try:
        payload = await request.json()
        token = str(payload.get("token") or "").strip()
    except Exception:
        pass
    try:
        detected = detect_latest_chat_id(token=token or None)
    except Exception as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    if not detected:
        return JSONResponse(
            {"detail": "No recent messages found. Send /start to your bot in Telegram first."},
            status_code=404,
        )
    save_telegram_settings(token=token or None, chat_id=detected["chat_id"])
    return JSONResponse({"ok": True, **detected})


async def send_telegram_test(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    chat_id = str(payload.get("chat_id") or get_telegram_chat_id()).strip()
    token = str(payload.get("token") or get_telegram_token()).strip()
    message = str(
        payload.get("message")
        or "Nivaaran test alert: Telegram phone & caregiver notifications are connected! (Not a substitute for a doctor.)"
    )
    try:
        send_telegram_message(chat_id, message, token=token)
    except Exception as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    return JSONResponse({"ok": True})


async def chat_buddy(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)
    message = str(payload.get("message") or "").strip()
    if not message:
        return JSONResponse({"detail": "Message is required"}, status_code=400)
    raw_pid = payload.get("patient_id")
    pid = int(str(raw_pid)) if raw_pid and str(raw_pid).isdigit() else None
    history = payload.get("history") if isinstance(payload.get("history"), list) else []

    with closing(get_connection()) as conn:
        result = generate_funny_reply(conn, message, patient_id=pid, history=history)
    return JSONResponse(result)


async def get_mobile_alerts(request: Request) -> JSONResponse:
    raw_pid = request.query_params.get("patient_id", "").strip()
    if not raw_pid.isdigit():
        return JSONResponse({"detail": "Valid patient_id query parameter is required"}, status_code=400)
    with closing(get_connection()) as conn:
        alerts = list_mobile_alerts(conn, int(raw_pid))
    return JSONResponse({"provider": active_sms_provider(), "alerts": alerts})


async def send_test_mobile_alert(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    raw_pid = payload.get("patient_id") or 1
    role = str(payload.get("recipient_role") or "patient").strip() or "patient"
    if not str(raw_pid).strip().isdigit():
        return JSONResponse({"detail": "Valid patient_id is required"}, status_code=400)
    pid = int(str(raw_pid).strip())

    with closing(get_connection()) as conn:
        patient = conn.execute("SELECT * FROM patients WHERE id = ?", (pid,)).fetchone()
        if patient is None:
            return JSONResponse({"detail": f"Patient #{pid} not found"}, status_code=404)
        target_phone = str(
            payload.get("phone_number")
            or (patient["caregiver_phone"] if role == "caregiver" else patient["phone"])
            or ""
        ).strip()
        if not target_phone:
            return JSONResponse(
                {"detail": f"No {role} mobile phone number saved for {patient['name']}."},
                status_code=400,
            )
        msg = str(
            payload.get("message")
            or f"Nivaaran Alert for {patient['name']}: Time to take your medicine! Not a substitute for a doctor."
        )
        sms_res = send_mobile_sms(target_phone, msg)
        alert_row = record_mobile_alert(
            conn,
            pid,
            role,
            target_phone,
            "test",
            msg,
            sms_res.get("provider", "simulated"),
            sms_res.get("status", "simulated"),
            sms_res.get("detail", ""),
        )
        conn.commit()
    return JSONResponse({"ok": True, "alert": alert_row})


async def get_alerts(request: Request) -> JSONResponse:
    raw_pid = request.query_params.get("patient_id", "").strip()
    if not raw_pid.isdigit():
        return JSONResponse({"detail": "Valid patient_id query parameter is required"}, status_code=400)

    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT type, message, created_at
            FROM alerts
            WHERE patient_id = ?
            ORDER BY id DESC
            """,
            (int(raw_pid),),
        ).fetchall()
    return JSONResponse([dict(r) for r in rows])


async def get_events(request: Request) -> JSONResponse:
    raw_pid = request.query_params.get("patient_id", "").strip()
    if not raw_pid.isdigit():
        return JSONResponse({"detail": "Valid patient_id query parameter is required"}, status_code=400)

    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT timestamp, type, details
            FROM events
            WHERE patient_id = ?
            ORDER BY id DESC
            """,
            (int(raw_pid),),
        ).fetchall()
    return JSONResponse([dict(r) for r in rows])


async def find_generic(request: Request) -> JSONResponse:
    brand = request.query_params.get("brand", "")
    return JSONResponse(lookup_generic(brand))


async def seed_demo(request: Request) -> JSONResponse:
    with closing(get_connection()) as conn:
        patient_id = seed_demo_data(conn)
    return JSONResponse({"patient_id": patient_id})


async def set_demo_speed(request: Request) -> JSONResponse:
    global _demo_speed_factor
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)

    factor = float(payload.get("factor") or 1)
    with _speed_lock:
        _demo_speed_factor = factor
    if factor > 1:
        _ensure_escalation_thread()
    return JSONResponse({"ok": True})


async def serve_spa(request: Request) -> Response:
    """Serve built frontend/dist files or index.html for unified single-origin hosting."""
    index_file = FRONTEND_DIST_DIR / "index.html"
    if not index_file.is_file():
        return JSONResponse(
            {"detail": "Frontend build not found; run Vite dev server on :5173 or npm --prefix frontend run build"},
            status_code=404,
        )

    rel = request.path_params.get("path", "").lstrip("/")
    if rel:
        candidate = (FRONTEND_DIST_DIR / rel).resolve()
        if str(candidate).startswith(str(FRONTEND_DIST_DIR.resolve())) and candidate.is_file():
            return FileResponse(candidate)
    return FileResponse(index_file)


routes = [
    Route("/health", health, methods=["GET"]),
    Route("/languages", get_languages, methods=["GET"]),
    Route("/auth/register", auth_register, methods=["POST"]),
    Route("/auth/login", auth_login, methods=["POST"]),
    Route("/auth/demo", auth_demo, methods=["POST"]),
    Route("/auth/me", auth_me, methods=["GET"]),
    Route("/patients", get_patients, methods=["GET"]),
    Route("/patients", create_patient, methods=["POST"]),
    Route("/patients/{patient_id:int}", update_patient, methods=["PUT"]),
    Route("/patients/{patient_id:int}", delete_patient, methods=["DELETE"]),
    Route("/mobile-alerts", get_mobile_alerts, methods=["GET"]),
    Route("/mobile-alerts/test", send_test_mobile_alert, methods=["POST"]),
    Route("/prescriptions/upload", upload_prescription, methods=["POST"]),
    Route("/prescriptions/check-duplicates", check_duplicate_salts, methods=["POST"]),
    Route("/prescriptions/confirm", confirm_prescription, methods=["POST"]),
    Route("/medicines", get_medicines, methods=["GET"]),
    Route("/medicines/{medicine_id:int}/order", order_medicine, methods=["POST"]),
    Route("/medicines/{medicine_id:int}/restock", restock_medicine, methods=["POST"]),
    Route("/medicines/{medicine_id:int}/notify-caretaker", notify_caretaker_medicine_refill, methods=["POST"]),
    Route("/medicines/{medicine_id:int}", remove_medicine, methods=["DELETE"]),
    Route("/refills/notify-caretaker", notify_caretaker_all_refills, methods=["POST"]),
    Route("/doses/today", get_today_doses, methods=["GET"]),
    Route("/doses/history", get_dose_history, methods=["GET"]),
    Route("/doses/{dose_id:int}/call-patient", call_patient_for_dose, methods=["POST"]),
    Route("/doses/{dose_id:int}/respond", respond_to_dose, methods=["POST"]),
    Route("/telegram/poll-replies", poll_telegram_replies_endpoint, methods=["POST"]),
    Route("/sos", get_sos, methods=["GET"]),
    Route("/sos", trigger_sos, methods=["POST"]),
    Route("/sos/{sos_id:int}/resolve", resolve_sos, methods=["POST"]),
    Route("/report", download_weekly_report, methods=["GET"]),
    Route("/chat", chat_buddy, methods=["POST"]),
    Route("/settings/llm", get_llm_settings, methods=["GET"]),
    Route("/settings/llm", save_llm_settings, methods=["POST"]),
    Route("/settings/telegram", get_telegram_settings, methods=["GET"]),
    Route("/settings/telegram", update_telegram_settings, methods=["POST"]),
    Route("/settings/telegram/detect", detect_telegram_chat, methods=["POST"]),
    Route("/settings/telegram/test", send_telegram_test, methods=["POST"]),
    Route("/alerts", get_alerts, methods=["GET"]),
    Route("/events", get_events, methods=["GET"]),
    Route("/generic", find_generic, methods=["GET"]),
    Route("/demo/seed", seed_demo, methods=["POST"]),
    Route("/demo/speed", set_demo_speed, methods=["POST"]),
    Route("/", serve_spa, methods=["GET"]),
    Route("/{path:path}", serve_spa, methods=["GET"]),
]

app = Starlette(routes=routes)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def main() -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="Nivaaran combined AI + Backend + Web server")
    parser.add_argument("--host", default=os.getenv("BACKEND_HOST", "0.0.0.0"))
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("PORT") or os.getenv("BACKEND_PORT") or "8000"),
    )
    args = parser.parse_args()

    mode = "LIVE LLM" if get_llm_api_key() else "MOCK FALLBACK"
    print(f"Nivaaran Unified Server running at http://localhost:{args.port} [{mode}]")
    print("Disclaimer: Not a substitute for a doctor.")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
