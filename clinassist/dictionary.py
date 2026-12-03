"""Editable abbreviation dictionary (data/dictionary.json + optional user overlay)."""
import json
import re
from pathlib import Path

from .config import DATA_DIR, USER_DICT_PATH, STATE_DIR

SECTIONS = ("forms", "units", "frequencies", "timing", "routes", "conditions", "general")
NUM = r"(?:½|\d+(?:\.\d+)?)"
LANGS = ("en", "bn", "hi")


class Dictionary:
    def __init__(self, path=None, overlay=None):
        self.data = json.loads(Path(path or DATA_DIR / "dictionary.json").read_text("utf-8"))
        ov = Path(overlay or USER_DICT_PATH)
        if ov.exists():
            self._merge(json.loads(ov.read_text("utf-8")))
        self._build()

    def _merge(self, ov):
        for sec, entries in ov.get("aliases", {}).items():
            for code, aliases in entries.items():
                if sec in self.data and code in self.data[sec]:
                    cur = set(self.data[sec][code]["aliases"])
                    self.data[sec][code]["aliases"] = sorted(cur | {a.lower() for a in aliases})

    def _build(self):
        self.alias_map, self.alias_re = {}, {}
        for sec in SECTIONS:
            m = {}
            for code, e in self.data[sec].items():
                for a in e["aliases"]:
                    m[a.lower()] = code
            self.alias_map[sec] = m
            alts = "|".join(re.escape(a) for a in sorted(m, key=len, reverse=True))
            self.alias_re[sec] = re.compile(r"(?<![A-Za-z0-9])(" + alts + r")(?![A-Za-z0-9])", re.I)
        unit_alts = "|".join(re.escape(a) for a in sorted(self.alias_map["units"], key=len, reverse=True))
        self.qty_re = re.compile(rf"(?<![\w.])({NUM})\s*({unit_alts})(?![A-Za-z])", re.I)
        cond_alts = "|".join(re.escape(a) for a in sorted(self.alias_map["conditions"], key=len, reverse=True))
        self.cond_re = re.compile(
            r"(?<![A-Za-z])(?:if|for|in case of|when having|when|on)\s+(?:there is\s+|having\s+)?("
            + cond_alts + r")(?![A-Za-z])", re.I)
        self.dotted = []
        for sec in ("frequencies", "timing", "routes"):
            for a in self.alias_map[sec]:
                if a.isascii() and a.isalpha() and 2 <= len(a) <= 4:
                    pat = r"(?<![A-Za-z0-9])" + r"\.".join(a) + r"\.?(?![A-Za-z0-9])"
                    self.dotted.append((re.compile(pat, re.I), a.upper()))

    # convenience -------------------------------------------------------
    def entry(self, sec, code):
        return self.data[sec][code]

    def code_of(self, sec, alias):
        return self.alias_map[sec][alias.lower()]

    @property
    def disclaimer(self):
        return self.data["disclaimer"]

    @property
    def signed_off(self):
        return bool(self.data["meta"].get("translation_signoff"))


def add_user_alias(section: str, code: str, alias: str):
    """Reviewer-approved alias -> existing dictionary code (written to the overlay file)."""
    base = json.loads((DATA_DIR / "dictionary.json").read_text("utf-8"))
    if section not in SECTIONS or code not in base[section]:
        raise ValueError("unknown section/code")
    if not re.fullmatch(r"[A-Za-z0-9 .]{1,30}", alias):
        raise ValueError("alias contains unsupported characters")
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    ov = json.loads(USER_DICT_PATH.read_text("utf-8")) if USER_DICT_PATH.exists() else {"aliases": {}}
    ov["aliases"].setdefault(section, {}).setdefault(code, [])
    if alias.lower() not in ov["aliases"][section][code]:
        ov["aliases"][section][code].append(alias.lower())
    USER_DICT_PATH.write_text(json.dumps(ov, ensure_ascii=False, indent=1), "utf-8")
