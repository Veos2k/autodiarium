"""E-post när något väntar (användaren 2026-10-24): personen väljer själv, mejlen har inga namn eller rubriker, nytt
mejlas en gång, och påminnelsen om det försenade kommer en gång per arbetsdag. 2026-11-19 (E7, E8): på utan eget val,
sorter att välja, och mejlen kommer från AI-assistenten."""
import os
import sqlite3
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401

STHLM = ZoneInfo("Europe/Stockholm")


def _uid(db, roll):
    return rader(db, f"SELECT id FROM anvandare WHERE roll = '{roll}' AND aktiv = 1 ORDER BY id LIMIT 1")


def test_valet_under_mitt_konto(env):
    client, db = env
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    form = s.select_one('#notiser form[hx-post="/api/konto/notiser"]')
    assert form and form.select_one("input[type=checkbox][name=epost_ny]") and form.select_one("input[type=checkbox][name=epost_paminn]")
    r = client.post("/api/konto/notiser", data={"epost_ny": "1", "epost_paminn": "1"}, headers=cid(client))
    assert r.status_code == 200
    uid = _uid(db, "EHT")
    assert sqlite3.connect(db).execute("SELECT epost_ny, epost_paminn FROM anvandare WHERE id = ?", (uid,)).fetchone() == (1, 1)
    assert client.post("/api/konto/notiser", data={"epost_ny": "ja"}, headers=cid(client)).status_code == 400
    logga_in(client, "REVISOR")
    assert not BeautifulSoup(client.get("/mitt-konto").text, "html.parser").select_one("#notiser")
    assert client.post("/api/konto/notiser", data={"epost_ny": "1"}, headers=cid(client)).status_code == 400


def test_nytt_mejlas_en_gang_utan_namn(env):
    client, db = env
    from diarium import epostnotis
    from diarium.db import connect
    logga_in(client, "EHT")
    client.post("/api/konto/notiser", data={"epost_ny": "1", "epost_paminn": "0"}, headers=cid(client))
    uid = _uid(db, "EHT")
    sqlite3.connect(db).execute("UPDATE anvandare SET epost = 'eva@skolan.example' WHERE id = ?", (uid,)).connection.commit()
    skickat = []
    nu = datetime.now(STHLM)
    conn = connect(db)
    assert epostnotis.nya(conn, nu, lambda *a: skickat.append(a)) == 0, "det som väntade redan när valet gjordes mejlas inte"
    aid = skapa_elevarende(client, "KRANKNING")
    rubrik = sqlite3.connect(db).execute("SELECT rubrik FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    assert epostnotis.nya(conn, nu, lambda *a: skickat.append(a)) == 1
    till, amne, text = skickat[0]
    assert till == "eva@skolan.example" and "nya saker väntar" in amne
    assert rubrik not in text and "Kränk" not in text, "inga rubriker eller sorter i mejlet"
    assert epostnotis.nya(conn, nu, lambda *a: skickat.append(a)) == 0, "samma sak mejlas inte igen"


def test_paminnelse_en_gang_per_arbetsdag(env):
    client, db = env
    from diarium import epostnotis
    from diarium.db import connect
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    uid = _uid(db, "EHT")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET epost = 'eva@skolan.example', epost_paminn = 1 WHERE id = ?", (uid,))
        c.execute("UPDATE arende_uppgift SET tidsmal_at = '2026-10-01' WHERE arende_id = ?", (aid,))
    skickat = []
    conn = connect(db)
    mandag_tidigt = datetime(2026, 10, 26, 6, 0, tzinfo=STHLM)
    assert epostnotis.paminn(conn, mandag_tidigt, lambda *a: skickat.append(a)) == 0, "inte före 7.30"
    mandag = datetime(2026, 10, 26, 8, 0, tzinfo=STHLM)
    assert epostnotis.paminn(conn, mandag, lambda *a: skickat.append(a)) == 1
    assert "försenade" in skickat[0][1] and "Tidsmålet har passerat" in skickat[0][2]
    assert epostnotis.paminn(conn, mandag.replace(hour=15), lambda *a: skickat.append(a)) == 0, "en gång per dag"
    lordag = datetime(2026, 10, 31, 9, 0, tzinfo=STHLM)
    assert epostnotis.paminn(conn, lordag, lambda *a: skickat.append(a)) == 0, "bara arbetsdagar"


def test_notiser_ar_pa_utan_eget_val_och_mejlar_inte_gammalt(env):
    """E7 (2026-11-19): mejlen om nya saker är på för den som inte själv har valt. Första gången räknas det som redan
    väntar som sett. Mejlet kommer från AI-assistenten och har dess underskrift (E8)."""
    client, db = env
    from diarium import epostnotis
    from diarium.db import connect
    logga_in(client, "EHT")
    uid = _uid(db, "EHT")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET epost = 'eva@skolan.example', epost_ny = 0, epost_valt = 0 WHERE id = ?", (uid,))
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_namn', 'Alba')")
    s = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    assert s.select_one("#notiser input[type=checkbox][name=epost_ny]").has_attr("checked")
    skickat = []
    nu = datetime.now(STHLM)
    conn = connect(db)
    skapa_elevarende(client, "KRANKNING")
    assert epostnotis.nya(conn, nu, lambda *a: skickat.append(a)) == 0, "utgångspunkten: det som väntade mejlas inte"
    skapa_elevarende(client, "FRANVARO")
    assert epostnotis.nya(conn, nu, lambda *a: skickat.append(a)) == 1
    assert skickat[0][2].rstrip().endswith("Hälsningar\nAlba (AI-assistent i Autodiarium)")


def test_personen_valjer_sorter(env):
    client, db = env
    from diarium import epostnotis
    from diarium.db import connect
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    rutor = s.select("#notis-sorter input[name=epost_sorter]")
    # Styrdokumentens sorter gäller bara styrelsens konton (styrelsens rum S7, docs/plan/2026-12-14_styrelsens_rum.md).
    assert [r["value"] for r in rutor] == [k for k in epostnotis.SORTER if k != "system" and k not in epostnotis.STYRELSE_SORTER]
    assert all(r.has_attr("checked") for r in rutor), "utan eget val: alla sorter"
    h = cid(client)
    assert client.post("/api/konto/notiser", data={"epost_sorter_val": "1", "epost_sorter": "system"}, headers=h).status_code == 400
    r = client.post("/api/konto/notiser", data={"epost_sorter_val": "1", "epost_sorter": ["begaran", "arende"]}, headers=h)
    assert r.status_code == 200
    uid = _uid(db, "ADMIN")
    rad = sqlite3.connect(db).execute("SELECT epost_ny, epost_valt, epost_sorter FROM anvandare WHERE id = ?", (uid,)).fetchone()
    assert rad == (1, 1, '["begaran", "arende"]'), "bara sorterna valda: mejlen är kvar på"
    s = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    assert [r["value"] for r in s.select("#notis-sorter input[checked]")] == ["begaran", "arende"]
    # En sort som inte är vald mejlas inte, och räknas som sett så att den inte mejlas senare.
    sqlite3.connect(db).execute("UPDATE anvandare SET epost = 'rita@skolan.example' WHERE id = ?", (uid,)).connection.commit()
    conn = connect(db)
    epostnotis.markera_sett(conn, uid, datetime.now(STHLM))
    conn.commit()
    conn.execute("DELETE FROM epost_notis WHERE anvandare_id = ? AND punkt = 'granska'", (uid,))
    conn.commit()
    punkter = epostnotis._punkter(conn, {"id": uid, "roll": "ADMIN"}, datetime.now(STHLM))
    skickat = []
    epostnotis.nya(conn, datetime.now(STHLM), lambda *a: skickat.append(a))
    assert any(p["id"] == "granska" for p in punkter), "demon har handlingar att granska"
    assert skickat == [], "granska är sorten inkommet, som inte är vald"
    assert conn.execute("SELECT 1 FROM epost_notis WHERE anvandare_id = ? AND punkt = 'granska'", (uid,)).fetchone()


def test_sorten_for_varje_punkt():
    from diarium.epostnotis import sort_for
    assert sort_for({"id": "b12-samla", "fas": "samla"}) == "begaran"
    assert sort_for({"id": "o3-kr", "fas": "skicka"}) == "overklagande"
    assert sort_for({"id": "u7", "fas": "eht"}) == "elevarende"
    assert sort_for({"id": "u7", "fas": "samla"}) == "arende"
    assert sort_for({"id": "inlamningar", "fas": "in"}) == "inkommet"
    assert sort_for({"id": "sys-epost", "fas": "system"}) == "system"
    assert sort_for({"id": "styrelsen", "fas": "prova"}) == "ovrigt"


def test_veckosammanfattning_pa_mandag_utan_namn(env):
    """docs/plan/2026-11-02_analys_hela_tjansten.md (5.3): frivilligt veckomejl på måndag morgon med antal och
    länkar, aldrig namn eller rubriker. Valet görs under Mitt konto (av från början)."""
    client, db = env
    from diarium import epostnotis
    from diarium.db import connect
    logga_in(client, "EHT")
    s = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    ruta = s.select_one('#notiser input[type=checkbox][name=epost_vecka]')
    assert ruta is not None and not ruta.has_attr("checked"), "frivilligt, av från början"
    assert client.post("/api/konto/notiser", data={"epost_vecka": "1"}, headers=cid(client)).status_code == 200
    uid = _uid(db, "EHT")
    assert sqlite3.connect(db).execute("SELECT epost_vecka FROM anvandare WHERE id = ?", (uid,)).fetchone()[0] == 1
    assert BeautifulSoup(client.get("/mitt-konto").text, "html.parser").select_one(
        '#notiser input[type=checkbox][name=epost_vecka]'
    ).has_attr("checked")
    aid = skapa_elevarende(client, "KRANKNING")
    rubrik = sqlite3.connect(db).execute("SELECT rubrik FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET epost = 'eva@skolan.example' WHERE id = ?", (uid,))
    skickat = []
    conn = connect(db)
    # Tisdag eller måndag före 7.30: inget mejl.
    assert epostnotis.vecka(conn, datetime(2026, 10, 27, 8, 0, tzinfo=STHLM), lambda *a: skickat.append(a)) == 0
    assert epostnotis.vecka(conn, datetime(2026, 10, 26, 7, 0, tzinfo=STHLM), lambda *a: skickat.append(a)) == 0
    # Måndag 08:00: ett mejl med antal, utan namn eller rubriker, en gång per vecka.
    mandag = datetime(2026, 10, 26, 8, 0, tzinfo=STHLM)
    assert epostnotis.vecka(conn, mandag, lambda *a: skickat.append(a)) == 1
    till, amne, text = skickat[0]
    assert till == "eva@skolan.example" and "Veckosammanfattning" in amne
    assert "Öppna elevärenden" in text and rubrik not in text and "Kränk" not in text
    assert epostnotis.vecka(conn, mandag.replace(hour=14), lambda *a: skickat.append(a)) == 0, "en gång per vecka"
    # Nästa måndag skickas det igen.
    assert epostnotis.vecka(conn, datetime(2026, 11, 2, 8, 0, tzinfo=STHLM), lambda *a: skickat.append(a)) == 1
    # Revisorn får aldrig veckomejl.
    logga_in(client, "REVISOR")
    assert client.post("/api/konto/notiser", data={"epost_vecka": "1"}, headers=cid(client)).status_code == 400


def test_provlasning_misslyckad_tva_ganger_mejlar_sysadmin(env):
    """Analysen 2026-11-02 (5.2): ett mejl till systemadministratören när provläsningen har misslyckats två gånger
    i rad. Inte vid ett enstaka fel, inte till andra roller, och inte två gånger för samma fel."""
    _, db = env
    from diarium import epostnotis
    from diarium.db import connect
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET epost = 'sam@skolan.example' WHERE roll = 'SYSADMIN'")
        c.execute("UPDATE anvandare SET epost = 'rita@skolan.example' WHERE roll = 'ADMIN'")
        c.execute("DELETE FROM jobb WHERE typ = 'PROVLAS'")
    c.close()

    def lagg_provlas(status, tid, fel=None):
        c2 = sqlite3.connect(db)
        with c2:
            c2.execute("INSERT INTO jobb (typ, status, skapad_at, klar_at, startad_av, args, fel) "
                       "VALUES ('PROVLAS', ?, ?, ?, 'SCHEMA', '{}', ?)", (status, tid, tid, fel))
        c2.close()

    skickat = []
    conn = connect(db)
    nu = datetime(2026, 11, 22, 8, 0, tzinfo=STHLM)

    # Ett fel: inget mejl ännu.
    lagg_provlas("FEL", "2026-11-15T02:30:00Z", "fil saknas")
    assert epostnotis.provlas_larm(conn, nu, lambda *a: skickat.append(a)) == 0
    assert not skickat

    # Två fel i rad: ett mejl till SYSADMIN (och bara SYSADMIN).
    lagg_provlas("FEL", "2026-11-22T02:30:00Z", "fil saknas")
    assert epostnotis.provlas_larm(conn, nu, lambda *a: skickat.append(a)) == 1
    assert len(skickat) == 1
    till, amne, text = skickat[0]
    assert till == "sam@skolan.example"
    assert "provläsning" in amne.lower() and "två" in text.lower()
    assert "/sakerhetskopia" in text or "Säkerhetskopia" in text

    # Samma fel igen: inget nytt mejl.
    assert epostnotis.provlas_larm(conn, nu, lambda *a: skickat.append(a)) == 0
    assert len(skickat) == 1

    # En lyckad provläsning återställer räknaren: ett nytt fel ger inget mejl, två nya ger nytt larm.
    lagg_provlas("KLAR", "2026-11-29T02:30:00Z")
    lagg_provlas("FEL", "2026-12-06T02:30:00Z", "databasen skadad")
    assert epostnotis.provlas_larm(conn, nu, lambda *a: skickat.append(a)) == 0
    lagg_provlas("FEL", "2026-12-13T02:30:00Z", "databasen skadad")
    assert epostnotis.provlas_larm(conn, nu, lambda *a: skickat.append(a)) == 1
    conn.close()


