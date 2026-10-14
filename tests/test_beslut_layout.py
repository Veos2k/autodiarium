"""Beslut, omgjord 2026-10-10 ("för mycket information, jag vet inte var jag ska titta") och 2026-10-11: sidan visar
en begäran i taget, med Till Idag överst, stegen, hopfällda detaljer och inget Senaste beslut."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, beslut_url, rader  # noqa: F401


def test_beslutssidan_visar_det_viktiga_forst(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    url = beslut_url(db)
    s = BeautifulSoup(client.get(url).text, "html.parser")
    kort = s.select(".begaran")
    assert len(kort) == 1, "en begäran per sida"
    b = kort[0]
    assert s.select_one("main .tillbaka-lank[href='/']"), "tillbaka till Idag"
    assert "Beslut i ärende" in s.select_one("h1").get_text()
    assert "Klart senast" in b.select_one(".beslut-huvud").get_text()
    assert [a.get_text(strip=True)[:5] for a in b.select(".beslut-nasta .stegrad a")] == ["Vad b", "Pröva", "Fatta"]
    form = b.select_one("form.beslut")
    assert form and b.select_one(".stegrad a[href='#" + form["id"] + "']")
    # Detaljerna finns kvar men är hopfällda.
    for sel in ("details.mer-om", "details.maska-mer", "details.maskningar-i-beslut"):
        for d in b.select(sel):
            assert not d.has_attr("open") or sel == "details.maska-mer", sel
    assert not s.find(id="senaste"), "Senaste beslut finns i Sök (filtret Beslut), inte här"
    # Överväganden före kontrollerna, och formuläret frågar innan det sparar (användaren 2026-10-12).
    html = str(form)
    assert html.index('name="motivering"') < html.index('name="resten_lamnas_ut"')
    assert str(form).split(">")[0].count("hx-confirm") == 1


def test_beslut_utan_id_gar_till_idag_och_klar_begaran_till_sin_sida(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/beslut", follow_redirects=False).headers["location"] == "/"
    import sqlite3
    klar = sqlite3.connect(db).execute("SELECT id FROM begaran WHERE status != 'NY' OR NOT EXISTS (SELECT 1 FROM "
                                       "begaran_handling bh WHERE bh.begaran_id = begaran.id) LIMIT 1").fetchone()[0]
    assert client.get(f"/beslut/{klar}", follow_redirects=False).headers["location"] == f"/begaran/{klar}"


def test_sok_filtrerar_arenden_pa_beslut(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/sok?visa=arenden&typ=begaran").text, "html.parser")
    assert s.select_one("select#a-beslut") and "Beslut" in [th.get_text(strip=True) for th in s.select("table.arenden th")]
    s = BeautifulSoup(client.get("/sok?visa=arenden&beslut=INGET").text, "html.parser")
    assert all(td.get_text(strip=True) == "–" for td in s.select("td.beslutcell"))
