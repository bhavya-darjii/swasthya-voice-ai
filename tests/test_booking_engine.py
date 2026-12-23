"""Unit tests for ClinicDatabase scheduling and multilingual emergency triage."""

from pathlib import Path

from app.clinic_db import ClinicDatabase
from app.triage import check_emergency, detect_language


def test_language_detection_four_languages():
    assert detect_language("Hello, I need an appointment tomorrow", "en") == "en"
    assert detect_language("नमस्ते, मुझे कल अपॉइंटमेंट चाहिए", "en") == "hi"
    assert detect_language("नमस्कार, मला उद्या अपॉइंटमेंट हवी आहे", "en") == "mr"
    assert detect_language("નમસ્તે, મારે આવતીકાલે એપોઈન્ટમેન્ટ જોઈએ છે", "en") == "gu"


def test_emergency_triage_all_languages():
    for text, expected_lang in [
        ("I have severe chest pain right now", "en"),
        ("मुझे सीने में दर्द हो रहा है", "hi"),
        ("मला छातीत दुखत आहे", "mr"),
        ("મને છાતીમાં દુખાવો થાય છે", "gu"),
    ]:
        is_em, msg = check_emergency(text, expected_lang)
        assert is_em is True
        assert msg and ("108" in msg or "112" in msg)


def test_booking_prevents_double_booking_and_supports_cancel(tmp_path: Path):
    db = ClinicDatabase(db_path=str(tmp_path / "test.db"))
    first = db.book_appointment(
        patient_name="Aarav Shah",
        caller_phone="+919820000111",
        visit_date="2027-01-15",
        slot_time="10:30 AM",
        specialty="Pediatrics",
        language="en",
    )
    assert first["ok"] is True
    assert first["confirmation_code"].startswith("SW-")
    assert first["slot_time"] == "10:30"

    # Attempt duplicate booking on same doctor + date + slot
    dup = db.book_appointment(
        patient_name="Meera Nair",
        caller_phone="+919820000222",
        visit_date="2027-01-15",
        slot_time="10:30",
        specialty="Pediatrics",
        language="en",
    )
    assert dup["ok"] is False
    assert "already booked" in dup["error"].lower()
    assert "10:30" not in dup["alternative_slots"]

    # Cancel frees the slot
    cancel = db.cancel_appointment(first["confirmation_code"])
    assert cancel["ok"] is True

    rebook = db.book_appointment(
        patient_name="Meera Nair",
        caller_phone="+919820000222",
        visit_date="2027-01-15",
        slot_time="10:30",
        specialty="Pediatrics",
        language="en",
    )
    assert rebook["ok"] is True
