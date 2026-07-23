# dailyplan — evening run (silent)

Run the **Evening procedure** in `.claude/skills/dailyplan/SKILL.md`. The JSON
context bundle follows (output of `pa.py context --run evening`).

This run is **silent** — it writes no human-facing Notion content, only the State
DB. Verify each theme **hard-evidence-only** (checked habits, GitHub commit count,
Launch Checklist status, Books status — no self-report gap-filling), score each
theme from its `scoring_rule`, then persist:

    python3 scripts/pa.py state-upsert --type day    # day row JSON on stdin
    python3 scripts/pa.py state-upsert --type meta    # meta row JSON on stdin

The `day` row snapshots today's habit checkboxes, per-theme proxy scores,
evidence, wins, every miss, and a tomorrow-seed. The `meta` row advances the
day counter and the scripture / selfdev / attribute cursors by one, and folds in
any pending coach feedback. Idempotent by date — re-running updates, never
duplicates. Note any `gaps` in the day row's evidence field; never hard-fail.
