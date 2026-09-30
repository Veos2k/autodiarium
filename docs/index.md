# Diarium documentation

This is the map of all documentation. It follows the [Diátaxis](https://diataxis.fr/) framework: *tutorials* teach by
doing, *how-to guides* solve one problem, *reference* describes the machinery, and *explanation* tells why.

The documentation in this folder is in English and is written for two readers:

- **The operator**, often the school's IT person, who installs Diarium, runs it and keeps it safe. Sections marked
  *For experienced administrators* add detail for those who want it.
- **The developer**, who changes the code.

The school's staff (registrar, decision-maker, auditor, employees) use the Swedish handbooks inside Diarium:
**Hjälp**, the question mark in the menu. The law wiki (**Lagwiki**, the book icon) explains the laws in plain Swedish.

Swedish words are explained in the [glossary](reference/glossary.md).

## Tutorials

| Document | For | You learn to |
|---|---|---|
| [Your first Diarium](tutorials/first-run.md) | Operator | Install, try the demo, create a real diarium, register and file a document |
| [Your first change](tutorials/first-change.md) *(being written)* | Developer | Add a small feature the Diarium way, with tests |

## How-to guides

| Document | Solves |
|---|---|
| [Deploy Diarium on a school server](how-to/deploy-production.md) *(being written)* | Run Diarium for real: server, HTTPS, automatic start, first users |
| [Turn on the AI assistant](how-to/local-ai.md) *(being written)* | Connect the local language model so that new documents get proposals |
| [Receive documents automatically](how-to/intake.md) *(being written)* | Scanner folder and e-mail intake |
| [Back up and restore](how-to/backup-restore.md) *(being written)* | Nightly copies, encrypted cloud copies, test restores, full restore, move to a new server |
| [Deliver to an archive](how-to/archive-delivery.md) *(being written)* | Build and validate an E-ARK package |
| [Keep the law wiki up to date](how-to/lagwiki-updates.md) *(being written)* | Check the law texts and approve wiki updates |
| [Upgrade Diarium](how-to/upgrade.md) *(being written)* | Install a new version safely |
| [Troubleshooting](how-to/troubleshooting.md) *(being written)* | Common problems and their fixes |

## Reference

| Document | Describes |
|---|---|
| [Glossary](reference/glossary.md) | Swedish terms in English |
| [Commands](reference/cli.md) *(being written)* | Every command and option |
| [Configuration](reference/configuration.md) *(being written)* | Environment variables and settings |
| [Roles and permissions](reference/roles.md) *(being written)* | What each role can see and do |
| [Web routes](reference/http-api.md) *(being written)* | Pages and API routes, methods and roles |
| [AI tools (MCP)](reference/mcp-tools.md) *(being written)* | Every tool the AI assistant can call, and what needs a person's approval |
| [Data model](reference/data-model.md) *(being written)* | Tables, the log and its hash chain, the file store |
| [Code map](reference/code-map.md) *(being written)* | The modules and what each one owns |
| [User interface conventions](reference/ui-conventions.md) *(being written)* | Buttons, messages, errors, and the Swedish writing style |

## Explanation

| Document | Explains |
|---|---|
| [How Diarium is built](explanation/architecture.md) *(being written)* | The web server, the MCP server, the AI agent and the language model, and why they are separate |
| [The legal model](explanation/legal-model.md) *(being written)* | The rules from 2027 in brief, and how Diarium follows them |
| [People decide, the AI proposes](explanation/human-in-the-loop.md) *(being written)* | What the AI may and may not do, and how that is enforced |
| [Security](explanation/security.md) *(being written)* | Login, confirmation codes, logs, backups and update sources |
| [Personal data and GDPR](explanation/privacy.md) *(being written)* | For the data protection officer: what personal data Diarium holds and how it is protected |
| [Design decisions](explanation/design-decisions.md) *(being written)* | The most important choices, and why |

## Older documents

- [Old README](legacy-readme.md): being split into the documents above.
- [System design v2](../Zero-Click%20Diarium%20–%20Systemdesign%20v2.md): the original design (Swedish, historical).
- [Legal research on backups](research/juridik_backup.md) and [standards for export](research/standarder_export.md).
- [Law sources](lagkallor/README.md): the law texts the wiki is written from.
