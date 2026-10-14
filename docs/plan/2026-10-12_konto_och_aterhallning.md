# Plan – account creation, recovery, secure password delivery (2026-10-12)

Authoritative spec: user-supplied schema, stored in Hindsight as
`autodiarium-account-creation-recovery-and-secure-password-delivery-user-s-proposed-schema-2026-10-12`.
It replaces spec sections 2, 3, 8 and adds 10, 11. Style: ponytail (laziest thing that works) + pythonic-reasoning.

## Decisions locked (user, 2026-10-12)

| # | Question | Answer |
|---|---|---|
| 1 | Word list language | **Swedish** list, ~1000 common words |
| 2 | Decision confirm | **Popup "are you sure?". No passphrase.** See OPEN B – blocker |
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
- `test_ui_flows.py` is off limits to edits (repo rule). It exercises `step_up`. See OPEN B.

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
- `src/diarium/ordlista.txt` – NEW. ~1000 Swedish words, one per line, lowercase, no proper nouns, no ä/ö/å-start
  (easy to type), 5+ letters.
- `src/diarium/ui.py` + `templates/aktivering.html`, `templates/verifiera_epost.html` – NEW templates, no inline JS.
- `src/diarium/static/app.js` – popup for decision confirm, `data-bekräfta` attribute (not `on*`).
- `src/diarium/konto_cli.py` – NEW, `diarium-konto`. Reads email on the terminal. No secret in argv.
- `src/diarium/service.py` – audit events for create / reset / recovery, no secrets.
- `docs/reference/{http-api,cli,configuration}.md` – required by `test_docs.py`. Non-optional.
- `docs/how-to/` – one page: run the command, set SMTP, what the user sees.
- Tests – see gate list.

## Word list (ponytail)

Six words from 1000 = 2^60. Enough for a rate-limited login; Swedish words get remembered and typed.
Separator: hyphen (one word to type, no ambiguity). `secrets.choice`, one draw per word, independent.
Test the list itself: size, sorted, no duplicates, no blanks, min length, all lowercase.

## Tests – the gate before "done"

`uv run pytest -q` must be all green (~1078 today). New:

1. `test_konto_ordlista.py` – list size, sorted, unique, lowercase, min length, no proper nouns.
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

## OPEN B – blocker, needs the user

Decision confirm at decision time uses the login code today, and it is tested in eight files.
Removing the code entry from the human web flow breaks them.

- `tests/test_ui_flows.py::test_step_up_utan_ratt_kod_nekas_i_formular` – **repo rule: do not edit this file**
- `tests/test_sakerhet.py::test_step_up_kod_kan_inte_gissas` – editable
- `tests/{test_delegation,test_kvitton,test_beslut_fatta,test_beslut_layout,test_inga_handlingar,test_fullmakt_leverans,test_overklagande}.py` –
  pass a code to succeed today; editable, ~20 places

Read of the instruction: humans log in with email + password; "are you sure?" popup is enough at decision time.
That kills the code entry from the web, so the tests above must change, including the untouchable one.

Need from user: OK to change `test_ui_flows.py` for this? Or keep the code as the step-up credential for humans too?

## OPEN C – note, not a blocker

Verification emails carry the link. Using Google SMTP means the link passes through Google.
The user chose Google, so this is accepted; the password itself is never in an email, which is the spec point.

## Runbook when it works

1. `DIARIUM_DB=... diarium-konto` → email → link → click → password shown once → store it.
2. Login with email + password → verify login email → give recovery email (different) → verify → active.
3. Regular users: link on the login page for self-service; admin UI button for recovery.
