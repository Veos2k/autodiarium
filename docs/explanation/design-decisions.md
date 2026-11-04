# Design decisions

The most important choices, and why. Each was decided with the school; the plans in `docs/plan/` hold the details.

| Decision | Why |
|---|---|
| The AI proposes, people decide | The law puts the duty on people, and the AI can be wrong. See [People decide, the AI proposes](human-in-the-loop.md). |
| The language model runs at the school | No personal data leaves the operator for the AI. |
| No personal identity numbers | They are not needed to keep a register, and they are a large risk if leaked. |
| The AI never removes a confidentiality marking | A missed marking can expose a child; an extra one only costs a person's check. |
| A late AI answer always loses | A person who approved a document has seen it; an AI answer that arrives afterwards must not change it. |
| Mail contains only counts and links | Mail is often read on phones and forwarded. Names and details stay behind the login. |
| Student cases default to OSL 23 kap. 2 § andra stycket | Investigations of kränkande behandling are special student support, where the stronger confidentiality applies. |
| The public diary (`/oppet`) is off by default | The school turns it on when it has checked its descriptions. |
| The governing documents in force are public (`/styrdokument`) | The school wants them open. Only a personuppgiftsbiträdesavtal is hidden unless the school shows it. |
| Masked extracts follow the public register's rules | An extract of the register must not show more than the public diary does. |
| Small numbers in statistics are shown exactly | Decided 2026-11-04: the risk of linking a pupil to an event is small, and the exact counts are worth more. The page and the file show no warning for a small selection either (removed the same day). |
| Disposal never earlier than seven years | Stricter than the law, so that nothing is disposed of too early. |
| Only a whole export can be imported | A partial import could break the audit chain and the case numbers. |
| One SQLite database | One school, few writers; simple to back up, move and verify. |
| A file is never changed | Masked copies and text recognition are new files; the original is the evidence. |
