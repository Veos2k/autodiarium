# Zero-Click Diarium

A registry (diarium) for a Swedish independent school operator (enskild huvudman), built for the
public-records rules that apply from 2027-01-01 (skollagen 29 kap. 16–16 f §§, OSL, TF).
AI proposes registration details, secrecy and masking through a gated MCP interface.
A human reviews every proposal, and only a human decides on release.

The user interface, handbooks and law wiki are in Swedish. The design is in
`Zero-Click Diarium – Systemdesign v2.md`.

## Install

```bash
uv sync
```

## Run

```bash
uv run diarium-init                                   # database, processes, first users
uv run uvicorn diarium.api:app --host 127.0.0.1 --port 8000
uv run diarium-mcp                                    # MCP server for the AI support
DIARIUM_SCAN_DIR=/path/to/scan uv run diarium-watch   # intake from a scanner folder (optional)
DIARIUM_MCP_TOKEN=<token> uv run diarium-agent        # AI support (optional)
```

Put a TLS-terminating reverse proxy in front of the web server and set `DIARIUM_HTTPS=1`.
Start uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy address>`. Otherwise every user seems to come
from the proxy, and the login lockout (10 failures in 15 minutes per address) would lock everyone out.

## Operations

```bash
diarium-sakerhetskopia /backups                       # consistent copy of database + files, checked
diarium-sakerhetskopia --kontrollera /backups/diarium-<time>
diarium-verifiera                                     # verify the audit log hash chain
```

Never copy the database file directly while the server runs. Encrypt backups before they leave the machine.

## Environment variables

- `DIARIUM_DB`: SQLite database (default `data/diarium.db`)
- `DIARIUM_STORE`: content-addressed file store (default `data/objects`)
- `DIARIUM_HTTPS=1`: session cookies get the `Secure` flag
- `DIARIUM_MAX_FIL`: largest upload in bytes (default 50 000 000)
- `DIARIUM_SCAN_DIR`: folder to watch for scanned documents
- `DIARIUM_MCP_TOKEN`: token for the AI agent at the MCP server
- `LOCAL_LLM_URL`: local OpenAI-compatible LLM (the AI support and the help chat)
- `IMAP_HOST`, `IMAP_USER`, `IMAP_PASS`: mailbox for e-mail intake

## Security

- Roles: registrator (`ADMIN`), beslutsfattare, revisor. The AI has no role in the web UI; it only
  uses the MCP tools, and it can never decide or release anything.
- Server-side sessions (idle 2 h, max 12 h). 10 failed logins in 15 minutes lock that address for 15 minutes.
  The registrator can deactivate users and set new login codes; both log the user out at once.
- CSRF token on every change, CSP without inline scripts, `nosniff`, `frame-ancestors 'none'`.
- Files from senders are never shown as HTML or SVG: they are downloaded, sandboxed.
- Every change is written to a hash-chained audit log that cannot be updated or deleted.
- CSV exports protect against spreadsheet formulas.

## The chat assistant ("Fråga AI-handläggaren")

The chat acts as the logged-in person, with that person's rights. It never shows document content
in the chat; it opens pages and search lists instead. It knows which page the person is on.

- Everyone: questions about the rules (wiki, handbook, templates) and opening pages.
- Registrator and beslutsfattare: searches (shown in the search list), what is waiting (counts only),
  approving a handling and marking a begäran as expedited.
- Registrator: editing the handling on the page (never public status or secrecy marking), creating a case,
  linking the handling to a case, registering a begäran by phone or visit, and handling correction proposals.
- Anything that cannot be undone is shown as a Ja/Nej question. Nothing happens until the person clicks Ja;
  the click calls the normal endpoint and the audit log marks it "via chatten".
- The chat never decides a begäran. Release, masking and refusal are decided on the Beslut page.
- Questions and answers are not stored on the server; only metadata is logged. The conversation lives in the
  browser for one login (shared by all tabs, removed at logout or when another login starts). The AI remembers
  nothing between logins; case knowledge comes from the diarium itself (comments, decisions, history).
- Up to 40 tool calls per question (the one local model is shared by everyone and serves one question at a time).

## Collaboration on a begäran

There is one shared queue: registrators and beslutsfattare both collect documents, comment and assign a
begäran to a colleague. Anyone working on the begäran may prepare masking (add or remove boxes). Masking and refusal need the right
to decide. Only the people named in the board's signed delegation decision have that right: the registrator
drafts the decision under Inställningar → "Vem får besluta?", downloads it as PDF, the board and the named
people sign it, and the scan is registered in the diarium (its own ärende, notices to all users). Registering
it replaces the previous decision; the unsigned draft is rejected. The right can be removed at once but only
granted by a new signed decision. An optional "four eyes" setting stops the person who added a masking box
from deciding on it. "Senaste beslut" on the Beslut page links each decision to its begäran and shows the next
step (send the package and mark it expedierad). "Sedan sist" on Idag shows what happened since the
last login.

## Skapa, file formats and OCR

- **Skapa** (`/skapa`, registrator only): drop many files at once (max 50), say whether they came in or were
  written by the school, then check them (step 2) and put them in a new or open ärende (step 3). Also:
  tjänsteanteckningar (saved as PDF), new ärende, new begäran. Duplicates (same SHA-256) are not saved twice.
  Planned sources (Google Drive, Google Chat, InfoMentor, Nextcloud) are listed as "Kommer senare";
  e-mail and scanner are active when `IMAP_*` or `DIARIUM_SCAN_DIR` is set.
- **All files are saved.** Text is extracted with the standard library from docx/xlsx/pptx/odt/ods/rtf/html/
  md/csv/json/xml/txt/eml, and with pymupdf from PDF. Other files (exe, zip, audio, ...) are saved unchanged and
  shown as "Inte sökbar". Zip-based formats have a 50 MB uncompressed limit; text is capped at 2M characters.
- **OCR:** images and scanned PDF pages (pages without a text layer) are read by the local vision model.
  The agent gets them only through the MCP tools `ocr_vantande` (one file, pages as 150 dpi PNG) and
  `ocr_spara`. The text is stored as a new derived `fil` row (`roll='OCR'`, `harledd_fran` = the original);
  the original is never changed. The handling page labels it as machine-read text that may contain errors.
  The audit log stores only the number of characters, never the text.

## The guide and "Att göra nu"

- Idag shows **Att göra nu**: an ordered, role-specific list (late items first) with colour-coded phases:
  Ta emot (blue), Samla (violet), Pröva och besluta (amber), Skicka (green), Klart (grey).
  A colour always has its name next to it. **Så arbetar vi** (`/sa-arbetar-vi`) explains the three flows.
- At login the chat greets the user with the list and asks "Ska jag guida dig?". When the guide is on, it
  comments on each page, says what was just done, and ticks off finished items. All guide texts are fixed
  (`src/diarium/guide.py`), with no AI call. Typing "guida mig" or "sluta guida" switches it on or off,
  also without AI. The choice is stored per user (`anvandare.guide`), not the chat itself.

## MCP tools (for the AI)

inkorg_lista, handling_hamta, handling_klassa, sok, arende_sok, arende_skapa,
handling_koppla, arende_avsluta, begaran_skapa, begaran_foresla,
maskning_foresla, utkast_skapa, rattelse_foresla, gallring_foresla, notifiera,
begaran_vantande, begaran_ai_klar, ocr_vantande, ocr_spara

## Tests

```bash
uv run pytest -q
uv run python tests/seed_demo.py /tmp/demo   # demo data (logins: admin-token, beslutsfattare-token, revisor-token)
```
