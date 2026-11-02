"""Ett elevärende där alla uppgifter är gjorda, och färgerna i listorna på /eht (användaren 2026-11-02):

- "7 av 7 uppgifter klara" stod längst ner i Väntar på dig med "Inga uppgifter för dig i ärendet", fast ärendet ska
  avslutas. Nu står det först, med en stor knapp Avsluta ärendet och ett förslag till texten, direkt i listan.
- Den som ansvarar för ärendet får en notis när rektorn har anmält kränkningen till huvudmannen.
- Samma färg betyder samma sak i rubriken och i listan: "Senast i dag" och "utan ansvarig" hade samma bruna färg.

Via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4)."""
import os
import sqlite3
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader  # noqa: E402,F401
from test_eht import byt  # noqa: E402,F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift  # noqa: E402


def _eht_sida(client):
    r = client.get("/eht")
    assert r.status_code == 200, r.text[:300]
    return BeautifulSoup(r.text, "html.parser")


def _gor_klart(db, aid, utom=None):
    """Förutsättning: ärendets uppgifter är gjorda (utom mallen `utom`). Stegen prövas var för sig i andra test."""
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-11-02T10:00:00+01:00' WHERE arende_id = ? AND klar_at IS NULL "
                  "AND COALESCE(mall, '') != ?", (aid, utom or ""))
    c.close()


def _mitt_arende(client, db):
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) == id_for_roll(db, "EHT")
    return aid


def test_klart_arende_avslutas_direkt_i_listan(env):
    client, db = env
    aid = _mitt_arende(client, db)
    annat = nytt_krankningsarende(client)  # har uppgifter kvar: ingen knapp
    assert client.post(f"/api/eht/arenden/{annat}/ta", headers=cid(client)).status_code == 200
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    _gor_klart(db, aid)
    s = _eht_sida(client)
    vantar = s.find(id="vantar")
    assert "1 klar att avsluta" in vantar.select_one("summary .bricka.ok").get_text()
    kort = vantar.select(".vantar-grupp")
    assert kort[0]["id"] == f"kort-{aid}" and "vantar-klar" in kort[0]["class"], "det som ska avslutas står först"
    form = kort[0].select_one(".vantar-avsluta form")
    assert form["hx-post"] == f"/api/arenden/{aid}/avsluta?stanna=1" and form.select_one("button").get_text(strip=True) == "Avsluta ärendet"
    assert "Inga uppgifter för dig" not in kort[0].get_text()
    assert vantar.find(id=f"kort-{annat}").select_one(".vantar-avsluta") is None
    # Fel roll (T3): revisorn får inte avsluta.
    byt(client, "REVISOR")
    r = client.post(f"/api/arenden/{aid}/avsluta?stanna=1", data={"anteckning": "Utrett och åtgärdat."}, headers=cid(client))
    assert r.status_code in (403, 404) and rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "OPPEN"
    byt(client, "EHT")
    r = client.post(f"/api/arenden/{aid}/avsluta?stanna=1", data={"anteckning": "Utrett och åtgärdat."}, headers=cid(client))
    assert r.status_code == 200 and r.headers.get("HX-Refresh") == "true" and "HX-Redirect" not in r.headers, r.text[:300]
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD"
    assert _eht_sida(client).find(id=f"kort-{aid}") is None
    # Från ärendets sida går man till ärendet som förut.
    _gor_klart(db, annat)
    r = client.post(f"/api/arenden/{annat}/avsluta", data={"anteckning": "Utrett och åtgärdat."}, headers=cid(client))
    assert r.status_code == 200 and r.headers.get("HX-Redirect") == f"/eht/arenden/{annat}"


def test_agaren_far_notis_nar_rektorn_anmalt(env):
    client, db = env
    aid = _mitt_arende(client, db)
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    _gor_klart(db, aid, utom="ANMAL_HUVUDMAN")
    byt(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", headers=cid(client)).status_code == 200
    eva = id_for_roll(db, "EHT")
    assert rader(db, "SELECT skal || ' ' || lank FROM notis WHERE anvandare_id = ? AND skal LIKE 'eht_%'", (eva,)) == \
        f"eht_klar_att_avsluta /eht/arenden/{aid}#avsluta"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal LIKE 'eht_%avsluta%'",
                 (id_for_roll(db, "BESLUTSFATTARE"),)) == 0, "rektorn själv får ingen"


def test_samma_farg_betyder_samma_sak(env):
    client, db = env
    aid = _mitt_arende(client, db)
    utan = nytt_krankningsarende(client)
    c = sqlite3.connect(db)
    with c:  # nästa uppgift ska vara klar i dag; det andra ärendet har ingen ansvarig och gott om tid
        c.execute("UPDATE arende_uppgift SET tidsmal_at = date('now', 'localtime') WHERE arende_id = ?", (aid,))
        c.execute("UPDATE arende_uppgift SET tidsmal_at = date('now', '+30 days') WHERE arende_id = ?", (utan,))
        c.execute("UPDATE arende SET tilldelad_id = NULL WHERE id = ?", (utan,))
    c.close()
    s = _eht_sida(client)
    rubrik = s.select_one("#arenden > summary")
    assert "1 senast i dag" in rubrik.select_one(".bricka.idag").get_text()
    assert "utan ansvarig" in rubrik.select_one(".bricka.info").get_text() and not rubrik.select(".bricka.varning")
    rad = s.find(id="arenden").find("a", href=f"/eht/arenden/{aid}").find_parent("tr")
    assert rad.select_one(".datumcell .bricka.idag").get_text() == "Senast i dag"
    assert s.select_one("#vantar > summary .bricka.idag")
