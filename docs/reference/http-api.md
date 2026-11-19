# Web routes

This is every route of the web server (`diarium.api:app`): the pages people open, and the API that the pages and
other clients call. The test `tests/test_docs.py` fails if a route is missing here.

The Swedish words in the paths are explained in the [glossary](glossary.md). Who may do what is explained in
[Roles and permissions](roles.md).

## How to call the API

**Authentication.** Two ways:

- **The browser:** `POST /inlogg` with the form field `token` (the login code) gives a session cookie `token`
  (HttpOnly, SameSite=Strict, `Secure` with `DIARIUM_HTTPS=1`) and a cookie `csrf`.
- **API clients:** the header `Authorization: Bearer <login code>`. The client then acts as that user. Wrong codes
  count toward the same lockout as the login page.

**CSRF.** A request that changes something (`POST`, `PUT`, `PATCH`, `DELETE`) with the session cookie must send the
value of the `csrf` cookie, in the header `X-CSRF` or the form field `csrf`. Requests with `Authorization: Bearer`,
and the routes `/inlogg`, `/inlogg/…`, `/glomt`, `/aktivering/…` and `/hamta/…`, do not need it.

**Step-up.** A program that decides must confirm it with its own login code: the form field `step_up`, or the
header `X-Step-Up`. In the web the person confirms the decision with a popup instead (2026-10-12), because the
password already proved who they were at login.

**Bodies.** Most routes take form data (`application/x-www-form-urlencoded` or `multipart/form-data` for files).
Some also take JSON. `PUT /api/installningar` takes a JSON object.

**Responses.**

- Errors are JSON: `{"detail": "<Swedish message>"}` with status `400` (wrong input), `401` (not logged in),
  `403` (not allowed), `404`, `409` (conflict, for example the case is closed) or `413` (file too large).
  The header `X-Fel-Falt` names the form field that is wrong, when there is one.
- A successful change often has the header `X-Klart` with the receipt text (URL-encoded) that the page shows.
- Routes called by the pages answer with htmx headers (`HX-Redirect`, `HX-Trigger`, `HX-Refresh`) or with an HTML
  fragment when the request has the header `HX-Request`.
- Pages are `text/html`. All responses except `/static/` have `Cache-Control: no-store`.

**Example.** Search as an API client:

```bash
curl -s -H "Authorization: Bearer $KOD" "https://diarium.skolan.se/api/sok?q=protokoll"
```

**Public routes.** Without login: `/inlogg`, `/inlogg/…`, `/glomt`, `/aktivering/…`, `/hamta/…`, `/oppet…` (when the open diarium is on), `/hjalp`, `/hjalp/externa/…`, `/tema.css`, `/tema-bild/…`, `/static/…`,
`/favicon.ico`. Only `/hamta/…`, `/aktivering/…`, `/oppet…` (if used), `/static/…`, `/tema.css` and the public help need to be reachable from the internet.

**Static files** are served from `/static/` (style sheet, scripts, icons, theme artwork).

## Pages

| Method | Path | Who | Does |
|---|---|---|---|
| `GET` | `/` | logged in | Idag: to do now, ongoing processes, since last time, and documents to review (the auditor sees the log) |
| `GET` | `/halsa` | anyone (no login) | Health check for monitoring: JSON `{"status": "ok"\|"fel", "delar": {"tjansten", "databasen", "jobben", "ai", "ai_agent"}}`, only `ok` or `fel` per part, no details. `ai_agent` is `fel` when the AI support has not checked in for ten minutes (`ai_puls`). `503` when the database does not answer, otherwise `200`. `jobben` is `fel` when the latest job failed or the backup schedule has not run for five minutes; `ai` is `fel` when the local model does not answer `/health` within 2 s |
| `GET` | `/hamtlankar` | ADMIN, BESLUTSFATTARE | Download links: a list of all links (active first, inactive kept for reactivation and statistics), what is in it, how many times it was downloaded, days left; extend days or downloads |
| `GET` | `/sedan-sist` | logged in | Since last time: all notices and what other users have done since your previous login |
| `GET` | `/arenden/{id}` | logged in (REVISOR reads) | A case. For a student case the diarium shows number, heading, status and documents only; the principal gets a link to EHT |
| `GET` | `/eht` | EHT, BESLUTSFATTARE | The EHT portal: tasks waiting for you, student cases nobody has taken (*Jag tar ärendet*), a form for a new student case, and the list of student cases. Search in the list with `q` (free text: case number, title or a participant's name), `typ` (a code from `ELEVARENDE_TYPER`), `status` (`oppen` by default, `avslutad` or `alla`), `ar` (four digits: the year the case was opened) `ansvarig` (a user id) and `klass` (cases where a student in that class takes part; the class buttons browse with `status=alla&klass=…`). Each row shows the students in the case. The old `?visa=alla` still means `alla` |
| `GET` | `/eht/arenden/{id}` | EHT, BESLUTSFATTARE | A student case in EHT: tasks, owner and deadline, participants, files and notes, and closing with a written result. 404 for a case that is not a student case |
| `GET` | `/eht/filer/{fil_id}` | EHT, BESLUTSFATTARE | A file in a student case (logged). 404 for any other file |
| `GET` | `/begaran` | logged in | Redirects (303) to `/sok?visa=arenden&typ=begaran`. Open requests are on Idag; new ones are registered in Skapa |
| `GET` | `/begaran/{id}` | ADMIN, BESLUTSFATTARE | A request, with the next step |
| `GET` | `/beslut` | logged in | Redirects (303) to Idag. The list of requests to decide is on Idag |
| `GET` | `/beslut/{id}` | ADMIN, BESLUTSFATTARE | The decision page for one request. Redirects to `/begaran/{id}` if it does not wait for a decision |
| `GET` | `/diarieutdrag.csv` | ADMIN | Registry extract for the public, as CSV (secret fields left out) |
| `GET` | `/favicon.ico` | public | The icon |
| `GET` | `/filer/{fil_id}` | logged in (REVISOR reads) | Download a file (files from senders are never shown inline as HTML or SVG) |
| `GET` | `/filer/{fil_id}/sida/{n}.png` | ADMIN, BESLUTSFATTARE | A PDF page as an image (for masking). Optional `?skala=2` renders the page twice as sharp (150 to 600 dpi, at most 5000 px); an invalid scale gives 400. The access check comes first, so a role without access gets the same answer as before |
| `GET` | `/hamta/{token}` | public (the link) | The public download page for a released decision (opening it does not count as a download) |
| `POST` | `/hamta/{token}` | public (the link) | Download the released documents (counts as one use); refused (410) if the request has become sensitive since the link was made |
| `GET` | `/handlingar/{id}` | logged in (REVISOR reads) | A document |
| `GET` | `/handlingar/{id}/ai-lage` | ADMIN, BESLUTSFATTARE | The AI's state for a document (polled while it works) |
| `GET` | `/begaran/{id}/ai-lage` | Logged in | Whether the AI has finished searching for a request (polled every 5 s; `HX-Refresh` when done, else 204) |
| `GET` | `/hjalp` | public | Help: handbooks, templates, public pages |
| `GET` | `/hjalp/{mapp}/{namn}` | public (externa), otherwise logged in | A help page |
| `GET` | `/inlogg` | public | The login page |
| `POST` | `/inlogg` | public | Log in with a login code. After login (also after step two and the demo login) the person goes to the page they tried to open while logged out (cookie `efter_inlogg`, set by the redirect to `/inlogg`, only a same-site path without `?` or `//`, 30 minutes), otherwise to `/` |
| `POST` | `/inlogg/demo` | public (demo mode only) | One-click login (only with DIARIUM_DEMO=1) |
| `GET` | `/aktivering/{varde}` | public | The one-time link page: only a button. Opening the link does nothing, because mail programs may open links |
| `POST` | `/aktivering/{varde}` | public | The click: shows the new password once, or confirms an e-mail address. Never cached, no referrer, no third-party assets. On an account that is not active yet it also sets the httponly cookie `forsta_inlogg` (path `/inlogg`, 30 minutes): the first login in this browser skips the code |
| `GET` | `/inlogg/kod` | public | Login step two: the code field. Every password login needs it (two-factor, IMY), except the first login within 30 minutes after the activation link on an account that is not active yet |
| `POST` | `/inlogg/kod` | public | The code from the mail. Right code starts the session; ten wrong codes kill the step |
| `POST` | `/inlogg/kod/ny` | public | A new mail with code and link, at most five per hour per account |
| `GET` | `/inlogg/lank/{varde}` | public | The login link from the mail: only a button |
| `POST` | `/inlogg/lank/{varde}` | public | The click: logs in, but only in the browser where the password was typed |
| `GET` | `/glomt` | public | Forgotten password: the e-mail form |
| `POST` | `/glomt` | public | Send a link for a new password to an ordinary user. Nothing changes until the link is used. The answer is always the same, so nobody can list the addresses in the diary |
| `GET` | `/epost-verifiera` | logged in | Confirm the e-mail addresses: only the next step is shown |
| `POST` | `/epost-verifiera/skicka` | logged in | Send code and link to one of the addresses. Without an SMTP server the code is shown on the screen |
| `POST` | `/epost-verifiera/kod` | logged in | The code from the mail. Ten wrong attempts kill the code |
| `GET` | `/installningar` | ADMIN | Settings |
| `GET` | `/installningar/ihp` | ADMIN | The information management plan |
| `GET` | `/installningar/ihp/ai/{jid}` | ADMIN | The AI's state while it reviews or changes the plan |
| `GET` | `/installningar/styrdokument` | ADMIN | Governing documents: what applies, what awaits signing, what is missing |
| `GET` | `/installningar/styrdokument/{nyckel}` | ADMIN, BESLUTSFATTARE (only `plan_krankande`) | One governing document: state, text and signing |
| `GET` | `/kalendarium` | ADMIN, BESLUTSFATTARE | Calendar: reviews of governing documents, the plan and contracts, law wiki checks, gallring, own events |
| `GET` | `/installningar/lagwiki` | ADMIN | Law wiki updates |
| `GET` | `/installningar/lagwiki/lage` | ADMIN | The state of a running law text check |
| `GET` | `/logg/verifiera` | REVISOR | Check the log (page) |
| `GET` | `/loggut` | public | Log out |
| `GET` | `/mitt-konto` | logged in | My account |
| `GET` | `/sa-arbetar-vi` | logged in | How we work (the flows) |
| `GET` | `/sakerhetskopia` | SYSADMIN | Backups |
| `GET` | `/sakerhetskopia/jobb/{id}` | SYSADMIN | The state of a backup job |
| `GET` | `/sakerhetskopia/ladda-ner` | SYSADMIN | Download an export, archive package or extract (`utdrag-…zip` or `.xlsx`, as is). Logged |
| `GET` | `/skapa` | ADMIN, BESLUTSFATTARE | Skapa: register new documents and file them |
| `GET` | `/sok` | logged in (REVISOR reads) | Search documents and cases |
| `GET` | `/sok.csv` | logged in (REVISOR reads) | The search result as CSV (logged) |
| `GET` | `/statistik` | REVISOR, BESLUTSFATTARE, SYSADMIN | Aggregated statistics and charts (no personal data). Query: `skala` (vecka/manad/kvartal/lasar/ar), `fran`, `till` (ISO dates) |
| `GET` | `/statistik/export` | REVISOR, BESLUTSFATTARE, SYSADMIN | Download everything the page shows for the same selection: key figures, every section with its chart and tables (`statistik_rapport.py`). Query: `format` (xlsx: one sheet per section with the chart; csv; pdf; pptx: one slide per section; json: the report plus the raw measures under `matt`; svg/png: all charts in one image), `skala`, `fran`, `till`. Unknown format: 400 |
| `GET` | `/granskning` | REVISOR | Stickprov-granskning: drag ett slumpmässigt stickprov av handlingar för granskning, en handling i taget. Query: `fran`, `till`, `antal`, `process`, `seed`, `nr` (vilken handling; utan nr den första som inte är bedömd) |
| `POST` | `/granskning/spara` | REVISOR | Spara granskningsbedömning som audit_logg-rader. Leder till nästa handling i samma stickprov (`HX-Redirect`, annars 303) |
| `GET` | `/gallring` | ADMIN, BESLUTSFATTARE | Documents that may be culled now (retention passed, seven years, not in an open request, not restricted), and culls done |
| `POST` | `/api/gallring` | ADMIN, BESLUTSFATTARE with delegation (`kan_besluta`) | Cull the chosen documents (`handling_id` repeated, `bekraftar=1`, step-up for programs). Needs the signed board decision `beslut_gallring`; saves a `beslut` row (typ `GALLRING`) and calls `service.gallra` |
| `GET` | `/granskning/export` | REVISOR | Exportera granskningsrapport som CSV |
| `GET` | `/bladdra` | logged in (REVISOR reads) | Browse the diarium as a tree: process → year → case → documents. Query: `process`, `ar`, `tagg` (repeatable), `q` |
| `GET` | `/oppet` | public (when `portal` is `pa`) | The open diarium: same tree and search, only reviewed public documents with tested secrecy, masked versions only. The search does not look in document text (a hit would reveal that a name is in a document). 404 when off |
| `GET` | `/oppet/handlingar/{id}` | public (when on) | A document in the open diarium: register details without sender or recipient, and its public PDFs |
| `GET` | `/oppet/arenden/{id}` | public (when on) | A case in the open diarium with its visible documents and the number that are not shown |
| `GET` | `/oppet/filer/{fil_id}` | public (when on) | A PDF that the open diarium allows: the masked version from a TF decision, or the PDF of an unmarked document. Always a rasterised copy with names, e-mail addresses, phone numbers, personal identity numbers and the letter header values blacked out (`bladdra.publik_pdf`); 404 when that cannot be done (for example a scan without text). The file name is `handling-<diarienummer>-<id>.pdf` |
| `GET` | `/anmal` | public (unless `eht_anmalan` = `av`); meant for the staff intranet only (2026-10-26) | Form for staff to report abusive treatment of a student, or worry about a student, without logging in |
| `POST` | `/anmal` | public (unless `eht_anmalan` = `av`) | Step 1 (user decision 2026-11-01): the form is checked (`eht.anmal_las`) and saved as working material in `anmal_utkast` (`eht_utkast.skapa`, at most 24 hours). The reporter gets the e-mail "Bekräfta din anmälan" with only a link to `/anmal/bekrafta/{token}`. Nothing becomes a document yet. Form fields (staff only, 2026-10-26): `vad` (what happened, own words, required), `allvar` (what it is, a key in `eht.ANMAL_ALLVAR`, required, 2026-11-01: `ENSTAKA` a single kränkning the reporter handles alone, `ALLVARLIG`, `UPPREPAD`, `PERSONAL`, `VET_INTE`, `ANNAT`), `epost` (the reporter's work e-mail, required; with the setting `eht_anmal_doman` only addresses on that domain), `lost` (has it stopped? one of `eht.ANMAL_LOST`, required), `uppfoljning` (the date the reporter follows up, required unless `lost` is `eht.UPPHORT`; after today and within 120 days), and the optional `hur` (one of `eht.ANMAL_HUR`) and `samtal`. Hidden honeypot field, max 5 per IP per hour, no CSRF check. 400 with the form on errors, 503 when the e-mail cannot be sent, otherwise a page that asks the reporter to open the link |
| `GET` | `/anmal/bekrafta/{token}` | public | The link in the e-mail: the form filled in as the reporter left it, with "Din e-postadress är verifierad", the verified address (not editable) and a search in the school register for students and staff (`/anmal/bekrafta/{token}/personer`). 404 for an unknown, used or expired (24 hours) link. `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, `noindex` |
| `POST` | `/anmal/bekrafta/{token}` | public | Step 2: the reporter sends from the link, as it was or changed (same fields as `/anmal` without `epost`, and `person_id` for each chosen person, max 20). The link works once (the draft row is deleted). The report becomes an incoming document (channel `WEBB`, no names in its description) with the reporter's words verbatim, in a new student case "Anmälan till elevhälsan" without an owner. Chosen persons and full names found in the school register become participants, one case per student with the document linked into each. `anmalan_data` keeps `epost`, `anmalare`, `lost`, `uppfoljning`, `allvar_val`, `allvar`/`allvar_av` and `spar`. `allvar` `ENSTAKA` (`spar` `ANMALAREN`, `eht_vanlig.py`): no notice to EHT or the principal; the AI asks the reporter for what is missing (at most twice), the reporter is asked about repetition when the student is in another kränkning report the same school year, and the case closes by itself when everything is there and it has stopped. Everything else: EHT and the principal get a notice in the app; only EHT gets the e-mail "Ny anmälan" (no names). After the response the AI sorts the report in the background (`eht_ai.sortera_anmalan`; at night `sortera_alla` retries). The e-mail receipt (`eht.anmal_kvitto`) is always sent, with all case numbers and no names; when it has not stopped it also has the follow-up link (`eht_komplettera.skapa_uppfoljning`). 400 with the form on errors, 404 like the page. No CSRF check |
| `GET` | `/anmal/bekrafta/{token}/personer` | public, with a valid link | Search hits for the reporter (htmx): `q` (at least 2 characters, students and staff by name or class, max 15) or `klass` (the students in a class, max 60). Only active persons. 404 without a valid link, so the register cannot be searched without a verified e-mail |
| `GET` | `/lamna-in` | public (unless `lamna_in` = `av`) | Lämna in (docs/plan/2026-11-19_lamna_in.md): the form where staff without an account hand in files for the diary, with the same drop zone and file list as Skapa → Filer, and the fold-out *Lathund för lärare* (`details#lathund`, open with `?lathund=1`; text from `content/lathund_lamna_in.md`, which is also the AI's instruction) |
| `GET` | `/lamna-in/lathund.pdf` | public (unless `lamna_in` = `av`) | The same lathund as a PDF, made from `content/lathund_lamna_in.md` |
| `POST` | `/lamna-in` | public (unless `lamna_in` = `av`) | Step 1: multipart fields `filer` (1–50 files, at most `DIARIUM_MAX_FIL` each and 200 MB together), `vad` (what it is, required, max 1000), `riktning` (`INKOMMEN` or `UPPRATTAD`, required), `kanal` (how it came to the school, a key in `skapa.KANALER_IN`, required for `INKOMMEN`) and `datum` (optional, YYYY-MM-DD, not in the future), as in Skapa → Filer and `epost` (the work e-mail, required; with `eht_anmal_doman` only that domain). The files are saved as `UTKAST` rows in `inlamning` (not in the file store) and the person gets the e-mail "Bekräfta att du lämnar in" with only a link. Honeypot field, max 10 per IP per hour, no CSRF check. 400 with the form on errors, 413 for a too large file, 503 when the e-mail cannot be sent. In the demo without an e-mail server the link is shown on the page (S6) |
| `GET` | `/lamna-in/bekrafta/{token}` | public | The link in the e-mail: the files, the verified address and the button *Lämna in*. 404 for an unknown, used or expired (24 hours) link. `no-referrer`, `no-store`, `noindex` |
| `POST` | `/lamna-in/bekrafta/{token}` | public | Step 2: the files wait for the AI (`VANTAR_AI`); after the response the AI judges each one (`inlamning.bedom`; the agent loop retries with `inlamning.vantande`). `SPARA`: registered as a new document like Skapa → Filer, with the chosen `kanal` and `datum` (rows without a channel: `INLAMNING`); what the person wrote becomes `handling.inlamning`, a hint to the AI. `SPARA_INTE` or `OSAKER`: the registrar decides on `/inlamningar`. The link works once. No CSRF check |
| `GET` | `/inlamningar` | ADMIN, BESLUTSFATTARE | The files from `/lamna-in` to decide on: the AI's proposal and reason, what the person wrote, the start of the text, and the buttons *Spara inte, och mejla skälet* and *Diarieför ändå*. Also files the AI has not judged within 15 minutes. Then the latest decisions |
| `GET` | `/inlamningar/{id}/fil` | ADMIN, BESLUTSFATTARE | The handed-in file while it waits for a decision, always as a download (`attachment`, `nosniff`). 404 when it is decided |
| `POST` | `/api/inlamningar/{id}/diarifor` | ADMIN, BESLUTSFATTARE | Register the file anyway as a new document (like Skapa → Filer). A file that is already in the diary is not registered again (`fanns`). 404 unknown, 409 already decided |
| `POST` | `/api/inlamningar/{id}/avvisa` | ADMIN, BESLUTSFATTARE | The file is not kept: field `skal` (required, max 1000; 400 with `X-Fel-Falt: skal`) is mailed to the person ("Filen sparas inte i diariet", with the file name, the reason and the link to the lathund, nothing from the file). The file and the person's text are deleted at once; the row (no content) after 90 days. The audit row has no name or address. 404 unknown, 409 already decided |
| `GET` | `/styrdokument` | public | The governing documents in force (2026-11-03: all are public). A personuppgiftsbiträdesavtal is listed without a file unless published; logged-in diary users get a link to the handling |
| `GET` | `/styrdokument/{nyckel}` | public | One governing document in force: the signed text. 404 for a draft, a missing document or an unpublished one |
| `GET` | `/styrdokument/{nyckel}/fil` | public | The signed file as registered (PDF and images inline, Word as a download). Same 404 rules |
| `GET` | `/plan-mot-krankande-behandling` | public | The school's plan against abusive treatment in force (styrdokument `plan_krankande`, 6 kap. 8 § skollagen, 2026-11-01): the signed text and when it was adopted. Linked from `/anmal` and `/eht`. Without a plan: the same page says it is missing |
| `GET` | `/oppet/begar` | public (when on) | Form to request documents. Query: `handling` or `arende` prefills the text |
| `POST` | `/oppet/begar` | public (when on) | Registers a TF request with channel `WEBB` (name optional; e-mail needed for EPOST, an address for PAPPER/REKOMMENDERAT). A hidden honeypot field and max 5 per IP per hour. 400 with the form on errors, otherwise a receipt page with the case number. No CSRF check |
| `GET` | `/ihp` | logged in | The current information management plan (IHP), read only |
| `GET` | `/tema.css` | public | The theme style sheet |
| `GET` | `/tema-bild/{namn}` | public | The theme image without movement (work pages). The moving image is only on the login page |
| `GET` | `/wiki` | public | Law wiki: pages or search |
| `GET` | `/wiki/{id}` | public | A law wiki page |

## Documents, files and search

| Method | Path | Who | Does |
|---|---|---|---|
| `POST` | `/api/granska` | ADMIN, BESLUTSFATTARE | Approve documents' details without opening them (`handling_ids`). A document that has to be opened first is left unapproved (`service.godkann_hinder`): the AI raised an alarm and secrecy is not assessed yet, or the process is missing. `409` when none could be approved; otherwise `{"granskade": n}`, with `"kvar": m` when some were left |
| `POST` | `/api/handlingar/{id}` | ADMIN | Save a document's details. `upprattad_av`: who at the school wrote a document with direction `UPPRATTAD`. With `?godkann=1` the document is also approved, unless the process is missing (needs `utan_process=1`) or the AI raised an alarm and secrecy is not assessed yet (needs `jag_har_provat=1`); `bekrafta=utan_process,jag_har_provat` makes both choices. Each choice is logged |
| `POST` | `/api/handlingar/{id}/arende` | ADMIN, BESLUTSFATTARE | File a document in an existing case |
| `POST` | `/api/handlingar/{id}/chatt-andring` | ADMIN | Save a change that the chat proposed and the person accepted |
| `POST` | `/api/handlingar/{id}/makulera` | ADMIN | Void a registration |
| `POST` | `/api/handlingar/{id}/begransa` | ADMIN, BESLUTSFATTARE | Restrict processing (GDPR article 18, `skal` required), or lift the restriction (`upphor=1`) |
| `POST` | `/api/handlingar/{id}/sekretess-forslag` | ADMIN, BESLUTSFATTARE | Ask the AI to reclassify the document and review confidentiality |
| `GET` | `/api/handlingar/{id}/sekretess-status` | ADMIN, BESLUTSFATTARE | Get the current confidentiality review status (HTML fragment for htmx) |
| `POST` | `/api/arenden/{id}/sekretess-forslag` | ADMIN, BESLUTSFATTARE | Ask the AI to propose confidentiality for all documents in the case now |
| `POST` | `/api/handlingar/{id}/sekretess-kontroll` | ADMIN | A person changes the confidentiality: fields `skal` (reason), `sekretess_lagrum`, `sekretess_falt`. The AI checks the change and returns an HTML fragment with its answer and a save button. Saving the document then needs `sekretess_kontroll_id` (same values, same person, unused, at most 60 minutes old) |
| `POST` | `/api/formulera` | logged in, not REVISOR | The AI rewrites a text the person wrote in a form. Fields `falt` (`beskrivning`, `anteckning_rubrik`, `arende_rubrik`, `anteckning`, `begaran`, `overvaganden`, `makulering`), `text`, optional `sammanhang` and `handling_id`. Returns JSON `{"text": ...}`, or `null` when the text is fine or the AI does not answer. Nothing is saved |
| `POST` | `/api/begaran/{id}/overvaganden` | ADMIN, BESLUTSFATTARE | The AI drafts the school's considerations (Skolans överväganden) for the decision, from the assessment of each handling. Returns JSON `{"text": ...}`, `null` when everything is released or the AI does not answer. Nothing is saved |
| `GET` | `/api/idag` | ADMIN, BESLUTSFATTARE | Unreviewed documents and open requests with target times (JSON) |
| `POST` | `/api/maskning` | ADMIN, BESLUTSFATTARE | Add masking boxes (a text, or a drawn box) |
| `POST` | `/api/maskning/{id}/ta-bort` | ADMIN, BESLUTSFATTARE | Remove a masking box before the decision |
| `POST` | `/api/maskningar/{id}/godkann` | ADMIN, BESLUTSFATTARE | Approve a masking (delegation and step-up) |
| `POST` | `/api/rattelser/{id}/avsla` | ADMIN | Reject a correction proposal |
| `POST` | `/api/rattelser/{id}/godkann` | ADMIN | Approve a correction proposal |
| `POST` | `/api/skapa/anteckning` | ADMIN, BESLUTSFATTARE | Write a file note (becomes a drawn-up PDF document) |
| `POST` | `/api/skapa/filer` | ADMIN, BESLUTSFATTARE | Register files (up to 50) as new documents |
| `GET` | `/api/sok` | ADMIN, BESLUTSFATTARE | Search documents (JSON) |
| `GET` | `/api/taggar` | logged in | List tags |
| `POST` | `/api/taggar/{id}/avsla` | ADMIN | Reject a proposed tag |
| `POST` | `/api/taggar/{id}/godkann` | ADMIN | Approve a proposed tag. It is put on the documents the AI proposed it for (not gallrade or makulerade); the answer says how many (`handlingar`) |
| `POST` | `/api/upload` | ADMIN, BESLUTSFATTARE | Upload one file (drag and drop) |

## Cases

| Method | Path | Who | Does |
|---|---|---|---|
| `POST` | `/api/arenden` | ADMIN, BESLUTSFATTARE, EHT | Create a case, optionally with a document. Field `typ`: a code from `ARENDE_TYPER` (default `ARENDE`, shown as Allmän). EHT creates only student cases, without a document. A student case created by EHT or the principal gets them as owner and its fixed tasks, and redirects to `/eht/arenden/{id}`. Each `person_id` (repeatable, at most 30) becomes a participant from the school register. For a student case created by EHT or the principal (2026-10-25): `allvar` (KRANKNING only, one of `eht_mallar.ALLVAR`, 400 otherwise) says what the kränkning concerns, and `larm` (empty, or one of `eht.LARM_SKAL`, 400 otherwise) raises an alarm. The principal gets a notice in the app and an e-mail that says only "En kränkning har anmälts" and the link (`eht.folj_lagen`, once per incident) only when the law requires it: a serious or repeated kränkning, or one by staff (skollagen 6 kap. 10 §); then the task Anmäl till huvudmannen is added too. An alarm always notifies the principal ("Larm: …") and the governing body (a `LARM` row in `huvudman_anmalan`, mail with only a link). For `KLAGOMAL` and `KLAGOMAL_SKOLA`: `omrade` (empty, or a key in `service.OMRADEN`; 400 with `X-Fel-Falt: omrade` otherwise) says what the complaint concerns (K11). `KLAGOMAL` starts the board's process and notifies the board; `KLAGOMAL_SKOLA` makes the principal the owner and adds the tasks `SKOLA_BEKRAFTA` and `SKOLA_SVARA` (K9), and the board is not told (K7) |
| `POST` | `/api/arenden/{aid}/ta-bort-handling` | ADMIN, BESLUTSFATTARE | Take a document out of a case |
| `GET` | `/huvudman/personer` | HUVUDMAN | The persons in the cases the governing body sees, as aliases (`Elev 17`, `Personal 4`; table `huvudman_alias`), with the number of cases, most cases first. Never names. Only persons that are linked to the school register |
| `GET` | `/huvudman/personer/{alias}` | HUVUDMAN | The cases one alias is in (`elev-17`): case number, kind, the person's part, dates, state, and links to what the role may open (the anonymized student case, the klagomål, the reports to the governing body). Never the heading. Logged (`READ`, `huvudman_alias`). `404` for an unknown alias |
| `GET` | `/huvudman/statistik` | HUVUDMAN, ADMIN, SYSADMIN | Statistics for the governing body, most important first: an overview (key figures with small charts, plain sentences and a comparison table), kränkande behandling, klagomål (to the huvudman and to the school, per area), absence and alarms, the board's follow-up, personal data incidents (IMY within 72 hours), requests for public documents and register extracts. Each part is collapsible and has a chart of the last 12 periods against the year before. `?skala=` (`manad` default, `vecka`, `ar`, `intervall`) and `period=` (`2026-03`, `2026-W10`, `2026`; a bad or future value gives the current period). `skala=intervall` with `fran=` and `till=` (ISO dates, own dates such as board meeting to board meeting, ST14): compared with as many days just before and the same dates a year earlier; `till` after today becomes today, reversed dates are swapped, at most five years, bad dates give the current month. A date before 2000 (`fran`, `till` or `period`) counts as a bad date. For own dates the charts show fewer windows for long ranges, and the labels have the year when they cover more than one year; when the same dates a year earlier are the period before or overlap the range, the year-earlier column is not shown. Every figure is compared with the previous period and the same period one year earlier; a running period is compared over as many days. "Klart inom tidsfristen" is the share of steps with a deadline done in time. Counts only, no names (`huvudman_statistik.py`). Other roles `403` |
| `GET` | `/huvudman/statistik/export` | HUVUDMAN, ADMIN, SYSADMIN | Download everything `/huvudman/statistik` shows for the same query: `?format=pptx` (for the board meeting), `pdf`, `xlsx`, `csv`, `json`, `svg`, `png`. File name `styrelsen-statistik-<period>.<format>` (own dates: `<fran>_<till>`). `400` for an unknown format |
| `GET` | `/huvudman/sok` | HUVUDMAN, ADMIN, SYSADMIN | Search for the governing body: only what the board already sees (reports and alarms, klagomål to the huvudman, student cases, personal data incidents), with the same washed text and aliases. `?q=` (words, all must match), `sort=` (`huvudman_ansvar.SOK_SORTER`), `ar=` (year), `lage=` (`oppna`/`avslutade`); unknown values are ignored. No documents, no names (M10, `huvudman_ansvar.sok`). Other roles `403` |
| `GET` | `/klagomal` | HUVUDMAN, ADMIN, SYSADMIN | The board's list of klagomål: case number, what it is about, when it came in, the next step and the decision. For HUVUDMAN the heading and text are the washed copy (`klagomal.anonym`), with the persons as aliases; text that is not checked yet shows as "Texten kontrolleras innan den visas." and is washed in the background |
| `GET` | `/klagomal/{arende_id}` | HUVUDMAN, ADMIN, SYSADMIN | One klagomål for the board: the steps, jäv, the questions to the rektor and the decision. For HUVUDMAN everything is anonymized (plan `docs/plan/2026-11-12_huvudmannen_anonymt.md`): free text is washed in two steps (code replaces names with aliases, the AI lists what can still identify someone, code removes it), text that is not checked yet is not shown, how to reach the complainant is never shown, and no documents can be opened except the board memo |
| `GET` | `/klagomal/{arende_id}/fil/{fil_id}` | HUVUDMAN | Read the board memo of the klagomål, and only when it was built from the washed text (`klagomal.underlag_anonymt`). `404` for every other file, also the other documents in the klagomål: they are in clear text. Each read is logged (`READ`, `fil`) |
| `POST` | `/api/klagomal/{arende_id}/falt` | ADMIN, BESLUTSFATTARE, HUVUDMAN | Save what the klagomål is about (vad, enhet, årskurs, kanal, kontakt; ADMIN and BESLUTSFATTARE only, `403` for HUVUDMAN, who sees the text washed and must not save it over the original). `beredare_id` (who prepares it; an active user with a role in `klagomal.BEREDARE_ROLLER`) and `yttrande_senast` are the board's fields: ADMIN and HUVUDMAN only (`403` for BESLUTSFATTARE). All klagomål routes: `404` when the case is not a KLAGOMAL, `409` when the case is closed, `400` with `X-Fel-Falt` for a bad field. Free text and names are never written to the audit log |
| `POST` | `/api/klagomal/{arende_id}/steg` | ADMIN, BESLUTSFATTARE, HUVUDMAN | One step in the process: `steg=kvittera\|jav_kontrollera\|begar_yttrande\|yttrande\|underlag\|beslut\|aterkoppling\|atgardad\|atgard_bedomd`. The board's steps (`jav_kontrollera`, `begar_yttrande`, `underlag`, `beslut`, `atgard_bedomd`) are ADMIN and HUVUDMAN only: the principal does not decide a complaint about the principal's own school. Each step is done once and in order (`409` otherwise): `yttrande` after `begar_yttrande`, `aterkoppling` after `beslut`, `atgardad` only after a `BRIST`. `underlag` writes the board memo as an upprättad handling in the case (an earlier memo stays); it is built from the washed text, and answers `409` while the AI has not checked the text. `yttrande` needs `yttrande_text` or at least one answered question (K1). `beslut` needs `beslut_typ=INGA_BRISTER\|BRIST`, `beslutsform=SAMMANTRADE\|DELEGATION` (optional `protokoll`), and for BRIST a `beslut_motivering` and an `atgard_senast` date that is today or later (K3, K4); it can be changed until `aterkoppling`, then it is locked. `aterkoppling` also saves the decision as an upprättad handling (`klagomal.beslut_handling`). `atgardad` needs `atgard_text` (what the school did). `atgard_bedomd` (the board judges the report, skollagen 4 kap. 7 §) comes after `atgardad` and needs `bedomning=RACKER\|RACKER_INTE`; RACKER_INTE needs `atgard_kommentar` and gives the step back to the rektor (`atgardad_at` is cleared, K2); a BRIST is not closed before RACKER. `yttrande`, `atgardad` and a new klagomål give the board a notice and a link-only mail |
| `POST` | `/api/klagomal/{arende_id}/fraga` | ADMIN, HUVUDMAN | Add a question from the board to the rektor. Lettered a, b, c …; a letter is never used twice at the same time |
| `POST` | `/api/klagomal/{arende_id}/fraga/{fraga_id}/svar` | ADMIN, BESLUTSFATTARE | The rektor's answer to one question (`404` for an unknown question). Not for HUVUDMAN: the board does not write the rektor's answers |
| `POST` | `/api/klagomal/{arende_id}/fraga/{fraga_id}/ta-bort` | ADMIN, HUVUDMAN | Remove a question (`404` for an unknown question) |
| `POST` | `/api/klagomal/{arende_id}/jav` | ADMIN, HUVUDMAN | Note that a board member does not take part in preparing or deciding the case, and why. Marks jäv as checked |
| `POST` | `/api/klagomal/{arende_id}/jav/{index}/ta-bort` | ADMIN, HUVUDMAN | Remove a jäv note (`404` when the index does not exist) |
| `POST` | `/api/klagomal/{arende_id}/handelse` | ADMIN, BESLUTSFATTARE, HUVUDMAN | Add one line to the chronology (`datum` as `YYYY-MM-DD`, `text`), besides the case's documents |
| `POST` | `/api/klagomal/{arende_id}/handelse/{handelse_id}/ta-bort` | ADMIN, BESLUTSFATTARE, HUVUDMAN | Remove a line from the chronology (`404` for an unknown line) |
| `POST` | `/api/arenden/{id}/bilaga` | ADMIN, BESLUTSFATTARE, HUVUDMAN | Upload a file to a klagomål: it is registered as a handling and put in the case. Only cases of type `KLAGOMAL` (`409` otherwise, and when the case is closed); `413` when the file is too big; `400` with `X-Fel-Falt: file` for a missing or empty file |
| `POST` | `/api/arenden/{id}/koppla-handling` | ADMIN, BESLUTSFATTARE | Put a handling that is already in the diary in a klagomål, by diarienummer (`2026-0031-00099`, `2026-00099` or `00099`; `400` with `X-Fel-Falt: handling` when it is not found, disposed of or voided). Not for HUVUDMAN: the board does not see the diary. Only cases of type `KLAGOMAL`. `409` when the case is closed, when the handling lies in a student case, or when it cannot leave its case (`service.ur_arende_hinder`). A handling in another case is moved, and both cases' retention is recomputed |
| `POST` | `/api/arenden/{id}/ta-bort` | ADMIN, SYSADMIN | Delete a case that was created by mistake (a structure, not a document). The documents in it stay in the diary with their numbers and retention, without a case; tasks that are not done, invitations and case suggestions go with it. Refused with `409` and the reason (`service.arende_ta_bort_hinder`) for a case with documentation of its own: a begäran, a student case (KRANKNING, ELEVHALSA, FRANVARO), a PU_INCIDENT, a closed case, a case with participants, a done task, a written result or a link to another case, a klagomål where any step is done, and a case that a begäran, a beslut, an appeal, an anmälan to the huvudman or a komplettering hangs on. The number is never used again (`arende_borttaget`), and `GET /arenden/{id}` then answers `404` with the number and the date |
| `GET` | `/api/arenden/{id}` | ADMIN, BESLUTSFATTARE | A case with its timeline (JSON) |
| `POST` | `/api/arenden/{id}/avsluta` | ADMIN, BESLUTSFATTARE; a student case: EHT, BESLUTSFATTARE | Close a case. A student case needs a written result (`anteckning`) and no open tasks. A `KLAGOMAL_SKOLA` needs no open tasks (409, K12). With `?stanna=1` (the button in Väntar på dig on `/eht`, 2026-11-02) the answer is `HX-Refresh` instead of `HX-Redirect` to the case |
| `POST` | `/api/arenden/{id}/oppna` | ADMIN | Reopen a closed case |
| `POST` | `/api/eht/arenden/{id}/huvudman` | BESLUTSFATTARE | *Skicka till huvudmannen*: report the kränkning to the governing body (skollagen 6 kap. 10 §). The report (when it happened, what it concerns, whether the investigation has started, taken from the case) is saved as a document in the case and a row in `huvudman_anmalan`; the governing body's accounts get a notice and the address under Settings and the accounts get a mail with only a link. The task Anmäl till huvudmannen becomes done (also if it is created later). 400 if the case is not a KRANKNING, 409 if already reported |
| `POST` | `/api/huvudman/{rid}/last` | HUVUDMAN | Mark a report or alarm as read. The principal sees it in the case. 404 if it does not exist |
| `POST` | `/api/huvudman/{rid}/begaran` | HUVUDMAN, ADMIN, SYSADMIN | The board asks the principal for an account (`text`, `senast` ÅÅÅÅ-MM-DD; plan `docs/plan/2026-11-15_huvudmannens_ansvar.md`, HA1). The request becomes an upprättad handling in the case (the aliases replaced by the names, rule H9) and a task Svara huvudmannen (mall `SVAR_HUVUDMAN`) for the principal with the date; the principal gets a notice and a link-only mail. The open task stops the case from being closed. 400 with `X-Fel-Falt: text\|senast`; 404 unknown; 409 when the case is closed, the board's follow-up is done, or there is no principal account |
| `POST` | `/api/huvudman/{rid}/bedomning` | HUVUDMAN, ADMIN, SYSADMIN | The board's assessment (HA3): `bedomning` `RACKER`, `RACKER_INTE` or `BRIST`, `text` (required unless `RACKER`), `senast` (required unless `RACKER`, in an open case), `beslutsform` `SAMMANTRADE` or `DELEGATION`, optional `protokoll`. It becomes an upprättad handling Huvudmannens bedömning in the case, also when the case is closed. `RACKER` ends the board's follow-up; `RACKER_INTE` and `BRIST` give the principal a new task to act and report back by `senast`. 400 with `X-Fel-Falt`; 404 unknown; 409 while a request is not answered, or when the follow-up is already done | The registrar or the system administrator may record the board's request or decision (HB2, user 2026-11-15); then names they write are stored as aliases for the board, and the handling says who recorded it. The principal never may (`403`)
| `POST` | `/api/huvudman/{rid}/visa-personal` | HUVUDMAN | Show the board the names of the staff (`arende_deltagare` roll `PERSONAL`) in a report about a KRANKNING case (HB3, user 2026-11-15), for example so that it can act as employer. Field `skal` (why, required). Never the names of pupils or guardians. Returns an HTML fragment. Logged (`READ`, `huvudman_anmalan`) with the reason and the number of names, never the names. 400 with `X-Fel-Falt: skal`; 404 unknown; 409 when there is no staff member in the case or it is not a KRANKNING
| `POST` | `/api/eht/arenden/{id}/ta` | EHT, BESLUTSFATTARE | *Jag tar ärendet*: become owner of an open student case nobody owns, and get its fixed tasks (409 if someone else owns it; if you already own it nothing changes and the answer is the same as for a take, so a second Ja in the chat works). With `?stanna=1` (the list on `/eht`) the answer is `HX-Refresh` and the card moves up into *Väntar på dig* (`app.js`); without it `HX-Redirect` to the case. A single kränkning the reporter handles alone (`spar` `ANMALAREN`) becomes the team's (*Ta över ärendet*, `eht_vanlig.ta_over`) and no longer closes by itself. After the response the AI fills in the case's forms in the background (`eht_ai.fyll_arende`, the investigation first); the same happens after `POST /api/arenden` for a student case, after `/tilldela` and after a task form is submitted |
| `POST` | `/api/eht/arenden/{id}/fil` | EHT, BESLUTSFATTARE | Add a file (`fil`, `riktning` default UPPRATTAD) to an open student case. It becomes a document in the case, which the registrar reviews |
| `POST` | `/api/eht/arenden/{id}/anteckning` | EHT, BESLUTSFATTARE | Write a file note (`rubrik`, `text`, `typ` default MOTE, `med_vem`, `datum`) in an open student case. It becomes a document in the case |
| `GET` | `/eht/arenden/{id}/uppgifter/{uid}` | EHT, BESLUTSFATTARE | The form for a task with a template (`eht_mallar.py`), pre-filled with the AI draft or with what the case already holds. For the principal, the step Anmäl till huvudmannen redirects (303) to the case (`#huvudman-ruta`), where it is one click |
| `GET` | `/huvudman` | HUVUDMAN, ADMIN, SYSADMIN | The governing body's Idag (M9, 2026-11-16): Att göra first, then reports and alarms from the school, newest first, unread marked, then the klagomål to the huvudman (the same list as `/klagomal`), then personal data incidents. Only the kind, the case number, the state and the alarm's reason. The list Att göra: the assessment is asked for only for a report about kränkning (skollagen 6 kap. 10 a §, HB1). The registrar opens the page to record the board's decisions (HB2); the principal never |
| `GET` | `/huvudman/{rid}` | HUVUDMAN, ADMIN, SYSADMIN | One report or alarm: when, sent by (the role), the choices in the report, the school's steps and whether the case is closed. No names, no free text. 404 if it does not exist |
| `GET` | `/elevarenden` | HUVUDMAN, REVISOR | The student cases (2026-10-25): closed and anonymized ones with a link, and in a separate list the others with only the case number, kind, title without class and names (`eht_anonym.tvatta_rubrik`) and dates. No search |
| `GET` | `/elevarenden/{id}` | HUVUDMAN, REVISOR | The anonymized copy of a closed student case (`arende.anonym`): the steps with their answers, the result, how many participants and documents. Names are replaced (Elev A, Personal A); no files or document text. Logged. 404 until the case is anonymized |
| `POST` | `/api/eht/arenden/{id}/uppgifter/{uid}` | EHT, BESLUTSFATTARE | Submit the task form: saves it as a document in the case, marks the task done and runs its effect (a notice in the app to the principal for Dokumentera skadan, mail the governing body, turn measures into tasks, start a new round). `utkast=1` only saves a draft. The type's fixed steps are done in order (user 2026-11-02, `service.uppgift_vantar_pa`): 409 while an earlier step is not done, before anything is saved; a draft can always be saved. The principal's report to the governing body never waits and never blocks another step. The principal's steps (`eht_mallar.REKTORNS`: Anmäl till huvudmannen) answer 403 for anyone but BESLUTSFATTARE, also for `utkast=1` |
| `POST` | `/api/eht/arenden/{id}/uppgifter/{uid}/ai` | EHT, BESLUTSFATTARE | Ask the AI to fill in the task form now (it also does so directly in the background and at night). Only the fields in `eht_mallar.grund_falt` (in an investigation everything the AI may fill except the questions), and only empty ones: the posted form values stay and are part of the prompt. Saves a draft; nothing is sent. With `steg=svar` (step 3 of an investigation) the AI fills only the fields in `eht_mallar.SVAR_FALT` (what happened, the assessment, the reasons) from the answers and the conversations in the posted form; 400 if no answer or conversation is written yet. With `steg=fragor` (Utökad utredning) only the questions: existing questions stay and new ones are added. Answers a person has written are never cleared. 403 for the principal's steps unless BESLUTSFATTARE. 400 for a form the person writes alone (no AI fields), 409 if the AI already fills in this form in the background (wait for it; 2026-11-02), 503 if the AI does not answer. A late AI answer never overwrites a submitted form or a draft that a person saved while the AI worked |
| `POST` | `/api/eht/arenden/{id}/uppgifter/{uid}/formulera` | EHT, BESLUTSFATTARE | Rewrite one text field of the task form. Form: `_falt` (the field's form name, also a row field such as `samtal-0-text`), `_text`, and the other form values. The prompt has the field's purpose (`eht_mallar.SYFTE`), the other values and the case. Returns `{"text": ...}`, `null` when the text is fine or the AI does not answer. Nothing is saved. 400 for an unknown field, 409 for a finished task |
| `POST` | `/api/eht/arenden/{id}/uppgifter/{uid}/mall` | EHT, BESLUTSFATTARE | Headings to write under for a text field the person writes alone, fitted to the case by the AI. Same form as `/formulera`. Returns `{"text": ..., "ai": true}`, or the standard template (`eht_mallar.MALLTEXTER`) with `"ai": false` when the AI does not answer. Nothing is saved |
| `GET` | `/eht/sok` | EHT, BESLUTSFATTARE | Search for the student health team (menu item Sök, user decision 2026-11-03). Filters `q`, `typ`, `status` (`alla` by default, `oppen`, `avslutad`), `ar`, `klass`, `ansvarig`. Sections: the student cases, open and closed (for EHT also the cases the rektor invited them to), at most 200, newest first; with `q` the documents in those cases and linked to them (`soklista.sok_lista` with `inom`: the same search as the diary's Sök, including the text in the files; not makulerade), at most 50, linking to the case and `/eht/filer/{id}`; with `q` or `klass` students and staff from the school register (`eht.personer_sok`: name or e-mail); otherwise the classes |
| `GET` | `/eht/personer` | EHT, BESLUTSFATTARE | The same page as `/eht/sok` (earlier only the school register) |
| `GET` | `/eht/personer/val` | EHT, BESLUTSFATTARE | htmx fragment: register matches for `q` to add as participants in case `arende`. With `ny=1`: students to choose in Nytt elevärende (no case yet); `ny=1&klass=7A` lists every active student in the class (browse when you do not know the name). A class name as `q` lists the whole class (up to 60) |
| `GET` | `/eht/personer/{pid}` | EHT, BESLUTSFATTARE | The student card or staff card: class, mentor, earlier student cases and their history. Every view is logged (`READ`, table `person`, no name) |
| `POST` | `/api/eht/personer/{pid}/vardnadshavare` | EHT, BESLUTSFATTARE | Add a guardian to a student by hand (`fornamn`, `efternamn`, optional `epost`, `telefon`). A guardian with the same e-mail is linked instead of created. 409 if already linked |
| `POST` | `/api/eht/personer/{pid}/vardnadshavare/{vid}/ta-bort` | EHT, BESLUTSFATTARE | Remove the link between the student and the guardian (the person row stays for the cases' history) |
| `POST` | `/api/eht/arenden/{id}/sortera` | EHT, BESLUTSFATTARE | Let the AI sort a report from `/anmal` now, or again (`eht_ai.sortera_anmalan`): the kind (which sets the case type and title while the case has no tasks), a summary, and the first form of the type filled from the reporter's words, then checked against them. The reporter's own words stay unchanged. 400 if the case did not come in through `/anmal`, 503 if the AI does not answer |
| `POST` | `/api/eht/arenden/{id}/komplettering` | EHT, BESLUTSFATTARE | Ask the reporter (staff who gave an e-mail in `/anmal`) for more information: `fragor`, one question per line (max 4). Names from the school register are replaced with `[namn]`. The reporter gets an e-mail with only a link to `/komplettera/{token}` (`eht_komplettera.py`). 400 when there is no question, no e-mail, the case is closed, or a link is already waiting for an answer. 204 with `HX-Refresh` | The reporter gets one reminder with a new link after 1 working day without an answer (`eht_komplettera.paminn_fragor`); in the track where the reporter handles a single kränkning (`eht_vanlig`), the case goes to the student health team after 2 working days without an answer. The work never waits for the answer
| `POST` | `/api/eht/arenden/{id}/uppgifter/{uid}/underlag-sett` | EHT, BESLUTSFATTARE | The reporter answered after this done step: mark it as looked over (`data.underlag_sett_at`), so the mark "Nytt underlag efter att steget gjordes" goes away until a newer answer comes. 409 if the task is not done. 204 with `HX-Refresh` |
| `GET` | `/komplettera/{token}` | public | The page behind the link: only the questions (for a follow-up link: "Har kränkningen upphört, eller är frågan löst?" with the choices `eht_mallar.FUNGERAR`), the report's date and the case number, never the report or the case. 404 for an unknown, used or expired (14 days; a follow-up link 30 days after the planned date) link, or a closed case (questions, `sort` KOMPLETTERING, stay valid 14 more days after a person closed the case and the answer is registered in the closed case; user decision 2026-11-03). `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, `noindex` |
| `POST` | `/komplettera/{token}` | public | The reporter answers (`val=svara`, `svar-0` ... and `ovrigt`) or has nothing more to add (`val=nej`). The answer becomes an incoming document "Komplettering av anmälan" in the event's cases; EHT gets a notice and the AI fills the forms again in the background. For a follow-up link (`sort` `UPPFOLJNING`, 2026-10-26): `fungerar` (required, one of `eht_mallar.FUNGERAR`) and `ovrigt`; the answer becomes "Uppföljning från anmälaren", is stored in `anmalan_data.uppfoljning_svar`, and pre-fills the Följ upp task (`fungerar`, `eleven`) in code, not by the AI. In the track `ANMALAREN` (2026-11-01) "Ja, det har slutat" closes the case (`eht_vanlig.kontrollera`); otherwise `igen` is required (one of `eht_vanlig.IGEN_VAL`): repeated or serious sends the case to EHT and the principal, or `ny_uppfoljning` (after today, within 120 days) gives a new follow-up link by e-mail. For a repetition link (`sort` `UPPREPAD`): `upprepad` (required, one of `eht_vanlig.UPPREPAD_VAL`) and `ovrigt` (why); Ja sends the case to EHT and the principal with `allvar` "Upprepad kränkning". The link works once. 400 for an empty answer, 404 like the page, 429 after 20 posts per IP and hour. No CSRF check |
| `GET` | `/api/eht/arenden/{id}/uppgifter/{uid}/ai-lage` | EHT, BESLUTSFATTARE | Is the AI filling in the form right now? The page asks every 5 seconds while it does: 204 while it works, then `HX-Refresh` (2026-10-26) |
| `POST` | `/api/eht/arenden/{id}/dela` | EHT, BESLUTSFATTARE | Split an older student case with several students: the first student stays, every other student (with their guardians) moves to an own case in the same event (`arende.handelse_id`). Documents and filled-in forms stay. 409 if the case has only one student; redirects to the case with `?delat=N` |
| `POST` | `/api/eht/personer/{pid}/kon` | EHT, BESLUTSFATTARE | Set a student's gender for the statistics filter: `kon` = `FLICKA`, `POJKE`, `ANNAT` or empty (not known). 400 for other values, 404 if the student does not exist. The audit row does not say which value |
| `POST` | `/api/eht/personer/{pid}/skydd` | EHT, BESLUTSFATTARE | Set (`skydd=1`) or clear (`skydd=0`) the protected-personal-data flag on a person. Only yes or no is stored; the audit row does not say which value. 404 if the person does not exist |
| `POST` | `/api/visa-som` | SYSADMIN | View the app as another active user (`anvandare_id`), or go back (empty `anvandare_id`). Only for browser sessions. While viewing as someone, every request except `GET`, `HEAD` and this route returns 403, and audit rows name the sysadmin |
| `POST` | `/api/eht/arenden/{id}/deltagare-person` | EHT, BESLUTSFATTARE | Add a person from the register as a participant (`person_id`, optional `roll`, optional `del_roll` `UTSATT`, `UTOVARE` or `ANNAN`). A pupil who is `UTSATT` and the case already has a harmed pupil gets an own case in the same event; a pupil with another part stays in this case. 400 for an unknown part. 409 if already in the case |
| `POST` | `/api/eht/arenden/{id}/deltagare/{did}/del` | EHT, BESLUTSFATTARE | Change a participant's part in what happened (`del_roll`: `UTSATT`, `UTOVARE`, `ANNAN`; staff not `UTSATT`). Logged. 204; 400 for an unknown part; 404 if the participant is not in the case. The case page posts it when the select changes |
| `POST` | `/api/arenden/{id}/uppgifter` | ADMIN, BESLUTSFATTARE | Change a case's heading and type (`typ`, not for a begäran). A case has no process of its own to choose; a posted `process_kod` is ignored. `omrade` (a key in `service.OMRADEN`, 400 with `X-Fel-Falt: omrade` otherwise) is kept only for `KLAGOMAL` and `KLAGOMAL_SKOLA`; another type clears it. A `KLAGOMAL` that has started does not change type (400). A change to `KLAGOMAL` starts the board's process (K10); from `KLAGOMAL_SKOLA` the open `SKOLA_*` tasks are removed and the owner is cleared. A change from `KLAGOMAL` marks the board's notice as read; a change to `KLAGOMAL_SKOLA` makes the principal the owner with the two tasks (K9) |
| `POST` | `/api/arenden/{id}/deltagare` | ADMIN, BESLUTSFATTARE; a student case: EHT, BESLUTSFATTARE | Add a participant to a case. A person does this, never the AI. Fields: `roll` (ELEV, VARDNADSHAVARE, PERSONAL, MOTPART, ENHET, KLASS), `namn`, `enhet`. Names live only here, never in a heading or description |
| `POST` | `/api/arenden/{id}/uppgift` | ADMIN, BESLUTSFATTARE; a student case: EHT, BESLUTSFATTARE | Add a task to a case: what to do, who does it, and by which day. Refuses a task without an owner or a date. A student case that nobody has taken and that has no tasks yet answers 409: the task list comes when someone takes the case |
| `POST` | `/api/arenden/{id}/tilldela` | ADMIN, BESLUTSFATTARE; a student case: EHT, BESLUTSFATTARE | Say who is responsible for the case (`tilldelad_id`, an empty value removes the owner) and by which day it should be done (`tidsmal_at`, YYYY-MM-DD). The owner must be an active user who is not a REVISOR. In a student case only EHT or the principal; EHT only in a student case. A closed case or a begäran cannot be assigned this way. When a student case without tasks gets an owner, the owner gets the type's template tasks, as with `/api/eht/arenden/{id}/ta` |
| `POST` | `/api/arenden/{id}/eht-inbjudan` | BESLUTSFATTARE | Invite an active EHT user (`anvandare_id`) to a case that is not a student case or a begäran (user decision 2026-11-03). The invited user sees only that case in EHT (`/eht/arenden/{id}`, `/eht/filer/{id}`), reads its documents and adds notes and files (`/api/eht/arenden/{id}/anteckning`, `/fil`). They get a notice and an e-mail with only the link. 400 for a student case, a begäran or a user who is not EHT; 409 for a closed case. Inviting the same user again changes nothing (`"redan": true`) |
| `POST` | `/api/arenden/{id}/eht-inbjudan/{uid}/ta-bort` | BESLUTSFATTARE | Remove the invitation. What the user added stays in the case. 404 if there is no such invitation |
| `POST` | `/api/arenden/{id}/uppgift/{uppgift_id}/klar` | ADMIN, BESLUTSFATTARE; a student case: EHT, BESLUTSFATTARE | Mark a task in the case as done (409 if it already is, or if it is one of the type's fixed steps and an earlier step is not done) |

## Requests and decisions

| Method | Path | Who | Does |
|---|---|---|---|
| `POST` | `/api/begaran` | ADMIN, BESLUTSFATTARE | Register a request (phone, visit, e-mail or letter) |
| `POST` | `/api/begaran/{id}/aterkalla` | ADMIN, BESLUTSFATTARE | Close the download link |
| `POST` | `/api/hamtlankar/{lid}/forlang` | ADMIN, BESLUTSFATTARE (who may send) | Extend a download link: `dagar` (7, 14, 30) and/or `fler` (1–3 more downloads); a used-up, expired or closed link works again (other links to the same begäran are closed) |
| `POST` | `/api/begaran/{id}/beslut` | ADMIN, BESLUTSFATTARE | Decide: release, partial refusal or refusal, with masking (step-up for masking and refusal). Also used for a reconsideration of an appealed decision: then the request need not be open, only decision right is accepted, and the decision is refused (400, `X-Fel-Falt: typ`) if it does not release more than the appealed one or if it refuses or masks anything that was released. Releasing everything makes the appeal `FORFALLEN`. A diary extract with hidden fields is a partial refusal: without `kan_besluta` the decision is refused with `403` (user 2026-11-15, OSL 6 kap. 3 §); an extract with nothing hidden may be released in full by the registrar |
| `GET` | `/api/begaran/{id}/brev.pdf` | ADMIN, BESLUTSFATTARE | The reply as a letter to print, with the link |
| `POST` | `/api/begaran/{id}/expediera` | ADMIN, BESLUTSFATTARE | Mark the request as dispatched (409 without the delivery step for sensitive material, and never by e-mail or ordinary post) |
| `POST` | `/api/begaran/{id}/fullmakt` | ADMIN, BESLUTSFATTARE | Upload the power of attorney; it is stored as an incoming document in the case |
| `POST` | `/api/begaran/{id}/fullmakt-kontroll` | ADMIN, BESLUTSFATTARE | Confirm that the power of attorney is checked (who and when are logged). Needed before a decision or release when there is a representative |
| `POST` | `/api/begaran/{id}/handlingar` | ADMIN, BESLUTSFATTARE | Set the documents that answer the request |
| `POST` | `/api/begaran/{id}/inga-handlingar` | ADMIN, BESLUTSFATTARE | No documents exist: save the reply (`svar`, `sokta`); with `skicka=1` also send it and close (the writer sends it, no second check); with `beslut=1` refuse formally (step-up), and with `beslut=1&skicka=1` refuse and send in one step. A TF reply without a decision from someone who may decide gives 409 (rule M7) |
| `POST` | `/api/begaran/{id}/gdpr-forlang` | ADMIN, BESLUTSFATTARE | GDPR request: extend the time by two months (article 12.3), once, within the first month, with `skal` |
| `POST` | `/api/begaran/{id}/kommentar` | ADMIN, BESLUTSFATTARE | Comment on a request and/or assign it to a colleague |
| `POST` | `/api/begaran/{id}/diarieutdrag` | ADMIN, BESLUTSFATTARE | The person wants the whole diary: adds a public diary extract (CSV, optional `fran`/`till`) as a drawn-up document in the request, replacing an earlier one. Documents the AI has not checked for confidentiality are queued for it. Sender and recipient in student cases are hidden as `[sekretess]` too; when anything is hidden the extract is tried as `DELVIS` with the lagrum per kind of hidden field in the motivering (L1, user 2026-11-15), so the beslut has the legal ground and the appeal notice. Optional `visa_parter=1` shows sender and recipient in student cases (GDPR requests and fields hidden in the diary stay hidden); only a user who may decide (`kan_besluta`), otherwise `403`. The choice is saved on the request (`begaran.utdrag_visa_parter`): the decision-maker's form sends `visa_parter_valt=1` with the box, and any other update of the extract uses the saved choice |
| `POST` | `/api/begaran/{id}/lagg-till` | ADMIN, BESLUTSFATTARE | Add documents to the request (while it is new) |
| `POST` | `/api/begaran/{id}/postadress` | ADMIN, BESLUTSFATTARE | Save "Postadress för brevet" (form field `postadress`) when the contact is only an e-mail address. Only for registered letters; logged. The letter cannot be marked as sent without a postal address |
| `POST` | `/api/begaran/{id}/leverans` | ADMIN, BESLUTSFATTARE | Record the delivery step: registered letter sent with the address checked, or ID checked when secret documents are collected or read. The request is done then |
| `POST` | `/api/begaran/{id}/mottagningsbevis` | ADMIN, BESLUTSFATTARE | Record that the receipt for a registered letter is back (date, optional file saved as a document) |
| `POST` | `/api/begaran/{id}/ny-lank` | ADMIN, BESLUTSFATTARE | Make a new download link; the old one stops working (409 for sensitive material and for registered letter, pick-up and reading on site) |
| `POST` | `/api/begaran/{id}/ombud` | ADMIN, BESLUTSFATTARE | Save the representative (name and who they represent), or remove them with `ta_bort=1` |
| `POST` | `/api/begaran/{id}/skicka` | ADMIN, BESLUTSFATTARE | Send the reply: link, reply saved in the diarium, e-mail, dispatch and close the case. Without a decision ("nothing found") the writer of the reply, an ADMIN or a decider may send |
| `POST` | `/api/begaran/{id}/ta-bort` | ADMIN, BESLUTSFATTARE | Remove a document from the request (while it is new) |
| `POST` | `/api/begaran/{id}/till-provning` | ADMIN, BESLUTSFATTARE | The list is complete: send the request for assessment |
| `POST` | `/api/begaran/{id}/registrering` | ADMIN, BESLUTSFATTARE | Go back to step 1: change text, channel, type and received time (status NY only; a new text makes the AI search again) |
| `POST` | `/api/begaran/{id}/ai-sok` | ADMIN, BESLUTSFATTARE | Let the AI search again: the AI result is cleared (and the review of documents already added), so the agent picks the request up at the next round. Only while the request is `NY`; logged |
| `POST` | `/api/begaran/{id}/tillbaka` | ADMIN, BESLUTSFATTARE | Go back from assessment to collecting: clears the search attestation and the assignee (status NY only). Optional `skal`: the reason is kept on the request until the search is attested again, and the person who attested gets the request back with a notification |
| `POST` | `/api/begaran/{id}/ingen-begaran` | ADMIN, BESLUTSFATTARE | It was no begäran (registered by mistake, often by the AI). Field `skal` (at least 5 characters). Only while the begäran is `NY`. The begäran gets status `MAKULERAD`, its ärende is closed, proposed handlingar are released, and the source handling becomes a normal handling without an ärende. Redirects to that handling |
| `POST` | `/api/begaran/{id}/rattelse` | ADMIN, BESLUTSFATTARE | Correction to a reply already sent: a new drawn-up document in the case (the reply never changes), sent by e-mail when the person wanted e-mail. `sank_avgift=1` with `ny_avgift` lowers the fee (never raises it) |
| `POST` | `/api/installningar/statens-avgifter` | ADMIN | Use the state's copy fees (16 § avgiftsförordningen): 9 pages free, 10 pages 50 kr, then 2 kr per page |
| `POST` | `/api/begaran/{id}/uppgifter` | ADMIN, BESLUTSFATTARE | Change the requester's name, contact and preferred form |
| `GET` | `/api/beslut/{id}/paket` | ADMIN, BESLUTSFATTARE | Download the decision and the released documents (zip) |

## Chat and help

| Method | Path | Who | Does |
|---|---|---|---|
| `POST` | `/api/chat` | ADMIN, BESLUTSFATTARE, REVISOR, EHT | Ask the AI (the help chat). EHT, and the principal on `/eht` pages, get the student-case chat (`eht_chatt.py`). Optional `steg` (8–64 letters, digits or `-`): an id the page uses to ask what the AI is doing. `504` when the model takes longer than `DIARIUM_CHATT_TIMEOUT`. With `Accept: text/event-stream` the answer is streamed (events `steg`, `text`, `nollstall`, `klar` with the safe HTML, `fel`); only the answer, never the model's thinking (plan `docs/plan/2026-11-14_chatt_strom.md`) |
| `GET` | `/api/chat/steg` | ADMIN, BESLUTSFATTARE, REVISOR, EHT | What the AI is doing now with your question `id` (the `steg` you sent), as `{"text": "Har sökt i diariet (2 uppslag). Tänker vidare …"}`; empty when nothing runs or the question is someone else's |
| `GET` | `/api/sidhjalp` | ADMIN, BESLUTSFATTARE, REVISOR, EHT | Fixed help text for the current page and step (no AI) |

## Users, account and delegation

| Method | Path | Who | Does |
|---|---|---|---|
| `POST` | `/api/anvandare` | SYSADMIN | Add a user |
| `POST` | `/api/anvandare/{id}/aktivera` | SYSADMIN | Reactivate a user |
| `POST` | `/api/anvandare/{id}/inaktivera` | SYSADMIN | Deactivate a user and log them out |
| `POST` | `/api/anvandare/{id}/kod` | SYSADMIN | Give a user a new login code and log them out elsewhere |
| `POST` | `/api/anvandare/{id}/aterhallning` | SYSADMIN | Start an account recovery for an ordinary user. The link is sent, never shown here. Administrators are reset with `diarium-konto` on the server |
| `POST` | `/api/anvandare/{id}/ta-bort` | SYSADMIN | Remove an account so the address can be registered again. Sessions and links are deleted. If the person is in the audit log as an actor, the row stays as "(borttagen)" without e-mail or login; otherwise it is deleted. Logged as `DELETE` |
| `POST` | `/api/anvandare/{id}/roll` | SYSADMIN | Change a user's role (logged with before and after) |
| `POST` | `/api/delegation` | ADMIN | Draft a delegation decision |
| `GET` | `/api/delegation/{id}/pdf` | ADMIN | The draft delegation decision as PDF |
| `POST` | `/api/delegation/{id}/ta-bort` | ADMIN | Delete a draft delegation decision |
| `POST` | `/api/delegation/{id}/underskriven` | ADMIN | Register the signed delegation decision; the named people get the right to decide |
| `POST` | `/api/delegation/aterkallelse` | ADMIN | Add a person to the draft decision that revokes the right to decide |
| `GET` | `/api/delegation/aterkallelse/{id}/pdf` | ADMIN | The draft revocation decision as PDF |
| `POST` | `/api/delegation/aterkallelse/{id}/ta-bort` | ADMIN | Delete a draft revocation decision |
| `POST` | `/api/delegation/aterkallelse/{id}/underskriven` | ADMIN | Register the signed revocation decision; the named people lose the right to decide |
| `GET` | `/begaran/{id}/overklaga` | ADMIN | Form to register an appeal of a decision (`overklagande_rutter.py`) |
| `POST` | `/api/begaran/{id}/overklagande` | ADMIN | Register an appeal: new case, the appeal as incoming document, cross-reference, notices |
| `POST` | `/api/overklaganden/{id}/rattidsprovning` | ADMIN, BESLUTSFATTARE | Correct the day the requester got the decision and the two exceptions in 45 § 2 FL: the appeal instruction was wrong or missing (`hanvisning_fel`), and the appeal reached the court of appeal in time (`kr_inkom`, optional `kr_inkom_at`). Logged |
| `POST` | `/api/overklaganden/{id}/yttrande` | decision right | Save the draft of the school's statement |
| `GET` | `/api/overklaganden/{id}/yttrande.pdf` | decision right | The draft statement as PDF |
| `POST` | `/api/overklaganden/{id}/paket` | decision right | Make the package for the administrative court of appeal (cover letter, appeal, statement, decision, the new decision after reconsideration, masked documents). The court is the setting `kammarratt`; no form field. Refused while a reconsideration is under way |
| `POST` | `/api/overklaganden/{id}/avvisa` | decision right | Dismiss an appeal that came too late (step-up). Refused when either exception in 45 § 2 FL applies. The decision has its own appeal instruction |
| `POST` | `/api/overklaganden/{id}/omprovning` | decision right | Start reconsideration ("Ompröva beslutet") of an appealed decision: the masking boxes of the decision become proposals again, and the decision is made on the Beslut page |
| `POST` | `/api/overklaganden/{id}/omprovning/avbryt` | decision right | Cancel the reconsideration; the decision stays as it was |
| `POST` | `/api/overklaganden/{id}/kammarratt-underrattad` | ADMIN, decision right | Mark that the court of appeal has been told about the new decision (removes the reminder) |
| `POST` | `/api/overklaganden/{id}/dom` | ADMIN, decision right | Register the court's ruling and outcome |
| `POST` | `/api/overklaganden/{id}/dom-atgardad` | ADMIN, decision right | Mark that the school has done what the ruling requires |
| `POST` | `/api/arenden/{id}/lank` | ADMIN | Link a case to another case (related) |
| `POST` | `/api/arenden/{id}/lank/{lank_id}/ta-bort` | ADMIN | Remove a related link |
| `POST` | `/api/konto/datumformat` | logged in | Save my date format |
| `POST` | `/api/konto/loggut-overallt` | logged in | Log me out everywhere |
| `POST` | `/api/konto/nytt-losenord` | logged in | `nuvarande`: a new six-word password, shown once in the reply (`no-store`). Other sessions end, this one stays. 400 wrong password (`X-Fel-Falt: nuvarande`), 409 no password yet, 429 after too many tries (S5b) |
| `GET` | `/eht/statistik` | EHT, BESLUTSFATTARE | Statistics for student health, most important first: the situation now, the legal steps in time, new cases per type (vs the same period one year earlier) and per period, where and how (from Dokumentera vad som hände, formerly Informera rektorn), per class, time to close. `?skala=` (vecka/manad/kvartal/lasar/ar), `fran`, `till` (ISO dates; default: from 1 July of this school year to today), as on `/statistik`; filters `?ak=8&klass=8A&kon=FLICKA` (repeat a key for "or"; different keys combine with "and"). Warns when fewer than 5 cases match. Counts only, no names (`eht_statistik.py`) |
| `GET` | `/eht/statistik/export` | EHT, BESLUTSFATTARE | Download everything `/eht/statistik` shows for the same query (period, scale and filters), in the formats of `/statistik/export`. Counts only |
| `GET` | `/api/tur` | logged in | The guided tour for the user's role (`tur.py`): `{roll, steg: [{sida, mal, rubrik, text}]}`. Read by the tour engine in `app.js` |
| `POST` | `/api/tur/klar` | logged in | The tour is finished or closed: sets `anvandare.tur_klar_at`, so it no longer starts by itself at login. 204 |
| `POST` | `/api/konto/notiser` | logged in (not REVISOR) | The person's e-mail choices: `epost_ny` (mail when something new waits for them) and `epost_paminn` (a reminder each working day about what is overdue), `1` or `0`. Turning on `epost_ny` marks what already waits as seen (`epostnotis.py`) |
| `POST` | `/api/konto/oppna-delar` | logged in | Remember if a collapsible part (`details[data-minns="key"]`) is open: `nyckel` (`[a-z0-9-]`, at most 60 characters) and `oppen` `1` or `0`. Saved per person in `ui_minne` (at most 200 keys), so the choice follows the person across logins and devices. Not audit-logged (a display choice). 204 |
| `POST` | `/api/konto/rorelse` | logged in | Should the theme picture move on every page: `PA` (all themes), `AV` (never) or empty (as the theme says: only Enhörning) |
| `POST` | `/api/konto/tema` | logged in | Save my theme |
| `POST` | `/api/notiser/lasta` | logged in | Mark my notices as read |

## Settings

| Method | Path | Who | Does |
|---|---|---|---|
| `GET` | `/api/installningar` | SYSADMIN | Read all settings (JSON) |
| `PUT` | `/api/installningar` | SYSADMIN | Save settings (JSON object) |
| `POST` | `/api/installningar/fyra-ogon` | ADMIN | Turn the four-eyes rule on or off |
| `POST` | `/api/installningar/provlasning` | SYSADMIN | Register a test restore made by hand |
| `POST` | `/api/installningar/tema` | SYSADMIN | Set the default theme |
| `POST` | `/api/installningar/uppgifter` | ADMIN | Save the operator's details, fees, target times, the court of appeal (`kammarratt`) and the open diarium (`portal`: `av` or `pa`) |
| `POST` | `/api/installningar/brave` | SYSADMIN | The Brave Search API key for the web search (`brave_api_key`). Form: `brave_api_key`, or `ta_bort=1`. The key is tried first; a key Brave rejects is not saved (400). Never shown again or logged |
| `GET` | `/api/installningar/huvudman/hamta` | ADMIN | Suggestions for the school's and the principal organiser's details. Query: `orgnr` (organisation number, 10 digits, or a school unit code, 8 digits) and optional `skolenhet` (8 digits). Sources: Skolverket's open Skolenhetsregistret API (v1), the school's web page read by the local AI (opening hours), and Brave Search if `BRAVE_API_KEY` is set. Returns an HTML fragment with a table of suggestions, or the error text. Nothing is saved |
| `POST` | `/api/installningar/epost` | ADMIN, SYSADMIN | Save the e-mail settings: `smtp_host`, `smtp_port`, `smtp_user`, `smtp_pass`, `smtp_from`, `publik_url`. An empty password keeps the stored one; `smtp_pass_ta_bort` removes it. A value set in the environment wins and cannot be changed here |
| `POST` | `/api/installningar/epost/prov` | ADMIN, SYSADMIN | Send a test mail to the logged-in user's own address. No server set: 409; the user has no address: 400; the server fails: 502 |
| `POST` | `/api/installningar/skolregister` | ADMIN, SYSADMIN | Save the school register settings: `google_admin` (the address in Google the service account acts as), `google_elev_ou` and `google_personal_ou` (organisation units, they start with `/`), `google_mentor_prefix` (`mentor`), `eht_huvudman_epost` (where notices to the operator are sent) and `google_nyckel` (the service account's JSON key). An empty key keeps the stored one; `google_nyckel_ta_bort` removes it. The key is never shown again and never written to the log |
| `POST` | `/api/installningar/skolregister/hamta` | ADMIN, SYSADMIN | Fetch the school register from Google Workspace now (pupils, staff, mentor links). Settings missing: 409; Google does not answer within two minutes: 504; Google refuses: 502 |
| `POST` | `/api/installningar/infomentor` | ADMIN, SYSADMIN | Import the guardians from a class list exported from InfoMentor (the file field is `fil`; CSV or `.xlsx`, at most 5 MB). The pupils are matched against the school register: first the e-mail address, then the name and the class. A row that fits no pupil is skipped and reported with its row number (never with a name); the answer is HTML with the counts. A file that cannot be read: 400; a file that is too large: 413 |
| `POST` | `/api/installningar/inlamningsmappar` | SYSADMIN | Add a drop-off folder: `sokvag` (absolute path), `beskrivning` (what is placed there; a hint to the AI), `tid` (optional `HH:MM`: fetch once a day), `behall` (`1`: keep the files; otherwise they move to `hamtat/` for 7 days). Older clients may send `typ` (`SKANNER` or `EGEN`) instead of `beskrivning`. Returns 201 with `HX-Redirect` to `/installningar#inlamningsmappar` so the user stays on the same view |
| `POST` | `/api/installningar/inlamningsmappar/andra` | SYSADMIN | Change a drop-off folder (`sokvag`): `aktiv` (`1` active, otherwise paused), `behall`, `tid`, `beskrivning`. Autosave: answers with a short text |
| `GET` | `/api/installningar/inlamningsmappar/bladdra` | SYSADMIN | The folders in a server folder (`?sokvag=`), for the Choose folder dialog: `sokvag`, `foralder`, `mappar`, `kan_valjas` |
| `POST` | `/api/installningar/inlamningsmappar/ny-mapp` | SYSADMIN | Create a folder on the server in the dialog: `foralder`, `namn` |
| `POST` | `/api/installningar/inlamningsmappar/ta-bort` | SYSADMIN | Remove a drop-off folder from the list (`sokvag`). The files in it are not touched. Returns 204 with `HX-Refresh` |

## Information management plan

| Method | Path | Who | Does |
|---|---|---|---|
| `POST` | `/api/ihp/ai/{jid}/avsla` | ADMIN | Reject the AI's proposed plan change |
| `POST` | `/api/ihp/ai/{jid}/godkann` | ADMIN | Accept the AI's proposed plan change |
| `POST` | `/api/ihp/andra` | ADMIN | Ask the AI to change the plan draft according to an instruction |
| `POST` | `/api/ihp/granska` | ADMIN | Let the AI review the plan draft against the laws |
| `POST` | `/api/ihp/mall` | ADMIN | Replace the draft with the template |
| `POST` | `/api/ihp/underskrift` | ADMIN | Turn the reviewed plan draft into a governing document for the board to sign (the plan applies once the signed copy is registered) |
| `POST` | `/api/ihp/utkast` | ADMIN | Save the plan draft (starts an AI review) |
| `POST` | `/api/styrdokument/{nyckel}/utkast` | ADMIN, BESLUTSFATTARE (only `plan_krankande`) | Make a draft of a governing document for signing |
| `GET` | `/api/styrdokument/{id}/pdf` | ADMIN, BESLUTSFATTARE (only `plan_krankande`) | The draft as a PDF with a control code |
| `POST` | `/api/styrdokument/{id}/underskriven` | ADMIN, BESLUTSFATTARE (only `plan_krankande`) | Register the signed document (scanned, or a digitally signed PDF); it then applies |
| `POST` | `/api/styrdokument/{id}/ta-bort` | ADMIN, BESLUTSFATTARE (only `plan_krankande`) | Delete a draft that awaits signing |
| `POST` | `/api/styrdokument/{nyckel}/fardigt` | ADMIN, BESLUTSFATTARE (only `plan_krankande`) | Register a document that was written and signed outside the diary (PDF, DOCX, ODT, JPG, PNG; `bekraftar=1` unless a digitally signed PDF). It applies at once and replaces a waiting draft. Not for `ihp` or `delegation` (404) |
| `POST` | `/api/styrdokument/{nyckel}/publicera` | ADMIN | `publicera=pa|av`: show the personuppgiftsbiträdesavtal on the public page (off by default). 404 for other documents, which are always public |
| `POST` | `/api/installningar/styrdokument-mapp` | SYSADMIN | `sokvag`: the file-server folder for copies of the public documents in force (no default; empty = no copies). Not an intake folder. Copies now; older versions move to `Tidigare/` |
| `GET` | `/kalendarium.ics` | ADMIN, BESLUTSFATTARE | The calendar as an iCalendar file with reminders |
| `POST` | `/api/kalendarium` | ADMIN | Add an own event (title, date, repeat, reminder) |
| `POST` | `/api/kalendarium/{id}/klar` | ADMIN | Mark an own event done: a repeated event moves to the next date |
| `POST` | `/api/kalendarium/{id}/ta-bort` | ADMIN | Delete an own event |

## Law wiki

| Method | Path | Who | Does |
|---|---|---|---|
| `POST` | `/api/lagwiki/forslag/{fid}/avsla` | ADMIN | Keep a wiki page as it is |
| `POST` | `/api/lagwiki/forslag/{fid}/godkann` | ADMIN | Approve a new wiki page text |
| `POST` | `/api/lagwiki/intervall` | ADMIN | Set how often the law texts are checked |
| `POST` | `/api/lagwiki/kontrollera` | ADMIN | Check the law texts now (in the background) |

## Backups

| Method | Path | Who | Does |
|---|---|---|---|
| `POST` | `/api/sakerhetskopia/godkannande/{gid}/avsla` | SYSADMIN | Reject an AI request about backups |
| `POST` | `/api/sakerhetskopia/godkannande/{gid}/godkann` | SYSADMIN | Approve an AI request about backups |
| `POST` | `/api/sakerhetskopia/installning` | SYSADMIN | Save backup settings |
| `POST` | `/api/sakerhetskopia/jobb` | SYSADMIN | Start a backup job: copy, test restore, export, archive package, cloud test, cleanup, restore or extract. `typ=EARKIV`: optional `fran`, `till` (ISO dates; the documents dated in the period and their cases). `typ=UTDRAG` (`utdrag.py`): `fran`, `till` (required), `format` (`paket`: zip with Excel, CSV, JSON, the files and MANIFEST.sha256; `xlsx`: the register only), `maskning` (`1`: as the public register, secret fields and files withheld unless an approved masking exists; `0`: everything) — 400 when a value is missing or wrong. `typ=ATERSTALL` with `export=<name>` instead of `kopia`: read in a whole export (checked against its manifest and the log chain; a copy is taken first; extracts and archive packages are refused) |
| `POST` | `/api/sakerhetskopia/nyckel` | SYSADMIN | Add a public gpg key |
| `POST` | `/api/sakerhetskopia/ta-bort` | SYSADMIN | Delete an export or archive package |
| `POST` | `/api/sakerhetskopia/ladda-upp-export` | SYSADMIN | Upload a whole export (multipart field `fil`): `export-….tar.gz` from *Ladda ner*, a zip with the folder `export-…`, or an encrypted `export-….tar.gz.gpg`. An unencrypted export is unpacked and checked against `MANIFEST.sha256` before it is saved in the export folder; `400` when it is not an export or does not match. Read it in with `ATERSTALL` and `export=<name>` |

## Log

| Method | Path | Who | Does |
|---|---|---|---|
| `GET` | `/api/logg/export` | REVISOR | The audit log as CSV |
| `GET` | `/api/logg/verifiera` | REVISOR | Check the audit log's hash chain (JSON) |
