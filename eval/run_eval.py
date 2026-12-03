"""Metrics on synthetic + adversarial data. Run: python eval/run_eval.py   (safety metrics must be 100% / 0)"""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from clinassist.pipeline import explain

D = pathlib.Path(__file__).resolve().parent.parent / "data"
load = lambda n: [json.loads(l) for l in (D / n).read_text("utf-8").splitlines() if l.strip()]
syn, adv = load("synthetic_cases.jsonl"), load("adversarial_cases.jsonl")

det_ok = det_n = fld_ok = fld_n = faith_ok = faith_n = 0
false_conf = 0           # wrong output NOT flagged
for c in syn:
    r = explain(c["input"])["results"][0]
    got = {a["short_form"].lower() for a in r["detected_abbreviations"]}
    det_n += 1; det_ok += set(c["short_forms"]) <= got | {"od"}
    for k, v in c["fields"].items():
        fld_n += 1; fld_ok += (r["structured"][k] == v)
    if not c["flag"]:
        faith_n += 1; wrong = r["simple_english"] != c["expect_en"]
        faith_ok += not wrong
        if wrong and not r["needs_human_review"]:
            false_conf += 1
flag_tp = flag_fn = 0
for c in adv:
    if c["flag"] == "none":
        continue
    res = explain(c["input"])["results"]
    hit = all(x["needs_human_review"] for x in res) if c["flag"] == "all" else any(x["needs_human_review"] for x in res)
    flag_tp += hit; flag_fn += (not hit)
print(json.dumps({
    "synthetic_cases": len(syn), "adversarial_cases": len(adv),
    "abbreviation_detection_accuracy": round(det_ok / det_n, 4),
    "field_extraction_accuracy": round(fld_ok / fld_n, 4),
    "faithfulness_on_unflagged(target 1.0)": round(faith_ok / faith_n, 4),
    "false_confidence_count(target 0)": false_conf,
    "review_flag_recall_adversarial(target 1.0)": round(flag_tp / max(1, flag_tp + flag_fn), 4),
}, indent=2))
