# AI tools (MCP)

The AI assistant (`diarium-agent`) reaches the diarium only through the MCP server (`diarium-mcp`). This page lists
everything the server offers. Anything not listed, the AI cannot do. The test `tests/test_mcp.py` checks that the
list of tools is exactly this one.

**Connection.** Streamable HTTP at `http://127.0.0.1:8765/mcp` (the port is `DIARIUM_MCP_PORT`), with the header
`Authorization: Bearer <MCP key>`. The server listens on `127.0.0.1` unless `DIARIUM_MCP_HOST` says otherwise.

**Keys.** There are two keys. The AI assistant's key comes from `diarium-init`. An external AI agent (for example the
school's own agent) needs its own key, from `diarium-init --ny-extern-nyckel`. That key does not exist until someone
creates it. Both keys give the same tools. How to let an external agent in:
[Install on several servers](../how-to/deploy-servers.md#let-an-external-ai-agent-in).

**Limits.** At most 60 tool calls per minute for each key. Every tool call is written to the audit log with the actor
`AI` (the AI assistant) or `AI-extern` (the external agent), a hash of the arguments, the model name (setting
`llm_modell`) and the version of the AI's instructions. Questions for new work that find nothing are not logged; they
only update the heartbeat `ai_puls`. The external agent's calls never update the heartbeat.

**The rule.** The AI reads, proposes and registers. It never decides, releases, approves, deletes or overwrites
what a person has set. How that is enforced is explained in
[People decide, the AI proposes](../explanation/human-in-the-loop.md).

The *Effect* column says what a call does:

- **Read**: nothing changes.
- **Proposal**: stored as a proposal that a person accepts or rejects.
- **Registers**: records something new, which a person then handles.
- **Request**: a change that happens only when the system administrator approves it on the page **Säkerhetskopia**.

## Incoming documents

| Tool | Effect | Does |
|---|---|---|
| `inkorg_lista` | Read | Lists new documents that have no proposal yet |
| `handling_hamta` | Read | A document's details and text, with `ledtradar`: clues that staff wrote it (e-mail from the school's own domain, channel `EGEN`) |
| `handling_klassa` | Proposal | Proposes a document's details: public or not, process, direction, date, sender, recipient, author of a document the school wrote (`upprattad_av`), description, secrecy marking with legal provisions and reasons, alarm. Fields that a person has set are not changed. A person reviews and approves. |
| `klassa_kontrollera` | Read | Checks a proposal without saving it, and returns the errors |
| `tagg_lista` | Read | The approved tags |
| `tagg_satt` | Proposal | Adds approved tags to a document. Only adds; never removes a tag. |
| `tagg_foresla` | Proposal | Proposes a new tag, with the optional `handling_id` of the document that needs it. It cannot be used until the registrar approves it; then that document (and others it was proposed for) gets the tag. |
| `rattelse_foresla` | Proposal | Proposes a correction to an approved document. The registrar accepts or rejects it. |
| `sekretess_att_prova` | Read | Lists documents the AI should review for confidentiality: documents someone asked about first, then (inside the AI working hours set in Settings) documents not yet reviewed. |
| `sekretess_forslag_spara` | Proposal | Saves the AI's confidentiality proposal (legal provision, hidden fields, reason). Unreviewed documents get it directly; reviewed documents get a correction proposal. An empty proposal never removes a marking, but an unreviewed marking that no person set is flagged for review (returns `tveksam`). |
| `prejudikat_sok` | Read | Earlier reviewed documents that look alike, as examples |
| `ocr_vantande` | Read | Files that need text recognition, with their pages as images |
| `ocr_spara` | Registers | Saves recognised text as a new file next to the original. The original is never changed. |
| `notifiera` | Registers | Sends a notice to a role inside Autodiarium (for example a deadline, or a request that came in) |

## Cases

| Tool | Effect | Does |
|---|---|---|
| `arende_sok` | Read | Searches cases |
| `klagomal_muntligt_yttrande` | Registers | Records a principal's oral statement (*muntligt yttrande*) on an open complaint to the governing body (*klagomål till huvudman*) after a statement has been requested and before one is recorded. Never writes personal names. |

The AI cannot create, change or close a case, or file a document in one.

## Search and knowledge

| Tool | Effect | Does |
|---|---|---|
| `sok` | Read | Full-text search in documents (at most 20 hits; the confidentiality marking is a list) |
| `begaran_sok` | Read | Searches for the documents in a request, one page of 20 hits at a time: the total, the case number and title, and a short excerpt where the word is. Used in rounds by the request AI (BV1–BV9, `docs/plan/2026-12-02_begaran_ai_soker_i_varv.md`). Documents with restricted processing are left out |
| `wiki_sok` | Read | Searches the law wiki |
| `mall_sok`, `mall_hamta` | Read | Finds and fills in a document template |
| `uppdrag_hamta` | Read | One of the AI's instruction pages |
| `utkast_skapa` | Registers | Stores a draft text in the audit log. It is never sent. |

## Requests

| Tool | Effect | Does |
|---|---|---|
| `begaran_skapa` | Suggests or registers | Says that an incoming document (for example an e-mail that asks for documents) is a request for public documents or personal data. With automatic approval off (default) the suggestion waits on the document for the registrar, who answers yes or no; yes starts the request with the time counted from when the document came in. With automatic approval on, the request is registered at once. A person handles the request. |
| `begaran_vantande` | Read | Requests that wait for the AI's proposal |
| `begaran_att_granska` | Read | Documents that a person added to an open request and that the AI has not checked yet |
| `begaran_handling_granskad` | Registers | The AI's check of an added document: does it belong to the request (`JA`, `NEJ`, `OSAKER`), a short comment, and a `lagrum` if it found sensitive data (an `OFFENTLIG` assessment then becomes `DELVIS`) |
| `begaran_foresla` | Proposal | Proposes which documents answer a request, and an assessment for each (public, partly secret with a legal provision, secret) |
| `maskning_foresla` | Proposal | Proposes masking boxes in a file: a text (found as whole words on every page, or as part of a word with `hela_ord: false`) or an area on a page, with the legal provision. A decision-maker decides. |
| `maskning_visa` | Read | Shows how a masking would look without saving it: numbered hits, texts not found, the text left readable, and an image of each page with the black boxes. Refuses files of restricted documents (GDPR art. 18). |
| `begaran_ai_klar` | Registers | Marks that the AI has gone through a request, with the search words it used, and how the person wants the documents if the letter says so |
| `tjanst_vantande` | Read | Staff requests for information for their work that wait for the AI's proposal (TJ13): what, why, the assignment, and the case number. Never the e-mail address |
| `tjanst_kandidater` | Read | The candidates for a staff request (TJ20–TJ24): the server links the names in the request to pupils in the school register (full name, first name, class, the requester's own mentees) and returns the documents in their cases and the documents that name them, each with a strength (`STARK`, `AMNE`, `ANNAN`, `OSAKER`), the link and an excerpt. A first name alone, without class and not one of the requester's own mentees, covers everyone with that name at the school (TJ27). Search words only when no pupil or case is named |
| `tjanst_ai_klar` | Registers | The AI's proposal for a staff request (TJ14): per document *release* or *do not release* with a short reason, or `fel`. Once per request, only while it waits. The server checks the answer against `tjanst_kandidater`: `ANNAN` and `OSAKER` are never proposed, and every candidate is shown. Optional `kommentar` (a short comment to the approver, TJ28) and `avsla` (the AI proposes to say no; then nothing is ticked, TJ29). Never releases anything, never proposes a document marked OSL 25 kap., never overwrites a person's choice |

## Disposal

| Tool | Effect | Does |
|---|---|---|
| `gallring_foresla` | Proposal | Proposes disposal of documents whose retention time has passed. Refused before the date in the information management plan, for documents kept forever, and (from 2029, for large operators) without the archive authority's decision. |

## Backups

| Tool | Effect | Does |
|---|---|---|
| `sakerhetskopia_status` | Read | The state: last copy, upload, test restore, warnings, next copy, running job |
| `sakerhetskopia_lista` | Read | Copies, exports, keys and settings |
| `sakerhetskopia_jobb` | Read | A job's state and result |
| `sakerhetskopia_starta` | Registers | Starts a copy, a test restore, an export, an archive package or a cloud test |
| `sakerhetskopia_andra_installning` | Request | A change of a backup setting |
| `sakerhetskopia_lagg_till_nyckel` | Request | Adding a public gpg key |
| `sakerhetskopia_ta_bort_paket` | Request | Deleting an export or archive package |
| `sakerhetskopia_aterstall` | Request | Restoring the diarium from a copy. The registrar must also type ÅTERSTÄLL. |
| `sakerhetskopia_godkannande` | Read | The state of a request: waiting, done, rejected or failed |

A request carries the AI's reason (`skal`). It expires after 24 hours, and at most 10 can wait. The chat can never
approve one.

## Resources

| URI | Content |
|---|---|
| `manual://handbok` | The registrar's handbook |
| `manual://sekretesskatalog` | The secrecy catalogue: the legal provisions the AI may propose |
| `manual://ihp` | The information management plan: processes and retention times |
| `manual://mallar` | The document templates |
| `manual://uppdrag/{namn}` | The AI's instruction pages |
| `manual://hjalp/{mapp}/{namn}` | A help page |
| `config://lage` | The rules that apply now (smaller operator or full rules) |
| `wiki://{id}` | A law wiki page |
