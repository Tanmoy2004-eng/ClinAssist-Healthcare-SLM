from clinassist.pipeline import explain


def one(text):
    r = explain(text)["results"]
    assert len(r) == 1, r
    return r[0]


def test_example1_bd():
    r = one("Tab X 500 mg BD for 5 days.")
    assert r["simple_english"] == "Take Tablet X, 500 mg, twice a day for 5 days."
    assert r["bengali"] == "Tablet X, ৫০০ মিলিগ্রাম, দিনে দুইবার করে ৫ দিন গ্রহণ করুন।"
    assert r["hindi"] == "Tablet X, 500 मिलीग्राम, दिन में दो बार, 5 दिन तक लें।"
    assert r["needs_human_review"] is False and r["confidence"] >= 0.9
    assert r["structured"]["drug_name"] == "X" and r["structured"]["strength"] == "500 mg"


def test_example2_hs_no_duration_is_note_not_advice():
    r = one("Tab Y 10 mg HS")
    assert r["simple_english"] == "Take Tablet Y, 10 mg, at bedtime."
    assert r["bengali"] == "Tablet Y, ১০ মিলিগ্রাম, শোওয়ার সময় (রাতে ঘুমানোর আগে) গ্রহণ করুন।"
    assert r["hindi"] == "Tablet Y, 10 मिलीग्राम, सोते समय लें।"
    assert any("Duration not specified" in n for n in r["review_notes"])
    assert "day" not in r["simple_english"]


def test_example3_sos_without_condition_flags():
    r = one("Tab Z 5 mg SOS")
    assert r["simple_english"] == "Take Tablet Z, 5 mg, only when required."
    assert r["needs_human_review"] is True
    assert any("condition" in x for x in r["review_reasons"])


def test_example4_syrup():
    r = one("Syp Q 5 ml TDS after food x 3 days")
    assert r["simple_english"] == "Take Syrup Q, 5 ml, three times a day after food for 3 days."
    assert "৫ মিলিলিটার" in r["bengali"] and "খাওয়ার পরে" in r["bengali"] and "৩ দিন" in r["bengali"]
    assert "5 मिलीलीटर" in r["hindi"] and "खाने के बाद" in r["hindi"] and "3 दिन तक" in r["hindi"]
    assert r["needs_human_review"] is False


def test_example5_od_drops_ambiguous_shows_both_meanings():
    r = one("OD drops")
    assert r["needs_human_review"] is True
    assert "once a day" in r["simple_english"] and "right eye" in r["simple_english"]
    assert "ডান চোখ" in r["bengali"] and "दाईं आँख" in r["hindi"]
    assert r["ambiguous_meanings"]


def test_example6_unreadable_dose():
    r = one("Tab W ??? BD")
    assert r["needs_human_review"] is True
    assert "Take Tablet" not in r["simple_english"]


def test_dotted_and_case_variants():
    for t in ("Tab X 500 mg B.D. for 5 days", "tab X 500mg bd for 5 days", "Tab X 500 mg b.i.d. x 5 days"):
        assert one(t)["simple_english"] == "Take Tablet X, 500 mg, twice a day for 5 days."


def test_frequency_dictionary_minimum():
    for abbr, phrase in {"OD": "once a day", "BD": "twice a day", "BID": "twice a day", "TDS": "three times a day", "TID": "three times a day",
                         "QID": "four times a day", "HS": "at bedtime", "STAT": "immediately", "Q4H": "every 4 hours", "Q6H": "every 6 hours",
                         "Q8H": "every 8 hours", "Q12H": "every 12 hours"}.items():
        assert phrase in one(f"Tab X 10 mg {abbr}")["simple_english"], abbr
    r = one("Tab X 500 mg 1-1-1 AC")
    assert "1 tablet in the morning, 1 tablet in the afternoon, 1 tablet at night" in r["simple_english"]
    assert "before food" in r["simple_english"]
    r2 = one("Tab X 500 mg 1-0-1 PC"); assert "afternoon" not in r2["simple_english"] and "0 tablet" not in r2["simple_english"]


def test_numbers_preserved_exactly():
    r = one("Tab X 2.5 mg TDS x 10 days")
    assert "2.5 mg" in r["simple_english"] and "10 days" in r["simple_english"]
    assert "২.৫ মিলিগ্রাম" in r["bengali"] and "১০ দিন" in r["bengali"]


def test_two_drugs_on_one_line_are_split_and_each_checked():
    for t in ("Tab X 500 mg BD x 5 days, Tab Y 10 mg HS", "Tab X 500 mg BD x 5 days.Tab Y 10 mg HS", "Tab X 500 mg BD for 5 days Tab Y 10 mg HS"):
        r = explain(t)["results"]
        assert [x["simple_english"] for x in r] == ["Take Tablet X, 500 mg, twice a day for 5 days.", "Take Tablet Y, 10 mg, at bedtime."], t
        assert not any(x["needs_human_review"] for x in r)


def test_plain_english_interval():
    assert "every 8 hours" in one("Tab X 500 mg every 8 hours")["simple_english"]
    assert one("Tab X 500 mg every 5 hours")["needs_human_review"]       # unsupported interval stays flagged


def test_eye_drops_not_split():
    r = explain("Eye drops Z 2 drops OD")["results"]
    assert len(r) == 1 and r[0]["needs_human_review"]
