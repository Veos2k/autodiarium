# Personal data and GDPR

This page is for the data protection officer. It says what personal data Autodiarium holds, why, and how it is
protected. The governing documents *Registerförteckning* and *Konsekvensbedömning* (under Settings → Styrdokument,
and on the public page `/styrdokument` when they are in force) are the school's own records; this page describes the
system behind them.

## What is stored

| Data | Where | Why |
|---|---|---|
| Documents and their files: letters, e-mails, decisions, notes, with any personal data in them | `handling`, `fil`, the file store | The register of public documents (*diarium*), required by law |
| The register entry: date, sender or recipient, a description | `handling` | The same. The description is written without names or sensitive details |
| Requests for documents: who asked (optional, the requester may be anonymous), contact, what they asked for | `begaran` | To answer and to prove it was answered on time |
| Student cases: participants, tasks, forms, notes | `arende`, `arende_deltagare`, `arende_uppgift` | The school's duties on kränkande behandling, absence and student health |
| The school register: students, staff, guardians (name, e-mail, class, title, mentor, phone for guardians, gender for statistics, a yes/no flag for protected personal data) | `person`, `person_mentor`, `person_vardnadshavare` | To link reports and cases to the right people |
| Users: name, e-mail, role, login hashes | `anvandare`, `session`, `aktivering`, `inlogg_steg2` | Login and access control |
| The audit log: who did what and when, without names | `audit_logg` | Accountability (GDPR art. 5.2) and the auditor's checks |

**Not stored:** personal identity numbers (*personnummer*), records from the school nurse or psychologist, the kind or
reason of protected personal data, passwords or login codes in plain text.

## Who sees what

Access follows the role ([Roles and permissions](../reference/roles.md)). The student health team and the principal
see the student cases; the registrar does not see their participants. The auditor and the governing body read a
student case only when it is closed and the names are replaced. Every view of a student case or a student card is
logged. Mail from Autodiarium contains only counts and links, never names or details.

## Where the data goes

- **Nowhere outside the school, by default.** The language model runs on the school's own computer.
- **Backups.** A copy on another disk at the school, and optionally an encrypted copy at a cloud service. The copy is
  encrypted before it leaves the building, with a key only the school has. Copies are deleted after the number of days
  set on the backup page (default 90).
- **Releases.** A released document goes to the requester after a person's assessment, masked where the law requires.
- **Web search** (optional, Brave Search) searches only for the school's own details, such as opening hours.

## Retention

Documents are kept as the information management plan (*informationshanteringsplan*) says, and never disposed of
earlier than seven years after they came in or were made. Disposal (*gallring*) needs a decision, and every disposal is
logged. A public document is not deleted because someone asks for erasure: the right to erasure does not apply when
the law requires the school to keep it (GDPR art. 17.3 b).

## The rights of the data subject

A request about one's own data is registered as its own kind of case (*Begäran enligt GDPR*) with a one-month target.
The templates under Hjälp cover access, rectification, erasure, restriction and extension. A correction never changes
a public document afterwards: a new, correct detail is added, and the old one stays in the document and the log.
