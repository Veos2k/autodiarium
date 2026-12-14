"""Avgifter för kopior (16 § avgiftsförordningen): beräkning, statens avgifter, sidräkning, inställningar och rättelse."""
import pymupdf
from bs4 import BeautifulSoup

from diarium.db import connect, init_db
from diarium.service import STATENS_AVGIFTER, get_avgift, rakna_sidor
from diarium.store import Store
from test_flode import _post, _soup
from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_utlamning import _beslutad, _satt


def test_avgift_berakning_statens_sidor_och_tomma_falt(tmp_path):
    """Statens avgifter som standard, sidräkning i PDF, egna kr/sida samt None när skolan tömt fälten."""
    conn = connect(str(tmp_path / "t.db"))
    store = Store(str(tmp_path / "obj"))
    assert {r[0]: r[1] for r in conn.execute("SELECT nyckel, varde FROM installning WHERE nyckel LIKE 'avgift_%'")} == {
        **STATENS_AVGIFTER, "avgift_standard_satt": "1"}
    assert [get_avgift(conn, s) for s in (1, 9, 10, 11, 12, 25)] == [0.0, 0.0, 50.0, 52.0, 54.0, 80.0]

    # Utan grundavgift: kr per sida över gränsen, och PDF-sidor räknas (inte filer).
    conn.execute("DELETE FROM installning WHERE nyckel = 'avgift_grund_kr'")
    assert get_avgift(conn, 11) == 4.0
    d = pymupdf.open()
    for _ in range(3):
        d.new_page()
    sha = store.write(d.tobytes())
    conn.execute("INSERT INTO handling (riktning, allman_status, beskrivning) VALUES ('INKOMMEN','ALLMAN','x')")
    conn.execute("INSERT INTO fil (handling_id, sha256, mime, roll, skapad_at) VALUES (1, ?, 'application/pdf', 'ORIGINAL', '2027-01-01')", (sha,))
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_kopia_kr_per_sida', '2'), ('avgift_fri_sidor', '1')")
    assert rakna_sidor(conn, store, [1]) == 3 and get_avgift(conn, 3) == 4.0 and get_avgift(conn, 1) == 0.0
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_kopia_kr_per_sida', '3.5'), ('avgift_fri_sidor', '0')")
    assert get_avgift(conn, 2) == 7.0

    # Tömmer skolan fälten tas ingen avgift ut (None) och init_db fyller inte i igen.
    conn.execute("UPDATE installning SET varde = '' WHERE nyckel IN ('avgift_fri_sidor', 'avgift_grund_kr', 'avgift_kopia_kr_per_sida')")
    conn.commit()
    init_db(conn)
    assert get_avgift(conn, 2) is None
    conn.close()


def test_statens_avgifter_i_installningar_och_sankt_avgift_med_rattelse(env):
    """Följ statens avgifter på /installningar, sänkt avgift efter beslutet gäller i svaret och rättelse som ny handling."""
    client, db = env
    # 1. Sänkt avgift efter beslutet + rättelse som ny handling (före knappen "Följ statens avgifter").
    # K1 (2026-12-14, 2 § förordning 2026:1760): e-postutlämnande kostar bara för skannade pappershandlingar.
    _satt(db, "DELETE FROM installning WHERE nyckel = 'avgift_grund_kr'")
    _satt(db, "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_kopia_kr_per_sida', '5')")
    _satt(db, "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_fri_sidor', '0')")
    _satt(db, "UPDATE handling SET kanal = 'SKANNER'")
    bid = _beslutad(client, db)
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST' WHERE id = ?", bid)
    assert (rader(db, f"SELECT avgift_kr FROM begaran WHERE id = {bid}") or 0) > 0
    _satt(db, "UPDATE installning SET varde = '0' WHERE nyckel = 'avgift_kopia_kr_per_sida'")
    logga_in(client, "ADMIN")
    s = _soup(client, f"/begaran/{bid}")
    text = s.select_one("#svar-text").get_text()
    assert "Avgift: ingen." in text and "5,00 kr" not in text and "har sänkts sedan beslutet" in s.select_one(".avgift-svar").get_text()
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": text}).status_code == 200
    assert rader(db, f"SELECT avgift_kr FROM begaran WHERE id = {bid}") == 0.0

    _satt(db, "UPDATE begaran SET avgift_kr = 5 WHERE id = ?", bid)
    svar_id = rader(db, f"SELECT svar_handling_id FROM begaran WHERE id = {bid}")
    svar_text = rader(db, f"SELECT extraherad_text FROM fil WHERE handling_id = {svar_id}")
    form = _soup(client, f"/begaran/{bid}").select_one(f"#rattelse form[hx-post='/api/begaran/{bid}/rattelse']")
    assert form and "Det var fel" in form.select_one("textarea").get_text()
    r = _post(client, f"/api/begaran/{bid}/rattelse", {
        "text": form.select_one("textarea").get_text(),
        "ny_avgift": form.select_one("input[name=ny_avgift]")["value"],
        "sank_avgift": "1",
    })
    assert r.status_code == 200 and rader(db, f"SELECT beskrivning FROM handling WHERE id = {r.json()['handling_id']}").startswith("Rättelse till svaret")
    assert rader(db, f"SELECT avgift_kr FROM begaran WHERE id = {bid}") == 0.0
    assert rader(db, f"SELECT extraherad_text FROM fil WHERE handling_id = {svar_id}") == svar_text
    assert not _soup(client, f"/begaran/{bid}").select_one("#rattelse[open]")
    assert _post(client, f"/api/begaran/{bid}/rattelse", {"text": "x", "ny_avgift": "9", "sank_avgift": "1"}).status_code == 400

    # 2. Knappen "Följ statens avgifter" i /installningar.
    s_inst = BeautifulSoup(client.get("/installningar").text, "html.parser")
    form_st = s_inst.select_one("#avgifter form[hx-confirm]")
    assert form_st and "Följ statens avgifter" in form_st.get_text()
    r_st = _post(client, form_st["hx-post"], {})
    assert r_st.status_code == 200 and r_st.headers.get("HX-Refresh") == "true"
    s_inst2 = BeautifulSoup(client.get("/installningar").text, "html.parser")
    nu = s_inst2.select_one("#avgifter .avgift-nu").get_text(" ", strip=True)
    assert "Upp till 9 sidor är gratis. 10 sidor kostar 50 kr, och varje sida därutöver 2 kr" in nu
    assert "Gränsen för gratis kopior: 9 sidor" in nu and "Statens avgifter" in nu
    exempel = {tr.select("td")[0].get_text(): tr.select("td")[1].get_text() for tr in s_inst2.select(".avgift-exempel tbody tr")}
    assert exempel["9"] == "gratis" and exempel["10"] == "50 kr" and exempel["20"] == "70 kr"
    assert not s_inst2.select_one("#avgifter form[hx-confirm]")
