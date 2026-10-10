"""Beslut, omgjord 2026-10-10 ("för mycket information, jag vet inte var jag ska titta"): kortet i kön visar vad som
begärs och AI-förslaget, stegen står överst, detaljer är hopfällda, och Senaste beslut tar ingen plats."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def test_beslutssidan_visar_det_viktiga_forst(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get("/beslut").text, "html.parser")
    b = s.select_one("details.begaran")
    assert b is not None
    summary = b.find("summary")
    assert summary.select_one(".begaran-vad").get_text(strip=True), "vad som begärs står i kortet"
    assert "Klart senast" in summary.get_text()
    assert [a.get_text(strip=True)[:5] for a in b.select(".beslut-nasta .stegrad a")] == ["Vad b", "Pröva", "Fatta"]
    form = b.select_one("form.beslut")
    assert form and b.select_one(".stegrad a[href='#" + form["id"] + "']")
    # Detaljerna finns kvar men är hopfällda.
    for sel in ("details.mer-om", "details.maska-mer", "details.maskningar-i-beslut"):
        for d in b.select(sel):
            assert not d.has_attr("open") or sel == "details.maska-mer", sel
    senaste = s.find(id="senaste")
    if senaste:
        assert senaste.name == "details" and not senaste.has_attr("open")
    # Överväganden före kontrollerna, inloggningskoden sist före knappen.
    html = str(form)
    assert html.index('name="motivering"') < html.index('name="resten_lamnas_ut"') < html.index('name="step_up"')
