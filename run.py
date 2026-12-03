"""Start the app on localhost only, after the offline self-check."""
import sys
import uvicorn
from clinassist import selfcheck

if __name__ == "__main__":
    checks = selfcheck.run()
    for c in checks:
        print(("PASS " if c["ok"] else "WARN ") + c["check"], "-", c["detail"])
    if not selfcheck.ok(checks):
        sys.exit("Self-check failed: refusing to start.")
    uvicorn.run("clinassist.api:app", host="127.0.0.1", port=8765, log_level="warning")
