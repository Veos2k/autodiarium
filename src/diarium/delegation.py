"""Delegationsbeslut: vem som får besluta om maskning och avslag.

Registratorn gör ett utkast i Inställningar och laddar ner det som PDF. Styrelsen och de namngivna
personerna skriver under. Registratorn skannar beslutet och registrerar det i diariet. Först då får
personerna besluta. Ett nytt registrerat beslut ersätter det gamla. AI:n kan aldrig få delegation.
"""
import hashlib
import json

from .db import logg
from .service import (stockholm_now, arende_skapa, handling_koppla, berakna_bevaras_till,
                      fts_uppdatera, pdf_fran_markdown)

ROLLER_MED_BESLUTSRATT = ("SYSADMIN", "ADMIN", "BESLUTSFATTARE")
ROLLNAMN = {"SYSADMIN": "systemadministratör", "ADMIN": "registrator", "BESLUTSFATTARE": "beslutsfattare"}
FILTYPER = {"application/pdf", "image/jpeg", "image/png"}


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
    return _rad(conn.execute("SELECT * FROM delegation WHERE status = 'GALLER' ORDER BY id DESC LIMIT 1").fetchone())


def utkast(conn):
    """Utkastet som väntar på underskrift, eller None."""
    return _rad(conn.execute("SELECT * FROM delegation WHERE status = 'UTKAST' ORDER BY id DESC LIMIT 1").fetchone())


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
        for gammalt in conn.execute("SELECT id FROM delegation WHERE status = 'UTKAST'").fetchall():
            conn.execute("UPDATE delegation SET status = 'BORTTAGET' WHERE id = ?", (gammalt["id"],))
        cur = conn.execute(
            "INSERT INTO delegation (status, personer, galler_fran, skapad_av, skapad_at) VALUES ('UTKAST', ?, ?, ?, ?)",
            (json.dumps(personer, ensure_ascii=False), galler_fran, str(user["id"]), stockholm_now().isoformat()))
        did = cur.lastrowid
        logg(conn, "ANVANDARE", "CREATE", "delegation", did, aktor_id=str(user["id"]),
             efter=json.dumps({"personer": [p["namn"] for p in personer], "galler_fran": galler_fran}, ensure_ascii=False))
    return did


def ta_bort_utkast(conn, did, user):
    with conn:
        n = conn.execute("UPDATE delegation SET status = 'BORTTAGET' WHERE id = ? AND status = 'UTKAST'", (did,)).rowcount
        if not n:
            raise LookupError("Utkastet finns inte.")
        logg(conn, "ANVANDARE", "UPDATE", "delegation", did, aktor_id=str(user["id"]), efter='{"status": "BORTTAGET"}')


def kontrollkod(d):
    return f"D{d['id']}-" + hashlib.sha256(f"{d['id']}|{d['skapad_at']}|{d['personer']}".encode()).hexdigest()[:6].upper()


def utkast_text(conn, d):
    """Beslutets text (markdown till PDF). Juridiken ska granskas av jurist innan den används."""
    s = {r["nyckel"]: r["varde"] for r in conn.execute("SELECT nyckel, varde FROM installning")}
    huvudman = s.get("huvudman_namn") or "Huvudmannen"
    orgnr = f" (org.nr {s['huvudman_orgnr']})" if s.get("huvudman_orgnr") else ""
    galler_fran = d.get("galler_fran") or "den dag beslutet skrivs under"
    personer = "\n".join(f"- {p['namn']}, {ROLLNAMN.get(p['roll'], p['roll'])}" for p in d["personer"])
    underskrifter = "\n\n".join(f"______________________________\n{p['namn']}" for p in d["personer"])
    return f"""# Delegationsbeslut om allmänna handlingar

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
Offentlighetsprincipen gäller hos huvudmannen från 2027-01-01. Ett beslut att maska eller avslå kan överklagas. Därför ska det fattas av någon som har behörighet. [kontrollera med jurist]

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


def utkast_pdf(conn, did):
    """PDF för underskrift. Kom ihåg utskriftens kontrollsumma: den ska inte kunna registreras osignerad."""
    d = _rad(conn.execute("SELECT * FROM delegation WHERE id = ? AND status = 'UTKAST'", (did,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    data = pdf_fran_markdown(utkast_text(conn, d))
    with conn:
        conn.execute("UPDATE delegation SET utkast_sha = ? WHERE id = ?", (hashlib.sha256(data).hexdigest(), did))
    return data


def registrera(conn, store, did, data, filnamn, mime, user, bekraftar):
    """Registrera det underskrivna beslutet i diariet. Personerna i beslutet får besluta, alla andra förlorar rätten.
    Returnerar handlingens id."""
    from .intake import ingest
    d = _rad(conn.execute("SELECT * FROM delegation WHERE id = ? AND status = 'UTKAST'", (did,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    if not bekraftar:
        raise ValueError("Bekräfta att beslutet är underskrivet av styrelsen och av personerna.")
    if not data:
        raise ValueError("Välj filen med det skannade beslutet.")
    if mime not in FILTYPER:
        raise ValueError("Filen ska vara en PDF eller en bild (JPG eller PNG).")
    if d.get("utkast_sha") and hashlib.sha256(data).hexdigest() == d["utkast_sha"]:
        raise ValueError("Det här är utkastet utan underskrifter. Skriv ut det, låt styrelsen och personerna skriva under, och skanna det.")
    nu = stockholm_now()
    aktor = ("ANVANDARE", str(user["id"]))
    namn = ", ".join(p["namn"] for p in d["personer"])
    beskrivning = "Delegationsbeslut – beslut om maskning och avslag"
    hid = ingest(conn, store, data, filnamn or "delegationsbeslut.pdf", mime, aktor=aktor)
    aid = arende_skapa(conn, "Delegationsbeslut om allmänna handlingar", aktor=aktor)
    handling_koppla(conn, hid, aid, aktor=aktor)
    tidigare = galler(conn)
    with conn:
        conn.execute("""UPDATE handling SET riktning = 'UPPRATTAD', allman_status = 'ALLMAN', kanal = 'EGEN',
            inkom_at = NULL, upprattad_at = ?, avsandare = 'Styrelsen', beskrivning = ?, process_kod = '9.9',
            bevaras_till = ?, granskad_av = ?, granskad_at = ? WHERE id = ?""",
            (nu.isoformat(), beskrivning, berakna_bevaras_till(conn, "9.9", nu.isoformat()),
             str(user["id"]), nu.isoformat(), hid))
        fts_uppdatera(conn, hid, beskrivning)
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
