"""Begäran om hela diariet (användaren 2026-10-08): utdraget lämnas ut som till vem som helst.
En vårdnadshavare som vill ha handlingar om sitt barn får en egen begäran som hänvisar till den första."""
import csv
import io

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _post(client, url, data=None):
    return client.post(url, data=data or {}, headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"},
                       follow_redirects=False)


def test_diarieutdrag_i_begaran(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT MIN(b.id) FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.status = 'NY' AND a.typ != 'BEGARAN_GDPR'")
    assert "Vill personen ha hela diariet?" in client.get(f"/begaran/{bid}").text
    r = _post(client, f"/api/begaran/{bid}/diarieutdrag")
    assert r.status_code == 200, r.text
    hid = r.json()["handling_id"]
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = {bid} AND handling_id = {hid}") == 1
    assert rader(db, f"SELECT riktning FROM handling WHERE id = {hid}") == "UPPRATTAD"
    text = rader(db, f"SELECT extraherad_text FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL'") or ""
    # Det som är dolt i diariet står som [sekretess], och inget dolt värde följer med.
    dold = rader(db, "SELECT avsandare FROM handling WHERE sekretess_falt LIKE '%avsandare%' AND avsandare != '' "
                     "AND allman_status != 'EJ_ALLMAN' AND gallrad_at IS NULL LIMIT 1")
    if dold and text:
        assert "[sekretess]" in text and dold not in text
    # Ett nytt utdrag ersätter det gamla i begäran.
    r = _post(client, f"/api/begaran/{bid}/diarieutdrag", {"fran": "2026-01-01"})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT COUNT(*) FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
                     f"WHERE bh.begaran_id = {bid} AND h.beskrivning LIKE 'Diarieutdrag%'") == 1
    # Handlingar som AI-stödet inte har prövat köas för prövning.
    assert r.json()["oklar"] == rader(db, "SELECT COUNT(*) FROM handling WHERE sekretess_ai_begard_at IS NOT NULL")


def test_vardnadshavarens_begaran_om_barnet(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT MIN(b.id) FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.status = 'NY' AND a.typ != 'BEGARAN_GDPR'")
    r = _post(client, f"/api/begaran/{bid}/vardnadshavare")
    assert r.status_code == 200, r.text
    ny = r.json()["barn_id"]
    forsta_arende = rader(db, f"SELECT arende_id FROM begaran WHERE id = {bid}")
    nytt_arende = rader(db, f"SELECT arende_id FROM begaran WHERE id = {ny}")
    assert nytt_arende != forsta_arende
    assert rader(db, f"SELECT COUNT(*) FROM arende_lank WHERE from_id = {nytt_arende} AND till_id = {forsta_arende}") == 1
    assert rader(db, f"SELECT sokande FROM begaran WHERE id = {ny}") == rader(db, f"SELECT sokande FROM begaran WHERE id = {bid}")
