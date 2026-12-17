"""Huvudmannens ansvar (docs/plan/2026-11-15_huvudmannens_ansvar.md, HA1–HA5).

Styrelsen (rollen HUVUDMAN) begär en redovisning av rektorn, läser svaret utan namn och skriver sin bedömning. Allt blir
handlingar i ärendet. Via HTTP (AGENTS.md T1), med rollerna som inte får (T3), och med kontroll att namnen inte står på
styrelsens sidor (T4). AI-stödet är falskt (conftest klagomal_ai): det hittar inget mer att ta bort.
"""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import json
import os
import sqlite3
import sys
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import ELEV, cid, env, logga_in, rader  # noqa: E402,F401
from test_eht import byt  # noqa: E402
from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift  # noqa: E402

SENAST = (date.today() + timedelta(days=14)).isoformat()


def html(client, vag):
    r = client.get(vag)
    assert r.status_code == 200, (vag, r.status_code, r.text[:200])
    return BeautifulSoup(r.text, "html.parser")


def anmalt_arende(client, db):
    """En kränkning som elevhälsan har dokumenterat och rektorn har anmält till huvudmannen. (ärende, anmälan)."""
    byt(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    byt(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 200
    return aid, rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ?", (aid,))


def begar(client, rid, text="Hur går utredningen? Hur mår Elev A nu?", senast=SENAST):
    return client.post(f"/api/huvudman/{rid}/begaran", data={"text": text, "senast": senast}, headers=cid(client))


def bedom(client, rid, **data):
    return client.post(f"/api/huvudman/{rid}/bedomning", data=data, headers=cid(client))


def handlingar(db, aid):
    c = sqlite3.connect(db)
    try:
        return [r[0] for r in c.execute("SELECT beskrivning FROM handling WHERE arende_id = ? ORDER BY id", (aid,))]
    finally:
        c.close()


def test_styrelsen_begar_redovisning_och_rektorn_svarar(env, klagomal_ai):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    s = html(client, f"/huvudman/{rid}")
    assert "kontakta rektorn" not in s.get_text().lower()
    assert s.select_one("form#huvudman-begaran"), "styrelsen ska kunna begära en redovisning på sidan"
    r = begar(client, rid)
    assert r.status_code == 200, r.text[:300]
    assert "rektorn" in r.json()["text"].lower()
    # Begäran är en handling i ärendet, och en uppgift för rektorn med datumet.
    assert "Huvudmans begäran om redovisning" in handlingar(db, aid)
    uid = uppgift(db, aid, "SVAR_HUVUDMAN")
    assert rader(db, "SELECT tidsmal_at FROM arende_uppgift WHERE id = ?", (uid,))[:10] == SENAST
    # Styrelsens sida visar texten som styrelsen skrev den (aliaset), och inga namn.
    s = html(client, f"/huvudman/{rid}")
    upp = s.select_one("#uppfoljning").get_text(" ", strip=True)
    assert "Hur mår Elev A nu?" in upp and "Väntar på rektorns svar" in upp
    assert ELEV not in s.get_text() and "Vaskadotter" not in s.get_text()
    # Rektorn: uppgiften står i Väntar på dig, och i uppgiften står styrelsens fråga med namnet (H9), inte aliaset.
    byt(client, "BESLUTSFATTARE")
    assert "Svara huvudman" in html(client, "/").find(id="att-gora").get_text()
    fraga = html(client, f"/eht/arenden/{aid}/uppgifter/{uid}").select_one("#huvudmannens-fraga").get_text(" ", strip=True)
    assert f"Hur mår {ELEV} nu?" in fraga and "Elev A" not in fraga
    # Ärendet går inte att avsluta förrän rektorn har svarat (R4).
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett och åtgärdat, uppföljt."}, headers=cid(client))
    assert r.status_code == 409, r.text[:200]
    r = skicka(client, aid, uid, {"svar": f"Vi har pratat med {ELEV} och vårdnadshavarna. Det har slutat.",
                                  "atgarder": "Mer vuxennärvaro på rasterna. Uppföljning om två veckor."})
    assert r.status_code == 200, r.text[:300]
    assert "Redovisning till huvudman" in handlingar(db, aid)
    # Styrelsen läser svaret tvättat: namnet är aliaset. Första gången kan texten vänta på kontrollen.
    byt(client, "HUVUDMAN")
    html(client, f"/huvudman/{rid}")
    s = html(client, f"/huvudman/{rid}")
    upp = s.select_one("#uppfoljning").get_text(" ", strip=True)
    assert "Vi har pratat med Elev A och vårdnadshavarna" in upp, upp
    assert "Mer vuxennärvaro på rasterna" in upp
    assert ELEV not in s.get_text() and "Vaskadotter" not in s.get_text()


def test_bedomningen_ar_en_handling_och_raecker_inte_ger_ny_begaran(env, klagomal_ai):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    r = bedom(client, rid, bedomning="RACKER_INTE", senast=SENAST, beslutsform="SAMMANTRADE")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "text"
    r = bedom(client, rid, bedomning="RACKER_INTE", text="Åtgärderna räcker inte. Elev A behöver stöd.", beslutsform="SAMMANTRADE")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "senast"
    r = bedom(client, rid, bedomning="KANSKE", text="x", senast=SENAST, beslutsform="SAMMANTRADE")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "bedomning"
    r = bedom(client, rid, bedomning="RACKER_INTE", text="Åtgärderna räcker inte. Elev A behöver stöd.", senast=SENAST,
              beslutsform="SAMMANTRADE", protokoll="2026-11-20 § 7")
    assert r.status_code == 200, r.text[:300]
    assert "Huvudmans bedömning" in handlingar(db, aid)
    # Räcker inte: rektorn får en ny uppgift att åtgärda och återrapportera.
    uid = uppgift(db, aid, "SVAR_HUVUDMAN")
    assert uid
    # Handlingen har ärendets sekretess (elevärende: OSL 23 kap. 2 §) och namnet i stället för aliaset (H9).
    c = sqlite3.connect(db)
    hid, sek = c.execute("SELECT id, sekretess_lagrum FROM handling WHERE arende_id = ? AND beskrivning = "
                         "'Huvudmans bedömning'", (aid,)).fetchone()
    c.close()
    assert sek and "23" in sek, sek
    s = html(client, f"/huvudman/{rid}")
    upp = s.select_one("#uppfoljning").get_text(" ", strip=True)
    assert "Räcker inte" in upp and "2026-11-20 § 7" in upp
    # Räcker: styrelsens uppföljning är klar. Men inte medan rektorn inte har svarat.
    r = bedom(client, rid, bedomning="RACKER", beslutsform="DELEGATION")
    assert r.status_code == 409, r.text[:200]
    byt(client, "BESLUTSFATTARE")
    assert skicka(client, aid, uid, {"svar": "Eleven har fått stöd av kuratorn varje vecka."}).status_code == 200
    byt(client, "HUVUDMAN")
    r = bedom(client, rid, bedomning="RACKER", beslutsform="DELEGATION")
    assert r.status_code == 200, r.text[:300]
    assert rader(db, "SELECT avslutad_at FROM huvudman_anmalan WHERE id = ?", (rid,))
    assert "Styrelsens uppföljning är klar" in html(client, f"/huvudman/{rid}").select_one("#uppfoljning").get_text()
    assert bedom(client, rid, bedomning="RACKER", beslutsform="DELEGATION").status_code == 409


def test_bedomning_efter_att_arendet_ar_avslutat(env, klagomal_ai):
    """R6: skolan väntar inte på styrelsen för att avsluta; styrelsen bedömer efteråt och ser det i Att göra."""
    client, db = env
    aid, rid = anmalt_arende(client, db)
    c = sqlite3.connect(db)
    with c:  # stegen i utredningen är gjorda (de prövas i test_eht_formular)
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-10-21T08:00:00' WHERE arende_id = ? AND klar_at IS NULL", (aid,))
    c.close()
    byt(client, "BESLUTSFATTARE")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Utrett och åtgärdat, uppföljt."}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    byt(client, "HUVUDMAN")
    att = html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True)
    assert "skriv din bedömning" in att.lower()
    # Ändrat medvetet (G46, beslut: docs/plan/2026-12-05_genomgang_fel.md): en begäran går nu också i ett avslutat
    # ärende, utan att det öppnas. Det prövas i tests/test_genomgang_ux_eht.py; här bedömer styrelsen direkt.
    r = bedom(client, rid, bedomning="RACKER", beslutsform="SAMMANTRADE", protokoll="2026-11-20 § 3")
    assert r.status_code == 200, r.text[:300]
    assert "Huvudmans bedömning" in handlingar(db, aid)
    assert "skriv din bedömning" not in html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True).lower()


def test_styrelsens_att_gora(env, klagomal_ai):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    att = html(client, "/huvudman").find(id="att-gora")
    assert att and "Läs anmälan" in att.get_text() and att.select_one(f'a[href="/huvudman/{rid}"]')
    assert client.post(f"/api/huvudman/{rid}/last", headers=cid(client)).status_code == 204
    assert begar(client, rid).status_code == 200
    att = html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True)
    assert "Läs anmälan" not in att and "bedöm" not in att.lower()
    byt(client, "BESLUTSFATTARE")
    assert skicka(client, aid, uppgift(db, aid, "SVAR_HUVUDMAN"), {"svar": "Utredningen är klar."}).status_code == 200
    byt(client, "HUVUDMAN")
    att = html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True)
    assert "Rektorn har svarat" in att


# Ändrat medvetet (HB2, användaren 2026-11-15): registratorn och systemadministratören får föra in styrelsens beslut,
# som i klagomål. De prövas i test_huvudman_hb.py. Rektorn får aldrig (R8).
@pytest.mark.parametrize("roll", ["BESLUTSFATTARE", "EHT", "REVISOR"])
def test_andra_roller_far_inte_besluta_for_styrelsen(env, roll):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, roll)
    assert begar(client, rid).status_code == 403
    assert bedom(client, rid, bedomning="RACKER", beslutsform="SAMMANTRADE").status_code == 403
    # Rektorn svarar själv, men elevhälsan får inte svara styrelsen i rektorns ställe.
    if roll == "EHT":
        byt(client, "HUVUDMAN")
        assert begar(client, rid).status_code == 200
        byt(client, "EHT")
        assert skicka(client, aid, uppgift(db, aid, "SVAR_HUVUDMAN"), {"svar": "Klart."}).status_code == 403
    # Ingen bockar av styrelsens begäran utan att svara: svaret ska bli en handling.
    if roll in ("BESLUTSFATTARE", "EHT"):
        byt(client, "HUVUDMAN")
        if not rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND mall = 'SVAR_HUVUDMAN'", (aid,)):
            assert begar(client, rid).status_code == 200
        byt(client, roll)
        r = client.post(f"/api/arenden/{aid}/uppgift/{uppgift(db, aid, 'SVAR_HUVUDMAN')}/klar", headers=cid(client))
        assert r.status_code == 409, r.text[:200]


def test_okand_anmalan_och_utan_inloggning(env):
    client, db = env
    byt(client, "HUVUDMAN")
    assert begar(client, 99999).status_code == 404
    assert bedom(client, 99999, bedomning="RACKER", beslutsform="SAMMANTRADE").status_code == 404
    client.cookies.clear()
    assert begar(client, 1).status_code in (401, 403)


def test_loggen_har_inga_namn_eller_fritext(env, klagomal_ai):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    # Brist i ett pågående ärende: bedömningen och en ny begäran till rektorn (båda sorterna i huvudman_steg).
    assert bedom(client, rid, bedomning="BRIST", text="Hemlig brist om Elev A", senast=SENAST,
                 beslutsform="SAMMANTRADE").status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM huvudman_steg WHERE anmalan_id = ?", (rid,)) == 2
    c = sqlite3.connect(db)
    rows = [" ".join(str(x) for x in r) for r in c.execute(
        "SELECT * FROM audit_logg WHERE tabell = 'huvudman_steg' OR (tabell = 'arende_uppgift' AND efter LIKE '%SVAR_HUVUDMAN%')")]
    c.close()
    assert rows
    for r in rows:
        assert "Hemlig" not in r and ELEV not in r and "Elev A" not in r, r


def test_klagomal_beslutet_blir_handling_och_styrelsen_bedomer_atgarden(env, klagomal_ai, monkeypatch):
    """HA6: beslutet blir en handling när klaganden får beskedet (TF 2 kap. 10 §), styrelsen bedömer att bristen är
    åtgärdad innan klagomålet kan avslutas (skollagen 4 kap. 7 §), och styrelsen får notiser."""
    from diarium import epost
    client, db = env
    skickat = []
    monkeypatch.setattr(epost, "installd", lambda: True)
    monkeypatch.setattr(epost, "skicka", lambda till, amne, text, **k: skickat.append((till, amne, text)))
    byt(client, "SYSADMIN")
    r = client.post("/api/installningar/skolregister", data={"eht_huvudman_epost": "huvudman@kommunen.se"}, headers=cid(client))
    assert r.status_code in (200, 204), r.text[:200]
    byt(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Klagomål om undervisningen", "typ": "KLAGOMAL"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'klagomal_nytt' AND lank = ?", (f"/klagomal/{aid}",)) >= 1

    def steg(s, **d):
        return client.post(f"/api/klagomal/{aid}/steg", data={"steg": s, **d}, headers=cid(client))
    assert steg("kvittera").status_code == 200
    byt(client, "HUVUDMAN")
    # Ändrat medvetet (K2–K4 i denna plan, genomgången 2026-11-15): beslutsform och datum för återrapporten krävs,
    # återrapporten har en text, och styrelsen väljer Räcker eller Räcker inte.
    assert steg("beslut", beslut_typ="BRIST", beslut_motivering="Undervisningen kom efter planeringen.",
                beslutsform="SAMMANTRADE", atgard_senast="2099-12-31").status_code == 200
    assert steg("aterkoppling").status_code == 200
    assert "Styrelsens beslut i klagomål" in " ".join(handlingar(db, aid))
    assert rader(db, "SELECT beslut_handling_id FROM klagomal WHERE arende_id = ?", (aid,))
    assert steg("atgard_bedomd", bedomning="RACKER").status_code == 409, "inget att bedöma innan rektorn har återrapporterat"
    byt(client, "BESLUTSFATTARE")
    assert steg("atgardad", atgard_text="Undervisningen följer nu planeringen.").status_code == 200
    assert steg("atgard_bedomd", bedomning="RACKER").status_code == 403, "rektorn bedömer inte sin egen åtgärd"
    till, amne, text = next(m for m in skickat if m[1].startswith("Rektorn har återrapporterat"))
    assert till == "huvudman@kommunen.se" and f"/klagomal/{aid}" in text and "Undervisningen" not in text
    # Ändrat medvetet (KR3, användaren 2026-11-21, docs/plan/2026-11-21_klagomal_vem_markerar.md): styrelsen avslutar
    # klagomålet, rektorn får 403. Hindret innan bristen är bedömd prövas som registratorn, som för in styrelsens steg.
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=cid(client))
    assert r.status_code == 403, r.text[:200]
    byt(client, "ADMIN")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=cid(client))
    assert r.status_code == 409 and "bedömt" in r.json()["detail"], r.text[:200]
    byt(client, "HUVUDMAN")
    att = html(client, "/huvudman").find(id="att-gora").get_text(" ", strip=True)
    assert "Bedöma att bristen är åtgärdad" in att
    s = html(client, f"/klagomal/{aid}")
    assert s.select_one("#klagomal-atgard-bedomd")
    assert steg("atgard_bedomd", bedomning="RACKER").status_code == 200
    byt(client, "ADMIN")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]


def test_styrelsen_far_veta_om_en_personuppgiftsincident(env):
    """HA7 (GDPR art. 5.2, 24, 33): huvudmannen är personuppgiftsansvarig. Styrelsen får en notis och ser 72-timmarsgränsen
    och om IMY-steget är gjort, men inte rubriken (den kan ha namn)."""
    from datetime import datetime
    client, db = env
    byt(client, "ADMIN")
    kannedom = (datetime.now() - timedelta(hours=10)).replace(second=0, microsecond=0)
    r = client.post("/api/arenden", data={"rubrik": f"Mejl om {ELEV} till fel mottagare", "typ": "PU_INCIDENT",
                                          "kannedom_at": kannedom.strftime("%Y-%m-%d %H:%M")}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal = 'huvudman_incident'") >= 1
    byt(client, "HUVUDMAN")
    s = html(client, "/huvudman")
    inc = s.select_one("#incidenter")
    assert inc, "incidenterna står på huvudmans sida"
    t = inc.get_text(" ", strip=True)
    assert rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,)) in t
    assert "timmar kvar" in t and "Inte gjort" in t
    assert ELEV not in s.get_text() and "fel mottagare" not in s.get_text()
    assert "Personuppgiftsincident" in s.select_one("#att-gora").get_text()
