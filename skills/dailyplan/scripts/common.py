"""Pure helpers for the dailyplan skill: Notion block builders + property reads.

No business logic, no config, no state — those live in `pa.py` (the CLI Claude
drives) and `config/settings.json`. State persists in the Notion State DB, never
on disk. The only Notion access here is `all_descendants`, used to read the text
of context pages (Health / Financial / Job Applications / Projects) for a run.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "sources"))
import notion  # noqa: E402


# ---- block builders ----
def _rt(t):
    return [{"type": "text", "text": {"content": t}}] if t else []


def heading(t, level=2):
    k = "heading_%d" % level
    return {"object": "block", "type": k, k: {"rich_text": _rt(t)}}


def para(t=""):
    return {"object": "block", "type": "paragraph", "paragraph": {"rich_text": _rt(t)}}


def bullet(t):
    return {"object": "block", "type": "bulleted_list_item",
            "bulleted_list_item": {"rich_text": _rt(t)}}


def todo(t, checked=False):
    return {"object": "block", "type": "to_do",
            "to_do": {"rich_text": _rt(t), "checked": checked}}


def divider():
    return {"object": "block", "type": "divider", "divider": {}}


def callout(t, emoji="\U0001F4CC"):
    return {"object": "block", "type": "callout",
            "callout": {"rich_text": _rt(t), "icon": {"type": "emoji", "emoji": emoji}}}


def quote(t):
    return {"object": "block", "type": "quote", "quote": {"rich_text": _rt(t)}}


def toggle(summary, children=None):
    b = {"object": "block", "type": "toggle", "toggle": {"rich_text": _rt(summary)}}
    if children:
        b["toggle"]["children"] = children
    return b


def table(rows, header=True):
    """rows: list of list-of-str. Builds a `table` block with `table_row` children."""
    width = max((len(r) for r in rows), default=1)
    trows = []
    for r in rows:
        cells = [_rt(c) for c in r] + [[] for _ in range(width - len(r))]
        trows.append({"object": "block", "type": "table_row",
                       "table_row": {"cells": cells}})
    return {"object": "block", "type": "table",
            "table": {"table_width": width, "has_column_header": header,
                      "has_row_header": False, "children": trows}}


def column_list(columns):
    """columns: list of block-lists. Emits column_list with nested column children."""
    cols = [{"object": "block", "type": "column", "column": {"children": col}}
            for col in columns]
    return {"object": "block", "type": "column_list", "column_list": {"children": cols}}


def image_external(url):
    return {"object": "block", "type": "image",
            "image": {"type": "external", "external": {"url": url}}}


# ---- property reads ----
def read_prop(props, name):
    v = props.get(name)
    if not v:
        return None
    t = v.get("type")
    if t == "title":
        return "".join(x.get("plain_text", "") for x in v.get("title", []))
    if t == "rich_text":
        return "".join(x.get("plain_text", "") for x in v.get("rich_text", []))
    if t == "number":
        return v.get("number")
    if t == "checkbox":
        return v.get("checkbox")
    if t == "date":
        return (v.get("date") or {}).get("start")
    if t in ("select", "status"):
        return (v.get(t) or {}).get("name")
    if t == "multi_select":
        return [o["name"] for o in v.get("multi_select", [])]
    return None


def plain(block):
    t = block.get("type")
    return "".join(x.get("plain_text", "") for x in block.get(t, {}).get("rich_text", []))


# ---- recursive block read (descends into columns/toggles) ----
def all_descendants(block_id, depth=0, maxd=3):
    out = []
    try:
        kids = notion.all_children(block_id)
    except Exception:
        return out
    for b in kids:
        out.append(b)
        if b.get("has_children") and depth < maxd:
            out.extend(all_descendants(b["id"], depth + 1, maxd))
    return out
