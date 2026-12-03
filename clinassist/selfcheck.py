"""Startup self-check: proves there is no network dependency."""
import re
import socket
from pathlib import Path

from . import config, netguard
from .dictionary import Dictionary

EXT_URL = re.compile(r"""(?:src|href)\s*=\s*["']\s*(?:https?:)?//|url\(\s*["']?(?:https?:)?//|@import\s+["']?https?:|fetch\(\s*["']https?://(?!127\.0\.0\.1|localhost)""", re.I)


def run():
    netguard.install()
    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    try:
        d = Dictionary(); add("dictionary loads", True, f"v{d.data['meta']['version']}")
        add("translations signed off by native reviewer", d.signed_off, "pending - UI shows a warning" if not d.signed_off else "")
    except Exception as e:                                    # pragma: no cover
        add("dictionary loads", False, str(e))
    bad = []
    for f in Path(config.STATIC_DIR).rglob("*"):
        if f.suffix in (".html", ".css", ".js") and EXT_URL.search(f.read_text("utf-8", "ignore")):
            bad.append(f.name)
    add("UI has no external CDN/font/script references", not bad, ", ".join(bad))
    try:
        socket.create_connection(("example.com", 80), timeout=1); add("outbound connections blocked", False, "connection was allowed!")
    except OSError as e:
        add("outbound connections blocked", "netguard" in str(e), str(e)[:80])
    fonts = list((config.STATIC_DIR / "fonts").glob("*.ttf"))
    add("bundled Bengali/Devanagari fonts present", len(fonts) >= 2, "run scripts/fetch_assets.py before going air-gapped" if len(fonts) < 2 else f"{len(fonts)} files")
    try:
        from . import ocr
        st = ocr.status()
        add("offline OCR engine for scanned files", bool(st["active"]),
            ", ".join(st["active"]) if st["active"] else "none ready - see README 'OCR setup' (" + "; ".join(f"{k}: {v}" for k, v in st["unavailable"].items()) + ")")
    except Exception as e:                                  # pragma: no cover
        add("offline OCR engine for scanned files", False, str(e)[:120])
    from . import llm
    add("LLM endpoint is loopback only", llm._loopback_ok(), config.OLLAMA_URL)
    return checks


def ok(checks, required=("dictionary loads", "UI has no external CDN/font/script references", "outbound connections blocked", "LLM endpoint is loopback only")):
    return all(c["ok"] for c in checks if c["check"] in required)
