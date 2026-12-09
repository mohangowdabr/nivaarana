"""12-language support for patient reminders and reply interpretation.

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import re

from ai.api import interpret_reply

SUPPORTED_LANGUAGES: list[dict[str, str]] = [
    {"code": "en", "label": "English", "locale": "en-IN"},
    {"code": "hi", "label": "Hindi (हिन्दी)", "locale": "hi-IN"},
    {"code": "kn", "label": "Kannada (ಕನ್ನಡ)", "locale": "kn-IN"},
    {"code": "ta", "label": "Tamil (தமிழ்)", "locale": "ta-IN"},
    {"code": "te", "label": "Telugu (తెలుగు)", "locale": "te-IN"},
    {"code": "ml", "label": "Malayalam (മലയാളം)", "locale": "ml-IN"},
    {"code": "mr", "label": "Marathi (मराठी)", "locale": "mr-IN"},
    {"code": "bn", "label": "Bengali (বাংলা)", "locale": "bn-IN"},
    {"code": "gu", "label": "Gujarati (ગુજરાતી)", "locale": "gu-IN"},
    {"code": "pa", "label": "Punjabi (ਪੰਜਾਬੀ)", "locale": "pa-IN"},
    {"code": "or", "label": "Odia (ଓଡ଼ିଆ)", "locale": "or-IN"},
    {"code": "ur", "label": "Urdu (اردو)", "locale": "ur-IN"},
]

EXTRA_TAKEN_TERMS = (
    # Tamil / Telugu / Malayalam / Marathi / Bengali / Gujarati / Punjabi / Odia / Urdu
    "saapten", "saptachu", "eduthen", "aam", "தின்றுவிட்டேன்", "எடுத்தேன்",
    "vesukunna", "tinnanu", "chesanu", "అవును", "వేసుకున్నాను",
    "kazhichu", "eduthu", "കഴിച്ചു", "എടുത്തു",
    "ghetli", "khalli", "ho", "घेतली", "खाल्ली",
    "kheyechi", "niyechi", "হ্যাঁ", "খেয়েছি",
    "lidhi", "khadhi", "હા", "લીધી",
    "kha layi", "le layi", "ਹਾਂ", "ਲੈ ਲਈ",
    "khaichi", "neichi", "ହଁ",
    "le liya", "kha liya", "جی ہاں", "لے لیا",
)

EXTRA_LATER_TERMS = (
    "appram", "appuram", "pinne", "taruvata", "tarvata", "nantar", "pore",
    "pachhi", "baadch", "baad mein", "பிறகு", "తర్వాత", "പിന്നെ",
    "नंतर", "পরে", "પછી", "ਬਾਅਦ", "ପରେ", "بعد میں",
)

EXTRA_SKIPPED_TERMS = (
    "venda", "illai", "vaddu", "ledu", "vendaam", "nako", "nahin", "na",
    "nathi", "nai", "வேண்டாம்", "వద్దు", "വേണ്ട", "नको", "না", "નહીં", "ਨਹੀਂ", "ନା", "نہیں",
)

EXTRA_UNWELL_TERMS = (
    "udambu sari illai", "mayakkam", "balahinam", "baagoledu", "neerasam",
    "sukh nahi", "tabiyet thik nahi", "bhal lagche na", "tabiyat kharab",
    "உடம்பு சரியில்லை", "బాగోలేదు", "സുഖമില്ല", "बरे वाटत नाही",
    "শরীর খারাপ", "તબિયત ખરાબ", "ਤਬੀਅਤ ਖਰਾਬ", "ଦେହ ଭଲ ନାହିଁ", "طبیعت خراب",
)


def interpret_multilingual_reply(text: str, language: str = "en") -> str:
    """Interpret keypad digits and 12-language replies into taken|skipped|later|unwell|unclear."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return "unclear"

    # Keypad digit shortcuts (1=taken, 2=later, 3=skipped, 9=unwell)
    first_digit = re.match(r"^\s*([1239])\b", cleaned)
    if first_digit:
        return {"1": "taken", "2": "later", "3": "skipped", "9": "unwell"}[first_digit.group(1)]

    # Fast deterministic rules across EN/HI/KN + extra 9 Indian languages
    from ai.interpreter import rule_based_interpret

    rule = rule_based_interpret(cleaned)
    if rule != "unclear":
        return rule

    low = cleaned.lower()
    if any(t in low or t in cleaned for t in EXTRA_UNWELL_TERMS):
        return "unwell"
    if any(t in low or t in cleaned for t in EXTRA_LATER_TERMS):
        return "later"
    if any(t in low or t in cleaned for t in EXTRA_SKIPPED_TERMS):
        return "skipped"
    if any(t in low or t in cleaned for t in EXTRA_TAKEN_TERMS):
        return "taken"

    # LLM fallback only when unclear across all 12-language rule tables
    return interpret_reply(cleaned, language)
