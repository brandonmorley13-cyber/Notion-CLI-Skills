# skills — Notion CLI skills

One folder per skill: `skills/<name>/` with its `SKILL.md` + `README.md`. Notion I/O runs through
the `ntn` CLI / Notion API (token in `.claude/settings.local.json`, git-ignored).

| Skill | What it does |
|---|---|
| [`launch-checklist`](launch-checklist) | Create/normalize rows in a Notion "Launch Checklist" DB and keep an App Directory KB current (canonical page-body template + JSON-spec rebuilds). |
| [`dailyplan`](dailyplan) | A twice-daily personal coach that rebuilds a Notion "Daily Command" page and a State DB (template; also in AI-Skills). |

Both are mirrored from [AI-Skills](https://github.com/brandonmorley13/AI-Skills); this repo is their Notion-CLI home.
