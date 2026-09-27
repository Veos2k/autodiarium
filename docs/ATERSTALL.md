# Recovery guide (how to put everything back)

Written 2026-09-27 before the security test. Everything below has been tested once, on this machine.

## What is backed up, and where

All copies are in `/home/villjam/backup/autodiarium/`:

| File or folder | What it is | How it was made |
|---|---|---|
| `repo-<time>.bundle` | the whole git history, all branches, HEAD `a45aff2` | `git bundle create ... --all` |
| `arbetskopia-<time>.tar.gz` | the working copy, 395 files, without `.venv` and `.git` | `tar -czf` |
| `demo/diarium-<time>/` | the `:8099` demo database and its 23 files | `diarium-sakerhetskopia` |
| `demo2/diarium-<time>/` | the `:8098` walkthrough database, 21 files | `diarium-sakerhetskopia` |
| `pentest/diarium-<time>/` | the `:8095` attack target, 18 files | `diarium-sakerhetskopia` |

The git tag `fore-pentest` points at the same commit as the bundle.

## 1. The code is broken or files are missing

Nothing is lost while the git history is intact. Check first:

```bash
cd /home/villjam/projects/autodiarium
git status --short          # what changed
git diff                    # the changes themselves
git checkout -- <file>      # throw away the changes in one file
git reset --hard fore-pentest   # throw away ALL changes back to the safe commit
```

`git reset --hard` removes changes that were never committed. Look at `git status` first.

## 2. The whole project folder is gone or unusable

```bash
cd /home/villjam/projects
mv autodiarium autodiarium-broken            # keep the old one until you are sure
git clone /home/villjam/backup/autodiarium/repo-2026-09-27T075421.bundle autodiarium
cd autodiarium
uv sync                                      # build the environment again
timeout 900 uv run pytest -q -p no:randomly  # must say 592 passed
```

If git itself will not work, unpack the tar instead:

```bash
mkdir -p /home/villjam/projects/autodiarium && cd $_
tar -xzf /home/villjam/backup/autodiarium/arbetskopia-2026-09-27T075421.tar.gz
uv sync
```

## 3. A demo database is broken

```bash
cd /home/villjam/projects/autodiarium
uv run diarium-sakerhetskopia --aterlas /home/villjam/backup/autodiarium/demo/diarium-<time> \
    --db /tmp/demo/d.db --filer /tmp/demo/obj --skriv-over
```

Or make a completely new demo, which is often simpler:

```bash
rm -rf /tmp/demo && uv run python tests/seed_demo.py /tmp/demo
```

## 4. Start the servers again

Check what is running: `ss -ltnp | grep 80`

```bash
cd /home/villjam/projects/autodiarium

# :8099 the demo for the user
DIARIUM_DB=/tmp/demo/d.db DIARIUM_STORE=/tmp/demo/obj DIARIUM_DEMO=1 \
  uv run uvicorn diarium.api:app --host 127.0.0.1 --port 8099 > /tmp/demo_api.log 2>&1 &

# :8098 the walkthrough
DIARIUM_DB=/tmp/demo2/d.db DIARIUM_STORE=/tmp/demo2/obj DIARIUM_DEMO=1 LOCAL_LLM_URL=http://127.0.0.1:8080 \
  uv run uvicorn diarium.api:app --host 127.0.0.1 --port 8098 > /tmp/demo2_api.log 2>&1 &

# :8095 the attack target for the security test
DIARIUM_DB=/tmp/pentest/d.db DIARIUM_STORE=/tmp/pentest/obj \
  uv run uvicorn diarium.api:app --host 127.0.0.1 --port 8095 > /tmp/pentest_api.log 2>&1 &

# the AI parts for :8098
DIARIUM_DB=/tmp/demo2/d.db DIARIUM_STORE=/tmp/demo2/obj DIARIUM_MCP_PORT=8764 uv run diarium-mcp &
DIARIUM_MCP_TOKEN=demo-mcp-token MCP_SERVER_URL=http://127.0.0.1:8764/mcp \
  LOCAL_LLM_URL=http://127.0.0.1:8080 AGENT_INTERVAL=10 uv run diarium-agent &
```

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
git log --oneline -1                            # should be a45aff2 or later
timeout 900 uv run pytest -q -p no:randomly     # 592 passed
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8099/inlogg   # 200
uv run diarium-verifiera                        # the log hash chain is unbroken
```

## Rules for the security test

The test runs only against `:8095` with the throwaway database in `/tmp/pentest`. The junior that
attacks the system must not touch the project folder, the other ports, the language model servers,
or git. If `:8095` or `/tmp/pentest` is destroyed, that is fine: point 3 above rebuilds it in seconds.
