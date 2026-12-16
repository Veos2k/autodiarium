"""Tester för Fråga AI på /eht/arenden/{id}/anonym-kopia och fullständig lagwiki-sökning (skollagen 6 kap.)."""
import json

from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_eht_chatt_ser_anonym_kopia_sida(env):
    """Fråga AI ska känna igen /eht/arenden/{id}/anonym-kopia och få både ärendet och den anonyma kopian i kontexten."""
    from diarium.db import connect
    from diarium import eht_chatt
    from test_eht_hjalp import elevareende
    client, db = env
    logga_in(client, "EHT")
    aid = elevareende(client)

    conn = connect(db)
    try:
        with conn:
            conn.execute(
                "UPDATE arende SET status = 'AVSLUTAD', anonymiserad_at = '2026-12-15T10:00:00+01:00', "
                "anonym = ? WHERE id = ?",
                (json.dumps({"rubrik": "Anmälan om kränkande behandling", "sammanfattning": "Elev 1 utsattes på rasten."}, ensure_ascii=False), aid),
            )
        user = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'EHT' LIMIT 1").fetchone())
        sida = f"/eht/arenden/{aid}/anonym-kopia"
        assert eht_chatt.sida_text(sida) is not None
        assert "anonym kopia" in eht_chatt.sida_text(sida).lower()
        sp = eht_chatt.systemprompt(conn, user, sida)
        assert "## Sidan som personen tittar på nu" in sp
        assert "Elev 1 utsattes på rasten." in sp
        assert f"/eht/arenden/{aid}" in sp
    finally:
        conn.close()


def test_chatt_ser_oppet_kopia_sida(env):
    """Fråga AI i diariet ska känna igen /handlingar/{id}/oppet-kopia."""
    from diarium.chatt import sida_text
    assert sida_text("/handlingar/12/oppet-kopia") is not None
    assert "12" in sida_text("/handlingar/12/oppet-kopia")


def test_wiki_sok_och_lagrum_for_skollagen_6_kap():
    """lagrum_i och wiki_traffar ska träffa SL 6:10 och SL 6:10 a med hela regeln om allvarlig/upprepad och personal."""
    from diarium.chatt import lagrum_i, wiki_traffar
    assert lagrum_i("6 kap. 10 § skollagen") == ["SL 6:10"]
    assert lagrum_i("6 kap. 10 a § skollagen") == ["SL 6:10 a"]
    assert lagrum_i("SL 6:10") == ["SL 6:10"]

    traffar_kap = wiki_traffar("kränkande behandling skollagen 6 kap ringa enstaka")
    assert traffar_kap and traffar_kap[0]["id"] == "skollagen-6"
    utdrag = traffar_kap[0]["utdrag"]
    assert "allvarlig eller upprepad" in utdrag
    assert "personalen" in utdrag
    assert "10 a §" in utdrag
    assert "2026:1096" in utdrag

    traffar_par = wiki_traffar("6 kap. 10 § skollagen")
    assert traffar_par and traffar_par[0]["lank"] == "/wiki/skollagen-6#p10"
    assert "allvarlig eller upprepad" in traffar_par[0]["utdrag"]


def test_las_sida_wiki_returnerar_text(env):
    """las_sida('/wiki/skollagen-6') ska returnera sidans text, inte tomt sammanhang."""
    from diarium.db import connect
    from diarium.chatt import las_sida
    _client, db = env
    conn = connect(db)
    try:
        user = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'ADMIN' LIMIT 1").fetchone())
        res = las_sida(conn, user, "/wiki/skollagen-6")
        assert "fel" not in res
        assert "allvarlig eller upprepad" in (res.get("sammanhang") or "")
        assert "10 a §" in (res.get("sammanhang") or "")
    finally:
        conn.close()
