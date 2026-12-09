"""Vision/text LLM prescription extractor with strict Medicine JSON validation.

Disclaimer: Not a substitute for a doctor. Unreadable fields receive low
confidence and are never guessed.
"""

from __future__ import annotations

import json
import logging
import re

from ai.llm_client import call_llm, get_llm_api_key
from ai.mock import get_mock_medicines
from ai.prompts import (
    PRESCRIPTION_EXTRACTION_SYSTEM_PROMPT,
    PRESCRIPTION_EXTRACTION_USER_PROMPT,
    PRESCRIPTION_RETRY_PROMPT,
)

logger = logging.getLogger(__name__)

ALLOWED_FOOD_TIMING = {"before_food", "after_food", "with_food", "any"}
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

REQUIRED_MEDICINE_KEYS = {
    "name",
    "strength",
    "dose_per_intake",
    "frequency_per_day",
    "times",
    "food_timing",
    "duration_days",
    "quantity_total",
    "confidence",
}


def _strip_json_fences(raw: str) -> str:
    """Remove optional ```json ... ``` markdown wrappers from LLM responses."""
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_int(value: object, default: int = 0) -> tuple[int, bool]:
    """Parse a non-negative integer without guessing from invalid strings."""
    if isinstance(value, bool):
        return default, False
    if isinstance(value, int):
        return (value if value >= 0 else default), value >= 0
    if isinstance(value, float) and value.is_integer() and value >= 0:
        return int(value), True
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip()), True
    return default, False


def _normalize_time_str(item: object) -> str | None:
    """Validate and normalize 'H:MM' or 'HH:MM' strings into 'HH:MM'."""
    if not isinstance(item, str):
        return None
    s = item.strip()
    if re.match(r"^\d:\d{2}$", s):
        s = "0" + s
    if TIME_PATTERN.match(s):
        return s
    return None


def validate_medicine_item(raw_item: object) -> dict:
    """Validate and coerce one medicine dict to the exact Medicine JSON shape.

    Raises ValueError if the input is not a dict or lacks essential structure.
    Unreadable fields are preserved with safe empty/zero values and low confidence.
    """
    if not isinstance(raw_item, dict):
        raise ValueError("Medicine entry must be a JSON object")

    unreadable_penalties = 0

    name = raw_item.get("name")
    name_str = name.strip() if isinstance(name, str) else ""
    if not name_str or name_str.lower() in {"unknown", "unreadable", "n/a", "none"}:
        name_str = ""
        unreadable_penalties += 1

    strength = raw_item.get("strength")
    strength_str = strength.strip() if isinstance(strength, str) else ""
    if strength_str.lower() in {"unknown", "unreadable", "n/a"}:
        strength_str = ""
        unreadable_penalties += 1

    dose = raw_item.get("dose_per_intake")
    dose_str = dose.strip() if isinstance(dose, str) else ""
    if not dose_str or dose_str.lower() in {"unknown", "unreadable", "n/a"}:
        dose_str = ""
        unreadable_penalties += 1

    freq, freq_ok = _parse_int(raw_item.get("frequency_per_day"), default=0)
    if not freq_ok or freq == 0:
        unreadable_penalties += 1

    raw_times = raw_item.get("times")
    times_list: list[str] = []
    if isinstance(raw_times, list):
        for t in raw_times:
            norm_t = _normalize_time_str(t)
            if norm_t is not None:
                times_list.append(norm_t)
    if not times_list:
        unreadable_penalties += 1

    food_raw = raw_item.get("food_timing")
    food_str = food_raw.strip().lower() if isinstance(food_raw, str) else "any"
    if food_str not in ALLOWED_FOOD_TIMING:
        food_str = "any"

    duration, dur_ok = _parse_int(raw_item.get("duration_days"), default=0)
    if not dur_ok:
        duration = 0

    qty, qty_ok = _parse_int(raw_item.get("quantity_total"), default=0)
    if not qty_ok:
        qty = 0

    conf_raw = raw_item.get("confidence", 0.5)
    try:
        conf = float(conf_raw)
    except (TypeError, ValueError):
        conf = 0.3
    conf = max(0.0, min(1.0, conf))

    # Enforce low confidence when fields are unreadable rather than guessed.
    if not name_str:
        conf = min(conf, 0.25)
    elif unreadable_penalties >= 2:
        conf = min(conf, 0.4)
    elif unreadable_penalties == 1:
        conf = min(conf, 0.65)

    return {
        "name": name_str,
        "strength": strength_str,
        "dose_per_intake": dose_str,
        "frequency_per_day": freq,
        "times": times_list,
        "food_timing": food_str,
        "duration_days": duration,
        "quantity_total": qty,
        "confidence": round(conf, 2),
    }


def parse_and_validate_medicines(raw_text: str) -> list[dict]:
    """Parse raw LLM JSON output and validate every item against Medicine JSON."""
    cleaned = _strip_json_fences(raw_text)
    data = json.loads(cleaned)

    # Allow {"medicines": [...]} wrapper only if a model unexpectedly wraps it,
    # otherwise require a JSON list.
    if isinstance(data, dict) and isinstance(data.get("medicines"), list):
        data = data["medicines"]

    if not isinstance(data, list):
        raise ValueError("Expected top-level JSON array of medicine objects")

    validated: list[dict] = []
    for item in data:
        if not isinstance(item, dict):
            raise ValueError("All elements in JSON array must be objects")
        # Require at least one medicine-like key so arbitrary dicts don't pass silently.
        if not (set(item.keys()) & REQUIRED_MEDICINE_KEYS):
            raise ValueError("JSON object does not contain Medicine JSON fields")
        validated.append(validate_medicine_item(item))
    return validated


def extract_prescription(file_bytes: bytes, mime_type: str) -> list[dict]:
    """Extract a list of Medicine JSON dicts from prescription bytes.

    Falls back to mock.py (with logging) if LLM_API_KEY is missing, input is
    empty, or LLM extraction fails after one retry on bad JSON.
    """
    if not isinstance(file_bytes, (bytes, bytearray)) or len(file_bytes) == 0:
        logger.warning("Empty prescription file_bytes received; falling back to mock data.")
        return get_mock_medicines()

    raw_bytes = bytes(file_bytes)
    norm_mime = (mime_type or "application/octet-stream").split(";")[0].strip().lower()

    if not get_llm_api_key():
        logger.warning("LLM_API_KEY is missing; falling back to mock.py for extract_prescription.")
        return get_mock_medicines(raw_bytes, norm_mime)

    raw_output = ""
    try:
        raw_output = call_llm(
            system_prompt=PRESCRIPTION_EXTRACTION_SYSTEM_PROMPT,
            user_prompt=PRESCRIPTION_EXTRACTION_USER_PROMPT,
            file_bytes=raw_bytes,
            mime_type=norm_mime,
        )
        return parse_and_validate_medicines(raw_output)
    except (json.JSONDecodeError, ValueError) as parse_err:
        logger.warning("Invalid JSON on first extraction attempt (%s); retrying once.", parse_err)
        try:
            retry_prompt = f"{PRESCRIPTION_RETRY_PROMPT}\n\nPrevious output:\n{raw_output[:1500]}"
            retry_output = call_llm(
                system_prompt=PRESCRIPTION_EXTRACTION_SYSTEM_PROMPT,
                user_prompt=retry_prompt,
                file_bytes=raw_bytes,
                mime_type=norm_mime,
            )
            return parse_and_validate_medicines(retry_output)
        except Exception as retry_err:
            logger.error("Extraction retry failed (%s); falling back to mock.py.", retry_err)
            return get_mock_medicines(raw_bytes, norm_mime)
    except Exception as exc:
        logger.error("Prescription extraction failed (%s); falling back to mock.py.", exc)
        return get_mock_medicines(raw_bytes, norm_mime)
