"""Gate (senior): flödet på Skapa, ärendets uppgifter och sökningen i en begäran (fel hittade av användaren 2026-09-28).

- Granska från listan på Skapa och kom tillbaka dit. Listan visar att handlingen är granskad och godkänd.
- AI-stödets förslag på ärende är ifyllt i steg 3. Ett nytt ärende får handlingarnas process.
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


def test_ai_forslaget_pa_arende_ar_ifyllt_och_nytt_arende_far_processen(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _ny(client)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    from diarium.service import arende_foresla, arende_vantande, arende_underlag
    with c:
        c.execute("UPDATE handling SET process_kod = '9.9' WHERE id = ?", (hid,))
    assert hid in arende_vantande(c)
    u = arende_underlag(c, hid)
    assert u["handling"]["id"] == hid and isinstance(u["oppna_arenden"], list)
    arende_foresla(c, hid, ny_rubrik="Ledningsgruppens protokoll 2026", motivering="Inga liknande ärenden.", aktor=("AI", "AI"))
    assert hid not in arende_vantande(c)
    # En annan ny handling om samma sak ser förslaget, så att AI-stödet kan föreslå samma rubrik (2026-09-30)
    hid_b = _ny(client, "Protokoll ledningsgruppen oktober")
    with c:
        c.execute("UPDATE handling SET process_kod = '9.9' WHERE id = ?", (hid_b,))
    assert "Ledningsgruppens protokoll 2026" in [v["foreslagen_rubrik"] for v in arende_underlag(c, hid_b)["vantande_forslag"]]
    s = BeautifulSoup(client.get(f"/skapa?nya={hid}").text, "html.parser")
    assert "Ledningsgruppens protokoll 2026" in s.select_one("#steg3 .ai-utkast").get_text()
    assert s.select_one("#ordna-rubrik")["value"] == "Ledningsgruppens protokoll 2026"
    r = client.post("/api/skapa/ordna", data={"handling_ids": [str(hid)], "ny_rubrik": "Ledningsgruppens protokoll 2026"},
                    headers=_h(client), follow_redirects=False)
    aid = r.json()["arende_id"]
    assert rader(db, f"SELECT process_kod FROM arende WHERE id = {aid}") == "9.9"
    # Ett öppet ärende som förslag: det är valt i listan.
    hid2 = _ny(client, "Protokoll ledningsgruppen igen")
    arende_foresla(c, hid2, arende_id=aid, motivering="Samma serie.", aktor=("AI", "AI"))
    s = BeautifulSoup(client.get(f"/skapa?nya={hid2}").text, "html.parser")
    assert s.select_one(f"#ordna-arende option[value='{aid}']").has_attr("selected")
    assert not s.select_one("#ordna-rubrik").get("value")


def test_arendets_uppgifter_gar_att_andra(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Fel rubrik"}, headers=_h(client), follow_redirects=False)
    aid = r.json()["id"]
    assert "klart=ny-arende" in r.headers["HX-Redirect"]
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    form = s.select_one("#uppgifter form")
    assert form and form.select_one("#a-rubrik")["value"] == "Fel rubrik" and form.select_one("#a-process")
    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"rubrik": "Rätt rubrik", "process_kod": "3.1"},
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
