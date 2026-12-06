"""Gate (senior): automatiskt godkännande av AI-stödets förslag, och AI-stödets sekretessmarkering på egna handlingar
(beslut av användaren 2026-10-22).

- Inställningen auto_godkann är av som standard. Bara registratorn (ADMIN) kan slå på den.
- På: AI-stödets förslag godkänns direkt, och handlingen ligger inte under Att granska.
- En automatiskt godkänd handling syns inte i det öppna diariet förrän en människa har granskat den. Den människan
  godkänner den på handlingssidan som vanligt.
- AI-stödets sekretessmarkering på en egen (upprättad) eller automatiskt godkänd handling sparas direkt och prövas vid
  en begäran. En inkommen handling som en människa har godkänt får ett rättelseförslag som förut.
- Den som lade till en handling ser inte under Väntar på dig att den väntar på registratorn (ändrat 2026-10-25)."""
import json

from test_ai_forslag import _anteckning, _db, _h
from test_ui_flows import env, logga_in  # noqa: F401


def _sla_pa(client, varde="pa"):
    return client.post("/api/installningar/uppgifter", data={"auto_godkann": varde}, headers=_h(client))


def _ai_klassar(c, hid):
    from diarium.service import klassa
    klassa(c, hid, "inkommen_handling", "ALLMAN", "9.9", "UPPRATTAD", "2026-03-02", "", "", "Samtal om skolskjuts",
           aktor=("AI", "AI"))


def test_installningen_ar_av_och_bara_registratorn_kan_sla_pa_den(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = client.get("/installningar").text
    assert 'name="auto_godkann" value="av" checked' in s
    for roll in ("BESLUTSFATTARE", "REVISOR", "EHT"):
        logga_in(client, roll)
        assert _sla_pa(client).status_code == 403, roll
    logga_in(client, "ADMIN")
    assert _sla_pa(client, "kanske").status_code == 400
    assert _sla_pa(client).status_code == 200
    c = _db(db)
    assert c.execute("SELECT varde FROM installning WHERE nyckel = 'auto_godkann'").fetchone()[0] == "pa"
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'installning' AND rad_id = 'auto_godkann'").fetchone()[0] == 1


def test_av_betyder_att_en_manniska_godkanner(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    c = _db(db)
    _ai_klassar(c, hid)
    assert c.execute("SELECT granskad_av FROM handling WHERE id = ?", (hid,)).fetchone()[0] is None
    assert f'href="/handlingar/{hid}"' in client.get("/").text


def test_pa_godkanner_direkt_men_inte_for_oppna_diariet(env):
    client, db = env
    logga_in(client, "ADMIN")
    assert _sla_pa(client).status_code == 200
    hid = _anteckning(client)
    c = _db(db)
    _ai_klassar(c, hid)
    h = c.execute("SELECT granskad_av, auto_godkand_at FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["granskad_av"] == "AI-stödet (automatiskt)" and h["auto_godkand_at"]
    logg = c.execute("SELECT aktor_typ, orsak FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? "
                     "AND efter LIKE '%automatiskt%'", (str(hid),)).fetchone()
    assert logg["aktor_typ"] == "AI" and "Inställningar" in logg["orsak"]
    # Inte under Att granska. Idag säger att godkännandet är automatiskt och hur många ingen har granskat.
    idag = client.get("/").text
    assert f'<a href="/handlingar/{hid}">' not in idag
    assert 'id="auto-godkann-rad"' in idag and "/sok?granskning=auto" in idag
    assert f"/handlingar/{hid}" in client.get("/sok?granskning=auto").text
    # Det öppna diariet: en människa har inte granskat, så den syns inte, även när allt annat stämmer.
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
        c.execute("UPDATE handling SET allman_status = 'ALLMAN', sekretess_ai_at = '2026-10-22T10:00' WHERE id = ?", (hid,))
    assert client.get(f"/oppet/handlingar/{hid}").status_code == 404
    # Handlingssidan visar det, och registratorn godkänner som vanligt.
    sida = client.get(f"/handlingar/{hid}").text
    # Ändrat medvetet (G36, rita-U17): förut "Godkänd automatiskt av AI-stödet" bredvid "Ingen människa har granskat".
    assert "Sparad av AI-stödet" in sida and "väntar på granskning" in sida and "syns inte i det öppna diariet" in sida
    assert "Godkänd automatiskt" not in sida
    laddad = c.execute("SELECT strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '+1 minute')").fetchone()[0]
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data={"laddad": laddad}, headers=_h(client))
    assert r.status_code == 200, r.text
    h = c.execute("SELECT granskad_av, auto_godkand_at FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["granskad_av"] == "Rita Registrator" and h["auto_godkand_at"] is None
    with c:  # anteckningen är daterad före 2027 (FORE_2027): gör den allmän för att pröva portalen
        c.execute("UPDATE handling SET allman_status = 'ALLMAN' WHERE id = ?", (hid,))
    assert client.get(f"/oppet/handlingar/{hid}").status_code == 200


def test_sekretess_pa_egen_eller_automatiskt_godkand_handling_sparas_direkt(env):
    from diarium.service import sekretess_forslag_spara
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    c = _db(db)
    _ai_klassar(c, hid)
    with c:
        c.execute("UPDATE handling SET granskad_av = 'Rita Registrator' WHERE id = ?", (hid,))
    # Egen handling, godkänd av en människa som inte satte sekretessen: markeringen sparas direkt, ingen rättelse.
    assert sekretess_forslag_spara(c, hid, ["OSL 23:2 st.2"], [], "Uppgifter om en elev.", ("AI", "AI")) == "satt"
    assert json.loads(c.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (hid,)).fetchone()[0]) == ["OSL 23:2 st.2"]
    assert c.execute("SELECT COUNT(*) FROM rattelse WHERE handling_id = ?", (hid,)).fetchone()[0] == 0
    # Inkommen handling som en människa har godkänt: rättelseförslag som förut.
    with c:
        c.execute("UPDATE handling SET riktning = 'INKOMMEN', sekretess_lagrum = NULL WHERE id = ?", (hid,))
    assert sekretess_forslag_spara(c, hid, ["OSL 25:1"], [], "Hälsa.", ("AI", "AI")) == "rattelse"
    assert c.execute("SELECT sekretess_lagrum FROM handling WHERE id = ?", (hid,)).fetchone()[0] is None
    # Automatiskt godkänd inkommen handling: direkt igen.
    with c:
        c.execute("UPDATE handling SET auto_godkand_at = '2026-10-22T10:00' WHERE id = ?", (hid,))
    assert sekretess_forslag_spara(c, hid, ["OSL 25:1"], [], "Hälsa.", ("AI", "AI")) == "satt"
    # Har en människa själv satt sekretessen blir det en rättelse, också på en egen handling.
    with c:
        c.execute("UPDATE handling SET riktning = 'UPPRATTAD', auto_godkand_at = NULL WHERE id = ?", (hid,))
    from diarium.db import logg
    with c:
        logg(c, "ANVANDARE", "UPDATE", "handling", hid, efter=json.dumps({"sekretess_lagrum": ["OSL 25:1"]}), aktor_id="1")
    assert sekretess_forslag_spara(c, hid, ["OSL 21:1"], [], "Hälsa.", ("AI", "AI")) == "rattelse"


def test_vantar_pa_dig_visar_inte_det_som_registratorn_ska_gora(env):
    """Ändrat 2026-10-25. Förut stod det under Väntar på dig att handlingen väntar på registratorn. Användaren: "Ska de
    handlingarna ligga där om det ändå inte är något som rektorn kan göra åt dem?" Nu står det inte där; registratorn
    har den under Att granska."""
    from bs4 import BeautifulSoup
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    hid = _anteckning(client)
    att_gora = BeautifulSoup(client.get("/").text, "html.parser").select_one("#att-gora")
    assert "som du lade till" not in att_gora.get_text() and f"/handlingar/{hid}" not in str(att_gora)
    assert "inte godkänd än" in BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").get_text(), \
        "handlingssidan visar fortfarande att den väntar"
    logga_in(client, "ADMIN")
    assert f"/handlingar/{hid}" in str(BeautifulSoup(client.get("/").text, "html.parser").select_one("#att-granska"))
