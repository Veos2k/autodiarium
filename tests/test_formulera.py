"""AI-stödet formulerar om text som en person har skrivit (användaren 2026-10-09). Förslaget läggs i fältet och
personen kan växla tillbaka till sin egen text. Inget sparas av anropet."""
import asyncio

from bs4 import BeautifulSoup

from diarium import formulera as fm
from test_ui_flows import env, logga_in, rader  # noqa: F401


def _svar(text):
    async def llm(prompt, system, schema):
        llm.prompt = prompt
        return {"text": text}
    return llm


def test_regler(monkeypatch):
    k = lambda falt, text, sam="": asyncio.run(fm.formulera(falt, text, sam))
    monkeypatch.setattr(fm, "_llm", _svar("Samtal med vårdnadshavare om skolskjuts."))
    assert k("anteckning_rubrik", "Pratade med Kalles mamma", "Kalle Svensson åk 4 skolskjuts") == \
        "Samtal med vårdnadshavare om skolskjuts"
    assert "Kalle Svensson åk 4 skolskjuts" in fm._llm.prompt
    # Samma text: inget förslag. För lång eller med personnummer: inget förslag.
    assert k("anteckning_rubrik", "samtal med vårdnadshavare om skolskjuts") is None
    monkeypatch.setattr(fm, "_llm", _svar("x" * 81))
    assert k("beskrivning", "Brev från Kalle") is None
    monkeypatch.setattr(fm, "_llm", _svar("Anmälan om elev 120101-1234"))
    assert k("beskrivning", "Anmälan om Kalle 120101-1234") is None
    # Anteckningens text får vara lång och behåller radbrytningar.
    monkeypatch.setattr(fm, "_llm", _svar("Rad ett.\nRad två."))
    assert k("anteckning", "rad ett typ rad två") == "Rad ett.\nRad två."
    # AI-stödet svarar inte: personens text gäller.
    async def fel(*a):
        raise OSError("ingen server")
    monkeypatch.setattr(fm, "_llm", fel)
    assert k("begaran", "alla protokoll") is None
    assert k("okant", "text") is None


def test_anropet_och_falten(env, monkeypatch):
    client, db = env
    monkeypatch.setattr(fm, "_llm", _svar("Kopior av styrelsens protokoll från januari 2027"))
    logga_in(client, "ADMIN")
    csrf = {"X-CSRF": client.cookies.get("csrf")}
    fore = rader(db, "SELECT COUNT(*) FROM audit_logg")
    r = client.post("/api/formulera", data={"falt": "begaran", "text": "protokollen i januari"}, headers=csrf)
    assert r.status_code == 200 and r.json() == {"text": "Kopior av styrelsens protokoll från januari 2027"}
    assert rader(db, "SELECT COUNT(*) FROM audit_logg") == fore, "inget sparas"
    assert client.post("/api/formulera", data={"falt": "x", "text": "abc"}, headers=csrf).status_code == 400
    # Fälten som formuleras om.
    s = BeautifulSoup(client.get("/skapa").text, "html.parser")
    assert s.select_one("#ant-rubrik")["data-formulera"] == "anteckning_rubrik"
    assert s.select_one("#ant-rubrik")["data-sammanhang"] == "#ant-text"
    assert s.select_one("#ant-text")["data-formulera"] == "anteckning"
    assert s.select_one("#nytt-arende-rubrik")["data-formulera"] == "arende_rubrik"
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL")
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    # Beskrivning: kort fält, inget formulera
    assert s.select_one("#f-beskrivning")["data-handling"] == str(hid)
    s = BeautifulSoup(client.get("/skapa").text, "html.parser")
    assert s.select_one("#ny-begaran-text")["data-formulera"] == "begaran"
    # Revisorn skriver inte i diariet.
    logga_in(client, "REVISOR")
    assert client.post("/api/formulera", data={"falt": "begaran", "text": "abc"},
                       headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 403


def test_formulera_ger_upp_nar_ai_stodet_drojer(monkeypatch):
    """Fältet och Spara är låsta medan AI-stödet skriver. Svarar det inte i tid står personens text kvar (2026-10-10)."""
    import asyncio
    from diarium import agent, formulera as fm
    async def seg(*a, **k):
        await asyncio.sleep(5)
        return {"text": "för sent"}
    monkeypatch.setattr(agent, "ask_llm", seg)
    monkeypatch.setattr(fm, "VANTA", 0.05)
    monkeypatch.setattr(fm._llm, "__defaults__", (0.05,))
    assert asyncio.run(fm.formulera("anteckning_rubrik", "Samtal med vårdnadshavare")) is None


def test_elevarendets_rubrik_renskrivs(env, monkeypatch):
    """Användaren 2026-10-24: "När någon från EHT skapar ett nytt elevärende så renskrivs inte rubriken av en AI, det
    borde den göras, så att registret blir snyggt och enhetligt men också läsbart ifall någon av personerna i EHT har
    svårt med det svenska språket." Pilen tillbaka till originalet är samma som i diariet (data-formulera)."""
    client, db = env
    monkeypatch.setattr(fm, "_llm", _svar("Kränkande behandling i omklädningsrummet – 7A"))
    logga_in(client, "EHT")
    csrf = {"X-CSRF": client.cookies.get("csrf")}
    s = BeautifulSoup(client.get("/eht").text, "html.parser")
    assert s.select_one("#ny-rubrik")["data-formulera"] == "elevarende_rubrik"
    r = client.post("/api/formulera", data={"falt": "elevarende_rubrik", "text": "kränkn omkl.rum Vera 7a"}, headers=csrf)
    assert r.status_code == 200 and r.json() == {"text": "Kränkande behandling i omklädningsrummet – 7A"}
    assert "enkla ord" in fm._llm.prompt and "Ta bort namn" in fm._llm.prompt
    # Negativ roll (AGENTS.md T3): revisorn skriver inte.
    logga_in(client, "REVISOR")
    assert client.post("/api/formulera", data={"falt": "elevarende_rubrik", "text": "abc def"},
                       headers={"X-CSRF": client.cookies.get("csrf")}).status_code == 403
