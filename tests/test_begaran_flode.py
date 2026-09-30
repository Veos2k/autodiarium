"""Gate (senior): begäran som arbetsflöde. Alla som arbetar med begäran samlar handlingar (lägger till, tar bort).
Det finns ingen överlämning: en öppen begäran med handlingar står i Beslut-kön. AI:ns förslag beslutas aldrig av sig självt.
Rör inte denna fil – gör koden rätt i stället.
"""
import json
import sqlite3

from test_ui_flows import env, logga_in, rader  # noqa: F401
from fastapi.testclient import TestClient


def _post(client, url, data=None, hx=True):
    h = {"X-CSRF": client.cookies.get("csrf")}
    if hx:
        h["HX-Request"] = "true"
    return client.post(url, data=data or {}, headers=h, follow_redirects=False)


def _karin(db):
    return rader(db, "SELECT id FROM handling WHERE avsandare LIKE '%karin.s@%'")


def _utredning(db):
    return rader(db, "SELECT handling_id FROM fil WHERE ursprungsnamn = 'dokument_1.pdf'")


def _ny(client, db, **extra):
    data = {"kanal": "MEJL", "typ": "TF", "kalla_handling_id": _karin(db), **extra}
    r = _post(client, "/api/begaran", data)
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    assert r.headers.get("HX-Redirect") == f"/begaran/{bid}"
    return bid


def test_starta_fran_handling_utan_egen_text(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _ny(client, db, sokande="Karin Svensson", kontakt="karin.s@example.se")
    assert rader(db, f"SELECT kalla_handling_id FROM begaran WHERE id = {bid}") == _karin(db)
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "NY"
    assert rader(db, f"SELECT sokande FROM begaran WHERE id = {bid}") == "Karin Svensson"
    assert rader(db, f"SELECT sokande_kontakt FROM begaran WHERE id = {bid}") == "karin.s@example.se"
    # Utan källa krävs en text, som förut.
    r = _post(client, "/api/begaran", {"kanal": "TELEFON", "typ": "TF", "text": " "})
    assert r.status_code == 400
    # Källan måste finnas.
    r = _post(client, "/api/begaran", {"kanal": "MEJL", "typ": "TF", "kalla_handling_id": "999999"})
    assert r.status_code == 400
    # Samma handling blir inte två begäranden (2026-09-30): en människa får ett fel, AI-stödet får den som finns
    r = _post(client, "/api/begaran", {"kanal": "MEJL", "typ": "TF", "kalla_handling_id": str(_karin(db))})
    assert r.status_code == 409 and "redan registrerad som begäran" in r.text
    from diarium.service import begaran_skapa
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    fore = c.execute("SELECT COUNT(*) FROM begaran").fetchone()[0]
    assert begaran_skapa(c, kalla_handling_id=_karin(db), text="x", aktor=("AI", "AI"))[0] == bid
    assert c.execute("SELECT COUNT(*) FROM begaran").fetchone()[0] == fore
    c.close()
    # Önskad form väljs i listan (förut sparades vilken text som helst, och sidan visade "välj i listan").
    r = _post(client, "/api/begaran", {"kanal": "TELEFON", "typ": "TF", "text": "Protokollen", "onskad_form": "e-post"})
    assert r.status_code == 400 and "listan" in r.text
    r = _post(client, "/api/begaran", {"kanal": "TELEFON", "typ": "TF", "text": "Protokollen", "onskad_form": "PA_STALLET"})
    assert r.status_code == 200


def test_starta_med_markerade_handlingar(env):
    client, db = env
    logga_in(client, "ADMIN")
    u = _utredning(db)
    r = _post(client, "/api/begaran", {"kanal": "BESOK", "typ": "TF", "text": "Utredningen om min dotter",
                                       "handling_ids": [str(u), str(_karin(db))]})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = {bid} AND kalla = 'ANVANDARE'") == 2


def test_lagg_till_och_ta_bort(env):
    client, db = env
    logga_in(client, "ADMIN")
    admin_id = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN'")
    bid = _ny(client, db)
    u, k = _utredning(db), _karin(db)


    r = _post(client, f"/api/begaran/{bid}/lagg-till", {"handling_ids": [str(u), str(k)], "skal": "Samma ärende"})
    assert r.status_code == 200, r.text
    assert r.headers.get("HX-Refresh") == "true"
    _post(client, f"/api/begaran/{bid}/lagg-till", {"handling_ids": [str(u)]})
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = {bid}") == 2
    assert rader(db, f"SELECT skal FROM begaran_handling WHERE begaran_id = {bid} AND handling_id = {u}") == "Samma ärende"
    assert rader(db, f"SELECT kalla FROM begaran_handling WHERE begaran_id = {bid} AND handling_id = {u}") == "ANVANDARE"
    assert rader(db, f"SELECT tillagd_av FROM begaran_handling WHERE begaran_id = {bid} AND handling_id = {u}") == str(admin_id)
    assert rader(db, f"SELECT tillagd_at FROM begaran_handling WHERE begaran_id = {bid} AND handling_id = {u}")
    # Handlingen med sekretessmarkering läggs fram för prövning, som förut.
    assert rader(db, f"SELECT status FROM begaran_handling WHERE begaran_id = {bid} AND handling_id = {u}") == "DELVIS"

    r = _post(client, f"/api/begaran/{bid}/ta-bort", {"handling_id": str(k)})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = {bid}") == 1
    fore = rader(db, f"SELECT fore FROM audit_logg WHERE tabell = 'begaran' AND rad_id = '{bid}' "
                     "AND atgard = 'UPDATE' ORDER BY id DESC LIMIT 1")
    assert fore and str(k) in fore
    assert _post(client, f"/api/begaran/{bid}/ta-bort", {"handling_id": str(k)}).status_code == 404

    # Beslutsfattaren kan också lägga till och ta bort.
    from diarium.api import app
    bo = TestClient(app)
    logga_in(bo, "BESLUTSFATTARE")
    assert _post(bo, f"/api/begaran/{bid}/lagg-till", {"handling_ids": [str(k)]}).status_code == 200
    assert _post(bo, f"/api/begaran/{bid}/ta-bort", {"handling_id": str(k)}).status_code == 200
    # De gamla stegen för överlämning finns inte längre.
    assert _post(client, f"/api/begaran/{bid}/lamna").status_code in (404, 405)


def test_revisorn_kommer_inte_at(env):
    client, db = env
    logga_in(client, "REVISOR")
    for url in ("/api/begaran/1/lagg-till", "/api/begaran/1/ta-bort", "/api/begaran/1/kommentar",
                "/api/begaran/1/uppgifter"):
        assert _post(client, url).status_code == 403, url


def test_uppgifter_om_sokanden_ar_frivilliga_och_loggas(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _ny(client, db)
    r = _post(client, f"/api/begaran/{bid}/uppgifter", {"sokande": "", "kontakt": "070-123 45 67",
                                                        "onskad_form": "EPOST"})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT sokande_kontakt FROM begaran WHERE id = {bid}") == "070-123 45 67"
    assert rader(db, f"SELECT onskad_form FROM begaran WHERE id = {bid}") == "EPOST"
    # Bara valen i listan går att spara.
    assert _post(client, f"/api/begaran/{bid}/uppgifter", {"onskad_form": "brevduva"}).status_code == 400
    assert rader(db, f"SELECT sokande FROM begaran WHERE id = {bid}") in (None, "")
    assert _post(client, f"/api/begaran/{bid}/uppgifter", {"kontakt": "x" * 201}).status_code == 400
    efter = rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'begaran' AND rad_id = '{bid}' "
                      "AND atgard = 'UPDATE' ORDER BY id DESC LIMIT 1")
    assert "070-123 45 67" in efter


def test_ai_forslag_lamnas_inte_vidare_av_sig_sjalv(env):
    client, db = env
    from diarium.service import begaran_foresla, begaran_skapa
    from diarium.db import connect
    conn = connect(db)
    try:
        bid, _ = begaran_skapa(conn, kalla_handling_id=None, text="Utredningen", kanal="MEJL", typ="TF",
                               handling_ids=[_karin(db)], aktor=("ANVANDARE", "1"))
        begaran_foresla(conn, bid, [
            {"handling_id": _utredning(db), "status": "DELVIS", "lagrum": "OSL 23:2 st.2",
             "motivering": "Elevens namn.", "skal": "Utredningen om Karins dotter"},
            {"handling_id": _karin(db), "status": "OFFENTLIG", "skal": "Anmälan"},
        ])
    finally:
        conn.close()
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "NY"
    assert rader(db, f"SELECT kalla FROM begaran_handling WHERE begaran_id = {bid} AND handling_id = {_utredning(db)}") == "AI"
    assert rader(db, f"SELECT skal FROM begaran_handling WHERE begaran_id = {bid} AND handling_id = {_utredning(db)}") \
        == "Utredningen om Karins dotter"
    # En rad som en människa lagt till behåller sitt ursprung.
    assert rader(db, f"SELECT kalla FROM begaran_handling WHERE begaran_id = {bid} AND handling_id = {_karin(db)}") == "ANVANDARE"


def test_beslutsvyn_visar_oppna_begaran_med_handlingar(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = _ny(client, db)
    from diarium.beslutsvy import beslut_data
    from diarium.db import connect
    from diarium.store import Store
    import os
    conn = connect(db)
    try:
        assert bid not in [b["id"] for b in beslut_data(conn, Store(os.environ["DIARIUM_STORE"]))]
        _post(client, f"/api/begaran/{bid}/lagg-till", {"handling_ids": [str(_utredning(db))]})
        assert bid in [b["id"] for b in beslut_data(conn, Store(os.environ["DIARIUM_STORE"]))]
    finally:
        conn.close()


def test_aldre_databas_far_nya_kolumner(tmp_path):
    p = str(tmp_path / "gammal.db")
    c = sqlite3.connect(p)
    c.executescript("""
        CREATE TABLE begaran (id INTEGER PRIMARY KEY AUTOINCREMENT, arende_id INTEGER, mottagen_at TEXT NOT NULL,
            kanal TEXT, begaran_text TEXT, sokande_kontakt TEXT, onskad_form TEXT, tidsmal_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'NY', expedierad_at TEXT, avgift_kr REAL, identitet_verifierad INTEGER DEFAULT 0);
        CREATE TABLE begaran_handling (begaran_id INTEGER NOT NULL, handling_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'OFFENTLIG', lagrum TEXT, motivering TEXT, PRIMARY KEY (begaran_id, handling_id));
        INSERT INTO begaran (mottagen_at, tidsmal_at) VALUES ('2027-01-01', '2027-01-02');
        INSERT INTO begaran (mottagen_at, tidsmal_at, status) VALUES ('2027-01-01', '2027-01-02', 'FORSLAG_KLART');
        INSERT INTO begaran_handling (begaran_id, handling_id) VALUES (1, 1);
    """)
    c.commit()
    c.close()
    from diarium.db import connect
    conn = connect(p)
    try:
        b = [r[1] for r in conn.execute("PRAGMA table_info(begaran)")]
        for kol in ("kalla_handling_id", "sokande", "lamnad_at", "kontroll_notering", "sokord", "kommentar"):
            assert kol in b, kol
        bh = [r[1] for r in conn.execute("PRAGMA table_info(begaran_handling)")]
        for kol in ("kalla", "skal", "tillagd_av", "tillagd_at"):
            assert kol in bh, kol
        assert conn.execute("SELECT kalla FROM begaran_handling").fetchone()[0] == "AI"
        # Överlämningen är borttagen: gamla "lämnade" begäran blir öppna igen.
        assert conn.execute("SELECT COUNT(*) FROM begaran WHERE status = 'FORSLAG_KLART'").fetchone()[0] == 0
        for kol in ("tilldelad_id",):
            assert kol in [r[1] for r in conn.execute("PRAGMA table_info(begaran)")], kol
    finally:
        conn.close()


def test_sokord_sparas_utan_dubbletter(env):
    client, db = env
    from diarium.service import begaran_sokord
    from diarium.db import connect
    conn = connect(db)
    try:
        for q in ("utredning", "Utredning ", "Karin", ""):
            begaran_sokord(conn, 1, q)
        assert json.loads(conn.execute("SELECT sokord FROM begaran WHERE id = 1").fetchone()[0]) == ["utredning", "Karin"]
    finally:
        conn.close()
