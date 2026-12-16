# Troubleshooting

Find the symptom, then follow the steps. Most answers start with the logs:

```bash
journalctl -u diarium-web --since "1 hour ago"
journalctl -u diarium-mcp -u diarium-agent --since "1 hour ago"
journalctl -u diarium-watch --since "1 hour ago"
```

## Autodiarium does not answer

**The browser says that the site cannot be reached, or Caddy answers 502.**

1. Is the web server running? `systemctl status diarium-web`
2. If it stopped, read why: `journalctl -u diarium-web -n 50`. Common causes:
   - `address already in use`: another program uses port 8000. Find it with `sudo ss -ltnp | grep :8000`.
   - `unable to open database file` or `Permission denied`: the `diarium` user cannot write in `/var/lib/diarium`.
     Fix it with `sudo chown -R diarium:diarium /var/lib/diarium`.
3. Does it answer locally? `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/inlogg` gives `200`.
   If yes, the problem is in Caddy: `journalctl -u caddy -n 50`.

## Login

**The login page comes back after a correct code, without an error.**
The browser did not store the login cookie. With `DIARIUM_HTTPS=1` the cookie is only sent over HTTPS. Open
Autodiarium with `https://`, not `http://`.

**"För många felaktiga försök. Vänta … minuter"**
After 10 wrong codes in 15 minutes from one address, that address is locked for 15 minutes.

- If **everyone** is locked out at the same time, Autodiarium does not see the users' real addresses: all requests seem
  to come from the proxy. Check that uvicorn runs with `--proxy-headers --forwarded-allow-ips=<proxy address>` and
  that the proxy sends `X-Forwarded-For`. See [Other reverse proxies](deploy-production.md#other-reverse-proxies).
- To lift a lock at once, restart the web server: `sudo systemctl restart diarium-web`. The lock is kept in memory.

**A user forgot the login code.**
A registrar gives a new code: **Inställningar** → **Användare**. If the only registrar forgot the code:

```bash
sudo diarium init --ny-kod "Rita Registrator"
```

Use the registrar's name exactly as in Autodiarium. The command prints a new code. The old code stops working, and the
person is logged out everywhere. The change is logged.

**The web server log says `WARNING: Only 1 active ADMIN users (need 2)`.**
Add a second registrar (and a second decision-maker, for `BESLUTSFATTARE`), so that the work can continue when
someone is away. It is a warning only.

## The AI assistant

**A new document's page says *AI-stödet är inte igång just nu*.**
The MCP server has not heard from the agent in 90 seconds.

1. `systemctl status diarium-mcp diarium-agent`. Start what is stopped.
2. `journalctl -u diarium-agent -n 50`:
   - `401 Unauthorized`: `DIARIUM_MCP_TOKEN` in `/etc/diarium/diarium.env` is wrong. Make a new key with
     `sudo diarium init --ny-mcp-nyckel`, put it in the file, and restart the agent.
   - `DIARIUM_MCP_TOKEN saknas`: the setting is empty.
   - `Connection refused` for port 8765: the MCP server is not running.
   - `Connection refused` for port 8080, or timeouts: the language model server does not answer. See below.

**Fråga AI says *AI-handläggaren svarar inte just nu*.**
The web server cannot reach the language model. Check `curl -s http://127.0.0.1:8080/health` (use the address in
`LOCAL_LLM_URL`), and that `LOCAL_LLM_URL` is in `/etc/diarium/diarium.env`. Restart the web server after you change it.

**Proposals take a long time.**
The model does one thing at a time. The chat, the agent and the plan review wait for each other. A document usually
takes under a minute. For faster, slightly less precise proposals, set `DIARIUM_AI_TANK=0` and restart the agent.

**Scanned pages are not searchable.**
OCR needs a model with a vision projector (`--mmproj`). See [Turn on the AI assistant](local-ai.md).

## Intake

**A file in the scanner folder is not registered.**

- Only `.pdf` and `.eml` files are taken.
- A file must be unchanged for 10 seconds. The folder is checked every 30 seconds.
- Is `diarium-watch` running, and is `DIARIUM_SCAN_DIR` set? `systemctl status diarium-watch`
- Can the `diarium` user move the file? It is moved to `done/` after registration. Look for `Error ingesting` in
  `journalctl -u diarium-watch`.

**An e-mail is not registered.**

- Only **unread** messages in the inbox are taken. Has someone opened it in a mail program? Mark it as unread.
- `journalctl -u diarium-watch` shows `IMAP error:` with the reason, for example a wrong password.

## Uploads

**"Filen är för stor"**
One file can be at most 50 MB. Change the limit with `DIARIUM_MAX_FIL` (in bytes), and restart the web server.

**Uploading many files fails with `413 Request Entity Too Large`.**
The reverse proxy limits the size of a request. In nginx, set `client_max_body_size`. Caddy has no limit by default.

## Backups

The page **Säkerhetskopia** shows what is wrong under **Läget just nu**. The failed job under **Gör nu** shows
the error.

| Message | Cause and fix |
|---|---|
| *Den senaste säkerhetskopian är äldre än ett dygn.* | The schedule did not run. Is the web server running? If it runs with `DIARIUM_SCHEMA=0`, is `diarium-schema.timer` active? Click **Ta en kopia nu** and read the error. |
| *Servern kan inte skriva i …* | The `diarium` user cannot write in the backup folder. `sudo chown diarium:diarium <folder>`. A folder under `/home` does not work with the service files. |
| *Kopiorna ligger på samma disk som diariet.* | Choose a folder on another disk. |
| *Nyckeln finns inte på servern.* | Add the public key on the page first, then choose it. |
| *Ingen uppladdning är gjord.* / the cloud test fails | Run `sudo -u diarium -H rclone lsf <remote>:` and read the error. Often the login to the cloud service has expired: run `sudo -u diarium -H rclone config reconnect <remote>:`. |
| *Den senaste provläsningen misslyckades.* | Take a new copy and test it. If it fails again, the backup disk may be broken. |

## The diarium folder

The system administrator's Idag lists the problems; [Keep a copy of the diarium on the file server](diarium-folder.md#troubleshooting)
says what to do for each message. Quick checks on the server:

```bash
sudo diarium diariemapp status    # the mode, the guard's answer, counts, the last error
sudo diarium diariemapp testa     # login, folder, write and delete a test file
```

- *Diariemappen på filservern uppdateras inte: Inloggningen misslyckades.* Make a new app password for the writer
  account and save it under Inställningar → Diariemapp på filserver.
- *… N saker i diariemappen behöver ses över.* Open `/diariemapp`. Autodiarium never overwrites a file it did not write
  or that was changed by hand: move it away in the file server, and the next run writes its own file again.
- *Vakten på filservern hör inte av sig.* On the Nextcloud host: `systemctl status diariemapp-vakt.timer` and
  `journalctl -t diariemapp-vakt`. Check that the host reaches Autodiarium's `/diariemapp/vakt` on the LAN.

## The log

**`sudo diarium verifiera` says `"ok": false`.**
The audit log's hash chain is broken: a row in the log was changed or deleted outside Autodiarium. Autodiarium itself
cannot change or delete log rows.

1. Do not change anything. Take a copy of the database file and keep it as evidence.
2. `brott` in the answer lists the rows where the chain breaks.
3. Tell the person responsible for information security. Compare with a backup copy from before the break
   (`diarium-sakerhetskopia --provlas <copy>` checks the chain in a copy).

## Other

**`database is locked` in the log.**
Another process holds the database for a long time. Check that the database is on a local disk (not NFS or SMB),
and that no one opens it with other tools while Autodiarium runs.

**The public download link does not work from outside the school.**
- Check the link's host: it comes from `DIARIUM_PUBLIK_URL`.
- Check that the proxy lets `/hamta/` through from the internet (see step 7 of the deploy guide).
- A link works for 30 days and a set number of downloads. The request's page shows how many times it was used,
  and can make a new link.
