"""Public Python package contract for CareLoop AI (Member 1).

Contract imported by backend:
    from ai.api import extract_prescription, interpret_reply, predict_refill

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

from ai.extractor import extract_prescription as _extract_prescription
from ai.interpreter import interpret_reply as _interpret_reply
from ai.refill import predict_refill as _predict_refill


def extract_prescription(file_bytes: bytes, mime_type: str) -> list[dict]:
    """Extract structured Medicine JSON dicts from prescription bytes."""
    return _extract_prescription(file_bytes, mime_type)


def interpret_reply(text: str, language: str) -> str:
    """Interpret patient reply into taken|skipped|later|unwell|unclear."""
    return _interpret_reply(text, language)


def predict_refill(medicine: dict, start_date: str) -> str:
    """Predict ISO date (YYYY-MM-DD) when the medicine supply runs out."""
    return _predict_refill(medicine, start_date)
