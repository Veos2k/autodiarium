# User interface conventions & component catalog

The rules and reusable building blocks that every page in Autodiarium follows. They come from the school staff's reviews,
and several are checked by tests. Follow them when you change or add a page. The user interface is in Swedish.

> **Reuse rule:** Before writing new HTML, CSS, or JavaScript, check the **Component catalog** below. Reuse the canonical
> partial, macro, CSS class, or `data-*` hook instead of creating a look-alike. Only add a new component if nothing here
> fits — and add it to this catalog in the same commit.

## Component catalog

### Shared Jinja macros & partials (`src/diarium/templates/`)

**Navigation, page chrome & help**

| File | Macro / include | Use |
|---|---|---|
| `_tillbaka.html` | `tillbaka_lank(url, text)` | Top back-link above `<h1>`, always in the same place and style |
| `_hjalp.html` | `hjalp(id=None, etikett="Förklaring")` | Standard `?` icon. With a chat on the page the fixed text appears in the chat (no AI call) so the user can ask on; otherwise a popover next to the icon (`static/hjalp.js`; never build custom `?` tooltips) |
| `_ikoner.html` | `ikon(namn, klass="")`, `tabort_knapp(etikett, typ="submit")` | Inline `currentColor` SVG icons (`anteckning`, `arkiv`, `begaran`, `bock`, `brev`, `chatt`, `dokument`, `glob`, `gnista`, `hjalp`, `inkorg`, `installningar`, `kalender`, `klocka`, `klubba`, `kryss`, `ladda_ner`, `ladda_upp`, `lagbok`, `lank`, `las`, `las-upp`, `lista`, `lista_bock`, `loggut`, `mapp`, `mynt`, `oga`, `palett`, `papperskorg`, `penna`, `person`, `person_bock`, `person_fraga`, `personer`, `plus`, `puls`, `ringklocka`, `skicka`, `skola`, `skold`, `sok`, `spela`, `stapel`, `tabell`, `tagg`, `tillbaka`, `timglas`, `vag`) and muted row-delete button |
| `_steg.html` | `stegrad(namn_lista, nu, etikett=..., fas="")` | Process progress bar at the top of multi-step flows (`nu = len + 1` when all steps are done) |
| `_lage.html` | `lage_ruta(klar, datum="", text="")` | Compact open/closed status pill on case pages |
| `_styr_topp.html` | `styr_topp(rubrik, rad, ikon_namn, tal=[])` | Board ("Styrelsens rum") page header with KPI tiles |
| `_skydd.html` | `skydd_notis(typ)` | Protected personal data warning banner |
| `_chatt.html` / `_li_fraga.html` | `{% include %}` | Fråga AI drawer (logged-in pages vs. Personalingången) |
| `_konto_head.html` | `konto_head(titel, tema_mork=False, noindex=True, skript=())` | Shared `<head>` (meta, icons, CSS, scripts) for standalone account and error pages |
| `_konto_marke.html` / `_konto_fot.html` | `{% include %}` | Brand row and lock/footer text on the account pages (activation, forgotten password, login step 2, e-mail verification, error) |

**Search, pickers & filters**

| File | Macro / include | Use |
|---|---|---|
| `_handling_valjare.html` | `{% include %}` | Live-searchable document picker (handlingar, including `FORE_2027` badge) with `Välj` buttons |
| `_beslut_valjare.html` | `{% include %}` | Live-searchable board protocol / decision picker + paragraph (`§`) input |
| `_eht_personval.html` / `_eht_elevval.html` | `{% include %}` | Live-searchable student/staff picker from school register (`.eht-personval` row layout) |
| `_klassval.html` | `klass_knappar(klasser, url, mal=None, vald=None, ...)` | Browse-by-class quick filter buttons |
| `_taggval.html` | `taggval(grupper, valda, namn, id, rubrik="Taggar")` | Grouped tag picker with live filter |
| `_sokfilter.html` | `sokfilter(...)`, `sok_hjalp()` | Full search filter panel and the shared "Hur söker jag?" help text (shared by `/sok` and Begäran document collection) |
| `_sok_valjare.html` | `sok_valjare_del(select_id, select_name, etikett, required=False)` | Shared search row, results, select and selected row inside the searchable pickers (`_handling_valjare.html`, `_beslut_valjare.html`); the caller supplies the `<option>`s |
| `_fler_rader.html` | `{% include %}` | "Visa fler"-row and list footer in the long result tables (`_sok_rader.html`, `_arende_rader.html`) |
| `_mappvaljare.html` | `{% include %}` | Server folder picker dialog (`data-valj-mapp`, SYSADMIN only) |

**Domain panels & specialized flows**

| File | Macro / include | Use |
|---|---|---|
| `_ai_lage.html` | `{% include %}` | AI processing status badge/banner for a document, IHP, or wiki page |
| `_lagrumsguide.html` | `lagrum_alternativ`, `lagrum_forklaring`, `lagrumsguide(...)` | Secrecy statute selector and inline guide on Beslut |
| `_fullmakt.html` | `kontrollruta`, `varning`, `ombudsrad` | Power-of-attorney check for representatives on Begäran |
| `_hor_ihop.html` | `{% include %}` | Bidirectional linked-cases panel on case pages |
| `_overklagande.html` / `_overklagande_begaran.html` | `omprovning_ruta`, `nytt_beslut_ruta`, `kr_paminnelse` | Appeals panel and status on case and request pages |
| `_skicka_sjalv.html` | `{% include %}` | Copy/email/print response box when the registrar sends the reply manually |
| `_tjansteanteckning_form.html` | `tjansteanteckning_form(...)` | Shared two-step official note form (with optional AI drafting) |
| `_elevarende_kort.html` | `elevarende_kort(g, ta=false)`, `rad_kort(rader)` | A student case waiting for a person, with its tasks; and single rows without a case. The same cards on `/eht` and in the fifth tab on Idag. Data from `eht_vantar.py`. Never show the same kind of work as a link in one place and a table in another |
| `_tjanst_kort.html` | `tjanst_kort(tjanst, kort_id, rubrik_id)` | Staff internal-access request card (shared on `/eht` and Idag) |
| `_underskrift.html` | `{% include %}` | Policy signing workflow (download, paper/digital signature, or link signed board protocol) |
| `_zoom.html` | `zoom_bar(ruta, sidor=1, bredvid=None)` | Document reader toolbar: zoom, whole page, page numbers, large window, beside/below. The bar and the `.zoom-yta` box must be siblings in one `.lasram` |
| `_klagomal_form.html` | `kvittera_form`, `begar_yttrande_form`, `muntligt_yttrande_details`, `underlag_knapp`, `nytt_underlag_form`, `beslut_form`, `atgard_bedomd_form`, `jav_form`, `kronologi_form` | Shared complaint workflow forms reused by both `_klagomal.html` and `_klagomal_huvudman.html` |
| `_klagomal_vy.html` | `{% include %}` | Shared context-unpacking wrapper for `_klagomal.html` and `_klagomal_huvudman.html` (`set klagomal_mall` before include) |
| `_deltagare_form.html` | `{% include %}` | "Lägg till en deltagare" form (shared by the case page and the EHT case page) |
| `_semester_banner.html` | `{% include %}` | Semester/stand-in banner (Idag, EHT); set `semester_ersatter_mer` before including if the extra sentence should show |
| `_diariemapp_knappar.html` | `{% include %}` | Diariemapp button row: "Uppdatera nu" and "Full kontroll nu" (Diariemapp page, Inställningar) |
| `_skapa_kanal_datum.html` / `_slapp_filer.html` | `{% include %}` | Shared parts of the file upload form: channel/date row and the drag-and-drop file box with list (Skapa, case page) |
| `_temakort.html` | `temakort(tema, vald=False)` | Theme card in the theme grid (Inställningar, Mitt konto) |
| `_fel.html` | `fel_vid(namn)` (import with context) | Field error line under a field (`X-Fel-Falt`; needs `fel` and `falt` in the context) |

### Canonical CSS classes & design tokens (`src/diarium/static/app.css`)

- **Theme tokens (`:root`):** `--bg`, `--surface`, `--surface-2`, `--text`, `--muted`, `--primary`, `--on-primary`, `--accent`, `--border`, `--border-strong`, `--danger`, `--warn`, `--ok`, `--idag`, `--focus`, `--radie`, `--skugga`, `--mellan`, `--max`. Never hardcode colors.
- **Cards & collapsible sections:**
  - `.kort` for standalone cards; `details.kort` with `<summary><span class="del-ikon">{{ ikon("...") }}</span><h2>...</h2><span class="kort-om">short summary</span></summary>` for collapsible sections.
  - `ol.klagomal-steg.steg-tidslinje` with `.steg-inne` for a process where each step holds its own form; `details.steg-forvag` folds what can be done ahead of time.
  - `details[name]` for one open document at a time, with a `.handling-nasta` link to the next (`beslut.html`).
  - `data-kvitto="sida"` on a green `.notis.klar` that stays on the page: no pop-up repeats it. Plain `data-kvitto` shows the pop-up when the box is off screen.
  - `body.utan-temabild` (setting `tema_bild_startsidor`) hides the theme picture except on the start pages.
  - `.kort-hjalp-rad` for a short visible description with an inline `?`-icon (`{% call hjalp() %}`) directly beside it. Give the icon its own label (`hjalp("id", "Så skapar du tjänstekontot")`): it becomes the question in the chat, so it must match the answer.
  - `_gor_nu.html` (`section.gor-nu`, data from `nasta_steg.py`): the one thing the person should do now, as a question with its button, at the top of the page. Use it instead of pointing to a button further down. `button.klar-knapp` is the small button on a table row. A button says what to do (*Markera som gjord*), never a state (*Gjord*), and has no tick. `data-lys` makes a button pulse when it scrolls into view: only for the one thing to do now.
  - Pictures in the handbooks (`static/hjalp/*.png`): retake them with `tools/hjalpbilder.py` when a page in them changes, and check that the alt text still fits.
  - Help text (GD3 in `docs/plan/2026-12-22_granskning_design.md`): do not write what the heading, label or button already says. Visible: one short sentence, warnings about what cannot be undone, what the law requires, and what must be known before a choice. Behind `?`: what is needed now and then.
  - `.fas-yta` (with `--fas-farg`) for phase-tinted surfaces.
- **Metadata tiles (`dl.uppgifter.fakta-rad`):**
  - Each tile is `<div class="fakta-ruta"><dt>Label</dt><dd><span class="fakta-varde">Value</span><span class="fakta-mer">secondary info</span></dd></div>`.
  - Keep `<dt>` text plain (no `<details>` inside `<dt>`); put any `?`-icon inside `<dd>` next to `.fakta-varde`. Date tiles (`.fakta-tid` and `#a-bevaras`) keep dates on one line while text tiles wrap cleanly.
- **Notices & status pills:**
  - `.notis` with modifier `info`, `klar`, `varning`, or `fel` (always include `role="note"` or `role="status"`).
  - `.badge` / `.bricka` with `badge-ok`, `badge-varning`, `badge-fel`, `fore-2027`.
- **Buttons & form spacing:**
  - `.knapprad` for horizontal button/action rows with consistent spacing and wrapping.
  - `.form-row` for stacked label + field groups; `.ant-datum-rad` for input + inline helper button with flex gap. Never place a submit button directly adjacent to an input/date field without `.knapprad` or flex gap.

### Canonical JavaScript hooks (`static/app.js`, `hjalp.js`, `skicka.js`)

Use these `data-*` attributes instead of writing new JS handlers (CSP forbids inline scripts):

| Attribute | Behaviour |
|---|---|
| `data-autospara` | Autosaves settings forms and shows *Sparat kl. HH.MM.* |
| `data-spara-vid-andring` | Highlights unsaved changes on forms with an explicit save button |
| `data-kraver-inmatning` | Marks forms that require user input (accepted `400` in click-through tests) |
| `data-last` | Keeps a prerequisite-blocked button `disabled` after htmx swaps |
| `data-kopiera="<id>"` + `data-kopierat="..."` | Copies element text and shows a receipt without mutating the button label |
| `data-bekrafta="..."` | Confirmation prompt before destructive actions |
| `data-ai-knapp` | Opens Fråga AI with a working notice while an AI htmx request runs (pair with response header `X-Ingen-Omladdning: 1` when swapping HTML) |
| `data-sok-valjare` + `data-valj-handling` | Wires live-searchable document/protocol picker results to fill target fields |
| `data-valj-mapp` | Opens the server folder picker dialog (`_mappvaljare.html`) |
| `data-zoom-bar` | Controls document preview zoom (`_zoom.html`) |
| `data-taggval` / `data-tidvaljare` | Interactive tag filter (`_taggval.html`) / time selector |
| `data-idag-flikar` / `data-idag-visa-alla` | Tabbed "Väntar på dig" step switcher on Idag (`?fas=...` + keyboard nav) and persisted "Visa alla" checkbox |
| `data-hen` | Free-text field about a pupil: shows a short reminder under it when the text has *han*, *hon*, *son*, *flicka* (words from `eht_anonym.KON_ORD`). Never blocks or changes the text |
| `data-skickar` (`skicka.js`) | Shows submitting state on plain POST forms |

### Template filters (`src/diarium/ui.py`)

`dag` (date `YYYY-MM-DD`), `datum` (date + time), `tid_kvar` (remaining working days), `diarienr`, `kort_adress`, `roll_text`, `lagrum_lank`, `lagrum_info`, `markdown`, `fran_json`, `utan_sokord`. (Note: Jinja has no `str()` — use `| string`.)

## Writing

- The governing body: **huvudmannen** in sentences (*Huvudmannen har läst anmälan*, *huvudmannens namn*). **Huvudman** without the ending only on buttons, headings and labels (*Skicka till huvudman*), as the role name, in names of case types (*Klagomål till huvudman*) and when no particular one is meant (*en enskild huvudman*) (user decision 2026-12-22, replaces 2026-11-18).
- Text that the AI writes, and all text that the board or the auditor reads, never shows a person's gender: *hen*, *eleven*, *barnet* (user decision 2026-12-22). New AI text goes through `eht_anonym.utan_kon_ai` before it is saved or suggested; text for the board goes through `tvatta`.
- Plain Swedish: short sentences, common words, one action per sentence. The staff are not lawyers or IT people.
- Say what the person should do, in the order they do it. Name buttons and fields exactly as they are written on the page.
- Use the words of the law where they matter (*allmän handling*, *sekretess*, *gallra*), and explain them once.
- Never promise more than the system does. The law wiki says it is not legal advice.

## Buttons

Checked by `tests/test_knappar.py`.

| Kind | Look | Use |
|---|---|---|
| Primary | Filled | The main step. **At most one per form.** |
| Secondary (`class="sekundar"`) | White | Everything else |
| Danger (`class="fara"`) | Red | Removes, closes or overwrites something |
| Trash can (`_ikoner.tabort_knapp`) | Icon, muted until hovered | Removes one row from a list |

A copy button does not change its text; a receipt says that it was copied.

## One clear path

- Work that has steps says what to do now: a request has a **Nästa steg** (next step) card, and **Skapa** has
  numbered steps. When the card is scrolled out of view, a sticky bar at the bottom of the page shows the same step.
- A step that cannot be done yet is disabled until its prerequisite is done (for example **Lägg i ärendet** stays
  grey until every new document is approved). Such a button keeps `disabled` after htmx requests (`data-last`).
- After an action, the flow goes on to the next step. A flow that started somewhere returns there (for example
  `?skapa=…` returns to the list on Skapa, `?arende=…` to the case).
- **Fortsätt senare** (continue later) always goes back to **Idag**. Unfinished work stays in *Väntar på dig*.

## Messages

- **Receipts.** After a successful action, a green message says **what actually happened**, not just "done":
  *Handlingen är granskad och godkänd.* The server sends it in the `X-Klart` header (texts in `guide.KLART_API`), or a
  handler sets its own with `api.kvitto(text)`. A redirect carries `?klart=<code>`, which the page removes from the
  address after showing the message.
- **Errors appear at the field.** The server names the field in `X-Fel-Falt`, and the message is shown under it.
  There is no separate error toast: it would say the same thing twice. Browser validation messages are in Swedish.
- **Never duplicate** a guide, a message or a question. One explanation in one place.

## Forms

- Settings save themselves (`form[data-autospara]`): the status line says *Sparat kl. 14.05.* There is no save button.
- A form with a save button shows whether something has changed (`data-spara-vid-andring`), compared with how it
  looked when the page loaded.
- A form that needs input before it can be sent is marked `data-kraver-inmatning`, so that the click-through tests
  accept its `400` answer.
- Every field has a label. Date fields are shown in the user's date format and send ISO dates.

## The AI in the interface

- Every value that the AI proposed is marked as a proposal until a person approves it.
- The page shows the AI's state for a document: *AI-stödet läser …*, *Förslag klara*, or *Inga AI-förslag* (the
  assistant is not running). A value the person has typed is never overwritten when the proposals arrive.
- A person can override the AI's legal review (for example of the information management plan), but must tick
  explicitly that they accept the findings.
- A person approves every AI change to legal content (law wiki, plan).
- The chat proposes every change as a **Ja/Nej** question and does nothing until the person clicks **Ja**.

## Colour, accessibility and layout

- All colours come from the theme (`/tema.css`). Every theme meets WCAG 2.1 AA contrast (tested).
- A colour never carries meaning alone: the phases of the work (1 Ta emot, 2 Samla, 3 Pröva och besluta, 4 Skicka)
  always have their name next to the colour.
- Animations stop when the user prefers reduced motion.
- On a phone, wide tables become one card per row, and long words break instead of widening the page.
- The page header stays at the top. Anything the page scrolls to (an anchor, an error) lands below it.

## Security in the interface

- No inline scripts: the Content Security Policy forbids them. Put behaviour in `static/app.js`.
- Files from senders are downloaded, never shown as HTML or SVG in the page.
- Every htmx request sends the CSRF code (`X-CSRF`), from `app.js`.
