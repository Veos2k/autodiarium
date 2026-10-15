# User interface conventions

The rules that every page in Autodiarium follows. They come from the school staff's reviews, and several are checked by
tests. Follow them when you change or add a page. The user interface is in Swedish.

## Writing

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
