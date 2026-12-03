"""AI-stödet granskar handlingar som en person lägger till i en begäran (användaren 2026-10-09).

Användaren lade till en utredning om kränkande behandling i en begäran om Skolinspektionens inspektioner.
AI-stödet gjorde inget: ingen maskning föreslogs och ingen invändning kom, varken före intyget eller före beslutet.
Nu: AI-stödet säger om handlingen hör till begäran, föreslår maskning, och invändningen frågas innan man går vidare.
"""
import asyncio
import sqlite3

from bs4 import BeautifulSoup

from test_begaran_ai import call_tool, demo, _utredning  # noqa: F401
from test_ui_flows import env, logga_in  # noqa: F401


def _llm(logg):
    async def llm(prompt, system_prompt=None, schema=None):
        props = (schema or {}).get("properties", {})
        logg.append(prompt)
        if "passar" in props:
            return {"passar": "NEJ", "skal": "Utredningen gäller kränkande behandling, inte Skolinspektionen."}
        if "rutor" in props:
            return {"rutor": [{"text": "Elsa Svensson", "lagrum": props["rutor"]["items"]["properties"]["lagrum"]["enum"][0]}]}
        if "kategorier" in props:
            return {"kategorier": [], "skal": ""}
        raise AssertionError(f"oväntat schema {schema}")
    return llm


def test_ai_granskar_tillagd_handling(demo):
    from diarium import service as s
    from diarium.agent import begaran_granska_once
    c = demo
    uid, fid = _utredning(c)
    c.execute("DELETE FROM maskning WHERE fil_id = ?", (fid,))
    c.commit()
    bid, _ = s.begaran_skapa(c, text="Alla inspektioner av Skolinspektionen och resultaten.", kanal="TELEFON",
                             typ="TF", aktor=("ANVANDARE", "1"))
    s.begaran_lagg_till(c, bid, [uid], skal="Sökning: utredning", aktor=("ANVANDARE", "1"))
    lista = asyncio.run(call_tool("begaran_att_granska", {}))
    lista = [lista] if isinstance(lista, dict) else lista
    g = next(x for x in lista if x["begaran_id"] == bid)
    assert g["handling_id"] == uid and "Skolinspektionen" in g["text"] and not g["har_maskning"]
    logg = []
    asyncio.run(begaran_granska_once(call_tool, _llm(logg)))
    c.commit()
    rad = c.execute("SELECT ai_granskad_at, ai_passar, ai_kommentar FROM begaran_handling "
                    "WHERE begaran_id = ? AND handling_id = ?", (bid, uid)).fetchone()
    assert rad["ai_granskad_at"] and rad["ai_passar"] == "NEJ"
    assert "inte Skolinspektionen" in rad["ai_kommentar"] and "föreslår 1 ruta" in rad["ai_kommentar"]
    assert c.execute("SELECT COUNT(*) FROM maskning WHERE fil_id = ? AND status = 'FORSLAG'", (fid,)).fetchone()[0] >= 1
    # Granskad en gång: inte igen.
    lista = asyncio.run(call_tool("begaran_att_granska", {}))
    lista = [lista] if isinstance(lista, dict) else lista
    assert all(x["begaran_id"] != bid for x in lista)
    # Ny text i begäran: granskas igen mot den.
    s.begaran_andra_registrering(c, bid, text="Utredningen om kränkande behandling i 4B", kanal="TELEFON", typ="TF",
                                 mottagen_at=c.execute("SELECT mottagen_at FROM begaran WHERE id = ?", (bid,)).fetchone()[0],
                                 aktor=("ANVANDARE", "1"))
    lista = asyncio.run(call_tool("begaran_att_granska", {}))
    lista = [lista] if isinstance(lista, dict) else lista
    assert any(x["begaran_id"] == bid for x in lista)


def test_okand_handling_utan_markering_far_lagrum(demo):
    """En tillagd handling utan sekretessmarkering som AI:n inte har prövat: känslighetsgranskningen körs, och
    hittar den något blir bedömningen DELVIS med lagrummet."""
    from diarium import service as s
    from diarium.agent import begaran_granska_once
    c = demo
    uid, fid = _utredning(c)
    with c:
        c.execute("UPDATE handling SET sekretess_lagrum = '[]', sekretess_ai_at = NULL WHERE id = ?", (uid,))
        c.execute("DELETE FROM maskning WHERE fil_id = ?", (fid,))
    bid, _ = s.begaran_skapa(c, text="Utredningen om kränkande behandling", kanal="TELEFON", typ="TF",
                             aktor=("ANVANDARE", "1"))
    s.begaran_lagg_till(c, bid, [uid], aktor=("ANVANDARE", "1"))

    async def llm(prompt, system_prompt=None, schema=None):
        props = (schema or {}).get("properties", {})
        if "passar" in props:
            return {"passar": "JA", "skal": "Det är utredningen som begärs."}
        if "kategorier" in props:
            return {"kategorier": [props["kategorier"]["items"]["enum"][0]], "skal": "Elevens namn och vad som hänt."}
        if "rutor" in props:
            return {"rutor": []}
        raise AssertionError(schema)
    asyncio.run(begaran_granska_once(call_tool, llm))
    c.commit()
    rad = c.execute("SELECT status, lagrum, motivering, ai_passar FROM begaran_handling WHERE begaran_id = ?",
                    (bid,)).fetchone()
    assert rad["ai_passar"] == "JA" and rad["status"] == "DELVIS" and rad["lagrum"]
    assert "AI-granskningen" in rad["motivering"]


def _post(client, url, data):
    return client.post(url, data=data, headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"},
                       follow_redirects=False)


def test_invandningen_syns_och_fragas(env):
    client, db = env
    logga_in(client, "ADMIN")
    assert _post(client, "/api/begaran", {"text": "Skolinspektionens inspektioner", "kanal": "TELEFON",
                                          "typ": "TF"}).status_code == 200
    c = sqlite3.connect(db)
    bid = c.execute("SELECT MAX(id) FROM begaran").fetchone()[0]
    hid = c.execute("SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL").fetchone()[0]
    assert _post(client, f"/api/begaran/{bid}/lagg-till", {"handling_ids": hid, "skal": "Sökning"}).status_code == 200
    # Inte prövad ännu: sidan säger det, och frågar innan listan intygas.
    # Ändrat (2026-12-03, regel T2): terminologi uppdaterad efter användarens godkännande så att människor
    # granskar medan AI-stödet prövar/föreslår.
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert "inte prövat" in s.select_one("#valda").get_text()
    # Listan ska kontrolleras först: den står före Nästa steg (användaren 2026-10-09).
    ids = [x["id"] for x in s.select("section#valda, section#nu")]
    assert ids == ["valda", "nu"]
    assert "har inte prövat" in s.select_one("form#sok-intyg")["hx-confirm"]
    assert client.get(f"/begaran/{bid}/ai-lage?granskning=1").status_code == 204
    with c:
        c.execute("UPDATE begaran_handling SET ai_granskad_at = '2026-10-09T08:00:00+02:00', ai_passar = 'NEJ', "
                  "ai_kommentar = 'Den gäller något annat.' WHERE begaran_id = ?", (bid,))
    assert client.get(f"/begaran/{bid}/ai-lage?granskning=1").headers.get("HX-Refresh") == "true"
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert "Den gäller något annat." in s.select_one("#valda .ai-invandning").get_text()
    assert "tror inte att" in s.select_one("form#sok-intyg")["hx-confirm"]
    # Beslutet: invändningen står vid handlingen och frågas innan beslutet.
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/beslut/{bid}").text, "html.parser")
    form = s.select_one(f"form.beslut[hx-post='/api/begaran/{bid}/beslut']")
    assert form and "Besluta ändå?" in form["hx-confirm"] and form.select_one(".ai-invandning")
    assert "Den gäller något annat." in s.select_one(f"#h{bid}-{hid}").get_text()
    c.close()
