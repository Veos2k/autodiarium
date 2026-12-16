# Deliver to an archive

This guide makes an **archive package** of the diarium, checks it with the official validators, and hands it over.
The package follows the E-ARK standard in the Swedish National Archives' common specifications (FGS), so that an
e-archive can take it in.

## When you need this

From 2029-01-01 the Archives Act applies to the school operator, except to smaller operators (at most 450 children
and pupils). The archive authority of the municipality then supervises the school's archive, and may take over
archives. Ask the municipality in good time how and when it wants deliveries. See the law wiki page
*Arkivlagen – från 2029* inside Autodiarium.

Until then, and for smaller operators, the documents are kept in Autodiarium for at least seven years
(29 kap. 16 f § skollagen), and the package is a way to keep a copy in an open, documented format.

**The diarium folder** on the file server ([diarium-folder.md](diarium-folder.md)) is not an archive delivery. It is a
working copy and a fallback for keeping the diarium by hand if Autodiarium stops. E-ARK stays the format for delivering
to an archive authority or for moving to another system.

## What the package contains

| Part | Standard |
|---|---|
| Package structure and `METS.xml` | FGS Paketstruktur 2.0 (E-ARK CSIP/SIP 2.1) |
| Cases and documents (`ERMS.xml`) | FGS Ärendehantering 2.0 (ERMS 2.1.2) |
| Preservation metadata | PREMIS 3.0 |
| Package information | Riksarkivet's `additionalPackageInfo` |
| The files | The original files, unchanged, plus a PDF/A-2b copy of every PDF |
| Schemas | The XML schemas the package uses, so that it can be checked without internet |

Documents that are not official (*inte allmän*) are left out. Choose a period (**From** and **To**) to get only
documents that came in or were drawn up in the period, and their cases. The period is written in the package
information (`startDate`, `endDate`). On the command line: `diarium-earkiv /mål --fran 2026-07-01 --till 2027-06-30`
(or `--ar 2027` for a calendar year).

## An extract for someone else (Excel, CSV, JSON)

When the municipality or another system wants the register in an everyday format instead, use **Utdrag ur diariet
för en period** on the **Säkerhetskopia** page, under *Gör nu*:

1. Choose **From** and **To**. The extract has the documents dated in the period and their cases.
2. Choose the format:
   - **Zip-fil**: `diarieforteckning.xlsx` (sheets *Om utdraget*, *Ärenden*, *Handlingar*, *Filer*), the same as
     CSV (UTF-8 with BOM, semicolon), `diarium.json` (each case with its documents and files), the files under
     `filer/<case number>/`, `README.txt` and `MANIFEST.sha256` (check with `sha256sum -c MANIFEST.sha256`).
   - **Bara diarieförteckningen i Excel**: the register only, the files are listed but not included.
3. Choose **Med maskning** or **Utan maskning**:
   - *Med maskning* gives the register as the public sees it: documents that are not official are left out, hidden
     fields read `[sekretess]`, student cases always hide sender and recipient and show only their kind as the title.
     A file in a document with secrecy is included masked when a masking is approved, otherwise a one-page PDF
     says that the document is secret and not included.
   - *Utan maskning* gives everything as it is in the diarium, including secret information. Store it like the
     diarium itself.
4. Click **Gör ett utdrag**. The extract shows up under *Exporter och arkivpaket*, where you download or delete it.
   Every extract is logged, without its contents.

An extract cannot be read back into Autodiarium. Use a whole export for that (see
[Back up and restore](backup-restore.md)).

The package holds personal data and secret information. Store and move it like the diarium itself.

## Before you start

- Autodiarium runs as in [Deploy Autodiarium on a school server](deploy-production.md).
- `ghostscript` is installed (step 1 of the deploy guide). It makes the PDF/A copies.
- A folder for exports is set, or a backup folder (exports then go to its subfolder `export/`).
  See [Back up and restore](backup-restore.md).

## Step 1: Install the official validators

Autodiarium checks every package with its own checks. With these tools it also runs the official validators. They are
optional, but the archive will use them, so it is good to run them first.

1. Java 21:

   ```bash
   sudo apt install openjdk-21-jre-headless
   ```

2. The E-ARK validator (commons-ip). Download `commons-ip2-cli-2.12.0.jar` from
   [github.com/keeps/commons-ip/releases](https://github.com/keeps/commons-ip/releases) and put it in `/opt/commons-ip/`:

   ```bash
   sudo mkdir -p /opt/commons-ip
   sudo cp commons-ip2-cli-2.12.0.jar /opt/commons-ip/
   ```

3. veraPDF, which checks the PDF/A copies. Download the installer from
   [software.verapdf.org](https://software.verapdf.org/releases/verapdf-installer.zip), unpack it, and install it
   without questions with the answer file in Autodiarium's `deploy/` folder:

   ```bash
   unzip verapdf-installer.zip
   cd verapdf-greenfield-*/
   sudo ./verapdf-install /opt/diarium/deploy/verapdf-auto-install.xml
   /opt/verapdf/verapdf --version
   ```

Autodiarium finds the tools in these places by itself. Other places: see `DIARIUM_EARK_VALIDATOR` and `DIARIUM_VERAPDF`
in [Configuration](../reference/configuration.md).

## Step 2: Make the package

The system administrator can do it in the browser: **Säkerhetskopia** → **Gör nu** → **Gör ett arkivpaket**, with a year or
all years. When the job is done, the page shows the result of the checks, and the package is listed under
**Exporter och arkivpaket**, where it can be downloaded as a `.tar.gz` file.

Or on the server:

```bash
sudo diarium earkiv /srv/diarium-backup/export --ar 2027
```

The command prints the path of the new package, a folder named `autodiarium-<time>`.

## Step 3: Check the package

```bash
sudo diarium earkiv --kontrollera /srv/diarium-backup/export/autodiarium-<time> --officiell
```

The result is JSON:

- `"ok": true` at the top: Autodiarium's own check passed. Every file in the package is listed in `METS.xml`, and
  every listed file is there with the right size and SHA-256 checksum.
- `officiell.eark.sammanfattning.result`: `VALID` from the E-ARK validator. Warnings (`varningar`) about
  recommendations (SHOULD and MAY) are normal.
- `officiell.pdfa.filer`: `true` for each PDF/A copy that veraPDF accepts.

A tool that is not installed gives `null`.

## Step 4: Hand it over

Deliver the package as the archive says, for example as the `.tar.gz` file from the page, on an encrypted disk.
Keep a record of what was delivered: the job on the page, and the download, are logged in Autodiarium's log.

Delivering a copy does not remove anything from Autodiarium. Disposal (*gallring*) is a separate decision, made by the
registrar in Autodiarium according to the information management plan.

<details>
<summary><strong>Notes for experienced administrators</strong></summary>

- The package is a SIP (submission information package), not an AIP. The archive builds its own AIP from it.
- `--utan-pdfa` leaves out the PDF/A copies, for example when Ghostscript is missing.
- A known false error: commons-ip 2.12.0 does not list `message/rfc822` (e-mail) among its MIME types, although
  IANA registers it (RFC 2046). Autodiarium reports that single finding as a warning, marked as a known validator error.
- The tests in `tests/` validate every package against the official schemas (METS, ERMS with its Schematron rules,
  PREMIS, additionalPackageInfo), with the schemas that are shipped in the package.
- A full export in open formats (JSON per table, CSV, files, `MANIFEST.sha256`) is another thing: it is for moving
  Autodiarium, not for an archive. See `diarium-export` in the [command reference](../reference/cli.md).

</details>
