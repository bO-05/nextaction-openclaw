#!/usr/bin/env python3
"""Wrapper: locate the deterministic engine and run its CLI unchanged.

No logic lives here. Search order: $NEXTACTION_ENGINE, the repo root three
levels up (skill/nextaction/scripts -> project root), beside this skill,
the current directory, then ~/.openclaw/workspace/nextaction.py.
"""
import os, runpy, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CANDIDATES = [
    os.environ.get("NEXTACTION_ENGINE"),
    os.path.join(HERE, "..", "..", "..", "nextaction.py"),
    os.path.join(HERE, "..", "nextaction.py"),
    os.path.join(os.getcwd(), "nextaction.py"),
    os.path.expanduser("~/.openclaw/workspace/nextaction.py"),
]

for path in CANDIDATES:
    if path and os.path.isfile(path):
        sys.argv[0] = os.path.abspath(path)
        runpy.run_path(os.path.abspath(path), run_name="__main__")
        break
else:
    sys.exit("nextaction engine not found; set NEXTACTION_ENGINE to its path")
