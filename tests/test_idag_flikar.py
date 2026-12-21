"""Tester för flikar i 'Väntar på dig' på Idag (beslut av användaren 2026-12-21, docs/plan/2026-12-21_idag_flikar.md)."""
from bs4 import BeautifulSoup

from tests.test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def _soup(resp):
    assert resp.status_code == 200, resp.text[:400]
    return BeautifulSoup(resp.text, "html.parser")


def test_idag_flikar_visar_ett_steg_i_taget_och_extra_flik(env):
    """IF1–IF3: 4 steg + 5:e fliken Elevärenden & personal; bara första icke-tomma steget är synligt som standard."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _soup(client.get("/"))
    ag = s.select_one("#att-gora")
    assert ag is not None

    # Fem flikar i tablist: 4 steg + Elevärenden & personal.
    flikar = ag.select("ol.fasflode[role='tablist'] a[role='tab']")
    assert len(flikar) == 5, [f.get_text(" ", strip=True) for f in flikar]
    namn = [f.select_one(".fasflode-namn").get_text(strip=True) for f in flikar]
    assert namn[:4] == ["Ta emot", "Samla handlingar", "Pröva och besluta", "Skicka"]
    assert "Elevärenden" in namn[4]

    # Bara en icke-tom panel är synlig (utan hidden) som standard, och det är den första icke-tomma fliken.
    paneler = ag.select("[data-fas-panel]")
    synliga = [p for p in paneler if not p.has_attr("hidden")]
    assert len(synliga) == 1, [(p.get("id"), p.has_attr("hidden")) for p in paneler]
    forsta_har = ag.select_one("ol.fasflode li.har a[role='tab']")
    assert forsta_har is not None
    assert forsta_har.get("aria-selected") == "true"
    assert synliga[0]["id"] == forsta_har.get("aria-controls")

    # Antalsräknare finns på flikar med uppgifter.
    assert forsta_har.select_one(".fasflode-raknare") is not None

    # Query-param ?fas=samla öppnar direkt den fliken (fungerar även utan JS).
    s2 = _soup(client.get("/?fas=samla"))
    ag2 = s2.select_one("#att-gora")
    samla_tab = ag2.select_one("a[role='tab'][data-fas='samla']")
    assert samla_tab is not None and samla_tab.get("aria-selected") == "true"
    synliga2 = [p for p in ag2.select("[data-fas-panel]") if not p.has_attr("hidden")]
    assert len(synliga2) == 1 and synliga2[0]["data-fas-panel"] == "samla"


def test_beslutsfattare_har_elevarenden_i_femte_fliken(env):
    """IF3: Elevärenden (#fas-eht) och personaluppgifter (#fas-tjanst) ligger i femte flikens panel (#fas-ovrigt)."""
    client, _ = env
    logga_in(client, "BESLUTSFATTARE")
    s = _soup(client.get("/"))
    ag = s.select_one("#att-gora")
    ovrigt_panel = ag.select_one("#fas-ovrigt[data-fas-panel='ovrigt']")
    assert ovrigt_panel is not None
    # Elevärenden ligger inuti #fas-ovrigt, inte som lös låda utanför.
    assert ovrigt_panel.select_one("#fas-eht") is not None or ovrigt_panel.select_one("#fas-tjanst") is not None
    # Femte fliken är markerad med .har och leder till #fas-ovrigt.
    tab5 = ag.select_one("a[role='tab'][data-fas='ovrigt']")
    assert tab5 is not None and tab5.get("aria-controls") == "fas-ovrigt"
    assert "har" in (tab5.parent.get("class") or [])


def test_idag_visa_alla_kryssruta_sparas_och_behorighet(env):
    """IF4 + T3: kryssrutan 'Visa alla' fäller ut alla icke-tomma paneler, sparas per användare och spärrar obehöriga roller."""
    client, _ = env
    logga_in(client, "ADMIN")
    s0 = _soup(client.get("/"))
    cb0 = s0.select_one("#att-gora input#idag-visa-alla[type='checkbox']")
    assert cb0 is not None and not cb0.has_attr("checked")

    # Kryssa i Visa alla -> sparas på servern.
    r = client.post("/api/konto/idag-visa-alla", data={"visa_alla": "1"}, headers=_h(client))
    assert r.status_code == 200 and r.json()["idag_visa_alla"] is True

    # Nästa sidladdning: ikryssad och ALLA icke-tomma paneler synliga samtidigt (ingen hidden).
    s1 = _soup(client.get("/"))
    ag1 = s1.select_one("#att-gora")
    assert "visa-alla" in (ag1.get("class") or [])
    cb1 = ag1.select_one("input#idag-visa-alla[type='checkbox']")
    assert cb1 is not None and cb1.has_attr("checked")
    paneler1 = ag1.select("[data-fas-panel]")
    assert len(paneler1) >= 2
    assert all(not p.has_attr("hidden") for p in paneler1)

    # Bocka ur igen -> tillbaka till bara en synlig panel.
    r2 = client.post("/api/konto/idag-visa-alla", data={"visa_alla": "0"}, headers=_h(client))
    assert r2.status_code == 200 and r2.json()["idag_visa_alla"] is False
    s2 = _soup(client.get("/"))
    synliga2 = [p for p in s2.select("#att-gora [data-fas-panel]") if not p.has_attr("hidden")]
    assert len(synliga2) == 1

    # Negativt (T3): REVISOR, EHT och HUVUDMAN får 403 på POST /api/konto/idag-visa-alla.
    for roll in ("REVISOR", "EHT", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.post("/api/konto/idag-visa-alla", data={"visa_alla": "1"}, headers=_h(client)).status_code == 403


def test_ta_emot_kort_och_huvudman_kort_ligger_i_sina_flikar(env):
    """IF6: Att granska, Bortsorterad e-post, Rättelser och Taggförslag ligger i flik 1 (#fas-in),
    och Att anmäla till huvudman ligger i flik 5 (#fas-ovrigt) — inga lösa Ta emot-kort utanför #att-gora."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _soup(client.get("/"))
    fas_in = s.select_one("#att-gora #fas-in")
    assert fas_in is not None
    assert fas_in.select_one("#granska-kort") is not None
    assert fas_in.select_one("#epost-karantan") is not None
    # Inga duplicerade hopplänkar till kort som redan ligger i samma flik.
    assert fas_in.select_one('a[href="/#granska-kort"]') is None
    assert fas_in.select_one('a[href="/#epost-karantan"]') is None
    assert fas_in.select_one('a[href="/#rattelser"]') is None
    assert fas_in.select_one('a[href="/#taggar"]') is None
    # Inga lösa fas-in-kort utanför #att-gora.
    utanfor = [el for el in s.select(".fas-in") if not el.find_parent(id="att-gora")]
    assert utanfor == [], [el.get("id") for el in utanfor]

    # BESLUTSFATTARE: #huvudman-kort ligger inne i #att-gora #fas-ovrigt (flik 5), utan duplicerad hopplänk.
    logga_in(client, "BESLUTSFATTARE")
    s_bo = _soup(client.get("/"))
    fas_ov = s_bo.select_one("#att-gora #fas-ovrigt")
    assert fas_ov is not None
    assert fas_ov.select_one("#huvudman-kort") is not None
    assert fas_ov.select_one('a[href="/#huvudman-kort"]') is None
    # Negativt: BESLUTSFATTARE ser fortfarande inte ADMIN:s Ta emot-kort.
    assert s_bo.select_one("#granska-kort") is None
    assert s_bo.select_one("#epost-karantan") is None
