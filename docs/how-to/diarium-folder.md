# Keep a copy of the diarium in a folder on the file server

Autodiarium can keep a **read-only copy of the whole diarium** in a folder on the school's file server: the register,
every case and document, the masked copies, the governing documents in force, the information management plan and a
routine for keeping the diarium by hand. If Autodiarium stops, the principal, the registrar and the system administrator
can still find everything, and they can keep the diarium by hand in the same folder until Autodiarium is back.

Only Nextcloud is supported now. The design is general: the folder is written through a small target interface
(`diariemapp_mal.py`), and the permissions are set by a guard on the file server, not by Autodiarium.

Contents:

1. [How it works](#how-it-works)
2. [Set up Nextcloud](#set-up-nextcloud)
3. [Settings in Autodiarium](#settings-in-autodiarium)
4. [Install the guard](#install-the-guard)
5. [Manual mode and reading back](#manual-mode-and-reading-back)
6. [Troubleshooting](#troubleshooting)

## How it works

- Every few minutes (default 5) Autodiarium builds the **desired tree** from the database and compares it with a
  **manifest** of the files it wrote itself (table `diariemapp_fil`). It uploads new files, moves renamed ones, replaces
  changed ones and deletes what is gone. Every night (default 02:30) it walks the whole folder and checks a sample of
  files.
- It **changes or deletes only its own files**, and only while the file is exactly as it wrote it (WebDAV `If-Match`).
  A file that someone else put there, or changed, is never touched: it is listed on the page `/diariemapp` until a
  person moves it away or reads it in.
- **Gallring and voiding** also remove the file from the folder, from the file server's trash and its old versions. The
  register row stays, as in Autodiarium.
- **Names carry no secret text.** File and folder names stay in the file server's activity stream and logs after a
  gallring, so case folders use the public heading (pupil cases, complaints and GDPR erasure get only the type), and
  documents use the description only when it may be shown. The full details are inside `Ärende.md` and the register.
- The work runs in the web server's schedule thread, in its own thread. The diarium never waits for the file server.
  If the file server is down, Autodiarium works as usual, warns on Idag and catches up later.
- The folder is **not a backup**. See [Back up and restore](backup-restore.md).

The folder:

```
Diarium/
  LÄS MIG FÖRST.md, LÄS MIG FÖRST.pdf
  Diarieförteckning.xlsx                       all cases, documents and files (as "Utdrag ur diariet", unmasked)
  Ärenden/<year>/<case number> <heading>/Ärende.md and the documents' files
  Handlingar utan ärende/<year>/
  Styrdokument/ (in force, with Förteckning.md), Informationshanteringsplan.md
  Diarieföring för hand/Rutin.md, Rutin.pdf, Ärende-mall.md, Manuell diarieförteckning.xlsx
  Kontroll/MANIFEST.sha256, Spegellogg.csv, Senaste kontroll.txt, arenden.csv, handlingar.csv, filer.csv, diarium.json
```

A file name starts with the document number and the date, for example
`2027-0004-00017 2027-01-12 Anmälan.pdf`. Check a downloaded copy with `sha256sum -c Kontroll/MANIFEST.sha256` from the
folder's root.

## Set up Nextcloud

1. Create a **writer account**, for example `diarium-spegel`, and an **app password** for it (Settings → Security →
   Devices & sessions). The writer account is not a person.
2. Install the app **Team folders** (groupfolders) and create the Team folder `Diarium`.
3. Create two groups and give the folder to both:
   - `diarium`: the principal, the registrar and the system administrator. Permission: **read** only.
   - `diarium-skrivare`: only the writer account. With advanced permissions (ACL): read, write, create, delete.
4. Turn off sharing for the folder. Use the web only: no desktop or mobile sync of `Diarium`.
5. **Trash and versions:** Autodiarium empties its own deleted files from the trash and removes old versions of files
   it replaced. If the server refuses, a nightly `occ trashbin:cleanup` / `occ versions:cleanup` for the folder is the
   fallback.
6. **Full-text search:** exclude the folder from full-text indexing, and never point AI indexing (Context Chat) at it.

## Settings in Autodiarium

Inställningar → **5. Säkerhetskopia, diariemapp och övningsläge** → **Diariemapp på filserver**. The system
administrator changes the settings; the registrar sees the status.

| Field | Meaning |
|---|---|
| Läge | **Av** (default): nothing is written. **På**: Autodiarium keeps the folder up to date. **Manuellt**: Autodiarium writes nothing; staff keep the diarium by hand |
| Typ | Nextcloud |
| Adress | For example `https://moln.skolan.se` (https only) |
| Användare | The writer account |
| Mapp | The Team folder as the writer sees it, `Diarium` |
| Lösenord för appen | The app password. Never shown again. Empty keeps the saved one; the box *Ta bort sparat lösenord* removes it |
| Uppdatera var (minuter) | 2–60, default 5. Above 10 the 10-minute goal is not met |
| Full kontroll kl. | The nightly check, default 02:30 |
| Öppna skrivrätten efter (timmar) | 1–72, default 4. The guard opens write access when Autodiarium has not answered this long |
| Öppna när ingen registrator varit inne på (arbetsdagar) | 0–20, default 0 = off. With 1, the folder opens the night after a working day when no registrar has done anything in Autodiarium. Weekends and public holidays do not count, an open browser tab does not count, and a holiday is no exception. It closes within 10 minutes when a registrar logs in again |

Click **Bekräfta ändringarna**, then **Testa anslutningen**. It logs in, finds the folder, writes and deletes a test
file, and says which step failed ("Inloggningen misslyckades", "Mappen finns inte", "Får inte skriva").

Every value can also come from an environment variable (`DIARIUM_FILSERVER_URL` and the others in
[Configuration](../reference/configuration.md)), so Ansible can preconfigure a server. **A value saved in the browser
wins over the environment variable** (as for the web search key). This is the opposite of the e-mail settings, where
the environment wins; it was chosen so that every setting can be changed in the browser.

Then set **Läge: På**. The first runs upload everything in batches (at most 300 write operations or 4 minutes per run).
An existing folder is adopted: a file that is already there with the same SHA-256 joins the manifest; anything else is
left alone and listed.

The buttons **Uppdatera nu** and **Full kontroll nu** run the same work as the schedule, at once. The page `/diariemapp`
shows the status and the list of things to look at.

The command `diarium-diariemapp synka|kontroll|testa|status` does the same from the server (see
[Commands](../reference/cli.md#diarium-diariemapp)).

## Install the guard

The guard changes the folder's permissions; Autodiarium never does. It calls `GET /diariemapp/vakt` every 10 minutes
and gets `{"status": "ok"|"manuell"|"fel"|"av", "minuter": N}`:

| status | When | The guard does |
|---|---|---|
| `ok` | På, a complete run recently, nothing written by hand | readers may only read |
| `manuell` | Manuellt, no registrar for the chosen number of working days, or hand-written files, unread hand rows or own files changed by hand | readers may write |
| `fel` | På, but no complete run recently (file server down, wrong password, just restarted) | no change |
| `av` | Av | no change |

With no valid answer for `minuter` (default 240), the guard opens write access by itself. That works even when
Autodiarium is gone for good. A status `fel` does not count as a valid answer for this clock: it stays at the last
`ok`, `manuell` or `av`.

The reference guard for Nextcloud is in `deploy/diariemapp/` (`nextcloud-vakt.sh`, a systemd service and a timer).
Install it on the Nextcloud host as described in [deploy/diariemapp/README.md](../../deploy/diariemapp/README.md).
**Keep `/diariemapp/vakt` on the LAN:** do not add it to the reverse proxy's `@publik` paths. When the guard runs, the
settings page shows "Vakten på filservern hörde senast av sig: …". If it has never called, Idag tells the system
administrator.

## Manual mode and reading back

The routine for staff is in the app (Hjälp → *Diarieföring för hand*) and in the folder as
`Diarieföring för hand/Rutin.pdf`. In short:

1. The system administrator sets **Läge: Manuellt** (or Autodiarium has been unreachable for the set number of hours, or no
   registrar has been in for the set number of working days: then the mode is still På, and Autodiarium keeps writing its own
   files).
   Autodiarium writes one last `LÄS MIG FÖRST` ("Läge: Manuellt sedan …") and then nothing. The guard opens write
   access within 10 minutes.
2. Staff number documents `M-ÅÅÅÅ-NNNN` (cases `M-ÅÅÅÅ-NNN`), write a row in `Manuell diarieförteckning.xlsx` and save
   the file as `M-ÅÅÅÅ-NNNN ÅÅÅÅ-MM-DD heading.pdf` in the case folder.
3. Back in Autodiarium: set **Läge: På**. The writer resumes; it never touches the hand-written files. The guard answer
   stays `manuell` while hand-written material waits.
4. The system administrator opens **Läs in handlingar som förts in för hand** (`/diariemapp/inlasning`), checks the
   preview and clicks **Läs in**. Each row with an M-number becomes a new document through the normal Skapa → Filer
   intake: the real date, the direction, the channel and the sender are kept, the M-number is stored
   (`kalla_ref = 'manuell:<M>'`), and the row's other details go to the AI as a hint. The registrar reviews the new
   documents on Idag as usual. A hand file is deleted from the folder only after the document is in the diarium with
   the same SHA-256. The row gets "inläst som <number>". Running it again adds nothing.
5. When every row is read, the register itself is registered as a drawn-up document and moved to
   `Kontroll/Manuell diarieförteckning <first>–<last date>.xlsx`. A fresh template is written, and the guard closes
   write access.

## Troubleshooting

The Idag messages for the system administrator (the registrar also sees the one about hand-written documents):

| Message | Do |
|---|---|
| Diariemappen är på men filservern är inte inställd. | Fill in address, user and password, then Testa anslutningen |
| Diariemappen på filservern uppdateras inte: … Diariet fungerar som vanligt. | Read the reason. A wrong password: make a new app password. A file server that is down: it catches up by itself. `diarium-diariemapp testa` on the server shows the failing step |
| N saker i diariemappen behöver ses över. | Open `/diariemapp`. Move away files that do not belong there, or read in what was written by hand. A file Autodiarium wrote that was changed by hand is never overwritten: move it away and the next run writes it again |
| Handlingar som förts in för hand väntar på att läsas in. | `/diariemapp/inlasning` |
| Vakten på filservern hör inte av sig. … | Install or restart the guard (`systemctl status diariemapp-vakt.timer` on the file server) |

`/halsa` has the part `diariemapp` with the guard's word; only `fel` makes `/halsa` report a fault.
