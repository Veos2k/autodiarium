"""Tester för Dag 1-checklista på Idag (P4-EXT-01), hopfällda tomma faser på Idag,
'Starta nytt ärende' på handlingssidan + #f-typ-filtrering (P4-IMP-03), HUVUDMAN/REVISOR-meny
<= 5 val (P3-SLIM-03 / P4-SLIM-09) samt inline .nasta-bar & h1/h2-brytning (P4-IMP-04)."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_dag1_checklista_visas_och_doljs_per_anvandare(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    kort = s.select_one("#dag1-checklista")
    assert kort is not None
    assert len(kort.select("li.dag1-steg")) == 5
    # Steg 1 (Huvudman) är klart i demot, steg 4/5 (IHP/styrdokument) är kvar.
    steg_text = [li.get_text(" ", strip=True) for li in kort.select("li.dag1-steg")]
    assert any("Skolan och kontaktuppgifter" in t and "Klart" in t for t in steg_text)

    # Dölj för ADMIN: försvinner för ADMIN men syns fortfarande för SYSADMIN (per användare).
    r = client.post("/api/konto/dag1", data={"dold": "1"}, headers=_h(client))
    assert r.status_code == 200
    assert BeautifulSoup(client.get("/").text, "html.parser").select_one("#dag1-checklista") is None
    # Kan återställas under Mitt konto.
    mk = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    assert mk.select_one("form[hx-post='/api/konto/dag1']") is not None

    client.cookies.clear()
    logga_in(client, "SYSADMIN")
    assert BeautifulSoup(client.get("/").text, "html.parser").select_one("#dag1-checklista") is not None

    # Återställ för ADMIN.
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert client.post("/api/konto/dag1", data={"dold": "0"}, headers=_h(client)).status_code == 200
    assert BeautifulSoup(client.get("/").text, "html.parser").select_one("#dag1-checklista") is not None

    # Negativt (T3): BESLUTSFATTARE och REVISOR ser inte checklistan och får 403 på POST /api/konto/dag1.
    for roll in ("BESLUTSFATTARE", "REVISOR"):
        client.cookies.clear()
        logga_in(client, roll)
        assert BeautifulSoup(client.get("/").text, "html.parser").select_one("#dag1-checklista") is None
        assert client.post("/api/konto/dag1", data={"dold": "1"}, headers=_h(client)).status_code == 403


def test_idag_tomma_faser_och_genvag_rad(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert s.select_one("nav.idag-genvag-rad a[href='/inlamningar']") is not None
    # Ändrat medvetet (D3, docs/plan/2026-12-22_granskning_design.md): genvägen visas bara när kortet Kalendarium inte gör det.
    assert bool(s.select_one("nav.idag-genvag-rad a[href='/kalendarium']")) != bool(s.find(id="planering"))
    # Ändrat medvetet (genomgång 2026-12-05, bo-V1/G32): tomma steg syns bara i överblicken (ol.fasflode), inte en
    # gång till som rader med "Inget just nu".
    assert not s.select(".att-gora-fas.kompakt-tom") and "Inget just nu" not in s.get_text()
    tomma = [li for li in s.select("#att-gora ol.fasflode li") if "har" not in (li.get("class") or [])]
    for li in tomma:
        assert s.find(id=li["class"][0]) is None, "ett tomt steg står inte en gång till under överblicken"


def test_starta_nytt_arende_pa_handlingssidan_och_processfilter_i_js(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT id FROM handling WHERE arende_id IS NULL AND gallrad_at IS NULL "
                    "AND id NOT IN (SELECT handling_id FROM begaran_handling) "
                    "AND id NOT IN (SELECT COALESCE(kalla_handling_id, 0) FROM begaran) LIMIT 1")
    assert hid is not None
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    # .handling-mer är en fällbar <details>-sektion (beslut av användaren 2026-12-15); öppen när handlingen saknar ärende.
    mer = s.select_one("details.handling-mer")
    assert mer is not None and mer.has_attr("open")
    assert mer.select_one("button[aria-controls='starta-arende']") is not None
    panel = mer.select_one("#starta-arende")
    assert panel is not None
    assert panel.select_one("form[hx-post='/api/arenden'] input[name='handling_id']")["value"] == str(hid)

    # Hela vägen via HTTP (T1): skapa ärendet direkt från formuläret med handling_id.
    r = client.post("/api/arenden", data={"handling_id": str(hid), "rubrik": "Nytt ärende från handling", "typ": "ARENDE"},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") == aid

    # app.js filtrerar #f-typ optgroups efter #f-process.
    js = client.get("/static/app.js").text
    assert "getElementById('f-process')" in js and "getElementById('f-typ')" in js


def test_huvudman_och_revisor_meny_max_fem_val_och_inline_nasta_bar(env):
    client, _ = env
    for roll, start_url, flik_href in (
        ("HUVUDMAN", "/huvudman", "/huvudman/personer"),
        ("REVISOR", "/", "/bladdra"),
    ):
        client.cookies.clear()
        logga_in(client, roll)
        s = BeautifulSoup(client.get(start_url).text, "html.parser")
        lankar = s.select('nav[aria-label="Huvudmeny"] a')
        assert len(lankar) <= 5, (roll, [a.get_text(strip=True) for a in lankar])
        # Sekundärvyn nås som flik under Sök.
        sok_url = "/huvudman/sok" if roll == "HUVUDMAN" else "/sok"
        s_sok = BeautifulSoup(client.get(sok_url).text, "html.parser")
        assert s_sok.select_one(f"nav.flikar a[href='{flik_href}']") is not None

    # CSS: .nasta-bar är inline (position: static) och h1/h2 har overflow-wrap: break-word.
    css = client.get("/static/app.css").text
    assert ".nasta-bar { position: static;" in css
    assert "overflow-wrap: break-word;" in css
