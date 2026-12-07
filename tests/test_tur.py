"""Rundturen (användaren 2026-10-23): en interaktiv introduktion för varje roll. Startar av sig själv första gången,
kan startas igen, och varje steg pekar på en del som finns på sidan för just den rollen."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401

ROLLER = ("ADMIN", "BESLUTSFATTARE", "REVISOR", "EHT", "SYSADMIN", "HUVUDMAN")


def test_startar_forsta_gangen_och_inte_sedan(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert s.body.get("data-tur-auto") == "1", "första gången startar rundturen av sig själv på startsidan"
    # P2-IMP-01: djuplänkar startar inte rundturen automatiskt.
    assert not BeautifulSoup(client.get("/sok").text, "html.parser").body.get("data-tur-auto")
    r = client.post("/api/tur/klar", headers=cid(client))
    assert r.status_code == 204
    # Buggfix (användaren 2026-12-07): att avsluta rundturen via bakgrunds-fetch får aldrig lämna kvar en
    # klart-kaka som poppar upp som en grön ruta först när användaren klickar vidare till nästa sida.
    assert "x-klart" not in {k.lower() for k in r.headers}
    assert "klart=" not in (r.headers.get("set-cookie") or "")
    assert "klart" not in client.cookies
    assert not BeautifulSoup(client.get("/").text, "html.parser").body.get("data-tur-auto")
    # Den går att starta igen från Mitt konto och Hjälp.
    k = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    assert k.select_one("#rundtur button[data-tur-start]") and "registrator" in k.select_one("#rundtur").get_text()
    assert BeautifulSoup(client.get("/hjalp").text, "html.parser").select_one("button[data-tur-start]")


def test_varje_roll_far_sina_steg_och_malen_finns(env):
    """Varje steg med ett mål pekar på en del som finns på stegets sida för den rollen (annars står rutan i mitten,
    och ingen del lyses upp: det vore ett tyst fel)."""
    client, db = env
    from diarium import tur
    for roll in ROLLER:
        logga_in(client, roll)
        r = client.get("/api/tur")
        assert r.status_code == 200, roll
        d = r.json()
        assert d["roll"] == roll and d["steg"][0]["rubrik"] == "Välkommen till Autodiarium"
        assert tur.ROLL_NAMN[roll] in d["steg"][0]["text"]
        sida_nu = {"EHT": "/eht", "HUVUDMAN": "/huvudman"}.get(roll, "/")
        sidor_cache = {}
        for st in d["steg"]:
            sida_nu = st["sida"] or sida_nu
            assert st["rubrik"] and st["text"] and len(st["text"]) < 420, (roll, st["rubrik"])
            if st["mal"]:
                s = sidor_cache.get(sida_nu)
                if s is None:
                    s = BeautifulSoup(client.get(sida_nu).text, "html.parser")
                    sidor_cache[sida_nu] = s
                assert s.select_one(st["mal"]), (roll, sida_nu, st["mal"])


def test_rollerna_ser_bara_sina_egna_delar(env):
    client, db = env
    logga_in(client, "EHT")
    texter = " ".join(s["rubrik"] + s["text"] for s in client.get("/api/tur").json()["steg"])
    # Statistik finns också för EHT sedan 2026-10-24 (/eht/statistik); diariets Skapa gör det inte.
    assert "Elevärenden" in texter and "Skapa" not in texter and "/statistik" not in texter
    sidor = {s["sida"] for s in client.get("/api/tur").json()["steg"]} - {None}
    # Ändrat medvetet (användaren 2026-11-03): Elever och personal blev Sök, /eht/sok (elevhälsans egen sökning).
    assert sidor <= {"/eht", "/eht/sok"}, "EHT ser aldrig diariet"
    logga_in(client, "REVISOR")
    sidor = {s["sida"] for s in client.get("/api/tur").json()["steg"]} - {None}
    assert "/skapa" not in sidor and "/installningar" not in sidor
    # Huvudmannen får sin egen rundtur, bara med sidor som rollen får öppna (2026-11-04; förut registratorns).
    logga_in(client, "HUVUDMAN")
    sidor = {s["sida"] for s in client.get("/api/tur").json()["steg"]} - {None}
    assert sidor == {"/huvudman", "/elevarenden"}
    for s_ in sidor:
        assert client.get(s_).status_code == 200, s_
    logga_in(client, "ADMIN")
    assert "/installningar" not in {s["sida"] for s in client.get("/api/tur").json()["steg"]}, "bara systemadmin"


def test_inte_inloggad_och_visa_som(env):
    client, db = env
    client.cookies.clear()
    assert client.get("/api/tur").status_code == 401
    assert client.post("/api/tur/klar", headers=cid(client)).status_code in (401, 403)
    logga_in(client, "SYSADMIN")
    client.post("/api/tur/klar", headers=cid(client))
    rita = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' AND namn LIKE 'Rita%'")
    assert client.post("/api/visa-som", data={"anvandare_id": str(rita)}, headers=cid(client)).status_code < 400
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert not s.body.get("data-tur-auto"), "rundturen startar inte när systemadministratören ser som någon annan"
    assert client.post("/api/tur/klar", headers=cid(client)).status_code == 403
    assert rader(db, f"SELECT tur_klar_at FROM anvandare WHERE id = {rita}") is None


def test_motorn_ar_tillganglig():
    src = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    i = src.find("// Rundturen")
    js = src[i:]
    for krav in ('role="dialog"', 'aria-modal="true"', "aria-labelledby", "Escape", "ArrowRight", "ArrowLeft",
                 "'Tab'", "inert", "Avsluta rundturen", "Steg ${i + 1} av ${steg.length}", "/api/tur/klar",
                 # 2026-10-24: menyvalet för sidan lyses upp, och det upplysta börjar under menyraden.
                 # Ändrat medvetet (genomgång 2026-12-05, rita-V1/G32): delen rullas alltid upp under menyraden, inte
                 # till mitten, så att rutan får plats under den i stället för ovanpå.
                 "Du är här", 'aria-current="page"', "toppKant()", "rulla(el, 'start')"):
        assert krav in js, krav
    css = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css"), encoding="utf-8").read()
    assert ".tur-ruta" in css and "prefers-reduced-motion" in css[css.find(".tur-ruta"):]


def test_eht_valkomsttext_grammatik(env):
    """Persona-QA 2026-12-06: EHT ska säga 'för dig i elevhälsoteamet', inte 'för dig som elevhälsoteamet'."""
    client, _ = env
    logga_in(client, "EHT")
    valkommen = client.get("/api/tur").json()["steg"][0]["text"]
    assert "för dig i elevhälsoteamet" in valkommen and "som elevhälsoteamet" not in valkommen
    konto = BeautifulSoup(client.get("/mitt-konto").text, "html.parser").select_one("#rundtur").get_text(" ", strip=True)
    assert "för dig i elevhälsoteamet" in konto and "som elevhälsoteamet" not in konto

