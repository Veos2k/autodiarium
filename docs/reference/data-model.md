# Data model

Autodiarium keeps everything in one SQLite database (`DIARIUM_DB`) and one folder of files (`DIARIUM_STORE`). The schema
is created and updated by `diarium.db.init_db()` and `diarium.db.connect()`; a few modules create their own tables when
first used (`lagkallor.forbered()`, `ihp`). Names are Swedish; see the [glossary](glossary.md).

## The file store

Every file is stored once, named by the SHA-256 of its content:

```
<DIARIUM_STORE>/<first two hex characters>/<sha256>
```

Files are written to a temporary name, renamed, and made read-only (mode 444). Reading a file checks its hash. The
same content registered twice is stored once. A file is never changed: derived content (recognised text, PDF/A,
masked copies) is a new file. When a document is disposed of or voided, its files are removed from the store and
the database keeps only the registry details.

## The audit log

`audit_logg` has one row per change and per AI tool call:

| Column | Meaning |
|---|---|
| `ts` | UTC time, `YYYY-MM-DDTHH:MM:SSZ` |
| `aktor_typ`, `aktor_id` | Who: `ANVANDARE` and the user id, `AI`, or `SYSTEM` (with for example `diarium-init`, `watcher`, `imap`) |
| `atgard` | What: `CREATE`, `UPDATE`, `DELETE`, `CALL` (AI tool), `EXPORT`, `KONTROLL` and others |
| `tabell`, `rad_id` | Which row |
| `fore`, `efter` | Values before and after (JSON or text). Document text is never logged. |
| `orsak`, `kanal` | The reason, and where it came from (for example `mcp:handling_klassa`, `via chatten`, `sakerhetskopia`) |
| `modell`, `manual_version` | For AI rows: the model and the version of the AI's instructions |
| `prev_hash`, `hash` | The chain |

`hash` = SHA-256 of `prev_hash` followed by the row's fields as JSON (keys sorted, UTF-8, `ensure_ascii=False`),
where `prev_hash` is the previous row's `hash`. Changing or deleting a row breaks the chain from that row on;
`diarium-verifiera` finds it. SQLite triggers (`tg_audit_no_update`, `tg_audit_no_delete`) also refuse updates and
deletes through SQL.

The log contains personal data (names in `fore` and `efter`). It is kept like the diarium itself.

## Search

`fts_handling` is an SQLite FTS5 table with each document's description and the text of all its files. Autodiarium maintains it
itself (`service.fts_uppdatera`); `diarium-import` rebuilds it.
`fts_handling_ord` is an FTS5 `fts5vocab` view of the words in `fts_handling`. It holds no data of its own. The search
(`soklista.utoka`) uses it to find compound words: a word inside longer words, and the parts of a compound word.

## Tables

The important columns are explained; the others are named. Times are ISO 8601 strings.

### `anvandare`

Users. `roll` is `SYSADMIN`, `ADMIN`, `BESLUTSFATTARE`, `REVISOR`, `EHT` or `HUVUDMAN` (the governing body, 2026-10-24; see [roles](roles.md)). `token_hash` is the SHA-256 of the login code. `far_besluta = 1` when the person is in the delegation decision in force.

All columns: `id`, `namn`, `epost`, `roll`, `aktiv`, `delegation_ref`, `token_hash`, `far_besluta`, `guide`, `tema`, `datumformat`, `tur_klar_at` (when the person finished or closed the guided tour; empty: it starts by itself at the next page view, `tur.py`), `dag1_dold` (1 when the user dismissed the 5-step "Dag 1 – Kom igång" checklist on Idag), `idag_visa_alla` (1 when the user checked "Visa alla" in "Väntar på dig" on Idag to unfold all non-empty steps simultaneously), `epost_ny` and `epost_paminn` (1: the person wants an e-mail when something new waits for them, and a daily reminder about what is overdue), `epost_vecka` and `epost_vecka_at` (1: optional Monday morning weekly summary of counts and links, and the last ISO week `YYYY-Www` sent), `epost_valt` (1 when the person has made a choice under Mitt konto; 0: the mails about new items are on, E7 in docs/plan/2026-11-19_en_sida_samtal_notiser.md), `epost_sorter` (JSON list of the kinds to mail, keys of `epostnotis.SORTER`; empty: all kinds the role can get), `epost_paminn_at` (the day the last reminder check ran, `epostnotis.py`), `rorelse` (`PA`, `AV` or empty: as the theme says), `notiser_lasta_at` (when the person last clicked Markera som lästa; older role notices are hidden), `losen_hash` (the password, only as a hash; login is e-mail and password plus a code or link from the e-mail, see `inlogg_steg2`), `aterhall_epost` (a second address for a lost password), `epost_verifierad_at` and `aterhall_verifierad_at` (when each address was verified), `aktiverad_at` (when the person set a password the first time; until then the account is not active), `forsta_inlogg_utan_kod_till` (until then the next login may skip the code: set for 30 minutes when the activation link is clicked on an account that is not active yet, since the click already proved the mailbox; used once, `konto.ta_forsta_inlogg`), `forsta_inlogg_hash` (the hash of the cookie the activation link set: the skip works only in that browser, 2026-11-18), `uppdrag` (the board member's assignment, for example "Ordförande" or "Ledamot, ansvarig för regelefterlevnad"; set by the system administrator under Användare for `HUVUDMAN` accounts and shown with the in-app signatures, styrelsens rum S1). An old database may still have the unused columns `passkeys` and `farg_topp` (the coloured header in v2026.11.18.2, removed the same day)


### `ui_minne`

Which collapsible parts of a page a person has open (user 2026-11-02: "the system should remember next time you log
in"). One row per person and part. A display choice, not diary data: not audit-logged. Written by
`POST /api/konto/oppna-delar`, read for every page (`ui._minns`, `{{ minns("eht-vantar") }}` in the templates). At
most 200 rows per person.

| Column | Meaning |
|---|---|
| `anvandare_id` | The person |
| `nyckel` | The part, the value of `details[data-minns]` (for example `eht-vantar`, `eht-utan`, `eht-arenden`) |
| `oppen` | `1` open, `0` closed |

### `arende`

A case. Requests have their own case.

| Column | Meaning |
|---|---|
| `arende_nr` | The case number, `YYYY-NNNN` |
| `typ` | `ARENDE`, a case type such as `KRANKNING` (the student-case types are `KRANKNING`, `ELEVHALSA`, `FRANVARO`; `SKADEGORELSE` is a normal case in the diarium since 2026-10-24, and `KLAGOMAL` and `OLYCKA` since 2026-11-03), `KLAGOMAL` is a klagomål to the huvudman (the board's process) and `KLAGOMAL_SKOLA` a klagomål to the school (since 2026-11-16: the principal is responsible and gets the tasks `SKOLA_BEKRAFTA` and `SKOLA_SVARA`; not sent to the board), `PU_INCIDENT` (a personal data breach: `tidsmal_at` is 72 hours after the school learned of it, with a task `mall` `IMY_72H`), `GDPR_RADERING` (a GDPR article 17 erasure request: `tidsmal_at` is 1 calendar month per art. 12.3–12.4 GDPR, hidden from `/oppet`, with pre-filled standard refusal reply and 1-click PDF registration + e-mail + close via `gdpr_radering.py`), or `BEGARAN_TF` / `BEGARAN_GDPR` |
| `status` | `OPPEN` or `AVSLUTAD` |
| `tilldelad_id` | The user the case is assigned to |
| `tidsmal_at` | The target time for the case (ISO time) |
| `allvar` | For a kränkning: what it concerns (`eht_mallar.ALLVAR`), chosen when the case was created (2026-10-25). Decides, with the step Dokumentera vad som hände and the AI sorting, whether the law requires a notice to the principal and a report to the governing body (`eht.lagen_kraver`) |
| `allvar_omprovad` | For a kränkning: what it concerns after a review, when the investigation shows it is allvarlig, upprepad or by staff although the step Dokumentera said otherwise (JSON `allvar`, `skal`, `at`; `eht.omprova_allvar`, G3 in [plan](../plan/2026-12-05_genomgang_fel.md)). Comes before every other source in `eht.arende_allvar` |
| `omrade` | For a klagomål (`KLAGOMAL` or `KLAGOMAL_SKOLA`): what it concerns, a key in `service.OMRADEN` (K11, [plan](../plan/2026-11-16_styrelsens_sidor.md)). The board's statistics count klagomål per area |
| `anonym`, `anonymiserad_at` | The anonymized copy of a closed student case (JSON, `eht_anonym.py`) and when it was made. The governing body and the auditor read only this copy, and only after a person approved it. Cleared when the case is opened again |
| `anonym_godkand_at`, `anonym_godkand_av` | When and by whom (user id) the anonymous copy was read and approved (säkerhetsgranskningen pass 03, punkt 34). Cleared when the copy is made again. Until then the huvudman and the revisor see only the number, the title and the dates |
| `avslut_anteckning` | What was investigated and done, written when the case was closed. A new closing adds its note after the old one. For a student case the text is not copied into the audit log |
| `bevaras_till` | Earliest disposal date for the case row; empty means kept forever. One rule, `service.arende_gallringstid`: the longest `bevaras_till` among the records in the case (a record with no date keeps the case forever), never shorter than 7 years from `oppnad_at`, and never shorter than the process gives for a case with a stored `process_kod` or a type in `service.ARENDE_GOLV_PROCESS` (ELEVHALSA: 3.3). The records requested in a begäran do not count. Recomputed when the records in the case change (linked, classified, edited, removed, disposed of, voided) and when the type changes. The case page and the archive package compute it live with the same function |
| `anmalan_data` | For a student case that came in through the public report form `/anmal` (JSON). `original`: the reporter's own words, verbatim (they can name people; only EHT and the principal see them); `roll`, `at`. From 2026-10-26: `epost`, `anmalare` (name derived from the e-mail), `lost` (has it stopped), `uppfoljning` (planned follow-up date) and, after the reporter answered the follow-up link, `uppfoljning_svar` (`fungerar`, `text`, `at`). After the AI has sorted the report (`eht_ai.sortera_anmalan`): `sort_nyckel` (a key in `eht.ANMAL_GRUPPER`), `sort` (its text, or the AI's words for "Något annat"), `sammanfattning`, the fields of the first form of the case type that the report tells (for example `datum`, `plats`, `former`, `allvar`, `vad`, `direkt`), and `sorterad` (`av`, `at`, `kontroll`: whether the AI's check against the report was done and what it corrected). From 2026-11-01: `allvar_val` (the reporter's choice, a key in `eht.ANMAL_ALLVAR`), `allvar` with `allvar_av` `ANMALAREN` (the reporter's assessment; the AI does not change it), `spar` (`ANMALAREN`: a single kränkning the reporter handles alone, `eht_vanlig.py`; `ELEVHALSAN`: the student health team and the principal), `till_elevhalsan` (`at`, `orsak`: when and why a case left the track `ANMALAREN`), `upprepning` (`antal`, `fragad_at`, and after the answer `svar`, `varfor`, `at`) and `avslutad_av_sig_sjalv`. From 2026-11-02: `svar`, the reporter's answers to questions (a list of `fragor`, `svar`, `ovrigt`, `at`; `eht_komplettera.svara`), which the AI reads when it sorts the report again. The same-named fields pre-fill the case's first task form. Older reports (before 2026-10-24) have the fields the reporter chose in the form instead of `original` |
| `handelse_id` | The event the student case belongs to: the id of the first case in the event. Each student has an own case (secrecy), so an event that involves several students has several cases with the same `handelse_id`. Empty: the case stands alone. Set by `service.eget_elevarende` |

All columns: `id`, `arende_nr`, `rubrik`, `typ`, `process_kod`, `status`, `oppnad_at`, `avslutad_at`, `tilldelad_id`, `tidsmal_at`, `sekretess_lagrum`, `bevaras_till`, `avslut_anteckning`, `anmalan_data`, `oklara_namn`, `handelse_id`, `allvar`, `anonym`, `anonymiserad_at`, `anonym_godkand_at`, `anonym_godkand_av`, `omrade`, `gallringsstopp_at`, `gallringsstopp_av`, `gallringsstopp_typ`, `gallringsstopp_skal` (manual case-wide legal hold stopping disposal for all documents in the case), `ersatt_av` (the case was filed on the wrong side of the student-health fence: a new case of the right type took over its documents, `service.arende_ersatt`. The old case is closed and kept; it is hidden from lists and statistics and shown only to REVISOR)

### `arende_deltagare`

The people and units involved in a case: the pupil, the guardians, staff, the counterparty, a unit or a class. One row
per participant. The rules of the pupil case module:

- The pupil's name only exists in this table, never in a description or in another structured column. The free text a person writes in the case's forms (`arende_uppgift.data`, `arende.anmalan_data`) is case documentation, like a note, and may mention names. Only the student health team and the principal see it.
- The description of the case and of its documents is public (it is shown in the registry) and must not contain names.
- A protected identity is not marked at all: the person already has a new name and personal identity number, and a mark would single them out. The column `skyddad_identitet` is kept but is always `0`.
- The AI and the public report form may add participants (decision by the user 2026-10-21: the AI does as much as it can, a person reviews). The audit row shows who added them (`AI`, `SYSTEM` or the user). A participant found in the school register is linked with `person_id`.

| Column | Meaning |
|---|---|
| `arende_id` | The case |
| `roll` | `ELEV`, `VARDNADSHAVARE`, `PERSONAL`, `MOTPART`, `ENHET` or `KLASS` |
| `namn` | The name of the participant. For `ENHET` and `KLASS` the name of the unit or the class |
| `enhet` | The unit (school, department, class) the participant belongs to. For a pupil: the class when they were added (trigger `deltagare_klass_ny`). It is not changed when the pupil moves up a year |
| `klass_enhet` | The pupil's `person.enhet` when they were added, so that a preschool case stays a preschool case (OSL 23:1) after the child starts school |
| `skyddad_identitet` | Not used (always `0`); see above |
| `tillagd_av`, `tillagd_at` | Who added the participant and when (ISO time) |
| `person_id` | The person in the school register (`person`), if the participant was added from it. The student card lists the cases through this link |
| `del_roll` | The pupil's or staff member's part in what happened (user 2026-11-02, case 2026-0021): `UTSATT` (was harmed), `UTOVARE` (harmed someone), `ANNAN` (saw it or took part) or `MED` (in the event, part not known yet; no badge is shown). Empty counts as `UTSATT` for a pupil (older rows). Only a harmed pupil gets an own case in the event; the others stay in the case with their part. `service.ARENDETS_ELEV` (the case's own pupil) is `UTSATT`, `MED` or empty. Staff are never `UTSATT`. The reporter does not choose it (user 2026-11-02: it made reporting harder): when a report on `/anmal` names several pupils they all start as `MED` in one case, and the AI sets the part while sorting the report (`eht.anmal_delar`); every pupil who was harmed then gets an own case (two pupils who fought are both `UTSATT`). It can be changed on the case page (`POST /api/eht/arenden/{id}/deltagare/{did}/del`) |

All columns: `id`, `arende_id`, `roll`, `namn`, `enhet`, `skyddad_identitet`, `tillagd_av`, `tillagd_at`, `person_id`, `del_roll`

### `arende_uppgift`

A task in the case: what is to be done, who is responsible for it and when it is due. The task is done when `klar_at`
is set.

| Column | Meaning |
|---|---|
| `arende_id` | The case |
| `text` | What is to be done |
| `ansvarig` | The user responsible for the task |
| `tidsmal_at` | The day the task is due (`YYYY-MM-DD`) |
| `klar_av`, `klar_at` | Who marked the task as done and when (ISO time) |
| `skapad_av`, `skapad_at` | Who created the task and when (ISO time) |
| `mall` | The task's form in `eht_mallar.py` (for example `INFORMERA_REKTOR`, `UTRED`, `ATGARDER`, `FOLJ_UPP`, `FOREMAL_ATERLAMNA`, `FOREMAL_VH`, `FOREMAL_POLIS`, `FOREMAL_ESKALERAD`), or empty for a task without a form |
| `data` | JSON. `utkast` and `utkast_av` (`AI` or `ANVANDARE`): a saved draft; the AI never overwrites a person's draft. `grund`: a fingerprint of what the AI read for its draft; in the background the AI does not fill the form again while it is the same (2026-10-26). `varden`, `handling_id`, `resultat`: what was submitted, the document it was saved as, and what the button did. `underlag_sett_at`, `underlag_sett_av`: someone looked over the done step after the reporter answered late (2026-11-03). `imy` (`ANMALD` or `INTE_ANMALD`): for the IMY step of a personal data incident (`mall = 'IMY_72H'`), whether IMY was notified; shown to the board (styrelsens rum S8) |
| `ansvarig_epost`, `ansvarig_person_id`, `ansvarig_namn` | Staff assignee behind Porten without a diary login (PU1–PU6, user decision 2026-12-07): verified lower-case e-mail, optional `person.id` (`typ = 'PERSONAL'`), and display name (`ansvarig` is `NULL`) |
| `instruktion` | Optional short instruction from the case handler to the assignee (max 500 chars; shown only behind Porten / in the diary, never sent in e-mail) |
| `klar_av_epost`, `svar_text`, `svar_handling_id` | When completed behind Porten: staff e-mail, optional short written note, and the created `UPPRATTAD` document (`handling.id`) |
| `ny_notis_at`, `paminnelse_at`, `eskalerad_at` | Timestamps for initial assignment e-mail, latest reminder e-mail, and automatic escalation to principal (`FOREMAL_ATERLAMNA` overdue/day 3–4) |

All columns: `id`, `arende_id`, `text`, `ansvarig`, `tidsmal_at`, `klar_av`, `klar_at`, `skapad_av`, `skapad_at`, `mall`, `data`, `ansvarig_epost`, `ansvarig_person_id`, `ansvarig_namn`, `instruktion`, `klar_av_epost`, `svar_text`, `svar_handling_id`, `ny_notis_at`, `paminnelse_at`, `eskalerad_at`

### `arende_inbjudan`

The principal invites a user in the student health team to a case that is not a student case (user decision
2026-11-03). The invited user sees only that case in EHT, reads its documents and adds notes and files. A one-time
migration (`installning` key `klagomal_olycka_ut`) invited the EHT users who were already working in an open
`KLAGOMAL` or `OLYCKA` case when those types left EHT.

| Column | Meaning |
|---|---|
| `arende_id` | The case |
| `anvandare_id` | The invited user (role `EHT`) |
| `inbjuden_av`, `inbjuden_at` | Who invited them and when (empty `inbjuden_av` for the migration) |

All columns: `arende_id`, `anvandare_id`, `inbjuden_av`, `inbjuden_at`

### `arende_lank`

A cross-reference between cases (`overklagande.py`). `typ` `OVERKLAGANDE_AV`: `from_id` is the appeal's case and `till_id` the case with the decision. `RELATERAT` applies both ways.

All columns: `id`, `from_id`, `till_id`, `typ`, `skapad_at`, `skapad_av`

### `anmal_komplettering`

Follow-up questions to the staff member who reported through `/anmal` (`eht_komplettera.py`, user decision 2026-10-26).
The reporter has no account, so the questions go as a link in an e-mail.

| Column | Meaning |
|---|---|
| `arende_id` | The student case (one row per event: the cases in the same event share it) |
| `token_hash` | SHA-256 of the link's code. The code itself is never stored |
| `fragor` | JSON list of the questions, with names from the school register replaced by `[namn]` |
| `skapad_at`, `skapad_av` | When, and `AI` or the user's id |
| `giltig_till` | The link works until then (14 days), once, and only while the case is open. Questions (`KOMPLETTERING`) also work 14 days after a person closed the case; the answer is then registered in the closed case (user decision 2026-11-03) |
| `status` | `VANTAR`, `BESVARAD`, `AVBOJD` (nothing more to add) or `STANGD` (the case was closed, the e-mail could not be sent, or EHT saved the Följ upp task) |
| `sort` | `KOMPLETTERING` (questions) or `UPPFOLJNING`: the reporter follows up on the planned date whether it has stopped (2026-10-26; the link is in the receipt), or `UPPREPAD`: the student is in another kränkning report the same school year, and the reporter decides whether it is a repeated kränkning (`eht_vanlig.fraga_upprepning`, 2026-11-01; `skapad_av` `SYSTEM`) |
| `planerad` | For `UPPFOLJNING`: the date the reporter chose in `/anmal` |
| `paminnelse_fore_at`, `paminnelse_efter_at` | When the agent loop (`eht_komplettera.paminn`) sent the reminder the day before, and the one the day after when there was no answer. For `KOMPLETTERING` and `UPPREPAD`, `paminnelse_fore_at` is the one reminder after 1 working day without an answer (`paminn_fragor`, 2026-11-03). Each reminder has a new link; `token_hash` is replaced, so the older link stops working |
| `besvarad_at`, `handling_id` | When the reporter answered, and the answer as an incoming document in the case |

All columns: `id`, `arende_id`, `token_hash`, `fragor`, `skapad_at`, `skapad_av`, `giltig_till`, `status`, `besvarad_at`, `handling_id`, `sort`, `planerad`, `paminnelse_fore_at`, `paminnelse_efter_at`

### `anmal_fil`

A file the reporter attached to a report on the pupil path of `/lamna-in` (E2, docs/plan/2026-11-19_en_sida_samtal_notiser.md). Working material, saved with the draft (`utkast_id` = `anmal_utkast.id`). When the report is sent from the link each file becomes an incoming document in the case (`eht.anmal_filer`) and the row is deleted; it is also deleted with the draft.

All columns: `id`, `utkast_id`, `filnamn`, `mime`, `storlek`, `data`

### `porten` and `porten_rad`

The gate in front of `/lamna-in` (P1–P7, `porten.py`, docs/plan/2026-11-19_porten.md; PU7 2026-12-07). One `porten` row per link: `lank_hash` (SHA-256 of the link code) until `lank_till` (30 minutes); when the button is used `lank_hash` is cleared and `sess_hash` (SHA-256 of the cookie `lamna_in`) is valid until `sess_till` (12 hours by default, or 7 days when `kom_ihag = 1`). `epost` is the confirmed address (lower case), `dator` the start of a hash of the client address (for the limit of 10 links an hour), `val` the path the person was going to. `porten_rad` holds the help chat: `fran` `PERSON` (names from the school register saved as [namn]) or `AI`. Rows are deleted when the person clicks *Byt e-postadress* and by `porten.rensa` when they expire. The chat window itself is the same as in the diary (G54, `porten_chatt.py`); the browser keeps the visible conversation, and the rows here are used for the question limit and retention.

All columns: `porten`: `id`, `epost`, `dator`, `lank_hash`, `lank_till`, `sess_hash`, `sess_till`, `val`, `skapad_at`, `kom_ihag`. `porten_rad`: `id`, `porten_id`, `fran`, `text`, `skapad_at`


### `tjanstebegaran` and `tjanstebegaran_handling`

Staff who need diary information for their work (TJ1–TJ12, `tjanst.py`, docs/plan/2026-11-19_tjanstebehov.md). Not a TF request and not a case: working material. `tjanstebegaran.epost` is the address the gate confirmed; `uppdrag` a key in `tjanst.UPPDRAG`; `vad`, `varfor` and the optional `arende_nr` are the person's own words. `status`: `NY` (waits for an answer), `KLAR`, `AVSLAGEN` (with `skal`); `ELEVHALSAN` only in rows from before 2026-11-20, when the student health team decided in a second step; such a row is tested again like `NY`. `oppen_till` is when the released documents stop showing (7 days, user decision 2026-11-20; rows from before have 14). `tjanstebegaran_handling` has one row per chosen document: `niva` (`OPPEN`, `BEHOV`, `ELEVHALSAN`), `status` (`UTLAMNAD`; `VANTAR` and `NEJ` only in old rows), `grund` (`OPPEN` or `BEHOV`; `MEN`, `SAMTYCKE`, `NEJ` only in old rows), who decided and when, and `oppnad_at` (first view). Rows are deleted a year after the decision (`tjanst.rensa`, called from `inlamning.rensa`); the audit log stays.

All columns: `tjanstebegaran`: `id`, `epost`, `uppdrag`, `vad`, `varfor`, `arende_nr`, `status`, `skapad_at`, `beslut_av`, `beslut_at`, `skal`, `oppen_till`. `tjanstebegaran_handling`: `tjanstebegaran_id`, `handling_id`, `niva`, `status`, `grund`, `beslut_av`, `beslut_at`, `oppnad_at`

### `tjanstebegaran_ai` and `tjanstebegaran_urval`

The AI's proposal and the working selection for a staff request (TJ13–TJ19, docs/plan/2026-11-19_tjanstebehov.md).
`tjanstebegaran_ai` has one row when the AI has gone through the request (`klar_at`, `sokord` as a JSON list, `fel`
when there was no proposal, `notering` with what the approver needs to know, e.g. that a name fits several pupils, TJ26;
`kommentar` with the AI's own short comment to the approver, TJ28; `avsla` 1 when the AI proposes to say no, TJ29); the AI goes through each request once. `tjanstebegaran_urval` has one row per document in
the selection on `/tjanst/{id}`: `kalla` `AI` (the proposal) or `MANNISKA` (added from the search), `ai_lamna` (1, 0 or
NULL when the AI did not judge it) and `ai_skal` (the AI's short reason, no names), `vald` (ticked) and `andrad_at`.
The AI never overwrites `vald` on a row a person has added. Both are deleted with the request (`tjanst.rensa`).

All columns: `tjanstebegaran_ai`: `tjanstebegaran_id`, `klar_at`, `sokord`, `fel`, `notering`, `kommentar`, `avsla`. `tjanstebegaran_urval`:
`tjanstebegaran_id`, `handling_id`, `kalla`, `ai_lamna`, `ai_skal`, `vald`, `andrad_at`

### `samtal` and `samtal_rad`

A chat with the AI assistant instead of a question form (E5, `samtal.py`). `sort` `ANMALAN`: a question about a report (`komplettering_id` = `anmal_komplettering.id`; the link is the question's). `sort` `FIL`: questions about files handed in (`inlamning.samtal_id`; `token_hash` is the SHA-256 of the link code). `status` `OPPET` or `KLART`; `svar` counts the person's messages (max 12); `giltig_till` 14 days. `samtal_rad.fran` is `AI`, `PERSON` or `SKOLAN`. When a report chat is done its messages become the document "Komplettering av anmälan" and the rows are deleted; file chats are deleted with the `inlamning` rows after 90 days.

All columns: `samtal`: `id`, `sort`, `komplettering_id`, `token_hash`, `epost`, `status`, `svar`, `skapad_at`, `giltig_till`, `klart_at`. `samtal_rad`: `id`, `samtal_id`, `fran`, `text`, `skapad_at`

### `anmal_utkast`

A report from `/anmal` that waits until the reporter has verified the e-mail address (`eht_utkast.py`, user decision
2026-11-01). It is working material, not an official document (the user confirmed): the row is deleted when the
reporter sends the report from the link, and by the agent loop (`eht_utkast.rensa`) after 24 hours.

| Column | Meaning |
|---|---|
| `token_hash` | SHA-256 of the link's code. The code itself is never stored |
| `epost` | The address the link was sent to; the report keeps it when sent from the link |
| `data` | JSON: the form as the reporter filled it in (`eht.anmal_las`) |
| `skapad_at`, `giltig_till` | When, and until when the link works (24 hours) |

All columns: `id`, `token_hash`, `epost`, `data`, `skapad_at`, `giltig_till`


### `inlamning`

A file that staff handed in on `/lamna-in` (`inlamning.py`, docs/plan/2026-11-19_lamna_in.md). Working material, not an
official document: the file is kept in `data` until it is decided, not in the file store. When it is registered it
becomes a `handling` (`handling_id`) and `data` is emptied; when it is not kept `data` and `vad` are emptied at once.
The agent loop (`inlamning.rensa`) deletes drafts after 24 hours and decided rows after 90 days.

| Column | Meaning |
|---|---|
| `token_hash` | SHA-256 of the link's code, while `UTKAST`. One code for all files handed in together |
| `status` | `UTKAST`, `VANTAR_AI`, `BEDOMD` (the registrar decides), `REGISTRERAD`, `FANNS` (the file was already in the diary) or `AVVISAD` |
| `epost`, `namn` | The verified work e-mail, and the name from the school register (or from the address) |
| `vad`, `riktning` | What the person wrote about the file, and `INKOMMEN` or `UPPRATTAD` |
| `kanal`, `datum` | How and when it came to the school, as in Skapa → Filer (added 2026-11-19 by migration; empty date: today) |
| `filnamn`, `mime`, `storlek`, `sha256`, `data` | The file |
| `ai_forslag`, `ai_skal`, `ai_at` | The AI's proposal (`SPARA`, `SPARA_INTE`, `OSAKER`) and short reason, no names |
| `beslut_av`, `beslut_at`, `beslut_skal`, `mejl_fel` | Who decided (`AI` or a user id), when, the reason mailed to the person, and the mail error if any |
| `handling_id` | The document, when registered (or the one that already had the same file) |

All columns: `id`, `token_hash`, `status`, `epost`, `namn`, `vad`, `riktning`, `kanal`, `datum`, `filnamn`, `mime`, `storlek`, `sha256`,, `ai_elev` (1: the AI judged that the file may concern a pupil, E4; never registered automatically), `samtal_id` (the chat about the file, E5)
`data`, `skapad_at`, `giltig_till`, `inlamnad_at`, `ai_forslag`, `ai_skal`, `ai_at`, `beslut_av`, `beslut_at`,
`beslut_skal`, `mejl_fel`, `handling_id`

### `epost_karantan`

Automated/bulk incoming IMAP e-mails held for quick registrar/sysadmin triage on Idag before receiving a diary number (`epost_filter.py`, `docs/plan/2026-12-16_epost_filter.md`, 29 kap. 16 e § skollagen). Raw `.eml` bytes live in `Store` (`fil_sha256`) while waiting; discarding deletes both the row and any unreferenced blob, and promoting calls `intake.ingest` with the original `inkom_at` preserved.

All columns: `id`, `message_id`, `avsandare`, `mottagare`, `amne`, `utdrag`, `orsak`, `inkom_at`, `skapad_at`, `fil_sha256`, `fil_storlek`

### `diariemapp_fil`

The manifest of the diarium folder on the file server (`diariemapp.py`): every file and folder that Autodiarium itself
wrote there. Only these are changed or deleted, and only while their `etag` is the one stored. Not emptied by the practice
reset (`ovningslage._RADERA_ORDNING`): after the reset the writer must still know its files, to remove the practice data.

| Column | Meaning |
|---|---|
| `sokvag` | Primary key. Path relative to the folder, NFC, `/`-separated; a folder ends with `/` |
| `nyckel` | The source: `fil:<id>`, `arende:<id>`, `forteckning`, `las-mig:md`/`las-mig:pdf`, `styrdokument:<nyckel>`, `ihp`, `rutin:md`/`rutin:pdf`, `arende-mall`, `kontroll:<namn>`, `styrdokument-forteckning`, or `mapp` for a folder Autodiarium created |
| `sha256` | SHA-256 of the uploaded bytes (NULL for folders) |
| `kalla_hash` | Generated files: SHA-256 of the deterministic input (markdown or the CSV of the register). xlsx and pdf are rebuilt only when it changes |
| `etag` | The file server's etag after put or move |
| `status` | `OK`; `KONFLIKT` (changed by someone else: never touched, shown on `/diariemapp`); `BORTTAGEN` (tombstone, kept 400 days: a file that comes back with the same SHA-256 is deleted again) |
| `andrad_at` | When the row last changed (UTC) |

All columns: `sokvag`, `nyckel`, `sha256`, `kalla_hash`, `etag`, `status`, `andrad_at`

### `huvudman_anmalan`

A report or an alarm to the governing body (user decision 2026-10-24). The principal reports a kränkning
(`eht.anmal_krankning`, skollagen 6 kap. 10 §) or a truancy investigation (the form Anmäl till huvudmannen, 7 kap.
19 a §); the student health team or the principal raises an alarm about a serious student case. The governing body
(role `HUVUDMAN`) sees only these rows and the case's state, at `/huvudman`.

| Column | Meaning |
|---|---|
| `arende_id` | The student case |
| `sort` | `KRANKNING`, `FRANVARO` or `LARM` |
| `skal` | For an alarm: the reason, one of `eht.LARM_SKAL` |
| `data` | JSON: what the governing body sees (`eht.HUVUDMAN_FALT`): choices (`datum`, `plats`, `former`, `allvar`, `utredning_startad`, `omfattning`) and two short texts that the principal has read and approved, without names (`sammanfattning`, `atgarder`, AH1). The texts are removed when the report's document is disposed of |
| `skickad_at`, `skickad_av` | When and by whom it was sent |
| `handling_id` | The report as a document in the case (an alarm has none) |
| `sedd_at`, `sedd_av` | When the governing body marked it as read |
| `avslutad_at`, `avslutad_av` | When the board ended its follow-up (the assessment `RACKER`, `huvudman_ansvar.py`, 2026-11-15) |

### `huvudman_steg`

What the board does with a report (`huvudman_ansvar.py`, plan `docs/plan/2026-11-15_huvudmannens_ansvar.md`). Each row
also has an upprättad handling in the case and an audit row without names or free text.

| Column | Meaning |
|---|---|
| `anmalan_id`, `arende_id` | The report and its case |
| `sort` | `BEGARAN` (a request for an account from the principal) or `BEDOMNING` (the board's assessment) |
| `text` | The board's text as the board wrote it (aliases, never shown to the school as such: the handling has the names) |
| `bedomning` | For `BEDOMNING`: `RACKER`, `RACKER_INTE` or `BRIST` |
| `senast` | For `BEGARAN`: the last day for the principal's answer |
| `beslutsform`, `protokoll` | For `BEDOMNING`: `SAMMANTRADE` or `DELEGATION`, and the minutes reference |
| `uppgift_id` | For `BEGARAN`: the principal's task (mall `SVAR_HUVUDMAN`) |
| `handling_id` | The board's handling in the case |
| `svar_at`, `svar_handling_id` | When the principal answered, and the answer as a handling |
| `anonym` | The principal's answer washed for the board, JSON `{key: {"h": checksum, "t": text}}` like `klagomal.anonym` (rule H5) |
| `skapad_at`, `skapad_av` | When and by whom |

All columns: `id`, `arende_id`, `sort`, `skal`, `data`, `skickad_at`, `skickad_av`, `handling_id`, `sedd_at`, `sedd_av`

### `arende_forslag`

Används inte längre (kvar för äldre databaser). Tidigare spärades AI-stödets förslag på ärende här.

All columns: `handling_id`, `arende_id`, `ny_rubrik`, `motivering`, `skapad_at`

### `audit_logg`

The audit log. Append-only (triggers stop updates and deletes), and hash-chained. See below.

All columns: `id`, `ts`, `aktor_typ`, `aktor_id`, `kanal`, `atgard`, `tabell`, `rad_id`, `fore`, `efter`, `orsak`, `modell`, `manual_version`, `prev_hash`, `hash`

### `begaran`

A request for official documents (TF) or personal data (GDPR).

| Column | Meaning |
|---|---|
| `status` | `NY`, `BESLUTAD`, `EXPEDIERAD` (dispatched) and the steps between |
| `tidsmal_at` | The target time for the answer |
| `kalla_handling_id` | The document the request came in as, if any |
| `onskad_form` | `EPOST`, `PAPPER`, `PA_STALLET`, `REKOMMENDERAT` (registered letter with receipt) or `HAMTAS` (collected in person against ID) |
| `ombud_namn`, `ombud_foretrader` | The representative and who they represent (free text, no personal identity number). Optional |
| `fullmakt_handling_id`, `fullmakt_kontrollerad_av`, `fullmakt_kontrollerad_at` | The power of attorney (an incoming document in the case) and who checked it and when. A decision or release needs it checked when there is a representative |
| `adress_kontrollerad_at`, `leverans_skickad_at` | Registered letter: address checked, and the date the letter was sent |
| `mottagningsbevis_at`, `mottagningsbevis_handling_id` | The date the receipt came back, and the receipt as a document if uploaded |
| `legitimation_kontrollerad_av`, `legitimation_kontrollerad_at` | ID checked when secret documents are collected or read on site: who and when, never the ID number |
| `tilldelad_id` | The person the request is assigned to |

All columns: `id`, `arende_id`, `mottagen_at`, `kanal`, `begaran_text`, `kalla_handling_id`, `sokande`, `sokande_kontakt`, `onskad_form`, `tidsmal_at`, `status`, `expedierad_at`, `avgift_kr`, `identitet_verifierad`, `lamnad_at`, `kontroll_notering`, `sokord`, `kommentar`, `ai_forslag_at`, `ai_sokord`, `ai_fel`, `tilldelad_id`, `svar_handling_id`, `svar_epost_at`, `ombud_namn`, `ombud_foretrader`, `fullmakt_handling_id`, `fullmakt_kontrollerad_av`, `fullmakt_kontrollerad_at`, `adress_kontrollerad_at`, `leverans_skickad_at`, `mottagningsbevis_at`, `mottagningsbevis_handling_id`, `legitimation_kontrollerad_av`, `legitimation_kontrollerad_at`, `ai_sokplatser` (where the AI suggests looking), `svar_utkast` (the reply being written), `ingar_av` (the person who searched and found nothing: they may not also send the reply "inget finns", `api._far_skicka`), `sokning_intygad_av`, `sokning_intygad_at` and `sokning_platser` (who certified that the search is complete, when, and where they looked), `tillbaka_at`, `tillbaka_av` and `tillbaka_skal` (sent back from the assessment to Samla handlingar, with the reason), `postadress` (the address for a registered letter), `forlangd_at`, `forlangd_av` and `forlangd_skal` (a GDPR request whose time was extended by two months, article 12.3, with the reason), `utdrag_visa_parter` (1 when the decision-maker chose to show sender and recipient in student cases in the diary extract; kept for the next update of the extract, L1), `myndighet` (1 when requested on behalf of a public authority or municipality, P1-EXT-07), `extern_ref` (external diary/case reference from the authority, included in reply headers), `lagstod` (invoked statutory basis for secrecy-breaking disclosure)

### `overklagande`

An appeal of a decision to refuse or mask (`overklagande.py`). One row per appeal.

| Column | Meaning |
|---|---|
| `begaran_id`, `beslut_id`, `arende_id`, `handling_id` | The request, the appealed decision, the appeal's own case, and the appeal as an incoming document |
| `inkom_at`, `fick_del_at` | The day the appeal arrived, and the day the requester got the decision (`YYYY-MM-DD`). The last day is three weeks later, moved to the next weekday if it is a Saturday, Sunday, public holiday, midsummer eve, Christmas eve or New Year's eve (lag (1930:173) 2 §) |
| `hanvisning_fel` | `1`: the appeal instruction was wrong or missing. The appeal is not dismissed (45 § 2 st. 1 FL) |
| `kr_inkom`, `kr_inkom_at` | `1`: the appeal reached the court of appeal within three weeks, with an optional day. The appeal is not dismissed (45 § 2 st. 2 FL) |
| `status` | `OVERKLAGAD` (deadline check, reconsideration, statement, package), `OVERLAMNAD` (sent to the court), `AVVISAD` (dismissed), `FORFALLEN` (the school released everything, so the appeal lapsed) or `AVGJORD` (the court ruled) |
| `yttrande_*`, `yttrande_handling_id`, `paket_handling_id`, `kammarratt`, `overlamnad_at` | The statement draft, the finished statement and package, the court the package went to (from the setting at that time) and the day |
| `avvisning_handling_id`, `avvisad_at` | The dismissal decision and the day |
| `omprovning_pagar` | `1` while the school reconsiders the decision (the decision is made on the Beslut page) |
| `omprovning_beslut_id`, `omprovning_at` | The new decision after reconsideration and when. The appeal then covers the new decision |
| `forfallen_at`, `forfallen_handling_id` | The day the appeal lapsed and the letter to the requester |
| `kr_ska_underrattas`, `kr_underrattad_at` | The school changed the decision after the appeal was sent to the court: it must tell the court (reminder), and when that was done |
| `dom_handling_id`, `dom_utfall`, `dom_at`, `dom_atgardad_at` | The ruling, its outcome, the day, and when the school did what it requires |

### `begaran_handling`

The documents that answer a request, with the assessment for each (`status`, `lagrum`, `motivering`) and who proposed it (`kalla`: `AI` or `ANVANDARE`).

All columns: `begaran_id`, `handling_id`, `status`, `lagrum`, `motivering`, `kalla`, `skal`, `tillagd_av`, `tillagd_at`, `ai_granskad_at`, `ai_passar` (`JA`, `NEJ` or `OSAKER`: does a document a person added belong to the request) and `ai_kommentar` (the AI's note, for example sensitive details that may need masking)

### `begaran_kommentar`

Comments on a request, and assignments to a colleague.

All columns: `id`, `begaran_id`, `anvandare_id`, `skapad_at`, `text`, `tilldelad_id`

### `beslut`

A decision on a request: `typ` is `UTLAMNANDE`, `DELVIS_AVSLAG` or `AVSLAG`, with the legal provisions and the reasons. `dokument_fil_id` is the decision document. A cull on `/gallring` is also a decision: `typ` `GALLRING`, no `arende_id`, and `omfattning` is a JSON list of the culled documents (`id`, `lopnr`, `process`, `typ`, never personal data).

All columns: `id`, `arende_id`, `typ`, `omfattning`, `lagrum`, `motivering`, `beslutsfattare`, `webauthn_assertion`, `beslutat_at`, `dokument_fil_id`

### `epost_notis`

What has already been e-mailed to a person about things waiting for them (`epostnotis.py`). `punkt` is the item id from `guide.att_gora` (for example `b12-prova` or `u7`). An item that no longer waits is removed, so it is mailed again if it comes back.

All columns: `anvandare_id`, `punkt`, `skickad_at`

### `handling_lank`

An incoming document (a report from `/anmal`, the e-mail that raised an alarm) that also belongs to the other student cases of the same event (`arende.handelse_id`). The document itself stays in one case (`handling.arende_id`); a link row shows it in each other student's case on the EHT case page, lets EHT open its file, and makes it part of what the AI reads. Only incoming documents are linked: the school's own filled-in forms are about one student. Written by `service.eget_elevarende`.

All columns: `handling_id`, `arende_id`, `lankad_at`

### `delegation`

Delegation decisions: `UTKAST` (draft), `VANTAR` (registered, but `galler_fran` is a later day: `diarium-watch` puts it in force that day, säkerhetsgranskningen pass 03, punkt 11–12), `GALLER` (in force), `UPPHORD` (ended by a newer decision) or `BORTTAGET` (a deleted draft). `personer` is the JSON list of people; `handling_id` is the registered signed copy.

`typ` is `DELEGATION` or `ATERKALLELSE` (a decision that takes the right away from some people). `borttagen_at` is when a draft was deleted, and `ersatt_i_arende` the case number of the decision that made a draft out of date (the diary deleted it).

All columns: `id`, `typ`, `status`, `personer`, `galler_fran`, `skapad_av`, `skapad_at`, `utkast_sha`, `handling_id`, `registrerad_av`, `registrerad_at`, `borttagen_at`, `ersatt_i_arende`

### `fil`

A file of a document. Append-only: a trigger stops deletes and changes, except that a disposed document's file rows lose their text and name.

| Column | Meaning |
|---|---|
| `sha256` | The file's name in the file store |
| `roll` | `ORIGINAL`, `BILAGA` (attachment), `OCR` (recognised text) and others |
| `harledd_fran` | For derived files (for example OCR): the file it was made from |
| `extraherad_text` | The text, for search |

All columns: `id`, `handling_id`, `sha256`, `mime`, `storlek`, `ursprungsnamn`, `roll`, `harledd_fran`, `extraherad_text`, `ocr_konfidens`, `skapad_at`

### `mapp_fil`

The files `diarium-watch` has read in the intake folders, so the same file is never registered twice (2026-10-19).

All columns: `sokvag`, `storlek`, `mtime`, `sha256`, `handling_id`, `hamtad_at`

### `godkannande`

The AI's requests about backups that the system administrator approves or rejects: `VANTAR`, `UTFORD`, `AVSLAGEN`, `UTGANGEN` or `FEL`.

All columns: `id`, `typ`, `args`, `beskrivning`, `skal`, `status`, `skapad_at`, `skapad_av`, `beslutad_at`, `beslutad_av`, `orsak`, `resultat`, `fel`

### `handling`

A document: one row per registered document. The number (`lopnr`/`id`) is never reused.

| Column | Meaning |
|---|---|
| `riktning` | `INKOMMEN` (received) or `UPPRATTAD` (drawn up) |
| `allman_status` | `ALLMAN` (official), `EJ_ALLMAN` (not official), `RINGA_BETYDELSE` (of little importance, need not be registered), `FORE_2027` (came in before the rules applied) |
| `inkom_at` | When it came in (ISO time). A date set on Skapa is stored as `YYYY-MM-DDT12:00:00` without time zone. |
| `upprattad_at` | When it was drawn up |
| `kanal` | How it came in: `MEJL`, `BREV`, `SKANNER`, `UPLOAD`, `TELEFON`, `BESOK`, `DIGITAL`, `USB`, `EGEN` (drawn up), `INTAKE` |
| `sekretess_lagrum` | JSON list of legal provisions in the secrecy marking (a marking, not a decision). A document in a student case has at least `OSL 23:2 st.2` unless a person decided the marking (`service.sekretess_golv`); older documents got it once when the database was opened (setting `elevarende_sekretess_satt`, logged as `SYSTEM`) |
| `sekretess_falt` | JSON list of fields hidden in the public registry because of the marking (`avsandare`, `mottagare`, `beskrivning`) |
| `avsandare`, `upprattad_av` | Who sent an incoming document, and who wrote an upprättad one (an upprättad document has no sender; the lists show `upprattad_av`, or else the user who added it). A name or a function, never a role in brackets: `service.utan_roll` removes "(personal)", "(elev)" and similar that the AI wrote. For what came in through the web forms (`kanal` `WEBB`) the sender is the reporter (`eht.anmalare_text`), and the AI does not change it (user decision 2026-11-03) |
| `process_kod` | The process in the information management plan; decides `bevaras_till` |
| `handlingstyp` | The type of record in the plan (a row under the process); its retention decides `bevaras_till`. Empty: the longest retention in the process, so nothing is disposed of too early |
| `kalla_ref` | The e-mail `Message-ID`, used to avoid registering the same e-mail twice. `manuell:<M-nummer>` (for example `manuell:M-2027-0001`) for a document read back from the diarium folder's manual register (`diariemapp.las_in`); it makes the read-in idempotent |
| `granskad_av` | Who approved the details; empty means *to review* |
| `publik_godkand`, `publik_godkand_av`, `publik_godkand_at` | The registrar approved the blacked-out copies for the open diary (säkerhetsgranskningen pass 03, punkt 10). `publik_godkand` is the fingerprint of the files and of what is blacked out (`bladdra.publik_summa`). When it no longer matches, `/oppet` shows no files of the document until the registrar approves again |
| `publik_nej`, `publik_nej_av`, `publik_nej_at` | The registrar chose not to show the files in the open diary (2026-12-23). Same fingerprint as `publik_godkand`: when something changes, the copy waits for the registrar again. Approving clears these, and choosing not to show clears the approval |
| `auto_godkand_at` | When the AI's suggestions were approved automatically (setting `auto_godkann`, or always for a document saved by a student health form, 2026-10-28). Then `granskad_av` is `AI-stödet (automatiskt)`, and the document is not shown in the open diary until a person approves it, which clears this column |
| `bevaras_till` | Earliest disposal date; empty means kept forever |
| `gallrad_at` | When it was disposed of. The row stays; the files and personal data are removed. |
| `makulerad_at` | When it was voided, with the reason in `makulerad_orsak` |
| `datum_osaker` | `1` when the date of receipt is not known for sure |

All columns: `id`, `arende_id`, `lopnr`, `riktning`, `allman_status`, `inkom_at`, `upprattad_at`, `kanal`, `avsandare`, `mottagare`, `beskrivning`, `sekretess_lagrum`, `sekretess_falt`, `process_kod`, `kalla_ref`, `granskad_av`, `publik_godkand`, `publik_godkand_av`, `publik_godkand_at`, `granskad_at`, `bevaras_till`, `gallrad_at`, `fts`, `embedding`, `datum_osaker`, `ai_vantar` (1 when an unreviewed document has a pre-filled/inherited `process_kod` but is still queued for AI classification of `handlingstyp`, tags, alarm and certainty), `makulerad_at`, `makulerad_orsak`, `auto_godkand_at`, `ai_begaran` (`TF` or `GDPR`: the AI thinks the document is a request, and automatic approval is off, so the suggestion waits for the registrar; empty: no suggestion), `ai_sakerhet` and `ai_sakerhet_skal` (how sure the AI is of its suggestion: `GRON`, `GUL` or `ROD`, with the reasons), `sekretess_ai_at` (when the AI suggested confidentiality; empty: not yet) and `sekretess_ai_begard_at` (someone asked for it now, outside the AI's working hours), `ai_larm` (the alarm the AI raised at intake: `krankning`, `hot`, `vald`, `oro`, `skyddad_identitet`, `tillsyn` or `delgivning`; used to require a stance on confidentiality before approval), `handlingstyp` (the type of document in the information management plan; it sets the retention), `inlamning` (the description of the intake folder the file came from, a hint to the AI), `upprattad_av` (who at the school wrote a document the school drew up; such a document has no sender), `begransad_at`, `begransad_av` and `begransad_skal` (restricted processing, GDPR article 18: the document is kept and can be requested, but it is not culled and the AI does not use it), `gallringsstopp_at`, `gallringsstopp_av`, `gallringsstopp_typ` (`TVIST`, `TILLSYN`, `BEGARAN`, `ANNAT`) and `gallringsstopp_skal` (manual legal hold: stops disposal without hiding the document from search or AI)

### `handling_tagg`

Which tags each document has.

All columns: `handling_id`, `tagg_id`

### `ihp_ai`

The AI's reviews and change proposals for a plan version, bound to the plan's hash (`plan_hash`).

All columns: `id`, `version_id`, `typ`, `status`, `fraga`, `plan_hash`, `resultat_json`, `skapad_at`, `klar_at`

### `ihp_version`

Versions of the information management plan: `UTKAST` (draft), `GALLER` (adopted, in force) or `ERSATT` (replaced), the plan as JSON, who adopted it, and whether findings of the AI review were accepted.

All columns: `id`, `skapad_at`, `skapad_av`, `kalla`, `status`, `plan_json`, `handling_id`, `fastslagen_at`, `fastslagen_av`, `granskning_accepterad`

### `styrdokument`

The governing documents the board adopts (`styrdokument.py`, 2026-10-17). One row per version. `nyckel` is the document (`plan_krankande`, `beslut_gallring` …), `status` is `UTKAST` (waits for signing), `GALLER` (in force), `ERSATT` (replaced by a newer version) or `BORTTAGET` (a deleted draft). `text_md` is the text that was signed (empty for a document written and signed outside the diary). `utkast_sha` is the SHA-256 of the PDF for signing, so the unsigned draft cannot be registered. `handling_id` is the registered signed document, `signering` `DIGITAL`, `PAPPER`, `APPEN` or `PROTOKOLL` (when adopted through a signed board protocol handling `beslut_handling_id` or case `beslut_arende_id` with optional `beslut_paragraf`, SK4 2026-12-16). `ref_id` points to the information management plan version for `nyckel = 'ihp'`. `val` is the decision the board chose when the template offers more than one (`styrdokument.valen`; today only `beslut_dataskyddsombud`: `INGET_DSO` or `DSO`, 2026-12-10); NULL for other documents. `version_nr` is the version that was marked ready for decision (styrelsens rum S6), and `server_signatur` the server's Ed25519 signature of the PDF the board signed in the app (`signering = 'APPEN'`; `signatur.signera_data`/`kontrollera_data`). All documents in force are public on `/styrdokument`, except a personuppgiftsbiträdesavtal unless the setting `publicera_personuppgiftsbitradesavtal` is `pa` (2026-11-03).

All columns: `id`, `nyckel`, `status`, `text_md`, `ref_id`, `skapad_at`, `skapad_av`, `utkast_sha`, `handling_id`, `signering`, `registrerad_at`, `registrerad_av`, `val`, `version_nr`, `server_signatur`, `beslut_handling_id`, `beslut_arende_id`, `beslut_paragraf`


### `styrdok_version`

Styrelsens rum S2 (`styrdok_arbete.py`, [plan](../plan/2026-12-14_styrelsens_rum.md)): the working versions of a governing document, one row per check-in with changes. `nyckel` is the document, `nr` counts from 1 per document (unique with `nyckel`), `text_md` the text, `andring` the one line about what changed, `skapad_at` and `skapad_av` (`anvandare.id`) who checked in and when. `fore_md` is set only on version 1: the text it started from (the template, the draft or the document in force), so that its difference can be shown. `fil_sha256`, `fil_namn` and `fil_mime` are set when the version was uploaded as a file (S4): the original in the file store.

All columns: `id`, `nyckel`, `nr`, `text_md`, `fore_md`, `andring`, `skapad_at`, `skapad_av`, `fil_sha256`, `fil_namn`, `fil_mime`.

### `styrdok_las`

The check-out lock of a governing document (B2, user decision 2026-12-14): `nyckel` (primary key), `anvandare_id` who holds it, `sedan` when it was checked out and `till` when it runs out. A row whose `till` has passed is a free document; the next check-out replaces it. The edit page's pulse moves `till` to 30 minutes ahead, at most 8 hours after `sedan` (F3, proposal).

### `behandling`

The school's processing activities of personal data and whether each needs a DPIA (`dpia.py`, 2026-12-09, plan `docs/plan/2026-12-09_konsekvensbedomningar.md`). `kriterier` is a JSON list of IMY's criteria 1–9 (art. 35.4 list; two or more normally means a DPIA). `dpia` is 1 (needed) or 0 (not needed); `motivering` is required. A row with `dpia = 1` is the governing document `dpia_<id>` in `styrdokument`. `forslag` is the key of the suggestion it was added from. `ai_text`, `ai_status` (`KOR`, `KLAR`, `FEL`), `ai_fel` and `ai_at` hold the local model's DPIA draft. `borttagen_at` removes the row from the list; rows are never deleted.

### `installning`

Settings as key and value. See [Configuration](configuration.md#settings-in-the-database). The diarium folder's
settings (`diariemapp`, `filserver_*`, `diariemapp_intervall`, `diariemapp_kontroll_tid`, `diariemapp_oppna_timmar`,
`diariemapp_oppna_arbetsdagar`) and
its state keys (`diariemapp_senast`, `diariemapp_kontroll`, `diariemapp_fel`, `diariemapp_varningar`, `diariemapp_antal`,
`diariemapp_kor`, `diariemapp_vakt_senast` and the others listed there) are described there too.

All columns: `nyckel`, `varde`

### `jobb`

Background jobs (copies, test restores, exports, archive packages, restore): `VANTAR`, `KOR`, `KLAR` or `FEL`, with steps and result.

All columns: `id`, `typ`, `status`, `skapad_at`, `startad_at`, `klar_at`, `startad_av`, `args`, `steg`, `resultat`, `fel`

### `lagkalla`

The last downloaded text of each law source.

All columns: `kalla`, `text`, `sha256`, `andrad_tom`, `hamtad_at`

### `lagkalla_koll`

Each check of the law texts, with the result.

All columns: `id`, `startad_at`, `klar_at`, `status`, `resultat_json`

### `maskning`

A masking box on a page of a file (`x0`–`y1` in PDF points, before the page rotation). `status`: `FORSLAG`, `GODKAND` or `BORTTAGEN`. `kalla`: `AI` or a person. `publik` = 1: the public version for the open diary, proposed when the document is classified; it is never part of a request.

All columns: `id`, `fil_id`, `sida`, `x0`, `y0`, `x1`, `y1`, `lagrum`, `kalla`, `status`, `beslut_id`, `skapad_av`, `publik`

### `sekretess_kontroll`

The AI's check before a person changes a document's confidentiality marking (Låt AI-stödet kontrollera). `fore` and `efter` are the marking before and after, `skal` the person's reason, `ai_instammer` and `ai_kommentar` the AI's answer. `anvand_at` is set when the change is saved with this check; a check is used once.

All columns: `id`, `handling_id`, `anvandare_id`, `fore`, `efter`, `skal`, `ai_instammer`, `ai_kommentar`, `skapad_at`, `anvand_at`

### `notis`

Notices to a role or a person, shown in the bell.

All columns: `id`, `ts`, `roll`, `handling_id`, `skal`, `lank`, `lest`, `anvandare_id`

### `person`

The school register: students, staff and guardians. Students and staff are fetched from Google Workspace (`skolregister.py`, Settings → School register) or
the demo school (`kalla = 'DEMO'`). Guardians are not in Google: they are imported from InfoMentor (`kalla = 'INFOMENTOR'`) or added by hand on the student card (`kalla = 'MANUELL'`). The fetch never deletes a row: a person who is no longer in Google gets `aktiv = 0`,
so the student card and earlier cases stay readable. Every view of a card is logged (`READ`, table `person`, no name).
The card never shows records from the school nurse or psychologist (patientdatalagen).

| Column | Meaning |
|---|---|
| `typ` | `ELEV`, `PERSONAL` or `VARDNADSHAVARE` |
| `kalla`, `extern_id` | Where the row comes from (`GOOGLE`, `IMPORT`, `MANUELL`, `INFOMENTOR`, `DEMO`) and its id there. Unique together |
| `epost`, `namn` | E-mail address (optional, e.g. for preschool children) and full name |
| `fornamn`, `efternamn` | Given and family name (each can have several words, from Google `givenName` and `familyName`). Used to link a name in a report to a person |
| `telefon` | A guardian's or staff member's phone number |
| `klass` | A student's class or preschool group (avdelning): the innermost organisational unit in Google, the department field, or from CSV/manual import |
| `titel` | A staff member's title |
| `enhet` | School/unit name or verksamhet (e.g. `Förskola`, `Fritidshem`, `Grundskola`, nullable) |
| `aktiv` | `1` while the person is in the register |
| `slutade_at` | The day `aktiv` became `0` (triggers `person_slutade_ny` and `person_slutade_andrad`), empty for an active person. The retention period counts from it (`skolregister_gallring.py`). People who were already inactive on 2026-12-23 got the day of the update |
| `kon` | The student's gender for the statistics filter: `FLICKA`, `POJKE`, `ANNAT`, or empty (not known). From Google (`gender`), the InfoMentor file (column "Kön") or set by hand on the student card |
| `skydd` | `1` if the person has protected personal data (confidentiality marking or protected registration). Only yes or no; never the kind, the reason or an address. Never shown to the auditor or the chat |
| `synkad_at` | When the row was last fetched or imported (ISO time) |

All columns: `id`, `typ`, `kalla`, `extern_id`, `epost`, `namn`, `fornamn`, `efternamn`, `telefon`, `klass`, `titel`, `enhet`, `aktiv`, `synkad_at`, `skydd`, `kon`

### `person_mentor`

Which staff member is a student's mentor. Built from the Google groups whose address or name starts with
`google_mentor_prefix` (standard `mentor`). Rebuilt at every fetch.

All columns: `elev_id`, `mentor_id`, `kalla`

### `person_vardnadshavare`

A student's guardians. `kalla` is `INFOMENTOR` (the import rebuilds these rows each time) or `MANUELL` (added on the student card).

All columns: `elev_id`, `vh_id`, `kalla`

### `process`

The processes of the information management plan, with retention time (`bevarandetid_ar`) and the archive authority's disposal decision (`gallringsbeslut_ref`).

All columns: `kod`, `namn`, `hantering`, `sekretess_standard`, `bevarandetid_ar`, `forfattningskrav`, `gallringsbeslut_ref`

### `rattelse`

A correction proposal for an approved document's field.

All columns: `id`, `handling_id`, `falt`, `nytt_varde`, `orsak`, `status`

### `anvandare_roll`

Extra roles assigned to a user who holds several roles (decision 2026-12-16). The user's primary role stays in `anvandare.roll`; all held roles are the union of `anvandare.roll` and `anvandare_roll`.

All columns: `anvandare_id`, `roll`

### `session`

Login sessions. `id_hash` is the SHA-256 of the cookie. Never exported.

`visa_som`: the user the system administrator is viewing the app as (read only), or `NULL`.
`aktiv_roll`: the currently selected active role for a multi-role user in this browser session, or `NULL` (uses `anvandare.roll`).
`utgar_at`: optional absolute expiry for "Håll mig inloggad i 7 dagar" (decision 2026-12-17). When set, the session stays valid until `utgar_at` without the 2-hour inactivity timeout; when `NULL`, the standard 2-hour inactivity / 12-hour max rules apply.

All columns: `id_hash`, `anvandare_id`, `skapad_at`, `senast_at`, `visa_som`, `aktiv_roll`, `utgar_at`

### `betrodd_webblasare`

Trusted browsers that may skip step two (e-mail code) for a specific user (decision 2026-12-17). `id_hash` is the SHA-256 of the `betrodd_webb` cookie (400-day `Max-Age`, refreshed on each login). Never exported (`export.HOPPA_OVER`). Cleared on "Logga ut på alla enheter", password change, password reset, account reset, deactivation or deletion.

All columns: `id_hash`, `anvandare_id`, `skapad_at`, `senast_anvand_at`

### `aktivering`

One-time links and codes for setting a password, logging in and recovering an account (2026-10-12). The link or code is stored only as a hash. `typ` is `LANK` or `KOD`; `gjord_for` is `LOSEN`, `INLOGGNING` or `ATERHALL`. `forsoek` counts wrong tries.

All columns: `id`, `anvandare_id`, `typ`, `epost`, `hash`, `gjord_for`, `skapad_at`, `foresl_at`, `forbrukad_at`, `forsoek`

### `inlogg_steg2`

The second step of a password login: a code or a link from the e-mail (two-factor, 2026-10-15). `webblasare_hash` binds the step to the browser where the password was typed. Only hashes are stored. `kom_ihag` and `lita_pa` carry the optional login checkboxes ("Håll mig inloggad i 7 dagar" and "Kom ihåg den här webbläsaren", decision 2026-12-17) through step two.

All columns: `id`, `anvandare_id`, `webblasare_hash`, `kod_hash`, `lank_hash`, `skapad_at`, `forbrukad_at`, `forsoek`, `kom_ihag`, `lita_pa`

### `tagg`

The tags. `godkand = 0` for a proposed tag; `aktiv = 0` for a hidden/retired tag (stays on existing documents, excluded from pickers and AI lists, and survives built-in tag re-seeding on startup).

All columns: `id`, `slug`, `namn`, `facett`, `beskrivning`, `skapad_av`, `godkand`, `aktiv`

### `tagg_kalla`

The documents a proposed tag was proposed for. When the registrar approves the tag it is put on them and the rows
are deleted; when the tag is rejected the rows are deleted.

All columns: `tagg_id`, `handling_id`

### `utlamning_lank`

A personal download link for a decision: `token`, how many downloads are allowed and made, valid until, closed.
`token` holds the sha256 of the link's code, never the code itself, so a copy of the database gives no working links
(security pass 03, item 95). The link is shown only once, when it is made. Older rows were hashed by the migration.

All columns: `id`, `begaran_id`, `beslut_id`, `token`, `max_antal`, `antal`, `skapad_at`, `skapad_av`, `giltig_till`, `senast_hamtad_at`, `aterkallad_at`

### `wiki_forslag`

Proposed wiki page updates after a law change, with the AI's draft.

All columns: `id`, `koll_id`, `sida`, `kalla`, `andringar_json`, `gammal_text`, `ny_text`, `sammanfattning`, `status`, `skapad_at`, `hanterad_at`, `hanterad_av`

### `wiki_uppdatering`

Approved wiki pages. They replace the shipped page with the same id.

All columns: `sida`, `text`, `godkand_at`, `godkand_av`, `forslag_id`

### `huvudman_alias`

The alias the governing body sees instead of a person's name (plan `docs/plan/2026-11-12_huvudmannen_anonymt.md`): `person_id` (primary key), `typ` (the person's type in the register) and `nr`, shown as `Elev 17`, `Personal 4`, `Vårdnadshavare 9`. Set by triggers when a person is first added to a case (`arende_deltagare.person_id`) and never changed, so the same person has the same alias in every case. Only the role `HUVUDMAN` sees aliases; the auditor keeps the per-case letters in the anonymized copy. This is pseudonymization: the school can still link the alias to the person.

### `arende_borttaget`

One row per deleted case (`POST /api/arenden/{id}/ta-bort`): `arende_nr` (primary key), `arende_id`, `typ`, `borttagen_at` and `roll` (the role that deleted it). No heading and no names. `service.arende_skapa` reads it when it picks the next number, so a case number is never used twice.

### `klagomal`

The process around a klagomål to the huvudman (skollagen 4 kap. 7–8 §§). One row per case of type `KLAGOMAL`; the case itself is in `arende`, and the documents are ordinary `handling` rows linked to it.

| Column | Meaning |
|---|---|
| `arende_id` | The case (primary key) |
| `vad`, `enhet`, `arskurs`, `kanal`, `kontakt` | What the complaint is about, the school unit, the year group, how it came in, and how the complainant can be reached. Never names in the open diary |
| `inkom_at` | When the complaint reached the huvudman |
| `bekraftad_at` | When the complainant got a receipt (4 kap. 8 §) |
| `beredare_id` | The person who prepares the case for the board |
| `jav`, `jav_kontrollerat_at` | JSON list of board members who do not take part (name and reason), and when jäv was checked (also when the answer was "no one") |
| `yttrande_begart_at`, `yttrande_senast`, `yttrande_at` | When the rektor's statement was requested, the deadline, and when it came in |
| `underlag_handling_id` | The board memo, as an upprättad handling in the case |
| `beslut_typ`, `beslut_at`, `beslut_motivering` | `INGA_BRISTER` or `BRIST`, with the reasoning. A BRIST needs a motivering |
| `anonym`, `anonym_at`, `underlag_anonymt` | The washed copy of the free text that the governing body sees: JSON `{key: {"h": checksum of the original and the case's name map, "t": washed text}}`, and when it was made. A changed original or a new participant no longer matches the checksum, and the text is hidden until it is washed again (`klagomal.anonymisera`). The key `"g"` (the user id of the registrar) is set when the registrar has read and approved the washed text; without it the board does not see the text (säkerhetsgranskningen pass 03, punkt 39). The original is never changed. `underlag_anonymt` = 1 when the board memo was built from the washed copy |
| `aterkoppling_at`, `atgardad_at` | When the complainant got the written answer, and when the rektor had fixed the fault and reported back |
| `beslut_handling_id` | The board's decision as an upprättad handling, made when the complainant gets the answer (TF 2 kap. 10 §, `klagomal.beslut_handling`, 2026-11-15) |
| `atgard_bedomd_at` | When the board judged that the fault is fixed (skollagen 4 kap. 7 §). A klagomål with `BRIST` is not closed before it (`klagomal.avslut_hinder`) |
| `yttrande_text`, `atgard_text` | The rektor's statement to the board and the report on what the school did about a fault (K1, K2 in `docs/plan/2026-11-15_huvudmannens_ansvar.md`). Washed for the board like the other free text |
| `atgard_kommentar` | The board's reason when the report is not enough (`atgard_bedomd` with `RACKER_INTE`). The step goes back to the rektor |
| `atgard_senast` | Last day for the report when the board found a fault (K3) |
| `beslutsform`, `beslut_protokoll`, `beslut_av` | How the board decided (`SAMMANTRADE` or `DELEGATION`, as `huvudman_steg.beslutsform`), the minutes, and who entered the decision. The decision document says "Införd av" only when that was not the board (K4) |
| `inkom_satt_av` | Who set `inkom_at` by hand (D4). Without it, `inkom_at` is the earliest date among the case's incoming documents, so a complaint that a board member forwarded counts from the original email (D3, `klagomal.inkom_fran_handlingar`) |
| `yttrande_muntligt`, `yttrande_antecknat_av` | `1` when the principal's statement was given orally and recorded by the board, registrar or AI (`beslut av användaren 2026-12-15`), together with the user id who recorded it (`NULL` when no user id is available) |
| `besked_text`, `besked_satt` | The written answer text sent to the complainant and how it was delivered (`EPOST`, `REGISTRATOR`, or `MANUELL`; `beslut av användaren 2026-12-16`) |

### `klagomal_fraga`

The numbered questions to the rektor (`nr` = a, b, c …), with `svar` and `svar_at`.

### `klagomal_handelse`

The chronology in a klagomål, besides the documents: `datum`, `text` and `handling_id` when the event is a document in the diary.

### `huvudman_jav`

Per-user self-declared conflict of interest (*jäv*) for board members (`HUVUDMAN`): `anvandare_id`, `sort` (`KLAGOMAL` or `ANMALAN`), `objekt_id` (`arende_id` or `huvudman_anmalan.id`), and `skapad_at`. Masks the case from that specific user's views while unconflicted board members continue normally. Logged without pupil PII.

### Additional operational columns

- `anvandare.franvarande_till` (`TEXT`) and `anvandare.ersattare_id` (`INTEGER REFERENCES anvandare(id)`): vacation mode end date (ISO) and acting deputy; routes *Att göra*, `epostnotis`, and `service.rektor_id` while active without elevating role/delegation rights.
- `overklagande.malnummer` (`TEXT`): optional administrative court case number (*domstolens målnummer*).
- `begaran.avgift_betald_at` (`TEXT`) and `begaran.avgift_betald_av` (`INTEGER REFERENCES anvandare(id)`): non-blocking accounting timestamp and user id for fee-bearing requests.

