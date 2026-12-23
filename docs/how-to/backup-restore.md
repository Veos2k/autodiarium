# Back up and restore

This guide sets up nightly backups of Autodiarium, with one copy on a second disk in the building and one encrypted
copy in a cloud service. It also shows how to test a copy, and how to restore Autodiarium on a new server.

Set this up before the first real document is registered. The law requires the school to keep official documents,
and a disk can break at any time.

## How the backup works

- **Every night** (02:00 by default) the web server takes a full **copy**: the database and all files, in a new
  folder on the backup disk. The copy is checked when it is taken.
- If a cloud service and a key are chosen, the copy is also packed into one file, **encrypted** with the school's
  public key, and uploaded. The cloud service cannot read it. The server cannot read it either: the secret key is
  not on the server.
- Every copy and export is **signed** with a key pair that only this server has (the private key is the file
  `kopia-signeringsnyckel` next to the database). A restore or a test restore refuses a copy that is changed or that
  was not signed by this server or a server the school trusts. Anyone who can write in the backup folder can no longer
  plant a changed copy, for example one with an extra administrator.
- The **public key** checks the signatures. It is not secret. The page Säkerhetskopia shows it under "Nyckeln som
  signerar kopiorna", and `diarium-sakerhetskopia --publik-nyckel` prints it. Copies from another server the school has
  had are accepted when that server's public key is in the folder `betrodda-nycklar` next to the database. Only the
  IT person adds keys there, on the server. The web page only shows them: otherwise someone who took over an account
  could add their own key and then plant a copy.
- The list of copies shows for each copy whether it is signed with **this server's** key ("Signerad här"), with a
  **trusted key** ("Betrodd nyckel"), with **another key** ("Annan nyckel", for example after a new server whose old
  public key is not yet in `betrodda-nycklar`), or not signed. The last two are refused at restore. If the newest copy
  is one of them, the system administrator gets a point on Idag. The list only reads the public key in `SIGNATUR`; it
  does not check every file again.
- Copies signed before 2026-12-12 have the older kind of signature (HMAC with the secret file `kopia-nyckel`). They
  are still checked with `kopia-nyckel` if it is next to the database. They are shown as "Signerad (nyckeln prövas när
  kopian läses in)" or by key. They are deleted after 90 days like other copies.
- **Every week** (Sunday 03:30 by default) the server **test-restores** the newest copy to a temporary place and
  checks the database, the log and every file.
- Copies older than **90 days** are deleted, on the disk and in the cloud. That is needed so that documents that
  are disposed of (*gallrade*) also disappear from the copies.
- Everything is logged, and the system administrator sees the state on the page **Säkerhetskopia**.

**The diarium folder on the file server is not a backup** ([diarium-folder.md](diarium-folder.md)). It is a working copy
that follows the diarium within minutes, so a mistake or a disposal reaches it too. After a restore, the writer compares
the folder with the restored database and manifest: it adopts files that are already right, writes what is missing, and
deletes again any disposed file that came back with the same content (a tombstone in `diariemapp_fil`, kept 400 days).
It never touches a file it did not write. If the file server itself is restored from its backup, the next run and the
nightly check correct the folder in the same way.

The system administrator manages the backup on that page. This guide covers the parts that need the server: the disk, the
key and the cloud service. The system administrator's side is in the Swedish help page *Säkerhetskopia – så fungerar den*.

## Before you start

- Autodiarium runs as in [Deploy Autodiarium on a school server](deploy-production.md).
- A second disk in the server, or a network share on another machine in the building.
- A computer other than the server, for the secret key. It can be the IT person's laptop.
- For the cloud copy: an account at a cloud service that [rclone](https://rclone.org/) supports. For Google Drive,
  use a Google Workspace account where the school has accepted Google's data processing terms, never a private
  Gmail account. See [the legal background](../research/juridik_backup.md).

## Step 1: Prepare the backup disk

Mount the second disk, for example at `/srv/diarium-backup`, and let only the `diarium` user use it:

```bash
sudo mkdir -p /srv/diarium-backup
# mount the disk here, with an entry in /etc/fstab
sudo chown diarium:diarium /srv/diarium-backup
sudo chmod 700 /srv/diarium-backup
```

The copies on this disk are **not encrypted**: they hold everything in the diarium, including secret information.
Only the system administrator may reach the disk.

Do not use a folder under `/home`. The services cannot write there (`ProtectHome=yes`).

## Step 2: Create the backup key (on another computer)

On the other computer, with GnuPG installed:

```bash
gpg --quick-generate-key "Autodiarium backup <it@skolan.se>" rsa4096 encr never
gpg --armor --export it@skolan.se > diarium-backup-public.asc
gpg --armor --export-secret-keys it@skolan.se > diarium-backup-SECRET.asc
```

gpg asks for a passphrase for the secret key. Choose a long one.

- `diarium-backup-public.asc` goes to Autodiarium in step 4. It can only encrypt.
- `diarium-backup-SECRET.asc` and its passphrase are needed to read the cloud copies. Store them in **two safe
  places**, for example on a USB stick in the school's safe and in the password manager. Never on the server, and
  never in the cloud service. Then delete the file from the computer.

After the first copy (step 4), write down the server's **public signing key**: run
`sudo -u diarium DIARIUM_DB=/var/lib/diarium/diarium.db diarium-sakerhetskopia --publik-nyckel`, or copy it from the
page Säkerhetskopia. It is one line of 44 characters and it is not secret. Keep it in two places, for example printed
in the binder and with the huvudman. A new server needs it to check the copies' signatures. Without it, a restore on a
new server needs `--godta-osignerad`.

## Step 3: Set up the cloud service

Configure rclone as the `diarium` user. The configuration goes to `/var/lib/diarium/.config/rclone/rclone.conf`.

```bash
sudo -u diarium -H rclone config
```

1. Create a remote for the cloud service, for example `gdrive` of the type *drive*. The server has no browser:
   answer *No* to *Use web browser to automatically authenticate*, and follow the instructions (you run
   `rclone authorize "drive"` on a computer with a browser and paste the result back).
2. Create a second remote of the type **crypt**, for example `gdrive-krypterad`, with `gdrive:diarium` as its
   *remote*. Let rclone generate both passwords. The copies are then encrypted twice: by gpg and by rclone.
3. Copy `rclone.conf` to the same safe places as the secret key. Without it, the rclone encryption cannot be opened.

Test it:

```bash
sudo -u diarium -H rclone lsf gdrive-krypterad:
```

No error means that it works.

## Step 4: Choose the settings in Autodiarium

Log in as system administrator, open **Inställningar**, and click **Öppna Säkerhetskopia**. Open **Inställningar** at the bottom:

1. Under **Lägg till en publik nyckel**, paste the whole content of `diarium-backup-public.asc` and click
   **Lägg till nyckeln**.
2. **Kopior sparas i**: `/srv/diarium-backup`.
3. **Molntjänst (rclone-mål)**: `gdrive-krypterad:diarium`.
4. **Kryptera till nyckel**: choose the key you added.
5. Leave the times and 90 days, or change them. Times are Swedish time.

The fields save themselves. Then, under **Gör nu**:

1. Click **Testa molntjänsten**. It creates the folder in the cloud if needed, and says *Kontakt med molntjänsten*.
2. Click **Ta en kopia nu**. Follow the steps: copy, encryption, upload, cleanup.

**Läget just nu** at the top turns green when a copy, an upload and a test restore have been made.

## Step 5: Test the cloud copy each term

The server can only test the copies on the disk, because it does not have the secret key. Once a term, test a
cloud copy:

1. On the computer with the secret key, fetch the newest copy and decrypt it. With the same `rclone.conf`:

   ```bash
   rclone copy gdrive-krypterad:diarium/diarium-<time>.tar.gz.gpg .
   gpg --output diarium-<time>.tar.gz --decrypt diarium-<time>.tar.gz.gpg
   ```

2. Copy `diarium-<time>.tar.gz` to the server, for example to `/srv/diarium-backup/test/`, and test it:

   ```bash
   sudo diarium sakerhetskopia --provlas /srv/diarium-backup/test/diarium-<time>.tar.gz
   ```

   The answer ends with `"ok": true`, and the test is logged in Autodiarium.

3. Delete both files, on the server and on the computer: they are unencrypted.

If you test the copy somewhere else, register it on the page under **Provläsning gjord för hand**.

## Restore

### A mistake in the diarium, but the server works

The system administrator restores from a copy on the page **Säkerhetskopia**, under **Kopior**. Autodiarium first takes a copy
of the diarium as it is, so the restore can be undone. See the Swedish help page for the steps.

### The server is lost

You need: a copy (on the backup disk, or in the cloud with the secret key and `rclone.conf`), the settings file or
its values, and the MCP key.

1. Set up a new server with steps 1–4 of [Deploy Autodiarium on a school server](deploy-production.md).
   **Do not** run `diarium init`.
2. Mount the backup disk at the same place as before (`/srv/diarium-backup`), if it survived.
   Otherwise fetch and decrypt the newest cloud copy as in step 5 above, and copy the `.tar.gz` file to the server.
   In both cases, put the old server's saved public key in a file in `/var/lib/diarium/betrodda-nycklar/` (one key
   per line; lines that start with `#` are notes), for example `gamla-servern`. If the public key is lost, add
   `--godta-osignerad` in the next step, and only for a copy you fetched yourself.
3. Restore:

   ```bash
   sudo diarium sakerhetskopia --aterlas /srv/diarium-backup/diarium-<time> \
       --db /var/lib/diarium/diarium.db --filer /var/lib/diarium/objekt
   ```

   Use the path of the `.tar.gz` file instead, if you restore from the cloud. The copy is checked first; a copy that
   is not whole is refused.
4. Read the result. `gallrat_igen` lists the documents that were disposed of after the copy was taken and are now
   disposed of again, from the gallring journal on the backup disk. If `varning` says that no journal was found,
   check with the system administrator that nothing was disposed of after the copy's date.
5. Start Autodiarium (step 6 of the deploy guide, and `diarium-agent`), and check the log:

   ```bash
   sudo diarium verifiera
   ```

6. Tell the system administrator what date the copy is from. Everything after it must be registered again, for example e-mail
   that came in that day.

Users log in with the codes and passwords they had when the copy was taken. Ask anyone who changed their password after
that date to change it again. Accounts, roles and protected persons are set as the last line in the gallring journal says,
so an account that was closed after the copy stays closed. Everyone must log in again, and download links that were open
must be sent again. If `varning` says that no active systemadmin is left, run `sudo diarium konto ateraktivera <e-mail>`.
The backup settings, the AI key and the users are in the copy.

### Move to a new server

Take a fresh copy with **Ta en kopia nu**, stop the old server (`sudo systemctl stop diarium-web diarium-mcp
diarium-agent`), and restore that copy on the new server as above. Or use an export: see
[Commands](../reference/cli.md#diarium-export).

### Read in a whole export

A whole export (**Gör en export**) can be read back on the page too. Get it into the export folder first: either
open **Exporter och arkivpaket → Ladda upp en export** and choose the file (`export-….tar.gz` from **Ladda ner**,
a zip with the folder `export-…`, or the encrypted `.tar.gz.gpg` when this server has the secret key), or put the
export folder there yourself. An uploaded unencrypted export is checked against `MANIFEST.sha256` before it is
saved, and then signed by this server: the upload is your logged-in approval. A folder you put there yourself must be
an export this server made, otherwise the restore refuses it. An encrypted export from another server cannot be signed
here: read it in with `diarium-import`. Then use **Läs in den här exporten** on its row. Type `ÅTERSTÄLL` to confirm. Autodiarium checks the export against
`MANIFEST.sha256` and the log chain, takes a copy of the diarium as it is now, and then replaces the content with
the export. Jobs and the backup settings stay. An export from this diarium keeps the accounts that apply now; an export
from another server brings its own accounts, so log in with one of those. An unencrypted export has no mail password: the current one is
kept. An extract (*utdrag*) or an archive package cannot be read in: they are not the whole diarium.

## Protect the server and the copies

The live database is not encrypted, and the copies in the building are not encrypted either. That is on purpose.
Autodiarium must read the database while it runs, so a key for it would have to be on the same server, where an
attacker who gets in also finds it. The copies in the building are protected the same way as the database: by who can
reach the server and the backup disk. Encryption is for copies that leave your control, the cloud copy.

What protects the data instead:

1. **Full-disk encryption** (LUKS) on the server and on the disk or server with the copies. It protects against a
   stolen or discarded disk and a copied disk image. Choose it when you install the operating system. It does not
   protect a running server.
2. **Copies that the diarium server cannot change or delete.** If the server can write to the copies, one break-in
   can destroy both the database and the copies (ransomware). Use a second machine in the building that **fetches**
   the copies itself (pull), for example with `rsync` over SSH from a read-only account on the diarium server. The
   diarium server must not be able to log in to that machine. Keep the copies there read-only for a time: file system
   snapshots (ZFS, Btrfs) or storage that only allows adding files. Fetch the gallring journal too.
3. **Signed copies.** Autodiarium checks the signature before every restore (see above). Keep the public signing key
   in two places. Add keys to `betrodda-nycklar` only for servers the school has had.
4. **Few people with access.** Only the IT person may log in on the diarium server and the backup machine, each with
   their own account.

A copy holds documents that were later disposed of (*gallrade*) or erased, for as long as the copy is kept (90 days
by default). Keep the copies on the second machine no longer than that, so that disposal also reaches them.

<details>
<summary><strong>Notes for experienced administrators</strong></summary>

**What a copy is.** A folder `diarium-<UTC time>` with `diarium.db` (made with SQLite's online backup API, so it is
consistent while Autodiarium runs), `filer/<xx>/<sha256>` (every file, hard-linked to the previous copy when possible,
so a nightly copy costs little space), `KONTROLL.json` (the result of the check), and `SIGNATUR` (`ed25519 <public key> <signature>`: an Ed25519 signature
over the sorted list of checksums of all the other files; copies from before 2026-12-12 have an HMAC-SHA256 with
`kopia-nyckel` instead). Never copy `diarium.db`
with `cp` while Autodiarium runs: the copy can be broken.

**The cloud file** is `diarium-<time>.tar.gz.gpg`: the copy folder as tar.gz, encrypted by gpg to the public key
with AES-256. It is also kept next to the copy on the disk. Only files that end in `.gpg` are uploaded.

**The gallring journal** is a file outside the database (by default `gallringsjournal.jsonl` in the backup folder)
with one line per disposal or voiding. A restore replays every line that is newer than the copy, so disposed
documents do not come back. Keep the journal on the backup disk, not on the same disk as the database. Point to
another journal with `--journal`.

**Without a key pair.** `DIARIUM_BACKUP_LOSENFIL` can point to a file with a passphrase (mode 600), for symmetric
encryption. It is weaker: the secret is then on the server, and anyone who breaks into the server can read old
cloud copies.

**The schedule** runs as a thread in the web server and checks every minute what is due. After a restart it
catches up on a copy that was missed. If you run several web servers against one database, or want the schedule
outside the web server, set `DIARIUM_SCHEMA=0` and use `deploy/systemd/diarium-schema.timer`, which runs
`diarium-sakerhetskopia --schema` every 15 minutes. That also runs the law wiki check.

**Only one job at a time** runs, also across processes (a file lock). When the web server starts, jobs that
started more than 6 hours earlier and never finished are marked as failed (*Avbröts: servern startades om*).

**The AI and backups.** The AI assistant can start copies, test restores, exports and cloud tests. Everything that
changes something (settings, keys, deleting, restore) becomes a request that the system administrator must approve on the
page. See [People decide, the AI proposes](../explanation/human-in-the-loop.md).

**Commands:** `diarium-sakerhetskopia --help`, and the [command reference](../reference/cli.md).

</details>
