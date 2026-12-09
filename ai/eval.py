"""Evaluation script for CareLoop AI prescription extraction and reply interpretation.

Usage:
    python3 -m ai.eval

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import json
import mimetypes
from pathlib import Path

from ai.api import extract_prescription, interpret_reply
from ai.llm_client import get_llm_api_key

SAMPLES_DIR = Path(__file__).resolve().parent / "samples"
EXPECTED_PATH = SAMPLES_DIR / "expected.json"

EVAL_FIELDS = (
    "name",
    "strength",
    "dose_per_intake",
    "frequency_per_day",
    "times",
    "food_timing",
    "duration_days",
    "quantity_total",
)

REPLY_EVAL_CASES = [
    ("Yes, took it", "en", "taken"),
    ("Skip today", "en", "skipped"),
    ("Will take after lunch", "en", "later"),
    ("Feeling dizzy and nauseous", "en", "unwell"),
    ("हाँ दवाई खा ली", "hi", "taken"),
    ("नहीं ली", "hi", "skipped"),
    ("abhi nahi, baad mein lunga", "hi", "later"),
    ("chakkar aa raha hai", "hi", "unwell"),
    ("ತೆಗೆದುಕೊಂಡೆ", "kn", "taken"),
    ("ಬೇಡ ಇವತ್ತು", "kn", "skipped"),
    ("oota aadmele aamele", "kn", "later"),
    ("ತಲೆ ಸುತ್ತುತ್ತಿದೆ", "kn", "unwell"),
    ("hmm okay maybe", "en", "taken"),
]


def _guess_mime_type(path: Path) -> str:
    ext_map = {
        ".txt": "text/plain",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".pdf": "application/pdf",
    }
    if path.suffix.lower() in ext_map:
        return ext_map[path.suffix.lower()]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def _norm_value(field: str, value: object) -> object:
    if field in {"name", "strength", "dose_per_intake", "food_timing"}:
        return str(value or "").strip().lower()
    if field == "times":
        if not isinstance(value, list):
            return []
        return sorted(str(v).strip() for v in value)
    return value


def _match_medicines(expected: list[dict], predicted: list[dict]) -> list[tuple[dict, dict | None]]:
    """Pair each expected medicine with the best matching predicted medicine."""
    remaining = list(predicted)
    pairs: list[tuple[dict, dict | None]] = []

    for exp in expected:
        exp_name = str(exp.get("name", "")).strip().lower()
        match_idx = None
        if exp_name:
            for idx, pred in enumerate(remaining):
                pred_name = str(pred.get("name", "")).strip().lower()
                if pred_name == exp_name or (pred_name and (pred_name in exp_name or exp_name in pred_name)):
                    match_idx = idx
                    break
        if match_idx is None and remaining and not exp_name:
            for idx, pred in enumerate(remaining):
                if not str(pred.get("name", "")).strip():
                    match_idx = idx
                    break
        if match_idx is None and remaining:
            match_idx = 0

        if match_idx is not None:
            pairs.append((exp, remaining.pop(match_idx)))
        else:
            pairs.append((exp, None))
    return pairs


def run_eval() -> None:
    mode = "LIVE LLM" if get_llm_api_key() else "MOCK FALLBACK (LLM_API_KEY not set)"
    print(f"=== CareLoop AI Evaluation [{mode}] ===")

    expected_map: dict[str, list[dict]] = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
    field_hits = {field: 0 for field in EVAL_FIELDS}
    field_total = 0

    for filename, expected_list in expected_map.items():
        sample_path = SAMPLES_DIR / filename
        if not sample_path.is_file():
            print(f"[WARN] Missing sample file: {sample_path}")
            continue

        file_bytes = sample_path.read_bytes()
        mime_type = _guess_mime_type(sample_path)
        predicted_list = extract_prescription(file_bytes, mime_type)

        pairs = _match_medicines(expected_list, predicted_list)
        sample_hits = 0
        sample_total = len(expected_list) * len(EVAL_FIELDS)

        for exp, pred in pairs:
            field_total += 1
            if pred is None:
                continue
            for field in EVAL_FIELDS:
                if _norm_value(field, exp.get(field)) == _norm_value(field, pred.get(field)):
                    field_hits[field] += 1
                    sample_hits += 1

        pct = (100.0 * sample_hits / sample_total) if sample_total else 0.0
        print(
            f"  {filename}: matched {len(predicted_list)}/{len(expected_list)} items "
            f"(field accuracy {pct:.0f}%)"
        )

    print("\nField-level extraction accuracy:")
    summary_parts = []
    for field in EVAL_FIELDS:
        acc = (100.0 * field_hits[field] / field_total) if field_total else 0.0
        summary_parts.append(f"{field} {acc:.0f}%")
    print("  " + ", ".join(summary_parts))

    reply_hits = 0
    for text, lang, expected_label in REPLY_EVAL_CASES:
        got = interpret_reply(text, lang)
        if got == expected_label:
            reply_hits += 1
    reply_pct = 100.0 * reply_hits / len(REPLY_EVAL_CASES)
    print(f"\nReply interpreter accuracy: {reply_hits}/{len(REPLY_EVAL_CASES)} ({reply_pct:.0f}%)")
    print("\nDisclaimer: Not a substitute for a doctor.")


if __name__ == "__main__":
    run_eval()
