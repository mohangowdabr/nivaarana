"""Multilingual patient reply interpreter (English, Hindi, Kannada + transliterated).

Uses deterministic keyword/phrase rules first, falling back to the LLM only
when ambiguous and LLM_API_KEY is configured.

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import logging
import re

from ai.llm_client import call_llm, get_llm_api_key
from ai.prompts import REPLY_INTERPRETATION_SYSTEM_PROMPT, build_reply_user_prompt

logger = logging.getLogger(__name__)

VALID_LABELS = ("taken", "skipped", "later", "unwell", "unclear")

# Safety-first order: unwell is checked first so symptoms are never swallowed
# by taken/skipped words in the same reply.
UNWELL_ASCII_PHRASES = (
    "not feeling well",
    "feel sick",
    "feeling sick",
    "feeling dizzy",
    "feel dizzy",
    "chest pain",
    "trouble breathing",
    "shortness of breath",
    "side effect",
    "tabiyat kharab",
    "tabiyat theek nahi",
    "tabiyat thik nahi",
    "tabiyat sahi nahi",
    "chakkar aa",
    "sar dard",
    "pet dard",
    "bura lag",
    "ushar illa",
    "hushar illa",
    "arogya sari illa",
    "tale suttu",
    "tale novu",
    "hotte novu",
)

UNWELL_ASCII_WORDS = (
    "unwell",
    "sick",
    "dizzy",
    "dizziness",
    "nausea",
    "nauseous",
    "vomit",
    "vomiting",
    "fever",
    "pain",
    "headache",
    "weak",
    "weakness",
    "faint",
    "chakkar",
    "bukhar",
    "bukhaar",
    "dard",
    "ulti",
    "ghabrahat",
    "kamzori",
    "bechain",
    "usharilla",
    "husharilla",
    "jvara",
    "jwara",
    "vaanti",
    "vanti",
    "novu",
    "sustu",
)

UNWELL_UNICODE_TERMS = (
    # Hindi (Devanagari)
    "तबीयत खराब",
    "तबीयत ठीक नहीं",
    "चक्कर",
    "बुखार",
    "दर्द",
    "उल्टी",
    "घबराहट",
    "कमजोरी",
    "अस्वस्थ",
    "बीमार",
    # Kannada
    "ಹುಷಾರಿಲ್ಲ",
    "ಆರೋಗ್ಯ ಸರಿ ಇಲ್ಲ",
    "ತಲೆ ಸುತ್ತು",
    "ತಲೆ ಸುತ್ತುತ್ತಿದೆ",
    "ವಾಂತಿ",
    "ಜ್ವರ",
    "ನೋವು",
    "ಸುಸ್ತು",
    "ಅಸ್ವಸ್ಥ",
)

LATER_ASCII_PHRASES = (
    "not yet",
    "in a bit",
    "in a while",
    "after sometime",
    "after some time",
    "after lunch",
    "after dinner",
    "after food",
    "after eating",
    "remind me",
    "remind later",
    "take later",
    "will take",
    "baad mein",
    "baad me",
    "thodi der",
    "abhi nahi",
    "abhi nhi",
    "khane ke baad",
    "khaane ke baad",
    "kuch der",
    "swalpa hottu",
    "swalpa samaya",
    "innu illa",
    "oota aadmele",
    "oota admele",
    "tindi aadmele",
)

LATER_ASCII_WORDS = (
    "later",
    "soon",
    "wait",
    "evening",
    "tonight",
    "tomorrow",
    "baad",
    "ruko",
    "aamele",
    "amele",
    "nantara",
    "nannantara",
)

LATER_UNICODE_TERMS = (
    # Hindi
    "बाद में",
    "थोड़ी देर",
    "कुछ देर",
    "अभी नहीं",
    "रुको",
    "खाने के बाद",
    "शाम को",
    # Kannada
    "ಆಮೇಲೆ",
    "ನಂತರ",
    "ಸ್ವಲ್ಪ ಹೊತ್ತು",
    "ಇನ್ನು ಇಲ್ಲ",
    "ಊಟ ಆದ್ಮೇಲೆ",
    "ಊಟದ ನಂತರ",
)

SKIPPED_ASCII_PHRASES = (
    "not taken",
    "not taking",
    "did not take",
    "didn't take",
    "didnt take",
    "haven't taken",
    "havent taken",
    "won't take",
    "wont take",
    "out of stock",
    "ran out",
    "nahi li",
    "nahi liya",
    "nahi khayi",
    "nahi khaya",
    "nhi li",
    "nhi liya",
    "mat do",
    "nahi lena",
    "chhod diya",
    "chhor diya",
    "bhool gaya",
    "bhool gayi",
    "bhul gaya",
    "bhul gayi",
    "tegedukondilla",
    "tagondilla",
    "tegedukolluvudilla",
    "tagollalla",
    "beda bidi",
)

SKIPPED_ASCII_WORDS = (
    "skip",
    "skipped",
    "skipping",
    "missed",
    "miss",
    "forgot",
    "forget",
    "no",
    "nope",
    "nah",
    "refuse",
    "nahi",
    "nhi",
    "mat",
    "beda",
    "illa",
    "marete",
    "bitte",
)

SKIPPED_UNICODE_TERMS = (
    # Hindi
    "नहीं ली",
    "नहीं लिया",
    "नहीं खाया",
    "नहीं खाई",
    "नहीं",
    "छोड़ दिया",
    "भूल गया",
    "भूल गई",
    "मना",
    # Kannada
    "ತೆಗೆದುಕೊಂಡಿಲ್ಲ",
    "ತಗೊಂಡಿಲ್ಲ",
    "ಬೇಡ",
    "ಇಲ್ಲ",
    "ಮರೆತೆ",
    "ಮರೆತಿದ್ದೇನೆ",
    "ಬಿಟ್ಟೆ",
)

TAKEN_ASCII_PHRASES = (
    "had it",
    "took it",
    "just took",
    "already took",
    "done taking",
    "le liya",
    "le li",
    "kha liya",
    "kha li",
    "khaa liya",
    "ho gaya",
    "ho gya",
    "haan ji",
    "han ji",
    "theek hai",
    "thik hai",
    "aaytu bidi",
)

TAKEN_ASCII_WORDS = (
    "taken",
    "took",
    "yes",
    "yep",
    "yeah",
    "done",
    "ok",
    "okay",
    "swallowed",
    "completed",
    "liya",
    "li",
    "haan",
    "han",
    "ha",
    "ji",
    "tegedukonde",
    "tagonde",
    "nungide",
    "howdu",
    "haudu",
    "houdu",
    "aaytu",
    "aytu",
    "aaythu",
    "aythu",
    "sari",
)

TAKEN_UNICODE_TERMS = (
    # Hindi
    "ले लिया",
    "ले ली",
    "खा लिया",
    "खा ली",
    "लिया",
    "ली",
    "हाँ",
    "हां",
    "जी",
    "हो गया",
    "ठीक है",
    # Kannada
    "ತೆಗೆದುಕೊಂಡೆ",
    "ತಗೊಂಡೆ",
    "ನುಂಗಿದೆ",
    "ಹೌದು",
    "ಆಯ್ತು",
    "ಆಯಿತು",
    "ಸರಿ",
)


def _contains_any_phrase(normalized: str, phrases: tuple[str, ...]) -> bool:
    return any(phrase in normalized for phrase in phrases)


def _contains_any_ascii_word(normalized: str, words: tuple[str, ...]) -> bool:
    for word in words:
        if re.search(rf"\b{re.escape(word)}\b", normalized):
            return True
    return False


def _contains_any_unicode(text: str, terms: tuple[str, ...]) -> bool:
    return any(term in text for term in terms)


def rule_based_interpret(text: str) -> str:
    """Classify reply with deterministic keyword/phrase rules."""
    if not text or not text.strip():
        return "unclear"

    cleaned = re.sub(r"\s+", " ", text.strip())
    normalized = re.sub(r"[^\w\s']", " ", cleaned.lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()

    # 1. Check unwell first for patient safety.
    if (
        _contains_any_unicode(cleaned, UNWELL_UNICODE_TERMS)
        or _contains_any_phrase(normalized, UNWELL_ASCII_PHRASES)
        or _contains_any_ascii_word(normalized, UNWELL_ASCII_WORDS)
    ):
        return "unwell"

    # 2. Check later before skipped so "not yet" / "abhi nahi, baad mein" -> later.
    if (
        _contains_any_unicode(cleaned, LATER_UNICODE_TERMS)
        or _contains_any_phrase(normalized, LATER_ASCII_PHRASES)
        or _contains_any_ascii_word(normalized, LATER_ASCII_WORDS)
    ):
        return "later"

    # 3. Check skipped / negations before taken so "nahi li" / "not taken" -> skipped.
    if (
        _contains_any_unicode(cleaned, SKIPPED_UNICODE_TERMS)
        or _contains_any_phrase(normalized, SKIPPED_ASCII_PHRASES)
        or _contains_any_ascii_word(normalized, SKIPPED_ASCII_WORDS)
    ):
        return "skipped"

    # 4. Check taken.
    if (
        _contains_any_unicode(cleaned, TAKEN_UNICODE_TERMS)
        or _contains_any_phrase(normalized, TAKEN_ASCII_PHRASES)
        or _contains_any_ascii_word(normalized, TAKEN_ASCII_WORDS)
    ):
        return "taken"

    return "unclear"


def interpret_reply(text: str, language: str) -> str:
    """Interpret a patient reply into taken|skipped|later|unwell|unclear.

    Applies keyword/phrase rules first; falls back to the LLM only if unclear
    and LLM_API_KEY is available.
    """
    if not isinstance(text, str) or not text.strip():
        return "unclear"

    rule_label = rule_based_interpret(text)
    if rule_label != "unclear":
        return rule_label

    if not get_llm_api_key():
        logger.info("Reply unclear under rules and LLM_API_KEY is missing; returning 'unclear'.")
        return "unclear"

    lang_code = (language or "en").strip() or "en"
    try:
        raw = call_llm(
            system_prompt=REPLY_INTERPRETATION_SYSTEM_PROMPT,
            user_prompt=build_reply_user_prompt(text.strip(), lang_code),
            timeout=20,
        )
        candidate = raw.strip().lower().strip(".\"'` ")
        for label in VALID_LABELS:
            if candidate == label or re.search(rf"\b{label}\b", candidate):
                return label
        logger.warning("LLM returned unexpected reply label %r; returning 'unclear'.", raw)
        return "unclear"
    except Exception as exc:
        logger.warning("LLM reply interpretation failed (%s); returning 'unclear'.", exc)
        return "unclear"
