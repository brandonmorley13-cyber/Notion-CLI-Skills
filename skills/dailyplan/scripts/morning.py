#!/usr/bin/env python3
"""Morning entry point (Claude-driven).

Prints the morning run instruction (prompts/morning.md) then the context bundle.
A scheduled task pipes this to Claude; Claude does the ranking, the firm read, the
two teachings, assembles the page blocks, and calls `pa.py write-command-page`.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))


def main():
    prompt = os.path.join(ROOT, "prompts", "morning.md")
    if os.path.exists(prompt):
        with open(prompt) as f:
            sys.stdout.write(f.read() + "\n\n")
    subprocess.run([sys.executable, os.path.join(HERE, "pa.py"), "context", "--run", "morning"])


if __name__ == "__main__":
    main()
