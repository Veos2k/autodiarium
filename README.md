# Zero-Click Diarium

MVP implementation of a zero-click diarium system for Swedish schools,
implementing the "Offentlighetsprincipen med lättnadsregler för enskilda
mindre huvudmän" (from 2027-01-01).

## Install

```bash
uv sync
uv add fastapi pymupdf pytest httpx jinja2 python-multipart starlette
```

## First run

```bash
# Initialize database and tokens
uv run diarium-init

# Start API server
uv run uvicorn diarium.api:app --port 8000

# Start MCP server (for AI agent)
uv run diarium-mcp

# Start intake watcher (optional)
DIARIUM_SCAN_DIR=/path/to/scan uv run diarium-watch

# Start AI agent (optional)
DIARIUM_MCP_TOKEN=<token> uv run diarium-agent
```

## Environment variables

- `DIARIUM_DB`: Path to SQLite database (default: data/diarium.db)
- `DIARIUM_STORE`: Path to content store (default: data/objects)
- `DIARIUM_SCAN_DIR`: Folder to watch for scanned documents
- `DIARIUM_MCP_TOKEN`: Token for AI agent to authenticate to MCP server
- `LOCAL_LLM_URL`: URL of local LLM (OpenAI-compatible)
- `IMAP_HOST`, `IMAP_USER`, `IMAP_PASS`: IMAP server credentials

## API

- `/api/idag`: Ogranskade handlingar + öppna begäran
- `/api/granska`: Godkänn AI-ordning
- `/api/upload`: Upload file
- `/api/sok?q=`: Search
- `/api/arenden/{id}`: View arende
- `/api/rattelser/{id}/godkann`: Approve correction
- `/api/begaran`: Create begäran
- `/api/begaran/{id}/beslut`: Make decision
- `/api/beslut/{id}/paket`: Download decision package
- `/api/logg/export`: Export audit log (REVISOR only)
- `/api/installningar`: Get/set settings

## MCP tools (for AI)

inkorg_lista, handling_hamta, handling_klassa, sok, arende_sok, arende_skapa,
handling_koppla, arende_avsluta, begaran_skapa, begaran_foresla,
maskning_foresla, utkast_skapa, rattelse_foresla, gallring_foresla, notifiera

## Testing

```bash
uv run pytest -q
```
