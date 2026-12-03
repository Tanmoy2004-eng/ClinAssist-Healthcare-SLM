# Privacy & security notes
- **Masking first**: names, phones, Aadhaar-like IDs, MRN/UHID, DOB/dates, emails, addresses, PIN codes are masked by regex before any parsing or model use. Placeholders are restored only in the on-screen "original text". Masking is best-effort: always review pasted text for identifiers regex cannot catch (unusual name formats). Optional spaCy NER improves recall for names on non-drug lines.
- **Store nothing by default.** Nothing is written unless `CLINASSIST_QUEUE=1`. Then only *masked* text plus an AES-256-GCM-encrypted payload (key = scrypt(passphrase)); the app refuses to store without a passphrase. SQLite itself is not encrypted; use full-disk encryption for the state folder.
- **Roles**: clinician / reviewer / admin; scrypt-hashed passwords; 8-hour in-memory sessions; reviewers approve/edit/reject; only admins change the dictionary (audited).
- **Audit log** records timestamp, role, action, confidence and status only - never text or identifiers.
- **Network**: server binds 127.0.0.1; runtime socket guard refuses non-loopback connections; no telemetry.
- **Prompt injection**: input is only ever data. Instruction-like text is flagged; the optional LLM never sees raw input and its output is discarded unless it passes the faithfulness check.
