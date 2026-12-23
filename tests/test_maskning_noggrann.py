"""Noggrann maskning, kontrollerad i varv (plan: docs/plan/2026-12-02_maskning_noggrann.md, MN1–MN7)."""
import asyncio
import base64
import json

import pymupdf

from diarium import agent, redact
from test_ui_flows import env, logga_in  # noqa: F401

TEXT = ["Rapport om Gustav Gran i 4B. Liv berättade om livet och Olivia.",
        "Hon tog telefonen till honom. Gustav sa nej. Pnr 070312-1234."]


def _pdf():
    d = pymupdf.open()
    p = d.new_page()
    for i, rad in enumerate(TEXT):
        p.insert_text((50, 72 + 20 * i), rad)
    return d.tobytes()


def _sida():
    return pymupdf.open(stream=_pdf())[0]


def test_hela_ord_som_standard():
    """MN1: "Liv" maskar inte "livet" eller "Olivia", "hon" inte "honom". Stor bokstav spelar ingen roll."""
    s = _sida()
    assert len(redact.hitta(s, "Liv")) == 1
    assert len(redact.hitta(s, "hon")) == 1
    assert len(redact.hitta(s, "gustav")) == 2
    assert len(redact.hitta(s, "Gustav  Gran")) == 1
    assert redact.hitta(s, "Gus") == []


def test_del_av_ord_ned_till_tecken():
    """MN2: hela_ord=False maskar en del av ett ord, till exempel de fyra sista siffrorna."""
    s = _sida()
    assert len(redact.hitta(s, "liv", hela_ord=False)) == 3
    (rutor, sammanhang), = redact.hitta(s, "1234", hela_ord=False)
    hela = redact.hitta(s, "070312-1234")[0][0][0]
    assert rutor[0].x0 > hela.x0 + 20 and abs(rutor[0].x1 - hela.x1) < 1
    assert "070312-1234" in sammanhang


def test_visa_sparar_inget_och_visar_resultatet():
    """MN4: numrerade träffar, texten som går att läsa efter maskningen och en bild med rutorna."""
    sv = redact.visa(_pdf(), [{"text": "Gustav Gran"}, {"text": "finns inte"}])
    assert [(t["nr"], t["text"]) for t in sv["traffar"]] == [(1, "Gustav Gran")]
    assert sv["saknas"] == ["finns inte"]
    assert "Gustav Gran" not in sv["kvar"] and "Gustav sa nej" in sv["kvar"]
    assert sv["bilder"][0]["sida"] == 0 and base64.b64decode(sv["bilder"][0]["png"])[:4] == b"\x89PNG"
    # En ruta med koordinater (från förra varvet) visas med sin text.
    t = sv["traffar"][0]
    sv2 = redact.visa(_pdf(), [{k: t[k] for k in ("sida", "x0", "y0", "x1", "y1")}])
    assert sv2["traffar"][0]["text"] == "Gustav Gran" and sv2["saknas"] == []


def _verktyg(sparade, markering=None):
    pdf = _pdf()

    async def call_tool(namn, args):
        if namn == "handling_hamta":
            return {"sekretess_lagrum": json.dumps(markering) if markering else None,
                    "filer": [{"id": 7, "roll": "PDF", "mime": "application/pdf", "extraherad_text": "\n".join(TEXT)}]}
        if namn == "maskning_visa":
            return json.loads(json.dumps(redact.visa(pdf, args["rutor"])))
        assert namn == "maskning_foresla"
        sparade.append(args)
        return {"ok": True}
    return call_tool


def _forslag(rutor):
    async def llm(prompt, system, schema):
        assert "rutor" in schema["properties"]
        return {"rutor": rutor, "skal": "Eleven pekas ut."}
    return llm


def test_kontrollen_rattar_tills_den_inte_hittar_fel():
    """MN3 och MN5: ett helt namn maskas också i delar. AI:n ser bilden och texten, tar bort en ruta som maskar för
    mycket, lägger till det som saknas, och tittar igen. Först när den inte hittar fel sparas rutorna."""
    sparade, fragor = [], []

    async def kontroll(prompt, system, schema, bilder=None):
        if "personal" in schema["properties"]:
            return {"personal": [], "skal": "Ingen personal."}
        fragor.append((prompt, bilder))
        if len(fragor) == 1:
            assert "Gustav sa nej" not in prompt.split("går att läsa")[1], "delen av namnet ska redan vara maskad"
            hon = next(int(r.split("]")[0][1:]) for r in prompt.splitlines() if r.startswith("[") and '"Hon"' in r)
            return {"ok": False, "ta_bort": [hon], "lagg_till": [{"text": "Olivia", "hela_ord": True},
                                                                  {"text": "1234", "hela_ord": False}], "skal": "x"}
        return {"ok": True, "ta_bort": [], "lagg_till": [], "skal": "Allt stämmer."}

    antal = asyncio.run(agent.foresla_maskning(_verktyg(sparade), _forslag([{"text": "Gustav Gran"}, {"text": "Hon"}]),
                                               "utredningen", 17, "OSL 23:2 st.2", kontroll_llm=kontroll))
    assert len(fragor) == 2 and fragor[0][1] and base64.b64decode(fragor[0][1][0])[:4] == b"\x89PNG"
    assert "Olivia" not in fragor[1][0].split("går att läsa")[1]
    (args,), = [sparade]
    rutor = args["rutor"]
    assert all(r["lagrum"] == "OSL 23:2 st.2" and {"sida", "x0", "y0", "x1", "y1"} <= set(r) for r in rutor)
    visat = redact.visa(_pdf(), rutor)
    assert sorted(t["text"] for t in visat["traffar"]) == ["1234", "Gran", "Gustav", "Gustav", "Gustav Gran", "Olivia"]
    assert "honom" in visat["kvar"] and "Hon tog" in visat["kvar"]
    assert antal == len(rutor)


def test_kontrollen_slutar_efter_hogst_mask_varv():
    """MN5: en kontroll som alltid vill ändra något stoppas efter MASK_VARV varv, och rutorna sparas ändå som förslag."""
    sparade, fragor = [], []

    async def kontroll(prompt, system, schema, bilder=None):
        if "personal" in schema["properties"]:
            return {"personal": [], "skal": ""}
        fragor.append(1)
        nytt = ["Liv", "Olivia", "Rapport", "telefonen", "Pnr"][len(fragor) - 1]
        return {"ok": False, "ta_bort": [], "lagg_till": [{"text": nytt, "hela_ord": True}], "skal": ""}

    asyncio.run(agent.foresla_maskning(_verktyg(sparade), _forslag([{"text": "Gustav"}]), "x", 17, "OSL 23:2 st.2",
                                       kontroll_llm=kontroll))
    assert len(fragor) == agent.MASK_VARV and len(sparade) == 1


def test_kontrollen_tanker_inte_och_skickar_bilderna(monkeypatch):
    """MN6: kontrollen går med ASK_LLM_UTAN_TANKE, och bilderna går med i frågan."""
    import httpx
    anrop = []

    class Svar:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {"choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}]}

    class Klient:
        def __init__(self, *a, **k):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            pass
        async def post(self, url, headers=None, json=None):
            anrop.append(json)
            return Svar()

    monkeypatch.setattr(httpx, "AsyncClient", Klient)
    asyncio.run(agent.ASK_LLM_UTAN_TANKE("titta", "system", {"type": "object"}, bilder=["QUJD"]))
    innehall = anrop[0]["messages"][-1]["content"]
    assert innehall[0] == {"type": "text", "text": "titta"}
    assert innehall[1]["image_url"]["url"] == "data:image/png;base64,QUJD"
    assert anrop[0]["chat_template_kwargs"] == {"enable_thinking": False}


def test_maska_mer_bara_hela_ord(env):  # noqa: F811
    """MN1 via sidan: Maska mer med en del av ett namn hittar inget; hela namnet går. Revisorn får inte maska."""
    from test_maskning_manuell import _post, _utredning
    client, db = env
    fil = _utredning(db)
    logga_in(client, "BESLUTSFATTARE")
    r = _post(client, "/api/maskning", {"fil_id": str(fil), "text": "Els", "lagrum": "OSL 23:2 st.2"})
    assert r.status_code == 400 and "hela ord" in r.json()["detail"]
    assert _post(client, "/api/maskning", {"fil_id": str(fil), "text": "elsa", "lagrum": "OSL 23:2 st.2"}).status_code == 200
    logga_in(client, "REVISOR")
    assert _post(client, "/api/maskning", {"fil_id": str(fil), "text": "Elsa", "lagrum": "OSL 23:2 st.2"}).status_code == 403


def test_initialer_blir_inga_egna_rutor():
    """Provet 2026-12-02 (handling 61): "V E" gav rutor för varje fristående "v" och "e" i texten."""
    from diarium.agent import _med_namndelar
    assert [r["text"] for r in _med_namndelar([{"text": "V E"}, {"text": "Wilma Wall"}])] == [
        "V E", "Wilma Wall", "Wilma", "Wall"]


def test_personalens_namn_maskas_inte():
    """Beslut av användaren 2026-12-02: personalens namn maskas inte. En egen fråga utan bilder avgör vem som är
    personal; ett citat som är en del av ett personalnamn tas också bort. Eleven maskas som förut."""
    sparade, fragor = [], []

    async def kontroll(prompt, system, schema, bilder=None):
        fragor.append(schema)
        if "personal" in schema["properties"]:
            assert bilder is None and schema["properties"]["personal"]["items"]["enum"] == ["Gustav Gran", "Gustav", "Liv"]
            return {"personal": ["Gustav Gran"], "skal": "Gustav Gran är läraren."}
        return {"ok": True, "ta_bort": [], "lagg_till": [], "skal": ""}

    asyncio.run(agent.foresla_maskning(_verktyg(sparade), _forslag(
        [{"text": "Gustav Gran"}, {"text": "Gustav"}, {"text": "Liv"}]), "x", 17, "OSL 23:2 st.2",
        kontroll_llm=kontroll))
    (args,), = [sparade]
    texter = sorted(t["text"] for t in redact.visa(_pdf(), args["rutor"])["traffar"])
    assert texter == ["Liv"]


def test_varje_ruta_far_lagrummet_som_skyddar_den():
    """Fel i demovideon 2026-12-07: handlingen var markerad med OSL 23:2 st.2 och OSL 23:2, men alla rutor fick
    prövningens enda lagrum. Beslutet sade då att ett lagrum saknade maskning. Nu väljer AI:n lagrum för varje ruta
    bland handlingens lagrum, och rutorna sparas med sitt lagrum, med och utan kontrollen."""
    markering = ["OSL 23:2 st.2", "OSL 23:2"]
    scheman = []

    async def llm(prompt, system, schema):
        scheman.append(schema)
        return {"rutor": [{"text": "Gustav Gran", "lagrum": "OSL 23:2 st.2"}, {"text": "Olivia", "lagrum": "OSL 23:2"},
                          {"text": "070312-1234", "lagrum": "OSL 99:9"}], "skal": "Eleven pekas ut."}

    async def kontroll(prompt, system, schema, bilder=None):
        if "personal" in schema["properties"]:
            return {"personal": [], "skal": "Ingen personal."}
        return {"ok": True, "ta_bort": [], "lagg_till": [], "skal": ""}

    for k in (None, kontroll):
        sparade = []
        asyncio.run(agent.foresla_maskning(_verktyg(sparade, markering), llm, "x", 17, "OSL 23:2", kontroll_llm=k))
        assert sorted(scheman[-1]["properties"]["rutor"]["items"]["properties"]["lagrum"]["enum"]) == sorted(markering)
        per_lagrum = {}
        for args in sparade:
            for r in redact.visa(_pdf(), args["rutor"])["traffar"]:
                per_lagrum.setdefault(r["text"], set()).update(x["lagrum"] for x in args["rutor"])
        assert per_lagrum["Gustav Gran"] == {"OSL 23:2 st.2"} and per_lagrum["Olivia"] == {"OSL 23:2"}, per_lagrum
        # Ett lagrum som handlingen inte har blir prövningens lagrum.
        assert per_lagrum["070312-1234"] == {"OSL 23:2"}, per_lagrum


def test_bara_exakta_citat_och_skalet_nar_inget_maskas():
    """Tidigare test_maskning_citat.py: bara exakta citat föreslås, och skälet returneras när inget maskas."""
    dok = "Hej! Jag begär utredningen om min dotter Elsa i 4B.\nVänliga hälsningar\nKarin Svensson"

    def kor(svar, sokande=""):
        foreslagna, skal, prompt = [], [], []

        async def call_tool(namn, args):
            if namn == "handling_hamta":
                return {"filer": [{"id": 31, "roll": "PDF", "mime": "application/pdf", "extraherad_text": dok}]}
            foreslagna.append(args["rutor"][0]["text"])
            return {"ok": True}

        async def llm(p, s, schema):
            prompt.append(p)
            assert "skal" in schema["required"]
            return svar
        antal = asyncio.run(agent.foresla_maskning(call_tool, llm, "elevärenden", 17, "OSL 23:2 st.2", sokande, skal))
        return antal, foreslagna, skal, prompt[0]

    antal, foreslagna, _, prompt = kor({"rutor": [{"text": "Elsa"}, {"text": "Karin  Svensson"}, {"text": "elsa"},
                                                  {"text": "Inga texter behöver maskeras eftersom ..."}], "skal": "x"})
    assert foreslagna == ["Elsa", "Karin  Svensson"] and antal == 2
    assert "okänd" in prompt and "INTE den som begär" in prompt

    antal2, foreslagna2, skal2, prompt2 = kor({"rutor": [], "skal": "Inga personuppgifter."}, sokande="Karin Svensson")
    assert antal2 == 0 and not foreslagna2 and skal2 == ["Inga personuppgifter."]
    assert "Den som begär handlingen nu: Karin Svensson" in prompt2


def test_maskning_tar_inte_med_raden_under():
    """Tidigare test_redact_grannrad.py (2026-10-10): en maskningsruta får inte radera text på raden under."""
    import pymupdf
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 60), "Från: Karin Svensson", fontsize=11)
    p.insert_text((50, 72), "Till: arkiv@skolan.example", fontsize=11)
    rc = p.search_for("Karin Svensson")[0]
    rad2 = pymupdf.Rect(40, 64, 300, 76)

    def morkt(pdf):
        pix = pymupdf.open(stream=pdf)[0].get_pixmap(dpi=100, clip=rad2, colorspace=pymupdf.csGRAY)
        return sum(1 for b in pix.samples if b < 128)
    fore = morkt(doc.tobytes())
    ut = redact.apply_redactions(doc.tobytes(), [{"sida": 0, "x0": rc.x0, "y0": rc.y0 - 1, "x1": rc.x1, "y1": rc.y1 + 1,
                                                  "lagrum": ""}])
    assert morkt(ut) >= fore * 0.9, "raden under ska stå kvar"


def test_allmanhetens_version_foreslas_nar_handlingen_klassas(monkeypatch):
    """ÖD3 (docs/plan/2026-12-23_oppet_diarium_maskning.md): hittar sekretessprövningen ett lagrum föreslås maskning för en
    okänd sökande, också med de andra lagrummen som prövningen hittade. Hittar den inget maskas inget."""
    funna, fragor, sparade = ["OSL 23:2 st.2", "OSL 21:3"], [], []
    verktyg = _verktyg(sparade)

    async def call_tool(namn, args):
        if namn == "sekretess_att_prova":
            return [17]
        if namn == "sekretess_forslag_spara":
            return {"ok": True}
        return await verktyg(namn, args)

    async def kanslighet(text, llm):
        return list(funna), "Eleven pekas ut."

    async def kontrollera(sekretess_text, text, lagrum, skal, llm=None):
        return lagrum, False, "Stämmer."

    async def llm(prompt, system, schema):
        fragor.append(prompt)
        return {"rutor": [{"text": "Gustav", "lagrum": "OSL 23:2 st.2"}, {"text": "Olivia", "lagrum": "OSL 21:3"}], "skal": ""}

    monkeypatch.setattr(agent, "granska_kanslighet", kanslighet)
    monkeypatch.setattr(agent, "kontrollera_lagrum", kontrollera)
    monkeypatch.setattr(agent, "_SEKR_MISSLYCKADE", {})
    asyncio.run(agent.sekretess_natt_once(call_tool, llm, "katalog"))
    assert "allmänheten: en okänd person" in fragor[-1]
    assert {(r["text"], r["lagrum"]) for a in sparade for r in a["rutor"]} >= {("Gustav", "OSL 23:2 st.2"), ("Olivia", "OSL 21:3")}
    assert all(a["publik"] is True for a in sparade)
    funna.clear(); sparade.clear()
    asyncio.run(agent.sekretess_natt_once(call_tool, llm, "katalog"))
    assert sparade == []
