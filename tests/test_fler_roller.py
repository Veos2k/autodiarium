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
