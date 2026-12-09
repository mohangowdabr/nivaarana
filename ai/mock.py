"""Mock medicine data used when LLM_API_KEY is missing or an LLM call fails.

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

MOCK_PRESCRIPTIONS: list[list[dict]] = [
    [
        {
            "name": "Metformin",
            "strength": "500 mg",
            "dose_per_intake": "1 tablet",
            "frequency_per_day": 2,
            "times": ["08:00", "20:00"],
            "food_timing": "after_food",
            "duration_days": 30,
            "quantity_total": 60,
            "confidence": 0.94,
        },
        {
            "name": "Amlodipine",
            "strength": "5 mg",
            "dose_per_intake": "1 tablet",
            "frequency_per_day": 1,
            "times": ["08:00"],
            "food_timing": "any",
            "duration_days": 30,
            "quantity_total": 30,
            "confidence": 0.92,
        },
        {
            "name": "Atorvastatin",
            "strength": "10 mg",
            "dose_per_intake": "1 tablet",
            "frequency_per_day": 1,
            "times": ["21:00"],
            "food_timing": "after_food",
            "duration_days": 30,
            "quantity_total": 30,
            "confidence": 0.91,
        },
    ],
    [
        {
            "name": "Telmisartan",
            "strength": "40 mg",
            "dose_per_intake": "1 tablet",
            "frequency_per_day": 1,
            "times": ["08:00"],
            "food_timing": "before_food",
            "duration_days": 15,
            "quantity_total": 15,
            "confidence": 0.90,
        },
        {
            "name": "Pantoprazole",
            "strength": "40 mg",
            "dose_per_intake": "1 tablet",
            "frequency_per_day": 1,
            "times": ["07:30"],
            "food_timing": "before_food",
            "duration_days": 15,
            "quantity_total": 15,
            "confidence": 0.89,
        },
    ],
]


def get_mock_medicines(file_bytes: bytes = b"", mime_type: str = "") -> list[dict]:
    """Return realistic mock medicines deterministically based on input bytes."""
    if not file_bytes:
        return [dict(item) for item in MOCK_PRESCRIPTIONS[0]]
    index = sum(file_bytes[:64]) % len(MOCK_PRESCRIPTIONS)
    return [dict(item) for item in MOCK_PRESCRIPTIONS[index]]
