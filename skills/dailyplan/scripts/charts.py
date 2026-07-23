"""QuickChart.io URL builders for the dailyplan dashboard.

No network calls and no credentials live here — these functions only construct
a URL string (a Chart.js config, urlencoded into quickchart.io's `c` query
param). Notion's own servers fetch the image when the page is viewed; this
codebase never talks to quickchart.io directly. Only numeric scores/streaks
ever appear in the URL — never raw Notion text.

Each builder returns `None` when there isn't enough data yet (e.g. day one),
so the page assembly can fall back to a unicode progress-bar line instead of
embedding an empty or broken chart image.
"""
import json
import urllib.parse

BASE = "https://quickchart.io/chart"

# A small fixed palette so theme colors stay stable run to run.
PALETTE = ["#4C6EF5", "#F76707", "#37B24D", "#F03E3E", "#AE3EC9"]


def chart_url(chartjs_cfg, w=600, h=300, bg="white"):
    q = urllib.parse.urlencode({
        "c": json.dumps(chartjs_cfg, separators=(",", ":")),
        "width": w, "height": h, "backgroundColor": bg, "format": "png",
    })
    return "%s?%s" % (BASE, q)


def theme_score_trend_url(themes, recent_days, max_days=14):
    """Line chart: one series per theme, last `max_days` of proxy scores."""
    days = sorted([d for d in (recent_days or []) if d.get("scores")],
                  key=lambda d: d["date"])[-max_days:]
    if len(days) < 2:
        return None
    labels = [d["date"][5:] for d in days]  # MM-DD
    datasets = []
    for i, t in enumerate(themes or []):
        name = t["name"]
        data = [d.get("scores", {}).get(name) for d in days]
        if all(v is None for v in data):
            continue
        datasets.append({
            "label": name, "data": data, "fill": False,
            "borderColor": PALETTE[i % len(PALETTE)],
            "backgroundColor": PALETTE[i % len(PALETTE)],
            "tension": 0.3,
        })
    if not datasets:
        return None
    cfg = {
        "type": "line",
        "data": {"labels": labels, "datasets": datasets},
        "options": {
            "title": {"display": True, "text": "Theme scores — last %d days" % len(days)},
            "scales": {"yAxes": [{"ticks": {"min": 0, "max": 1}}]},
        },
    }
    return chart_url(cfg, w=700, h=320)


def habit_streak_url(habits, streaks):
    """Horizontal bar chart: current streak per habit."""
    habits = habits or []
    if not habits or not streaks or not any(streaks.values()):
        return None
    labels = [h["label"] for h in habits]
    data = [streaks.get(h["key"], 0) for h in habits]
    cfg = {
        "type": "horizontalBar",
        "data": {"labels": labels, "datasets": [{
            "label": "Streak (days)", "data": data,
            "backgroundColor": PALETTE[0],
        }]},
        "options": {
            "title": {"display": True, "text": "Habit streaks"},
            "legend": {"display": False},
            "scales": {"xAxes": [{"ticks": {"beginAtZero": True, "precision": 0}}]},
        },
    }
    return chart_url(cfg, w=600, h=260)
