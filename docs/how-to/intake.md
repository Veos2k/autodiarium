# Receive documents automatically

Autodiarium can fetch new documents by itself from two places:

- a **scanner folder**, where the school's scanner saves PDF files, and
- an **e-mail box**, for example `registrator@skolan.se`, over IMAP.

Both are handled by the program `diarium-watch`. It looks every 30 seconds. Each new document is saved unchanged,
appears under **Att granska** on **Idag**, and gets AI proposals if the [AI assistant](local-ai.md) runs.

Staff can always upload files by hand under **Skapa**. This guide is only for the automatic sources.

## Before you start

- Autodiarium runs as in [Deploy Autodiarium on a school server](deploy-production.md).
- For the scanner: a folder that the scanner can write to, for example a Samba share.
- For e-mail: a mailbox that only Autodiarium reads, with IMAP over TLS (port 993). For Gmail you also need an app
  password; see [Gmail](#gmail-google-workspace).

## Set up the scanner folder

1. Create the folder and let the `diarium` user own it:

   ```bash
   sudo mkdir -p /srv/skanner/diarium
   sudo chown diarium:diarium /srv/skanner/diarium
   sudo chmod 2770 /srv/skanner/diarium
   ```

2. Let the scanner write to it. How depends on the scanner. Usually you share the folder with Samba and give the
   scanner an account that is a member of the group `diarium`.

3. Add the folder to `/etc/diarium/diarium.env`:

   ```bash
   DIARIUM_SCAN_DIR=/srv/skanner/diarium
   ```

Autodiarium takes files that end in `.pdf` or `.eml`. Other files stay in the folder and are not registered.
A file is taken when it has not changed for 10 seconds, so a scan that is still being written waits for the next
round. After a file is registered, it is moved to the subfolder `done/`.

The files in `done/` are copies of what is already in Autodiarium. Delete them regularly, because they can hold
personal data. For example, delete files older than 30 days every night:

```bash
echo '0 3 * * * diarium find /srv/skanner/diarium/done -type f -mtime +30 -delete' | sudo tee /etc/cron.d/diarium-skanner
```

## Set up the e-mail box

1. Create a mailbox for Autodiarium at the school's e-mail provider. Use an address that the public can write to, for
   example `registrator@skolan.se`, or forward that address to the mailbox.
2. Turn on IMAP for the mailbox, and create an app password if the provider requires one. For Gmail, follow
   [Gmail](#gmail-google-workspace) below.
3. Add these lines to `/etc/diarium/diarium.env`:

   ```bash
   IMAP_HOST=imap.example.se
   IMAP_USER=registrator@skolan.se
   IMAP_PASS=the-password
   ```

Autodiarium reads the **unread** messages in the inbox. It saves each message as it came, byte for byte, with its
attachments, and marks it as read. A message that is already in Autodiarium (same `Message-ID`) is not registered again.

> **Do not read the mailbox in a mail program.** A message that someone opens is marked as read, and Autodiarium then
> skips it. If you must look, mark the message as unread again.

The date of receipt is the time when the school's e-mail server received the message. The date in the message
itself comes from the sender's computer and can be wrong.

### Gmail (Google Workspace)

Google does not accept the normal password over IMAP (since 14 March 2025). Autodiarium logs in with an **app password**
instead:

1. Turn on 2-Step Verification for the mailbox's Google account. In Google Workspace, the administrator must allow
   it (Admin console → **Security** → **Authentication** → **2-Step Verification**).
2. Signed in as the mailbox, open <https://myaccount.google.com/apppasswords>, create an app password named
   "Autodiarium", and copy the 16 characters.
3. In `/etc/diarium/diarium.env`:

   ```bash
   IMAP_HOST=imap.gmail.com
   IMAP_USER=registrator@skolan.se
   IMAP_PASS=abcdefghijklmnop
   ```

   Write the app password without spaces.

If the page for app passwords says that the setting is not available, the Workspace administrator has turned app
passwords off, or the account uses only security keys for 2-Step Verification. Autodiarium cannot log in to Gmail
without an app password: it does not support "Sign in with Google" (OAuth) yet.

Google removes all app passwords when the account's password is changed. Then make a new app password and restart
`diarium-watch` and the web server.

Autodiarium only reads the inbox (`INBOX`). In Gmail that is every message with the label *Inbox*, also those in the tabs
*Promotions* and *Social*. Messages that a Gmail filter moves past the inbox are not read.

## Status files in the folders

Each drop-off folder gets a text file from the system. Its name says whether the folder is watched:
`_DIARIET BEVAKAR MAPPEN.txt` when it is, and `_DIARIET BEVAKAR INTE MAPPEN.txt` when the folder is paused or
has been removed from the list. The file says what should be put in the folder, when it is checked, what happens
to the files after they are read, and how many were read today. In the folder above all the drop-off folders
there is an index file, `_LÄS MIG - lämna handlingar till diariet.txt`, which lists every folder and the other
ways into the diary: e-mail, upload in Skapa, or paper to the registrar. It is for people who do not have an
account. The system writes these files again if someone deletes them, and never reads them into the diary
itself.

## Start the intake

```bash
sudo cp /opt/diarium/deploy/systemd/diarium-watch.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now diarium-watch
sudo systemctl restart diarium-web
```

The web server is restarted because it reads the same settings: on **Skapa**, in the table **Vägar in i diariet**, the
scanner folder and the e-mail then say *Aktiv* instead of *Inte inställd*.

## Check that it works

1. Put a PDF in the scanner folder, or send an e-mail with an attachment to the address.
2. Within a minute the document is under **Att granska** on **Idag**.
3. See what the intake did:

   ```bash
   journalctl -u diarium-watch --since "10 minutes ago"
   ```

   Each document gives a line `Ingested: <file>` or `Ingested IMAP: <Message-ID>`.

<details>
<summary><strong>Notes for experienced administrators</strong></summary>

- `diarium-watch` polls; it does not use IMAP IDLE or inotify. The interval is 30 seconds and cannot be changed.
- IMAP always uses TLS on port 993 (`IMAP4_SSL`) and verifies the server's certificate against the system's CA
  store. `IMAP_HOST` is a host name without a port.
- The IMAP variables have no `DIARIUM_` prefix, unlike the others.
- A registered e-mail is one document. Its file is the whole message (`.eml`), and each attachment is a file in the
  same document. Documents from the scanner folder get the channel `SKANNER`; e-mail gets `MEJL`.
- An `.eml` file in the scanner folder is registered like an e-mail. Its date of receipt is then the message's
  `Date` header, because the server's receipt time is not known.
- Scanned PDF pages without a text layer are read by the AI assistant (OCR), if the model has a vision projector.
  The text is saved as a separate file next to the original; the original is never changed.
- Errors for single files or messages are written to the journal, and the file or message is tried again in the
  next round. A message that fails stays unread.
- Planned sources such as Google Drive and Nextcloud are listed on **Skapa** as *Kommer senare*. They do not
  work yet.

</details>
