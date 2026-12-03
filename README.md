# Offline AI Clinical Document Assistant

Explains abbreviations and re-states prescription / discharge instructions in simple **English, Bengali and Hindi**.
It only re-explains what is written. It never diagnoses, advises, corrects doses or adds information.
**Decision-support / explanation tool, not an approved medical device. Clinician review is required.**

## Architecture (deterministic first, AI optional and always validated)
```
input (text/.txt/.docx/.pdf/scanned PDF/image -> offline OCR, clinassist/ocr.py; handwriting: clinassist/htr.py)
 -> Stage 2  PII/PHI masking (regex; optional spaCy NER) .......... clinassist/pii.py
 -> Stage 1  normalise (B.D./b.d/bd -> BD) + split lines ........... clinassist/preprocess.py
 -> Stage 3  dictionary + rule parser -> structured fields ......... clinassist/parser.py, data/dictionary.json
 -> Stage 4  template render EN/BN/HI (verified phrases) ........... clinassist/render.py
             optional local LLM polish (English only) .............. clinassist/llm.py
 -> Stage 5  faithfulness check (numbers, name, clinical terms,
             reverse-extraction per language) + confidence ......... clinassist/validate.py, pipeline.py
 -> Stage 6  review queue (encrypted, masked text only) ............ clinassist/storage.py
 -> Stage 7  UI (language tabs, red "Needs review", print/PDF) + audit log (no patient data)
```
Folders: `clinassist/` code - `data/` dictionary + synthetic/adversarial cases - `static/` UI - `tests/` - `eval/` - `scripts/`.

## Install on an air-gapped machine (Windows/Linux, 8 GB RAM, CPU-only)
On an **internet-connected** machine, once:
1. `pip download -r requirements.txt -d wheels/` (use the same OS/Python 3.11+ as the target)
2. `python scripts/fetch_assets.py` (downloads the two Noto fonts into `static/fonts/`)
3. Optional LLM polish: install Ollama, `ollama pull qwen2.5:7b-instruct-q4_K_M`, copy the model folder.
4. Optional NER: download `spacy` and `en_core_web_sm` wheels.

Copy the project + `wheels/` to the target, then:
```
python -m venv .venv && .venv/bin/pip install --no-index --find-links wheels -r requirements.txt   (Windows: .venv\Scripts\pip)
python run.py          # runs the self-check, then serves http://127.0.0.1:8765 (localhost only)
```
CLI: `python -m clinassist.cli "Tab X 500 mg BD for 5 days"` | `--file notes.docx` | `python -m clinassist.cli selfcheck`

## Offline guarantees
No cloud calls, telemetry, CDNs or web fonts. `netguard.py` blocks every non-loopback socket/DNS lookup at runtime;
`selfcheck.py` verifies this at startup and scans the UI for external references. The optional LLM is only ever called on
`127.0.0.1`, and only ever sees the *template-generated* sentence (never raw input, so prompt injection cannot reach it).

## Optional features (all off by default)
| Env var | Effect |
|---|---|
| `CLINASSIST_QUEUE=1` + `CLINASSIST_PASSPHRASE=...` | flagged lines are stored in the review queue (AES-256-GCM payload, scrypt-derived key) |
| `CLINASSIST_REQUIRE_LOGIN=1` | login required even to use Explain |
| `CLINASSIST_LLM=1` | local English polish; used only if it passes the same faithfulness check |
| `CLINASSIST_NER=1` | spaCy PERSON masking on non-drug lines |

Users: `python -m clinassist.cli create-user alice reviewer` (roles: clinician, reviewer, admin).

## Adding abbreviations
Edit `data/dictionary.json` (add an alias to an existing entry, or a new entry with `en/bn/hi`), or - as admin - approve a
review item with an alias (stored in `state/dictionary_user.json`, audited). Then run `pytest` and `python eval/run_eval.py`.
New Bengali/Hindi wording must go through `docs/native_review_checklist.md`.

## Tests and evaluation
`pytest` (spec examples, 117 synthetic cases, 43 adversarial cases, validator tamper tests, PII, encryption, API, netguard).
`python eval/run_eval.py` prints: abbreviation accuracy, field accuracy, faithfulness (target 100%), false-confidence (target 0),
review-flag recall (target 100%). Synthetic data uses invented drug names only. These numbers measure the supported grammar;
they are NOT a clinical validation. Validate on de-identified real prescriptions with clinician sign-off before any real use.

## Safety behaviour (summary)
- Ambiguous (`OD drops`, `Eye drops OD`) -> all meanings shown in 3 languages, no simplified sentence, flagged.
- Unknown / unreadable / contradictory / unparsed text, unsupported patterns -> flagged, no sentence.
- Missing dose, frequency, route (injection), or SOS/PRN condition -> sentence shown only for what is written, flagged.
- Missing duration -> *note* only (never invented). `QD` is flagged (error-prone, confusable with QID).
- Unusual doses are never corrected; they are reproduced exactly.
- Drug names are copied verbatim in Latin script (no transliteration).
- Any validation failure blocks the output. Fixed disclaimer is shown in all three languages.

## Limitations
Supports the grammar in `dictionary.json` only; free-text discharge advice is not rewritten (abbreviations are explained and the line is flagged).
Scanned PDFs and prescription photos (.png/.jpg/...) are read with offline OCR (see *OCR setup*); OCR can misread, so always check the result against the original. Handwriting is not reliably supported. 4-part dose patterns, "tsp", "mg/ml" and similar are flagged, not interpreted.
Bengali/Hindi phrases are drafts until signed off (`meta.translation_signoff`). Not a medical device.

## OCR setup (printed / scanned files)
`clinassist/ocr.py` uses every engine that is installed and keeps, per page, the reading that looks most like prescription text
(known abbreviations, doses, properly spaced words; glued or garbled tokens are penalised). The Upload banner shows which engine won.
| Engine | Install | Notes |
|---|---|---|
| **OnnxTR** (recommended, pure pip) | `pip install "onnxtr[cpu]"`, then `python scripts/fetch_ocr_models.py` once online (~35 MB into `models/onnxtr/`) | good on photos, no system install |
| **Tesseract** (recommended 2nd engine) | Tesseract program + `pip install pytesseract` (Windows: UB-Mannheim installer, tick English) | best on clean/small printed text; also set `TESSERACT_CMD` if not on PATH |
| RapidOCR | `pip install rapidocr-onnxruntime` | zero setup but weakest word spacing; used only if nothing else works |

`CLINASSIST_OCR=tesseract|onnxtr|rapidocr` forces one engine. `python run.py` shows the active engine in the self-check.
Benchmark (synthetic lines, 8 degradations): `python eval/ocr_bench.py`. On my run the old RapidOCR-only reader gave 64% exact lines
(mean character error 4.9%); the combined reader gave 85% exact (2.5%), and fixed the lost-spaces failure. Very small text (about 20 px) is
only read reliably when Tesseract is installed. Synthetic renders are not real phone photos - re-run the benchmark on your own samples.

## Handwritten English recognition (new)
Use Python 3.11 or 3.12 in a fresh environment. Online setup:
```
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-handwriting.txt
.venv\Scripts\python scripts/fetch_handwriting.py
.venv\Scripts\python scripts/fetch_assets.py
.venv\Scripts\python run.py
```
Select Handwritten English (TrOCR) before uploading a synthetic prescription image or scanned PDF. The model is loaded from local files only. Printed mode remains available. Verify and correct all extracted lines before explaining. Line finding now removes ruled lines / form borders, de-skews the page and splits lines at ink-profile valleys. It is designed for roughly horizontal single-column English handwriting, not arbitrary cursive, tables or Bengali handwriting. No clinical accuracy guarantee; do not use real patient data. Model weights are not bundled. The optional HTR model is separate from the assignment's clinical SLM. No clinical SLM fine-tuning was added by this change.

### Separate reviewer dashboard (Windows PowerShell)
Run from the project directory with the virtual environment active:

```powershell
$env:CLINASSIST_QUEUE = "1"
$env:CLINASSIST_PASSPHRASE = "YOUR-PRIVATE-ENCRYPTION-PASSPHRASE"
py -m clinassist.cli create-user reviewer reviewer
py run.py
```

Enter your chosen reviewer password at the hidden terminal prompt. Open http://127.0.0.1:8000/review and sign in with username `reviewer` and that password. There is no default password. Keep the same private encryption passphrase across restarts to read existing queued cases. The environment variables must be set again in each new terminal. The dashboard records decisions; it does not replace the original explanation on the assistant page.
