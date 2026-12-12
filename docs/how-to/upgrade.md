# Upgrade Autodiarium

This guide installs a new version of Autodiarium on a server that was set up with
[Deploy Autodiarium on a school server](deploy-production.md). An upgrade takes a few minutes. Autodiarium is unavailable
while the services restart, for a few seconds.

Upgrade outside working hours, and not while a backup job runs (by default at 02:00 and on Sundays at 03:30).

**Install released versions only.** A release is a git tag such as `v2026.11.13` (a second release on the same day
is `v2026.11.13.2`). A version is tagged only after the whole test suite passes and the change has been checked on
the demo. The branch `master` can hold changes that are not released yet: do not install from it.

## The quick way

```bash
sudo install -m 755 /opt/diarium/deploy/diarium-uppdatera /usr/local/sbin/diarium-uppdatera   # once
sudo diarium-uppdatera --lista        # the versions, newest first
sudo diarium-uppdatera                # update to the newest version
sudo diarium-uppdatera v2026.11.13    # or to a given version (also an older one: that is how you go back)
```

The command does steps 2, 3, 5 and 6 below: a backup (it stops if the backup fails), the new version, the libraries,
a restart of the services that are enabled, and a check of `/halsa`. It prints the version you had, so that you can
go back. When files in `deploy/` changed, it lists them: then do step 4 by hand. Read what changed (step 1) first.

If the web server does not listen on `127.0.0.1:8000`, set `DIARIUM_HALSA_URL` for the check, for example
`sudo DIARIUM_HALSA_URL=http://10.0.0.5:8000/halsa diarium-uppdatera`.

The steps below do the same by hand.

## Step 1: Read what changed

```bash
cd /opt/diarium
sudo git describe --tags --always
sudo git fetch --tags
sudo git tag -l 'v*' --sort=-v:refname | head -n 5
sudo git log --oneline HEAD..<new version>
sudo git diff --stat HEAD <new version> -- deploy/
```

Run `git` with `sudo`: the code belongs to root, and git refuses to work in another user's folder.

- `git describe` prints the version you have now. **Write it down.** You need it if you go back.
- `git log` lists the new changes. The commit messages are in Swedish.
- `git diff` shows changes to the files in `deploy/`: the systemd units, the example settings and the Caddy
  example. If something changed there, you do step 4.

## Step 2: Take a backup

As system administrator: **Säkerhetskopia** → **Gör nu** → **Ta en kopia nu**, and wait until it is done. Or on the server:

```bash
sudo diarium sakerhetskopia
```

The copy goes to the backup folder chosen on the page. The answer shows `"ok": true`.

## Step 3: Install the new version

```bash
cd /opt/diarium
sudo git checkout --detach <new version>
sudo env UV_PYTHON_INSTALL_DIR=/opt/diarium-python uv sync --no-dev --frozen
```

`git checkout` stops if the code folder has local changes. Do not edit files in `/opt/diarium`; put settings in
`/etc/diarium/diarium.env`, and changes to the services in drop-in files (`sudo systemctl edit diarium-web`).

## Step 4: Update changed service files (only if `deploy/` changed)

Compare and copy the changed units:

```bash
diff /opt/diarium/deploy/systemd/diarium-web.service /etc/systemd/system/diarium-web.service
sudo cp /opt/diarium/deploy/systemd/diarium-web.service /etc/systemd/system/
sudo systemctl daemon-reload
```

Do the same for the other units you use. Compare `deploy/diarium.env.example` with your
`/etc/diarium/diarium.env` for new settings, and `deploy/Caddyfile.example` with `/etc/caddy/Caddyfile`.

## Step 5: Restart

```bash
sudo systemctl restart diarium-web diarium-mcp diarium-agent
sudo systemctl restart diarium-watch        # if you use it
```

The database is updated by itself when the services start: new tables and columns are added. Nothing is removed.

## Step 6: Check

```bash
systemctl status diarium-web diarium-mcp diarium-agent --no-pager
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/inlogg     # 200
sudo diarium verifiera                                                      # "ok": true
```

Log in and open **Idag**. If a page looks wrong, reload it without the cache (Ctrl+Shift+R).

## If something goes wrong

Go back to the version you had:

```bash
cd /opt/diarium
sudo git checkout <the version you wrote down in step 1>
sudo env UV_PYTHON_INSTALL_DIR=/opt/diarium-python uv sync --no-dev --frozen
sudo systemctl restart diarium-web diarium-mcp diarium-agent
```

The older version usually works with the updated database, because upgrades only add tables and columns. If it
does not, restore the copy from step 2 as described in [Back up and restore](backup-restore.md). Work done after the
copy must then be registered again.

To go back to the newest version later: `sudo diarium-uppdatera`, or check out the newest tag and continue from
step 3.

<details>
<summary><strong>Notes for experienced administrators</strong></summary>

- **Database changes** are done in `diarium.db.connect()` and `init_db()`: `CREATE TABLE IF NOT EXISTS` and
  `ALTER TABLE … ADD COLUMN` when a column is missing. There is no version number and no down-migration. Each process runs `init_db()` once
  per database file (and again if the file is replaced or the schema changes), so restart the services after an
  upgrade.
- **Browser cache:** the style sheet and scripts are loaded with a version parameter (`app.css?v=N`) and cached for a year
  (`immutable`); a new version gets a new parameter. Pages are sent with `Cache-Control: no-store`. A normal reload is usually enough.
- **The Python version** comes from uv. If a new version of Autodiarium needs a newer Python, `uv sync` downloads it
  to `UV_PYTHON_INSTALL_DIR`.
- **Test first:** you can run the new version against a copy before you upgrade. Restore a copy to a temporary
  folder with `diarium-sakerhetskopia --aterlas <copy> --db /tmp/test/diarium.db --filer /tmp/test/objekt` (first put the
  live server's public key in `/tmp/test/betrodda-nycklar/`, so the copy's signature can be checked:
  `mkdir /tmp/test/betrodda-nycklar && diarium-sakerhetskopia --publik-nyckel > /tmp/test/betrodda-nycklar/live`, with
  `DIARIUM_DB` set to the live database), and
  start a second web server on another port with `DIARIUM_DB` and `DIARIUM_STORE` pointing there and
  `DIARIUM_SCHEMA=0`, so that it does not take backups. Delete the test folder afterwards: it holds real data.
- **Tests:** a developer runs `uv sync && uv run pytest -q` before each release. The test suite needs the
  development tools, which are not on the server.

</details>
