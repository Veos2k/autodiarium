# Old README (being split up)

> This is the README as it was on 2026-09-29. Its content is moving into the new documentation in `docs/`. This file will be removed when everything has moved. Start at [docs/index.md](index.md).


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
# nightly: copy to another disk on the LAN, encrypted blob to the cloud, delete copies older than 90 days
DIARIUM_BACKUP_MOTTAGARE=<gpg key> DIARIUM_BACKUP_FJARR=gdrive-krypterad:diarium \
  diarium-sakerhetskopia /disk2/backups --blob --ladda-upp --rensa

diarium-sakerhetskopia --kontrollera /disk2/backups/diarium-<time>
diarium-sakerhetskopia --provlas-senaste /disk2/backups          # restore test of the newest copy, logged
diarium-sakerhetskopia --aterlas <copy or blob> --db /path/diarium.db --filer /path/objects [--journal <file>]
diarium-verifiera                                     # verify the audit log hash chain

diarium-export /path [--krypterad]                    # full export: JSON per table, CSV, files, MANIFEST.sha256
diarium-import <export folder or blob> --db /new/diarium.db --filer /new/objects
diarium-earkiv /path [--ar 2027] [--utan-pdfa]        # E-ARK SIP: FGS Paketstruktur 2.0 + FGS Ärendehantering 2.0 (ERMS)
```

- **Backup.** The local copy is not encrypted and must stay on a disk that only the administrator can reach. The blob is encrypted with gpg (AES-256) and is meant for storage outside the building; only files ending in `.gpg` are uploaded. Put an rclone `crypt` remote on top of Google Drive, so the blob is encrypted twice. Generate the gpg key on another machine and import only the public key on the server, so a break-in on the server does not expose old backups. `--rensa` deletes old blobs permanently (not to the Google Drive trash). Restore always verifies the copy first, including the log hash chain, and refuses a copy that was changed. Never copy the database file directly while the server runs.
- **Managed in the browser.** The page `/sakerhetskopia` (registrator only) shows the status, runs every step as a background job with live progress (copy, test restore, export, E-ARK package, cloud test, cleanup), lists copies and exports (download, delete), restores the live database from a copy (typed confirmation; a safety copy is taken first, logins and the job list are kept), and holds the settings: folder, time, days kept, cloud target, gpg key (paste a public key), weekly test restore. Settings live in the `installning` table; the environment variables below are only fallbacks. Only one job runs at a time, also across processes (file lock).
- **Schedule.** The web server runs the schedule itself (a thread that checks every minute what is due according to the settings). Set `DIARIUM_SCHEMA=0` to turn that off and use `deploy/systemd/diarium-schema.timer` (runs `diarium-sakerhetskopia --schema` every 15 minutes; it only does what is due, so running it often is safe).
- **AI.** The help chat (registrator) can read the status, start steps and change a setting, each after a Ja/Nej click. The MCP server gives the AI agent every backup action: `sakerhetskopia_status`, `_lista`, `_jobb`, `_starta` (copy, test restore, export, E-ARK package and cloud test run directly), and `_andra_installning`, `_lagg_till_nyckel`, `_ta_bort_paket`, `_aterstall` and cleanup, which only create a **request** (table `godkannande`, human in the loop). The registrator sees it with the agent's reason at the top of `/sakerhetskopia` (and gets a notification) and approves or rejects it there; only then is the change made, in the registrator's name (restore also needs the typed word). Requests expire after 24 hours, at most 10 can wait, and the chat can never approve. `_godkannande` lets the agent follow up. So text in an incoming document can never redirect the backup on its own. Help page: `content/handbok/sakerhetskopia.md`.
- **Gallring journal.** Every gallring is also appended to a journal file outside the database (`DIARIUM_GALLRINGSJOURNAL`). A restore replays every entry that is newer than the copy, so a restored copy never brings back handlings that were gallrade after the copy was taken.
- **Export and import.** `diarium-export` writes everything in open formats. `diarium-import` reads such an export back into an empty database (after a crash or a move to a new server): it checks the manifest and the log chain, rebuilds the search index, and the users can log in as before. Sessions are never exported.
- **Archive delivery.** `diarium-earkiv` builds an E-ARK SIP in Riksarkivet's FGS formats: METS, ERMS 2.1.2, PREMIS 3.0, Riksarkivet's additionalPackageInfo, the original files, and a PDF/A-2b rendition of every PDF (Ghostscript). The tests validate every package against the official schemas that ship in the package. `--kontrollera <pkg> --officiell` (and every E-ARK job on the page) also runs the E-ARK reference validator (commons-ip, CSIP/SIP 2.1.0) and veraPDF when they are installed: Java 21 (`apt install openjdk-21-jre-headless`), `/opt/commons-ip/commons-ip2-cli-2.12.0.jar` (github.com/keeps/commons-ip releases) and veraPDF in `/opt/verapdf` (software.verapdf.org, unattended izpack install). commons-ip 2.12.0 lacks `message/rfc822` in its MIME list although IANA registers it; that one finding is reported as a known validator error.
- Background and legal reasoning: `docs/research/juridik_backup.md` and `docs/research/standarder_export.md`.

## Environment variables

- `DIARIUM_DB`: SQLite database (default `data/diarium.db`)
- `DIARIUM_STORE`: content-addressed file store (default `data/objects`)
- `DIARIUM_HTTPS=1`: session cookies get the `Secure` flag
- `DIARIUM_MAX_FIL`: largest upload in bytes (default 50 000 000)
- `DIARIUM_SCAN_DIR`: folder to watch for scanned documents
- `DIARIUM_MCP_TOKEN`: token for the AI agent at the MCP server
- `DIARIUM_AI_TANK=0`: turn off the model's reasoning in the agent. On by default: the model thinks before it classifies, which takes about 30 seconds per handling but picks the right paragraph far more often
- `DIARIUM_CHATT_TANKE`: how much the chat assistant thinks: `low`, `medium` (default), `xhigh`, or `av` for off
- `DIARIUM_BACKUP_MOTTAGARE`: gpg key to encrypt the backup blob to. Generate the key on another machine and import only the public key here
- `DIARIUM_BACKUP_LOSENFIL`: file with a passphrase, used only if there is no key (weaker: the secret is then on the server)
- `DIARIUM_BACKUP_FJARR`: rclone target for the blob, for example `gdrive-krypterad:diarium` (an rclone crypt remote on top of Google Drive)
- `DIARIUM_BACKUP_DAGAR`: how long copies are kept, default 90
- `DIARIUM_BACKUP_MAPP`, `DIARIUM_EXPORT_MAPP`: fallback folders for copies and exports (normally set on the page)
- `DIARIUM_SCHEMA=0`: the web server does not run the backup schedule (use the systemd timer instead)
- `DIARIUM_EARK_VALIDATOR`, `DIARIUM_VERAPDF`: paths to the commons-ip CLI jar and veraPDF, if not in `/opt`
- `DIARIUM_GALLRINGSJOURNAL`: the gallring journal file (default: next to the copies when a backup folder is set, otherwise next to the database)
- `DIARIUM_PUBLIK_URL`: the public address in download links, for example `https://diarium.skolan.se` (default: the address of the request)
- `DIARIUM_SMTP_HOST`, `DIARIUM_SMTP_PORT` (587), `DIARIUM_SMTP_USER`, `DIARIUM_SMTP_PASS`, `DIARIUM_SMTP_FROM`: send the reply e-mail. Without `DIARIUM_SMTP_HOST` nothing is sent, and the registrator sends the reply from their own mail program
- `LOCAL_LLM_URL`: local OpenAI-compatible LLM (the AI support and the help chat)
- `IMAP_HOST`, `IMAP_USER`, `IMAP_PASS`: mailbox for e-mail intake

## Security

- Roles: registrator (`ADMIN`), beslutsfattare, revisor. The AI has no role in the web UI; it only
  uses the MCP tools, and it can never decide or release anything.
- Server-side sessions (idle 2 h, max 12 h). 10 failed logins in 15 minutes lock that address for 15 minutes.
  Wrong Bearer codes from API clients count toward the same lock, and a successful login does not reset it.
  Wrong codes when confirming a decision (step-up) lock that user's confirmations for 15 minutes.
  The registrator can deactivate users and set new login codes; both log the user out at once.
- CSRF token on every change, CSP without inline scripts, `nosniff`, `frame-ancestors 'none'`.
- Files from senders are never shown as HTML or SVG: they are downloaded, sandboxed.
- A full refusal (avslag) never releases the documents: the link gives only the decision.
- Responses other than `/static/` are sent with `Cache-Control: no-store`; with `DIARIUM_HTTPS=1` also HSTS.
- JSON responses get `Content-Security-Policy: default-src 'none'`; every response has `X-XSS-Protection: 0`
  (the old browser filter is switched off, as OWASP recommends).
- SMTP and IMAP always verify the server's TLS certificate. SMTP login is refused without TLS.
- Every change is written to a hash-chained audit log that cannot be updated or deleted.
- CSV exports protect against spreadsheet formulas.
- `DIARIUM_DEMO=1` shows one-click demo login buttons on the login page (no code, so no lockout applies to them);
  never set it in production. The server logs a warning at startup when it is set.

## The chat assistant ("Fråga AI-handläggaren")

The chat acts as the logged-in person, with that person's rights. It never shows document content
in the chat; it opens pages and search lists instead. It knows which page the person is on.

- Everyone: questions about the rules (wiki, handbook, templates) and opening pages.
- Registrator and beslutsfattare: searches (shown in the search list), what is waiting (counts only),
  approving a handling, marking a begäran as expedited, creating a case, linking the handling to a case and
  registering a begäran by phone or visit.
- Registrator: editing the handling on the page (never public status or secrecy marking) and handling correction
  proposals.
- Everything that changes something is shown as a Ja/Nej question, edits included (with the old and new values).
  Nothing happens until the person clicks Ja; the click calls the endpoint in the person's name and the audit log
  marks it "via chatten". An edit is not saved if the handling changed after the question was shown.
- The chat never decides a begäran. Release, masking and refusal are decided on the Beslut page.
- Questions and answers are not stored on the server; only metadata is logged. The conversation lives in the
  browser for one login (shared by all tabs, removed at logout or when another login starts). The AI remembers
  nothing between logins; case knowledge comes from the diarium itself (comments, decisions, history).
- Up to 40 tool calls per question (the one local model is shared by everyone and serves one question at a time).

## Sending the reply with a download link

When a begäran is decided, step 4 (Skicka) shows a reply that the AI has written. The registrator (or the person who decided) can edit it. One click does all of this:

1. It makes a personal link, `/hamta/<code>`. The link works 1, 2 or 3 times (you choose) and for 30 days.
2. It saves the reply as an outgoing handling in the ärende. The saved copy does not contain the link, because the copy is a public document.
3. It fills in the fee (from the settings for copies) and the Swish number set under Inställningar. With no fee set, the reply says that there is no fee.
4. It sends the reply by e-mail if the person wants e-mail and SMTP is set up. Otherwise the page shows the text with the link, a mail button and a letter to print.
5. It marks the begäran as expedierad.
6. It closes the ärende, unless "Håll ärendet öppet" is ticked or another begäran in the ärende is open.

The same file is never added twice to a begäran, and the zip file has each file once. A document that the person sent in themselves is marked "Personen skickade den själv" in the list.

Opening the download page does not count. Only the "Ladda ner" button counts, so mail programs that pre-open links do not use up the link. Each download is logged, and the person who sent the link gets a notice. On the begäran page you can see how many times the link has been used, make a new link (this closes the old one), or close the link.

The download page is the only page that must be reachable from the internet. In the reverse proxy, expose only `/hamta/` and `/static/`.

## Collaboration on a begäran

There is one shared queue: registrators and beslutsfattare both register, collect documents, comment and assign a
begäran to a colleague. One person can do the whole flow alone (register → collect → "Listan är klar – pröva nu" →
decide → send); the law has no four-eyes requirement. Asking another person to review is optional ("Vill du att
någon annan prövar"). Anyone working on the begäran may prepare masking (add or remove boxes). Masking and refusal need the right
to decide. Only the people named in the board's signed delegation decision have that right: the registrator
drafts the decision under Inställningar → "Vem får besluta?", downloads it as PDF, the board and the named
people sign it, and the scan is registered in the diarium (its own ärende, notices to all users). Registering
it replaces the previous decision; the unsigned draft is rejected. The right can be removed at once but only
granted by a new signed decision. An optional "four eyes" setting stops the person who added a masking box
from deciding on it. "Senaste beslut" on the Beslut page links each decision to its begäran and shows the next
step (send the package and mark it expedierad). "Sedan sist" on Idag shows what happened since the
last login.

## Skapa, file formats and OCR

- **Skapa** (`/skapa`, registrator and beslutsfattare; the revisor only reads): drop many files at once (max 50), say whether they came in or were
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

## The workflow, "Att göra nu" and page help

- Idag shows **Att göra nu**, grouped by numbered phase in the order of the work: 1 Ta emot (blue),
  2 Samla handlingar (violet), 3 Pröva och besluta (amber), 4 Skicka (green). Late items come first inside each
  phase. A colour always has its name next to it. **Så arbetar vi** (`/sa-arbetar-vi`) explains the flows.
- **The work moves on by itself.** Each begäran has a **Nästa steg** card under the step bar. After each action
  the app goes to the next step, and after the last step to the next item in Att göra, with a short notice
  (`?klart=<code>`; only whitelisted texts from `guide.KLART` are shown):
  - Register a begäran → the begäran (Samla).
  - "Listan är klar – skicka till prövning" (`POST /api/begaran/{id}/till-provning`) → the registrar picks a
    decider, who gets it in Att göra; a decider goes straight to the decision.
  - Decision → the begäran at step 4 Skicka (package and "Markera som expedierad").
  - Expediera → the next item in Att göra.
  - Skapa → Ordna → review the new handlingar one by one ("Spara och godkänn" → the next unreviewed handling
    in the same ärende, then the oldest one).
  - **Fortsätt senare** always goes back to Idag. Unfinished work stays in Att göra.
- The chat has a fixed button **Hjälp med den här sidan** (`GET /api/sidhjalp`): what the page is for and which
  step the user is in. No AI call. The chat prompt also gets the page and step, so typed questions are answered
  for the current page.

## My account, date formats and themes

- **Mitt konto** (`/mitt-konto`, the user's name in the header) holds personal settings: theme, date format and
  "Logga ut överallt". The settings are stored on the account (`anvandare.tema`, `anvandare.datumformat`), so they
  survive logins and server restarts. The admin's theme in Inställningar is the default for users who have not
  chosen one.
- **Date format:** Automatiskt (default), 2026-09-25, 25.09.2026, 25/09/2026 or 09/25/2026, always with 24-hour
  time. Automatiskt uses the browser's language, country and time zone; the browser tells the server in the
  cookie `datumformat_auto` (fallback: `Accept-Language`). Date fields are text fields in the chosen format with a
  calendar button. The server always gets ISO dates.
- **Themes:** 22 themes that all meet WCAG 2.1 AA contrast (`content/teman.json`, tested). Twelve have their own
  artwork (`static/teman/*.svg`, no scripts, nothing loaded from outside): Norrsken, Morgon i skärgården,
  Fjällvidd (default), Storstad natt, Sommaräng, Neon, and six animated ones: Djuphavet (jellyfish), Galax,
  Eldflugor, Körsbärsblom, Luftballonger and Vinterstuga. The animations are CSS inside the SVG and stop when the
  user has chosen reduced motion (`prefers-reduced-motion`). The artwork fades out towards the text. Ten themes are
  colours only. A theme is applied at once when you click it; there is no save button.
- **Settings save themselves:** on Inställningar and Mitt konto every change is saved at once (text after a short
  pause) and a "Sparat" note confirms it. The sections on Inställningar fold out when you click the heading.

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
