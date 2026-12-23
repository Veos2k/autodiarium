# Configuration

Autodiarium is configured in two places:

- **Environment variables**, set by the operator in `/etc/diarium/diarium.env` (or the shell). They say where
  things are: the database, the AI, the mail server. A change takes effect when the service restarts.
- **Settings in the database** (table `installning`), changed by the registrar in the browser. They say how the
  school works: its details, fees, backups. A change takes effect at once and is logged.

## Environment variables

The column *Read by* says which program needs the variable: **web** (`uvicorn diarium.api:app`), **mcp**
(`diarium-mcp`), **agent** (`diarium-agent`), **watch** (`diarium-watch`), **cli** (the other commands).
The simplest is to give all programs the same file.

### Where the data is

| Variable | Default | Read by | Meaning |
|---|---|---|---|
| `DIARIUM_DB` | `data/diarium.db` | all | The SQLite database. A relative path is relative to the working directory. |
| `DIARIUM_STORE` | `data/objects` | all | The file store: every file, named by its SHA-256. |

### The web server

| Variable | Default | Read by | Meaning |
|---|---|---|---|
| `DIARIUM_KOD_NYCKEL` | empty | web, MCP | A long random secret, for example from `openssl rand -hex 32`. Login codes are then stored as an HMAC with this key, so a leaked database or backup is not enough to guess weak codes. Keep it outside the database and the backups. Old codes are rehashed at their next login. Changing or removing the key later makes all codes invalid. Set it in production; until it is set, the system administrator sees a reminder on Idag. |
| `DIARIUM_HTTPS` | off | web | `1`: Autodiarium runs behind HTTPS. Cookies get the `Secure` flag, and responses get HSTS. Set it in production. |
| `DIARIUM_PUBLIK_URL` | the request's address | web, diarium-konto | The address used in links for people outside the school, for example `https://diarium.skolan.se`. Must be https – the account links are sent by e-mail. The demo on your own machine may use `http://127.0.0.1`. |
| `DIARIUM_MAX_FIL` | `50000000` | web, watch | The largest file in an upload, and the largest incoming mail, in bytes. |
| `DIARIUM_SCHEMA` | on | web | `0`: the web server does not run the backup schedule and the law wiki check. Use `diarium-schema.timer` instead. |
| `DIARIUM_DEMO` | off | web | `1`: the login page has buttons that log in as any user except the system administrator **without a code**. For demos with invented data only. Never in production. The server logs a warning when it is set. Without an SMTP server, `/anmal` also shows the e-mail confirmation link on the page instead of failing (S6, `docs/plan/2026-11-13_sex_beslut.md`). Outside demo mode, the login page answers `503` when no SMTP server is set, because the login code cannot be sent (2026-12-10). |
| `DIARIUM_DEMO_SYSADMIN` | off | web | Only with `DIARIUM_DEMO=1`. `1`: the demo also has the system administrator, and the registrar can change the mail server and the school register. These reach the folders and the network of the computer that runs the demo. Use it only when the demo cannot be reached from the internet. |
| `DIARIUM_JOBB_SYNKRONT` | off | web, mcp | `1`: background jobs (backups, plan review, law wiki check) run while the request waits. For tests. |
| `BRAVE_API_KEY` | empty | web | Optional. An API key for Brave Search (needs a Brave account; the free tier costs nothing). A key saved by the system administrator under Settings → AI-stödet → Webbsökning is used before this one. When a key is set, *Hämta* under Settings → Huvudman also searches the web for the school's opening hours. Without it, only Skolverket's register and the school's own web page are read. |

### The AI assistant

| Variable | Default | Read by | Meaning |
|---|---|---|---|
| `LOCAL_LLM_URL` | `http://127.0.0.1:8080` | web, agent | The language model server (OpenAI-compatible API). |
| `LOCAL_LLM_KEY` | – | web, agent | An API key for the model server, sent as `Authorization: Bearer`. Only needed when the server asks for one, for example a server that other agents share. |
| `LOCAL_LLM_MODEL` | `local` | web, agent | The model name that Autodiarium sends. Set it when the model server checks the name (vLLM, or a server with several models). |
| `DIARIUM_MCP_TOKEN` | – | agent | The MCP key from `diarium-init`. Required by the agent. |
| `MCP_SERVER_URL` | `http://127.0.0.1:8765/mcp` | agent | Where the agent finds the MCP server. |
| `DIARIUM_MCP_PORT` | `8765` | mcp | The MCP server's port. |
| `DIARIUM_MCP_HOST` | `127.0.0.1` | mcp | The address the MCP server listens on. Change it only to let an external AI agent in through a proxy, and let the firewall accept the port only from the proxy. See [Install on several servers](../how-to/deploy-servers.md). |
| `DIARIUM_MCP_NAMN` | – | mcp | Host names (comma-separated) that may stand in the `Host` header, besides `127.0.0.1` and `localhost`. Behind a proxy, the school's name is there, for example `diarium.skolan.se`. Other names get `421`. |
| `JOURNAL_STREAM` | – | agent, mcp, watch | Set by systemd when the output goes to the journal. Then the services do not put the time first on each line, because the journal does (`loggtid.py`). |
| `AGENT_INTERVAL` | `5` | agent | Seconds between the agent's questions for new work. |
| `DIARIUM_AI_TANK` | `1` | agent | `0`: the model answers without reasoning first. Faster, less precise. |
| `DIARIUM_AI_NIVA` | (empty) | agent | How much the model thinks: `none`, `low`, `medium` or `high` (sent as `reasoning_effort`). Empty: the model's own default (high on Strata). `tools/ai_prov` measures the levels. |
| `DIARIUM_BEGARAN_VAL_TANKE` | `1` | agent | `0`: the AI support picks the documents for a request without reasoning. The search and the review never reason (BV10, BV11). |
| `DIARIUM_LLM_SPARRA_TOKEN` | (empty) | agent, web | Path to a JSON list of token ids the model may not write, sent as `logit_bias` -100. Build it with `python3 tools/sparra_token.py <model.gguf> <out.json>` (Chinese, Japanese and Korean characters). Only for llama.cpp servers. |
| `DIARIUM_CHATT_TANKE` | `low` | web | How much the chat reasons: `low`, `medium`, `xhigh`, or `av` (off). |
| `DIARIUM_CHATT_TIMEOUT` | `240` | web | Longest wait in seconds for one answer from the model in the chat (at least 10). After that the person gets an error (`504`) instead of waiting. Was 900 before 2026-11-03. |
| `DIARIUM_CHATT_STROM` | `1` | web | `0` turns off streaming in the chat: the page then waits for the whole answer, as before 2026-11-14. Only the answer is streamed, never the model's thinking. |

### Diarium folder on a file server

The diarium folder ([diarium-folder.md](../how-to/diarium-folder.md)) is set up in the browser under
Inställningar → Diariemapp på filserver (system administrator). These variables let Ansible preconfigure a server.
**The saved setting wins over the variable** (as for `BRAVE_API_KEY`; e-mail is the other way round). The page shows a
value from a variable as the placeholder, "(från servern)".

| Variable | Default | Read by | Meaning |
|---|---|---|---|
| `DIARIUM_FILSERVER_TYP` | `nextcloud` | web | The kind of file server. Only `nextcloud` now. |
| `DIARIUM_FILSERVER_URL` | – | web | The file server, for example `https://moln.skolan.se`. Must be https (only `http://127.0.0.1` in tests). |
| `DIARIUM_FILSERVER_ANVANDARE` | – | web | The writer account, for example `diarium-spegel`. |
| `DIARIUM_FILSERVER_LOSENORD` | – | web | The writer's app password. Never shown, logged or given to the chat. |
| `DIARIUM_FILSERVER_MAPP` | `Diarium` | web | The folder as the writer sees it (the Team folder's mount name). |
| `DIARIUM_DIARIEMAPP_OPPNA_ARBETSDAGAR` | `0` | web | Open the diarium folder when no registrar has been in Autodiarium for this many whole working days, 0–20 (`0` = off). See `diariemapp_oppna_arbetsdagar` below. |

### E-mail out

The reply to a request can be sent by e-mail. Without a server – in the environment or on the settings page –
Autodiarium sends nothing: the registrar gets the text and sends it from their own mail program.

All six values below, `DIARIUM_PUBLIK_URL` included, can also be set in the web app under
Inställningar → E-post (the registrar and the system administrator). The environment variable on the server wins,
and the page then shows the value as read-only. A password saved on the page is never shown again.

| Variable | Default | Read by | Meaning |
|---|---|---|---|
| `DIARIUM_SMTP_HOST` | – | web | The SMTP server, for example `smtp.gmail.com`. |
| `DIARIUM_SMTP_PORT` | `587` | web | `587`: STARTTLS. `465`: TLS from the start. `25`: STARTTLS if the server offers it. |
| `DIARIUM_SMTP_USER` | – | web | The login. Autodiarium refuses to log in without encryption. |
| `DIARIUM_SMTP_PASS` | – | web | The password. For Gmail, an app password (see [Receive documents automatically](../how-to/intake.md#gmail-google-workspace)). |
| `DIARIUM_SMTP_FROM` | `DIARIUM_SMTP_USER` | web | The sender address. |

The server's certificate is always checked.

### Intake

| Variable | Default | Read by | Meaning |
|---|---|---|---|
| `DIARIUM_SCAN_DIR` | – | watch, web | The scanner folder. The web server reads it only to show the source as active. |
| `DIARIUM_MAPP_START` | `/` | web | The folder that the Choose folder dialog for drop-off folders opens in. |
| `DIARIUM_DEMO_INLAMNING` | `~/.diarium-demo-inlamning` | seed_demo.py (tests/demo) | Where the seed script creates the two demo drop-off folders. Tests point this at their own temp root. |
| `DIARIUM_EGNA_DIR` | – | watch | Folder for the school's own documents, for example tjänsteanteckningar written outside the diarium. Files get channel `EGEN`, which tells the AI that staff wrote them (riktning `UPPRATTAD`). |
| `IMAP_HOST` | – | watch, web | The mail server for incoming e-mail (IMAP over TLS, port 993). |
| `IMAP_USER` | – | watch, web | The mailbox login. |
| `IMAP_PASS` | – | watch, web | The password or app password. |

### Backups and archive

These are fallbacks. The system administrator normally sets them on the page **Säkerhetskopia**, and the page's value wins.

| Variable | Page setting | Meaning |
|---|---|---|
| `DIARIUM_BACKUP_MAPP` | `backup_mapp` | The folder for copies |
| `DIARIUM_BACKUP_DAGAR` | `backup_dagar` | Days to keep copies (default 90) |
| `DIARIUM_BACKUP_FJARR` | `backup_fjarr` | The rclone target, for example `gdrive-krypterad:diarium` |
| `DIARIUM_BACKUP_MOTTAGARE` | `backup_mottagare` | The gpg key (fingerprint or e-mail) to encrypt to |
| `DIARIUM_EXPORT_MAPP` | `export_mapp` | The folder for exports and archive packages (default: `export/` in the backup folder) |
| `DIARIUM_GALLRINGSJOURNAL` | `gallringsjournal` | The gallring journal file (default: next to the copies) |
| `DIARIUM_BACKUP_LOSENFIL` | – | A file (mode 600) with a passphrase, for symmetric encryption when there is no key. Weaker. |
| `DIARIUM_EARK_VALIDATOR` | – | The commons-ip CLI jar (default: the newest `/opt/commons-ip/commons-ip2-cli-*.jar`) |
| `DIARIUM_VERAPDF` | – | The veraPDF program (default: `verapdf` on the path, or `/opt/verapdf/verapdf`) |

**The signing key.** Autodiarium signs every copy and export with an Ed25519 key pair. The private key is the file
`kopia-signeringsnyckel` next to the database (made the first time it is needed, mode 600). It is not a setting and is
not in the copies. A restore accepts a copy signed with this server's key, or with a public key in the folder
`betrodda-nycklar` next to the database (one key per line, `#` for notes). Keys are added there only on the server.
Keep the public key (`diarium-sakerhetskopia --publik-nyckel`) in two places. Until 2027-03-13, copies signed with the
older HMAC key `kopia-nyckel` are still checked with that file. See [Back up and restore](../how-to/backup-restore.md).

gpg and rclone use the home folder of the user that runs Autodiarium (`/var/lib/diarium` for the `diarium` user) for their
keyring and configuration.

## Settings in the database

Changed in the browser by a registrar, unless the table says otherwise. Every change is logged.

| Setting | Where | Meaning |
|---|---|---|
| `huvudman_namn`, `huvudman_orgnr`, `huvudman_postadress`, `huvudman_besoksadress`, `huvudman_oppettider`, `huvudman_epost`, `huvudman_telefon`, `huvudman_dso`, `huvudman_kommuner`, `huvudman_enheter`, `huvudman_utbyten` | Inställningar → Huvudman | The operator's details. Used in decisions, replies, the information management plan and the public help pages. |
| `avgift_kopia_kr_per_sida`, `avgift_fri_sidor`, `swish_nummer`, `betalsatt_avgift` | Inställningar → Avgifter för kopior | The fee for copies set by the board. Empty: no fee. Optional `betalsatt_avgift` overrides the default Swish payment line (e.g. invoice/Bankgiro). |
| `avgift_grund_kr` | Inställningar → Avgifter för kopior | The fee when the free pages are passed (the state's rule: 50 kronor for page 10, then 2 kronor per page). Empty: the price per page. |
| `mal_utan_sekretess_dagar`, `mal_med_sekretess_dagar` | Inställningar → Tidsmål för begäran | The school's own target, in working days, for a request without and with a confidentiality assessment (0 = the same working day). Default `2` for both. A goal, not the law: the law says within reasonable time (29 kap. 16 a § skollagen, 2027–2028) and, from 2029, at once or promptly (2 kap. 15–16 §§ TF). |
| `portal` | Inställningar → Öppet diarium | `av` (default) or `pa`: the public diary `/oppet`, without login. |
| `sekretess_tid`, `ai_arbetstid_fran`, `ai_arbetstid_till` | Inställningar → AI-stödets arbetstid | When the AI assesses confidentiality in new documents: `direkt` (default, at intake) or `arbetstid` (only between the two times, `HH:MM`, for example at night). A person can always ask for it at once. |
| `ai_namn` | Inställningar → AI-assistentens namn (system administrator) | The AI assistant's name (E6, docs/plan/2026-11-19_en_sida_samtal_notiser.md): letters, spaces and hyphens, max 30, not "AI". Shown as "Alba (AI)" on the chat button, in the chat with submitters and as the sender "Alba (AI) via Autodiarium" and signature of the assistant's mails. Empty: "AI-assistenten". |
| `brave_api_key` | Environment (`BRAVE_API_KEY`) or legacy DB | Optional Brave Search key (secret; web UI removed, env var fallback kept in `huvudman_hamta.py`, never logged). |
| `smtp_host`, `smtp_port`, `smtp_user`, `smtp_pass`, `smtp_from`, `publik_url`, `imap_pa`, `imap_host` | Inställningar → E-post (SMTP) | The same values as the environment variables under *E-post out* and *Intake*. The environment wins. `imap_pa` `1`: read the mail that comes to the diary's address. The password is never shown again. |
| `inlamningsmappar` | Inställningar → Inlämningsmappar | The intake folders as JSON: path, description (a hint to the AI), channel, time, keep the file, active. |
| `eht_anmalan` | Inställningar → Personalingång (`pa`/`av`, 2026-12-10); also Fråga AI | `av` closes the pupil path of `/lamna-in` (and `/anmal`, which leads there). Empty or anything else: open. |
| `lamna_in` | Settings → Vägar in i diariet (`pa` Öppen / `av` Stängd) | `av` closes the file path of `/lamna-in` where staff hand in files (docs/plan/2026-11-19_lamna_in.md, L11). With both paths closed the page gives 404 (E1). Empty or anything else: open. The e-mail domain rule `eht_anmal_doman` applies here too. |
| `kammarratt` | Inställningar → Kammarrätt för överklaganden | One of Sweden's four courts of appeal (`Kammarrätten i Stockholm`, `Kammarrätten i Göteborg`, `Kammarrätten i Sundsvall`, `Kammarrätten i Jönköping`, förordningen (1977:937)) named in appeal instructions, dismissal decisions, cover letters and the public help. Default (empty) `Kammarrätten i Stockholm`. |
| `eht_anmal_doman` | Inställningar → Elevhälsan → Anmälningar till huvudmannen → Anmälan till elevhälsan: bara e-postadresser på domänen | A domain, for example `skolan.se` (user decision 2026-11-01). The gate of `/lamna-in` (P2, docs/plan/2026-11-19_porten.md) sends a link only to addresses on it, and its example uses it; both paths (`/anmal` and the files) use the address the gate confirmed. Addresses with `elev@` never get a link, whatever the setting. Empty (default): any address; the person still confirms it with a link (`porten.py`). |
| `auto_godkann` | Inställningar → AI-stödet → Godkänna automatiskt | `av` (default) or `pa`. `pa`: the AI's suggestions are approved at once for everything that comes in or is created (`granskad_av` = `AI-stödet (automatiskt)`, `handling.auto_godkand_at`). Such a document is not shown in the open diary until a person approves it, and a release always goes through a person's prövning. Documents saved by the student health forms in a student case (`service.eht_formular_handling`) are always approved this way, whatever the setting (user decision 2026-10-28). The setting also decides what happens when the AI thinks a document is a request: `av` keeps it as a suggestion on the document (`handling.ai_begaran`) until the registrar answers; `pa` starts the request at once (docs/plan/2026-12-11_ai_begaran_vantar_pa_registratorn.md). |
| `styrdokument_mapp` | Inställningar → Styrdokument → Kopior på filservern (system administrator) | A folder on the server, chosen at installation (user decision 2026-11-03: no default). Empty (default): no copies. The diary saves each public governing document in force there as `Title (gäller från YYYY-MM-DD).ext` and moves older versions to `Tidigare/`. It must not be an intake folder. `styrdokument_mapp_fel` holds the last copy error, shown under Inställningar. |
| `diariemapp` | Inställningar → Diariemapp på filserver (system administrator) | `av` (default), `pa` or `manuell`. `pa`: Autodiarium keeps a read-only copy of the diarium in the folder on the file server. `manuell`: it writes nothing, and staff keep the diarium by hand there. Not in `PUT /api/installningar`. |
| `filserver_typ`, `filserver_url`, `filserver_anvandare`, `filserver_losenord`, `filserver_mapp` | Inställningar → Diariemapp på filserver (system administrator) | The file server. Saved setting first, then `DIARIUM_FILSERVER_*`, then the default. `filserver_losenord` is a secret (`db.HEMLIGA_INSTALLNINGAR`): never shown, never in `GET /api/installningar` or the chat, logged as `"satt"`. |
| `diariemapp_intervall` | Inställningar → Diariemapp på filserver | Minutes between runs, 2–60 (default `5`). Above 10 the page says the 10-minute goal is not met. |
| `diariemapp_kontroll_tid` | Inställningar → Diariemapp på filserver | The nightly full check, `HH:MM` Stockholm time (default `02:30`). |
| `diariemapp_oppna_timmar` | Inställningar → Diariemapp på filserver | Hours without an answer before the guard on the file server opens write access, 1–72 (default `4`). `/diariemapp/vakt` sends it as `minuter`. |
| `diariemapp_oppna_arbetsdagar` | Inställningar → Diariemapp på filserver | Whole working days without a registrar before the folder opens for writing, 0–20 (default `0` = off; then `DIARIUM_DIARIEMAPP_OPPNA_ARBETSDAGAR`). Counts what people with the role ADMIN did themselves in the audit log, not open browser tabs. Rules: `docs/plan/2026-12-23_diariemapp_registrator_borta.md`. |
| `ovningslage` | Inställningar → Övningsläge före 2027 (system administrator) | `av` (default) or `pa`. Allows staff to practice with 2026 dates without `FORE_2027` blocking; enables full practice-data reset before 2027 launch. |
| `ai_aktivitet` | Managed automatically | JSON describing what single AI job currently holds the model (`steg`, `sedan`), cleared when idle. Cannot be set through the API. |
| `publicera_personuppgiftsbitradesavtal` | Styrdokument → Personuppgiftsbiträdesavtal → Den öppna sidan | `av` (default) or `pa`. All other governing documents in force are always on the public page `/styrdokument` (user decision 2026-11-03). |
| `styrdok_underskrifter` | Styrdokument → Underskrift i diariet (system administrator) | `2` (default) or `1`: how many of the board's accounts sign a governing document in the app before it is registered and applies (styrelsens rum S6, F2: proposal, not decided). |
| `fyra_ogon` | Inställningar → Vem får besluta? | `1`: the person who added a masking may not decide on it. |
| `tema` | Inställningar → Utseende | The default theme for users who have not chosen one. |
| `lagwiki_intervall` | Inställningar → Lagwikin | `AR` (January, default), `HALVAR` (January and July) or `AV`. |
| `backup_*`, `provlas_*`, `export_mapp`, `gallringsjournal` | Säkerhetskopia → Inställningar | The backup settings in the table above, plus the times: `backup_pa`, `backup_tid` (`02:00`), `backup_skicka` (without a choice: on only when the cloud target and the key are set), `provlas_pa`, `provlas_dag` (`6` = Sunday), `provlas_tid` (`03:30`). |
| `huvudman_storlek` | API only | `STOR` (default) or `MINDRE`. See below. |
| `llm_modell` | API only | The language model's name, written in the audit log for each AI action. Default `okand`. |
| `kontaktperson` | API only | Who the chat names as the contact for questions. |
| `mcp_token` | `diarium-init` only | The SHA-256 of the MCP key. Cannot be changed through the web. |
| `google_nyckel` | Inställningar → Skolregister | The service account's JSON key from Google (a secret). It is never shown again and never written to the log, only that it was changed. |
| `google_admin` | Inställningar → Skolregister | The address in Google that the service account acts as. It must be an administrator with domain-wide delegation and the read-only scopes `admin.directory.user.readonly`, `admin.directory.group.readonly` and `admin.directory.group.member.readonly`. |
| `google_elev_ou` | Inställningar → Skolregister | The organisation unit where the pupils are, for example `/Elever`. The class is the innermost unit below it (`/Elever/7A` is class 7A). Default `/Elever`. |
| `google_personal_ou` | Inställningar → Skolregister | The organisation unit where the staff are, for example `/Personal`. Default `/Personal`. |
| `google_mentor_prefix` | Inställningar → Skolregister | The Google groups whose address or name starts with this hold the mentors. Default `mentor`. |
| `eht_huvudman_epost` | Inställningar → Skolregister | The address to the operator where the student health team's notices are sent. |

Autodiarium manages these itself; they cannot be set through the API: the diarium folder's state `diariemapp_senast`
(last complete run, UTC), `diariemapp_kontroll` (last nightly check), `diariemapp_fel` (last error, short Swedish text),
`diariemapp_varningar` (JSON, max 50: `{typ: FRAMMANDE|ANDRAD|VANTAR, sokvag, sedan}`), `diariemapp_antal` (counts from
the last run), `diariemapp_kor` (run lock), `diariemapp_vakt_senast` (when the guard last called), `diariemapp_lage_sedan`
(when the mode changed), `diariemapp_innehall` (hash and time of the last content change, for `LÄS MIG FÖRST`),
`diariemapp_hand` (the hand register's etag and unread rows), `diariemapp_rensa` (purges to retry) and
`diariemapp_kontroll_text` (the text of `Kontroll/Senaste kontroll.txt`); `ai_puls` (when the agent last asked for work),
`schema_senast` (when the schedule last ran), `lagwiki_senast_koll` and `fts_version`,
`skolregister_senast` (the numbers and the time of the last fetch from Google),
`infomentor_senast` (the numbers and the time of the last import of guardians from InfoMentor) and `eht_natt_senast`
(the day the night job for the student health team last ran), `imap_senaste_uid` and `imap_lage` (the last mail read and
the state of the mail intake), `imap_hoppade` (the times when a mail was skipped after three failed reads; the system
administrator sees the count for the last 7 days on Idag), `inlamningsmappar_lage` and `inlamningsmappar_tidigare` (the state of each intake folder,
and folders removed from the list), `antal_barn_elever`, and the one-time markers `bevaras_alltid_rattat`,
`avgift_standard_satt`, `elevarende_sekretess_satt` and `klagomal_olycka_ut` (a migration has run once).

### Operator size (`huvudman_storlek`)

A *smaller* operator (at most 450 children and pupils, counted across a group of companies; at most 100 for an
operator with only preschools) has simpler rules. Until 2028-12-31 the simpler rules apply to all independent
operators; from 2029-01-01 only to smaller ones. Autodiarium uses this, for example, for the target time of a request.
`diarium-init` sets `STOR`. Change it only after a decision by the board:

```bash
curl -X PUT https://diarium.skolan.se/api/installningar \
  -H "Authorization: Bearer <a registrar's login code>" -H "Content-Type: application/json" \
  -d '{"huvudman_storlek": "MINDRE"}'
```

The same request sets `llm_modell` and `kontaktperson`. The law wiki page *Skollagen 29 kap.* explains the rules.
