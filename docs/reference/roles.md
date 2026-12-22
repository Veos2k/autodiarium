# Roles and permissions

Every person who logs in has one or more roles (a system administrator can add or remove extra roles per account under Settings; a user with several roles switches active role from the header menu via `POST /api/byta-roll`, with an active-role banner showing which role is active). The active role decides which pages they see and what they may do. API clients with `Authorization: Bearer` have no session and no active-role switch: route gates use the account's primary role, while all held roles count in domain checks (case owner, substitute, delegation, lists). "Visa som" shows the target user's full role list but acts with their primary role. The right to
**mask or refuse** does not come from the role alone: it comes from a signed delegation decision.

| Role | Code | Swedish | Typical person |
|---|---|---|---|
| System administrator | `SYSADMIN` | Systemadmin | Everything the registrar can do, plus users and roles, backups, the diarium folder on the file server and the default theme. Can view the app as any other user (read only) to help them |
| Registrar | `ADMIN` | Registrator | The person who keeps the diarium: registration, requests, operator details, fees, delegation, plan, law wiki |
| Decision-maker | `BESLUTSFATTARE` | Beslutsfattare | The principal (*rektor*) or the head of the operator |
| Student health team | `EHT` | Elevhälsoteamet | Works only with student cases, in its own portal (`/eht`). Sees and decides nothing in the diarium |
| Governing body | `HUVUDMAN` | Huvudman | The person at the operator (*huvudman*) who receives the principal's reports. Sees the reports and alarms sent to the governing body, at `/huvudman`: what, when and how far the school has come (including `Hemkommunen (skollagen 7 kap. 22 §)` on absence reports), never names or free text; the student cases at `/elevarenden`, readable only when closed and anonymized; and the klagomål to the governing body at `/klagomal`, where the board also notes jäv, requests the rektor's statement, writes the board memo and records the decision (skollagen 4 kap. 7–8 §§). A member with a personal conflict can self-declare jäv (`POST /api/huvudman/{id}/sjalv-jav`, `POST /api/klagomal/{id}/sjalv-jav`), hiding that case completely for themselves while other board members handle it normally. Everything the role sees is without names: each person in the school register has a stable alias (`Elev 17`, table `huvudman_alias`), the same in every case, and `/huvudman/personer` lists the cases per alias so that the board recognizes a person who comes back (user 2026-11-12). `/huvudman/statistik` has the board's statistics, counts only, with download for the board meeting (user 2026-11-15), and `/styrdokument/styrelsepaket.zip` downloads the board document bundle. The board works with the governing documents at `/installningar/styrdokument`, linked from its Idag (styrelsens rum, 2026-12-14). The menu is Idag (`/huvudman`: Att göra, reports and alarms, klagomål), Skapa (`/skapa`, register klagomål directly), Sök (`/huvudman/sok`, only what the board already sees), Personer, Elevärenden and Statistik. Klagomål to the school (`KLAGOMAL_SKOLA`) are handled by the principal and never shown to the board, except as counts per area in the statistics |
| Auditor | `REVISOR` | Revisor | Checks the log. Start page (`/`) includes the compliance overview **Regelefterlevnad och tillsyn** (`#revisor-tillsyn`: hash chain, AI calls/zero AI decisions, overdue requests/open PU incidents, culling queue & unreviewed > 2 working days, governing documents, inactive accounts > 90 days, annual samples). Can search and browse the register entries, except student cases and their documents (those only at `/elevarenden`, anonymized when closed); opens a file only with a stated reason, which is logged. Of a secrecy-marked handling (or one where the AI has proposed a marking nobody has tried yet) the auditor gets only a masked version that may be shown to anyone (the same rule as the portal), never the original, and not the file name; with no such version: `403`. Does not see the AI's work: the assessment box at intake, `ai_skal`, correction proposals; in the log export the AI's reason shows as `[AI-stödets skäl]` (2026-11-16, review 2026-11-18). Search does not match hidden fields, document text or file names of marked handlings and shows no snippet from them. The random sample at `/granskning` leaves out makulerade documents (KR4, user 2026-11-21). A handling's page shows the auditor "Loggen för handlingen": when, who and which fields changed, never the values (V5, `docs/plan/2026-12-07_videouppfoljning.md`). Cannot change anything. |

The AI assistant has **no role** in the web interface. It works only through the [MCP tools](mcp-tools.md), and it
can never decide, release or approve anything. See [People decide, the AI proposes](../explanation/human-in-the-loop.md).

## What each role can do

The system administrator can do everything in the Registrar column, so the tables below show the registrar.
Only the **Settings and operation** table has a separate column.

✓ = yes. **D** = yes, if the person is named in the registered delegation decision (confirmed in the web with a
browser confirmation popup; API/MCP clients confirm with their login code). – = no.

### Documents and cases

| Action | Registrar | Decision-maker | Auditor |
|---|---|---|---|
| See **Idag**, **Sök**, documents, files and cases | ✓ | ✓ | Read only: its own Idag page, Sök, Bläddra, documents and cases. A file only with a stated reason (logged); of a marked handling only the masked version. Fields hidden in the diarium show as `[sekretess]`. Never the participants or tasks of a case |
| Register files, file notes, cases and requests (**Skapa**) | ✓ | ✓ | – |
| Review and approve a document's details (*granska*) | ✓ | ✓ | – |
| Edit a document's details on its page | ✓ | – | – |
| File a document in a case, or take it out | ✓ | ✓ | – |
| Change a case's heading and process, close a case (not a student case: see below) | ✓ | ✓ | – |
| Reopen a closed case | ✓ | – | – |
| Void a registration (*makulera*) | ✓ | – | – |
| Restrict processing of a document (GDPR article 18), or lift it | ✓ | ✓ | – |
| Set or lift manual disposal hold (*gallringsstopp*, legal hold) on a document or case | ✓ | ✓ | – |
| Register a GDPR erasure request (`GDPR_RADERING`) and send 1-click refusal (`gdpr_radering_avslag`) | ✓ | ✓ | – |
| Register a personal data breach (case type Personuppgiftsincident, 72-hour clock on Idag) | ✓ | ✓ | – |
| Bulk actions on documents (`/api/handlingar/massa`) | ✓ | – | – |
| Cull documents whose retention has passed (`/gallring`), under the board's signed decision (never while under gallringsstopp) | D | D | – |
| Approve or reject correction proposals and new tags | ✓ | – | – |
| Export the search result as CSV | ✓ | ✓ | ✓ (logged; hidden fields show as `[sekretess]`) |
| See statistics (`/statistik` and `/statistik/export`, counts only) | ✓ | ✓ | ✓ |
| Make a registry extract for the public (`diarieutdrag.csv`) | ✓ | – | – |

### Information for staff's work (tjänstebegäran)

Staff without a login (teachers, the counsellor, the special needs teacher) ask for diary information for their work on
`/lamna-in`, behind the gate. It is not a TF request (docs/plan/2026-11-19_tjanstebehov.md, TJ1–TJ12). The student
health team, the decision-maker and the registrar all test and release, in one step, for speed (user decision
2026-11-20). Released documents can only be viewed in the system, as page images, for 7 days: no download.

| Action | Student health team | Decision-maker | Registrar | Auditor | Governing body |
|---|---|---|---|---|---|
| See the requests (`/tjanst`, Väntar på dig, Allt som pågår, `/eht`) | ✓ | ✓ | ✓ | – | – |
| Read a document's files before deciding (only while the request waits; logged) | ✓ | ✓ | ✓ | – | – |
| See the AI's proposal, change the selection, and search the whole diary on the request page (TJ13–TJ19) | ✓ | ✓ | ✓ | – | – |
| Release documents that are Öppen, Behov or Elevhälsan (ticks that the person needs them for the work and that they cannot harm the student) | ✓ | ✓ | ✓ | – | – |
| Release a document marked OSL 25 kap. | – (never this way) | – | – | – | – |
| See decisions and openings in the log export (no names, no addresses) | – | – | – | ✓ | – |

### Student cases (EHT)

A student case (*elevärende*: KRANKNING, ELEVHALSA, FRANVARO) is worked on by the student health team
and the principal in the EHT portal (`/eht`), not in the diarium (user decision 2026-10-21,
[plan](../plan/2026-10-21_eht.md)). Complaints (KLAGOMAL) and accidents (OLYCKA) are normal cases in the diarium since
2026-11-03: the student health team works only with the students' health, kränkande behandling and absence. The
principal can invite a user in the student health team to any other case (`arende_inbjudan`): that user sees only that
case in EHT, reads its documents and adds notes and files. The registrar sees the case's number, heading, status and documents, never its
participants, tasks, owner or closing note.

| Action | Student health team | Decision-maker | Registrar | Auditor |
|---|---|---|---|---|
| See the EHT portal: my tasks, open and closed student cases | ✓ | ✓ | – | – |
| Create a student case (type and a heading without names) and get its fixed tasks | ✓ | ✓ | ✓ (no owner, no tasks; EHT takes it with *Jag tar ärendet*) | – |
| Take a case nobody owns (*Jag tar ärendet*) | ✓ | ✓ | – | – |
| Participants, tasks, owner and deadline | ✓ | ✓ | – | – |
| Be the owner of a case or a task | ✓ | ✓ | – | – |
| Add a file or a file note (it becomes a document; the registrar reviews it) | ✓ | ✓ | ✓ (in the diarium) | – |
| Close the case when all tasks are done, with a written result (not a decision) | ✓ | ✓ | – | – |
| Student cards, staff cards and guardians (add by hand, or import from InfoMentor in Settings) | ✓ | ✓ | Import only | – |
| *Fråga AI* about student cases (`eht_chatt.py`; no diarium content, no free text from the forms) | ✓ | ✓ (on `/eht` pages) | – | – |
| Report a kränkning to the governing body (*Skicka till huvudmannen*, skollagen 6 kap. 10 §) | – | ✓ | – | – |
| Invite someone in the student health team to a case that is not a student case (they then see that case, its documents, and add notes and files) | – (invited: see and add) | ✓ | sees who is invited | – |
| Raise an alarm about a serious case to the principal and the governing body (*Larm*, chosen when the case is created) | ✓ | ✓ | – | – |
| Decide anything that can be appealed | – | D | – | – |
| See the diarium (Idag, Sök, Bläddra, documents outside student cases) | – | ✓ | ✓ | Read only |

Skadegörelse (SKADEGORELSE) is a normal case in the diarium since 2026-10-24 (user: "skadegörelse är inget för
elevhälsan").

Every other page sends an EHT user to `/eht`, and every other API route answers 403 (`EHT_VAGAR` in `auth.py`). The law
wiki (`/wiki`) is open to EHT, because the chat cites it. The
team never gets the right to decide: a person who becomes EHT loses it.

### The governing body (HUVUDMAN)

The principal reports a kränkning to the governing body with one click on the student case (skollagen 6 kap. 10 §), and
the student health team or the principal can raise an alarm about a serious case (user decision 2026-10-24,
[plan](../plan/2026-10-24_natt_huvudman_larm.md)). The governing body gets a mail with only a link. With a `HUVUDMAN`
account it sees, at `/huvudman`: the kind of report or the alarm's reason, the case number, when it happened, what it
concerns, whether the investigation has started, the school's steps and whether the case is closed. It never sees
names, free text, documents or participants. To know more it asks the principal with a request on the report's page
(`huvudman_ansvar.py`, 2026-11-15): the request and the board's assessment become handlings in the case, the principal
answers in the task Svara huvudmannen (only the principal), and the board reads the answer washed. The board makes
requests and assessments; the registrar and the system administrator may record them for the board, the same rule as in
klagomål (HB2, user 2026-11-15; names they write become aliases for the board). The principal, the student health team
and the auditor get 403. The assessment is asked for only in a report about kränkning (skollagen 6 kap. 10 a §, HB1). In a
kränkning case with a staff member, the board may see the staff member's name with a logged reason (*Visa namnet*,
HB3); never the names of pupils or guardians, since board members can be parents at the school. It can mark a report as read; the
principal sees that in the case. The klagomål pages `/klagomal` and `/klagomal/{id}`, and their API routes, plus the
law wiki (`/wiki` and `/wiki/{slug}`), are open to the role as well. In a klagomål the role may upload new files (`/api/arenden/{id}/bilaga`, klagomål cases only) and read the
board memo (`/klagomal/{id}/fil/{fil_id}`, logged). It sees the klagomål anonymized: washed text, aliases for the
persons, never the complainant's contact details, and no other documents (they are in clear text). It may not fetch a document
that is already in the diary into the klagomål: the registrar or the principal does that. In the klagomål process the role
does the board's steps (appoint who prepares the case, jäv, the questions to the principal, request the statement, the
memo, the decision); it cannot write the principal's answers. The principal (`BESLUTSFATTARE`) cannot do the board's
steps, and the registrar may enter both sides' steps (`klagomal.STYRELSE`, `klagomal.REKTOR`), the board never writes the principal's report on the action (`atgardad`). The board closes the klagomål (the last step, `avsluta`); the registrar may enter it for the board, the principal may not (KR2, KR3, user 2026-11-21, [plan](../plan/2026-11-21_klagomal_vem_markerar.md)). In a klagomål to the school (`KLAGOMAL_SKOLA`) only the principal marks the two tasks as done (KR1). The auditor reads the
steps and the decision on the case page, without the free text. Every other page sends a
`HUVUDMAN` user to `/huvudman`, and every other API route answers 403
(`HUVUDMAN_VAGAR` in `auth.py`).

Styrelsens rum ([plan](../plan/2026-12-14_styrelsens_rum.md), B1 and B4, user decision 2026-12-14): the board has two
`HUVUDMAN` accounts, the chair and a member who is responsible for compliance. The system administrator sets each one's
assignment (`anvandare.uppdrag`, `POST /api/anvandare/{id}/uppdrag`) under Användare. The board works with the
governing documents like the registrar: `/installningar/styrdokument` (linked from the board's Idag) and each document's
page, draft, PDF, register the signed document and register a document signed outside the diary. The registrar's own
pages for the IHP and the delegation decision stay closed to the board. The registrar and the system administrator do
the same with the documents. Publishing the PUB agreement and the file-server folder stay with the registrar and the
system administrator.

What the board, the registrar (`ADMIN`) and the system administrator do with a governing document (the rights table
in the plan): check it out, edit and check it in (a new version), upload a new version from a file, comment, ask the
holder for the document ("Be om att få dokumentet"), and mark it "Klar för beslut" or open it again. Only the system
administrator forces a lock free (with a reason, logged). Only `HUVUDMAN` signs in the app (`/api/styrdokument/{id}/skriv-under`,
with the meeting date and paragraph); the PDF then gets a signature page and the server's Ed25519 signature. The
principal (`BESLUTSFATTARE`) keeps working only with `plan_krankande`, signed on paper or with BankID, and sees no comments.
The auditor sees the documents in force, as before. The board has the documents to sign in Att göra on its Idag, and the missing ones under Styrdokument, e-mails of the kinds
`styrdok_underskrift`, `styrdok_oversyn` and `styrdok_kommentar`, the minutes (`/huvudman/protokoll`), the supervision
page (`/huvudman/tillsyn`, the auditor's numbers read-only, the incidents with whether IMY was notified) and the annual
report (`/huvudman/arsrapport.pdf`). The registrar and the system administrator reach these pages too.

Since 2026-10-25 ([plan](../plan/2026-10-25_larm_anonyma_elevarenden_statistik.md)):

- The principal gets the kränkning notice, and reports to the governing body, only when the law requires it: a serious
  or repeated kränkning, or one by staff (skollagen 6 kap. 10 § from 1 August 2026), or when *Larm* was chosen when the
  case was created. What the kränkning concerns is chosen when the case is created, by the AI sorting of `/anmal`, or in
  the step Dokumentera vad som hände (`eht.folj_lagen`). When the law does not require a report, the step Anmäl till
  huvudmannen is removed from the case's task list (`eht.ta_bort_onodig_anmalan`), unless it is done or the principal
  has started writing it.
- The alarm is chosen when the case is created and shows as a symbol in the box Anmälan till huvudmannen.
- The governing body and the auditor see the student cases at `/elevarenden`. A closed case is anonymized
  (`eht_anonym.py`: the code replaces the participants' names with Elev A, Personal A and so on, removes register
  names, classes and contact details; the AI lists what can still identify someone, and the code removes it). Until
  then only the case number, kind, title without class and names, and dates are shown. The auditor does not find
  student cases or their documents in search, browse or CSV (`soklista.UTAN_ELEVARENDEN`), and cannot open them
  directly (`auth.revisor_grind`).

### Requests and decisions

| Action | Registrar | Decision-maker | Auditor |
|---|---|---|---|
| Register a request, collect documents, comment, assign to a colleague | ✓ | ✓ | – |
| Add, remove, or change legal provision (*Byt lagrum*) on individual masking boxes before the decision | ✓ | ✓ | – |
| Decide to release documents **in full** | ✓ | ✓ | – |
| Decide to **mask** or **refuse** (in part or in full), or **release with conditions** (*förbehåll*, 10 kap. 14 § OSL, with optional AI check) | D | D | – |
| Close a request because no documents exist | ✓ | ✓ | – |
| Extend the time for a GDPR request by two months (article 12.3), with the reason | ✓ | ✓ | – |
| … with a formal refusal that can be appealed (TF only; GDPR art. 15 decisions are not appealable — IMY/civil court) | D | D | – |
| Send the reply and the download link, mark as dispatched (*expediera*; after a decision-maker decides, the registrar normally handles step 4 *Skicka*) | ✓ | ✓ | – |

With the optional setting *fyra ögon* (four eyes), the person who added a masking box may not decide on it.

### The log

| Action | Registrar | Decision-maker | Auditor |
|---|---|---|---|
| Read the audit log and download it as CSV | – | – | ✓ |
| Check the log's hash chain | – | – | ✓ |

The auditor's start page is the log. Everyone's actions are in the log, including the registrar's.

### Settings and operation

| Action | System administrator | Registrar | Decision-maker | Auditor |
|---|---|---|---|---|
| **Inställningar**: operator details, fees, four eyes | ✓ | ✓ | – | – |
| Draft the delegation decision, register the signed copy, remove the right to decide | ✓ | ✓ | – | – |
| The information management plan: edit, AI review, adopt | ✓ | ✓ | – | – |
| The law wiki: settings, check now, approve updates | ✓ | ✓ | – | – |
| Governing documents (*styrdokument*): write the text, make the PDF for signing, register the signed copy, upload a document signed elsewhere, show or hide the personuppgiftsbiträdesavtal on the public page | ✓ | ✓ | – | – |
| The plan against abusive treatment (`plan_krankande`, adopted by the rektor): write it, make the PDF, register the signed copy (S1, `docs/plan/2026-11-13_sex_beslut.md`) | ✓ | ✓ | ✓ | – |
| The folder on the file server for copies of the governing documents | ✓ | – | – | – |
| School register: Google Workspace sync, CSV/Excel import without Google, InfoMentor guardians, manual add/deactivate | ✓ | ✓ | – | – |
| Calendar (`/kalendarium`): custom events, 1-click archive authority consultation toggle (`#arkivmyndighet`) | ✓ | ✓ | – | – |
| Pre-2027 practice mode (*Övningsläge*) and practice-data reset | ✓ | – | – | – |
| Users: add, deactivate, new login code, **change role** (logged), set vacation mode for others | ✓ | – | – | – |
| The default theme for everyone | ✓ | – | – | – |
| **Säkerhetskopia**: copies, restore, exports, archive packages, settings, approve AI requests | ✓ | – | – | – |
| **Diariemapp på filserver**: mode (Av/På/Manuellt), file server settings and password, Testa anslutningen, Uppdatera nu, Full kontroll nu, read in documents registered by hand (`/diariemapp/inlasning`) | ✓ | – | – | – |
| Diariemapp: see the status (Inställningar → Diariemapp, `/diariemapp`, the preview at `/diariemapp/inlasning`) and the Idag item when documents registered by hand wait | ✓ | ✓ | – | – |
| Own account (`/mitt-konto`): theme, e-mail notifications (except Auditor), vacation mode & deputy (Registrar, Decision-maker, EHT), Day 1 toggle (Registrar), password, log out everywhere | ✓ | ✓ | ✓ | ✓ (and EHT, HUVUDMAN) |

There must always be at least one active system administrator: the last one cannot be deactivated or given another
role, and nobody can change their own role. A database from before the role existed is upgraded on start: the first
active registrar becomes system administrator, and the change is written to the log.

### Help

| Action | Registrar | Decision-maker | Auditor | Not logged in |
|---|---|---|---|---|
| Handbooks, templates, *Så arbetar vi* | ✓ | ✓ | ✓ | – |
| Public help pages (*För allmänheten*) | ✓ | ✓ | ✓ | ✓ |
| Governing documents in force (`/styrdokument`: the text and the signed original; also for EHT and the governing body) | ✓ | ✓ | ✓ | ✓ |
| Law wiki | ✓ | ✓ | ✓ | – (open to EHT and HUVUDMAN too) |
| **Fråga AI** (see the table below) | ✓ | ✓ | ✓ (fewer tools) | Only staff in *Personalingången* (fewer tools) |

The chat acts with the rights of the person who asks. It proposes changes as a Ja/Nej question and never makes a
change by itself. It cannot decide on a request, approve an AI request about backups, or restore.

#### Fråga AI in each entrance

| Who | Where | What the chat may do |
|---|---|---|
| Registrar | The diarium | Search and read the diarium like the registrar, open pages, and propose changes with Ja/Nej (register, edit a document, cases, requests, *gallringsstopp*, tags, corrections, calendar). |
| System administrator | The diarium | The same as the registrar, plus the backup jobs and backup settings (Ja/Nej). Restore is done only on `/sakerhetskopia`. |
| Decision-maker | The diarium; the EHT chat on `/eht` pages | Search and read like the decision-maker, and propose changes with Ja/Nej. Tags, corrections and the calendar are for the registrar only. |
| Auditor | The diarium | Help, the law wiki and templates. It opens the auditor's read-only pages and can change the auditor's own settings (Ja/Nej). No search, and no reading of documents, cases or requests: the auditor uses the read-only pages for that. |
| Student health team | `/eht` (its own chat, `eht_chatt.py`) | Student cases only: participants, tasks, notes, questions to the person who reported. No diarium content, no free text from the forms. |
| Governing body | Every page | Status only: what the AI is doing now. No questions. |
| Staff without an account | *Personalingången* (`/lamna-in`, after the link in an e-mail) | The staff help, the staff handbook, the law wiki and the governing documents. It sees the names of the fields in the form on the page, never what is written in them, and never cases or files. It can open a page and propose a text for a field (Ja/Nej); the person sends the form. Names from the school register are replaced with [namn]. At most 20 questions an hour and 40 in all per link. Pupils' addresses never get a link. |
| The public | – | No chat. |

## The right to decide (delegation)

Refusing a request, or masking parts of a document, is a decision that can be appealed. Only people whom the board
has named in a signed delegation decision may make it.

1. The registrar drafts the decision under **Inställningar → Vem får besluta?**: who, from which date.
2. Autodiarium makes a PDF. The board and the named people sign it.
3. The registrar registers the scanned, signed decision. Only then do the named people get the right. The new
   decision replaces the previous one.

The right can be removed at once, but only given by a new signed decision. A person with the right confirms each
such decision in the web with a popup before it is saved (*step-up*, 2026-10-12); a program that decides must still
show its own login code. Ten wrong codes in 15 minutes lock that person's confirmations for 15 minutes.

## Accounts

- Each person has their own login code, at least 8 characters. Codes are stored only as hashes (an HMAC with
  `DIARIUM_KOD_NYCKEL` when it is set).
- An account can instead log in with its e-mail address and a password. Every password login also needs a code or a
  link from a mail to that address (two-factor, `inlogg_steg2`). See [Create an account and recover it](../how-to/konto.md).
- The system administrator adds users, gives new codes, and deactivates users under **Inställningar → Användare**. A new code
  or a deactivation logs the person out everywhere. A deactivated user's history stays in the log.
- Sessions end after 2 hours without activity, and after 12 hours at most.
- Keep at least two active registrars and two decision-makers, so that the work continues when someone is away.
  The web server logs a warning when there are fewer.
- If the only registrar loses the code: `diarium-init --ny-kod "<name>"` on the server. See [Commands](cli.md#diarium-init).

## Protected personal data

A person in the school register can carry one flag: **protected personal data** (*skyddade personuppgifter*:
a confidentiality marking or protected population registration). Only yes or no is stored, never the kind, the reason
or an address. Fictitious identities are never marked (user decision 2026-10-21). User decision 2026-10-23:

| | Registrar | Decision-maker | Student health team | System administrator | Auditor, chat |
|---|---|---|---|---|---|
| See the flag | When a request or decision involves the person | ✓ (card and requests) | ✓ (card) | ✓ | – |
| Set or clear the flag (student card) | – | ✓ | ✓ | Through *view as* (read only) | – |

What the flag does by itself:

- The request and decision pages show a warning (OSL 21:3 and 21:3 a), and only someone in the delegation decision can
  decide on the release, also a release without masking.
- A document in a case with the person is not shown in the public portal unless a decision released a masked version.
- No guardians are suggested automatically for the student.
- The AI is only told that protection exists, so that it marks details that show where the person lives or is.

The audit row says only that a detail on the card changed, not which one.

The flag is a switch on the student card. Every page about a case, document, request or decision that involves the
person shows a notice: why things work differently and what to think about. Elevhälsan also sees a shield next to
the person among the participants. Other roles see that someone is protected, not who.

## Error messages

A request that a role may not make returns 403 with a sentence that says who may do it and which role the user has,
for example "Det här gör elevhälsoteamet och rektorn (beslutsfattaren). Du är inloggad som revisor." A page shows the
same text under "Den här sidan är inte för din roll". Buttons for actions the role cannot do are not shown.

## View as another user

The system administrator clicks their own name in the header, and a list of users opens, each with their role
(user decision 2026-10-23). Choosing one shows the app as that user sees it. Nothing can be changed while doing so:
buttons that change something are disabled with an explanation, and every request except reading returns 403 with
the reason. The name chip turns orange with an eye and "Visar som", and its menu has a button back. The audit log gets a row when it starts and ends, and pages read during it are logged
with the system administrator as the actor.
