"""
SQLite Appointment Scheduling, Call Log & Emergency Alert Store.

Deterministic slot locking ensures no two callers can ever double-book the same
doctor and time slot, and every confirmed booking receives a spoken-friendly
confirmation code (e.g., SW-4821).
"""

from __future__ import annotations

import secrets
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_DOCTORS = [
    ("dr-deshmukh", "Dr. Rajesh Deshmukh", "General Physician", 500, "EN,HI,MR"),
    ("dr-patel", "Dr. Meera Patel", "Pediatrics", 600, "EN,HI,GU"),
    ("dr-kulkarni", "Dr. Ananya Kulkarni", "Cardiology", 900, "EN,HI,MR"),
    ("dr-sharma", "Dr. Vikram Sharma", "Orthopedics", 700, "EN,HI"),
]

DAILY_SLOTS = ["09:30", "10:30", "11:30", "14:00", "15:30", "17:00", "18:30"]


class ClinicDatabase:
    def __init__(self, db_path: str = "swasthya_clinic.db") -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True) if Path(self.db_path).parent != Path(".") else None
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS doctors (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    specialty TEXT NOT NULL,
                    fee_inr INTEGER NOT NULL,
                    languages TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS appointments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    confirmation_code TEXT UNIQUE NOT NULL,
                    doctor_id TEXT NOT NULL,
                    doctor_name TEXT NOT NULL,
                    specialty TEXT NOT NULL,
                    patient_name TEXT NOT NULL,
                    caller_phone TEXT NOT NULL,
                    visit_date TEXT NOT NULL,
                    slot_time TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL DEFAULT 'en',
                    status TEXT NOT NULL DEFAULT 'confirmed',
                    created_at TEXT NOT NULL
                );

                CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_slot
                ON appointments (doctor_id, visit_date, slot_time)
                WHERE status = 'confirmed';

                CREATE TABLE IF NOT EXISTS call_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    call_sid TEXT NOT NULL,
                    caller_phone TEXT NOT NULL,
                    role TEXT NOT NULL,
                    language TEXT NOT NULL,
                    text TEXT NOT NULL,
                    is_emergency INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                """
            )
            for doc in DEFAULT_DOCTORS:
                conn.execute(
                    "INSERT OR IGNORE INTO doctors (id, name, specialty, fee_inr, languages) VALUES (?, ?, ?, ?, ?)",
                    doc,
                )
            conn.commit()

    def list_doctors(self, specialty: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if specialty and specialty.strip():
                q = f"%{specialty.strip().lower()}%"
                rows = conn.execute(
                    "SELECT * FROM doctors WHERE LOWER(specialty) LIKE ? OR LOWER(name) LIKE ? ORDER BY name",
                    (q, q),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM doctors ORDER BY name").fetchall()
            return [dict(r) for r in rows]

    def resolve_date(self, raw_date: Optional[str]) -> str:
        today = date.today()
        if not raw_date or not raw_date.strip():
            return today.isoformat()
        low = raw_date.strip().lower()
        if low in ("today", "aaj", "आज", "આજે"):
            return today.isoformat()
        if low in ("tomorrow", "kal", "कल", "उद्या", "udya", "આવતીકાલે", "kale"):
            return (today + timedelta(days=1)).isoformat()
        try:
            return date.fromisoformat(low[:10]).isoformat()
        except ValueError:
            return (today + timedelta(days=1)).isoformat()

    def check_available_slots(
        self,
        specialty: Optional[str] = None,
        visit_date: Optional[str] = None,
        doctor_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        target_date = self.resolve_date(visit_date)
        doctors = self.list_doctors(doctor_name or specialty)
        if not doctors:
            doctors = self.list_doctors()

        availability: List[Dict[str, Any]] = []
        with self._lock, self._connect() as conn:
            for doc in doctors:
                taken_rows = conn.execute(
                    "SELECT slot_time FROM appointments WHERE doctor_id = ? AND visit_date = ? AND status = 'confirmed'",
                    (doc["id"], target_date),
                ).fetchall()
                taken = {r["slot_time"] for r in taken_rows}
                free = [s for s in DAILY_SLOTS if s not in taken]
                availability.append(
                    {
                        "doctor_id": doc["id"],
                        "doctor_name": doc["name"],
                        "specialty": doc["specialty"],
                        "fee_inr": doc["fee_inr"],
                        "visit_date": target_date,
                        "available_slots": free,
                    }
                )
        return {"visit_date": target_date, "doctors": availability}

    def book_appointment(
        self,
        patient_name: str,
        caller_phone: str,
        visit_date: str,
        slot_time: str,
        specialty: Optional[str] = None,
        doctor_id: Optional[str] = None,
        reason: str = "General consultation",
        language: str = "en",
    ) -> Dict[str, Any]:
        target_date = self.resolve_date(visit_date)
        norm_slot = self._normalize_slot(slot_time)
        if norm_slot not in DAILY_SLOTS:
            return {
                "ok": False,
                "error": f"Slot {slot_time} is outside clinic slots. Available slot times are: {', '.join(DAILY_SLOTS)}.",
            }

        with self._lock, self._connect() as conn:
            doc = None
            if doctor_id:
                row = conn.execute("SELECT * FROM doctors WHERE id = ?", (doctor_id,)).fetchone()
                doc = dict(row) if row else None
            if doc is None:
                matches = self.list_doctors(specialty)
                doc = matches[0] if matches else self.list_doctors()[0]

            code = f"SW-{1000 + secrets.randbelow(9000)}"
            now_iso = datetime.now(timezone.utc).isoformat()
            try:
                conn.execute(
                    """
                    INSERT INTO appointments (
                        confirmation_code, doctor_id, doctor_name, specialty,
                        patient_name, caller_phone, visit_date, slot_time,
                        reason, language, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', ?)
                    """,
                    (
                        code,
                        doc["id"],
                        doc["name"],
                        doc["specialty"],
                        patient_name.strip(),
                        caller_phone.strip() or "unknown",
                        target_date,
                        norm_slot,
                        reason.strip() or "General consultation",
                        language,
                        now_iso,
                    ),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                avail = self.check_available_slots(doctor_name=doc["name"], visit_date=target_date)
                remaining = avail["doctors"][0]["available_slots"] if avail["doctors"] else []
                return {
                    "ok": False,
                    "error": f"{doc['name']} is already booked at {norm_slot} on {target_date}.",
                    "alternative_slots": remaining,
                }

        return {
            "ok": True,
            "confirmation_code": code,
            "doctor_name": doc["name"],
            "specialty": doc["specialty"],
            "fee_inr": doc["fee_inr"],
            "patient_name": patient_name.strip(),
            "visit_date": target_date,
            "slot_time": norm_slot,
            "language": language,
        }

    def lookup_appointments(
        self,
        confirmation_code: Optional[str] = None,
        caller_phone: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if confirmation_code:
                rows = conn.execute(
                    "SELECT * FROM appointments WHERE UPPER(confirmation_code) = ? ORDER BY created_at DESC",
                    (confirmation_code.strip().upper(),),
                ).fetchall()
            elif caller_phone:
                rows = conn.execute(
                    "SELECT * FROM appointments WHERE caller_phone = ? AND status = 'confirmed' ORDER BY visit_date, slot_time",
                    (caller_phone.strip(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM appointments ORDER BY created_at DESC LIMIT 30").fetchall()
            return [dict(r) for r in rows]

    def cancel_appointment(self, confirmation_code: str) -> Dict[str, Any]:
        code = confirmation_code.strip().upper()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE appointments SET status = 'cancelled' WHERE UPPER(confirmation_code) = ? AND status = 'confirmed'",
                (code,),
            )
            conn.commit()
            if cur.rowcount == 0:
                return {"ok": False, "error": f"No active booking found for code {code}."}
        return {"ok": True, "confirmation_code": code, "status": "cancelled"}

    def log_call_event(
        self,
        call_sid: str,
        caller_phone: str,
        role: str,
        language: str,
        text: str,
        is_emergency: bool = False,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO call_events (call_sid, caller_phone, role, language, text, is_emergency, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    call_sid,
                    caller_phone,
                    role,
                    language,
                    text,
                    1 if is_emergency else 0,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()

    def list_recent_events(self, limit: int = 40) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM call_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    @staticmethod
    def _normalize_slot(raw: str) -> str:
        s = (raw or "").strip().lower().replace(".", ":")
        am_pm = None
        if "pm" in s:
            am_pm = "pm"
            s = s.replace("pm", "").strip()
        elif "am" in s:
            am_pm = "am"
            s = s.replace("am", "").strip()

        parts = s.split(":")
        try:
            hour = int(parts[0])
            minute = int(parts[1]) if len(parts) > 1 and parts[1] else 0
        except ValueError:
            return raw.strip()

        if am_pm == "pm" and hour < 12:
            hour += 12
        elif am_pm == "am" and hour == 12:
            hour = 0
        return f"{hour:02d}:{minute:02d}"
