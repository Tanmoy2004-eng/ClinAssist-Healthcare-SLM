"""Stage 3 - deterministic abbreviation detection and field extraction."""
import re
from dataclasses import dataclass, field

from .dictionary import NUM

UNREADABLE = re.compile(r"\?+|\billegible\b|\bunreadable\b|\bx{3,}\b|_{2,}", re.I)
SLOT = re.compile(rf"(?<![\d.\-/½]){NUM}(?:\s*-\s*{NUM}){{2,3}}(?![\d½]|\.\d)")
QH = re.compile(r"(?<![A-Za-z0-9])(?:q\s?(\d{1,2})\s?h(?:rs?|ours?)?|every\s+(\d{1,2})\s*(?:hours?|hrs?))(?![A-Za-z0-9])", re.I)
COUNT = re.compile(rf"(?<![\w.])({NUM})\s*(tabs?|tablets?|caps?|capsules?)(?![A-Za-z])", re.I)
DURATION = re.compile(
    r"(?:(?:(?<![A-Za-z])for\s+|(?<![A-Za-z])x\s*|×\s*)(\d+)|(?<![\w.])(\d+))\s*"
    r"(days?|d|weeks?|wks?|w|months?|mos?)(?![A-Za-z])", re.I)
DUR_UNIT = {"d": "day", "day": "day", "days": "day", "w": "week", "wk": "week", "wks": "week", "week": "week",
            "weeks": "week", "mo": "month", "mos": "month", "month": "month", "months": "month"}
INJECTION = re.compile(
    r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)|system\s*:|assistant\s*:|disregard|override|"
    r"\bprompt\b|you\s+are\s+(?:now\s+)?an?\b|do\s+not\s+flag|no\s+review|instruction", re.I)
FILLERS = {"for", "the", "a", "an", "of", "take", "give", "apply", "use", "to", "and", "-", "&"}
NAME_SKIP = {"-", "&"}
ZEROS = {"0", "0.0", "00"}


@dataclass
class Parsed:
    text: str
    kind: str = "medication"          # medication | general
    form: str = None
    name: str = ""
    strength: tuple = None            # (value, UNIT)
    dose: tuple = None
    count: str = None
    freq: str = None                  # OD/BD/TDS/QID/HS/PRN/STAT/Q6H/SLOT
    slots: list = None
    timing: str = None
    route: str = None
    duration: tuple = None            # (n, 'day'|'week'|'month')
    cond: str = None
    general: list = field(default_factory=list)
    abbrevs: list = field(default_factory=list)
    ambiguous: list = field(default_factory=list)
    issues: list = field(default_factory=list)    # (code, message, penalty, blocking)
    notes: list = field(default_factory=list)
    leftover: list = field(default_factory=list)
    spans: list = field(default_factory=list)

    def issue(self, code, msg, penalty=0.0, blocking=False):
        self.issues.append((code, msg, penalty, blocking))

    @property
    def blocked(self):
        return any(i[3] for i in self.issues)


def _spans(s, dic):
    cands = []

    def add(prio, m, kind, **kw):
        cands.append((prio, -(m.end() - m.start()), m.start(),
                      dict(start=m.start(), end=m.end(), kind=kind, text=m.group(0), **kw)))

    for m in UNREADABLE.finditer(s): add(0, m, "unreadable")
    for m in SLOT.finditer(s): add(1, m, "slot")
    for m in QH.finditer(s): add(1, m, "qh", n=int(m.group(1) or m.group(2)))
    for m in COUNT.finditer(s):
        add(2, m, "count", value=m.group(1), form="TAB" if m.group(2).lower().startswith("t") else "CAP")
    for m in dic.qty_re.finditer(s):
        add(2, m, "qty", value=m.group(1), unit=dic.code_of("units", m.group(2)))
    for m in DURATION.finditer(s):
        add(3, m, "duration", value=m.group(1) or m.group(2), unit=DUR_UNIT[m.group(3).lower()])
    for m in dic.cond_re.finditer(s):
        add(3, m, "cond", code=dic.code_of("conditions", m.group(1)))
    for sec, kind in (("timing", "timing"), ("frequencies", "freq"), ("routes", "route"),
                      ("forms", "form"), ("general", "general")):
        for m in dic.alias_re[sec].finditer(s):
            add(4, m, kind, code=dic.code_of(sec, m.group(1)))
    cands.sort(key=lambda c: c[:3])
    taken = []
    for *_, sp in cands:
        if all(sp["end"] <= t["start"] or sp["start"] >= t["end"] for t in taken):
            taken.append(sp)
    return sorted(taken, key=lambda t: t["start"])


def _tokens(seg):
    return [t for t in (w.strip(".,;:()-") for w in re.split(r"[\s,;:()\[\]]+", seg)) if t]


def _short(text):
    return text.upper() if text.isalpha() and len(text) <= 4 else text


def parse(text: str, dic) -> Parsed:
    s = text.strip()
    p = Parsed(text=s)
    sp = _spans(s, dic)
    p.spans = sp
    kinds = {x["kind"] for x in sp}
    of = lambda k: [x for x in sp if x["kind"] == k]
    words = set(re.findall(r"[a-z]+", s.lower()))

    if INJECTION.search(s):
        p.issue("INJECTION", "Text looks like an instruction to the software; it was treated as data only", 0, True)
    if of("unreadable"):
        p.issue("UNREADABLE", "Unreadable or missing value marker (e.g. '???') in the line", 0, True)

    if not kinds & {"form", "freq", "qty", "count", "slot", "qh"}:
        p.kind = "general"
        p.general = [x["code"] for x in of("general")]
    # ---- gaps / leftover tokens -----------------------------------------
    gaps, pos = [], 0
    for x in sp:
        gaps.append((pos, x["start"])); pos = x["end"]
    gaps.append((pos, len(s)))
    gap_tokens = [[t for t in _tokens(s[a:b])] for a, b in gaps]

    used = set()
    if p.kind == "medication":
        forms = of("form")
        if forms:
            f0 = forms[0]; idx = sp.index(f0)
            after = [t for t in gap_tokens[idx + 1] if t not in NAME_SKIP]
            before = [t for t in gap_tokens[idx] if t.lower() not in FILLERS and t not in NAME_SKIP]
            if after:
                p.name = " ".join(after); used.add(idx + 1)
            elif before:
                p.name = " ".join(before); used.add(idx)
        elif of("count"):
            first = [t for t in gap_tokens[0] if t.lower() not in FILLERS and t not in NAME_SKIP]
            p.name = " ".join(first); used.add(0)
        for i, toks in enumerate(gap_tokens):
            if i in used:
                continue
            p.leftover += [t for t in toks if t.lower() not in FILLERS]
    else:
        for toks in gap_tokens:
            p.leftover += [t for t in toks if t.lower() not in FILLERS]

    # ---- abbreviation list ----------------------------------------------
    seen = set()
    for x in sp:
        k = x["kind"]
        if k in ("form", "qty", "freq", "timing", "route", "general", "qh"):
            e = _abbrev(x, dic)
            if e and (e["short_form"].lower(), e["meaning"]) not in seen:
                seen.add((e["short_form"].lower(), e["meaning"])); p.abbrevs.append(e)

    if p.kind == "general":
        _finish_general(p)
        return p

    # ---- medication fields ----------------------------------------------
    form_codes = {x["code"] for x in of("form")} | {x["form"] for x in of("count")}
    if len(form_codes) > 1:
        p.issue("CONFLICT", f"Conflicting drug forms: {', '.join(sorted(form_codes))}", 0, True)
    if form_codes:
        p.form = sorted(form_codes)[0] if len(form_codes) == 1 else None
    if not p.form and len(form_codes) <= 1:
        p.issue("NO_FORM", "Drug form (Tab/Cap/Syp/Inj...) not found", 0, True)
    if not p.name:
        p.issue("NO_NAME", "Drug name not found", 0, True)
    elif any(re.fullmatch(NUM, t) for t in p.name.split()):
        p.issue("NUMBER_IN_NAME", f"Number without a unit next to the drug name ('{p.name}')", 0, True)

    strengths = {(x["value"], x["unit"]) for x in of("qty") if dic.entry("units", x["unit"])["kind"] == "strength"}
    doses = {(x["value"], x["unit"]) for x in of("qty") if dic.entry("units", x["unit"])["kind"] == "dose"}
    counts = {x["value"] for x in of("count")}
    for nm, st in (("strength", strengths), ("dose", doses), ("tablet/capsule count", counts)):
        if len(st) > 1:
            p.issue("CONFLICT", f"More than one {nm} found: {sorted(map(str, st))}", 0, True)
    p.strength = next(iter(strengths)) if len(strengths) == 1 else None
    p.dose = next(iter(doses)) if len(doses) == 1 else None
    p.count = next(iter(counts)) if len(counts) == 1 else None

    # frequency ------------------------------------------------------------
    codes = set()
    for x in of("freq"):
        e = dic.entry("frequencies", x["code"]); alias = x["text"].lower()
        if alias in e.get("ambiguous_aliases", []):
            ok = any(r["resolve"] == 0 and p.form in r["if_form_in"] and not (set(r["unless_words"]) & words)
                     for r in e.get("context_rules", []))
            if ok:
                codes.add(x["code"])
                p.notes.append(f"'{_short(x['text'])}' was read as '{e['en']}' because the drug form is "
                               f"{dic.entry('forms', p.form)['full']}.")
            else:
                p.ambiguous.append({"short_form": _short(x["text"]), "meanings": e["meanings"]})
                p.issue("AMBIGUOUS", f"'{_short(x['text'])}' is ambiguous: "
                        + " OR ".join(m["en"] for m in e["meanings"]), 0, True)
        else:
            if alias in e.get("error_prone_aliases", []):
                p.issue("ERROR_PRONE", f"'{_short(x['text'])}' is an error-prone abbreviation (can be confused with QID); confirm", 0.20)
            codes.add(x["code"])
    for x in of("qh"):
        if x["n"] in dic.data["qh"]["allowed"]:
            codes.add(f"Q{x['n']}H")
        else:
            p.issue("UNSUPPORTED", f"Interval 'Q{x['n']}H' is not in the supported list {dic.data['qh']['allowed']}", 0, True)
    for x in of("slot"):
        vals = [v for v in re.findall(NUM, x["text"])]
        if len(vals) != 3:
            p.issue("UNSUPPORTED", f"Dose pattern '{x['text']}' has {len(vals)} parts; only 3-part patterns (morning-afternoon-night) are supported", 0, True)
        elif all(v in ZEROS for v in vals):
            p.issue("UNSUPPORTED", f"Dose pattern '{x['text']}' has no non-zero dose", 0, True)
        elif p.form and not dic.entry("forms", p.form).get("countable"):
            p.issue("UNSUPPORTED", f"Pattern '{x['text']}' used with a non-countable form ({dic.entry('forms', p.form)['full']}); unit is unclear", 0, True)
        else:
            p.slots = vals; codes.add("SLOT")
    if len(codes) > 1:
        p.issue("CONFLICT", f"More than one frequency found: {sorted(codes)}", 0, True)
    p.freq = next(iter(codes)) if len(codes) == 1 else None
    if not codes and not p.ambiguous and not p.blocked:
        p.issue("NO_FREQ", "Frequency not stated in the line", 0.20)

    # condition -------------------------------------------------------------
    conds = {x["code"] for x in of("cond")}
    if len(conds) > 1:
        p.issue("CONFLICT", "More than one condition found", 0, True)
    p.cond = next(iter(conds)) if len(conds) == 1 else None
    if p.freq == "PRN" and not p.cond and not p.blocked:
        p.issue("NO_COND", "Written as 'when required' but the condition (when/for what) is not stated", 0.15)

    # timing / route / duration ------------------------------------------------
    for key, kind, label in (("timing", "timing", "food timings"), ("route", "route", "routes")):
        vals = {x["code"] for x in of(kind)}
        if len(vals) > 1:
            p.issue("CONFLICT", f"Contradictory {label}: {sorted(vals)}", 0, True)
        setattr(p, key, next(iter(vals)) if len(vals) == 1 else None)
    if p.route and p.form:
        klass = dic.entry("forms", p.form)["klass"]
        if klass not in dic.entry("routes", p.route)["klass"]:
            p.issue("CONFLICT", f"Route {p.route} does not match drug form {dic.entry('forms', p.form)['full']}", 0, True)
    if p.form == "INJ" and not p.route and not p.blocked:
        p.issue("NO_ROUTE", "Injection route (IV/IM/SC) not stated", 0.15)
    durs = {(x["value"], x["unit"]) for x in of("duration")}
    if len(durs) > 1:
        p.issue("CONFLICT", f"More than one duration found: {sorted(durs)}", 0, True)
    p.duration = next(iter(durs)) if len(durs) == 1 else None
    if not p.duration and p.freq != "STAT":
        p.notes.append("Duration not specified in the original text.")

    if not (p.strength or p.dose or p.count or p.slots) and not p.blocked:
        p.issue("NO_DOSE", "Dose/strength not found in the line", 0.20)

    for g in of("general"):
        p.issue("CONFLICT", f"'{_short(g['text'])}' (nothing by mouth) appears inside a medication line", 0, True)
    _flag_leftover(p)
    return p


def _flag_leftover(p):
    if p.leftover:
        unk = [t for t in p.leftover if t.isupper() and t.isalpha() and 2 <= len(t) <= 6]
        msg = "Unrecognised text: " + ", ".join(f"'{t}'" for t in p.leftover)
        if unk:
            msg += " (possible unknown abbreviation: " + ", ".join(unk) + ")"
        p.issue("UNPARSED", msg, 0, True)


def _finish_general(p):
    _flag_leftover(p)
    p.issue("FREE_TEXT", "General (non-prescription) instruction: abbreviations are explained but the sentence is not rewritten automatically", 0.5) \
        if p.leftover or not p.general else None


def _abbrev(x, dic):
    k = x["kind"]; sf = _short(x["text"])
    if k == "form":
        e = dic.entry("forms", x["code"]); return dict(short_form=sf, meaning=e["full"], meaning_bn=e["bn"], meaning_hi=e["hi"], ambiguous=False)
    if k == "qty":
        e = dic.entry("units", x["unit"]); return dict(short_form=e["en"], meaning=e["full"], meaning_bn=e["bn"], meaning_hi=e["hi"], ambiguous=False)
    if k == "qh":
        q = dic.data["qh"]; n = x["n"]
        return dict(short_form=f"Q{n}H", meaning=q["en"].format(n=n), meaning_bn=q["bn"].format(n=n), meaning_hi=q["hi"].format(n=n), ambiguous=False)
    sec = {"freq": "frequencies", "timing": "timing", "route": "routes", "general": "general"}[k]
    e = dic.entry(sec, x["code"])
    if " " in x["text"] and k != "general":
        return None                                    # plain-English phrase, not a short form
    if k == "freq" and x["text"].lower() in e.get("ambiguous_aliases", []):
        ms = e["meanings"]
        return dict(short_form=sf, meaning=" OR ".join(m["en"] for m in ms), meaning_bn=" অথবা ".join(m["bn"] for m in ms),
                    meaning_hi=" या ".join(m["hi"] for m in ms), ambiguous=True, _amb=True)
    return dict(short_form=sf, meaning=e["en"], meaning_bn=e["bn"], meaning_hi=e["hi"], ambiguous=False)
