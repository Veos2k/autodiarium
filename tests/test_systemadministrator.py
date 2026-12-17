"""Rollen systemadmin (användarens beslut 2026-10-03).

Systemadminen gör allt som registratorn gör, och dessutom det som gäller hela systemet: användare och roller,
säkerhetskopior och systemets tema. Bara systemadminen byter roll, och varje byte loggas.
"""
import json

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader, beslut_url  # noqa: F401


def _post(client, url, data=None):
    return client.post(url, data=data or {}, headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"},
                       follow_redirects=False)


def test_registratorn_ser_inte_systemdelarna(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s.find(id="anvandare") is None and s.find(id="utseende") is None and s.find(id="sakerhetskopia") is None
    assert s.find(id="vem-far-besluta") is not None, "delegationen hör till registreringen"
    assert client.get("/sakerhetskopia", follow_redirects=False).status_code == 403
    for url, data in (("/api/anvandare", {"namn": "X Y", "roll": "REVISOR", "token": "x-kod-1234"}),
                      ("/api/installningar/tema", {"tema": "galax"}), ("/api/sakerhetskopia/jobb", {"typ": "KOPIA"})):
        assert _post(client, url, data).status_code == 403, url
    # Registreringens inställningar finns kvar hos registratorn.
    assert _post(client, "/api/installningar/uppgifter", {"avgift_fri_sidor": "5"}).status_code == 200


def test_bara_systemadministratoren_byter_roll_och_det_loggas(env):
    client, db = env
    bo = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE'")
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/anvandare/{bo}/roll", {"roll": "REVISOR"}).status_code == 403
    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s.find("form", attrs={"hx-post": f"/api/anvandare/{bo}/roll"}) is not None
    assert _post(client, f"/api/anvandare/{bo}/roll", {"roll": "FEL"}).status_code == 400
    r = _post(client, f"/api/anvandare/{bo}/roll", {"roll": "ADMIN"})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT roll FROM anvandare WHERE id = {bo}") == "ADMIN"
    rad = rader(db, f"SELECT fore || ' -> ' || efter FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = '{bo}' "
                    "ORDER BY id DESC LIMIT 1")
    assert '"roll": "BESLUTSFATTARE"' in rad and '"roll": "ADMIN"' in rad


def test_revisor_tappar_ratten_att_besluta(env):
    client, db = env
    rita = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN'")
    import sqlite3
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET far_besluta = 1 WHERE id = ?", (rita,))
    c.close()
    logga_in(client, "SYSADMIN")
    assert _post(client, f"/api/anvandare/{rita}/roll", {"roll": "REVISOR"}).status_code == 200
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {rita}") == 0
    efter = json.loads(rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'anvandare' AND rad_id = '{rita}' "
                                 "ORDER BY id DESC LIMIT 1"))
    assert efter == {"roll": "REVISOR", "roller": ["REVISOR"], "far_besluta": 0}


def test_egen_roll_och_sista_systemadministratoren(env):
    client, db = env
    sam = rader(db, "SELECT id FROM anvandare WHERE roll = 'SYSADMIN'")
    logga_in(client, "SYSADMIN")
    r = _post(client, f"/api/anvandare/{sam}/roll", {"roll": "ADMIN"})
    assert r.status_code == 400 and "egen roll" in r.json()["detail"]
    # Med en till systemadmin: hen kan inte heller göra Sam till något annat förrän det finns två.
    rita = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN'")
    assert _post(client, f"/api/anvandare/{rita}/roll", {"roll": "SYSADMIN"}).status_code == 200
    import sqlite3
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET aktiv = 0 WHERE id = ?", (rita,))
    c.close()
    r = _post(client, f"/api/anvandare/{rita}/roll", {"roll": "ADMIN"})
    assert r.status_code == 200, "en avstängd systemadmin räknas inte som den sista"


def test_systemadministratoren_gor_allt_som_registratorn_gor(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    for url in ("/", "/sok", beslut_url(db), "/skapa", "/installningar", "/sakerhetskopia", "/installningar/ihp"):
        assert client.get(url, follow_redirects=False).status_code == 200, url


def test_gammal_databas_far_en_systemadministrator(tmp_path):
    import sqlite3
    from diarium.db import connect
    p = str(tmp_path / "gammal.db")
    c = connect(p)
    c.close()
    # Bygg en tabell som i en äldre version: CHECK utan SYSADMIN, och en registrator.
    c = sqlite3.connect(p)
    sql = c.execute("SELECT sql FROM sqlite_master WHERE name = 'anvandare'").fetchone()[0]
    with c:
        c.execute("PRAGMA foreign_keys=OFF")
        c.execute("DROP TABLE anvandare")
        c.execute(sql.replace("'SYSADMIN',", ""))
        c.execute("INSERT INTO anvandare (namn, roll) VALUES ('Rita', 'ADMIN'), ('Ragnar', 'ADMIN')")
    c.close()
    c = connect(p)
    assert [tuple(r) for r in c.execute("SELECT namn, roll FROM anvandare ORDER BY id")] == [("Rita", "SYSADMIN"),
                                                                                         ("Ragnar", "ADMIN")]
    assert "SYSADMIN" in c.execute("SELECT sql FROM sqlite_master WHERE name = 'anvandare'").fetchone()[0]
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'anvandare' AND efter LIKE '%SYSADMIN%'").fetchone()[0] == 1
    c.close()
    c = connect(p)  # andra gången: ingenting ändras
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'anvandare' AND efter LIKE '%SYSADMIN%'").fetchone()[0] == 1


def test_databas_utan_eht_far_rollen(tmp_path):
    """En databas från före elevhälsoteamet (2026-10-21): CHECK utan EHT. Den byggs om, användarna står kvar, och ingen
    blir systemadmin på nytt."""
    import sqlite3
    from diarium.db import connect
    p = str(tmp_path / "utan_eht.db")
    connect(p).close()
    c = sqlite3.connect(p)
    sql = c.execute("SELECT sql FROM sqlite_master WHERE name = 'anvandare'").fetchone()[0]
    with c:
        c.execute("PRAGMA foreign_keys=OFF")
        c.execute("DROP TABLE anvandare")
        c.execute(sql.replace(",'EHT'", "").replace(",'HUVUDMAN'", ""))
        c.execute("INSERT INTO anvandare (namn, roll) VALUES ('Sam', 'SYSADMIN'), ('Rita', 'ADMIN')")
    c.close()
    c = connect(p)
    assert "'EHT'" in c.execute("SELECT sql FROM sqlite_master WHERE name = 'anvandare'").fetchone()[0]
    assert [tuple(r) for r in c.execute("SELECT namn, roll FROM anvandare ORDER BY id")] == [("Sam", "SYSADMIN"),
                                                                                         ("Rita", "ADMIN")]
    with c:
        c.execute("INSERT INTO anvandare (namn, roll) VALUES ('Eva', 'EHT')")
        c.execute("INSERT INTO anvandare (namn, roll) VALUES ('Hugo', 'HUVUDMAN')")  # rollen från 2026-10-24 kväll
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'anvandare' AND efter LIKE '%SYSADMIN%'").fetchone()[0] == 0
    c.close()


def test_anvandarandringar_tar_skrivlas_fore_sista_sysadmin_kontrollen(env, monkeypatch):
    """M4: BEGIN IMMEDIATE före SELECT av användaren och kontrollen av sista systemadminen."""
    import diarium.api as api

    client, db = env
    bo = rader(db, "SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE'")
    spår = []
    ursprunglig = api.get_db

    def get_db():
        conn = ursprunglig()
        conn.set_trace_callback(spår.append)
        return conn

    monkeypatch.setattr(api, "get_db", get_db)
    logga_in(client, "SYSADMIN")
    assert _post(client, f"/api/anvandare/{bo}/inaktivera").status_code == 200
    i = spår.index("BEGIN IMMEDIATE")
    assert any(s.startswith("SELECT id, namn, roll, aktiv FROM anvandare") for s in spår[i + 1:])
    spår.clear()
    assert _post(client, f"/api/anvandare/{bo}/ta-bort").status_code == 204
    i = spår.index("BEGIN IMMEDIATE")
    assert any(s.startswith("SELECT * FROM anvandare") for s in spår[i + 1:])
