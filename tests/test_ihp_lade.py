"""Tester för den omgjorda IHP-sidan (/installningar/ihp): sammanfattningstabell + utfällbar
redigeringspanel per process, hopfällda Rutiner, undangömda 2029-fält, synkade huvudmansuppgifter,
inline #nasta-bar och undangömd #ai-andra."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_ihp_har_oversiktstabell_utfällbar_redigering_och_hopfallda_rutiner(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")

    # Ingen 8-kolumns ihp-typer-tabell med hoptryckta fält.
    assert not s.select("table.ihp-typer")
    # Varje process har läsbar översiktstabell + hopfälld redigeringspanel med staplade kort.
    processer = s.select("details.ihp-process")
    assert len(processer) >= 5
    for p in processer:
        assert p.select_one("table.ihp-oversikt") is not None
        red = p.select_one("details.ihp-redigera-typer")
        assert red is not None and not red.has_attr("open")
        assert red.select("fieldset.ihp-typ-kort")
        assert red.select_one("details.ihp-2029") is not None

    # Rutiner är hopfällda som standard.
    rut = s.select_one("details#ihp-rutiner")
    assert rut is not None and not rut.has_attr("open")
    assert rut.select("textarea[name^='r_']")

    # Huvudmansuppgifterna är synkade från Inställningar.
    hm = s.select_one("#ihp-huvudman").get_text(" ", strip=True)
    assert "Exempelskolan AB" in hm and "556000-0000" in hm
    assert s.select_one("#ihp-kommun-2029") is not None
    assert not s.select_one("#ihp-kommun-2029").has_attr("open")

    # #ai-andra är borttagen ur huvudgränssnittet.
    assert s.select_one("#ai-andra") is None

    # #nasta-bar är inline (inte hidden).
    bar = s.select_one("#nasta-bar")
    assert bar is not None and not bar.has_attr("hidden")


def test_ihp_synkar_nya_huvudmansuppgifter_fran_installningar(env):
    client, _ = env
    logga_in(client, "ADMIN")
    r = client.post("/api/installningar/uppgifter",
                    data={"huvudman_enheter": "Solbackens förskola och F–9"}, headers=_h(client))
    assert r.status_code == 200
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    assert "Solbackens förskola och F–9" in s.select_one("#ihp-huvudman").get_text()
    assert "Solbackens förskola och F–9" in s.select_one("#u-skolenheter").get_text()
