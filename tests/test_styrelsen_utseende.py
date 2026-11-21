"""Styrelsens sidor, andra omgången (docs/plan/2026-11-16_styrelsens_sidor.md, ST13, ST14, SU1–SU4, regel F7 i
docs/plan/2026-11-14_utseende.md). Via HTTP (AGENTS.md T1), det användaren ser (T4) och fel roll (T3)."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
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
    # Jämförelsen: lika många dagar närmast före. Ändrat medvetet (2026-11-18, granskningen): förut bara dagen i
    # rubriken ("2" fanns alltid i året 2026). Nu hela texten.
    from diarium.huvudman_statistik import intervall_namn
    assert huvud[1] == intervall_namn(fran - timedelta(days=21), fran - timedelta(days=1)), huvud


def test_egna_datum_raknar_det_som_hander_via_sidorna(env):
    """T1: ett klagomål som tas emot i dag räknas i ett intervall som slutar i dag, inte i ett som slutar i går. Och
    i föregående period när intervallet flyttas fram."""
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
    # Ändrat medvetet (2026-11-18, granskningen): IDAG.replace(year=...) gav ValueError den 29 februari.
    assert date.fromisoformat(s.select_one("#fran")["value"]) >= _ar_innan(IDAG, 5) - timedelta(days=1)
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
    assert all(e.get_text(strip=True) == "Klagomål till huvudman" for e in etiketter)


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



# --- Granskningen 2026-11-18: tidiga år, långa intervall, mörka teman ------------------------------------------------
def _ar_innan(d, n=1):
    """Samma datum n år innan. 29 februari blir 28 februari (date.replace ger ValueError den dagen)."""
    try:
        return d.replace(year=d.year - n)
    except ValueError:
        return d.replace(year=d.year - n, day=28)


@pytest.mark.parametrize("fraga,skala,period", [
    ("skala=intervall&fran=0001-01-01&till=0001-01-05", "manad", "manad"),
    ("skala=intervall&fran=0040-01-01&till=0044-12-31", "manad", "manad"),
    ("skala=intervall&fran=1999-12-31&till=1999-12-31", "manad", "manad"),
    ("skala=intervall&period=0001", "intervall", None),
    ("skala=intervall&period=0050-03", "intervall", None),
    ("skala=manad&period=0001-01", "manad", "manad"),
    ("skala=vecka&period=0001-W01", "vecka", "vecka"),
    ("skala=ar&period=0001", "ar", "ar"),
    ("skala=ar&period=0099", "ar", "ar")])
def test_tidiga_ar_ger_den_har_perioden(env, fraga, skala, period):
    """Granskningen 2026-11-18: år 0001–0099 gav 500 (OverflowError). Ett datum före 2000 är ett fel datum: sidan visar
    den här perioden, som för andra fel datum (docs/reference/http-api.md)."""
    from diarium import huvudman_statistik as HS
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client, f"{SIDA}?{fraga}")
    assert s.select_one("#skala option[selected]")["value"] == skala
    if period:
        assert s.select_one("#period")["value"] == HS.kod(period, IDAG)
    else:  # egna datum utan fran och till: de senaste 30 dagarna
        assert s.select_one("#fran")["value"] == (IDAG - timedelta(days=29)).isoformat()
        assert s.select_one("#till")["value"] == IDAG.isoformat()
    assert not re.search(r"\b0\d{3}\b", s.select_one("#jamforelse").get_text(" "))


@pytest.mark.parametrize("fraga", ["skala=intervall&fran=2000-01-01&till=2000-01-31", "skala=manad&period=2000-01",
                                   "skala=vecka&period=2000-W01", "skala=ar&period=2000"])
def test_ar_2000_gar_att_visa(env, fraga):
    """Granskningen 2026-11-18: gränsen. 2000 visas, och diagrammen räknar bakåt utan fel."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client, f"{SIDA}?{fraga}")
    assert "2000" in s.select_one(".styr-period").get_text(" ")


def test_tidiga_ar_i_filerna(env):
    """Granskningen 2026-11-18: filen under Ladda ner gav 500 i alla format."""
    from diarium.statistik_rapport import FORMAT
    client, _ = env
    logga_in(client, "HUVUDMAN")
    for f in FORMAT:
        for fraga in ("skala=intervall&fran=0001-01-01&till=0001-01-03", "skala=manad&period=0001-01"):
            r = client.get(f"{SIDA}/export?format={f}&{fraga}")
            assert r.status_code == 200, (f, fraga, r.text[:200])
            assert f"styrelsen-statistik-{IDAG.strftime('%Y-%m')}.{f}" in r.headers["content-disposition"]


def test_datumfalten_har_min_och_max(env):
    """Granskningen 2026-11-18: utan min blir ett år som skrivs "26" år 0026 i webbläsaren."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    s = _sida(client, _intervall(IDAG - timedelta(days=5), IDAG))
    for id_ in ("fran", "till"):
        assert s.select_one(f"#{id_}")["min"] == "2000-01-01" and s.select_one(f"#{id_}")["max"] == IDAG.isoformat()
    assert _sida(client, f"{SIDA}?skala=manad").select_one("#period")["min"] == "2000-01"
    assert _sida(client, f"{SIDA}?skala=vecka").select_one("#period")["min"] == "2000-W01"
    assert _sida(client, f"{SIDA}?skala=ar").select_one("#period")["min"] == "2000"


def _x_etiketter(s, id_):
    svg = s.select_one(f"#{id_} .diagram svg")
    return [t.get_text(" ", strip=True) for t in svg.find_all("text") if re.fullmatch(r"\d{1,2} [a-zåäö]{3}( \d{4})?",
                                                                                     t.get_text(" ", strip=True))]


def test_diagrammet_for_ett_langt_intervall(env):
    """Granskningen 2026-11-18: ett år gav tolv etiketter utan år (20 nov, 20 nov, 19 nov ...) och fönster som började
    tolv år bakåt. Nu: varje etikett är unik och har året, och diagrammet går inte längre bakåt än fem år (LANGST_DAGAR)."""
    from diarium import huvudman_statistik as HS
    client, db = env
    anmalt_arende(client, db)  # en anmälan i dag, så att diagrammet har en stapel (T1)
    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    fran = IDAG - timedelta(days=364)
    s = _sida(client, _intervall(fran, IDAG))
    etiketter = _x_etiketter(s, "st-krankning")
    assert etiketter and len(etiketter) == len(set(etiketter)), etiketter
    assert all(re.search(r"\d{4}$", e) for e in etiketter), etiketter
    assert etiketter[-1] == HS.kort_datum(fran), etiketter
    forsta = date(int(etiketter[0][-4:]), 1, 1)
    assert forsta >= IDAG - timedelta(days=HS.LANGST_DAGAR + 366), etiketter
    # Ett kort intervall inom ett år: etiketterna utan år, tolv stycken.
    kort = _x_etiketter(_sida(client, _intervall(IDAG - timedelta(days=6), IDAG)), "st-krankning")
    assert len(kort) == len(set(kort)), kort


def test_aret_innan_doljs_nar_det_ar_perioden_innan(env):
    """Granskningen 2026-11-18: för ett år eller längre var "samma datum året innan" samma dagar som perioden innan
    (eller en del av perioden). Då visas bara perioden innan."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    fran = IDAG - timedelta(days=364)
    s = _sida(client, _intervall(fran, IDAG))
    huvud = [th.get_text(" ", strip=True) for th in s.select("#jamforelse thead th")][1:]
    assert len(huvud) == 2, huvud
    assert len(_jamfor(s, "Klagomål till huvudman")) == 2
    assert "Samma period året innan" not in str(s.select_one("#st-krankning"))
    # Kortare än ett år: tre kolumner som förut.
    s = _sida(client, _intervall(IDAG - timedelta(days=30), IDAG))
    assert len([th for th in s.select("#jamforelse thead th")][1:]) == 3


def _hex(t):
    t = t.strip().lower()
    return t if re.fullmatch(r"#[0-9a-f]{6}", t) else None


def _blanda(a, b, andel):
    """color-mix(in srgb, a andel, b)."""
    x = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    y = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(p * andel + q * (1 - andel)):02x}" for p, q in zip(x, y))


def _amne_varden(text):
    return {m[1]: m[2].lower() for m in re.finditer(r"--amne-([a-z]+):\s*(#[0-9a-fA-F]{6})", text)}


def _teman():
    import json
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


def test_amnesfargerna_har_kontrast_i_alla_teman(env):
    """Granskningen 2026-11-18 (WCAG 1.4.3 och 1.4.11), räknat för alla teman:
    - talet i den valda rutan på Sök (vit ruta): 4,5:1 (var 1,86:1 i mörka teman);
    - etiketten för ämnet (.amne-etikett, liten text): 4,5:1 (var 4,43 i några ljusa teman);
    - staplarna i diagrammen mot ytan: 3:1, med samma ämnesfärg som bandet (var de ljusa färgerna i mörka teman)."""
    from test_teman import kontrast
    from diarium.huvudman_statistik import AMNE_FARG, _ljusare
    client, _ = env
    vald_andel, vald_mot = _procent(r"styr-tal > li\.vald \.styr-tal-n", "color")
    et_text, et_text_mot = _procent("amne-etikett", "color")
    et_bg, et_bg_mot = _procent("amne-etikett", "background")
    fel = []
    for t in _teman():
        f, tf = _farger_for(client, t), t["farger"]
        mot = lambda x: tf[x[6:-1].replace("-", "_")] if x.startswith("var(") else x  # noqa: E731
        for a, farg in f.items():
            n = _blanda(farg, mot(vald_mot), vald_andel)
            if kontrast(n, "#ffffff") < 4.5:
                fel.append(f"{t['id']} vald {a} {kontrast(n, '#ffffff'):.2f}")
            text, bg = _blanda(farg, mot(et_text_mot), et_text), _blanda(farg, mot(et_bg_mot), et_bg)
            if a != "klagomal-skola" and kontrast(text, bg) < 4.5:  # klagomal-skola finns bara på nyckeltalen
                fel.append(f"{t['id']} etikett {a} {kontrast(text, bg):.2f}")
        for a in AMNEN:
            if kontrast(f[a], tf["surface"]) < 3:
                fel.append(f"{t['id']} stapel {a} {kontrast(f[a], tf['surface']):.2f}")
    assert not fel, fel
    # Diagrammen får färgen från --amne-* (CSS före fill-attributet), så att mörka teman får de ljusa tonerna.
    for a, h in AMNE_FARG.items():
        assert re.search(rf'\[fill="{h}"\][^{{]*\{{ fill: var\(--amne-{a}\)', CSS), a
        assert re.search(rf'\[fill="{_ljusare(h)}"\][^{{]*\{{ fill: color-mix\(in srgb, var\(--amne-{a}\)', CSS), a


def test_mork_tema_har_alla_amnesfarger(env):
    """Granskningen 2026-11-18: ett stavfel i --amne-* i /tema.css syntes inte i något test."""
    client, _ = env
    for t in _teman():
        if t["mork"]:
            r = client.get(f"/tema.css?tema={t['id']}")
            assert set(_amne_varden(r.text)) >= set(AMNEN), t["id"]


def test_personer_talen_leder_bara_till_det_som_finns(env):
    """Granskningen 2026-11-18: talen ledde till #personer-lista, som inte finns när listan är tom."""
    client, _ = env
    logga_in(client, "HUVUDMAN")
    r = client.get("/huvudman/personer")
    s = BeautifulSoup(r.text, "html.parser")
    rutor = s.select(".styr-topp .styr-tal li")
    assert len(rutor) == 3
    for a in s.select(".styr-topp .styr-tal a"):
        assert a["href"].startswith("#") and s.find(id=a["href"][1:]), a["href"]
    if not s.select_one("#personer-lista"):
        assert not s.select(".styr-topp .styr-tal a")
        assert all(li.select_one(".styr-tal-n").get_text(strip=True) == "0" for li in rutor)


def test_mobil_layout_styr_tal_och_tjanst_kort():
    """Live-granskning 2026-11-22: långa ord i .styr-tal (t.ex. Personuppgiftsincidenter) får inte trycka ut rutan på
    mobil, och .vantar-tjanst på /eht får inte tryckas ihop av flytande .sektion-om."""
    assert re.search(r"\.styr-tal > li[^{]*\{[^}]*min-width:\s*0", CSS)
    assert re.search(r"\.styr-tal-text\s*\{[^}]*overflow-wrap:\s*break-word", CSS)
    assert "repeat(2, minmax(0, 1fr))" in CSS
    assert re.search(r"\.vantar-tjanst\s*\{[^}]*clear:\s*both", CSS)

