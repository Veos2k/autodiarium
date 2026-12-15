"""Styrelsens sidor, andra omgången (docs/plan/2026-11-16_styrelsens_sidor.md, ST13, ST14, SU1–SU4, regel F7 i
docs/plan/2026-11-14_utseende.md). Via HTTP (AGENTS.md T1), det användaren ser (T4) och fel roll (T3)."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import json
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


def _ar_innan(d, n=1):
    """Samma datum n år innan. 29 februari blir 28 februari (date.replace ger ValueError den dagen)."""
    try:
        return d.replace(year=d.year - n)
    except ValueError:
        return d.replace(year=d.year - n, day=28)


def _x_etiketter(s, id_):
    svg = s.select_one(f"#{id_} .diagram svg")
    return [t.get_text(" ", strip=True) for t in svg.find_all("text")
            if re.fullmatch(r"\d{1,2} [a-zåäö]{3}( \d{4})?", t.get_text(" ", strip=True))]


def _blanda(a, b, andel):
    """color-mix(in srgb, a andel, b)."""
    x = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    y = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(p * andel + q * (1 - andel)):02x}" for p, q in zip(x, y))


def _amne_varden(text):
    return {m[1]: m[2].lower() for m in re.finditer(r"--amne-([a-z]+):\s*(#[0-9a-fA-F]{6})", text)}


def _teman():
    import diarium
    return json.loads((Path(diarium.__file__).parent / "content" / "teman.json").read_text(encoding="utf-8"))["teman"]


def _farger_for(client, tema):
    """Ämnesfärgerna som en sida i temat får: app.css, och /tema.css för mörka teman (via HTTP)."""
    r = client.get(f"/tema.css?tema={tema['id']}")
    assert r.status_code == 200
    f = _amne_varden(CSS.split("/* Utseende på hela webbplatsen")[0])
    f.update(_amne_varden(r.text))
    v = {a: f[a] for a in AMNEN}
    v["klagomal-skola"] = _blanda(f["klagomal"], "#ffffff", .6)
    v["ingen"] = "#64748b"
    return v


def _procent(regel, egenskap):
    m = re.search(rf"\.{regel} \{{[^}}]*{egenskap}: color-mix\(in srgb, var\(--amne[^)]*\) (\d+)%, (var\(--[a-z-]+\)|#[0-9a-f]{{6}})\)", CSS)
    assert m, (regel, egenskap)
    return int(m[1]) / 100, m[2].strip()


# --- ST13, SU2, mobil & WCAG-kontrast i alla teman ---------------------------------------------------------------
def test_css_amnesfarger_och_kontrast_i_alla_teman(env):
    """ST13, SU2, mobil-layout och WCAG 1.4.3/1.4.11 för alla teman och mörka teman."""
    from test_teman import kontrast
    from diarium.huvudman_statistik import AMNE_FARG, _ljusare

    # ST13: talet överst i alla rutor.
    regel = re.search(r"\.styr-fakta > div \{[^}]*\}", CSS).group(0)
    assert "column-reverse" not in regel
    assert re.search(r"\.styr-fakta dd \{[^}]*order: -1", CSS)

    # Varje ämne har samma färg i CSS och i diagrammen.
    assert set(AMNE_FARG) == set(AMNEN)
    for a in AMNEN:
        assert re.search(rf"--amne-{a}:\s*{AMNE_FARG[a]}", CSS), a
        assert re.search(rf"--amne-{a}:\s*#[0-9a-fA-F]{{6}}", CSS), a
        assert f".amne-{a}" in CSS, a

    # Live-granskning 2026-11-22: mobil-layout för .styr-tal och .vantar-tjanst.
    assert re.search(r"\.styr-tal > li[^{]*\{[^}]*min-width:\s*0", CSS)
    assert re.search(r"\.styr-tal-text\s*\{[^}]*overflow-wrap:\s*break-word", CSS)
    assert "repeat(2, minmax(0, 1fr))" in CSS
    assert re.search(r"\.vantar-tjanst\s*\{[^}]*clear:\s*both", CSS)

    # WCAG-kontrast i alla teman + mörka temans --amne-*-variabler i /tema.css.
    client, _ = env
    vald_andel, vald_mot = _procent(r"styr-tal > li\.vald \.styr-tal-n", "color")
    et_text, et_text_mot = _procent("amne-etikett", "color")
    et_bg, et_bg_mot = _procent("amne-etikett", "background")
    fel = []
    for t in _teman():
        if t["mork"]:
            r_mork = client.get(f"/tema.css?tema={t['id']}")
            assert set(_amne_varden(r_mork.text)) >= set(AMNEN), t["id"]
        f, tf = _farger_for(client, t), t["farger"]
        mot = lambda x: tf[x[6:-1].replace("-", "_")] if x.startswith("var(") else x  # noqa: E731
        for a, farg in f.items():
            n = _blanda(farg, mot(vald_mot), vald_andel)
            if kontrast(n, "#ffffff") < 4.5:
                fel.append(f"{t['id']} vald {a} {kontrast(n, '#ffffff'):.2f}")
            text, bg = _blanda(farg, mot(et_text_mot), et_text), _blanda(farg, mot(et_bg_mot), et_bg)
            if a != "klagomal-skola" and kontrast(text, bg) < 4.5:
                fel.append(f"{t['id']} etikett {a} {kontrast(text, bg):.2f}")
        for a in AMNEN:
            if kontrast(f[a], tf["surface"]) < 3:
                fel.append(f"{t['id']} stapel {a} {kontrast(f[a], tf['surface']):.2f}")
    assert not fel, fel
    for a, h in AMNE_FARG.items():
        assert re.search(rf'\[fill="{h}"\][^{{]*\{{ fill: var\(--amne-{a}\)', CSS), a
        assert re.search(rf'\[fill="{_ljusare(h)}"\][^{{]*\{{ fill: color-mix\(in srgb, var\(--amne-{a}\)', CSS), a


# --- ST14, SU1–SU4 och granskningen 2026-11-18: alla läsande sidkontroller + T3 ----------------------------------
def test_egna_datum_granser_topp_och_roller(env):
    """ST14, SU1, granskningen 2026-11-18 (år 0001–2000, min/max, dolda årskolumner) och T3 på en gemensam bas."""
    from diarium import huvudman_statistik as HS

    client, _ = env
    logga_in(client, "HUVUDMAN")

    # ST14: egna datum i valet och fälten.
    fran = IDAG - timedelta(days=20)
    s = _sida(client, _intervall(fran, IDAG))
    val = s.select_one("#skala")
    assert val.find("option", value="intervall").get_text(strip=True) == "Egna datum"
    assert val.find("option", value="intervall").has_attr("selected")
    assert s.select_one("#fran")["type"] == "date" and s.select_one("#fran")["value"] == fran.isoformat()
    assert s.select_one("#till")["type"] == "date" and s.select_one("#till")["value"] == IDAG.isoformat()
    assert s.select_one("#till")["max"] == IDAG.isoformat()
    assert s.select_one("form.styr-urval button[type=submit]")
    huvud = [th.get_text(" ", strip=True) for th in s.select("#jamforelse thead th")][1:]
    assert str(IDAG.year) in huvud[0] and str(IDAG.year - 1) in huvud[2], huvud
    assert huvud[1] == HS.intervall_namn(fran - timedelta(days=21), fran - timedelta(days=1)), huvud
    # Min/max på datum- och periodfälten.
    for id_ in ("fran", "till"):
        assert s.select_one(f"#{id_}")["min"] == "2000-01-01" and s.select_one(f"#{id_}")["max"] == IDAG.isoformat()
    assert _sida(client, f"{SIDA}?skala=manad").select_one("#period")["min"] == "2000-01"
    assert _sida(client, f"{SIDA}?skala=vecka").select_one("#period")["min"] == "2000-W01"
    assert _sida(client, f"{SIDA}?skala=ar").select_one("#period")["min"] == "2000"

    # Pilarna flyttar lika många dagar; intervall som slutar i dag har ingen pil framåt.
    f10, t10 = IDAG - timedelta(days=40), IDAG - timedelta(days=31)
    s10 = _sida(client, _intervall(f10, t10))
    fore = s10.select_one("a.period-fore")["href"]
    assert f"fran={(f10 - timedelta(days=10)).isoformat()}" in fore and f"till={(f10 - timedelta(days=1)).isoformat()}" in fore
    nasta = s10.select_one("a.period-nasta")["href"]
    assert f"fran={(t10 + timedelta(days=1)).isoformat()}" in nasta and f"till={(t10 + timedelta(days=10)).isoformat()}" in nasta
    assert not _sida(client, _intervall(IDAG - timedelta(days=5), IDAG)).select_one("a.period-nasta")

    # Rätt och fel datum: framtid blir i dag, omvända byter plats, max 5 år, skräp -> månad.
    assert _sida(client, _intervall(IDAG - timedelta(days=3), IDAG + timedelta(days=30))).select_one("#till")["value"] == IDAG.isoformat()
    s_byt = _sida(client, _intervall(IDAG, IDAG - timedelta(days=7)))
    assert s_byt.select_one("#fran")["value"] == (IDAG - timedelta(days=7)).isoformat()
    assert s_byt.select_one("#till")["value"] == IDAG.isoformat()
    s_5ar = _sida(client, _intervall(date(2001, 1, 1), IDAG))
    assert date.fromisoformat(s_5ar.select_one("#fran")["value"]) >= _ar_innan(IDAG, 5) - timedelta(days=1)
    assert _sida(client, f"{SIDA}?skala=intervall&fran=igar&till=x").select_one("#skala option[selected]")["value"] == "manad"

    # Ladda ner egna datum.
    fran14 = IDAG - timedelta(days=14)
    s14 = _sida(client, _intervall(fran14, IDAG))
    lank = s14.select_one(".stat-ladda a")["href"]
    assert "skala=intervall" in lank and f"fran={fran14.isoformat()}" in lank
    r_csv = client.get(f"{SIDA}/export?format=csv&skala=intervall&fran={fran14.isoformat()}&till={IDAG.isoformat()}")
    assert r_csv.status_code == 200
    assert f"styrelsen-statistik-{fran14.isoformat()}_{IDAG.isoformat()}.csv" in r_csv.headers["content-disposition"]

    # Året innan döljs när intervallet är >= 1 år; kortare har 3 kolumner.
    s_lang = _sida(client, _intervall(IDAG - timedelta(days=364), IDAG))
    assert len([th.get_text(" ", strip=True) for th in s_lang.select("#jamforelse thead th")][1:]) == 2
    assert len(_jamfor(s_lang, "Klagomål till huvudman")) == 2
    assert "Samma period året innan" not in str(s_lang.select_one("#st-krankning"))
    assert len([th for th in _sida(client, _intervall(IDAG - timedelta(days=30), IDAG)).select("#jamforelse thead th")][1:]) == 3

    # Tidiga år (0001–1999) ger den här perioden utan 500/OverflowError.
    for fraga, skala, period in [
        ("skala=intervall&fran=0001-01-01&till=0001-01-05", "manad", "manad"),
        ("skala=intervall&fran=0040-01-01&till=0044-12-31", "manad", "manad"),
        ("skala=intervall&fran=1999-12-31&till=1999-12-31", "manad", "manad"),
        ("skala=intervall&period=0001", "intervall", None),
        ("skala=intervall&period=0050-03", "intervall", None),
        ("skala=manad&period=0001-01", "manad", "manad"),
        ("skala=vecka&period=0001-W01", "vecka", "vecka"),
        ("skala=ar&period=0001", "ar", "ar"),
        ("skala=ar&period=0099", "ar", "ar"),
    ]:
        st = _sida(client, f"{SIDA}?{fraga}")
        assert st.select_one("#skala option[selected]")["value"] == skala, fraga
        if period:
            assert st.select_one("#period")["value"] == HS.kod(period, IDAG), fraga
        else:
            assert st.select_one("#fran")["value"] == (IDAG - timedelta(days=29)).isoformat(), fraga
            assert st.select_one("#till")["value"] == IDAG.isoformat(), fraga
        assert not re.search(r"\b0\d{3}\b", st.select_one("#jamforelse").get_text(" ")), fraga

    # År 2000 (gränsen) går att visa i alla skalor.
    for fraga in ("skala=intervall&fran=2000-01-01&till=2000-01-31", "skala=manad&period=2000-01",
                  "skala=vecka&period=2000-W01", "skala=ar&period=2000"):
        assert "2000" in _sida(client, f"{SIDA}?{fraga}").select_one(".styr-period").get_text(" "), fraga

    # SU1: styrelsens topp på alla fem sidor + länkar på Idag och Personer.
    for url in ("/huvudman", "/huvudman/sok", SIDA, "/huvudman/personer", "/elevarenden"):
        sp = _sida(client, url)
        topp = sp.select_one(".styr-topp")
        assert topp and topp.find("h1") and sp.h1 is topp.find("h1"), url
        rutor = topp.select(".styr-tal li")
        assert rutor, url
        for li in rutor:
            assert li.select_one(".styr-tal-n").get_text(strip=True), url
            assert li.select_one(".styr-tal-text").get_text(strip=True), url
        if url == "/huvudman":
            lankar = [a["href"] for a in sp.select(".styr-topp .styr-tal a")]
            # "Att besluta" i styrdokumenten sedan styrelsens rum S7 (B5, beslut av användaren 2026-12-14).
            assert lankar == ["#att-gora", "#anmalningar", "#klagomal-idag", "#incidenter", "#att-besluta"], lankar
            assert sp.select(".styr-topp .styr-tal-n")[0].get_text(strip=True) == str(len(sp.select("#huvudman-att-gora li")))
        elif url == "/huvudman/personer":
            assert len(rutor) == 3
            for a in sp.select(".styr-topp .styr-tal a"):
                assert a["href"].startswith("#") and sp.find(id=a["href"][1:]), a["href"]
            if not sp.select_one("#personer-lista"):
                assert not sp.select(".styr-topp .styr-tal a")
                assert all(li.select_one(".styr-tal-n").get_text(strip=True) == "0" for li in rutor)

    # T3: andra roller får inte egna datum och revisorn får inte styrelsens topp.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(_intervall(IDAG - timedelta(days=5), IDAG)).status_code == 403
    client.cookies.clear()
    logga_in(client, "REVISOR")
    sr = _sida(client, "/elevarenden")
    assert not sr.select_one(".styr-topp") and not sr.select(".amne-etikett")


def test_tidiga_ar_i_filerna(env):
    """Granskningen 2026-11-18: filen under Ladda ner gav 500 i alla format vid datum före 2000."""
    from diarium.statistik_rapport import FORMAT
    client, _ = env
    logga_in(client, "HUVUDMAN")
    # Alla 7 exportformat på ogiltigt intervall + månadsparameter (båda faller tillbaka till innevarande månad).
    for f in FORMAT:
        r = client.get(f"{SIDA}/export?format={f}&skala=intervall&fran=0001-01-01&till=0001-01-03")
        assert r.status_code == 200, (f, r.text[:200])
        assert f"styrelsen-statistik-{IDAG.strftime('%Y-%m')}.{f}" in r.headers["content-disposition"]
    r2 = client.get(f"{SIDA}/export?format=csv&skala=manad&period=0001-01")
    assert r2.status_code == 200
    assert f"styrelsen-statistik-{IDAG.strftime('%Y-%m')}.csv" in r2.headers["content-disposition"]


def test_egna_datum_raknar_det_som_hander_via_sidorna(env):
    """T1: ett klagomål som tas emot i dag räknas i ett intervall som slutar i dag, inte i ett som slutar i går."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    fran = IDAG - timedelta(days=9)
    n0 = int(_jamfor(_sida(client, _intervall(fran, IDAG)), "Klagomål till huvudman")[0])
    i_gar = int(_jamfor(_sida(client, _intervall(fran - timedelta(days=1), IDAG - timedelta(days=1))),
                        "Klagomål till huvudman")[0])
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Klagomål på rasterna", "typ": "KLAGOMAL"}, headers=_h(client))
    assert r.status_code == 200, r.text
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    assert int(_jamfor(_sida(client, _intervall(fran, IDAG)), "Klagomål till huvudman")[0]) == n0 + 1
    assert int(_jamfor(_sida(client, _intervall(fran - timedelta(days=1), IDAG - timedelta(days=1))),
                       "Klagomål till huvudman")[0]) == i_gar


def test_amnesfarger_diagram_och_langt_intervall(env):
    """SU2 + granskningen 2026-11-18: ämnesfärger på Statistik/Idag/Sök, diagramfärg och x-etiketter på långt intervall."""
    from diarium import huvudman_statistik as HS
    client, db = env
    anmalt_arende(client, db)
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert client.post("/api/arenden", data={"rubrik": "Klagomål på maten", "typ": "KLAGOMAL"},
                       headers=_h(client)).status_code == 200
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")

    # SU2: delar och diagramfärg på Statistik.
    s = _sida(client, SIDA)
    for id_, amne in (("st-krankning", "krankning"), ("st-klagomal", "klagomal"), ("st-franvaro", "franvaro"),
                      ("st-uppfoljning", "uppfoljning"), ("st-incident", "incident"), ("st-handlingar", "handlingar")):
        assert f"amne-{amne}" in s.select_one(f"#{id_}")["class"], id_
    farg = re.search(r"--amne-krankning:\s*(#[0-9a-fA-F]{6})", CSS).group(1).lower()
    assert farg in str(s.select_one("#st-krankning .diagram svg")).lower()

    # SU2: Idag och Sök.
    i = _sida(client, "/huvudman")
    assert "amne-klagomal" in i.select_one("#klagomal-idag")["class"]
    assert i.select("#huvudman-att-gora li")
    assert i.select("#huvudman-lista .amne-prick.amne-krankning")
    assert "amne-incident" in i.select_one("#incidenter")["class"]
    for li in i.select("#huvudman-att-gora li"):
        assert any(c.startswith("amne-") for c in li["class"]), li
    k = _sida(client, "/huvudman/sok?q=klagom")
    etiketter_k = k.select("#sok-traffar .amne-etikett")
    assert etiketter_k and all("amne-klagomal" in e["class"] for e in etiketter_k)
    assert all(e.get_text(strip=True) == "Klagomål till huvudman" for e in etiketter_k)

    # Diagrammets etiketter för långt (1 år) och kort (7 dagar) intervall.
    fran = IDAG - timedelta(days=364)
    s_lang = _sida(client, _intervall(fran, IDAG))
    etiketter = _x_etiketter(s_lang, "st-krankning")
    assert etiketter and len(etiketter) == len(set(etiketter)), etiketter
    assert all(re.search(r"\d{4}$", e) for e in etiketter), etiketter
    assert etiketter[-1] == HS.kort_datum(fran), etiketter
    forsta = date(int(etiketter[0][-4:]), 1, 1)
    assert forsta >= IDAG - timedelta(days=HS.LANGST_DAGAR + 366), etiketter
    kort = _x_etiketter(_sida(client, _intervall(IDAG - timedelta(days=6), IDAG)), "st-krankning")
    assert len(kort) == len(set(kort)), kort
