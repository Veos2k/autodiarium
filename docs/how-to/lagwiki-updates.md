# Keep the law wiki up to date

The law wiki (**Lagwiki**, the book icon) explains the laws that Autodiarium follows, in plain Swedish, with links to
the paragraphs. Laws change. Autodiarium therefore compares the wiki with the current law text once or twice a year,
and proposes updates. The registrar approves each update. This guide is for the IT person who makes sure that the
check can run, and for the registrar who approves.

## How it works

1. Autodiarium downloads the current text of nine laws from two official sources:
   - **data.riksdagen.se** (the Swedish Parliament's open data): TF, OSL, the Education Act, the Archives Act, the
     Data Protection Act, the Administrative Procedure Act and the fee ordinance for independent schools
     (förordning 2026:1760), consolidated with all amendments.
   - **publications.europa.eu** (the EU Publications Office): the GDPR and the AI Act, in the newest consolidated
     version. The EU says that consolidated texts have no legal effect; the acts published in the Official
     Journal apply. The page therefore shows which amending acts made each change.
2. It compares the text paragraph by paragraph with the text from the last check. For the first check of a Swedish
   law, it compares with the text the wiki was written from (in `docs/lagkallor/`).
3. For each wiki page that is built on a changed paragraph, it makes a **proposal**. The AI assistant writes a draft
   of the new page.
4. The registrar reads the change in the law, edits the draft, and approves it, or keeps the page as it is.

An approved page is saved in the database and replaces the page that came with Autodiarium. Nothing changes in the wiki
without a person's approval. Every check, approval and rejection is logged.

## What the server needs

- Outgoing HTTPS (port 443) to `data.riksdagen.se` and `publications.europa.eu`. Autodiarium connects to no other hosts
  for this, and follows redirects only on the same host.
- The web server running. The check runs in the web server's schedule, or in `diarium-sakerhetskopia --schema` if
  the web server runs with `DIARIUM_SCHEMA=0`.
- The AI assistant's language model, for the drafts (optional). Without it, the proposal says that no draft could be
  written, and the registrar edits the page by hand.

Check that the server can reach both sources:

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://data.riksdagen.se/dokument/sfs-2010-800.text
curl -s -o /dev/null -w '%{http_code}\n' https://publications.europa.eu/webapi/rdf/sparql
```

Both answer `200`.

## Choose how often

As registrar: **Inställningar** → **Lagwikin** → **Öppna lagwikins uppdateringar**. Under **Kontrollera lagtexten**:

| Choice | When |
|---|---|
| *En gång per år (i januari)* (default) | Once in January. Many Swedish law changes start on 1 January. |
| *Två gånger per år (januari och juli)* | In January and July. July is the other common start date. |
| *Bara när jag startar den* | Never by itself. |

**Kontrollera nu** starts a check at once. It takes a minute or two, plus the time for the AI drafts.

## Approve an update

When a check finds changes, the page lists **Sidor att uppdatera**, and the wiki section on **Inställningar** shows
how many pages wait. For each page:

1. Read **Lagändringen**: the changed paragraphs, before and after.
2. Read **Vad som ändras på sidan**: the difference between the current page and the draft.
3. Edit **Sidans nya text** if needed. The AI's draft can be wrong: check every claim against the law text.
   The draft leaves out sentences it is unsure of and names the uncertainty in its summary.
4. Click **Godkänn den nya sidan**, or **Behåll sidan som den är** if the change does not affect the page.

For important pages, let a lawyer read the new text. Each wiki page says when a lawyer last reviewed it.

<details>
<summary><strong>Notes for experienced administrators</strong></summary>

- **Downloads are restricted:** HTTPS only, the two hosts only (`TILLATNA_VARDAR` in `lagkallor.py`), at most 8 MB
  and 120 seconds per download, and one retry after a timeout. The EU texts are fetched from Cellar as XHTML with
  `Accept-Language: swe`. The newest consolidated version is found with the Publications Office's public SPARQL
  endpoint. EUR-Lex's own web pages are not used; they block automated clients.
- **What counts as a change:** text is normalised before the comparison, so line breaks and the EU's amendment
  markers (▼B, ►M1 and similar) do not count.
- **Where things are kept:** the downloaded texts in the table `lagkalla`, each check in `lagkalla_koll`, the
  proposals in `wiki_forslag`, approved pages in `wiki_uppdatering`. The repository's files in
  `src/diarium/content/wiki/` are never changed. To go back to the shipped page, delete its row in
  `wiki_uppdatering`.
- **Timing:** with *once a year*, a check runs in January if the last one was at least 300 days ago; with *twice a
  year*, in January and July if the last one was at least 150 days ago. The schedule looks every minute.
- **The first check** of an EU act only stores the text, because the wiki was written from the original act, not
  from a consolidated version. Changes are found from the second check.

</details>
