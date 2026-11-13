# Turn on the AI assistant

This guide connects Autodiarium to a language model that runs on the school's own hardware. After it, new documents
get proposed details within a minute, scanned pages become searchable, cases and requests get proposals, and
staff can use **Fråga AI**.

Autodiarium works without the AI assistant. Then people fill in all details themselves, and the document page says
*AI-stödet är inte igång just nu*.

## How the parts fit together

```
 web server  ──────────────┐
 (chat, plan review,       │
  law wiki drafts)         ▼
                     language model server   ◄──  diarium-agent  ──►  diarium-mcp  ──►  database
                     (LOCAL_LLM_URL)              (proposals, OCR)    (MCP key)
```

- The **language model server** answers questions. It knows nothing about Autodiarium and stores nothing.
- **diarium-agent** asks the MCP server for new work, asks the model, and sends the proposals back through the
  MCP server. It cannot reach the database in any other way. See [People decide, the AI proposes](../explanation/human-in-the-loop.md).
- The **web server** also asks the model directly, for the chat, the review of the information management plan,
  and drafts of law wiki updates.

## What the language model server must do

Autodiarium talks to any server with an OpenAI-compatible API at `LOCAL_LLM_URL`. The server must support:

| Feature | Used for |
|---|---|
| `POST /v1/chat/completions` | Everything |
| `response_format` with `json_schema` (constrained output) | Proposals: the model can only answer with allowed values, for example an existing legal provision or tag |
| Tool calls (`tools`) | The chat |
| Images in messages (`image_url`) | Reading scanned pages and images (OCR) |
| `chat_template_kwargs: {"enable_thinking": true}` | Letting the model reason before it answers. Ignored by servers without it. |

Autodiarium sends the model name `local` (`LOCAL_LLM_MODEL`), and an API key only when `LOCAL_LLM_KEY` is set. A model server that
other agents share is described in [Install on several servers](deploy-servers.md#step-3-the-shared-model-server).

**Tested setup:** [llama.cpp](https://github.com/ggml-org/llama.cpp) `llama-server` with Qwen3.8 27B (a 3-bit GGUF
quantisation) and its vision projector (`mmproj`), on one graphics card with 24 GB memory, context 262 144 tokens,
one request at a time. Other models are not tested. The model must be good at Swedish and at following JSON schemas.

## Step 1: Run the language model server

On the computer with the graphics card, build llama.cpp as its documentation describes, download the model and its
`mmproj` file, and start the server:

```bash
llama-server -m /models/model.gguf --mmproj /models/mmproj.gguf \
  -ngl 99 -fa on -c 262144 --parallel 1 --jinja \
  --host 127.0.0.1 --port 8080
```

- `--jinja` is needed for tool calls and for `enable_thinking`.
- `--mmproj` is needed for OCR. Without it, scanned pages are not read, and the agent tries again every round.
- `--parallel 1` is enough. Autodiarium's agent works on one document at a time, and the model is shared by everyone.

Check that it answers:

```bash
curl -s http://127.0.0.1:8080/health
```

The answer is `{"status":"ok"}`.

**If the model runs on another computer,** use `--host` with that computer's address on the school's network, and
let the firewall accept port 8080 only from the Autodiarium server. The model server has no login, and the text of
the documents travels to it unencrypted. Never put it on the internet.

## Step 2: Tell Autodiarium where the model is

In `/etc/diarium/diarium.env`:

```bash
LOCAL_LLM_URL=http://127.0.0.1:8080
DIARIUM_MCP_TOKEN=<the MCP token from diarium init>
```

Use the other computer's address instead of `127.0.0.1` if the model runs there.

Restart the web server so that it reads the setting:

```bash
sudo systemctl restart diarium-web
```

## Step 3: Start the AI assistant

```bash
sudo systemctl enable --now diarium-mcp diarium-agent
```

## Step 4: Check that it works

1. Register a PDF under **Skapa**. In the list, the document says *AI-stödet läser …* instead of *Inga AI-förslag*.
   Within a minute or two it says *Förslag klara*, and the document has a proposed description, process and tags.
2. Click **Fråga AI** at the bottom right and ask *Vad är en allmän handling?*. An answer with sources comes back.

To follow the agent's work:

```bash
journalctl -u diarium-agent -f
```

## Settings

| Setting | Default | Effect |
|---|---|---|
| `LOCAL_LLM_URL` | `http://127.0.0.1:8080` | Where the model server is. Read by the web server and the agent. |
| `LOCAL_LLM_KEY` | – | An API key for the model server (`Authorization: Bearer`), when it asks for one |
| `LOCAL_LLM_MODEL` | `local` | The model name that Autodiarium sends |
| `DIARIUM_MCP_TOKEN` | – | The agent's key to the MCP server. Required. |
| `MCP_SERVER_URL` | `http://127.0.0.1:8765/mcp` | Where the agent finds the MCP server |
| `DIARIUM_MCP_PORT` | `8765` | The port the MCP server listens on (on 127.0.0.1, unless `DIARIUM_MCP_HOST` says otherwise) |
| `AGENT_INTERVAL` | `5` | Seconds between the agent's questions for new work. Asking is cheap; the model is used only when there is work. |
| `DIARIUM_AI_TANK` | `1` | `0` turns off the model's reasoning for proposals. Faster (seconds instead of about 30 per document), but the model picks the right legal provision less often. |
| `DIARIUM_AI_NIVA` | (empty) | Thinking level: `none`, `low`, `medium` or `high`. In the test bench (120 mails, 2026-10-16) `low` was as precise as `high` at less than half the time. |
| `DIARIUM_CHATT_TANKE` | `medium` | How much the chat reasons: `low`, `medium`, `xhigh`, or `av` (off) |

## Change the MCP key

Change the key if it may have leaked, or when someone who knew it leaves:

```bash
sudo diarium init --ny-mcp-nyckel
```

Put the new key in `DIARIUM_MCP_TOKEN` and restart the agent: `sudo systemctl restart diarium-agent`.
The old key stops working at once.

<details>
<summary><strong>Notes for experienced administrators</strong></summary>

**What the agent does each round** (every `AGENT_INTERVAL` seconds): OCR of up to five files that wait for it;
proposals for new documents (a first pass that classifies, and a second pass that checks a proposed secrecy
marking's legal provision);
case proposals for reviewed documents; and proposals of documents and masking for requests that wait. Each pass
calls the model only when there is work.

**The heartbeat.** Each time the agent asks the MCP server for work, the server writes the time to the setting
`ai_puls`. The web server shows *AI-stödet är inte igång* when that time is older than 90 seconds. Empty
rounds are not written to the audit log.

**Timeouts.** Autodiarium waits up to 900 seconds for an answer from the model (300 for OCR of one page). A slow model
delays proposals but does not break anything.

**Load.** The model serves one request at a time. The agent, the chat and the plan review then wait for each
other. The chat is limited to 40 tool calls per question.

**Other servers.** vLLM and others work if they meet the table above. vLLM checks the model name: start it with
`--served-model-name local`, or set `LOCAL_LLM_MODEL` to its name.

**What the model sees.** The agent sends document text and page images to the model. Nothing is sent outside the
school as long as the model server is on the school's hardware. The chat sends the question and the results of the
tools it calls, with the rights of the person who asks. See [Personal data and GDPR](../explanation/privacy.md).

</details>
