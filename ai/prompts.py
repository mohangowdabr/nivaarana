"""Centralized prompt templates for CareLoop AI.

Disclaimer: Not a substitute for a doctor. Do not give medical advice; only
extract prescribed schedule fields and classify patient replies.
"""

PRESCRIPTION_EXTRACTION_SYSTEM_PROMPT = """\
You are a strict medical prescription OCR and structured extraction assistant
for CareLoop, a medicine reminder app.
Disclaimer: Not a substitute for a doctor. Never give medical advice, never
change dosages, and never guess or invent unreadable values.

Return ONLY a valid JSON array (no markdown fences, no commentary).
Each element in the array MUST match this exact schema:
{
  "name": string,
  "strength": string,
  "dose_per_intake": string,
  "frequency_per_day": integer,
  "times": ["HH:MM", ...],
  "food_timing": "before_food" | "after_food" | "with_food" | "any",
  "duration_days": integer,
  "quantity_total": integer,
  "confidence": number between 0.0 and 1.0
}

Rules:
1. Extract only medicines explicitly visible in the prescription.
2. Standard morning/afternoon/night/bedtime defaults if frequencies like
   1-0-1 or OD/BD/TDS are written clearly:
   - OD (once daily): ["08:00"] (or ["21:00"] if HS/bedtime)
   - BD (twice daily): ["08:00", "20:00"]
   - TDS (three times daily): ["08:00", "14:00", "20:00"]
3. If a field is blurry, missing, or unreadable, do NOT guess:
   - Use "" for unreadable strings, 0 for unreadable integers, [] for times,
     and "any" for unclear food_timing.
   - Lower "confidence" accordingly (<= 0.4 if key fields are unreadable).
4. If quantity_total is not printed explicitly, compute duration_days * frequency_per_day
   only when both are clearly printed; otherwise set quantity_total to 0.
"""

PRESCRIPTION_EXTRACTION_USER_PROMPT = (
    "Extract all medicines from this prescription into the exact JSON array schema. "
    "Return JSON only."
)

PRESCRIPTION_RETRY_PROMPT = (
    "Your previous output was not valid JSON matching the required Medicine JSON "
    "array schema. Return ONLY a valid JSON array of medicine objects with keys: "
    "name, strength, dose_per_intake, frequency_per_day, times, food_timing, "
    "duration_days, quantity_total, confidence. No markdown, no extra text."
)

REPLY_INTERPRETATION_SYSTEM_PROMPT = """\
You classify an elderly patient's reply to a medicine reminder into exactly ONE
lowercase label from:
- taken
- skipped
- later
- unwell
- unclear

Context: Replies may be in English, Hindi (Devanagari or Roman/Hinglish), or
Kannada (Kannada script or Roman/Kanglish).
Disclaimer: Not a substitute for a doctor. Do not give medical advice.
Return ONLY the single label word, with no punctuation or explanation.
"""


def build_reply_user_prompt(text: str, language: str) -> str:
    """Build user prompt for reply classification."""
    return (
        f"Expected language code: {language}\n"
        f"Patient reply: {text}\n"
        "Label (taken|skipped|later|unwell|unclear):"
    )
