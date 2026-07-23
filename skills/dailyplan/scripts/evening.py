#!/usr/bin/env python3
"""Evening entry point (Claude-driven, silent).

Prints the evening run instruction (prompts/evening.md) then the context bundle.
A scheduled task pipes this to Claude; Claude verifies evidence hard-evidence-only,
scores each theme, and calls `pa.py state-upsert` for the day + meta rows. No
human-facing output is written to Notion in the evening.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))


def main():
    prompt = os.path.join(ROOT, "prompts", "evening.md")
    if os.path.exists(prompt):
        with open(prompt) as f:
            sys.stdout.write(f.read() + "\n\n")
    subprocess.run([sys.executable, os.path.join(HERE, "pa.py"), "context", "--run", "evening"])


if __name__ == "__main__":
    main()
