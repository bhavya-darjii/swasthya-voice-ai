"""Environment configuration for SwasthyaDesk."""

from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    twilio_account_sid: str = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    twilio_auth_token: str = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    twilio_phone_number: str = os.getenv("TWILIO_PHONE_NUMBER", "").strip()
    public_host: str = os.getenv("PUBLIC_HOST", "localhost:8000").strip()
    db_path: str = os.getenv("DB_PATH", "swasthya_clinic.db").strip()
    clinic_name: str = os.getenv("CLINIC_NAME", "Arogya Seva Polyclinic, Mumbai").strip()
    clinic_address: str = os.getenv("CLINIC_ADDRESS", "Plot 14, SV Road, Andheri West, Mumbai 400058").strip()
    clinic_hours: str = os.getenv("CLINIC_HOURS", "Mon-Sat 9:00 AM - 8:00 PM IST").strip()

    @property
    def ws_scheme(self) -> str:
        if self.public_host.startswith(("localhost", "127.0.0.1")):
            return "ws"
        return "wss"

    @property
    def relay_ws_url(self) -> str:
        clean_host = self.public_host.replace("https://", "").replace("http://", "").rstrip("/")
        return f"{self.ws_scheme}://{clean_host}/ws/relay"

    @property
    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key and not self.gemini_api_key.startswith("your_"))

    @property
    def has_twilio(self) -> bool:
        return bool(
            self.twilio_account_sid.startswith("AC")
            and self.twilio_auth_token
            and not self.twilio_auth_token.startswith("your_")
            and self.twilio_phone_number.startswith("+")
        )


def get_settings() -> Settings:
    return Settings()
