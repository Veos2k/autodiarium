# Recovery guide for the development machine

How to put the project, the demo databases and the servers back if something breaks on this machine.
For the school's production backup, see the handbook (`src/diarium/content/handbok/admin.md`, section "Säkerhetskopia, export och arkivleverans").

History: this guide was first written on 2026-09-27 for a planned security test. The test was cancelled.
The one-off backup folder `/home/villjam/backup/autodiarium/` and the git tag `fore-pentest` were deleted on the user's request.

## 1. The code is broken or files are missing

Nothing is lost while the git history is intact. Check first:

```bash
cd /home/villjam/projects/autodiarium
git status --short          # what changed
git diff                    # the changes themselves
git checkout -- <file>      # throw away the changes in one file
git reset --hard HEAD          # throw away ALL uncommitted changes
```

`git reset --hard` removes changes that were never committed. Look at `git status` first.

## 2. The whole project folder is gone or unusable

There is no separate copy of the repository on this machine any more. Make one before risky work:

```bash
cd /home/villjam/projects/autodiarium
git bundle create /tmp/autodiarium-$(date +%Y%m%dT%H%M).bundle --all
```

To get back from such a bundle:

```bash
cd /home/villjam/projects
mv autodiarium autodiarium-broken            # keep the old one until you are sure
git clone /tmp/autodiarium-<time>.bundle autodiarium
cd autodiarium
uv sync                                      # build the environment again
timeout 900 uv run pytest -q -p no:randomly  # all tests must pass
```

## 3. A demo database is broken

```bash
cd /home/villjam/projects/autodiarium
uv run diarium-sakerhetskopia --aterlas <kopia eller blob> \
    --db /tmp/diarium-demo/d.db --filer /tmp/diarium-demo/obj --skriv-over
```

Or make a completely new demo, which is often simpler:

```bash
systemctl --user stop autodiarium-demo-web autodiarium-demo-agent autodiarium-demo-mcp autodiarium-demo-watch
rm -rf /tmp/diarium-demo ~/.diarium-demo-backup && uv run python tests/seed_demo.py /tmp/diarium-demo
systemctl --user start autodiarium-demo-web autodiarium-demo-agent autodiarium-demo-mcp autodiarium-demo-watch
```

The demo's backups go to `~/.diarium-demo-backup` (`DIARIUM_BACKUP_MAPP` in `~/.config/autodiarium/demo-web.env`, so
the setting survives a new demo database). The folder is on another disk than `/tmp`. Empty it when you make a new
demo: the new database gets a new signing key pair (`kopia-signeringsnyckel`), and the old copies no longer pass the
check. If you forget, the list on the page Säkerhetskopia shows them as "Annan nyckel", and Idag warns the system
administrator.

## 4. Start the servers again

Check what is running: `ss -ltnp | grep 80`

The public demo (:8099, https://alien.1-up.se) runs from its own checkout, `~/projects/autodiarium-demo`, as four
systemd user services (since 2026-10; the database is `/tmp/diarium-demo/d.db`, the settings are in
`~/.config/autodiarium/demo-*.env`). Do not start a second :8099 server by hand: it fails with "address in use".

```bash
systemctl --user restart autodiarium-demo-web autodiarium-demo-agent autodiarium-demo-mcp autodiarium-demo-watch
systemctl --user is-active autodiarium-demo-web autodiarium-demo-agent autodiarium-demo-mcp autodiarium-demo-watch
curl -s https://alien.1-up.se/halsa        # {"status": "ok", ...}
tail -50 /tmp/diarium-web.log              # the web server's log
```

The logs are `/tmp/diarium-web.log`, `-agent.log`, `-mcp.log` and `-watch.log`. Every line starts with the time
(`loggtid.py`; the web server through `--log-config deploy/uvicorn-logg.json` in its unit). The timer
`autodiarium-demo-loggrotation.timer` rotates them every hour when a file is larger than 50 MB, and once a day:
seven old copies are kept, compressed (`deploy/logrotate-demo.conf`). `/tmp` is in memory, so the logs must not grow
without limit.

A new version goes to the demo like this, from `~/projects/autodiarium-demo`:
`git fetch -q && git checkout -q --detach origin/master`, then restart the four services as above.

To kill a server that hangs on a port:

```bash
kill $(ss -ltnp | grep ':8099' | grep -o 'pid=[0-9]*' | cut -d= -f2)
```

## 5. The language model server

Do **not** touch `:8090` (Ling-3.0-tiny, another project). The diarium uses `:8080` (Qwen3.8-27B).
Only restart it if it has crashed:

```bash
CUDA_HOME=/usr/local/cuda LD_LIBRARY_PATH=/usr/local/cuda/lib64 \
  bash /home/villjam/start_llama.sh > /tmp/llama8080.log 2>&1 &
curl -s -m 5 http://127.0.0.1:8080/health
```

The machine has 24 GB of video memory and can hold only this one model. Never start a second one.

## 6. Check that everything is well again

```bash
cd /home/villjam/projects/autodiarium
timeout 900 uv run pytest -q -p no:randomly     # all tests pass
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8099/inlogg   # 200
DIARIUM_DB=/tmp/diarium-demo/d.db uv run diarium-verifiera   # the log hash chain is unbroken
```
