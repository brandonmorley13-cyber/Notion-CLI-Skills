# Notion-CLI-Skills — Notion **CLI** skills & agents

Home for Claude skills and subagents that work with Notion through the **`ntn` CLI** (not the MCP
connector), configured for Claude Code. For the MCP-connector equivalent, see the companion repo
[NotionSkills](https://github.com/brandonmorley13/NotionSkills).

Skills are **designed and specced here, built elsewhere** — each finished design ends as a single
paste-ready Claude Code prompt.

## How it works
1. **Iron out the goal first** — interrogate the idea, surface flaws, sharpen the design before code.
2. **Design here, build elsewhere** — this repo holds designs/specs, not implementations.
3. **End with a Claude Code prompt** — each finalized design produces one self-contained prompt.

## What goes here
Any skill or agent whose Notion I/O runs through the `ntn` CLI (token read from
`.claude/settings.local.json`, git-ignored).

## Layout
- `skills/<name>/` — one folder per skill: design/`SKILL.md` + `README.md`.
- `agents/` — subagent definitions these skills invoke.
- `CLAUDE.md` — project guide and working rules for Claude Code.

## CLI setup
Put a Notion integration token in `.claude/settings.local.json` as `env.NOTION_API_TOKEN`
(git-ignored) with `NOTION_KEYRING=0`, then drive Notion through the `ntn` CLI.
