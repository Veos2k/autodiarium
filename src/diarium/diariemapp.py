"""Diariemappen på filservern (spec: 03-spec-autodiarium.md, how-to: docs/how-to/diarium-folder.md).

Autodiarium håller en kopia av hela diariet i en mapp på en filserver, som bara går att läsa. Koden (inte AI-stödet)
bygger det önskade trädet ur databasen (onskat_trad), jämför det med manifestet över filerna som den själv har skrivit
(tabellen diariemapp_fil) och gör skillnaden: nya filer, flyttade, ändrade och borttagna. Den ändrar eller tar bara bort
sina egna filer, och bara när filen är som den skrev den (etag). Allt annat lämnas och blir en varning.

Läget (inställningen diariemapp): av, pa (skriver var femte minut och kontrollerar varje natt) eller manuell (skriver
ingenting; personalen diarieför för hand i mappen, och las_in läser sedan in det via samma väg som Skapa → Filer).
Behörigheterna på filservern ändrar Autodiarium aldrig: en vakt på filservern läser GET /diariemapp/vakt.

Filserverns detaljer finns i diariemapp_mal.py. Körningen sker i schemats tråd (backup._schema_loop), aldrig i
tabellen jobb: Idag och /halsa läser "senaste jobbet misslyckades" som ett fel i säkerhetskopian.
"""
import csv
import fcntl
import hashlib
import io
import json
import mimetypes
import os
import random
import re
import sys
import threading
import time
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

from . import diariemapp_mal
from .diariemapp_mal import Konflikt, Otillganglig

SE = ZoneInfo("Europe/Stockholm")

# Inställningarna: nyckel i installning -> (miljövariabel, standard). Sparad inställning först, sedan miljövariabeln,
# sedan standard (som Brave-nyckeln i huvudman_hamta; e-posten gör tvärtom). Beslut: 03-spec §18 svar 4.
INSTALLNINGAR = {
    "diariemapp": (None, "av"),
    "filserver_typ": ("DIARIUM_FILSERVER_TYP", "nextcloud"),
    "filserver_url": ("DIARIUM_FILSERVER_URL", ""),
    "filserver_anvandare": ("DIARIUM_FILSERVER_ANVANDARE", ""),
    "filserver_losenord": ("DIARIUM_FILSERVER_LOSENORD", ""),
    "filserver_mapp": ("DIARIUM_FILSERVER_MAPP", "Diarium"),
    "diariemapp_intervall": (None, "5"),
    "diariemapp_kontroll_tid": (None, "02:30"),
    "diariemapp_oppna_timmar": (None, "4"),
    "diariemapp_oppna_arbetsdagar": ("DIARIUM_DIARIEMAPP_OPPNA_ARBETSDAGAR", "0"),
}
# Sköts av koden, aldrig i PUT /api/installningar.
TILLSTAND = ("diariemapp_senast", "diariemapp_kontroll", "diariemapp_fel", "diariemapp_varningar", "diariemapp_antal",
             "diariemapp_kor", "diariemapp_vakt_senast", "diariemapp_lage_sedan", "diariemapp_innehall",
             "diariemapp_hand", "diariemapp_rensa", "diariemapp_kontroll_text", "diariemapp_las_mig",
             "diariemapp_ta_bort")
LAGEN = {"av": "Av", "pa": "På", "manuell": "Manuellt"}
TYPER = {"nextcloud": "Nextcloud"}

MAX_OPERATIONER = 300
MAX_SEKUNDER = 240
STICKPROV = 50
GRAV_DAGAR = 400
MAX_VARNINGAR = 50

MALL = "Diarieföring för hand/Manuell diarieförteckning.xlsx"
_ARKIVERAD_MALL = re.compile(r"^Kontroll/Manuell diarieförteckning .*\.xlsx$")
M_HANDLING = re.compile(r"^M-\d{4}-\d{4}$")
M_ARENDE = re.compile(r"^M-\d{4}-\d{3}$")


def _varde_db(conn, nyckel):
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
    return r[0] if r else None


def varde(conn, nyckel):
    """Sparad inställning, annars miljövariabeln, annars standard."""
    env, standard = INSTALLNINGAR[nyckel]
    sparat = _varde_db(conn, nyckel)
    if sparat:
        return sparat
    if env and os.environ.get(env, "").strip():
        return os.environ[env].strip()
    return standard


def kalla(conn, nyckel):
    """Var värdet kommer ifrån: 'sparat', 'server' (miljövariabeln) eller '' (standard)."""
    env = INSTALLNINGAR[nyckel][0]
    if _varde_db(conn, nyckel):
        return "sparat"
    return "server" if env and os.environ.get(env) else ""


def _tal(conn, nyckel, lo, hi):
    try:
        return min(hi, max(lo, int(varde(conn, nyckel))))
    except (TypeError, ValueError):
        return int(INSTALLNINGAR[nyckel][1])


def intervall(conn):
    return _tal(conn, "diariemapp_intervall", 2, 60)


def oppna_timmar(conn):
    return _tal(conn, "diariemapp_oppna_timmar", 1, 72)


def oppna_arbetsdagar(conn):
    return _tal(conn, "diariemapp_oppna_arbetsdagar", 0, 20)


def registrator_borta(conn, nu=None):
    """När en registrator senast var inne, om det är så länge sedan att mappen ska öppnas. Annars None. Bara det som personen
    själv har gjort räknas (egna loggrader), inte en flik som står öppen (docs/plan/2026-12-23_diariemapp_registrator_borta.md)."""
    from .service import arbetsdagar_mellan
    dagar = oppna_arbetsdagar(conn)
    if not dagar:
        return None
    r = conn.execute("SELECT ts FROM audit_logg WHERE aktor_typ = 'ANVANDARE' AND aktor_id IN ("
                     "SELECT CAST(id AS TEXT) FROM anvandare WHERE roll = 'ADMIN' "
                     "UNION SELECT CAST(anvandare_id AS TEXT) FROM anvandare_roll WHERE roll = 'ADMIN') "
                     "ORDER BY ts DESC LIMIT 1").fetchone()
    senast = _tid(r[0]) if r else None
    i_gar = (nu or datetime.now(timezone.utc)).astimezone(SE).date() - timedelta(days=1)
    if senast is None or arbetsdagar_mellan(senast.astimezone(SE).date(), i_gar) < dagar:
        return None
    return senast


def _satt(conn, nyckel, v):
    with conn:
        if v is None or v == "":
            conn.execute("DELETE FROM installning WHERE nyckel = ?", (nyckel,))
        else:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (nyckel, str(v)))


def _json(conn, nyckel, standard):
    try:
        return json.loads(_varde_db(conn, nyckel) or "null") or standard
    except ValueError:
        return standard


def _utc(nu=None):
    return (nu or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tid(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _version():
    from .earkiv import _version as v
    return v()


# --- Namn (§5) -------------------------------------------------------------------------------------------------

def sakert_namn(text, max_len=60):
    """Ett namn som fungerar på alla filservrar: NFC, inga \\ / : * ? " < > | eller styrtecken, ett mellanslag i taget,
    inga punkter eller mellanslag först eller sist, högst max_len tecken (kapat vid ett ord)."""
    t = unicodedata.normalize("NFC", str(text or ""))
    t = t.replace(": ", " – ")
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', "-", t)
    t = " ".join(t.split()).strip(" .")
    if len(t) > max_len:
        kort = t[:max_len + 1]
        t = kort.rsplit(" ", 1)[0] if " " in kort[1:] else t[:max_len]
        t = t.strip(" .-–")
    return t


def _bytekort(text, max_bytes):
    while len(text.encode("utf-8")) > max_bytes:
        text = text[:-1]
    return text.rstrip(" .")


def _segment(stam, ext="", max_bytes=150):
    """Ett namn i sökvägen: högst 150 byte UTF-8, filändelsen behålls."""
    return _bytekort(stam, max_bytes - len(ext.encode("utf-8"))) + ext


def filandelse(ursprungsnamn, mime):
    ext = os.path.splitext(str(ursprungsnamn or ""))[1].lower()
    if re.fullmatch(r"[.][a-z0-9]{1,8}", ext):
        return ext
    return mimetypes.guess_extension(mime or "") or ""


def _rubrik_dold(h):
    from .bladdra import _dolda_rubrik_typer
    return (h.get("arende_typ") in _dolda_rubrik_typer() or "beskrivning" in h.get("dolda_falt", ())
            or h.get("skydd") or not (h.get("beskrivning") or "").strip())


def handlingens_namn(h):
    """Namnet på handlingens fil: beskrivningen, eller handlingstypen när beskrivningen inte får synas (elevärenden,
    klagomål, radering enligt GDPR, dold beskrivning, skyddade personuppgifter). Namnen stannar i filserverns logg."""
    if not _rubrik_dold(h):
        return sakert_namn(h["beskrivning"]) or "Handling"
    return sakert_namn(h.get("handlingstyp") or "") or "Handling"


def arendets_namn(typ, rubrik):
    from .bladdra import publik_rubrik
    return sakert_namn(publik_rubrik(typ, rubrik)) or "Ärende"


# --- Det önskade trädet (§7.1) -----------------------------------------------------------------------------------

@dataclass
class Onskad:
    """En fil som ska finnas i mappen. sha256 är känd för filförrådets filer och för text; för xlsx och pdf (som har
    tidsstämplar i sig) är den None tills filen byggs, och kalla_hash (indata) avgör om den har ändrats."""
    nyckel: str
    sha256: str | None
    kalla_hash: str | None
    bygg: object  # () -> bytes, eller sökvägen i filförrådet

    def data(self):
        return self.bygg()


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _text(nyckel, text):
    b = text.encode("utf-8") if isinstance(text, str) else text
    s = _sha(b)
    return Onskad(nyckel, s, s, lambda: b)


def _harledd(nyckel, indata, bygg):
    return Onskad(nyckel, None, _sha(indata.encode("utf-8") if isinstance(indata, str) else indata), bygg)


def _md_cell(v):
    return str(v if v not in (None, "") else "–").replace("|", "\\|").replace("\n", " ")


def _lank(namn):
    return "./" + quote(namn)


RIKTNING = {"INKOMMEN": "Inkommen", "UPPRATTAD": "Upprättad", "UTGAENDE": "Utgående"}
ALLMAN = {"ALLMAN": "Ja", "EJ_ALLMAN": "Nej", "RINGA_BETYDELSE": "Ja (av ringa betydelse)", "FORE_2027": "Från före 2027"}


def _register(conn):
    """Ärendena och handlingarna som i Utdrag ur diariet utan maskning, med det som namnen behöver."""
    from .service import skydd_sql
    from .utdrag import urval
    arenden, handlingar = urval(conn, "0000-01-01", "9999-12-31", maskning=False)
    extra = {r["id"]: dict(r) for r in conn.execute(
        f"SELECT h.id, h.lopnr, h.handlingstyp, h.makulerad_at, h.sekretess_falt, a.typ AS arende_typ, "
        f"{skydd_sql()} AS skydd FROM handling h LEFT JOIN arende a ON a.id = h.arende_id")}
    for h in handlingar:
        e = extra.get(h["id"], {})
        h.update(lopnr=e.get("lopnr"), handlingstyp=e.get("handlingstyp"), makulerad_at=e.get("makulerad_at"),
                 arende_typ=e.get("arende_typ"), skydd=bool(e.get("skydd")),
                 dolda_falt=set(json.loads(e.get("sekretess_falt") or "[]")))
    return arenden, handlingar


def _filer_for(conn, handling_ids):
    """Filerna per handling: ORIGINAL och BILAGA (handlingens egna) och MASKERAD (godkända maskade kopior)."""
    ut = {}
    if not handling_ids:
        return ut
    for f in conn.execute("SELECT id, handling_id, sha256, mime, storlek, ursprungsnamn, roll, skapad_at FROM fil "
                          "WHERE roll IN ('ORIGINAL', 'BILAGA', 'MASKERAD') AND handling_id IN "
                          "(SELECT value FROM json_each(?)) ORDER BY id", (json.dumps(sorted(handling_ids)),)):
        ut.setdefault(f["handling_id"], []).append(dict(f))
    return ut


def _handlingens_filer(h, filer, store):
    """[(filnamn, fil)] för en handling: först ORIGINAL, sedan bilagor och maskade kopior, kollisioner med (2)."""
    bas = f"{h['diarienummer']} {h['datum']} {handlingens_namn(h)}"
    egna = [f for f in filer if f["roll"] in ("ORIGINAL", "BILAGA")]
    forsta = next((f for f in egna if f["roll"] == "ORIGINAL"), egna[0] if egna else None)
    ut, upptagna, n = [], set(), 0
    for f in filer:
        if not os.path.exists(store.path(f["sha256"])):
            # Filförrådet är sanningskällan: saknas en fil där får körningen inte fortsätta och tro att filen är
            # borttagen ur diariet (då skulle mappens enda kopia tas bort, granskningen 2026-12-17 H1).
            raise Otillganglig("En fil saknas i filförrådet. Mappen uppdaterades inte.")
        ext = filandelse(f["ursprungsnamn"], f["mime"])
        if f["roll"] == "MASKERAD":
            stam = f"{bas} (maskad {str(f['skapad_at'])[:10]})"
            ext = ".pdf" if (f["mime"] or "") == "application/pdf" else ext
        elif f is forsta:
            stam = bas
        else:
            n += 1
            stam = f"{bas} – bilaga {n}"
        namn, i = _segment(stam, ext), 2
        while namn in upptagna:
            namn, i = _segment(f"{stam} ({i})", ext), i + 1
        upptagna.add(namn)
        ut.append((namn, f))
    return ut


def _arende_md(a, egna, lankade, lankar_nr, version):
    rader = [f"# {a['arende_nr']} {a['rubrik']}", "", "| Uppgift | Värde |", "|---|---|"]
    status = f"Avslutat {a['avslutad_at']}" if a.get("avslutad_at") else "Öppet"
    for k, v in (("Ärendenummer", a["arende_nr"]), ("Sort", a["typ"]),
                 ("Process", f"{a.get('process_kod') or ''} {a.get('process_namn') or ''}".strip()),
                 ("Status", status), ("Öppnat", a.get("oppnad_at")), ("Sekretess", a.get("sekretess_lagrum")),
                 ("Bevaras till", a.get("bevaras_till") or "Bevaras"), ("Länkade ärenden", ", ".join(lankar_nr))):
        rader.append(f"| {k} | {_md_cell(v)} |")
    rader += ["", "## Handlingar", "",
              "| Diarienummer | Datum | Riktning | Avsändare | Mottagare | Beskrivning | Typ | Allmän handling | Sekretess "
              "| Granskad | Bevaras till | Läge | Filer |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for h, filnamn, annat in [(h, f, None) for h, f in egna] + [(h, [], nr) for h, nr in lankade]:
        lage = (f"Makulerad {str(h['makulerad_at'])[:10]}" if h.get("makulerad_at") else
                f"Gallrad {h['gallrad_at']}" if h.get("gallrad_at") else "")
        if annat:
            filer = f"finns i ärende {annat}"
        elif filnamn:
            filer = ", ".join(f"[{etikett}]({_lank(n)})" for etikett, n in filnamn)
        else:
            filer = "–"
        celler = [h["diarienummer"], h["datum"], RIKTNING.get(h["riktning"], h["riktning"]), h.get("avsandare"),
                  h.get("mottagare"), h.get("beskrivning"), h.get("handlingstyp"),
                  ALLMAN.get(h["allman_status"], h["allman_status"]), h.get("sekretess_lagrum"), h.get("granskad_at"),
                  h.get("bevaras_till"), lage]
        rader.append("| " + " | ".join(_md_cell(c) for c in celler) + f" | {filer} |")
    rader += ["", f"Skrivet av Autodiarium {version}. Ändra inte filen: den skrivs om när ärendet ändras.", ""]
    return "\n".join(rader)


def _innehall_tid(conn, D, nu):
    """När innehållet senast ändrades (för LÄS MIG FÖRST): hashen av allt utom LÄS MIG FÖRST och Kontroll/."""
    h = hashlib.sha256()
    for s in sorted(D):
        if not s.startswith(("LÄS MIG FÖRST", "Kontroll/")):
            h.update(f"{s}\0{D[s].sha256 or ''}\0{D[s].kalla_hash or ''}\n".encode("utf-8"))
    innehall = h.hexdigest()
    sparat = _json(conn, "diariemapp_innehall", {})
    if sparat.get("hash") == innehall and sparat.get("tid"):
        return sparat["tid"]
    tid = (nu or datetime.now(timezone.utc)).astimezone(SE).strftime("%Y-%m-%d %H:%M")
    _satt(conn, "diariemapp_innehall", json.dumps({"hash": innehall, "tid": tid}))
    return tid


def las_mig_text(conn, antal, andrad, version):
    from . import epost
    lage = varde(conn, "diariemapp")
    sedan = _tid(_varde_db(conn, "diariemapp_lage_sedan"))
    lage_text = ("Manuellt sedan " + sedan.astimezone(SE).strftime("%Y-%m-%d %H:%M") if lage == "manuell" and sedan
                 else LAGEN.get(lage, lage))
    url = epost.publik_url() or "adressen till Autodiarium"
    dagar = oppna_arbetsdagar(conn)
    borta = dagar and (", eller när ingen registrator har varit inne i Autodiarium på "
                       + ("en hel arbetsdag" if dagar == 1 else f"{dagar} arbetsdagar"))
    return f"""# Diariet – kopia på filservern

Det här är en kopia av skolans diarium. Den skrivs av Autodiarium {version} ({url})
med användaren {varde(conn, "filserver_anvandare")}. Ändra eller ta inte bort något som Autodiarium har skrivit.

- Läge: {lage_text}
- Senast ändrad: {andrad}
- Ärenden: {antal["arenden"]}. Handlingar: {antal["handlingar"]}. Filer: {antal["filer"]}.
- Vem kan öppna mappen: rektor, registrator och systemadministratör. Bara läsa, utom när skrivrätten är öppen (se nedan).

## Hitta
- Diarieförteckning.xlsx: alla ärenden och handlingar. Sök på diarienumret.
- Ärenden/<år>/<ärendenummer> …/Ärende.md: ärendets uppgifter och alla handlingar.
- Filen börjar med diarienumret (till exempel 2027-0004-00017) och datumet.
- Styrdokument/: de styrdokument som gäller nu. Informationshanteringsplan.md: planen.
- Kontroll/MANIFEST.sha256: kontrollsummor för alla filer som Autodiarium har skrivit.

## Begäran om allmän handling
Lämnas ut som vanligt genom Autodiarium. Mappen används inte för att lämna ut handlingar.

## När ni får diarieföra för hand
Skrivrätten öppnas av sig själv när Autodiarium inte har svarat på {oppna_timmar(conn)} timmar{borta or ""}. Ni får en notis i
filservern. Följ då "Diarieföring för hand/Rutin.pdf".
"""


def rutin_text():
    p = os.path.join(os.path.dirname(__file__), "content", "handbok", "diarieforing_for_hand.md")
    with open(p, encoding="utf-8") as f:
        return f.read()


ARENDE_MALL = """# M-ÅÅÅÅ-NNN Ärendemening

Kopiera den här filen till en ny mapp `Ärenden/<år>/M-ÅÅÅÅ-NNN ärendemening/` och fyll i. Skriv inga känsliga
uppgifter i ärendemeningen eller i mappens namn. Skriv också ärendet på bladet Ärenden i
`Manuell diarieförteckning.xlsx`.

| Uppgift | Värde |
|---|---|
| Ärendenummer | M-ÅÅÅÅ-NNN |
| Sort | |
| Öppnat | ÅÅÅÅ-MM-DD |
| Registrerat av | |
| Sekretess | |

## Handlingar

Varje handling får en rad i `Manuell diarieförteckning.xlsx` (bladet Handlingar) med nästa nummer M-ÅÅÅÅ-NNNN.
Filen sparas i ärendets mapp med namnet `M-ÅÅÅÅ-NNNN ÅÅÅÅ-MM-DD rubrik.pdf`.
"""


def _pdf(text):
    from .service import pdf_fran_markdown
    return pdf_fran_markdown(text)


def onskat_trad(conn, store, nu=None):
    """Det önskade trädet: {sökväg: Onskad}. Bara databasen läses (i en lästransaktion); filerna byggs först när de
    behövs. Samma databas ger alltid samma träd."""
    from . import ihp, styrdokument as sd
    from .service import ARENDE_TYPER, BEGARAN_TYPER, diarienummer
    from .utdrag import ARENDE_KOL, FIL_KOL, HANDLING_KOL, csv_tabell, xlsx
    D = {}
    version = _version()
    if not conn.in_transaction:
        conn.execute("BEGIN")  # en bild av databasen (forbered() i styrdokument och ihp kan avsluta den tidigare)
    try:
        arenden, handlingar = _register(conn)
        processer = {r[0]: r[1] for r in conn.execute("SELECT kod, namn FROM process")}
        typer = {**ARENDE_TYPER, **BEGARAN_TYPER}
        a_rader = {r["id"]: dict(r) for r in conn.execute("SELECT id, typ, rubrik, process_kod FROM arende")}
        lankar = {}
        for r in conn.execute("SELECT from_id, till_id FROM arende_lank"):
            lankar.setdefault(r[0], set()).add(r[1])
            lankar.setdefault(r[1], set()).add(r[0])
        h_lank = {}
        for r in conn.execute("SELECT handling_id, arende_id FROM handling_lank"):
            h_lank.setdefault(r[1], []).append(r[0])
        med_filer = [h["id"] for h in handlingar if not h.get("gallrad_at") and not h.get("makulerad_at")]
        filer = _filer_for(conn, med_filer)
        sd_lista = sd.gallande_alla(conn, alla=True)
        ihp_g = ihp.gallande(conn)
        huvudman = _varde_db(conn, "huvudman_namn") or "Skolans diarium"
    finally:
        if conn.in_transaction:
            conn.execute("COMMIT")

    a_mapp = {}
    for a in arenden:
        rad = a_rader.get(a["id"], {})
        a_mapp[a["id"]] = f"Ärenden/{a['arende_nr'][:4]}/{_segment(a['arende_nr'] + ' ' + arendets_namn(rad.get('typ'), rad.get('rubrik')))}/"
    per_handling, fil_rader = {}, []
    for h in handlingar:
        mapp = a_mapp.get(h["arende_id"]) or f"Handlingar utan ärende/{str(h['lopnr'])[:4]}/"
        namn = _handlingens_filer(h, filer.get(h["id"], []), store) if h["id"] in filer else []
        etiketter, n = [], 0
        for filnamn, f in namn:
            sokvag = mapp + filnamn
            D[sokvag] = Onskad(f"fil:{f['id']}", f["sha256"], None, (lambda s=f["sha256"]: store.path(s)))
            if f["roll"] == "MASKERAD":
                etikett = "maskad"
            else:
                etikett = "fil" if n == 0 else f"bilaga {n}"
                n += 1
            etiketter.append((etikett, filnamn))
            fil_rader.append({"diarienummer": h["diarienummer"], "fil": sokvag, "ursprungsnamn": f["ursprungsnamn"],
                              "roll": f["roll"], "mime": f["mime"], "storlek": f["storlek"], "sha256": f["sha256"],
                              "lage": "MASKAD" if f["roll"] == "MASKERAD" else "ORIGINAL"})
        h["antal_filer"] = len(namn)
        per_handling[h["id"]] = etiketter

    # Ärende.md
    h_per_arende = {}
    for h in handlingar:
        h_per_arende.setdefault(h["arende_id"], []).append(h)
    h_by_id = {h["id"]: h for h in handlingar}
    a_nr = {a["id"]: a["arende_nr"] for a in arenden}
    for a in arenden:
        rad = a_rader.get(a["id"], {})
        egna = [(h, per_handling.get(h["id"], [])) for h in h_per_arende.get(a["id"], [])]
        lankade = [(h_by_id[i], a_nr.get(h_by_id[i]["arende_id"]) or "utan ärende")
                   for i in sorted(h_lank.get(a["id"], [])) if i in h_by_id and h_by_id[i]["arende_id"] != a["id"]]
        md = _arende_md({**a, "rubrik": rad.get("rubrik") or a.get("rubrik"), "typ": typer.get(rad.get("typ"), a["typ"]),
                         "process_namn": processer.get(a.get("process_kod"))},
                        egna, lankade, sorted(a_nr[i] for i in lankar.get(a["id"], ()) if i in a_nr), version)
        D[a_mapp[a["id"]] + "Ärende.md"] = _text(f"arende:{a['id']}", md)

    # Diarieförteckningen och Kontroll/ (samma kolumner som Utdrag ur diariet)
    csv_a, csv_h, csv_f = csv_tabell(ARENDE_KOL, arenden), csv_tabell(HANDLING_KOL, handlingar), csv_tabell(FIL_KOL, fil_rader)
    datum = sorted(h["datum"] for h in handlingar if h["datum"])
    info = {"huvudman": huvudman, "fran": datum[0] if datum else "–", "till": datum[-1] if datum else "–",
            "maskning": False, "skapad": "", "antal": {"arenden": len(arenden), "handlingar": len(handlingar),
                                                       "filer": len(fil_rader)}}
    D["Diarieförteckning.xlsx"] = _harledd("forteckning", csv_a + csv_h + csv_f,
                                           lambda: xlsx({**info, "skapad": _utc()}, arenden, handlingar, fil_rader))
    D["Kontroll/arenden.csv"] = _text("kontroll:arenden.csv", csv_a)
    D["Kontroll/handlingar.csv"] = _text("kontroll:handlingar.csv", csv_h)
    D["Kontroll/filer.csv"] = _text("kontroll:filer.csv", csv_f)
    utan = lambda r: {k: (sorted(v) if isinstance(v, set) else v) for k, v in r.items()  # noqa: E731
                      if k not in ("id", "arende_id", "dolda_falt", "skydd", "arende_typ")}
    per_dnr = {}
    for r in fil_rader:
        per_dnr.setdefault(r["diarienummer"], []).append(r)
    js = {"format": "autodiarium-diariemapp", "huvudman": huvudman, "antal": info["antal"],
          "arenden": [{**utan(a), "handlingar": [{**utan(h), "filer": per_dnr.get(h["diarienummer"], [])}
                                                 for h in h_per_arende.get(a["id"], [])]} for a in arenden],
          "handlingar_utan_arende": [{**utan(h), "filer": per_dnr.get(h["diarienummer"], [])}
                                     for h in h_per_arende.get(None, [])]}
    D["Kontroll/diarium.json"] = _text("kontroll:diarium.json",
                                       json.dumps(js, ensure_ascii=False, indent=1, default=str, sort_keys=True))

    # Styrdokument som gäller, med förteckning
    sd_rader = ["# Styrdokument som gäller", "", "| Titel | Diarienummer | Beslutat | Gäller från | Ses över senast | Fil |",
                "|---|---|---|---|---|---|"]
    for d in sd_lista:
        if not d.get("fil"):
            continue
        if not os.path.exists(store.path(d["fil"]["sha256"])):
            raise Otillganglig("En fil saknas i filförrådet. Mappen uppdaterades inte.")
        namn = _segment(sakert_namn(os.path.splitext(sd.kopians_namn(d))[0], 140), os.path.splitext(sd.kopians_namn(d))[1])
        D["Styrdokument/" + namn] = Onskad(f"styrdokument:{d['nyckel']}", d["fil"]["sha256"], None,
                                           (lambda s=d["fil"]["sha256"]: store.path(s)))
        h = h_by_id.get(d.get("handling_id")) or {}
        beslutat = str(d.get("datum") or "")[:10]
        oversyn = ""
        if beslutat:
            oversyn = (datetime.fromisoformat(beslutat) + timedelta(days=sd.OVERSYN_DAGAR)).date().isoformat()
        sd_rader.append("| " + " | ".join(_md_cell(c) for c in (
            d["titel"], h.get("diarienummer") or diarienummer(d.get("lopnr")), beslutat,
            str(d.get("vantar_datum") or beslutat)[:10], oversyn)) + f" | [{_md_cell(namn)}]({_lank(namn)}) |")
    D["Styrdokument/Förteckning.md"] = _text("styrdokument-forteckning", "\n".join(sd_rader) + "\n")
    if ihp_g:
        D["Informationshanteringsplan.md"] = _text("ihp", ihp.som_markdown(json.loads(ihp_g["plan_json"]), ihp_g))

    kontroll_text = _varde_db(conn, "diariemapp_kontroll_text")
    if kontroll_text:
        D["Kontroll/Senaste kontroll.txt"] = _text("kontroll:senaste", kontroll_text)
    rutin = rutin_text()
    D["Diarieföring för hand/Rutin.md"] = _text("rutin:md", rutin)
    D["Diarieföring för hand/Rutin.pdf"] = _harledd("rutin:pdf", rutin, lambda: _pdf(rutin))
    D["Diarieföring för hand/Ärende-mall.md"] = _text("arende-mall", ARENDE_MALL)

    antal = {"arenden": len(arenden), "handlingar": len(handlingar), "filer": len(fil_rader)}
    las_mig = las_mig_text(conn, antal, _innehall_tid(conn, D, nu), version)
    D["LÄS MIG FÖRST.md"] = _text("las-mig:md", las_mig)
    D["LÄS MIG FÖRST.pdf"] = _harledd("las-mig:pdf", las_mig, lambda: _pdf(las_mig))
    return D, antal


# --- Skrivaren (§7.2–7.5) ----------------------------------------------------------------------------------------

_LAS = threading.Lock()


@contextmanager
def _fillas(conn):
    """Sant om ingen annan process kör diariemappen, annars False. Låset är en flock på en fil bredvid databasen,
    så att schematråden i webbtjänsten och kommandot diarium-diariemapp inte skriver i mappen samtidigt (fynd 4,
    granskningen 2026-12-16)."""
    rad = conn.execute("PRAGMA database_list").fetchone()
    vag = rad[2] if rad else ""
    if not vag or vag == ":memory:":
        yield True
        return
    fil = open(vag + ".diariemapp.lock", "a")
    try:
        try:
            fcntl.flock(fil.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(fil.fileno(), fcntl.LOCK_UN)
    finally:
        fil.close()


# När processen startade. Vakten får "fel" tills en hel körning är gjord efter det: mappen stängs aldrig innan
# Autodiarium har letat efter det som förts in för hand (§9).
_START = datetime.now(timezone.utc)
_MAPPAR = {}  # listningen per mål: {mapp: (etag, [Post])}; en mapp med samma etag listas inte igen
_SENASTE_START = None
SENA = ("Kontroll/MANIFEST.sha256", "Kontroll/Spegellogg.csv")  # skrivs sist, när allt annat är klart


def _manifest(conn):
    return {r["sokvag"]: dict(r) for r in conn.execute("SELECT * FROM diariemapp_fil")}


def _rad_spara(conn, sokvag, nyckel, sha, kalla_hash, etag, status="OK"):
    with conn:
        conn.execute("INSERT OR REPLACE INTO diariemapp_fil (sokvag, nyckel, sha256, kalla_hash, etag, status, andrad_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)", (sokvag, nyckel, sha, kalla_hash, etag, status, _utc()))
    return {"sokvag": sokvag, "nyckel": nyckel, "sha256": sha, "kalla_hash": kalla_hash, "etag": etag, "status": status}


def _rad_status(conn, rad, status):
    with conn:
        conn.execute("UPDATE diariemapp_fil SET status = ?, andrad_at = ? WHERE sokvag = ?", (status, _utc(), rad["sokvag"]))
    rad["status"] = status


def _rad_bort(conn, sokvag):
    with conn:
        conn.execute("DELETE FROM diariemapp_fil WHERE sokvag = ?", (sokvag,))


def _foraldrar(sokvag):
    delar = sokvag.rstrip("/").split("/")
    return ["/".join(delar[:i]) + "/" for i in range(1, len(delar))]


def _lista_allt(mal, full):
    """Hela mappen som {sökväg: Post}. En mapp vars etag inte har ändrats sedan förra körningen listas inte igen
    (filservern ändrar mappens etag när något under den ändras). full=True listar allt."""
    namn = getattr(mal, "namn", None)
    gammal = {} if full or not namn else _MAPPAR.get(namn, {})
    ny, ut = {}, {}
    listade = set()

    def ga(mapp, etag):
        if etag and mapp in gammal and gammal[mapp][0] == etag:
            barn = gammal[mapp][1]
        else:
            barn = mal.list(mapp)
            listade.add(mapp)
        if etag:
            ny[mapp] = (etag, barn)
        for p in barn:
            ut[p.sokvag] = p
            if p.mapp:
                ga(p.sokvag, p.etag)
    ga("", None)
    if namn:
        _MAPPAR[namn] = ny
    return ut, listade


def _samma(mal, post, sha, storlek=None):
    """Är filen på servern den med sha? Servern vet ibland kontrollsumman; annars hämtas och räknas den."""
    if post.sha256:
        return post.sha256 == sha
    if storlek is not None and post.storlek and post.storlek != storlek:
        return False
    try:
        data, _ = mal.get(post.sokvag)
    except Konflikt:
        return False
    return _sha(data) == sha


def _storlek(d):
    try:
        b = d.bygg()
        return os.path.getsize(b) if isinstance(b, str) else len(b)
    except OSError:
        return None


FORTECKNING_FEL = "Den manuella diarieförteckningen går inte att läsa. Kontrollera att filen är en Excel-fil (.xlsx)."


def las_forteckning(data):
    """Manuell diarieförteckning.xlsx som {"Handlingar": [dict], "Ärenden": [dict]} (rubrikraden som nycklar).
    En trasig fil ger ValueError med en mening som går att visa (granskningen 2026-12-17 M4)."""
    from .infomentor import _las_xlsx
    ut = {}
    for blad in ("Handlingar", "Ärenden"):
        try:
            rubrik, rader = _las_xlsx(data, blad=blad)
        except LookupError:
            rader, rubrik = [], []
        except Exception:  # noqa: BLE001  ParseError, BadZipFile, KeyError m.m. ur en fil som en person har sparat
            raise ValueError(FORTECKNING_FEL) from None
        rubrik = [str(r).strip() for r in rubrik]
        ut[blad] = [{k: str(r[i]).strip() if i < len(r) and r[i] is not None else "" for i, k in enumerate(rubrik)}
                    for r in rader if any(str(c).strip() for c in r)]
    return ut


def _olasta(forteckning):
    return [r for r in forteckning["Handlingar"]
            if M_HANDLING.match(r.get("Diarienummer", "")) and not r.get("Inläst som")]


def _olasta_arenden(forteckning):
    """Ärenden som förts för hand och ännu inte har fått sina handlingar inlästa. De räknas som väntande."""
    return [a for a in forteckning.get("Ärenden", [])
            if M_ARENDE.match(a.get("Ärendenummer", "")) and not a.get("Inläst som")]


def _hand_rader(conn, mal, post):
    """Hur många rader i den manuella förteckningen som väntar på att läsas in. Räknas bara om när filen har ändrats."""
    sparat = _json(conn, "diariemapp_hand", {})
    if sparat.get("etag") == post.etag and "rader" in sparat:
        return sparat["rader"]
    try:
        data, _ = mal.get(post.sokvag)
        f = las_forteckning(data)
        rader = len(_olasta(f)) + len(_olasta_arenden(f))
    except Konflikt:
        rader = 0
    except ValueError:
        rader = 1  # går inte att läsa: någon behöver se på den
    _satt(conn, "diariemapp_hand", json.dumps({"etag": post.etag, "rader": rader}))
    return rader


def _logga(conn, atgard, uppgifter):
    """En rad i diariets logg: bara antal och version, aldrig sökvägar, namn eller innehåll."""
    from .db import logg
    with conn:
        logg(conn, "SYSTEM", atgard, "backup", None, kanal="diariemapp", efter=json.dumps(uppgifter, ensure_ascii=False))


def _spegellogg(conn):
    rader = conn.execute("SELECT ts, atgard, efter FROM audit_logg WHERE kanal = 'diariemapp' AND tabell = 'backup' "
                         "ORDER BY id").fetchall()
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\n")
    w.writerow(["Tid", "Åtgärd", "Nya", "Flyttade", "Ändrade", "Borttagna", "Konflikter", "Version"])
    for ts, atgard, efter in rader:
        try:
            e = json.loads(efter or "{}")
        except ValueError:
            e = {}
        w.writerow([ts, {"EXPORT": "Uppdatering", "KONTROLL": "Kontroll"}.get(atgard, atgard), e.get("nya", 0),
                    e.get("flyttade", 0), e.get("andrade", 0), e.get("borttagna", 0), e.get("konflikter", 0),
                    e.get("version", "")])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


class _Korning:
    def __init__(self, conn, mal, max_ops, max_sek, kraver_pa=False):
        self.conn, self.mal = conn, mal
        self.max_ops, self.slut = max_ops, time.monotonic() + max_sek
        self.kraver_pa = kraver_pa
        self.ops = 0
        self.klar = True  # blir False när gränsen för en körning nås eller läget inte längre är På
        self.res = {"nya": 0, "flyttade": 0, "andrade": 0, "borttagna": 0, "konflikter": 0, "adopterade": 0}
        self.varningar = []
        self.rensa = set()

    def rum(self):
        if self.ops >= self.max_ops or time.monotonic() > self.slut:
            self.klar = False
        return self.klar

    def far_skriva(self):
        """Läget läses om före varje skrivning, borttagning och flytt: Manuellt eller Av ska stoppa en pågående
        körning (granskningen 2026-12-17 H2)."""
        if self.kraver_pa and varde(self.conn, "diariemapp") != "pa":
            self.klar = False
            return False
        return self.rum()

    def varna(self, typ, sokvag):
        if (typ, sokvag) not in self.varningar:
            self.varningar.append((typ, sokvag))

    def purge(self, sokvagar):
        if not self.far_skriva():
            return
        self.rensa |= set(self.mal.purge(sokvagar))


def _skriv_en(k, M, finns, s, d):
    """Ny eller ändrad fil på sökvägen s. Rör bara en egen fil med samma etag, och skriver aldrig över något annat."""
    conn, mal = k.conn, k.mal
    r = M.get(s)
    if r and r["status"] == "KONFLIKT":
        return
    if r and r["status"] == "OK":
        if (r["sha256"] == d.sha256) if d.sha256 else (r["kalla_hash"] == d.kalla_hash):
            if r["nyckel"] != d.nyckel or (d.kalla_hash and r["kalla_hash"] != d.kalla_hash):
                M[s] = _rad_spara(conn, s, d.nyckel, r["sha256"], d.kalla_hash, r["etag"])
            return
        if not k.far_skriva():
            return
        data = d.data()
        sha = d.sha256 or _sha(data)
        if sha == r["sha256"]:  # samma byte (en pdf eller xlsx byggd av ny indata men utan skillnad)
            M[s] = _rad_spara(conn, s, d.nyckel, sha, d.kalla_hash, r["etag"])
            return
        try:
            etag = mal.put(s, data, sha, if_match=r["etag"])
        except Konflikt:
            _rad_status(conn, r, "KONFLIKT")
            k.res["konflikter"] += 1
            k.varna("ANDRAD", s)
            return
        finally:
            k.ops += 1
        M[s] = _rad_spara(conn, s, d.nyckel, sha, d.kalla_hash, etag)
        finns[s] = diariemapp_mal.Post(s, False, etag)
        k.res["andrade"] += 1
        k.purge([s])  # de gamla versionerna kan ha uppgifter som har tagits bort
        return
    if s in finns or not k.far_skriva():
        return  # något annat står där: det är redan en varning
    data = d.data()
    sha = d.sha256 or _sha(data)
    try:
        etag = mal.put(s, data, sha, if_none_match=True)
    except Konflikt:
        k.varna("FRAMMANDE", s)
        return
    finally:
        k.ops += 1
    M[s] = _rad_spara(conn, s, d.nyckel, sha, d.kalla_hash, etag)
    finns[s] = diariemapp_mal.Post(s, False, etag)
    k.res["nya"] += 1


def _genererad(d):
    """Sann för en fil som Autodiarium bygger av databasen (inte en fil ur filförrådet)."""
    return not d.nyckel.startswith(("fil:", "styrdokument:"))


def _fil_sha(mal, s, p):
    """Filkontrollsumman på servern, eller None om filen inte går att hämta."""
    if p.sha256:
        return p.sha256
    try:
        data, _ = mal.get(s)
    except Konflikt:
        return None
    return _sha(data)


def _kor(conn, store, mal, full=False, nu=None, max_ops=MAX_OPERATIONER, max_sek=MAX_SEKUNDER):
    """En körning: lista mappen, jämför med manifestet och det önskade trädet, och skriv skillnaden (bara i läget På).
    full=True är nattens kontroll: allt listas, 50 egna filer hämtas och kontrolleras, och rensningar görs om."""
    nu = nu or datetime.now(timezone.utc)
    lage = varde(conn, "diariemapp")
    skriv = lage == "pa"
    k = _Korning(conn, mal, max_ops, max_sek, kraver_pa=skriv)
    finns, listade = _lista_allt(mal, full)
    D, antal = onskat_trad(conn, store, nu)
    M = _manifest(conn)

    # 1. Egna filer: borta (skrivs igen), ändrade för hand (rörs inte), eller tillbaka som de var.
    for s, r in list(M.items()):
        if r["status"] == "BORTTAGEN":
            continue
        p = finns.get(s)
        if p is None:
            if (s.rstrip("/").rsplit("/", 1)[0] + "/" if "/" in s.rstrip("/") else "") not in listade:
                continue  # mappen lästes ur minnet: ta inte bort raden på en gammal listning
            _rad_bort(conn, s)
            del M[s]
            continue
        if r["nyckel"] == "mapp":
            continue
        if r["status"] == "OK" and p.etag != r["etag"]:
            _rad_status(conn, r, "KONFLIKT")
        elif r["status"] == "KONFLIKT" and p.etag == r["etag"]:
            _rad_status(conn, r, "OK")
        if r["status"] == "KONFLIKT":
            k.varna("ANDRAD", s)
    if full:
        egna = sorted(s for s, r in M.items() if r["status"] == "OK" and r["nyckel"] != "mapp" and r["sha256"])
        for s in random.sample(egna, min(STICKPROV, len(egna))):
            try:
                data, _ = mal.get(s)
            except Konflikt:
                continue
            if _sha(data) != M[s]["sha256"]:
                _rad_status(conn, M[s], "KONFLIKT")
                k.varna("ANDRAD", s)

    # 2. Det som Autodiarium inte har skrivit: tas över om det är exakt rätt fil, tas bort igen om det är en gallrad
    # fil som har kommit tillbaka (en återställning), annars en varning.
    for s, p in sorted(finns.items()):
        r = M.get(s)
        if p.mapp or (r and r["status"] in ("OK", "KONFLIKT")) or _ARKIVERAD_MALL.match(s):
            continue
        if s == MALL:
            if _hand_rader(conn, mal, p):
                k.varna("VANTAR", s)
            continue
        d = D.get(s)
        if d:
            if d.sha256 and _samma(mal, p, d.sha256, _storlek(d)):
                M[s] = _rad_spara(conn, s, d.nyckel, d.sha256, d.kalla_hash, p.etag)
                k.res["adopterade"] += 1
                continue
            # Efter en återställning av manifestet står en egen genererad fil på sin reserverade sökväg utan rad.
            # Den tas över och skrivs sedan om med If-Match om innehållet inte stämmer (xlsx/pdf har tidsstämplar).
            if r is None and _genererad(d) and skriv:
                server_sha = _fil_sha(mal, s, p)
                if server_sha:
                    M[s] = _rad_spara(conn, s, d.nyckel, server_sha, None, p.etag)
                    k.res["adopterade"] += 1
                    continue
        if r is None and s in SENA and skriv:
            server_sha = _fil_sha(mal, s, p)
            if server_sha:
                nyckel = "kontroll:manifest" if s == SENA[0] else "kontroll:spegellogg"
                M[s] = _rad_spara(conn, s, nyckel, server_sha, None, p.etag)
                k.res["adopterade"] += 1
                continue
        if r and r["status"] == "BORTTAGEN" and r["sha256"] and _samma(mal, p, r["sha256"]):
            if skriv and k.far_skriva():
                try:
                    mal.delete(s, if_match=p.etag)
                    k.res["borttagna"] += 1
                    del finns[s]
                    k.purge([s])
                except Konflikt:
                    k.varna("FRAMMANDE", s)
                finally:
                    k.ops += 1
            continue
        hand = lage == "manuell" or any(del_.startswith("M-") for del_ in s.split("/"))
        k.varna("VANTAR" if hand else "FRAMMANDE", s)

    if skriv:
        # 3. Mappar, uppifrån och ned. En mapp är egen bara om den skapades nu.
        behovs = {f for s in list(D) + [MALL] for f in _foraldrar(s)}
        for f in sorted(behovs, key=lambda x: (x.count("/"), x)):
            if f in finns:
                continue
            if not k.far_skriva():
                break
            try:
                if mal.mkdir(f):
                    M[f] = _rad_spara(conn, f, "mapp", None, None, None)
                else:  # fanns redan fast listningen sa nej: lita inte på minnet, lista allt nästa gång
                    _MAPPAR.pop(getattr(mal, "namn", None), None)
                    k.klar, k.slut = False, 0
                finns[f] = diariemapp_mal.Post(f, True, "")
            except Konflikt:
                k.varna("FRAMMANDE", f)
            finally:
                k.ops += 1
        # 4. Flyttar: samma källa på en ny sökväg (ny rubrik, nytt ärende, nytt år).
        pa_nyckel = {r["nyckel"]: s for s, r in M.items() if r["status"] == "OK" and r["nyckel"] != "mapp"}
        for s, d in sorted(D.items()):
            gammal = pa_nyckel.get(d.nyckel)
            if not gammal or gammal == s or s in finns or (s in M and M[s]["status"] != "BORTTAGEN"):
                continue
            if not k.far_skriva():
                break
            r = M[gammal]
            try:
                etag = mal.move(gammal, s, r["etag"])
            except Konflikt:
                _rad_status(conn, r, "KONFLIKT")
                k.res["konflikter"] += 1
                k.varna("ANDRAD", gammal)
                continue
            finally:
                k.ops += 1
            with conn:
                conn.execute("DELETE FROM diariemapp_fil WHERE sokvag = ?", (s,))
                conn.execute("UPDATE diariemapp_fil SET sokvag = ?, etag = ?, andrad_at = ? WHERE sokvag = ?",
                             (s, etag, _utc(), gammal))
            M[s] = {**M.pop(gammal), "sokvag": s, "etag": etag}
            finns[s] = diariemapp_mal.Post(s, False, etag)
            finns.pop(gammal, None)
            pa_nyckel[d.nyckel] = s
            k.res["flyttade"] += 1
        # 5. Nya och ändrade filer.
        for s, d in sorted(D.items()):
            if s not in SENA:
                _skriv_en(k, M, finns, s, d)
        # Mallen för diarieföring för hand skrivs när den saknas, och följs sedan inte: den är personalens fil.
        if MALL not in finns and MALL not in M and k.far_skriva():
            try:
                _skriv_mall(mal)
                finns[MALL] = diariemapp_mal.Post(MALL, False, "")
            except Konflikt:
                pass
            finally:
                k.ops += 1
        # 6. Egna filer vars källa inte finns längre (gallrad, makulerad, nollställd): tas bort, med papperskorg och
        # versioner. Raden blir en gravsten.
        nycklar = {d.nyckel for d in D.values()} | {"kontroll:manifest", "kontroll:spegellogg"}
        for s, r in sorted(M.items()):
            if r["status"] != "OK" or r["nyckel"] == "mapp" or r["nyckel"] in nycklar:
                continue
            if not k.far_skriva():
                break
            try:
                mal.delete(s, if_match=r["etag"])
            except Konflikt:
                _rad_status(conn, r, "KONFLIKT")
                k.res["konflikter"] += 1
                k.varna("ANDRAD", s)
                continue
            finally:
                k.ops += 1
            _rad_status(conn, r, "BORTTAGEN")
            finns.pop(s, None)
            k.res["borttagna"] += 1
            k.purge([s])
        # 7. Egna mappar som har blivit tomma tas bort, den djupaste först.
        for f, r in sorted(M.items(), key=lambda x: -x[0].count("/")):
            if r["nyckel"] != "mapp" or f in behovs or not k.far_skriva():
                continue
            if any(x.startswith(f) and x != f for x in finns):
                continue
            try:
                if not mal.list(f):
                    mal.delete(f)
                    _rad_bort(conn, f)
                    del M[f]
                    finns.pop(f, None)
            except Konflikt:
                pass
            finally:
                k.ops += 1

    # Nattens kontroll: rensningar som inte gick förut, gamla gravstenar och Senaste kontroll.txt.
    if full:
        if skriv and k.far_skriva():
            kvar = _json(conn, "diariemapp_rensa", [])
            if kvar:
                k.rensa |= set(mal.purge(kvar))
        with conn:
            conn.execute("DELETE FROM diariemapp_fil WHERE status = 'BORTTAGEN' AND andrad_at < ?",
                         (_utc(nu - timedelta(days=GRAV_DAGAR)),))
        typer = sorted({t for t, _ in k.varningar})
        egna_antal = sum(1 for r in M.values() if r["status"] == "OK" and r["nyckel"] != "mapp")
        stickprov = sum(1 for r in M.values() if r["status"] == "OK" and r["nyckel"] != "mapp" and r["sha256"])
        text = (f"Senaste kontroll: {nu.astimezone(SE).strftime('%Y-%m-%d %H:%M')}\n"
                f"Ärenden: {antal['arenden']}. Handlingar: {antal['handlingar']}. Filer: {antal['filer']}.\n"
                f"Egna filer: {egna_antal}. Stickprov: {min(STICKPROV, stickprov)}.\n"
                + ("Resultat: OK\n" if not k.varningar else
                   f"Resultat: {len(k.varningar)} att se över ({', '.join(VARNINGSTYP[t] for t in typer)})\n"))
        _satt(conn, "diariemapp_kontroll_text", text)
        D["Kontroll/Senaste kontroll.txt"] = _text("kontroll:senaste", text)
        if skriv:
            _skriv_en(k, M, finns, "Kontroll/Senaste kontroll.txt", D["Kontroll/Senaste kontroll.txt"])

    andrat = any(k.res[x] for x in ("nya", "flyttade", "andrade", "borttagna", "konflikter"))
    if skriv and andrat:
        _logga(conn, "EXPORT", {**{x: k.res[x] for x in ("nya", "flyttade", "andrade", "borttagna", "konflikter")},
                                "version": _version()})
    if full:
        _logga(conn, "KONTROLL", {"egna": sum(1 for r in M.values() if r["status"] == "OK"),
                                  "att_se_over": len(k.varningar), "version": _version()})
    res = dict(k.res)  # MANIFEST och Spegellogg räknas inte som ändringar
    # 8. Sist, när allt annat är gjort: kontrollsummorna och loggen.
    if skriv and k.klar and k.far_skriva():
        manifest = "".join(f"{r['sha256']}  {s}\n" for s, r in sorted(M.items())
                           if r["status"] == "OK" and r["sha256"] and s not in SENA)
        _skriv_en(k, M, finns, SENA[0], _text("kontroll:manifest", manifest))
        _skriv_en(k, M, finns, SENA[1], _text("kontroll:spegellogg", _spegellogg(conn)))
    k.res = res
    _spara_lage(conn, k, antal, M, nu, full)
    return {**res, "klar": k.klar, "varningar": len(k.varningar), "skrivningar": k.ops}


VARNINGSTYP = {"FRAMMANDE": "fil som Autodiarium inte har skrivit", "ANDRAD": "fil som har ändrats för hand",
               "VANTAR": "förd för hand, väntar på att läsas in"}


def _spara_lage(conn, k, antal, M, nu, full):
    gamla = {(v.get("typ"), v.get("sokvag")): v.get("sedan") for v in _json(conn, "diariemapp_varningar", [])}
    varningar = [{"typ": t, "sokvag": s, "sedan": gamla.get((t, s)) or _utc(nu)} for t, s in k.varningar]
    rensa = k.rensa | (set() if full and varde(conn, "diariemapp") == "pa" else set(_json(conn, "diariemapp_rensa", [])))
    _satt(conn, "diariemapp_rensa", json.dumps(sorted(rensa)[:500], ensure_ascii=False) if rensa else None)
    _satt(conn, "diariemapp_varningar", json.dumps(varningar[:MAX_VARNINGAR], ensure_ascii=False))
    _satt(conn, "diariemapp_antal", json.dumps({
        **antal, "egna": sum(1 for r in M.values() if r["status"] == "OK" and r["nyckel"] != "mapp"),
        "att_se_over": len(varningar), "vantar": sum(1 for v in varningar if v["typ"] == "VANTAR"),
        "pagar": not k.klar, **k.res}))
    if k.klar:
        _satt(conn, "diariemapp_senast", _utc(nu))
        _satt(conn, "diariemapp_fel", None)
    if full:
        _satt(conn, "diariemapp_kontroll", _utc(nu))


# --- Den manuella diarieförteckningen och inläsningen (§11) -----------------------------------------------------

HANDLING_KOLUMNER = ["Diarienummer", "Datum", "Riktning", "Kanal", "Avsändare", "Mottagare", "Beskrivning",
                     "Ärendenummer", "Sekretess (lagrum)", "Handlingstyp", "Fil", "Registrerad av", "Registrerad",
                     "Inläst som"]
ARENDE_KOLUMNER = ["Ärendenummer", "Rubrik", "Sort", "Öppnat", "Avslutat", "Registrerad av", "Inläst som"]
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def skriv_forteckning(forteckning=None):
    """Manuell diarieförteckning.xlsx: bladen Handlingar och Ärenden, alla celler som text. Tom = mallen."""
    import xlsxwriter
    from .skapa import KANALER_IN
    forteckning = forteckning or {"Handlingar": [], "Ärenden": []}
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
                                   "strings_to_numbers": False})
    wb.set_properties({"created": datetime(2027, 1, 1)})  # samma mall varje gång
    text = wb.add_format({"num_format": "@"})
    huvud = wb.add_format({"bold": True, "bg_color": "#e5e7eb", "border": 1, "num_format": "@"})
    for blad, kol in (("Handlingar", HANDLING_KOLUMNER), ("Ärenden", ARENDE_KOLUMNER)):
        rader = forteckning.get(blad, [])
        extra = [k for r in rader for k in r if k and k not in kol]
        kol = kol + list(dict.fromkeys(extra))
        ws = wb.add_worksheet(blad)
        ws.set_column(0, len(kol) - 1, 20, text)
        for j, k in enumerate(kol):
            ws.write_string(0, j, k, huvud)
        for i, r in enumerate(rader, 1):
            for j, k in enumerate(kol):
                ws.write_string(i, j, str(r.get(k) or ""), text)
        ws.freeze_panes(1, 0)
        if blad == "Handlingar":
            ws.data_validation(1, kol.index("Riktning"), 2000, kol.index("Riktning"),
                               {"validate": "list", "source": ["Inkommen", "Upprättad"]})
            ws.data_validation(1, kol.index("Kanal"), 2000, kol.index("Kanal"),
                               {"validate": "list", "source": [v for v in KANALER_IN.values() if "," not in v]})
    wb.close()
    return buf.getvalue()


def _skriv_mall(mal):
    data = skriv_forteckning()
    mal.put(MALL, data, _sha(data), if_none_match=True)


def _datum_ur(v):
    """ÅÅÅÅ-MM-DD eller ett datum som Excel sparar som tal."""
    from datetime import date
    v = str(v or "").strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            d = date.fromisoformat(v)
        elif re.fullmatch(r"\d{4,6}(\.\d+)?", v):
            d = date(1899, 12, 30) + timedelta(days=int(float(v)))
        else:
            raise ValueError
    except ValueError:
        raise ValueError("Datumet ska skrivas ÅÅÅÅ-MM-DD.") from None
    if not 1990 <= d.year <= 2100:
        raise ValueError("Datumet ska skrivas ÅÅÅÅ-MM-DD.")
    return d.isoformat()


def _riktning_ur(v):
    v = str(v or "").strip().lower()
    for kod, namn in (("INKOMMEN", "inkommen"), ("UPPRATTAD", "upprättad")):
        if v in (namn, kod.lower(), namn.replace("ä", "a")):
            return kod
    raise ValueError("Riktningen ska vara Inkommen eller Upprättad.")


def _kanal_ur(v):
    from .skapa import KANALER_IN
    v = str(v or "").strip().lower()
    if not v:
        return "UPLOAD"
    for kod, namn in KANALER_IN.items():
        if v in (namn.lower(), kod.lower()):
            return kod
    raise ValueError("Kanalen känns inte igen. Välj en i listan, till exempel E-post eller Brev med post.")


def _underlag(conn, mal):
    """Det som inläsningen behöver: förteckningen, raderna som väntar med fil och problem, och mappen."""
    try:
        data, etag = mal.get(MALL)
    except Konflikt:
        return None
    forteckning = las_forteckning(data)
    finns, _ = _lista_allt(mal, True)
    egna = {s for s, r in _manifest(conn).items() if r["status"] in ("OK", "KONFLIKT")}
    hand = sorted(s for s, p in finns.items() if not p.mapp and s not in egna and s != MALL
                  and not _ARKIVERAD_MALL.match(s))
    rader = []
    for i, r in enumerate(forteckning["Handlingar"]):
        m = r.get("Diarienummer", "").strip()
        if not M_HANDLING.match(m) or r.get("Inläst som"):
            continue
        rad = {"index": i, "m": m, "rad": r, "problem": [], "fil": None}
        fil = diariemapp_mal.nfc(r.get("Fil", "").strip().strip("/"))
        kandidater = [s for s in hand if fil and (s == fil or s.rsplit("/", 1)[-1] == fil.rsplit("/", 1)[-1])]
        if not kandidater:
            kandidater = [s for s in hand if s.rsplit("/", 1)[-1].startswith(m + " ")]
        if len(kandidater) > 1:
            rad["problem"].append(f"Flera filer passar ({len(kandidater)} st). Låt bara en fil börja med {m}.")
        elif kandidater:
            rad["fil"] = kandidater[0]
        for falt, fn in (("datum", lambda: _datum_ur(r.get("Datum"))), ("riktning", lambda: _riktning_ur(r.get("Riktning"))),
                         ("kanal", lambda: _kanal_ur(r.get("Kanal")))):
            try:
                rad[falt] = fn()
            except ValueError as e:
                rad["problem"].append(str(e))
        rader.append(rad)
    return {"etag": etag, "forteckning": forteckning, "rader": rader, "finns": finns}


def forhandsvisning(conn, mal):
    """För sidan /diariemapp/inlasning: raderna som väntar, filen som hittades och problemen."""
    u = _underlag(conn, mal)
    if u is None:
        return None
    return [{"m": r["m"], "datum": r.get("datum") or r["rad"].get("Datum", ""), "riktning": r["rad"].get("Riktning", ""),
             "fil": r["fil"], "problem": r["problem"]} for r in u["rader"]]


def _ledtrad(r, datum, arenden):
    nr = r.get("Ärendenummer", "").strip()
    arende = nr
    if nr in arenden:
        a = arenden[nr]
        arende = f"{nr} {a.get('Rubrik', '')} (ärende fört för hand, sort: {a.get('Sort') or '–'})".strip()
    return (f"Registrerad för hand som {r['Diarienummer']} ({datum}, {r.get('Registrerad av') or 'okänt av vem'}). "
            f"Ärende: {arende or '–'}. Beskrivning: {r.get('Beskrivning') or '–'}. "
            f"Sekretess: {r.get('Sekretess (lagrum)') or '–'}. Handlingstyp: {r.get('Handlingstyp') or '–'}.")


def las_in(conn, store, mal, user):
    """Läs in manuellt förda handlingar. Låst mot andra processer runt hela inläsningen."""
    with _fillas(conn) as fick:
        if not fick:
            return {"fel": "Diariemappen används av en annan process just nu. Försök igen om en minut."}
        try:
            return _las_in(conn, store, mal, user)
        except ValueError as e:
            return {"fel": str(e), "lasta": [], "fanns": [], "problem": [], "klar": False}


def _las_in(conn, store, mal, user):
    """Läs in det som har förts in för hand (§11.3), med samma väg som Skapa → Filer. Bara systemadministratören,
    i läget På eller Manuellt. Filerna tas bort ur mappen först när handlingen finns i diariet med samma SHA-256.
    Borttagningar som inte går sparas och provas igen vid nästa inläsning (granskningen 2026-12-17 H4)."""
    from .db import logg
    from .service import diarienummer
    from .skapa import registrera_fil
    u = _underlag(conn, mal)
    if u is None:
        return {"fel": "Det finns ingen manuell diarieförteckning i mappen."}
    f = u["forteckning"]
    arenden = {a.get("Ärendenummer", "").strip(): a for a in f["Ärenden"]}
    rapport = {"lasta": [], "fanns": [], "problem": [], "klar": False}
    att_ta_bort = []
    andrade = False

    # Väntande borttagningar från en tidigare inläsning när filservern inte svarade.
    vantar = _json(conn, "diariemapp_ta_bort", [])
    kvar = []
    for p in vantar:
        s = p.get("sokvag")
        if not s or s not in u["finns"]:
            continue  # redan borta eller aldrig där
        try:
            mal.delete(s, if_match=p.get("etag"))
        except Konflikt:
            rapport["problem"].append((p.get("m", ""), "Filen ändrades sedan den lästes in. Den ligger kvar i mappen."))
        except Otillganglig:
            kvar.append(p)
            rapport["problem"].append((p.get("m", ""), "Filen kunde inte tas bort just nu. Den ligger kvar i mappen och provas igen vid nästa inläsning."))

    for rad in u["rader"]:
        m, r = rad["m"], rad["rad"]
        if rad["problem"]:
            rapport["problem"].append((m, " ".join(rad["problem"])))
            continue
        befintlig = conn.execute("SELECT id FROM handling WHERE kalla_ref = ?", (f"manuell:{m}",)).fetchone()
        data = etag = None
        if rad["fil"]:
            try:
                data, etag = mal.get(rad["fil"])
            except Konflikt:
                rapport["problem"].append((m, "Filen gick inte att hämta."))
                continue
        fanns = False
        if befintlig:
            hid = befintlig[0]
        else:
            if data is None:
                namn, mime = f"{m}.pdf", "application/pdf"
                data = _pdf(f"# {m}\n\nRegistrerad för hand utan fil.\n\n" + "\n\n".join(
                    f"{k}: {v}" for k, v in r.items() if v and k != "Inläst som"))
            else:
                namn = rad["fil"].rsplit("/", 1)[-1]
                mime = mimetypes.guess_type(namn)[0] or "application/octet-stream"
            try:
                hid, dubblett = registrera_fil(conn, store, data, namn, mime, user, riktning=rad["riktning"],
                                               datum=rad["datum"], kanal=rad["kanal"],
                                               aktor=("ANVANDARE", str(user["id"])),
                                               orsak=f"Inläst från manuell diarieföring {m}")
            except ValueError as e:
                rapport["problem"].append((m, str(e)))
                continue
            if dubblett:
                hid, fanns = dubblett, True
            else:
                with conn:
                    conn.execute("UPDATE handling SET kalla_ref = ?, avsandare = COALESCE(?, avsandare), "
                                 "mottagare = COALESCE(?, mottagare), inlamning = ? WHERE id = ?",
                                 (f"manuell:{m}", r.get("Avsändare") or None, r.get("Mottagare") or None,
                                  _ledtrad(r, rad["datum"], arenden), hid))
                    logg(conn, "ANVANDARE", "UPDATE", "handling", hid, aktor_id=str(user["id"]),
                         efter=json.dumps({"kalla_ref": f"manuell:{m}"}), orsak=f"Inläst från manuell diarieföring {m}")
        if rad["fil"]:
            sha = _sha(data)
            ok = conn.execute("SELECT 1 FROM fil WHERE handling_id = ? AND sha256 = ?", (hid, sha)).fetchone()
            try:
                store.read(sha)
            except (FileNotFoundError, ValueError):
                ok = None
            if not ok:
                rapport["problem"].append((m, "Filen i diariet kunde inte kontrolleras. Den ligger kvar i mappen."))
                continue
            att_ta_bort.append((m, rad["fil"], etag))
        h = conn.execute("SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                         "WHERE h.id = ?", (hid,)).fetchone()
        dnr = diarienummer(h[0], h[1])
        r["Inläst som"] = f"fanns redan som {dnr}" if fanns else f"inläst som {dnr}"
        andrade = True
        (rapport["fanns"] if fanns else rapport["lasta"]).append((m, dnr))

    # Ärenden som har alla sina handlingar inlästa. En rad utan handlingar står kvar som väntande (L4).
    for nr, a in arenden.items():
        if not M_ARENDE.match(nr) or a.get("Inläst som"):
            continue
        egna = [r for r in f["Handlingar"] if r.get("Ärendenummer", "").strip() == nr]
        if egna and all(r.get("Inläst som") for r in egna):
            a["Inläst som"] = "handlingarna är inlästa"
            andrade = True

    ny = ny_etag = None
    if andrade:
        ny = skriv_forteckning(f)
        try:
            ny_etag = mal.put(MALL, ny, _sha(ny), if_match=u["etag"])
        except Konflikt:
            return {**rapport, "lasta": [], "fanns": [],
                    "fel": "Någon ändrar i Manuell diarieförteckning.xlsx just nu. Försök igen om en stund. "
                           "Inget har tagits bort ur mappen."}
        for m, s, etag in att_ta_bort:
            try:
                mal.delete(s, if_match=etag)
            except Konflikt:
                rapport["problem"].append((m, "Filen ändrades medan den lästes in. Den ligger kvar i mappen."))
            except Otillganglig:
                kvar.append({"sokvag": s, "etag": etag, "m": m})
                rapport["problem"].append((m, "Filen kunde inte tas bort just nu. Den ligger kvar i mappen och provas "
                                              "igen vid nästa inläsning."))
    if vantar or att_ta_bort:
        _satt(conn, "diariemapp_ta_bort", json.dumps(kvar, ensure_ascii=False) if kvar else None)

    if andrade or vantar:
        # Tomma mappar för ärenden som förts för hand
        for s, p in sorted(u["finns"].items(), key=lambda x: -x[0].count("/")):
            if p.mapp and s.rstrip("/").rsplit("/", 1)[-1].startswith("M-"):
                try:
                    if not mal.list(s):
                        mal.delete(s)
                except (Konflikt, Otillganglig):
                    pass

    # Allt inläst: förteckningen registreras som en upprättad handling och flyttas till Kontroll/. Provas också om
    # flytten inte gick vid en tidigare inläsning (H4, L6).
    med_nr = [r for r in f["Handlingar"] if M_HANDLING.match(r.get("Diarienummer", "").strip())]
    if med_nr and all(r.get("Inläst som") for r in med_nr) and not kvar:
        if ny is None:
            try:
                ny, ny_etag = mal.get(MALL)
            except Konflikt:
                ny = None
            except Otillganglig:
                ny = None
                rapport["problem"].append(("", "Förteckningen kunde inte flyttas till Kontroll/ just nu. Den flyttas "
                                               "vid nästa inläsning."))
        if ny is not None:
            datum = sorted(d for d in (_datum_eller_tomt(r.get("Datum")) for r in med_nr) if d)
            bas = f"Manuell diarieförteckning {datum[0] if datum else ''}–{datum[-1] if datum else ''}"
            namn, n = bas + ".xlsx", 2
            while "Kontroll/" + namn in u["finns"]:
                namn = f"{bas} ({n}).xlsx"
                n += 1
            try:
                mal.mkdir("Kontroll/")
            except Konflikt:
                pass
            except Otillganglig:
                ny = None
                rapport["problem"].append(("", "Förteckningen kunde inte flyttas till Kontroll/ just nu. Den flyttas "
                                               "vid nästa inläsning."))
            if ny is not None:
                try:
                    registrera_fil(conn, store, ny, namn, XLSX_MIME, user, riktning="UPPRATTAD",
                                   aktor=("ANVANDARE", str(user["id"])),
                                   orsak="Manuell diarieförteckning, allt inläst")
                    mal.move(MALL, "Kontroll/" + namn, ny_etag)
                    rapport["klar"] = True
                    _satt(conn, "diariemapp_hand", None)
                except Konflikt:
                    rapport["problem"].append(("", "Förteckningen kunde inte flyttas till Kontroll/."))
                except Otillganglig:
                    rapport["problem"].append(("", "Förteckningen kunde inte flyttas till Kontroll/ just nu. Den "
                                                   "flyttas vid nästa inläsning."))
    with conn:
        logg(conn, "ANVANDARE", "IMPORT", "diariemapp", None, aktor_id=str(user["id"]),
             efter=json.dumps({"inlasta": [m for m, _ in rapport["lasta"]], "fanns": [m for m, _ in rapport["fanns"]],
                               "problem": len(rapport["problem"]), "klar": rapport["klar"]}, ensure_ascii=False))
    return rapport


def _datum_eller_tomt(v):
    try:
        return _datum_ur(v)
    except ValueError:
        return ""


# --- Körningar, schema, vakt och läge (§7.3, §9, §12) -----------------------------------------------------------

def _hamta_mal(conn, mal):
    return mal if mal is not None else diariemapp_mal.mal_fran_installningar(conn)


def synka(conn, store, mal=None, nu=None, full=False, **gransar):
    """En körning i läget På (och nattens kontroll också i läget Manuellt, då bara läsande). Ett lås: två körningar
    samtidigt blir aldrig av. Filservern nere: felet sparas, manifestet är som det var, och nästa körning försöker igen."""
    lage = varde(conn, "diariemapp")
    if lage == "av" or (lage == "manuell" and not full):
        return {"hoppade": lage}
    if not _LAS.acquire(blocking=False):
        return {"hoppade": "pagar"}
    egen = mal is None
    try:
        with _fillas(conn) as fick:
            if not fick:
                return {"hoppade": "pagar"}
            _satt(conn, "diariemapp_kor", _utc())
            try:
                try:
                    mal = _hamta_mal(conn, mal)
                except ValueError as e:
                    _satt(conn, "diariemapp_fel", str(e))
                    return {"fel": str(e)}
                if mal is None:
                    _satt(conn, "diariemapp_fel", "Filservern är inte inställd.")
                    return {"fel": "Filservern är inte inställd."}
                try:
                    return _kor(conn, store, mal, full=full, nu=nu, **gransar)
                except Otillganglig as e:
                    _satt(conn, "diariemapp_fel", str(e))
                    return {"fel": str(e)}
            finally:
                # Rensas inne i låset: annars kan en ny körning ha hunnit sätta sin markör (L1).
                _satt(conn, "diariemapp_kor", None)
    finally:
        _LAS.release()
        if egen and hasattr(mal, "close"):
            mal.close()

def kontroll(conn, store, mal=None, nu=None, **gransar):
    """Nattens fullständiga kontroll (§7.5)."""
    return synka(conn, store, mal, nu=nu, full=True, **gransar)


def skriv_las_mig(conn, store, mal=None):
    """En sista LÄS MIG FÖRST när läget blir Manuellt ("Läge: Manuellt sedan …"). Sedan skrivs ingenting.
    Kan den inte köra nu (annat lås eller nätet) står diariemapp_las_mig kvar och schemat provar igen."""
    if not _LAS.acquire(blocking=False):
        return False
    egen = mal is None
    try:
        with _fillas(conn) as fick:
            if not fick:
                return False
            if varde(conn, "diariemapp") != "manuell":
                _satt(conn, "diariemapp_las_mig", None)
                return False
            try:
                mal = _hamta_mal(conn, mal)
            except ValueError:
                return False
            if mal is None:
                return False
            try:
                D, _ = onskat_trad(conn, store)
                M = _manifest(conn)
                k = _Korning(conn, mal, 10, 60, kraver_pa=False)
                for s in ("LÄS MIG FÖRST.md", "LÄS MIG FÖRST.pdf"):
                    p = mal.stat(s)
                    finns = {s: p} if p else {}
                    if M.get(s, {}).get("status") == "OK" and p and p.etag != M[s]["etag"]:
                        continue  # ändrad för hand: rörs inte
                    _skriv_en(k, M, finns, s, D[s])
            except (Otillganglig, Konflikt, ValueError):
                return False
            _satt(conn, "diariemapp_las_mig", None)
            return True
    finally:
        _LAS.release()
        if egen and hasattr(mal, "close"):
            mal.close()

def _i_trad(fn, db_path, store):
    from .db import connect
    from .store import Store
    conn = connect(db_path)
    try:
        fn(conn, store if hasattr(store, "path") else Store(store))
    except Exception as e:  # noqa: BLE001  schemat får aldrig dö, men felet ska synas
        print(f"diariemappen: {type(e).__name__}: {e}", file=sys.stderr)
        try:
            _satt(conn, "diariemapp_fel", f"Ett fel i Autodiarium ({type(e).__name__}). Se serverns logg.")
        except Exception:  # noqa: BLE001
            pass
    finally:
        conn.close()


def starta(fn, db_path, store, vanta=False):
    """Kör fn(conn, store) i en egen tråd, så att diariet aldrig väntar på filservern. I testerna
    (DIARIUM_JOBB_SYNKRONT=1) och med vanta=True körs den klart först."""
    global _SENASTE_START
    if _LAS.locked():
        return None
    _SENASTE_START = datetime.now(timezone.utc)
    t = threading.Thread(target=_i_trad, args=(fn, db_path, store), daemon=True, name="diariemapp")
    t.start()
    if vanta or os.environ.get("DIARIUM_JOBB_SYNKRONT") == "1":
        t.join()
    return t


def _kontroll_slot(conn, nu):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", varde(conn, "diariemapp_kontroll_tid") or "")
    tim, mi = (int(m.group(1)), int(m.group(2))) if m else (2, 30)
    nu_se = nu.astimezone(SE)
    slot = nu_se.replace(hour=min(tim, 23), minute=min(mi, 59), second=0, microsecond=0)
    return slot if slot <= nu_se else slot - timedelta(days=1)


def schema_tick(db_path, store, nu=None, vanta=False):
    """Varje minut från schemat (backup._schema_loop): en körning när intervallet har gått, och nattens kontroll
    första gången efter klockslaget. En sista LÄS MIG FÖRST som väntar efter På→Manuellt skrivs direkt.
    Returnerar 'synka', 'kontroll', 'las_mig' eller None."""
    from .db import connect
    nu = nu or datetime.now(timezone.utc)
    conn = connect(db_path)
    try:
        lage = varde(conn, "diariemapp")
        if lage == "av" or _LAS.locked():
            return None
        if lage == "manuell" and _varde_db(conn, "diariemapp_las_mig"):
            vad = "las_mig"
        elif _SENASTE_START and nu - _SENASTE_START < timedelta(minutes=intervall(conn)):
            return None
        else:
            senast_k = _tid(_varde_db(conn, "diariemapp_kontroll"))
            vad = ("kontroll" if senast_k is None or senast_k < _kontroll_slot(conn, nu)
                   else ("synka" if lage == "pa" else None))
    finally:
        conn.close()
    if vad == "las_mig":
        starta(skriv_las_mig, db_path, store, vanta=vanta)
    elif vad:
        starta(kontroll if vad == "kontroll" else synka, db_path, store, vanta=vanta)
    return vad


def vakt_status(conn, nu=None, efter_start=True):
    """Svaret till vakten på filservern (§9): av, manuell, ok eller fel."""
    nu = nu or datetime.now(timezone.utc)
    lage = varde(conn, "diariemapp")
    if lage == "av":
        return "av"
    if lage == "manuell" or registrator_borta(conn, nu):
        return "manuell"
    senast = _tid(_varde_db(conn, "diariemapp_senast"))
    grans = timedelta(minutes=max(30, 3 * intervall(conn)))
    if senast is None or nu - senast > grans or (efter_start and senast < _START.replace(microsecond=0)):
        return "fel"
    return "manuell" if _json(conn, "diariemapp_varningar", []) else "ok"


def vakt_hord(conn, nu=None):
    """Vakten hörde av sig: spara tiden, högst en gång i minuten (ingen loggrad, inget om vem)."""
    nu = nu or datetime.now(timezone.utc)
    senast = _tid(_varde_db(conn, "diariemapp_vakt_senast"))
    if senast is None or nu - senast >= timedelta(minutes=1):
        _satt(conn, "diariemapp_vakt_senast", _utc(nu))


def vakt_tyst_minuter(conn, nu=None):
    """Minuter sedan vakten hörde av sig, eller None om den aldrig har gjort det."""
    senast = _tid(_varde_db(conn, "diariemapp_vakt_senast"))
    if senast is None:
        return None
    return int(((nu or datetime.now(timezone.utc)) - senast).total_seconds() // 60)


def installd(conn):
    return all(varde(conn, k) for k in ("filserver_url", "filserver_anvandare", "filserver_losenord"))


def status(conn, nu=None):
    """Läget för sidorna, Idag och Fråga AI. Aldrig lösenordet."""
    nu = nu or datetime.now(timezone.utc)
    varningar = _json(conn, "diariemapp_varningar", [])
    borta = registrator_borta(conn, nu) if varde(conn, "diariemapp") == "pa" else None
    return {
        "lage": varde(conn, "diariemapp"), "lage_namn": LAGEN.get(varde(conn, "diariemapp"), ""),
        "installd": installd(conn), "vakt": vakt_status(conn, nu),
        "senast": _varde_db(conn, "diariemapp_senast"), "kontroll": _varde_db(conn, "diariemapp_kontroll"),
        "fel": _varde_db(conn, "diariemapp_fel") or "", "antal": _json(conn, "diariemapp_antal", {}),
        "varningar": varningar, "att_se_over": len([v for v in varningar if v.get("typ") != "VANTAR"]),
        "vantar": len([v for v in varningar if v.get("typ") == "VANTAR"]),
        "vakt_senast": _varde_db(conn, "diariemapp_vakt_senast"), "vakt_tyst": vakt_tyst_minuter(conn, nu),
        "intervall": intervall(conn), "kontroll_tid": varde(conn, "diariemapp_kontroll_tid"),
        "oppna_timmar": oppna_timmar(conn), "pagar": _LAS.locked(),
        "lage_sedan": _varde_db(conn, "diariemapp_lage_sedan"),
        "borta_sedan": _utc(borta) if borta else None,
    }


def system_punkter(conn, nu=None):
    """Punkterna på Idag för systemadministratören (§12). [(text, länk, id)]."""
    lage = varde(conn, "diariemapp")
    if lage == "av":
        return []
    ut = []
    if not installd(conn):
        return [("Diariemappen är på men filservern är inte inställd.", "/installningar#diariemapp", "sys-diariemapp")]
    s = status(conn, nu)
    if lage == "pa" and s["vakt"] == "fel":
        fel = s["fel"] or "ingen hel körning de senaste minuterna"
        ut.append((f"Diariemappen på filservern uppdateras inte: {fel.rstrip('.')}. Diariet fungerar som vanligt.",
                   "/diariemapp", "sys-diariemapp"))
    if s["att_se_over"]:
        n = s["att_se_over"]
        ut.append((f"{n} {'sak' if n == 1 else 'saker'} i diariemappen behöver ses över.", "/diariemapp",
                   "sys-diariemapp-varningar"))
    ut += hand_punkter(conn)
    tyst = s["vakt_tyst"]
    if tyst is None or tyst > 30:
        ut.append(("Vakten på filservern hör inte av sig. Skrivrätten öppnas inte av sig själv om Autodiarium stannar.",
                   "/installningar#diariemapp", "sys-diariemapp-vakt"))
    return ut


def hand_punkter(conn):
    """Manuellt läge eller rader som väntar: också för registratorn (03-spec §18 svar 3)."""
    lage = varde(conn, "diariemapp")
    if lage == "manuell" or (lage == "pa" and any(v.get("typ") == "VANTAR" for v in _json(conn, "diariemapp_varningar", []))):
        return [("Handlingar som förts in för hand väntar på att läsas in.", "/diariemapp/inlasning", "diariemapp-hand")]
    return []


def halsa_del(conn):
    """Delen diariemapp i /halsa: samma ord som vakten får. None när läget är av."""
    v = vakt_status(conn)
    return None if v == "av" else v


# --- Inställningar och sidor (§10) -------------------------------------------------------------------------------

FALT = ("filserver_typ", "filserver_url", "filserver_anvandare", "filserver_mapp", "filserver_losenord",
        "diariemapp_intervall", "diariemapp_kontroll_tid", "diariemapp_oppna_timmar", "diariemapp_oppna_arbetsdagar")


def validera(nyckel, v):
    """Ett tomt värde betyder: ta bort det sparade (då gäller serverns värde eller standard). Returnerar värdet eller
    ValueError med en kort svensk mening."""
    v = str(v or "").strip()
    if not v:
        return v
    if nyckel == "filserver_typ" and v not in TYPER:
        raise ValueError("Välj typ av filserver.")
    if nyckel == "filserver_url":
        from urllib.parse import urlsplit
        u = urlsplit(v)
        if not u.hostname or u.scheme not in ("https", "http") or (u.scheme == "http" and u.hostname != "127.0.0.1"):
            raise ValueError("Adressen ska börja på https://, till exempel https://moln.skolan.se.")
        return v.rstrip("/")
    if nyckel == "filserver_mapp":
        mapp = v.strip("/")
        if not mapp or "\\" in v or any(d in ("", ".", "..") for d in mapp.split("/")):
            raise ValueError("Skriv mappens namn som den syns i filservern, till exempel Diarium.")
        return mapp
    if nyckel == "filserver_anvandare" and ("/" in v or len(v) > 200):
        raise ValueError("Skriv användarnamnet utan snedstreck.")
    if nyckel == "diariemapp_intervall":
        if not v.isdecimal() or not 2 <= int(v) <= 60:
            raise ValueError("Skriv ett antal minuter mellan 2 och 60.")
        return str(int(v))
    if nyckel == "diariemapp_kontroll_tid":
        m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", v)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ValueError("Skriv klockslaget som tt:mm, till exempel 02:30.")
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    if nyckel == "diariemapp_oppna_timmar":
        if not v.isdecimal() or not 1 <= int(v) <= 72:
            raise ValueError("Skriv ett antal timmar mellan 1 och 72.")
        return str(int(v))
    if nyckel == "diariemapp_oppna_arbetsdagar":
        if not v.isdecimal() or int(v) > 20:
            raise ValueError("Skriv ett antal arbetsdagar mellan 0 och 20. 0 stänger av.")
        return str(int(v))
    return v


def _lage_text(conn):
    return {"av": "Diariemappen är avstängd. Ingenting i mappen tas bort.",
            "pa": "Diariemappen är på. Autodiarium uppdaterar mappen inom några minuter.",
            "manuell": "Manuellt läge. Autodiarium skriver inte längre i mappen."}[varde(conn, "diariemapp")]


def sida_data(conn):
    """Det som sektionen på Inställningar och sidan /diariemapp visar. Lösenordet skickas aldrig till mallen."""
    s = status(conn)
    s["falt"] = {k: {"varde": "" if k == "filserver_losenord" else (_varde_db(conn, k) or ""),
                     "kalla": kalla(conn, k),
                     "server": ("" if k == "filserver_losenord" else os.environ.get(INSTALLNINGAR[k][0] or "", "")),
                     "standard": INSTALLNINGAR[k][1]} for k in FALT}
    s["typer"] = TYPER
    return s


def registrera_rutter(app):
    import asyncio
    import sqlite3
    from fastapi import HTTPException, Request
    from fastapi.responses import HTMLResponse, JSONResponse, Response
    from .api import get_db, kvitto, require_role, require_sysadmin
    from .db import db_sokvag, logg
    from .store import get_store
    from .ui import render_template

    def _store_rot():
        return get_store()

    @app.get("/diariemapp/vakt")
    async def diariemapp_vakt():
        """För vakten på filservern (§9): ingen inloggning, bara läget och minuterna. 503 när databasen inte svarar."""
        try:
            conn = get_db()
            try:
                svar = {"status": vakt_status(conn), "minuter": oppna_timmar(conn) * 60}
                vakt_hord(conn)
            finally:
                conn.close()
        except (sqlite3.Error, OSError) as e:
            print(f"diariemapp/vakt: {type(e).__name__}", file=sys.stderr)
            return JSONResponse({"status": "fel"}, status_code=503, headers={"Cache-Control": "no-store"})
        return JSONResponse(svar, headers={"Cache-Control": "no-store"})

    @app.get("/diariemapp")
    async def diariemapp_sida(request: Request):
        """Läget och det som behöver ses över. Registratorn läser, systemadministratören gör."""
        user = require_role(request, "ADMIN")
        conn = get_db()
        try:
            data = sida_data(conn)
        finally:
            conn.close()
        html = render_template("diariemapp.html", {"active": "installningar", "user": user, "dm": data,
                                                   "varningstyp": VARNINGSTYP, "lagen": LAGEN})
        return Response(html, media_type="text/html")

    @app.get("/diariemapp/inlasning")
    async def diariemapp_inlasning_sida(request: Request):
        """Förhandsvisning av det som har förts in för hand: raderna, filerna och problemen."""
        user = require_role(request, "ADMIN")
        conn = get_db()
        try:
            data = sida_data(conn)
        finally:
            conn.close()

        def forhand():  # i en egen tråd, med en egen anslutning: filservern får inte låsa webbservern
            c = get_db()
            mal = None
            try:
                mal = diariemapp_mal.mal_fran_installningar(c)
                return (forhandsvisning(c, mal), "") if mal is not None else (None, "")
            except (Otillganglig, ValueError) as e:
                return None, str(e)
            finally:
                if mal is not None and hasattr(mal, "close"):
                    mal.close()
                c.close()
        rader, fel = await asyncio.to_thread(forhand)
        html = render_template("diariemapp_inlasning.html", {"active": "installningar", "user": user, "dm": data,
                                                             "rader": rader, "fel": fel})
        return Response(html, media_type="text/html")

    @app.post("/api/installningar/diariemapp/lage")
    async def diariemapp_lage(request: Request):
        """Av, På eller Manuellt. Manuellt: en sista LÄS MIG FÖRST, sedan skrivs ingenting. Av: inget tas bort."""
        user = require_sysadmin(request)
        form = await request.form()
        ny = str(form.get("lage") or "")
        if ny not in LAGEN:
            raise HTTPException(400, "Välj Av, På eller Manuellt.", headers={"X-Fel-Falt": "lage"})
        conn = get_db()
        try:
            fore = varde(conn, "diariemapp")
            if ny != fore:
                with conn:
                    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp', ?)", (ny,))
                    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp_lage_sedan', ?)",
                                 (_utc(),))
                    if ny == "manuell" and fore == "pa":
                        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp_las_mig', '1')")
                    elif ny == "pa":
                        conn.execute("DELETE FROM installning WHERE nyckel = 'diariemapp_las_mig'")
                    logg(conn, "ANVANDARE", "UPDATE", "installning", "diariemapp", aktor_id=str(user["id"]), fore=fore,
                         efter=ny)
            text = _lage_text(conn)
        finally:
            conn.close()
        if ny != fore and ny == "manuell" and fore == "pa":
            t = starta(skriv_las_mig, db_sokvag(), _store_rot())
            if t is None:
                text += " LÄS MIG FÖRST uppdateras så snart den pågående körningen är klar."
        elif ny != fore and ny == "pa":
            starta(synka, db_sokvag(), _store_rot())
        return Response(status_code=204, headers=kvitto(f"Klart. {text}", **{"HX-Refresh": "true"}))

    @app.post("/api/installningar/diariemapp")
    async def diariemapp_installningar(request: Request):
        """Filservern, intervallet, nattens kontroll och vaktens timmar. Tomt lösenord = behåll det sparade."""
        user = require_sysadmin(request)
        form = await request.form()
        nya = {}
        for k in FALT:  # validera allt först: ett feligt fält sparar ingenting
            if k not in form:
                continue
            try:
                nya[k] = validera(k, form.get(k))
            except ValueError as e:
                raise HTTPException(400, str(e), headers={"X-Fel-Falt": k})
        conn = get_db()
        try:
            with conn:
                for k, v in nya.items():
                    if k == "filserver_losenord":
                        v = v.replace(" ", "")
                        if not v and not form.get("filserver_losenord_ta_bort"):
                            continue  # tomt = behåll
                    fore = _varde_db(conn, k)
                    if (fore or "") == v:
                        continue
                    if v:
                        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (k, v))
                    else:
                        conn.execute("DELETE FROM installning WHERE nyckel = ?", (k,))
                    hemligt = k == "filserver_losenord"
                    logg(conn, "ANVANDARE", "UPDATE" if v else "DELETE", "installning", k, aktor_id=str(user["id"]),
                         fore=None if hemligt else fore, efter=("satt" if v else None) if hemligt else (v or None))
        finally:
            conn.close()
        _MAPPAR.clear()
        from datetime import datetime as _dt
        return HTMLResponse(f"Sparat kl. {_dt.now(SE).strftime('%H.%M')}.")

    def _logga_knapp(conn, user, vad):
        with conn:
            logg(conn, "ANVANDARE", "EXPORT", "diariemapp", None, aktor_id=str(user["id"]), efter=vad)

    @app.post("/api/diariemapp/testa")
    async def diariemapp_testa(request: Request):
        """Testa anslutningen med värdena i formuläret (det sparade lösenordet när rutan är tom)."""
        user = require_sysadmin(request)
        form = await request.form()
        conn = get_db()
        try:
            v = {}
            for k in ("filserver_typ", "filserver_url", "filserver_anvandare", "filserver_mapp", "filserver_losenord"):
                try:
                    v[k] = validera(k, form.get(k)) if form.get(k) else varde(conn, k)
                except ValueError as e:
                    raise HTTPException(400, str(e), headers={"X-Fel-Falt": k})
            _logga_knapp(conn, user, "testa")
        finally:
            conn.close()
        if not (v["filserver_url"] and v["filserver_anvandare"] and v["filserver_losenord"]):
            raise HTTPException(400, "Fyll i adress, användare och lösenord först.", headers={"X-Fel-Falt": "filserver_url"})
        try:
            mal = diariemapp_mal.skapa_mal(v["filserver_typ"] or "nextcloud", v["filserver_url"],
                                           v["filserver_anvandare"], v["filserver_losenord"],
                                           v["filserver_mapp"] or "Diarium")
        except ValueError as e:
            raise HTTPException(400, str(e), headers={"X-Fel-Falt": "filserver_url"})
        try:
            fel = await asyncio.to_thread(mal.testa)
        finally:
            if hasattr(mal, "close"):
                mal.close()
        from html import escape
        if not fel:
            return HTMLResponse('<p class="notis klar" role="status">Anslutningen fungerar: inloggningen, mappen och '
                                'att skriva och ta bort en provfil.</p>', headers=kvitto(None, **{"X-Ingen-Omladdning": "1"}))
        return HTMLResponse('<div class="notis varning" role="status"><p>Det här fungerade inte:</p><ul>'
                            + "".join(f"<li>{escape(f)}</li>" for f in fel) + "</ul></div>",
                            headers=kvitto(None, **{"X-Ingen-Omladdning": "1"}))

    @app.post("/api/diariemapp/uppdatera")
    async def diariemapp_uppdatera(request: Request):
        """Uppdatera nu: samma körning som schemat, med detsamma."""
        user = require_sysadmin(request)
        conn = get_db()
        try:
            if varde(conn, "diariemapp") != "pa":
                raise HTTPException(409, "Diariemappen uppdateras bara när läget är På.")
            _logga_knapp(conn, user, "uppdatera")
        finally:
            conn.close()
        t = starta(synka, db_sokvag(), _store_rot())
        text = "Klart. Uppdateringen har startat." if t else "En körning pågår redan. Den gör samma sak."
        return Response(status_code=204, headers=kvitto(text, **{"HX-Refresh": "true"}))

    @app.post("/api/diariemapp/kontroll")
    async def diariemapp_kontroll(request: Request):
        """Full kontroll nu: samma som nattens kontroll."""
        user = require_sysadmin(request)
        conn = get_db()
        try:
            if varde(conn, "diariemapp") == "av":
                raise HTTPException(409, "Slå på diariemappen först.")
            _logga_knapp(conn, user, "kontroll")
        finally:
            conn.close()
        t = starta(kontroll, db_sokvag(), _store_rot())
        text = "Klart. Kontrollen har startat." if t else "En körning pågår redan. Försök igen om en stund."
        return Response(status_code=204, headers=kvitto(text, **{"HX-Refresh": "true"}))

    @app.post("/api/diariemapp/inlasning")
    async def diariemapp_inlasning(request: Request):
        """Läs in handlingarna som har förts in för hand (bara systemadministratören, i läget På eller Manuellt)."""
        user = require_sysadmin(request)
        conn = get_db()
        try:
            if varde(conn, "diariemapp") == "av":
                raise HTTPException(409, "Slå på diariemappen först (På eller Manuellt).")
            if not installd(conn):
                raise HTTPException(409, "Filservern är inte inställd.")
        finally:
            conn.close()

        def kor():
            c = get_db()
            mal = None
            try:
                mal = diariemapp_mal.mal_fran_installningar(c)
                return las_in(c, _store_rot(), mal, user)
            finally:
                if mal is not None and hasattr(mal, "close"):
                    mal.close()
                c.close()
        if not _LAS.acquire(blocking=False):
            raise HTTPException(409, "Autodiarium skriver i mappen just nu. Försök igen om en minut.")
        try:
            rapport = await asyncio.to_thread(kor)
        except Otillganglig as e:
            raise HTTPException(502, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
        finally:
            _LAS.release()
        if rapport.get("lasta") or rapport.get("klar"):
            starta(synka, db_sokvag(), _store_rot())
        html = render_template("_diariemapp_rapport.html", {"rapport": rapport})
        n = len(rapport.get("lasta", []))
        text = (rapport["fel"] if rapport.get("fel") else
                f"Klart. {n} {'handling är inläst' if n == 1 else 'handlingar är inlästa'}.")
        return HTMLResponse(html, headers=kvitto(text, **{"X-Ingen-Omladdning": "1"}))  # rapporten ska stå kvar



# --- Kommandot diarium-diariemapp (§12) ----------------------------------------------------------------------------

def main(argv=None):
    """diarium-diariemapp synka|kontroll|testa|status. Inläsningen görs bara i webbläsaren (den behöver en person)."""
    import argparse
    from .db import connect, db_sokvag
    from .store import get_store
    p = argparse.ArgumentParser(prog="diarium-diariemapp", description="Diariemappen på filservern.")
    p.add_argument("kommando", choices=("synka", "kontroll", "testa", "status"))
    a = p.parse_args(argv)
    conn = connect(db_sokvag())
    mal = None
    try:
        if a.kommando == "status":
            s = status(conn)
            print(json.dumps({"lage": s["lage"], "vakt": vakt_status(conn, efter_start=False),
                              "minuter": oppna_timmar(conn) * 60, "senast": s["senast"], "kontroll": s["kontroll"],
                              "fel": s["fel"], "antal": s["antal"], "att_se_over": s["att_se_over"],
                              "vakt_senast": s["vakt_senast"]}, ensure_ascii=False, indent=2))
            return 0
        try:
            mal = diariemapp_mal.mal_fran_installningar(conn)
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 2
        if mal is None:
            print("Filservern är inte inställd (Inställningar → Diariemapp på filserver).", file=sys.stderr)
            return 2
        if a.kommando == "testa":
            fel = mal.testa()
            print("Anslutningen fungerar." if not fel else "\n".join(fel))
            return 0 if not fel else 1
        kor = _tid(_varde_db(conn, "diariemapp_kor"))
        if kor and datetime.now(timezone.utc) - kor < timedelta(minutes=15):
            print("En körning pågår redan (diariemapp_kor). Försök igen senare.", file=sys.stderr)
            return 1
        res = (kontroll if a.kommando == "kontroll" else synka)(conn, get_store(), mal)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 1 if res.get("fel") else 0
    finally:
        if mal is not None and hasattr(mal, "close"):
            mal.close()
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
