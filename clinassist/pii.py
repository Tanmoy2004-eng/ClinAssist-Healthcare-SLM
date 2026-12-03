"""Stage 2 - PII/PHI masking (regex + optional local spaCy NER). Runs before any model use."""
import re

_PATTERNS = [
    ("EMAIL",   re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("AADHAAR", re.compile(r"(?<!\d)\d{4}\s\d{4}\s\d{4}(?!\d)|(?<!\d)\d{12}(?!\d)")),
    ("PHONE",   re.compile(r"(?i)\b(?:ph|phone|mobile|mob|contact)\.?\s*(?:no\.?)?\s*[:\-]?\s*\+?[\d][\d\s\-]{7,14}\d|(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")),
    ("MRN",     re.compile(r"(?i)\b(?:MRN|UHID|IP\s?No|OP\s?No|Reg\.?\s?No)\s*[:#\-]?\s*[A-Za-z0-9\-/]+")),
    ("DOB",     re.compile(r"(?i)\b(?:DOB|D\.O\.B\.?|date of birth)\s*[:\-]?\s*\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}")),
    ("DATE",    re.compile(r"\b\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}\b")),
    ("PIN",     re.compile(r"(?i)\b(?:pin(?:code)?)\s*[:\-]?\s*\d{6}\b")),
    ("ADDRESS", re.compile(r"(?i)\b(?:address|addr)\s*[:\-]\s*[^\n]+")),
    ("NAME",    re.compile(r"(?i)\b(?:patient(?:\s+name)?|name|pt|nm)\.?\s*[:\-]\s*[^\n,;]+")),
    ("NAME",    re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Dr|Smt|Shri|Sri|Master|Baby)\.?\s+[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+){0,2}")),
]
PLACEHOLDER = re.compile(r"\[[A-Z]+_\d+\]")
_nlp = None


def _load_nlp():
    global _nlp
    if _nlp is None:
        try:
            import spacy
            _nlp = spacy.load("en_core_web_sm")
        except Exception:
            _nlp = False
    return _nlp


class PIIMasker:
    def __init__(self, use_ner=False):
        self.use_ner = use_ner

    def mask(self, text: str):
        mapping, counters = {}, {}

        def sub_factory(label):
            def _sub(m):
                counters[label] = counters.get(label, 0) + 1
                ph = f"[{label}_{counters[label]}]"
                mapping[ph] = m.group(0)
                return ph
            return _sub

        out = text
        for label, rx in _PATTERNS:
            out = rx.sub(sub_factory(label), out)
        if self.use_ner and (nlp := _load_nlp()):
            lines = []
            for line in out.split("\n"):
                if re.search(r"(?i)\b(tab|cap|inj|syp|syrup|tablet|capsule)\b", line):
                    lines.append(line)            # never NER-mask drug lines (drug names look like people)
                    continue
                for ent in reversed(nlp(line).ents):
                    if ent.label_ == "PERSON":
                        counters["NAME"] = counters.get("NAME", 0) + 1
                        ph = f"[NAME_{counters['NAME']}]"
                        mapping[ph] = ent.text
                        line = line[:ent.start_char] + ph + line[ent.end_char:]
                lines.append(line)
            out = "\n".join(lines)
        return out, mapping

    @staticmethod
    def unmask(text: str, mapping: dict) -> str:
        return PLACEHOLDER.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)
