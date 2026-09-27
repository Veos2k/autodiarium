# Standards and export: how the school avoids lock-in

Written 2026-09-27 by the senior agent. Code state: `a45aff2`.
Marks: **[verified]** means that I read the source myself (riksarkivet.se, xml.ra.se, GitHub, law texts). **[kontrollera]** means that someone must check it.

## The question

Can the school get all its records out of autodiarium in a form that:

1. another system can read,
2. an e-arkiv can accept, and
3. still meets the archive rules from 2029?

## What exists today

| Export | Who | Content | Suitable for |
|---|---|---|---|
| `/sok.csv` | users | the search result, same filter as the page | ad hoc lists |
| `/diarieutdrag.csv` | registrator | a public diary extract without internal columns | allmänheten, requests |
| `/api/logg/export` | revisor | the audit log as CSV | audit |
| `diarium-sakerhetskopia` | sysadmin | the full SQLite database plus all files (named by checksum) plus `KONTROLL.json` | restore only (see the legal report: this is **not** an archive) |

There is **no documented full export** today. The data is not locked in technically: SQLite is an open, widely used format, and the files keep their original bytes. However, a receiver would have to reverse-engineer our tables.

## The legal frame

- 2027–2028: keep and care for the records "så att rätten att ta del av dem kan tillgodoses i minst sju år" (29 kap. 16 f § skollagen, applied to us by övergångsbestämmelse 2026:716 p. 3) [verified].
- From 2029: arkivlagen applies (2 a §). The arkivmyndighet in the kommun supervises us (8 §). The government, or a kommun that the government names, may issue föreskrifter on our archive care. The kommun may charge fees for taking over archives (16 a §) [verified in the utdrag].
- **So the formats that bind us will come from the kommun's arkivmyndighet, not from Riksarkivet directly.** Riksarkivet's RA-FS bind state authorities. Kommuner often follow them or FGS, but we must ask the kommun [kontrollera].
- 6 § arkivlagen: "Organisera arkivet så att det är lätt att ta del av allmänna handlingar", arkivbeskrivning, systematisk arkivförteckning [verified in the wiki summary].

## The standards that matter

| Standard | What it is | Status [source] | Relevance for us |
|---|---|---|---|
| **FGS Paketstruktur 2.0** | Swedish package format for transfers to an e-arkiv | "E-ARK CSIP release version 2.1.0 samt E-ARK SIP release version 2.1.0 utgör tillsammans FGS Paketstruktur version 2.0", valid from 2023-03-30 [verified, xml.ra.se] | **High.** This is the package the kommun's e-arkiv will most likely accept. |
| **FGS Ärendehantering 2.0** | metadata for ärenden and handlingar | "FGS Ärendehantering 2.0 utgörs av CITS ERMS", schema version 2.1.2 [verified, xml.ra.se] | **High.** It maps almost one to one onto our `arende` and `handling` tables. |
| E-ARK CSIP / SIP / DIP | European package specifications (DILCIS Board) | Latest v2.2.0, released 2024-05-17 [verified, GitHub]. FGS still points to 2.1.0. | Build to **2.1.0** as FGS says. Check if the kommun accepts 2.2.0. |
| FGS Databas | a database dump for archiving, based on SIARD | exists [verified, riksarkivet.se list] | Low. Use it only if the kommun wants the whole database rather than records. |
| FGS Arkivredovisning, FGS Personal | archive description, person and organisation records (EAC-CPF) | exist [verified] | Medium. The arkivbeskrivning and arkivförteckning in 6 § arkivlagen. |
| METS, PREMIS | the structure and preservation metadata inside a CSIP package | part of CSIP [kontrollera exact versions] | comes with CSIP |
| OAIS (ISO 14721) | the reference model for archives | [kontrollera current edition] | terminology only |
| PDF/A (ISO 19005) | a long-term format for documents | [kontrollera which part the kommun wants: PDF/A-1b, 2b or 3] | Convert our own records (beslut, tjänsteanteckningar) to PDF/A. **Keep incoming originals unchanged** next to the PDF/A. |
| SS 12000 | the Swedish standard for data exchange between school IT systems (students, staff, groups) | [kontrollera version] | **Not an archive format.** It is only useful for matching persons against the student register. Low priority. |

## Recommendation in three levels

### Level 1: now, small (about 1–2 days of work)

Add `diarium-export` (a CLI, admin only, logged). It writes one folder:

```
export-<time>/
  README.md              what each file is, the field list, the code lists (riktning, status, lagrum)
  arenden.json / .csv    all ärenden
  handlingar.json / .csv all handlingar, including sekretess marking, lagrum, bevaras_till, gallrad_at
  logg.json              the audit log with the hash chain, so that a receiver can verify it
  filer/<sha256>         the original files
  MANIFEST.sha256        a checksum for every file
```

- JSON is the full truth. CSV is for people (`;` separator, UTF-8 BOM, the same `csv_cell` protection as today).
- Gallrade handlingar appear as metadata only. Their files are not included.
- The export contains sekretess data. Treat it like the in-house copy: encrypt it before it leaves the building.
- This alone removes most of the lock-in risk, and it is the basis for levels 2 and 3.

### Level 2: 2027, when there is time (about 1–2 weeks)

- Build one E-ARK **CSIP/SIP 2.1.0** package per closed ärende, or per year. Inside it:
  - METS
  - PREMIS (checksums, format, events such as "registrerad", "granskad", "gallrad")
  - an **ERMS 2.1.2** XML file for the ärende and its handlingar
  - PDF/A for our own records, plus the originals
- Validate with the official E-ARK validator (commons-ip) and the ERMS schema and schematron from xml.ra.se.
- Map our process codes (informationshanteringsplanen) to the ERMS classification.

### Level 3: 2028–2029, together with the kommun

- In 2028, ask the kommun's arkivmyndighet which format, which PDF/A level and which delivery method it wants, and whether it runs its own e-arkiv.
- Adapt the level 2 package to their profile.
- Write the arkivbeskrivning and arkivförteckning (6 § arkivlagen). The system can generate most of the förteckning from the process codes.
- Plan the first delivery with the kommun, including the fees under 16 a §.

## Status (2026-09-27)

The user approved levels 1 and 2 and asked for FGS Ärendehantering 2.0 support. Both are built:

- **Level 1: done.** `diarium-export` / `diarium-import` (`src/diarium/export.py`). The export is also a valid restore path: `diarium-import` reads it back into an empty database after a crash. Tested on the demo data: 18 handlingar, the log chain was intact after import, and `sha256sum -c MANIFEST.sha256` passes.
- **Level 2: done.** `diarium-earkiv` (`src/diarium/earkiv.py`) builds one E-ARK SIP per run, following Riksarkivet's `IP_example_1` layout:
  - `METS.xml` (CSIP/SIP 2.1.0, profile E-ARK-SIP, content type `citserms_v2_1`)
  - `representations/rep_1/data/ERMS.xml` (ERMS 2.1.2 = FGS Ärendehantering 2.0)
  - `metadata/preservation/premis.xml` (PREMIS 3.0)
  - `documentation/additionalPackageInfo.xml` (Riksarkivet)
  - the original files, and a PDF/A-2b rendition of every PDF (Ghostscript)
  - the schemas themselves (sources in `src/diarium/content/earkiv/schemas/KALLOR.md`)

  The tests validate every file against the official schemas and the ERMS schematron rules.
- **Official validation (2026-09-27).** Java 21, the E-ARK reference validator commons-ip 2.12.0 and veraPDF 1.30.2 are installed. Result on the demo package:
  - It found two real errors, both fixed: `mets/@PROFILE` must be the versioned `https://earksip.dilcis.eu/profile/E-ARK-SIP-v2-1-0.xml` (the unversioned address is now only a redirect page; Riksarkivet's own IP_example_1 also fails this and one more MUST rule), and e-mail files had the non-registered MIME type `application/eml` (now `message/rfc822`).
  - Remaining MUST finding: CSIP68 for `message/rfc822`. commons-ip's own MIME list lacks it, but IANA registers it (message.csv, RFC 2045/2046). It is reported as a known validator error.
  - SHOULD warnings left open: no representation-level METS and metadata folder (CSIPSTR12/13, Riksarkivet's example has the same layout), no descriptive metadata (CSIPSTR7), and the validator does not accept `citserms_v2_1` as content type (CSIP4; it is in the CSIP 2.1.0 vocabulary).
  - veraPDF: every PDF/A-2b rendition is compliant.
- Mapping choices: ärenden are ERMS `caseFile`s; handlingar without an ärende go in a separate aggregation "Lösa handlingar utan ärende"; handlingar marked EJ_ALLMAN are left out; gallrade handlingar stay as metadata with status `obliterated` and a `destroyed` date, but without files.
- **Level 3: still open.** It needs the kommun's answer on format, PDF/A level and delivery (in 2028).
- Not built: importing an ERMS package from another system. Level 1 covers restore into autodiarium. An ERMS import would only matter for migrating from another registry system.

## What I needed from you (answered)

1. Should I build level 1 (`diarium-export`) now? It is small and it removes the lock-in objection.
2. Levels 2 and 3: backlog for 2027, or earlier?
