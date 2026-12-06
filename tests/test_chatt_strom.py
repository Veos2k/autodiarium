"""Svaret i chatten strömmas utan modellens tankar (docs/plan/2026-11-14_chatt_strom.md), plus live-markdown och avbrott."""
import asyncio
import json
import sqlite3

import httpx
import pytest

from diarium import chatt
from test_ui_flows import env, logga_in  # noqa: F401

HEMLIG = "HEMLIG_TANKE_SOM_INTE_FAR_SYNAS"


def _sse(*chunks):
    rader = [": keep-alive\n\n"] + ["data: " + json.dumps(c) + "\n\n" for c in chunks] + ["data: [DONE]\n\n"]
    return "".join(rader).encode()


def _delta(**d):
    return {"choices": [{"index": 0, "delta": d}]}


class Server:
    def __init__(self, *strommar):
        self.strommar, self.sett = list(strommar), []

    def __call__(self, request):
        body = json.loads(request.content)
        self.sett.append(body)
        if not body.get("stream"):
            return httpx.Response(500, json={"error": "ska strömmas"})
        data = self.strommar.pop(0)
        return data if isinstance(data, httpx.Response) else httpx.Response(200, content=data, headers={"content-type": "text/event-stream"})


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


def test_tankefiltret_och_markdown_tabell_direkt_efter_rubrik():
    """TankeFilter klarar varje delning; render_markdown renderar tabell direkt efter textrad utan tom rad emellan."""
    from diarium.ui import render_markdown
    s = f"<think>{HEMLIG}</think>Svaret är **42**."
    for i in range(len(s) + 1):
        for j in range(i, len(s) + 1):
            f, ut = chatt.TankeFilter(), []
            for bit in (s[:i], s[i:j], s[j:]):
                ut += f.mata(bit)
            ut += f.slut()
            assert _text(ut) == "Svaret är **42**." and f.svar == "Svaret är **42**." and all(HEMLIG not in b for _, b in ut)
    f = chatt.TankeFilter()
    assert _text(f.mata(f"{HEMLIG} slut</th") + f.mata("ink>Svar") + f.slut()) == "Svar"
    f = chatt.TankeFilter()
    assert _text(f.mata("a < b och <b>fet</b>") + f.slut()) == "a < b och <b>fet</b>"

    html = render_markdown("Lugna och professionella:\n| # | Tema | Beskrivning |\n|---|------|-------------|\n| 1 | Fjällvidd | Svalt och luftigt |\n",
                           bara_interna_lankar=True)
    assert "<table>" in html and "<th>Tema</th>" in html and "<td>Fjällvidd</td>" in html and "|---|" not in html


def test_strom_utan_tankar_taggar_langt_svar_och_behorighet(env, server, monkeypatch):
    """Strömmande svar (reasoning_content, <think>-delning, utan tagg, långt live-svar), fel (503), utan ström, behörighet (T3) och app.js."""
    from diarium import db as dmod
    client, db = env

    # 1. Utan rätt / HUVUDMAN / utan CSRF / tom fråga når aldrig modellen (T3).
    s0 = server(_sse(_delta(content="Hemligt svar")))
    assert _fraga(client).status_code in (401, 403)
    logga_in(client, "HUVUDMAN")
    assert _fraga(client).status_code == 403
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert _fraga(client, csrf=False).status_code == 403 and _fraga(client, fraga="").status_code == 400 and not s0.sett

    # 2. Reasoning_content strömmas aldrig; svaret strömmas före klar; inget i audit_logg.
    s = server(_sse(_delta(role="assistant", content=""), _delta(reasoning_content=HEMLIG), _delta(reasoning_content=" mer tanke"),
                    _delta(content="Klicka "), _delta(content="**Registrera**"), _delta(content=" på [Idag](/)."),
                    {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}))
    r = _fraga(client)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert r.headers.get("x-accel-buffering") == "no" and "no-store" in r.headers.get("cache-control", "")
    assert HEMLIG not in r.text and "mer tanke" not in r.text
    h = _handelser(r.text)
    typer = [t for t, _ in h]
    assert "text" in typer and typer[-1] == "klar" and typer.index("text") < typer.index("klar")
    assert _text(h) == "Klicka **Registrera** på [Idag](/)." and "<strong>Registrera</strong>" in h[-1][1]["html"] and "ai-markering" in h[-1][1]["html"]
    assert s.sett[0]["stream"] is True
    c = sqlite3.connect(db)
    ut = c.execute("SELECT efter FROM audit_logg WHERE atgard = 'CHATT' ORDER BY id DESC").fetchone()[0]
    c.close()
    assert "Registrera" not in ut and "Hur registrerar" not in ut

    # 3. <think> delad mitt i tagg, samt bara </think> utan starttagg.
    server(_sse(_delta(content="<thi"), _delta(content=f"nk>{HEMLIG}</thi"), _delta(content="nk>Svaret.")))
    r2 = _fraga(client)
    assert HEMLIG not in r2.text and "think" not in r2.text and _text(_handelser(r2.text)) == "Svaret."
    server(_sse(_delta(content=f"{HEMLIG}</think>"), _delta(content="Svaret.")))
    r3 = _fraga(client)
    assert HEMLIG not in r3.text and _text(_handelser(r3.text)) == "Svaret."

    # 4. Långt svar strömmas live i flera text-händelser före klar.
    mening = "Det här är en längre förklaring om offentlighet och sekretess i skolan. "
    server(_sse(_delta(reasoning_content="tänker"), *[_delta(content=mening) for _ in range(8)],
                {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}))
    h_l = _handelser(_fraga(client, "Förklara sekretess").text)
    text_ev = [d for t, d in h_l if t == "text"]
    assert len(text_ev) >= 2 and "".join(text_ev) == mening * 8 and h_l[-1][0] == "klar"

    # 5. Fel från modellen (HTTP 503 eller error-chunk) blir fel-händelse i strömmen.
    server(httpx.Response(503, text="upptagen"))
    h_f1 = _handelser(_fraga(client).text)
    assert h_f1[-1][0] == "fel" and h_f1[-1][1]["status"] == 503 and "svarar inte" in h_f1[-1][1]["detail"]
    server(_sse(_delta(content="Bör"), {"error": {"message": "motorn stannade"}}))
    h_f2 = _handelser(_fraga(client).text)
    assert h_f2[-1][0] == "fel" and h_f2[-1][1]["status"] == 503

    # 6. Utan Accept: text/event-stream eller med DIARIUM_CHATT_STROM=0 -> vanlig HTML; app.js & visa_sida ankare.
    monkeypatch.setattr(chatt, "LLM_TRANSPORT", httpx.MockTransport(
        lambda req: httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Hej."}}]})))
    r_h = _fraga(client, accept="text/html")
    assert r_h.status_code == 200 and r_h.headers["content-type"].startswith("text/html") and "Hej." in r_h.text
    monkeypatch.setenv("DIARIUM_CHATT_STROM", "0")
    assert _fraga(client).headers["content-type"].startswith("text/html")
    js = client.get("/static/app.js").text
    assert all(k in js for k in ("renderaChattMarkdown", "ai-markering", "requestAnimationFrame", "chatt-strom-text", "arTabellStart"))
    conn = dmod.connect(db)
    try:
        res, lank = chatt.visa_sida("/installningar#utseende", conn, {"roll": "ADMIN"})
        assert "fel" not in res and lank == "/installningar#utseende"
    finally:
        conn.close()


def test_verktyg_och_ingen_flimmer_fore_verktygsanrop(env, server):
    """Verktygsanrop i bitar körs och visar steg; lång mellankommentar före verktyg flimrar aldrig ut i strömmen."""
    logga_in(client := env[0], "ADMIN")

    # 1. Enkelt verktygsanrop i bitar.
    anrop = [_delta(reasoning_content="tänker"),
             _delta(tool_calls=[{"index": 0, "id": "c1", "type": "function", "function": {"name": "hjalp_sok", "arguments": ""}}]),
             _delta(tool_calls=[{"index": 0, "function": {"arguments": '{"fraga": "registrera'}}]),
             _delta(tool_calls=[{"index": 0, "function": {"arguments": ' mejl"}'}}]),
             {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}]
    s = server(_sse(*anrop), _sse(_delta(reasoning_content=HEMLIG), _delta(content="Så här gör du.")))
    r = _fraga(client)
    h = _handelser(r.text)
    assert any(t == "steg" for t, _ in h) and _text(h) == "Så här gör du." and HEMLIG not in r.text
    assert [m for m in s.sett[1]["messages"] if m.get("role") == "tool"]
    assistent = [m for m in s.sett[1]["messages"] if m.get("tool_calls")][0]
    assert json.loads(assistent["tool_calls"][0]["function"]["arguments"]) == {"fraga": "registrera mejl"}

    # 2. Lång mellankommentar (>400 tecken) före verktygsanrop läcker aldrig och ger inget nollstall.
    lang_kommentar = "Jag tittar nu igenom dina inställningar i detalj och kontrollerar vilka teman och regler som gäller. " * 6
    runda1 = [_delta(reasoning_content="kollar inställningar"), _delta(content="\n\n"), _delta(content=lang_kommentar),
              _delta(tool_calls=[{"index": 0, "id": "c1", "type": "function", "function": {"name": "las_installningar", "arguments": "{}"}}]),
              {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}]
    runda2 = [_delta(reasoning_content="föreslår ändring"), _delta(content="Jag byter ditt tema till Jul nu."),
              _delta(tool_calls=[{"index": 0, "id": "c2", "type": "function", "function": {"name": "andra_installning", "arguments": '{"nyckel": "konto_tema", "varde": "jul"}'}}]),
              {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}]
    runda3 = [_delta(reasoning_content="skriver slutligt svar"), _delta(content="Klart! Klicka **Ja** nedan så byts temat till Jul."),
              {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}]
    server(_sse(*runda1), _sse(*runda2), _sse(*runda3))
    r2 = _fraga(client, "Byt till jultema")
    h2 = _handelser(r2.text)
    assert r2.status_code == 200 and "nollstall" not in [t for t, _ in h2]
    text_bitar = "".join(d for t, d in h2 if t == "text")
    assert "Jag tittar nu igenom" not in text_bitar and "Jag byter ditt tema" not in text_bitar
    assert text_bitar == "Klart! Klicka **Ja** nedan så byts temat till Jul."
    assert any("läst dina inställningar" in d for t, d in h2 if t == "steg")
    assert any("förberett ändringen" in d for t, d in h2 if t == "steg")
    assert "<strong>Ja</strong>" in h2[-1][1]["html"] and 'action="/api/konto/tema"' in h2[-1][1]["html"]


def test_stangd_anslutning_avbryter_modellen(env, monkeypatch):
    """C6: när webbläsaren stänger anslutningen mitt i ett strömmande svar avbryts bakgrundsuppgiften."""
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
        gen = api._chatt_strom({"id": 1, "namn": "Rita", "roll": "ADMIN"}, "Hej", [], "/").body_iterator
        hittad = False
        for _ in range(5):
            bit = await asyncio.wait_for(gen.__anext__(), timeout=5)
            if "event: steg" in bit and "Skriver svaret" in bit:
                hittad = True
                break
        assert hittad
        await gen.aclose()
        await asyncio.wait_for(avbruten.wait(), timeout=2)

    asyncio.run(kor())
    assert avbruten.is_set()
