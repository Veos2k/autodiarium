"""Gate (senior): AI-stödets begäran väntar på registratorn när Godkänna automatiskt är av
(docs/plan/2026-12-11_ai_begaran_vantar_pa_registratorn.md, B1–B5)."""
from datetime import datetime

import pymupdf as fitz

from test_ai_forslag import _db, _h
from test_ui_flows import env, logga_in  # noqa: F401


def _inkommen(client, c):
    """Ett brev som registratorn lägger in, och som AI-stödet klassar och tror är en begäran."""
    from diarium.service import klassa
    d = fitz.open(); d.new_page().insert_text((72, 72), "Jag vill ha en kopia av protokollen.")
    hid = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV"},
                      files=[("filer", ("b.pdf", d.tobytes(), "application/pdf"))], headers=_h(client)).json()["nya"][0]
    klassa(c, hid, "tf_begaran", "ALLMAN", "1.2", "INKOMMEN", "2026-12-08", "Anna", "Skolan",
           "Begäran om kopia av protokoll", aktor=("AI", "AI"))
    return hid


def _sla_pa(client):
    assert client.post("/api/installningar/uppgifter", data={"auto_godkann": "pa"}, headers=_h(client)).status_code == 200


def test_b1_av_ger_ett_forslag_och_ingen_begaran(env):
    from diarium.service import begaran_fran_ai
    client, db = env
    logga_in(client, "ADMIN")
    c = _db(db)
    hid = _inkommen(client, c)
    fore = c.execute("SELECT COUNT(*) FROM begaran").fetchone()[0]
    assert begaran_fran_ai(c, hid, "Begäran om kopia av protokoll", "TF", ("AI", "AI")) == {"forslag": "TF"}
    assert c.execute("SELECT COUNT(*) FROM begaran").fetchone()[0] == fore
    assert c.execute("SELECT ai_begaran FROM handling WHERE id = ?", (hid,)).fetchone()[0] == "TF"
    assert c.execute("SELECT 1 FROM notis WHERE roll = 'ADMIN' AND skal = 'begaran_forslag' AND handling_id = ?",
                     (hid,)).fetchone()
    # B2: Idag visar förslaget, och handlingen går inte att godkänna med Godkänn markerade.
    idag = client.get("/").text
    assert f'href="/handlingar/{hid}"' in idag and "begäran? öppna och bestäm" in idag
    assert f'name="handling_ids" value="{hid}"' not in idag
    r = client.post("/api/granska", data={"handling_ids": [str(hid)]}, headers=_h(client))
    assert r.status_code == 409 and "begäran" in r.json()["detail"]
    laddad = c.execute("SELECT strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '+1 minute')").fetchone()[0]
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data={"laddad": laddad}, headers=_h(client))
    assert r.status_code == 409 and "begäran" in r.json()["detail"]
    assert c.execute("SELECT granskad_av FROM handling WHERE id = ?", (hid,)).fetchone()[0] is None
    # B3: handlingssidan visar förslaget med två knappar.
    sida = client.get(f"/handlingar/{hid}").text
    assert 'id="ai-begaran"' in sida and "Ja, starta begäran" in sida and "Nej, det är ingen begäran" in sida
    # T3: revisorn och elevhälsan svarar inte på förslaget och ser inte knapparna.
    for roll in ("REVISOR", "EHT"):
        logga_in(client, roll)
        assert client.post(f"/api/handlingar/{hid}/begaran-forslag", data={"svar": "ja"},
                           headers=_h(client)).status_code == 403, roll
    logga_in(client, "REVISOR")
    assert 'id="ai-begaran"' not in client.get(f"/handlingar/{hid}").text
    assert c.execute("SELECT ai_begaran FROM handling WHERE id = ?", (hid,)).fetchone()[0] == "TF"


def test_b3_ja_startar_begaran_fran_handlingens_tid(env):
    from diarium.service import begaran_fran_ai
    client, db = env
    logga_in(client, "ADMIN")
    c = _db(db)
    hid = _inkommen(client, c)
    begaran_fran_ai(c, hid, "Begäran om kopia av protokoll", "TF", ("AI", "AI"))
    r = client.post(f"/api/handlingar/{hid}/begaran-forslag", data={"svar": "kanske"}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "svar"
    r = client.post(f"/api/handlingar/{hid}/begaran-forslag", data={"svar": "ja"}, headers=_h(client))
    assert r.status_code == 200, r.text
    b = c.execute("SELECT id, mottagen_at, kanal FROM begaran WHERE kalla_handling_id = ?", (hid,)).fetchone()
    inkom = c.execute("SELECT inkom_at FROM handling WHERE id = ?", (hid,)).fetchone()[0]
    assert datetime.fromisoformat(b["mottagen_at"]) == datetime.fromisoformat(inkom) and b["kanal"] == "BREV"
    assert r.headers["HX-Redirect"] == f"/begaran/{b['id']}"
    assert c.execute("SELECT ai_begaran FROM handling WHERE id = ?", (hid,)).fetchone()[0] is None
    assert c.execute("SELECT 1 FROM audit_logg WHERE tabell = 'handling' AND rad_id = ? AND efter LIKE '%ai_begaran%' "
                     "AND aktor_typ = 'ANVANDARE'", (str(hid),)).fetchone()
    # Ett andra svar: förslaget finns inte längre.
    assert client.post(f"/api/handlingar/{hid}/begaran-forslag", data={"svar": "ja"},
                       headers=_h(client)).status_code == 409
    # B5: fliken Starta begäran tar också bort förslaget.
    hid2 = _inkommen(client, c)
    begaran_fran_ai(c, hid2, "Begäran", "GDPR", ("AI", "AI"))
    r = client.post("/api/begaran", data={"kalla_handling_id": str(hid2), "kanal": "BREV", "typ": "GDPR"},
                    headers=_h(client))
    assert r.status_code == 200, r.text
    assert c.execute("SELECT ai_begaran FROM handling WHERE id = ?", (hid2,)).fetchone()[0] is None


def test_b3_nej_tar_bort_forslaget(env):
    from diarium.service import begaran_fran_ai
    client, db = env
    logga_in(client, "ADMIN")
    c = _db(db)
    hid = _inkommen(client, c)
    begaran_fran_ai(c, hid, "Begäran om kopia av protokoll", "TF", ("AI", "AI"))
    fore = c.execute("SELECT COUNT(*) FROM begaran").fetchone()[0]
    r = client.post(f"/api/handlingar/{hid}/begaran-forslag", data={"svar": "nej"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert c.execute("SELECT COUNT(*) FROM begaran").fetchone()[0] == fore
    assert c.execute("SELECT ai_begaran FROM handling WHERE id = ?", (hid,)).fetchone()[0] is None
    assert 'id="ai-begaran"' not in client.get(f"/handlingar/{hid}").text
    # Nu går handlingen att godkänna som vanligt.
    assert client.post("/api/granska", data={"handling_ids": [str(hid)]}, headers=_h(client)).status_code == 200
    assert c.execute("SELECT granskad_av FROM handling WHERE id = ?", (hid,)).fetchone()[0] == "Rita Registrator"


def test_b4_pa_skapar_begaran_direkt(env):
    from diarium.service import begaran_fran_ai
    client, db = env
    logga_in(client, "ADMIN")
    _sla_pa(client)
    c = _db(db)
    hid = _inkommen(client, c)
    svar = begaran_fran_ai(c, hid, "Begäran om kopia av protokoll", "TF", ("AI", "AI"))
    b = c.execute("SELECT id, arende_id FROM begaran WHERE kalla_handling_id = ?", (hid,)).fetchone()
    assert svar == {"id": b["id"], "arende_id": b["arende_id"]}
    assert c.execute("SELECT ai_begaran FROM handling WHERE id = ?", (hid,)).fetchone()[0] is None
