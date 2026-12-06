"""Sedan sist på Idag (användaren 2026-10-07): visar också vad andra användare har gjort sedan förra inloggningen,
högst 10 på Idag och resten på sidan Sedan sist. Egna åtgärder, AI-stödets åtgärder, inloggningar, läsningar och chatt
visas inte. En äldre handling med dold beskrivning visas bara med sitt nummer."""
import json
import sqlite3

from bs4 import BeautifulSoup

from diarium.db import logg
from diarium.handelser import andras_handelser
from test_notiser import _anv, conn  # noqa: F401
from test_ui_flows import env, logga_in  # noqa: F401

FORR = "2000-01-01T00:00:00+00:00"


def _dnr(conn, hid=1):
    """Handlingens diarienummer, som Sedan sist visar (2026-0000-00001)."""
    from diarium.service import diarienummer
    r = conn.execute("SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                     "WHERE h.id = ?", (hid,)).fetchone()
    return diarienummer(r[0], r[1])


def test_andras_handelser_visar_bara_andra_personers_atgarder(conn):
    rita, rolf = _anv(conn, "Rita"), _anv(conn, "Rolf")
    conn.execute("UPDATE handling SET beskrivning = 'Faktura – läromedel' WHERE id = 1")
    logg(conn, "ANVANDARE", "UPDATE", "handling", 1, aktor_id=str(rolf["id"]))
    logg(conn, "ANVANDARE", "UPDATE", "handling", 1, aktor_id=str(rita["id"]))   # egen: visas inte
    logg(conn, "AI", "UPDATE", "handling", 1)                                      # AI-stödet: visas inte
    logg(conn, "ANVANDARE", "INLOGG", "anvandare", rolf["id"], aktor_id=str(rolf["id"]))
    logg(conn, "ANVANDARE", "READ", "fil", 1, aktor_id=str(rolf["id"]))
    conn.commit()
    h = andras_handelser(conn, rita, FORR)
    assert [(x["skal"], x["lank"]) for x in h] == [(f"Rolf ändrade handling {_dnr(conn)}: Faktura – läromedel", "/handlingar/1")]
    # Återöppnat ärende får texten "öppnade igen" och överklagande slår upp via _overklagande (handelser.py).
    conn.execute("INSERT INTO arende (id, arende_nr, rubrik, status, oppnad_at) VALUES (99, '2027-0099', 'Skolskjuts', 'OPPEN', '2027-02-01T10:00:00+01:00')")
    logg(conn, "ANVANDARE", "UPDATE", "arende", 99, efter=json.dumps({"status": "OPPEN"}), aktor_id=str(rolf["id"]))
    logg(conn, "ANVANDARE", "UPDATE", "overklagande", 999, efter=json.dumps({"status": "OVERKLAGAD"}), aktor_id=str(rolf["id"]))
    conn.commit()
    assert any("öppnade igen" in x["skal"] for x in andras_handelser(conn, rita, FORR))
    # Bara det som hänt efter förra inloggningen.
    assert andras_handelser(conn, rita, "2999-01-01T00:00:00+00:00") == []


def test_dold_beskrivning_visas_inte(conn):
    rita, rolf = _anv(conn, "Rita"), _anv(conn, "Rolf")
    conn.execute("UPDATE handling SET beskrivning = 'Gammal text', sekretess_lagrum = ?, sekretess_falt = ? WHERE id = 1",
                 (json.dumps(["OSL 23:2"]), json.dumps(["beskrivning"])))
    logg(conn, "ANVANDARE", "CREATE", "handling", 1, aktor_id=str(rolf["id"]))
    conn.commit()
    assert [x["skal"] for x in andras_handelser(conn, rita, FORR)] == [f"Rolf registrerade handling {_dnr(conn)}"]


def test_samma_atgard_pa_samma_rad_visas_en_gang(conn):
    rita, rolf = _anv(conn, "Rita"), _anv(conn, "Rolf")
    for _ in range(3):
        logg(conn, "ANVANDARE", "UPDATE", "handling", 1, aktor_id=str(rolf["id"]))
    conn.commit()
    assert len(andras_handelser(conn, rita, FORR)) == 1


def test_idag_visar_tio_och_sidan_sedan_sist_alla(env):
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    bo = c.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE'").fetchone()[0]
    hids = [r[0] for r in c.execute("SELECT id FROM handling ORDER BY id LIMIT 12")]
    assert len(hids) == 12
    for hid in hids:
        logg(c, "ANVANDARE", "UPDATE", "handling", hid, aktor_id=str(bo))
    c.commit()
    c.close()
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/", headers={"Accept": "text/html"}).text, "html.parser")
    sek = s.select_one("#sedan-sist")
    # Hopfälld från början, med antalet i rubriken (användaren 2026-10-23).
    assert sek.name == "details" and not sek.has_attr("open")
    assert "händelser" in sek.select_one("summary .begaran-meta").get_text()
    rader = sek.select("ul.handelser li")
    assert len(rader) == 10
    assert all(li.select_one("small.handelse-tid") for li in rader), "datum och tid på en egen rad"
    assert any("Bo Beslutsfattare ändrade handling" in li.get_text() for li in rader)
    visa = sek.select_one('a[href="/sedan-sist"]')
    assert visa and visa.get_text(strip=True).startswith("Visa alla ")
    alla = BeautifulSoup(client.get("/sedan-sist", headers={"Accept": "text/html"}).text, "html.parser")
    assert len(alla.select("ul.handelser li")) >= 12
    assert alla.select_one("h1").get_text(strip=True) == "Sedan sist"


def test_installningar_lankas_bara_for_registratorn(conn):
    """Bara registratorn kan öppna Inställningar. Beslutsfattaren ser händelsen, men utan länk (annars 403)."""
    rita, rolf, bo = _anv(conn, "Rita"), _anv(conn, "Rolf"), _anv(conn, "Bo")
    logg(conn, "ANVANDARE", "UPDATE", "anvandare", rolf["id"], aktor_id=str(rita["id"]))
    conn.commit()
    assert [(x["skal"], x["lank"]) for x in andras_handelser(conn, bo, FORR)] == [("Rita ändrade användaren Rolf", None)]
    assert [x["lank"] for x in andras_handelser(conn, rolf, FORR)] == ["/installningar"]
