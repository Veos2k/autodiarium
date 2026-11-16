"""Styrelsens sidor, andra omgången (docs/plan/2026-11-16_styrelsens_sidor.md, ST13, ST14, SU1–SU4, regel F7 i
docs/plan/2026-11-14_utseende.md). Via HTTP (AGENTS.md T1), det användaren ser (T4) och fel roll (T3)."""
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401
from test_huvudman_ansvar import anmalt_arende  # noqa: E402

pytestmark = pytest.mark.usefixtures("klagomal_ai")

SIDA = "/huvudman/statistik"
IDAG = date.today()
CSS = (Path(__file__).resolve().parents[1] / "src/diarium/static/app.css").read_text()
AMNEN = ("krankning", "klagomal", "franvaro", "uppfoljning", "incident", "handlingar")


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _sida(client, url):
    r = client.get(url)
    assert r.status_code == 200, r.text[:300]
    return BeautifulSoup(r.text, "html.parser")


def _jamfor(s, rubrik):
    for tr in s.select("#jamforelse tbody tr"):
        if tr.th.get_text(strip=True) == rubrik:
            return [td.get_text(" ", strip=True) for td in tr.find_all("td")]
    raise AssertionError(rubrik)


def _intervall(fran, till):
    return f"{SIDA}?skala=intervall&fran={fran.isoformat()}&till={till.isoformat()}"


# --- ST14: egna datum --------------------------------------------------------------------------------------------
def test_egna_datum_i_valet_och_falten(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    fran = IDAG - timedelta(days=20)
    s = _sida(client, _intervall(fran, IDAG))
    val = s.select_one("#skala")
    assert val.find("option", value="intervall").get_text(strip=True) == "Egna datum"
    assert val.find("option", value="intervall").has_attr("selected")
    assert s.select_one("#fran")["type"] == "date" and s.select_one("#fran")["value"] == fran.isoformat()
    assert s.select_one("#till")["type"] == "date" and s.select_one("#till")["value"] == IDAG.isoformat()
    assert s.select_one("#till")["max"] == IDAG.isoformat()
    # Två datum: knappen Visa syns (ett fält skickar inte direkt när man bara har valt det första datumet).
    assert s.select_one("form.styr-urval button[type=submit]")
    huvud = [th.get_text(" ", strip=True) for th in s.select("#jamforelse thead th")][1:]
    assert str(IDAG.year) in huvud[0] and str(IDAG.year - 1) in huvud[2], huvud
    # Jämförelsen: lika många dagar närmast före.
    fore_till = fran - timedelta(days=1)
    assert str(fore_till.day) in huvud[1], huvud


def test_egna_datum_raknar_det_som_hander_via_sidorna(env):
    """T1: ett klagomål som tas emot i dag räknas i ett intervall som slutar i dag, inte i ett som slutar i går. Och
    i föregående period när intervallet flyttas fram."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    fran = IDAG - timedelta(days=9)
    n0 = int(_jamfor(_sida(client, _intervall(fran, IDAG)), "Klagomål till huvudmannen")[0])
    i_gar = int(_jamfor(_sida(client, _intervall(fran - timedelta(days=1), IDAG - timedelta(days=1))),
                        "Klagomål till huvudmannen")[0])
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Klagomål på rasterna", "typ": "KLAGOMAL"}, headers=_h(client))
    assert r.status_code == 200, r.text
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    assert int(_jamfor(_sida(client, _intervall(fran, IDAG)), "Klagomål till huvudmannen")[0]) == n0 + 1
    assert int(_jamfor(_sida(client, _intervall(fran - timedelta(days=1), IDAG - timedelta(days=1))),
                       "Klagomål till huvudmannen")[0]) == i_gar


def test_egna_datum_pilarna_flyttar_lika_manga_dagar(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    fran, till = IDAG - timedelta(days=40), IDAG - timedelta(days=31)  # tio dagar
    s = _sida(client, _intervall(fran, till))
    fore = s.select_one("a.period-fore")["href"]
    assert f"fran={(fran - timedelta(days=10)).isoformat()}" in fore and f"till={(fran - timedelta(days=1)).isoformat()}" in fore
    nasta = s.select_one("a.period-nasta")["href"]
    assert f"fran={(till + timedelta(days=1)).isoformat()}" in nasta and f"till={(till + timedelta(days=10)).isoformat()}" in nasta
    # Ett intervall som slutar i dag har ingen pil framåt.
    assert not _sida(client, _intervall(IDAG - timedelta(days=5), IDAG)).select_one("a.period-nasta")


def test_egna_datum_ratt_och_fel(env):
    """Till efter i dag blir i dag, Från efter Till byter plats, längst fem år. Fel datum ger den här månaden."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client, _intervall(IDAG - timedelta(days=3), IDAG + timedelta(days=30)))
    assert s.select_one("#till")["value"] == IDAG.isoformat()
    s = _sida(client, _intervall(IDAG, IDAG - timedelta(days=7)))
    assert s.select_one("#fran")["value"] == (IDAG - timedelta(days=7)).isoformat()
    assert s.select_one("#till")["value"] == IDAG.isoformat()
    s = _sida(client, _intervall(date(2001, 1, 1), IDAG))
    assert date.fromisoformat(s.select_one("#fran")["value"]) >= IDAG.replace(year=IDAG.year - 5) - timedelta(days=1)
    s = _sida(client, f"{SIDA}?skala=intervall&fran=igar&till=x")
    assert s.select_one("#skala option[selected]")["value"] == "manad"


def test_egna_datum_ladda_ner(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    fran = IDAG - timedelta(days=14)
    s = _sida(client, _intervall(fran, IDAG))
    lank = s.select_one(".stat-ladda a")["href"]
    assert "skala=intervall" in lank and f"fran={fran.isoformat()}" in lank
    r = client.get(f"{SIDA}/export?format=csv&skala=intervall&fran={fran.isoformat()}&till={IDAG.isoformat()}")
    assert r.status_code == 200
    assert f"styrelsen-statistik-{fran.isoformat()}_{IDAG.isoformat()}.csv" in r.headers["content-disposition"]


def test_egna_datum_inte_for_andra_roller(env):
    """T3."""
    client, _ = env
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(_intervall(IDAG - timedelta(days=5), IDAG)).status_code == 403


# --- ST13: rutorna med fakta ------------------------------------------------------------------------------------
def test_fakta_talet_overst_i_alla_rutor():
    """ST13: talet stod längst ner (column-reverse), så att rutor med kort och lång text fick talen på olika höjd."""
    regel = re.search(r"\.styr-fakta > div \{[^}]*\}", CSS).group(0)
    assert "column-reverse" not in regel
    assert re.search(r"\.styr-fakta dd \{[^}]*order: -1", CSS)


# --- SU1–SU4: topp och ämnesfärger --------------------------------------------------------------------------------
@pytest.mark.parametrize("url,tal", [("/huvudman", True), ("/huvudman/sok", True), (SIDA, True),
                                     ("/huvudman/personer", True), ("/elevarenden", True)])
def test_styrelsens_topp(env, url, tal):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client, url)
    topp = s.select_one(".styr-topp")
    assert topp, url
    assert topp.find("h1") and s.h1 is topp.find("h1"), url  # rubriken står i toppen, en gång
    if tal:
        rutor = topp.select(".styr-tal li")
        assert rutor, url
        for li in rutor:
            assert li.select_one(".styr-tal-n").get_text(strip=True), url
            assert li.select_one(".styr-tal-text").get_text(strip=True), url  # aldrig bara en färg (F5)


def test_idag_talen_leder_till_delarna(env):
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client, "/huvudman")
    lankar = [a["href"] for a in s.select(".styr-topp .styr-tal a")]
    assert lankar == ["#att-gora", "#anmalningar", "#klagomal-idag", "#incidenter"], lankar
    n = len(s.select("#huvudman-att-gora li"))
    assert s.select(".styr-topp .styr-tal-n")[0].get_text(strip=True) == str(n)


def test_revisorn_far_inte_styrelsens_topp(env):
    """T3: Elevärenden delas med revisorn. Revisorn ser sidan som förut."""
    client, _ = env
    logga_in(client, "REVISOR")
    s = _sida(client, "/elevarenden")
    assert not s.select_one(".styr-topp") and not s.select(".amne-etikett")


def test_amnesfarger_pa_delarna(env):
    """SU2: samma ämne har samma färg på Statistik, Idag och Sök. Ett klagomål och en anmälan via sidorna (T1)."""
    client, db = env
    anmalt_arende(client, db)
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert client.post("/api/arenden", data={"rubrik": "Klagomål på maten", "typ": "KLAGOMAL"},
                       headers=_h(client)).status_code == 200
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    s = _sida(client, SIDA)
    for id_, amne in (("st-krankning", "krankning"), ("st-klagomal", "klagomal"), ("st-franvaro", "franvaro"),
                      ("st-uppfoljning", "uppfoljning"), ("st-incident", "incident"), ("st-handlingar", "handlingar")):
        assert f"amne-{amne}" in s.select_one(f"#{id_}")["class"], id_
    i = _sida(client, "/huvudman")
    assert "amne-klagomal" in i.select_one("#klagomal-idag")["class"]
    assert i.select("#huvudman-att-gora li")  # minst Läs anmälan
    assert i.select("#huvudman-lista .amne-prick.amne-krankning")
    assert "amne-incident" in i.select_one("#incidenter")["class"]
    for li in i.select("#huvudman-att-gora li"):
        assert any(c.startswith("amne-") for c in li["class"]), li
    k = _sida(client, "/huvudman/sok?q=klagom")
    etiketter = k.select("#sok-traffar .amne-etikett")
    assert etiketter and all("amne-klagomal" in e["class"] for e in etiketter)
    assert all(e.get_text(strip=True) == "Klagomål till huvudmannen" for e in etiketter)


def test_varje_amne_har_en_farg_i_css():
    from diarium.huvudman_statistik import AMNE_FARG
    assert set(AMNE_FARG) == set(AMNEN)
    for a in AMNEN:
        assert re.search(rf"--amne-{a}:\s*{AMNE_FARG[a]}", CSS), a  # diagrammen och sidan har samma färg
        assert re.search(rf"--amne-{a}:\s*#[0-9a-fA-F]{{6}}", CSS), a
        assert f".amne-{a}" in CSS, a


def test_diagrammet_har_amnets_farg(env):
    client, db = env
    anmalt_arende(client, db)  # en anmälan i dag, så att diagrammet har en stapel (T1)
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    s = _sida(client, SIDA)
    farg = re.search(r"--amne-krankning:\s*(#[0-9a-fA-F]{6})", CSS).group(1).lower()
    assert farg in str(s.select_one("#st-krankning .diagram svg")).lower()
