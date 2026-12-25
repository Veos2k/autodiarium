"""AI-stödets klassning samtidigt som människa redigerar, upprättad_av/ledtrådar, bekrafta_begaran,
GDPR-sökord på avsändarens e-post (L3) och sökintyg vid beslut.

Samlar tidigare test_ai_samtidigt.py, test_upprattad_av.py, test_bekrafta_begaran.py,
test_begaran_gdpr_sokord.py och test_sokintyg.py."""
import asyncio
import functools
import json
import sqlite3
import time
from urllib.parse import unquote

import pymupdf as fitz
import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_bekrafta_begaran_och_klassningens_partial():
    """Tidigare test_bekrafta_begaran.py: bekräftelsefrågan kräver citat och får eget schema även med functools.partial."""
    from diarium.agent import bekrafta_begaran

    def _llm(svar):
        async def llm(prompt, system, schema):
            if isinstance(svar, Exception):
                raise svar
            return svar
        return llm

    # Ändrat medvetet (säkerhetsgranskningen pass 03): citatet måste stå i handlingen, så testet skickar en riktig text.
    text = "Hej!\nJag vill ha kopior av   protokollen. Skicka mina personuppgifter."
    k = lambda svar: asyncio.run(bekrafta_begaran(text, _llm(svar)))  # noqa: E731
    assert k({"begar": "TF", "citat": "Jag vill ha kopior av protokollen."}) == "TF"
    assert k({"begar": "GDPR", "citat": "Skicka mina personuppgifter."}) == "GDPR"
    assert k({"begar": "TF", "citat": "Jag vill ta del av alla betyg."}) is None, "citatet finns inte i handlingen"
    assert k({"begar": "INGEN", "citat": ""}) is None
    assert k({"begar": "TF", "citat": " "}) is None
    # Ändrat medvetet (användaren 2026-12-25): förut blev felet None, och begäran föreslogs aldrig.
    with pytest.raises(OSError):
        k(OSError("ingen modell"))
    # Agenten skickar handlingen som JSON: en begäran över två rader, och med citattecken, ska ändå kännas igen.
    text = json.dumps({"text": 'Hej!\nJag begär att få ta del av\nskolans avtal om "skolmat".'}, ensure_ascii=False)
    assert k({"begar": "TF", "citat": 'Jag begär att få ta del av skolans avtal om "skolmat".'}) == "TF"
    assert k({"begar": "TF", "citat": "Jag begär att få ta del av alla betyg."}) is None

    fick = []

    async def ask(prompt, system_prompt=None, schema=None, tank=None):
        fick.append(schema)
        return {"begar": "TF", "citat": "Jag vill ta del av protokollen."}

    llm = functools.partial(ask, schema={"klassning": True})
    assert asyncio.run(bekrafta_begaran("Jag vill ta del av protokollen.", llm)) == "TF"
    assert fick[0]["properties"]["begar"]["enum"] == ["TF", "GDPR", "INGEN"]


def test_ai_samtidigt_och_upprattad_av(env):
    """AI-förslag under redigering skrivs inte över och godkänns inte blint; egna domäner, upprattad_av och tjänsteanteckning."""
    from diarium import service as s, skapa
    from diarium.db import connect
    from diarium.store import get_store
    client, db = env
    logga_in(client, "ADMIN")

    # 1. AI-förslag under tiden skrivs inte över och godkänns inte blint.
    d = fitz.open(); d.new_page().insert_text((72, 72), "Faktura")
    hid = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV"},
                      files=[("filer", ("f.pdf", d.tobytes(), "application/pdf"))], headers=_h(client)).json()["nya"][0]
    laddad = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 5))
    c = connect(db)
    try:
        s.klassa(c, hid, "inkommen_handling", "ALLMAN", "3.5", "INKOMMEN", "2026-09-01", "Leverantören AB", "Skolan",
                 "Faktura – läromedel", aktor=("AI", "AI"))
        r = client.post(f"/api/handlingar/{hid}?godkann=1", data={
            "beskrivning": "Faktura – läromedel i matematik", "process_kod": "", "avsandare": "", "mottagare": "",
            "riktning": "INKOMMEN", "allman_status": "ALLMAN", "kanal": "BREV", "datum": "2026-09-01T10:00",
            "laddad": laddad, "andrade": "beskrivning"}, headers=_h(client), follow_redirects=False)
        assert r.status_code == 200, r.text
        h = c.execute("SELECT * FROM handling WHERE id = ?", (hid,)).fetchone()
        assert h["beskrivning"] == "Faktura – läromedel i matematik"
        assert h["process_kod"] == "3.5" and h["avsandare"] == "Leverantören AB" and h["granskad_av"] is None
        assert "AI-stödet fyllde i förslag" in unquote(r.headers["X-Klart"]) and r.headers["HX-Redirect"] == f"/handlingar/{hid}"
        client.post(f"/api/handlingar/{hid}?godkann=1", data={
            "beskrivning": h["beskrivning"], "process_kod": "3.5", "avsandare": "Leverantören AB", "mottagare": "Skolan",
            "riktning": "INKOMMEN", "allman_status": "ALLMAN", "kanal": "BREV", "datum": "2026-09-01T10:00",
            "laddad": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 2))}, headers=_h(client), follow_redirects=False)
        assert rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid}")
        with pytest.raises(ValueError, match="redan granskad"):
            s.klassa(c, hid, "inkommen_handling", "ALLMAN", "9.9", "INKOMMEN", "2026-09-01", "X", "Y", "Z", aktor=("AI", "AI"))

        # 2. Tidigare test_upprattad_av.py: ledtrådar, upprattad_av och skrivarens namn på tjänsteanteckning.
        with c:
            c.execute("UPDATE anvandare SET epost = 'rita@skolan.se' WHERE id = 1")
            c.execute("UPDATE anvandare SET epost = 'privat@gmail.com' WHERE id = 2")
        assert "skolan.se" in s.egna_domaner(c) and "gmail.com" not in s.egna_domaner(c)
        assert "skolans egen e-postdomän (skolan.se)" in " ".join(s.kalla_ledtradar(c, {"avsandare": "Eva <eva@skolan.se>"}))
        assert s.kalla_ledtradar(c, {"avsandare": "anna@gmail.com", "kanal": "MEJL"}) == []
        assert s.kalla_ledtradar(c, {"kanal": "EGEN"})
        hid_u = c.execute("SELECT id FROM handling WHERE granskad_av IS NULL ORDER BY id LIMIT 1").fetchone()[0]
        assert "ledtradar" in s.handling_hamta(c, hid_u)
        kod = c.execute("SELECT kod FROM process LIMIT 1").fetchone()[0]
        s.klassa(c, hid_u, "inkommen_handling", "ALLMAN", kod, "UPPRATTAD", "", "", "", "Tjänsteanteckning om frånvaro",
                 upprattad_av="  Skolsköterskan  ", aktor=("AI", "AI"))
        assert tuple(c.execute("SELECT riktning, upprattad_av FROM handling WHERE id = ?", (hid_u,)).fetchone()) == \
            ("UPPRATTAD", "Skolsköterskan")
        s.handling_andra(c, hid_u, {"upprattad_av": "Eva Ek"}, aktor=("ANVANDARE", "1"))
        s.klassa(c, hid_u, "inkommen_handling", "ALLMAN", kod, "UPPRATTAD", "", "", "", "Tjänsteanteckning om frånvaro",
                 upprattad_av="Någon annan", aktor=("AI", "AI"))
        assert c.execute("SELECT upprattad_av FROM handling WHERE id = ?", (hid_u,)).fetchone()[0] == "Eva Ek"
        hid_u2 = c.execute("SELECT id FROM handling WHERE granskad_av IS NULL AND id != ? ORDER BY id LIMIT 1", (hid_u,)).fetchone()[0]
        s.klassa(c, hid_u2, "inkommen_handling", "ALLMAN", kod, "INKOMMEN", "", "Anna", "", "Fråga om skolskjuts",
                 upprattad_av="Skolsköterskan", aktor=("AI", "AI"))
        assert c.execute("SELECT upprattad_av FROM handling WHERE id = ?", (hid_u2,)).fetchone()[0] is None

        user = dict(c.execute("SELECT * FROM anvandare WHERE id = 1").fetchone())
        hid_ant = skapa.anteckning(c, get_store(), user, "Samtal om frånvaro", "Pappan ringde.", None)
        assert tuple(c.execute("SELECT upprattad_av, avsandare FROM handling WHERE id = ?", (hid_ant,)).fetchone()) == \
            (user["namn"], None)
        assert "upprattad_av" in s.person_satta_falt(c, hid_ant)
    finally:
        c.close()


def test_gdpr_soker_pa_avsandarens_adress_och_rutan_visar_det(env, monkeypatch):
    """Tidigare test_begaran_gdpr_sokord.py (L3): AI söker på avsändarens e-post vid GDPR och rutan visar sökordet."""
    import seed_demo
    from diarium import mcp_server, service as s
    from diarium.agent import begaran_forslag_once
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import get_store
    client, db = env
    monkeypatch.setattr(mcp_server, "_check_rate", lambda: None)

    async def call_tool(namn, args):
        fn = mcp_server.mcp._tool_manager._tools[namn].fn
        return json.loads(json.dumps(fn(**args), default=str))

    async def llm_utan_sokord(prompt, system_prompt=None, schema=None):
        props = (schema or {}).get("properties", {})
        if "sokord" in props:
            return {"sokord": [], "onskad_form": "", "sokande": ""}
        if "val" in props:
            return {"val": []}
        return {}

    c = connect(db)
    try:
        hid = ingest(c, get_store(), seed_demo._eml(23, "Okänd Person <okand.person@example.se>", "Registerutdrag",
                                                    "Hej! Jag vill ha ett registerutdrag med alla uppgifter ni har om mig."),
                     "mejl_gdpr.eml", "application/eml")
        bid, _ = s.begaran_skapa(c, kalla_handling_id=hid, text="Registerutdrag.", kanal="MEJL", typ="GDPR", aktor=("AI", "AI"))
        c.commit()
        asyncio.run(begaran_forslag_once(call_tool, llm_utan_sokord))
        c.commit()
        rad = c.execute("SELECT ai_forslag_at, ai_sokord FROM begaran WHERE id = ?", (bid,)).fetchone()
        assert rad["ai_forslag_at"] and "okand.person@example.se" in (rad["ai_sokord"] or "")
    finally:
        c.close()

    logga_in(client, "ADMIN")
    ruta = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("#valda .ai-ruta")
    assert ruta and "okand.person@example.se" in [x.get_text(strip=True) for x in ruta.select(".sokord")]


def test_sokintyg_med_och_utan_intyg(tmp_path, monkeypatch):
    """Tidigare test_sokintyg.py: intygad sökning räcker för beslutet; utan intyg måste beslutsfattaren intyga själv."""
    from diarium import service as s
    from diarium.db import connect, init_db
    from diarium.intake import ingest
    from diarium.store import get_store
    monkeypatch.setenv("DIARIUM_DB", str(tmp_path / "d.db"))
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "obj"))
    c = connect(str(tmp_path / "d.db"))
    init_db(c)
    c.row_factory = sqlite3.Row
    with c:
        rita = c.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES ('Rita', 'ADMIN', 'x1')").lastrowid
        bo = c.execute("INSERT INTO anvandare (namn, roll, token_hash, far_besluta) VALUES ('Bo', 'BESLUTSFATTARE', 'x2', 1)").lastrowid
    store = get_store()

    def _beg(namn):
        hid = ingest(c, store, f"Protokoll från elevrådet {namn}.".encode(), f"{namn}.txt", "text/plain", kanal="UPLOAD")
        bid, _ = s.begaran_skapa(c, text="Elevrådets protokoll", kanal="TELEFON", typ="TF", handling_ids=[hid])
        return bid, c.execute("SELECT id FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()[0]

    def _besluta(bid, fil, andra_system):
        user = {"id": bo, "namn": "Bo", "roll": "BESLUTSFATTARE", "kan_besluta": True}
        lista = {"lagrum_varje_ruta": 1, "resten_lamnas_ut": 1, **({"andra_system": 1} if andra_system else {})}
        beslut_id, _ = s.beslut_fatta(c, store, bid, "UTLAMNANDE", [fil], [], [], "", user, "EPOST", {"checklista": lista})
        return json.loads(c.execute("SELECT omfattning FROM beslut WHERE id = ?", (beslut_id,)).fetchone()[0])

    # 1. Intygad sökning räcker.
    bid1, fil1 = _beg("p1")
    with c:
        c.execute("UPDATE begaran SET sokning_intygad_av = ?, sokning_intygad_at = '2026-10-01T09:00:00+02:00', "
                  "sokning_platser = '[\"E-post\", \"Papper\"]' WHERE id = ?", (rita, bid1))
        c.execute("UPDATE begaran_handling SET tillagd_at = '2026-10-01T10:00:00+02:00' WHERE begaran_id = ?", (bid1,))
    sok1 = _besluta(bid1, fil1, andra_system=False)["sokning"]
    assert sok1["av"] == "Rita" and sok1["platser"] == ["E-post", "Papper"] and sok1["at"].startswith("2026-10-01T09")
    assert sok1["tillagda_efter"] == 1

    # 2. Utan intyg måste beslutsfattaren intyga själv.
    bid2, fil2 = _beg("p2")
    with pytest.raises(ValueError, match="andra system"):
        _besluta(bid2, fil2, andra_system=False)
    sok2 = _besluta(bid2, fil2, andra_system=True)["sokning"]
    assert sok2["av"] == "Bo" and c.execute("SELECT sokning_intygad_av FROM begaran WHERE id = ?", (bid2,)).fetchone()[0] == bo
    c.close()
