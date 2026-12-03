"""Stage 5 - faithfulness check: compare what the source says with what each output says."""
import re
from collections import Counter

from .dictionary import NUM, LANGS
from .parser import SLOT
from .pii import PLACEHOLDER

_ASCII = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
NUMRE = re.compile(NUM)


def _numbers_source(text):
    t = PLACEHOLDER.sub(" ", text)
    for m in SLOT.finditer(t):                         # zeros in 1-0-1 are patterns, not doses
        t = t.replace(m.group(0), " ".join(v for v in NUMRE.findall(m.group(0)) if v not in ("0", "0.0", "00")))
    return Counter(NUMRE.findall(t))


def _phrases(dic, L):
    items = []
    for sec in ("frequencies", "timing", "routes", "conditions", "general"):
        for code, e in dic.data[sec].items():
            items.append((sec, code, e[L]))
    for code, e in dic.data["slots"].items():
        items.append(("slots", code, e[L]))
    return items


def _entities_from_text(dic, L, text, name):
    t = text.translate(_ASCII)
    if name:
        t = t.replace(name, "\0" * len(name))
    ents = set()
    rx = re.compile(re.escape(dic.data["qh"][L]).replace(r"\{n\}", r"(\d+)"))
    for m in rx.finditer(t):
        ents.add(("qh", m.group(1)))
        t = t.replace(m.group(0), "\0" * len(m.group(0)))
    for sec, code, ph in sorted(_phrases(dic, L), key=lambda x: -len(x[2])):
        if L == "en":
            hit = re.search(r"(?<![A-Za-z])" + re.escape(ph) + r"(?![A-Za-z])", t, re.I)
        else:
            hit = re.search(re.escape(ph), t)
        if hit:
            ents.add((sec, code))
            t = t[:hit.start()] + "\0" * (hit.end() - hit.start()) + t[hit.end():]
    units = sorted(((c, e[L]) for c, e in dic.data["units"].items()), key=lambda x: -len(x[1]))
    for code, ph in units:
        pat = (r"(?<=[\d½] )" if L == "en" else "") + re.escape(ph) + (r"(?![A-Za-z])" if L == "en" else "")
        hit = re.search(pat, t)
        if hit:
            ents.add(("units", code))
            t = t[:hit.start()] + "\0" * (hit.end() - hit.start()) + t[hit.end():]
    return ents


def _entities_from_source(dic, text):
    t = PLACEHOLDER.sub(" ", text)
    ents = set()
    from .parser import QH
    for m in QH.finditer(t):
        ents.add(("qh", m.group(1) or m.group(2)))
    for sec in ("frequencies", "timing", "routes", "conditions", "general"):
        for m in dic.alias_re[sec].finditer(t):
            ents.add((sec, dic.code_of(sec, m.group(1))))
    for m in dic.qty_re.finditer(t):
        ents.add(("units", dic.code_of("units", m.group(2))))
    for m in SLOT.finditer(t):
        vals = NUMRE.findall(m.group(0))
        for nm, v in zip(dic.data["slots"], vals):
            if v not in ("0", "0.0", "00"):
                ents.add(("slots", nm))
    # a bare word like 'cough' only counts when the parser's condition regex would take it
    ents = {e for e in ents if e[0] != "conditions"} | {("conditions", dic.code_of("conditions", m.group(1)))
                                                          for m in dic.cond_re.finditer(t)}
    return ents


def check(dic, source_norm, parsed, outputs, langs=LANGS):
    """Return list of failure strings (empty = faithful)."""
    fails = []
    exp_nums = _numbers_source(source_norm)
    exp_ents = _entities_from_source(dic, source_norm)
    for L in langs:
        txt = outputs[L]
        if parsed.name and parsed.name not in txt:
            fails.append(f"[{L}] drug name '{parsed.name}' missing or altered")
        got_nums = Counter(NUMRE.findall(txt.translate(_ASCII)))
        if got_nums != exp_nums:
            miss, extra = exp_nums - got_nums, got_nums - exp_nums
            fails.append(f"[{L}] numbers differ (missing {dict(miss)}, extra {dict(extra)})")
        got_ents = _entities_from_text(dic, L, txt, parsed.name)
        if got_ents != exp_ents:
            fails.append(f"[{L}] clinical terms differ (missing {sorted(exp_ents - got_ents)}, extra {sorted(got_ents - exp_ents)})")
    return fails
