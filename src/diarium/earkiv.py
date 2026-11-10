"""Skapa E-ARK-paket (FGS Paketstruktur 2.0) med ärendehantering (FGS Ärendehantering 2.0).

    # exportera allt som SIP-paket
    DIARIUM_DB=data/diarium.db DIARIUM_STORE=data/objects diarium-earkiv /mål
    # exportera ett visst år
    diarium-earkiv /mål --ar 2027
    # kontrollera ett paket
    diarium-earkiv --kontrollera /mål/autodiarium-2027-03-01T020000

Paketet innehåller ERMS (ärenden och handlingar), METS (mappstruktur), PREMIS
(bevarandemetadata) och additionalPackageInfo. Alla filer listas i METS med
kontrollsumma och storlek, så att paketet kan verifieras senare.
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import importlib.metadata

# Namnrymden för ERMS, PREMIS och METS
NS_ERMS = "https://DILCIS.eu/XML/ERMS"
NS_PREMIS = "http://www.loc.gov/premis/v3"
NS_METS = "http://www.loc.gov/METS/"
NS_XSI = "http://www.w3.org/2001/XMLSchema-instance"
NS_XLINK = "http://www.w3.org/1999/xlink"
NS_CSIP = "https://DILCIS.eu/XML/METS/CSIPExtensionMETS"
NS_SIP = "https://DILCIS.eu/XML/METS/SIPExtensionMETS"
NS_APINFO = "http://xml.ra.se/e-arkiv/implementation-IP/version10/SNAadditionalPackageInfo"

PROFIL = "https://earksip.dilcis.eu/profile/E-ARK-SIP-v2-1-0.xml"
SCHEMAS = os.path.join(os.path.dirname(__file__), "content", "earkiv", "schemas")


def _version():
    """Version av diarium, för att skriva i paketen."""
    try:
        return importlib.metadata.version("diarium")
    except Exception:
        return "okänd"


def _dt(v):
    """Omvandla en tidssträng till xs:dateTime-format (ISO 8601 med T)."""
    if v is None:
        return None
    v = v.replace(" ", "T")
    if len(v) == 10:  # bara datum, t.ex. "2027-01-01"
        return v + "T00:00:00"
    return v


def _lagrum(v):
    """Parsa sekretess_lagrum till en lista. Kan vara JSON eller enkel sträng."""
    if not v:
        return []
    try:
        lista = json.loads(v)
        if isinstance(lista, list):
            return lista
    except json.JSONDecodeError:
        pass
    return [v]


# Diariet sparar e-post som "application/eml". Det är inte en registrerad MIME-typ, och METS kräver en
# registrerad typ (IANA). E-ARK:s validerare underkänner annars paketet (CSIP68).
IANA_MIME = {"application/eml": "message/rfc822"}


def _iana(mime):
    """MIME-typ som får stå i METS och PREMIS."""
    mime = mime or "application/octet-stream"
    return IANA_MIME.get(mime, mime)


def _filtyp(namn):
    """Filändelse (inklusive punkt) eller "" om ingen."""
    dot = namn.rfind(".")
    if dot > 0:
        return namn[dot:]
    return ""


def _filinfo(path):
    """Storlek och sha256 för en fil."""
    data = open(path, "rb").read()
    return len(data), hashlib.sha256(data).hexdigest()


def kontrollera_sip(paket):
    """Kontrollera att paketet stämmer överens med METS.xml."""
    fel = []
    mets_path = os.path.join(paket, "METS.xml")
    if not os.path.exists(mets_path):
        return {"ok": False, "fel": ["METS.xml saknas"]}

    try:
        root = ET.parse(mets_path).getroot()
    except ET.ParseError as e:
        return {"ok": False, "fel": [f"METS.xml kunde inte läsas: {e}"]}

    # Samla alla listade filer
    listade = {}
    for f in root.iter(f"{{{NS_METS}}}file"):
        fl = f.find(f"{{{NS_METS}}}FLocat")
        if fl is None:
            continue
        href = fl.get(f"{{{NS_XLINK}}}href")
        listade[href] = f
    for md in root.iter(f"{{{NS_METS}}}mdRef"):
        href = md.get(f"{{{NS_XLINK}}}href")
        listade[href] = md

    # Kontrollera varje listad fil
    for href, el in listade.items():
        path = os.path.join(paket, href)
        if not os.path.exists(path):
            fel.append(f"saknas: {href}")
            continue
        storlek, sha = _filinfo(path)
        if el.get("SIZE") and int(el.get("SIZE")) != storlek:
            fel.append(f"ändrad: {href}")
        if el.get("CHECKSUM") and el.get("CHECKSUM").lower() != sha:
            fel.append(f"ändrad: {href}")

    # Kontrollera att alla filer finns med (utom METS.xml)
    for rot, _, filer in os.walk(paket):
        for namn in filer:
            rel = os.path.relpath(os.path.join(rot, namn), paket).replace(os.sep, "/")
            if rel != "METS.xml" and rel not in listade:
                fel.append(f"inte listad: {rel}")

    # ERMS pekar på filerna i representationen. Varje sökväg där måste finnas (slutgranskningen 2026-10-17).
    for rot, _, filer in os.walk(paket):
        if "ERMS.xml" not in filer:
            continue
        try:
            erms = ET.parse(os.path.join(rot, "ERMS.xml")).getroot()
        except ET.ParseError as e:
            fel.append(f"ERMS.xml kunde inte läsas: {e}")
            continue
        rep = os.path.dirname(rot)
        for el in erms.iter(f"{{{NS_ERMS}}}appendix"):
            sokvag = el.get("path")
            if sokvag and not os.path.exists(os.path.join(rep, sokvag)):
                fel.append(f"saknas: {os.path.relpath(os.path.join(rep, sokvag), paket)}")

    return {"ok": not fel, "fel": fel}


def _pdfa_rendition(orig_path, sha, ut_mapp):
    """Skapa PDF/A-2b-version av en fil med Ghostscript. Returnerar True om det lyckades."""
    lib = sorted(glob.glob("/usr/share/ghostscript/*/lib/PDFA_def.ps"))
    icc = sorted(glob.glob("/usr/share/ghostscript/*/iccprofiles/default_rgb.icc"))
    if not lib or not icc:
        return False

    # Skapa en kopia av PDFA_def.ps med rätt ICC-profil
    med_tmp = tempfile.mkdtemp()
    try:
        pdfa_def = os.path.join(med_tmp, "PDFA_def.ps")
        original = open(lib[-1], encoding="utf-8").read()
        ny = original.replace("/ICCProfile (srgb.icc)", f"/ICCProfile ({icc[-1]})")
        open(pdfa_def, "w", encoding="utf-8").write(ny)

        ut = os.path.join(ut_mapp, f"{sha}.pdf")
        argv = [
            "gs", "-q", "-dPDFA=2", "-dBATCH", "-dNOPAUSE", "-dPDFACompatibilityPolicy=1",
            "-sColorConversionStrategy=RGB", f"--permit-file-read={icc[-1]}",
            "-sDEVICE=pdfwrite", "-o", ut, pdfa_def, orig_path
        ]
        subprocess.run(argv, check=True, timeout=120, capture_output=True)
        os.chmod(ut, 0o444)
    except Exception:
        return False
    finally:
        shutil.rmtree(med_tmp, ignore_errors=True)
    return True


def _kontorsfil_till_pdf(path, tmp_mapp):
    """Konvertera kontorsdokument till PDF med soffice. Returnerar sökväg till PDF eller None."""
    if not shutil.which("soffice"):
        return None
    try:
        subprocess.run(
            ["soffice", "--headless", "--convert-to", "pdf", "--outdir", tmp_mapp, path],
            check=True, timeout=120, capture_output=True
        )
    except Exception:
        return None
    # Hitta den skapade PDF-filen
    namn = os.path.splitext(os.path.basename(path))[0]
    pdf = os.path.join(tmp_mapp, f"{namn}.pdf")
    return pdf if os.path.exists(pdf) else None


def _gs_version():
    """Hämta Ghostscript-versionen."""
    try:
        r = subprocess.run(["gs", "--version"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip()
    except Exception:
        return "okänd"


def _erms_handling(h, arende_nr, processer, handling_filer, pdfa_filer):
    """Skapa ett ERMS-record-element för en handling."""
    r = ET.Element(f"{{{NS_ERMS}}}record", {
        f"systemIdentifier": f"autodiarium:handling:{h['id']}",
        f"recordType": h["riktning"],
        f"recordPhysicalOrDigital": "digitial",
    })

    # objectId
    if arende_nr:
        obj = f"{arende_nr}:{h['lopnr'] or h['id']}"
    else:
        obj = f"handling:{h['id']}"
    ET.SubElement(r, f"{{{NS_ERMS}}}objectId").text = obj

    # classification
    if h["process_kod"]:
        cl = ET.SubElement(r, f"{{{NS_ERMS}}}classification", {
            f"classificationId": "process",
            f"classificationCode": h["process_kod"],
        })
        cl.text = processer.get(h["process_kod"]) or h["process_kod"]

    # parentAggregationId
    ET.SubElement(r, f"{{{NS_ERMS}}}parentAggregationId").text = arende_nr or "Diarium"

    # title
    ET.SubElement(r, f"{{{NS_ERMS}}}title").text = h.get("beskrivning") or ""

    # status
    status_val = "prepared"
    if h.get("gallrad_at"):
        status_val = "obliterated"
    elif h["riktning"] == "INKOMMEN":
        status_val = "received"
    elif h.get("mottagare"):
        status_val = "expedited"
    ET.SubElement(r, f"{{{NS_ERMS}}}status", {f"value": status_val})

    # runningNumber
    if h["lopnr"] is not None and str(h["lopnr"]).isdecimal():
        ET.SubElement(r, f"{{{NS_ERMS}}}runningNumber").text = str(h["lopnr"])

    # restriction
    lagrum = _lagrum(h.get("sekretess_lagrum"))
    if lagrum:
        rest = ET.SubElement(r, f"{{{NS_ERMS}}}restriction", {
            f"restrictionType": "confidential"
        })
        for lag in lagrum:
            ET.SubElement(rest, f"{{{NS_ERMS}}}regulation").text = lag

    # disposal
    if h.get("bevaras_till"):
        disp = ET.SubElement(r, f"{{{NS_ERMS}}}disposal", {f"disposable": "true"})
        dates = ET.SubElement(disp, f"{{{NS_ERMS}}}dates")
        dd = ET.SubElement(dates, f"{{{NS_ERMS}}}disposalDate", {
            f"dateType": "disposal_date"
        })
        dd.text = _dt(h["bevaras_till"])

    # direction
    if h["riktning"] == "INKOMMEN":
        dir_def = "incoming"
    elif h["riktning"] == "UPPRATTAD" and h.get("mottagare"):
        dir_def = "outgoing"
    else:
        dir_def = "internal_memo_without_follow-up"
    ET.SubElement(r, f"{{{NS_ERMS}}}direction", {f"directionDefinition": dir_def})

    # agents
    if h.get("avsandare") or h.get("mottagare"):
        agents = ET.SubElement(r, f"{{{NS_ERMS}}}agents")
        if h.get("avsandare"):
            a = ET.SubElement(agents, f"{{{NS_ERMS}}}agent", {f"agentType": "sender"})
            ET.SubElement(a, f"{{{NS_ERMS}}}name").text = h["avsandare"]
        if h.get("mottagare"):
            a = ET.SubElement(agents, f"{{{NS_ERMS}}}agent", {f"agentType": "receiver"})
            ET.SubElement(a, f"{{{NS_ERMS}}}name").text = h["mottagare"]

    # dates
    if h.get("inkom_at") or h.get("upprattad_at") or h.get("gallrad_at"):
        dates = ET.SubElement(r, f"{{{NS_ERMS}}}dates")
        if h.get("inkom_at"):
            d = ET.SubElement(dates, f"{{{NS_ERMS}}}date", {f"dateType": "received"})
            d.text = _dt(h["inkom_at"])
        if h.get("upprattad_at"):
            d = ET.SubElement(dates, f"{{{NS_ERMS}}}date", {f"dateType": "created"})
            d.text = _dt(h["upprattad_at"])
        if h.get("gallrad_at"):
            d = ET.SubElement(dates, f"{{{NS_ERMS}}}date", {f"dateType": "destroyed"})
            d.text = _dt(h["gallrad_at"])

    # notes
    if (h.get("kanal") or h.get("allman_status") or h.get("granskad_av") or
            h.get("sekretess_falt")):
        notes = ET.SubElement(r, f"{{{NS_ERMS}}}notes")
        if h.get("kanal"):
            n = ET.SubElement(notes, f"{{{NS_ERMS}}}note", {f"noteType": "kanal"})
            n.text = h["kanal"]
        if h.get("allman_status"):
            n = ET.SubElement(notes, f"{{{NS_ERMS}}}note", {f"noteType": "allman_status"})
            n.text = h["allman_status"]
        if h.get("granskad_av"):
            n = ET.SubElement(notes, f"{{{NS_ERMS}}}note", {f"noteType": "granskad_av"})
            n.text = f"{h['granskad_av']} {h.get('granskad_at') or ''}".strip()
        if h.get("sekretess_falt"):
            n = ET.SubElement(notes, f"{{{NS_ERMS}}}note", {f"noteType": "sekretess_falt"})
            n.text = h["sekretess_falt"]

    # additionalInformation (bara om inte gallrad och har filer)
    if not h.get("gallrad_at") and handling_filer:
        addinfo = ET.SubElement(r, f"{{{NS_ERMS}}}additionalInformation")
        for f in handling_filer:
            sha = f["sha256"]
            ext = _filtyp(f["ursprungsnamn"] or "")
            namn = f["ursprungsnamn"] or sha
            app = ET.SubElement(addinfo, f"{{{NS_ERMS}}}appendix", {
                f"name": namn,
                f"fileFormat": ext.lstrip(".") or (f["mime"] or "unknown"),
                f"path": f"data/filer/{sha}{ext}",
            })
            # PDF/A rendition
            if sha in pdfa_filer:
                ET.SubElement(addinfo, f"{{{NS_ERMS}}}appendix", {
                    f"name": f"{namn} (PDF/A)",
                    f"fileFormat": "pdf",
                    f"originalFileFormat": ext.lstrip("."),
                    f"path": f"data/pdfa/{sha}.pdf",
                })

    return r


def skapa_sip(db_path, store, mal, ar=None, pdfa=True, fran=None, till=None):
    """Skapa ett E-ARK SIP-paket. Returnerar sökvägen till paketmappen. ar, eller fran och till (ISO-datum, båda med):
    bara handlingarna med datum i perioden och deras ärenden (användaren 2026-11-02: välja en period)."""
    if ar and not (fran or till):
        fran, till = f"{int(ar):04d}-01-01", f"{int(ar):04d}-12-31"
    fran, till = fran or "0000-01-01", till or "9999-12-31"
    period = (fran, till) != ("0000-01-01", "9999-12-31")
    # Ögonblicksbild av databasen
    med_tmp = tempfile.mkdtemp()
    snapshot = os.path.join(med_tmp, "snapshot.db")
    try:
        kalla = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        kalla.row_factory = sqlite3.Row
        med_snapshot = sqlite3.connect(snapshot)
        med_snapshot.row_factory = sqlite3.Row
        kalla.backup(med_snapshot)
        kalla.close()

        # Huvudman
        row = med_snapshot.execute(
            "SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'"
        ).fetchone()
        huvudman_namn = row[0] if row else "Okänd huvudman"
        row = med_snapshot.execute(
            "SELECT varde FROM installning WHERE nyckel = 'huvudman_orgnr'"
        ).fetchone()
        huvudman_orgnr = row[0] if row else "0"
        # Håll bara siffror
        huvudman_orgnr = "".join(c for c in huvudman_orgnr if c.isdecimal()) or "0"

        # Processnamn
        processer = {}
        for r in med_snapshot.execute("SELECT kod, namn FROM process"):
            processer[r[0]] = r[1]

        # Välj ut handlingar
        if period:
            handlings = [dict(r) for r in med_snapshot.execute(
                "SELECT * FROM handling WHERE allman_status != 'EJ_ALLMAN' "
                "AND substr(COALESCE(inkom_at, upprattad_at), 1, 10) BETWEEN ? AND ? ORDER BY id",
                (fran, till)
            ).fetchall()]
        else:
            handlings = [dict(r) for r in med_snapshot.execute(
                "SELECT * FROM handling WHERE allman_status != 'EJ_ALLMAN' ORDER BY id"
            ).fetchall()]

        # Välj ut ärenden
        if period:
            arende_ids = set(h["arende_id"] for h in handlings if h["arende_id"])
            if arende_ids:
                arenden = [dict(r) for r in med_snapshot.execute(
                    "SELECT * FROM arende WHERE id IN ({}) ORDER BY id".format(
                        ",".join("?" * len(arende_ids))
                    ), tuple(arende_ids)
                ).fetchall()]
            else:
                arenden = []
        else:
            arenden = [dict(r) for r in med_snapshot.execute(
                "SELECT * FROM arende ORDER BY id"
            ).fetchall()]

        # Bygg paket
        tid = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%S")
        objid = f"autodiarium-{tid}"
        mapp = os.path.join(mal, f"{objid}.tmp")
        os.makedirs(mapp)

        # Kopiera scheman (utom KALLOR.md)
        os.makedirs(os.path.join(mapp, "schemas"))
        for namn in os.listdir(SCHEMAS):
            if namn != "KALLOR.md":
                shutil.copy(os.path.join(SCHEMAS, namn), os.path.join(mapp, "schemas", namn))

        # Skapa mappar
        os.makedirs(os.path.join(mapp, "documentation"))
        os.makedirs(os.path.join(mapp, "metadata", "preservation"))
        os.makedirs(os.path.join(mapp, "representations", "rep_1", "data"))
        os.makedirs(os.path.join(mapp, "representations", "rep_1", "data", "filer"))
        pdfa_mapp = os.path.join(mapp, "representations", "rep_1", "data", "pdfa")
        if pdfa:
            os.makedirs(pdfa_mapp)

        # Samla filer som ska kopieras (en per sha256)
        valda_shas = {}
        fil_filer = {}
        for h in handlings:
            if h["gallrad_at"]:
                continue
            for f in med_snapshot.execute(
                "SELECT * FROM fil WHERE handling_id = ? AND COALESCE(roll, '') != 'PDF' ORDER BY id", (h["id"],)
            ):
                f = dict(f)
                sha = f["sha256"]
                if sha not in valda_shas:
                    valda_shas[sha] = f
                    # Kopiera filen
                    src = os.path.join(store, sha[:2], sha)
                    ext = _filtyp(f["ursprungsnamn"] or "")
                    dst = os.path.join(
                        mapp, "representations", "rep_1", "data", "filer", f"{sha}{ext}"
                    )
                    if os.path.exists(src):
                        shutil.copyfile(src, dst)
                        if hashlib.sha256(open(dst, "rb").read()).hexdigest() != sha:
                            raise OSError(f"fil stämmer inte: {sha}")
                        os.chmod(dst, 0o444)
                        fil_filer[sha] = dst
                    else:
                        fil_filer[sha] = None

        # Samla filer per handling (för ERMS additionalInformation)
        filer_per_handling = {}
        for h in handlings:
            if h["gallrad_at"]:
                continue
            filer = []
            for f in med_snapshot.execute(
                "SELECT * FROM fil WHERE handling_id = ? AND COALESCE(roll, '') != 'PDF' ORDER BY id", (h["id"],)
            ):
                if fil_filer.get(f["sha256"], "") is None:
                    continue  # filen saknas i lagret: ERMS ska inte peka på den (slutgranskningen 2026-10-17)
                filer.append(dict(f))
            filer_per_handling[h["id"]] = filer

        # PDF/A-renditioner
        pdfa_fel = []
        pdfa_filer = {}
        saknade = [sha for sha, dst in fil_filer.items() if dst is None]
        if pdfa and shutil.which("gs"):
            for sha, dst in fil_filer.items():
                if dst is None:
                    continue
                fil = valda_shas[sha]
                mime = fil["mime"] or ""
                ext = _filtyp(fil["ursprungsnamn"] or "").lower()
                om_pdf = mime == "application/pdf" or "pdf" in mime
                om_kontor = any(k in mime for k in ("officedocument", "msword", "opendocument"))
                om_kontor_ext = ext in (".doc", ".docx", ".odt", ".rtf")
                if not (om_pdf or om_kontor or om_kontor_ext):
                    continue
                # Kontorsdokument: konvertera först till PDF
                kalla_pdf = dst
                tmp_mapp = None
                if om_kontor or om_kontor_ext:
                    tmp_mapp = tempfile.mkdtemp()
                    try:
                        pdf_path = _kontorsfil_till_pdf(dst, tmp_mapp)
                        if pdf_path:
                            kalla_pdf = pdf_path
                        else:
                            pdfa_fel.append(sha)
                            continue
                    finally:
                        pass
                try:
                    if _pdfa_rendition(kalla_pdf, sha, pdfa_mapp):
                        pdfa_filer[sha] = True
                    else:
                        pdfa_fel.append(sha)
                finally:
                    if tmp_mapp:
                        shutil.rmtree(tmp_mapp, ignore_errors=True)
        elif pdfa:
            pdfa_fel.append("PDF/A: Ghostscript saknas")

        # Ärendets bevarandetid: den längsta tiden bland handlingarna, annars 7 år från att ärendet öppnades
        # (användaren 2026-11-10). Räknas här, medan ögonblicksbilden är öppen.
        from .service import plus_ar as _plus_ar
        arende_tid = {}
        for a in arenden:
            rader = med_snapshot.execute(
                "SELECT bevaras_till FROM handling WHERE arende_id = ? AND gallrad_at IS NULL AND makulerad_at IS NULL "
                "AND bevaras_till IS NOT NULL", (a["id"],)).fetchall()
            evig = med_snapshot.execute(
                "SELECT 1 FROM handling WHERE arende_id = ? AND gallrad_at IS NULL AND makulerad_at IS NULL "
                "AND bevaras_till IS NULL AND process_kod IS NOT NULL", (a["id"],)).fetchone()
            if evig:
                arende_tid[a["id"]] = None
            elif rader:
                arende_tid[a["id"]] = max(r[0] for r in rader)
            else:
                try:
                    arende_tid[a["id"]] = _plus_ar(datetime.fromisoformat(a["oppnad_at"]), 7).strftime("%Y-%m-%d")
                except (ValueError, TypeError):
                    arende_tid[a["id"]] = None

        # Stäng snapshot
        med_snapshot.close()

        # ERMS.xml
        ET.register_namespace("", NS_ERMS)
        ET.register_namespace("xsi", NS_XSI)

        erms_root = ET.Element(f"{{{NS_ERMS}}}erms", {
            f"{{{NS_XSI}}}schemaLocation": f"{NS_ERMS} ../../../schemas/ERMS.xsd"
        })

        # control
        control = ET.SubElement(erms_root, f"{{{NS_ERMS}}}control")
        ident = ET.SubElement(control, f"{{{NS_ERMS}}}identification", {
            f"identificationType": "UUID"
        })
        ident.text = str(uuid.uuid4())
        maint = ET.SubElement(control, f"{{{NS_ERMS}}}maintenanceInformation")
        ET.SubElement(maint, f"{{{NS_ERMS}}}maintenanceStatus", {f"value": "new"})
        agency = ET.SubElement(maint, f"{{{NS_ERMS}}}maintenanceAgency")
        ET.SubElement(agency, f"{{{NS_ERMS}}}agencyCode", {
            f"type": "organization_number"
        }).text = huvudman_orgnr
        ET.SubElement(agency, f"{{{NS_ERMS}}}agencyName").text = huvudman_namn
        hist = ET.SubElement(maint, f"{{{NS_ERMS}}}maintenanceHistory")
        evt = ET.SubElement(hist, f"{{{NS_ERMS}}}maintenanceEvent")
        ET.SubElement(evt, f"{{{NS_ERMS}}}eventType", {f"value": "created"})
        ET.SubElement(evt, f"{{{NS_ERMS}}}eventDateTime").text = datetime.now(
            timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%S")
        agent = ET.SubElement(evt, f"{{{NS_ERMS}}}agent", {f"agentType": "creator"})
        ET.SubElement(agent, f"{{{NS_ERMS}}}name").text = f"autodiarium {_version()}"

        # aggregations
        aggs = ET.SubElement(erms_root, f"{{{NS_ERMS}}}aggregations")

        # Diarium-agggregation
        diarium_agg = ET.SubElement(aggs, f"{{{NS_ERMS}}}aggregation", {
            f"systemIdentifier": "autodiarium:diarium",
            f"aggregationType": "own_aggregation_definition",
            f"otherAggregationType": "serie",
        })
        ET.SubElement(diarium_agg, f"{{{NS_ERMS}}}objectId").text = "Diarium"
        ET.SubElement(diarium_agg, f"{{{NS_ERMS}}}title").text = f"{huvudman_namn}, diarium"

        # Ärenden (caseFile)
        for arende in arenden:
            # Ärendets tid kommer från handlingarna, inte från en sparad process (användaren 2026-11-10).
            arende["bevaras_till"] = arende_tid.get(arende["id"])
            cf = ET.SubElement(diarium_agg, f"{{{NS_ERMS}}}aggregation", {
                f"systemIdentifier": f"autodiarium:arende:{arende['id']}",
                f"aggregationType": "caseFile",
            })
            ET.SubElement(cf, f"{{{NS_ERMS}}}objectId").text = arende["arende_nr"]
            if arende["process_kod"]:
                cl = ET.SubElement(cf, f"{{{NS_ERMS}}}classification", {
                    f"classificationId": "process",
                    f"classificationCode": arende["process_kod"],
                })
                cl.text = processer.get(arende["process_kod"]) or arende["process_kod"]
            ET.SubElement(cf, f"{{{NS_ERMS}}}parentAggregationId").text = "Diarium"
            ET.SubElement(cf, f"{{{NS_ERMS}}}title").text = arende["rubrik"]
            status_val = "open" if arende["status"] == "OPPEN" else "closed"
            ET.SubElement(cf, f"{{{NS_ERMS}}}status", {f"value": status_val})
            lagrum = _lagrum(arende.get("sekretess_lagrum"))
            if lagrum:
                rest = ET.SubElement(cf, f"{{{NS_ERMS}}}restriction", {
                    f"restrictionType": "confidential"
                })
                for lag in lagrum:
                    ET.SubElement(rest, f"{{{NS_ERMS}}}regulation").text = lag
            if arende.get("bevaras_till"):
                disp = ET.SubElement(cf, f"{{{NS_ERMS}}}disposal", {f"disposable": "true"})
                dates = ET.SubElement(disp, f"{{{NS_ERMS}}}dates")
                dd = ET.SubElement(dates, f"{{{NS_ERMS}}}disposalDate", {
                    f"dateType": "disposal_date"
                })
                dd.text = _dt(arende["bevaras_till"])
            # dates (oppnad_at, avslutad_at)
            if arende.get("oppnad_at") or arende.get("avslutad_at"):
                dates = ET.SubElement(cf, f"{{{NS_ERMS}}}dates")
                if arende.get("oppnad_at"):
                    d = ET.SubElement(dates, f"{{{NS_ERMS}}}date", {
                        f"dateType": "opened"
                    })
                    d.text = _dt(arende["oppnad_at"])
                if arende.get("avslutad_at"):
                    d = ET.SubElement(dates, f"{{{NS_ERMS}}}date", {
                        f"dateType": "closed"
                    })
                    d.text = _dt(arende["avslutad_at"])
            # typ som note
            if arende.get("typ") and arende["typ"] != "ARENDE":
                notes = ET.SubElement(cf, f"{{{NS_ERMS}}}notes")
                n = ET.SubElement(notes, f"{{{NS_ERMS}}}note", {f"noteType": "typ"})
                n.text = arende["typ"]

            # Handlingar i ärendet
            for h in handlings:
                if h["arende_id"] == arende["id"]:
                    r = _erms_handling(
                        h, arende["arende_nr"], processer,
                        filer_per_handling.get(h["id"], []), pdfa_filer
                    )
                    cf.append(r)

        # Lösa handlingar (utan ärende) – i en egen aggregation
        losa = [h for h in handlings if not h["arende_id"]]
        if losa:
            losa_agg = ET.SubElement(diarium_agg, f"{{{NS_ERMS}}}aggregation", {
                f"systemIdentifier": "autodiarium:losa-handlingar",
                f"aggregationType": "own_aggregation_definition",
                f"otherAggregationType": "losa-handlingar",
            })
            ET.SubElement(losa_agg, f"{{{NS_ERMS}}}objectId").text = "Lösa handlingar"
            ET.SubElement(losa_agg, f"{{{NS_ERMS}}}parentAggregationId").text = "Diarium"
            ET.SubElement(losa_agg, f"{{{NS_ERMS}}}title").text = "Lösa handlingar utan ärende"
            for h in losa:
                r = _erms_handling(
                    h, None, processer,
                    filer_per_handling.get(h["id"], []), pdfa_filer
                )
                losa_agg.append(r)

        # Skriv ERMS.xml
        erms_path = os.path.join(mapp, "representations", "rep_1", "data", "ERMS.xml")
        ET.indent(erms_root)  # läsbart för människor
        ET.ElementTree(erms_root).write(erms_path, encoding="UTF-8", xml_declaration=True)

        # additionalPackageInfo.xml
        apinfo_path = os.path.join(mapp, "documentation", "additionalPackageInfo.xml")
        apinfo = ET.Element(f"{{{NS_APINFO}}}additionalPackageInfo", {
            f"{{{NS_XSI}}}schemaLocation": f"{NS_APINFO} ../schemas/SNAadditionalPackageInfo.xsd"
        })
        ap_control = ET.SubElement(apinfo, f"{{{NS_APINFO}}}control")
        ap_id = ET.SubElement(ap_control, f"{{{NS_APINFO}}}identification", {f"type": "UUID"})
        ap_id.text = str(uuid.uuid4())
        ET.SubElement(ap_control, f"{{{NS_APINFO}}}status").text = "NEW"
        ET.SubElement(ap_control, f"{{{NS_APINFO}}}creationDate").text = datetime.now(
            timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%S")
        ap_creator = ET.SubElement(ap_control, f"{{{NS_APINFO}}}creator")
        ET.SubElement(ap_creator, f"{{{NS_APINFO}}}creatorName").text = huvudman_namn
        ET.SubElement(ap_creator, f"{{{NS_APINFO}}}creatorCode", {f"type": "ORG"}).text = (
            huvudman_orgnr
        )
        ap_pkg = ET.SubElement(apinfo, f"{{{NS_APINFO}}}package", {f"id": objid})
        ET.SubElement(ap_pkg, f"{{{NS_APINFO}}}archiveName").text = f"{huvudman_namn}, diarium"
        ap_disp = ET.SubElement(ap_pkg, f"{{{NS_APINFO}}}disposal", {f"disposable": "true"})
        ET.SubElement(ap_disp, f"{{{NS_APINFO}}}disposalDesc").text = (
            "Handlingarna får gallras tidigast det datum som står i ERMS.xml "
            "(disposalDate), enligt informationshanteringsplanen."
        )
        ap_access = ET.SubElement(ap_pkg, f"{{{NS_APINFO}}}accessRestrict", {
            f"restricted": "true"
        })
        ET.SubElement(ap_access, f"{{{NS_APINFO}}}accessRestrictDesc").text = (
            "Paketet innehåller uppgifter som kan omfattas av sekretess enligt OSL. "
            "Se restriction i ERMS.xml."
        )
        ap_use = ET.SubElement(ap_pkg, f"{{{NS_APINFO}}}useRestrict", {f"restricted": "true"})
        ET.SubElement(ap_use, f"{{{NS_APINFO}}}useRestrictDesc").text = (
            "Paketet innehåller personuppgifter."
        )
        if period:
            ET.SubElement(ap_pkg, f"{{{NS_APINFO}}}startDate").text = fran
            ET.SubElement(ap_pkg, f"{{{NS_APINFO}}}endDate").text = till
        else:
            if handlings:
                datum = []
                for h in handlings:
                    d = h["inkom_at"] or h["upprattad_at"]
                    if d:
                        datum.append(d[:10])
                if datum:
                    ET.SubElement(ap_pkg, f"{{{NS_APINFO}}}startDate").text = min(datum)
                    ET.SubElement(ap_pkg, f"{{{NS_APINFO}}}endDate").text = max(datum)
        ET.SubElement(ap_pkg, f"{{{NS_APINFO}}}audience", {f"publishable": "false"})
        ET.indent(apinfo)  # läsbart för människor
        ET.ElementTree(apinfo).write(apinfo_path, encoding="UTF-8", xml_declaration=True)

        # premis.xml
        premis_path = os.path.join(mapp, "metadata", "preservation", "premis.xml")
        _skriv_premis(mapp, premis_path, fil_filer, valda_shas, pdfa_filer, objid)

        # METS.xml (skrivs sist)
        mets_path = os.path.join(mapp, "METS.xml")
        _skriv_mets(mapp, mets_path, objid, huvudman_namn, huvudman_orgnr, fil_filer,
                    valda_shas, pdfa_filer)

        # Flytta på plats
        os.rename(mapp, os.path.join(mal, objid))

        # Logga i diariet
        try:
            from .sakerhetskopia import _logga
            _logga(db_path, "earkiv", {
                "paket": objid,
                "ar": ar,
                "period": [fran, till] if period else None,
                "arenden": len(arenden),
                "handlingar": len(handlings),
                "filer": len(fil_filer),
                "pdfa": len(pdfa_filer),
                "saknade": saknade,
                "pdfa_fel": pdfa_fel,
            })
        except Exception as e:
            print(f"varning: kunde inte logga earkiv: {e}", file=sys.stderr)

        return os.path.join(mal, objid)
    finally:
        shutil.rmtree(med_tmp, ignore_errors=True)


def _skriv_premis(mapp, premis_path, fil_filer, valda_shas, pdfa_filer, objid):
    """Skriv premis.xml med objekt och händelser."""
    ET.register_namespace("premis", NS_PREMIS)
    ET.register_namespace("xsi", NS_XSI)

    root = ET.Element(f"{{{NS_PREMIS}}}premis", {
        f"{{{NS_XSI}}}schemaLocation": f"{NS_PREMIS} ../../schemas/premis-v3-0.xsd",
        f"version": "3.0",
    })

    # Objekt: ERMS.xml
    erms_path = os.path.join(mapp, "representations", "rep_1", "data", "ERMS.xml")
    storlek, sha = _filinfo(erms_path)
    obj = ET.SubElement(root, f"{{{NS_PREMIS}}}object", {
        f"{{{NS_XSI}}}type": "premis:file"
    })
    oid = ET.SubElement(obj, f"{{{NS_PREMIS}}}objectIdentifier")
    ET.SubElement(oid, f"{{{NS_PREMIS}}}objectIdentifierType").text = "local"
    ET.SubElement(oid, f"{{{NS_PREMIS}}}objectIdentifierValue").text = (
        "representations/rep_1/data/ERMS.xml"
    )
    oc = ET.SubElement(obj, f"{{{NS_PREMIS}}}objectCharacteristics")
    ET.SubElement(oc, f"{{{NS_PREMIS}}}compositionLevel").text = "0"
    fix = ET.SubElement(oc, f"{{{NS_PREMIS}}}fixity")
    ET.SubElement(fix, f"{{{NS_PREMIS}}}messageDigestAlgorithm").text = "SHA-256"
    ET.SubElement(fix, f"{{{NS_PREMIS}}}messageDigest").text = sha
    ET.SubElement(oc, f"{{{NS_PREMIS}}}size").text = str(storlek)
    fmt = ET.SubElement(oc, f"{{{NS_PREMIS}}}format")
    fd = ET.SubElement(fmt, f"{{{NS_PREMIS}}}formatDesignation")
    ET.SubElement(fd, f"{{{NS_PREMIS}}}formatName").text = "text/xml"

    # Objekt: varje originalfil
    for sha, dst in sorted(fil_filer.items(), key=lambda x: x[1] if x[1] else ""):
        if dst is None:
            continue
        rel = os.path.relpath(dst, mapp).replace(os.sep, "/")
        storlek, sha2 = _filinfo(dst)
        obj = ET.SubElement(root, f"{{{NS_PREMIS}}}object", {
            f"{{{NS_XSI}}}type": "premis:file"
        })
        oid = ET.SubElement(obj, f"{{{NS_PREMIS}}}objectIdentifier")
        ET.SubElement(oid, f"{{{NS_PREMIS}}}objectIdentifierType").text = "local"
        ET.SubElement(oid, f"{{{NS_PREMIS}}}objectIdentifierValue").text = rel
        oc = ET.SubElement(obj, f"{{{NS_PREMIS}}}objectCharacteristics")
        ET.SubElement(oc, f"{{{NS_PREMIS}}}compositionLevel").text = "0"
        fix = ET.SubElement(oc, f"{{{NS_PREMIS}}}fixity")
        ET.SubElement(fix, f"{{{NS_PREMIS}}}messageDigestAlgorithm").text = "SHA-256"
        ET.SubElement(fix, f"{{{NS_PREMIS}}}messageDigest").text = sha2
        ET.SubElement(oc, f"{{{NS_PREMIS}}}size").text = str(storlek)
        fmt = ET.SubElement(oc, f"{{{NS_PREMIS}}}format")
        fd = ET.SubElement(fmt, f"{{{NS_PREMIS}}}formatDesignation")
        mime = _iana(valda_shas[sha]["mime"])
        ET.SubElement(fd, f"{{{NS_PREMIS}}}formatName").text = mime
        if valda_shas[sha]["ursprungsnamn"]:
            ET.SubElement(obj, f"{{{NS_PREMIS}}}originalName").text = (
                valda_shas[sha]["ursprungsnamn"]
            )

    # Objekt: varje PDF/A-rendition
    for sha in sorted(pdfa_filer.keys()):
        src_rel = f"representations/rep_1/data/filer/{sha}{_filtyp(valda_shas[sha]['ursprungsnamn'] or '')}"
        pdfa_rel = f"representations/rep_1/data/pdfa/{sha}.pdf"
        dst = os.path.join(mapp, pdfa_rel)
        storlek, sha2 = _filinfo(dst)
        obj = ET.SubElement(root, f"{{{NS_PREMIS}}}object", {
            f"{{{NS_XSI}}}type": "premis:file"
        })
        oid = ET.SubElement(obj, f"{{{NS_PREMIS}}}objectIdentifier")
        ET.SubElement(oid, f"{{{NS_PREMIS}}}objectIdentifierType").text = "local"
        ET.SubElement(oid, f"{{{NS_PREMIS}}}objectIdentifierValue").text = pdfa_rel
        oc = ET.SubElement(obj, f"{{{NS_PREMIS}}}objectCharacteristics")
        ET.SubElement(oc, f"{{{NS_PREMIS}}}compositionLevel").text = "0"
        fix = ET.SubElement(oc, f"{{{NS_PREMIS}}}fixity")
        ET.SubElement(fix, f"{{{NS_PREMIS}}}messageDigestAlgorithm").text = "SHA-256"
        ET.SubElement(fix, f"{{{NS_PREMIS}}}messageDigest").text = sha2
        ET.SubElement(oc, f"{{{NS_PREMIS}}}size").text = str(storlek)
        fmt = ET.SubElement(oc, f"{{{NS_PREMIS}}}format")
        fd = ET.SubElement(fmt, f"{{{NS_PREMIS}}}formatDesignation")
        ET.SubElement(fd, f"{{{NS_PREMIS}}}formatName").text = "PDF/A-2b"
        # relation
        rel = ET.SubElement(obj, f"{{{NS_PREMIS}}}relationship")
        ET.SubElement(rel, f"{{{NS_PREMIS}}}relationshipType").text = "derivation"
        ET.SubElement(rel, f"{{{NS_PREMIS}}}relationshipSubType").text = "has source"
        rid = ET.SubElement(rel, f"{{{NS_PREMIS}}}relatedObjectIdentifier")
        ET.SubElement(rid, f"{{{NS_PREMIS}}}relatedObjectIdentifierType").text = "local"
        ET.SubElement(rid, f"{{{NS_PREMIS}}}relatedObjectIdentifierValue").text = src_rel

    # Händelse: creation
    evt = ET.SubElement(root, f"{{{NS_PREMIS}}}event")
    eid = ET.SubElement(evt, f"{{{NS_PREMIS}}}eventIdentifier")
    ET.SubElement(eid, f"{{{NS_PREMIS}}}eventIdentifierType").text = "UUID"
    ET.SubElement(eid, f"{{{NS_PREMIS}}}eventIdentifierValue").text = str(uuid.uuid4())
    ET.SubElement(evt, f"{{{NS_PREMIS}}}eventType").text = "creation"
    ET.SubElement(evt, f"{{{NS_PREMIS}}}eventDateTime").text = datetime.now(
        timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%S")
    la = ET.SubElement(evt, f"{{{NS_PREMIS}}}linkingAgentIdentifier")
    ET.SubElement(la, f"{{{NS_PREMIS}}}linkingAgentIdentifierType").text = "local"
    ET.SubElement(la, f"{{{NS_PREMIS}}}linkingAgentIdentifierValue").text = "autodiarium"
    lo = ET.SubElement(evt, f"{{{NS_PREMIS}}}linkingObjectIdentifier")
    ET.SubElement(lo, f"{{{NS_PREMIS}}}linkingObjectIdentifierType").text = "local"
    ET.SubElement(lo, f"{{{NS_PREMIS}}}linkingObjectIdentifierValue").text = (
        "representations/rep_1/data/ERMS.xml"
    )

    # Händelse: migration per PDF/A
    for sha in sorted(pdfa_filer.keys()):
        evt = ET.SubElement(root, f"{{{NS_PREMIS}}}event")
        eid = ET.SubElement(evt, f"{{{NS_PREMIS}}}eventIdentifier")
        ET.SubElement(eid, f"{{{NS_PREMIS}}}eventIdentifierType").text = "UUID"
        ET.SubElement(eid, f"{{{NS_PREMIS}}}eventIdentifierValue").text = str(uuid.uuid4())
        ET.SubElement(evt, f"{{{NS_PREMIS}}}eventType").text = "migration"
        ET.SubElement(evt, f"{{{NS_PREMIS}}}eventDateTime").text = datetime.now(
            timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%S")
        det = ET.SubElement(evt, f"{{{NS_PREMIS}}}eventDetailInformation")
        ET.SubElement(det, f"{{{NS_PREMIS}}}eventDetail").text = (
            f"PDF/A-2b skapad med Ghostscript {_gs_version()}"
        )
        la = ET.SubElement(evt, f"{{{NS_PREMIS}}}linkingAgentIdentifier")
        ET.SubElement(la, f"{{{NS_PREMIS}}}linkingAgentIdentifierType").text = "local"
        ET.SubElement(la, f"{{{NS_PREMIS}}}linkingAgentIdentifierValue").text = "autodiarium"
        lo = ET.SubElement(evt, f"{{{NS_PREMIS}}}linkingObjectIdentifier")
        ET.SubElement(lo, f"{{{NS_PREMIS}}}linkingObjectIdentifierType").text = "local"
        ET.SubElement(lo, f"{{{NS_PREMIS}}}linkingObjectIdentifierValue").text = (
            f"representations/rep_1/data/pdfa/{sha}.pdf"
        )

    # Agent
    ag = ET.SubElement(root, f"{{{NS_PREMIS}}}agent")
    aid = ET.SubElement(ag, f"{{{NS_PREMIS}}}agentIdentifier")
    ET.SubElement(aid, f"{{{NS_PREMIS}}}agentIdentifierType").text = "local"
    ET.SubElement(aid, f"{{{NS_PREMIS}}}agentIdentifierValue").text = "autodiarium"
    ET.SubElement(ag, f"{{{NS_PREMIS}}}agentName").text = f"autodiarium {_version()}"
    ET.SubElement(ag, f"{{{NS_PREMIS}}}agentType").text = "software"

    ET.indent(root)  # läsbart för människor

    ET.ElementTree(root).write(premis_path, encoding="UTF-8", xml_declaration=True)


def _skriv_mets(mapp, mets_path, objid, huvudman_namn, huvudman_orgnr, fil_filer,
               valda_shas, pdfa_filer):
    """Skriv METS.xml som sista steget."""
    ET.register_namespace("xsi", NS_XSI)
    ET.register_namespace("csip", NS_CSIP)
    ET.register_namespace("sip", NS_SIP)
    ET.register_namespace("xlink", NS_XLINK)

    nu = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

    mets = ET.Element(f"{{{NS_METS}}}mets", {
        f"OBJID": objid,
        f"LABEL": f"{huvudman_namn}, diarium",
        f"TYPE": "Datasets",
        # Den versionsmärkta profilen för SIP 2.1.0. Den omärkta adressen (E-ARK-SIP.xml) är i dag bara en
        # omdirigering, och E-ARK:s validerare (commons-ip) kräver den här (SIP2).
        f"PROFILE": PROFIL,
        f"{{{NS_CSIP}}}CONTENTINFORMATIONTYPE": "citserms_v2_1",
        f"{{{NS_XSI}}}schemaLocation": (
            f"{NS_METS} schemas/mets.xsd "
            f"{NS_CSIP} schemas/DILCISExtensionMETS.xsd "
            f"{NS_SIP} schemas/DILCISExtensionSIPMETS.xsd "
            f"{NS_XLINK} schemas/xlink.xsd"
        ),
    })

    # metsHdr
    hdr = ET.SubElement(mets, f"{{{NS_METS}}}metsHdr", {
        f"CREATEDATE": nu,
        f"RECORDSTATUS": "NEW",
        f"{{{NS_CSIP}}}OAISPACKAGETYPE": "SIP",
    })
    ag1 = ET.SubElement(hdr, f"{{{NS_METS}}}agent", {
        f"ROLE": "CREATOR", f"TYPE": "OTHER", f"OTHERTYPE": "SOFTWARE"
    })
    ET.SubElement(ag1, f"{{{NS_METS}}}name").text = "autodiarium"
    ET.SubElement(ag1, f"{{{NS_METS}}}note", {
        f"{{{NS_CSIP}}}NOTETYPE": "SOFTWARE VERSION"
    }).text = _version()
    ag2 = ET.SubElement(hdr, f"{{{NS_METS}}}agent", {
        f"ROLE": "CREATOR", f"TYPE": "ORGANIZATION"
    })
    ET.SubElement(ag2, f"{{{NS_METS}}}name").text = huvudman_namn
    ET.SubElement(ag2, f"{{{NS_METS}}}note", {
        f"{{{NS_CSIP}}}NOTETYPE": "IDENTIFICATIONCODE"
    }).text = f"ORG:{huvudman_orgnr}"

    # amdSec med premis.mdRef
    amd = ET.SubElement(mets, f"{{{NS_METS}}}amdSec")
    premis_path = os.path.join(mapp, "metadata", "preservation", "premis.xml")
    premis_storlek, premis_sha = _filinfo(premis_path)
    digiprov_id = f"uuid-{uuid.uuid4()}"
    digiprov = ET.SubElement(amd, f"{{{NS_METS}}}digiprovMD", {
        f"ID": digiprov_id, f"STATUS": "CURRENT"
    })
    ET.SubElement(digiprov, f"{{{NS_METS}}}mdRef", {
        f"LOCTYPE": "URL",
        f"{{{NS_XLINK}}}type": "simple",
        f"{{{NS_XLINK}}}href": "metadata/preservation/premis.xml",
        f"MDTYPE": "PREMIS",
        f"MIMETYPE": "text/xml",
        f"SIZE": str(premis_storlek),
        f"CREATED": nu,
        f"CHECKSUM": premis_sha,
        f"CHECKSUMTYPE": "SHA-256",
    })

    # fileSec
    file_sec = ET.SubElement(mets, f"{{{NS_METS}}}fileSec", {
        f"ID": f"uuid-{uuid.uuid4()}"
    })

    # Documentation
    doc_grp = ET.SubElement(file_sec, f"{{{NS_METS}}}fileGrp", {
        f"ID": f"uuid-{uuid.uuid4()}", f"USE": "Documentation"
    })
    apinfo_path = os.path.join(mapp, "documentation", "additionalPackageInfo.xml")
    apinfo_storlek, apinfo_sha = _filinfo(apinfo_path)
    apinfo_id = f"uuid-{uuid.uuid4()}"
    doc_file = ET.SubElement(doc_grp, f"{{{NS_METS}}}file", {
        f"ID": apinfo_id,
        f"MIMETYPE": "text/xml",
        f"SIZE": str(apinfo_storlek),
        f"CREATED": nu,
        f"CHECKSUM": apinfo_sha,
        f"CHECKSUMTYPE": "SHA-256",
    })
    ET.SubElement(doc_file, f"{{{NS_METS}}}FLocat", {
        f"LOCTYPE": "URL",
        f"{{{NS_XLINK}}}type": "simple",
        f"{{{NS_XLINK}}}href": "documentation/additionalPackageInfo.xml",
    })

    # Schemas
    sch_grp = ET.SubElement(file_sec, f"{{{NS_METS}}}fileGrp", {
        f"ID": f"uuid-{uuid.uuid4()}", f"USE": "Schemas"
    })
    schemas_mapp = os.path.join(mapp, "schemas")
    for namn in sorted(os.listdir(schemas_mapp)):
        path = os.path.join(schemas_mapp, namn)
        storlek, sha = _filinfo(path)
        sid = f"uuid-{uuid.uuid4()}"
        f_el = ET.SubElement(sch_grp, f"{{{NS_METS}}}file", {
            f"ID": sid,
            f"MIMETYPE": "application/xml",
            f"SIZE": str(storlek),
            f"CREATED": nu,
            f"CHECKSUM": sha,
            f"CHECKSUMTYPE": "SHA-256",
        })
        ET.SubElement(f_el, f"{{{NS_METS}}}FLocat", {
            f"LOCTYPE": "URL",
            f"{{{NS_XLINK}}}type": "simple",
            f"{{{NS_XLINK}}}href": f"schemas/{namn}",
        })

    # Representations
    rep_grp = ET.SubElement(file_sec, f"{{{NS_METS}}}fileGrp", {
        f"ID": f"uuid-{uuid.uuid4()}",
        f"USE": "Representations",
        f"{{{NS_CSIP}}}CONTENTINFORMATIONTYPE": "citserms_v2_1",
    })

    # ERMS.xml
    erms_path = os.path.join(mapp, "representations", "rep_1", "data", "ERMS.xml")
    erms_storlek, erms_sha = _filinfo(erms_path)
    erms_id = f"uuid-{uuid.uuid4()}"
    erms_file = ET.SubElement(rep_grp, f"{{{NS_METS}}}file", {
        f"ID": erms_id,
        f"MIMETYPE": "text/xml",
        f"SIZE": str(erms_storlek),
        f"CREATED": nu,
        f"CHECKSUM": erms_sha,
        f"CHECKSUMTYPE": "SHA-256",
        f"ADMID": digiprov_id,
    })
    ET.SubElement(erms_file, f"{{{NS_METS}}}FLocat", {
        f"LOCTYPE": "URL",
        f"{{{NS_XLINK}}}type": "simple",
        f"{{{NS_XLINK}}}href": "representations/rep_1/data/ERMS.xml",
    })

    # Filerna under filer/
    filer_mapp = os.path.join(mapp, "representations", "rep_1", "data", "filer")
    for sha, dst in sorted(fil_filer.items(), key=lambda x: x[1] if x[1] else ""):
        if dst is None:
            continue
        rel = os.path.relpath(dst, mapp).replace(os.sep, "/")
        storlek, sha2 = _filinfo(dst)
        fid = f"uuid-{uuid.uuid4()}"
        mime = _iana(valda_shas[sha]["mime"])
        attrs = {
            f"ID": fid,
            f"MIMETYPE": mime,
            f"SIZE": str(storlek),
            f"CREATED": nu,
            f"CHECKSUM": sha2,
            f"CHECKSUMTYPE": "SHA-256",
        }
        if valda_shas[sha]["ursprungsnamn"]:
            attrs["OWNERID"] = valda_shas[sha]["ursprungsnamn"]
        f_el = ET.SubElement(rep_grp, f"{{{NS_METS}}}file", attrs)
        ET.SubElement(f_el, f"{{{NS_METS}}}FLocat", {
            f"LOCTYPE": "URL",
            f"{{{NS_XLINK}}}type": "simple",
            f"{{{NS_XLINK}}}href": rel,
        })

    # PDF/A-filer
    for sha in sorted(pdfa_filer.keys()):
        dst = os.path.join(mapp, "representations", "rep_1", "data", "pdfa", f"{sha}.pdf")
        if not os.path.exists(dst):
            continue
        rel = os.path.relpath(dst, mapp).replace(os.sep, "/")
        storlek, sha2 = _filinfo(dst)
        fid = f"uuid-{uuid.uuid4()}"
        f_el = ET.SubElement(rep_grp, f"{{{NS_METS}}}file", {
            f"ID": fid,
            f"MIMETYPE": "application/pdf",
            f"SIZE": str(storlek),
            f"CREATED": nu,
            f"CHECKSUM": sha2,
            f"CHECKSUMTYPE": "SHA-256",
        })
        ET.SubElement(f_el, f"{{{NS_METS}}}FLocat", {
            f"LOCTYPE": "URL",
            f"{{{NS_XLINK}}}type": "simple",
            f"{{{NS_XLINK}}}href": rel,
        })

    # structMap
    sm = ET.SubElement(mets, f"{{{NS_METS}}}structMap", {
        f"ID": f"uuid-{uuid.uuid4()}",
        f"TYPE": "PHYSICAL",
        f"LABEL": "CSIP",
    })
    top = ET.SubElement(sm, f"{{{NS_METS}}}div", {
        f"ID": f"uuid-{uuid.uuid4()}", f"LABEL": objid
    })
    ET.SubElement(top, f"{{{NS_METS}}}div", {
        f"ID": f"uuid-{uuid.uuid4()}", f"LABEL": "Metadata", f"ADMID": digiprov_id
    })
    doc_div = ET.SubElement(top, f"{{{NS_METS}}}div", {
        f"ID": f"uuid-{uuid.uuid4()}", f"LABEL": "Documentation"
    })
    ET.SubElement(doc_div, f"{{{NS_METS}}}fptr", {f"FILEID": doc_grp.get("ID")})
    sch_div = ET.SubElement(top, f"{{{NS_METS}}}div", {
        f"ID": f"uuid-{uuid.uuid4()}", f"LABEL": "Schemas"
    })
    ET.SubElement(sch_div, f"{{{NS_METS}}}fptr", {f"FILEID": sch_grp.get("ID")})
    rep_div = ET.SubElement(top, f"{{{NS_METS}}}div", {
        f"ID": f"uuid-{uuid.uuid4()}", f"LABEL": "Representations"
    })
    ET.SubElement(rep_div, f"{{{NS_METS}}}fptr", {f"FILEID": rep_grp.get("ID")})

    ET.indent(mets)  # läsbart för människor

    ET.ElementTree(mets).write(mets_path, encoding="UTF-8", xml_declaration=True)



def _hitta_verktyg():
    """Var E-ARK:s validerare (commons-ip) och veraPDF finns. None om de saknas."""
    jar = os.environ.get("DIARIUM_EARK_VALIDATOR") or (sorted(glob.glob("/opt/commons-ip/commons-ip2-cli-*.jar")) or [None])[-1]
    java = shutil.which("java")
    vera = os.environ.get("DIARIUM_VERAPDF") or shutil.which("verapdf") or (
        "/opt/verapdf/verapdf" if os.path.exists("/opt/verapdf/verapdf") else None)
    return (jar if jar and java and os.path.exists(jar) else None), java, vera


def _kant_fel_i_valideraren(krav, fel):
    """commons-ip 2.12.0 saknar message/rfc822 i sin lista över MIME-typer (controlledVocabularies/
    IANA_MEDIA_TYPES.txt), fast typen står i IANA:s register (message.csv, RFC 2045/2046). Kontrollerat 2026-09-27.
    Bara det felet räknas bort, och bara om det gäller message/rfc822 och inget annat."""
    return krav == "CSIP68" and bool(fel) and all("message/rfc822" in f for f in fel)


def officiell_validering(mapp):
    """Kontrollera paketet med de officiella verktygen: E-ARK:s validerare (commons-ip, CSIP/SIP 2.1.0)
    och veraPDF (PDF/A-filerna). Saknas ett verktyg står det None för det verktyget.

    Returnerar {"eark": {"ok", "fel", "varningar", "sammanfattning"} | None,
                "pdfa": {"ok", "filer": {namn: bool}} | None}."""
    jar, java, vera = _hitta_verktyg()
    svar = {"eark": None, "pdfa": None}
    if jar:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([java, "-jar", jar, "validate", "-i", os.path.abspath(mapp), "-o", tmp,
                            "--specification-version", "2.1.0"], cwd=tmp, capture_output=True, timeout=600)
            rapporter = glob.glob(os.path.join(tmp, "*.json"))
            if rapporter:
                rapport = json.load(open(rapporter[0], encoding="utf-8"))
                fel, varningar = [], []
                for v in rapport.get("validation", []):
                    t = v.get("testing", {})
                    if t.get("outcome") != "FAILED":
                        continue
                    text = f'{v.get("id")}: ' + "; ".join(t.get("issues") or t.get("warnings") or [])
                    if _kant_fel_i_valideraren(v.get("id"), t.get("issues") or []):
                        varningar.append(text + " (känt fel i valideraren: typen finns i IANA:s register, RFC 2046)")
                        continue
                    (fel if v.get("level") == "MUST" and t.get("issues") else varningar).append(text)
                svar["eark"] = {"ok": not fel, "fel": fel, "varningar": varningar,
                                "sammanfattning": rapport.get("summary", {})}
            else:
                svar["eark"] = {"ok": False, "fel": ["E-ARK-valideraren gav ingen rapport"], "varningar": [],
                                "sammanfattning": {}}
    pdfa = sorted(glob.glob(os.path.join(mapp, "representations", "rep_1", "data", "pdfa", "*.pdf")))
    if vera and pdfa:
        r = subprocess.run([vera, "--format", "json", *pdfa], capture_output=True, timeout=600, text=True)
        filer = {}
        try:
            jobb = json.loads(r.stdout)["report"]["jobs"]
            for namn, j in zip(pdfa, jobb):
                res = j.get("validationResult") or [{}]
                res = res[0] if isinstance(res, list) else res
                filer[os.path.basename(namn)] = bool(res.get("compliant"))
        except (ValueError, KeyError, TypeError):
            filer = {os.path.basename(n): False for n in pdfa}
        svar["pdfa"] = {"ok": all(filer.values()) and bool(filer), "filer": filer}
    return svar

def main(argv=None):
    """CLI för diarium-earkiv."""
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(
        prog="diarium-earkiv",
        description="Skapa E-ARK-paket med ärendehantering.",
    )
    p.add_argument("mal", nargs="?", help="mapp där paketet ska sparas")
    p.add_argument(
        "--db",
        default=os.environ.get("DIARIUM_DB", "data/diarium.db"),
        help="sökväg till databasen",
    )
    p.add_argument(
        "--filer",
        default=os.environ.get("DIARIUM_STORE", "data/objects"),
        help="sökväg till filförrådet",
    )
    p.add_argument("--ar", type=int, help="endast handlingar från detta år")
    p.add_argument("--fran", help="endast handlingar från och med detta datum (ÅÅÅÅ-MM-DD), med --till")
    p.add_argument("--till", help="endast handlingar till och med detta datum (ÅÅÅÅ-MM-DD)")
    p.add_argument("--utan-pdfa", action="store_true", dest="utan_pdfa",
                   help="skapa inte PDF/A-renditioner")
    p.add_argument("--kontrollera", metavar="MAPP",
                   help="kontrollera ett paket istället för att skapa ett")
    p.add_argument("--officiell", action="store_true",
                   help="kontrollera också med E-ARK:s validerare (commons-ip) och veraPDF, om de finns")
    a = p.parse_args(argv)

    if a.kontrollera:
        res = kontrollera_sip(a.kontrollera)
        if a.officiell:
            res["officiell"] = officiell_validering(a.kontrollera)
            for del_ in res["officiell"].values():
                if del_ is not None and not del_["ok"]:
                    res["ok"] = False
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    if not a.mal:
        p.print_help()
        return 2

    try:
        mapp = skapa_sip(a.db, a.filer, a.mal, ar=a.ar, pdfa=not a.utan_pdfa, fran=a.fran, till=a.till)
    except OSError as e:
        print(str(e), file=sys.stderr)
        return 1

    print(mapp)
    return 0
