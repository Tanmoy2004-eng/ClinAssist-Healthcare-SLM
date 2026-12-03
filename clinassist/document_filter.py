"""Conservative document-only selection; retain uncertain treatment-section lines for review."""
import re
from .preprocess import HEADER_RE, normalize, split_lines
from .parser import parse

SECTION = re.compile(r'^(medications?|medicines?|prescription|rx|treatment|discharge medications?|advice|advise|recommendations?|discharge instructions?|follow[- ]?up)\s*(?::\s*(.*))?$', re.I)
OTHER = re.compile(r'^(?:diagnosis|history|chief complaints?|symptoms?|examination|investigations?|lab results?|vitals?|allergies|patient details|clinical findings|past medical history|medical history|signature|billing)\b', re.I)
ADMIN = re.compile(r'^(?:blood pressure|bp|pulse|temperature|spo2|weight|height|registration|report|page|signature|bill|invoice)\b', re.I)
ADVICE = re.compile(r'^(?:please\s+)?(?:take|continue|stop|avoid|drink|eat|rest|apply|use|keep|return|follow[- ]?up|review|consult|visit|seek|monitor|check|repeat|do not|walk|exercise|maintain|wash|restrict|increase|reduce)\b', re.I)

def select(text, dic):
    active = False
    selected = []
    for line in split_lines(normalize(text, dic), dic):
        m = SECTION.fullmatch(line)
        if m:
            active = True
            line = (m.group(2) or '').strip()
            if not line: continue
        elif OTHER.match(line):
            active = False
            continue
        if HEADER_RE.match(line) or ADMIN.match(line): continue
        p = parse(line, dic)
        medication = bool(p.form or p.freq or p.slots or p.count or (p.strength and p.name))
        if active or medication or p.general or ADVICE.match(line):
            selected.append(line)
    return '\n'.join(selected)
