"""Styrelsens rum S9 (docs/plan/2026-12-14_styrelsens_rum.md): protokoll. Det underskrivna protokollet blir en handling i
ärendet "Styrelseprotokoll <år>" (IHP 1.1), och protokollets paragrafer kopplas till styrdokumentens beslut (B5, beslut
av användaren 2026-12-14)."""
import pymupdf

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrelsens_rum_s1 import _h, logga_in_ledamot
from test_styrelsens_rum_s2 import SIDA, _soup
from test_styrelsens_rum_s6 import _ny_version, klar_for_beslut, skriv_under

SIDAN = "/huvudman/protokoll"


def _pdf(text="Protokoll från styrelsens sammanträde"):
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def ladda_upp(client, datum="2026-12-10", data=None, bekraftar="1"):
    return client.post("/api/styrelsen/protokoll", files={"file": ("protokoll.pdf", data or _pdf(), "application/pdf")},
                       data={"sammantrade": datum, "bekraftar": bekraftar}, headers=_h(client))


def test_protokollet_blir_en_handling_och_kopplas_till_besluten(env):
    client, db = env
    # Styrelsen beslutar rutinen på sammanträdet 2026-12-10, § 7, och skriver under i diariet.
    logga_in(client, "HUVUDMAN")
    _ny_version(client)
    sid = klar_for_beslut(client)
    assert skriv_under(client, sid).status_code == 200
    logga_in_ledamot(client)
    assert skriv_under(client, sid).status_code == 200

    s = _soup(client, "/huvudman")
    assert s.find("a", href=SIDAN)
    sida = _soup(client, SIDAN)
    form = sida.select_one("form[hx-post='/api/styrelsen/protokoll']")
    assert form["hx-encoding"] == "multipart/form-data" and form.select_one("input[name=sammantrade][type=date]")
    assert ladda_upp(client, bekraftar="").headers.get("X-Fel-Falt") == "bekraftar"
    assert ladda_upp(client, data=b"inte en pdf").status_code == 400
    r = ladda_upp(client)
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    hid = rader(db, f"SELECT handling_id FROM styrelse_protokoll WHERE id = {pid}")
    aid = rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}")
    assert rader(db, f"SELECT rubrik FROM arende WHERE id = {aid}") == "Styrelseprotokoll 2026"
    assert rader(db, f"SELECT process_kod FROM arende WHERE id = {aid}") == "1.1"
    assert rader(db, f"SELECT process_kod FROM handling WHERE id = {hid}") == "1.1"
    assert rader(db, f"SELECT riktning FROM handling WHERE id = {hid}") == "UPPRATTAD"
    # Ett andra protokoll samma år hamnar i samma ärende.
    pid2 = ladda_upp(client, datum="2026-11-05").json()["id"]
    assert rader(db, f"SELECT h.arende_id FROM styrelse_protokoll p JOIN handling h ON h.id = p.handling_id WHERE p.id = {pid2}") == aid

    # Beslutet som skrevs under i diariet med samma sammanträde är kopplat: § 7.
    sida = _soup(client, SIDAN)
    rad = sida.select_one(f"#protokoll-{pid}")
    assert "§ 7" in rad.get_text() and "Rutin: begäran om allmän handling" in rad.get_text()
    assert rad.find("a", href="/installningar/styrdokument/rutin_begaran")
    assert client.get(f"{SIDAN}/{pid}/fil").status_code == 200
    # Dokumentets sida visar beslutet och protokollet.
    lage = _soup(client, SIDA).select_one("#lage").get_text(" ")
    assert "§ 7" in lage and "2026-12-10" in lage

    # Ett beslut som skrevs under på papper kopplas för hand.
    logga_in(client, "ADMIN")
    r = client.post("/api/styrdokument/beslut_avgifter/fardigt", files={"file": ("b.jpg", b"\xff\xd8y", "image/jpeg")},
                    data={"bekraftar": "1"}, headers=_h(client))
    assert r.status_code == 200
    papper = rader(db, "SELECT id FROM styrdokument WHERE nyckel = 'beslut_avgifter' AND status = 'GALLER'")
    form = _soup(client, SIDAN).select_one(f"#protokoll-{pid2} form[hx-post='/api/styrelsen/protokoll/{pid2}/beslut']")
    assert form.select_one(f"select[name=styrdokument_id] option[value='{papper}']")
    r = client.post(f"/api/styrelsen/protokoll/{pid2}/beslut", data={"styrdokument_id": str(papper), "paragraf": ""}, headers=_h(client))
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "paragraf"
    assert client.post(f"/api/styrelsen/protokoll/{pid2}/beslut", data={"styrdokument_id": str(papper), "paragraf": "§ 4"},
                       headers=_h(client)).status_code == 200
    assert "§ 4" in _soup(client, SIDAN).select_one(f"#protokoll-{pid2}").get_text()


def test_bara_styrelsen_och_registratorn_hanterar_protokollen(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    pid = ladda_upp(client).json()["id"]
    for roll in ("REVISOR", "BESLUTSFATTARE", "EHT"):
        logga_in(client, roll)
        assert client.get(SIDAN, follow_redirects=False).status_code in (403, 303), roll
        assert ladda_upp(client).status_code == 403, roll
        assert client.get(f"{SIDAN}/{pid}/fil", follow_redirects=False).status_code in (403, 303), roll
