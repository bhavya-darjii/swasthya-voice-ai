# Devpost Submission Kit — SwasthyaDesk (Twilio Voice AI Hackathon)

- **Project Name:** `SwasthyaDesk — Multilingual Clinic Voice AI Receptionist`
- **Track:** Track 1 — The Voice AI Agent
- **Tagline (<=120 chars):** `A 24/7 clinic phone receptionist on Twilio ConversationRelay speaking English, Hindi, Marathi, and Gujarati.`
- **Built With:** `twilio`, `twilio-conversationrelay`, `python`, `fastapi`, `google-gemini`, `websockets`, `sqlite`, `docker`
- **Deadline:** January 25, 2027 5:00 PM PT (January 26, 2027 6:30 AM IST)

---

## Inspiration
Small neighborhood polyclinics across India miss dozens of patient calls every day — during rush hours, lunch breaks, and after closing. Most callers in Mumbai and Western India don't want to fill out a web form in English; they want to pick up the phone and speak naturally in **Hindi, Marathi, Gujarati, or English** (and often switch mid-sentence).

## What It Does
**SwasthyaDesk** picks up incoming Twilio phone calls via **Twilio ConversationRelay**, detects whether the caller is speaking English, Hindi, Marathi, or Gujarati, checks live doctor availability in SQLite, prevents double-bookings, reads back the doctor, date, slot time, consultation fee, and confirmation code (`SW-XXXX`), and immediately updates a live clinic dashboard.

Crucially, a **deterministic emergency triage layer** runs *before* the LLM on every turn: if a caller describes chest pain, severe breathing trouble, fainting, or stroke symptoms in any of the 4 languages, SwasthyaDesk immediately interrupts normal scheduling and instructs them to call **108 / 112** for an ambulance.

## How We Built It
- **Twilio Voice & ConversationRelay:** `POST /twilio/voice` serves `<Connect><ConversationRelay>` TwiML pointing to a FastAPI WebSocket (`/ws/relay`) with barge-in (`interruptible="true"`) and DTMF (`0` for clinic address/hours).
- **Google Gemini (`gemini-2.5-flash`) with Function Calling:** Structured tool calls (`check_available_slots`, `book_appointment`, `lookup_appointments`, `cancel_appointment`, `get_clinic_info`) ensure the voice AI never hallucinates fake time slots or confirmation codes.
- **Deterministic SQLite Scheduler & Guardrails:** A partial unique SQLite index blocks concurrent double-booking, and a regex/script-aware triage guardrail enforces emergency escalation across Devanagari, Gujarati script, and romanized phrasing.
- **Judge-Friendly Dashboard & Outbound Call Trigger:** Includes both an instant browser simulator and a live `POST /api/outbound-call` endpoint so judges can receive a real phone call directly from the dashboard.

## Challenges We Ran Into
- Keeping spoken replies short and natural for phone TTS (preventing LLM markdown/bullets from being read aloud).
- Detecting Marathi vs. Hindi reliably when both share the Devanagari script, plus handling romanized Hinglish/Marathi/Gujarati speech transcriptions cleanly.
- Making sure emergency triage never depends on LLM latency or temperature.

## Accomplishments We're Proud Of
- Seamless live switching across **4 Indian languages** (English, Hindi, Marathi, Gujarati) inside one real phone call.
- Zero-hallucination slot locking backed by automated unit and WebSocket integration tests.
- Clean open-source architecture ready to deploy in a single Docker container.

## What's Next
- Automated WhatsApp/SMS confirmation receipts via Twilio Messaging after every booked call.
- Clinic-customizable doctor rosters and Google Calendar sync for small clinics.
