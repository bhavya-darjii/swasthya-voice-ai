"""
SwasthyaDesk FastAPI Server — Twilio ConversationRelay + Live Clinic Dashboard.

Endpoints:
  - GET  /                   Live Clinic Receptionist Dashboard & Simulator UI
  - POST /twilio/voice       Twilio Voice Webhook returning <ConversationRelay> TwiML
  - WS   /ws/relay           Twilio ConversationRelay WebSocket handler (setup/prompt/interrupt/dtmf)
  - POST /api/simulate       Local multilingual call simulator turn (works with or without Twilio)
  - POST /api/outbound-call  Trigger a real outbound Twilio call for judge testing
  - GET  /api/dashboard      Live doctors, appointments, and recent call transcript events
  - GET  /api/health         Health check + configuration readiness
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from app.clinic_db import ClinicDatabase
from app.config import Settings, get_settings
from app.voice_agent import VoiceReceptionistAgent

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


class SimulateTurnRequest(BaseModel):
    call_sid: Optional[str] = Field(default=None, description="Simulated call session ID")
    caller_phone: str = Field(default="+919820000111", description="Simulated caller phone")
    message: str = Field(..., min_length=1, max_length=1000)


class OutboundCallRequest(BaseModel):
    to_number: str = Field(..., description="Destination E.164 phone number, e.g. +9198xxxxxxxx or +1xxxxxxxxxx")


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    cfg = settings or get_settings()
    db = ClinicDatabase(db_path=cfg.db_path)
    agent = VoiceReceptionistAgent(db=db, settings=cfg)

    app = FastAPI(
        title="SwasthyaDesk — Multilingual Clinic Voice AI Receptionist",
        version="1.0.0",
    )
    app.state.settings = cfg
    app.state.db = db
    app.state.agent = agent

    @app.get("/", response_class=HTMLResponse)
    async def dashboard_home() -> HTMLResponse:
        index_file = STATIC_DIR / "index.html"
        if index_file.exists():
            return HTMLResponse(index_file.read_text(encoding="utf-8"))
        return HTMLResponse("<h1>SwasthyaDesk Voice AI Receptionist</h1>")

    @app.get("/api/health")
    async def health() -> Dict[str, Any]:
        return {
            "status": "ok",
            "clinic": cfg.clinic_name,
            "relay_ws_url": cfg.relay_ws_url,
            "gemini_configured": cfg.has_gemini,
            "twilio_configured": cfg.has_twilio,
            "languages": ["en-IN", "hi-IN", "mr-IN", "gu-IN"],
        }

    @app.get("/api/dashboard")
    async def dashboard_state() -> Dict[str, Any]:
        return {
            "clinic": {
                "name": cfg.clinic_name,
                "address": cfg.clinic_address,
                "hours": cfg.clinic_hours,
                "gemini_configured": cfg.has_gemini,
                "twilio_configured": cfg.has_twilio,
                "twilio_phone_number": cfg.twilio_phone_number or "Not configured (Simulator active)",
            },
            "doctors": db.list_doctors(),
            "appointments": db.lookup_appointments(),
            "events": db.list_recent_events(limit=40),
        }

    @app.post("/twilio/voice")
    async def twilio_voice_webhook(request: Request) -> Response:
        """
        Twilio incoming/outbound voice webhook.
        Returns TwiML connecting the call to Twilio ConversationRelay with
        Indian multilingual support (English, Hindi, Marathi, Gujarati).
        """
        host_header = request.headers.get("x-forwarded-host") or request.headers.get("host") or cfg.public_host
        scheme = "ws" if host_header.startswith(("localhost", "127.0.0.1")) else "wss"
        ws_url = f"{scheme}://{host_header}/ws/relay"

        welcome = (
            f"Namaste! Welcome to {cfg.clinic_name}. "
            "You can speak in English, Hindi, Marathi, or Gujarati. How can I help you today?"
        )
        twiml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<Response>\n"
            "  <Connect>\n"
            f'    <ConversationRelay url="{ws_url}" '
            f'welcomeGreeting="{welcome}" '
            'language="en-IN" '
            'transcriptionProvider="Deepgram" '
            'speechModel="nova-3-general" '
            'ttsProvider="Google" '
            'interruptible="true" '
            'dtmfDetection="true" />\n'
            "  </Connect>\n"
            "</Response>"
        )
        return Response(content=twiml, media_type="application/xml")

    @app.websocket("/ws/relay")
    async def conversation_relay_ws(ws: WebSocket) -> None:
        """
        Handles Twilio ConversationRelay WebSocket JSON messages:
          - setup: captures callSid and caller phone
          - prompt: runs triage + Gemini/fallback tool-calling turn, responds with {type: "text", token, last: true}
          - interrupt: acknowledges caller barge-in cleanly
          - dtmf: supports keypad shortcut (0 -> clinic hours/address)
        """
        await ws.accept()
        call_sid = f"WS-{uuid.uuid4().hex[:10]}"
        caller_phone = "unknown"

        try:
            while True:
                raw = await ws.receive_text()
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                evt_type = str(event.get("type", "")).lower()

                if evt_type == "setup":
                    call_sid = str(event.get("callSid") or call_sid)
                    caller_phone = str(event.get("from") or caller_phone)
                    agent.get_or_create_session(call_sid, caller_phone)
                    db.log_call_event(call_sid, caller_phone, "system", "en", "Twilio ConversationRelay call connected.")

                elif evt_type == "prompt":
                    utterance = str(event.get("voicePrompt") or "").strip()
                    if not utterance:
                        continue
                    result = agent.handle_utterance(call_sid, caller_phone, utterance)
                    await ws.send_text(
                        json.dumps(
                            {
                                "type": "text",
                                "token": result["reply"],
                                "last": True,
                                "lang": result["twilio_locale"],
                            }
                        )
                    )

                elif evt_type == "dtmf":
                    digit = str(event.get("digit") or "")
                    if digit == "0":
                        info = f"{cfg.clinic_name} is at {cfg.clinic_address}. Hours are {cfg.clinic_hours}."
                        await ws.send_text(json.dumps({"type": "text", "token": info, "last": True}))

                elif evt_type == "interrupt":
                    db.log_call_event(call_sid, caller_phone, "system", "en", "Caller interrupted assistant (barge-in).")

        except WebSocketDisconnect:
            db.log_call_event(call_sid, caller_phone, "system", "en", "Call disconnected.")

    @app.post("/api/simulate")
    async def simulate_call_turn(payload: SimulateTurnRequest) -> Dict[str, Any]:
        call_sid = payload.call_sid or f"SIM-{uuid.uuid4().hex[:8]}"
        res = agent.handle_utterance(call_sid, payload.caller_phone, payload.message)
        return {"call_sid": call_sid, **res}

    @app.post("/api/outbound-call")
    async def trigger_outbound_call(payload: OutboundCallRequest, request: Request) -> Dict[str, Any]:
        """Places a live Twilio outbound voice call connected to /twilio/voice for judge testing."""
        if not cfg.has_twilio:
            raise HTTPException(
                status_code=400,
                detail="Twilio credentials are not configured in .env yet. Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_PHONE_NUMBER.",
            )
        from twilio.rest import Client

        host_header = request.headers.get("x-forwarded-host") or request.headers.get("host") or cfg.public_host
        scheme = "http" if host_header.startswith(("localhost", "127.0.0.1")) else "https"
        voice_url = f"{scheme}://{host_header}/twilio/voice"

        client = Client(cfg.twilio_account_sid, cfg.twilio_auth_token)
        call = client.calls.create(
            to=payload.to_number.strip(),
            from_=cfg.twilio_phone_number,
            url=voice_url,
            method="POST",
        )
        return {"ok": True, "call_sid": call.sid, "to": payload.to_number.strip(), "voice_url": voice_url}

    return app


app = create_app()
