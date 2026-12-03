"""Stage 4 - deterministic template rendering (English / Bengali / Hindi)."""
from .dictionary import LANGS

_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def n(lang, v):
    return str(v).translate(_BN) if lang == "bn" else str(v)


def phrase_count(dic, p, lang, v):
    f = dic.entry("forms", p.form)
    if lang == "en":
        nouns = f["count_en"]
        return f"{v} {nouns[0] if v in ('1', '½') else nouns[1]}"
    if lang == "bn":
        return f"{n('bn', v)}{f['count_bn']}"
    return f"{v} {f['count_hi']}"


def render(p, dic):
    """Return {'en','bn','hi'} for a non-blocked medication Parsed object."""
    form = dic.entry("forms", p.form)
    verbs = dic.data["verbs"][form["verb"]]
    out = {}
    for L in LANGS:
        segs = [f"{form['full']} {p.name}"]
        if L == "en":
            segs[0] = f"{verbs['en']} {segs[0]}"
        # amounts
        if p.count:
            segs.append(phrase_count(dic, p, L, p.count))
        for q in (p.strength, p.dose):
            if q:
                segs.append(f"{n(L, q[0])} {dic.entry('units', q[1])[L]}")
        if p.slots:
            names = list(dic.data["slots"])
            parts = []
            for nm, v in zip(names, p.slots):
                if v in ("0", "0.0", "00"):
                    continue
                if L == "en":
                    parts.append(f"{phrase_count(dic, p, 'en', v)} {dic.data['slots'][nm]['en']}")
                elif L == "bn":
                    parts.append(f"{dic.data['slots'][nm]['bn']} {n('bn', v)}{form['count_bn']}")
                else:
                    parts.append(f"{dic.data['slots'][nm]['hi']} {v}")
            segs.append(", ".join(parts))
        if p.route:
            segs.append(dic.entry("routes", p.route)[L])
        freq = None
        if p.freq == "SLOT" or p.freq is None:
            freq = None
        elif p.freq.startswith("Q") and p.freq.endswith("H") and p.freq[1:-1].isdigit():
            freq = dic.data["qh"][L].format(n=n(L, p.freq[1:-1]))
        else:
            freq = dic.entry("frequencies", p.freq)[L]
        timing = dic.entry("timing", p.timing)[L] if p.timing else None
        cond = dic.data["cond_wrap"][L].format(c=dic.entry("conditions", p.cond)[L]) if p.cond else None
        dur = None
        if p.duration:
            v, u = p.duration; du = dic.data["duration_units"][u]
            dur = (f"for {v} {du['en'][0] if v == '1' else du['en'][1]}" if L == "en"
                   else f"{n(L, v)} {du[L]}" + (du["hi_suffix"] if L == "hi" else ""))
        if L == "en":
            tail = " ".join(x for x in (freq, timing, cond, dur) if x)
            if tail:
                segs.append(tail)
            out[L] = ", ".join(segs) + "."
        elif L == "bn":
            for x in (timing, cond):
                if x:
                    segs.append(x)
            tail = " ".join(x for x in (freq, dur) if x)
            if tail:
                segs.append(tail)
            out[L] = ", ".join(segs) + f" {verbs['bn']}।"
        else:
            segs += [x for x in (freq, timing, cond, dur) if x]
            out[L] = ", ".join(segs) + f" {verbs['hi']}।"
    return out


def render_blocked(p, dic):
    """Text shown when no simplified instruction may be produced (all meanings shown for ambiguity)."""
    m = dic.data["messages"]
    out = {}
    for L in LANGS:
        txt = m["blocked"][L]
        for a in p.ambiguous:
            alts = m["or"][L].join(x[L] for x in a["meanings"])
            txt += " " + m["ambiguous"][L].format(sf=a["short_form"], alts=alts)
        out[L] = txt
    return out


def render_general(p, dic):
    code = p.general[0]
    e = dic.entry("general", code)
    return {L: e[L] + ("." if L == "en" else "।") for L in LANGS}
