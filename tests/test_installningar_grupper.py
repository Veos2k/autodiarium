"""Tester för Inställningar i 5 grupper + Avancerat, eht_anmal_doman vid Personalingång,
läsbar Inlämningsmappar-status för ADMIN, 16 utvalda teman + Fler teman, 2029/Export på Säkerhetskopia,
statistikknappar och dubbelroll SYSADMIN på Idag."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_installningar_fem_grupper_och_hopfalld_avancerat(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    grupper = [g.get("aria-labelledby") for g in s.select("section.installning-grupp")]
    assert grupper == ["grupp-skolan", "grupp-anvandare", "grupp-vagar-in", "grupp-begaran", "grupp-system"]
    av = s.select_one("details#grupp-avancerat")
    assert av is not None and not av.has_attr("open")
    assert av.select_one("#utseende") is not None
    assert av.select_one("#grupp-ai") is not None
    assert av.select_one("#lagwiki") is not None
    # Skolregister kvar som helhet och mappväljaren utanför details.
    assert s.select_one("#skolregister form[hx-post='/api/installningar/skolregister']") is not None
    assert len(s.select("dialog#mappvaljare")) == 1
    assert s.select_one("details dialog#mappvaljare") is None


def test_eht_anmal_doman_bredvid_personalingang(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    kallor = s.select_one("#kallor")
    assert kallor is not None
    assert kallor.select_one("#lamna_in") is not None
    assert kallor.select_one("#eht_anmal_doman") is not None
    assert s.select_one("#huvudman-anmalan #eht_anmal_doman") is None
    r = client.post("/api/installningar/skolregister", data={"eht_anmal_doman": "exempelskolan.se"}, headers=_h(client))
    assert r.status_code == 200


def test_admin_ser_lasbar_status_for_inlamningsmappar(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    status = s.select_one("#inlamningsmappar-status")
    assert status is not None
    assert "Inlämningsmappar" in status.get_text()
    # Ren ADMIN kan inte redigera eller öppna mappväljaren.
    assert status.select_one("form") is None
    assert s.select_one("#inlamningsmappar") is None
    assert s.select_one("dialog#mappvaljare") is None


def test_dubbelroll_sysadmin_ser_systemet_och_fyra_steg_pa_idag(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    ag = s.select_one("#att-gora")
    assert ag.select_one("#fas-system") is not None
    assert len(ag.select(".fasflode li")) == 4
    # Ändrat medvetet (genomgång 2026-12-05, bo-V1/G32): tomma steg står bara i överblicken, inte som en egen lista
    # till. Varje steg i överblicken som har något att göra leder till sin lista.
    for li in ag.select(".fasflode li.har"):
        assert ag.select_one(li.a["href"]) is not None


def test_sexton_utvalda_teman_med_fler_teman_och_ingen_rorelse_i_ui(env):
    # Ändrat medvetet (beslut av användaren 2026-12-03): 16 utvalda teman direkt i väljaren
    # + utfällbar "Fler teman" för resten av temana i teman.json.
    from diarium.chatt_installningar import VALDA_TEMAN

    client, _ = env
    logga_in(client, "SYSADMIN")
    for url in ("/installningar", "/mitt-konto"):
        s = BeautifulSoup(client.get(url).text, "html.parser")
        form = s.select_one("form[hx-post='/api/installningar/tema'], form[hx-post='/api/konto/tema']")
        assert form is not None, url
        direkt = [i["value"] for i in form.select(":scope > .temagrid input[type=radio][name=tema]") if i["value"]]
        assert len(direkt) == 16, (url, direkt)
        assert direkt == list(VALDA_TEMAN), (url, direkt)
        fler = form.select_one("details.fler-teman")
        assert fler is not None and not fler.has_attr("open"), url
        ovriga = [i["value"] for i in fler.select("input[type=radio][name=tema]") if i["value"]]
        assert len(ovriga) == 30, (url, len(ovriga))
        assert set(direkt).isdisjoint(ovriga), url
    mk = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    assert mk.select_one("#rorelse") is None
    # Tema från Fler teman fungerar i HTTP-flödet och öppnar Fler teman automatiskt när det är valt.
    assert client.post("/api/konto/tema", data={"tema": "pask"}, headers=_h(client)).status_code == 200
    assert client.get("/tema.css").status_code == 200
    mk2 = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    assert mk2.select_one("input[name=tema][value=pask][checked]") is not None
    assert mk2.select_one("details.fler-teman").has_attr("open")


def test_sakerhetskopia_har_hopfalld_2029_export(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    exp = s.select_one("details#del-export-2029")
    assert exp is not None and not exp.has_attr("open")
    assert "2029 / Export" in exp.select_one("summary").get_text()
    typer = {i["value"] for i in exp.select("input[name=typ]")}
    assert {"EXPORT", "UTDRAG", "EARKIV"} <= typer
    # Daglig kopia ligger direkt synlig utanför 2029-sektionen.
    gor = s.select_one("#gor-nu")
    assert gor.select_one(":scope > form input[name=typ][value=KOPIA]") is not None


def test_statistik_visar_fyra_format_och_doljer_json_svg_png_knappar(env):
    client, _ = env
    for roll, url, exp_url in (
        ("ADMIN", "/statistik", "/statistik/export"),
        ("EHT", "/eht/statistik", "/eht/statistik/export"),
        ("HUVUDMAN", "/huvudman/statistik", "/huvudman/statistik/export"),
    ):
        client.cookies.clear()
        logga_in(client, roll)
        s = BeautifulSoup(client.get(url).text, "html.parser")
        hrefs = [a["href"] for a in s.select(".stat-ladda a")]
        assert len(hrefs) == 4, (url, hrefs)
        for bra in ("format=xlsx", "format=csv", "format=pdf", "format=pptx"):
            assert any(bra in h for h in hrefs), (url, bra, hrefs)
        for dold in ("format=json", "format=svg", "format=png"):
            assert not any(dold in h for h in hrefs), (url, dold, hrefs)
        # Backend-ändpunkterna fungerar fortsatt.
        for f in ("json", "svg", "png"):
            assert client.get(f"{exp_url}?format={f}").status_code == 200
