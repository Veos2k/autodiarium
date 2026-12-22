# Tutorial: Your first Autodiarium

In this tutorial you install Autodiarium on one computer, look around in the demo, and then create a real, empty
diarium. You log in as the registrar, add a colleague, and register and file your first document.

You do not need to know Python. You need to be comfortable typing commands in a Linux terminal.

**Time:** about 30 minutes.

**What you get:** a working Autodiarium on your own computer, which only you can reach. It is not yet ready for the
school's real documents. That needs a server, HTTPS and backups: see [Deploy Autodiarium on a school server](../how-to/deploy-production.md) when you are done here.

## Before you start

You need:

- A computer with Linux. Autodiarium is developed and tested on Ubuntu 26.04 LTS. Other recent Linux distributions work too.
- `git`. On Ubuntu: `sudo apt install git`.
- `uv`, the Python package manager. Install it with the official installer:

  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

  Close the terminal and open a new one, so that the `uv` command is found. You do not need to install Python
  yourself: uv downloads Python 3.13 or later when it is needed.
- Access to the Autodiarium repository on GitHub.

## Step 1: Get the code

```bash
git clone https://github.com/Veos2k/autodiarium.git
cd autodiarium
```

All commands in this tutorial are run from the `autodiarium` folder.

## Step 2: Install

```bash
uv sync --no-dev
```

uv creates a folder `.venv` with Python and all the libraries Autodiarium needs. It takes a minute the first time.

## Step 3: Look around in the demo

The demo is a diarium with invented documents, cases and requests. It is the quickest way to see what Autodiarium does.

1. Create the demo data in a folder outside the code:

   ```bash
   uv run python tests/seed_demo.py /tmp/diarium-demo
   ```

   The command prints four demo users: Sam Systemadmin (system administrator), Rita Registrator (registrar), Bo Beslutsfattare (decision-maker) and Rut Revisor (auditor).

2. Start Autodiarium with the demo data:

   ```bash
   DIARIUM_DB=/tmp/diarium-demo/d.db DIARIUM_STORE=/tmp/diarium-demo/obj DIARIUM_DEMO=1 \
     DIARIUM_DEMO_SYSADMIN=1 \
     uv run uvicorn diarium.api:app --host 127.0.0.1 --port 8000
   ```

   Leave the terminal open. Autodiarium runs as long as the command runs.

3. Open <http://127.0.0.1:8000> in a web browser. The login page has one button per demo user. Click **Rita Registrator**.

4. Try these things:
   - **Idag** shows what to do now and the documents that wait for review.
   - Under **Att granska**, open a document. The details come from the AI assistant. Compare them with the file.
   - **Sök** finds documents. Click the tab **Ärenden** to see the cases.
   - **Begäran** lists requests for official documents. Open one and look at the card **Nästa steg**: it always says what to do next.
   - Click **Logga ut** (the arrow at the top right) and log in as **Bo Beslutsfattare**. On **Idag**, click a request under **Pröva och besluta** to see how a decision is made.
   - Click the question mark to open the handbooks, and the book icon to open the law wiki.

5. Stop the demo: go back to the terminal and press `Ctrl+C`.

> **Never use `DIARIUM_DEMO=1` with real data.** In demo mode anyone who reaches the login page can log in without a code.

## Step 4: Create your own diarium

A real diarium starts empty, with one system administrator. Choose a folder for the data. In this tutorial it is `~/diarium-data`.

```bash
DIARIUM_DB=~/diarium-data/diarium.db uv run diarium-init --namn "Rita Registrator"
```

Use the real name of the person who will manage the system instead of Rita Registrator. That person becomes the
**system administrator** (`SYSADMIN`): they can do everything a registrar can, and they also manage users, roles and
backups. The command prints two codes:

```
SYSADMIN token: 9ab4…
MCP token: 2add…
```

- The **SYSADMIN token** is the system administrator's login code.
- The **MCP token** is the key for the AI assistant. You need it in [Turn on the AI assistant](../how-to/local-ai.md).

Save both in a password manager now. They are shown only once. If you run `diarium-init` again, nothing changes:
it only works on an empty database.

## Step 5: Start your diarium and log in

```bash
DIARIUM_DB=~/diarium-data/diarium.db DIARIUM_STORE=~/diarium-data/objekt \
  uv run uvicorn diarium.api:app --host 127.0.0.1 --port 8000
```

- `DIARIUM_DB` is the database.
- `DIARIUM_STORE` is the folder where the files of all documents are kept. Autodiarium creates it.

Open <http://127.0.0.1:8000>. Type the SYSADMIN token in **Inloggningskod** and click **Logga in**. You see **Idag**, empty.

## Step 6: Fill in the school's details

1. Click the settings icon at the top right (three sliders). This is **Inställningar**.
2. Open **Huvudman**. Fill in at least the operator's name, e-mail to the registrar, and the municipalities and school units.
   The fields save themselves; you see "Sparat kl. …" when they are saved.

These details appear in decisions, in replies to requests and in the information management plan.

## Step 7: Add a colleague

1. In **Inställningar**, open **Användare**.
2. Under **Lägg till användare**, fill in:
   - **Namn**: the colleague's name.
   - **Roll**: *Beslutsfattare* for the principal (rektor) who decides on requests.
   - **Inloggningskod**: at least 8 characters. Give the code to the colleague in person or by phone, not by e-mail.
3. Click **Lägg till användare**.

A decision-maker may refuse a request or mask information only after a signed delegation decision is registered
under **Vem får besluta**. You do not need that for this tutorial.

## Step 8: Register your first document

1. Click **Skapa** in the menu.
2. Drag a PDF file into the box **Dra filerna hit**, or click it and choose a file. The file appears in the list below the box. If you picked the wrong file, click the trash can next to it.
3. Under **Var kommer handlingarna ifrån?**, choose:
   - **Den kom in till skolan utifrån** for a letter or an e-mail that arrived. Then choose how it came in under **Hur kom de in?**.
   - **Skolan har skrivit den själv** for something the school wrote, for example a protocol.
4. Set the **Datum** if it is not today, and click **Registrera filerna**.

Autodiarium saves the file unchanged and shows it in the list under **2. Kontrollera det som kom in**. The AI assistant
is not running yet, so the document is marked *Inga AI-förslag*: you fill in the details yourself.

5. Click **Granska** on the document.
6. The page says *AI-stödet är inte igång just nu*. Fill in **Beskrivning** (short, and without names or other
   sensitive details) and check the other fields. Choose a **Process** if you know which one fits; it decides how long
   the document is kept.
7. Click **Spara och godkänn**. You come back to the list on Skapa, and the document is marked *Granskad och godkänd*.
8. Under **3. Vad ska hända nu?**, type a heading for a new case in **Eller starta ett nytt ärende**, for example
   "Ledningsgruppens protokoll 2027". Click **Lägg i ärendet**. (The button is grey until every document in the list
   is approved.)

You are now on the case page. It shows the case's details and its documents, and has a section **Lägg till i ärendet** for more files, file notes and existing documents.

## What you did

- Installed Autodiarium with uv.
- Tried the demo, and learned that demo mode must never hold real data.
- Created an empty diarium with `diarium-init` and saved the registrar's login code and the AI key.
- Filled in the school's details and added a decision-maker.
- Registered, reviewed and approved a document, and filed it in a new case.

## Next steps

- [Turn on the AI assistant](../how-to/local-ai.md), so that it proposes the details of new documents.
- [Deploy Autodiarium on a school server](../how-to/deploy-production.md), with HTTPS and automatic start.
- [Set up backups](../how-to/backup-restore.md) before the first real document is registered.
- Read [How Autodiarium is built](../explanation/architecture.md) to understand the parts.

<details>
<summary><strong>Notes for experienced administrators</strong></summary>

- The web application is a FastAPI app, `diarium.api:app`, served by uvicorn. It binds to `127.0.0.1` in this tutorial on purpose. In production it runs behind a TLS-terminating reverse proxy; see the deploy guide.
- `DIARIUM_DB` defaults to `data/diarium.db` and `DIARIUM_STORE` to `data/objects`, relative to the working directory. Use absolute paths in services.
- The database is SQLite in WAL mode. Do not copy the database file while Autodiarium runs; use `diarium-sakerhetskopia`.
- The file store is content-addressed (SHA-256). Files are stored once and never changed.
- `diarium-init` refuses to run on a database that already has users. Rotate the AI key with `diarium-init --ny-mcp-nyckel`.
- `uv sync --no-dev` installs only what production needs. Use `uv sync` (with the development tools) to run the tests: `uv run pytest -q`.
- All commands accept `--help`. See the [command reference](../reference/cli.md).

</details>
