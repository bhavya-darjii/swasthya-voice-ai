"""
Multilingual Voice AI Receptionist Orchestrator (Gemini + Deterministic Fallback).

Speaks English, Hindi, Marathi, and Gujarati naturally over phone calls, uses
strict tool calls against ClinicDatabase for every slot check/booking/cancellation,
enforces mandatory emergency triage first, and keeps replies concise for spoken TTS.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from app.clinic_db import ClinicDatabase
from app.config import Settings
from app.triage import SUPPORTED_LANGUAGES, check_emergency, detect_language


def build_system_prompt(settings: Settings) -> str:
    return f"""You are SwasthyaDesk, the warm, calm phone receptionist for {settings.clinic_name}.
Address: {settings.clinic_address}. Hours: {settings.clinic_hours}.

STRICT VOICE & LANGUAGE RULES:
1. You speak English, Hindi (हिंदी), Marathi (मराठी), and Gujarati (ગુજરાતી) fluently. ALWAYS reply in the exact language the caller just spoke (switch seamlessly if they switch mid-call).
2. Keep every spoken turn crisp and natural for phone audio (1 to 3 short sentences, zero markdown, zero bullet lists, zero emojis).
3. NEVER give medical diagnoses or prescribe medicine. If a caller mentions chest pain, breathing trouble, fainting, stroke, or severe bleeding, tell them immediately to hang up and call 108 or 112.
4. ALWAYS use the clinic tools to check real slot availability before promising a time, and before booking ask for: patient name, preferred specialty/doctor, date, and slot time.
5. After booking, clearly read back the doctor name, date, time slot, consultation fee in INR, and the confirmation code (e.g., SW-1234) in the caller's language.
"""


class VoiceReceptionistAgent:
    def __init__(self, db: ClinicDatabase, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self._genai_client: Optional[Any] = None

        if settings.has_gemini:
            try:
                from google import genai

                self._genai_client = genai.Client(api_key=settings.gemini_api_key)
            except Exception:
                self._genai_client = None

    def get_or_create_session(self, call_sid: str, caller_phone: str = "unknown") -> Dict[str, Any]:
        if call_sid not in self._sessions:
            self._sessions[call_sid] = {
                "call_sid": call_sid,
                "caller_phone": caller_phone,
                "language": "en",
                "history": [],
                "pending_specialty": None,
                "pending_date": None,
                "pending_slot": None,
                "pending_name": None,
            }
        return self._sessions[call_sid]

    def handle_utterance(self, call_sid: str, caller_phone: str, user_text: str) -> Dict[str, Any]:
        session = self.get_or_create_session(call_sid, caller_phone)
        lang = detect_language(user_text, session["language"])
        session["language"] = lang

        # 1. Deterministic emergency guardrail ALWAYS runs before the LLM
        is_emergency, emergency_msg = check_emergency(user_text, lang)
        self.db.log_call_event(call_sid, caller_phone, "caller", lang, user_text, is_emergency=is_emergency)
        if is_emergency and emergency_msg:
            self.db.log_call_event(call_sid, caller_phone, "assistant", lang, emergency_msg, is_emergency=True)
            return {
                "reply": emergency_msg,
                "language": lang,
                "twilio_locale": SUPPORTED_LANGUAGES[lang]["twilio_locale"],
                "is_emergency": True,
                "mode": "emergency_guardrail",
            }

        # 2. Gemini with live function calling (when GEMINI_API_KEY is configured)
        if self._genai_client is not None:
            try:
                reply = self._run_gemini_turn(session, user_text)
                self.db.log_call_event(call_sid, caller_phone, "assistant", session["language"], reply)
                return {
                    "reply": reply,
                    "language": session["language"],
                    "twilio_locale": SUPPORTED_LANGUAGES[session["language"]]["twilio_locale"],
                    "is_emergency": False,
                    "mode": "gemini",
                }
            except Exception as exc:
                # Fall back cleanly so calls never drop on transient LLM quota/network errors
                fallback = self._run_deterministic_fallback(session, user_text)
                self.db.log_call_event(call_sid, caller_phone, "assistant", session["language"], fallback)
                return {
                    "reply": fallback,
                    "language": session["language"],
                    "twilio_locale": SUPPORTED_LANGUAGES[session["language"]]["twilio_locale"],
                    "is_emergency": False,
                    "mode": f"fallback_after_error:{type(exc).__name__}",
                }

        # 3. Deterministic multilingual fallback (works offline for local demos & automated tests)
        reply = self._run_deterministic_fallback(session, user_text)
        self.db.log_call_event(call_sid, caller_phone, "assistant", session["language"], reply)
        return {
            "reply": reply,
            "language": session["language"],
            "twilio_locale": SUPPORTED_LANGUAGES[session["language"]]["twilio_locale"],
            "is_emergency": False,
            "mode": "deterministic_local",
        }

    def _run_gemini_turn(self, session: Dict[str, Any], user_text: str) -> str:
        from google.genai import types

        caller_phone = session["caller_phone"]
        lang = session["language"]

        def check_available_slots(specialty: str = "", visit_date: str = "tomorrow") -> dict:
            """Check available appointment slots for a clinic specialty or doctor on a date."""
            return self.db.check_available_slots(specialty=specialty or None, visit_date=visit_date)

        def book_appointment(
            patient_name: str,
            visit_date: str,
            slot_time: str,
            specialty: str = "General Physician",
            reason: str = "Consultation",
        ) -> dict:
            """Book and confirm a clinic appointment slot and return the confirmation code."""
            return self.db.book_appointment(
                patient_name=patient_name,
                caller_phone=caller_phone,
                visit_date=visit_date,
                slot_time=slot_time,
                specialty=specialty,
                reason=reason,
                language=lang,
            )

        def lookup_appointments(confirmation_code: str = "") -> dict:
            """Look up confirmed clinic bookings by confirmation code or caller phone."""
            rows = self.db.lookup_appointments(
                confirmation_code=confirmation_code or None,
                caller_phone=None if confirmation_code else caller_phone,
            )
            return {"appointments": rows}

        def cancel_appointment(confirmation_code: str) -> dict:
            """Cancel an existing confirmed appointment by its SW-XXXX confirmation code."""
            return self.db.cancel_appointment(confirmation_code)

        def get_clinic_info() -> dict:
            """Return clinic address, hours, and doctor directory."""
            return {
                "clinic_name": self.settings.clinic_name,
                "address": self.settings.clinic_address,
                "hours": self.settings.clinic_hours,
                "doctors": self.db.list_doctors(),
            }

        session["history"].append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))
        config = types.GenerateContentConfig(
            system_instruction=build_system_prompt(self.settings),
            tools=[check_available_slots, book_appointment, lookup_appointments, cancel_appointment, get_clinic_info],
            temperature=0.3,
        )
        response = self._genai_client.models.generate_content(
            model=self.settings.gemini_model,
            contents=session["history"],
            config=config,
        )
        reply_text = (response.text or "").strip()
        if not reply_text:
            reply_text = "Could you please repeat that? I can help you check slots or book an appointment."
        # Strip any accidental markdown for clean TTS
        reply_text = re.sub(r"[*_`#]", "", reply_text)
        session["history"].append(types.Content(role="model", parts=[types.Part.from_text(text=reply_text)]))
        return reply_text

    def _run_deterministic_fallback(self, session: Dict[str, Any], user_text: str) -> str:
        """Offline multilingual receptionist flow so local demos and tests work without API keys."""
        low = user_text.lower()
        lang = session["language"]

        # Cancel flow
        code_match = re.search(r"\b(SW-\d{4})\b", user_text, flags=re.IGNORECASE)
        if any(k in low for k in ("cancel", "रद्द", "कॅन्सल", "રદ")) and code_match:
            res = self.db.cancel_appointment(code_match.group(1))
            if res["ok"]:
                return {
                    "en": f"Your appointment {res['confirmation_code']} has been cancelled.",
                    "hi": f"आपका अपॉइंटमेंट {res['confirmation_code']} रद्द कर दिया गया है।",
                    "mr": f"तुमची अपॉइंटमेंट {res['confirmation_code']} रद्द केली आहे.",
                    "gu": f"તમારી એપોઈન્ટમેન્ટ {res['confirmation_code']} રદ કરવામાં આવી છે.",
                }[lang]
            return res["error"]

        # Extract specialty, date, slot, and name from conversational cues
        for spec in ("pediatrics", "cardiology", "orthopedics", "general physician"):
            if spec.split()[0] in low:
                session["pending_specialty"] = spec.title()
        if any(k in low for k in ("child", "bacha", "बच्चे", "बाल", "બાળક")):
            session["pending_specialty"] = "Pediatrics"
        elif any(k in low for k in ("heart", "दिल", "हृदय", "હૃદય")):
            session["pending_specialty"] = "Cardiology"
        elif any(k in low for k in ("bone", "knee", "घुटने", "हाड", "હાડકા")):
            session["pending_specialty"] = "Orthopedics"

        if any(k in low for k in ("today", "aaj", "आज", "આજે")):
            session["pending_date"] = self.db.resolve_date("today")
        elif any(k in low for k in ("tomorrow", "kal", "कल", "उद्या", "udya", "આવતીકાલે", "kale")):
            session["pending_date"] = self.db.resolve_date("tomorrow")
        else:
            iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", user_text)
            if iso:
                session["pending_date"] = iso.group(1)

        time_match = re.search(r"\b(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\b", low)
        if time_match and (":" in time_match.group(1) or "am" in time_match.group(1) or "pm" in time_match.group(1)):
            session["pending_slot"] = time_match.group(1)

        name_match = re.search(r"(?:my name is|i am|this is|मेरा नाम|माझे नाव|મારું નામ)\s+([A-Za-z\u0900-\u097F\u0A80-\u0AFF]+(?:\s+[A-Za-z\u0900-\u097F\u0A80-\u0AFF]+)?)", user_text, flags=re.IGNORECASE)
        if name_match:
            session["pending_name"] = name_match.group(1).strip()

        # If we have name + date + slot, book immediately!
        if session["pending_name"] and session["pending_date"] and session["pending_slot"]:
            res = self.db.book_appointment(
                patient_name=session["pending_name"],
                caller_phone=session["caller_phone"],
                visit_date=session["pending_date"],
                slot_time=session["pending_slot"],
                specialty=session["pending_specialty"] or "General Physician",
                language=lang,
            )
            if res["ok"]:
                session["pending_slot"] = None
                return {
                    "en": f"Confirmed for {res['patient_name']} with {res['doctor_name']} ({res['specialty']}) on {res['visit_date']} at {res['slot_time']}. Fee is {res['fee_inr']} rupees, and your code is {res['confirmation_code']}.",
                    "hi": f"{res['patient_name']} जी, {res['doctor_name']} के साथ {res['visit_date']} को {res['slot_time']} बजे अपॉइंटमेंट बुक हो गई है। फीस {res['fee_inr']} रुपये है और आपका कोड {res['confirmation_code']} है।",
                    "mr": f"{res['patient_name']}, {res['doctor_name']} यांच्यासोबत {res['visit_date']} रोजी {res['slot_time']} वाजता अपॉइंटमेंट कन्फर्म झाली आहे. फी {res['fee_inr']} रुपये असून तुमचा कोड {res['confirmation_code']} आहे.",
                    "gu": f"{res['patient_name']}, {res['doctor_name']} સાથે {res['visit_date']} ના રોજ {res['slot_time']} વાગ્યે એપોઈન્ટમેન્ટ કન્ફર્મ થઈ ગઈ છે. ફી {res['fee_inr']} રૂપિયા છે અને તમારો કોડ {res['confirmation_code']} છે.",
                }[lang]
            alts = ", ".join(res.get("alternative_slots", [])[:3])
            return f"{res['error']} Available times: {alts}." if alts else res["error"]

        # Otherwise check available slots and ask for missing booking details
        avail = self.db.check_available_slots(specialty=session["pending_specialty"], visit_date=session["pending_date"] or "tomorrow")
        doc = avail["doctors"][0]
        slots_str = ", ".join(doc["available_slots"][:4])
        return {
            "en": f"Welcome to {self.settings.clinic_name}. {doc['doctor_name']} ({doc['specialty']}) has slots on {avail['visit_date']} at {slots_str}. Please share your name and preferred time to confirm.",
            "hi": f"{self.settings.clinic_name} में आपका स्वागत है। {doc['doctor_name']} के पास {avail['visit_date']} को {slots_str} बजे स्लॉट उपलब्ध हैं। बुक करने के लिए कृपया अपना नाम और समय बताएं।",
            "mr": f"{self.settings.clinic_name} मध्ये तुमचे स्वागत आहे. {doc['doctor_name']} यांच्याकडे {avail['visit_date']} रोजी {slots_str} वाजता वेळ उपलब्ध आहे. बुक करण्यासाठी कृपया तुमचे नाव आणि वेळ सांगा.",
            "gu": f"{self.settings.clinic_name} માં તમારું સ્વાગત છે. {doc['doctor_name']} પાસે {avail['visit_date']} ના રોજ {slots_str} વાગ્યે સ્લોટ ઉપલબ્ધ છે. બુક કરવા માટે કૃપા કરીને તમારું નામ અને સમય જણાવો.",
        }[lang]
