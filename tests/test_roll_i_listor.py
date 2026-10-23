"""Användaren 2026-10-23: "i alla listor med användare borde det även stå vilken roll användaren har i systemet".

Varje lista där en användare väljs visar rollen efter namnet. Värdet (`value`) är fortfarande användarens id.
"""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _val(client, url, sel):
    s = BeautifulSoup(client.get(url).text, "html.parser").select_one(sel)
    assert s is not None, (url, sel)
    return {o.get_text(strip=True): o["value"] for o in s.select("option") if o.get("value")}


def test_begaran_visar_rollen_i_listan_be_nagon_ta_hand_om(env):
    client, db = env
    bid = rader(db, "SELECT MIN(id) FROM begaran WHERE status = 'NY'")
    bo = rader(db, "SELECT id FROM anvandare WHERE namn = 'Bo Beslutsfattare'")
    logga_in(client, "ADMIN")
    val = _val(client, f"/begaran/{bid}", "#k-tilldela")
    bo_rad = [k for k in val if k.startswith("Bo Beslutsfattare")]
    assert bo_rad and bo_rad[0].startswith("Bo Beslutsfattare (beslutsfattare"), val
    assert val[bo_rad[0]] == str(bo), "value är fortfarande id"


def test_arendet_visar_rollen_i_listan_vem_ansvarar(env):
    client, db = env
    aid = rader(db, "SELECT MIN(a.id) FROM arende a WHERE NOT EXISTS (SELECT 1 FROM begaran b WHERE b.arende_id = a.id) "
                    "AND COALESCE(a.typ, '') NOT IN ('KRANKNING', 'ELEVHALSA')")
    logga_in(client, "ADMIN")
    val = _val(client, f"/arenden/{aid}", "#ansv-tilldelad")
    assert "Bo Beslutsfattare (beslutsfattare)" in val and "Rita Registrator (registrator)" in val, val
    assert not any("revisor" in k for k in val), "revisorn kan inte ansvara (R4)"


def test_elevhalsan_ser_rollen_i_filtret_ansvarig(env):
    client, db = env
    logga_in(client, "EHT")
    val = _val(client, "/eht", "#eht-sok-ansvarig")
    assert "Eva Elevhälsa (elevhälsoteamet)" in val and "Bo Beslutsfattare (beslutsfattare)" in val, val
