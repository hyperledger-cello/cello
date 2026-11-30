# Cello MCP Server

A read-only MCP server for inspecting a Hyperledger Cello API Engine.
It authenticates with a per-user API key (`Authorization: Api-Key <key>`) and
exposes a few query tools. It never creates, updates, or deletes anything. The
tools are the copilot's (`copilot/tools.py`), so both share one definition.

## Tools

- `check_health`
- `list_nodes`
- `list_channels`
- `list_chaincodes`
- `list_organizations`

The list tools take an optional `limit` (default 50, maximum 100) and
`page` (default 1). Use the same page size when requesting the next page.
Older callers can still use `per_page` instead of `limit`; a request with
only `page` uses the old page size of 100.

## Setup

Requires Python 3.10+.

```bash
cd src/mcp-server
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## API key

Log in once with `POST /api/v1/login` to get a JWT (copy `data.token`):

```bash
curl -s -X POST http://localhost:8080/api/v1/login \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "change_me"}'
```

Then create a key with `POST /api/v1/api-keys` using `Authorization: JWT <token>`
and body `{"name":"mcp"}`:

```bash
curl -s -X POST http://localhost:8080/api/v1/api-keys \
  -H "Authorization: JWT <token>" \
  -H "Content-Type: application/json" \
  -d '{"name":"mcp"}'
```

The key is shown only once, is read-only by default, and expires after 90 days.
Set `CELLO_API_KEY` (and optionally `CELLO_API_BASE`):

```bash
export CELLO_API_KEY=paste-the-key-here
export CELLO_API_BASE=http://localhost:8080/api/v1 # optional
```

## MCP client config

For Claude Code, copy the example to the repository root and replace the
placeholder paths with absolute paths on your machine. Start the client from
the shell where you exported `CELLO_API_KEY` so it can expand the variable.

```bash
cp .mcp.example.json ../../.mcp.json
```

For other MCP clients, set `CELLO_API_KEY` and, if needed, `CELLO_API_BASE`
in the server environment using the client's configuration.

## Test

1. Start Cello: `make local`
2. Reload your MCP client and confirm the `cello` server is connected.
3. Ask, in plain language:

   - "Is the Cello API healthy?"
   - "List the nodes in Cello."
   - "Show all channels and chaincodes."

The client picks the right tool automatically. If a call fails, the
tool returns a structured error (`ok`, `error`, `detail`, `hint`) that
explains what went wrong and what to do next.
