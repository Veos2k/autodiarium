"""Bara den ansvarige (eller rektorn när ingen aktiv ansvarig finns) godkänner den anonyma kopian (fynd 2)."""
from test_ui_flows import env, logga_in  # noqa: F401
from test_anonyma_elevarenden import _avslutat_elevarende
from test_elevarende_p0 import cid


def _ai(monkeypatch):
    from diarium import agent

    async def ask_llm(prompt, system, schema, tank=False):
        if "strangar" in schema["properties"]:
            return {"strangar": ["Kalle Kurator", "Elev A"]}
        return {}

    monkeypatch.setattr(agent, "ask_llm", ask_llm)


def test_ej_ansvarig_far_inte_godkanna_anonym_kopia(env, monkeypatch):
    _ai(monkeypatch)
    client, db = env
    aid, _ = _avslutat_elevarende(client, db)
    # Rektorn är inte ansvarig för det här ärendet (det är elevhälsan som skapade det).
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(f"/eht/arenden/{aid}/anonym-kopia").status_code == 403
    assert client.post(f"/api/eht/arenden/{aid}/anonym-kopia", data={"summa": "x"},
                       headers=cid(client)).status_code == 403
    # Den ansvarige i elevhälsan får fortfarande godkänna.
    logga_in(client, "EHT")
    assert client.get(f"/eht/arenden/{aid}/anonym-kopia").status_code == 200


def test_okant_arende_ger_404_pa_post_anonym_kopia(env):
    client, _ = env
    logga_in(client, "BESLUTSFATTARE")
    assert client.post("/api/eht/arenden/999999/anonym-kopia", data={"summa": "x"},
                       headers=cid(client)).status_code == 404
    logga_in(client, "EHT")
    assert client.post("/api/eht/arenden/999999/anonym-kopia", data={"summa": "x"},
                       headers=cid(client)).status_code == 404


def test_semesterersattare_far_godkanna_och_ser_i_att_granska(env, monkeypatch):
    from bs4 import BeautifulSoup
    from diarium import eht_anonym
    from diarium.db import connect

    _ai(monkeypatch)
    client, db = env
    aid, _ = _avslutat_elevarende(client, db)
    conn = connect(db)
    try:
        eht_id = conn.execute("SELECT id FROM anvandare WHERE roll = 'EHT' AND aktiv = 1").fetchone()[0]
        bo = dict(conn.execute("SELECT id, roll FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1").fetchone())
        with conn:
            conn.execute("UPDATE anvandare SET franvarande_till = '2099-12-31', ersattare_id = ? WHERE id = ?",
                         (bo["id"], eht_id))
        assert aid in [r["id"] for r in eht_anonym.att_granska(conn, bo)]
    finally:
        conn.close()
    logga_in(client, "BESLUTSFATTARE")
    r_get = client.get(f"/eht/arenden/{aid}/anonym-kopia")
    assert r_get.status_code == 200
    summa = BeautifulSoup(r_get.text, "html.parser").find("input", {"name": "summa"})["value"]
    r_post = client.post(f"/api/eht/arenden/{aid}/anonym-kopia", data={"summa": summa}, headers=cid(client))
    assert r_post.status_code == 200 and r_post.json()["godkand"] is True


def test_rektorn_far_ta_over_om_tilldelad_saknar_behorig_roll(env, monkeypatch):
    from diarium import eht_anonym
    from diarium.db import connect

    _ai(monkeypatch)
    client, db = env
    aid, _ = _avslutat_elevarende(client, db)
    conn = connect(db)
    try:
        admin_id = conn.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1").fetchone()[0]
        bo = dict(conn.execute("SELECT id, roll FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1").fetchone())
        with conn:
            conn.execute("UPDATE arende SET tilldelad_id = ? WHERE id = ?", (admin_id, aid))
        assert aid in [r["id"] for r in eht_anonym.att_granska(conn, bo)]
    finally:
        conn.close()
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(f"/eht/arenden/{aid}/anonym-kopia").status_code == 200


def test_godkann_kontrollerar_behorighet_i_domafunktionen(env, monkeypatch):
    """H2: godkann kräver själv att personen får godkänna, även när den anropas direkt."""
    import pytest
    from diarium import eht_anonym
    from diarium.db import connect

    _ai(monkeypatch)
    client, db = env
    aid, _ = _avslutat_elevarende(client, db)
    conn = connect(db)
    try:
        a = conn.execute("SELECT anonym, tilldelad_id FROM arende WHERE id = ?", (aid,)).fetchone()
        bo = dict(conn.execute("SELECT id, roll FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1 "
                               "ORDER BY id LIMIT 1").fetchone())
        with pytest.raises(PermissionError):
            eht_anonym.godkann(conn, aid, bo, eht_anonym.kopia_summa(a["anonym"]))
        assert conn.execute("SELECT anonym_godkand_at FROM arende WHERE id = ?", (aid,)).fetchone()[0] is None
        ansvarig = dict(conn.execute("SELECT id, roll FROM anvandare WHERE id = ?", (a["tilldelad_id"],)).fetchone())
        assert eht_anonym.godkann(conn, aid, ansvarig, eht_anonym.kopia_summa(a["anonym"])) is True
        assert conn.execute("SELECT anonym_godkand_at FROM arende WHERE id = ?", (aid,)).fetchone()[0] is not None
    finally:
        conn.close()


def test_ersattare_med_extra_roll_far_godkanna(env, monkeypatch):
    """M3: en ställföreträdare som har rätt roll bara som extra roll räknas."""
    from diarium import eht_anonym
    from diarium.db import connect

    _ai(monkeypatch)
    client, db = env
    aid, _ = _avslutat_elevarende(client, db)
    conn = connect(db)
    try:
        bo = conn.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1 ORDER BY id LIMIT 1").fetchone()[0]
        hugo = conn.execute("SELECT id FROM anvandare WHERE roll = 'HUVUDMAN' AND aktiv = 1 ORDER BY id LIMIT 1").fetchone()[0]
        with conn:
            conn.execute("INSERT OR IGNORE INTO anvandare_roll (anvandare_id, roll) VALUES (?, 'EHT')", (hugo,))
            conn.execute("UPDATE anvandare SET franvarande_till = '2099-12-31', ersattare_id = ? WHERE id = ?", (hugo, bo))
            conn.execute("UPDATE arende SET tilldelad_id = ? WHERE id = ?", (bo, aid))
        assert eht_anonym.far_godkanna(conn, aid, {"id": hugo, "roll": "EHT"}) is True
    finally:
        conn.close()
