# dailyplan — personal daily coach (template)

**What it does.** A twice-daily personal coach driven by Claude + Notion. A **morning**
run rebuilds one "Daily Command" Notion page (priorities by strict theme rank, an honest
read of yesterday with every miss, habit streaks, themed "summit" sections, a scored
dashboard, and two spaced-review teachings). A silent **evening** run gathers hard evidence,
scores the day, and updates a Notion State DB. Claude is the brain; `pa.py` is the only tool
surface (deterministic Notion/GitHub I/O behind adapters).

**Say:** "run my morning brief / plan my day", "run the evening check / log my day".

## Files needed
| In this folder | Copy to |
|---|---|
| `SKILL.md` | `.claude/skills/dailyplan/SKILL.md` |
| `scripts/` (`pa.py`, `morning.py`, `evening.py`, `charts.py`, `common.py`, `sources/`) | `scripts/` at your project root |
| `prompts/` | `prompts/` |
| `config/settings.example.json` | copy to `config/settings.json` and fill in your IDs |

## Setup
1. Create a scoped Notion integration; put its token in `.claude/settings.local.json`
   as `env.NOTION_API_TOKEN` (git-ignored) with `NOTION_KEYRING=0`.
2. Fill `config/settings.json` from the example (your page IDs, themes, habits).
3. `python3 scripts/pa.py provision` to create the State DB.
4. Schedule `morning.py` / `evening.py`, or run on demand.

This is a personal-coaching **template** — the themes, habits, and "summit" structure are
examples; make them yours.
