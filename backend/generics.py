"""Brand-to-generic lookup and duplicate-salt helper for CareLoop backend.

Disclaimer: Not a substitute for a doctor.
"""

from __future__ import annotations

import re

GENERIC_CATALOG: dict[str, dict[str, str | int]] = {
    "glycomet": {
        "generic_name": "Metformin Hydrochloride 500 mg",
        "salt": "Metformin HCl",
        "approx_savings_percent": 68,
    },
    "metformin": {
        "generic_name": "Metformin Hydrochloride 500 mg",
        "salt": "Metformin HCl",
        "approx_savings_percent": 65,
    },
    "glucophage": {
        "generic_name": "Metformin Hydrochloride 500 mg",
        "salt": "Metformin HCl",
        "approx_savings_percent": 70,
    },
    "stamlo": {
        "generic_name": "Amlodipine Besylate 5 mg",
        "salt": "Amlodipine",
        "approx_savings_percent": 72,
    },
    "amlodipine": {
        "generic_name": "Amlodipine Besylate 5 mg",
        "salt": "Amlodipine",
        "approx_savings_percent": 70,
    },
    "amlopres": {
        "generic_name": "Amlodipine Besylate 5 mg",
        "salt": "Amlodipine",
        "approx_savings_percent": 71,
    },
    "atorva": {
        "generic_name": "Atorvastatin Calcium 10 mg",
        "salt": "Atorvastatin",
        "approx_savings_percent": 74,
    },
    "atorvastatin": {
        "generic_name": "Atorvastatin Calcium 10 mg",
        "salt": "Atorvastatin",
        "approx_savings_percent": 72,
    },
    "lipitor": {
        "generic_name": "Atorvastatin Calcium 10 mg",
        "salt": "Atorvastatin",
        "approx_savings_percent": 78,
    },
    "rosuvas": {
        "generic_name": "Rosuvastatin Calcium 10 mg",
        "salt": "Rosuvastatin",
        "approx_savings_percent": 70,
    },
    "rosuvastatin": {
        "generic_name": "Rosuvastatin Calcium 10 mg",
        "salt": "Rosuvastatin",
        "approx_savings_percent": 68,
    },
    "crocin": {
        "generic_name": "Paracetamol 500 mg",
        "salt": "Paracetamol",
        "approx_savings_percent": 58,
    },
    "dolo": {
        "generic_name": "Paracetamol 650 mg",
        "salt": "Paracetamol",
        "approx_savings_percent": 55,
    },
    "calpol": {
        "generic_name": "Paracetamol 500 mg",
        "salt": "Paracetamol",
        "approx_savings_percent": 56,
    },
    "paracetamol": {
        "generic_name": "Paracetamol 500 mg",
        "salt": "Paracetamol",
        "approx_savings_percent": 55,
    },
    "ecosprin": {
        "generic_name": "Aspirin Gastro-Resistant 75 mg",
        "salt": "Acetylsalicylic Acid",
        "approx_savings_percent": 62,
    },
    "telma": {
        "generic_name": "Telmisartan 40 mg",
        "salt": "Telmisartan",
        "approx_savings_percent": 71,
    },
    "telmisartan": {
        "generic_name": "Telmisartan 40 mg",
        "salt": "Telmisartan",
        "approx_savings_percent": 68,
    },
    "pan": {
        "generic_name": "Pantoprazole 40 mg",
        "salt": "Pantoprazole",
        "approx_savings_percent": 67,
    },
    "pantoprazole": {
        "generic_name": "Pantoprazole 40 mg",
        "salt": "Pantoprazole",
        "approx_savings_percent": 65,
    },
    "pantocid": {
        "generic_name": "Pantoprazole 40 mg",
        "salt": "Pantoprazole",
        "approx_savings_percent": 66,
    },
    "augmentin": {
        "generic_name": "Amoxicillin + Clavulanic Acid 625 mg",
        "salt": "Amoxicillin",
        "approx_savings_percent": 64,
    },
    "amoxicillin": {
        "generic_name": "Amoxicillin 500 mg",
        "salt": "Amoxicillin",
        "approx_savings_percent": 62,
    },
    "thyronorm": {
        "generic_name": "Levothyroxine Sodium 50 mcg",
        "salt": "Levothyroxine",
        "approx_savings_percent": 52,
    },
    "eltroxin": {
        "generic_name": "Levothyroxine Sodium 50 mcg",
        "salt": "Levothyroxine",
        "approx_savings_percent": 54,
    },
    "levothyroxine": {
        "generic_name": "Levothyroxine Sodium 50 mcg",
        "salt": "Levothyroxine",
        "approx_savings_percent": 52,
    },
    "shelcal": {
        "generic_name": "Calcium Carbonate 500 mg + Vitamin D3",
        "salt": "Calcium Carbonate",
        "approx_savings_percent": 60,
    },
    "azithral": {
        "generic_name": "Azithromycin 500 mg",
        "salt": "Azithromycin",
        "approx_savings_percent": 61,
    },
    "clopivas": {
        "generic_name": "Clopidogrel 75 mg",
        "salt": "Clopidogrel",
        "approx_savings_percent": 69,
    },
    "januvia": {
        "generic_name": "Sitagliptin 100 mg",
        "salt": "Sitagliptin",
        "approx_savings_percent": 76,
    },
}


def lookup_generic(brand: str) -> dict[str, str | int] | None:
    """Return generic alternative info for a brand or salt query, or None."""
    query = str(brand or "").strip().lower()
    if not query:
        return None
    if query in GENERIC_CATALOG:
        return dict(GENERIC_CATALOG[query])

    base_token = re.split(r"[\s\-]+", query)[0]
    if base_token in GENERIC_CATALOG:
        return dict(GENERIC_CATALOG[base_token])

    for key, value in GENERIC_CATALOG.items():
        if key in query or query in key:
            return dict(value)
    return None


def resolve_salt(medicine_name: str) -> str:
    """Resolve canonical active salt/ingredient for duplicate-salt detection."""
    cleaned = str(medicine_name or "").strip()
    if not cleaned:
        return ""
    entry = lookup_generic(cleaned)
    if entry:
        return str(entry["salt"]).strip().lower()
    words = re.findall(r"[a-zA-Z]+", cleaned.lower())
    return words[0] if words else cleaned.lower()


def find_duplicate_salts(
    candidate_names: list[str], existing_names: list[str]
) -> list[dict[str, str]]:
    """Detect shared active ingredients within candidate_names or against existing_names."""
    seen: dict[str, tuple[str, str]] = {}
    for name in existing_names:
        salt = resolve_salt(name)
        if salt and salt not in seen:
            seen[salt] = (name, "existing")

    warnings: list[dict[str, str]] = []
    seen_warnings: set[tuple[str, str]] = set()
    for name in candidate_names:
        salt = resolve_salt(name)
        if not salt:
            continue
        if salt in seen:
            other_name, source = seen[salt]
            pair = tuple(sorted([name.lower(), other_name.lower()]))
            if pair not in seen_warnings:
                seen_warnings.add(pair)
                warnings.append(
                    {
                        "medicine": name,
                        "conflicts_with": other_name,
                        "salt": salt.title(),
                        "source": source,
                        "message": f"{name} shares active salt '{salt.title()}' with {other_name}. Please confirm with your doctor.",
                    }
                )
        else:
            seen[salt] = (name, "uploaded")
    return warnings
