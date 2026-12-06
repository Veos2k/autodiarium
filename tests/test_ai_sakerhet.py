"""Gate (senior): AI-stödets säkerhet för varje förslag – grön, gul eller röd – och träffsäkerheten per färg
(önskemål från användaren 2026-09-30). Färgen bygger på kontrollerbara signaler; modellen kan bara göra den sämre."""
import json
import sqlite3

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("DIARIUM_DB", str(tmp_path / "d.db"))
    from diarium.db import connect, init_db
    c = connect(str(tmp_path / "d.db"))
    init_db(c)
    c.row_factory = sqlite3.Row
    return c


def _ny(c, text="Faktura för läroböcker, 2 400 kr."):
    hid = c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning) "
                    "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-02-01T10:00:00+01:00', '')").lastrowid
    c.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at) "
              "VALUES (?, ?, 'text/plain', 10, 'a.txt', 'ORIGINAL', ?, '2027-02-01')", (hid, "0" * 64, text))
    c.commit()
    return hid


def _klassa(c, hid, lagrum=(), larm=None, sakerhet=None):
    from diarium.service import klassa
    klassa(c, hid, "inkommen_handling", "ALLMAN", "3.5", "INKOMMEN", "2027-02-01T10:00", "Leverantör AB", "Skolan",
           "Faktura – läromedel", list(lagrum), [], "skäl", aktor=("AI", "AI"), larm=larm, sakerhet=sakerhet)
    return c.execute("SELECT ai_sakerhet, ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()


def test_farg_fran_kontrollerbara_signaler(conn):
    r = _klassa(conn, _ny(conn))
    assert r[0] == "GRON" and "säkert" in json.loads(r[1])[0]
    r = _klassa(conn, _ny(conn, "Adam bröt handleden."), lagrum=["OSL 21:1"])
    assert r[0] == "GUL" and any("sekretessmarkering" in s for s in json.loads(r[1]))
    # Ändrat med avsikt (användaren 2026-10-23): ett larm gjorde förslaget rött, men larmet gäller rektorn, inte
    # registratorn som sköter diariet. Larmet går till rektorn som en notis; färgen säger bara hur säkert förslaget är.
    r = _klassa(conn, _ny(conn, "Elias blir knuffad."), lagrum=["OSL 23:2 st.2"], larm="krankning")
    assert r[0] == "GUL" and not any("Larm" in s for s in json.loads(r[1]))
    r = _klassa(conn, _ny(conn, ""))
    assert r[0] == "ROD" and any("kunde inte läsa" in s for s in json.loads(r[1]))


def test_agentens_skal_kan_bara_gora_fargen_samre(conn):
    r = _klassa(conn, _ny(conn), sakerhet={"niva": "ROD", "skal": ["Kontrollen bytte lagrum från OSL 23:1 till OSL 23:2."]})
    assert r[0] == "ROD" and "Kontrollen bytte lagrum" in r[1]
    r = _klassa(conn, _ny(conn, "Adam bröt handleden."), lagrum=["OSL 21:1"], sakerhet={"niva": "GRON", "skal": []})
    assert r[0] == "GUL", "en markering ger minst gul, vad agenten än säger"


def test_ett_skal_som_text_blir_ett_skal_inte_en_bokstav_per_rad(conn):
    """Handling 2026-00020 visade K, o, n, t, r, l som egna skäl (användaren 2026-10-22): skälet kom som en text."""
    r = _klassa(conn, _ny(conn), sakerhet={"niva": "GUL", "skal": "Kontrollera sekretessen och avsändaren."})
    assert json.loads(r[1]) == ["Kontrollera sekretessen och avsändaren."]


def test_traffsakerhet_per_farg(conn):
    from diarium.service import ai_traffsakerhet, granska, handling_andra
    a, b = _ny(conn), _ny(conn)
    _klassa(conn, a), _klassa(conn, b)
    granska(conn, [a], "Rita")
    handling_andra(conn, b, {"beskrivning": "Faktura – läromedel svenska"}, aktor=("ANVANDARE", "1"), godkann_av="Rita")
    s = ai_traffsakerhet(conn)["GRON"]
    assert s["granskade"] == 2 and s["utan_andring"] == 1 and s["andel"] == 50 and s["falt"] == {"beskrivning": 1}


def test_listan_visar_farg_och_bara_grona_ar_forvalda(env):
    client, db = env
    c = sqlite3.connect(db)
    hid = c.execute("SELECT MIN(id) FROM handling WHERE granskad_av IS NULL AND beskrivning != '' AND process_kod IS NOT NULL").fetchone()[0]
    andra = c.execute("SELECT MAX(id) FROM handling WHERE granskad_av IS NULL AND beskrivning != '' AND process_kod IS NOT NULL").fetchone()[0]
    with c:
        c.execute("UPDATE handling SET ai_sakerhet = 'GRON', ai_sakerhet_skal = ? WHERE id = ?", (json.dumps(["Säkert."]), hid))
        c.execute("UPDATE handling SET ai_sakerhet = 'ROD', ai_sakerhet_skal = ? WHERE id = ?", (json.dumps(["Larm."]), andra))
    c.close()
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    rad = s.select_one(f"#att-granska input[value='{hid}']").find_parent("tr")
    assert rad.select_one(".sakerhet-GRON").get_text(strip=True) == "Grön"
    assert rad.select_one("input").has_attr("checked")
    rad2 = s.select_one(f"#att-granska input[value='{andra}']").find_parent("tr")
    assert rad2.select_one(".sakerhet-ROD") and not rad2.select_one("input").has_attr("checked"), "röda väljs aldrig i förväg"
    sida = BeautifulSoup(client.get(f"/handlingar/{andra}").text, "html.parser")
    assert "Larm." in sida.select_one(".sakerhet-ruta").get_text()
    assert "AI-stödets träffsäkerhet" in client.get("/installningar").text


def _ny_portal(c, beskrivning="Omhändertagande av e-cigarett – åk 9A", arende_id=None,
               text="Dokumentation av omhändertaget föremål. Elev: Melvin Mattsson (9A)."):
    hid = c.execute(
        "INSERT INTO handling (arende_id, riktning, allman_status, kanal, upprattad_at, beskrivning, "
        "sekretess_lagrum, ai_vantar) VALUES (?, 'UPPRATTAD', 'ALLMAN', 'PERSONALPORTAL', "
        "'2027-02-01T10:00:00+01:00', ?, ?, 1)",
        (arende_id, beskrivning, json.dumps(["OSL 23:2 st.2"])),
    ).lastrowid
    c.execute(
        "INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at) "
        "VALUES (?, ?, 'application/pdf', 100, 'omhandertagande.pdf', 'ORIGINAL', ?, '2027-02-01')",
        (hid, "1" * 64, text),
    )
    c.commit()
    return hid


def test_k9_standardblankett_personalportal_blir_gron_nar_entydig(conn):
    """K9 (beslut av användaren 2026-12-06, Alternativ 1): standardblankett från Personalingången med fastställd
    sekretess (OSL 23:2 st.2), klar handlingstyp och utan modellosäkerhet blir GRON – även efter bekräftande steg 2."""
    from diarium.service import klassa, sekretess_forslag_spara

    hid = _ny_portal(conn)
    klassa(
        conn, hid, "inkommen_handling", "ALLMAN", "3.2", "UPPRATTAD", "2027-02-01T10:00",
        "", "", "Omhändertagande av e-cigarett – åk 9A", ["OSL 23:2 st.2"], [], "Disciplinär åtgärd.",
        aktor=("AI", "AI"), sakerhet={"niva": "GRON", "skal": []},
        handlingstyp="Omhändertagande av föremål och enklare ordningsåtgärder (5 kap. skollagen)",
    )
    rad1 = conn.execute("SELECT ai_sakerhet, ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()
    assert rad1["ai_sakerhet"] == "GRON"
    assert any("OSL 23:2 st.2" in s for s in json.loads(rad1["ai_sakerhet_skal"]))

    # Steg 2 bekräftar exakt samma standardgolv -> förblir GRON
    status = sekretess_forslag_spara(
        conn, hid, ["OSL 23:2 st.2"], [],
        "Disciplinär åtgärd för identifierbar elev omfattas av OSL 23:2 st.2.",
        aktor=("AI", "AI"),
    )
    assert status == "satt"
    rad2 = conn.execute("SELECT ai_sakerhet, ai_sakerhet_skal FROM handling WHERE id = ?", (hid,)).fetchone()
    assert rad2["ai_sakerhet"] == "GRON"
    assert any("OSL 23:2 st.2" in s for s in json.loads(rad2["ai_sakerhet_skal"]))


def test_k9_personalportal_med_avvikelse_extra_lagrum_eller_namn_blir_inte_gron(conn):
    """K9 säkerhetsräcken: extra/tyngre lagrum, osäkerhet eller elevnamn i beskrivningen ger fortsatt GUL/ROD."""
    from diarium.service import arende_skapa, deltagare_lagg_till, klassa, sekretess_forslag_spara

    # 1. Extra tyngre sekretess (OSL 25:1) i steg 2 -> GUL
    h1 = _ny_portal(conn)
    klassa(
        conn, h1, "inkommen_handling", "ALLMAN", "3.2", "UPPRATTAD", "2027-02-01T10:00",
        "", "", "Omhändertagande av e-cigarett – åk 9A", ["OSL 23:2 st.2"], [], "ok",
        aktor=("AI", "AI"), sakerhet={"niva": "GRON", "skal": []},
        handlingstyp="Omhändertagande av föremål och enklare ordningsåtgärder (5 kap. skollagen)",
    )
    sekretess_forslag_spara(
        conn, h1, ["OSL 23:2 st.2", "OSL 25:1"], [],
        "Innehåller även medicinska uppgifter.", aktor=("AI", "AI"),
    )
    assert conn.execute("SELECT ai_sakerhet FROM handling WHERE id = ?", (h1,)).fetchone()[0] == "GUL"

    # 2. Osäker sekretessprövning i steg 2 -> ROD
    h2 = _ny_portal(conn)
    klassa(
        conn, h2, "inkommen_handling", "ALLMAN", "3.2", "UPPRATTAD", "2027-02-01T10:00",
        "", "", "Omhändertagande av e-cigarett – åk 9A", ["OSL 23:2 st.2"], [], "ok",
        aktor=("AI", "AI"), sakerhet={"niva": "GRON", "skal": []},
        handlingstyp="Omhändertagande av föremål och enklare ordningsåtgärder (5 kap. skollagen)",
    )
    sekretess_forslag_spara(
        conn, h2, ["OSL 23:2 st.2"], [],
        "Osäkert om sekretess gäller i detta fall.", aktor=("AI", "AI"),
    )
    assert conn.execute("SELECT ai_sakerhet FROM handling WHERE id = ?", (h2,)).fetchone()[0] == "ROD"

    # 3. Modellen själv rapporterar osäkerhet -> GUL
    h3 = _ny_portal(conn)
    klassa(
        conn, h3, "inkommen_handling", "ALLMAN", "3.2", "UPPRATTAD", "2027-02-01T10:00",
        "", "", "Omhändertagande av e-cigarett – åk 9A", ["OSL 23:2 st.2"], [], "ok",
        aktor=("AI", "AI"), sakerhet={"niva": "GUL", "skal": ["AI-stödet är osäkert på processen."]},
        handlingstyp="Omhändertagande av föremål och enklare ordningsåtgärder (5 kap. skollagen)",
    )
    assert conn.execute("SELECT ai_sakerhet FROM handling WHERE id = ?", (h3,)).fetchone()[0] == "GUL"

    # 4. Deltagarnamn i beskrivningen (namnvakt) -> ROD (aldrig Grön!)
    aid = arende_skapa(conn, "Omhändertaget föremål – åk 9A", typ="OMHANDERTAGANDE")
    deltagare_lagg_till(conn, aid, "ELEV", "Melvin Mattsson", "9A")
    h4 = _ny_portal(conn, beskrivning="Omhändertagande av föremål – Melvin Mattsson", arende_id=aid)
    klassa(
        conn, h4, "inkommen_handling", "ALLMAN", "3.2", "UPPRATTAD", "2027-02-01T10:00",
        "", "", "Omhändertagande av föremål – Melvin Mattsson", ["OSL 23:2 st.2"], [], "ok",
        aktor=("AI", "AI"), sakerhet={"niva": "GRON", "skal": []},
        handlingstyp="Omhändertagande av föremål och enklare ordningsåtgärder (5 kap. skollagen)",
    )
    assert conn.execute("SELECT ai_sakerhet FROM handling WHERE id = ?", (h4,)).fetchone()[0] == "ROD"


def test_k9_prompt_uppmanar_inte_till_onodiga_osakerheter():
    """K9: klassningsprompten uppmanar inte modellen att gissa fram osäkerheter på glasklara standardblanketter."""
    from diarium.agent import bygg_systemprompt

    sp = bygg_systemprompt("", "{}", "")
    assert "Hellre en osäkerhet för mycket" not in sp
    assert "standardblankett" in sp.lower()

