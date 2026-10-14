# Plan – account creation, recovery, secure password delivery (2026-10-12)

Authoritative spec: user-supplied schema, stored in Hindsight as
`autodiarium-account-creation-recovery-and-secure-password-delivery-user-s-proposed-schema-2026-10-12`.
It replaces spec sections 2, 3, 8 and adds 10, 11. Style: ponytail (laziest thing that works) + pythonic-reasoning.

## Decisions locked (user, 2026-10-12)

| # | Question | Answer |
|---|---|---|
| 1 | Word list language | **Swedish** list, ~1000 common words |
| 2 | Decision confirm | **Popup "are you sure?". No passphrase.** Blocker cleared 2026-10-12 – DONE, see OPEN B |
| 3 | `anvandare.passkeys` | **Drop the column** |
| 4 | CLI OS permission | Refuse unless effective uid owns the DB file, or is root |
| 5 | SMTP | Install one, or use Google SMTP. Config only |
| 6 | Code attempt limit | Per account, stored in DB |
| 7 | Numbers | Link 24 h, code 30 min, **10** attempts, **10** new links per day |

No junior on this. Senior does it all.

## Baseline (verified against code, not assumed)

- Login today = one code per user, sha256 in `anvandare.token_hash`. Used by the web form (`POST /inlogg`), by
  Bearer/API, by MCP, and by step-up at decision time (`check_step_up_token`, api.py:526).
- `anvandare.epost` exists, unused for login. `anvandare.passkeys` exists, read by nothing (drop = schema only).
- `epost.py` sends plain text, only when `DIARIUM_SMTP_HOST` is set. `skicka(till, amne, text)` – reuse as is.
- `auth.py`: sessions store only the id hash; `avsluta_alla(conn, anvandare_id)` already revokes a user everywhere.
- Gates: `test_docs.py` (routes → `docs/reference/http-api.md`, commands → `cli.md`, env → `configuration.md`);
  `test_sakerhet.py::test_inga_inline_skript_i_mallarna` (no inline `<script>`, no `on*="`, no `hx-on`).
- `test_ui_flows.py` is off limits to edits (repo rule) – **the user approved editing it for this change** (OPEN B).

## Data model (migration + `db.py` schema)

```
anvandare  + { losen_hash, aterhall_epost, epost_verifierad_at, aterhall_verifierad_at, aktiverad_at }
           + drop passkeys
aktivering   (one table for links AND codes; not three)
  id, anvandare_id, typ ('LANK'|'KOD'), e_post, hash, gjord_for ('INLOGGNING'|'ATERHALL'),
  skapad_at, foreslut_at, forbrukad_at, forsoek,
  CHECK (typ, foreslut_at IS NULL ...)
```

- Token/code at rest = sha256 hex (same habit as sessions and codes). Full token never in a log line.
- Password hash = stdlib `hashlib.scrypt`, random salt, per-password. No bcrypt, no argon2, no new dependency.
- Plaintext password lives in a local variable only: generate → hash → store → render → gone. No column, no cache.

## Flow

CLI `diarium-konto` (new `[project.scripts]` entry) covers the first admin and every admin account.
Web covers regular users (login page) and admins (admin UI).

```
def create_or_reset(epost, roll, admin=None):
    if exists(epost): reset(existing)      # never create a duplicate
    else: create(epost, roll)
    revoke_all_sessions(user)              # auth.avsluta_alla, existing code
    invalidate(previous credentials)       # clear losen_hash
    t = new_aktivering(typ=LANK)           # 24 h
    epost.skicka(epost, amne, text)        # link only. never the password
    log(who, when)                         # no token, no password
```

```
GET  /aktivering/<token>   -> page + button. NO read, NO write, NO consume (mail scanners open links)
POST /aktivering/<token>   -> user clicked. NOW generate, hash, activate, show once. Mark link used here.
```

After that, activation continues: verify login email (code + link) → give recovery email, must differ →
verify it → `aktiverad_at` set. Reset/recovery is not complete until this is done.

Regular user recovery (admin UI, `POST /api/anvandare/{id}/aterhallning`): same ride, own button.
Admins get the CLI, never the button (their CLI only). No admin function that just resets a password.

## Files to touch

- `src/diarium/db.py` – columns, drop `passkeys`, `aktivering` table + index.
- `src/diarium/konto.py` – NEW. generation, hashing, token issue/consume, activation state machine.
- `src/diarium/content/ordlista.txt` – DONE. 994 Swedish words, one per line, lowercase, 5+ letters, sorted. See "Word list".
- `src/diarium/ui.py` + `templates/aktivering.html`, `templates/verifiera_epost.html` – NEW templates, no inline JS.
- `hx-confirm` on the three decision forms – DONE (commit `fdee71d`), and it is the whole popup. htmx loads
  before `app.js` in `base.html`, so a JS `submit` listener runs too late to cancel an htmx form; asking is
  htmx's own job, and the app already does it this way on other forms. Zero new JS. Measured in a real browser
  (2026-10-13): the form asks, Cancel saves nothing, OK saves the decision, and the decision page has no code
  field for a human.
- `src/diarium/konto_cli.py` – NEW, `diarium-konto`. Reads email on the terminal. No secret in argv.
- `src/diarium/service.py` – audit events for create / reset / recovery, no secrets.
- `docs/reference/{http-api,cli,configuration}.md` – required by `test_docs.py`. Non-optional.
- `docs/how-to/` – one page: run the command, set SMTP, what the user sees.
- Tests – see gate list.

## Word list (ponytail)

Six words from 1000 = 2^60. Enough for a rate-limited login; Swedish words get remembered and typed.
Separator: hyphen (one word to type, no ambiguity). `secrets.choice`, one draw per word, independent.
Test the list itself: size, sorted, no duplicates, no blanks, min length, all lowercase.

DONE – `src/diarium/content/ordlista.txt`, 994 words, 59.7 bits for six words. Source:
hermitdave/FrequencyWords `content/2018/sv/sv_50k.txt` (MIT, Copyright (c) 2016 Hermit Dave, data from
OpenSubtitles). Rules as built: lowercase, `^[a-zåäö]{5,}$`, unique, sorted; blocklist of English names,
English-only loanwords, profanity and interjections; **no two words within edit distance 1** (typo defence,
EFF-style – greedy keep-most-frequent, cost ~100 pairs). The old "no word starting with å/ä/ö" rule is
dropped: Swedes type åäö easily, and it deleted good words like älskar, ärlig, öppna. The data file has no
header comment; provenance lives here and in the test. Provenance in the file would be re-derivable, the test is not.

## Tests – the gate before "done"

`uv run pytest -q` must be all green (~1078 today). New:

1. `test_konto.py` – DONE. One file for the whole feature (ponytail: fewer files), not six. It covers the list
   rules, generation, hashing, limits and the CLI. Do not create `test_konto_ordlista.py` etc. as well.
2. `test_konto_losen.py` – 6 words, all in list, independent draws (1000 draws, no repeat pattern), hyphen separator,
   scrypt verify round trip, plaintext not persisted anywhere after display.
3. `test_konto_lank.py` – token random and unguessable, stored as hash, 24 h expiry, single use;
   **GET does not consume**, POST does; second POST fails; expired link fails; full token absent from logs.
4. `test_konto_kod.py` – code 30 min, **10** wrong attempts per account locks it, DB-backed (survives restart).
5. `test_konto_cli.py` – new email creates admin; existing email resets the same row (no duplicate);
   identity, role, history, data survive; sessions revoked; old password stops working;
   refuses when the DB file is owned by someone else; no secret on argv (run it, assert `ps` clean).
6. `test_konto_epost.py` – email body has the link and **never** the password; link is https.
7. `test_konto_aktivering.py` – full ride end to end; account is not activated before BOTH emails are verified;
   recovery email must differ from login email.
8. `test_konto_revisor_recover.py` – admin recovery keeps id, role, permissions, history, data; no new row.
9. `test_konto_sekretess_logg.py` – audit rows for create/reset/recovery contain no password and no token.
10. `test_docs.py` – new routes in `http-api.md`, `diarium-konto` in `cli.md`, env in `configuration.md`.
11. `test_inga_inline_skript_i_mallarna` – new templates pass it (no inline JS, no `on*`, no `hx-on`).
12. Step-up: see OPEN B.

Then: run the full suite, restart the demo, walk the flow in the browser with screenshots, commit with a Swedish
message, push.

## OPEN A – answers taken (no action)

## OPEN B – RESOLVED (user approved editing `test_ui_flows.py`, 2026-10-12). DONE.

Rule as built: **a human in the web confirms a decision with the popup and needs no code; a program (API,
MCP, the AI assistant) must still show its own code** – it has no popup. Server side: `steg_bekrafta()` in
`api.py`, used at the three decision routes (`api.py` beslut, `api.py` inga-handlingar,
`overklagande_rutter.py` avvisa). Templates `beslut.html`, `begaran.html`, `_overklagande.html`: the code
field is gone, and the form asks first with `hx-confirm` – htmx's own confirmation, the pattern the app
already uses on other forms. No new JS.
Docs updated: `glossary.md`, `http-api.md`, `roles.md`, `legacy-readme.md`.

Tests updated (the old rule lived in 11 files, ~30 places, 9 of them asserted a wrong code in a *form*
gave 403): `test_ui_flows.py` (approved), `test_sakerhet.py`, `test_beslut_fatta.py`, `test_kvitton.py`,
`test_inga_handlingar.py`, `test_overklagande.py`, `test_delegation.py`, `test_beslut_layout.py`,
`test_ui_vyer.py`, `test_begaran_ko.py`, `test_fullmakt_leverans.py`. Each one now guards the new rule:
the program path still refuses a wrong code (and the guessing lockout still counts), and the web path
posts the decision with the popup only.

Old text (kept so the history reads): decision confirm at decision time used the login code, and it was
tested in eight files. Removing the code entry from the human web flow broke them.

- `tests/test_ui_flows.py::test_step_up_utan_ratt_kod_nekas_i_formular` – **repo rule: do not edit this file**
- `tests/test_sakerhet.py::test_step_up_kod_kan_inte_gissas` – editable
- `tests/{test_delegation,test_kvitton,test_beslut_fatta,test_beslut_layout,test_inga_handlingar,test_fullmakt_leverans,test_overklagande}.py` –
  pass a code to succeed today; editable, ~20 places

Read of the instruction (confirmed by the user): humans log in with email + password; the "are you sure?"
popup is enough at decision time. That kills the code entry from the web, and the tests above changed,
including the untouchable one. The machine path keeps the code, so the guessing guard survives.

## OPEN C – note, not a blocker

Verification emails carry the link. Using Google SMTP means the link passes through Google.
The user chose Google, so this is accepted; the password itself is never in an email, which is the spec point.

## Runbook when it works

1. `DIARIUM_DB=... diarium-konto` → email → link → click → password shown once → store it.
2. Login with email + password → verify login email → give recovery email (different) → verify → active.
3. Regular users: link on the login page for self-service; admin UI button for recovery.

## Where it stands (2026-10-13)

Done and committed, full suite green:

- Word list (994 words) + `src/diarium/konto.py` (loader, generation, scrypt hash `scrypt$N$r$p$salt$hash`,
  token/code issue and consume) + `diarium-konto` CLI + `tests/test_konto.py` (8 tests, mutation-checked) +
  `cli.md`/`code-map.md` rows + schema: five new columns on `anvandare` via the existing ALTER style,
  `passkeys` dropped from `CREATE TABLE` (no DROP migration – old databases keep an unused column that
  nothing reads), one `aktivering` table for both links and codes + two indexes. Commit `87ea0f7`.
- The popup (OPEN B). Commit follows this plan.

Still to build (the plan above is the spec for it): web login with email + password, the activation page
(`GET` shows a button, `POST` consumes – mail scanners open links), verify-email, recovery, the routes,
the two templates, the plain-text emails, the `http-api.md` rows, the `docs/how-to/` page, then the full
suite, the browser walk with screenshots, a Swedish commit message, push, restart the demo.


## Work order – step 3 (2026-10-14, for the junior; senior reviews)

Full spec: `docs/plan/2026-10-12_konto_spec.md` (verbatim from the user). Read sections 2, 3, 8, 10, 11.
Ponytail: smallest code that meets the spec. Reuse `konto.py` helpers, `epost.skicka`, `auth.avsluta_alla`,
`db.logg`. No new dependency. No inline JS in templates (no `<script>`, no `on*=`, no `hx-on`).
Do NOT edit anything in `tests/`. Do NOT commit. Swedish for UI text, comments and docstrings (the repo's style).

### A. Schema (`db.py`)
- `aktivering.gjord_for` CHECK becomes `IN ('LOSEN','INLOGGNING','ATERHALL')`.
  `LOSEN` = link that shows a new password. `INLOGGNING` / `ATERHALL` = verify login / recovery email.
  (Only the demo DB has the old table; it is reseeded. No migration needed.)

### B. Core (`konto.py`) – CLI and web both call these. Every write goes through here.
1. `starta(conn, anv_id, vem)` – start activation / reset / recovery (spec 3 and 8):
   - if `antal_sista_dygnet >= MAX_PER_DAG`: log `LANK_GRANS` (no secret), return None.
   - `UPDATE anvandare SET losen_hash=NULL, token_hash=NULL, epost_verifierad_at=NULL, aterhall_epost=NULL,
     aterhall_verifierad_at=NULL, aktiverad_at=NULL` (identity, role, history, data stay; same row).
     If `token_hash` is NOT NULL-able, check db.py and use the existing way to blank it.
   - `auth.avsluta_alla(conn, anv_id)`.
   - insert LANK row, `gjord_for='LOSEN'`, `epost` = login email. Value only as `varde_hash`.
   - `logg(conn, vem, "ATERSTALLNING_START", "anvandare", anv_id)` – never the token, never the password.
   - mail `text_lank(...)` with `lank_url(varde, DIARIUM_PUBLIK_URL)` via `epost.skicka` when `epost.installd()`.
   - return the plaintext value (caller decides: CLI prints it when there is no SMTP; web never shows it).
2. `lank_url(varde, bas)`: raise `ValueError` if `bas` is set and does not start with `https://`
   (spec 11: HTTPS only). Exception: `http://127.0.0.1` and `http://localhost` (demo).
3. `hitta_lank(conn, varde)` -> the aktuell LANK row whose hash matches, else None (read only).
4. `visa_losenord(conn, rad)` – called ONLY from POST: `forbrauka`, `slumpa_losenord`, store `losen_hash`,
   log `LOSENORD_HAMTAT`, return the plaintext. Plaintext only in a local variable.
5. `skicka_verifiering(conn, anv, vilken)` – vilken `INLOGGNING` (to `epost`) or `ATERHALL` (to `aterhall_epost`):
   one KOD row (`ny_kod`) + one LANK row, same `gjord_for`; one mail with both (`text_kod` + the link).
   Counts against MAX_PER_DAG. Returns the code (web shows it only when no SMTP – demo).
6. `verifiera(conn, anv_id, vilken)` – set `epost_verifierad_at` or `aterhall_verifierad_at`; when both set,
   set `aktiverad_at` and log `KONTO_AKTIVERAT`. Mark the other open rows of that kind used.
7. `prova_kod(conn, anv_id, vilken, kod)` – newest aktuell KOD row; wrong -> `raka_forsoek`, False.
   10 wrong attempts kill the code (`MAX_FORSOEK`, already in `ar_aktuell`). Right -> `forbrauka` + `verifiera`.
8. `satt_aterhall(conn, anv_id, adress)` – `norm_epost`; must differ from login email -> else ValueError.

### C. CLI (`konto_cli.py`) – spec 3
- `skapa EPOST`: exists -> `starta` on the same row (role kept). New -> insert role ADMIN (no password), then `starta`.
  Never prints a password. Prints the link only when there is no SMTP (already does that).
- Remove the `losenord` subcommand (a bare password reset is against spec 3/8). `verifiera-epost` goes too:
  verification happens on the web after login.

### D. Web (`ui.py` + templates) – spec 2, 8, 11
- `GET /aktivering/{varde}`: page `aktivering.html` with ONE button (form POST to the same URL). No DB access at all.
- `POST /aktivering/{varde}`: `hitta_lank`; None -> 410 page "Länken gäller inte längre. Be om en ny."
  `LOSEN` -> `visa_losenord`, show it once. `INLOGGNING`/`ATERHALL` -> `forbrauka` + `verifiera`, page says done,
  link to `/epost-verifiera`.
  Both responses: `Cache-Control: no-store`, `Referrer-Policy: no-referrer`. The page loads no third-party asset.
  CSRF: these forms are used logged-out; follow what `POST /inlogg` does today.
- `POST /inlogg`: email + password (already in the diff in `ui.py`; keep it). `inlogg.html`: email + password fields,
  link "Glömt lösenordet?" -> `/glomt`. Keep the code login for machines working as today.
- `GET/POST /glomt`: form with email. POST: if an active non-admin (`roll` not in ADMIN, SYSADMIN) user has that
  email -> `starta(conn, id, "SJÄLVSERVICE")`. ALWAYS the same answer ("Om adressen finns får den ett mejl"),
  no user enumeration. Use `SPARR` per IP like `/inlogg`.
- `GET /epost-verifiera` (logged in), template `verifiera_epost.html`, shows the next step only:
  1. login email not verified -> button "Skicka kod" + code field;
  2. else no/unverified recovery email -> field for it (+ send) and code field;
  3. else redirect `/`.
  `POST /epost-verifiera/skicka` (form `vilken`, optional `aterhall_epost`) and
  `POST /epost-verifiera/kod` (form `vilken`, `kod`). Wrong code -> 400 + message; locked -> say so.
  No SMTP -> the page shows the code with the text "Ingen e-postserver (demo)".
- Logged-in user whose `aktiverad_at` is NULL: every page except the routes above and `/logga-ut` redirects
  to `/epost-verifiera` (spec: not usable until done). Find the place where the session user is resolved; one check.

### E. Admin recovery (`api.py` + `installningar.html`) – spec 8
- `POST /api/anvandare/{id}/aterhallning`, same admin guard as `/api/anvandare/{id}/inaktivera`.
  Target role ADMIN or SYSADMIN -> 403 "Administratörer återställs med diarium-konto på servern."
  No SMTP -> 409 "Ingen e-postserver. Länken kan inte skickas." (the admin must never see the link).
  Else `starta(conn, id, actor)`.
- Button "Återställ konto" in the user table, `hx-confirm`, next to Inaktivera.
- The table shows the state: "Återställning pågår" when `aktiverad_at` is NULL, else "Aktivt".
- Remove any admin route/button that only sets or shows a user's password or login code for a HUMAN, if one exists;
  list what you found in your report before removing. (Codes for machines/API stay.)

### F. Docs (required by `tests/test_docs.py`)
- `docs/reference/http-api.md`: one row per new route. `docs/reference/cli.md`: `diarium-konto skapa`.
  `docs/reference/configuration.md`: `DIARIUM_PUBLIK_URL` (https). `docs/how-to/konto.md`: run the command,
  set SMTP (Google: smtp.gmail.com 587 + app password), what the user sees.

### Done when
`uv run pytest -q -p no:cacheprovider` – report the failures. Failures inside `tests/test_konto.py` about `losenord`,
`verifiera-epost` or printing a password are EXPECTED (the senior rewrites those tests). Any other failure: fix the code.

### Status 2026-10-14 – step 3 DONE
Built by the junior, reviewed by the senior. Senior fixes: the code is shown on screen only without SMTP
(otherwise the page would prove nothing about the address); the "not activated" gate also covers Bearer/API
(`api.get_user`, 403), not only web pages. Decisions: status "Återställning pågår" only with an open aktivering row;
the gate only hits accounts with a password (code-only machine/demo users still get in); `/glomt` and
`/aktivering/{varde}` are public pages (skip list in `test_revisor.py`). Tests: `tests/test_konto.py` (13).
Full suite 1073 passed. Left: walk the flow in the browser with real SMTP.


## Work order – step 4: e-mail settings in the web UI (2026-10-14)

User: "create a ui in settings to set up google smtp for the admin role." Then the user and the senior test the mail flow.
Ponytail. No new dependency. No inline JS. Swedish UI text. Never edit tests/. Never commit.

### A. Where the settings live (`epost.py`)
- Same 5 values as today: host, port, user, pass, from. Plus `publik_url` (the https address in mail links).
- Read order per value: env var (`DIARIUM_SMTP_HOST` …, `DIARIUM_PUBLIK_URL`) wins; else the `installning` table,
  keys `smtp_host`, `smtp_port`, `smtp_user`, `smtp_pass`, `smtp_from`, `publik_url`.
- One helper `varde(namn)` in `epost.py`: env first, else a short DB read (`db.connect(db.db_sokvag())`, close it).
  `installd()` = `bool(varde("host"))`. `skicka()` uses `varde()` for all five.
- Add `publik_url()` in `epost.py` (env `DIARIUM_PUBLIK_URL`, else setting). Use it in `konto.py` (2 places, now
  `os.environ.get("DIARIUM_PUBLIK_URL", "")`) and in `utlamning.py:78` (keep `or request_bas` there).

### B. Routes (`api.py`), allowed for role ADMIN or SYSADMIN (or `user.get("sysadmin")`), else 403
- `POST /api/installningar/epost` – form fields `smtp_host, smtp_port, smtp_user, smtp_pass, smtp_from, publik_url`.
  - empty `smtp_pass` = keep the stored one (the page never shows it). Checkbox `smtp_pass_ta_bort` deletes it.
  - empty other field = delete that key. port: integer 1..65535 else 400 + `X-Fel-Falt`.
  - `publik_url`: must start with `https://`, or `http://127.0.0.1` / `http://localhost`, else 400 + `X-Fel-Falt`.
  - log with `db.logg(...)` like the other settings routes; the log row lists which keys changed, NEVER the password value.
  - response like the other settings routes (look at `/api/installningar/uppgifter`).
- `POST /api/installningar/epost/prov` – send a test mail to the logged-in user's own `epost`
  (subject "Provmejl från Autodiarium"). No SMTP -> 409 "Ingen e-postserver inställd." User has no epost -> 400.
  SMTP error -> 502 with the error text (str(e)), never the password. OK -> 200, text "Provmejlet är skickat till X."
- Add both to `KLART_API` in `guide.py` (kvitto gate), and rows in `docs/reference/http-api.md`.

### C. Template (`installningar.html`) – new `<details class="installning" id="epost">`, summary "E-post (SMTP)"
- Visible when role ADMIN or SYSADMIN (check what the template has: `user.roll`, `user.sysadmin`).
- A short Swedish guide for Google: Gmail/Workspace needs 2-step verification and an app password
  (myaccount.google.com/apppasswords); host `smtp.gmail.com`, port `587`; user = the full address.
- Fields: host (value or placeholder `smtp.gmail.com`), port (placeholder 587), user, password (`type=password`,
  `autocomplete="new-password"`, never a value; placeholder "Sparat – lämna tomt för att behålla" when one is stored),
  checkbox remove password, from, publik_url (placeholder `https://diarium.skolan.se`).
- If an env var sets a value, show it read-only with "(satt på servern)" – the UI cannot change it.
- A normal save button (hx-post, not autosave – the password field must not autosave) and a button "Skicka provmejl".
- Context in `ui.py` where `installningar.html` is rendered: pass the stored values except the password; pass
  `smtp_pass_sparat` (bool) and which values come from env.

### D. Docs
- `docs/reference/configuration.md`: say the six values can also be set under Inställningar → E-post; env wins.
- `docs/how-to/konto.md`: the SMTP section points to the settings page first, env vars second.

### Done when
`uv run pytest -q -p no:cacheprovider` green except what you list. Report files, routes, results.

### Status 2026-10-15 – step 4 DONE
Settings → E-post (SMTP) for ADMIN and SYSADMIN. Stored in `installning` (`smtp_*`, `publik_url`); env wins.
The password is stored in plaintext in the DB (SMTP needs the real value); it is never shown, logged or echoed.
Spaces in a pasted Google app password are removed. Test mail has a "Skicka till" field (demo users have no email).
Also fixed: `statistik.serie()` crashed when there were rows in the period (callers pass tuples, it read dicts).
Tests: `tests/test_epost_installning.py`. Next: test the mail flow with the user and real Gmail.
