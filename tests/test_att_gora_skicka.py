"""Steget Skicka på Idag efter beslut.

Ändrat medvetet (beslut av användaren 2026-12-03, docs/plan/2026-12-03_beslutsfattare_klar_med_sin_del.md, BK4):
Tidigare (2026-10-19) fick beslutsfattaren alltid begäran under 4. Skicka på Idag efter sitt beslut.
Nu tar aktiv registrator (ADMIN) över 4. Skicka så att beslutsfattaren tydligt är klar med sin del på Idag;
beslutsfattaren får 4. Skicka på Idag bara när begäran är tilldelad hen, när ingen aktiv registrator finns,
eller när hen själv sparat svaret (ingar_av).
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
    # Med aktiv registrator och utan tilldelning till Bo: registratorn får 4. Skicka, inte Bo (BK4).
    admin = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'ADMIN'").fetchone())
    assert f"/begaran/{bid}" in [p["url"] for p in att_gora(c, admin) if p["fas"] == "skicka"]
    assert f"/begaran/{bid}" not in [p["url"] for p in att_gora(c, bo) if p["fas"] == "skicka"]
    # När begäran är tilldelad Bo: Bo ser den under 4. Skicka på Idag.
    c.execute("UPDATE begaran SET tilldelad_id = ? WHERE id = ?", (bo["id"], bid))
    c.commit()
    skick = [p for p in att_gora(c, bo) if p["fas"] == "skicka"]
    assert [p["url"] for p in skick] == [f"/begaran/{bid}"], "tilldelad begäran ska listas under 4. Skicka"
    logga_in(client, "BESLUTSFATTARE")
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    hrefs = [a["href"] for a in soup.select("#fas-skicka a")]
    assert f"/begaran/{bid}" in hrefs, "Idag 4. Skicka ska lista tilldelad begäran"
    # Utan aktiv registrator (liten skola): Bo ser 4. Skicka även utan tilldelning.
    c.execute("UPDATE begaran SET tilldelad_id = NULL WHERE id = ?", (bid,))
    c.execute("UPDATE anvandare SET aktiv = 0 WHERE roll = 'ADMIN'")
    c.commit()
    assert f"/begaran/{bid}" in [p["url"] for p in att_gora(c, bo) if p["fas"] == "skicka"]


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
    """När registratorn sparade svaret och Bo fattade beslutet får registratorn steget Skicka (BK4);
    när Bo själv sparat svaret (ingar_av) får även Bo steget Skicka."""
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
    assert f"/begaran/{bid}" in [p["url"] for p in att_gora(c, admin) if p["fas"] == "skicka"]
    assert f"/begaran/{bid}" not in [p["url"] for p in att_gora(c, bo) if p["fas"] == "skicka"]
    # Sparade Bo själv svaret står den också hos Bo.
    c.execute("UPDATE begaran SET ingar_av = ? WHERE id = ?", (bo["id"], bid))
    c.commit()
    assert f"/begaran/{bid}" in [p["url"] for p in att_gora(c, bo) if p["fas"] == "skicka"]
