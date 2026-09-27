# Legal report: backup, GDPR and Google Drive

Written 2026-09-27 by the senior agent. Code state: `a45aff2` (backup code from `e8f8372`).
This is not legal advice. A lawyer must review it before the school relies on it.

## How the sources were checked

- **[verified]** means that I read the text myself in one of these sources:
  - the law texts in `docs/lagkallor/*.txt`
  - the current text on data.riksdagen.se, fetched 2026-09-27
  - EUR-Lex
  - the EDPB PDF
  - riksarkivet.se or xml.ra.se
- **[kontrollera]** means that I could not read the source. A lawyer must check these claims.
- Web search was not available in this session. I did not use secondary summaries as sources. The one exception is Wikipedia, which I only used as a pointer to the June 2026 events.

## Short answers

| Question | Answer |
|---|---|
| Are the backup copies allmänna handlingar? | **No.** TF 2 kap. 13 § andra stycket says that a copy kept *only* to restore lost data is not an allmän handling [verified]. The copies must not be used as an archive or as a search source. If they are, the exemption can be lost. |
| Can the copies satisfy the 7-year rule or arkivlagen? | **No, and they do not need to.** The live system keeps the records. The copies only protect the live system. The 90-day rotation is correct. |
| May an encrypted copy go to Google Drive? | **Yes, with conditions.** The encrypted blob matches the EDPB's "use case 1" (backup that needs no access to the data in the clear), provided that the key stays with the school [verified]. Four conditions are listed below. |
| Is it "röjande" under OSL to give the blob to Google? | **From 2027: no, with a condition.** OSL 10 kap. 2 a § lets a myndighet give data to a party that *only* stores it technically, "om det med hänsyn till omständigheterna inte är olämpligt" [verified]. From 2027 the huvudman is treated as a myndighet under OSL (2 kap. 3 a §) [verified]. Encryption with our own key is the strongest argument that the handover is "not unsuitable". |
| Does the EU–US Data Privacy Framework still apply? | **Yes, as far as I could verify, but it is unstable.** Do not build on it. Our design does not need it for the backup. It does matter for the planned Drive intake source. |
| Does NIS2 (cybersäkerhetslagen) apply to us? | **Probably not.** Details below. |

## 1. GDPR article 32: what the backup must do

Article 32.1 lists these measures [verified]:

- a) encryption
- c) "förmågan att återställa tillgängligheten och tillgången till personuppgifter i rimlig tid vid en fysisk eller teknisk incident"
- d) "ett förfarande för att regelbundet testa, undersöka och utvärdera effektiviteten"

| Requirement | What we have (e8f8372) | Gap |
|---|---|---|
| 32.1 a, encryption | The blob is gpg AES-256. Only `.gpg` files are uploaded. | The copy in the building is not encrypted. This is acceptable only on a disk that only the sysadmin can reach. The handbook says this. |
| 32.1 b, integrity | `KONTROLL.json` holds checksums. `--aterlas` refuses a copy that has been changed. The log chain is verified. | none |
| 32.1 c, restore in reasonable time | `--aterlas` works, and the whole flow has been tested once. | No target for the restore time is written down. Add one line to the handbook, for example "diariet ska vara uppe inom 1 arbetsdag". |
| 32.1 d, regular testing | The handbook has a restore checklist for each term. | Nothing records that the test was done. See the open question about the timer and the status page. |
| 32.2 risks: loss, change, unauthorised access | There is a copy outside the building. The key is not on the server. | See findings F1–F3. |

## 2. Google as a processor (GDPR article 28)

Google stores the blob on the school's behalf. Google is then a personuppgiftsbiträde, even if it cannot read the data. This is the cautious reading; see 3.3 for the other view. Article 28.1 requires a biträde that "ger tillräckliga garantier" [verified]. In practice:

1. **Use only a Google Workspace account that has Google's data processing terms accepted.** A private Gmail or Google One account has no processor agreement, so Google would act as a controller. Do not use it. The name and version of Google's terms need to be checked [kontrollera].
2. Add one entry for "säkerhetskopior hos Google" to the registerförteckning (article 30). Name the processor, the third-country transfer and the safeguard (encryption, key in the EEA).
3. Use a **dedicated** Google account or shared drive for backups only. Store the rclone token only on the backup server. This is a security point, but it also supports article 32.2: a stolen token must not open other school data.

## 3. Transfer to a third country (GDPR chapter V)

Google LLC is a US company. Data stored in Drive can be reached from the US, so I treat the upload as a transfer under article 44 ff.

### 3.1 The Data Privacy Framework (article 45)

- The Commission's adequacy decision is Implementing Decision (EU) 2023/1795 of 10 July 2023 [verified, EUR-Lex].
- The EU General Court dismissed the annulment action *Latombe v Commission*, T-553/23. EUR-Lex lists the decision as "Confirmed by 62023TJ0553" [verified]. noyb's reaction is dated 3 Sept 2025 [verified].
- EUR-Lex also lists a pending **preliminary reference, C-804/25**, on the decision [verified that it exists; its content is not read].
- In June 2026 the US Supreme Court decided *Trump v. Slaughter*: the FTC's removal protections are unconstitutional. The FTC is one of the oversight bodies under the DPF. noyb says the DPF is now invalid and has announced a new challenge [verified on noyb.eu; details kontrollera].
- I could not verify whether Latombe appealed to the Court of Justice [kontrollera].

**Conclusion:** the DPF applies today. It could fall within 1–2 years, as Safe Harbor and Privacy Shield did. **Do not make the backup depend on it.**

### 3.2 Why the backup does not need the DPF: EDPB Recommendations 01/2020, use case 1

Paragraph 84 (version 2.0, adopted 18 June 2021) [verified, quoted from the PDF] covers "Data storage for backup and other purposes that do not require access to data in the clear". The EDPB accepts encryption as an effective supplementary measure if all six conditions below hold.

| # | EDPB condition | Our status |
|---|---|---|
| 1 | strong encryption before transfer, and the importer's identity is verified | gpg before upload. rclone uses TLS to Google. **OK** |
| 2 | the algorithm and its parameters are state of the art and resist the recipient state's cryptanalysis | AES-256. The recipient key is RSA-4096 per the handbook. **OK today**, but see 3 |
| 3 | the strength takes into account **how long the data must stay confidential** | OSL 23 and 25 kap. protect many records for **up to 70 years** [verified in utdrag]. Footnote 81 warns that public-key algorithms weaken over time, for example through quantum computing, and that a copy taken today can be decrypted later. **Finding F3** |
| 4 | a correct, maintained implementation | GnuPG 2.4.8 from the distribution. **OK**, if it is kept updated |
| 5 | reliable key management | The handbook says: generate the key off the server, keep it in two places, the private key never on the server. **OK on paper.** It must also be done in practice. |
| 6 | the keys are **only** under the exporter's control, or held by a trusted party in the EEA | The private key is at the school. Google never gets it. **OK.** Never use Google Password Manager or Drive to store the key or its passphrase. |

This covers the backup blob. It does **not** cover the planned **Google Drive intake source** (`kallor.GoogleDrive`, today marked "Kommer senare"). That source needs Google to handle the files in the clear. The same paper (paragraphs 94–95, use case 6) says that no technical measure helps when the recipient state's access is disproportionate. So that source would rely on the DPF (or on SCCs plus a transfer impact assessment). **I recommend that the school decides on the Drive intake source separately. It should not be enabled by default.**

### 3.3 Is the encrypted blob personal data for Google at all?

The Court of Justice held that pseudonymised data can be non-personal *for a recipient* that cannot re-identify it (*EDPS v SRB*, C-413/23 P, I believe 4 Sept 2025) [kontrollera: I could not open the judgment]. With that reading, a blob that Google cannot decrypt may not be personal data in Google's hands. For the school it stays personal data. **I do not rely on this argument.** Sections 2 and 3.2 already make the solution lawful without it.

## 4. OSL: handing over sekretess data for storage

- **From 2027-01-01**, OSL 2 kap. 3 a § says that the huvudman "ska vid tillämpningen av denna lag jämställas med myndigheter" [verified, current riksdagen text].
- **OSL 10 kap. 2 a §** (Lag 2023:335): "Sekretess hindrar inte att en uppgift lämnas till en enskild eller till en annan myndighet som för den utlämnande myndighetens räkning har i uppdrag att endast tekniskt bearbeta eller tekniskt lagra uppgiften, om det med hänsyn till omständigheterna inte är olämpligt att uppgiften lämnas ut." [verified]. This is the rule that SOU 2021:1 asked for [the link to the förarbete is kontrollera]. The question is no longer only whether the handover is "röjande". The test is now "inte olämpligt". The förarbeten (not read) are said to count foreign authorities' access as a factor [kontrollera]. Encryption with the key kept at the school answers that factor.
- **Lag (2020:914) om tystnadsplikt vid utkontraktering av teknisk bearbetning eller lagring av uppgifter** [verified]:
  - 2 § andra stycket 1 treats a publicly funded independent school as a myndighet for this law **already today**.
  - 4 § puts the provider's staff under tystnadsplikt.
  - 3 § also covers subcontractors.
  - Enforcing this against a US company is weak in practice. That is one more reason to encrypt.
- **Until 2026-12-31** the huvudman is not a myndighet under OSL. Staff tystnadsplikt comes from skollagen 29 kap. 14 § (older text) [verified]. The encrypted blob gives Google nothing it can read, so nothing is "röjt".
- OSL 40 kap. 5 § also creates sekretess at a *myndighet* that stores data for someone else. It does not apply to Google, which is not a myndighet [verified text].

## 5. Retention, gallring and erasure

- Backups are outside the allmän-handling rules (TF 2:13 st. 2). The **live system** carries the preservation duties:
  - 2027–2028: 29 kap. 16 f § skollagen, "minst sju år", applies to us through övergångsbestämmelse 2026:716 p. 3 [verified].
  - From 2029: arkivlagen, through 2 a § [verified in the utdrag].
- **Gallring and article 17 still reach the copies.** A document that is gallrad or erased in the live system still exists in older copies until they are removed. A rotation limit keeps this proportionate: storage limitation, article 5.1 e. We delete copies after 90 days, which is reasonable and documented. Two practical gaps:
  - **F1:** Google keeps deleted files in the trash (see findings). The real limit is therefore about 120 days, not 90.
  - **F2:** a restore brings back everything that was gallrad after the copy was made.
- Erasure under article 17 does not apply when a legal duty requires the data to be kept (article 17.3 b). For allmänna handlingar this is usually the case. Gallring is a decision under the archive rules, not an erasure on request.

## 6. NIS2: cybersäkerhetslagen (2025:1506)

The law has been in force since 2026-01-15 [verified]. It applies to (1 kap. 3–4 §§) [verified]:

- state authorities of a certain kind
- regions, kommuner and kommunalförbund
- operators listed in NIS2 annex 1 or 2 that are at least medium-sized
- **enskilda utbildningsanordnare with a permit to award degrees** under lag (1993:792), that is, private higher education

A skolhuvudman for förskola, grundskola or gymnasium is **not** in these lists. The school is therefore probably **not** covered unless it runs something else that is listed [kontrollera with a lawyer]. The backup work is still a good fit with NIS2-style risk management.

## 7. Findings: changes I recommended

| # | Finding | Why it matters legally | Proposed fix |
|---|---|---|---|
| **F1** | `rensa()` runs `rclone delete`. On Google Drive, rclone moves files to the trash by default (`--drive-use-trash`, "default true", verified with `rclone help flags`). Drive empties the trash after about 30 days [kontrollera]. | Copies live about 120 days, not the 90 days documented in the handbook and registerförteckning (articles 5.1 e and 30). | Add `--drive-use-trash=false` to the delete step. rclone ignores this flag for other backends. Add one test for the argv. |
| **F2** | `--aterlas` restores a copy exactly. Documents that were gallrade after the copy date come back. | Gallring is a final decision under the archive rules. Restored gallrad records are a compliance problem. | Write gallring events (handling id and beslut id) to a small append-only journal **outside** the database, next to the in-house copies. After a restore, re-apply every journal entry that is newer than the copy. Until this is built, add a line to the handbook: "after återläsning, run the gallring decisions again for the period since the copy". |
| **F3** | The recipient-key mode wraps the AES key with RSA. Sekretess can last up to 70 years (EDPB condition 3, footnote 81). | A copy taken today could be decrypted in the future. | Make the rclone **crypt** remote the documented default (the code docstring already mentions `gdrive-krypterad:`). The blob is then encrypted twice: with gpg, and with rclone's symmetric crypt. The crypt key is on the server, but anyone with server access can already read the live data. Switch to post-quantum keys when the distribution ships GnuPG 2.5. The machine has 2.4.8, which has no Kyber (verified with `gpg --version`). |
| F4 | Only documentation | Article 30 and the handbook | Registerförteckning entry, a Workspace-only rule, a dedicated account, and a restore-time target. Short handbook text. |

### Status (2026-09-27, all four approved by the user and done)

| # | Done |
|---|---|
| F1 | `rensa()` passes `--drive-use-trash=false`. Test: `test_rensa_i_molnet_hoppar_over_papperskorgen`. |
| F2 | Every gallring is appended to a journal outside the database (`DIARIUM_GALLRINGSJOURNAL`, mode 600, fsync). `--aterlas` replays every entry that is newer than the copy and logs it. Without a journal, the restore prints a warning. Tests: `tests/test_gallringsjournal.py`. |
| F3 | The handbook and README make the rclone crypt remote (`gdrive-krypterad:`) the documented default. The blob is then encrypted twice, the second time symmetrically. |
| F4 | The handbook now says: Workspace with Google's processor terms only, never a private Gmail account; a dedicated account or shared drive; an entry in the registerförteckning; the key never in Drive; a restore target of one working day. |

Also done because of section 1 (article 32.1 c and d): a nightly systemd timer, a weekly automatic restore test of the newest in-house copy, a status box under Inställningar that warns when a copy or a restore test is too old, and a button to register a restore test of the encrypted blob done by hand (`deploy/systemd/`).

## 8. What a lawyer should check

1. The förarbeten to OSL 10 kap. 2 a § (Lag 2023:335): what counts as "olämpligt" when the storage provider is in a third country.
2. The name and version of Google's processing terms for Workspace. Also check that Google LLC is on the DPF list.
3. The status of C-804/25, any Latombe appeal, and any new noyb action after *Trump v. Slaughter*.
4. *EDPS v SRB*, C-413/23 P: the date and the exact holding.
5. Whether a school operator can be covered by cybersäkerhetslagen through any other activity.
