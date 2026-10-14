# Create an account and recover it

The first administrator is made on the server, with a command. Nobody else is created through the web: staff get a
login code from the registrar, and an account with a password goes through the steps in this guide.

The password is always picked up with a one-time link and shown once, on the screen. It is never sent by e-mail.

## Before you start

- Autodiarium runs as in [Deploy Autodiarium on a school server](deploy-production.md), and you know where the
  database is (`DIARIUM_DB`).
- `DIARIUM_PUBLIK_URL` is the address the person reads in the mail, and it must be https – for example
  `https://diarium.skolan.se`. On your own machine the demo may use `http://127.0.0.1`. The address is set on the
  settings page or in the environment.
- The command only runs if the operating system says you may: you must own the database file or be root.

## Set up the e-mail server

Without an SMTP server Autodiarium sends nothing, and the link is printed on the screen instead. For Gmail
(Google Workspace) you need an app password, see [Receive documents automatically](intake.md#gmail-google-workspace).

Start on the page: **Inställningar → E-post** (the registrar and the system administrator). Fill in the server, the
port, the whole address as the user and the app password as the password, and press the button; the page has a short
guide for Google. Then press "Skicka provmejl" – the test mail goes to your own address. The password is never shown
again on the page, so an empty field keeps the stored one.

On the server you can use environment variables instead; they win over the page. The same values, described in
[Configuration](../reference/configuration.md):

```bash
DIARIUM_SMTP_HOST=smtp.gmail.com
DIARIUM_SMTP_PORT=587
DIARIUM_SMTP_USER=diarium@skolan.se
DIARIUM_SMTP_PASS=xxxx-xxxx-xxxx-xxxx
DIARIUM_SMTP_FROM=diarium@skolan.se
```

## Run the command

```bash
sudo -u diarium diarium-konto skapa rita@skola.se --namn "Rita Registrator"
```

The address becomes the account's username and its login address. A new account gets the role registrar; an account
that already exists on the same address is reset, on the same row – the role, the history and the data stay.

The command prints what it sent. It never prints a password.

Every part of the command is in [Commands](../reference/cli.md#diarium-konto).

## What the person sees

1. The mail has a link and no password. Opening the link shows a button; nothing happens until the button is
   clicked, because mail programs often open links by themselves.
2. The click makes the password – six Swedish words – and shows it once, with the instruction to save it now.
   The link cannot be used again.
3. The person logs in with the address and the password, and is taken to the confirmation page. It shows one step
   at a time: first the login address, then the recovery address, which must be another address.
4. Each address gets a code and a link in the mail. The person may use either. Ten wrong codes kill the code, and a
   new one must be sent.
5. When both addresses are confirmed, the account is activated and works. Until then every page sends the person
   back to the confirmation page.

## When someone forgets their password

Ordinary staff use **Glömt lösenordet?** on the login page and type their own address. The answer is always the
same, so nobody can list the addresses in the diary. The account starts again from the beginning: a new link, and
both addresses must be confirmed again.

The system administrator can start the same for a user with the button **Återställ konto** in the user table on
**Inställningar**. The link is sent, never shown on the screen.

Administrators are not reset through the web: the system administrator uses `diarium-konto` on the server.

## What stands in the log

Who started a recovery and when, and when an account was activated. Never a password and never a whole link –
only that the event happened. The same for the limit: ten new links per account per day.
