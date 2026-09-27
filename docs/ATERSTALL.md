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
DIARIUM_DB=/tmp/demo/d.db DIARIUM_STORE=/tmp/demo/obj DIARIUM_DEMO=1 LOCAL_LLM_URL=http://127.0.0.1:8080 \
  uv run uvicorn diarium.api:app --host 127.0.0.1 --port 8099 > /tmp/demo_api.log 2>&1 &

# the AI parts for :8099 (without them, new documents get no suggestions and the page says "AI-stödet är inte igång")
DIARIUM_DB=/tmp/demo/d.db DIARIUM_STORE=/tmp/demo/obj uv run diarium-mcp > /tmp/demo_mcp.log 2>&1 &
DIARIUM_DB=/tmp/demo/d.db DIARIUM_STORE=/tmp/demo/obj DIARIUM_MCP_TOKEN=demo-mcp-token \
  LOCAL_LLM_URL=http://127.0.0.1:8080 uv run diarium-agent > /tmp/demo_agent.log 2>&1 &

# :8098 the walkthrough
DIARIUM_DB=/tmp/demo2/d.db DIARIUM_STORE=/tmp/demo2/obj DIARIUM_DEMO=1 LOCAL_LLM_URL=http://127.0.0.1:8080 \
  uv run uvicorn diarium.api:app --host 127.0.0.1 --port 8098 > /tmp/demo2_api.log 2>&1 &

# the AI parts for :8098
DIARIUM_DB=/tmp/demo2/d.db DIARIUM_STORE=/tmp/demo2/obj DIARIUM_MCP_PORT=8764 uv run diarium-mcp &
DIARIUM_MCP_TOKEN=demo-mcp-token MCP_SERVER_URL=http://127.0.0.1:8764/mcp \
  LOCAL_LLM_URL=http://127.0.0.1:8080 uv run diarium-agent &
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
timeout 900 uv run pytest -q -p no:randomly     # all tests pass
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8099/inlogg   # 200
uv run diarium-verifiera                        # the log hash chain is unbroken
```
