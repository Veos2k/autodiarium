"""Demon: styrdokument i alla lägen, informationshanteringsplanen, typer av handlingar och egna händelser i
kalendariet (användaren 2026-10-18: "Skapa exempeldokument").

    python tests/seed_demo_styrdok.py /tmp/diarium-demo   # efter seed_demo.py
"""
import os
import re
import sys
from datetime import timedelta

# Uppgifter som demon saknar under Inställningar. Allt är påhittat.
DEMO = {"dataskyddsombud": "Dataskyddsbyrån Exempel AB, dso@exempelskolan.se", "organisationsnummer": "556000-0000",
        "adress": "Skolvägen 1, 123 45 Exempelkommun", "kontakt_epost": "registrator@exempelskolan.se",
        "telefon": "08-000 00 00", "ordforande": "Anna Ordförande", "leverantor": "Exempel Drift AB",
        "rektor": "Bo Beslutsfattare", "ai_modell": "Lokal språkmodell på skolans server (ingen molntjänst)",
        "beslutsfattare_namn": "Bo Beslutsfattare", "ersattare_namn": "Anna Ordförande", "registrator_namn": "Rita Registrator",
        "delegationsbeslut_ref": "styrelsens delegationsbeslut (se diariet)", "mal_med": "3", "mal_utan": "1",
        "kommun": "Exempelkommun", "gallringsbeslut_kommun": "Exempel kommuns dokumenthanteringsplan för utbildning",
        "dso_yttrande": "Dataskyddsombudet har inga invändningar om åtgärderna genomförs.",
        "nodvandighet": "Diariet behövs för att skolan ska kunna registrera och lämna ut allmänna handlingar.",
        "slutsats": "Riskerna är låga efter åtgärderna. Behandlingen kan börja.", "ort": "Exempelkommun"}

# (nyckel, hur, dagar sedan det registrerades). PAPPER: skannad kopia. DIGITAL: signerad PDF med kontrollkoden.
# UNDERSKRIFT: utkastet väntar på styrelsen. Över 365 dagar: dags att se över.
LAGEN = [
    ("plan_krankande", "DIGITAL", 15),
    ("ihp", "PAPPER", 20),
    ("rutin_begaran", "DIGITAL", 25),
    ("beslut_avgifter", "PAPPER", 25),
    ("delegationsordning", "DIGITAL", 25),
    ("policy_dataskydd", "PAPPER", 400),
    ("incidentrutin", "PAPPER", 390),
    ("registerforteckning", "DIGITAL", 30),
    ("konsekvensbedomning", "UNDERSKRIFT", 3),
    ("beslut_gallring", "UNDERSKRIFT", 5),
]

EGNA = [  # (rubrik, månader fram, upprepa, påminn dagar, anteckning)
    ("Hyresavtalet för skolans lokaler: säga upp eller förlänga", 7, 36, 180,
     "Avtalet förlängs med tre år om det inte sägs upp nio månader före. Styrelsen beslutar."),
    ("Avtalet om skolmåltider löper ut", 4, 24, 90, "Begär nya offerter i god tid."),
    ("Personuppgiftsbiträdesavtalet med driftleverantören ses över", 2, 12, 30, "GDPR art. 28."),
    ("Försäkringen för elever och personal förnyas", 5, 12, 30, ""),
]


def _fyll(text):
    for k, v in DEMO.items():
        text = text.replace("{{" + k + "}}", v)
    text = re.sub(r"\{\{risk\d_sannolikhet\}\}", "Låg", text)
    return re.sub(r"\{\{([a-z_0-9]+)\}\}", lambda m: m.group(1).replace("_", " ").capitalize() + " (exempel)", text)


def _skannad():
    """En "skannad" sida: en liten PNG."""
    import pymupdf
    d = pymupdf.open()
    s = d.new_page(width=300, height=420)
    s.insert_text((30, 60), "Underskrivet av styrelsen", fontsize=14)
    return s.get_pixmap().tobytes("png")


def fyll(katalog):
    os.environ["DIARIUM_DB"] = os.path.join(katalog, "d.db")
    os.environ["DIARIUM_STORE"] = os.path.join(katalog, "obj")
    from diarium.db import connect
    from diarium.store import Store
    from diarium import styrdokument as sd, ihp, kalendarium, service as s

    conn = connect(os.environ["DIARIUM_DB"])
    store = Store(os.environ["DIARIUM_STORE"])
    # Demon visar statens och kommunernas standardavgift (15–16 §§ avgiftsförordningen) så att både
    # Inställningar och det gällande avgiftsbeslutet speglar nyinstallationsstandarden.
    with conn:
        conn.executemany("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", s.STATENS_AVGIFTER.items())
    rita = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1").fetchone())
    nu = s.stockholm_now()
    antal, hids = 0, []
    for nyckel, hur, dagar in LAGEN:
        if nyckel == "ihp":
            u = ihp.utkast(conn, user=rita)
            plan = ihp._komplettera(__import__("json").loads(u["plan_json"]))
            plan["uppgifter"] = {k: v or DEMO.get(k, "Exempel") for k, v in plan["uppgifter"].items()}
            ihp.spara_utkast(conn, plan, rita)
            u = ihp.utkast(conn, user=rita)
            sid = sd.skapa_utkast(conn, "ihp", _fyll(ihp.som_markdown(plan, u)), rita, ref_id=u["id"])
        else:
            sid = sd.skapa_utkast(conn, nyckel, _fyll(sd.mall_text(conn, nyckel)), rita)
        utkast = sd.pdf(conn, sid)
        if hur == "UNDERSKRIFT":
            conn.execute("UPDATE styrdokument SET skapad_at = ? WHERE id = ?", ((nu - timedelta(days=dagar)).isoformat(), sid))
            conn.commit()
            continue
        if hur == "DIGITAL":  # riktig kryptografisk PAdES-signatur (test_styrdokument_signatur.signera_pdf_pades)
            if os.path.dirname(__file__) not in sys.path:
                sys.path.insert(0, os.path.dirname(__file__))
            from test_styrdokument_signatur import signera_pdf_pades
            data, namn, mime = signera_pdf_pades(utkast), f"{nyckel}_signerad.pdf", "application/pdf"
        else:
            data, namn, mime = _skannad(), f"{nyckel}_skannad.png", "image/png"
        hid = sd.registrera(conn, store, sid, data, namn, mime, rita, bekraftar=True)
        nar = (nu - timedelta(days=dagar)).isoformat()
        conn.execute("UPDATE styrdokument SET registrerad_at = ?, skapad_at = ? WHERE id = ?", (nar, nar, sid))
        conn.execute("UPDATE handling SET upprattad_at = ?, granskad_at = ? WHERE id = ?", (nar, nar, hid))
        conn.commit()
        antal += 1
        hids.append(hid)
    # Typer av handlingar på några av demons handlingar: de styr bevarandetiden.
    for proc, typ, ord_ in (
        ("3.5", "Leverantörsfakturor och kvitton", "%faktura%"),
        ("3.3", "Kränkande behandling och trakasserier – anmälan, utredning och åtgärder (6 kap. skollagen)", "%kränk%"),
        ("3.1", "Närvaro- och frånvarouppgifter", "%rånvaro%"),
    ):
        for r in conn.execute("SELECT id, COALESCE(inkom_at, upprattad_at) AS d FROM handling WHERE process_kod = ? "
                              "AND lower(beskrivning) LIKE ? AND handlingstyp IS NULL", (proc, ord_)).fetchall():
            conn.execute("UPDATE handling SET handlingstyp = ?, bevaras_till = ? WHERE id = ?",
                         (typ, s.berakna_bevaras_till(conn, proc, r["d"], typ), r["id"]))
    conn.commit()
    for titel, man, upprepa, paminn, anm in EGNA:
        kalendarium.lagg_till(conn, titel, kalendarium.plus_manader(nu.date(), man).isoformat(), upprepa, paminn, anm, rita)
    conn.executemany("UPDATE notis SET lest = 1 WHERE handling_id = ?", [(h,) for h in hids])
    conn.commit()
    conn.close()
    return antal


if __name__ == "__main__":
    print(f"{fyll(sys.argv[1])} styrdokument underskrivna i {sys.argv[1]}")
