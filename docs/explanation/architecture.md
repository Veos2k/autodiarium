# How Autodiarium is built

Autodiarium is four small programs and a language model server. They share one SQLite database and one file store,
except the AI agent, which has no access to either.

```
 browser ──HTTPS──> Caddy ──> diarium-web (uvicorn diarium.api:app, 127.0.0.1:8000)
                                   │  pages, API, backups, schedule
 scanner folder / e-mail ──> diarium-watch ──┐
                                             ├──> SQLite database (DIARIUM_DB) + file store (DIARIUM_STORE)
 diarium-agent ──MCP──> diarium-mcp ─────────┘       (127.0.0.1:8765)
       │
       └──> language model server (LOCAL_LLM_URL, OpenAI-compatible API, on the school's own computer)
```

## The parts

| Part | What it does |
|---|---|
| `diarium-web` | The web pages and the API. It also runs the backup schedule, the law wiki check and other timed jobs (unless `DIARIUM_SCHEMA=0`), among them the diarium folder's writer. Run it with one worker. |
| `diarium-watch` | Reads the scanner folder, the intake folders and the e-mail box, and registers each new file once (`mapp_fil`). |
| `diarium-mcp` | The only door for the AI. It offers a fixed list of tools ([AI tools](../reference/mcp-tools.md)), logs every call and listens only on `127.0.0.1`. |
| `diarium-agent` | Asks the MCP server for work every few seconds, asks the language model, and saves the answer as a proposal through the MCP tools. |
| Language model | Any server with an OpenAI-compatible API. The demo uses a local Qwen model. |

## Why the AI is a separate program

The agent cannot read the database or the files. It can do only what an MCP tool allows, and no tool can decide,
release, approve or delete. If the model behaves badly, the worst it can do is make bad proposals, which a person
then rejects. See [People decide, the AI proposes](human-in-the-loop.md).

The same split makes the AI optional. When the agent is not running, the diarium still works: a new document's page
says *AI-stödet är inte igång*, and people fill in the details themselves.

## Data

- **The database** holds the register, the cases, the requests, the decisions, the settings and the audit log. It runs
  in WAL mode, so the web server, the MCP server and `diarium-watch` can use it at the same time. See
  [Data model](../reference/data-model.md).
- **The file store** keeps every file once, named by its SHA-256. A file is never changed. Masked copies, text
  recognition and signed documents are new files next to the original.
- **The audit log** is a table where each row holds a hash of the row before. A change afterwards breaks the chain,
  and `diarium-verifiera` (or the auditor's page) finds it.

## The diarium folder on the file server

Optionally, `diarium-web` keeps a read-only copy of the diarium in a folder on the file server
([how-to](../how-to/diarium-folder.md)). The schedule thread starts the writer (`diariemapp.py`) every few minutes in
its own daemon thread, behind a lock, so the diarium never waits for the file server. It is not a job in the `jobb`
table. The writer recomputes the desired tree from the database each time and compares it with its manifest; there are
no hooks in the rest of the code. All file-server specifics are behind a small target interface (`diariemapp_mal.py`,
one implementation: `NextcloudMal` over WebDAV). The permissions on the folder are not Autodiarium's: a guard on the
file server reads `GET /diariemapp/vakt` and opens or closes write access, and it keeps working when Autodiarium is gone.

## Where to read more

- [Deploy Autodiarium on a school server](../how-to/deploy-production.md): the systemd services and their hardening.
- [Code map](../reference/code-map.md): which module owns what.
