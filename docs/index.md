# Autodiarium documentation

This is the map of all documentation. It follows the [Diátaxis](https://diataxis.fr/) framework: *tutorials* teach by
doing, *how-to guides* solve one problem, *reference* describes the machinery, and *explanation* tells why.

The documentation in this folder is in English and is written for two readers:

- **The operator**, often the school's IT person, who installs Autodiarium, runs it and keeps it safe. Sections marked
  *For experienced administrators* add detail for those who want it.
- **The developer**, who changes the code.

The school's staff (registrar, decision-maker, auditor, employees) use the Swedish handbooks inside Autodiarium:
**Hjälp**, the question mark in the menu. The law wiki (**Lagwiki**, the book icon) explains the laws in plain Swedish.

Swedish words are explained in the [glossary](reference/glossary.md).

## Tutorials

| Document | For | You learn to |
|---|---|---|
| [Your first Autodiarium](tutorials/first-run.md) | Operator | Install, try the demo, create a real diarium, register and file a document |
| [Your first change](tutorials/first-change.md) *(being written)* | Developer | Add a small feature the Autodiarium way, with tests |

## How-to guides

| Document | Solves |
|---|---|
| [Deploy Autodiarium on a school server](how-to/deploy-production.md) | Run Autodiarium for real: server, HTTPS, automatic start, first users |
| [Turn on the AI assistant](how-to/local-ai.md) | Connect the local language model so that new documents get proposals |
| [Receive documents automatically](how-to/intake.md) | Scanner folder and e-mail intake |
| [Back up and restore](how-to/backup-restore.md) | Nightly copies, encrypted cloud copies, test restores, full restore, move to a new server |
| [Deliver to an archive](how-to/archive-delivery.md) | Build and validate an E-ARK package |
| [Keep the law wiki up to date](how-to/lagwiki-updates.md) | Check the law texts and approve wiki updates |
| [Upgrade Autodiarium](how-to/upgrade.md) | Install a new version safely |
| [Create an account and recover it](how-to/konto.md) | First administrator, SMTP, the one-time link, forgotten password |
| [Troubleshooting](how-to/troubleshooting.md) | Common problems and their fixes |

## Reference

| Document | Describes |
|---|---|
| [Glossary](reference/glossary.md) | Swedish terms in English |
| [Commands](reference/cli.md) | Every command and option |
| [Configuration](reference/configuration.md) | Environment variables and settings |
| [Roles and permissions](reference/roles.md) | What each role can see and do |
| [Web routes](reference/http-api.md) | Pages and API routes, methods and roles |
| [AI tools (MCP)](reference/mcp-tools.md) | Every tool the AI assistant can call, and what needs a person's approval |
| [Data model](reference/data-model.md) | Tables, the log and its hash chain, the file store |
| [Code map](reference/code-map.md) | The modules and what each one owns |
| [User interface conventions](reference/ui-conventions.md) | Buttons, messages, errors, and the Swedish writing style |

## Explanation

| Document | Explains |
|---|---|
| [How Autodiarium is built](explanation/architecture.md) *(being written)* | The web server, the MCP server, the AI agent and the language model, and why they are separate |
| [The legal model](explanation/legal-model.md) *(being written)* | The rules from 2027 in brief, and how Autodiarium follows them |
| [People decide, the AI proposes](explanation/human-in-the-loop.md) *(being written)* | What the AI may and may not do, and how that is enforced |
| [Security](explanation/security.md) *(being written)* | Login, confirmation codes, logs, backups and update sources |
| [Personal data and GDPR](explanation/privacy.md) *(being written)* | For the data protection officer: what personal data Autodiarium holds and how it is protected |
| [Design decisions](explanation/design-decisions.md) *(being written)* | The most important choices, and why |

## Older documents

- [Old README](legacy-readme.md): being split into the documents above.
- [Legal research on backups](research/juridik_backup.md) and [standards for export](research/standarder_export.md).
- [Law sources](lagkallor/README.md): the law texts the wiki is written from.
