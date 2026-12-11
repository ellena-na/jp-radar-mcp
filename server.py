#!/usr/bin/env python3
"""jp-radar-mcp: Japanese content radar for AI agents.

One file, Python standard library only, no login, no API key, read-only.
Aggregates public signals from Hatena Bookmark, Google Trends (JP),
Qiita, Zenn and note, and returns compact, token-light results.

Run as an MCP server (stdio, JSON-RPC 2.0):
    python3 server.py

Or try it from the CLI:
    python3 server.py trending --limit 10
    python3 server.py search "AIエージェント" --limit 5
    python3 server.py status
"""
import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

VERSION = "0.1.0"
UA = "jp-radar-mcp/0.1 (read-only; public endpoints)"
TIMEOUT = 15
CACHE_TTL = 600
_cache = {}


def fetch(url):
    now = time.time()
    hit = _cache.get(url)
    if hit and now - hit[0] < CACHE_TTL:
        return hit[1]
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        body = r.read()
    _cache[url] = (now, body)
    return body


def fetch_json(url):
    return json.loads(fetch(url).decode("utf-8", "replace"))


def item(source, title, url, score=None, extra=None):
    d = {"source": source, "title": (title or "").strip(), "url": url}
    if score is not None:
        d["score"] = score
    if extra:
        d.update(extra)
    return d


# ---------- sources (public, no auth) ----------

def src_hatena(limit):
    root = ET.fromstring(fetch("https://b.hatena.ne.jp/hotentry.rss"))
    ns = {"rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
          "rss": "http://purl.org/rss/1.0/",
          "hatena": "http://www.hatena.ne.jp/info/xmlns#"}
    out = []
    for e in root.findall("rss:item", ns)[:limit]:
        title = e.findtext("rss:title", "", ns)
        link = e.findtext("rss:link", "", ns)
        count = e.findtext("hatena:bookmarkcount", "", ns)
        out.append(item("hatena", title, link,
                        int(count) if count.isdigit() else None))
    return out


def src_google_trends(limit):
    root = ET.fromstring(fetch("https://trends.google.com/trending/rss?geo=JP"))
    out = []
    for e in root.iter("item"):
        title = e.findtext("title", "")
        traffic = ""
        for child in e:
            if child.tag.endswith("approx_traffic"):
                traffic = child.text or ""
        q = urllib.parse.quote(title)
        out.append(item("google-trends-jp", title,
                        f"https://trends.google.com/trending?geo=JP&q={q}",
                        extra={"traffic": traffic} if traffic else None))
        if len(out) >= limit:
            break
    return out


def src_qiita_latest(limit):
    data = fetch_json("https://qiita.com/api/v2/items?" +
                      urllib.parse.urlencode({"page": 1, "per_page": limit}))
    return [item("qiita", x.get("title"), x.get("url"), x.get("likes_count"),
                 {"author": (x.get("user") or {}).get("id")}) for x in data]


def src_qiita_search(query, limit):
    data = fetch_json("https://qiita.com/api/v2/items?" +
                      urllib.parse.urlencode(
                          {"page": 1, "per_page": limit, "query": query}))
    return [item("qiita", x.get("title"), x.get("url"), x.get("likes_count"),
                 {"author": (x.get("user") or {}).get("id")}) for x in data]


def src_zenn_latest(limit):
    data = fetch_json("https://zenn.dev/api/articles?" +
                      urllib.parse.urlencode({"order": "latest", "count": limit}))
    return [item("zenn", x.get("title"), "https://zenn.dev" + (x.get("path") or ""),
                 x.get("liked_count"),
                 {"author": (x.get("user") or {}).get("username")})
            for x in data.get("articles", [])]


def src_zenn_search(query, limit):
    data = fetch_json("https://zenn.dev/api/search?" +
                      urllib.parse.urlencode(
                          {"source": "articles", "q": query, "page": 1}))
    return [item("zenn", x.get("title"), "https://zenn.dev" + (x.get("path") or ""),
                 x.get("liked_count"),
                 {"author": (x.get("user") or {}).get("username")})
            for x in data.get("articles", [])[:limit]]


def src_note_search(query, limit):
    data = fetch_json("https://note.com/api/v3/searches?" +
                      urllib.parse.urlencode(
                          {"context": "note", "q": query,
                           "size": limit, "start": 0}))
    notes = ((data.get("data") or {}).get("notes") or {}).get("contents") or []
    out = []
    for x in notes[:limit]:
        user = (x.get("user") or {}).get("urlname") or ""
        out.append(item("note", x.get("name"),
                        f"https://note.com/{user}/n/{x.get('key')}",
                        x.get("like_count"), {"author": user}))
    return out


TRENDING = {"hatena": src_hatena, "google-trends-jp": src_google_trends,
            "qiita": src_qiita_latest, "zenn": src_zenn_latest}
SEARCH = {"qiita": src_qiita_search, "zenn": src_zenn_search,
          "note": src_note_search}


def collect(kind, limit, sources=None, query=None):
    table = TRENDING if kind == "trending" else SEARCH
    names = [s for s in (sources or list(table)) if s in table]
    results, errors = [], {}
    for name in names:
        try:
            got = table[name](limit) if kind == "trending" else table[name](query, limit)
            results.extend(got)
        except Exception as e:  # one dead source must not kill the radar
            errors[name] = f"{type(e).__name__}: {e}"[:160]
    seen, deduped = set(), []
    for r in results:
        key = re.sub(r"\W+", "", (r["title"] or "").lower())[:60]
        if key and key in seen:
            continue
        seen.add(key)
        deduped.append(r)
    return {"count": len(deduped), "items": deduped, "errors": errors}


def status():
    checks = {}
    for name, fn in TRENDING.items():
        t0 = time.time()
        try:
            n = len(fn(1))
            checks[name] = {"ok": True, "items": n,
                            "ms": round((time.time() - t0) * 1000)}
        except Exception as e:
            checks[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:160]}
    return {"version": VERSION, "sources": checks}


# ---------- MCP (stdio JSON-RPC 2.0) ----------

TOOLS = [
    {"name": "jp_trending",
     "description": "What Japan is reading right now: Hatena Bookmark hot entries, "
                    "Google Trends JP, latest Qiita and Zenn. No login, compact output.",
     "inputSchema": {"type": "object", "properties": {
         "limit": {"type": "integer", "default": 10,
                   "description": "Items per source (1-30)"},
         "sources": {"type": "array", "items": {"type": "string",
                     "enum": list(TRENDING)}}}}},
    {"name": "jp_search",
     "description": "Search a topic across Qiita, Zenn and note at once. "
                    "Returns titles, URLs and like counts only (token-light).",
     "inputSchema": {"type": "object",
                     "properties": {
                         "query": {"type": "string"},
                         "limit": {"type": "integer", "default": 5},
                         "sources": {"type": "array", "items": {
                             "type": "string", "enum": list(SEARCH)}}},
                     "required": ["query"]}},
    {"name": "jp_status",
     "description": "Check which sources are reachable right now.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def clamp(v, default=10):
    try:
        return max(1, min(30, int(v)))
    except Exception:
        return default


def call_tool(name, args):
    args = args or {}
    if name == "jp_trending":
        return collect("trending", clamp(args.get("limit")), args.get("sources"))
    if name == "jp_search":
        if not args.get("query"):
            raise ValueError("query is required")
        return collect("search", clamp(args.get("limit"), 5),
                       args.get("sources"), args["query"])
    if name == "jp_status":
        return status()
    raise ValueError(f"unknown tool: {name}")


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:  # notification
        return None
    try:
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05",
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "jp-radar-mcp", "version": VERSION}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            p = msg.get("params") or {}
            data = call_tool(p.get("name"), p.get("arguments"))
            result = {"content": [{"type": "text",
                                   "text": json.dumps(data, ensure_ascii=False)}]}
        else:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32601, "message": f"method not found: {method}"}}
    except Exception as e:
        result = {"content": [{"type": "text", "text": f"error: {e}"}],
                  "isError": True}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    for name in ("trending", "search", "status"):
        p = sub.add_parser(name)
        if name == "search":
            p.add_argument("query")
        p.add_argument("--limit", type=int, default=10)
    args = ap.parse_args()
    if args.cmd == "trending":
        print(json.dumps(collect("trending", clamp(args.limit)),
                         ensure_ascii=False, indent=1))
    elif args.cmd == "search":
        print(json.dumps(collect("search", clamp(args.limit, 5), query=args.query),
                         ensure_ascii=False, indent=1))
    elif args.cmd == "status":
        print(json.dumps(status(), ensure_ascii=False, indent=1))
    else:
        serve()


if __name__ == "__main__":
    main()
