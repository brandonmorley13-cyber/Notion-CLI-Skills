---
name: dailyplan
description: >-
  the user's Personal Assistant daily coach. Runs twice a day: a morning brief
  that rebuilds the one Daily Command page (priorities by strict theme rank,
  yesterday's honest read with every miss, habit streaks, the three Summit
  sections, a scored dashboard, and two spaced-review teachings), and a silent
  evening pass that gathers hard evidence, scores the day, and updates the Notion
  State DB. Use for "run my morning brief / plan my day / daily command", "run
  the evening check / log my day", or an on-demand re-prioritize.
---

# dailyplan — Personal Assistant daily coach

Claude is the brain. `scripts/pa.py` is the only tool surface: it returns one
JSON context bundle to reason over and consumes the blocks / state rows Claude
produces. Claude does the judgment — ranking, the firm read, scoring, the two
teachings; `pa.py` does the deterministic Notion I/O behind the `notion.py` /
`github.py` adapters (so a later cloud move swaps only those internals).

The skill writes **exactly two places**: the one **Daily Command** page (rebuilt
each morning) and the one Notion **State DB** (`PA State`, written each evening).
Everything else in Notion is read **as context only**.

## Operating rules (non-negotiable)
- **Never read from, write to, or depend on the `your projectGit` folder.** This
  project is self-contained with its own scoped token in
  `.claude/settings.local.json` (`NOTION_KEYRING=0` is set there).
- **Never overwrite the user's existing Home Page.** Only the Daily Command page
  and the State DB are written.
- **All Notion/GitHub I/O goes through `pa.py`** (never call `ntn` or the APIs
  directly from a run). `pa.py` snapshots the page to `snapshots/<id>.json`
  before every rebuild and clears only the blocks the skill owns — a `child_database`
  (the State DB lives under the Daily Command page) is never deleted.
- **Full width is a one-time manual step, not code's job.** The Notion public API
  has no way to set a page's width — the user toggles it once in Notion
  (••• → Full width on the Daily Command page) and it persists across every
  future rebuild, since the skill only ever rebuilds *blocks*, never recreates
  the page itself.
- **Chart images (QuickChart.io) are URL-only — zero outbound calls from this
  codebase.** `scripts/charts.py` only builds a Chart.js-config URL string; the
  request happens Notion-side when the page renders. Never call quickchart.io
  from Python here. Only numeric scores/streaks ever appear in the URL — never
  raw Notion text. If a chart helper returns `None` (not enough data yet),
  fall back to a unicode progress-bar line (`▓▓▓░░`) instead of an empty image.
- **Hard-evidence-only.** A checked Notion box, a GitHub commit, a Launch
  Checklist status, a Books `Status` — those are the evidence. No self-report
  gap-filling, no inventing what wasn't captured.
- **Tone:** firm coach, **mornings only**. Target actions and evidence, never
  the user's worth. The morning read lists **every** miss.
- **Prioritization:** strict single rank from `config.themes[].rank`; deadlines
  and neglect tiebreak *inside* a rank. The rank picks the order; Claude writes
  only the one-line *why*.
- **Idempotent, keyed by date.** The Daily Command page is one page rebuilt in
  place; State `day` rows are keyed by `Date` (re-runs update, never duplicate).
- **Degrade gracefully.** Every gap is in the bundle's `gaps` array — note it and
  continue. On a hard error, write the error to a callout on the page (morning)
  or the day row's evidence (evening) and stop; never partial-write a brief.

## The context bundle (`pa.py context --run morning|evening`)
One JSON object: `themes` (rank, daily_floor, scoring_rule, source_ds),
`habits`, `identity`, `summits` (Business / Discipleship / Personal Growth, each
with its existing-DB rows + context pages), `in_flight` (Finances / Career),
`state` (`meta` = day counter + cursors + pending_feedback; `recent_days`;
derived `streaks`), `yesterday` + `today_row`, `christlike_attribute_today`,
`teaching_candidates` (scripture + selfdev, already advanced to the cursor),
`github` (commit count since last run), `charts` (`theme_trend_url` /
`habit_streak_url`, each with an `_available` flag — pre-built QuickChart URLs,
deterministic from `state.recent_days`/`streaks`, `null` when there isn't
enough data yet), `is_weekly_review`, and `gaps`.

## Morning procedure (rebuild the Daily Command page)
1. `python3 scripts/morning.py` (prints this instruction + the bundle) — or just
   `python3 scripts/pa.py context --run morning`.
2. Reconcile overnight edits (the bundle already reflects current Notion).
3. The day counter increments when the evening writes `meta`; if
   `is_weekly_review` is true, also assemble a short **Weekly review** block
   (last 7 days of streaks/scores from `state.recent_days`).
4. Strict-rank today's priorities from `themes` (rank order; deadlines/neglect
   tiebreak inside a rank). Write a one-line *why* per pick.
5. Assemble the page (top → bottom) and write it:
   `python3 scripts/pa.py write-command-page` with the blocks JSON on stdin.

**Page layout (blocks, in order)** — built as an engaging dashboard: full width
(after the user's one-time manual toggle), columns where sections sit
side-by-side, real tables and chart images for tracking, quote blocks for
teachings/identity instead of plain paragraphs:
```
H1  Daily command — <weekday>, <date>
    [2-col]  Day N · streak chips  |  one-line quote-of-the-day
🎯 Today's priorities                              (callout, unchanged)
[3-col]  Business Summit | Discipleship Summit | Personal Growth Summit
[2-col]  In flight — Finances | In flight — Career
📍 Yesterday — the honest read                     (callout, firm voice)
Daily habits
    [habit-streak chart image, or unicode bars if charts.habit_streak_available is false]
    [2-col row of to_do checkboxes, grouped by theme]
Scored dashboard
    [theme-score trend chart image, or unicode bars if charts.theme_trend_available is false]
    [table: Theme | Rank | Proxy score | Evidence read]
"  Today's Teaching · Scripture        (quote block + a short synthesis paragraph)
"  Learning · Self-Development          (quote block + a short synthesis paragraph)
"  "  "  Identity anchor — 3 quote blocks (not paragraphs)
```
1. **Header** — H1 `Daily command — <weekday>, <date>`; a 2-column row: left =
   `Day N` + streak chips (`🔥 scripture 12 · read 4`), right = a one-line
   quote — rotate between `christlike_attribute_today` and a line from the
   teaching candidates, for an energetic hook at the top.
2. **Today's priorities** — callout 🎯 + one bullet per theme in rank order, each
   ending in the one-line *why*. Unchanged from before.
3. **Summit sections** — a 3-column row (`column_list` with 3 `column`s) so
   Business / Discipleship / Personal Growth sit side by side and fill the
   width:
   - **Business Summit** — objective line + next Launch Checklist items (P0/P1
     first); collapse older/deferred items into a `toggle` ("Backlog — N items")
     so the column stays scannable while the full list is still one click away.
   - **Discipleship Summit** — Come Follow Me / scripture-reading streak + the
     current deep-study topic + **today's Christlike attribute to live**
     (`christlike_attribute_today`, in a small callout ✨) + covenant
     commitments in a `toggle`.
   - **Personal Growth Summit** — **Body** (sleep, pushups, today's workout)
     with the full weekly split in a `toggle`; **Mind** (current Books + a
     skill in progress).
4. **In flight** — a 2-column row: Finances (financial actions / billing) |
   Career (application pipeline + cert progress).
5. **Yesterday — the honest read** — firm-coach callout 📍 from `yesterday`:
   verified-done vs. **every** miss. Actions and evidence only.
6. **Daily habits** — embed `charts.habit_streak_url` as an image block if
   `habit_streak_available`; else a unicode-bar line per habit. Then a 2-column
   row of `to_do` blocks grouped by theme, **unchecked** (the user checks them
   during the day; the evening snapshots them — to-dos stay individual blocks,
   never a table, since table cells can't hold a real checkbox).
7. **Scored dashboard** — embed `charts.theme_trend_url` as an image block if
   `theme_trend_available`; else a unicode-bar fallback per theme. Below it, a
   real `table` block: columns `Theme | Rank | Proxy score | Evidence read`,
   one row per theme in rank order, score labeled `proxy`.
8. **Today's Teaching · Scripture** + **Learning · Self-Development** — each a
   `quote` block carrying the resurfaced teaching (`teaching_candidates.scripture`
   / `.selfdev`) followed by a short synthesis paragraph. the user's own past
   material, decoupled from current work. No quizzes.
9. **Identity anchor** — the three `identity` statements as three `quote`
   blocks (not paragraphs) — a visual close to the page.

## Evening procedure (silent — write the State DB only)
1. `python3 scripts/evening.py` (or `pa.py context --run evening`).
2. Gather evidence **hard-evidence-only**: today's habit checkboxes (read from
   `today_row` / the page's to-dos), `github.count`, Launch Checklist statuses,
   Books statuses. Anything missing is a gap, not a guess.
3. Score each theme 0–1 from its `scoring_rule`; keep the proxy label.
4. Write the **day** row (idempotent by date) — `pa.py state-upsert --type day`
   with JSON on stdin: `date`, `habits` (key→bool), `scores` (theme→0–1),
   `evidence`, `wins`, `misses` (every miss), `tomorrow_seed`.
5. Write the **meta** row — `pa.py state-upsert --type meta`: increment
   `day_counter`, advance `scripture_cursor` / `selfdev_cursor` /
   `attribute_index` by one, fold in any `pending_feedback` you've been asked to
   persist (then clear it once applied).
6. No human-facing Notion content in the evening.

## Knowledge engine
Both teachings are spaced review of the user's **own past** material, decoupled
from current work. `pa.py` walks a Scripture cursor over Topics + Doctrinal &
Historical Studies and a Self-Dev cursor over Books + Skills, returning the
already-advanced candidates. The daily **Christlike attribute** (Discipleship
Summit) rotates `config.christlike_attributes` by `attribute_index`. No invented
curriculum, no quizzes.

## Feedback / evolution
Steer + slow loops, **no self-rewriting SKILL.md**. The coach adapts via: edits
to `config/settings.json` (theme ranks, scoring rules, sources), conversational
corrections in Claude Code (persist them into the State DB `meta.pending_feedback`
on the next evening run), and an approval-gated monthly deep-dive (on-demand).

## Data model
- **Daily Command page** — `config.notion.daily_command_page_id` (the one page).
- **State DB** (`PA State`) — `config.state_db` (created by `pa.py provision`,
  parented under the Daily Command page). Rows tagged `Type` = `meta` (one row:
  counters, cursors, pending feedback) or `day` (one per date: habits, scores,
  evidence, wins, misses, tomorrow-seed). Streaks are **derived** from `day` rows.
- **Read-as-context** — the summit/in-flight source DBs and pages in
  `config.sections` + `config.themes[].source_ds`. All existing, the user-owned.

## Onboarding / re-provision
`python3 scripts/pa.py provision` creates the State DB if missing and writes its
id into `config/settings.json` (idempotent — safe to re-run). Confirm the
`config.sections` source mapping with the user before the first morning write.

## Cadence
Two local scheduled-tasks (`~/.claude/scheduled-tasks/`): morning + evening at
the `run_times` in config (default 06:30 / 21:00, America/Denver). Weekly review
folds into every 7th morning via the State `meta` day counter; monthly deep-dive
is on-demand. Cloud migration later swaps the `notion.py` / `github.py` internals
for the direct APIs with tokens in a vault — no other change.
