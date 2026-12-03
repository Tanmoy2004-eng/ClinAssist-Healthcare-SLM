"""SQLite store: users (scrypt), audit log (no PHI), review queue (masked text only, AES-256-GCM payloads)."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
import functools

from . import config

ROLES = ("clinician", "reviewer", "admin")
_LOCK = threading.RLock()


def _locked(fn):
    @functools.wraps(fn)
    def w(*a, **k):
        with _LOCK:
            return fn(*a, **k)
    return w


def _scrypt(secret: str, salt: bytes, n=2 ** 14) -> bytes:
    return hashlib.scrypt(secret.encode(), salt=salt, n=n, r=8, p=1, dklen=32)


class Store:
    def __init__(self, path=None, passphrase=None):
        config.STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path or config.DB_PATH), check_same_thread=False)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v BLOB);
        CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt BLOB, hash BLOB, role TEXT);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts TEXT, role TEXT, action TEXT, confidence REAL, status TEXT);
        CREATE TABLE IF NOT EXISTS review(id INTEGER PRIMARY KEY, ts TEXT, masked_text TEXT, payload BLOB, reasons TEXT,
                                         status TEXT DEFAULT 'pending', reviewer TEXT, resolution BLOB);
        """)
        self.db.execute("CREATE TABLE IF NOT EXISTS review_tickets(ticket TEXT PRIMARY KEY, item_id INTEGER NOT NULL)")
        self.key = None
        pw = passphrase or config.PASSPHRASE
        if pw:
            row = self.db.execute("SELECT v FROM meta WHERE k='salt'").fetchone()
            salt = row[0] if row else os.urandom(16)
            if not row:
                self.db.execute("INSERT INTO meta VALUES('salt',?)", (salt,)); self.db.commit()
            self.key = _scrypt(pw, salt)

    # --- AES-256-GCM ------------------------------------------------------
    def enc(self, obj) -> bytes:
        if not self.key:
            raise RuntimeError("Set CLINASSIST_PASSPHRASE to store review data (encryption key required)")
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        nonce = os.urandom(12)
        return nonce + AESGCM(self.key).encrypt(nonce, json.dumps(obj, ensure_ascii=False).encode(), None)

    def dec(self, blob: bytes):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return json.loads(AESGCM(self.key).decrypt(blob[:12], blob[12:], None))

    # --- users / sessions -------------------------------------------------
    sessions = {}

    @_locked
    def create_user(self, name, password, role):
        if role not in ROLES:
            raise ValueError("bad role")
        salt = os.urandom(16)
        self.db.execute("INSERT OR REPLACE INTO users VALUES(?,?,?,?)", (name, salt, _scrypt(password, salt), role))
        self.db.commit()

    @_locked
    def login(self, name, password):
        row = self.db.execute("SELECT salt,hash,role FROM users WHERE name=?", (name,)).fetchone()
        if not row or not hmac.compare_digest(_scrypt(password, row[0]), row[1]):
            return None
        tok = secrets.token_urlsafe(24)
        self.sessions[tok] = (name, row[2], time.time() + 8 * 3600)
        self.audit(row[2], "login")
        return tok

    @_locked
    def who(self, token):
        s = self.sessions.get(token)
        return (s[0], s[1]) if s and s[2] > time.time() else None

    @_locked
    def logout(self, token):
        self.sessions.pop(token, None)

    # --- audit (never contains patient data) -------------------------------
    @_locked
    def audit(self, role, action, confidence=None, status=None):
        self.db.execute("INSERT INTO audit(ts,role,action,confidence,status) VALUES(datetime('now'),?,?,?,?)",
                        (role, action, confidence, status))
        self.db.commit()

    # --- review queue --------------------------------------------------------
    @_locked
    def enqueue(self, result: dict):
        payload = {k: result[k] for k in ("structured", "simple_english", "bengali", "hindi", "detected_abbreviations", "confidence")}
        cur = self.db.execute("INSERT INTO review(ts,masked_text,payload,reasons) VALUES(datetime('now'),?,?,?)",
                        (result["masked_text"], self.enc(payload), json.dumps(result["review_reasons"])))
        ticket = secrets.token_urlsafe(32)
        self.db.execute("INSERT INTO review_tickets VALUES(?,?)", (ticket, cur.lastrowid))
        self.db.commit()
        self.audit("system", "enqueue", result["confidence"], "pending")
        return ticket

    @_locked
    def progress(self, tickets):
        out = {}
        for ticket in tickets:
            row = self.db.execute("SELECT review.status FROM review_tickets JOIN review ON review.id=review_tickets.item_id WHERE ticket=?", (ticket,)).fetchone()
            if row: out[ticket] = row[0]
        return out

    @_locked
    def queue(self, status="pending"):
        rows = self.db.execute("SELECT id,ts,masked_text,payload,reasons,status FROM review WHERE status=?", (status,)).fetchall()
        return [{"id": r[0], "ts": r[1], "masked_text": r[2], "payload": self.dec(r[3]),
                 "reasons": json.loads(r[4]), "status": r[5]} for r in rows]

    @_locked
    def resolve(self, item_id, reviewer, action, edited=None):
        if action not in ("approve", "edit", "reject"):
            raise ValueError("bad action")
        res = self.enc(edited) if edited else None
        self.db.execute("UPDATE review SET status=?, reviewer=?, resolution=? WHERE id=?",
                        (action + "d" if action != "edit" else "edited", reviewer, res, item_id))
        self.db.commit()
        self.audit("reviewer", f"review_{action}", None, action)
