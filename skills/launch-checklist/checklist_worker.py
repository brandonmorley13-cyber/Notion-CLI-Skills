#!/usr/bin/env python3
"""
Launch Checklist Notion worker.

Drives the your "Launch Checklist" Notion database (formerly "Backlog")
and the "App Directory" enterprise-KB database. Subcommands:

  new     Create a Launch Checklist row and stamp the canonical page-body
          template (Overview / To-Do Items / Plan of Action + Category
          variant sections + Related).

  lint    Scan every row's page body for the required section headings.
          --fix appends any MISSING sections (non-destructive; never
          reorders or deletes existing blocks).

  fill    Rewrite targeted rows' bodies with real content from a JSON spec.

  appdir  Upsert one App Directory row by Name (Purpose / Area / Path;
          always bumps Last Updated; --body-file re-stamps the page body
          from a block-spec JSON).

Token: read from .claude/settings.local.json env.NOTION_API_TOKEN.
NEVER from the shell env (that token is a stale `secret_` prefix and 401s).
All JSON is driven through subprocess `-d`, never zsh string interpolation
(em-dashes hit "character not in range").
"""

import argparse
import json
import os
import subprocess
import sys
import time

# ---- Launch Checklist DB (formerly "Backlog") -------------------------------
DB_ID = os.environ.get("LAUNCH_CHECKLIST_DB_ID", "")
DATA_SOURCE_ID = os.environ.get("LAUNCH_CHECKLIST_DS_ID", "")
# ---- App Directory DB (enterprise KB: one row per app area/subsystem) --------
APP_DIRECTORY_DB = os.environ.get("APP_DIRECTORY_DB_ID", "")
NOTION_VERSION = "2022-06-28"
if not DB_ID:
    pass  # set LAUNCH_CHECKLIST_DB_ID / LAUNCH_CHECKLIST_DS_ID / APP_DIRECTORY_DB_ID in your env
SLEEP = 0.15  # rate-limit courtesy between API calls

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
SETTINGS = os.path.join(REPO_ROOT, ".claude", "settings.local.json")

# ---- Template definition -----------------------------------------------------
UNIVERSAL = ["Overview", "To-Do Items", "Plan of Action"]
TAIL = ["Related"]

# Category -> (heading, one-line hint for the placeholder)
VARIANT = {
    "Backend":    ("Backend impact",            "Firestore / Cloud Functions / Plaid surface touched"),
    "Frontend":   ("Frontend impact",           "Views, Theme/ tokens, Dynamic Type / VoiceOver"),
    "Compliance": ("Compliance / Policy refs",  "Link the relevant Compliance/*.md"),
    "Security":   ("Security & Regulation refs", "GLBA, FTC §314.4, NIST 800-63B, COPPA"),
    "Perf":       ("Performance budget / metric", "Target + how it's measured"),
}
CATEGORY_ORDER = ["Backend", "Frontend", "Compliance", "Security", "Perf"]

FRONTEND_AREAS = {"Home", "Finances", "Journey", "Chat", "Onboarding", "Settings", "Design System"}
BACKEND_AREAS = {"Backend", "Infrastructure"}


# ---- API helper --------------------------------------------------------------
def load_token():
    with open(SETTINGS) as f:
        tok = json.load(f).get("env", {}).get("NOTION_API_TOKEN", "")
    if not tok.startswith("ntn_"):
        sys.exit(f"ERROR: NOTION_API_TOKEN in {SETTINGS} is missing or not an ntn_ token.")
    return tok


TOKEN = load_token()


def api(method, path, body=None):
    cmd = ["curl", "-s", f"-X{method}", f"https://api.notion.com/{path}",
           "-H", f"Authorization: Bearer {TOKEN}",
           "-H", f"Notion-Version: {NOTION_VERSION}",
           "-H", "Content-Type: application/json"]
    if body is not None:
        cmd += ["-d", json.dumps(body)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        out = json.loads(r.stdout)
    except json.JSONDecodeError:
        sys.exit(f"ERROR: non-JSON response from {method} {path}:\n{r.stdout}\n{r.stderr}")
    if isinstance(out, dict) and out.get("object") == "error":
        sys.exit(f"ERROR {out.get('status')} {out.get('code')}: {out.get('message')}\n  ({method} {path})")
    return out


# ---- Block builders ----------------------------------------------------------
def rt(text):
    return [{"type": "text", "text": {"content": text}}] if text else []


def rt_italic(text):
    return [{"type": "text", "text": {"content": text}, "annotations": {"italic": True}}]


def heading(text):
    return {"object": "block", "type": "heading_2", "heading_2": {"rich_text": rt(text)}}


def para(text, italic=False):
    return {"object": "block", "type": "paragraph",
            "paragraph": {"rich_text": rt_italic(text) if italic else rt(text)}}


def todo(text=""):
    return {"object": "block", "type": "to_do", "to_do": {"rich_text": rt(text), "checked": False}}


def numbered(text=""):
    return {"object": "block", "type": "numbered_list_item",
            "numbered_list_item": {"rich_text": rt(text)}}


def section(title, body_blocks):
    return [heading(title)] + body_blocks


def template_blocks(area, categories):
    """Full canonical body used by `new`."""
    blocks = []
    blocks += section("Overview",
                      [para('why this item blocks launch / what "done" looks like', italic=True)])
    blocks += section("To-Do Items", [todo(""), todo("")])
    blocks += section("Plan of Action", [numbered("")])
    for c in CATEGORY_ORDER:
        if c in categories:
            head, hint = VARIANT[c]
            blocks += section(head, [para(hint, italic=True)])
    blocks += section("Related", [para(f"Area: {area}" if area else "")])
    return blocks


def stub_for(heading_text, area):
    """Placeholder body for a single MISSING section (used by lint --fix)."""
    if heading_text == "Overview":
        return [para('why this item blocks launch / what "done" looks like', italic=True)]
    if heading_text == "To-Do Items":
        return [todo(""), todo("")]
    if heading_text == "Plan of Action":
        return [numbered("")]
    if heading_text == "Related":
        return [para(f"Area: {area}" if area else "")]
    for _c, (head, hint) in VARIANT.items():
        if head == heading_text:
            return [para(hint, italic=True)]
    return [para("")]


# ---- Content fill (real per-section body) ------------------------------------
def bulleted(text=""):
    return {"object": "block", "type": "bulleted_list_item",
            "bulleted_list_item": {"rich_text": rt(text)}}


def block_from_spec(kind, text):
    """One [kind, text] pair from a fill-spec -> a Notion block."""
    if kind == "para":        return para(text)
    if kind == "para_italic": return para(text, italic=True)
    if kind == "todo":        return todo(text)
    if kind == "num":         return numbered(text)
    if kind == "bullet":      return bulleted(text)
    sys.exit(f"ERROR: unknown block kind {kind!r} (use para/para_italic/todo/num/bullet)")


def get_children(page_id):
    out, cursor = [], None
    while True:
        path = f"v1/blocks/{page_id}/children?page_size=100"
        if cursor:
            path += f"&start_cursor={cursor}"
        res = api("GET", path)
        out += res.get("results", [])
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")
        time.sleep(SLEEP)
    return out


def resolve_page(match):
    """Find one row by page id (dashes optional) or unique title substring."""
    rows = all_rows()
    for r in rows:
        if r["id"].replace("-", "") == match.replace("-", ""):
            return r
    cand = [r for r in rows if match.lower() in title_of(r).lower()]
    if len(cand) == 1:
        return cand[0]
    if not cand:
        sys.exit(f"ERROR: no Launch Checklist row matches {match!r}")
    sys.exit(f"ERROR: {match!r} matches {len(cand)} rows: {[title_of(c) for c in cand]}")


def content_blocks(area, categories, content, preamble):
    """Full canonical body, same section order as `new`, but with real content.
    `content` maps a section heading -> list of [kind, text] block specs."""
    blocks = [block_from_spec(k, t) for k, t in (preamble or [])]

    def sec(name, default=None):
        items = content.get(name)
        if items is None:
            return section(name, default if default is not None else [para("")])
        return section(name, [block_from_spec(k, t) for k, t in items])

    blocks += sec("Overview")
    blocks += sec("To-Do Items")
    blocks += sec("Plan of Action")
    for c in CATEGORY_ORDER:
        if c in categories:
            blocks += sec(VARIANT[c][0])
    blocks += sec("Related", [para(f"Area: {area}" if area else "")])
    return blocks


# ---- Property helpers --------------------------------------------------------
def title_of(page):
    for p in page.get("properties", {}).values():
        if p.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in p.get("title", [])).strip()
    return ""


def select_val(page, name):
    p = page.get("properties", {}).get(name, {})
    sel = p.get("select")
    return sel.get("name") if sel else None


def multiselect_vals(page, name):
    p = page.get("properties", {}).get(name, {})
    return [o["name"] for o in p.get("multi_select", [])]


def infer_categories(area, source):
    cats = []
    if area in BACKEND_AREAS:
        cats.append("Backend")
    if area in FRONTEND_AREAS:
        cats.append("Frontend")
    if source == "Security Audit":
        cats.append("Security")
    if source == "Perf Audit":
        cats.append("Perf")
    if source == "A11y Audit" and "Frontend" not in cats:
        cats.append("Frontend")
    # de-dup, preserve canonical order
    return [c for c in CATEGORY_ORDER if c in cats]


def required_headings(categories):
    req = list(UNIVERSAL)
    for c in CATEGORY_ORDER:
        if c in categories:
            req.append(VARIANT[c][0])
    req += TAIL
    return req


# ---- Subcommand: new ---------------------------------------------------------
def cmd_new(args):
    categories = []
    if args.category:
        categories = [c.strip() for c in args.category.split(",") if c.strip()]
        bad = [c for c in categories if c not in VARIANT]
        if bad:
            sys.exit(f"ERROR: unknown --category {bad}. Valid: {list(VARIANT)}")
        categories = [c for c in CATEGORY_ORDER if c in categories]
    else:
        categories = infer_categories(args.area, args.source)

    props = {"Name": {"title": [{"text": {"content": args.title}}]},
             "Status": {"status": {"name": args.status}}}
    if args.area:
        props["Area"] = {"select": {"name": args.area}}
    if args.stage:
        props["Stage"] = {"select": {"name": args.stage}}
    if args.source:
        props["Source"] = {"select": {"name": args.source}}
    if categories:
        props["Category"] = {"multi_select": [{"name": c} for c in categories]}

    page = api("POST", "v1/pages",
               {"parent": {"database_id": DB_ID}, "properties": props})
    time.sleep(SLEEP)
    page_id = page["id"]

    api("PATCH", f"v1/blocks/{page_id}/children",
        {"children": template_blocks(args.area, categories)})

    url = page.get("url", "")
    print(f"✓ Created: {args.title}")
    print(f"  Category: {categories or '(none)'}")
    print(f"  {url}")


# ---- Subcommand: lint --------------------------------------------------------
def all_rows():
    rows, cursor = [], None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        res = api("POST", f"v1/databases/{DB_ID}/query", body)
        rows += res.get("results", [])
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")
        time.sleep(SLEEP)
    return rows


def body_headings(page_id):
    """Return (list of heading_2 texts, count of non-heading top-level blocks)."""
    heads, other = [], 0
    cursor = None
    while True:
        path = f"v1/blocks/{page_id}/children?page_size=100"
        if cursor:
            path += f"&start_cursor={cursor}"
        res = api("GET", path)
        for b in res.get("results", []):
            if b.get("type") == "heading_2":
                heads.append("".join(t.get("plain_text", "")
                                     for t in b["heading_2"].get("rich_text", [])).strip())
            else:
                other += 1
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")
        time.sleep(SLEEP)
    return heads, other


def cmd_lint(args):
    rows = all_rows()
    n_pass = n_fixed = n_missing = 0
    print(f"Linting {len(rows)} Launch Checklist rows "
          f"({'FIX' if args.fix else 'report only'})\n")

    for page in rows:
        title = title_of(page) or "(untitled)"
        area = select_val(page, "Area")
        source = select_val(page, "Source")
        cats = multiselect_vals(page, "Category") or infer_categories(area, source)
        cats = [c for c in CATEGORY_ORDER if c in cats]

        req = required_headings(cats)
        heads, other = body_headings(page["id"])
        present = {h for h in heads}
        missing = [h for h in req if h not in present]

        # Heuristic: pre-existing list content sitting under no recognized heading
        unsectioned = other > 0 and not any(h in present for h in UNIVERSAL)

        if not missing:
            n_pass += 1
            print(f"  PASS    {title}")
            continue

        if args.fix:
            children = []
            for h in missing:
                children += section(h, stub_for(h, area))
            api("PATCH", f"v1/blocks/{page['id']}/children", {"children": children})
            time.sleep(SLEEP)
            n_fixed += 1
            note = "  ⚠ move pre-existing list under To-Do Items" if unsectioned else ""
            print(f"  FIXED   {title}  +[{', '.join(missing)}]{note}")
        else:
            n_missing += 1
            note = "  ⚠ has un-sectioned content" if unsectioned else ""
            print(f"  MISSING {title}  -> {', '.join(missing)}{note}")

    print()
    if args.fix:
        print(f"Summary: {n_pass} already PASS, {n_fixed} fixed.")
    else:
        print(f"Summary: {n_pass} PASS, {n_missing} need sections. Run with --fix to backfill.")


# ---- Subcommand: fill --------------------------------------------------------
def cmd_fill(args):
    """Rewrite each targeted row's page body to the canonical template, with the
    real content supplied in a JSON spec. The spec is the source of truth for the
    body — fill DELETES existing body blocks then re-stamps the full template, so
    only run it on rows whose content you intend to (re)author. Categories come
    from the row's Category multi-select unless the spec overrides them."""
    spec = json.load(open(args.spec))
    if isinstance(spec, dict):
        spec = [spec]
    for entry in spec:
        page = resolve_page(entry["match"])
        pid, title = page["id"], title_of(page)
        area = select_val(page, "Area")
        cats = entry.get("categories")
        if cats is None:
            cats = multiselect_vals(page, "Category")
        cats = [c for c in CATEGORY_ORDER if c in cats]

        if args.dry_run:
            secs = list(entry.get("content", {}).keys())
            print(f"DRY  {title}  [{', '.join(cats) or 'no categories'}]  "
                  f"would write: {', '.join(secs)}")
            continue

        for b in get_children(pid):
            api("DELETE", f"v1/blocks/{b['id']}")
            time.sleep(SLEEP)
        body = content_blocks(area, cats, entry.get("content", {}), entry.get("preamble"))
        api("PATCH", f"v1/blocks/{pid}/children", {"children": body})
        time.sleep(SLEEP)
        print(f"✓ {title}  [{', '.join(cats) or 'no categories'}]")
        print(f"  sections: {', '.join(entry.get('content', {}).keys())}")
        print(f"  {page.get('url','')}")


# ---- Subcommand: appdir (App Directory KB upkeep) ----------------------------
def callout(text, emoji="🤖"):
    return {"object": "block", "type": "callout",
            "callout": {"rich_text": rt(text), "icon": {"type": "emoji", "emoji": emoji}}}


def divider():
    return {"object": "block", "type": "divider", "divider": {}}


def table_block(header, rows):
    """Notion table block with a header row; every row must match header width."""
    width = len(header)

    def row_block(cells):
        if len(cells) != width:
            sys.exit(f"ERROR: table row has {len(cells)} cells, expected {width}: {cells}")
        return {"object": "block", "type": "table_row",
                "table_row": {"cells": [rt(c) for c in cells]}}

    children = [row_block(header)] + [row_block(r) for r in rows]
    return {"object": "block", "type": "table",
            "table": {"table_width": width, "has_column_header": True,
                      "has_row_header": False, "children": children}}


def appdir_body(spec):
    """Block-spec JSON -> page body. Shape:
    {"callout": "...",                                  # optional 🤖 intro + divider
     "sections": [{"heading": "...",
                   "table": {"header": [...], "rows": [[...], ...]},   # optional
                   "blocks": [[kind, text], ...]}]}                    # optional
    Block kinds are the same as `fill` (para/para_italic/todo/num/bullet)."""
    blocks = []
    if spec.get("callout"):
        blocks.append(callout(spec["callout"]))
        blocks.append(divider())
    for s in spec.get("sections", []):
        blocks.append(heading(s["heading"]))
        if "table" in s:
            blocks.append(table_block(s["table"]["header"], s["table"]["rows"]))
        for kind, text in s.get("blocks", []):
            blocks.append(block_from_spec(kind, text))
    return blocks


def appdir_find(name):
    """All App Directory rows whose title equals `name` (case-insensitive)."""
    rows, cursor = [], None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        res = api("POST", f"v1/databases/{APP_DIRECTORY_DB}/query", body)
        rows += res.get("results", [])
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")
        time.sleep(SLEEP)
    return [r for r in rows if title_of(r).lower() == name.lower()]


def cmd_appdir(args):
    """Upsert one App Directory row by Name; Last Updated always bumps to today."""
    matches = appdir_find(args.name)
    if len(matches) > 1:
        sys.exit(f"ERROR: {len(matches)} App Directory rows named {args.name!r} — "
                 f"dedupe in Notion first.")
    page = matches[0] if matches else None

    today = time.strftime("%Y-%m-%d")
    props = {"Last Updated": {"date": {"start": today}}}
    if args.purpose:
        props["Purpose"] = {"rich_text": rt(args.purpose)}
    if args.area:
        props["Area"] = {"select": {"name": args.area}}

    if page is None:
        if args.touch:
            sys.exit(f"ERROR: --touch needs an existing row; none named {args.name!r}.")
        props["Name"] = {"title": [{"text": {"content": args.name}}]}
        page = api("POST", "v1/pages",
                   {"parent": {"database_id": APP_DIRECTORY_DB}, "properties": props})
        action = "Created"
    else:
        api("PATCH", f"v1/pages/{page['id']}", {"properties": props})
        action = "Updated"
    time.sleep(SLEEP)

    if args.body_file:
        with open(args.body_file) as f:
            spec = json.load(f)
        for b in get_children(page["id"]):
            api("DELETE", f"v1/blocks/{b['id']}")
            time.sleep(SLEEP)
        api("PATCH", f"v1/blocks/{page['id']}/children", {"children": appdir_body(spec)})
        time.sleep(SLEEP)

    print(f"✓ {action}: {args.name}  (Last Updated → {today})")
    if args.body_file:
        print(f"  body re-stamped from {args.body_file}")
    print(f"  {page.get('url', '')}")


# ---- CLI ---------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="Launch Checklist Notion worker")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_new = sub.add_parser("new", help="create a row + stamp the template")
    p_new.add_argument("title")
    p_new.add_argument("--area")
    p_new.add_argument("--stage")
    p_new.add_argument("--source")
    p_new.add_argument("--category", help="comma-separated: Backend,Frontend,Compliance,Security,Perf")
    p_new.add_argument("--status", default="Current")
    p_new.set_defaults(func=cmd_new)

    p_lint = sub.add_parser("lint", help="scan rows for required sections")
    p_lint.add_argument("--fix", action="store_true", help="append missing sections")
    p_lint.set_defaults(func=cmd_lint)

    p_fill = sub.add_parser("fill", help="(re)stamp full body with real content from a JSON spec")
    p_fill.add_argument("--spec", required=True, help="path to fill-spec JSON")
    p_fill.add_argument("--dry-run", action="store_true", help="print what would be written, change nothing")
    p_fill.set_defaults(func=cmd_fill)

    p_appdir = sub.add_parser("appdir", help="upsert an App Directory row (enterprise-KB upkeep)")
    p_appdir.add_argument("--name", required=True, help="row title — the upsert key")
    p_appdir.add_argument("--purpose", help="Purpose rich_text")
    p_appdir.add_argument("--area", help="Area select")
    p_appdir.add_argument("--touch", action="store_true",
                          help="date-only bump; errors if the row doesn't exist")
    p_appdir.add_argument("--body-file",
                          help="block-spec JSON; REPLACES the whole page body")
    p_appdir.set_defaults(func=cmd_appdir)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
