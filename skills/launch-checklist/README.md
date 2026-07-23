# launch-checklist — Notion launch-checklist automation

**What it does.** Creates and normalizes rows in a "Launch Checklist" Notion database (and an
optional "App Directory" KB), stamping a consistent page-body template (Overview / To-Do Items /
Plan of Action + per-category sections) so launch-gating tasks stay structured. Can lint existing
rows and rebuild bodies from a JSON spec (KB-as-code).

**Say:** "add a launch checklist item", "lint the launch checklist", "update the app directory".

## Files needed
| File | Copy to |
|---|---|
| `SKILL.md` | `.claude/skills/launch-checklist/SKILL.md` |
| `checklist_worker.py` | `.claude/skills/launch-checklist/checklist_worker.py` |
| `example_fill.json` | reference for the `fill` spec format |

## Setup
1. Set `LAUNCH_CHECKLIST_DB_ID`, `LAUNCH_CHECKLIST_DS_ID`, and (optional) `APP_DIRECTORY_DB_ID`
   in your environment.
2. Put a Notion integration token in `.claude/settings.local.json` as `env.NOTION_API_TOKEN`.
3. Edit the area/category/compliance defaults in `checklist_worker.py` to match your project.
