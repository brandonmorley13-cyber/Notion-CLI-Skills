"""Notion access adapter for the dailyplan / Personal Assistant skill.

Thin interface over the local `ntn` CLI (which is proven to work here). All
business logic goes through these functions, never `ntn` directly — so a later
cloud move only swaps this module's internals for the direct Notion API.

Read recipes proven this session: search, blocks children, datasources query,
pages get. Writes: create page, create database, create row, append blocks,
trash. Keychain hang avoided via NOTION_KEYRING=0; token from the project's
own git-ignored .claude/settings.local.json.
"""
import json
import os
import subprocess

NTN = "/Users/admin/.local/bin/ntn"


def _root():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.abspath(os.path.join(here, "..", ".."))


def _token():
    path = os.path.join(_root(), ".claude", "settings.local.json")
    with open(path) as f:
        return json.load(f)["env"]["NOTION_API_TOKEN"]


def api(path, method="GET", body=None):
    """Call the Notion public API via `ntn api`. Returns parsed JSON.

    Raises RuntimeError on a Notion error object or a non-JSON response.
    """
    env = dict(os.environ)
    env["NOTION_API_TOKEN"] = _token()
    env["NOTION_KEYRING"] = "0"
    args = [NTN, "api", path, "-X", method]
    if body is not None:
        args += ["-d", json.dumps(body)]
    p = subprocess.run(args, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, env=env)
    out = (p.stdout or "").strip() or (p.stderr or "").strip()
    try:
        d = json.loads(out)
    except Exception:
        raise RuntimeError("ntn api %s %s -> non-JSON: %s" % (method, path, out[:300]))
    if isinstance(d, dict) and d.get("object") == "error":
        raise RuntimeError("Notion %s %s: %s" % (
            d.get("status"), d.get("code"), (d.get("message") or "")[:300]))
    return d


# ---- reads ----

def search(query="", page_size=100):
    return api("/v1/search", "POST", {"query": query, "page_size": page_size})


def get_page(page_id):
    return api("/v1/pages/%s" % page_id, "GET")


def get_children(block_id, page_size=100):
    return api("/v1/blocks/%s/children?page_size=%d" % (block_id, page_size), "GET")


def query(ds_id, body=None):
    return api("/v1/data_sources/%s/query" % ds_id, "POST", body or {})


# ---- writes ----

def create_page(parent_page_id, title, children=None):
    body = {"parent": {"type": "page_id", "page_id": parent_page_id},
            "properties": {"title": [{"text": {"content": title}}]}}
    if children:
        body["children"] = children
    return api("/v1/pages", "POST", body)


def set_schema(ds_id, properties):
    """Apply a property schema to an existing data source: rename its default
    title property to the schema's title key, and add the rest."""
    cur = api("/v1/data_sources/%s" % ds_id, "GET")
    cur_title = next((k for k, v in (cur.get("properties") or {}).items()
                      if v.get("type") == "title"), "Name")
    want_title = next((k for k, v in properties.items() if "title" in v), None)
    patch = {}
    if want_title and want_title != cur_title:
        patch[cur_title] = {"name": want_title}
    for k, v in properties.items():
        if "title" in v:
            continue
        patch[k] = v
    if patch:
        api("/v1/data_sources/%s" % ds_id, "PATCH", {"properties": patch})


def create_database(parent_page_id, title, properties):
    """Create a database, then apply the property schema to its data source.

    Creating with top-level `properties` is silently dropped on this API
    version, so the schema must be set on the data source afterward."""
    resp = api("/v1/databases", "POST", {
        "parent": {"type": "page_id", "page_id": parent_page_id},
        "title": [{"text": {"content": title}}]})
    ds = data_source_id(resp)
    if ds:
        set_schema(ds, properties)
    return resp


def data_source_id(db_resp):
    ds = db_resp.get("data_sources") or []
    return ds[0]["id"] if ds else None


def create_row(ds_id, properties, db_id=None):
    """Create a row. Tries the data_source_id parent (new model); falls back to
    database_id if the API version requires it."""
    try:
        return api("/v1/pages", "POST", {
            "parent": {"type": "data_source_id", "data_source_id": ds_id},
            "properties": properties})
    except RuntimeError:
        if db_id:
            return api("/v1/pages", "POST", {
                "parent": {"type": "database_id", "database_id": db_id},
                "properties": properties})
        raise


def update_page(page_id, properties):
    return api("/v1/pages/%s" % page_id, "PATCH", {"properties": properties})


def append(block_id, children):
    return api("/v1/blocks/%s/children" % block_id, "PATCH", {"children": children})


def trash(page_id):
    """Trash a page (or database) via the proven `ntn pages trash` command;
    PATCH-archived is unreliable here. Trashing a parent cascades to children."""
    env = dict(os.environ)
    env["NOTION_API_TOKEN"] = _token()
    env["NOTION_KEYRING"] = "0"
    p = subprocess.run([NTN, "pages", "trash", page_id, "--yes"],
                       capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, env=env)
    return (p.stdout or p.stderr or "").strip()


# ---- helpers ----

def title_of(page):
    for _, v in (page.get("properties") or {}).items():
        if v.get("type") == "title":
            return "".join(x.get("plain_text", "") for x in v.get("title", []))
    return ""


def resolve_ds(db_id):
    """database id -> its first data source id."""
    d = api("/v1/databases/%s" % db_id, "GET")
    ds = d.get("data_sources") or []
    return ds[0]["id"] if ds else None


def query_db(db_id, body=None):
    ds = resolve_ds(db_id)
    return query(ds, body) if ds else {"results": []}


def all_children(block_id):
    """All child blocks, following pagination."""
    out, cursor = [], None
    while True:
        path = "/v1/blocks/%s/children?page_size=100" % block_id
        if cursor:
            path += "&start_cursor=%s" % cursor
        d = api(path, "GET")
        out.extend(d.get("results", []))
        if not d.get("has_more"):
            break
        cursor = d.get("next_cursor")
    return out


def delete_block(block_id):
    return api("/v1/blocks/%s" % block_id, "DELETE")


# ---- page rebuild + idempotent upsert (added for the State-DB model) ----

# Only blocks the skill itself writes are cleared on a rebuild. Anything else —
# notably a child_database (the State DB) or a child_page the user added — is left
# untouched, so rebuilding the Daily Command page can never trash the State DB.
OWNED_BLOCK_TYPES = {
    "heading_1", "heading_2", "heading_3", "paragraph", "bulleted_list_item",
    "numbered_list_item", "to_do", "divider", "callout", "quote", "toggle",
}


def snapshot_page(page_id, path):
    """Write a full {page, children} JSON backup before any destructive write."""
    data = {"page": get_page(page_id), "children": all_children(page_id)}
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)
    return path


def rebuild_page(page_id, blocks, snapshot_path=None):
    """Snapshot, clear only skill-owned blocks, then append `blocks` in batches.

    Preserves child_database / child_page and anything not in OWNED_BLOCK_TYPES."""
    if snapshot_path:
        snapshot_page(page_id, snapshot_path)
    for b in all_children(page_id):
        if b.get("type") in OWNED_BLOCK_TYPES:
            delete_block(b["id"])
    for i in range(0, len(blocks), 90):
        append(page_id, blocks[i:i + 90])
    return {"appended": len(blocks)}


def upsert_row(ds_id, filter_body, properties, db_id=None):
    """Idempotent row write: update the first row matching `filter_body`, else
    create one. `filter_body` is a Notion data-source query filter object."""
    body = {"filter": filter_body} if filter_body else {}
    res = query(ds_id, body).get("results", [])
    if res:
        return update_page(res[0]["id"], properties)
    return create_row(ds_id, properties, db_id=db_id)

