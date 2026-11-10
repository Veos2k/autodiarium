"""Gate (senior): flödet på Skapa, ärendets uppgifter och sökningen i en begäran (fel hittade av användaren 2026-09-28).

- Granska från listan på Skapa och kom tillbaka dit. Listan visar att handlingen är granskad och godkänd.
- Ärendets rubrik och process går att ändra, och ändringen loggas.
- Sökningen i en begäran har samma filter som Sök. Uppgifterna om den som begär sparas direkt."""
import sqlite3

import pymupdf as fitz
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _ny(client, text="Protokoll ledningsgruppen"):
    r = client.post("/api/skapa/filer", data={"riktning": "UPPRATTAD"}, files=[("filer", ("p.pdf", _pdf(text), "application/pdf"))],
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    return r.json()["nya"][0]


def test_granska_fran_listan_och_tillbaka_med_markering(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _ny(client)
    s = BeautifulSoup(client.get(f"/skapa?nya={hid}").text, "html.parser")
    lank = s.select_one("#nya-handlingar a.knapp")
    assert lank and lank.get_text(strip=True) == "Granska" and lank["href"] == f"/handlingar/{hid}?skapa={hid}"
    h = BeautifulSoup(client.get(lank["href"]).text, "html.parser")
    assert h.find("input", attrs={"name": "skapa", "value": str(hid)})
    assert "Till listan på Skapa" in h.get_text()
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data={"beskrivning": "Protokoll – ledningsgruppen – 2026-09-01",
                    "riktning": "UPPRATTAD", "allman_status": "ALLMAN", "process_kod": "9.9", "kanal": "EGEN",
                    "datum": "2026-09-01T10:00", "skapa": str(hid)}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    assert r.headers["HX-Redirect"] == f"/skapa?nya={hid}&klart=granskad-skapa#steg2"
    s = BeautifulSoup(client.get(f"/skapa?nya={hid}").text, "html.parser")
    assert "Granskad och godkänd" in s.select_one("#nya-handlingar").get_text()
    # Upprättad av skolan och inte skickad: ingen avsändare eller mottagare (OSL 5 kap. 2 §).
    assert not rader(db, f"SELECT avsandare FROM handling WHERE id = {hid}")


def test_arendets_uppgifter_gar_att_andra(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Fel rubrik"}, headers=_h(client), follow_redirects=False)
    aid = r.json()["id"]
    # Utan handling är ärendet bara en struktur: kvittot säger det (användaren 2026-11-10).
    assert "klart=ny-arende-tom" in r.headers["HX-Redirect"]
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    form = s.select_one("#uppgifter form")
    assert form and form.select_one("#a-rubrik")["value"] == "Fel rubrik"
    # Processvalet är borta: ärendets tid kommer från handlingarna (användaren 2026-11-10).
    assert form.select_one("#a-process") is None and s.select_one("#a-bevaras")
    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"rubrik": "Rätt rubrik"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT rubrik FROM arende WHERE id = {aid}") == "Rätt rubrik"
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende' AND rad_id = '{aid}' AND kanal = 'arende_andra'") == 1
    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"rubrik": "Elev 19990101-1234"}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "rubrik"


def test_begaran_har_samma_sokning_som_sok(env):
    client, db = env
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT id FROM begaran WHERE status = 'NY' ORDER BY id LIMIT 1")
    s = BeautifulSoup(client.get(f"/begaran/{bid}?granskning=granskad#sok").text, "html.parser")
    sok = s.select_one("#sok")
    for namn in ("riktning", "granskning", "allman", "process", "sekretess", "kanal", "arende"):
        assert sok.select_one(f"select[name={namn}]"), namn
    assert sok.select_one("table.traffar"), "filtret ensamt ska ge träffar"
    # Uppgifterna om den som begär sparas direkt.
    form = s.select_one(f"form[hx-post='/api/begaran/{bid}/uppgifter']")
    assert form.has_attr("data-autospara") and not form.select("button")
    r = client.post(f"/api/begaran/{bid}/uppgifter", data={"autospara": "1", "sokande": "Anna"}, headers=_h(client),
                    follow_redirects=False)
    assert r.status_code == 200 and r.text.startswith("Sparat kl.")
    assert s.select_one("#nasta-bar") is not None
