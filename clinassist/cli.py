"""CLI: python -m clinassist.cli "Tab X 500 mg BD"  |  --file f.txt  |  create-user NAME ROLE  |  selfcheck"""
import argparse
import getpass
import json
import sys

from . import netguard, selfcheck
from .pipeline import explain
from .preprocess import read_file
from .storage import Store


def main(argv=None):
    netguard.install()
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd_or_text", nargs="*")
    ap.add_argument("--file")
    ap.add_argument("--polish", action="store_true")
    a = ap.parse_args(argv)
    args = a.cmd_or_text
    if args[:1] == ["selfcheck"]:
        c = selfcheck.run(); print(json.dumps(c, indent=1, ensure_ascii=False)); return 0 if selfcheck.ok(c) else 1
    if args[:1] == ["create-user"]:
        Store().create_user(args[1], getpass.getpass("Password: "), args[2]); print("created"); return 0
    text = read_file(a.file, open(a.file, "rb").read()) if a.file else " ".join(args) or sys.stdin.read()
    print(json.dumps(explain(text, use_llm=a.polish), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
