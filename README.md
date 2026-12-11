# jp-radar-mcp

**What is Japan reading right now? Ask your AI agent.**

A one-file MCP server that gives AI agents a live radar over Japanese
content: Hatena Bookmark hot entries, Google Trends (JP), Qiita, Zenn
and note — in one call, with no login and no API key.

- Single Python file, standard library only, zero dependencies
- No login, no cookies, no API key, read-only
- Compact output (title / URL / score) so it barely eats your context window
- One dead source never kills the radar; failures are reported per source
- 10-minute in-memory cache, gentle on every endpoint

## Install: paste one sentence to your AI

> Install jp-radar-mcp from https://github.com/ellena-na/jp-radar-mcp —
> register `python3 server.py` as an MCP server and verify with `jp_status`.

Manual setup (Claude Code / Cursor / any MCP client):

```json
{
  "mcpServers": {
    "jp-radar": { "command": "python3", "args": ["/path/to/server.py"] }
  }
}
```

## Tools

| Tool | What it does |
|---|---|
| `jp_trending` | Japan right now: Hatena hot entries, Google Trends JP, latest Qiita & Zenn |
| `jp_search` | Search one topic across Qiita, Zenn and note at once |
| `jp_status` | Which sources are reachable, and how fast |

Try it without MCP:

```sh
python3 server.py trending --limit 10
python3 server.py search "AIエージェント" --limit 5
python3 server.py status
```

## Why

Trend monitors for China (TrendRadar) and the global web (WorldMonitor)
have tens of thousands of stars. Japan had nothing equivalent for AI
agents: each platform had at most a tiny single-purpose MCP server.
This fills that gap with the lightest possible tool.

## Notes / Disclaimer

Unofficial tool. Not affiliated with Hatena, Google, Qiita, Zenn or note.
Public endpoints only; some are unofficial and may break without notice.
Article copyrights belong to their authors. Do not use for bulk
collection, redistribution, or building AI training datasets.
Respect each service's terms.

## License

MIT
