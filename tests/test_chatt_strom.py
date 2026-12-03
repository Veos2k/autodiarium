"""Svaret i chatten strömmas, men aldrig modellens tankar (användaren 2026-11-14: "add streaming output to the Fraga
AI-chat, but not the thinking token, only stream the actual answer to the user"). Plan: docs/plan/2026-11-14_chatt_strom.md.
Modellservern spelas av en httpx.MockTransport som svarar som Strata (OpenAI-kompatibel ström med reasoning_content)."""
import json
import sqlite3

import httpx
import pytest

from test_ui_flows import env, logga_in  # noqa: F401
from diarium import chatt

HEMLIG = "HEMLIG_TANKE_SOM_INTE_FAR_SYNAS"


def _sse(*chunks):
    rader = [": keep-alive\n\n"]
    for c in chunks:
        rader.append("data: " + json.dumps(c) + "\n\n")
    rader.append("data: [DONE]\n\n")
    return "".join(rader).encode()


def _delta(**d):
    return {"choices": [{"index": 0, "delta": d}]}


class Server:
    """Svarar på varje anrop med nästa ström i listan, och sparar vad som skickades."""

    def __init__(self, *strommar):
        self.strommar, self.sett = list(strommar), []

    def __call__(self, request):
        body = json.loads(request.content)
        self.sett.append(body)
        if not body.get("stream"):
            return httpx.Response(500, json={"error": "ska strömmas"})
        data = self.strommar.pop(0)
        if isinstance(data, httpx.Response):
            return data
        return httpx.Response(200, content=data, headers={"content-type": "text/event-stream"})


@pytest.fixture
def server(monkeypatch):
    def satt(*strommar):
        s = Server(*strommar)
        monkeypatch.setattr(chatt, "LLM_TRANSPORT", httpx.MockTransport(s))
        return s
    return satt


def _handelser(text):
    ut = []
    for block in text.split("\n\n"):
        typ, data = None, None
        for rad in block.splitlines():
            if rad.startswith("event: "):
                typ = rad[7:]
            elif rad.startswith("data: "):
                data = json.loads(rad[6:])
        if typ:
            ut.append((typ, data))
    return ut


def _fraga(client, fraga="Hur registrerar jag ett mejl?", accept="text/event-stream", csrf=True):
    h = {"Accept": accept}
    if csrf:
        h["X-CSRF"] = client.cookies.get("csrf", "")
    return client.post("/api/chat", data={"fraga": fraga, "sida": "/"}, headers=h)


def _text(handelser):
    t = ""
    for typ, d in handelser:
        if typ == "nollstall":
            t = ""
        elif typ == "text":
            t += d
    return t


def test_tankefiltret_klarar_varje_delning():
    s = f"<think>{HEMLIG}</think>Svaret är **42**."
    for i in range(len(s) + 1):
        for j in range(i, len(s) + 1):
            f, ut = chatt.TankeFilter(), []
            for bit in (s[:i], s[i:j], s[j:]):
                ut += f.mata(bit)
            ut += f.slut()
            assert _text(ut) == "Svaret är **42**." and f.svar == "Svaret är **42**.", (i, j)
            assert all(HEMLIG not in b for _, b in ut)
    f = chatt.TankeFilter()
    ut = f.mata(f"{HEMLIG} slut</th") + f.mata("ink>Svar") + f.slut()
    assert _text(ut) == "Svar", "bara </think>: det före var en tanke"
    f = chatt.TankeFilter()
    assert _text(f.mata("a < b och <b>fet</b>") + f.slut()) == "a < b och <b>fet</b>", "andra tecken går igenom"


def test_svaret_stroms_utan_tankarna(env, server):
    client, db = env
    s = server(_sse(_delta(role="assistant", content=""), _delta(reasoning_content=HEMLIG),
                    _delta(reasoning_content=" mer tanke"), _delta(content="Klicka "), _delta(content="**Registrera**"),
                    _delta(content=" på [Idag](/)."), {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}))
    logga_in(client, "ADMIN")
    r = _fraga(client)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert r.headers.get("x-accel-buffering") == "no" and "no-store" in r.headers.get("cache-control", "")
    assert HEMLIG not in r.text and "mer tanke" not in r.text
    h = _handelser(r.text)
    typer = [t for t, _ in h]
    assert "text" in typer and typer[-1] == "klar", typer
    assert typer.index("text") < typer.index("klar"), "texten kommer före det färdiga svaret"
    assert _text(h) == "Klicka **Registrera** på [Idag](/)."
    klar = h[-1][1]["html"]
    assert "<strong>Registrera</strong>" in klar and "ai-markering" in klar, "servern gör det färdiga svaret säkert"
    assert s.sett[0]["stream"] is True
    c = sqlite3.connect(db)
    ut = c.execute("SELECT efter FROM audit_logg WHERE atgard = 'CHATT' ORDER BY id DESC").fetchone()[0]
    assert "Registrera" not in ut and "Hur registrerar" not in ut, "loggen har inte frågan eller svaret"
    c.close()


def test_tankar_i_texten_syns_aldrig(env, server):
    """En server som lägger tankarna i texten (<think> … </think>), också delad mitt i en tagg."""
    server(_sse(_delta(content="<thi"), _delta(content=f"nk>{HEMLIG}</thi"), _delta(content="nk>Svaret.")))
    logga_in(client := env[0], "ADMIN")
    r = _fraga(client)
    assert HEMLIG not in r.text and "think" not in r.text
    assert _text(_handelser(r.text)) == "Svaret."


def test_text_utan_tagg_och_utan_tanke_visas_inte_forran_det_ar_sakert(env, server):
    """Utan reasoning_content och utan tagg: texten kan vara en tanke (servern skiljer dem inte åt). Den kommer
    då först med svaret, aldrig som en bit."""
    server(_sse(_delta(content=f"{HEMLIG}</think>"), _delta(content="Svaret.")))
    logga_in(client := env[0], "ADMIN")
    r = _fraga(client)
    assert HEMLIG not in r.text
    assert _text(_handelser(r.text)) == "Svaret."


def test_verktyg_forst_sedan_svaret(env, server):
    """Modellen söker först (verktygsanrop i bitar), sedan kommer svaret. Steget visas, texten börjar om."""
    anrop = [_delta(reasoning_content="tänker"),
             _delta(tool_calls=[{"index": 0, "id": "c1", "type": "function", "function": {"name": "hjalp_sok", "arguments": ""}}]),
             _delta(tool_calls=[{"index": 0, "function": {"arguments": '{"fraga": "registrera'}}]),
             _delta(tool_calls=[{"index": 0, "function": {"arguments": ' mejl"}'}}]),
             {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}]
    s = server(_sse(*anrop), _sse(_delta(reasoning_content=HEMLIG), _delta(content="Så här gör du.")))
    logga_in(client := env[0], "ADMIN")
    r = _fraga(client)
    h = _handelser(r.text)
    assert any(t == "steg" for t, _ in h)
    assert _text(h) == "Så här gör du." and HEMLIG not in r.text
    tool_svar = [m for m in s.sett[1]["messages"] if m.get("role") == "tool"]
    assert tool_svar, "verktyget kördes med de ihopsatta argumenten"
    assistent = [m for m in s.sett[1]["messages"] if m.get("tool_calls")][0]
    assert json.loads(assistent["tool_calls"][0]["function"]["arguments"]) == {"fraga": "registrera mejl"}


def test_fel_fran_modellen_blir_ett_fel_i_strommen(env, server):
    server(httpx.Response(503, text="upptagen"))
    logga_in(client := env[0], "ADMIN")
    h = _handelser(_fraga(client).text)
    assert h[-1][0] == "fel" and h[-1][1]["status"] == 503 and "svarar inte" in h[-1][1]["detail"]
    server(_sse(_delta(content="Bör"), {"error": {"message": "motorn stannade"}}))
    h = _handelser(_fraga(client).text)
    assert h[-1][0] == "fel" and h[-1][1]["status"] == 503


def test_utan_strom_som_forut(env, server, monkeypatch):
    """Utan Accept: text/event-stream (och med DIARIUM_CHATT_STROM=0) är svaret HTML som förut."""
    monkeypatch.setattr(chatt, "LLM_TRANSPORT", httpx.MockTransport(
        lambda req: httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Hej."}}]})))
    logga_in(client := env[0], "ADMIN")
    r = _fraga(client, accept="text/html")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html") and "Hej." in r.text
    monkeypatch.setenv("DIARIUM_CHATT_STROM", "0")
    r = _fraga(client)
    assert r.headers["content-type"].startswith("text/html") and "Hej." in r.text


def test_ingen_strom_utan_ratt(env, server):
    s = server(_sse(_delta(content="Hemligt svar")))
    client, _db = env
    assert _fraga(client).status_code in (401, 403), "utloggad"
    logga_in(client, "HUVUDMAN")
    assert _fraga(client).status_code == 403, "huvudmannen har ingen chatt"
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert _fraga(client, csrf=False).status_code == 403, "utan CSRF"
    assert _fraga(client, fraga="").status_code == 400, "tom fråga"
    assert not s.sett, "modellen fick ingen fråga"


def test_stangd_anslutning_avbryter_modellen(env, monkeypatch):
    """C6 (docs/plan/2026-11-14_chatt_strom.md): när webbläsaren stänger anslutningen mitt i ett strömmande svar
    avbryts bakgrundsuppgiften och anropet till modellservern.
    (Uppdaterat 2026-12-03 efter beslut av användaren: rundor med verktyg skickar steget "Skriver svaret …" medan
    texten hålls kvar tills rundan avslutas utan tool_calls, så att mellansvar aldrig dyker upp och försvinner.)"""
    import asyncio
    from diarium import api

    avbruten = asyncio.Event()

    class LangsamStrom(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"choices":[{"index":0,"delta":{"reasoning_content":"t"}}]}\n\n'
            yield b'data: {"choices":[{"index":0,"delta":{"content":"Forsta biten"}}]}\n\n'
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                avbruten.set()
                raise

        async def aclose(self):
            avbruten.set()

    monkeypatch.setattr(chatt, "LLM_TRANSPORT", httpx.MockTransport(
        lambda req: httpx.Response(200, stream=LangsamStrom(), headers={"content-type": "text/event-stream"})))

    async def kor():
        svar = api._chatt_strom({"id": 1, "namn": "Rita", "roll": "ADMIN"}, "Hej", [], "/")
        gen = svar.body_iterator
        hittad = False
        for _ in range(5):
            bit = await asyncio.wait_for(gen.__anext__(), timeout=5)
            if "event: steg" in bit and "Skriver svaret" in bit:
                hittad = True
                break
        assert hittad, "förväntade steg-händelse 'Skriver svaret …' mitt i långsamt svar"
        await gen.aclose()
        await asyncio.wait_for(avbruten.wait(), timeout=2)

    asyncio.run(kor())
    assert avbruten.is_set()


def test_text_fore_verktygsanrop_flimrar_inte_i_strommen(env, server):
    """Beslut av användaren 2026-12-03: varken kort eller lång mellankommentar (>400 tecken) före ett
    verktygsanrop får dyka upp och sedan försvinna (nollstall) i chatten. Bara det bekräftade slutsvarat skickas."""
    lang_kommentar = "Jag tittar nu igenom dina inställningar i detalj och kontrollerar vilka teman och regler som gäller. " * 6
    runda1 = [
        _delta(reasoning_content="kollar inställningar"),
        _delta(content="\n\n"),
        _delta(content=lang_kommentar),
        _delta(tool_calls=[{"index": 0, "id": "c1", "type": "function",
                            "function": {"name": "las_installningar", "arguments": "{}"}}]),
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    ]
    runda2 = [
        _delta(reasoning_content="föreslår ändring"),
        _delta(content="Jag byter ditt tema till Jul nu."),
        _delta(tool_calls=[{"index": 0, "id": "c2", "type": "function",
                            "function": {"name": "andra_installning",
                                         "arguments": '{"nyckel": "konto_tema", "varde": "jul"}'}}]),
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    ]
    runda3 = [
        _delta(reasoning_content="skriver slutligt svar"),
        _delta(content="Klart! Klicka **Ja** nedan så byts temat till Jul."),
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
    ]
    server(_sse(*runda1), _sse(*runda2), _sse(*runda3))
    logga_in(client := env[0], "ADMIN")
    r = _fraga(client, "Byt till jultema")
    assert r.status_code == 200
    h = _handelser(r.text)
    typer = [t for t, _ in h]
    assert "nollstall" not in typer, f"Mellansvar före verktyg ska aldrig läcka och nollställas: {h}"
    text_bitar = "".join(d for t, d in h if t == "text")
    assert "Jag tittar nu igenom" not in text_bitar and "Jag byter ditt tema" not in text_bitar
    assert text_bitar == "Klart! Klicka **Ja** nedan så byts temat till Jul."
    assert any("läst dina inställningar" in d for t, d in h if t == "steg")
    assert any("förberett ändringen" in d for t, d in h if t == "steg")
    assert "<strong>Ja</strong>" in h[-1][1]["html"]
    assert 'action="/api/konto/tema"' in h[-1][1]["html"]


def test_langt_svar_stroms_fortfarande_live_fore_klar(env, server):
    """Ett riktigt svar som passerar hållgränsen strömmas live i flera text-händelser före klar."""
    bitar = [_delta(reasoning_content="tänker")]
    mening = "Det här är en längre förklaring om offentlighet och sekretess i skolan. "
    for _ in range(8):
        bitar.append(_delta(content=mening))
    bitar.append({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
    server(_sse(*bitar))
    logga_in(client := env[0], "ADMIN")
    r = _fraga(client, "Förklara sekretess")
    h = _handelser(r.text)
    text_ev = [d for t, d in h if t == "text"]
    assert len(text_ev) >= 2, f"Långt svar ska strömmas löpande: {len(text_ev)}"
    assert "".join(text_ev) == mening * 8
    assert h[-1][0] == "klar"


def test_app_js_renderar_markdown_live_och_undviker_flimmer(env):
    """app.js renderar strömmad markdown säkert som DOM-noder (utan innerHTML på rå strömtext),
    visar ai-markering redan under strömningen, tar bort tom bubbla vid nollstall och byter på plats vid klar."""
    client, _db = env
    logga_in(client, "ADMIN")
    js = client.get("/static/app.js").text
    assert "renderaChattMarkdown" in js
    assert "ai-markering" in js
    assert "requestAnimationFrame" in js
    assert "chatt-strom-text" in js
    assert "arTabellStart" in js


def test_markdown_tabell_direkt_efter_rubrikrad_renderas_som_tabell(env):
    """Beslut av användaren 2026-12-03: en markdown-tabell direkt efter en textrad utan tom rad emellan
    ska renderas som en riktig <table> i chatten, inte som rå '|---|'-text."""
    from diarium.ui import render_markdown

    md = (
        "Lugna och professionella:\n"
        "| # | Tema | Beskrivning |\n"
        "|---|------|-------------|\n"
        "| 1 | Fjällvidd | Svalt och luftigt |\n"
    )
    html = render_markdown(md, bara_interna_lankar=True)
    assert "<table>" in html and "<th>Tema</th>" in html and "<td>Fjällvidd</td>" in html
    assert "|---|" not in html

    # visa_sida godtar också sektionsankare så AI:n kan fälla ut en del på Inställningar/Mitt konto
    client, _db = env
    logga_in(client, "ADMIN")
    from diarium import chatt, db as dmod
    conn = dmod.connect(_db)
    try:
        res, lank = chatt.visa_sida("/installningar#utseende", conn, {"roll": "ADMIN"})
        assert "fel" not in res and lank == "/installningar#utseende"
    finally:
        conn.close()


