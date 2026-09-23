# Build plan (from "Zero-Click Diarium – Systemdesign v2.md")

Style: ponytail (full). Read /home/villjam/node_modules/@dietrichgebert/ponytail/skills/ponytail/SKILL.md first and follow it.
Stdlib first, fewest files, no speculative abstractions, one small test file per phase.
Never simplify away: validation at trust boundaries, append-only guarantees, audit log, security checks.

## Stack (deliberate MVP choices)
- Python >=3.12, managed with `uv` (pyproject.toml, `uv add ...`, `uv run pytest`).
- SQLite via stdlib `sqlite3` + FTS5.  `# ponytail: sqlite, move to PostgreSQL+pgvector when >1 writer/100k docs`
- FastAPI (/api), official `mcp` SDK FastMCP (streamable HTTP, /mcp), PyMuPDF for PDF/redaction, stdlib `email` for .eml.
- No OCR, no embeddings, no passkeys in MVP (bearer tokens per user; step-up = re-enter token). Mark each with a `ponytail:` comment.
- Package layout: `diarium/` with at most: db.py, store.py, service.py, intake.py, mcp_server.py, api.py, redact.py, katalog.py (catalog+IHP+manual as data). Tests in `tests/`.

## Phases
1. Core: schema (9 tables + installning, per design doc "Datamodell"), SQLite triggers making `audit_logg` and `fil` append-only (UPDATE/DELETE raise), hash chain on audit_logg (sha256(prev_hash||row json), computed in Python inside same tx is fine), content-addressed store `objects/<sha[0:2]>/<sha>` write-once (chmod 0o444), service functions: klassa (all server-side checks from MCP tool table), arende_skapa (nr "YYYY-NNNN", never reused), koppla, avsluta, FORE_2027 rule (R1), begaran_skapa (tidsmal: 1 or 5 arbetsdagar, FULL = same day), gallra (R8: refuses before bevaras_till / <7 yrs, requires beslut_id, leaves tombstone), rattelse flow, v_diarium view masking sekretess_falt. Intake: ingest bytes/.eml -> fil(s) + unclassified handling in inkorg.
2. MCP server: 15 tools + 5 resources exactly as design doc, thin wrappers over service.py; every call audited with modell, manual_version, args hash.
3. Human API (/api endpoints from table) + beslut + redaction (PyMuPDF apply_redactions, rasterize 200dpi, strip metadata, verify redacted strings absent). Export only via signed beslut (403 otherwise). AI token gets 401 on /api.
4. Minimal UI (Jinja+HTMX, Swedish: Idag, Sök/ärende, Beslut) + intake watcher (scanner folder + IMAP poll) + agent loop script calling local LLM (LOCAL_LLM_URL, OpenAI-compatible) via MCP.

Each phase: acceptance tests from "Kravmatris" that belong to it, runnable with `uv run pytest -q`.

## Customer fact (2026-09-23)
Huvudmannen är STOR (>450 elever + >100 förskolebarn). Lättnadsregler gäller 2027–2028; från 2029-01-01 gäller FULL: registrering (5 kap. 1–2 §§ OSL), skyndsamhet, arkivlagen med kommunen som arkivmyndighet. Styrs av installning `huvudman_storlek` + `service.effektivt_lage(tidpunkt)`.
