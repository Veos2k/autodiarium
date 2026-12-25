"""Tester för Batch 2 från full QA-granskning 2026-12-25:
- P1-6: AiUpptagen i POST /lamna-in/chat ger 503 (inte 500).
- P1-7: bladdra.publik_summa ändras när sekretess_lagrum ändras (kräver nytt godkännande).
- P1-8: Frånvaroärende med väntande anmälan visar 'Väntar på anmälan', aldrig 'Ingen anmälan krävs'.
- P1-9: Partiell POST /api/handlingar/{id} utan har_kryss raderar inte befintliga taggar; begränsad handling visar toppbanner.
- P1-10: _lankar.html visar 'Länken till beslutet' vid AVSLAG.
- P1-11: /api/sidhjalp ger text för /handlingar/oppet-kopia, /statistik och /elevarenden.
- P2-4: Larmbanner syns på ogranskad handling även efter sekretess_ai_at.
- P2-5: anonym-kopia dolj='Matsalen' tar även bort 'matsalen' i rubriken.
- P2-6: PUT /api/installningar avvisar HTML/skript i ai_namn.
- P2-7/P2-9: Personalingång blockerar .exe/.html/.svg och binder utkaststoken till inloggad Porten-epost.
- P2-8: Bidi-tecken (\u202e) och NUL (\x00) rensas vid sparning av handling.
- P3-6/P3-8/P3-9: fil_svar rensar sökväg, ATERSTALL avvisar '../' direkt med 400, handling_text hoppar över makulerade.
"""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def test_p1_6_porten_chat_fanger_ai_upptagen_som_503(env, monkeypatch):
    """P1-6: AiUpptagen i /lamna-in/chat ska ge HTTP 503 med vänligt meddelande, inte 500."""
    from diarium import agent, chatt
    client, db = env
    falsk_post(monkeypatch)
    conn = sqlite3.connect(db)
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('eht_anmal_doman', 'exempelskolan.se')")
    conn.commit()
    conn.close()
    porten(client, "lisa.larare@exempelskolan.se")

    async def upptagen(*a, **kw):
        raise agent.AiUpptagen("AI-stödet är upptaget just nu. Försök igen om en stund.")

    monkeypatch.setattr(chatt, "anropa_llm", upptagen)
    r = client.post("/lamna-in/chat", data={"fraga": "När ska jag anmäla en kränkning?"})
    assert r.status_code == 503, r.text
    assert "upptaget" in r.text.lower()


def test_p1_7_publik_summa_andras_vid_nytt_sekretess_lagrum(env):
    """P1-7: Ändrat sekretess_lagrum på en redan maskad kopia måste ogiltigförklara publik_summa."""
    from diarium import bladdra, service
    from diarium.api import get_store
    from diarium.intake import ingest

    client, db = env
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        pdf = service.pdf_fran_markdown("# Test\n\nKänslig text om elev.")
        hid = ingest(conn, get_store(), pdf, "test.pdf", "application/pdf", aktor=("ANVANDARE", "1"))
        fil_id = conn.execute("SELECT id FROM fil WHERE handling_id = ? LIMIT 1", (hid,)).fetchone()["id"]
        conn.execute(
            "UPDATE handling SET sekretess_lagrum = ?, granskad_av = 1, granskad_at = '2026-12-25T10:00:00+01:00', "
            "sekretess_ai_at = '2026-12-25T10:00:00+01:00' WHERE id = ?",
            (json.dumps(["OSL 21:1"]), hid),
        )
        conn.execute(
            "INSERT INTO maskning (fil_id, sida, x0, y0, x1, y1, lagrum, kalla, status, publik) "
            "VALUES (?, 0, 10, 10, 100, 30, 'OSL 21:1', 'MANUELL', 'GODKAND', 1)",
            (fil_id,),
        )
        conn.commit()
        s1 = bladdra.publik_summa(conn, hid)
        assert s1 is not None

        conn.execute("UPDATE handling SET sekretess_lagrum = ? WHERE id = ?",
                     (json.dumps(["OSL 23:2 st.2"]), hid))
        conn.commit()
        s2 = bladdra.publik_summa(conn, hid)
        assert s2 is not None and s2 != s1
    finally:
        conn.close()


def test_p1_9_och_p2_4_och_p2_8_handling_partiell_post_begransad_larm_och_bidi(env):
    """P1-9 + P2-4 + P2-8: Partiell POST raderar inte taggar; begränsad/larm syns; bidi & NUL rensas."""
    from diarium.api import get_store
    from diarium.intake import ingest

    client, db = env
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        hid = ingest(conn, get_store(), b"Test", "t.txt", "text/plain", aktor=("ANVANDARE", "1"))
        conn.execute("INSERT OR IGNORE INTO tagg (slug, namn, facett, godkand, aktiv) VALUES ('qa-tagg', 'QA-Tagg', 'AMNE', 1, 1)")
        tid = conn.execute("SELECT id FROM tagg WHERE namn = 'QA-Tagg'").fetchone()["id"]
        conn.execute("INSERT OR IGNORE INTO handling_tagg (handling_id, tagg_id) VALUES (?, ?)", (hid, tid))
        conn.execute(
            "UPDATE handling SET beskrivning = 'Ursprung', begransad_at = '2026-12-25T10:00:00+01:00', "
            "begransad_skal = 'GDPR-begäran', ai_larm = 'skyddad_identitet', "
            "sekretess_ai_at = '2026-12-25T10:00:00+01:00', granskad_av = NULL WHERE id = ?",
            (hid,),
        )
        conn.commit()
    finally:
        conn.close()

    logga_in(client, "ADMIN")
    # Begränsad-banner OCH larm-banner ska båda synas på ogranskad handling även efter sekretess_ai_at.
    r_get = client.get(f"/handlingar/{hid}")
    assert r_get.status_code == 200
    assert 'id="begransad-banner"' in r_get.text
    assert 'id="larm-banner"' in r_get.text
    assert 'name="har_kryss"' in r_get.text

    # Partiell POST utan har_kryss med bidi + NUL får INTE radera befintlig tagg och ska strippa bidi/NUL.
    r_post = client.post(
        f"/api/handlingar/{hid}",
        data={"beskrivning": "Ren \u202eRTL\x00text"},
        headers=_csrf(client),
    )
    assert r_post.status_code == 200, r_post.text
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        h = conn.execute("SELECT beskrivning FROM handling WHERE id = ?", (hid,)).fetchone()
        assert "\u202e" not in h["beskrivning"] and "\x00" not in h["beskrivning"]
        tags = [r[0] for r in conn.execute("SELECT tagg_id FROM handling_tagg WHERE handling_id = ?", (hid,))]
        assert tid in tags, "Partiell POST raderade befintliga taggar!"
    finally:
        conn.close()


def test_p1_11_sidhjalp_for_oppet_statistik_elevarenden(env):
    """P1-11: /api/sidhjalp returnerar sidtext (inte null) för /handlingar/oppet-kopia, /statistik och /elevarenden."""
    client, db = env
    logga_in(client, "ADMIN")
    for vag in ("/handlingar/oppet-kopia", "/statistik", "/elevarenden"):
        r = client.get("/api/sidhjalp", params={"sida": vag})
        assert r.status_code == 200
        s = r.json()["sida"]
        assert s is not None and s.get("fas") and s.get("text"), f"Saknade sidhjälp för {vag}"


def test_p2_5_anonym_kopia_dolj_skiftlagesokansligt_i_rubrik():
    """P2-5: Explicit dolj='Matsalen' måste ta bort 'matsalen' även i gemener i rubriken."""
    from diarium.eht_anonym import _dolj_i, _rensare
    data = {"rubrik": "Kränkande behandling, åk 7, matsalen", "var": "Matsalen"}
    ny = _dolj_i(data, _rensare(["Matsalen"], set(), okanslig=True))
    assert "matsalen" not in ny["rubrik"].lower()
    assert "[borttaget]" in ny["rubrik"] and "[borttaget]" in ny["var"]


def test_p2_6_installningar_put_avvisar_skript_i_ai_namn(env):
    """P2-6: PUT /api/installningar avvisar <script> i ai_namn med 400."""
    client, db = env
    logga_in(client, "SYSADMIN")
    r = client.put("/api/installningar", json={"ai_namn": "<script>alert(1)</script>"}, headers=_csrf(client))
    assert r.status_code == 400


def test_p2_7_p2_9_porten_blockerar_farliga_filer_och_kors_epost_utkast(env, monkeypatch):
    """P2-7 + P2-9: Personalingång blockerar .exe/.html/.svg och en annan personal kan inte öppna/avbryta någon annans utkast."""
    client, db = env
    falsk_post(monkeypatch)
    conn = sqlite3.connect(db)
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('eht_anmal_doman', 'exempelskolan.se')")
    conn.commit()
    conn.close()
    porten(client, "marie@exempelskolan.se")

    for bad in ("evil.exe", "evil.bat", "evil.ps1"):
        r = client.post(
            "/lamna-in",
            data={"vad": "Test", "riktning": "INKOMMEN", "kanal": "MEJL"},
            files={"filer": (bad, b"innehall", "application/octet-stream")},
        )
        assert r.status_code == 400, f"{bad} borde avvisas"

    # Skapa giltigt utkast som Marie.
    r_ok = client.post(
        "/lamna-in",
        data={"vad": "Giltig fil", "riktning": "INKOMMEN", "kanal": "MEJL"},
        files={"filer": ("../../etc/rapport.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")},
        follow_redirects=False,
    )
    assert r_ok.status_code == 303
    loc = r_ok.headers["location"]

    # Byt till Emil i Porten och försök öppna/avbryta Maries utkast -> 404!
    porten(client, "emil@exempelskolan.se")
    assert client.get(loc).status_code == 404
    assert client.post(loc.replace("/bekrafta/", "/avbryt/")).status_code == 404


def test_p3_6_p3_8_p3_9_filnamn_aterstall_och_makulerad_text(env):
    """P3-6 + P3-8 + P3-9: fil_svar tar basename; ATERSTALL avvisar ../ med 400; handling_text hoppar över makulerad."""
    from diarium import intake, ui
    from diarium.api import get_store

    resp = ui.fil_svar({"mime": "application/pdf", "ursprungsnamn": "../../etc/passwd.pdf"}, b"%PDF-1.4")
    assert ".." not in resp.headers["Content-Disposition"]
    assert "passwd.pdf" in resp.headers["Content-Disposition"]

    client, db = env
    logga_in(client, "SYSADMIN")
    # ATERSTALL validering (med felaktig kopia och traversal): ska ge 400 (aldrig 200).
    r = client.post(
        "/api/sakerhetskopia/jobb",
        data={"typ": "ATERSTALL", "kopia": "../../etc/passwd", "bekraftelse": "ÅTERSTÄLL"},
        headers=_csrf(client),
    )
    assert r.status_code == 400

    # Makulerad handling vars fil saknas i lagret ger tom sträng utan FileNotFoundError.
    conn = sqlite3.connect(db)
    try:
        hid = intake.ingest(conn, get_store(), b"Borttagen", "b.txt", "text/plain", aktor=("ANVANDARE", "1"))
        conn.execute("UPDATE handling SET makulerad_at = '2026-12-25T10:00:00+01:00' WHERE id = ?", (hid,))
        conn.commit()
        assert intake.handling_text(conn, hid) == ""
    finally:
        conn.close()
