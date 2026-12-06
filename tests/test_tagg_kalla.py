"""Gate (senior): en tagg som AI-stödet föreslog för en handling sätts på den när registratorn godkänner taggen
(användaren 2026-10-22: "put it on the source document if it is approved")."""
from test_ai_forslag import _anteckning, _db, _h
from test_ui_flows import env, logga_in  # noqa: F401


def test_godkand_tagg_satts_pa_handlingarna_den_foreslogs_for(env):
    from diarium.service import tagg_foresla
    client, db = env
    logga_in(client, "ADMIN")
    hid, hid2 = _anteckning(client), _anteckning(client)
    c = _db(db)
    ny = tagg_foresla(c, "Pingisturnering", "amne", "Handlingen gäller skolskjuts.", aktor=("AI", "AI"), handling_id=hid)
    assert ny["status"] == "created"
    # Samma förslag för en annan handling: ingen ny tagg, men också den handlingen får taggen.
    igen = tagg_foresla(c, "pingisturnering", "amne", "Igen.", aktor=("AI", "AI"), handling_id=hid2)
    assert igen["status"] == "exists" and igen["godkand"] is False
    idag = client.get("/").text
    assert f'href="/handlingar/{hid}"' in idag and "Får taggen" in idag
    # Bara registratorn godkänner (negativ roll).
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/taggar/{ny['id']}/godkann", headers=_h(client)).status_code == 403
    assert c.execute("SELECT COUNT(*) FROM handling_tagg WHERE tagg_id = ?", (ny["id"],)).fetchone()[0] == 0
    logga_in(client, "ADMIN")
    r = client.post(f"/api/taggar/{ny['id']}/godkann", headers=_h(client))
    assert r.status_code == 200 and r.json()["handlingar"] == 2
    assert {x[0] for x in c.execute("SELECT handling_id FROM handling_tagg WHERE tagg_id = ?", (ny["id"],))} == {hid, hid2}
    assert c.execute("SELECT COUNT(*) FROM tagg_kalla WHERE tagg_id = ?", (ny["id"],)).fetchone()[0] == 0
    logg = c.execute("SELECT aktor_typ, orsak FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? "
                     "AND efter LIKE '%tagg_tillagd%'", (str(hid),)).fetchone()
    assert logg["aktor_typ"] == "ANVANDARE" and "AI-stödet föreslog" in logg["orsak"]
    # Taggen syns på handlingen.
    assert "Pingisturnering" in client.get(f"/handlingar/{hid}").text


def test_avslagen_tagg_satts_inte_pa_nagot(env):
    from diarium.service import tagg_foresla
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    c = _db(db)
    ny = tagg_foresla(c, "Pingisturnering", "amne", "Skolskjuts.", aktor=("AI", "AI"), handling_id=hid)
    assert client.post(f"/api/taggar/{ny['id']}/avsla", headers=_h(client)).status_code == 200
    # Ändrat medvetet (G35, docs/plan/2026-12-05_genomgang_fel.md): demon har nu taggförslag med handlingar, så
    # tagg_kalla är inte tom från början. Testet gäller den avslagna taggens rader.
    assert c.execute("SELECT COUNT(*) FROM tagg_kalla WHERE tagg_id = ?", (ny["id"],)).fetchone()[0] == 0
    assert not c.execute("SELECT 1 FROM handling_tagg ht JOIN tagg t ON t.id = ht.tagg_id WHERE t.namn = 'Pingisturnering'").fetchone()
