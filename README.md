# SwasthyaDesk — Multilingual Indian Clinic Voice AI Receptionist

**Twilio Voice AI Hackathon (Track 1: The Voice AI Agent)**  
An open-source, real-time phone receptionist built with **Twilio ConversationRelay**, **FastAPI**, **Google Gemini**, and **SQLite** that answers clinic phone calls naturally in **English, Hindi (हिंदी), Marathi (मराठी), and Gujarati (ગુજરાતી)** — checking live doctor slots, booking appointments with collision-proof confirmation codes, and enforcing deterministic emergency triage (`108 / 112`).

---

## Architecture

```text
Caller Phone (EN / HI / MR / GU)
       │
       ▼
Twilio Voice Number ──► POST /twilio/voice ──► <Connect><ConversationRelay url="wss://.../ws/relay" /></Connect>
                                                       │
                                                       ▼ (WebSocket JSON: setup / prompt / interrupt / dtmf)
                                              FastAPI /ws/relay
                                                       │
                             ┌─────────────────────────┴─────────────────────────┐
                             ▼                                                   ▼
            Deterministic Emergency Guardrail                       Google Gemini (gemini-2.5-flash)
        (EN/HI/MR/GU red flags -> immediate 108/112)               + Function Calling Tools (check/book/cancel)
                                                                                 │
                                                                                 ▼
                                                                   SQLite Clinic Scheduler
                                                           (unique active slot lock + SW-XXXX codes)
                                                                                 │
                                                                                 ▼
                                                            Live Clinic Dashboard + Outbound Judge Test Call
```

---

## Key Features

- **4-Language Seamless Switching:** Responds naturally in English, Hindi, Marathi, and Gujarati — including mid-call language switching and localized TTS locales (`en-IN`, `hi-IN`, `mr-IN`, `gu-IN`).
- **Twilio ConversationRelay Native:** Low-latency bidirectional WebSocket handling `setup`, `prompt`, caller `interrupt` (barge-in), and `dtmf` keypad shortcuts.
- **Deterministic Emergency Triage Guardrail:** Intercepts chest pain, breathing distress, stroke, seizure, or fainting symptoms in all 4 languages *before* the LLM runs and directs callers to `108 / 112`.
- **Collision-Proof SQLite Booking Engine:** Enforces a partial `UNIQUE` index on `(doctor_id, visit_date, slot_time) WHERE status = 'confirmed'` so two concurrent callers can never double-book the same slot.
- **Live Clinic Dashboard & Browser Call Simulator (`GET /`):** View live confirmed bookings, test all 4 languages locally without a phone bill, and trigger live outbound Twilio calls (`POST /api/outbound-call`) for judge verification.

---

## Quickstart (Local)

```bash
cp .env.example .env
# Add GEMINI_API_KEY and Twilio credentials (or leave blank to test offline simulator mode)

pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000` for the Live Clinic Dashboard & Multilingual Simulator.

## Connecting a Live Twilio Number (1-Click WebSocket Deploy)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/bhavya-darjii/swasthya-voice-ai)

1. Click **Deploy to Render** above (or import `bhavya-darjii/swasthya-voice-ai` in Railway / Cloud Run, or run `ngrok http 8000` locally) so `/ws/relay` gets persistent HTTPS/WSS WebSockets.
2. Add your `GEMINI_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, and `PUBLIC_HOST` (e.g. `swasthya-voice-ai.onrender.com`) in the host's Environment Variables.
3. In the **Twilio Console → Phone Numbers → Active Numbers**, set **"A call comes in"** webhook to:
   - `https://<your-public-host>/twilio/voice` (`HTTP POST`)
4. Call your Twilio number and speak in English, Hindi, Marathi, or Gujarati — or enter your number in the Dashboard's **Live Outbound Test Call** box.

## Running Tests

```bash
pytest -v
```

## License

MIT — see [LICENSE](LICENSE).
