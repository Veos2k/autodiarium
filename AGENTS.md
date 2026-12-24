# AGENTS.md — how every AI agent works in this repository

Read this whole file before you change anything. It applies to the main agent (whatever model it runs on) and to juniors
(external models started through opencode). Section 0 is for the main agent only.

The rules here come from real mistakes. Section 9 lists them. Do not skip a step because it looks unnecessary.

---------------------------------------------------------------------------------------------------------------
## 0. Capability check — main agent, at the start of every session and before every new kind of task

```bash
python3 ~/.prime/agent/scripts/modellniva.py      # prints: MODEL <provider/model> TIER STRONG | LESS_CAPABLE
```

If the tier is **LESS_CAPABLE** and the task is on the **high-judgment list**, do NOT start. First write this to the user:

> ⚠️ **I am running on a less capable model (`<model>`).** This task is <kind>, which is on the high-judgment list.
> Mistakes here are expensive and hard to see. I recommend that you switch to a strong model for it.
> I can instead do only these mechanical parts now: <list>. Do you want me to go on anyway?

Go on only after the user says so in this session. Then say once more, at the end, which parts a strong model should re-check.

**High-judgment list** (needs a STRONG model, or explicit user OK):
1. Design or change a data model, a migration, or a rule R1–R12 in a plan under `docs/plan/`.
2. Interpret a law (TF, OSL, GDPR, skollagen, arkivlagen) or decide what the law requires.
3. Security or access decisions: who may see or do what, login, tokens, CSRF, uploads, the AI's tools.
4. Scope and priority: what to build next, what to drop, approving a plan.
5. Reviewing another agent's work as the final check (a junior's diff, a report).
6. Changing an existing test so that it passes (making an assertion weaker, removing a test). See rule T2.
7. Anything that deletes or rewrites data (gallring, restore, migrations on the demo or real data).
8. Writing that something was "decided by the user".

**Safe for a less capable model** (go ahead, but follow every step in section 3):
- Implement a spec whose failing tests a strong model already wrote. Make them green without changing them.
- Fix a bug that has a reproduction and a failing test.
- Swedish text fixes in templates and handbooks (no rule changes).
- Run tests, read logs, deploy with the checklist in section 7, start juniors with section 8.

---------------------------------------------------------------------------------------------------------------
## 1. Roles

| Role | Who | May | May not |
|---|---|---|---|
| Senior | The main agent | Decide within the plans, review, commit, push, deploy | Use the local model as a junior |
| Junior | opencode model from `~/.prime/agent/juniorer.json` with status ok/probation | Edit the files its brief lists, run the test files its brief lists | git, run the full suite, deploy, edit other files, touch port 8080 |

The local model (Strata on port 8080) belongs to the autodiarium app (AI-stödet) and to Hindsight. **Never use it as a junior.**

---------------------------------------------------------------------------------------------------------------
## 2. Where things are

| What | Where |
|---|---|
| Plans and their rules | `docs/plan/` — the student cases: `2026-10-21_elevarende.md` and `2026-10-21_eht.md`; the newest plans are the ones with the latest dates |
| HTTP routes | `src/diarium/api.py` (JSON/POST), `src/diarium/ui.py` (pages) |
| Business rules | `src/diarium/service.py` |
| Idag page: "Väntar på dig" | `src/diarium/guide.py` → `att_gora()`; "Allt som pågår": `src/diarium/idag.py` |
| Receipts after a POST ("Klart. …") | `src/diarium/guide.py` → `KLART_API` (one row per POST route) |
| Templates | `src/diarium/templates/` (Jinja). JavaScript only in `src/diarium/static/app.js` (CSP forbids inline JS) |
| Schema and migrations | `src/diarium/db.py` → `SCHEMA` and `_nya_kolumner()` |
| Route list (docs gate) | `docs/reference/http-api.md` — `tests/test_docs.py` fails if a route is missing |
| Data model docs | `docs/reference/data-model.md` |
| UI conventions & component catalog | `docs/reference/ui-conventions.md` — canonical Jinja macros/partials, CSS classes, `data-*` JS hooks, filters |
| Law texts | `docs/lagkallor/*.txt` (quote these, not memory) |
| Demo on alien.1-up.se | `demo/skapa.py` builds it (made-up school, every workflow), `demo/TESTA.md` says what to try as whom |
| Test seed and users | `tests/seed_demo.py` — Rita Registrator (ADMIN), Bo Beslutsfattare (BESLUTSFATTARE, may decide), Rut Revisor (REVISOR), Sam Systemadmin (SYSADMIN), Eva Elevhälsa (EHT), Hugo Huvudman (HUVUDMAN) |

---------------------------------------------------------------------------------------------------------------
## 3. How to make a change (follow in order)

1. **Read** the plan in `docs/plan/` that covers the area, and the rules in it. If there is no plan and the change is not a
   small bug fix, stop: a strong model or the user must write the plan first.
2. **Write or find the failing test first.** Run it and see it fail for the right reason:
   `PATH=.venv/bin:$PATH .venv/bin/python -m pytest tests/<file>.py -q`
3. **Change the code.** Smallest change that makes the test pass. Reuse what exists (search with `grep -rn`).
4. **Run the focused tests** for every file you touched (the test files named after the module, plus `tests/test_docs.py`
   and `tests/test_guide.py` when you added a route).
5. **Check the conventions list** (section 5) for every new route or template.
6. **Senior only:** run the full suite (section 4), commit with a Swedish message, push, deploy (section 7).
7. **Write down** what you did and what is left in the plan's status table.

If you fail three times on the same error: stop, write what you tried, and ask.

---------------------------------------------------------------------------------------------------------------
## 4. Tests

```bash
# focused (seconds)
PATH=.venv/bin:$PATH .venv/bin/python -m pytest tests/test_elevarende_p0.py tests/test_elevarende_vagar.py -q
# full suite (about 4 minutes; senior only; .venv/bin must be on PATH for the CLI tests)
PATH=.venv/bin:$PATH timeout 1500 .venv/bin/python -m pytest -q -p no:cacheprovider > /tmp/natt/full.log 2>&1
```

Fixtures: `env` (seeded demo DB + TestClient) and `logga_in(client, roll)` from `tests/test_ui_flows.py`.
POST from a test needs the CSRF header: `headers={"X-CSRF": client.cookies.get("csrf", "")}`.
Idag assertions: `soup.find(id="att-gora")` (Väntar på dig) and `soup.find(id="pagaende")` (Allt som pågår).

**Test rules (these are not style; breaking them has shipped broken features):**
- **T1** An acceptance test may not create, with SQL, a state that a user cannot reach through the pages.
  At least one test per flow goes the whole way through HTTP. (A test once inserted a `beslut` with SQL; in the real
  product no student case could ever be closed.)
- **T2** When a test fails, first decide if the code or the test is wrong. Never make an assertion weaker (`==` → `in`,
  removing a check) to get green. If the test really was wrong, write in the test why, and tell the senior.
  (A test once caught duplicate rows on Idag; it was made weaker and the bug shipped.)
- **T3** Test the negative too: the role that must NOT see or do something (REVISOR, the public `/oppet`).
- **T4** Assert on what the user sees (text, links), not only on the database.
- **T5** Never run the full suite as a junior. Two full runs at once share `/tmp/pytest-delad-rot` and fail randomly.

---------------------------------------------------------------------------------------------------------------
## 5. Conventions checklist (every new route or page)

- [ ] `require_role(request, "ADMIN", "BESLUTSFATTARE")` (or the right roles) as the first line of the route.
- [ ] 400 with a short Swedish sentence and `headers={"X-Fel-Falt": "<field>"}` for bad input; 404 unknown; 409 wrong state.
- [ ] A row in `KLART_API` (guide.py) for every POST route. More specific patterns before less specific ones.
- [ ] A row in `docs/reference/http-api.md` for every route.
- [ ] An audit row via `logg(...)` for every change. **No personal names in the audit row.**
- [ ] No inline JavaScript. Forms use `hx-post` + `hx-disabled-elt`.
- [ ] Reused canonical partials, CSS classes and `data-*` hooks from `docs/reference/ui-conventions.md` (and added any new shared component there).
- [ ] Swedish UI text: short sentences, common words, no names in examples. Jinja has no `str()`: use `| string`.
- [ ] Dates in templates: `x | dag` for a day, `x | datum` for a day and a time.
- [ ] New modules: a row in `docs/reference/code-map.md`. New tables or columns: `db.SCHEMA`, the migration in `db.py` and `docs/reference/data-model.md`. New settings: `docs/reference/configuration.md`. Role changes: `docs/reference/roles.md`.
- [ ] Public POST routes (no login): the CSRF exception in `api.py`. Routes for EHT or HUVUDMAN: `EHT_VAGAR` / `HUVUDMAN_VAGAR` in `auth.py`.

---------------------------------------------------------------------------------------------------------------
## 6. Decisions and memory

- Write "beslut av användaren <datum>" in code or docs **only** when the user said it in the current session. Otherwise write
  "beslut: <plan file>" or "förslag, inte beslutat". Wrong attributions make later sessions trust guesses.
- Durable decisions go into the plan under `docs/plan/`, not only into comments.
- Hindsight (memory) holds past decisions. Search it before you change behaviour; check what it says against the code.

---------------------------------------------------------------------------------------------------------------
## 7. Deploy to the demo (senior only)

```bash
git push origin master
cd ~/projects/autodiarium-demo && git fetch -q && git checkout -q --detach origin/master
systemctl --user restart autodiarium-demo-web autodiarium-demo-watch autodiarium-demo-agent autodiarium-demo-mcp
curl -s https://alien.1-up.se/halsa
systemctl --user is-active autodiarium-demo-web autodiarium-demo-watch autodiarium-demo-agent autodiarium-demo-mcp
```
Then check the change on https://alien.1-up.se (log in as the right role). Always restart after deploying.
**Release for schools:** tag only after the full suite is green and the change is checked on the demo:
`git tag -a v<YYYY.MM.DD> -m "<what changed, Swedish>" && git push origin v<YYYY.MM.DD>` (a second release the same
day: `.2`). Schools install tags only, with `deploy/diarium-uppdatera` (beslut: `docs/plan/2026-11-13_drift_flera_servrar.md`, D3).
The demo DB (`~/.local/share/autodiarium-demo/d.db`) is live: the background services change it between your checks.
Build a new one with `uv run --with time-machine python demo/skapa.py <empty dir>` (about 3 minutes, needs the language model).

---------------------------------------------------------------------------------------------------------------
## 8. Juniors

- Roster with status and evidence: `~/.prime/agent/juniorer.json` (ok / probation / banned).
- Start a junior only with `python3 ~/.prime/agent/scripts/junior.py <name> <model> <brief.md> <report.md>`.
  It refuses banned models and the local model.
- **Report as you go (always).** A junior can be cut off at any moment. `junior.py` creates the report file from a
  template before the junior starts (STATUS, a running log, findings, test result, "left to do"), and tells the junior
  to add a line after every step, finding or change, the first within 5 minutes, and to keep "left to do" current so
  someone else can take over. Restarting with the same report file continues it.
- Check progress with `python3 ~/.prime/agent/scripts/junior.py status` (alive, STATUS, minutes since the report changed).
  A live junior whose report has not changed for 10+ minutes is not following the rule: read its `.log`, and count it in
  the rating. If a junior dies, its report and log are what you salvage; give the rest to another junior with the same report.
- A brief says: the goal, the failing tests that define done, the exact files the junior may edit, and the test command.
- Verify every junior result yourself: read the diff, run the tests. A junior's "all green" is a claim, not a fact.
- After each task, rate the junior with `betyg(model, status, note)` in `junior.py`. Below expectation once on a clear,
  well-specified task → `probation`. Twice, or a result that would have shipped a bug → `banned`.

---------------------------------------------------------------------------------------------------------------
## 9. Known traps (from real mistakes)

| Trap | What happened | Now |
|---|---|---|
| Typed cases | `typ != 'ARENDE'` also matched request cases (BEGARAN_TF/GDPR) → duplicates on Idag | Use `ELEVARENDE_TYPER` / `BEGARAN_TYPER` from service.py |
| Rule nobody can satisfy | Closing a student case required a `beslut`; nothing creates one for a student case | Rule T1; R5 in the plan |
| Feature without a door | Columns and Idag logic for "responsible person", but no page to set it | Each plan item lists route + form + test |
| Stale sources | A review reported bugs from an old audit document that were already fixed | Check every claim against the current code |
| Time in working days | `tid_kvar` says "Försenad 3 arbetsdagar", not "3 dagar" | Assert with `(arbets)?dagar` |
| `_tid` and a missing deadline | `None` deadline crashed Idag | Handled; keep `tidsmal_at` optional |
