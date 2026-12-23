"""Delegationsbeslut: vem som får besluta om maskning och avslag.

Registratorn gör ett utkast i Inställningar och laddar ner det som PDF. Styrelsen och de namngivna
personerna skriver under. Registratorn skannar beslutet och registrerar det i diariet. Först då får
personerna besluta. Ett nytt registrerat beslut ersätter det gamla. AI:n kan aldrig få delegation. Har beslutet ett
datum ("gäller från") efter registreringen väntar det (VANTAR) till den dagen, och det förra beslutet gäller till dess.

Rätten tas bort på samma sätt, med ett beslut om återkallelse (typ ATERKALLELSE). Registratorn väljer Avregistrera vid
personen, laddar ner beslutet, Styrelsen skriver under och beslutet registreras. Först då förlorar personen rätten.
"""
import hashlib
import json
import re
from datetime import date, datetime

from .db import logg
from .service import stockholm_now, berakna_bevaras_till, fts_uppdatera, pdf_fran_markdown

# Process och typ i informationshanteringsplanen: delegationsbeslut bevaras för alltid (K2, 2026-12-06).
DELEGATION_PROC = "1.1"
STYRTYP = "Delegationsordning och delegationsbeslut"

ROLLER_MED_BESLUTSRATT = ("SYSADMIN", "ADMIN", "BESLUTSFATTARE")
ROLLNAMN = {"SYSADMIN": "systemadmin", "ADMIN": "registrator", "BESLUTSFATTARE": "beslutsfattare"}
TYPNAMN = {"DELEGATION": "delegationsbeslut", "ATERKALLELSE": "beslut om återkallelse"}
TITEL = {"DELEGATION": "Delegationsbeslut", "ATERKALLELSE": "Beslut om återkallelse av delegation"}
NOTIS_DAGAR = 90  # så länge visas beskedet om ett borttaget utkast i Inställningar
FILTYPER = {"application/pdf", "image/jpeg", "image/png"}

# Samma lagstöd i delegationsbeslutet och i beslutet om återkallelse. Paragraferna kommer från lagwikin (wiki/).
LAGSTOD = """Offentlighetsprincipen betyder att var och en har rätt att ta del av allmänna handlingar. Den gäller också hos enskilda huvudmän inom skolväsendet. Ett beslut att maska eller avslå kan överklagas. Därför ska det fattas av någon som har rätt att besluta. Beslutet stöder sig på:

- Tryckfrihetsförordningen (1949:105) 2 kap.: vad som är en allmän handling och rätten att ta del av den.
- Offentlighets- och sekretesslagen (2009:400) 2 kap. 3 a §: offentlighetsprincipen gäller också hos enskilda huvudmän, som då jämställs med en myndighet.
- Offentlighets- och sekretesslagen 6 kap. 3 §, 7 § och 8 §: vem som prövar en begäran, att ett avslag eller ett utlämnande med förbehåll kan överklagas, och att det överklagas till kammarrätten. Enligt 11 § gäller förvaltningslagen för överklagandet.
- Offentlighets- och sekretesslagen 23 kap. (sekretess i utbildningsverksamhet) och 21 kap. (bland annat hälsa och skyddade adresser): sekretessbestämmelser som kan vara skäl att maska eller avslå.
- Skollagen (2010:800) 29 kap. 16–16 f §§: särskilda regler för enskilda huvudmän."""


def kan_besluta(roll, far_besluta):
    """Rätten att besluta om maskning och avslag kommer bara från ett registrerat delegationsbeslut."""
    return roll in ROLLER_MED_BESLUTSRATT and bool(far_besluta)


def _beslutsroll(conn, rad):
    """Den av kontots roller som hör till ROLLER_MED_BESLUTSRATT, annars None. Alla roller räknas
    (granskningen 2026-12-17, M3)."""
    from .auth import anvandarens_roller
    roller = anvandarens_roller(conn, rad["id"], rad["roll"])
    return next((r for r in roller if r in ROLLER_MED_BESLUTSRATT), None)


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
    ut = []
    for r in conn.execute("SELECT id, namn, roll FROM anvandare WHERE aktiv = 1 AND far_besluta = 1 ORDER BY namn"):
        roll = _beslutsroll(conn, r)
        if roll:
            ut.append({"id": r["id"], "namn": r["namn"], "roll": roll})
    return ut


def skapa_utkast(conn, person_ids, galler_fran, user):
    """Nytt utkast. Ersätter ett tidigare utkast som inte har registrerats. Returnerar id."""
    ids = sorted({int(x) for x in person_ids if re.fullmatch(r"[0-9]{1,9}", str(x))})
    if not ids:
        raise ValueError("Välj minst en person som ska få besluta.")
    rader = conn.execute(
        f"SELECT id, namn, roll FROM anvandare WHERE aktiv = 1 AND id IN ({','.join('?' * len(ids))})", ids).fetchall()
    if len(rader) != len(ids):
        raise ValueError("En av personerna finns inte eller är avstängd.")
    personer = []
    for r in rader:
        roll = _beslutsroll(conn, r)
        if not roll:
            raise ValueError("En revisor kan inte få rätt att besluta.")
        personer.append({"id": r["id"], "namn": r["namn"], "roll": roll})
    galler_fran = (galler_fran or "").strip() or None
    if galler_fran:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", galler_fran):
                raise ValueError
            galler_fran = date.fromisoformat(galler_fran).isoformat()
        except ValueError:
            raise ValueError("Skriv datumet som ÅÅÅÅ-MM-DD, till exempel 2027-01-15. Datumet måste finnas i kalendern.")
    with conn:
        for gammalt in conn.execute("SELECT id FROM delegation WHERE typ = 'DELEGATION' AND status = 'UTKAST'").fetchall():
            conn.execute("UPDATE delegation SET status = 'BORTTAGET' WHERE id = ?", (gammalt["id"],))
            logg(conn, "ANVANDARE", "UPDATE", "delegation", gammalt["id"], aktor_id=str(user["id"]),
                 fore='{"status": "UTKAST"}', efter='{"status": "BORTTAGET"}', orsak="ersatt av nytt utkast")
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
        logg(conn, "ANVANDARE", "UPDATE", "delegation", did, aktor_id=str(user["id"]),
             fore='{"status": "UTKAST"}', efter='{"status": "BORTTAGET"}')


def kontrollkod(d):
    """Kod som skrivs på beslutet och i sidfoten på varje sida. Den hör till utkastet och ändras när personerna ändras.
    Personerna räknas som JSON (inte som Pythons textform), så koden är densamma oavsett version och oavsett om raden är läst
    med _rad eller rakt från databasen."""
    p = d["personer"]
    p = json.loads(p) if isinstance(p, str) else p
    underlag = f"{d['id']}|{d['skapad_at']}|{json.dumps(p, sort_keys=True, ensure_ascii=False)}"
    return f"{'A' if d.get('typ') == 'ATERKALLELSE' else 'D'}{d['id']}-" + hashlib.sha256(underlag.encode()).hexdigest()[:6].upper()


def utkast_text(conn, d):
    """Beslutets text (markdown till PDF). Juridiken står i docs/juridik/kontrollista.md."""
    s = {r["nyckel"]: r["varde"] for r in conn.execute("SELECT nyckel, varde FROM installning")}
    huvudman = s.get("huvudman_namn") or "Huvudman"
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


def _handlingsnr_gallande(conn):
    """Handlingsnumret för delegationsbeslutet som gäller nu, eller None."""
    g = galler(conn)
    return g["handling_id"] if g and g["handling_id"] else None


def aterkallelse_text(conn, d):
    """Beslut om återkallelse (markdown till PDF). Styrelsens underskrift räcker. Juridiken står i docs/juridik/kontrollista.md."""
    s = {r["nyckel"]: r["varde"] for r in conn.execute("SELECT nyckel, varde FROM installning")}
    huvudman = s.get("huvudman_namn") or "Huvudman"
    orgnr = f" (org.nr {s['huvudman_orgnr']})" if s.get("huvudman_orgnr") else ""
    personer = "\n".join(f"- {p['namn']}, {ROLLNAMN.get(p['roll'], p['roll'])}" for p in d["personer"])
    nr = _handlingsnr_gallande(conn)
    tidigare = f" Beslutet ändrar delegationsbeslutet, handling {nr}." if nr else ""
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
    text = aterkallelse_text(conn, d) if typ == "ATERKALLELSE" else utkast_text(conn, d)
    data = pdf_fran_markdown(text, sidfot=f"{TITEL[typ]} · Kontrollkod {kontrollkod(d)}")
    with conn:
        conn.execute("UPDATE delegation SET utkast_sha = ? WHERE id = ?", (hashlib.sha256(data).hexdigest(), did))
    return data


def _ta_emot(conn, store, d, data, filnamn, mime, user, bekraftar, beskrivning, standardnamn):
    """Kontrollerna är lika för delegation och återkallelse. Sparar skanningen som en upprättad, fri handling.
    Returnerar (handling-id, tidpunkt)."""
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
    with conn:
        conn.execute("""UPDATE handling SET riktning = 'UPPRATTAD', allman_status = 'ALLMAN', kanal = 'EGEN',
            inkom_at = NULL, upprattad_at = ?, avsandare = 'Styrelsen', beskrivning = ?, process_kod = ?,
            handlingstyp = ?, bevaras_till = ?, granskad_av = ?, granskad_at = ? WHERE id = ?""",
            (nu.isoformat(), beskrivning, DELEGATION_PROC, STYRTYP,
             berakna_bevaras_till(conn, DELEGATION_PROC, nu.isoformat(), STYRTYP),
             user["namn"], nu.isoformat(), hid))
        fts_uppdatera(conn, hid, beskrivning)
    return hid, nu


def _ta_bort_inaktuella(conn, did, hid, user, nu):
    """Ett beslut har registrerats: alla andra väntande utkast (båda typerna) är gjorda mot ett läge som inte längre gäller.
    De tas bort, loggas och den som gjorde utkastet får en notis. Anropas i samma transaktion som registreringen."""
    orsak = f"ersatt av beslut, handling {hid}"
    ref = f"handling {hid}"
    for d in conn.execute("SELECT * FROM delegation WHERE status = 'UTKAST' AND id != ? ORDER BY id", (did,)).fetchall():
        d = _rad(d)
        conn.execute("UPDATE delegation SET status = 'BORTTAGET', borttagen_at = ?, ersatt_i_arende = ? WHERE id = ?",
                     (nu.isoformat(), ref, d["id"]))
        logg(conn, "ANVANDARE", "UPDATE", "delegation", d["id"], aktor_id=str(user["id"]),
             fore=json.dumps({"status": "UTKAST"}), efter=json.dumps({"status": "BORTTAGET", "typ": d["typ"]}), orsak=orsak)
        skapare = conn.execute("SELECT id, roll FROM anvandare WHERE id = ? AND aktiv = 1", (d["skapad_av"],)).fetchone() \
            if str(d["skapad_av"] or "").isdecimal() else None
        if skapare:
            conn.execute("INSERT INTO notis (ts, roll, anvandare_id, handling_id, skal, lank) VALUES (?, ?, ?, ?, ?, ?)",
                         (nu.isoformat(), skapare["roll"], skapare["id"], hid,
                          f"Ditt utkast till {TYPNAMN[d['typ']]} ({kontrollkod(d)}) togs bort eftersom ett nytt beslut registrerades "
                          f"({ref}). Gör ett nytt om det behövs.", "/installningar#beslutsratt"))


def avbrutna_utkast(conn):
    """Utkast som diariet tog bort när ett beslut registrerades, för beskedet i Inställningar: det senaste av varje typ,
    om inget nyare utkast av samma typ finns och beskedet inte är äldre än NOTIS_DAGAR dagar."""
    ut = []
    for typ in TYPNAMN:
        d = _rad(conn.execute("SELECT * FROM delegation WHERE typ = ? ORDER BY id DESC LIMIT 1", (typ,)).fetchone())
        if not (d and d["status"] == "BORTTAGET" and d.get("ersatt_i_arende") and d.get("borttagen_at")):
            continue
        try:
            gammalt = (stockholm_now() - datetime.fromisoformat(d["borttagen_at"])).days > NOTIS_DAGAR
        except ValueError:
            gammalt = True
        if not gammalt:
            d["kod"] = kontrollkod(d)
            d["typnamn"] = TYPNAMN[typ]
            ref = d.get("ersatt_i_arende", "")
            if ref and re.fullmatch(r"[0-9]{4}-[0-9]{4}", ref):
                d["ref_text"] = f"i ärende {ref}"
            elif ref:
                d["ref_text"] = f"({ref})"
            else:
                d["ref_text"] = ""
            ut.append(d)
    return ut


def registrera(conn, store, did, data, filnamn, mime, user, bekraftar):
    """Registrera det underskrivna beslutet i diariet. Personerna i beslutet får besluta, alla andra förlorar rätten.
    Har beslutet ett datum efter i dag väntar det (status VANTAR): det förra beslutet gäller till dess, och
    aktivera_vantande sätter det nya i kraft den dagen (säkerhetsgranskningen pass 03, punkt 11 och 12).
    Returnerar handlingens id."""
    d = _rad(conn.execute("SELECT * FROM delegation WHERE id = ? AND typ = 'DELEGATION' AND status = 'UTKAST'", (did,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    ids = [p["id"] for p in d["personer"]]
    # Personer som har bytt roll eller stängts av sedan utkastet gjordes får ingen rätt. Får ingen i beslutet rätten
    # skulle ett beslut som "gäller" lämna ingen kvar som får besluta: då registreras inget.
    from .auth import roller_villkor
    villkor, params = roller_villkor("u", ROLLER_MED_BESLUTSRATT)
    kan = {r["id"] for r in conn.execute(
        f"SELECT u.id FROM anvandare u WHERE u.aktiv = 1 AND {villkor} "
        f"AND u.id IN ({','.join('?' * len(ids))})", (*params, *ids))}
    if not kan:
        raise ValueError(f"Ingen i beslutet kan få rätten att besluta: {', '.join(p['namn'] for p in d['personer'])}. "
                         "Gör ett nytt utkast.")
    hid, nu = _ta_emot(conn, store, d, data, filnamn, mime, user, bekraftar,
                       "Delegationsbeslut – beslut om maskning och avslag",
                       "delegationsbeslut.pdf")
    vantar = bool(d["galler_fran"]) and d["galler_fran"] > nu.date().isoformat()
    with conn:
        _ersatt_vantande(conn, did, ("ANVANDARE", str(user["id"])), hid)
        conn.execute("UPDATE delegation SET status = 'VANTAR', handling_id = ?, registrerad_av = ?, registrerad_at = ? "
                     "WHERE id = ?", (hid, str(user["id"]), nu.isoformat(), did))
        _ta_bort_inaktuella(conn, did, hid, user, nu)
        if vantar:
            logg(conn, "ANVANDARE", "UPDATE", "delegation", did, aktor_id=str(user["id"]),
                 efter=json.dumps({"status": "VANTAR", "handling_id": hid, "galler_fran": d["galler_fran"],
                                   "personer": [p["namn"] for p in d["personer"]]}, ensure_ascii=False))
            _notis_alla(conn, nu, hid, user["id"],
                        f"{user['namn']} har registrerat ett nytt delegationsbeslut som gäller från {d['galler_fran']}. "
                        "Till dess gäller det förra beslutet.")
        else:
            namn = _satt_i_kraft(conn, did, ("ANVANDARE", str(user["id"])), nu)
            _notis_alla(conn, nu, hid, user["id"],
                        f"{user['namn']} har registrerat ett nytt delegationsbeslut. Nu får de här besluta om maskning och avslag: {namn}.")
    from .service import journal_lage
    journal_lage(conn)
    return hid


def aktivera_vantande(conn, idag=None):
    """Sätt i kraft ett registrerat delegationsbeslut vars datum har kommit. Körs av diarium-watch varje varv.
    Returnerar id för de beslut som sattes i kraft."""
    idag = idag or stockholm_now().date().isoformat()
    klara = []
    for r in conn.execute("SELECT id, handling_id FROM delegation WHERE typ = 'DELEGATION' AND status = 'VANTAR' "
                          "AND galler_fran <= ? ORDER BY id", (idag,)).fetchall():
        nu = stockholm_now()
        with conn:
            namn = _satt_i_kraft(conn, r["id"], ("SYSTEM", None), nu)
            _notis_alla(conn, nu, r["handling_id"], None,
                        f"Det nya delegationsbeslutet gäller från i dag. Nu får de här besluta om maskning och avslag: {namn}.")
        klara.append(r["id"])
    if klara:
        from .service import journal_lage
        journal_lage(conn)
    return klara


def vantande(conn):
    """Ett registrerat delegationsbeslut som börjar gälla senare, eller None."""
    return _rad(conn.execute("SELECT * FROM delegation WHERE typ = 'DELEGATION' AND status = 'VANTAR' ORDER BY id DESC LIMIT 1").fetchone())


def _ersatt_vantande(conn, did, aktor, hid):
    """Ett nyare registrerat beslut ersätter ett som väntade på sitt datum. Det väntande sätts aldrig i kraft."""
    for r in conn.execute("SELECT id FROM delegation WHERE typ = 'DELEGATION' AND status = 'VANTAR' AND id != ?", (did,)).fetchall():
        conn.execute("UPDATE delegation SET status = 'UPPHORD' WHERE id = ?", (r["id"],))
        logg(conn, aktor[0], "UPDATE", "delegation", r["id"], aktor_id=aktor[1], fore=json.dumps({"status": "VANTAR"}),
             efter=json.dumps({"status": "UPPHORD"}), orsak=f"ersatt av beslut, handling {hid}")


def _satt_i_kraft(conn, did, aktor, nu):
    """Beslutet did gäller från nu: det förra upphör, personerna i beslutet får rätten och alla andra förlorar den.
    Anropas i en transaktion. Returnerar namnen på dem som fick rätten (för notisen)."""
    d = _rad(conn.execute("SELECT * FROM delegation WHERE id = ?", (did,)).fetchone())
    ids = [p["id"] for p in d["personer"]]
    tidigare = galler(conn)
    ref = f"(handling {d['handling_id']})"  # i besluten: "med stöd av delegationsbeslut (handling 19)"
    if tidigare:
        conn.execute("UPDATE delegation SET status = 'UPPHORD' WHERE id = ?", (tidigare["id"],))
    conn.execute("UPDATE delegation SET status = 'GALLER' WHERE id = ?", (did,))
    from .auth import har_nagon_roll
    fore = {r["id"]: r["far_besluta"] for r in conn.execute("SELECT id, far_besluta FROM anvandare")}
    conn.execute("UPDATE anvandare SET far_besluta = 0 WHERE far_besluta = 1")
    kan = [r["id"] for r in conn.execute(
        f"SELECT id, roll FROM anvandare WHERE aktiv = 1 AND id IN ({','.join('?' * len(ids))})", ids)
        if har_nagon_roll(conn, r["id"], ROLLER_MED_BESLUTSRATT, r["roll"])]
    if kan:
        conn.execute(f"UPDATE anvandare SET far_besluta = 1, delegation_ref = ? "
                     f"WHERE id IN ({','.join('?' * len(kan))})", [ref] + kan)
    # Personer som har bytt roll eller stängts av sedan utkastet gjordes får ingen rätt.
    far = {r["id"] for r in conn.execute("SELECT id FROM anvandare WHERE far_besluta = 1")}
    utan = [p["namn"] for p in d["personer"] if p["id"] not in far]
    logg(conn, aktor[0], "UPDATE", "delegation", did, aktor_id=aktor[1],
         efter=json.dumps({"status": "GALLER", "handling_id": d["handling_id"],
                           "personer": [p["namn"] for p in d["personer"]], "fick_inte_ratt": utan,
                           "ersatter": tidigare["id"] if tidigare else None}, ensure_ascii=False))
    for aid_, var in fore.items():
        ny = 1 if aid_ in far else 0  # det som faktiskt blev av: UPDATE ovan hoppar över avstängda och bytta roller
        if var != ny:
            logg(conn, aktor[0], "UPDATE", "anvandare", aid_, aktor_id=aktor[1],
                 fore=json.dumps({"far_besluta": var}), efter=json.dumps({"far_besluta": ny, **({"delegation_ref": ref} if ny else {})}))
    return ", ".join(p["namn"] for p in d["personer"] if p["id"] in far) or "ingen"


def _notis_alla(conn, nu, hid, utom, text):
    """Alla andra som arbetar med diariet får veta att beslutsrätten har ändrats."""
    for r in conn.execute("SELECT id, roll FROM anvandare WHERE aktiv = 1 AND id IS NOT ?", (utom,)).fetchall():
        conn.execute("INSERT INTO notis (ts, roll, anvandare_id, handling_id, skal, lank) VALUES (?, ?, ?, ?, ?, ?)",
                     (nu.isoformat(), r["roll"], r["id"], hid, text, f"/handlingar/{hid}"))


def aterkallelse_utkast(conn):
    """Utkastet till återkallelse som väntar på underskrift, eller None."""
    return _rad(conn.execute("SELECT * FROM delegation WHERE typ = 'ATERKALLELSE' AND status = 'UTKAST' ORDER BY id DESC LIMIT 1").fetchone())


def aterkallelse_lagg_till(conn, person_id, user):
    """Avregistrera: lägg personen i utkastet till återkallelse, eller börja ett nytt utkast. Rätten ligger kvar tills
    det underskrivna beslutet är registrerat. Bara den som har rätten nu kan läggas till. Returnerar utkastets id."""
    r = conn.execute("SELECT id, namn, roll FROM anvandare WHERE id = ? AND aktiv = 1 AND far_besluta = 1",
                     (person_id,)).fetchone()
    roll = _beslutsroll(conn, r) if r else None
    if not roll:
        raise ValueError("Personen får inte besluta nu, så det finns ingen rätt att återkalla.")
    ny = {"id": r["id"], "namn": r["namn"], "roll": roll}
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


def aterkallelse_ta_bort_person(conn, person_id, user):
    """En avstängd person har ingen rätt kvar att återkalla. Personen tas ur utkastet till återkallelse (kontrollkoden
    ändras och PDF:en måste hämtas på nytt). Blir utkastet tomt tas det bort. Anropas i samma transaktion som avstängningen."""
    d = aterkallelse_utkast(conn)
    if not d or not any(p["id"] == person_id for p in d["personer"]):
        return
    personer = [p for p in d["personer"] if p["id"] != person_id]
    if personer:
        conn.execute("UPDATE delegation SET personer = ?, utkast_sha = NULL WHERE id = ?",
                     (json.dumps(personer, ensure_ascii=False), d["id"]))
        efter = {"typ": "ATERKALLELSE", "personer": [p["namn"] for p in personer]}
    else:
        conn.execute("UPDATE delegation SET status = 'BORTTAGET', utkast_sha = NULL WHERE id = ?", (d["id"],))
        efter = {"typ": "ATERKALLELSE", "status": "BORTTAGET"}
    logg(conn, "ANVANDARE", "UPDATE", "delegation", d["id"], aktor_id=str(user["id"]),
         fore=json.dumps({"typ": "ATERKALLELSE", "personer": [p["namn"] for p in d["personer"]]}, ensure_ascii=False),
         efter=json.dumps(efter, ensure_ascii=False), orsak="personen är avstängd")


def registrera_aterkallelse(conn, store, did, data, filnamn, mime, user, bekraftar):
    """Registrera det underskrivna beslutet om återkallelse. Personerna i beslutet förlorar rätten att besluta,
    alla andra behåller den. Returnerar handlingens id."""
    d = _rad(conn.execute("SELECT * FROM delegation WHERE id = ? AND typ = 'ATERKALLELSE' AND status = 'UTKAST'", (did,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    namn = ", ".join(p["namn"] for p in d["personer"])
    hid, nu = _ta_emot(conn, store, d, data, filnamn, mime, user, bekraftar,
                       "Beslut om återkallelse av delegation – maskning och avslag", "aterkallelse.pdf")
    ids = [p["id"] for p in d["personer"]]
    ref = f"handling {hid}"
    with conn:
        conn.execute("UPDATE delegation SET status = 'REGISTRERAD', handling_id = ?, registrerad_av = ?, registrerad_at = ? "
                     "WHERE id = ?", (hid, str(user["id"]), nu.isoformat(), did))
        logg(conn, "ANVANDARE", "UPDATE", "delegation", did, aktor_id=str(user["id"]),
             efter=json.dumps({"typ": "ATERKALLELSE", "status": "REGISTRERAD", "handling_id": hid,
                               "personer": [p["namn"] for p in d["personer"]]}, ensure_ascii=False))
        _ta_bort_inaktuella(conn, did, hid, user, nu)
        for r in conn.execute(f"SELECT id, far_besluta, delegation_ref FROM anvandare WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall():
            if r["far_besluta"]:
                conn.execute("UPDATE anvandare SET far_besluta = 0 WHERE id = ?", (r["id"],))
                logg(conn, "ANVANDARE", "UPDATE", "anvandare", r["id"], aktor_id=str(user["id"]),
                     fore=json.dumps({"far_besluta": 1, "delegation_ref": r["delegation_ref"]}),
                     efter=json.dumps({"far_besluta": 0, "delegation_ref": r["delegation_ref"], "aterkallelse": ref}))
        for r in conn.execute("SELECT id, roll FROM anvandare WHERE aktiv = 1 AND id != ?", (user["id"],)).fetchall():
            conn.execute("INSERT INTO notis (ts, roll, anvandare_id, handling_id, skal, lank) VALUES (?, ?, ?, ?, ?, ?)",
                         (nu.isoformat(), r["roll"], r["id"], hid,
                          f"{user['namn']} har registrerat ett beslut om återkallelse. Nu får de här inte längre besluta om maskning och avslag: {namn}.",
                          f"/handlingar/{hid}"))
    from .service import journal_lage
    journal_lage(conn)
    return hid


def ref_text(conn, ref):
    """Hänvisningen till delegationsbeslutet som den står i ett beslut. Registreringen sparar "(handling N)"; i beslutet
    står delegationsbeslutets diarienummer, som personen kan begära ut (granskning av användaren 2026-11-12).
    Utan diarienummer, eller med en egen text, står hänvisningen kvar som den är."""
    import re
    m = re.fullmatch(r"\(handling (\d+)\)", (ref or "").strip())
    if m:
        nr = conn.execute("SELECT lopnr FROM handling WHERE id = ?", (int(m.group(1)),)).fetchone()
        if nr and nr[0]:
            return nr[0]
    return ref


def registrera_fardigt(conn, store, person_ids, galler_fran, data, filnamn, mime, user, bekraftar):
    """Registrera ett redan underskrivet delegationsbeslut direkt utan utkast/kontrollkod (K5, 2026-12-14).
    Accepterar PDF, JPG, PNG, DOCX och ODT (samma filtyper som styrdokument). Returnerar handling_id."""
    from .intake import ingest
    from .styrdokument import FILTYPER as STYR_FILTYPER, FILTYPER_TEXT

    if not bekraftar:
        raise ValueError("Bekräfta att delegationsbeslutet är fattat och underskrivet av styrelsen.")
    if not data:
        raise ValueError("Välj filen med det underskrivna delegationsbeslutet.")
    if mime not in STYR_FILTYPER:
        raise ValueError(f"Filen ska vara {FILTYPER_TEXT}.")

    ids = sorted({int(x) for x in person_ids if re.fullmatch(r"[0-9]{1,9}", str(x))})
    if not ids:
        raise ValueError("Välj minst en person som ska få besluta.")
    rader = conn.execute(
        f"SELECT id, namn, roll FROM anvandare WHERE aktiv = 1 AND id IN ({','.join('?' * len(ids))})", ids).fetchall()
    if len(rader) != len(ids):
        raise ValueError("En av personerna finns inte eller är avstängd.")
    personer = []
    for r in rader:
        roll = _beslutsroll(conn, r)
        if not roll:
            raise ValueError("En revisor kan inte få rätt att besluta.")
        personer.append({"id": r["id"], "namn": r["namn"], "roll": roll})

    galler_fran = (galler_fran or "").strip() or None
    if galler_fran:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", galler_fran):
                raise ValueError
            galler_fran = date.fromisoformat(galler_fran).isoformat()
        except ValueError:
            raise ValueError("Skriv datumet som ÅÅÅÅ-MM-DD, till exempel 2027-01-15. Datumet måste finnas i kalendern.")

    nu = stockholm_now()
    aktor = ("ANVANDARE", str(user["id"]))
    beskrivning = "Delegationsbeslut – beslut om maskning och avslag"
    hid = ingest(conn, store, data, filnamn or "delegationsbeslut.pdf", mime, aktor=aktor)
    vantar = bool(galler_fran) and galler_fran > nu.date().isoformat()

    with conn:
        conn.execute(
            """UPDATE handling SET riktning = 'UPPRATTAD', allman_status = 'ALLMAN', kanal = 'EGEN',
               inkom_at = NULL, upprattad_at = ?, avsandare = 'Styrelsen', beskrivning = ?, process_kod = ?,
               handlingstyp = ?, bevaras_till = ?, granskad_av = ?, granskad_at = ? WHERE id = ?""",
            (nu.isoformat(), beskrivning, DELEGATION_PROC, STYRTYP,
             berakna_bevaras_till(conn, DELEGATION_PROC, nu.isoformat(), STYRTYP),
             user["namn"], nu.isoformat(), hid))
        fts_uppdatera(conn, hid, beskrivning)
        cur = conn.execute(
            """INSERT INTO delegation (typ, status, personer, galler_fran, skapad_av, skapad_at,
               handling_id, registrerad_av, registrerad_at)
               VALUES ('DELEGATION', 'VANTAR', ?, ?, ?, ?, ?, ?, ?)""",
            (json.dumps(personer, ensure_ascii=False), galler_fran, str(user["id"]), nu.isoformat(),
             hid, str(user["id"]), nu.isoformat()))
        did = cur.lastrowid
        _ersatt_vantande(conn, did, aktor, hid)
        _ta_bort_inaktuella(conn, did, hid, user, nu)
        if vantar:
            logg(conn, "ANVANDARE", "CREATE", "delegation", did, aktor_id=str(user["id"]),
                 efter=json.dumps({"status": "VANTAR", "handling_id": hid, "galler_fran": galler_fran,
                                   "antal_personer": len(ids), "fardigt": True}, ensure_ascii=False))
            _notis_alla(conn, nu, hid, user["id"],
                        f"Ett nytt delegationsbeslut har registrerats och gäller från {galler_fran}. "
                        "Till dess gäller det förra beslutet.")
        else:
            namn = _satt_i_kraft(conn, did, aktor, nu)
            _notis_alla(conn, nu, hid, user["id"],
                        f"Ett nytt delegationsbeslut har registrerats. Nu får de här besluta om maskning och avslag: {namn}.")
    from .service import journal_lage
    journal_lage(conn)
    return hid


BESLUT_TYPETIKETT = {
    "AVSLAG": "Avslag",
    "DELVIS_AVSLAG": "Delvis avslag",
    "AVGIFT": "Avgiftsbeslut",
    "UTLAMNANDE": "Utlämnande med förbehåll",
}


def anmalningspliktiga_beslut(conn, fran=None, till=None):
    """Anonymiserad förteckning över anmälningspliktiga delegationsbeslut för styrelsemötet (K2, 2026-12-14).
    Listar enbart avslag, delvis avslag, utlämnande med förbehåll och särskilda avgiftsbeslut samt eventuella
    överklaganden. Innehåller aldrig sökandens namn, kontaktuppgifter eller maskerat innehåll."""
    fran = (fran or "").strip() or None
    till = (till or "").strip() or None
    for v in (fran, till):
        if v:
            try:
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v):
                    raise ValueError
                date.fromisoformat(v)
            except ValueError:
                raise ValueError("Skriv datum som ÅÅÅÅ-MM-DD.")

    where_b = []
    params_b = []
    if fran:
        where_b.append("substr(b.beslutat_at, 1, 10) >= ?")
        params_b.append(fran)
    if till:
        where_b.append("substr(b.beslutat_at, 1, 10) <= ?")
        params_b.append(till)
    sql_where = (" AND " + " AND ".join(where_b)) if where_b else ""

    rows = conn.execute(
        f"""SELECT b.id, b.typ, b.omfattning, b.lagrum, b.beslutsfattare, b.beslutat_at,
                   COALESCE(u.namn, b.beslutsfattare) AS beslutsfattare_namn,
                   a.arende_nr,
                   ov.id AS overklagande_id, ov.kammarratt AS ov_instans, ov.dom_utfall AS ov_utfall,
                   ov.inkom_at AS ov_datum
            FROM beslut b
            LEFT JOIN anvandare u ON CAST(u.id AS TEXT) = b.beslutsfattare
            LEFT JOIN arende a ON a.id = b.arende_id
            LEFT JOIN overklagande ov ON ov.beslut_id = b.id
            WHERE (b.typ IN ('AVSLAG', 'DELVIS_AVSLAG', 'AVGIFT')
                   OR (b.typ = 'UTLAMNANDE' AND b.omfattning LIKE '%forbehall%'))
            {sql_where}
            ORDER BY b.beslutat_at DESC, b.id DESC""",
        params_b,
    ).fetchall()

    rader = []
    for r in rows:
        omf = {}
        try:
            omf = json.loads(r["omfattning"] or "{}") if r["omfattning"] else {}
        except Exception:
            omf = {}
        if r["typ"] == "UTLAMNANDE" and not (omf.get("forbehall") or "").strip():
            continue
        try:
            lagrum_lista = json.loads(r["lagrum"] or "[]") if r["lagrum"] else []
            if isinstance(lagrum_lista, str):
                lagrum_lista = [lagrum_lista] if lagrum_lista else []
        except Exception:
            lagrum_lista = [r["lagrum"]] if r["lagrum"] else []
        lagrum_text = ", ".join(str(x) for x in lagrum_lista if x)
        if not lagrum_text and r["typ"] == "AVGIFT":
            lagrum_text = "4 § förordning (2026:1760)"
        elif not lagrum_text and omf.get("forbehall"):
            lagrum_text = "10 kap. 14 § OSL"
        rader.append({
            "id": r["id"],
            "datum": (r["beslutat_at"] or "")[:10],
            "arende_nr": r["arende_nr"] or f"Beslut #{r['id']}",
            "typ": r["typ"],
            "typ_namn": BESLUT_TYPETIKETT.get(r["typ"], r["typ"]),
            "lagrum": lagrum_text or "–",
            "beslutsfattare": r["beslutsfattare_namn"] or "–",
            "overklagat": bool(r["overklagande_id"]),
            "ov_instans": r["ov_instans"] or "",
            "ov_utfall": r["ov_utfall"] or "",
        })

    # Summering för samma period
    where_beg, params_beg = [], []
    if fran:
        where_beg.append("substr(mottagen_at, 1, 10) >= ?")
        params_beg.append(fran)
    if till:
        where_beg.append("substr(mottagen_at, 1, 10) <= ?")
        params_beg.append(till)
    beg_sql = (" WHERE " + " AND ".join(where_beg)) if where_beg else ""
    beg_totalt = conn.execute(f"SELECT COUNT(*) FROM begaran{beg_sql}", params_beg).fetchone()[0]

    ov_where, ov_params = [], []
    if fran:
        ov_where.append("substr(inkom_at, 1, 10) >= ?")
        ov_params.append(fran)
    if till:
        ov_where.append("substr(inkom_at, 1, 10) <= ?")
        ov_params.append(till)
    ov_sql = (" WHERE " + " AND ".join(ov_where)) if ov_where else ""
    ov_totalt = conn.execute(f"SELECT COUNT(*) FROM overklagande{ov_sql}", ov_params).fetchone()[0]

    summering = {
        "begaran_totalt": beg_totalt,
        "anmalningspliktiga": len(rader),
        "avslag_delvis": sum(1 for x in rader if x["typ"] in ("AVSLAG", "DELVIS_AVSLAG", "UTLAMNANDE")),
        "avgiftsbeslut": sum(1 for x in rader if x["typ"] == "AVGIFT"),
        "overklaganden": ov_totalt,
    }
    return {"rader": rader, "summering": summering, "fran": fran or "", "till": till or ""}
