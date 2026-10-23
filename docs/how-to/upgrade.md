# Upgrade Autodiarium

This guide installs a new version of Autodiarium on a server that was set up with
[Deploy Autodiarium on a school server](deploy-production.md). An upgrade takes a few minutes. Autodiarium is unavailable
while the services restart, for a few seconds.

Upgrade outside working hours, and not while a backup job runs (by default at 02:00 and on Sundays at 03:30).

## Step 1: Read what changed

```bash
cd /opt/diarium
sudo git rev-parse --short HEAD
sudo git fetch
sudo git log --oneline HEAD..origin/master
sudo git diff --stat HEAD origin/master -- deploy/
```

Run `git` with `sudo`: the code belongs to root, and git refuses to work in another user's folder.

- `git rev-parse` prints the version you have now. **Write it down.** You need it if you go back.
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
sudo git pull --ff-only
sudo env UV_PYTHON_INSTALL_DIR=/opt/diarium-python uv sync --no-dev --frozen
```

`--ff-only` stops if the code folder has local changes. Do not edit files in `/opt/diarium`; put settings in
`/etc/diarium/diarium.env`.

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

To go back to the newest version later: `sudo git checkout master` and continue from step 3.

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
  folder with `diarium-sakerhetskopia --aterlas <copy> --db /tmp/test/diarium.db --filer /tmp/test/objekt`, and
  start a second web server on another port with `DIARIUM_DB` and `DIARIUM_STORE` pointing there and
  `DIARIUM_SCHEMA=0`, so that it does not take backups. Delete the test folder afterwards: it holds real data.
- **Tests:** a developer runs `uv sync && uv run pytest -q` before each release. The test suite needs the
  development tools, which are not on the server.

</details>
