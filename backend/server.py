#!/usr/bin/env python3
"""
Pensionwise Python Backend Server
---------------------------------
Secure REST API + Static Website Server using Python 3 standard library
(Zero external pip dependencies required).

Features:
- Entry Name + Password authentication (PBKDF2-HMAC-SHA256, salted, constant-time)
- Brute-force login rate limiting / temporary lockout
- SQLite persistent database (users, sessions, life_certificates, documents, offices, notifications)
- Background 1-Week (7-day) Advance Notification Engine
- Complete REST API for both the Pensionwise Website and Java Android APK
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_ROOT = os.path.dirname(BASE_DIR)
DB_PATH = os.environ.get("PENSIONWISE_DB", os.path.join(BASE_DIR, "pensionwise.db"))
HOST = os.environ.get("PENSIONWISE_HOST", "0.0.0.0")
PORT = int(os.environ.get("PENSIONWISE_PORT", "8000"))

PBKDF2_ITERATIONS = 200_000
SESSION_TTL_DAYS = 7
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 60
ATTEMPT_WINDOW_SECONDS = 300

DB_LOCK = threading.Lock()
RATE_LOCK = threading.Lock()
FAILED_ATTEMPTS: Dict[str, List[float]] = {}
LOCKED_UNTIL: Dict[str, float] = {}

DEFAULT_DOCUMENTS = [
    ("aadhaar", "Aadhaar Card", "Original Aadhaar card or masked e-Aadhaar copy linked to your pension account.", 1),
    ("ppo", "Pension Payment Order (PPO)", "Original PPO book / PDF showing your unique PPO number and pension details.", 1),
    ("passbook", "Bank Passbook (Updated)", "Bank account passbook where pension is credited, showing account number and IFSC.", 1),
    ("pan", "PAN Card", "Permanent Account Number card for tax/identity verification if required.", 1),
    ("dlc", "Jeevan Pramaan / Life Certificate Form", "Digital Life Certificate (DLC) printout or signed physical Form A / Life Certificate.", 1),
    ("photo", "Passport-Size Photographs (2)", "Two recent color passport-size photographs of the pensioner.", 1),
    ("mobile", "Registered Mobile Number", "Active mobile phone linked with Aadhaar & bank for OTP verification.", 1),
    ("witness", "Witness / Officer Signature (if offline)", "Gazetted Officer, Bank Manager, or Magistrate signature for manual submission.", 0),
]

DEFAULT_OFFICES = [
    (
        "District Pension & Treasury Office",
        "Treasury Office",
        "Civic Administrative Complex, Block B, Ground Floor, MG Road",
        "Central District",
        "+91 1800-11-4001",
        "pension.treasury@gov-demo.example",
        "Mon - Fri: 10:00 AM - 5:00 PM (Sat: 10:00 AM - 1:30 PM)",
        "Physical Life Certificate, PPO Corrections, Arrears Enquiry, Pensioner Help Desk",
        "District Pension Treasury Office",
    ),
    (
        "Jeevan Pramaan Seva Kendra",
        "Digital Center",
        "Citizen Service Center, Near City Post Office, Station Road",
        "Central District",
        "+91 1800-11-4002",
        "jeevanpramaan@gov-demo.example",
        "Mon - Sat: 9:30 AM - 6:00 PM",
        "Biometric & Face-Auth Digital Life Certificate (DLC), Instant SMS Receipt, Aadhaar Linking",
        "Jeevan Pramaan Seva Kendra",
    ),
    (
        "State Bank Senior Citizen Pension Cell",
        "Bank Branch",
        "Main Branch, 1st Floor Senior Counter, Heritage Plaza",
        "North Zone",
        "+91 1800-11-4003",
        "pensioncell@bank-demo.example",
        "Mon - Fri: 10:00 AM - 4:00 PM (2nd & 4th Sat closed)",
        "Annual Life Certificate Submission, Doorstep Banking Request, Passbook Update, Video LC",
        "State Bank Pension Cell Main Branch",
    ),
    (
        "Head Post Office — IPPB Pension Desk",
        "Post Office",
        "General Post Office Building, Counter 4, Nehru Chowk",
        "South Zone",
        "+91 1800-11-4004",
        "ippb.pension@post-demo.example",
        "Mon - Sat: 9:00 AM - 3:30 PM",
        "Doorstep Digital Life Certificate by Postman, Biometric Verification, Paper Receipt",
        "Head Post Office Pension Desk",
    ),
    (
        "National Pension Helpline & Welfare Wing",
        "Helpline",
        "Senior Citizen Facilitation Wing, Collectorate Annex",
        "All Districts",
        "+91 1800-11-1967",
        "seniorcare@gov-demo.example",
        "24x7 Automated Status | Agents: 8:00 AM - 8:00 PM",
        "Payment Delay Complaints, Home Visit Booking, Document Guidance, Status Verification",
        "Senior Citizen Welfare Office",
    ),
]


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def today_date() -> dt.date:
    return dt.date.today()


def parse_iso_date(value: Optional[str]) -> Optional[dt.date]:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


def hash_password(password: str, salt_hex: Optional[str] = None) -> Tuple[str, str]:
    if salt_hex is None:
        salt_hex = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        PBKDF2_ITERATIONS,
    )
    return salt_hex, dk.hex()


def verify_password(password: str, salt_hex: str, expected_hash_hex: str) -> bool:
    _, computed = hash_password(password, salt_hex)
    return hmac.compare_digest(computed, expected_hash_hex)


def normalize_entry_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip()).lower()


def validate_entry_name(name: str) -> Optional[str]:
    cleaned = normalize_entry_name(name)
    if len(cleaned) < 3 or len(cleaned) > 40:
        return "Entry Name must be between 3 and 40 characters."
    if not re.match(r"^[a-z0-9._-]+$", cleaned):
        return "Entry Name may only contain letters, numbers, dots (.), hyphens (-), and underscores (_)."
    return None


def validate_password(password: str) -> Optional[str]:
    if len(password or "") < 6:
        return "Password must be at least 6 characters long."
    if len(password) > 128:
        return "Password is too long (maximum 128 characters)."
    return None


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with DB_LOCK:
        conn = get_conn()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS offices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    address TEXT NOT NULL,
                    city TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    email TEXT NOT NULL,
                    hours TEXT NOT NULL,
                    services TEXT NOT NULL,
                    map_query TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    entry_name TEXT NOT NULL UNIQUE,
                    full_name TEXT NOT NULL,
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    ppo_number TEXT DEFAULT '',
                    pension_type TEXT DEFAULT 'Government Pension',
                    phone TEXT DEFAULT '',
                    office_id INTEGER,
                    reminder_lead_days INTEGER DEFAULT 7,
                    font_scale TEXT DEFAULT 'normal',
                    high_contrast INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (office_id) REFERENCES offices(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS life_certificates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    year INTEGER NOT NULL,
                    due_date TEXT NOT NULL,
                    submitted_date TEXT,
                    status TEXT NOT NULL DEFAULT 'pending',
                    certificate_ref TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    reminder_sent_7d INTEGER DEFAULT 0,
                    reminder_sent_due INTEGER DEFAULT 0,
                    reminder_sent_overdue INTEGER DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    UNIQUE(user_id, year),
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    doc_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    required INTEGER NOT NULL DEFAULT 1,
                    checked INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    level TEXT NOT NULL DEFAULT 'info',
                    due_date TEXT,
                    days_remaining INTEGER,
                    is_read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                """
            )

            office_count = conn.execute("SELECT COUNT(*) FROM offices").fetchone()[0]
            if office_count == 0:
                conn.executemany(
                    """
                    INSERT INTO offices (name, category, address, city, phone, email, hours, services, map_query)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    DEFAULT_OFFICES,
                )

            # Seed one clearly-documented sample senior account if missing so users can explore right away.
            demo_user = conn.execute(
                "SELECT id FROM users WHERE entry_name = ?", ("senior_demo",)
            ).fetchone()
            if not demo_user:
                first_office = conn.execute("SELECT id FROM offices ORDER BY id ASC LIMIT 1").fetchone()
                salt, pw_hash = hash_password("Pension@2026")
                cur = conn.execute(
                    """
                    INSERT INTO users (entry_name, full_name, password_salt, password_hash,
                                       ppo_number, pension_type, phone, office_id, reminder_lead_days, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "senior_demo",
                        "Ramesh Chandra Sharma",
                        salt,
                        pw_hash,
                        "PPO-2026-44891",
                        "Central Civil Pension",
                        "+91 98765-43210",
                        first_office["id"] if first_office else None,
                        7,
                        utc_now_iso(),
                    ),
                )
                uid = cur.lastrowid
                now = today_date()
                # Set demo due date 6 days ahead so the 1-week advance notification fires immediately.
                due = (now + dt.timedelta(days=6)).isoformat()
                conn.execute(
                    """
                    INSERT INTO life_certificates (user_id, year, due_date, status, notes, updated_at)
                    VALUES (?, ?, ?, 'pending', ?, ?)
                    """,
                    (
                        uid,
                        now.year,
                        due,
                        "Sample account: Life Certificate due within 1 week so you can preview advance reminders.",
                        utc_now_iso(),
                    ),
                )
                # Pre-check 3 docs for realism
                for idx, (key, title, desc, req) in enumerate(DEFAULT_DOCUMENTS):
                    conn.execute(
                        """
                        INSERT INTO documents (user_id, doc_key, title, description, required, checked, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (uid, key, title, desc, req, 1 if idx < 3 else 0, utc_now_iso()),
                    )
                conn.execute(
                    """
                    INSERT INTO notifications (user_id, title, message, level, due_date, days_remaining, is_read, created_at)
                    VALUES (?, ?, ?, 'info', ?, ?, 0, ?)
                    """,
                    (
                        uid,
                        "Welcome to Pensionwise",
                        "Your Life Certificate vault is protected with PBKDF2-SHA256 encryption. Automatic reminders trigger 7 days before your due date.",
                        due,
                        6,
                        utc_now_iso(),
                    ),
                )
            conn.commit()
        finally:
            conn.close()


def evaluate_reminders_for_user(conn: sqlite3.Connection, user_id: int) -> List[Dict[str, Any]]:
    """Checks due date and creates 1-week advance / due-day / overdue notifications if needed."""
    user = conn.execute(
        "SELECT reminder_lead_days, full_name FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if not user:
        return []
    lead_days = max(1, min(60, int(user["reminder_lead_days"] or 7)))
    today = today_date()

    cert = conn.execute(
        """
        SELECT * FROM life_certificates
        WHERE user_id = ?
        ORDER BY year DESC, id DESC
        LIMIT 1
        """,
        (user_id,),
    ).fetchone()
    if not cert:
        return []

    due = parse_iso_date(cert["due_date"])
    if not due:
        return []

    created: List[Dict[str, Any]] = []
    status = cert["status"]
    days_remaining = (due - today).days

    if status in ("submitted", "verified"):
        return []

    # 1-Week (or configured lead_days) advance notification
    if 0 < days_remaining <= lead_days and not cert["reminder_sent_7d"]:
        level = "urgent" if days_remaining <= 2 else "warning"
        title = (
            f"1-Week Reminder: {days_remaining} day{'s' if days_remaining != 1 else ''} left!"
            if days_remaining <= 7
            else f"Advance Reminder: {days_remaining} days left"
        )
        message = (
            f"Your annual Life Certificate is due on {due.strftime('%d %b %Y')} "
            f"({days_remaining} day{'s' if days_remaining != 1 else ''} remaining). "
            "Please review your Document Checklist and visit your pension office or Jeevan Pramaan Kendra to prevent payment delays."
        )
        conn.execute(
            """
            INSERT INTO notifications (user_id, title, message, level, due_date, days_remaining, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (user_id, title, message, level, cert["due_date"], days_remaining, utc_now_iso()),
        )
        conn.execute(
            "UPDATE life_certificates SET reminder_sent_7d = 1, updated_at = ? WHERE id = ?",
            (utc_now_iso(), cert["id"]),
        )
        created.append({"title": title, "message": message, "level": level})

    # Due today notification
    elif days_remaining == 0 and not cert["reminder_sent_due"]:
        title = "Life Certificate Due TODAY"
        message = (
            f"Today ({due.strftime('%d %b %Y')}) is the final date to submit your annual Life Certificate. "
            "Submit today to avoid any delay in your pension disbursement."
        )
        conn.execute(
            """
            INSERT INTO notifications (user_id, title, message, level, due_date, days_remaining, is_read, created_at)
            VALUES (?, ?, ?, 'urgent', ?, 0, 0, ?)
            """,
            (user_id, title, message, cert["due_date"], utc_now_iso()),
        )
        conn.execute(
            "UPDATE life_certificates SET reminder_sent_due = 1, updated_at = ? WHERE id = ?",
            (utc_now_iso(), cert["id"]),
        )
        created.append({"title": title, "message": message, "level": "urgent"})

    # Overdue notification
    elif days_remaining < 0 and not cert["reminder_sent_overdue"]:
        overdue_by = abs(days_remaining)
        title = f"URGENT: Life Certificate Overdue by {overdue_by} day{'s' if overdue_by != 1 else ''}"
        message = (
            f"Your due date ({due.strftime('%d %b %Y')}) has passed. "
            "Please submit your Life Certificate immediately to resume uninterrupted pension payments."
        )
        conn.execute(
            """
            INSERT INTO notifications (user_id, title, message, level, due_date, days_remaining, is_read, created_at)
            VALUES (?, ?, ?, 'urgent', ?, ?, 0, ?)
            """,
            (user_id, title, message, cert["due_date"], days_remaining, utc_now_iso()),
        )
        conn.execute(
            "UPDATE life_certificates SET status = 'overdue', reminder_sent_overdue = 1, updated_at = ? WHERE id = ?",
            (utc_now_iso(), cert["id"]),
        )
        created.append({"title": title, "message": message, "level": "urgent"})

    return created


def evaluate_all_reminders() -> None:
    with DB_LOCK:
        conn = get_conn()
        try:
            users = conn.execute("SELECT id FROM users").fetchall()
            for row in users:
                evaluate_reminders_for_user(conn, row["id"])
            conn.commit()
        except Exception as exc:
            print(f"[ReminderWorker] Error: {exc}", file=sys.stderr)
        finally:
            conn.close()


def reminder_worker(stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        evaluate_all_reminders()
        stop_event.wait(60)


def check_rate_limit(key: str) -> Optional[int]:
    now = time.time()
    with RATE_LOCK:
        until = LOCKED_UNTIL.get(key, 0)
        if until > now:
            return int(until - now) + 1
        return None


def record_failed_attempt(key: str) -> Optional[int]:
    now = time.time()
    with RATE_LOCK:
        attempts = [t for t in FAILED_ATTEMPTS.get(key, []) if now - t < ATTEMPT_WINDOW_SECONDS]
        attempts.append(now)
        FAILED_ATTEMPTS[key] = attempts
        if len(attempts) >= MAX_LOGIN_ATTEMPTS:
            LOCKED_UNTIL[key] = now + LOCKOUT_SECONDS
            FAILED_ATTEMPTS[key] = []
            return LOCKOUT_SECONDS
        return None


def clear_failed_attempts(key: str) -> None:
    with RATE_LOCK:
        FAILED_ATTEMPTS.pop(key, None)
        LOCKED_UNTIL.pop(key, None)


def row_to_dict(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def build_dashboard_payload(conn: sqlite3.Connection, user_id: int) -> Dict[str, Any]:
    evaluate_reminders_for_user(conn, user_id)
    conn.commit()

    user = conn.execute(
        """
        SELECT id, entry_name, full_name, ppo_number, pension_type, phone,
               office_id, reminder_lead_days, font_scale, high_contrast, created_at
        FROM users WHERE id = ?
        """,
        (user_id,),
    ).fetchone()

    certs = [
        row_to_dict(r)
        for r in conn.execute(
            "SELECT * FROM life_certificates WHERE user_id = ? ORDER BY year DESC, id DESC",
            (user_id,),
        ).fetchall()
    ]
    active_cert = certs[0] if certs else None
    days_remaining = None
    in_reminder_window = False
    if active_cert:
        due = parse_iso_date(active_cert["due_date"])
        if due:
            days_remaining = (due - today_date()).days
            lead = int(user["reminder_lead_days"] or 7)
            in_reminder_window = (
                active_cert["status"] not in ("submitted", "verified") and days_remaining <= lead
            )
            active_cert["days_remaining"] = days_remaining
            active_cert["in_reminder_window"] = in_reminder_window

    docs = [
        row_to_dict(r)
        for r in conn.execute(
            "SELECT * FROM documents WHERE user_id = ? ORDER BY required DESC, id ASC",
            (user_id,),
        ).fetchall()
    ]
    total_docs = len(docs)
    checked_docs = sum(1 for d in docs if d["checked"])
    req_total = sum(1 for d in docs if d["required"])
    req_checked = sum(1 for d in docs if d["required"] and d["checked"])

    notifications = [
        row_to_dict(r)
        for r in conn.execute(
            "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 50",
            (user_id,),
        ).fetchall()
    ]
    unread_count = sum(1 for n in notifications if not n["is_read"])

    offices = [
        row_to_dict(r)
        for r in conn.execute("SELECT * FROM offices ORDER BY id ASC").fetchall()
    ]
    preferred_office = None
    if user["office_id"]:
        for o in offices:
            if o["id"] == user["office_id"]:
                preferred_office = o
                break
    if not preferred_office and offices:
        preferred_office = offices[0]

    return {
        "user": row_to_dict(user),
        "certificate": active_cert,
        "certificate_history": certs,
        "documents": docs,
        "document_summary": {
            "total": total_docs,
            "checked": checked_docs,
            "required_total": req_total,
            "required_checked": req_checked,
            "percent": round((checked_docs / total_docs) * 100) if total_docs else 0,
        },
        "notifications": notifications,
        "unread_notifications": unread_count,
        "preferred_office": preferred_office,
        "offices": offices,
        "server_time": utc_now_iso(),
        "mode": "python-api",
    }


class PensionwiseHandler(BaseHTTPRequestHandler):
    server_version = "PensionwiseHTTP/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        ts = dt.datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}] {self.address_string()} - {fmt % args}")

    def send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin")
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Credentials", "true")
        else:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")

    def send_json(self, status: int, data: Dict[str, Any], extra_headers: Optional[Dict[str, str]] = None) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_security_headers()
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def read_json_body(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 1_048_576:
                return None, "Request payload too large."
            if length == 0:
                return {}, None
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)
            if not isinstance(data, dict):
                return None, "Expected a JSON object."
            return data, None
        except Exception:
            return None, "Invalid JSON payload."

    def extract_token(self) -> Optional[str]:
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        cookie_header = self.headers.get("Cookie", "")
        for part in cookie_header.split(";"):
            part = part.strip()
            if part.startswith("pw_session="):
                return part.split("=", 1)[1].strip()
        return None

    def get_authenticated_user(self, conn: sqlite3.Connection) -> Optional[int]:
        token = self.extract_token()
        if not token:
            return None
        row = conn.execute(
            "SELECT user_id, expires_at FROM sessions WHERE token = ?", (token,)
        ).fetchone()
        if not row:
            return None
        try:
            exp = dt.datetime.fromisoformat(row["expires_at"])
            if exp < dt.datetime.now(dt.timezone.utc):
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                return None
        except Exception:
            return None
        return int(row["user_id"])

    def create_session(self, conn: sqlite3.Connection, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
        exp = now + dt.timedelta(days=SESSION_TTL_DAYS)
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token, user_id, now.isoformat(), exp.isoformat()),
        )
        return token

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_security_headers()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            self.send_json(
                200,
                {
                    "ok": True,
                    "service": "Pensionwise Python API",
                    "version": "1.0.0",
                    "time": utc_now_iso(),
                    "security": "PBKDF2-HMAC-SHA256 (200k iterations)",
                },
            )
            return

        if path == "/api/offices":
            query = urllib.parse.parse_qs(parsed.query).get("q", [""])[0].strip().lower()
            with DB_LOCK:
                conn = get_conn()
                try:
                    rows = conn.execute("SELECT * FROM offices ORDER BY id ASC").fetchall()
                    offices = [row_to_dict(r) for r in rows]
                finally:
                    conn.close()
            if query:
                offices = [
                    o
                    for o in offices
                    if query in o["name"].lower()
                    or query in o["category"].lower()
                    or query in o["address"].lower()
                    or query in o["city"].lower()
                    or query in o["services"].lower()
                ]
            self.send_json(200, {"ok": True, "offices": offices})
            return

        if path.startswith("/api/"):
            with DB_LOCK:
                conn = get_conn()
                try:
                    uid = self.get_authenticated_user(conn)
                    if not uid:
                        self.send_json(401, {"ok": False, "error": "Please sign in with your Entry Name and Password."})
                        return

                    if path == "/api/dashboard":
                        payload = build_dashboard_payload(conn, uid)
                        payload["ok"] = True
                        self.send_json(200, payload)
                        return

                    if path == "/api/documents":
                        docs = [
                            row_to_dict(r)
                            for r in conn.execute(
                                "SELECT * FROM documents WHERE user_id = ? ORDER BY required DESC, id ASC",
                                (uid,),
                            ).fetchall()
                        ]
                        self.send_json(200, {"ok": True, "documents": docs})
                        return

                    if path == "/api/notifications":
                        evaluate_reminders_for_user(conn, uid)
                        conn.commit()
                        notifs = [
                            row_to_dict(r)
                            for r in conn.execute(
                                "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 50",
                                (uid,),
                            ).fetchall()
                        ]
                        self.send_json(200, {"ok": True, "notifications": notifs})
                        return

                    if path == "/api/export":
                        payload = build_dashboard_payload(conn, uid)
                        payload.pop("offices", None)
                        self.send_json(200, {"ok": True, "export": payload})
                        return

                    self.send_json(404, {"ok": False, "error": "API endpoint not found."})
                    return
                finally:
                    conn.close()

        self.serve_static(path)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body, err = self.read_json_body()
        if err:
            self.send_json(400, {"ok": False, "error": err})
            return

        if path == "/api/auth/register":
            self.handle_register(body or {})
            return
        if path == "/api/auth/login":
            self.handle_login(body or {})
            return
        if path == "/api/auth/logout":
            self.handle_logout()
            return

        with DB_LOCK:
            conn = get_conn()
            try:
                uid = self.get_authenticated_user(conn)
                if not uid:
                    self.send_json(401, {"ok": False, "error": "Unauthorized. Please sign in again."})
                    return

                if path == "/api/auth/change-password":
                    self.handle_change_password(conn, uid, body or {})
                    return

                if path == "/api/documents":
                    title = (body.get("title") or "").strip()
                    description = (body.get("description") or "Custom checklist document.").strip()
                    required = 1 if body.get("required", False) else 0
                    if len(title) < 2 or len(title) > 100:
                        self.send_json(400, {"ok": False, "error": "Document title must be 2-100 characters."})
                        return
                    key = f"custom_{secrets.token_hex(4)}"
                    conn.execute(
                        """
                        INSERT INTO documents (user_id, doc_key, title, description, required, checked, updated_at)
                        VALUES (?, ?, ?, ?, ?, 0, ?)
                        """,
                        (uid, key, title, description, required, utc_now_iso()),
                    )
                    conn.commit()
                    self.send_json(201, {"ok": True, **build_dashboard_payload(conn, uid)})
                    return

                if path == "/api/documents/reset":
                    conn.execute(
                        "UPDATE documents SET checked = 0, updated_at = ? WHERE user_id = ?",
                        (utc_now_iso(), uid),
                    )
                    conn.commit()
                    self.send_json(200, {"ok": True, **build_dashboard_payload(conn, uid)})
                    return

                if path == "/api/notifications/mark-read":
                    notif_id = body.get("id")
                    if notif_id:
                        conn.execute(
                            "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
                            (int(notif_id), uid),
                        )
                    else:
                        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (uid,))
                    conn.commit()
                    self.send_json(200, {"ok": True, **build_dashboard_payload(conn, uid)})
                    return

                if path == "/api/notifications/test-reminder":
                    cert = conn.execute(
                        "SELECT due_date FROM life_certificates WHERE user_id = ? ORDER BY year DESC, id DESC LIMIT 1",
                        (uid,),
                    ).fetchone()
                    due_str = cert["due_date"] if cert else (today_date() + dt.timedelta(days=7)).isoformat()
                    due = parse_iso_date(due_str)
                    days = (due - today_date()).days if due else 7
                    title = "1-Week Test Reminder: Action Recommended"
                    message = (
                        f"Test alert successful! Your Life Certificate due date is {due_str} "
                        f"({days} day{'s' if days != 1 else ''} remaining). Real reminders fire automatically 7 days before your due date."
                    )
                    conn.execute(
                        """
                        INSERT INTO notifications (user_id, title, message, level, due_date, days_remaining, is_read, created_at)
                        VALUES (?, ?, ?, 'warning', ?, ?, 0, ?)
                        """,
                        (uid, title, message, due_str, days, utc_now_iso()),
                    )
                    conn.commit()
                    self.send_json(200, {"ok": True, **build_dashboard_payload(conn, uid)})
                    return

                self.send_json(404, {"ok": False, "error": "API endpoint not found."})
            finally:
                conn.close()

    def do_PUT(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body, err = self.read_json_body()
        if err:
            self.send_json(400, {"ok": False, "error": err})
            return

        with DB_LOCK:
            conn = get_conn()
            try:
                uid = self.get_authenticated_user(conn)
                if not uid:
                    self.send_json(401, {"ok": False, "error": "Unauthorized. Please sign in again."})
                    return

                if path == "/api/certificate":
                    self.handle_update_certificate(conn, uid, body or {})
                    return

                if path == "/api/profile":
                    self.handle_update_profile(conn, uid, body or {})
                    return

                m = re.match(r"^/api/documents/(\d+)$", path)
                if m:
                    doc_id = int(m.group(1))
                    checked = 1 if (body or {}).get("checked") else 0
                    conn.execute(
                        "UPDATE documents SET checked = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                        (checked, utc_now_iso(), doc_id, uid),
                    )
                    conn.commit()
                    self.send_json(200, {"ok": True, **build_dashboard_payload(conn, uid)})
                    return

                self.send_json(404, {"ok": False, "error": "API endpoint not found."})
            finally:
                conn.close()

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        m = re.match(r"^/api/documents/(\d+)$", parsed.path)
        if not m:
            self.send_json(404, {"ok": False, "error": "API endpoint not found."})
            return
        doc_id = int(m.group(1))
        with DB_LOCK:
            conn = get_conn()
            try:
                uid = self.get_authenticated_user(conn)
                if not uid:
                    self.send_json(401, {"ok": False, "error": "Unauthorized."})
                    return
                conn.execute("DELETE FROM documents WHERE id = ? AND user_id = ?", (doc_id, uid))
                conn.commit()
                self.send_json(200, {"ok": True, **build_dashboard_payload(conn, uid)})
            finally:
                conn.close()

    def handle_register(self, body: Dict[str, Any]) -> None:
        entry_name = normalize_entry_name(body.get("entry_name", ""))
        password = body.get("password", "")
        full_name = (body.get("full_name") or "").strip() or entry_name
        ppo_number = (body.get("ppo_number") or "").strip()
        pension_type = (body.get("pension_type") or "Government Pension").strip()
        phone = (body.get("phone") or "").strip()
        due_date_raw = (body.get("due_date") or "").strip()

        err = validate_entry_name(entry_name)
        if err:
            self.send_json(400, {"ok": False, "error": err})
            return
        err = validate_password(password)
        if err:
            self.send_json(400, {"ok": False, "error": err})
            return

        due_date = parse_iso_date(due_date_raw)
        if not due_date:
            # Default: November 30 of current year (or next year if already passed)
            candidate = dt.date(today_date().year, 11, 30)
            due_date = candidate if candidate >= today_date() else dt.date(today_date().year + 1, 11, 30)

        salt, pw_hash = hash_password(password)

        with DB_LOCK:
            conn = get_conn()
            try:
                exists = conn.execute(
                    "SELECT id FROM users WHERE entry_name = ?", (entry_name,)
                ).fetchone()
                if exists:
                    self.send_json(409, {"ok": False, "error": "That Entry Name is already registered. Please sign in or choose another."})
                    return
                first_office = conn.execute("SELECT id FROM offices ORDER BY id ASC LIMIT 1").fetchone()
                cur = conn.execute(
                    """
                    INSERT INTO users (entry_name, full_name, password_salt, password_hash,
                                       ppo_number, pension_type, phone, office_id, reminder_lead_days, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 7, ?)
                    """,
                    (
                        entry_name,
                        full_name[:80],
                        salt,
                        pw_hash,
                        ppo_number[:40],
                        pension_type[:60],
                        phone[:30],
                        first_office["id"] if first_office else None,
                        utc_now_iso(),
                    ),
                )
                uid = cur.lastrowid
                conn.execute(
                    """
                    INSERT INTO life_certificates (user_id, year, due_date, status, notes, updated_at)
                    VALUES (?, ?, ?, 'pending', '', ?)
                    """,
                    (uid, due_date.year, due_date.isoformat(), utc_now_iso()),
                )
                for key, title, desc, req in DEFAULT_DOCUMENTS:
                    conn.execute(
                        """
                        INSERT INTO documents (user_id, doc_key, title, description, required, checked, updated_at)
                        VALUES (?, ?, ?, ?, ?, 0, ?)
                        """,
                        (uid, key, title, desc, req, utc_now_iso()),
                    )
                conn.execute(
                    """
                    INSERT INTO notifications (user_id, title, message, level, due_date, days_remaining, is_read, created_at)
                    VALUES (?, ?, ?, 'info', ?, ?, 0, ?)
                    """,
                    (
                        uid,
                        "Account Created Securely",
                        f"Welcome, {full_name}! Your Entry Name '{entry_name}' is secured. Pensionwise will notify you 7 days before {due_date.strftime('%d %b %Y')}.",
                        due_date.isoformat(),
                        (due_date - today_date()).days,
                        utc_now_iso(),
                    ),
                )
                token = self.create_session(conn, uid)
                payload = build_dashboard_payload(conn, uid)
                conn.commit()
            finally:
                conn.close()

        cookie = f"pw_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL_DAYS * 86400}"
        self.send_json(201, {"ok": True, "token": token, **payload}, {"Set-Cookie": cookie})

    def handle_login(self, body: Dict[str, Any]) -> None:
        entry_name = normalize_entry_name(body.get("entry_name", ""))
        password = body.get("password", "")
        rate_key = f"{self.address_string()}:{entry_name}"

        retry = check_rate_limit(rate_key)
        if retry:
            self.send_json(
                429,
                {
                    "ok": False,
                    "error": f"Too many failed attempts. Account locked for security. Please retry in {retry} seconds.",
                    "retry_after": retry,
                },
            )
            return

        if not entry_name or not password:
            self.send_json(400, {"ok": False, "error": "Please enter both Entry Name and Password."})
            return

        with DB_LOCK:
            conn = get_conn()
            try:
                user = conn.execute(
                    "SELECT id, password_salt, password_hash FROM users WHERE entry_name = ?",
                    (entry_name,),
                ).fetchone()
                if not user or not verify_password(password, user["password_salt"], user["password_hash"]):
                    locked = record_failed_attempt(rate_key)
                    if locked:
                        msg = f"Too many failed attempts. Locked for {locked} seconds for your safety."
                        self.send_json(429, {"ok": False, "error": msg, "retry_after": locked})
                    else:
                        self.send_json(401, {"ok": False, "error": "Invalid Entry Name or Password."})
                    return

                clear_failed_attempts(rate_key)
                token = self.create_session(conn, int(user["id"]))
                payload = build_dashboard_payload(conn, int(user["id"]))
                conn.commit()
            finally:
                conn.close()

        cookie = f"pw_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL_DAYS * 86400}"
        self.send_json(200, {"ok": True, "token": token, **payload}, {"Set-Cookie": cookie})

    def handle_logout(self) -> None:
        token = self.extract_token()
        if token:
            with DB_LOCK:
                conn = get_conn()
                try:
                    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                    conn.commit()
                finally:
                    conn.close()
        cookie = "pw_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
        self.send_json(200, {"ok": True}, {"Set-Cookie": cookie})

    def handle_change_password(self, conn: sqlite3.Connection, uid: int, body: Dict[str, Any]) -> None:
        current = body.get("current_password", "")
        new_pw = body.get("new_password", "")
        err = validate_password(new_pw)
        if err:
            self.send_json(400, {"ok": False, "error": err})
            return
        user = conn.execute(
            "SELECT password_salt, password_hash FROM users WHERE id = ?", (uid,)
        ).fetchone()
        if not user or not verify_password(current, user["password_salt"], user["password_hash"]):
            self.send_json(401, {"ok": False, "error": "Current password is incorrect."})
            return
        salt, pw_hash = hash_password(new_pw)
        conn.execute(
            "UPDATE users SET password_salt = ?, password_hash = ? WHERE id = ?",
            (salt, pw_hash, uid),
        )
        conn.execute(
            """
            INSERT INTO notifications (user_id, title, message, level, is_read, created_at)
            VALUES (?, 'Password Updated', 'Your Pensionwise security password was changed successfully.', 'success', 0, ?)
            """,
            (uid, utc_now_iso()),
        )
        conn.commit()
        self.send_json(200, {"ok": True, **build_dashboard_payload(conn, uid)})

    def handle_update_certificate(self, conn: sqlite3.Connection, uid: int, body: Dict[str, Any]) -> None:
        cert = conn.execute(
            "SELECT * FROM life_certificates WHERE user_id = ? ORDER BY year DESC, id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        if not cert:
            due_default = (today_date() + dt.timedelta(days=30)).isoformat()
            conn.execute(
                "INSERT INTO life_certificates (user_id, year, due_date, status, updated_at) VALUES (?, ?, ?, 'pending', ?)",
                (uid, today_date().year, due_default, utc_now_iso()),
            )
            cert = conn.execute(
                "SELECT * FROM life_certificates WHERE user_id = ? ORDER BY year DESC, id DESC LIMIT 1",
                (uid,),
            ).fetchone()

        due_raw = body.get("due_date", cert["due_date"])
        due_obj = parse_iso_date(due_raw)
        if not due_obj:
            self.send_json(400, {"ok": False, "error": "Invalid due date format (use YYYY-MM-DD)."})
            return

        status = (body.get("status") or cert["status"]).strip().lower()
        if status not in ("pending", "in_progress", "submitted", "verified", "overdue"):
            status = "pending"

        submitted_date = body.get("submitted_date", cert["submitted_date"])
        if status in ("submitted", "verified") and not submitted_date:
            submitted_date = today_date().isoformat()
        elif status in ("pending", "in_progress") and body.get("clear_submitted_date"):
            submitted_date = None

        cert_ref = (body.get("certificate_ref") if "certificate_ref" in body else cert["certificate_ref"]) or ""
        notes = (body.get("notes") if "notes" in body else cert["notes"]) or ""

        due_changed = due_obj.isoformat() != cert["due_date"]
        reset_7d = 0 if due_changed else cert["reminder_sent_7d"]
        reset_due = 0 if due_changed else cert["reminder_sent_due"]
        reset_over = 0 if due_changed else cert["reminder_sent_overdue"]

        conn.execute(
            """
            UPDATE life_certificates
            SET year = ?, due_date = ?, submitted_date = ?, status = ?,
                certificate_ref = ?, notes = ?,
                reminder_sent_7d = ?, reminder_sent_due = ?, reminder_sent_overdue = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                due_obj.year,
                due_obj.isoformat(),
                submitted_date,
                status,
                cert_ref[:60],
                notes[:500],
                reset_7d,
                reset_due,
                reset_over,
                utc_now_iso(),
                cert["id"],
            ),
        )

        if status != cert["status"] and status in ("submitted", "verified"):
            conn.execute(
                """
                INSERT INTO notifications (user_id, title, message, level, due_date, is_read, created_at)
                VALUES (?, ?, ?, 'success', ?, 0, ?)
                """,
                (
                    uid,
                    f"Life Certificate {status.capitalize()}!",
                    f"Great job! Your Life Certificate for {due_obj.year} is marked as {status.upper()}"
                    + (f" (Ref: {cert_ref})." if cert_ref else "."),
                    due_obj.isoformat(),
                    utc_now_iso(),
                ),
            )
        conn.commit()
        self.send_json(200, {"ok": True, **build_dashboard_payload(conn, uid)})

    def handle_update_profile(self, conn: sqlite3.Connection, uid: int, body: Dict[str, Any]) -> None:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if not user:
            self.send_json(404, {"ok": False, "error": "User not found."})
            return
        full_name = ((body.get("full_name") if "full_name" in body else user["full_name"]) or "").strip()
        ppo_number = ((body.get("ppo_number") if "ppo_number" in body else user["ppo_number"]) or "").strip()
        pension_type = ((body.get("pension_type") if "pension_type" in body else user["pension_type"]) or "").strip()
        phone = ((body.get("phone") if "phone" in body else user["phone"]) or "").strip()
        office_id = body.get("office_id", user["office_id"])
        lead_days = body.get("reminder_lead_days", user["reminder_lead_days"])
        font_scale = body.get("font_scale", user["font_scale"])
        high_contrast = 1 if body.get("high_contrast", user["high_contrast"]) else 0

        try:
            lead_days = max(1, min(60, int(lead_days)))
        except Exception:
            lead_days = 7
        if font_scale not in ("normal", "large", "xlarge"):
            font_scale = "normal"

        conn.execute(
            """
            UPDATE users
            SET full_name = ?, ppo_number = ?, pension_type = ?, phone = ?,
                office_id = ?, reminder_lead_days = ?, font_scale = ?, high_contrast = ?
            WHERE id = ?
            """,
            (
                full_name[:80],
                ppo_number[:40],
                pension_type[:60],
                phone[:30],
                office_id,
                lead_days,
                font_scale,
                high_contrast,
                uid,
            ),
        )
        # Re-arm 7-day notification if lead days changed
        if int(lead_days) != int(user["reminder_lead_days"] or 7):
            conn.execute(
                "UPDATE life_certificates SET reminder_sent_7d = 0 WHERE user_id = ? AND status NOT IN ('submitted','verified')",
                (uid,),
            )
        conn.commit()
        self.send_json(200, {"ok": True, **build_dashboard_payload(conn, uid)})

    def serve_static(self, req_path: str) -> None:
        if req_path == "/" or req_path == "":
            req_path = "/index.html"
        rel = urllib.parse.unquote(req_path).lstrip("/").replace("/", os.sep)
        # Block backend internals from being served over HTTP
        if rel.startswith("backend" + os.sep) or rel.startswith("android-app" + os.sep) or rel.startswith(".git"):
            self.send_response(403)
            self.end_headers()
            return
        full_path = os.path.realpath(os.path.join(WEB_ROOT, rel))
        web_real = os.path.realpath(WEB_ROOT)
        if not full_path.startswith(web_real) or not os.path.isfile(full_path):
            self.send_json(404, {"ok": False, "error": "File not found."})
            return

        mime, _ = mimetypes.guess_type(full_path)
        if not mime:
            mime = "application/octet-stream"
        try:
            with open(full_path, "rb") as fh:
                content = fh.read()
        except OSError:
            self.send_response(500)
            self.end_headers()
            return

        self.send_response(200)
        self.send_header("Content-Type", f"{mime}; charset=utf-8" if mime.startswith("text/") or mime in ("application/javascript", "application/json") else mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.end_headers()
        self.wfile.write(content)


def main() -> None:
    init_db()
    evaluate_all_reminders()

    stop_event = threading.Event()
    worker = threading.Thread(target=reminder_worker, args=(stop_event,), daemon=True)
    worker.start()

    server = ThreadingHTTPServer((HOST, PORT), PensionwiseHandler)
    print("=" * 60)
    print("  PENSIONWISE — Senior Citizen Life Certificate Assistant")
    print("=" * 60)
    print(f"  Website URL : http://127.0.0.1:{PORT}")
    print(f"  API Health  : http://127.0.0.1:{PORT}/api/health")
    print(f"  Database    : {DB_PATH}")
    print("  Demo Login  : Entry Name = senior_demo | Password = Pension@2026")
    print("  1-Week Alert: Background scheduler active (checks every 60s)")
    print("  Press Ctrl+C to stop.")
    print("=" * 60)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Pensionwise server...")
    finally:
        stop_event.set()
        server.server_close()


if __name__ == "__main__":
    main()
