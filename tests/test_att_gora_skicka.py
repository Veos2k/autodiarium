"""Beslutsfattaren som har beslutat ska se steget Skicka på Idag (användaren 2026-10-19).
När beslutet är sparat men svaret inte är skickat, ska begäran stå under 4. Skicka – hos både
registratorn och den beslutsfattare som beslutade. Nya tester i ny fil; test_guide.py är grind.
"""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _besluta(c, bid, bo_id):
    row = c.execute("SELECT arende_id FROM begaran WHERE id = ?", (bid,)).fetchone()
    c.execute("UPDATE begaran SET status = 'BESLUTAD' WHERE id = ?", (bid,))
    c.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) "
              "VALUES (?, 'UTLAMNANDE', ?, '2026-10-19T10:00:00')", (row[0], str(bo_id)))
    c.commit()


def test_beslutsfattaren_ser_skicka_pa_idag(env):
    client, db = env
    from diarium.guide import att_gora
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    bo = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'BESLUTSFATTARE'").fetchone())
    bid = c.execute("SELECT id FROM begaran WHERE status = 'NY'").fetchone()[0]
    _besluta(c, bid, bo["id"])
    punkter = att_gora(c, bo)
    skick = [p for p in punkter if p["fas"] == "skicka"]
    assert [p["url"] for p in skick] == [f"/begaran/{bid}"], "steget ska listas under 4. Skicka, en gång"
    # Registratorn ser den fortfarande också.
    admin = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'ADMIN'").fetchone())
    assert f"/begaran/{bid}" in [p["url"] for p in att_gora(c, admin) if p["fas"] == "skicka"]
    # Och den syns på Idags sektion 4 för beslutsfattaren.
    logga_in(client, "BESLUTSFATTARE")
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    hrefs = [a["href"] for a in soup.select("#fas-skicka a")]
    assert f"/begaran/{bid}" in hrefs, "Idag 4. Skicka ska lista begäran"


def test_beslutsfattare_som_inte_beslutade_ser_inte_skicka(env):
    client, db = env
    from diarium.guide import att_gora
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    bo = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'BESLUTSFATTARE'").fetchone())
    bid = c.execute("SELECT id FROM begaran WHERE status = 'NY'").fetchone()[0]
    row = c.execute("SELECT arende_id FROM begaran WHERE id = ?", (bid,)).fetchone()
    c.execute("UPDATE begaran SET status = 'BESLUTAD' WHERE id = ?", (bid,))
    c.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) "
              "VALUES (?, 'UTLAMNANDE', '1', '2026-10-19T10:00:00')", (row[0],))
    c.commit()
    # Beslutat av någon annan (Rita) → inget skicka-steg för Bo, bara för registratorn.
    assert f"/begaran/{bid}" not in [p["url"] for p in att_gora(c, bo) if p["fas"] == "skicka"]


def test_den_som_sparade_svaret_far_ocksa_skicka_punkt_efter_beslut(env):
    """Svaret sparades av registratorn utan beslut (användaren 2026-10-20). När beslutet är fattat får
    både den som sparade svaret och den som fattade beslutet steget Skicka."""
    client, db = env
    from diarium.guide import att_gora
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    bo = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'BESLUTSFATTARE'").fetchone())
    admin = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'ADMIN'").fetchone())
    bid = c.execute("SELECT id FROM begaran WHERE status = 'NY' ORDER BY id").fetchone()[0]
    arende = c.execute("SELECT arende_id FROM begaran WHERE id = ?", (bid,)).fetchone()[0]
    c.execute("UPDATE begaran SET svar_utkast = ?, ingar_av = ? WHERE id = ?", ("Svaret", admin["id"], bid))
    c.execute("UPDATE begaran SET status = 'BESLUTAD' WHERE id = ?", (bid,))
    c.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) "
              "VALUES (?, 'UTLAMNANDE', ?, '2026-10-20T10:00:00')", (arende, str(bo["id"])))
    c.commit()
    for anv in (admin, bo):
        punkter = att_gora(c, anv)
        assert f"/begaran/{bid}" in [p["url"] for p in punkter if p["fas"] == "skicka"], \
            f"{anv['roll']} ska se steget Skicka"
