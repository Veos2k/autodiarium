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

import sys  # noqa: E402
import os  # noqa: E402
sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import porten  # noqa: E402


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
    # Listan ska kontrolleras först: den står före Nästa steg (användaren 2026-10-09; fällbart kort 2026-12-15).
    ids = [x["id"] for x in s.select("#valda, #nu")]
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


def test_begaran_samla_nivaer_ux_kollegans_meddelande_och_beslut_utan_handlingar(env):
    """N1–N6, U1–U6, L2/L4/L5/L7, K4/K6 på begäransidan + kollegans meddelande överst + beslut utan handlingar + T3 revisor."""
    import os, re
    client, db = env
    rot = os.path.join(os.path.dirname(__file__), "..")
    h = lambda: {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}
    sida = lambda bid_: BeautifulSoup(client.get(f"/begaran/{bid_}").text, "html.parser")
    ordning = lambda s, *ids: [[e.get("id") for e in s.select("[id]")].index(i) for i in ids]

    c = sqlite3.connect(db)
    nya = [r[0] for r in c.execute("SELECT id FROM begaran WHERE status = 'NY' ORDER BY id")]
    karin = c.execute("SELECT b.id FROM begaran b JOIN handling h ON h.id = b.kalla_handling_id WHERE h.avsandare LIKE '%karin.s@%' ORDER BY b.id LIMIT 1").fetchone()[0]
    gdpr = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' AND b.status = 'NY' ORDER BY b.id").fetchone()[0]
    tf_ai = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' AND b.status = 'NY' AND b.ai_forslag_at IS NOT NULL ORDER BY b.id").fetchone()[0]
    tf_valda = [r[0] for r in c.execute("SELECT handling_id FROM begaran_handling WHERE begaran_id = ?", (tf_ai,))]
    bo_id = c.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id").fetchone()[0]
    c.close()

    # 1. CSS/JS/mallkontrakt (K4, K6) + N1–N6, L2/L4/L5 + T3 revisor.
    m_css = re.search(r"details\.kort\.fallbar\.begaran-vad > summary::before\s*\{([^}]*)\}", client.get("/static/app.css").text)
    assert m_css and "margin-right" in m_css.group(1)
    js = open(os.path.join(rot, "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    mall = open(os.path.join(rot, "src", "diarium", "templates", "begaran.html"), encoding="utf-8").read()
    assert "k-tilldela" in mall and "data-tilldela-knapp" in mall and "ta hand om begäran" in js and "<script" not in mall

    logga_in(client, "ADMIN")
    s0 = sida(nya[0])
    assert s0.find(id="instruktion") is None and s0.select_one(".rubrik-med-hjalp details.hjalp a[href='/hjalp/dokument/rutin_begaran']")
    assert BeautifulSoup(client.get("/skapa").text, "html.parser").select_one("#sidans-hjalp")
    rutor = s0.select("dl#fakta > div.fakta-ruta")
    assert [r.select_one("dt").get_text(strip=True) for r in rutor] == ["Kom in", "Klart senast", "Ansvarig"]
    under = s0.select_one("p.under-rubrik#typ-rad")
    assert under and under.select_one("a[href^='/arenden/']") and any(w in under.get_text().lower() for w in ("allmän handling", "registerutdrag", "personuppgifter"))
    for id_, rub in (("registrering", "Ändra registreringen"), ("ingen-begaran", "Det här är ingen begäran"), ("sokande", "Uppgifter om den som begär")):
        d = s0.select_one(f"details#{id_}")
        assert d and {"kort", "fallbar"} <= set(d["class"]) and not d.has_attr("open") and d.select_one("summary h2").get_text(strip=True) == rub and d.select_one("summary .kort-om").get_text(strip=True)
    kform = s0.select_one("#kommentarer form")
    assert "kommentar" in kform.select_one("button[type=submit]").get_text(" ", strip=True).lower() and "flyttas" in kform.select_one(".hjalptext").get_text(" ", strip=True).lower()
    sg = sida(gdpr)
    assert sg.select_one("#gdpr-forlang") and not sg.select_one("dl#fakta #gdpr-forlang")

    sett, hittade_intyg, hittade_kontroll = set(), False, False
    for bid in nya:
        sb = s0 if bid == nya[0] else (sg if bid == gdpr else sida(bid))
        tab = sb.select_one("#valda table")
        if tab:
            rubriker = [th.get_text(strip=True) for th in tab.select("thead th")]
            sett.add("med" if "Ärende" in rubriker else "utan")
            if "Ärende" in rubriker:
                assert any(tr.select("td")[2].get_text(strip=True) not in ("", "–") for tr in tab.select("tbody tr"))
        if not hittade_intyg and sb.select_one("form#sok-intyg fieldset"):
            hittade_intyg = True
            nu = sb.select_one("section#nu")
            assert "fas-ram" in nu["class"] and len(nu.select("form#sok-intyg .kryss-rad input[type=checkbox][name=sokt_i]")) == 3
            assert nu.select_one("p.fortsatt-senare a[href='/']").get_text(strip=True) == "Fortsätt senare"
        k_el = sb.select_one("#kontroll")
        if k_el is not None:
            hittade_kontroll = True
            assert k_el.name == "details" and not k_el.has_attr("open") and str(len(k_el.select("tbody tr"))) in k_el.select_one("summary").get_text()
        if bid == karin:
            bak = sb.select_one("details#bakgrund")
            assert bak and not bak.has_attr("open") and str(len(bak.select("tbody tr"))) in bak.select_one("summary").get_text() and "kränkande behandling" in bak.get_text().lower()
    assert sett and hittade_intyg and hittade_kontroll

    assert client.post(f"/api/begaran/{nya[0]}/kommentar", data={"text": "Jag har letat i pärmen."}, headers=h()).status_code == 200
    sk = sida(nya[0]).select_one("#kommentarer")
    assert "Jag har letat i pärmen." in sk.select_one("article.kommentar").get_text()
    ny_k = sk.select_one("details#ny-kommentar")
    assert ny_k and not ny_k.has_attr("open") and ny_k.select_one("form textarea#k-text") and ny_k.select_one("button#k-spara")

    logga_in(client, "REVISOR")
    assert client.get(f"/begaran/{nya[0]}").status_code == 403

    # 2. Töm TF-begäran (L7), lämna kollegans kommentar + tilldela, granska U1–U6 som BESLUTSFATTARE och besluta utan handlingar.
    logga_in(client, "ADMIN")
    assert not sida(tf_ai).select_one("#inga-handlingar summary.huvudknapp")
    for hid in tf_valda:
        assert client.post(f"/api/begaran/{tf_ai}/ta-bort", data={"handling_id": str(hid)}, headers=h()).status_code == 200
    kn_l7 = sida(tf_ai).select_one("#inga-handlingar > summary")
    assert kn_l7 and "huvudknapp" in kn_l7["class"] and "sekundar" not in kn_l7["class"]
    assert client.post(f"/api/begaran/{tf_ai}/kommentar", data={"text": "Jag har letat i rektors e-post. Kan du pröva?", "tilldela": str(bo_id)}, headers=h()).status_code == 200
    assert not sida(tf_ai).select_one("#senaste-kommentar")

    # Registratorn (ADMIN) ser fortfarande .ai-ruta (U2) efter överlämning.
    ai_r_admin = sida(tf_ai).select(".ai-ruta")
    assert len(ai_r_admin) == 1 and ai_r_admin[0].find_parent(id="valda") and ai_r_admin[0].select_one(".ai-etikett").get_text(strip=True) == "AI-stödet"

    logga_in(client, "BESLUTSFATTARE")
    s_bo = sida(tf_ai)
    m_k = s_bo.select_one("#senaste-kommentar")
    assert m_k and "Jag har letat i rektors e-post. Kan du pröva?" in m_k.get_text() and "Rita Registrator" in m_k.get_text()
    assert ordning(s_bo, "senaste-kommentar", "valda") == sorted(ordning(s_bo, "senaste-kommentar", "valda"))
    assert ordning(s_bo, "fakta", "begaran-text", "valda", "nu") == sorted(ordning(s_bo, "fakta", "begaran-text", "valda", "nu"))
    assert ordning(s_bo, "nu", "registrering") == sorted(ordning(s_bo, "nu", "registrering"))
    assert "Tillbaka till Samla handlingar" not in s_bo.select_one("main").get_text()
    assert s_bo.select_one("#valda #sok input[name=q]") and not s_bo.select_one('#nu a[href="#sok"]')
    # Ändrat efter beslut av användaren 2026-12-15: när registratorn redan granskat och lämnat över begäran ser
    # beslutsfattaren inte .ai-ruta (AI-söknotisen), bara registratorn gör det.
    assert s_bo.select(".ai-ruta") == []
    rtxt = ai_r_admin[0].get_text(" ", strip=True)
    assert all(w in rtxt for w in ("Hittade inga handlingar.", "AI-stödet sökte på", "Sökorden står inte där")) and ai_r_admin[0].select("a[href*='?q=']")
    assert "AI-stödet har letat" not in s_bo.select_one("main").get_text(" ", strip=True) and "AI:ns sammanfattning" not in s_bo.select_one("#begaran-text").get_text()
    ruta = s_bo.select_one("#nu details#inga-handlingar")
    assert ruta and not ruta.has_attr("open") and "diariet" in ruta.select_one("textarea#inga-sokta").get_text() and len(s_bo.select("textarea[name=sokta]")) == 1
    assert s_bo.select_one('form[hx-post$="/inga-handlingar"] input[name=beslut]').find_parent("form").select_one("textarea#inga-sokta[name=sokta]") is s_bo.select_one("textarea[name=sokta]")
    assert client.post(f"/api/begaran/{tf_ai}/inga-handlingar", data={"beslut": "1", "sokta": "diariet och rektors e-post", "step_up": "beslutsfattare-token"}, headers=h()).status_code == 200
    assert "rektors e-post" in sida(tf_ai).select_one("main").get_text(" ", strip=True)


def test_svarsmall_sokt_och_dso(tmp_path, monkeypatch):
    """sokta_system_text + svarsmall (inga sökord till personen, DSO nytt & gammalt format)."""
    import json
    from diarium.db import connect, init_db
    from diarium.ui import sokta_system_text, svarsmall
    b = {"ai_sokord": json.dumps(["Mikael Andersson", "vikarie"]), "sokord": json.dumps(["Vikarie", "f-9"]),
         "sokning_platser": json.dumps(["E-post", "Papper", "Unikum", "Intygat vid beslutet"]), "kontroll_notering": "Frågade rektorn\n"}
    assert sokta_system_text(b, "Arkivskåpet") == ("diariet (uppgifterna om handlingarna och texten i dem, sökord: Mikael Andersson, vikarie, f-9), e-post, papper, "
                                                  "Unikum, Frågade rektorn och Arkivskåpet")
    assert sokta_system_text({}) == "diariet (uppgifterna om handlingarna och texten i dem)"
    assert sokta_system_text({"sokord": ["f-9"], "ai_sokord": ["Mikael Andersson"], "sokning_platser": ["Papper"]}) == \
        "diariet (uppgifterna om handlingarna och texten i dem, sökord: Mikael Andersson, f-9) och papper"
    assert sokta_system_text({"sokord": "inte json", "sokning_platser": None}) == "diariet (uppgifterna om handlingarna och texten i dem)"

    monkeypatch.setenv("DIARIUM_DB", str(tmp_path / "d.db"))
    c = connect(str(tmp_path / "d.db")); init_db(c); c.row_factory = sqlite3.Row
    b2 = {"sokande": "Anna", "ai_sokord": json.dumps(["Anna Lindström"]), "sokning_platser": json.dumps(["Lärplattform"])}
    t1 = svarsmall(c, "gdpr_inga_uppgifter", "2026-0009", b2)
    assert "diariet (uppgifterna om handlingarna och texten i dem) och lärplattform" in t1 and "[skriv var" not in t1
    assert "sökord" not in t1 and "Lindström" not in t1 and "[dataskyddsombud, namn och e-post]" in t1
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_dso', 'Dana Ombud')")
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_dso_epost', 'dso@skolan.example')")
    assert "Kontakta vårt dataskyddsombud: Dana Ombud, dso@skolan.example." in svarsmall(c, "gdpr_kvittens", "2026-0009", b2)
    with c:
        c.execute("UPDATE installning SET varde = 'Ombudet, gammal@skolan.example' WHERE nyckel = 'huvudman_dso'")
        c.execute("DELETE FROM installning WHERE nyckel = 'huvudman_dso_epost'")
    assert "dataskyddsombud: Ombudet, gammal@skolan.example." in svarsmall(c, "gdpr_kvittens", "2026-0009", b2)
    c.close()


def test_att_gora_skicka_och_oppet_begar_myndighet(env):
    """BK4 (4. Skicka på Idag efter beslut: registrator/tilldelad/ingar_av/liten skola) samt P1-EXT-07 (Myndighet på /oppet/begar)."""
    from fastapi.testclient import TestClient
    from diarium import ui, utlamning
    from diarium.guide import att_gora

    client, db = env
    # 1. P1-EXT-07: /oppet/begar (myndighet + validering + svarshuvud + vanlig anonym begäran).
    anonym = TestClient(client.app)
    # Ändrat medvetet (beslut av användaren 2026-12-10, I1/I3): myndigheten mejlar, och formuläret tar bara emot
    # inloggade och personal bakom porten. Här fyller personal bakom porten i det.
    assert 'href="/oppet/begar"' not in anonym.get("/hjalp/externa/myndigheter").text
    assert anonym.get("/oppet/begar").status_code == 403
    porten(anonym)
    det = BeautifulSoup(anonym.get("/oppet/begar").text, "html.parser").select_one("details#begar-myndighet")
    assert det and det.select_one('input[type="checkbox"][name="myndighet"][value="1"]') and det.select_one('input[name="extern_ref"]') and det.select_one('input[name="lagstod"]')
    r_f1 = anonym.post("/oppet/begar", data={"text": "Vi begär ut utredning och närvarouppgifter för tillsynsärende.", "onskad_form": "PA_STALLET", "myndighet": "1", "extern_ref": "SOC 2027/42"})
    assert r_f1.status_code == 400 and r_f1.headers.get("X-Fel-Falt") == "namn" and "myndighet" in r_f1.text.lower()
    r_f2 = anonym.post("/oppet/begar", data={"text": "Vi begär ut utredning och närvarouppgifter för tillsynsärende.", "onskad_form": "EPOST", "namn": "Socialnämnden", "kontakt": "soc@kommun.example", "myndighet": "1", "extern_ref": "X" * 101})
    assert r_f2.status_code == 400 and r_f2.headers.get("X-Fel-Falt") == "extern_ref"
    r_ok = anonym.post("/oppet/begar", data={"text": "Socialnämnden begär handlingar i ärende om stödinsatser för barn.", "onskad_form": "EPOST",
                                             "namn": "Socialnämnden i Exempelkommun", "kontakt": "soc@exempelkommun.se", "myndighet": "1",
                                             "extern_ref": "SOC 2027/889", "lagstod": "14 kap. 1 § SoL"})
    assert r_ok.status_code == 200 and "SOC 2027/889" in r_ok.text
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    b_m = dict(c.execute("SELECT b.*, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id ORDER BY b.id DESC LIMIT 1").fetchone())
    assert (b_m["myndighet"], b_m["extern_ref"], b_m["lagstod"]) == (1, "SOC 2027/889", "14 kap. 1 § SoL")
    logga_in(client, "ADMIN")
    s_reg = BeautifulSoup(client.get(f"/begaran/{b_m['id']}").text, "html.parser")
    assert "Myndighetsbegäran" in s_reg.select_one("#myndighet-badge").get_text()
    assert "SOC 2027/889" in s_reg.select_one("#begaran-myndighet-info").get_text() and "14 kap. 1 § SoL" in s_reg.select_one("#begaran-myndighet-info").get_text()
    assert "Er referens: SOC 2027/889" in ui.svarsmall(c, "svar_handling_finns_ej", b_m["arende_nr"], b_m)
    utk = utlamning.svar_utkast(c, b_m, None, [])
    assert "Er referens: SOC 2027/889" in utk["text"] and "er ref SOC 2027/889" in utk["amne"]
    assert anonym.post("/oppet/begar", data={"text": "Jag vill läsa styrelseprotokollet från i höstas på plats.", "onskad_form": "PA_STALLET"}).status_code == 200
    b_an = c.execute("SELECT myndighet, extern_ref, lagstod FROM begaran ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(b_an) == (0, None, None)

    # 2. BK4: 4. Skicka på Idag efter beslut (aktiv registrator / tilldelad / annan beslutsfattare / ingar_av / ingen aktiv ADMIN).
    bo = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'BESLUTSFATTARE'").fetchone())
    admin = dict(c.execute("SELECT id, roll FROM anvandare WHERE roll = 'ADMIN'").fetchone())
    bids = [r[0] for r in c.execute("SELECT id FROM begaran WHERE status = 'NY' ORDER BY id LIMIT 2")]
    bid1, bid2 = bids[0], bids[1]
    a1, a2 = [c.execute("SELECT arende_id FROM begaran WHERE id = ?", (x,)).fetchone()[0] for x in (bid1, bid2)]
    c.execute("UPDATE begaran SET status = 'BESLUTAD', svar_utkast = 'Svaret', ingar_av = ? WHERE id = ?", (admin["id"], bid1))
    c.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) VALUES (?, 'UTLAMNANDE', ?, '2026-10-19T10:00:00')", (a1, str(bo["id"])))
    c.execute("UPDATE begaran SET status = 'BESLUTAD' WHERE id = ?", (bid2,))
    c.execute("INSERT INTO beslut (arende_id, typ, beslutsfattare, beslutat_at) VALUES (?, 'UTLAMNANDE', '1', '2026-10-19T10:00:00')", (a2,))
    c.commit()
    assert f"/begaran/{bid1}" in [p["url"] for p in att_gora(c, admin) if p["fas"] == "skicka"]
    assert f"/begaran/{bid1}" not in [p["url"] for p in att_gora(c, bo) if p["fas"] == "skicka"]
    assert f"/begaran/{bid2}" not in [p["url"] for p in att_gora(c, bo) if p["fas"] == "skicka"]
    c.execute("UPDATE begaran SET ingar_av = ? WHERE id = ?", (bo["id"], bid1)); c.commit()
    assert f"/begaran/{bid1}" in [p["url"] for p in att_gora(c, bo) if p["fas"] == "skicka"]
    c.execute("UPDATE begaran SET ingar_av = NULL, tilldelad_id = ? WHERE id = ?", (bo["id"], bid1)); c.commit()
    assert [p["url"] for p in att_gora(c, bo) if p["fas"] == "skicka"] == [f"/begaran/{bid1}"]
    logga_in(client, "BESLUTSFATTARE")
    assert f"/begaran/{bid1}" in [a["href"] for a in BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser").select("#fas-skicka a")]
    c.execute("UPDATE begaran SET tilldelad_id = NULL WHERE id = ?", (bid1,))
    c.execute("UPDATE anvandare SET aktiv = 0 WHERE roll = 'ADMIN'"); c.commit()
    assert f"/begaran/{bid1}" in [p["url"] for p in att_gora(c, bo) if p["fas"] == "skicka"]
    c.close()
