# Demo Video Script (< 2 min 45 sec) — SwasthyaDesk

Keep screen recording crisp (1080p, split screen: Live Clinic Dashboard on laptop + phone on speakerphone so judges hear real Twilio call audio!).

## 0:00 – 0:25 | The Hook & Problem
- **Visual:** Show `SwasthyaDesk` dashboard + phone dialing your Twilio number.
- **Say:** *"Small clinics in India miss dozens of patient calls every day — and patients calling a clinic in Mumbai don't want an English web form, they want to talk in Hindi, Marathi, Gujarati, or English. I built SwasthyaDesk using Twilio ConversationRelay and Gemini so any clinic has a 24/7 multilingual receptionist."*

## 0:25 – 1:10 | Live Multilingual Call (Hindi → Marathi → Gujarati)
- **Visual:** Phone rings, Twilio ConversationRelay answers live; appointments table updates live on screen.
- **Live Call Demo:**
  1. Speak in **Hindi**: *"Namaste, mujhe kal subah 11:30 baje doctor ke saath appointment chahiye, mera naam Amit hai."* → Agent checks real SQLite slots and confirms in Hindi with code `SW-XXXX`.
  2. Switch mid-call to **Marathi**: *"Aani mazya mulasathi udya 10:30 la pediatrics slot aahe ka?"* → Agent switches immediately to Marathi and reads back Dr. Meera Patel's slot!
  3. Switch to **Gujarati**: *"Haan, book kari do — naam Dev Patel."* → Agent confirms in Gujarati, reads back confirmation code, and both rows pop up live on the dashboard!

## 1:10 – 1:40 | Safety Guardrail — Emergency 108 Triage
- **Visual:** Speak a Hindi/Gujarati chest pain phrase on the call (or simulator).
- **Say:** *"Before any LLM call runs, a deterministic safety guardrail screens for emergency symptoms across all four languages."*
- **Demo:** Caller says *"Mujhe abhi seene mein tez dard ho raha hai"* → SwasthyaDesk immediately stops booking and instructs calling **108 / 112** in Hindi, logging an emergency alert on the dashboard.

## 1:40 – 2:15 | Architecture & Code Walkthrough
- **Visual:** Quick flash of `app/main.py` (`<ConversationRelay>` TwiML + `/ws/relay`), `app/clinic_db.py` (unique slot lock preventing double-booking), and `pytest -v` passing green.
- **Say:** *"Every booking is backed by a unique SQLite slot index and deterministic Gemini function calling — so the AI can never invent a fake slot or double-book a doctor."*

## 2:15 – 2:40 | Wrap-Up & Try It Yourself
- **Visual:** Show the public GitHub repo URL + Live Outbound Test Call box on the dashboard.
- **Say:** *"SwasthyaDesk is 100% open source under MIT, runs in one Docker container, and judges can even test it right now by triggering a live outbound call from the dashboard. Thanks for watching!"*
