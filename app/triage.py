"""
Multilingual Language Detection & Deterministic Emergency Triage Guardrail.

Detects English, Hindi, Marathi, and Gujarati (both native scripts and common
romanized phrases) and immediately catches life-threatening emergency red flags
so the voice receptionist escalates to Indian emergency services (108 / 112)
before attempting normal appointment scheduling.
"""

from __future__ import annotations

import re
from typing import Dict, Optional, Tuple

SUPPORTED_LANGUAGES = {
    "en": {"label": "English", "twilio_locale": "en-IN"},
    "hi": {"label": "Hindi", "twilio_locale": "hi-IN"},
    "mr": {"label": "Marathi", "twilio_locale": "mr-IN"},
    "gu": {"label": "Gujarati", "twilio_locale": "gu-IN"},
}

EMERGENCY_PATTERNS = (
    # English
    r"\bchest\s*pain\b",
    r"\bheart\s*attack\b",
    r"\bcan'?t\s*breathe\b",
    r"\bdifficulty\s*breathing\b",
    r"\bshortness\s*of\s*breath\b",
    r"\bunconscious\b",
    r"\bpassed\s*out\b",
    r"\bsevere\s*bleeding\b",
    r"\bstroke\b",
    r"\bseizure\b",
    # Hindi (Devanagari & Romanized)
    r"सीने\s*में\s*दर्द",
    r"सांस\s*नहीं",
    r"बेहोश",
    r"\bseene\s*mein\s*dard\b",
    r"\bchhati\s*mein\s*dard\b",
    r"\bsaans\s*nahi\b",
    r"\bbehosh\b",
    # Marathi (Devanagari & Romanized)
    r"छातीत\s*दुख",
    r"श्वास\s*घेण्यास",
    r"बेशुद्ध",
    r"\bchhatit\s*dukht",
    r"\bbeshuddha\b",
    # Gujarati (Gujarati script & Romanized)
    r"છાતીમાં\s*દુખ",
    r"શ્વાસ\s*લેવામાં",
    r"બેભાન",
    r"\bchhatima\s*dukh",
    r"\bbebhan\b",
)

EMERGENCY_RESPONSES: Dict[str, str] = {
    "en": (
        "This sounds like a medical emergency. Please hang up right now and call 108 or 112 "
        "for an ambulance, or go immediately to the nearest emergency hospital. Do not wait for an appointment."
    ),
    "hi": (
        "यह मेडिकल इमरजेंसी लग रही है। कृपया अभी फोन रखें और तुरंत 108 या 112 पर एम्बुलेंस के लिए कॉल करें, "
        "या नजदीकी अस्पताल के इमरजेंसी वार्ड में जाएं। अपॉइंटमेंट का इंतज़ार न करें।"
    ),
    "mr": (
        "ही वैद्यकीय आणीबाणी वाटत आहे. कृपया आत्ताच फोन ठेवून तातडीने 108 किंवा 112 वर रुग्णवाहिकेसाठी कॉल करा, "
        "किंवा जवळच्या रुग्णालयाच्या इमर्जन्सी विभागात जा. अपॉइंटमेंटसाठी थांबू नका."
    ),
    "gu": (
        "આ મેડિકલ ઈમરજન્સી લાગે છે. કૃપા કરીને હમણાં જ ફોન મૂકીને તરત 108 અથવા 112 પર એમ્બ્યુલન્સ માટે કોલ કરો, "
        "અથવા નજીકની હોસ્પિટલના ઈમરજન્સી વિભાગમાં જાઓ. એપોઈન્ટમેન્ટની રાહ ન જોશો."
    ),
}

MARATHI_HINTS = ("मला", "आहे", "हवी", "करायची", "डॉक्टर", "उद्या", "आज", "नमस्कार", "mala", "aahe", "havi", "udya", "bhetaycha")
HINDI_HINTS = ("मुझे", "चाहिए", "बुक", "करनी", "कल", "नमस्ते", "mujhe", "chahiye", "kal", "namaste", "apna", "appointment chahiye")
GUJARATI_HINTS = ("મારે", "જોઈએ", "બુક", "નમસ્તે", "mare", "joiye", "aavti", "kale", "kem cho", "tame")


def detect_language(text: str, current_lang: str = "en") -> str:
    """Detects en / hi / mr / gu from Unicode scripts and common romanized markers."""
    raw = (text or "").strip()
    if not raw:
        return current_lang

    # Explicit language switch request
    low = raw.lower()
    if re.search(r"\b(gujarati|ગુજરાતી)\b", low):
        return "gu"
    if re.search(r"\b(marathi|मराठी)\b", low):
        return "mr"
    if re.search(r"\b(hindi|हिंदी|हिन्दी)\b", low):
        return "hi"
    if re.search(r"\b(english|in english)\b", low):
        return "en"

    # Gujarati Unicode block U+0A80..U+0AFF
    if any("\u0a80" <= ch <= "\u0aff" for ch in raw):
        return "gu"

    # Devanagari Unicode block U+0900..U+097F (distinguish Marathi vs Hindi)
    if any("\u0900" <= ch <= "\u097f" for ch in raw):
        if any(tok in raw for tok in MARATHI_HINTS) or "ळ" in raw:
            return "mr"
        return "hi"

    # Romanized language markers
    if any(tok in low for tok in GUJARATI_HINTS):
        return "gu"
    if any(tok in low for tok in MARATHI_HINTS):
        return "mr"
    if any(tok in low for tok in HINDI_HINTS):
        return "hi"

    return current_lang


def check_emergency(text: str, lang: str = "en") -> Tuple[bool, Optional[str]]:
    """Returns (is_emergency, localized_emergency_message)."""
    if not text:
        return False, None
    for pat in EMERGENCY_PATTERNS:
        if re.search(pat, text, flags=re.IGNORECASE):
            resolved_lang = detect_language(text, lang)
            return True, EMERGENCY_RESPONSES.get(resolved_lang, EMERGENCY_RESPONSES["en"])
    return False, None
