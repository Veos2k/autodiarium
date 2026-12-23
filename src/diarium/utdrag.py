"""Utdrag ur diariet för en period, med eller utan maskning (användaren 2026-11-02: "export and import that is
system-wide ... in a commonly used format that kommunen kan import ... choose a time period and export with or
without maskings").

Två format, båda öppna och vanliga att läsa in i andra system:
- paket: en zip-fil med diarieförteckningen i Excel (diarieforteckning.xlsx), samma uppgifter som CSV (UTF-8,
  semikolon) och som JSON (diarium.json, ärendena med sina handlingar och filer), handlingarnas filer under filer/,
  README.txt och MANIFEST.sha256 (kontrollsummor, går att kontrollera med sha256sum -c).
- xlsx: bara diarieförteckningen i Excel.
Ett e-arkiv tar hellre emot ett arkivpaket enligt Riksarkivets FGS (earkiv.py, också för en period).

Med maskning blir utdraget som det offentliga diariet (v_diarium):
- handlingar som inte är allmänna (EJ_ALLMAN) följer inte med;
- uppgifter som är dolda (sekretess_falt) står som [sekretess];
- elevärenden: rubriken blir ärendets sort, och avsändare och mottagare döljs alltid (OSL 23 kap. 2 §);
- klagomål: rubriken blir "Klagomål" (den är fritext och kan ha ett namn); begäran enligt GDPR och ärenden med en
  person med skyddade personuppgifter: avsändare och mottagare döljs (T18, användaren 2026-11-14);
- filerna heter diarienumret och ett löpnummer, inte som de laddades upp (namnet kan ha en elevs namn);
- en fil i en handling med sekretess följer med maskad när det finns godkända maskningar; annars följer en
  PDF med som säger att handlingen omfattas av sekretess och inte följer med (det går inte att veta vad som ska
  döljas utan en prövning).
Utan maskning följer allt med som det står i diariet. Bara systemadministratören gör utdrag, och varje utdrag loggas
(utan innehåll).
"""
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone

FORMAT = {"paket": "Zip-fil: Excel, CSV, JSON och filerna", "xlsx": "Bara diarieförteckningen i Excel"}
VERSION = 1
SEKRETESS = "[sekretess]"
ELEV_LAGRUM = "OSL 23 kap. 2 §"
UTAN_KOPIOR = ("PDF", "OCR", "MASKERAD")  # kopior som systemet har gjort, inte handlingens egna filer

ARENDE_KOL = [("arende_nr", "Ärendenummer"), ("rubrik", "Rubrik"), ("typ", "Sort"), ("process_kod", "Process"),
              ("status", "Status"), ("oppnad_at", "Öppnat"), ("avslutad_at", "Avslutat"),
              ("sekretess_lagrum", "Sekretess (lagrum)"), ("bevaras_till", "Bevaras till"), ("antal_handlingar", "Handlingar")]
HANDLING_KOL = [("diarienummer", "Diarienummer"), ("arende_nr", "Ärendenummer"), ("datum", "Datum"),
                ("riktning", "Riktning"), ("allman_status", "Allmän handling"), ("kanal", "Kanal"),
                ("avsandare", "Avsändare"), ("mottagare", "Mottagare"), ("beskrivning", "Beskrivning"),
                ("process_kod", "Process"), ("sekretess_lagrum", "Sekretess (lagrum)"), ("dolda", "Dolda uppgifter"),
                ("granskad_at", "Granskad"), ("bevaras_till", "Bevaras till"), ("gallrad_at", "Gallrad"),
                ("antal_filer", "Filer")]
FIL_KOL = [("diarienummer", "Diarienummer"), ("fil", "Fil i paketet"), ("ursprungsnamn", "Ursprungligt namn"),
           ("roll", "Sort"), ("mime", "Filtyp"), ("storlek", "Storlek (byte)"), ("sha256", "SHA-256"), ("lage", "Läge")]
LAGE = {"ORIGINAL": "Som i diariet", "MASKAD": "Maskad", "UNDANTAGEN": "Följer inte med (sekretess)",
        "SAKNAS": "Finns inte (gallrad eller saknas)", "LISTAD": "Bara listad (utdrag i Excel)"}


def _datum(s):
    return (s or "")[:10]


def _lagrum(v):
    """Lagrummen som text (de sparas som en JSON-lista)."""
    try:
        lista = json.loads(v) if v else []
    except ValueError:
        return v
    return ", ".join(str(x) for x in lista) if isinstance(lista, list) else str(lista)


def _fil_sokvag(store, sha):
    if hasattr(store, "path"):
        return store.path(sha)
    return os.path.join(store, sha[:2], sha)


def _las(store, sha):
    if hasattr(store, "read"):
        return store.read(sha)
    with open(os.path.join(store, sha[:2], sha), "rb") as f:
        return f.read()


def _stromma_fil(z, arkivnamn, store, sha):
    """Strömma en fil från filförrådet direkt in i zip-filen i block (analysen 2026-11-02, 2.3). Returnerar SHA-256."""
    sokvag = _fil_sokvag(store, sha)
    h = hashlib.sha256()
    with open(sokvag, "rb") as kalla, z.open(arkivnamn, "w") as mal:
        for block in iter(lambda: kalla.read(1 << 20), b""):
            h.update(block)
            mal.write(block)
    return h.hexdigest()


def _sakert(namn):
    namn = os.path.basename(str(namn or "").replace("\\", "/")).strip().lstrip(".")
    return re.sub(r"[^\w .()-]", "_", namn)[:100] or "fil"


def _undantag_pdf(dnr, lagrum):
    from .service import pdf_fran_markdown
    skal = (f"Handlingen omfattas av sekretess ({lagrum})." if lagrum else
            "Handlingen är inte granskad, eller så har den uppgifter som är dolda i diariet.")
    return pdf_fran_markdown(
        f"# Handling {dnr}\n\n{skal} Den följer inte med i det här maskade "
        "utdraget, eftersom ingen maskning av den är prövad och godkänd.\n\nVill någon ta del av handlingen prövas "
        "det för sig, enligt 6 kap. tryckfrihetsförordningen och offentlighets- och sekretesslagen.")


def urval(conn, fran, till, maskning):
    """Ärendena och handlingarna för perioden (handlingens datum: inkom eller upprättad). Med maskning som det offentliga
    diariet. Returnerar (arenden, handlingar), listor av dict med de kolumner som exporten visar."""
    from .service import ARENDE_TYPER as _AT, BEGARAN_TYPER, ELEVARENDE_TYPER, diarienummer, skydd_sql, utdrag_dolda
    from .bladdra import publik_rubrik
    ARENDE_TYPER = {**_AT, **BEGARAN_TYPER}
    conn.row_factory = sqlite3.Row
    rader = [dict(r) for r in conn.execute(
        f"SELECT h.*, a.arende_nr, a.typ AS arende_typ, a.sekretess_lagrum AS arende_lagrum, {skydd_sql()} AS skydd "
        "FROM handling h "
        "LEFT JOIN arende a ON a.id = h.arende_id "
        "WHERE substr(COALESCE(h.inkom_at, h.upprattad_at), 1, 10) BETWEEN ? AND ? ORDER BY h.lopnr, h.id",
        (fran, till))]
    handlingar = []
    for h in rader:
        elev = h["arende_typ"] in ELEVARENDE_TYPER
        dolda = set(json.loads(h["sekretess_falt"] or "[]"))
        lagrum = _lagrum(h["sekretess_lagrum"])
        if maskning:
            if h["allman_status"] == "EJ_ALLMAN" or h.get("makulerad_at"):
                continue
            if elev:
                dolda |= {"avsandare", "mottagare"}
                lagrum = lagrum or _lagrum(h["arende_lagrum"]) or ELEV_LAGRUM
            dolda = utdrag_dolda({"dolda": dolda, "arende_typ": h["arende_typ"]})  # GDPR: S2
            if h["skydd"]:
                dolda |= {"avsandare", "mottagare"}
                lagrum = lagrum or "OSL 21 kap. 3 §"
        r = {"id": h["id"], "arende_id": h["arende_id"], "diarienummer": diarienummer(h["lopnr"], h["arende_nr"]),
             "arende_nr": h["arende_nr"] or "", "datum": _datum(h["inkom_at"] or h["upprattad_at"]),
             "riktning": h["riktning"], "allman_status": h["allman_status"], "kanal": h["kanal"],
             "avsandare": h["avsandare"], "mottagare": h["mottagare"], "beskrivning": h["beskrivning"],
             "process_kod": h["process_kod"], "sekretess_lagrum": lagrum, "dolda": ", ".join(sorted(dolda)),
             "granskad_at": _datum(h["granskad_at"]), "bevaras_till": h["bevaras_till"], "gallrad_at": _datum(h["gallrad_at"])}
        if maskning:
            for f in dolda:
                if f in r and r[f]:
                    r[f] = SEKRETESS
        handlingar.append(r)
    ids = {h["arende_id"] for h in handlingar if h["arende_id"]}
    arenden = []
    for a in conn.execute("SELECT * FROM arende WHERE id IN (SELECT value FROM json_each(?)) "
                          "OR substr(oppnad_at, 1, 10) BETWEEN ? AND ? ORDER BY arende_nr",
                          (json.dumps(sorted(ids)), fran, till)):
        a = dict(a)
        elev = a["typ"] in ELEVARENDE_TYPER
        r = {k: a.get(k) for k, _ in ARENDE_KOL if k in a}
        r.update(id=a["id"], oppnad_at=_datum(a["oppnad_at"]), avslutad_at=_datum(a["avslutad_at"]),
                 typ=ARENDE_TYPER.get(a["typ"], a["typ"]), sekretess_lagrum=_lagrum(a["sekretess_lagrum"]),
                 antal_handlingar=sum(1 for h in handlingar if h["arende_id"] == a["id"]))
        if maskning and elev:
            r["rubrik"] = f"{ARENDE_TYPER.get(a['typ'], a['typ'])} (elevärende)"
            r["sekretess_lagrum"] = r["sekretess_lagrum"] or ELEV_LAGRUM
        elif maskning:
            r["rubrik"] = publik_rubrik(a["typ"], r.get("rubrik"))  # klagomål
        arenden.append(r)
    return arenden, handlingar


def _filer(conn, store, handlingar, maskning, med_innehall, skriv_fil=None):
    """Filerna i handlingarna: [(rad, innehåll eller None)]. Med maskning: maskad eller undantagen vid sekretess.
    Med skriv_fil=(z, prefix, manifest) skrivs varje fil direkt till zip-filen i stället för att samlas i minnet."""
    from .redact import apply_redactions
    ut, upptagna = [], set()
    for h in handlingar:
        filer = conn.execute(f"SELECT * FROM fil WHERE handling_id = ? AND roll NOT IN ({','.join('?' * len(UTAN_KOPIOR))}) "
                             "ORDER BY id", (h["id"], *UTAN_KOPIOR)).fetchall()
        h["antal_filer"] = len(filer)
        for nr_, f in enumerate(filer, 1):
            mapp = _sakert(h["arende_nr"] or "utan-arende")
            namn = f"{h['diarienummer']}-{_sakert(f['ursprungsnamn'] or f'fil-{f['id']}')}"
            ursprung = f["ursprungsnamn"]
            if maskning:
                # Filens namn kan ha en elevs namn ("Anmalan_<namn>_7B.pdf"): diarienumret och filtypen räcker (T18).
                slut = os.path.splitext(str(f["ursprungsnamn"] or ""))[1].lower()
                namn = f"{h['diarienummer'] or 'handling'}-{nr_}{slut if re.fullmatch(r'[.][a-z0-9]{1,8}', slut) else ''}"
                ursprung = None
            rad = {"diarienummer": h["diarienummer"], "ursprungsnamn": ursprung, "roll": f["roll"],
                   "mime": f["mime"], "storlek": f["storlek"], "sha256": f["sha256"], "lage": "ORIGINAL"}
            data = None
            stromma_sha = None
            skyddad_fil = bool(h["sekretess_lagrum"] or h["dolda"] or not h["granskad_at"])
            if maskning and skyddad_fil:
                # Godkända maskningar i filen eller i dess PDF-kopia.
                kopior = conn.execute("SELECT * FROM fil WHERE harledd_fran = ? AND roll = 'PDF' ORDER BY id DESC",
                                      (f["id"],)).fetchall()
                for kalla in [f] + kopior:
                    rutor = [{"sida": m["sida"] or 0, "x0": m["x0"] or 0, "y0": m["y0"] or 0, "x1": m["x1"] or 600,
                              "y1": m["y1"] or 800, "lagrum": m["lagrum"]}
                             for m in conn.execute("SELECT * FROM maskning WHERE fil_id = ? AND status = 'GODKAND' AND publik = 0", (kalla["id"],))]
                    if rutor and (kalla["mime"] == "application/pdf" or kalla["roll"] == "PDF"):
                        try:
                            data = apply_redactions(_las(store, kalla["sha256"]), rutor)
                        except (FileNotFoundError, ValueError):  # filen saknas, eller text kvar under rutan
                            data = None  # säkert: handlingen följer inte med
                        if data is not None:
                            # Filens namn kan säga något om innehållet: diarienumret räcker.
                            rad.update(lage="MASKAD", mime="application/pdf", storlek=len(data),
                                       sha256=hashlib.sha256(data).hexdigest(), ursprungsnamn=None)
                            namn = f"{h['diarienummer']}-maskad.pdf"
                        break
                if data is None:
                    data = _undantag_pdf(h["diarienummer"], h["sekretess_lagrum"])
                    rad.update(lage="UNDANTAGEN", mime="application/pdf", storlek=len(data),
                               sha256=hashlib.sha256(data).hexdigest(), ursprungsnamn=None)
                    namn = f"{h['diarienummer']}-sekretess.pdf"
            elif med_innehall:
                if skriv_fil is not None:
                    if os.path.exists(_fil_sokvag(store, f["sha256"])):
                        stromma_sha = f["sha256"]
                    else:
                        rad["lage"] = "SAKNAS"
                else:
                    try:
                        data = _las(store, f["sha256"])
                    except FileNotFoundError:
                        rad["lage"] = "SAKNAS"
            if not med_innehall:
                rad["lage"] = "LISTAD" if rad["lage"] == "ORIGINAL" else rad["lage"]
                data = None
                stromma_sha = None
            sokvag = f"filer/{mapp}/{namn}"
            bas, i = sokvag, 2
            while sokvag in upptagna:
                sokvag, i = re.sub(r"(\.\w+)?$", rf"-{i}\1", bas, count=1), i + 1
            upptagna.add(sokvag)
            har_fil = data is not None or stromma_sha is not None
            if skriv_fil is not None and har_fil:
                z, prefix, manifest = skriv_fil
                if stromma_sha is not None:
                    try:
                        sha = _stromma_fil(z, f"{prefix}/{sokvag}", store, stromma_sha)
                    except FileNotFoundError:
                        rad["lage"] = "SAKNAS"
                        har_fil = False
                    else:
                        manifest.append(f"{sha}  {sokvag}\n")
                else:
                    z.writestr(f"{prefix}/{sokvag}", data)
                    manifest.append(f"{hashlib.sha256(data).hexdigest()}  {sokvag}\n")
                data = None  # släpp direkt efter skrivning till zip-filen
            rad["fil"] = sokvag if har_fil else ""
            ut.append((rad, data))
    return ut


def _tabell(kol, rader):
    return [[LAGE.get(r.get(k), r.get(k)) if k == "lage" else r.get(k) for k, _ in kol] for r in rader]


def _om(info):
    return [("Utdrag ur", info["huvudman"]), ("Period", f"{info['fran']} – {info['till']} (handlingens datum)"),
            ("Maskning", "Med maskning: som det offentliga diariet, sekretess dold" if info["maskning"]
             else "Utan maskning: allt som i diariet, också sekretess"),
            ("Ärenden", info["antal"]["arenden"]), ("Handlingar", info["antal"]["handlingar"]),
            ("Filer", info["antal"]["filer"]), ("Skapat", info["skapad"]), ("Format", f"autodiarium-utdrag v{VERSION}")]


def xlsx(info, arenden, handlingar, filer):
    """Diarieförteckningen i Excel: Om utdraget, Ärenden, Handlingar och Filer (också diariemappens Diarieförteckning.xlsx)."""
    import xlsxwriter
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    fet = wb.add_format({"bold": True})
    huvud = wb.add_format({"bold": True, "bg_color": "#e5e7eb", "border": 1})
    ws = wb.add_worksheet("Om utdraget")
    ws.set_column(0, 0, 18)
    ws.set_column(1, 1, 70)
    for i, (k, v) in enumerate(_om(info)):
        ws.write(i, 0, k, fet)
        ws.write(i, 1, v)
    for namn, kol, rader in (("Ärenden", ARENDE_KOL, arenden), ("Handlingar", HANDLING_KOL, handlingar),
                             ("Filer", FIL_KOL, filer)):
        ws = wb.add_worksheet(namn)
        for j, (_, rubrik) in enumerate(kol):
            ws.write(0, j, rubrik, huvud)
        for i, r in enumerate(_tabell(kol, rader), 1):
            for j, c in enumerate(r):
                ws.write(i, j, "" if c is None else c)
        ws.set_column(0, len(kol) - 1, 18)
        ws.freeze_panes(1, 0)
        if rader:
            ws.autofilter(0, 0, len(rader), len(kol) - 1)
    wb.close()
    return buf.getvalue()


def csv_tabell(kol, rader):
    """En tabell som CSV: UTF-8 med BOM, semikolon (också diariemappens Kontroll/*.csv)."""
    from .soklista import csv_cell
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([r for _, r in kol])
    for r in _tabell(kol, rader):
        w.writerow([csv_cell(c) for c in r])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _readme(info):
    rader = ["UTDRAG UR DIARIET", "", *[f"{k}: {v}" for k, v in _om(info)], "",
             "Innehåll:",
             "  diarieforteckning.xlsx  Ärenden, handlingar och filer i Excel (ett blad var).",
             "  arenden.csv, handlingar.csv, filer.csv  Samma uppgifter som CSV: UTF-8, semikolon mellan fälten.",
             "  diarium.json  Ärendena med sina handlingar och filer, för att läsa in i ett annat system.",
             "  filer/  Handlingarnas filer, en mapp per ärende. Filens namn börjar med diarienumret.",
             "  MANIFEST.sha256  Kontrollsummor. Kontrollera med: sha256sum -c MANIFEST.sha256", ""]
    if info["maskning"]:
        rader += ["Maskning: uppgifter som är dolda i diariet står som [sekretess]. En fil i en handling med sekretess",
                  "är maskad när en maskning är prövad och godkänd. Annars står en PDF i dess ställe som säger att",
                  "handlingen inte följer med. Handlingar som inte är allmänna följer inte med.",
                  "Filerna heter diarienumret och ett löpnummer. En fil utan sekretess följer med som den står i",
                  "diariet: namn i texten är inte svärtade, som de är i det öppna diariet på webben.", ""]
    else:
        rader += ["OBS: utdraget är utan maskning och kan innehålla sekretessuppgifter och personuppgifter.",
                  "Förvara det skyddat och ta bort det när det inte behövs.", ""]
    return "\n".join(rader).encode("utf-8")


def skapa(db_path, store, mal, fran, till, maskning=True, format_="paket", aktor_id=None, anledning=None):
    """Gör utdraget i mappen mal. Returnerar sökvägen till filen (.zip eller .xlsx)."""
    if format_ not in FORMAT:
        raise ValueError("Välj ett format.")
    if fran > till:
        fran, till = till, fran
    tid = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%S")
    namn = f"utdrag-{tid}-{fran}-{till}-{'maskat' if maskning else 'omaskat'}"
    os.makedirs(mal, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = os.path.join(tmp, "s.db")  # samma bild av diariet hela vägen
        kalla = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn = sqlite3.connect(snapshot)
        kalla.backup(conn)
        kalla.close()
        conn.row_factory = sqlite3.Row
        try:
            arenden, handlingar = urval(conn, fran, till, maskning)
            rad = conn.execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_namn'").fetchone()
            huvudman = rad[0] if rad and rad[0] else "Skolans diarium"
            if format_ == "xlsx":
                filer = _filer(conn, store, handlingar, maskning, med_innehall=False)
                fil_rader = [r for r, _ in filer]
                info = {"format": "autodiarium-utdrag", "version": VERSION, "skapad": tid, "huvudman": huvudman,
                        "fran": fran, "till": till, "maskning": bool(maskning),
                        "antal": {"arenden": len(arenden), "handlingar": len(handlingar), "filer": len(filer)}}
                sokvag = os.path.join(mal, namn + ".xlsx")
                with open(sokvag, "wb") as f:
                    f.write(xlsx(info, arenden, handlingar, fil_rader))
            else:
                sokvag = os.path.join(mal, namn + ".zip")
                fil_manifest = []
                try:
                    with zipfile.ZipFile(sokvag + ".tmp", "w", zipfile.ZIP_DEFLATED) as z:
                        filer = _filer(conn, store, handlingar, maskning, med_innehall=True,
                                       skriv_fil=(z, namn, fil_manifest))
                        fil_rader = [r for r, _ in filer]
                        info = {"format": "autodiarium-utdrag", "version": VERSION, "skapad": tid, "huvudman": huvudman,
                                "fran": fran, "till": till, "maskning": bool(maskning),
                                "antal": {"arenden": len(arenden), "handlingar": len(handlingar), "filer": len(filer)}}
                        per_handling = {}
                        for r in fil_rader:
                            per_handling.setdefault(r["diarienummer"], []).append(
                                {k: r[k] for k in ("fil", "ursprungsnamn", "roll", "mime", "storlek", "sha256", "lage")})
                        utan_id = lambda r: {k: v for k, v in r.items() if k not in ("id", "arende_id")}  # noqa: E731
                        js = {**info, "arenden": [
                            {**utan_id(a), "handlingar": [{**utan_id(h), "filer": per_handling.get(h["diarienummer"], [])}
                                                          for h in handlingar if h["arende_id"] == a["id"]]} for a in arenden],
                            "handlingar_utan_arende": [{**utan_id(h), "filer": per_handling.get(h["diarienummer"], [])}
                                                       for h in handlingar if not h["arende_id"]]}
                        meta = [
                            ("README.txt", _readme(info)),
                            ("diarieforteckning.xlsx", xlsx(info, arenden, handlingar, fil_rader)),
                            ("arenden.csv", csv_tabell(ARENDE_KOL, arenden)),
                            ("handlingar.csv", csv_tabell(HANDLING_KOL, handlingar)),
                            ("filer.csv", csv_tabell(FIL_KOL, fil_rader)),
                            ("diarium.json", json.dumps(js, ensure_ascii=False, indent=1, default=str).encode("utf-8")),
                        ]
                        meta_manifest = []
                        for n, d in meta:
                            z.writestr(f"{namn}/{n}", d)
                            meta_manifest.append(f"{hashlib.sha256(d).hexdigest()}  {n}\n")
                        z.writestr(f"{namn}/MANIFEST.sha256", "".join(meta_manifest + fil_manifest).encode("utf-8"))
                except Exception:
                    if os.path.exists(sokvag + ".tmp"):
                        os.unlink(sokvag + ".tmp")
                    raise
                os.replace(sokvag + ".tmp", sokvag)
        finally:
            conn.close()
    from .sakerhetskopia import _logga_atgard
    logg_data = {"namn": os.path.basename(sokvag), "fran": fran, "till": till,
                 "maskning": bool(maskning), "format": format_, "antal": info["antal"], "av": aktor_id}
    if anledning:
        logg_data["anledning"] = str(anledning).strip()[:500]
    _logga_atgard(db_path, "EXPORT", "utdrag", logg_data)
    return sokvag
