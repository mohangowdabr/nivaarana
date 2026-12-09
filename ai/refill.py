"""Refill run-out date calculator and low-stock metadata for CareLoop AI.

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import logging
import re
from datetime import date, timedelta

logger = logging.getLogger(__name__)

# Common Schedule H / H1 prescription medicines (lowercase base names).
SCHEDULE_H_H1_MEDICINES = frozenset(
    {
        "alprazolam",
        "amoxicillin",
        "amlodipine",
        "atenolol",
        "atorvastatin",
        "azithromycin",
        "cefixime",
        "ceftriaxone",
        "ciprofloxacin",
        "clonazepam",
        "clopidogrel",
        "diazepam",
        "diclofenac",
        "doxycycline",
        "enalapril",
        "furosemide",
        "gabapentin",
        "glimepiride",
        "insulin",
        "levofloxacin",
        "levothyroxine",
        "losartan",
        "metformin",
        "metoprolol",
        "montelukast",
        "ofloxacin",
        "omeprazole",
        "pantoprazole",
        "prednisolone",
        "pregabalin",
        "ramipril",
        "rosuvastatin",
        "sertraline",
        "telmisartan",
        "tramadol",
        "warfarin",
        "zolpidem",
    }
)


def _parse_start_date(start_date: str) -> date:
    """Parse ISO 'YYYY-MM-DD' (or 'YYYY-MM-DDTHH:MM:SS') into a date."""
    if isinstance(start_date, str) and len(start_date.strip()) >= 10:
        try:
            return date.fromisoformat(start_date.strip()[:10])
        except ValueError:
            pass
    logger.warning("Invalid start_date %r; defaulting to today's date.", start_date)
    return date.today()


def _safe_nonneg_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, float) and value >= 0:
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return default


def parse_frequency_per_day(medicine: dict) -> int:
    """Resolve daily dose count from frequency_per_day, frequency notations, or times."""
    if not isinstance(medicine, dict):
        return 0

    freq_raw = medicine.get("frequency_per_day")
    freq = _safe_nonneg_int(freq_raw, default=0)
    if freq > 0:
        return freq

    # Support shorthand strings such as "1-0-1", "OD", "BD", "TID", "TDS", "QID".
    for candidate in (freq_raw, medicine.get("frequency")):
        if not isinstance(candidate, str):
            continue
        text = candidate.strip().upper()
        if re.fullmatch(r"\d+(?:-\d+)+", text):
            total = sum(int(part) for part in text.split("-"))
            if total > 0:
                return total
        code_map = {"OD": 1, "HS": 1, "BD": 2, "BID": 2, "TID": 3, "TDS": 3, "QID": 4}
        if text in code_map:
            return code_map[text]

    times = medicine.get("times")
    if isinstance(times, list) and len(times) > 0:
        return len(times)
    return 0


def is_schedule_h_medicine(medicine_name: str) -> bool:
    """Return True if medicine_name matches a known Schedule H / H1 medicine."""
    if not isinstance(medicine_name, str) or not medicine_name.strip():
        return False
    tokens = re.findall(r"[a-z]+", medicine_name.lower())
    return any(tok in SCHEDULE_H_H1_MEDICINES for tok in tokens)


def compute_refill_details(
    medicine: dict,
    start_date: str,
    today: date | None = None,
) -> dict:
    """Compute per_day, refill_date, days_left, and rx_required for a medicine."""
    parsed_start = _parse_start_date(start_date)
    ref_today = today or date.today()
    if not isinstance(medicine, dict):
        return {
            "per_day": 0,
            "refill_date": parsed_start.isoformat(),
            "days_left": (parsed_start - ref_today).days,
            "rx_required": False,
        }

    qty = _safe_nonneg_int(medicine.get("quantity_total"), default=0)
    per_day = parse_frequency_per_day(medicine)
    duration = _safe_nonneg_int(medicine.get("duration_days"), default=0)

    if qty > 0 and per_day > 0:
        days_supply = qty // per_day
    elif duration > 0:
        days_supply = duration
    else:
        days_supply = 0

    run_out_date = parsed_start + timedelta(days=days_supply)
    days_left = (run_out_date - ref_today).days
    name = str(medicine.get("name") or "")

    return {
        "per_day": per_day,
        "refill_date": run_out_date.isoformat(),
        "days_left": days_left,
        "rx_required": is_schedule_h_medicine(name),
    }


def predict_refill(medicine: dict, start_date: str) -> str:
    """Compute ISO date ('YYYY-MM-DD') when medicine runs out.

    Uses quantity_total, frequency_per_day, and start_date. Falls back safely
    to times length or duration_days if quantity_total/frequency_per_day are missing.
    """
    return compute_refill_details(medicine, start_date)["refill_date"]
