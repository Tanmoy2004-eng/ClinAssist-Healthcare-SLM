"""Generate SYNTHETIC instructions (invented drug names, no patient data) with independently computed expectations."""
import json, pathlib, random

random.seed(7)
NAMES = ["Zorvex", "Qelta", "Mirano", "Pexa", "Lumen", "Ardov", "Tevin", "Kalor", "Nuvia", "Sorel", "Vantil", "Brexo"]
FORMS = [("Tab", "Tablet", "500 mg"), ("Tab", "Tablet", "10 mg"), ("Cap", "Capsule", "250 mg"), ("Syp", "Syrup", "5 ml"), ("Susp", "Suspension", "10 ml")]
FREQ = [("BD", "twice a day"), ("B.D.", "twice a day"), ("bd", "twice a day"), ("TDS", "three times a day"), ("t.d.s.", "three times a day"),
        ("QID", "four times a day"), ("OD", "once a day"), ("TID", "three times a day"), ("BID", "twice a day")]
TIMING = [(None, None), ("AC", "before food"), ("PC", "after food"), ("after food", "after food"), ("before meals", "before food")]
DUR = [(None, None), ("for 5 days", "for 5 days"), ("x 3 days", "for 3 days"), ("x 2 weeks", "for 2 weeks"), ("for 1 week", "for 1 week"), ("x 7 days", "for 7 days")]

cases = []
for _ in range(95):
    f, full, amt = random.choice(FORMS); nm = random.choice(NAMES); fq, fqt = random.choice(FREQ)
    tm, tmt = random.choice(TIMING); du, dut = random.choice(DUR)
    text = " ".join(x for x in (f, nm, amt, fq, tm, du) if x)
    en = f"Take {full} {nm}, {amt}, " + " ".join(x for x in (fqt, tmt, dut) if x) + "."
    shorts = [f.lower(), amt.split()[1], fq.replace(".", "").lower()] + ([tm.lower()] if tm and " " not in tm else [])
    cases.append({"input": text, "expect_en": en, "flag": False, "fields": {"drug_name": nm, "frequency": fqt, "duration": (dut or "").replace("for ", "")}, "short_forms": shorts})
for nm in NAMES[:6]:
    cases.append({"input": f"Tab {nm} 10 mg HS", "expect_en": f"Take Tablet {nm}, 10 mg, at bedtime.", "flag": False, "fields": {"drug_name": nm, "frequency": "at bedtime", "duration": ""}, "short_forms": ["tab", "mg", "hs"]})
for nm in NAMES[:5]:
    cases.append({"input": f"Inj {nm} 40 mg IV Q8H", "expect_en": f"Give Injection {nm}, 40 mg, into a vein (intravenous), every 8 hours.", "flag": False, "fields": {"drug_name": nm, "frequency": "every 8 hours", "duration": ""}, "short_forms": ["inj", "mg", "iv", "q8h"]})
for nm in NAMES[:4]:
    cases.append({"input": f"Tab {nm} 500 mg 1-0-1 PC for 3 days",
                  "expect_en": f"Take Tablet {nm}, 500 mg, 1 tablet in the morning, 1 tablet at night, after food for 3 days.", "flag": False,
                  "fields": {"drug_name": nm, "duration": "3 days"}, "short_forms": ["tab", "mg", "pc"]})
for nm in NAMES[:4]:
    cases.append({"input": f"Tab {nm} 5 mg SOS for pain", "expect_en": f"Take Tablet {nm}, 5 mg, only when required (for pain).", "flag": False,
                  "fields": {"drug_name": nm}, "short_forms": ["tab", "mg", "sos"]})
for nm in NAMES[:3]:
    cases.append({"input": f"Tab {nm} 5 mg SOS", "flag": True, "fields": {"drug_name": nm}, "short_forms": ["tab", "mg", "sos"]})   # condition missing -> review
out = pathlib.Path(__file__).resolve().parent.parent / "data" / "synthetic_cases.jsonl"
out.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in cases), "utf-8")
print(len(cases), "synthetic cases ->", out)
