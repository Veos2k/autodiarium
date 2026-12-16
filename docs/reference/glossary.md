# Glossary

Autodiarium uses Swedish words in its user interface and in its code. This glossary explains them in English, for the
operator and the developer. The Swedish law wiki inside Autodiarium (**Lagwiki**) explains the legal terms in more depth.

The words are grouped by topic. Code names (roles, statuses, table names) are in `code` style.

## Documents and cases

| Swedish | English | What it means in Autodiarium |
|---|---|---|
| diarium | registry | The register of the school's documents and cases. Also the name of the system. |
| handling | document | One document: a letter, an e-mail, a protocol, a file. A handling can have several files (for example attachments). |
| allmän handling | official document | A document that the school holds and that has come in or been drawn up. From 2027 the public has the right to read it, unless it is secret. |
| inkommen | received | A document that came in to the school from outside. |
| upprättad | drawn up | A document that the school created itself. A protocol is drawn up when it is checked and signed (*justerat*). |
| registrera, diarieföra | register | Record a document in the registry with a date, a number, the sender or recipient, and a short description. |
| beskrivning | description | The short public description of a document, for example "Protokoll – ledningsgruppen – 2027-03-02". It must not reveal secret information. |
| avsändare, mottagare | sender, recipient | Who a received document came from, or who a sent document went to. Empty for a document that has not been sent. |
| ärende | case | A group of documents about the same matter, with a case number such as `2027-0012`. |
| ärendenummer, diarienummer | case number | The number of a case: year and a serial number. |
| tjänsteanteckning | file note | A note of a phone call, a meeting or a visit. It becomes a drawn-up document. |
| granska | review | Check the AI's proposed details of a document against the file, and correct them. |
| godkänna | approve | Confirm that a document's details are correct. After that, the details count as reviewed. |
| makulera | void | Mark a registration as a mistake (for example the same document registered twice). The number stays in the registry with the reason. The file is removed. |
| gallra | dispose of | Destroy documents whose retention period has ended, according to the information management plan. Logged, and never before seven years. |
| bevarandetid | retention period | How long documents of a certain kind are kept. |
| process | process | A category in the information management plan, for example `3.3 Elevhälsa` (pupil health). Decides the retention period. |
| informationshanteringsplan (IHP) | information management plan | The school's plan for which documents it has, how they are handled and how long they are kept. |
| tagg | tag | A keyword on a document, for easier searching. Only approved tags can be used. |
| rättelse | correction | A proposed change to an approved document's details. A person approves or rejects it. |

## Requests and decisions

| Swedish | English | What it means in Autodiarium |
|---|---|---|
| begäran | request | A request from anyone to read or get copies of official documents. Also a request for one's own personal data (GDPR). |
| registerutdrag | subject access request | A person's request to see their own personal data (GDPR article 15). |
| pröva | assess | Decide whether each requested document, or part of it, can be released. |
| beslut | decision | The decision on a request: release everything, release with masking, or refuse. |
| beslutsfattare | decision-maker | A person who has been delegated the right to refuse or mask. |
| delegationsbeslut, delegation | delegation decision | The board's written decision about who may decide on refusals and masking. |
| sekretess | secrecy | Information that the law says must not be released. |
| sekretessmarkering | secrecy marking | A note on a document that it may contain secret information, with the provision (*lagrum*). A marking is not a decision. |
| lagrum | legal provision | A specific paragraph in a law, for example `OSL 23:2` (chapter 23, section 2 of the Public Access to Information and Secrecy Act). |
| skaderekvisit, rakt / omvänt | harm test, straight / reverse | *Rakt*: the information is public unless harm can be assumed. *Omvänt*: the information is secret unless it is clear that no harm follows. |
| maskning | masking | Blacking out secret parts of a document before it is released. |
| expediera | dispatch | Send the decision and documents to the person who asked. After that the request is done. |
| tidsmål | target time | When a request should be answered, based on the rule that requests are handled promptly. |
| fyra ögon | four eyes | An optional setting: the person who added a masking may not also decide on it. |
| steg-för-steg-bekräftelse, bekräfta beslutet | step-up | In the web a decision is confirmed with a popup before it is saved (2026-10-12). A program that decides must show its own login code. |

## Organisation and roles

| Swedish | English | Code | What it means in Autodiarium |
|---|---|---|---|
| huvudman, enskild huvudman | school operator, independent school operator | | The company, association or foundation that runs the school. |
| mindre huvudman | smaller school operator | `MINDRE` | An operator with at most 450 children or pupils. Simpler rules apply. |
| registrator | registrar | `ADMIN` | Registers and reviews documents, handles requests, manages the operator details, fees and delegation. |
| systemadmin | system administrator | `SYSADMIN` | Everything a registrar does, plus users and roles, backups and the default theme. |
| beslutsfattare | decision-maker | `BESLUTSFATTARE` | Assesses requests and decides. Needs a delegation to refuse or mask. |
| elevhälsoteamet | student health team | `EHT` | Works with student cases in its own portal (`/eht`). Sees and decides nothing in the diarium. |
| huvudman | governing body | `HUVUDMAN` | Receives reports, alarms, complaints to the operator, anonymized student cases and board statistics. |
| revisor | auditor | `REVISOR` | Reads the log and checks that it has not been changed. Cannot change anything. |
| arkivmyndighet | archive authority | | From 2029, the archive authority of the municipality supervises the school's archive. |
| dataskyddsombud | data protection officer | | The person who monitors the school's handling of personal data (GDPR). |

## Laws (abbreviations)

| Abbreviation | Swedish name | English |
|---|---|---|
| TF | Tryckfrihetsförordningen | Freedom of the Press Act. Chapter 2 gives the right to read official documents. |
| OSL | Offentlighets- och sekretesslagen | Public Access to Information and Secrecy Act |
| SL | Skollagen | Education Act. Chapter 29 sections 15–16 f contain the special rules for independent schools. |
| AL | Arkivlagen | Archives Act. Applies to the school from 2029. |
| FL | Förvaltningslagen | Administrative Procedure Act |
| DSL | Dataskyddslagen | Swedish Data Protection Act (supplements the GDPR) |
| GDPR | Dataskyddsförordningen | General Data Protection Regulation (EU) 2016/679 |
| AI-förordningen | | Artificial Intelligence Act (EU) 2024/1689 |
| SFS | Svensk författningssamling | Swedish Code of Statutes. "SFS 2026:715" is a specific law or amendment. |
| IMY | Integritetsskyddsmyndigheten | Swedish data protection authority |

## Words in the user interface

| Swedish | English | Where |
|---|---|---|
| Idag | Today | Start page: what to do now, documents to review. |
| Skapa | Create | Register new files, file notes, cases and requests. |
| Sök | Search | Search documents and cases. |
| Begäran | Requests | All requests for official documents. |
| Beslut | Decisions | Requests that wait for a decision. |
| Lagwiki | Law wiki | Plain-language summaries of the laws, with links to the law text. |
| Hjälp | Help | Handbooks for each role. |
| Inställningar | Settings | Registrar only. |
| Väntar på dig | Waiting for you | The list on Idag of what you (your role, or what is assigned to you) should do. Called *Att göra nu* before 2026-10-15. |
| Allt som pågår | Everything in progress | The list on Idag of all open requests and cases, including other people's work. Called *Pågående processer* before 2026-10-15. |
| Att granska | To review | New documents whose AI-proposed details need a person's check. |
| Nästa steg | Next step | The card, or the bar at the bottom of the page, that says what to do next. |
| Fråga AI | Ask the AI | The help chat. |
| Säkerhetskopia | Backup | The backup page. |
| Diariemapp (på filserver) | Diarium folder (on the file server) | A read-only copy of the whole diarium that Autodiarium keeps in a folder on the school's file server (Nextcloud). Settings under Inställningar → Diariemapp på filserver; status at `/diariemapp`. |
| Filserver | File server | The server that holds the diarium folder, for example the school's Nextcloud. |
| Vakt | Guard | A small script on the file server that opens or closes write access to the diarium folder, from `GET /diariemapp/vakt`. Autodiarium never changes permissions itself. |
| Manuellt läge | Manual mode | The diarium folder's mode `manuell`: Autodiarium writes nothing there, and staff keep the diarium by hand in the folder. |
| M-nummer | M-number | The number of a document (`M-ÅÅÅÅ-NNNN`) or case (`M-ÅÅÅÅ-NNN`) registered by hand. Kept as `kalla_ref = 'manuell:<M>'` when the document is read in. |
| Personalingång | Staff portal | `/lamna-in`: where school staff without an account report student incidents, hand in documents or request records for their work. |
| Kvitto (the green message) | Receipt | Confirms that an action succeeded, and says what happened. |
