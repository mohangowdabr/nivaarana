"""SQLite persistence, auth, storage capacity alerts, and CareLoop AI helpers.

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from ai.refill import compute_refill_details, is_schedule_h_medicine

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "careloop.db"
TOKEN_SECRET = os.getenv("CARELOOP_AUTH_SECRET", "careloop-local-dev-secret-2026")


def get_db_path() -> Path:
    custom = os.getenv("CARELOOP_DB_PATH", "").strip()
    return Path(custom) if custom else DEFAULT_DB_PATH


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _minutes_ago_iso(minutes: int) -> str:
    dt = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


def get_connection() -> sqlite3.Connection:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    init_schema(conn)
    return conn


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = {
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }
    for col, definition in columns.items():
        if col not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {definition}")


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'caregiver',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'hi',
            telegram_chat_id TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            caregiver_name TEXT NOT NULL DEFAULT '',
            caregiver_telegram_chat_id TEXT NOT NULL DEFAULT '',
            caregiver_phone TEXT NOT NULL DEFAULT '',
            backup_caregiver_name TEXT NOT NULL DEFAULT '',
            backup_caregiver_phone TEXT NOT NULL DEFAULT '',
            breakfast_time TEXT NOT NULL DEFAULT '08:00',
            lunch_time TEXT NOT NULL DEFAULT '13:00',
            dinner_time TEXT NOT NULL DEFAULT '20:00',
            bedtime TEXT NOT NULL DEFAULT '22:00',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS medicines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            strength TEXT NOT NULL DEFAULT '',
            dose_per_intake TEXT NOT NULL DEFAULT '1 tablet',
            frequency_per_day INTEGER NOT NULL DEFAULT 1,
            times_json TEXT NOT NULL DEFAULT '["09:00"]',
            food_timing TEXT NOT NULL DEFAULT 'any',
            pill_note TEXT NOT NULL DEFAULT '',
            duration_days INTEGER NOT NULL DEFAULT 30,
            quantity_total INTEGER NOT NULL DEFAULT 30,
            storage_capacity INTEGER NOT NULL DEFAULT 30,
            order_status TEXT NOT NULL DEFAULT 'none',
            last_ordered_at TEXT NOT NULL DEFAULT '',
            refill_date TEXT NOT NULL DEFAULT '',
            days_left INTEGER NOT NULL DEFAULT 0,
            rx_required INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS doses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            medicine_id INTEGER,
            medicine_name TEXT NOT NULL,
            dose_per_intake TEXT NOT NULL DEFAULT '1 tablet',
            food_timing TEXT NOT NULL DEFAULT 'any',
            pill_note TEXT NOT NULL DEFAULT '',
            rx_required INTEGER NOT NULL DEFAULT 0,
            last_reply TEXT NOT NULL DEFAULT '',
            scheduled_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            escalation_stage INTEGER NOT NULL DEFAULT -1
        );

        CREATE TABLE IF NOT EXISTS mobile_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            recipient_role TEXT NOT NULL,
            phone_number TEXT NOT NULL,
            alert_type TEXT NOT NULL,
            message TEXT NOT NULL,
            provider TEXT NOT NULL,
            status TEXT NOT NULL,
            provider_detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            timestamp TEXT NOT NULL,
            type TEXT NOT NULL,
            details TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sos_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            caregiver_name TEXT NOT NULL DEFAULT '',
            caregiver_phone TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            resolved INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """
    )
    _ensure_columns(
        conn,
        "patients",
        {
            "backup_caregiver_name": "TEXT NOT NULL DEFAULT ''",
            "backup_caregiver_phone": "TEXT NOT NULL DEFAULT ''",
            "breakfast_time": "TEXT NOT NULL DEFAULT '08:00'",
            "lunch_time": "TEXT NOT NULL DEFAULT '13:00'",
            "dinner_time": "TEXT NOT NULL DEFAULT '20:00'",
            "bedtime": "TEXT NOT NULL DEFAULT '22:00'",
        },
    )
    _ensure_columns(
        conn,
        "medicines",
        {
            "pill_note": "TEXT NOT NULL DEFAULT ''",
            "storage_capacity": "INTEGER NOT NULL DEFAULT 30",
            "order_status": "TEXT NOT NULL DEFAULT 'none'",
            "last_ordered_at": "TEXT NOT NULL DEFAULT ''",
        },
    )
    _ensure_columns(
        conn,
        "doses",
        {
            "food_timing": "TEXT NOT NULL DEFAULT 'any'",
            "pill_note": "TEXT NOT NULL DEFAULT ''",
            "rx_required": "INTEGER NOT NULL DEFAULT 0",
            "last_reply": "TEXT NOT NULL DEFAULT ''",
        },
    )
    _ensure_columns(
        conn,
        "sos_events",
        {
            "resolved": "INTEGER NOT NULL DEFAULT 0",
        },
    )
    conn.commit()


# --- Caregiver Auth Helpers ---

def _hash_password(password: str, salt: str | None = None) -> str:
    use_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), use_salt.encode("utf-8"), 100_000).hex()
    return f"{use_salt}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    actual = _hash_password(password, salt).split("$", 1)[1]
    return hmac.compare_digest(actual, expected)


def create_auth_token(user: dict) -> str:
    payload = base64.urlsafe_b64encode(
        json.dumps({"id": user["id"], "email": user["email"], "name": user["name"]}).encode("utf-8")
    ).decode("ascii")
    sig = hmac.new(TOKEN_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_auth_token(token: str) -> dict | None:
    if not token or "." not in token:
        return None
    payload_b64, sig = token.split(".", 1)
    expected = hmac.new(TOKEN_SECRET.encode("utf-8"), payload_b64.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        return json.loads(base64.urlsafe_b64decode(payload_b64.encode("ascii")).decode("utf-8"))
    except Exception:
        return None


def register_user(conn: sqlite3.Connection, name: str, email: str, password: str) -> dict:
    clean_email = email.strip().lower()
    existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
    if existing is not None:
        raise ValueError("An account with this email already exists")
    now = _now_iso()
    cur = conn.execute(
        "INSERT INTO users (name, email, password_hash, role, created_at) VALUES (?, ?, ?, 'caregiver', ?)",
        (name.strip() or "Caregiver", clean_email, _hash_password(password), now),
    )
    conn.commit()
    user = {"id": int(cur.lastrowid), "name": name.strip() or "Caregiver", "email": clean_email, "role": "caregiver"}
    return {"token": create_auth_token(user), "user": user}


def authenticate_user(conn: sqlite3.Connection, email: str, password: str) -> dict | None:
    row = conn.execute(
        "SELECT id, name, email, password_hash, role FROM users WHERE email = ?",
        (email.strip().lower(),),
    ).fetchone()
    if row is None or not _verify_password(password, row["password_hash"]):
        return None
    user = {"id": int(row["id"]), "name": row["name"], "email": row["email"], "role": row["role"]}
    return {"token": create_auth_token(user), "user": user}


def ensure_demo_user(conn: sqlite3.Connection) -> dict:
    email = "caregiver@careloop.app"
    row = conn.execute("SELECT id, name, email, role FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        return register_user(conn, "Priya Sharma (Demo Caregiver)", email, "careloop123")
    user = {"id": int(row["id"]), "name": row["name"], "email": row["email"], "role": row["role"]}
    return {"token": create_auth_token(user), "user": user}


# --- Domain Helpers ---

def normalize_hhmm(raw: str, default: str = "09:00") -> str:
    match = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(raw or ""))
    if not match:
        return default
    hh, mm = int(match.group(1)), int(match.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return f"{hh:02d}:{mm:02d}"
    return default


def _build_refill_alert_message(
    display_name: str, days_left: int, quantity_total: int, storage_capacity: int, refill_date: str, rx_required: bool
) -> str:
    rx_note = " (Rx required)" if rx_required else ""
    if days_left <= 3:
        return (
            f"ORDER ALERT ({days_left}d left): {display_name} has {quantity_total}/{storage_capacity} units left "
            f"(runs out {refill_date}){rx_note}. Order refill now!"
        )
    return (
        f"{display_name} has {quantity_total}/{storage_capacity} units left "
        f"(projected to run out in {days_left} days on {refill_date}){rx_note}. Please arrange a refill."
    )


def create_patient_record(conn: sqlite3.Connection, payload: dict) -> int:
    caregiver = payload.get("caregiver") or {}
    routine = payload.get("meal_routine") or {}
    now = _now_iso()
    cur = conn.execute(
        """
        INSERT INTO patients (
            name, language, telegram_chat_id, phone,
            caregiver_name, caregiver_telegram_chat_id, caregiver_phone,
            backup_caregiver_name, backup_caregiver_phone,
            breakfast_time, lunch_time, dinner_time, bedtime, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(payload.get("name") or "").strip(),
            str(payload.get("language") or "hi").strip() or "hi",
            str(payload.get("telegram_chat_id") or "").strip(),
            str(payload.get("phone") or "").strip(),
            str(caregiver.get("name") or "").strip(),
            str(caregiver.get("telegram_chat_id") or "").strip(),
            str(caregiver.get("phone") or "").strip(),
            str(payload.get("backup_caregiver_name") or "").strip(),
            str(payload.get("backup_caregiver_phone") or "").strip(),
            normalize_hhmm(routine.get("breakfast_time") or payload.get("breakfast_time") or "08:00", "08:00"),
            normalize_hhmm(routine.get("lunch_time") or payload.get("lunch_time") or "13:00", "13:00"),
            normalize_hhmm(routine.get("dinner_time") or payload.get("dinner_time") or "20:00", "20:00"),
            normalize_hhmm(routine.get("bedtime") or payload.get("bedtime") or "22:00", "22:00"),
            now,
        ),
    )
    patient_id = int(cur.lastrowid)
    conn.execute(
        "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
        (
            patient_id,
            now,
            "PATIENT_CREATED",
            f"Caregiver {caregiver.get('name') or 'N/A'} registered {payload.get('name')} ({payload.get('phone') or 'keypad phone'}).",
        ),
    )
    conn.commit()
    return patient_id


def update_patient_record(conn: sqlite3.Connection, patient_id: int, payload: dict) -> dict | None:
    row = conn.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
    if row is None:
        return None
    caregiver = payload.get("caregiver") or {}
    routine = payload.get("meal_routine") or {}
    conn.execute(
        """
        UPDATE patients
        SET name = ?, language = ?, telegram_chat_id = ?, phone = ?,
            caregiver_name = ?, caregiver_telegram_chat_id = ?, caregiver_phone = ?,
            backup_caregiver_name = ?, backup_caregiver_phone = ?,
            breakfast_time = ?, lunch_time = ?, dinner_time = ?, bedtime = ?
        WHERE id = ?
        """,
        (
            str(payload.get("name") or row["name"]).strip(),
            str(payload.get("language") or row["language"]).strip(),
            str(payload.get("telegram_chat_id") if payload.get("telegram_chat_id") is not None else row["telegram_chat_id"]).strip(),
            str(payload.get("phone") if payload.get("phone") is not None else row["phone"]).strip(),
            str(caregiver.get("name") if caregiver.get("name") is not None else row["caregiver_name"]).strip(),
            str(caregiver.get("telegram_chat_id") if caregiver.get("telegram_chat_id") is not None else row["caregiver_telegram_chat_id"]).strip(),
            str(caregiver.get("phone") if caregiver.get("phone") is not None else row["caregiver_phone"]).strip(),
            str(payload.get("backup_caregiver_name") if payload.get("backup_caregiver_name") is not None else row["backup_caregiver_name"]).strip(),
            str(payload.get("backup_caregiver_phone") if payload.get("backup_caregiver_phone") is not None else row["backup_caregiver_phone"]).strip(),
            normalize_hhmm(routine.get("breakfast_time") or row["breakfast_time"], "08:00"),
            normalize_hhmm(routine.get("lunch_time") or row["lunch_time"], "13:00"),
            normalize_hhmm(routine.get("dinner_time") or row["dinner_time"], "20:00"),
            normalize_hhmm(routine.get("bedtime") or row["bedtime"], "22:00"),
            patient_id,
        ),
    )
    conn.execute(
        "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
        (patient_id, _now_iso(), "PATIENT_UPDATED", f"Updated patient profile for {payload.get('name') or row['name']}."),
    )
    conn.commit()
    return [p for p in list_patients(conn) if p["patient_id"] == patient_id][0]


def delete_patient_record(conn: sqlite3.Connection, patient_id: int) -> bool:
    row = conn.execute("SELECT id FROM patients WHERE id = ?", (patient_id,)).fetchone()
    if row is None:
        return False
    for table in ("doses", "medicines", "alerts", "events", "sos_events", "mobile_alerts"):
        conn.execute(f"DELETE FROM {table} WHERE patient_id = ?", (patient_id,))
    conn.execute("DELETE FROM patients WHERE id = ?", (patient_id,))
    conn.commit()
    return True


def record_mobile_alert(
    conn: sqlite3.Connection,
    patient_id: int,
    recipient_role: str,
    phone_number: str,
    alert_type: str,
    message: str,
    provider: str,
    status: str,
    provider_detail: str = "",
) -> dict:
    now = _now_iso()
    cur = conn.execute(
        """
        INSERT INTO mobile_alerts (
            patient_id, recipient_role, phone_number, alert_type, message, provider, status, provider_detail, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (patient_id, recipient_role, phone_number, alert_type, message, provider, status, provider_detail, now),
    )
    return {
        "id": int(cur.lastrowid),
        "patient_id": patient_id,
        "recipient_role": recipient_role,
        "phone_number": phone_number,
        "alert_type": alert_type,
        "message": message,
        "provider": provider,
        "status": status,
        "provider_detail": provider_detail,
        "created_at": now,
    }


def list_mobile_alerts(conn: sqlite3.Connection, patient_id: int) -> list[dict]:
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
    return [dict(r) for r in rows]


def increment_medicine_stock_on_undo(conn: sqlite3.Connection, medicine_id: int | None) -> None:
    if not medicine_id:
        return
    row = conn.execute("SELECT * FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
    if row is None:
        return
    new_qty = int(row["quantity_total"]) + 1
    today_iso = date.today().isoformat()
    refill = compute_refill_details(
        {
            "name": row["name"],
            "frequency_per_day": row["frequency_per_day"],
            "duration_days": row["duration_days"],
            "quantity_total": new_qty,
        },
        start_date=today_iso,
    )
    conn.execute(
        "UPDATE medicines SET quantity_total = ?, refill_date = ?, days_left = ? WHERE id = ?",
        (new_qty, refill["refill_date"], refill["days_left"], medicine_id),
    )


def list_patients(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id AS patient_id, name, language, telegram_chat_id, phone,
               caregiver_name, caregiver_telegram_chat_id, caregiver_phone,
               backup_caregiver_name, backup_caregiver_phone,
               breakfast_time, lunch_time, dinner_time, bedtime, created_at
        FROM patients
        ORDER BY id ASC
        """
    ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["keypad_only"] = not bool(item.get("telegram_chat_id"))
        result.append(item)
    return result


def list_medicines(conn: sqlite3.Connection, patient_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, patient_id, name, strength, dose_per_intake, frequency_per_day,
               times_json, food_timing, pill_note, duration_days, quantity_total,
               storage_capacity, order_status, last_ordered_at,
               refill_date, days_left, rx_required, created_at
        FROM medicines
        WHERE patient_id = ?
        ORDER BY id ASC
        """,
        (patient_id,),
    ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        try:
            item["times"] = json.loads(item.pop("times_json") or "[]")
        except Exception:
            item["times"] = []
        item["rx_required"] = bool(item["rx_required"])
        cap = max(1, int(item.get("storage_capacity") or item.get("quantity_total") or 30))
        item["storage_capacity"] = cap
        item["capacity_pct"] = min(100, round((int(item["quantity_total"]) / cap) * 100))
        result.append(item)
    return result


def confirm_prescription_records(
    conn: sqlite3.Connection, patient_id: int, medicines: list[dict]
) -> tuple[int, list[str]]:
    today_iso = date.today().isoformat()
    now = _now_iso()
    created_doses = 0
    urgent_order_messages: list[str] = []

    for med in medicines:
        name = str(med.get("name") or "").strip()
        if not name:
            continue
        strength = str(med.get("strength") or "").strip()
        dose_per_intake = str(med.get("dose_per_intake") or "1 tablet").strip() or "1 tablet"
        raw_times = med.get("times")
        times = (
            [normalize_hhmm(t) for t in raw_times]
            if isinstance(raw_times, list) and len(raw_times) > 0
            else ["09:00"]
        )
        freq = int(med.get("frequency_per_day") or len(times) or 1)
        food_timing = str(med.get("food_timing") or "any").strip() or "any"
        pill_note = str(med.get("pill_note") or "").strip()
        duration_days = int(med.get("duration_days") or 30)
        quantity_total = int(med.get("quantity_total") or (freq * duration_days))
        storage_capacity = max(quantity_total, int(med.get("storage_capacity") or 30))

        refill = compute_refill_details(
            {
                "name": name,
                "frequency_per_day": freq,
                "times": times,
                "duration_days": duration_days,
                "quantity_total": quantity_total,
            },
            start_date=today_iso,
        )
        rx_required = 1 if (refill["rx_required"] or is_schedule_h_medicine(name)) else 0

        cur = conn.execute(
            """
            INSERT INTO medicines (
                patient_id, name, strength, dose_per_intake, frequency_per_day,
                times_json, food_timing, pill_note, duration_days, quantity_total,
                storage_capacity, order_status, last_ordered_at,
                refill_date, days_left, rx_required, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'none', '', ?, ?, ?, ?)
            """,
            (
                patient_id,
                name,
                strength,
                dose_per_intake,
                freq,
                json.dumps(times),
                food_timing,
                pill_note,
                duration_days,
                quantity_total,
                storage_capacity,
                refill["refill_date"],
                refill["days_left"],
                rx_required,
                now,
            ),
        )
        medicine_id = int(cur.lastrowid)
        display_name = f"{name} {strength}".strip()

        for hhmm in times:
            conn.execute(
                """
                INSERT INTO doses (
                    patient_id, medicine_id, medicine_name, dose_per_intake,
                    food_timing, pill_note, rx_required, scheduled_at, status, escalation_stage
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    patient_id,
                    medicine_id,
                    display_name,
                    dose_per_intake,
                    food_timing,
                    pill_note,
                    rx_required,
                    f"{today_iso}T{hhmm}:00",
                    "pending",
                    -1,
                ),
            )
            created_doses += 1

        if refill["days_left"] <= 7 and refill["refill_date"]:
            msg = _build_refill_alert_message(
                display_name,
                refill["days_left"],
                quantity_total,
                storage_capacity,
                refill["refill_date"],
                bool(rx_required),
            )
            conn.execute(
                "INSERT INTO alerts (patient_id, type, message, created_at) VALUES (?, ?, ?, ?)",
                (patient_id, "refill", msg, now),
            )
            if refill["days_left"] <= 3:
                urgent_order_messages.append(msg)

    conn.execute(
        "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
        (
            patient_id,
            now,
            "PRESCRIPTION_CONFIRMED",
            f"Caregiver confirmed {len(medicines)} medicines ({created_doses} doses scheduled for today).",
        ),
    )
    conn.commit()
    return created_doses, urgent_order_messages


def mark_medicine_ordered(conn: sqlite3.Connection, medicine_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
    if row is None:
        return None
    now = _now_iso()
    conn.execute(
        "UPDATE medicines SET order_status = 'ordered', last_ordered_at = ? WHERE id = ?",
        (now, medicine_id),
    )
    display_name = f"{row['name']} {row['strength']}".strip()
    conn.execute(
        "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
        (row["patient_id"], now, "MEDICINE_ORDERED", f"Caregiver placed refill order for {display_name}."),
    )
    conn.commit()
    return [m for m in list_medicines(conn, row["patient_id"]) if m["id"] == medicine_id][0]


def restock_medicine_record(
    conn: sqlite3.Connection, medicine_id: int, add_quantity: int = 30
) -> dict | None:
    row = conn.execute("SELECT * FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
    if row is None:
        return None
    new_qty = max(0, int(row["quantity_total"])) + max(1, int(add_quantity))
    new_cap = max(int(row["storage_capacity"] or 30), new_qty)
    today_iso = date.today().isoformat()
    refill = compute_refill_details(
        {
            "name": row["name"],
            "frequency_per_day": row["frequency_per_day"],
            "duration_days": row["duration_days"],
            "quantity_total": new_qty,
        },
        start_date=today_iso,
    )
    conn.execute(
        """
        UPDATE medicines
        SET quantity_total = ?, storage_capacity = ?, order_status = 'none', refill_date = ?, days_left = ?
        WHERE id = ?
        """,
        (new_qty, new_cap, refill["refill_date"], refill["days_left"], medicine_id),
    )
    display_name = f"{row['name']} {row['strength']}".strip()
    conn.execute(
        "DELETE FROM alerts WHERE patient_id = ? AND type = 'refill' AND message LIKE ?",
        (row["patient_id"], f"%{row['name']}%"),
    )
    now = _now_iso()
    conn.execute(
        "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
        (
            row["patient_id"],
            now,
            "MEDICINE_RESTOCKED",
            f"Restocked {display_name} (+{add_quantity} -> {new_qty}/{new_cap} storage capacity; next refill {refill['refill_date']}).",
        ),
    )
    conn.commit()
    return [m for m in list_medicines(conn, row["patient_id"]) if m["id"] == medicine_id][0]


def delete_medicine_record(conn: sqlite3.Connection, medicine_id: int) -> bool:
    row = conn.execute("SELECT id, patient_id, name, strength FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
    if row is None:
        return False
    conn.execute("DELETE FROM doses WHERE medicine_id = ? AND status IN ('pending', 'sent')", (medicine_id,))
    conn.execute("DELETE FROM medicines WHERE id = ?", (medicine_id,))
    display_name = f"{row['name']} {row['strength']}".strip()
    conn.execute(
        "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
        (row["patient_id"], _now_iso(), "MEDICINE_REMOVED", f"Removed {display_name} from active schedule."),
    )
    conn.commit()
    return True


def decrement_medicine_stock_on_taken(conn: sqlite3.Connection, medicine_id: int | None) -> str | None:
    """Decrement storage quantity and return an urgent order alert string if <= 3 days left."""
    if not medicine_id:
        return None
    row = conn.execute("SELECT * FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
    if row is None:
        return None
    new_qty = max(0, int(row["quantity_total"]) - 1)
    cap = max(int(row["storage_capacity"] or 30), new_qty)
    today_iso = date.today().isoformat()
    refill = compute_refill_details(
        {
            "name": row["name"],
            "frequency_per_day": row["frequency_per_day"],
            "duration_days": row["duration_days"],
            "quantity_total": new_qty,
        },
        start_date=today_iso,
    )
    conn.execute(
        "UPDATE medicines SET quantity_total = ?, refill_date = ?, days_left = ? WHERE id = ?",
        (new_qty, refill["refill_date"], refill["days_left"], medicine_id),
    )
    if refill["days_left"] <= 7 and refill["refill_date"]:
        display_name = f"{row['name']} {row['strength']}".strip()
        msg = _build_refill_alert_message(
            display_name,
            refill["days_left"],
            new_qty,
            cap,
            refill["refill_date"],
            bool(row["rx_required"]),
        )
        conn.execute(
            "DELETE FROM alerts WHERE patient_id = ? AND type = 'refill' AND message LIKE ?",
            (row["patient_id"], f"%{row['name']}%"),
        )
        conn.execute(
            "INSERT INTO alerts (patient_id, type, message, created_at) VALUES (?, ?, ?, ?)",
            (row["patient_id"], "refill", msg, _now_iso()),
        )
        if refill["days_left"] <= 3:
            return msg
    return None


def record_agent_call(conn: sqlite3.Connection, dose_id: int) -> tuple[dict, dict] | None:
    row = conn.execute(
        """
        SELECT d.*, p.name AS p_name, p.language AS p_language, p.phone AS p_phone,
               p.telegram_chat_id AS p_tg, p.caregiver_telegram_chat_id AS cg_tg
        FROM doses d
        LEFT JOIN patients p ON p.id = d.patient_id
        WHERE d.id = ?
        """,
        (dose_id,),
    ).fetchone()
    if row is None:
        return None
    next_stage = max(0, int(row["escalation_stage"]) + 1)
    next_stage = min(2, next_stage)
    event_type = ["L0_REMINDER", "L1_FOLLOWUP", "L2_VOICE_NOTE"][next_stage]
    conn.execute("UPDATE doses SET status = 'sent', escalation_stage = ? WHERE id = ?", (next_stage, dose_id))
    conn.execute(
        "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
        (
            row["patient_id"],
            _now_iso(),
            event_type,
            f"Agent placed reminder call & Telegram alert in {(row['p_language'] or 'hi').upper()} for {row['medicine_name']} (dose #{dose_id}).",
        ),
    )
    conn.commit()
    patient = {
        "id": int(row["patient_id"]),
        "name": row["p_name"] or f"Patient #{row['patient_id']}",
        "language": row["p_language"] or "hi",
        "phone": row["p_phone"] or "",
        "telegram_chat_id": row["p_tg"] or "",
        "caregiver_telegram_chat_id": row["cg_tg"] or "",
    }
    dose = {
        "id": int(row["id"]),
        "medicine_name": row["medicine_name"],
        "dose_per_intake": row["dose_per_intake"],
        "food_timing": row["food_timing"],
        "pill_note": row["pill_note"],
    }
    return patient, dose


def create_sos_record(conn: sqlite3.Connection, patient_id: int, note: str = "") -> dict:
    patient = conn.execute(
        """
        SELECT name, caregiver_name, caregiver_phone, caregiver_telegram_chat_id,
               backup_caregiver_name, backup_caregiver_phone
        FROM patients
        WHERE id = ?
        """,
        (patient_id,),
    ).fetchone()
    if patient is None and patient_id == 1:
        seed_demo_data(conn)
        patient = conn.execute(
            """
            SELECT name, caregiver_name, caregiver_phone, caregiver_telegram_chat_id,
                   backup_caregiver_name, backup_caregiver_phone
            FROM patients
            WHERE id = ?
            """,
            (patient_id,),
        ).fetchone()

    patient_name = patient["name"] if patient else f"Patient #{patient_id}"
    caregiver_name = patient["caregiver_name"] if patient else "Caregiver"
    caregiver_phone = patient["caregiver_phone"] if patient else ""
    now = _now_iso()
    msg = f"SOS EMERGENCY: {patient_name} requested immediate help.{f' Note: {note}' if note else ''}"

    cur = conn.execute(
        """
        INSERT INTO sos_events (patient_id, caregiver_name, caregiver_phone, message, note, resolved, created_at)
        VALUES (?, ?, ?, ?, ?, 0, ?)
        """,
        (patient_id, caregiver_name, caregiver_phone, msg, note, now),
    )
    conn.execute(
        "INSERT INTO alerts (patient_id, type, message, created_at) VALUES (?, ?, ?, ?)",
        (patient_id, "sos", msg, now),
    )
    conn.execute(
        "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
        (patient_id, now, "SOS_EMERGENCY", msg),
    )
    conn.commit()
    return {
        "ok": True,
        "id": int(cur.lastrowid),
        "patient_id": patient_id,
        "patient_name": patient_name,
        "caregiver_name": caregiver_name,
        "caregiver_phone": caregiver_phone,
        "caregiver_telegram_chat_id": patient["caregiver_telegram_chat_id"] if patient else "",
        "backup_caregiver_name": patient["backup_caregiver_name"] if patient else "",
        "backup_caregiver_phone": patient["backup_caregiver_phone"] if patient else "",
        "message": msg,
        "resolved": False,
        "created_at": now,
    }


def list_sos_events(conn: sqlite3.Connection, patient_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, patient_id, caregiver_name, caregiver_phone, message, note, resolved, created_at
        FROM sos_events
        WHERE patient_id = ?
        ORDER BY id DESC
        LIMIT 20
        """,
        (patient_id,),
    ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["resolved"] = bool(item["resolved"])
        result.append(item)
    return result


def resolve_sos_record(conn: sqlite3.Connection, sos_id: int) -> bool:
    row = conn.execute("SELECT id, patient_id, message FROM sos_events WHERE id = ?", (sos_id,)).fetchone()
    if row is None:
        return False
    now = _now_iso()
    conn.execute("UPDATE sos_events SET resolved = 1 WHERE id = ?", (sos_id,))
    conn.execute(
        "DELETE FROM alerts WHERE patient_id = ? AND type = 'sos' AND message = ?",
        (row["patient_id"], row["message"]),
    )
    conn.execute(
        "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
        (row["patient_id"], now, "SOS_RESOLVED", f"Caregiver acknowledged & resolved SOS #{sos_id}."),
    )
    conn.commit()
    return True


def seed_demo_data(conn: sqlite3.Connection) -> int:
    """Reset Patient #1 demo data cleanly and return patient_id=1."""
    patient_id = 1
    today = date.today()
    today_iso = today.isoformat()
    yesterday_iso = (today - timedelta(days=1)).isoformat()
    two_days_ago_iso = (today - timedelta(days=2)).isoformat()
    now = _now_iso()

    for table in ("doses", "alerts", "events", "medicines", "sos_events"):
        conn.execute(f"DELETE FROM {table} WHERE patient_id = ?", (patient_id,))
    conn.execute("DELETE FROM patients WHERE id = ?", (patient_id,))

    conn.execute(
        """
        INSERT INTO patients (
            id, name, language, telegram_chat_id, phone,
            caregiver_name, caregiver_telegram_chat_id, caregiver_phone,
            backup_caregiver_name, backup_caregiver_phone,
            breakfast_time, lunch_time, dinner_time, bedtime, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            patient_id,
            "Ramesh Sharma",
            "hi",
            "",
            "+91 98100 11223",
            "Priya Sharma",
            "900445566",
            "+91 98100 44566",
            "Vikram Sharma",
            "+91 98100 77889",
            "08:00",
            "13:00",
            "20:00",
            "22:00",
            now,
        ),
    )

    demo_meds = [
        ("Metformin", "500 mg", "1 tablet", 2, ["08:00", "20:00"], "after_food", "White oval tablet", 30, 56, 60),
        ("Amlodipine", "5 mg", "1 tablet", 1, ["09:00"], "any", "Small round white tablet", 30, 24, 30),
        ("Atorvastatin", "10 mg", "1 tablet", 1, ["21:30"], "after_food", "Blue foil strip", 3, 2, 30),
    ]
    med_ids: list[int] = []
    for name, strength, dose_per_intake, freq, times, food_timing, pill_note, dur, qty, cap in demo_meds:
        refill = compute_refill_details(
            {"name": name, "frequency_per_day": freq, "times": times, "duration_days": dur, "quantity_total": qty},
            start_date=today_iso,
        )
        cur = conn.execute(
            """
            INSERT INTO medicines (
                patient_id, name, strength, dose_per_intake, frequency_per_day,
                times_json, food_timing, pill_note, duration_days, quantity_total,
                storage_capacity, order_status, last_ordered_at,
                refill_date, days_left, rx_required, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'none', '', ?, ?, ?, ?)
            """,
            (
                patient_id,
                name,
                strength,
                dose_per_intake,
                freq,
                json.dumps(times),
                food_timing,
                pill_note,
                dur,
                qty,
                cap,
                refill["refill_date"],
                refill["days_left"],
                1 if refill["rx_required"] else 0,
                now,
            ),
        )
        med_ids.append(int(cur.lastrowid))

    plus_1m = (datetime.now() + timedelta(minutes=1)).strftime("%H:%M:%S")
    plus_3m = (datetime.now() + timedelta(minutes=3)).strftime("%H:%M:%S")

    dose_rows = [
        (med_ids[0], "Metformin 500 mg", "1 tablet", "after_food", "White oval tablet", 1, f"{today_iso}T08:00:00", "taken", 0),
        (med_ids[1], "Amlodipine 5 mg", "1 tablet", "any", "Small round white tablet", 1, f"{today_iso}T{plus_1m}", "sent", 1),
        (med_ids[2], "Atorvastatin 10 mg", "1 tablet", "after_food", "Blue foil strip", 1, f"{today_iso}T{plus_3m}", "pending", -1),
        (med_ids[0], "Metformin 500 mg", "1 tablet", "after_food", "White oval tablet", 1, f"{today_iso}T07:30:00", "missed", 3),
        (med_ids[0], "Metformin 500 mg", "1 tablet", "after_food", "White oval tablet", 1, f"{yesterday_iso}T08:00:00", "taken", 0),
        (med_ids[1], "Amlodipine 5 mg", "1 tablet", "any", "Small round white tablet", 1, f"{yesterday_iso}T09:00:00", "taken", 0),
        (med_ids[2], "Atorvastatin 10 mg", "1 tablet", "after_food", "Blue foil strip", 1, f"{yesterday_iso}T21:30:00", "skipped", 0),
        (med_ids[0], "Metformin 500 mg", "1 tablet", "after_food", "White oval tablet", 1, f"{two_days_ago_iso}T20:00:00", "missed", 3),
    ]
    inserted_ids: list[int] = []
    for mid, mname, dpi, ft, pnote, rx, sched, status, stage in dose_rows:
        cur = conn.execute(
            """
            INSERT INTO doses (
                patient_id, medicine_id, medicine_name, dose_per_intake,
                food_timing, pill_note, rx_required, scheduled_at, status, escalation_stage
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (patient_id, mid, mname, dpi, ft, pnote, rx, sched, status, stage),
        )
        inserted_ids.append(int(cur.lastrowid))

    taken_id, sent_id, _, missed_id = inserted_ids[:4]

    conn.execute(
        "INSERT INTO alerts (patient_id, type, message, created_at) VALUES (?, ?, ?, ?)",
        (
            patient_id,
            "missed_dose",
            "Missed morning Metformin 500 mg dose after L3 escalation. Caregiver notified.",
            _minutes_ago_iso(25),
        ),
    )
    conn.execute(
        "INSERT INTO alerts (patient_id, type, message, created_at) VALUES (?, ?, ?, ?)",
        (
            patient_id,
            "refill",
            _build_refill_alert_message(
                "Atorvastatin 10 mg",
                2,
                2,
                30,
                (today + timedelta(days=2)).isoformat(),
                True,
            ),
            _minutes_ago_iso(90),
        ),
    )

    demo_events = [
        (_minutes_ago_iso(45), "L0_REMINDER", f"Sent initial reminder for Metformin 500 mg (dose #{missed_id})."),
        (_minutes_ago_iso(35), "L1_FOLLOWUP", f"No keypad reply for dose #{missed_id}; sent L1 follow-up."),
        (_minutes_ago_iso(30), "L2_VOICE_NOTE", f"Agent sent Hindi voice reminder for dose #{missed_id}."),
        (_minutes_ago_iso(25), "L3_CAREGIVER_ALERT", f"Marked dose #{missed_id} missed and alerted caregiver Priya Sharma."),
        (_minutes_ago_iso(5), "DOSE_TAKEN", f"Patient confirmed Metformin 500 mg (dose #{taken_id}) as taken."),
        (_minutes_ago_iso(1), "L0_REMINDER", f"Agent sent Hindi voice/SMS reminder to keypad phone for Amlodipine 5 mg (dose #{sent_id})."),
    ]
    for ts, etype, details in demo_events:
        conn.execute(
            "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
            (patient_id, ts, etype, details),
        )

    conn.commit()
    return patient_id


def update_patient_record(conn: sqlite3.Connection, patient_id: int, payload: dict) -> dict | None:
    row = conn.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
    if row is None:
        return None
    caregiver = payload.get("caregiver") or {}
    routine = payload.get("meal_routine") or {}
    conn.execute(
        """
        UPDATE patients
        SET name = ?, language = ?, telegram_chat_id = ?, phone = ?,
            caregiver_name = ?, caregiver_telegram_chat_id = ?, caregiver_phone = ?,
            backup_caregiver_name = ?, backup_caregiver_phone = ?,
            breakfast_time = ?, lunch_time = ?, dinner_time = ?, bedtime = ?
        WHERE id = ?
        """,
        (
            str(payload.get("name") or row["name"]).strip(),
            str(payload.get("language") or row["language"]).strip(),
            str(payload.get("telegram_chat_id") if payload.get("telegram_chat_id") is not None else row["telegram_chat_id"]).strip(),
            str(payload.get("phone") if payload.get("phone") is not None else row["phone"]).strip(),
            str(caregiver.get("name") if caregiver.get("name") is not None else row["caregiver_name"]).strip(),
            str(caregiver.get("telegram_chat_id") if caregiver.get("telegram_chat_id") is not None else row["caregiver_telegram_chat_id"]).strip(),
            str(caregiver.get("phone") if caregiver.get("phone") is not None else row["caregiver_phone"]).strip(),
            str(payload.get("backup_caregiver_name") if payload.get("backup_caregiver_name") is not None else row["backup_caregiver_name"]).strip(),
            str(payload.get("backup_caregiver_phone") if payload.get("backup_caregiver_phone") is not None else row["backup_caregiver_phone"]).strip(),
            normalize_hhmm(routine.get("breakfast_time") or row["breakfast_time"], "08:00"),
            normalize_hhmm(routine.get("lunch_time") or row["lunch_time"], "13:00"),
            normalize_hhmm(routine.get("dinner_time") or row["dinner_time"], "20:00"),
            normalize_hhmm(routine.get("bedtime") or row["bedtime"], "22:00"),
            patient_id,
        ),
    )
    conn.execute(
        "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
        (patient_id, _now_iso(), "PATIENT_UPDATED", f"Updated patient profile for {payload.get('name') or row['name']}."),
    )
    conn.commit()
    return [p for p in list_patients(conn) if p["patient_id"] == patient_id][0]


def delete_patient_record(conn: sqlite3.Connection, patient_id: int) -> bool:
    row = conn.execute("SELECT id FROM patients WHERE id = ?", (patient_id,)).fetchone()
    if row is None:
        return False
    for table in ("doses", "medicines", "alerts", "events", "sos_events", "mobile_alerts"):
        conn.execute(f"DELETE FROM {table} WHERE patient_id = ?", (patient_id,))
    conn.execute("DELETE FROM patients WHERE id = ?", (patient_id,))
    conn.commit()
    return True


def record_mobile_alert(
    conn: sqlite3.Connection,
    patient_id: int,
    recipient_role: str,
    phone_number: str,
    alert_type: str,
    message: str,
    provider: str,
    status: str,
    provider_detail: str = "",
) -> dict:
    now = _now_iso()
    cur = conn.execute(
        """
        INSERT INTO mobile_alerts (
            patient_id, recipient_role, phone_number, alert_type, message, provider, status, provider_detail, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (patient_id, recipient_role, phone_number, alert_type, message, provider, status, provider_detail, now),
    )
    return {
        "id": int(cur.lastrowid),
        "patient_id": patient_id,
        "recipient_role": recipient_role,
        "phone_number": phone_number,
        "alert_type": alert_type,
        "message": message,
        "provider": provider,
        "status": status,
        "provider_detail": provider_detail,
        "created_at": now,
    }


def list_mobile_alerts(conn: sqlite3.Connection, patient_id: int) -> list[dict]:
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
    return [dict(r) for r in rows]


def increment_medicine_stock_on_undo(conn: sqlite3.Connection, medicine_id: int | None) -> None:
    if not medicine_id:
        return
    row = conn.execute("SELECT * FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
    if row is None:
        return
    new_qty = int(row["quantity_total"]) + 1
    today_iso = date.today().isoformat()
    refill = compute_refill_details(
        {
            "name": row["name"],
            "frequency_per_day": row["frequency_per_day"],
            "duration_days": row["duration_days"],
            "quantity_total": new_qty,
        },
        start_date=today_iso,
    )
    conn.execute(
        "UPDATE medicines SET quantity_total = ?, refill_date = ?, days_left = ? WHERE id = ?",
        (new_qty, refill["refill_date"], refill["days_left"], medicine_id),
    )


def advance_escalation_once(conn: sqlite3.Connection) -> bool:
    """Advance one active pending/sent dose by 1 escalation stage (L0 -> L3)."""
    today_iso = date.today().isoformat()
    row = conn.execute(
        """
        SELECT d.id, d.patient_id, d.medicine_name, d.dose_per_intake, d.status, d.escalation_stage,
               p.backup_caregiver_name, p.backup_caregiver_phone
        FROM doses d
        LEFT JOIN patients p ON p.id = d.patient_id
        WHERE d.scheduled_at LIKE ? AND d.status IN ('pending', 'sent')
        ORDER BY d.id ASC
        LIMIT 1
        """,
        (f"{today_iso}%",),
    ).fetchone()
    if row is None:
        return False

    dose_id = int(row["id"])
    patient_id = int(row["patient_id"])
    med_name = row["medicine_name"]
    dpi = row["dose_per_intake"]
    current_stage = int(row["escalation_stage"])
    next_stage = 0 if current_stage < 0 else current_stage + 1
    now = _now_iso()

    if next_stage == 0:
        conn.execute("UPDATE doses SET status = 'sent', escalation_stage = 0 WHERE id = ?", (dose_id,))
        conn.execute(
            "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
            (patient_id, now, "L0_REMINDER", f"Agent called/messaged patient keypad phone for {med_name} (dose #{dose_id})."),
        )
    elif next_stage == 1:
        conn.execute("UPDATE doses SET status = 'sent', escalation_stage = 1 WHERE id = ?", (dose_id,))
        conn.execute(
            "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
            (patient_id, now, "L1_FOLLOWUP", f"No reply yet for {med_name} (dose #{dose_id}); agent sent L1 follow-up."),
        )
    elif next_stage == 2:
        conn.execute("UPDATE doses SET status = 'sent', escalation_stage = 2 WHERE id = ?", (dose_id,))
        conn.execute(
            "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
            (patient_id, now, "L2_VOICE_NOTE", f"Agent sent L2 repeat voice call reminder for {med_name} (dose #{dose_id})."),
        )
    else:
        backup = row["backup_caregiver_name"]
        backup_note = f" Backup contact {backup} also queued." if backup else ""
        conn.execute("UPDATE doses SET status = 'missed', escalation_stage = 3 WHERE id = ?", (dose_id,))
        conn.execute(
            "INSERT INTO events (patient_id, timestamp, type, details) VALUES (?, ?, ?, ?)",
            (patient_id, now, "L3_CAREGIVER_ALERT", f"No keypad reply after L2 for {med_name} (dose #{dose_id}). Caregiver alerted!{backup_note}"),
        )
        conn.execute(
            "INSERT INTO alerts (patient_id, type, message, created_at) VALUES (?, ?, ?, ?)",
            (
                patient_id,
                "missed_dose",
                f"Missed {med_name} ({dpi}) after L3 escalation. Please call patient.{backup_note}",
                now,
            ),
        )
    conn.commit()
    return True
