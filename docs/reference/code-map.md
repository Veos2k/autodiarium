# Code map

Where things are in the repository, and which module owns what. Code, comments and user texts are in Swedish; the
[glossary](glossary.md) helps with the names.

## The repository

```
src/diarium/            the application (Python package)
  templates/            Jinja2 page templates (Swedish)
  static/               style sheet, scripts (htmx, app.js), icons, theme artwork
  content/              texts that are data: handbooks, law wiki, templates, the AI's instructions, themes, tags
demo/                   builds the demo: a made-up school with examples for every workflow (skapa.py, TESTA.md)
tests/                  pytest tests, their test data (seed_demo.py) and the end-to-end test with a real model
docs/                   this documentation, the law sources the wiki is written from, research notes
deploy/                 systemd units, example settings, Caddy example, the helpers `diarium` and `diarium-uppdatera`
pyproject.toml, uv.lock the package, its commands and the exact library versions
```

## The processes and their entry points

| Program | Entry point | Modules it mostly uses |
|---|---|---|
| Web server | `diarium.api:app` | `api`, `ui`, `auth`, `service`, `guide`, `chatt`, `backup` (schedule), `lagkallor` |
| MCP server | `diarium.mcp_server:main` | `mcp_server`, `service`, `katalog`, `godkannande`, `backup` |
| AI agent | `diarium.agent:run` | `agent` (talks only to the MCP server and the model) |
| Intake | `diarium.watch:main` | `watch`, `intake` |
| Commands | see `[project.scripts]` in `pyproject.toml` | `init`, `verifiera`, `sakerhetskopia`, `export`, `earkiv`, `konto_cli` |

## Modules

### Web

| Module | Owns |
|---|---|
| `api.py` | The FastAPI app, middleware (CSRF, security headers, receipts `X-Klart`, request context), the JSON and form API under `/api/`, the startup checks |
| `ui.py` | The HTML pages (`register_ui_routes`), login and logout, file download, the public download page, help and wiki pages, `tema.css` |
| `auth.py` | Sessions in the database, the lockout against guessing codes, reading the user from the cookie or the Bearer header |
| `handelser.py` | *Sedan sist*: what other users have done since your previous login, read from the log. Shows only some actions; never the AI's, logins, reads or chat. |
| `idag.py` | *Allt som pågår* on Idag: open requests (phase from `service.begaran_fas`, time status) and open cases, at most 10 of each. |
| `guide.py` | The fixed texts: the next step on each page, the *Väntar på dig* list, the phases and flows, receipts (`KLART`, `KLART_API`), the AI's state for a document. No AI. |
| `nasta_steg.py` | The box *Gör det här nu* at the top of a case: one question at a time with its button, for the person who has something to do there. Also the row text on Idag for confiscated items. No AI. |
| `datumformat.py` | Date formats per user |
| `soklista.py` | Search and lists: free text over all details and the documents' text, filters, sorting, paging, CSV cells |
| `statistik.py` | Aggregated statistics: bucket functions, series, and all metric queries (counts, medians, distributions) |
| `statistik_rapport.py` | A statistics page as a report (key figures, sections with chart, tables and facts) and the download formats: Excel, CSV, PDF, PowerPoint, JSON, SVG and PNG. Used by `/statistik/export` and `/eht/statistik/export` |
| `statistik_sidor.py` | The diary and EHT statistics HTML pages and exports (`/statistik`, `/statistik/export`, `/eht/statistik`, `/eht/statistik/export`). Moved out of `ui.py` 2026-11-22 |
| `diagram.py` | Server-side SVG charts (bar, line, donut), no JS; WCAG-accessible with titles and data tables |
| `beslutsvy.py` | The data for the decision page: the request, the AI's assessment, pages and masking boxes |
| `eht.py` | EHT version 2 routes: the task forms (`/eht/arenden/{id}/uppgifter/{uid}`), their effects (notify the principal, mail the governing body, measures become tasks), and the student and staff cards |
| `klagomal.py` | Klagomål till huvudmannen (skollagen 4 kap. 7–8 §§): the steps (kvitto, beredare, jäv, frågor till rektor, yttrande, underlag, beslut, besked, åtgärd), the board memo (`underlag_markdown`, saved as an upprättad handling), and the lists for the rektor and the board. Who may do which step (`STYRELSE`, `REKTOR`, `ALLA`), the state checks, and the washed copy that the governing body sees (`anonymisera`, `tvattad`, `vy`), shown only after the registrar approved it (`att_godkanna`, `godkann_tvatt`, `att_godkanna_alla`, pass 03, punkt 39) |
| `klagomal_rutter.py` | The klagomål API routes (`/api/klagomal/…`: fields, steps, questions, conflict of interest, chronology), `/klagomal/lamna` (logged in or behind the gate, 2026-12-10), verified staff `/lamna-in/klagomal`, and background washing helper `klagomal_tvatta`. Moved out of `api.py` 2026-11-22 |
| `foremal.py` | Confiscated-item documentation in Personalingången behind the gate (5 kap. 22–24 §§ skollagen, OF1–OF5, PU2 2026-12-07): `/lamna-in?val=foremal`, `POST /lamna-in/foremal/forslag` (AI drafting) and `POST /lamna-in/foremal` (creates `OMHANDERTAGANDE` case, `UPPRATTAD`/`PERSONALPORTAL` PDF with `OSL 23:2 st.2`, teacher-owned return tasks by default or principal handover/police) |
| `anteckning_portal.py` | File notes (*Tjänsteanteckning*) in Personalingången behind the gate (TA1–TA6, user decision 2026-12-07): `/lamna-in?val=anteckning`, `POST /lamna-in/anteckning/forslag` (AI analysis + missing-field detection) and `POST /lamna-in/anteckning` (creates unreviewed `UPPRATTAD`/`PERSONALPORTAL` PDF with optional link to own open case, ADMIN notice, zero-PII audit log) |
| `personal_uppgift.py` | Case tasks assigned to email-only staff behind Porten (PU1–PU6, user decision 2026-12-07): school-register staff lookup, idempotent `PERSONAL` participant linking, OSL-safe `/lamna-in/mina` *Att göra* + *Historik* queries, 1-click completion (`UPPRATTAD` return/response PDF + handler notice + auto-close for `OMHANDERTAGANDE`), and background e-mail reminders & principal escalation (`paminn`, run from `agent.py`) |
| `gdpr_radering.py` | GDPR article 17 erasure request workflow (`GDPR_RADERING`, GR1–GR6, 2026-12-06): automatic 1-month deadline and owner, incoming request PDF registration (`1.2`, 7 years, `OSL 21:7`), pre-filled statutory refusal draft from `gdpr_radering_avslag`, and 1-click reply PDF registration + e-mail + case closure |
| `eht_ai.py` | The AI fills in the student-case task forms as drafts (on request and at night); a person reviews and submits |
| `eht_utkast.py` | A report from `/anmal` waits as working material (table `anmal_utkast`, at most 24 hours) until the reporter opens the link in the e-mail and sends it, as it is or changed (2026-11-01) |
| `inlamning.py` | Lämna in (`/lamna-in`, 2026-11-19; the page is called *Personalingång* since 2026-11-20, with the parts *Lämna in* and *Hämta uppgifter*): staff without an account hand in files with a verified work e-mail; the AI judges if each file must be kept in the diary (SPARA registers it like Skapa → Filer; SPARA_INTE/OSAKER waits for the registrar), and a file that is not kept is deleted and the submitter is mailed the reason. Table `inlamning` |
| `inlamning_rutter.py` | The routes for Lämna in: the one public page `/lamna-in` (first the choice, then the pupil path from `eht.py` or the file path), the link, the chat about files `/samtal/{kod}`, and the registrar's page `/inlamningar` with its two POST routes |
| `samtal.py` | Chat with the AI assistant instead of question forms (E5): one mail with a link, then the conversation on the page. For a question about an anmälan (`/komplettera/{kod}`) and for files that were handed in (`/samtal/{kod}`). Hash-only links, names shown as [namn], limits per hour and per chat |
| `porten.py` | The gate in front of `/lamna-in` (P1–P9, docs/plan/2026-11-19_porten.md): the school e-mail is checked (domain `eht_anmal_doman`, never `elev@`), a one-time 30-minute link, a 12-hour browser session (cookie `lamna_in`, hash only). The help chat on the page moved to `porten_chatt.py` (G54); the gate, the session and `porten_rad` stay here |
| `porten_chatt.py` | Fråga AI in Personalingång (G54): the portal's tools and system prompt, field list, and answer loop; used by POST `/lamna-in/chat` |
| `tjanst.py` | Staff who need diary information for their work (TJ1–TJ12, docs/plan/2026-11-19_tjanstebehov.md): not a TF request. The level of each document from its marking (`niva`: Öppen, Behov, Elevhälsan, Spärrad for OSL 25), the one-step decision by the registrar, the principal or the student health team, the documents the person may view as page images for 7 days (no download), logging without names, and deletion a year after the decision. The AI's proposal and the selection (TJ13–TJ26: `vantar_pa_ai`, `kandidater` (names to pupils in the school register, then only the documents about them), `ai_klar` (checks the model's answer against the candidates), `urval`, `lagg_till`, `markera`, `sok`); the agent step is `agent.tjanst_forslag_once`, and the bench with the real model is `tools/tjanst_prov` |
| `tjanst_rutter.py` | The routes for `tjanst.py`: the form and *Dina begäranden* behind the gate (`/lamna-in/tjanst`, `/lamna-in/mina`, `/lamna-in/mina/visa/{id}/{handling_id}`, `/lamna-in/mina/sida/{id}/{fil_id}/{n}.png`), and `/tjanst`, `/tjanst/{id}` (with the search), `/tjanst/{id}/fil/{id}`, `POST /api/tjanst/{id}/urval`, `POST /api/tjanst/{id}/urval/{handling_id}` and `POST /api/tjanst/{id}/beslut` |
| `assistent.py` | The AI assistant's name (set by the system administrator), how it is shown ("Alba (AI)"), and the sender and signature of the assistant's mails (E6, E8) |
| `varumarke.py` | The installation's display name and uploaded logo (PNG/JPEG/WebP in `Store`), set by the system administrator and shown on the login page, account pages and header |
| `eht_vantar.py` | The student cases waiting for a person, one card per case (`grupper`), and the fifth tab on Idag (`for_idag`). The same cards on `/eht` and Idag (2026-12-22) |
| `eht_vanlig.py` | A single kränkning the reporter handles alone (skollagen 6 kap. 10 §, 2026-11-01): the next step (`kontrollera`), the warning about repetition (`andra_anmalningar`, the reporter decides), the move to the student health team and the principal (`till_elevhalsan`), and the case closing by itself when everything is there and it has stopped (`avsluta`) |
| `eht_komplettera.py` | Follow-up questions to a staff reporter of an `/anmal` report through a secure link (hashed, single-use, 14 days): the AI asks when something important is missing, or EHT asks by hand; the answer becomes an incoming document in the case (2026-10-26) The reporter's own follow-up (2026-10-26): the receipt link, reminders the day before and the day after from the agent loop (`paminn`), and the answer that pre-fills Följ upp |
| `huvudman_ansvar.py` | The board's own follow-up of a report (skollagen 6 kap. 10 a §, 4 kap. 7 §; plan `docs/plan/2026-11-15_huvudmannens_ansvar.md`): a request for an account from the principal (`begara`, task `SVAR_HUVUDMAN`), the principal's answer washed for the board (`svar_mottaget`, `tvattat`, `anonymisera`, `vantande`), the board's assessment (`bedoma`), the board's Att göra (`att_gora`), and aliases turned into names for the school (`alias_till_namn`, rule H9) |
| `eht_anonym.py` | The anonymized copy of a closed student case for the governing body and the auditor (`/elevarenden`): code replaces names, classes and contact details, the AI lists what can still identify someone, the code removes it (2026-10-25). Also the governing body's aliases per person (`huvudman_alias`: `arende_alias`, `personer`, `person_arenden`, `med_alias`, `alias_karta`) and the two-step wash for other text (`tvatta_texter`; the huvudman's own name and units, `huvudmannens_namn`, are never removed). A person approves each copy before anyone else sees it (`att_granska`, `godkann`, `GODKAND_SQL`, `Andrad`; removing more words with `dolj_lista`; pass 03, punkt 34) |
| `eht_chatt.py` | **Fråga AI** in EHT: only student-case tools (search, read metadata without free text, what waits, open EHT pages, take a case with Ja/Nej). Used for EHT, and for the principal on `/eht` pages |
| `eht_mallar.py` | The task form templates for student cases (fields, choices, validation, the document text) |
| `formulera.py` | The AI rewrites text a person wrote in a form (rubriker, beskrivningar, anteckningar, Vad begärs?); the person can switch back |
| `chatt.py` | **Fråga AI**: the prompt, the tools the chat may call with the person's rights, the Ja/Nej confirmations |
| `chatt_installningar.py` | Role-aware settings read/change tools (`las_installningar`, `andra_installning`) and accurate server-side UI/page map (`granssnitt_karta`, `sida_layout`) for **Fråga AI** and EHT chat |
| `ai_narvaro.py` | Unified AI activity presence in **Fråga AI**: role-filtered `GET /api/ai/aktivitet` feed, `data-ai-jobb` payloads and `X-Ai-Jobb` headers for background AI jobs across pages |

### The diarium itself

| Module | Owns |
|---|---|
| `db.py` | The schema, migrations, triggers, the audit log and its hash chain (`logg`, `logg_las` for READ access logging, `verifiera_kedja`), `connect`, `db_sokvag` |
| `store.py` | The content-addressed file store |
| `service.py` | The business rules: classify and review documents, cases, requests, target times, decisions, masking, disposal, disposal holds (`gallringsstopp_*`, `gallringshinder`), voiding, corrections, tags, the gallring journal, the rules that apply now (`effektivt_lage`), and `begaran_fas`: the one source for where a request (*begäran*) is in the work (samla, prova, skicka, klar, makulerad), and `utgangen` (has a point in time passed) |
| `intake.py` | Receiving bytes: e-mail parsing with attachments, text extraction from PDF and office formats, the unclassified document |
| `skolregister.py` | The school register: students (class, mentor) and staff fetched from Google Workspace (Directory API, read-only service account), unit classification (`verksamhet_for`, `ar_forskola`, `ar_forskola_arende`), plus the demo school |
| `skolregister_gallring.py` | People in the school register who have left (GR1–GR5): contact details are hidden unless a student case is open, and removed on `/gallring` when the period in the adopted plan has passed. A person in a case that is kept leaves a stub: name, last class, id |
| `skolregister_import.py` | Non-Google school register import (CSV/Excel, standard library only) and manual add/edit/deactivate for children/students (without e-mail), staff, guardians and mentors (`kalla = 'IMPORT'` / `'MANUELL'`, never overwritten by Google sync) |
| `infomentor.py` | The guardians from InfoMentor: reading the exported class list (CSV or `.xlsx`, standard library only) and importing it into the school register (the links are rebuilt, the ones added by hand are never touched) |
| `skapa.py` | The **Skapa** page's actions: registering files and file notes, filing new documents in cases |
| `ovningslage.py` | Pre-2027 practice mode (`ovningslage_pa`) and FK/trigger-safe reset of practice data (`nollstall_ovningslage`) before launch |
| `semesterlage.py` | Vacation mode and acting deputy (`franvarande_till`, `ersattare_id`): status banner, deputy task/notification/principal routing without elevating role or delegation permissions |
| `kallor.py` | The list of intake sources and their state, and the drop-off folders set in Inställningar |
| `bladdra.py` | Browsing the diarium as a tree (process, year, case), and the rules for the open diarium: what is safe to show without login, and the public PDF copy with personal data blacked out (`svart_kopia`; `publik_pdf` only after the registrar approved it: `publik_summa`, `godkann_publik`, `att_godkanna`, pass 03, punkt 10) |
| `watch.py` | The scanner folder and IMAP polling, and putting waiting delegation decisions in force (`aktivera_delegation`) |
| `ocr.py` | Page images for text recognition, and saving the recognised text as a derived file |
| `pdfkopia.py` | PDF copies of documents that are not PDF, for masking and release; the original is never changed |
| `skanning.py` | Local text recognition (Tesseract via PyMuPDF) for scanned pages: a page that lies sideways or upside down is turned upright in the copy, and an invisible text layer is put over the image, so that a scanned page can be searched, classified and masked without the AI |
| `redact.py` | Masking a PDF: each page becomes an image, and the black boxes are painted on it |
| `delegation.py` | Delegation decisions: draft, signed copy, who may decide. A decision registered before its start day waits (`VANTAR`) and `aktivera_vantande` puts it in force that day (pass 03, punkt 11–12) |
| `delegation_rutter.py` | The delegation, governing-document draft and calendar API routes (`/api/delegation/…`, `/api/styrdokument/…`, `/kalendarium.ics`, `/api/kalendarium/…`). Moved out of `api.py` 2026-11-22 |
| `klasslistor.py` | The school year's class lists as documents in the diary (KL1), and the reminder on Idag in June and July. The register itself only knows the current class |
| `kalendarium.py` | Calendar of review dates (governing documents, plan, law wiki, gallring, archive package, 2029 rules), targeted compliance reminders (conditional PUB agreement, DPIA status, municipal archive authority consultation `#arkivmyndighet`) and own events; reminders on Idag and by e-mail; .ics export |
| `styrdokument.py` | Governing documents the board adopts: templates, PDF with control code, paper or digital signature, registration, overview of what applies and what is missing; publishing and the file-server copies |
| `styrdok_arbete.py` | Styrelsens rum ([plan](../plan/2026-12-14_styrelsens_rum.md)): versions of a governing document, check-out and check-in with a time-limited lock, the differences between versions |
| `styrdok_arbete_rutter.py` | The routes of styrelsens rum: check out, check in, release, the pulse, the edit page and the version list |
| `styrelse_protokoll.py` | The board's minutes (styrelsens rum S9): the signed protocol as a handling in "Styrelseprotokoll <year>", and its paragraphs linked to governing-document decisions |
| `styrelse_arsrapport.py` | The board's annual report (styrelsens rum S10): a PDF for one year with counts only (statistics from `huvudman_statistik`, supervision, governing documents, incidents) |
| `styrdokument_rutter.py` | The public page `/styrdokument`, uploading a finished signed document, publishing the personuppgiftsbiträdesavtal and the file-server folder (2026-11-03); the DPIA screening page and `/api/behandlingar/…` (2026-12-09) |
| `dpia.py` | The school's processing activities, the DPIA screening against IMY's nine criteria, the suggestions, the dynamic documents `dpia_<id>` and the local model's DPIA draft (2026-12-09) |
| `overklagande.py` | Appeals of decisions: register, deadline check (with the two exceptions in 45 § 2 FL), reconsideration ("Ompröva beslutet"), statement, package for the court, dismissal, ruling; links between cases |
| `overklagande_rutter.py` | Pages and API routes for appeals and case links |
| `utlamning.py` | Releasing documents: the reply text, the download link (and the Hämtlänkar page: list and extend), the fee, the zip package |
| `leverans.py` | Representatives and powers of attorney, the rule for when secret documents are released (`kanslig_utlamning`), and the secure delivery steps: registered letter, receipt, ID check |
| `epost.py` | Sending the reply by SMTP, and `utskick_markering` (the mark that shows a message is the diary's own) |
| `epost_filter.py` | Pre-diary IMAP e-mail filter (`epost_ignorera` rules) and quarantine (`epost_karantan`) for automated system notices and bulk/list mail (`bedom_mejl`, `lagg_i_karantan`, `slang_karantan`, `ta_in_karantan`; EF1–EF4, 2026-12-16) |
| `konto.py` | The account rules from the user's 2026-10-12 schema: the Swedish word list, six-word passwords, scrypt hashes, one-time links and codes with their limits |
| `epostnotis.py` | E-mail when something waits for a person (their choice under Mitt konto): new items from `guide.att_gora` within a minute in one mail, only the kinds the person chose (on for everyone who has not chosen, E7), sent and signed by the AI assistant, and a reminder each working day from 07.30 about overdue items. Counts and steps only, no names or headings. Run by the schedule in `backup.py` |
| `eht_statistik.py` | The statistics page for student health (`/eht/statistik`): the period (`skala`, from–to; school years start 1 July), the legal steps in time (by task kind, `eht_mallar.SORT`), new cases per type and per period, where and how, per class, time to close. Counts only |
| `huvudman_statistik.py` | The statistics page for the governing body (`/huvudman/statistik`, ST1–ST8 in `docs/plan/2026-11-15_styrelsens_statistik.md`): what waits for the board now, reports to the huvudman and the board's follow-up, kränkande behandling in time (via `eht_statistik.berakna`), klagomål, requests (TF and GDPR), appeals and personal data incidents, the register; a summary in plain sentences (fixed texts) and the report for download. Counts, shares and days only; no split per class, gender or grade |
| `tur.py` | The guided tour (introduction) per role: the steps (page, highlighted part, heading, text), the role names, and when it starts by itself (first login, `anvandare.tur_klar_at` empty, not in Visa som). The engine is in `app.js` |
| `huvudman_hamta.py` | Suggestions for the principal organiser's details under Settings: Skolverket's open Skolenhetsregistret API, the school's web page read by the local AI (opening hours, only figures that are on the page), Brave Search if `BRAVE_API_KEY` is set. Public addresses only. Nothing is saved |
| `ihp.py` | The information management plan: template with one row per document type, drafts, AI review and changes, activation when the board's signed plan is registered |
| `katalog.py` | Loading the content folder: secrecy catalogue, plan, handbooks, templates, law wiki (with approved updates), themes |
| `lagkallor.py` | Keeping the law wiki current: downloading law texts, comparing paragraphs, AI drafts, approval |

### AI

| Module | Owns |
|---|---|
| `mcp_server.py` | The MCP server: every tool and resource the AI may use, authentication, rate limit, audit |
| `agent.py` | The AI agent's loop: OCR, proposals for documents, cases and requests, the prompts and JSON schemas. `oppen_plats`: the pages without login share the AI two at a time (`AiUpptagen` → 429, pass 03, punkt 30) |
| `godkannande.py` | The AI's requests that the system administrator approves (backups) |

### Operation

| Module | Owns |
|---|---|
| `init.py` | `diarium-init` |
| `verifiera.py` | `diarium-verifiera` |
| `backup.py` | Backup settings, jobs, the schedule thread, the page's data |
| `sakerhetskopia.py` | Copies, checks, encryption, upload, cleanup, test restore and restore (also `diarium-sakerhetskopia`), and `aterspela_journal` (redo disposals after the copy or export was made) |
| `loggtid.py` | Puts the time first on every line the services print, when they write to a file (the demo's `/tmp/diarium-*.log`); not when systemd's journal receives the output (2026-11-04) |
| `diariemapp.py` | The diarium folder on the file server (`docs/how-to/diarium-folder.md`): the desired tree from the database (`onskat_trad`), the manifest `diariemapp_fil`, the writer (`synka`: mkdir, move, put, delete with etag conditions, own files only), the nightly check (`kontroll`), the manual register and the read-in (`las_in` through `skapa.registrera_fil`), the state, `schema_tick` (run from `backup._schema_loop`, never the `jobb` table), `GET /diariemapp/vakt` for the guard, the routes and pages, and `diarium-diariemapp`. No file-server specifics |
| `diariemapp_mal.py` | The file-server target interface (`Mal`, `Post`, `Konflikt`, `Otillganglig`) and its one implementation `NextcloudMal` (WebDAV: PROPFIND Depth 1, PUT with `If-Match`/`If-None-Match` and `OC-Checksum`, MOVE with `Overwrite: F`, DELETE, MKCOL, purge of trash and old versions). The password is only sent in the Authorization header |
| `gallring.py` | The page `/gallring` (ready to cull + `#stoppade-gallring` legal holds) and `POST /api/gallring`: which documents may be culled now, and the person with delegation culls them under the board's decision. `gallra_arbetstext` also removes what is stored beside the documents: the form a document came from, and the names and texts of a case (`ARENDETS_TEXT`) when its last document is culled. It runs again when a backup is restored. A new text column on a case must be added there or in `BEHALLS` (tested) |
| `sakerhetskopia_rutter.py` | The backup API routes (`/api/sakerhetskopia/…`: settings, jobs, key, packages, uploaded exports, AI proposals). Moved out of `api.py` 2026-11-03 as the first step in splitting the large modules by area |
| `export.py` | Export and import in open formats |
| `signatur.py` | Signs copies and exports with the Ed25519 key pair in `kopia-signeringsnyckel` next to the database, and checks the signature before a restore or test restore against this server's key and the public keys in `betrodda-nycklar` (older HMAC copies with `kopia-nyckel`) |
| `earkiv.py` | The E-ARK package (whole register, a year or a period), its checks, and the official validators |
| `utdrag.py` | An extract for a period, with or without masking: the register as Excel, CSV and JSON plus the files, in a zip with MANIFEST.sha256 (or Excel only). Masked: as the public register (`v_diarium`), student cases always secret, files with secrecy masked by approved maskings or withheld |
| `konto_cli.py` | `diarium-konto` |

## Content (`src/diarium/content/`)

| Folder or file | Content |
|---|---|
| `handbok/` | The 12 handbooks for each role (snabbguide, registrar overview + 4 chapters, decision-maker, EHT, huvudman, auditor, employees) and the backup help page |
| `externa/` | Public help pages (for example how to request documents) |
| `dokument/` | Governance documents to adopt: appointments, delegation order, incident routine, impact assessment, the information management plan |
| `mallar/` | Patterns for documents' public descriptions (for example `beskrivning_anmalan_krankning.md`) |
| `wiki/` | The law wiki pages (front matter: id, title, group, legal provisions, source file, source URL, related pages) |
| `uppdrag/` | The AI's instruction pages |
| `onboarding.md`, `lathund_lamna_in.md` | The introduction for new users and the printable Personalingång quick-reference card |
| `chatt.md`, `chatt_eht.md` | System prompts for Fråga AI in the diarium and in EHT |
| `earkiv/schemas/` | The XML schemas shipped in archive packages |
| `teman.json`, `taggar.json`, `ihp_handlingstyper.json` | The 46 themes, approved tags and the 9 KlaSSa processes / 88 document types |
| `ordlista.txt` | The Swedish words a password is made of (six random words, about 1,000) |

## Tests

`tests/` has one file per area (over 230 files, over 1,670 tests). Useful ones to know:

| File | Checks |
|---|---|
| `conftest.py` | Replaces the language model, the law text downloads and the SPARQL queries in all tests |
| `seed_demo.py` | Not a test: makes the diarium that the tests use |
| `test_mcp.py` | The exact list of AI tools |
| `test_docs.py` | That every route, command, environment variable and AI tool is in the reference documentation |
| `test_klickbarhet.py`, `test_knappar.py` | The UI rules: every button works, one primary button per form |
| `e2e_real_llm.py` | An end-to-end run with a real model (run by hand) |
