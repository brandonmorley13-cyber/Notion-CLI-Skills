#!/usr/bin/env python3
"""pa.py — the thin CLI the dailyplan skill drives.

Keeps `ntn` behind the adapter (a later cloud move swaps only notion.py/github.py
internals). All commands either return ONE JSON bundle for Claude to reason over,
or consume Claude's assembled JSON to write the single Daily Command page / the
single Notion State DB. No business logic lives here — ranking, the firm read,
scoring, and the two teachings are Claude's job, guided by SKILL.md.

Commands:
  provision                      create the State DB if missing; write its id to config; seed meta
  context --run morning|evening  print the run's full context bundle (JSON)
  snapshot <page_id>             back up a page to snapshots/<id>.json
  write-command-page             read assembled blocks JSON from stdin -> rebuild the page
  state-upsert --type day|meta   read row fields JSON from stdin -> idempotent State DB write

State / GitHub / Notion content is never echoed except as the JSON a run needs.
"""
import argparse
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "sources"))
sys.path.insert(0, HERE)
import notion  # noqa: E402
import github  # noqa: E402
import common as K  # noqa: E402
import charts  # noqa: E402

CONFIG = os.path.join(ROOT, "config", "settings.json")
SNAP_DIR = os.path.join(ROOT, "snapshots")

# Notion property schema for the one State DB we create.
STATE_SCHEMA = {
    "Name": {"title": {}},
    "Type": {"select": {"options": [{"name": "meta"}, {"name": "day"}]}},
    "Date": {"date": {}},
    "Day counter": {"number": {}},
    "Scripture cursor": {"number": {}},
    "SelfDev cursor": {"number": {}},
    "Attribute index": {"number": {}},
    "Habits": {"rich_text": {}},
    "Scores": {"rich_text": {}},
    "Evidence": {"rich_text": {}},
    "Wins": {"rich_text": {}},
    "Misses": {"rich_text": {}},
    "Tomorrow seed": {"rich_text": {}},
    "Pending feedback": {"rich_text": {}},
}


# ---- config ----
def cfg():
    with open(CONFIG) as f:
        return json.load(f)


def save_cfg(c):
    with open(CONFIG, "w") as f:
        json.dump(c, f, indent=2)
        f.write("\n")


# ---- Notion property builders ----
def _title(s):
    return {"title": [{"text": {"content": s or ""}}]}


def _rt(s):
    return {"rich_text": [{"text": {"content": (s or "")[:1990]}}]}


def _num(n):
    return {"number": n if n is not None else 0}


def _date(d):
    return {"date": {"start": d}}


def _sel(n):
    return {"select": {"name": n}}


def meta_props(d):
    return {
        "Name": _title("meta"),
        "Type": _sel("meta"),
        "Day counter": _num(d.get("day_counter", 0)),
        "Scripture cursor": _num(d.get("scripture_cursor", 0)),
        "SelfDev cursor": _num(d.get("selfdev_cursor", 0)),
        "Attribute index": _num(d.get("attribute_index", 0)),
        "Pending feedback": _rt(d.get("pending_feedback", "")),
    }


def day_props(date, d):
    return {
        "Name": _title(date),
        "Type": _sel("day"),
        "Date": _date(date),
        "Habits": _rt(json.dumps(d.get("habits", {}))),
        "Scores": _rt(json.dumps(d.get("scores", {}))),
        "Evidence": _rt(d.get("evidence", "")),
        "Wins": _rt(d.get("wins", "")),
        "Misses": _rt(d.get("misses", "")),
        "Tomorrow seed": _rt(d.get("tomorrow_seed", "")),
    }


# ---- small parse helpers ----
def _pj(s, default):
    try:
        return json.loads(s) if s else default
    except Exception:
        return default


def _simplify_row(r):
    p = r.get("properties", {})
    return {"title": notion.title_of(r),
            "props": {k: K.read_prop(p, k) for k in p}}


def _query_rows(ds_id, limit, gaps, label):
    try:
        rows = notion.query(ds_id, {"page_size": min(limit, 100)}).get("results", [])
        return [_simplify_row(r) for r in rows[:limit]]
    except Exception as e:
        gaps.append("%s (%s): %s" % (label, ds_id[:8], str(e)[:80]))
        return []


def _page_text(page_id, limit, gaps, label):
    try:
        out = []
        for b in K.all_descendants(page_id):
            t = b.get("type")
            if t in ("to_do", "bulleted_list_item", "numbered_list_item",
                     "paragraph", "heading_1", "heading_2", "heading_3"):
                txt = K.plain(b)
                if not txt:
                    continue
                item = {"type": t, "text": txt}
                if t == "to_do":
                    item["checked"] = b["to_do"].get("checked", False)
                out.append(item)
            if len(out) >= limit:
                break
        return out
    except Exception as e:
        gaps.append("%s (%s): %s" % (label, page_id[:8], str(e)[:80]))
        return []


# ---- state reads ----
def read_state(c, gaps):
    ds = (c.get("state_db") or {}).get("ds_id")
    empty = {"meta": {}, "recent_days": [], "streaks": {}, "provisioned": False}
    if not ds:
        gaps.append("state_db not provisioned (run: pa.py provision)")
        return empty
    try:
        rows = notion.query(ds, {"page_size": 100}).get("results", [])
    except Exception as e:
        gaps.append("state_db read failed: %s" % str(e)[:80])
        return empty
    meta, days = {}, []
    for r in rows:
        p = r["properties"]
        t = K.read_prop(p, "Type")
        if t == "meta":
            meta = {
                "day_counter": K.read_prop(p, "Day counter") or 0,
                "scripture_cursor": K.read_prop(p, "Scripture cursor") or 0,
                "selfdev_cursor": K.read_prop(p, "SelfDev cursor") or 0,
                "attribute_index": K.read_prop(p, "Attribute index") or 0,
                "pending_feedback": K.read_prop(p, "Pending feedback") or "",
            }
        elif t == "day":
            days.append({
                "date": K.read_prop(p, "Date"),
                "habits": _pj(K.read_prop(p, "Habits"), {}),
                "scores": _pj(K.read_prop(p, "Scores"), {}),
                "wins": K.read_prop(p, "Wins") or "",
                "misses": K.read_prop(p, "Misses") or "",
                "tomorrow_seed": K.read_prop(p, "Tomorrow seed") or "",
            })
    days = sorted([d for d in days if d["date"]], key=lambda x: x["date"], reverse=True)
    return {"meta": meta, "recent_days": days[:30],
            "streaks": _streaks(days, c.get("habits", [])), "provisioned": True}


def _streaks(days_desc, habits):
    out = {h["key"]: 0 for h in habits}
    if not days_desc:
        return out
    by = {d["date"]: d for d in days_desc}
    start = datetime.date.fromisoformat(days_desc[0]["date"])
    for h in habits:
        n, cur = 0, start
        while True:
            d = by.get(cur.isoformat())
            if d and d.get("habits", {}).get(h["key"]):
                n += 1
                cur = cur - datetime.timedelta(days=1)
            else:
                break
        out[h["key"]] = n
    return out


def _day_row(days, date):
    for d in days:
        if d.get("date") == date:
            return d
    return None


# ---- teaching / attribute pickers ----
def _pick_from(ds_list, index, gaps, label):
    pool = []
    for ds in ds_list:
        pool.extend(_query_rows(ds, 100, gaps, label))
    if not pool:
        return None
    r = pool[index % len(pool)]
    return {"title": r["title"], "props": r["props"], "pool_size": len(pool),
            "cursor": index % len(pool)}


def _attr(c, index):
    a = c.get("christlike_attributes", [])
    return a[index % len(a)] if a else ""


# ---- chart URLs (deterministic, no network call from this codebase) ----
def _chart_urls(c, state):
    trend = charts.theme_score_trend_url(c.get("themes", []), state.get("recent_days", []))
    streak = charts.habit_streak_url(c.get("habits", []), state.get("streaks", {}))
    return {
        "theme_trend_url": trend, "theme_trend_available": trend is not None,
        "habit_streak_url": streak, "habit_streak_available": streak is not None,
    }


# ---- commands ----
def cmd_provision(c):
    sdb = c.get("state_db") or {}
    if sdb.get("ds_id"):
        try:
            notion.query(sdb["ds_id"], {"page_size": 1})
            print("state_db already provisioned: ds %s" % sdb["ds_id"])
            return
        except Exception as e:
            print("configured state_db unreachable (%s); recreating" % str(e)[:60])
    parent = c["notion"]["daily_command_page_id"]
    resp = notion.create_database(parent, "PA State", STATE_SCHEMA)
    db_id = resp.get("id")
    ds_id = notion.data_source_id(resp)
    c["state_db"] = {"db_id": db_id, "ds_id": ds_id}
    save_cfg(c)
    notion.upsert_row(
        ds_id, {"property": "Type", "select": {"equals": "meta"}},
        meta_props({"day_counter": 0, "scripture_cursor": 0,
                    "selfdev_cursor": 0, "attribute_index": 0,
                    "pending_feedback": ""}),
        db_id=db_id)
    print("state_db created: db %s ds %s; meta row seeded; config updated" % (db_id, ds_id))


def cmd_context(c, run):
    today = datetime.date.today()
    gaps = []
    state = read_state(c, gaps)
    meta = state.get("meta", {})

    sec = c.get("sections", {})
    summits = {}
    for name, conf in (sec.get("summits") or {}).items():
        block = {"objective_hint": conf.get("objective_hint", "")}
        for key in ("source_ds", "mind_ds", "context_ds"):
            if conf.get(key):
                block[key] = {}
                for ds in conf[key]:
                    block[key][ds] = _query_rows(ds, 25, gaps, "summit:%s:%s" % (name, key))
        for key in ("context_pages", "body_pages"):
            if conf.get(key):
                block[key] = {}
                for pg in conf[key]:
                    block[key][pg] = _page_text(pg, 30, gaps, "summit:%s:%s" % (name, key))
        summits[name] = block

    in_flight = {}
    for name, conf in (sec.get("in_flight") or {}).items():
        block = {}
        for ds in conf.get("context_ds", []):
            block.setdefault("ds", {})[ds] = _query_rows(ds, 25, gaps, "inflight:%s" % name)
        for pg in conf.get("context_pages", []):
            block.setdefault("pages", {})[pg] = _page_text(pg, 30, gaps, "inflight:%s" % name)
        in_flight[name] = block

    since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)
             ).strftime("%Y-%m-%dT%H:%M:%SZ")
    gh = github.commit_count_since(since)

    bundle = {
        "run": run,
        "date": today.isoformat(),
        "weekday": today.strftime("%A"),
        "is_weekly_review": ((meta.get("day_counter", 0) + 1) % 7 == 0) if run == "morning" else False,
        "themes": c.get("themes", []),
        "habits": c.get("habits", []),
        "identity": c.get("identity", {}),
        "summits": summits,
        "in_flight": in_flight,
        "state": state,
        "yesterday": _day_row(state.get("recent_days", []),
                              (today - datetime.timedelta(days=1)).isoformat()),
        "today_row": _day_row(state.get("recent_days", []), today.isoformat()),
        "christlike_attribute_today": _attr(c, meta.get("attribute_index", 0)),
        "teaching_candidates": {
            "scripture": _pick_from(c.get("teachings", {}).get("scripture_ds", []),
                                    meta.get("scripture_cursor", 0), gaps, "teach:scripture"),
            "selfdev": _pick_from(c.get("teachings", {}).get("selfdev_ds", []),
                                  meta.get("selfdev_cursor", 0), gaps, "teach:selfdev"),
        },
        "github": {"available": gh.get("available"), "count": gh.get("count", 0),
                   "note": gh.get("note", "")},
        "charts": _chart_urls(c, state),
        "gaps": gaps,
    }
    print(json.dumps(bundle, indent=2, default=str))


def cmd_snapshot(c, page_id):
    path = os.path.join(SNAP_DIR, "%s.json" % page_id)
    notion.snapshot_page(page_id, path)
    print("snapshot written: %s" % path)


def cmd_write_command_page(c):
    blocks = json.load(sys.stdin)
    if not isinstance(blocks, list):
        print("ERROR: stdin must be a JSON array of Notion block objects", file=sys.stderr)
        sys.exit(2)
    page = c["notion"]["daily_command_page_id"]
    path = os.path.join(SNAP_DIR, "%s.json" % page)
    notion.rebuild_page(page, blocks, snapshot_path=path)
    print("Daily Command rebuilt: %d blocks; snapshot %s" % (len(blocks), path))


def cmd_state_upsert(c, typ):
    sdb = c.get("state_db") or {}
    ds, db = sdb.get("ds_id"), sdb.get("db_id")
    if not ds:
        print("ERROR: state_db not provisioned", file=sys.stderr)
        sys.exit(2)
    data = json.load(sys.stdin)
    if typ == "meta":
        notion.upsert_row(ds, {"property": "Type", "select": {"equals": "meta"}},
                          meta_props(data), db_id=db)
        print("state meta upserted")
    else:
        date = data["date"]
        flt = {"and": [{"property": "Type", "select": {"equals": "day"}},
                       {"property": "Date", "date": {"equals": date}}]}
        notion.upsert_row(ds, flt, day_props(date, data), db_id=db)
        print("state day upserted: %s" % date)


def main():
    ap = argparse.ArgumentParser(prog="pa.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("provision")
    cx = sub.add_parser("context")
    cx.add_argument("--run", choices=["morning", "evening"], required=True)
    sn = sub.add_parser("snapshot")
    sn.add_argument("page_id")
    sub.add_parser("write-command-page")
    su = sub.add_parser("state-upsert")
    su.add_argument("--type", choices=["day", "meta"], required=True)
    args = ap.parse_args()

    c = cfg()
    if args.cmd == "provision":
        cmd_provision(c)
    elif args.cmd == "context":
        cmd_context(c, args.run)
    elif args.cmd == "snapshot":
        cmd_snapshot(c, args.page_id)
    elif args.cmd == "write-command-page":
        cmd_write_command_page(c)
    elif args.cmd == "state-upsert":
        cmd_state_upsert(c, args.type)


if __name__ == "__main__":
    main()
