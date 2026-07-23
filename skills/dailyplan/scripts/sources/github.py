"""GitHub evidence adapter — commits as hard evidence for the Business theme.

Token-based, so it works both locally and in a future cloud routine. Degrades
gracefully: with no token / no configured repos / an API error it returns
`available: False` and an empty list with a note, never raising into a run.

Configure in config/settings.json -> github.repos as "owner/repo" strings, and
put a GITHUB_TOKEN in .claude/settings.local.json env (or the environment).
"""
import json
import os
import urllib.request
import urllib.error

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _token():
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    try:
        with open(os.path.join(ROOT, ".claude", "settings.local.json")) as f:
            return json.load(f).get("env", {}).get("GITHUB_TOKEN")
    except Exception:
        return None


def _config():
    try:
        with open(os.path.join(ROOT, "config", "settings.json")) as f:
            return json.load(f).get("github", {})
    except Exception:
        return {}


def commits_since(since_iso, repos=None):
    """Return commits across repos since an ISO timestamp.

    Result: {"available": bool, "commits": [{repo, sha, message, date}], "note": str}
    """
    token = _token()
    cfg = _config()
    repos = repos if repos is not None else cfg.get("repos", [])
    repos = [r for r in repos if "/" in r]  # need owner/repo
    if not token:
        return {"available": False, "commits": [], "note": "no GITHUB_TOKEN set"}
    if not repos:
        return {"available": False, "commits": [],
                "note": "no repos configured as owner/repo"}
    commits = []
    for r in repos:
        url = "https://api.github.com/repos/%s/commits?since=%s&per_page=100" % (r, since_iso)
        req = urllib.request.Request(url)
        req.add_header("Authorization", "Bearer " + token)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("User-Agent", "dailyplan")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode())
        except Exception as e:
            return {"available": False, "commits": commits,
                    "note": "GitHub error on %s: %s" % (r, str(e)[:80])}
        for c in data:
            msg = (c.get("commit", {}).get("message", "") or "").splitlines()
            commits.append({
                "repo": r,
                "sha": (c.get("sha") or "")[:7],
                "message": msg[0] if msg else "",
                "date": c.get("commit", {}).get("author", {}).get("date", ""),
            })
    return {"available": True, "commits": commits, "note": ""}


def commit_count_since(since_iso, repos=None):
    """commits_since + a `count` convenience for the Business proxy score."""
    r = commits_since(since_iso, repos=repos)
    out = dict(r)
    out["count"] = len(r.get("commits", []))
    return out
