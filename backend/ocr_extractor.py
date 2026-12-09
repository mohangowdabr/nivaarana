"""Local prescription text + Windows OCR extractor for CareLoop backend.

Used when LLM_API_KEY is not configured or when extracting text/printed slips
locally before falling back to mock data.

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

from ai.api import extract_prescription
from ai.extractor import validate_medicine_item
from ai.llm_client import get_llm_api_key

WIN_OCR_SCRIPT = Path(__file__).resolve().parent / "win_ocr.ps1"

STRENGTH_RE = re.compile(r"\b(\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|%))\b", re.IGNORECASE)
DOSE_FORM_RE = re.compile(
    r"\b(\d+(?:/\d+)?\s*(?:tab(?:let)?s?|cap(?:sule)?s?|syp|syrup|ml|drops?|puff|puffs|tsp|unit|units|pill|pills))\b",
    re.IGNORECASE,
)
TRIPLET_FREQ_RE = re.compile(r"\b([0-4])\s*[-–]\s*([0-4])\s*[-–]\s*([0-4])\b")
FOURLET_FREQ_RE = re.compile(r"\b([0-4])\s*[-–]\s*([0-4])\s*[-–]\s*([0-4])\s*[-–]\s*([0-4])\b")
FREQ_CODE_RE = re.compile(
    r"\b(OD|BD|BID|TID|TDS|QID|HS|SOS|PRN|ONCE\s+DAILY|TWICE\s+DAILY|THRICE\s+DAILY)\b",
    re.IGNORECASE,
)
DURATION_RE = re.compile(r"\b(?:for|x)?\s*(\d{1,3})\s*(days?|d|weeks?|wks?|months?)\b", re.IGNORECASE)
QTY_RE = re.compile(r"\b(?:qty|quantity|total|strip|pack)?\s*(?:#|:)?\s*(\d{1,3})\s*(?:tabs?|tablets?|caps?|capsules?|nos?)\b", re.IGNORECASE)
PREFIX_FORM_RE = re.compile(
    r"^\s*(?:\d+[\.\)]\s*)?(?:rx|tab\.?|tablet|cap\.?|capsule|syp\.?|syrup|inj\.?|drops?|oint\.?|cream|gel)\s+",
    re.IGNORECASE,
)

SKIP_LINE_WORDS = {
    "rx",
    "prescription",
    "doctor",
    "dr.",
    "clinic",
    "hospital",
    "patient",
    "date",
    "age",
    "gender",
    "signature",
    "diagnosis",
    "advice",
    "follow up",
    "phone",
    "address",
    "reg no",
}


def _run_windows_ocr(image_bytes: bytes, mime_type: str) -> str:
    """Run built-in Windows Media OCR on image bytes via PowerShell."""
    if os.name != "nt" or not WIN_OCR_SCRIPT.is_file():
        return ""

    ext_map = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/bmp": ".bmp",
    }
    ext = ext_map.get(mime_type, ".png")

    with tempfile.TemporaryDirectory() as tmpdir:
        img_path = Path(tmpdir) / f"rx{ext}"
        try:
            # Upscale smaller images with Pillow for sharper Windows OCR accuracy
            from PIL import Image
            import io

            with Image.open(io.BytesIO(image_bytes)) as im:
                im = im.convert("RGB")
                w, h = im.size
                if w < 1000:
                    scale = max(2, 1200 // max(w, 1))
                    im = im.resize((w * scale, h * scale), Image.Resampling.LANCZOS)
                png_path = Path(tmpdir) / "rx_ocr.png"
                im.save(png_path, format="PNG")
                img_path = png_path
        except Exception:
            img_path.write_bytes(image_bytes)

        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(WIN_OCR_SCRIPT),
                    "-ImagePath",
                    str(img_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            return (proc.stdout or "").strip()
        except Exception:
            return ""


def _parse_frequency_and_times(line: str) -> tuple[int, list[str], bool]:
    """Return (frequency_per_day, times, explicitly_matched)."""
    four = FOURLET_FREQ_RE.search(line)
    if four:
        parts = [int(four.group(i)) for i in range(1, 5)]
        slots = ["08:00", "13:00", "18:00", "21:30"]
        times = [slots[i] for i, cnt in enumerate(parts) if cnt > 0]
        total = sum(parts)
        if total > 0:
            return total, times or ["08:00"], True

    tri = TRIPLET_FREQ_RE.search(line)
    if tri:
        m, a, n = int(tri.group(1)), int(tri.group(2)), int(tri.group(3))
        times: list[str] = []
        if m > 0:
            times.append("08:00")
        if a > 0:
            times.append("13:00")
        if n > 0:
            times.append("20:00")
        total = m + a + n
        if total > 0:
            return total, times or ["08:00"], True

    code_match = FREQ_CODE_RE.search(line)
    if code_match:
        code = re.sub(r"\s+", " ", code_match.group(1).upper())
        mapping = {
            "OD": (1, ["08:00"]),
            "ONCE DAILY": (1, ["08:00"]),
            "HS": (1, ["21:30"]),
            "SOS": (1, ["09:00"]),
            "PRN": (1, ["09:00"]),
            "BD": (2, ["08:00", "20:00"]),
            "BID": (2, ["08:00", "20:00"]),
            "TWICE DAILY": (2, ["08:00", "20:00"]),
            "TID": (3, ["08:00", "14:00", "20:00"]),
            "TDS": (3, ["08:00", "14:00", "20:00"]),
            "THRICE DAILY": (3, ["08:00", "14:00", "20:00"]),
            "QID": (4, ["08:00", "12:00", "16:00", "20:00"]),
        }
        freq, times = mapping.get(code, (1, ["09:00"]))
        return freq, times, True

    return 1, ["09:00"], False


def _parse_food_timing(line: str) -> str:
    low = line.lower()
    if any(k in low for k in ("before food", "before meal", "before breakfast", "empty stomach", " ac ", "b/f")):
        return "before_food"
    if any(k in low for k in ("after food", "after meal", "after breakfast", "after lunch", "after dinner", " pc ", "a/f")):
        return "after_food"
    if any(k in low for k in ("with food", "with meal", "during meal")):
        return "with_food"
    return "any"


def parse_prescription_text(text: str) -> list[dict]:
    """Parse raw prescription text/OCR lines into validated Medicine JSON dicts."""
    if not text or not text.strip():
        return []

    medicines: list[dict] = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if len(line) < 3:
            continue

        low = line.lower()
        if any(low == w or low.startswith(f"{w}:") or low.startswith(f"{w} ") for w in SKIP_LINE_WORDS):
            # Still allow lines that begin with "Tab ..." even if "Rx" appeared earlier
            if not PREFIX_FORM_RE.match(line):
                continue

        has_med_prefix = bool(PREFIX_FORM_RE.match(line))
        strength_match = STRENGTH_RE.search(line)
        freq, times, has_freq = _parse_frequency_and_times(line)
        dur_match = DURATION_RE.search(line)
        dose_match = DOSE_FORM_RE.search(line)

        # Require at least one medicine-line signal (prefix, strength, or dosing frequency)
        if not (has_med_prefix or strength_match or has_freq):
            continue

        cleaned_for_name = PREFIX_FORM_RE.sub("", line)
        cut_positions: list[int] = []
        for pattern in (STRENGTH_RE, TRIPLET_FREQ_RE, FOURLET_FREQ_RE, FREQ_CODE_RE, DURATION_RE, DOSE_FORM_RE):
            m = pattern.search(cleaned_for_name)
            if m:
                cut_positions.append(m.start())

        name_part = cleaned_for_name[: min(cut_positions)] if cut_positions else cleaned_for_name
        name_part = re.sub(r"[^A-Za-z0-9\-\+\s]", " ", name_part)
        name_part = re.sub(r"\s+", " ", name_part).strip(" -:")
        if len(name_part) < 2 or name_part.isdigit():
            continue

        strength = strength_match.group(1) if strength_match else ""
        dose_per_intake = dose_match.group(1) if dose_match else (
            "1 capsule" if re.search(r"\bcap", line, re.IGNORECASE) else "1 tablet"
        )
        food_timing = _parse_food_timing(line)

        duration_days = 15
        if dur_match:
            val = int(dur_match.group(1))
            unit = dur_match.group(2).lower()
            if unit.startswith("week") or unit.startswith("wk"):
                duration_days = val * 7
            elif unit.startswith("month"):
                duration_days = val * 30
            else:
                duration_days = val

        qty_match = QTY_RE.search(line)
        quantity_total = int(qty_match.group(1)) if qty_match else max(1, freq * duration_days)

        conf = 0.72
        if strength and has_freq:
            conf = 0.88
        elif strength or has_freq:
            conf = 0.78

        item = validate_medicine_item(
            {
                "name": name_part,
                "strength": strength,
                "dose_per_intake": dose_per_intake,
                "frequency_per_day": freq,
                "times": times,
                "food_timing": food_timing,
                "duration_days": duration_days,
                "quantity_total": quantity_total,
                "confidence": conf,
            }
        )
        if item["name"]:
            medicines.append(item)

    return medicines


def extract_prescription_smart(file_bytes: bytes, mime_type: str) -> tuple[list[dict], str, str]:
    """Extract medicines using Live LLM Vision when configured, else local OCR/text parser, else mock.

    Returns (medicines, source, extracted_text).
    source is one of: 'llm_vision' | 'text_parser' | 'local_ocr' | 'mock'
    """
    norm_mime = (mime_type or "application/octet-stream").split(";")[0].strip().lower()

    if get_llm_api_key():
        meds = extract_prescription(file_bytes, norm_mime)
        return meds, "llm_vision", ""

    if norm_mime.startswith("text/"):
        text = file_bytes.decode("utf-8", errors="replace")
        parsed = parse_prescription_text(text)
        if parsed:
            return parsed, "text_parser", text

    if norm_mime.startswith("image/"):
        ocr_text = _run_windows_ocr(file_bytes, norm_mime)
        if ocr_text:
            parsed = parse_prescription_text(ocr_text)
            if parsed:
                return parsed, "local_ocr", ocr_text
            return [], "local_ocr_unparsed", ocr_text

    # Fallback to ai/ mock when no key and no local OCR text could be parsed
    meds = extract_prescription(file_bytes, norm_mime)
    return meds, "mock", ""
