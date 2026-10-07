"""Utlämning med länk.

Personen får en egen länk till en sida där hen hämtar beslutet och handlingarna. Länken går att använda
högst några gånger och bara en tid. Varje hämtning loggas, så registratorn vet när personen har fått dem.

Svaret registreras som en upprättad handling i ärendet. I diariets kopia står inte länken, eftersom kopian
är en allmän handling som någon annan kan begära ut.
"""
import io
import json
import re
import os
import secrets
import zipfile
from datetime import timedelta

from . import leverans
from .db import logg
from .service import (ONSKAD_FORMER, arende_avsluta, avgift_rad, fts_uppdatera, get_avgift, pdf_fran_markdown,
                      rakna_sidor, stockholm_now, _epost_adress)

GILTIG_DAGAR = 30
MAX_ANTAL = (1, 2, 3)
LANK_HAR = "[länken läggs in här]"
DOLD_LANK = "[personlig länk – visas inte i diariet]"
ANTAL_TEXT = {1: "en gång", 2: "två gånger", 3: "tre gånger"}


def _sakert_namn(namn):
    """Filnamn utan kataloger och konstiga tecken, så att zip-filen inte kan packas upp utanför sin mapp."""
    namn = os.path.basename(str(namn).replace("\\", "/")).strip().lstrip(".")
    return "".join(c for c in namn if c.isalnum() or c in " ._-()åäöÅÄÖ")[:120] or "fil"


def _unikt_namn(namn, upptagna):
    bas, punkt, slut = namn.rpartition(".")
    if not punkt:
        bas, slut = namn, ""
    kandidat, n = namn, 2
    while kandidat in upptagna:
        kandidat = f"{bas}-{n}{punkt}{slut}"
        n += 1
    upptagna.add(kandidat)
    return kandidat


def paket_zip(conn, store, beslut):
    """Beslutet och de handlingar som lämnas ut (maskade där beslutet säger det), som en zip-fil."""
    fil_ids = json.loads(beslut["omfattning"] or "{}").get("fil_ids", [])
    if beslut["typ"] == "AVSLAG":
        fil_ids = []  # avslag: bara beslutet, aldrig handlingarna (också för beslut som sparades med filer)
    buf = io.BytesIO()
    sedda, namn_ = set(), set()
    with zipfile.ZipFile(buf, "w") as zf:
        for fid in fil_ids:
            f = conn.execute("SELECT sha256, ursprungsnamn, handling_id FROM fil WHERE id = ?", (fid,)).fetchone()
            if not f or f["sha256"] in sedda:
                continue  # samma innehåll en gång räcker
            sedda.add(f["sha256"])
            namn = _unikt_namn(f"{f['handling_id']}-{_sakert_namn(f['ursprungsnamn'] or f'fil_{fid}')}", namn_)
            try:
                zf.writestr(namn, store.read(f["sha256"]))
            except FileNotFoundError:
                pass
        if beslut["dokument_fil_id"]:
            bf = conn.execute("SELECT sha256 FROM fil WHERE id = ?", (beslut["dokument_fil_id"],)).fetchone()
            if bf:
                try:
                    zf.writestr("beslut.pdf", store.read(bf["sha256"]))
                except FileNotFoundError:
                    pass
    return buf.getvalue()


def bas_url(request_bas=""):
    """Adressen som personen når servern på utifrån. DIARIUM_PUBLIK_URL, annars adressen i anropet."""
    return (os.environ.get("DIARIUM_PUBLIK_URL") or request_bas or "").rstrip("/")


def lank_url(bas, token):
    return f"{bas}/hamta/{token}"


def senaste_beslut(conn, begaran_id):
    b = conn.execute("SELECT arende_id FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        return None
    return conn.execute("SELECT * FROM beslut WHERE arende_id = ? ORDER BY id DESC LIMIT 1", (b["arende_id"],)).fetchone()


def med_lank(b, beslut):
    """Skickas svaret med länk? Ja, utom när personen läser eller hämtar handlingarna eller får dem med rekommenderat
    brev. Ett avslag skickas alltid med länk, utom med rekommenderat brev."""
    form = b.get("onskad_form") or "PA_STALLET"
    if form == "REKOMMENDERAT":
        return False
    if beslut and beslut["typ"] == "AVSLAG":
        return True
    return form not in ("PA_STALLET", "HAMTAS")


def svar_utkast(conn, b, beslut, valda):
    """Titel och text till svaret. Länken står som LANK_HAR tills svaret skickas."""
    from .ui import svarsmall
    avg = b.get("avgift_kr")
    if avg is None and beslut and b.get("onskad_form") in ("EPOST", "PAPPER", "REKOMMENDERAT", "HAMTAS"):
        # Avgiften kan ha fastställts efter beslutet: räkna med dagens inställningar.
        from .store import get_store
        fil_ids = json.loads(beslut["omfattning"] or "{}").get("fil_ids", [])
        avg = get_avgift(conn, rakna_sidor(conn, get_store(), fil_ids))
    giltig = (stockholm_now() + timedelta(days=GILTIG_DAGAR)).strftime("%Y-%m-%d")
    extra = {
        "{{handlingar}}": ", ".join(v.get("beskrivning") or f"handling {v['id']}" for v in valda) or "–",
        "{{maskningsinfo}}": ("Vissa uppgifter är maskade. Beslutet med skälen och hur du överklagar finns "
                              + ("bland filerna." if med_lank(b, beslut) else "bland handlingarna.")
                              if beslut and beslut["typ"] == "DELVIS_AVSLAG" else ""),
        "{{avgift}}": avgift_rad(conn, avg, b.get("arende_nr")),
        "{{lank}}": LANK_HAR,
        "{{antal_ganger}}": ANTAL_TEXT[3],
        "{{giltig_till}}": giltig,
    }
    steg = leverans.leveranssteg(b.get("onskad_form"), leverans.beslut_ar_kanslig(conn, b["id"], beslut))
    if b.get("onskad_form") == "REKOMMENDERAT":
        mall, titel = "svar_rekommenderat", "Beslutet och handlingarna skickas med rekommenderat brev"
    elif steg == "LEGITIMATION":
        mall, titel = "svar_hamtas", "Du kan hämta det du begärde hos oss"
    elif beslut and beslut["typ"] == "AVSLAG":
        mall, titel = "svar_beslut_lank", "Beslut om din begäran"
    elif med_lank(b, beslut):
        mall, titel = "svar_lank", "Här är handlingarna du begärde"
    else:
        mall, titel = "svar_las_pa_stallet", "Du kan läsa det du begärde hos oss"
    text = svarsmall(conn, mall, b.get("arende_nr"), b, extra)
    text = re.sub(r"\n{3,}", "\n\n", text)  # tom rad där en uppgift inte behövs
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    # Rubriken i mallen blir ämnesraden. Brödtexten är resten.
    forsta, _, rest = text.partition("\n")
    return {"titel": titel, "amne": f"{forsta.strip() or titel} ({b.get('arende_nr') or ''})".replace(" ()", ""),
            "text": rest.strip()}


def skapa_lank(conn, begaran_id, beslut_id, user_id, max_antal=3):
    """Ny länk. Gamla länkar till samma begäran slutar gälla. Ingen commit."""
    if max_antal not in MAX_ANTAL:
        raise ValueError("Välj hur många gånger länken ska fungera: 1, 2 eller 3.")
    nu = stockholm_now()
    token = secrets.token_urlsafe(32)
    conn.execute("UPDATE utlamning_lank SET aterkallad_at = ? WHERE begaran_id = ? AND aterkallad_at IS NULL",
                 (nu.isoformat(), begaran_id))
    conn.execute("""INSERT INTO utlamning_lank (begaran_id, beslut_id, token, max_antal, skapad_at, skapad_av, giltig_till)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                 (begaran_id, beslut_id, token, max_antal, nu.isoformat(), str(user_id),
                  (nu + timedelta(days=GILTIG_DAGAR)).isoformat()))
    lid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    logg(conn, "ANVANDARE", "CREATE", "utlamning_lank", lid, aktor_id=str(user_id),
         efter=json.dumps({"begaran_id": begaran_id, "beslut_id": beslut_id, "max_antal": max_antal}))
    return token


def lank_hinder(conn, begaran_id, beslut=None):
    """Varför en länk inte får göras eller användas: en text, eller None när länk går bra. Sekretessbelagda uppgifter
    får aldrig lämnas ut med länk, och personen får bara länk när svaret skickas med länk (inte rekommenderat brev,
    hämtas eller läsa på plats). Bedömningen görs på nytt varje gång, så en länk spärras om begäran har blivit känslig."""
    b = conn.execute("SELECT * FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        return "Begäran finns inte."
    beslut = beslut or senaste_beslut(conn, begaran_id)
    kanslig = leverans.beslut_ar_kanslig(conn, begaran_id, beslut)
    if kanslig:
        return leverans.forklaring(kanslig)
    if not med_lank(dict(b), beslut):
        return ("Personen ska få svaret med rekommenderat brev, hämta det eller läsa på plats. "
                "Då görs ingen länk.")
    return None


def _status(r, nu=None):
    nu = nu or stockholm_now()
    if r["aterkallad_at"]:
        return "ATERKALLAD"
    if r["antal"] >= r["max_antal"]:
        return "SLUT"
    if r["giltig_till"] < nu.isoformat():
        return "UTGANGEN"
    return "GILTIG"


def lank_info(conn, token):
    """Länken med status (GILTIG, SLUT, UTGANGEN, ATERKALLAD), eller None."""
    if not token or len(token) > 100:
        return None
    r = conn.execute("""SELECT l.*, a.arende_nr, bs.typ AS beslut_typ FROM utlamning_lank l
                        JOIN begaran b ON b.id = l.begaran_id LEFT JOIN arende a ON a.id = b.arende_id
                        JOIN beslut bs ON bs.id = l.beslut_id WHERE l.token = ?""", (token,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["status"] = _status(r)
    if d["status"] == "GILTIG" and lank_hinder(conn, r["begaran_id"], conn.execute(
            "SELECT * FROM beslut WHERE id = ?", (r["beslut_id"],)).fetchone()):
        d["status"] = "SPARRAD"  # begäran har blivit känslig efter att länken gjordes
    d["kvar"] = max(0, r["max_antal"] - r["antal"])
    return d


def hamta(conn, store, token):
    """Personen hämtar. Räknar och loggar hämtningen. LookupError om länken inte går att använda."""
    info = lank_info(conn, token)
    if not info or info["status"] != "GILTIG":
        raise LookupError(info["status"] if info else "OKAND")
    nu = stockholm_now()
    with conn:
        cur = conn.execute("""UPDATE utlamning_lank SET antal = antal + 1, senast_hamtad_at = ?
                              WHERE id = ? AND antal < max_antal AND aterkallad_at IS NULL""", (nu.isoformat(), info["id"]))
        if cur.rowcount != 1:
            raise LookupError("SLUT")
        antal = info["antal"] + 1
        logg(conn, "EXTERN", "HAMTNING", "utlamning_lank", info["id"], kanal="lank",
             efter=json.dumps({"begaran_id": info["begaran_id"], "antal": antal, "max_antal": info["max_antal"]}))
        b = conn.execute("SELECT kalla_handling_id FROM begaran WHERE id = ?", (info["begaran_id"],)).fetchone()
        skapare = int(info["skapad_av"]) if (info["skapad_av"] or "").isdecimal() else None
        text = (f"Personen har hämtat handlingarna i {info['arende_nr'] or 'begäran'} "
                f"({antal} av {info['max_antal']} {'gång' if info['max_antal'] == 1 else 'gånger'}).")
        if skapare:  # den som skickade länken
            conn.execute("INSERT INTO notis (ts, roll, anvandare_id, handling_id, skal, lank) VALUES (?, '', ?, ?, ?, ?)",
                         (nu.isoformat(), skapare, b["kalla_handling_id"], text, f"/begaran/{info['begaran_id']}"))
        else:
            conn.execute("INSERT INTO notis (ts, roll, handling_id, skal, lank) VALUES (?, 'ADMIN', ?, ?, ?)",
                         (nu.isoformat(), b["kalla_handling_id"], text, f"/begaran/{info['begaran_id']}"))
    beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (info["beslut_id"],)).fetchone()
    namn = f"handlingar-{info['arende_nr'] or info['begaran_id']}.zip"
    return paket_zip(conn, store, beslut), namn


def lankar(conn, begaran_id):
    """Länkarna till en begäran, nyast först, för begärans sida."""
    ut = []
    for r in conn.execute("SELECT * FROM utlamning_lank WHERE begaran_id = ? ORDER BY id DESC", (begaran_id,)):
        d = dict(r)
        d["status"] = _status(r)
        if d["status"] == "GILTIG" and lank_hinder(conn, begaran_id):
            d["status"] = "SPARRAD"
        ut.append(d)
    return ut


def aterkalla(conn, begaran_id, user_id):
    with conn:
        n = conn.execute("UPDATE utlamning_lank SET aterkallad_at = ? WHERE begaran_id = ? AND aterkallad_at IS NULL",
                         (stockholm_now().isoformat(), begaran_id)).rowcount
        if n:
            logg(conn, "ANVANDARE", "UPDATE", "utlamning_lank", None, aktor_id=str(user_id),
                 efter=json.dumps({"begaran_id": begaran_id, "aterkallad": n}))
    return n


def _fyll_lank(text, url, max_antal, giltig):
    if LANK_HAR in text:
        text = text.replace(LANK_HAR, url)
    elif url not in text:
        text = text.rstrip() + f"\n\nHämta här: {url}"
    return text.replace(f"fungerar {ANTAL_TEXT[3]}", f"fungerar {ANTAL_TEXT[max_antal]}").replace(
        "{{giltig_till}}", giltig)


def skicka(conn, store, begaran_id, user, text, bas, max_antal=3, hall_oppet=False, epost=None):
    """Skicka svaret i ett steg.

    1. Skapa länken (om svaret har länk).
    2. Registrera svaret som upprättad handling i ärendet. Diariets kopia har inte länken.
    3. Skicka e-post om personen vill ha e-post och e-post är inställd.
    4. Markera begäran som expedierad.
    5. Avsluta ärendet, om ingen annan begäran i det är öppen och hall_oppet är falskt.

    epost: funktion (till, amne, text) som skickar. None betyder epost.skicka.
    Svar: dict med lank, epost_skickad, handling_id, arende_avslutat.
    """
    from . import epost as epost_mod
    epost = epost or epost_mod.skicka
    text = (text or "").strip()
    if not text:
        raise ValueError("Skriv svaret till personen.")
    if len(text) > 20000:
        raise ValueError("Svaret är för långt.")
    b = conn.execute("""SELECT b.*, a.arende_nr, a.status AS arende_status FROM begaran b
                        LEFT JOIN arende a ON a.id = b.arende_id WHERE b.id = ?""", (begaran_id,)).fetchone()
    if not b:
        raise LookupError("Begäran finns inte.")
    if b["status"] != "BESLUTAD":
        raise ValueError("Begäran kan skickas först när beslutet är fattat.")
    beslut = senaste_beslut(conn, begaran_id)
    b = dict(b)
    leverans.kontrollera_fullmakt(conn, begaran_id)
    kanslig = leverans.beslut_ar_kanslig(conn, begaran_id, beslut)
    leverans.kontrollera_form(b.get("onskad_form"), kanslig)  # sekretess: inte e-post eller länk
    # Rekommenderat brev och legitimationskontroll: svaret sparas nu, och begäran blir klar först när leveransen
    # är registrerad (leverans.rekommenderat_skickat, leverans.legitimation_kontrollerad).
    forbered = leverans.leveranssteg(b.get("onskad_form"), kanslig) is not None
    if forbered and b.get("svar_handling_id"):
        raise ValueError("Svaret är redan sparat. Registrera leveransen under Nästa steg.")
    nu = stockholm_now()
    user_id = str(user["id"])
    url = None
    giltig = (nu + timedelta(days=GILTIG_DAGAR)).strftime("%Y-%m-%d")
    if med_lank(b, beslut):
        token = skapa_lank(conn, begaran_id, beslut["id"], user["id"], max_antal)
        url = lank_url(bas, token)
        text = _fyll_lank(text, url, max_antal, giltig)
    diariet = text.replace(url, DOLD_LANK) if url else text
    rubrik, _, _ = diariet.partition("\n")
    till = _epost_adress(b.get("sokande_kontakt") or "")
    amne = f"Svar på din begäran ({b['arende_nr']})" if b["arende_nr"] else "Svar på din begäran"
    ska_mejla = (b.get("onskad_form") == "EPOST") and till and epost_mod.installd()
    try:
        # Svaret som handling i ärendet.
        pdf = pdf_fran_markdown(f"# {amne}\n\n{diariet}")
        sha = store.write(pdf)
        beskrivning = "Svar på begäran om allmän handling" + (" – med länk till handlingarna" if url else "")
        conn.execute("""INSERT INTO handling (riktning, allman_status, upprattad_at, beskrivning, arende_id, process_kod,
                            bevaras_till, mottagare, kanal, granskad_av, granskad_at)
                        VALUES ('UPPRATTAD', 'ALLMAN', ?, ?, ?, '9.9', ?, ?, ?, ?, ?)""",
                     (nu.isoformat(), beskrivning, b["arende_id"], nu.replace(year=nu.year + 7).strftime("%Y-%m-%d"),
                      b.get("sokande_kontakt") or b.get("sokande") or None,
                      "MEJL" if b.get("onskad_form") == "EPOST" else ("BREV" if b.get("onskad_form") in ("PAPPER", "REKOMMENDERAT") else "EGEN"),
                      user_id, nu.isoformat()))
        hid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("""INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at)
                        VALUES (?, ?, 'application/pdf', ?, 'svar.pdf', 'ORIGINAL', ?, ?)""",
                     (hid, sha, len(pdf), diariet, nu.isoformat()))
        fts_uppdatera(conn, hid, beskrivning)
        logg(conn, "ANVANDARE", "CREATE", "handling", hid, aktor_id=user_id,
             efter=json.dumps({"svar_pa_begaran": begaran_id, "med_lank": bool(url)}))
        if forbered:
            conn.execute("UPDATE begaran SET svar_handling_id = ? WHERE id = ?", (hid, begaran_id))
            logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=user_id,
                 efter=json.dumps({"svar_handling_id": hid, "status": "BESLUTAD"}))
        else:
            conn.execute("UPDATE begaran SET status = 'EXPEDIERAD', expedierad_at = ?, svar_handling_id = ? WHERE id = ?",
                         (nu.isoformat(), hid, begaran_id))
            logg(conn, "ANVANDARE", "UPDATE", "begaran", begaran_id, aktor_id=user_id,
                 efter=json.dumps({"status": "EXPEDIERAD", "svar_handling_id": hid}))
        epost_skickad = False
        if ska_mejla:
            epost(till, amne, text)  # fel här: inget sparas, registratorn ser felet och kan försöka igen
            epost_skickad = True
            conn.execute("UPDATE begaran SET svar_epost_at = ? WHERE id = ?", (nu.isoformat(), begaran_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    avslutat = False
    if not forbered and not hall_oppet and b["arende_id"] and b["arende_status"] != "AVSLUTAD" and not conn.execute(
            "SELECT 1 FROM begaran WHERE arende_id = ? AND status != 'EXPEDIERAD'", (b["arende_id"],)).fetchone():
        arende_avsluta(conn, b["arende_id"], "Svaret skickades. Ärendet avslutades automatiskt.",
                       aktor=("ANVANDARE", user_id))
        avslutat = True
    return {"lank": url, "epost_skickad": epost_skickad, "handling_id": hid, "arende_avslutat": avslutat,
            "forberett": forbered}


def svar_att_skicka_sjalv(conn, begaran_id):
    """Svaret med den riktiga länken, när det inte gick iväg med e-post. None om det inte behövs."""
    b = conn.execute("SELECT svar_handling_id, svar_epost_at, sokande_kontakt, onskad_form FROM begaran WHERE id = ?",
                     (begaran_id,)).fetchone()
    if not b or not b["svar_handling_id"] or b["svar_epost_at"]:
        return None
    f = conn.execute("SELECT extraherad_text FROM fil WHERE handling_id = ? ORDER BY id LIMIT 1",
                     (b["svar_handling_id"],)).fetchone()
    if not f:
        return None
    text = f["extraherad_text"] or ""
    lank = next((x for x in lankar(conn, begaran_id) if x["status"] == "GILTIG"), None)
    if DOLD_LANK in text and not lank:
        return None
    return {"text": text, "token": lank["token"] if lank else None, "till": _epost_adress(b["sokande_kontakt"] or ""),
            "papper": b["onskad_form"] in ("PAPPER", "REKOMMENDERAT")}
