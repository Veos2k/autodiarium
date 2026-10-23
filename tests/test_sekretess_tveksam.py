"""Gate (senior): ett tillbud utan någon person att knyta till händelsen hade kvar en sekretessmarkering från
klassningen, fast sekretessprövningen inte hittade något (fel hittat av användaren 2026-10-22, handling 2026-00011).

- AI-stödet tar inte bort en markering (en markering för lite kan röja en uppgift), men en ogranskad markering som ingen
  människa har satt flaggas: handlingssidan säger att prövningen inte hittade något och att markeringen bör kontrolleras.
- En markering som en människa har satt eller godkänt flaggas inte."""
import json

from test_ai_forslag import _anteckning, _db
from test_ui_flows import env, logga_in  # noqa: F401

from diarium.service import TVEKSAM_MARKERING, klassa, sekretess_forslag_spara


def _ai_markerar(c, hid):
    klassa(c, hid, "inkommen_handling", "ALLMAN", "3.2", "INKOMMEN", "2027-02-11", "", "", "Tillbudsrapport – förskolegård",
           sekretess_lagrum=["OSL 23:1"], aktor=("AI", "AI"))


def test_ogranskad_ai_markering_flaggas_nar_provningen_inte_hittar_nagot(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    c = _db(db)
    _ai_markerar(c, hid)
    assert sekretess_forslag_spara(c, hid, [], [], "Ingen känslig uppgift hittad.", ("AI", None)) == "tveksam"
    rad = c.execute("SELECT sekretess_lagrum, ai_sakerhet, ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()
    assert json.loads(rad["sekretess_lagrum"]) == ["OSL 23:1"], "AI-stödet tar inte bort markeringen"
    assert rad["ai_sakerhet"] in ("GUL", "ROD")
    assert json.loads(rad["ai_sakerhet_skal"]).count(TVEKSAM_MARKERING) == 1
    # en ny prövning med samma svar lägger inte till skälet en gång till
    sekretess_forslag_spara(c, hid, [], [], "Ingen känslig uppgift hittad.", ("AI", None))
    assert json.loads(c.execute("SELECT ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()[0]).count(
        TVEKSAM_MARKERING) == 1
    sida = client.get(f"/handlingar/{hid}").text
    assert "Sekretessprövningen hittade ingen känslig uppgift" in sida


def test_markering_som_en_manniska_godkant_flaggas_inte(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    c = _db(db)
    _ai_markerar(c, hid)
    c.execute("UPDATE handling SET granskad_av = '1' WHERE id = ?", (hid,)); c.commit()
    fore = c.execute("SELECT ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()[0]
    assert sekretess_forslag_spara(c, hid, [], [], "Ingen känslig uppgift hittad.", ("AI", None)) == "inget"
    assert c.execute("SELECT ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()[0] == fore


def test_handling_utan_markering_ar_oforandrad(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _anteckning(client)
    c = _db(db)
    assert sekretess_forslag_spara(c, hid, [], [], "Ingen känslig uppgift hittad.", ("AI", None)) == "inget"
