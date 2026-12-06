"""Gate (senior): flödet på Skapa, antal ord/siffror, ärendets uppgifter och sökningen i en begäran.

Samlar tidigare test_skapa_flode2.py och test_skapa_antal.py med 100 % bevarade kontroller."""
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


def test_skapa_flode_antal_arende_och_begaran_sok(env):
    """Granska från Skapa, antal med ord/siffror, ändra ärendets rubrik, och begärans sökning/autospara."""
    client, db = env
    logga_in(client, "ADMIN")

    # 1. Granska från listan på Skapa och kom tillbaka med markering.
    hid = _ny(client)
    s = BeautifulSoup(client.get(f"/skapa?nya={hid}").text, "html.parser")
    lank = s.select_one("#nya-handlingar a.knapp")
    assert lank and lank.get_text(strip=True) == "Granska" and lank["href"] == f"/handlingar/{hid}?skapa={hid}"
    h = BeautifulSoup(client.get(lank["href"]).text, "html.parser")
    assert h.find("input", attrs={"name": "skapa", "value": str(hid)}) and "Till listan på Skapa" in h.get_text()
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data={"beskrivning": "Protokoll – ledningsgruppen – 2026-09-01",
                    "riktning": "UPPRATTAD", "allman_status": "ALLMAN", "process_kod": "9.9", "kanal": "EGEN",
                    "datum": "2026-09-01T10:00", "skapa": str(hid)}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 200 and r.headers["HX-Redirect"] == f"/skapa?nya={hid}&klart=granskad-skapa#steg2"
    assert "Granskad och godkänd" in BeautifulSoup(client.get(f"/skapa?nya={hid}").text, "html.parser").select_one("#nya-handlingar").get_text()
    assert not rader(db, f"SELECT avsandare FROM handling WHERE id = {hid}")

    # 2. Ärendets rubrik går att ändra, loggas och avvisar personnummer (400).
    r_ar = client.post("/api/arenden", data={"rubrik": "Fel rubrik"}, headers=_h(client), follow_redirects=False)
    aid = r_ar.json()["id"]
    assert "klart=ny-arende-tom" in r_ar.headers["HX-Redirect"]
    s_ar = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    form = s_ar.select_one("#uppgifter form")
    assert form and form.select_one("#a-rubrik")["value"] == "Fel rubrik"
    assert form.select_one("#a-process") is None and s_ar.select_one("#a-bevaras")
    assert client.post(f"/api/arenden/{aid}/uppgifter", data={"rubrik": "Rätt rubrik"},
                       headers=_h(client), follow_redirects=False).status_code == 200
    assert rader(db, f"SELECT rubrik FROM arende WHERE id = {aid}") == "Rätt rubrik"
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende' AND rad_id = '{aid}' AND kanal = 'arende_andra'") == 1
    r_pnr = client.post(f"/api/arenden/{aid}/uppgifter", data={"rubrik": "Elev 19990101-1234"},
                        headers=_h(client), follow_redirects=False)
    assert r_pnr.status_code == 400 and r_pnr.headers.get("X-Fel-Falt") == "rubrik"

    # 3. Begäran har samma sökfilter som Sök och autosparar uppgifter.
    bid = rader(db, "SELECT id FROM begaran WHERE status = 'NY' ORDER BY id LIMIT 1")
    s_beg = BeautifulSoup(client.get(f"/begaran/{bid}?granskning=granskad#sok").text, "html.parser")
    sok = s_beg.select_one("#sok")
    for namn in ("riktning", "granskning", "allman", "process", "sekretess", "kanal", "arende"):
        assert sok.select_one(f"select[name={namn}]"), namn
    assert sok.select_one("table.traffar")
    form_b = s_beg.select_one(f"form[hx-post='/api/begaran/{bid}/uppgifter']")
    assert form_b.has_attr("data-autospara") and not form_b.select("button")
    r_b = client.post(f"/api/begaran/{bid}/uppgifter", data={"autospara": "1", "sokande": "Anna"},
                      headers=_h(client), follow_redirects=False)
    assert r_b.status_code == 200 and r_b.text.startswith("Sparat kl.")
    assert s_beg.select_one("#nasta-bar") is not None

    # 4. Tidigare test_skapa_antal.py: antal nya handlingar med ord upp till tio, sedan siffror.
    c = sqlite3.connect(db)
    with c:
        ids = [c.execute("INSERT INTO handling (riktning, allman_status, inkom_at, beskrivning) VALUES "
                         "('INKOMMEN', 'ALLMAN', '2027-02-01T10:00:00+01:00', ?)", (f"Test {i}",)).lastrowid for i in range(11)]
    c.close()
    sida_n = lambda n: client.get("/skapa?nya=" + ",".join(map(str, ids[:n]))).text  # noqa: E731
    assert "En ny handling." in sida_n(1)
    assert "Tio nya handlingar." in sida_n(10)
    t11 = sida_n(11)
    assert "11 nya handlingar." in t11 and "Kontrollera AI:ns förslag och godkänn om det stämmer." in t11
    assert "listan Att granska på sidan Idag" in t11
