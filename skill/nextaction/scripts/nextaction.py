#!/usr/bin/env python3
"""Wrapper: run the bundled deterministic engine CLI unchanged.

No logic lives here. Only the engine bundled beside this skill (or the
repo-root copy three levels up) is executed: never a nextaction.py in
the current directory or an environment-supplied path, so untrusted
folders cannot substitute code (Droid review M7, 2026-12-20).
"""
import os, runpy, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CANDIDATES = [
    os.path.join(HERE, "..", "nextaction.py"),
    os.path.join(HERE, "..", "..", "..", "nextaction.py"),
]

for path in CANDIDATES:
    if os.path.isfile(path):
        sys.argv[0] = os.path.abspath(path)
        runpy.run_path(os.path.abspath(path), run_name="__main__")
        break
else:
    sys.exit("nextaction engine not found beside the skill")
