"""Avgifter för kopior (användaren 2026-10-09).

1. Skolan kan följa statens avgifter (16 § avgiftsförordningen): upp till 9 sidor gratis, 10 sidor 50 kr, sedan 2 kr
   per sida. Gränsen och vad en beställning kostar står tydligt under Inställningar.
2. Avgiften sänktes till 0 efter beslutet, men svaret sa 5 kr. Nu gäller den lägre avgiften i svaret.
3. Ett skickat svar ändras aldrig. En rättelse blir en ny handling i ärendet, och avgiften kan sänkas.
"""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_flode import _post, _soup
from test_utlamning import _beslutad, _satt


def test_statens_avgifter_raknas_ratt(tmp_path):
    from diarium.db import connect
    from diarium.service import STATENS_AVGIFTER, get_avgift
    conn = connect(str(tmp_path / "t.db"))
    # Sedan 2026-10-23 sätts statens avgifter redan när databasen skapas (användaren: "förvalt"). OR REPLACE: samma värden.
    for k, v in STATENS_AVGIFTER.items():
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (k, v))
    assert [get_avgift(conn, s) for s in (1, 9, 10, 11, 25)] == [0.0, 0.0, 50.0, 52.0, 80.0]
    # Utan grundavgift: som förut, kr per sida över gränsen.
    conn.execute("DELETE FROM installning WHERE nyckel = 'avgift_grund_kr'")
    assert get_avgift(conn, 11) == 4.0


def test_folj_statens_avgifter_i_installningar(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    form = s.select_one("#avgifter form[hx-confirm]")
    assert form and "Följ statens avgifter" in form.get_text()
    r = _post(client, form["hx-post"], {})
    assert r.status_code == 200 and r.headers.get("HX-Refresh") == "true"
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    nu = s.select_one("#avgifter .avgift-nu").get_text(" ", strip=True)
    assert "Upp till 9 sidor är gratis. 10 sidor kostar 50 kr, och varje sida därutöver 2 kr" in nu
    assert "Gränsen för gratis kopior: 9 sidor" in nu and "Statens avgifter" in nu
    exempel = {tr.select("td")[0].get_text(): tr.select("td")[1].get_text() for tr in s.select(".avgift-exempel tbody tr")}
    assert exempel["9"] == "gratis" and exempel["10"] == "50 kr" and exempel["20"] == "70 kr"
    assert not s.select_one("#avgifter form[hx-confirm]"), "knappen behövs inte när statens avgifter redan gäller"


def test_sankt_avgift_efter_beslutet_galler_i_svaret_och_rattelse(env):
    client, db = env
    # Statens avgifter är förvalda sedan 2026-10-23. Här prövas en skola med bara kr per sida: grundavgiften tas bort.
    _satt(db, "DELETE FROM installning WHERE nyckel = 'avgift_grund_kr'")
    _satt(db, "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_kopia_kr_per_sida', '5')")
    _satt(db, "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_fri_sidor', '0')")
    bid = _beslutad(client, db)
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST' WHERE id = ?", bid)
    fore = rader(db, f"SELECT avgift_kr FROM begaran WHERE id = {bid}")
    assert fore and fore > 0, "beslutet räknade en avgift"
    # Avgiften sänks till 0 efter beslutet: svaret tar den lägre.
    _satt(db, "UPDATE installning SET varde = '0' WHERE nyckel = 'avgift_kopia_kr_per_sida'")
    logga_in(client, "ADMIN")
    s = _soup(client, f"/begaran/{bid}")
    text = s.select_one("#svar-text").get_text()
    assert "Avgift: ingen." in text and "5,00 kr" not in text
    assert "har sänkts sedan beslutet" in s.select_one(".avgift-svar").get_text()
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": text}).status_code == 200
    assert rader(db, f"SELECT avgift_kr FROM begaran WHERE id = {bid}") == 0.0

    # Ett svar som redan sa en för hög avgift: rättelse som ny handling, svaret ändras inte.
    _satt(db, "UPDATE begaran SET avgift_kr = 5 WHERE id = ?", bid)
    svar_id = rader(db, f"SELECT svar_handling_id FROM begaran WHERE id = {bid}")
    svar_text = rader(db, f"SELECT extraherad_text FROM fil WHERE handling_id = {svar_id}")
    s = _soup(client, f"/begaran/{bid}")
    form = s.select_one(f"#rattelse form[hx-post='/api/begaran/{bid}/rattelse']")
    assert form and "Det var fel" in form.select_one("textarea").get_text()
    data = {"text": form.select_one("textarea").get_text(), "ny_avgift": form.select_one("input[name=ny_avgift]")["value"],
            "sank_avgift": "1"}
    r = _post(client, f"/api/begaran/{bid}/rattelse", data)
    assert r.status_code == 200, r.text
    hid = r.json()["handling_id"]
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}").startswith("Rättelse till svaret")
    assert rader(db, f"SELECT avgift_kr FROM begaran WHERE id = {bid}") == 0.0
    assert rader(db, f"SELECT extraherad_text FROM fil WHERE handling_id = {svar_id}") == svar_text, "svaret ändras aldrig"
    assert not _soup(client, f"/begaran/{bid}").select_one("#rattelse[open]"), "inget mer att rätta om avgiften"
    # Avgiften kan inte höjas i en rättelse.
    assert _post(client, f"/api/begaran/{bid}/rattelse", {"text": "x", "ny_avgift": "9", "sank_avgift": "1"}).status_code == 400
