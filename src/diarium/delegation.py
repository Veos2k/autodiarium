"""Delegationsbeslut: vem som får besluta om maskning och avslag.

Registratorn gör ett utkast i Inställningar och laddar ner det som PDF. Styrelsen och de namngivna
personerna skriver under. Registratorn skannar beslutet och registrerar det i diariet. Först då får
personerna besluta. Ett nytt registrerat beslut ersätter det gamla. AI:n kan aldrig få delegation.

Rätten tas bort på samma sätt, med ett beslut om återkallelse (typ ATERKALLELSE). Registratorn väljer Avregistrera vid
personen, laddar ner beslutet, Styrelsen skriver under och beslutet registreras. Först då förlorar personen rätten.
"""
import hashlib
import json

from .db import logg
from .service import (stockholm_now, arende_skapa, handling_koppla, berakna_bevaras_till,
                      fts_uppdatera, pdf_fran_markdown)

ROLLER_MED_BESLUTSRATT = ("SYSADMIN", "ADMIN", "BESLUTSFATTARE")
ROLLNAMN = {"SYSADMIN": "systemadministratör", "ADMIN": "registrator", "BESLUTSFATTARE": "beslutsfattare"}
FILTYPER = {"application/pdf", "image/jpeg", "image/png"}

# Samma lagstöd i delegationsbeslutet och i beslutet om återkallelse. Paragraferna kommer från lagwikin (wiki/).
LAGSTOD = """Offentlighetsprincipen betyder att var och en har rätt att ta del av allmänna handlingar. Den gäller också hos enskilda huvudmän inom skolväsendet. Ett beslut att maska eller avslå kan överklagas. Därför ska det fattas av någon som har rätt att besluta. Beslutet stöder sig på:

- Tryckfrihetsförordningen (1949:105) 2 kap.: vad som är en allmän handling och rätten att ta del av den.
- Offentlighets- och sekretesslagen (2009:400) 2 kap. 3 a §: offentlighetsprincipen gäller också hos enskilda huvudmän, som då jämställs med en myndighet.
- Offentlighets- och sekretesslagen 6 kap. 3 §, 7 § och 8 §: vem som prövar en begäran, att ett avslag eller ett utlämnande med förbehåll kan överklagas, och att det överklagas till kammarrätten. Enligt 11 § gäller förvaltningslagen för överklagandet.
- Offentlighets- och sekretesslagen 23 kap. (sekretess i utbildningsverksamhet) och 21 kap. (bland annat hälsa och skyddade adresser): sekretessbestämmelser som kan vara skäl att maska eller avslå.
- Skollagen (2010:800) 29 kap. 16–16 f §§: särskilda regler för enskilda huvudmän.

[kontrollera med jurist]"""


def kan_besluta(roll, far_besluta):
    """Rätten att besluta om maskning och avslag kommer bara från ett registrerat delegationsbeslut."""
    return roll in ROLLER_MED_BESLUTSRATT and bool(far_besluta)


def _rad(r):
    if not r:
        return None
    d = dict(r)
    d["personer"] = json.loads(d["personer"] or "[]")
    return d


def galler(conn):
    """Det delegationsbeslut som gäller nu, eller None."""
    return _rad(conn.execute("SELECT * FROM delegation WHERE typ = 'DELEGATION' AND status = 'GALLER' ORDER BY id DESC LIMIT 1").fetchone())


def utkast(conn):
    """Utkastet som väntar på underskrift, eller None."""
    return _rad(conn.execute("SELECT * FROM delegation WHERE typ = 'DELEGATION' AND status = 'UTKAST' ORDER BY id DESC LIMIT 1").fetchone())


def personer_med_ratt(conn):
    """Aktiva användare som får besluta nu (namn och roll)."""
    return [dict(r) for r in conn.execute(
        "SELECT id, namn, roll FROM anvandare WHERE aktiv = 1 AND far_besluta = 1 "
        "AND roll IN ('SYSADMIN', 'ADMIN', 'BESLUTSFATTARE') ORDER BY namn")]


def skapa_utkast(conn, person_ids, galler_fran, user):
    """Nytt utkast. Ersätter ett tidigare utkast som inte har registrerats. Returnerar id."""
    ids = sorted({int(x) for x in person_ids if str(x).isdigit()})
    if not ids:
        raise ValueError("Välj minst en person som ska få besluta.")
    rader = conn.execute(
        f"SELECT id, namn, roll FROM anvandare WHERE aktiv = 1 AND id IN ({','.join('?' * len(ids))})", ids).fetchall()
    if len(rader) != len(ids):
        raise ValueError("En av personerna finns inte eller är avstängd.")
    if any(r["roll"] not in ROLLER_MED_BESLUTSRATT for r in rader):
        raise ValueError("En revisor kan inte få rätt att besluta.")
    galler_fran = (galler_fran or "").strip() or None
    if galler_fran and len(galler_fran) != 10:
        raise ValueError("Skriv datumet som ÅÅÅÅ-MM-DD.")
    personer = [{"id": r["id"], "namn": r["namn"], "roll": r["roll"]} for r in rader]
    with conn:
        for gammalt in conn.execute("SELECT id FROM delegation WHERE typ = 'DELEGATION' AND status = 'UTKAST'").fetchall():
            conn.execute("UPDATE delegation SET status = 'BORTTAGET' WHERE id = ?", (gammalt["id"],))
        cur = conn.execute(
            "INSERT INTO delegation (status, personer, galler_fran, skapad_av, skapad_at) VALUES ('UTKAST', ?, ?, ?, ?)",
            (json.dumps(personer, ensure_ascii=False), galler_fran, str(user["id"]), stockholm_now().isoformat()))
        did = cur.lastrowid
        logg(conn, "ANVANDARE", "CREATE", "delegation", did, aktor_id=str(user["id"]),
             efter=json.dumps({"personer": [p["namn"] for p in personer], "galler_fran": galler_fran}, ensure_ascii=False))
    return did


def ta_bort_utkast(conn, did, user, typ="DELEGATION"):
    with conn:
        n = conn.execute("UPDATE delegation SET status = 'BORTTAGET' WHERE id = ? AND typ = ? AND status = 'UTKAST'",
                         (did, typ)).rowcount
        if not n:
            raise LookupError("Utkastet finns inte.")
        logg(conn, "ANVANDARE", "UPDATE", "delegation", did, aktor_id=str(user["id"]), efter='{"status": "BORTTAGET"}')


def kontrollkod(d):
    return f"{'A' if d.get('typ') == 'ATERKALLELSE' else 'D'}{d['id']}-" + hashlib.sha256(f"{d['id']}|{d['skapad_at']}|{d['personer']}".encode()).hexdigest()[:6].upper()


def utkast_text(conn, d):
    """Beslutets text (markdown till PDF). Juridiken ska granskas av jurist innan den används."""
    s = {r["nyckel"]: r["varde"] for r in conn.execute("SELECT nyckel, varde FROM installning")}
    huvudman = s.get("huvudman_namn") or "Huvudmannen"
    orgnr = f" (org.nr {s['huvudman_orgnr']})" if s.get("huvudman_orgnr") else ""
    galler_fran = d.get("galler_fran") or "den dag beslutet skrivs under"
    personer = "\n".join(f"- {p['namn']}, {ROLLNAMN.get(p['roll'], p['roll'])}" for p in d["personer"])
    underskrifter = "\n\n".join(f"______________________________\n{p['namn']}" for p in d["personer"])
    return f"""# Delegationsbeslut

{huvudman}{orgnr}

Kontrollkod: {kontrollkod(d)}

## Beslut
Styrelsen för {huvudman} beslutar att personerna nedan får pröva en begäran om att ta del av allmänna handlingar och i huvudmannens namn besluta att

1. lämna ut handlingen,
2. lämna ut handlingen med maskning (delvis avslag),
3. avslå begäran.

Beslutet gäller från {galler_fran} tills styrelsen fattar ett nytt delegationsbeslut. Det ersätter tidigare delegationsbeslut om samma sak.

## Personer som får besluta
{personer}

## Villkor
- Den som är jävig får inte besluta.
- Den som har delegation får lämna över ett ärende till styrelsen om frågan är principiellt viktig.
- Beslut som fattas med stöd av delegationen anmäls till styrelsen.
- AI-stödet i diariet får inte fatta beslut och har ingen delegation.

## Lagstöd
{LAGSTOD}

## Underskrift av styrelsen
Ort och datum: ______________________________

______________________________
Ordförande

______________________________
Ledamot

## Underskrift av personerna som får besluta
Jag har tagit del av delegationen.

{underskrifter}

## Så registreras beslutet
Skanna det underskrivna beslutet. Registrera det i Diariet under Inställningar, Vem får besluta. Först då får personerna besluta i Diariet.
"""


def _arendenr_gallande(conn):
    """Ärendenumret för delegationsbeslutet som gäller nu, eller None."""
    g = galler(conn)
    r = g and g["handling_id"] and conn.execute(
        "SELECT a.arende_nr FROM handling h JOIN arende a ON a.id = h.arende_id WHERE h.id = ?", (g["handling_id"],)).fetchone()
    return r[0] if r else None


def aterkallelse_text(conn, d):
    """Beslut om återkallelse (markdown till PDF). Styrelsens underskrift räcker. Juridiken ska granskas av jurist."""
    s = {r["nyckel"]: r["varde"] for r in conn.execute("SELECT nyckel, varde FROM installning")}
    huvudman = s.get("huvudman_namn") or "Huvudmannen"
    orgnr = f" (org.nr {s['huvudman_orgnr']})" if s.get("huvudman_orgnr") else ""
    personer = "\n".join(f"- {p['namn']}, {ROLLNAMN.get(p['roll'], p['roll'])}" for p in d["personer"])
    nr = _arendenr_gallande(conn)
    tidigare = f" Beslutet ändrar delegationsbeslutet i ärende {nr}." if nr else ""
    return f"""# Beslut om återkallelse av delegation

{huvudman}{orgnr}

Kontrollkod: {kontrollkod(d)}

## Beslut
Styrelsen för {huvudman} beslutar att återkalla rätten för personerna nedan att pröva en begäran om att ta del av allmänna handlingar och i huvudmannens namn besluta om utlämnande, maskning och avslag.{tidigare}

Beslutet gäller från den dag det registreras i diariet. Från den dagen får personerna inte längre besluta. Alla andra som har delegation behåller den.

## Personer som förlorar rätten att besluta
{personer}

## Delgivning
Personerna ska få veta att rätten är återkallad. Beslutet gäller med styrelsens underskrifter, även om personerna inte skriver under.

## Lagstöd
{LAGSTOD}

## Underskrift av styrelsen
Ort och datum: ______________________________

______________________________
Ordförande

______________________________
Ledamot

## Så registreras beslutet
Skanna det underskrivna beslutet. Registrera det i Diariet under Inställningar, Vem får besluta. Först då förlorar personerna rätten att besluta i Diariet.
"""


def utkast_pdf(conn, did, typ="DELEGATION"):
    """PDF för underskrift. Kom ihåg utskriftens kontrollsumma: den ska inte kunna registreras osignerad."""
    d = _rad(conn.execute("SELECT * FROM delegation WHERE id = ? AND typ = ? AND status = 'UTKAST'", (did, typ)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    data = pdf_fran_markdown(aterkallelse_text(conn, d) if typ == "ATERKALLELSE" else utkast_text(conn, d))
    with conn:
        conn.execute("UPDATE delegation SET utkast_sha = ? WHERE id = ?", (hashlib.sha256(data).hexdigest(), did))
    return data


def _ta_emot(conn, store, d, data, filnamn, mime, user, bekraftar, beskrivning, arende_rubrik, standardnamn):
    """Kontrollerna är lika för delegation och återkallelse. Sparar skanningen som en upprättad handling i ett nytt
    ärende. Returnerar (handling-id, ärende-id, tidpunkt)."""
    from .intake import ingest
    if not bekraftar:
        raise ValueError("Bekräfta att beslutet är underskrivet." if d["typ"] == "ATERKALLELSE" else
                         "Bekräfta att beslutet är underskrivet av styrelsen och av personerna.")
    if not data:
        raise ValueError("Välj filen med det skannade beslutet.")
    if mime not in FILTYPER:
        raise ValueError("Filen ska vara en PDF eller en bild (JPG eller PNG).")
    if d.get("utkast_sha") and hashlib.sha256(data).hexdigest() == d["utkast_sha"]:
        raise ValueError("Det här är utkastet utan underskrifter. Skriv ut det, låt styrelsen skriva under, och skanna det.")
    nu = stockholm_now()
    aktor = ("ANVANDARE", str(user["id"]))
    hid = ingest(conn, store, data, filnamn or standardnamn, mime, aktor=aktor)
    aid = arende_skapa(conn, arende_rubrik, aktor=aktor)
    handling_koppla(conn, hid, aid, aktor=aktor)
    with conn:
        conn.execute("""UPDATE handling SET riktning = 'UPPRATTAD', allman_status = 'ALLMAN', kanal = 'EGEN',
            inkom_at = NULL, upprattad_at = ?, avsandare = 'Styrelsen', beskrivning = ?, process_kod = '9.9',
            bevaras_till = ?, granskad_av = ?, granskad_at = ? WHERE id = ?""",
            (nu.isoformat(), beskrivning, berakna_bevaras_till(conn, "9.9", nu.isoformat()),
             str(user["id"]), nu.isoformat(), hid))
        fts_uppdatera(conn, hid, beskrivning)
    return hid, aid, nu


def registrera(conn, store, did, data, filnamn, mime, user, bekraftar):
    """Registrera det underskrivna beslutet i diariet. Personerna i beslutet får besluta, alla andra förlorar rätten.
    Returnerar handlingens id."""
    d = _rad(conn.execute("SELECT * FROM delegation WHERE id = ? AND typ = 'DELEGATION' AND status = 'UTKAST'", (did,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    namn = ", ".join(p["namn"] for p in d["personer"])
    hid, aid, nu = _ta_emot(conn, store, d, data, filnamn, mime, user, bekraftar,
                            "Delegationsbeslut – beslut om maskning och avslag", "Delegationsbeslut om allmänna handlingar",
                            "delegationsbeslut.pdf")
    tidigare = galler(conn)
    with conn:
        if tidigare:
            conn.execute("UPDATE delegation SET status = 'UPPHORD' WHERE id = ?", (tidigare["id"],))
        arende_nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
        ref = f"i ärende {arende_nr}"
        conn.execute("UPDATE delegation SET status = 'GALLER', handling_id = ?, registrerad_av = ?, registrerad_at = ? "
                     "WHERE id = ?", (hid, str(user["id"]), nu.isoformat(), did))
        ids = [p["id"] for p in d["personer"]]
        fore = {r["id"]: r["far_besluta"] for r in conn.execute("SELECT id, far_besluta FROM anvandare")}
        conn.execute("UPDATE anvandare SET far_besluta = 0 WHERE far_besluta = 1")
        conn.execute(f"UPDATE anvandare SET far_besluta = 1, delegation_ref = ? WHERE id IN ({','.join('?' * len(ids))}) "
                     "AND roll IN ('SYSADMIN', 'ADMIN', 'BESLUTSFATTARE') AND aktiv = 1", [ref] + ids)
        logg(conn, "ANVANDARE", "UPDATE", "delegation", did, aktor_id=str(user["id"]),
             efter=json.dumps({"status": "GALLER", "handling_id": hid, "personer": [p["namn"] for p in d["personer"]],
                               "ersatter": tidigare["id"] if tidigare else None}, ensure_ascii=False))
        for aid_, var in fore.items():
            ny = 1 if aid_ in ids else 0
            if var != ny:
                logg(conn, "ANVANDARE", "UPDATE", "anvandare", aid_, aktor_id=str(user["id"]),
                     fore=json.dumps({"far_besluta": var}), efter=json.dumps({"far_besluta": ny, "delegation_ref": ref}))
        # Alla andra som arbetar med diariet får veta att beslutsrätten har ändrats.
        for r in conn.execute("SELECT id, roll FROM anvandare WHERE aktiv = 1 AND id != ?", (user["id"],)).fetchall():
            conn.execute("INSERT INTO notis (ts, roll, anvandare_id, handling_id, skal, lank) VALUES (?, ?, ?, ?, ?, ?)",
                         (nu.isoformat(), r["roll"], r["id"], hid,
                          f"{user['namn']} har registrerat ett nytt delegationsbeslut. Nu får de här besluta om maskning och avslag: {namn}.",
                          f"/handlingar/{hid}"))
    return hid


def aterkallelse_utkast(conn):
    """Utkastet till återkallelse som väntar på underskrift, eller None."""
    return _rad(conn.execute("SELECT * FROM delegation WHERE typ = 'ATERKALLELSE' AND status = 'UTKAST' ORDER BY id DESC LIMIT 1").fetchone())


def aterkallelse_lagg_till(conn, person_id, user):
    """Avregistrera: lägg personen i utkastet till återkallelse, eller börja ett nytt utkast. Rätten ligger kvar tills
    det underskrivna beslutet är registrerat. Bara den som har rätten nu kan läggas till. Returnerar utkastets id."""
    r = conn.execute("SELECT id, namn, roll FROM anvandare WHERE id = ? AND aktiv = 1 AND far_besluta = 1 "
                     "AND roll IN ('SYSADMIN', 'ADMIN', 'BESLUTSFATTARE')", (person_id,)).fetchone()
    if not r:
        raise ValueError("Personen får inte besluta nu, så det finns ingen rätt att återkalla.")
    ny = {"id": r["id"], "namn": r["namn"], "roll": r["roll"]}
    d = aterkallelse_utkast(conn)
    with conn:
        if d:
            if any(p["id"] == ny["id"] for p in d["personer"]):
                return d["id"]
            personer = sorted(d["personer"] + [ny], key=lambda p: p["namn"])
            # Beslutet ändras: kontrollkoden ändras och PDF:en måste hämtas på nytt.
            conn.execute("UPDATE delegation SET personer = ?, utkast_sha = NULL WHERE id = ?",
                         (json.dumps(personer, ensure_ascii=False), d["id"]))
            did = d["id"]
        else:
            personer = [ny]
            did = conn.execute(
                "INSERT INTO delegation (typ, status, personer, skapad_av, skapad_at) VALUES ('ATERKALLELSE', 'UTKAST', ?, ?, ?)",
                (json.dumps(personer, ensure_ascii=False), str(user["id"]), stockholm_now().isoformat())).lastrowid
        logg(conn, "ANVANDARE", "UPDATE" if d else "CREATE", "delegation", did, aktor_id=str(user["id"]),
             efter=json.dumps({"typ": "ATERKALLELSE", "personer": [p["namn"] for p in personer]}, ensure_ascii=False))
    return did


def registrera_aterkallelse(conn, store, did, data, filnamn, mime, user, bekraftar):
    """Registrera det underskrivna beslutet om återkallelse. Personerna i beslutet förlorar rätten att besluta,
    alla andra behåller den. Returnerar handlingens id."""
    d = _rad(conn.execute("SELECT * FROM delegation WHERE id = ? AND typ = 'ATERKALLELSE' AND status = 'UTKAST'", (did,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    namn = ", ".join(p["namn"] for p in d["personer"])
    rubrik = f"Återkallelse av delegation – {namn}"
    if len(rubrik) > 80:
        rubrik = f"Återkallelse av delegation – {len(d['personer'])} personer"
    hid, aid, nu = _ta_emot(conn, store, d, data, filnamn, mime, user, bekraftar,
                            "Beslut om återkallelse av delegation – maskning och avslag", rubrik, "aterkallelse.pdf")
    ids = [p["id"] for p in d["personer"]]
    with conn:
        arende_nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
        conn.execute("UPDATE delegation SET status = 'REGISTRERAD', handling_id = ?, registrerad_av = ?, registrerad_at = ? "
                     "WHERE id = ?", (hid, str(user["id"]), nu.isoformat(), did))
        logg(conn, "ANVANDARE", "UPDATE", "delegation", did, aktor_id=str(user["id"]),
             efter=json.dumps({"typ": "ATERKALLELSE", "status": "REGISTRERAD", "handling_id": hid, "arende": arende_nr,
                               "personer": [p["namn"] for p in d["personer"]]}, ensure_ascii=False))
        for r in conn.execute(f"SELECT id, far_besluta, delegation_ref FROM anvandare WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall():
            if r["far_besluta"]:
                conn.execute("UPDATE anvandare SET far_besluta = 0 WHERE id = ?", (r["id"],))
                logg(conn, "ANVANDARE", "UPDATE", "anvandare", r["id"], aktor_id=str(user["id"]),
                     fore=json.dumps({"far_besluta": 1, "delegation_ref": r["delegation_ref"]}),
                     efter=json.dumps({"far_besluta": 0, "delegation_ref": r["delegation_ref"], "aterkallelse": f"i ärende {arende_nr}"}))
        for r in conn.execute("SELECT id, roll FROM anvandare WHERE aktiv = 1 AND id != ?", (user["id"],)).fetchall():
            conn.execute("INSERT INTO notis (ts, roll, anvandare_id, handling_id, skal, lank) VALUES (?, ?, ?, ?, ?, ?)",
                         (nu.isoformat(), r["roll"], r["id"], hid,
                          f"{user['namn']} har registrerat ett beslut om återkallelse. Nu får de här inte längre besluta om maskning och avslag: {namn}.",
                          f"/handlingar/{hid}"))
    return hid
