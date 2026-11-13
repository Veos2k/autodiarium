# systemd units

How to install and use these files: [docs/how-to/deploy-production.md](../../docs/how-to/deploy-production.md).

| File | What it runs |
|---|---|
| `diarium-web.service` | The web server (also runs the backup schedule) |
| `diarium-mcp.service` | The MCP server, the only way into the diarium for the AI assistant (and for an external agent with its own key) |
| `diarium-agent.service` | The AI assistant |
| `diarium-watch.service` | Intake from the scanner folder and the e-mail box (optional) |
| `diarium-schema.service`, `diarium-schema.timer` | The backup schedule, only if the web server runs with `DIARIUM_SCHEMA=0` |

All units read `/etc/diarium/diarium.env` and run as the user `diarium`.
