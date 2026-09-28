"""Gate (senior): ärenden som egna poster på Sök, Lägg i ärendet först när handlingarna är granskade, och Spara som
säger att allt redan är sparat (fel och önskemål från användaren 2026-09-28)."""
from bs4 import BeautifulSoup

import pymupdf as fitz

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_arenden_ar_egna_poster_i_sok(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/sok").text, "html.parser")
    flikar = s.select(".flikar a")
    assert [a.get_text(" ", strip=True).split()[0] for a in flikar] == ["Handlingar", "Ärenden"]
    s = BeautifulSoup(client.get("/sok?visa=arenden").text, "html.parser")
    rader_ = s.select("table.arenden tbody tr")
    assert len(rader_) == rader(db, "SELECT COUNT(*) FROM arende")
    nr, rubrik = rader(db, "SELECT arende_nr FROM arende ORDER BY id LIMIT 1"), None
    s = BeautifulSoup(client.get(f"/sok?visa=arenden&q={nr}").text, "html.parser")
    assert [a.get_text(strip=True) for a in s.select("table.arenden tbody tr td:first-child a")] == [nr]
    s = BeautifulSoup(client.get("/sok?visa=arenden&status=AVSLUTAD").text, "html.parser")
    assert len(s.select("table.arenden tbody tr")) == rader(db, "SELECT COUNT(*) FROM arende WHERE status = 'AVSLUTAD'")


def test_lagg_i_arendet_forst_nar_handlingarna_ar_granskade(env):
    client, db = env
    logga_in(client, "ADMIN")
    d = fitz.open(); d.new_page().insert_text((72, 72), "Protokoll")
    r = client.post("/api/skapa/filer", data={"riktning": "UPPRATTAD"}, files=[("filer", ("p.pdf", d.tobytes(), "application/pdf"))],
                    headers=_h(client), follow_redirects=False)
    hid = r.json()["nya"][0]
    s = BeautifulSoup(client.get(f"/skapa?nya={hid}").text, "html.parser")
    assert s.select_one("#ordna-knapp").has_attr("disabled") and s.select_one("#ordna-vanta")
    client.post(f"/api/handlingar/{hid}?godkann=1", data={"beskrivning": "Protokoll – ledningsgruppen", "riktning": "UPPRATTAD",
                "allman_status": "ALLMAN", "process_kod": "9.9", "kanal": "EGEN", "datum": "2026-09-01T10:00"},
                headers=_h(client), follow_redirects=False)
    s = BeautifulSoup(client.get(f"/skapa?nya={hid}").text, "html.parser")
    assert not s.select_one("#ordna-knapp").has_attr("disabled") and not s.select_one("#ordna-vanta")


def test_sparat_formular_sager_att_allt_ar_sparat(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = rader(db, "SELECT id FROM arende WHERE typ = 'ARENDE' ORDER BY id LIMIT 1")
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    form = s.select_one("#uppgifter form")
    assert form.has_attr("data-spara-vid-andring") and form.select_one(".sparlage")
