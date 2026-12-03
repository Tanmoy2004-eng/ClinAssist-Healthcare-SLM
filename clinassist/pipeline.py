"""Orchestrates stages 1-5: mask -> normalise -> parse -> render -> validate -> result JSON."""
import re

from . import config, llm
from .dictionary import Dictionary, LANGS
from .parser import parse
from .pii import PIIMasker, PLACEHOLDER
from .preprocess import normalize, split_lines, HEADER_RE
from .render import render, render_blocked, render_general
from .validate import check
from . import render as _r

_DIC = None


def get_dictionary(reload=False):
    global _DIC
    if _DIC is None or reload:
        _DIC = Dictionary()
    return _DIC


def _fmt_amount(dic, q, L="en"):
    return f"{q[0]} {dic.entry('units', q[1])[L]}" if q else ""


def _structured(dic, p):
    f = dic.entry("forms", p.form)["full"] if p.form else ""
    freq = ""
    if p.freq == "SLOT":
        freq = "pattern " + "-".join(p.slots)
    elif p.freq and p.freq.startswith("Q") and p.freq.endswith("H"):
        freq = dic.data["qh"]["en"].format(n=p.freq[1:-1])
    elif p.freq:
        freq = dic.entry("frequencies", p.freq)["en"]
    dur = ""
    if p.duration:
        v, u = p.duration; du = dic.data["duration_units"][u]["en"]
        dur = f"{v} {du[0] if v == '1' else du[1]}"
    special = []
    if p.cond:
        special.append("for " + dic.entry("conditions", p.cond)["en"])
    if p.count:
        special.append(f"{p.count} {'tablet(s)' if p.form == 'TAB' else 'capsule(s)'}")
    return {
        "drug_form": f, "drug_name": p.name,
        "strength": _fmt_amount(dic, p.strength), "dose": _fmt_amount(dic, p.dose),
        "frequency": freq, "route": dic.entry("routes", p.route)["en"] if p.route else "",
        "timing": dic.entry("timing", p.timing)["en"] if p.timing else "",
        "duration": dur, "special_instructions": "; ".join(special),
    }


def _empty_struct():
    return {k: "" for k in ("drug_form", "drug_name", "strength", "dose", "frequency", "route", "timing", "duration", "special_instructions")}


def process_line(masked_line: str, dic, use_llm=False) -> dict:
    pii_in_line = PLACEHOLDER.findall(masked_line)
    clean = PLACEHOLDER.sub(" ", masked_line)
    norm = normalize(clean, dic)
    p = parse(norm, dic)
    base = {"original_text": masked_line, "masked_text": masked_line}

    if p.kind == "general" and not p.abbrevs and (pii_in_line or HEADER_RE.match(norm) or not re.search(r"[A-Za-z0-9]", norm)):
        return {**base, "skipped": True, "reason": "Patient/administrative detail line (not an instruction)"}

    reasons = [i[1] for i in p.issues]
    penalty = sum(i[2] for i in p.issues)
    blocked = p.blocked
    llm_used = False

    if p.kind == "general":
        if p.general and not p.leftover and not blocked:
            outputs = render_general(p, dic)
            struct = _empty_struct(); struct["special_instructions"] = dic.entry("general", p.general[0])["en"]
            blocked = False; penalty = 0
        else:
            blocked = True
            outputs = render_blocked(p, dic)
            struct = _empty_struct()
    elif blocked:
        outputs = render_blocked(p, dic)
        struct = _structured(dic, p)
    else:
        outputs = render(p, dic)
        struct = _structured(dic, p)
        fails = check(dic, norm, p, outputs)
        if fails:
            reasons += ["Faithfulness check failed: " + f for f in fails]
            blocked = True; outputs = render_blocked(p, dic)
        elif use_llm and llm.available():
            cand = llm.polish(outputs["en"])
            if cand and not check(dic, norm, p, {**outputs, "en": cand}, langs=("en",)):
                outputs["en"] = cand; llm_used = True

    conf = 0.4 if blocked else max(0.0, round(1.0 - penalty, 2))
    needs = blocked or conf < config.CONF_THRESHOLD
    abbrevs = [{k: v for k, v in a.items() if k != "_amb"} for a in p.abbrevs]
    return {
        **base, "skipped": False,
        "detected_abbreviations": abbrevs,
        "structured": struct,
        "simple_english": outputs["en"], "bengali": outputs["bn"], "hindi": outputs["hi"],
        "confidence": conf, "needs_human_review": needs,
        "review_reasons": reasons if needs else [],
        "review_notes": p.notes + ([i[1] for i in p.issues] if (not needs and p.issues) else []),
        "ambiguous_meanings": [{"short_form": a["short_form"], "meanings": a["meanings"]} for a in p.ambiguous],
        "llm_polish_used": llm_used,
        "pii_masked_in_line": len(pii_in_line),
        "disclaimer": dic.disclaimer,
    }


def explain(text: str, use_llm=False, dic=None) -> dict:
    dic = dic or get_dictionary()
    masker = PIIMasker(use_ner=config.NER_ENABLED)
    masked, mapping = masker.mask(text)
    results, skipped = [], []
    for line in split_lines(normalize(masked, dic), dic):   # normalise first so 'B.D. AC' is not split at the dot
        r = process_line(line, dic, use_llm)
        r["original_text"] = masker.unmask(r["original_text"], mapping)   # restore only for display
        if r.get("skipped"):
            skipped.append({"text": r["original_text"], "reason": r["reason"]})
        else:
            results.append(r)
    return {
        "results": results, "skipped_lines": skipped,
        "pii_items_masked": len(mapping),
        "translation_signoff": dic.signed_off,
        "disclaimer": dic.disclaimer,
        "_mapping_not_persisted": True,
    }
