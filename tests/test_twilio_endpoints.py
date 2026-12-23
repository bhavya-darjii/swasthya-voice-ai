"""Integration tests for Twilio ConversationRelay webhook, WebSocket, and multilingual booking."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    cfg = Settings(
        gemini_api_key="",
        twilio_account_sid="",
        twilio_auth_token="",
        twilio_phone_number="",
        public_host="demo.example.com",
        db_path=str(tmp_path / "relay_test.db"),
    )
    return TestClient(create_app(settings=cfg))


def test_twilio_voice_webhook_returns_conversation_relay_twiml(tmp_path: Path):
    client = _make_client(tmp_path)
    resp = client.post("/twilio/voice", headers={"host": "swasthya.example.com"})
    assert resp.status_code == 200
    assert "application/xml" in resp.headers["content-type"]
    assert "<ConversationRelay" in resp.text
    assert 'url="wss://swasthya.example.com/ws/relay"' in resp.text


def test_conversation_relay_websocket_multilingual_booking_and_emergency(tmp_path: Path):
    client = _make_client(tmp_path)
    with client.websocket_connect("/ws/relay") as ws:
        ws.send_json({"type": "setup", "callSid": "CA-TEST-001", "from": "+919820000333"})

        # Hindi booking turn
        ws.send_json(
            {
                "type": "prompt",
                "voicePrompt": "नमस्ते, मेरा नाम अमित वर्मा है। मुझे कल सुबह 11:30 AM बजे अपॉइंटमेंट चाहिए।",
            }
        )
        reply = ws.receive_json()
        assert reply["type"] == "text"
        assert reply["last"] is True
        assert reply["lang"] == "hi-IN"
        assert "SW-" in reply["token"]

        # Switch mid-call to Gujarati emergency -> immediate 108 guardrail
        ws.send_json(
            {
                "type": "prompt",
                "voicePrompt": "મને હમણાં છાતીમાં દુખાવો થાય છે",
            }
        )
        em_reply = ws.receive_json()
        assert em_reply["lang"] == "gu-IN"
        assert "108" in em_reply["token"]

    dash = client.get("/api/dashboard").json()
    assert len(dash["appointments"]) == 1
    assert dash["appointments"][0]["patient_name"] == "अमित वर्मा"
    assert dash["appointments"][0]["language"] == "hi"
