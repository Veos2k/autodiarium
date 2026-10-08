"""Gate (senior): lägga till i ett ärende från ärendesidan (önskemål från användaren 2026-09-28).

Man öppnar ett ärende, ser vad som redan finns och lägger till nya filer, en tjänsteanteckning eller handlingar som
redan finns i diariet. Granskningen börjar från ärendets lista och slutar där."""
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


def _nytt_arende(client):
    return client.post("/api/arenden", data={"rubrik": "Ledningsgruppens protokoll 2026"}, headers=_h(client)).json()["id"]


def test_ny_fil_och_anteckning_direkt_i_arendet(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client)
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    del_ = s.select_one("#lagg-till")
    assert del_ and del_.select_one(f"form[hx-post='/api/skapa/filer'] input[name=arende_id][value='{aid}']")
    assert del_.select_one(f"form[hx-post='/api/skapa/anteckning'] input[name=arende_id][value='{aid}']")
    assert not del_.select_one("#ant-arende"), "ärendet är redan valt"
    r = client.post("/api/skapa/filer", data={"riktning": "UPPRATTAD", "arende_id": str(aid)},
                    files=[("filer", ("p.pdf", _pdf("Protokoll ledningsgruppen"), "application/pdf"))], headers=_h(client))
    assert r.status_code == 200, r.text
    hid = r.json()["nya"][0]
    assert r.headers["HX-Redirect"] == f"/arenden/{aid}#handlingar"
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") == aid
    r = client.post("/api/skapa/anteckning", data={"typ": "TELEFON", "rubrik": "Samtal om protokollet", "text": "Frågade om justeringen.",
                    "datum": "2026-09-01", "arende_id": str(aid)}, headers=_h(client))
    assert r.headers["HX-Redirect"] == f"/arenden/{aid}#handlingar"
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    rader_ = s.select("#handlingar + .tabellram tbody tr")
    assert len(rader_) == 2 and all(r.select_one("a.knapp") for r in rader_), "nya handlingar har knappen Granska"
    # Granska från ärendet och kom tillbaka dit.
    lank = rader_[0].select_one("a.knapp")["href"]
    assert lank.endswith(f"?arende={aid}")
    h = BeautifulSoup(client.get(lank).text, "html.parser")
    assert h.find("input", attrs={"name": "arende_tillbaka", "value": str(aid)}) and "Till ärendet" in h.get_text()
    gid = int(lank.split("/handlingar/")[1].split("?")[0])
    r = client.post(f"/api/handlingar/{gid}?godkann=1", data={"beskrivning": "Protokoll – ledningsgruppen", "riktning": "UPPRATTAD",
                    "allman_status": "ALLMAN", "process_kod": "9.9", "kanal": "EGEN", "datum": "2026-09-01T10:00",
                    "arende_tillbaka": str(aid)}, headers=_h(client), follow_redirects=False)
    assert r.headers["HX-Redirect"] == f"/arenden/{aid}?klart=granskad-arende#handlingar"


def test_lagg_till_handling_som_redan_finns(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client)
    utan = rader(db, "SELECT MIN(id) FROM handling WHERE arende_id IS NULL AND gallrad_at IS NULL")
    s = BeautifulSoup(client.get(f"/arenden/{aid}?sok=1&utan=1#finns").text, "html.parser")
    ids = [int(a["href"].rsplit("/", 1)[1].split("?")[0]) for a in s.select("#finns table tbody td:first-child a")]
    assert utan in ids and all(rader(db, f"SELECT arende_id IS NULL FROM handling WHERE id = {i}") for i in ids)
    form = s.select_one(f"#finns form[hx-post='/api/handlingar/{utan}/arende']")
    assert form.select_one("input[name=tillbaka][value=arende]")
    nr = rader(db, f"SELECT arende_nr FROM arende WHERE id = {aid}")
    r = client.post(f"/api/handlingar/{utan}/arende", data={"arende_nr": nr, "tillbaka": "arende"}, headers=_h(client))
    assert r.status_code == 200 and r.headers.get("HX-Refresh") == "true"
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {utan}") == aid
    s = BeautifulSoup(client.get(f"/arenden/{aid}?sok=1&utan=1#finns").text, "html.parser")
    assert utan not in [int(a["href"].rsplit("/", 1)[1].split("?")[0]) for a in s.select("#finns table tbody td:first-child a")]


def test_avslutat_arende_tar_inte_emot(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client)
    assert client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_h(client)).status_code == 200
    assert not BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#lagg-till")
    r = client.post("/api/skapa/filer", data={"riktning": "UPPRATTAD", "arende_id": str(aid)},
                    files=[("filer", ("p.pdf", _pdf("Sent protokoll"), "application/pdf"))], headers=_h(client))
    assert r.status_code == 409



def test_ta_bort_handling_ur_arendet(env):
    """Papperskorgen tar bort handlingen ur ärendet, inte ur diariet. Begäran, beslut och svar ligger kvar."""
    client, db = env
    logga_in(client, "ADMIN")
    aid = _nytt_arende(client)
    r = client.post("/api/skapa/filer", data={"riktning": "UPPRATTAD", "arende_id": str(aid)},
                    files=[("filer", ("p.pdf", _pdf("Fel protokoll i ärendet"), "application/pdf"))], headers=_h(client))
    hid = r.json()["nya"][0]
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    form = s.select_one(f"form[hx-post='/api/arenden/{aid}/ta-bort-handling']")
    assert form and form.select_one("button.tabort") and "finns kvar i diariet" in form["hx-confirm"]
    r = client.post(f"/api/arenden/{aid}/ta-bort-handling", data={"handling_id": str(hid)}, headers=_h(client))
    assert r.status_code == 200 and r.headers.get("HX-Refresh") == "true"
    assert rader(db, f"SELECT arende_id IS NULL AND gallrad_at IS NULL FROM handling WHERE id = {hid}") == 1
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'handling' AND rad_id = '{hid}' AND kanal = 'ur_arende'") == 1
    # Begäran i ett begäranärende har ingen papperskorg och går inte att ta bort.
    kalla, baid = sqlite3.connect(db).execute("SELECT kalla_handling_id, arende_id FROM begaran WHERE kalla_handling_id IS NOT NULL "
                                              "AND status = 'NY' LIMIT 1").fetchone() or (None, None)
    if kalla:
        s = BeautifulSoup(client.get(f"/arenden/{baid}").text, "html.parser")
        assert not s.select_one(f"form[hx-post='/api/arenden/{baid}/ta-bort-handling'] input[value='{kalla}']")
        assert client.post(f"/api/arenden/{baid}/ta-bort-handling", data={"handling_id": str(kalla)}, headers=_h(client)).status_code in (404, 409)
