# Security

How Autodiarium protects the register, and why each measure is there.

## Login

- **Login codes.** Each person has their own code. It is stored only as a hash: an HMAC with the server secret
  `DIARIUM_KOD_NYCKEL` when it is set, so a stolen database or backup is not enough to guess weak codes.
- **E-mail and password.** An account can log in with its e-mail address and a password instead. Every password login
  also needs a code or a link from a mail to that address (two-factor). Two exceptions: (1) the first login within 30
  minutes after the activation link, on an account that is not active yet, skips the code — the click on the link
  already proved the address (2026-11-16). The skip is one-shot and works only in the browser that clicked the link
  (an httponly cookie `forsta_inlogg`; the database keeps only its hash, 2026-11-18). (2) A user may explicitly check
  *Kom ihåg den här webbläsaren* (unchecked by default, decision 2026-12-17) after passing two-factor verification to
  receive an httponly cookie `betrodd_webb` (`path=/inlogg`, 400-day `Max-Age` refreshed on each login; only its SHA-256
  hash is stored in `betrodd_webblasare`, bound to that account and never exported). Password is still required on every
  new login, and all trusted browsers are revoked on *Logga ut på alla enheter*, password change, password reset,
  account reset or deactivation. A new link, a reset or a deactivation ends every older link and the skip (review 2026-11-18). The password is stored only as a hash.
- **Lockout.** Ten wrong tries within 15 minutes lock the login for 15 minutes.
- **Sessions.** The cookie holds only a random session id; the database stores only its hash. By default, a session
  ends after two hours without activity and after twelve hours at most (session cookie). If the user checks *Håll mig
  inloggad i 7 dagar* (unchecked by default, decision 2026-12-17), the session and its cookies remain valid for 7 days
  (`session.utgar_at`), and always end when the person logs out or is deactivated.
- **Step-up.** A decision to mask, attach conditions (*förbehåll*) or refuse is confirmed in the web with a browser
  confirmation popup before it is saved; API and MCP clients confirm with their login code.

See [Create an account and recover it](../how-to/konto.md).

## In the browser

- **CSRF.** Every POST from a logged-in page must carry the token from the `csrf` cookie in the `X-CSRF` header. Only
  the public/gated forms (login, Personalingång `/lamna-in` behind its verified session cookie, the report form, the
  public request form, the public complaint form `/klagomal/lamna`, and the download page) are exempt.
- **No inline code.** The Content Security Policy forbids inline JavaScript and CSS. Pages also send
  `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: same-origin`, and HSTS when
  `DIARIUM_HTTPS=1`.
- **Uploaded files** are shown in a sandbox or as a download, never as a page of the site.

## On the server

- The four services run as the `diarium` user with systemd hardening (`NoNewPrivileges`, `ProtectSystem=full`,
  `ProtectHome`, `PrivateTmp`). The code folder can be read-only.
- The MCP server listens only on `127.0.0.1` and needs its own key. The AI agent has no access to the database.
- `/halsa` tells monitoring whether the parts work, without any details.

## The diarium folder on the file server

When the diarium folder is on ([how-to](../how-to/diarium-folder.md)), a **full, unmasked copy** of the diarium lives on
the school's file server. Only the principal, the registrar and the system administrator can open it, read only, through
the web; no sync and no share links (the Nextcloud setup in the how-to). The writer account's app password is stored
in the database like the SMTP password: write-only in the browser, never in `GET /api/installningar`, the audit log or
the chat (`db.HEMLIGA_INSTALLNINGAR`), so it is in the backups (encrypt them). Autodiarium never changes permissions on
the file server: the guard there does, from `GET /diariemapp/vakt`. That endpoint has no login and must stay on the
LAN (not in the reverse proxy's `@publik`); it shows only the mode word and a number of minutes, and the permissions
never depend on the "heard" time it records. The writer changes and deletes only files it wrote itself, and only while
they are unchanged (WebDAV `If-Match`).

## The audit log

Every change, decision, release, export, disposal, login, AI call and **READ access** (`db.logg_las`: student cases,
EHT task forms, student cards, inline PDF page previews with 60s deduplication, documents, cases, requests, API reads
and Fråga AI reads) is a row in the audit log. Each row holds a hash of the row before, so a row changed or removed
afterwards breaks the chain. The auditor checks the chain on their page, and the system administrator with
`diarium-verifiera`. Rows never contain personal names.

## Backups

Nightly copies, a weekly test restore, and an optional cloud copy that is encrypted before it leaves the building.
A restore replays the disposal journal, so a disposed document does not come back. See
[Back up and restore](../how-to/backup-restore.md).
