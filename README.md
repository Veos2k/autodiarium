# Autodiarium

Autodiarium is a registry (*diarium*) for a Swedish independent school operator (*enskild huvudman*). From 2027-01-01 the
principle of public access to official documents (*offentlighetsprincipen*) applies to independent schools. Autodiarium
helps the school register incoming and created documents, answer requests for public documents on time, mask secret
information, and keep and archive everything as the law requires.

An AI assistant that runs on the school's own computer proposes the details of each document, which case it belongs to,
and which documents answer a request. A person always reviews the proposals, and only a person makes a decision.
Every action is logged in a log that cannot be changed without detection. Optionally, Autodiarium keeps a read-only copy
of the whole diarium in a folder on the school's file server, where staff can also keep the diarium by hand if
Autodiarium stops ([how-to](docs/how-to/diarium-folder.md)).

The user interface, the staff handbooks and the law wiki are in Swedish. This documentation is in English.

## Try it in five minutes

You need a Linux computer with `git` and [uv](https://docs.astral.sh/uv/). uv installs the right Python version for you.

```bash
git clone https://github.com/Veos2k/autodiarium.git
cd autodiarium
uv sync --no-dev
uv run python tests/seed_demo.py /tmp/diarium-demo
DIARIUM_DB=/tmp/diarium-demo/d.db DIARIUM_STORE=/tmp/diarium-demo/obj DIARIUM_DEMO=1 DIARIUM_DEMO_SYSADMIN=1 \
  uv run uvicorn diarium.api:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000> and click **Rita Registrator** to log in as the registrar. The demo data is invented.
Never use `DIARIUM_DEMO=1` for real data: it shows login buttons that need no code.

The tutorial [Your first Autodiarium](docs/tutorials/first-run.md) continues from here and sets up a real installation.

## Documentation

Start at the [documentation index](docs/index.md). In short:

| You want to … | Read |
|---|---|
| Try Autodiarium and set up your first installation | [Tutorial: Your first Autodiarium](docs/tutorials/first-run.md) |
| Run Autodiarium at a school (install, AI, backups, upgrades) | [How-to guides](docs/index.md#how-to-guides) |
| Look up a command, a setting or a role | [Reference](docs/index.md#reference) |
| Understand how and why Autodiarium works as it does | [Explanation](docs/index.md#explanation) |
| Understand a Swedish term | [Glossary](docs/reference/glossary.md) |
| Do the daily work (staff) | The handbooks inside Autodiarium: **Hjälp** (the question mark in the menu) |

## License

Autodiarium is free software licensed under the **GNU General Public License v3.0** ([LICENSE](LICENSE)).

The law summaries in the wiki are for guidance only and are not legal advice.
