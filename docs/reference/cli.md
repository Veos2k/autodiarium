# Commands

Autodiarium installs these commands in `.venv/bin/`. Their own help (`--help`) is in Swedish; this page describes them
in English. On a server set up with [the deploy guide](../how-to/deploy-production.md), run them through the
helper, which uses the `diarium` user and the settings file:

```bash
sudo diarium <name> [options]        # runs /opt/diarium/.venv/bin/diarium-<name>
```

In a development checkout, run them with `uv run diarium-<name>`.

All commands find the database in `DIARIUM_DB` (default `data/diarium.db`) and the file store in `DIARIUM_STORE`
(default `data/objects`). A relative path is relative to the folder the command runs in. See
[Configuration](configuration.md).

| Command | Does |
|---|---|
| [`diarium-init`](#diarium-init) | Creates a new diarium; changes the AI key; creates or removes an external agent's key; gives a registrar a new login code |
| [`diarium-verifiera`](#diarium-verifiera) | Checks the audit log's hash chain |
| [`diarium-sakerhetskopia`](#diarium-sakerhetskopia) | Takes, checks, encrypts, uploads, cleans and restores backup copies |
| [`diarium-export`](#diarium-export) | Exports everything in open formats |
| [`diarium-import`](#diarium-import) | Reads an export into an empty diarium |
| [`diarium-earkiv`](#diarium-earkiv) | Builds and checks an E-ARK archive package |
| [`diarium-mcp`](#diarium-mcp) | Runs the MCP server for the AI assistant |
| [`diarium-agent`](#diarium-agent) | Runs the AI assistant |
| [`diarium-watch`](#diarium-watch) | Fetches documents from the scanner folder and the mailbox |
| [`diarium-diariemapp`](#diarium-diariemapp) | The diarium folder on the file server: run, check, test the connection, status |
| [`diarium-konto`](#diarium-konto) | Accounts: create, password, e-mail verification, activate, deactivate |
| [`uvicorn diarium.api:app`](#the-web-server) | Runs the web server |

## diarium-init

```
diarium-init [--namn NAMN] [--ny-mcp-nyckel] [--ny-extern-nyckel] [--ta-bort-extern-nyckel] [--ny-kod NAMN] [--nollstall-ovning --bekrafta [--avsluta-ovning]]
```

Without options: creates the database with its tables, the first user, a system administrator (role `SYSADMIN`), and the key
for the MCP server. Prints their login code (`SYSADMIN token`) and the MCP key (`MCP token`). They are shown only this once.
Runs only on a database without users; otherwise it changes nothing and exits with 1.

| Option | Effect |
|---|---|
| `--namn NAMN` | The first user's name (the system administrator). Default `Admin`. |
| `--ny-mcp-nyckel` | Only makes a new MCP key in an existing diarium, and prints it. The old key stops working at once. |
| `--ny-extern-nyckel` | Creates (or replaces) the key for an external AI agent, for example the school's own agent, and prints it. Without this key no external agent gets in. The key gives the same tools as the AI assistant's key, so it can read every document, also the secret ones. Its calls are logged with the actor `AI-extern`. The AI assistant's key is not changed. |
| `--ta-bort-extern-nyckel` | Removes the external agent's key. The agent cannot get in any more. |
| `--ny-kod NAMN` | Gives the active system administrator or registrar named `NAMN` a new random login code, and prints it. The old code stops working, and the person is logged out everywhere. For when no other registrar can do it under **Inställningar**. |
| `--nollstall-ovning` | Resets all practice data (only when `ovningslage=pa`, requires `--bekrafta`), preserving users, settings, school register, calendar, law wiki sources and adopted governing documents (`GALLER`). Pass `--avsluta-ovning` to also switch `ovningslage` back to `av` for 2027 launch. |

Every change is written to the audit log with the actor `diarium-init`.

Exit codes: `0` done, `1` nothing was changed (the diarium already exists, it does not exist, or no such registrar).

```bash
sudo diarium init --namn "Rita Registrator"
sudo diarium init --ny-mcp-nyckel
sudo diarium init --ny-extern-nyckel
sudo diarium init --ny-kod "Rita Registrator"
```

## diarium-verifiera

```
diarium-verifiera
```

Checks that no row in the audit log has been changed or deleted: each row holds the hash of the previous row. Opens
the database read-only. Prints JSON: `ok`, `antal_rader` (the number of rows) and `brott` (where the chain breaks).

Exit codes: `0` the chain is whole, `1` the chain is broken, `2` no database.

## diarium-sakerhetskopia

```
diarium-sakerhetskopia [MAL] [--blob] [--ladda-upp] [--rensa] [--dagar N]
diarium-sakerhetskopia --kontrollera KOPIA
diarium-sakerhetskopia --provlas KALLA | --provlas-senaste MAL
diarium-sakerhetskopia --aterlas KALLA --db DB --filer FILER [--skriv-over] [--journal FIL] [--godta-osignerad]
diarium-sakerhetskopia --schema
diarium-sakerhetskopia --publik-nyckel
```

Backup copies. The browser page **Säkerhetskopia** does the same things; the command is for scripts and for
restoring on a new server. See [Back up and restore](../how-to/backup-restore.md).

**Take a copy** (the default action): makes a new folder `diarium-<UTC time>` in `MAL` with the database and all
files, checks it and signs it (the file `SIGNATUR`, an Ed25519 signature made with the private key file
`kopia-signeringsnyckel` next to the database).
Without `MAL`, the folder chosen on the page is used.

| Option | Effect |
|---|---|
| `--blob` | Also packs the copy into one encrypted file, `diarium-<time>.tar.gz.gpg` |
| `--ladda-upp` | Also uploads that file with rclone (implies `--blob`) |
| `--rensa` | Also deletes copies older than `--dagar` days, here and in the cloud |
| `--dagar N` | Days to keep copies. Default: the page's setting, otherwise `DIARIUM_BACKUP_DAGAR`, otherwise 90 |

The key, the cloud target and the number of days come from the page's settings. The environment variables
`DIARIUM_BACKUP_MOTTAGARE`, `DIARIUM_BACKUP_FJARR` and `DIARIUM_BACKUP_DAGAR` are used only when the page has no value.

**Check and test:**

| Option | Effect |
|---|---|
| `--kontrollera KOPIA` | Checks a copy folder: every file is there with the right checksum |
| `--provlas KALLA` | Test-restores a copy folder, a `.tar.gz` or a `.gpg` file to a temporary place, and checks the signature, the database, the log chain and every file. Logged in the live diarium. |
| `--provlas-senaste MAL` | The same for the newest copy in `MAL` |
| `--publik-nyckel` | Prints this server's public signing key for the database in `DIARIUM_DB` (one line; makes the key pair if it is missing). It is not secret. Keep it in two places: a new server needs it in `betrodda-nycklar` to accept the old copies. |

**Restore:**

| Option | Effect |
|---|---|
| `--aterlas KALLA` | Restores a copy folder, a `.tar.gz` or a `.gpg` file. Checks it first and refuses a copy that is not whole, or not signed with the key pair next to `DB` or a key in `betrodda-nycklar` next to `DB`. Then replays the gallring journal. |
| `--db DB`, `--filer FILER` | Where to restore to. Required. |
| `--skriv-over` | Replace a database that exists. Without it, the command refuses. |
| `--journal FIL` | The gallring journal. Default: the one set in the restored copy's settings, next to the backup folder. |
| `--godta-osignerad` | Restore without checking the signature: for a copy taken before copies were signed (2026-12-11), or when the old server's public key is lost. Use it only for a copy you know the origin of. The output then says `"signatur": "inte kontrollerad"`. |

A `.gpg` file can only be restored where the secret key is. Decrypt it on that computer instead, and restore the `.tar.gz`.

**Schedule:** `--schema` does what is due according to the page's settings (copy, test restore) and the law wiki
check, then exits. Only needed when the web server runs with `DIARIUM_SCHEMA=0`.

Output: JSON. Exit codes: `0` ok, `1` the copy, check or restore failed, `2` missing arguments (for example no folder).

## diarium-konto

```
diarium-konto init
diarium-konto skapa EPOST [--namn NAMN]
diarium-konto avaktivera EPOST
diarium-konto ateraktivera EPOST
diarium-konto lista
diarium-konto avsluta-inloggning EPOST
```

The account commands for the first administrator and for every administrator account. Ordinary users do the same
things on the web. The command only runs if the operating system says you may: you must own the database file or be
root.

The password is six random Swedish words from `src/diarium/content/ordlista.txt`, joined with a hyphen, drawn one
word at a time with `secrets`. It is printed once and never stored in plain text; only the scrypt hash goes in the
database, and the password is never sent in an e-mail. Setting a new password ends every session for the account.
An account is not ready until both its e-post addresses are verified.

`skapa` makes a new account or resets the existing one on the same address – the role, the history and the data
stay. It sends the one-time link and never prints a password: the password is picked up with the link in a browser
and shown once there. Without `DIARIUM_SMTP_HOST` set, nothing is sent and the link is printed instead.
Verification of both e-mail addresses happens on the web, after the login.

Exit codes: `0` done, `1` not allowed, `2` no database or no such account.


## diarium-export

```
diarium-export MAL [--krypterad] [--db DB] [--filer FILER]
diarium-export --kontrollera MAPP
```

Exports everything in open formats to a new folder `export-<UTC time>` in `MAL`, and prints its path:

- `tabeller/<table>.json`: every table, one JSON file each (login sessions are left out),
- `csv/arenden.csv` and `csv/handlingar.csv`: lists for people (separated by `;`), protected against spreadsheet
  formulas,
- `filer/<xx>/<sha256>`: every file, unchanged,
- `export.json`: format, version and row counts,
- `README.md`: the folder structure and every table's columns,
- `MANIFEST.sha256`: the checksum of every file in the export.

`--krypterad` packs the folder and encrypts it with gpg to the key chosen on the page **Säkerhetskopia** (or
`DIARIUM_BACKUP_MOTTAGARE`, or a passphrase in `DIARIUM_BACKUP_LOSENFIL`), and prints the `.gpg` file's path.

`--kontrollera MAPP` checks an export against its `MANIFEST.sha256`.

An export is for moving Autodiarium or keeping an open copy. For an archive, use [`diarium-earkiv`](#diarium-earkiv).

Exit codes: `0` ok, `1` failed or the check found errors, `2` no target folder.

## diarium-import

```
diarium-import KALLA --db DB --filer FILER [--skriv-over] [--godta-osignerad]
```

Reads an export (a folder, a `.tar.gz` or a `.gpg` file) into a new database and file store. Checks the manifest and
the log's hash chain first, and the signature against the key pair and `betrodda-nycklar` next to `DB`, and rebuilds the search index.
Users log in with the same codes as before. Refuses to replace an existing database without `--skriv-over`.
`--godta-osignerad` skips the signature check, as for `diarium-sakerhetskopia --aterlas`.

Exit codes: `0` ok, `1` refused or failed.

## diarium-earkiv

```
diarium-earkiv MAL [--ar ÅR] [--utan-pdfa] [--db DB] [--filer FILER]
diarium-earkiv --kontrollera PAKET [--officiell]
```

Builds an E-ARK SIP in the Swedish National Archives' FGS formats in a new folder `autodiarium-<UTC time>` in `MAL`,
and prints its path. See [Deliver to an archive](../how-to/archive-delivery.md).

| Option | Effect |
|---|---|
| `--ar ÅR` | Only documents that came in or were drawn up that year, and their cases |
| `--utan-pdfa` | No PDF/A copies (Ghostscript is not needed) |
| `--kontrollera PAKET` | Checks a package: every file listed in `METS.xml`, with the right size and checksum |
| `--officiell` | With `--kontrollera`: also runs the E-ARK validator (commons-ip) and veraPDF, if they are installed |

Exit codes: `0` ok, `1` failed or the check found errors, `2` no target folder.

## diarium-mcp

```
diarium-mcp
```

Runs the MCP server, the AI assistant's only way into the diarium. Listens on `127.0.0.1` and the port in
`DIARIUM_MCP_PORT` (default `8765`), at the path `/mcp`. Every request needs `Authorization: Bearer <MCP key>`.
The tools are listed in [AI tools (MCP)](mcp-tools.md). Runs until stopped.

## diarium-agent

```
diarium-agent [--once]
```

Runs the AI assistant. Every `AGENT_INTERVAL` seconds (default 5) it asks the MCP server for work: OCR of scanned
pages, proposals for new documents, proposals of cases, and proposals of documents for requests. Needs
`DIARIUM_MCP_TOKEN`, the MCP server (`MCP_SERVER_URL`) and the language model (`LOCAL_LLM_URL`). See
[Turn on the AI assistant](../how-to/local-ai.md).

`--once` goes through the work once and exits. Exits with `1` if `DIARIUM_MCP_TOKEN` is not set.

## diarium-watch

```
diarium-watch
```

Every 30 seconds: registers new `.pdf` and `.eml` files in `DIARIUM_SCAN_DIR` (and moves them to `done/`), and unread
e-mail in the inbox at `IMAP_HOST` with `IMAP_USER` and `IMAP_PASS`. Files in `DIARIUM_EGNA_DIR` are registered the
same way with channel `EGEN` (the school's own documents). Runs until stopped. See
[Receive documents automatically](../how-to/intake.md).

## diarium-diariemapp

```
diarium-diariemapp synka|kontroll|testa|status
```

The diarium folder on the file server ([diarium-folder.md](../how-to/diarium-folder.md)). Normally the web server's
schedule runs it; the command is for troubleshooting.

- `synka`: one run of the writer (mode På only). Skips while another run holds the lock (`diariemapp_kor` younger than
  15 minutes).
- `kontroll`: the full nightly check (in mode Manuellt only reading).
- `testa`: log in, find the folder, write and delete a test file. Prints the steps that failed.
- `status`: the mode, the answer the guard gets (`ok`/`manuell`/`fel`/`av`), `minuter`, counts and the last error.

Exit code 0 when it worked, 1 on an error, 2 when the file server is not set up. Reading back hand-registered documents is
only in the browser (a person starts it).

## The web server

```bash
uvicorn diarium.api:app --host 127.0.0.1 --port 8000 [--proxy-headers --forwarded-allow-ips=127.0.0.1]
```

Autodiarium's web application is the ASGI app `diarium.api:app`. Run it with one process (no `--workers`). It also runs
the backup schedule and the law wiki check, unless `DIARIUM_SCHEMA=0`. Behind a reverse proxy, use
`--proxy-headers` and `--forwarded-allow-ips`. See [Deploy Autodiarium on a school server](../how-to/deploy-production.md).

## Development

```bash
uv sync                                         # with the development tools
uv run pytest -q                                # the test suite
uv run python tests/seed_demo.py /tmp/demo      # a demo diarium with invented data
uv run --with time-machine python demo/skapa.py /tmp/demo2   # a school with examples for every workflow (needs the language model)
uv run python tests/seed_demo.py /tmp/demo --tom   # a demo diarium with only the four demo users
```

The demo users log in with the codes `sysadmin-token`, `admin-token`, `beslutsfattare-token` and `revisor-token`, or with one click
when the web server runs with `DIARIUM_DEMO=1`. The demo's MCP key is `demo-mcp-token`.
