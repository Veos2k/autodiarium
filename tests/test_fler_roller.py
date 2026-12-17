"""Acceptanstester för flera roller per användare och snabbt rollbyte (beslut av användaren 2026-12-16).

Se plan: docs/plan/2026-12-16_fler_roller.md.
T1: Hela flödet via HTTP. T3: Rollkontroll (endast SYSADMIN ändrar roller, användare kan inte byta till otilldelad roll,
behörighetsgrindar följer aktiv roll). T4: Användarsynlig aktiv-roll-notis och rollmeny i sidhuvudet.
"""
import sqlite3

from bs4 import BeautifulSoup
from test_ui_flows import env, logga_in  # noqa: F401


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _id_for(db, roll):
    return sqlite3.connect(db).execute(
        "SELECT id FROM anvandare WHERE roll = ? AND aktiv = 1 ORDER BY id LIMIT 1", (roll,)
    ).fetchone()[0]


def test_sysadmin_lagger_till_tar_bort_roller_och_anvandare_byter_aktiv_roll(env):
    """Systemadmin lägger till extra roller; användaren växlar aktiv roll med tydlig notis och riktiga behörigheter."""
    client, db = env
    rita_id = _id_for(db, "ADMIN")
    sam_id = _id_for(db, "SYSADMIN")

    # T3: Vanlig registrator (ADMIN) får inte lägga till eller ta bort roller.
    logga_in(client, "ADMIN")
    assert client.post(f"/api/anvandare/{rita_id}/roller/lagg-till", data={"roll": "EHT"}, headers=_csrf(client)).status_code == 403
    # Användare med bara en roll ser ingen aktiv-roll-notis och kan inte byta till en roll hen saknar.
    s_en = BeautifulSoup(client.get("/").text, "html.parser")
    assert s_en.select_one("#aktiv-roll-notis") is None
    assert client.post("/api/byta-roll", data={"roll": "HUVUDMAN"}, headers=_csrf(client)).status_code == 403

    # T1: Systemadmin lägger till EHT och HUVUDMAN på Rita (ADMIN).
    logga_in(client, "SYSADMIN")
    r1 = client.post(f"/api/anvandare/{rita_id}/roller/lagg-till", data={"roll": "EHT"}, headers=_csrf(client))
    assert r1.status_code in (200, 204), r1.text
    r2 = client.post(f"/api/anvandare/{rita_id}/roller/lagg-till", data={"roll": "HUVUDMAN"}, headers=_csrf(client))
    assert r2.status_code in (200, 204), r2.text
    # Dubblett ger 400.
    assert client.post(f"/api/anvandare/{rita_id}/roller/lagg-till", data={"roll": "EHT"}, headers=_csrf(client)).status_code == 400
    # Kan inte ta bort sin egen SYSADMIN-roll.
    assert client.post(f"/api/anvandare/{sam_id}/roller/ta-bort", data={"roll": "SYSADMIN"}, headers=_csrf(client)).status_code == 400

    # Inställningar visar Ritas alla roller.
    s_inst = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s_inst.select_one(f"#roller-{rita_id}") is not None
    rad_text = s_inst.select_one(f"#roller-{rita_id}").find_parent("tr").get_text(" ")
    assert "Registrator" in rad_text and "Elevhälsoteamet" in rad_text and "Huvudman" in rad_text

    # T1 + T4: Rita loggar in och ser aktiv roll + rollväxlare i menyn och notisraden.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    s_admin = BeautifulSoup(client.get("/").text, "html.parser")
    assert s_admin.select_one("#aktiv-roll-etikett") is not None
    assert "Registrator" in s_admin.select_one("#aktiv-roll-etikett").get_text(" ")
    notis = s_admin.select_one("#aktiv-roll-notis")
    assert notis is not None and "Aktiv roll:" in notis.get_text(" ") and "Registrator" in notis.get_text(" ")
    assert s_admin.select_one('button[hx-post="/api/byta-roll"]') is not None

    # Rita byter till EHT: kommer in på /eht, stoppas från /installningar (T3), ser aktiv roll = Elevhälsa.
    r_eht = client.post("/api/byta-roll", data={"roll": "EHT"}, headers=_csrf(client))
    assert r_eht.status_code == 204 and r_eht.headers.get("HX-Redirect") == "/"
    assert client.get("/installningar").status_code == 403
    s_eht = BeautifulSoup(client.get("/eht").text, "html.parser")
    assert "Elevhälsoteamet" in s_eht.select_one("#aktiv-roll-notis").get_text(" ")

    # Rita byter från EHT direkt till HUVUDMAN (måste gå genom EHT_VAGAR!).
    r_hm = client.post("/api/byta-roll", data={"roll": "HUVUDMAN"}, headers=_csrf(client))
    assert r_hm.status_code == 204
    assert client.get("/eht").status_code == 403
    s_hm = BeautifulSoup(client.get("/huvudman").text, "html.parser")
    assert "Huvudman" in s_hm.select_one("#aktiv-roll-notis").get_text(" ")

    # Rita byter från HUVUDMAN tillbaka till ADMIN (måste gå genom HUVUDMAN_VAGAR!).
    r_back = client.post("/api/byta-roll", data={"roll": "ADMIN"}, headers=_csrf(client))
    assert r_back.status_code == 204
    assert client.get("/installningar").status_code == 200

    # Systemadmin tar bort EHT medan Rita har bytt tillbaka till EHT -> sessionens aktiv_roll återställs direkt!
    assert client.post("/api/byta-roll", data={"roll": "EHT"}, headers=_csrf(client)).status_code == 204
    rita_cookies = dict(client.cookies)
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    r_del = client.post(f"/api/anvandare/{rita_id}/roller/ta-bort", data={"roll": "EHT"}, headers=_csrf(client))
    assert r_del.status_code in (200, 204), r_del.text

    # Med Ritas session är EHT omedelbart borta (återgår till primärrollen ADMIN).
    client.cookies.clear()
    for k, v in rita_cookies.items():
        client.cookies.set(k, v)
    assert client.get("/installningar").status_code == 200
    assert client.post("/api/byta-roll", data={"roll": "EHT"}, headers=_csrf(client)).status_code == 403


def test_roll_befordrar_extra_roll_och_raknar_far_besluta_fran_alla_roller(env):
    """M5: byte av primärroll tar inte bort en roll som redan finns som extra, och far_besluta räknas på alla kvarvarande roller."""
    import json
    client, db = env
    bo = _id_for(db, "BESLUTSFATTARE")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET far_besluta = 1 WHERE id = ?", (bo,))
    c.close()
    logga_in(client, "SYSADMIN")
    assert client.post(f"/api/anvandare/{bo}/roller/lagg-till", data={"roll": "EHT"},
                       headers=_csrf(client)).status_code in (200, 204)
    r = client.post(f"/api/anvandare/{bo}/roll", data={"roll": "EHT"}, headers=_csrf(client))
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    roll, far = c.execute("SELECT roll, far_besluta FROM anvandare WHERE id = ?", (bo,)).fetchone()
    extra = [x[0] for x in c.execute("SELECT roll FROM anvandare_roll WHERE anvandare_id = ?", (bo,))]
    efter = json.loads(c.execute("SELECT efter FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = ? "
                                 "ORDER BY id DESC LIMIT 1", (str(bo),)).fetchone()[0])
    c.close()
    assert (roll, far) == ("EHT", 1), "den gamla primärrollen blir extra och beslutsrätten finns kvar"
    assert extra == ["BESLUTSFATTARE"]
    assert efter["roller"] == ["BESLUTSFATTARE", "EHT"]

    # Primärrollen byts till en roll utan beslutsrätt, men en extra roll med beslutsrätt finns kvar.
    eva = sqlite3.connect(db).execute("SELECT id FROM anvandare WHERE namn = 'Eva Elevhälsa'").fetchone()[0]
    assert client.post(f"/api/anvandare/{eva}/roller/lagg-till", data={"roll": "ADMIN"},
                       headers=_csrf(client)).status_code in (200, 204)
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET far_besluta = 1 WHERE id = ?", (eva,))
    c.close()
    assert client.post(f"/api/anvandare/{eva}/roll", data={"roll": "REVISOR"},
                       headers=_csrf(client)).status_code == 200
    c = sqlite3.connect(db)
    roll, far = c.execute("SELECT roll, far_besluta FROM anvandare WHERE id = ?", (eva,)).fetchone()
    extra = [x[0] for x in c.execute("SELECT roll FROM anvandare_roll WHERE anvandare_id = ?", (eva,))]
    c.close()
    assert (roll, far) == ("REVISOR", 1), "ADMIN finns kvar som extra roll och ger beslutsrätten"
    assert extra == ["ADMIN"]


def test_sista_sysadmin_raknas_pa_rollerna_efter_andringen(env):
    from diarium import api
    from diarium.db import connect
    client, db = env
    conn = connect(db)
    try:
        sam = conn.execute("SELECT id, namn, roll, aktiv FROM anvandare WHERE roll = 'SYSADMIN'").fetchone()
        assert api._sista_sysadmin(conn, sam, {"ADMIN"}) is True
        assert api._sista_sysadmin(conn, sam, {"SYSADMIN", "ADMIN"}) is False
    finally:
        conn.close()


def test_alla_roller_raknas_i_ansvar_semester_och_klagomal(env):
    """M3: ansvarig i elevärende, ställföreträdare, beredare och registratornotiser använder alla roller kontot har."""
    from diarium import klagomal, semesterlage, service
    from diarium.db import connect

    client, db = env
    rita = _id_for(db, "ADMIN")
    sam = _id_for(db, "SYSADMIN")
    hugo = _id_for(db, "HUVUDMAN")
    bo = _id_for(db, "BESLUTSFATTARE")
    logga_in(client, "SYSADMIN")
    assert client.post(f"/api/anvandare/{rita}/roller/lagg-till", data={"roll": "EHT"},
                       headers=_csrf(client)).status_code in (200, 204)
    assert client.post(f"/api/anvandare/{hugo}/roller/lagg-till", data={"roll": "EHT"},
                       headers=_csrf(client)).status_code in (200, 204)
    assert client.post(f"/api/anvandare/{bo}/roller/lagg-till", data={"roll": "ADMIN"},
                       headers=_csrf(client)).status_code in (200, 204)

    conn = connect(db)
    try:
        assert service._elevarende_ansvarig(conn, "ELEVHALSA", ("ANVANDARE", str(rita))) == rita
        assert service._kan_ansvara(conn, rita, typ="ELEVHALSA") == rita
        assert any(k["id"] == hugo for k in semesterlage.kandidater(conn, rita))
        semesterlage.spara(conn, rita, "2099-12-31", hugo, sam)
        assert semesterlage.aktiv_ersattare(conn, rita)["id"] == hugo
    finally:
        conn.close()

    logga_in(client, "ADMIN")
    aid = client.post("/api/arenden", data={"rubrik": "Klagomål om undervisning", "typ": "KLAGOMAL"},
                      headers=_csrf(client)).json()["id"]
    r = client.post(f"/api/klagomal/{aid}/falt", data={"beredare_id": str(bo)}, headers=_csrf(client))
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    assert c.execute("SELECT beredare_id FROM klagomal WHERE arende_id = ?", (aid,)).fetchone()[0] == bo
    c.close()
    conn = connect(db)
    try:
        klagomal._notis_registrator_tvatt(conn, aid)
        assert conn.execute("SELECT 1 FROM notis WHERE anvandare_id = ? AND skal = 'klagomal_tvatt_vantar'",
                            (bo,)).fetchone()
    finally:
        conn.close()


def test_anvandarens_roller_doljer_bara_saknad_tabell_och_visa_som_har_alla_roller(env):
    """L3: bara en saknad anvandare_roll-tabell ger primärrollen; andra databasfel syns. Visa som visar alla roller."""
    import pytest
    from diarium import auth
    from diarium.db import connect

    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    assert auth.anvandarens_roller(c, 1, "ADMIN") == ["ADMIN"]
    c.execute("CREATE TABLE anvandare_roll (anvandare_id INTEGER)")
    with pytest.raises(sqlite3.OperationalError):
        auth.anvandarens_roller(c, 1, "ADMIN")
    c.close()

    client, db = env
    rita = _id_for(db, "ADMIN")
    sam = _id_for(db, "SYSADMIN")
    logga_in(client, "SYSADMIN")
    assert client.post(f"/api/anvandare/{rita}/roller/lagg-till", data={"roll": "EHT"},
                       headers=_csrf(client)).status_code in (200, 204)
    conn = connect(db)
    try:
        som = auth._som(conn, {"id": sam, "namn": "Sam Systemadmin", "inlogg": "test"},
                        rita)
        assert som["roll"] == "ADMIN" and som["primar_roll"] == "ADMIN"
        assert som["roller"] == ["ADMIN", "EHT"]
    finally:
        conn.close()
