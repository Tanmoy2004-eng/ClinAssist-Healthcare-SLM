# Native-speaker review checklist (Bengali and Hindi)
Reviewer must be a native speaker AND clinically literate. Review every phrase in `data/dictionary.json` and the rendered outputs of `data/synthetic_cases.jsonl`.
- [ ] Meaning identical to English for each frequency, timing, route, unit, condition, duration phrase
- [ ] Numbers/digits correct (Bengali output uses Bengali digits, Hindi uses Western digits - confirm this is the desired convention)
- [ ] Word order natural for patients; no ambiguity ("দিনে দুইবার করে", "दिन में दो बार")
- [ ] Verbs correct for give/apply/use forms (e.g. injection "to be given")
- [ ] Count words (টি / गोली / कैप्सूल) correct for 1, ½, 2+
- [ ] Respectful, simple register (no jargon); medical terms in brackets are standard
- [ ] Drug names and form words (Tablet, Syrup...) remain in Latin script as intended
- [ ] Condition words (pain, fever, ...) and "(for X)" wording is correct; "if/when/for" shifts are acceptable
- [ ] Ambiguity and "needs review" messages are clear to a lay reader
- [ ] Disclaimer wording approved
Sign-off: name, qualification, date -> then set `"translation_signoff": true` in the dictionary.
