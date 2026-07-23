---
name: launch-checklist
description: >
  Create and maintain rows in a "Launch Checklist" Notion database, and keep an "App Directory"
  knowledge-base database current. Use to "add a launch checklist item", "scaffold a checklist row",
  "lint the launch checklist", "fix the checklist pages", "update the app directory", or normalize
  the page bodies of launch-gating tasks. Stamps a canonical page-body template (Overview / To-Do
  Items / Plan of Action + per-Category variant sections) and can rebuild bodies from a JSON spec.
---

# Launch Checklist worker

Drives a **Launch Checklist** Notion DB via `checklist_worker.py` (curl + an `ntn_` token read from
`.claude/settings.local.json`). Configure the target databases via environment variables before use:

```bash
export LAUNCH_CHECKLIST_DB_ID=...    # your Launch Checklist database id
export LAUNCH_CHECKLIST_DS_ID=...    # its data-source id
export APP_DIRECTORY_DB_ID=...       # (optional) an App Directory KB database id
```

Run: `python3 checklist_worker.py <new|lint|fill|appdir> ...`

## Canonical page-body template (every row)
```
## Overview
_one line: why this item blocks launch / what "done" looks like_
## To-Do Items
- [ ] sub-task
## Plan of Action
1. step
```
Then, per the row's **Category** multi-select, one variant section each (Backend / Frontend /
Compliance / Security / Perf), always ending with `## Related`. The category list, area names,
and any compliance references in the worker are **examples** — edit them to your project.

## Subcommands
- **`new "TITLE" --area A --stage S --source Src --category Backend,Security`** — create a row and
  stamp the empty template.
- **`lint` / `lint --fix`** — report (or non-destructively append) missing sections.
- **`fill --spec spec.json [--dry-run]`** — rebuild targeted rows' bodies from a JSON spec (see
  `example_fill.json`). Full-body rebuild — always `--dry-run` first.
- **`appdir --name "X" [--touch] [--body-file spec.json]`** — upsert an App Directory KB row;
  `--body-file` replaces the whole page body (KB-as-code).

Block kinds in specs: `para` · `para_italic` · `todo` · `num` · `bullet`.

## Token
Read from `.claude/settings.local.json` → `env.NOTION_API_TOKEN` (git-ignored, never committed).
