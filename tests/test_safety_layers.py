import json, os
from clinassist import netguard, selfcheck
from clinassist.dictionary import Dictionary
from clinassist.parser import parse
from clinassist.pii import PIIMasker
from clinassist.pipeline import explain
from clinassist.preprocess import normalize
from clinassist.render import render
from clinassist.validate import check

DIC = Dictionary()


def _out(text):
    n = normalize(text, DIC); p = parse(n, DIC); o = render(p, DIC); return n, p, o


def test_validator_catches_dropped_and_added_content():
    n, p, o = _out("Tab X 500 mg BD for 5 days")
    assert check(DIC, n, p, o) == []
    bad = dict(o, en=o["en"].replace("500", "50"));                      assert check(DIC, n, p, bad)
    bad = dict(o, en=o["en"].replace("twice", "three times"));            assert check(DIC, n, p, bad)
    bad = dict(o, bn=o["bn"].replace("৫ দিন", ""));                       assert check(DIC, n, p, bad)
    bad = dict(o, hi=o["hi"] + " खाने के बाद");                           assert check(DIC, n, p, bad)   # extra clinical term
    bad = dict(o, en=o["en"].replace("Tablet X", "Tablet Y"));            assert check(DIC, n, p, bad)
    bad = dict(o, en=o["en"].replace("Take", "Take 1 extra"));            assert check(DIC, n, p, bad)   # extra number


def test_llm_output_rejected_when_unfaithful(monkeypatch):
    from clinassist import llm, config
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "polish", lambda s: "Please take Tablet X, 50 mg, twice a day for 5 days.")
    r = explain("Tab X 500 mg BD for 5 days", use_llm=True)["results"][0]
    assert r["simple_english"] == "Take Tablet X, 500 mg, twice a day for 5 days." and not r["llm_polish_used"]
    monkeypatch.setattr(llm, "polish", lambda s: "Please take Tablet X, 500 mg, twice a day for 5 days.")
    r = explain("Tab X 500 mg BD for 5 days", use_llm=True)["results"][0]
    assert r["llm_polish_used"] and r["simple_english"].startswith("Please take")


def test_pii_masked_before_processing_and_restored_for_display():
    txt = ("Patient Name: Ramesh Das\nDOB: 12/03/1980\nPhone: 9876543210\nAadhaar 1234 5678 9012\nMRN: A-123456\n"
           "Email: r.das@example.com\nAddress: 12 Lake Road, Bolpur\nTab X 500 mg BD for 5 days")
    m, mapping = PIIMasker().mask(txt)
    for secret in ("Ramesh", "12/03/1980", "9876543210", "1234 5678 9012", "A-123456", "r.das@example.com", "Lake Road"):
        assert secret not in m, secret
    assert "Tab X 500 mg BD for 5 days" in m
    out = explain(txt)
    assert len(out["results"]) == 1 and out["results"][0]["simple_english"].startswith("Take Tablet X")
    assert out["pii_items_masked"] >= 6
    blob = json.dumps(out["results"], ensure_ascii=False)
    assert "Ramesh" not in blob and "9876543210" not in blob
    assert out["skipped_lines"]


def test_dose_not_mistaken_for_pii():
    r = explain("Tab X 100000 mg BD x 10 days\nInj Y 1-1-10 IV")["results"]
    assert "100000 mg" in r[0]["simple_english"]


def test_netguard_blocks_outside_world():
    c = selfcheck.run()
    assert selfcheck.ok(c), c
    import socket, pytest
    with pytest.raises(OSError):
        socket.create_connection(("93.184.216.34", 80), timeout=1)


def test_unusual_dose_is_never_corrected_only_flagged_or_kept():
    r = explain("Tab X 5000 mg BD x 5 days")["results"][0]
    assert "5000 mg" in r["simple_english"]            # kept exactly, never "corrected"


def test_no_drug_name_translation():
    r = explain("Tab Paracetamol 500 mg BD")["results"][0]
    assert "Paracetamol" in r["bengali"] and "Paracetamol" in r["hindi"]
