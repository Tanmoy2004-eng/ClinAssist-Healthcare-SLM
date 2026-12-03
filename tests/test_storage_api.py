import sqlite3
import pytest
from fastapi.testclient import TestClient
from clinassist import config
from clinassist.storage import Store


def test_encryption_audit_and_queue(tmp_path):
    s = Store(tmp_path / "t.sqlite", passphrase="correct horse")
    from clinassist.pipeline import explain
    r = explain("Tab Z 5 mg SOS")["results"][0]
    s.enqueue(r)
    raw = sqlite3.connect(tmp_path / "t.sqlite").execute("SELECT payload FROM review").fetchone()[0]
    assert b"Tablet Z" not in raw                              # payload encrypted at rest
    assert s.queue()[0]["payload"]["simple_english"].startswith("Take Tablet Z")
    s.resolve(1, "rev1", "approve")
    audit = sqlite3.connect(tmp_path / "t.sqlite").execute("SELECT * FROM audit").fetchall()
    assert audit and all("Tablet" not in str(a) and "Z" not in str(a[3:4]) for a in audit)
    with pytest.raises(Exception):
        Store(tmp_path / "t.sqlite", passphrase="wrong").dec(raw)


def test_refuses_to_store_without_key(tmp_path):
    s = Store(tmp_path / "n.sqlite", passphrase=None)
    s.key = None
    with pytest.raises(RuntimeError):
        s.enqueue({"structured": {}, "simple_english": "", "bengali": "", "hindi": "", "detected_abbreviations": [], "confidence": 0.1, "masked_text": "x", "review_reasons": []})


def test_api_flow():
    from clinassist import api
    c = TestClient(api.app)
    r = c.post("/api/explain", json={"text": "Tab X 500 mg BD for 5 days"}).json()
    assert r["results"][0]["simple_english"].startswith("Take Tablet X")
    assert r["disclaimer"]["bn"] and r["disclaimer"]["hi"] and r["disclaimer"]["en"].startswith("This tool only explains")
    assert c.get("/api/review").status_code == 401                 # reviewer role required
    assert c.get("/api/selfcheck").json()["ok"] is True
    assert c.post("/api/explain-file", files={"file": ("a.txt", b"Tab X 500 mg BD")}).status_code == 200
    assert c.post("/api/explain-file", files={"file": ("a.exe", b"x")}).status_code == 400
    assert c.get("/").status_code == 200
    api._store = Store(config.STATE_DIR / "api.sqlite", passphrase="pw")
    api.store().create_user("rev", "secret", "reviewer")
    tok = c.post("/api/login", json={"username": "rev", "password": "secret"}).json()["token"]
    assert c.get("/api/review", headers={"Authorization": "Bearer " + tok}).status_code == 200
    assert c.post("/api/login", json={"username": "rev", "password": "bad"}).status_code == 401
