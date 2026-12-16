# Deploy Autodiarium on a school server

This guide sets up Autodiarium for real use on one Linux server: the web server behind HTTPS, the AI assistant, and
automatic start. At the end, staff log in from the school's network, and people outside the school can download
the documents that the school releases to them.

Do this after the tutorial [Your first Autodiarium](../tutorials/first-run.md), so that you know what the parts are.
If the school splits the work over several machines (a web proxy, a diarium server, a model server), read
[Install on several servers](deploy-servers.md) as well.

## What you need

- A server with Ubuntu Server 24.04 LTS or 26.04 LTS. Autodiarium is tested on 26.04.
  2 CPU cores, 4 GB RAM and 50 GB disk is enough for Autodiarium itself. The disk need grows with the documents.
- A **second disk** (or a network share on another machine) for backups. See [Back up and restore](backup-restore.md).
- A host name for Autodiarium in the school's DNS, for example `diarium.skolan.se`, that points to the server.
  The name must also resolve on the internet if people outside the school shall download released documents.
- A way for staff to reach the server: the school's network, or a VPN.
- For the AI assistant: a computer with a graphics card that runs the language model. It can be the same server.
  See [Turn on the AI assistant](local-ai.md).
- `sudo` rights on the server.

The commands below use these names. Change them if your school uses others.

| Name | Used for |
|---|---|
| `diarium.skolan.se` | The host name |
| `diarium` | The system user that runs Autodiarium |
| `/opt/diarium` | The code |
| `/var/lib/diarium` | The database and the files |
| `/etc/diarium/diarium.env` | The settings |

## Step 1: Install the system packages

```bash
sudo apt update
sudo apt install git curl ca-certificates gnupg rclone ghostscript caddy tesseract-ocr tesseract-ocr-swe
```

- `gnupg` and `rclone` are for encrypted backups outside the building.
- `ghostscript` makes the PDF/A copies in archive packages.
- `tesseract-ocr` and `tesseract-ocr-swe` read the text on scanned pages, on the server, without the AI.
  Without them a scanned page can still be masked by drawing a box.
- `caddy` is the web server in front of Autodiarium. It gets the HTTPS certificate by itself.
  You can use another reverse proxy; see [Other reverse proxies](#other-reverse-proxies).

Install uv for all users:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin sh
```

## Step 2: Create the user and the folders

```bash
sudo adduser --system --group --home /var/lib/diarium diarium
sudo mkdir -p /etc/diarium
sudo chmod 750 /var/lib/diarium
```

The `diarium` user cannot log in. It owns the data, and nothing else.

## Step 3: Get the code and install it

The repository is private. Give the server read access with a *deploy key*:

```bash
sudo install -d -m 700 /root/.ssh
sudo ssh-keygen -t ed25519 -N "" -C "diarium server" -f /root/.ssh/id_ed25519
sudo cat /root/.ssh/id_ed25519.pub
```

On GitHub, open the repository → **Settings** → **Deploy keys** → **Add deploy key**, paste the key, and leave
*Allow write access* off. Then clone (answer `yes` when ssh asks about GitHub's host key):

```bash
sudo git clone git@github.com:Veos2k/autodiarium.git /opt/diarium
cd /opt/diarium
sudo git checkout --detach "$(sudo git tag -l 'v*' --sort=-v:refname | head -n 1)"
sudo env UV_PYTHON_INSTALL_DIR=/opt/diarium-python uv sync --no-dev --frozen
```

- `git checkout` picks the newest released version (a tag). Install only released versions: see
  [Upgrade Autodiarium](upgrade.md).
- The code belongs to `root`. The `diarium` user can read it but not change it.
- `--frozen` installs exactly the library versions that Autodiarium is tested with (from `uv.lock`).
- uv uses the system's Python if it is 3.13 or later (Ubuntu 26.04 has 3.14). Otherwise it downloads Python into
  `/opt/diarium-python`, where the `diarium` user can read it.

Install the helper command `diarium`. It runs Autodiarium's commands as the `diarium` user with the right settings:

```bash
sudo install -m 755 /opt/diarium/deploy/diarium /usr/local/sbin/diarium
```

## Step 4: Write the settings

```bash
sudo install -o root -g diarium -m 640 /opt/diarium/deploy/diarium.env.example /etc/diarium/diarium.env
sudo nano /etc/diarium/diarium.env
```

Change `DIARIUM_PUBLIK_URL` to `https://diarium.skolan.se`. Leave the other lines for now. The file is readable
only by `root` and the `diarium` group, because it will hold passwords and the AI key.

All settings are described in [Configuration](../reference/configuration.md).

## Step 5: Create the diarium

```bash
sudo diarium init --namn "Rita Registrator"
```

Use the name of the person who will manage the system. They become the system administrator (`SYSADMIN`), who can
also do everything a registrar does. The command prints their login code (`SYSADMIN token`) and the key for the AI assistant (`MCP token`).

1. Save both in the school's password manager.
2. Open the settings again (`sudo nano /etc/diarium/diarium.env`) and paste the MCP token after `DIARIUM_MCP_TOKEN=`.

## Step 6: Start Autodiarium

```bash
sudo cp /opt/diarium/deploy/systemd/diarium-web.service /opt/diarium/deploy/systemd/diarium-mcp.service \
        /opt/diarium/deploy/systemd/diarium-agent.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now diarium-web diarium-mcp
```

Check that the web server answers:

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/inlogg
```

The answer is `200`. The web server listens only on `127.0.0.1`: nobody can reach it before the next step.

Start the AI assistant when the language model runs: see [Turn on the AI assistant](local-ai.md). Until then,
Autodiarium works without AI proposals, and a new document's page says *AI-stödet är inte igång just nu*.

## Step 7: Put HTTPS in front

Copy the example configuration for Caddy and change it:

```bash
sudo cp /opt/diarium/deploy/Caddyfile.example /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile
```

1. Change `diarium.example.se` to your host name.
2. Change the networks after `remote_ip` to the school's networks and the VPN's network.

```bash
sudo systemctl reload caddy
```

The configuration lets two groups in:

| Who | Reaches | Why |
|---|---|---|
| Anyone on the internet | `/hamta/…`, `/static/…`, `/tema.css`, `/hjalp`, `/hjalp/externa/…` | The personal download link for released documents, and the public help pages |
| The school's networks | Everything | Staff work in Autodiarium |

Everything else gets `404` from outside the school. The login page is not on the internet.

Caddy gets the certificate from Let's Encrypt. For that, `diarium.skolan.se` must point to the server in public DNS,
and ports 80 and 443 must be open from the internet to the server. Inside the school, let the same name point to
the server's internal address (*split DNS*), so that staff come from a school address.

Open the firewall, if it is on:

```bash
sudo ufw allow 80,443/tcp
```

Do not open port 8000 or 8765.

## Step 8: Log in and finish the setup

1. Open `https://diarium.skolan.se` from a computer in the school, and log in with the registrar's code.
2. Under **Inställningar** (the sliders icon):
   - **Huvudman**: the operator's name, organisation number, addresses, e-mail, municipalities and school units.
   - **Användare**: add the other staff. Add at least **two registrars and two decision-makers**, so that the work
     continues when someone is away. The web server writes a warning in its log while there are fewer.
   - **Vem får besluta?**: draft the delegation decision, have it signed, and register the scan.
   - **Informationshanteringsplan**: review and adopt the plan.
3. Set up backups before the first real document: [Back up and restore](backup-restore.md).

## Optional: the diarium folder on the file server

Autodiarium can keep a read-only copy of the diarium in a folder on the school's Nextcloud, with a guard there that
opens write access if Autodiarium stops. Set it up after the first users, with
[Keep a copy of the diarium on the file server](diarium-folder.md). The guard calls `/diariemapp/vakt` over the LAN:
**do not add that path to the `@publik` paths in the Caddyfile.** Keep the example's rule that only `@publik` reaches
the internet.

## Check that everything works

```bash
systemctl status diarium-web diarium-mcp --no-pager
sudo diarium verifiera                       # the log is unbroken: "ok": true
curl -s -o /dev/null -w '%{http_code}\n' https://diarium.skolan.se/hamta/test   # 410: the download page answers
```

From a network outside the school (for example a phone without Wi-Fi), `https://diarium.skolan.se/` gives
`Not found`, and the public help page `https://diarium.skolan.se/hjalp` opens.

## Other reverse proxies

Any reverse proxy works if it does these things:

- Terminates TLS, and sets `DIARIUM_HTTPS=1` in the settings (it is on in the example file).
- Sends the client's address in `X-Forwarded-For`, and overwrites any such header from the client.
  Autodiarium counts failed logins per address. Without the real address, all users share one count, and ten wrong
  codes lock out everyone for 15 minutes.
- Lets large uploads through. One file can be 50 MB (`DIARIUM_MAX_FIL`), and **Skapa** sends up to 50 files in
  one request. In nginx: `client_max_body_size 0;` or a large value.
- Waits long enough for answers. A question to **Fråga AI** can take several minutes. In nginx:
  `proxy_read_timeout 600s;`.
- Passes streamed answers on at once. The chat streams its answer (`text/event-stream`). The app sends
  `X-Accel-Buffering: no`, so nginx does not hold it back, and Caddy passes it on by itself.
- Exposes only the paths in the table in step 7 to the internet.

If the proxy runs on another machine, start uvicorn with `--forwarded-allow-ips=<the proxy's address>` and
`--host` set to an address that the proxy can reach. Let only the proxy reach that port.

<details>
<summary><strong>Notes for experienced administrators</strong></summary>

**Processes.** Autodiarium is four programs. Each is a systemd service in `deploy/systemd/`:

| Service | Program | Listens on | Needs |
|---|---|---|---|
| `diarium-web` | `uvicorn diarium.api:app` | 127.0.0.1:8000 | The database and the files. Also runs the backup schedule. |
| `diarium-mcp` | `diarium-mcp` | 127.0.0.1:8765 (`DIARIUM_MCP_HOST`, `DIARIUM_MCP_PORT`) | The database and the files. Bearer key: `DIARIUM_MCP_TOKEN`. |
| `diarium-agent` | `diarium-agent` | – | The MCP server and the language model. No access to the database. |
| `diarium-watch` | `diarium-watch` | – | The database and the files. Optional; see [Receive documents automatically](intake.md). |

**One web process.** Run uvicorn with one worker. The login lockout is kept in memory in the process, and the
backup jobs run as threads in it. Several workers would each have their own lockout count.

**Hardening in the units.** `NoNewPrivileges`, `PrivateTmp`, `ProtectSystem=full` and `ProtectHome=yes`.
`ProtectHome` means that backups cannot go to a folder under `/home`. `ProtectSystem=full` makes `/usr`, `/boot`
and `/etc` read-only; `/var/lib/diarium` and backup mounts such as `/mnt` or `/srv` stay writable.
`UMask=0027` makes the files readable only by the `diarium` group.

**Where Autodiarium writes.** Only in `DIARIUM_DB` (with its `-wal` and `-shm` files next to it), `DIARIUM_STORE`, the
backup and export folders set on the backup page, and the gallring journal. The code folder can be read-only.
Autodiarium is tested with `/opt/diarium` read-only.

**SQLite.** The database runs in WAL mode, which allows reading while one process writes. The web server,
the MCP server and `diarium-watch` open the same file. Keep it on a local disk, not on NFS or SMB.

**The helper `diarium`.** `deploy/diarium` runs `/opt/diarium/.venv/bin/diarium-<command>` as the `diarium` user,
after it reads `/etc/diarium/diarium.env` with `sh` (`set -a; . file`). Write the settings as plain `NAME=value`
lines; systemd and `sh` then read them the same way. Quote values that contain spaces with double quotes.

**Logs.** `journalctl -u diarium-web -u diarium-mcp -u diarium-agent`. The audit log of what people and the AI did
is in the database, not in the journal. A user with the role revisor sees it on their start page and can download it as CSV. `sudo diarium verifiera` checks its hash chain.

**Health check for monitoring.** Point the monitoring at `GET /halsa`. It needs no login and answers JSON with
`ok` or `fel` for each part: the service, the database, the jobs (the latest job and the backup schedule) and the
local AI model. It shows no details. It returns `503` when the database does not answer, otherwise `200`; alert on
`"status": "fel"` as well. See [Web routes](../reference/http-api.md). `GET /inlogg` returns `200` when the web
server runs and can read its templates. The AI assistant is alive when the MCP server has heard from it in the last 90 seconds (the setting `ai_puls`,
see [Turn on the AI assistant](local-ai.md)). Otherwise a new document's page says *AI-stödet är inte igång just nu*.

**Without internet access.** If `/hamta/` shall not be public, leave out the `@publik` block. Released documents
are then sent another way: the registrar downloads the package from the request and sends it, or prints it.

</details>
