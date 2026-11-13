# Install on several servers

This guide installs Autodiarium when the school splits the work over several machines: a web server in front, a
diarium server, a shared language model server, and the school's own AI agent. It builds on
[Deploy Autodiarium on a school server](deploy-production.md). Do the steps there, with the changes on this page.

## The layout

| Machine | Runs | Reached by |
|---|---|---|
| **Web server** (`WEB_IP`) | The HTTPS proxy (Caddy or nginx) with the school's certificate | Staff on the school's network |
| **Diarium server** (`DIARIUM_IP`) | Everything that opens the database: `diarium-web`, `diarium-mcp`, `diarium-agent`, `diarium-watch`, the backups | The web server only (port 8000, later also 8765) |
| **Model server** (`LLM_IP`) | The language model, with an OpenAI-compatible API | The diarium server and the AI agent (port 8080) |
| **AI agent** (`AGENT_IP`) | The school's own AI agent | Nothing in Autodiarium at first. See [Let an external AI agent in](#let-an-external-ai-agent-in). |

```
 staff ──https──► web server ──http──► diarium server ──http──► model server ◄── school's AI agent
                  (proxy, TLS)         web, mcp, agent,          (shared)
                                       watch, database
```

Why it is split this way:

- **The database must be on a local disk.** It is one SQLite file plus a folder of files. The web server, the MCP
  server and `diarium-watch` open the file at the same time. Over NFS or SMB it can break. So every Autodiarium
  program runs on the diarium server.
- **`diarium-agent` runs on the diarium server too.** It is Autodiarium's own AI assistant. It is small and needs no
  graphics card. It talks to the MCP server on `127.0.0.1` and sends only its questions to the model server. The MCP
  key stays on the diarium server.
- **The model server is shared.** Autodiarium and the school's AI agent use the same address. The model server knows
  nothing about Autodiarium and stores nothing.

Replace `WEB_IP`, `DIARIUM_IP`, `LLM_IP` and `AGENT_IP` with the machines' addresses, and `diarium.skolan.se` with the
school's host name.

## Step 1: The diarium server

Follow steps 1 to 6 of [Deploy Autodiarium on a school server](deploy-production.md) on the diarium server. Leave out
Caddy in step 1: it runs on the web server. Then make these changes.

**Let the web server reach Autodiarium.** The web service listens on `127.0.0.1` by default. Override that with a
drop-in file, so that an upgrade does not overwrite it:

```bash
sudo systemctl edit diarium-web
```

Write this in the editor (the empty `ExecStart=` line is needed):

```ini
[Service]
ExecStart=
ExecStart=/opt/diarium/.venv/bin/uvicorn diarium.api:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=WEB_IP
```

Do not add `--workers`. Then let only the web server reach the port:

```bash
sudo ufw allow OpenSSH
sudo ufw allow from WEB_IP to any port 8000 proto tcp
sudo ufw enable
sudo systemctl restart diarium-web
```

If the school uses another firewall, make the same rule there: port 8000 only from `WEB_IP`. Never open port 8765 to
anyone at this stage.

**The settings** in `/etc/diarium/diarium.env`:

```bash
DIARIUM_HTTPS=1
DIARIUM_PUBLIK_URL=https://diarium.skolan.se
DIARIUM_KOD_NYCKEL=<openssl rand -hex 32>     # before the first login; keep a copy outside the backups
LOCAL_LLM_URL=http://LLM_IP:8080
#LOCAL_LLM_KEY=<the model server's key>       # only if the model server asks for one
#LOCAL_LLM_MODEL=<the model name>             # only if the model server checks the name
DIARIUM_MCP_TOKEN=<the MCP token from diarium init>
DIARIUM_SMTP_HOST=...                          # required: every login sends a code by e-mail
```

The e-mail settings are in [Create an account and recover it](konto.md#set-up-the-e-mail-server). Incoming mail and
a scanner folder are optional: [Receive documents automatically](intake.md).

**Install the update command** (see [Upgrade Autodiarium](upgrade.md)):

```bash
sudo install -m 755 /opt/diarium/deploy/diarium-uppdatera /usr/local/sbin/diarium-uppdatera
```

## Step 2: The web server

The web server only forwards requests. It holds no data. Use the school's certificate, the same way as for
Nextcloud.

**Caddy** (`/etc/caddy/Caddyfile`), for the school's network only:

```
diarium.skolan.se {
	tls /etc/ssl/diarium/fullchain.pem /etc/ssl/diarium/privkey.pem

	@skolan remote_ip 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16
	handle @skolan {
		reverse_proxy DIARIUM_IP:8000
	}
	handle {
		respond "Not found" 404
	}
}
```

Change the networks after `remote_ip` to the school's networks and the VPN. Without the public block from
`deploy/Caddyfile.example`, nobody outside the school reaches Autodiarium. Released documents are then sent by the
registrar, not through a download link.

**nginx** works too. The `location` block:

```nginx
location / {
    proxy_pass http://DIARIUM_IP:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    client_max_body_size 0;
    proxy_read_timeout 600s;
}
```

Whatever proxy you use, it must do what [Other reverse proxies](deploy-production.md#other-reverse-proxies) says:
send the client's address in `X-Forwarded-For`, let large uploads through, and wait up to 600 seconds.

Check from a computer in the school: `https://diarium.skolan.se/inlogg` shows the login page. Then do step 8 of
[Deploy Autodiarium on a school server](deploy-production.md) (log in and finish the setup).

## Step 3: The shared model server

The model server must meet the list in [Turn on the AI assistant](local-ai.md#what-the-language-model-server-must-do):
`/v1/chat/completions`, JSON schemas, tool calls and images, and a model that is good at Swedish.

- **Firewall:** let only `DIARIUM_IP` and `AGENT_IP` reach port 8080. The model server has no login by default, and
  document text travels to it unencrypted. Keep it on the school's network.
- **A key (optional):** if the model server asks for an API key (for example `llama-server --api-key …`), put the
  same key in `LOCAL_LLM_KEY` on the diarium server.
- **The model name:** Autodiarium sends the name `local`. If the server checks the name (vLLM, or a server with several
  models), set `LOCAL_LLM_MODEL` to the name it expects.
- **Load:** with `--parallel 1` the server answers one question at a time. Autodiarium and the school's agent then
  wait for each other. Autodiarium's assistant waits up to 900 seconds, so it is only delayed. **Fråga AI** waits up to
  240 seconds (`DIARIUM_CHATT_TIMEOUT`) and then shows an error. If the school's agent keeps the model busy for long,
  raise `DIARIUM_CHATT_TIMEOUT`. More slots (`--parallel 2`) split the context between them; that is not tested with
  Autodiarium.

Check from the diarium server:

```bash
curl -s http://LLM_IP:8080/health
```

## Step 4: Start Autodiarium's AI assistant

On the diarium server:

```bash
sudo systemctl enable --now diarium-mcp diarium-agent
curl -s http://127.0.0.1:8000/halsa
```

`/halsa` answers `"ai": "ok"` when the model server answers, and `"ai_agent": "ok"` when the assistant is running.
Then do the check in [Turn on the AI assistant](local-ai.md#step-4-check-that-it-works).

## Step 5: Updates

The school installs only released versions (git tags). Each version is tested in full, and checked on the demo,
before it is tagged. To update, on the diarium server:

```bash
sudo diarium-uppdatera
```

It takes a backup, switches to the newest version, installs the libraries, restarts the services and checks
`/halsa`. It stops at the first error, and prints how to go back. The details are in [Upgrade Autodiarium](upgrade.md).

## Let an external AI agent in

At the first install, **no external agent gets in**. There is no key for it, the MCP server listens only on
`127.0.0.1`, and the firewall closes port 8765. Do the steps below only when the school has decided it.

**Decide first.** The external key gives the same tools as Autodiarium's own assistant
([AI tools (MCP)](../reference/mcp-tools.md)). The agent can read every document, also the secret ones, and make
proposals. People still decide: the agent cannot release, approve or delete. Before you turn it on:

- The agent must send what it reads only to the school's own model server, never to a cloud service.
- Whoever controls the agent can read the diarium. Treat its key and its logs like the diarium itself.
- Everything the agent does is in the audit log with the actor `AI-extern`.

**1. Create the key** on the diarium server:

```bash
sudo diarium init --ny-extern-nyckel
```

It prints the key once. Save it in the school's password manager. Autodiarium's own key does not change.

**2. Let the MCP server listen for the proxy.** In `/etc/diarium/diarium.env`:

```bash
DIARIUM_MCP_HOST=0.0.0.0
DIARIUM_MCP_NAMN=diarium.skolan.se
```

```bash
sudo ufw allow from WEB_IP to any port 8765 proto tcp
sudo systemctl restart diarium-mcp
```

`DIARIUM_MCP_NAMN` is the name the proxy passes on in the `Host` header. Other names get `421`.

**3. Open the path `/mcp` on the web server, for the agent only.** In Caddy, put this block first, before `@skolan`:

```
	@mcp {
		path /mcp /mcp/*
		remote_ip AGENT_IP
	}
	handle @mcp {
		reverse_proxy DIARIUM_IP:8765
	}
```

In nginx:

```nginx
location /mcp {
    allow AGENT_IP;
    deny all;
    proxy_pass http://DIARIUM_IP:8765;
    proxy_set_header Host $host;
    proxy_buffering off;
    proxy_read_timeout 3600s;
}
```

The traffic between the agent and the web server is then encrypted with the school's certificate.

**4. Configure the agent.** The server uses MCP over *streamable HTTP*:

- URL: `https://diarium.skolan.se/mcp`
- Header: `Authorization: Bearer <the external key>`

For an agent that reads an `mcpServers` file:

```json
{
  "mcpServers": {
    "autodiarium": {
      "type": "http",
      "url": "https://diarium.skolan.se/mcp",
      "headers": {"Authorization": "Bearer <the external key>"}
    }
  }
}
```

The agent finds its instructions in the resource `manual://handbok`.

**5. Check.** From the agent's machine:

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://diarium.skolan.se/mcp \
  -H "Authorization: Bearer <the external key>" \
  -H 'Accept: application/json, text/event-stream' -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"test","version":"1"}}}'
```

| Answer | Means |
|---|---|
| `200` | It works |
| `401` | Wrong key |
| `404` | The request came from another address than `AGENT_IP` (the proxy did not forward it) |
| `421` | `DIARIUM_MCP_NAMN` does not match the host name |
| `502` | The proxy cannot reach port 8765: check `DIARIUM_MCP_HOST` and the firewall |

**Limits.** Each key may make 60 tool calls per minute. The external agent's calls do not count against Autodiarium's
own assistant, and they do not make Autodiarium say that its assistant is running.

**Turn it off again:**

```bash
sudo diarium init --ta-bort-extern-nyckel
```

The agent cannot get in from that moment. Remove the `/mcp` block from the proxy and the firewall rule for 8765 too.
