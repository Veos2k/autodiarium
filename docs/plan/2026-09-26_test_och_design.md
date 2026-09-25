# Plan – test and fix session after 3048e33 (2026-09-26)

## P0 Baseline audit (senior, browser, separate test server :8098)
Walk every flow from start to finish and screenshot each step. List bugs in /tmp/buggar.md.
- A Handling in: Skapa (many files) → Kontrollera → ärende → Granska each → close the ärende.
- B Begäran (TF): register → samla → pröva (maskning, four eyes) → beslut → skicka → klart.
- C Begäran (GDPR), D delegation, E rättelse and taggar, F gallring, G revisor read-only.
- H Chat on each page type: typed questions with the real model (only when :8080 is free).

## P1 Remove the guide (senior)
- Remove the greeting, the to-do list in the chat, the Ja/Nej buttons, page bubbles, ticks, the auto-open,
  and the "guida mig"/"sluta guida" handling.
- Keep: fixed page and step explanation (guide.sidtext) as a button "Hjälp med den här sidan" in the chat
  (no AI), and the page and step context in the model prompt for typed questions.
## P2 Chat fixes
- New answer: scroll to the START of the answer, not the bottom.
- Fix what P0 finds. Real-model test of typed questions per page and step.
## P3 Order and numbers
- Step bar: keep the number on finished steps ("1 ✓ Ta emot").
- Idag "Att göra nu": group in workflow order Ta emot → Samla → Pröva → Skicka; late items first in each group.
## P4 Automatic workflow (wizard)
- After each action, go to the next step of the same item. After the last step, go to the next item.
  "Fortsätt senare" returns to Idag; the unfinished item stays in "Att göra nu".
- Handling in: Skapa 1→2→3 → review each new handling in turn ("Nästa att granska").
- Begäran: register → samla → pröva (decider) → skicka → klart → next begäran.
## P5 Dates
- Per-user setting "Datumformat" in Inställningar. Default "Automatiskt" = from the browser language and time zone.
- Own date field (text + calendar button) so the format is the same in all browsers. The server gets ISO.
## P6 Open bugs
- Log out everywhere; empty upload filename gives 422; MCP begaran_foresla BegaranLast; nav highlight on detail
  pages; everything from P0.
## P7 New design and themes
- Modern, minimal design system (type, spacing, cards, buttons, tables, icons).
- 5–6 themes with their own SVG artwork (login image, page header art, empty states), WCAG AA checked by a test.
- Theme per user, saved on the account (survives logout and server restart). Admin sets the default.
## P8 Regression
- All flows again, in each theme, with screenshots. Full pytest. Real-model chat test. README and handbooks.
  Commit, reseed the demo and tell the user.

Juniors (one at a time, gate tests first): P4 backend, P5, P6, P7 backend. The senior does texts, CSS, SVG,
templates and all visual review.
