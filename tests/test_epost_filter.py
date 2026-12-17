"""Tester för e-postfilter och karantän ('Bortsorterad e-post') före diariet (beslut av användaren 2026-12-16).

Se plan: docs/plan/2026-12-16_epost_filter.md (EF1–EF4).
"""
import email
import email.message
import email.policy
import json
import pytest
from bs4 import BeautifulSoup
from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _bygg_mejl(fran="nextcloud@skolan.se", till="diarium@skolan.se", amne="Ny användare skapad",
               text="Ett nytt konto skapades i Nextcloud.", extra=None, message_id="<m1@skolan.se>"):
    msg = email.message.EmailMessage()
    msg["From"] = fran
    msg["To"] = till
    msg["Subject"] = amne
    msg["Message-ID"] = message_id
    for k, v in (extra or {}).items():
        msg[k] = v
    msg.set_content(text)
    raw = msg.as_bytes()
    return raw, email.message_from_bytes(raw, policy=email.policy.default)


def test_ef1_ef2_bedom_mejl_och_imap_karantan(env):
    """EF1 + EF2: Ignoreringsregler hoppar över direkt; system/massmejl hamnar i karantän utan diarienummer;
    vanliga mejl diarieförs rakt in som vanligt."""
    from diarium import epost_filter, watch
    from diarium.db import connect
    from diarium.store import get_store

    _client, db = env
    conn = connect(db)
    store = get_store()
    try:
        fore_handlingar = conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]

        # 1. Vanligt mejl från en människa -> DIARIEFOR
        raw_vanligt, msg_vanligt = _bygg_mejl(
            fran="foralder@example.com",
            amne="Fråga om skolskjuts",
            text="Hej, jag undrar över skolskjutsen i höst.",
            message_id="<vanligt-1@example.com>",
        )
        assert epost_filter.bedom_mejl(conn, msg_vanligt)[0] == "DIARIEFOR"

        # 2. Nextcloud-mejl (automatisk avsändare / Auto-Submitted) -> KARANTAN, inget diarienummer!
        raw_nc, msg_nc = _bygg_mejl(
            fran="Nextcloud <nextcloud@skolan.se>",
            amne="Ny användare skapad i Nextcloud",
            text="Användaren skapades nyss.",
            extra={"Auto-Submitted": "auto-generated"},
            message_id="<nc-1@skolan.se>",
        )
        utslag, orsak = epost_filter.bedom_mejl(conn, msg_nc)
        assert utslag == "KARANTAN" and orsak

        # 3. Massutskick via e-postlista (List-Id) -> KARANTAN
        _, msg_lista = _bygg_mejl(
            fran="rektor@skolan.se",
            till="alla@skolan.se",
            amne="Fredagsfika i personalrummet",
            extra={"List-Id": "<alla.skolan.se>"},
            message_id="<lista-1@skolan.se>",
        )
        assert epost_filter.bedom_mejl(conn, msg_lista)[0] == "KARANTAN"

        # 4. Lägg till ignoreringsregel för mottagare alla@skolan.se och ämne [Nextcloud] -> IGNORERA
        epost_filter.lagg_till_regel(conn, "mottagare", "alla@skolan.se")
        epost_filter.lagg_till_regel(conn, "amne", "[Nextcloud]")
        assert epost_filter.bedom_mejl(conn, msg_lista)[0] == "IGNORERA"
        _, msg_nc_amne = _bygg_mejl(fran="admin@skolan.se", amne="[Nextcloud] Systemnotis", message_id="<nc-2@skolan.se>")
        assert epost_filter.bedom_mejl(conn, msg_nc_amne)[0] == "IGNORERA"

        # 5. Simulera _imap_hamta med alla tre mejlen (ett vanligt, ett karantän, ett ignorerat).
        mejl_map = {
            "101": (b'101 (INTERNALDATE "16-Dec-2026 08:15:00 +0100" BODY[] {10})', raw_vanligt),
            "102": (b'102 (INTERNALDATE "16-Dec-2026 08:20:00 +0100" BODY[] {10})', raw_nc),
            "103": (b'103 (INTERNALDATE "16-Dec-2026 08:25:00 +0100" BODY[] {10})', msg_lista.as_bytes()),
        }
        markerade = []

        class FejkImap:
            def uid(self, cmd, *args):
                if cmd == "search":
                    return "OK", [b"101 102 103"]
                if cmd == "fetch":
                    uid, spec = args[0], args[1]
                    if "RFC822.SIZE" in spec:
                        return "OK", [f"{uid} (RFC822.SIZE 100)".encode()]
                    return "OK", [mejl_map[uid]]
                if cmd == "store":
                    markerade.append(args[0])
                    return "OK", [b""]
                raise AssertionError(cmd)

        senaste, nya = watch._imap_hamta(conn, store, FejkImap(), 100)
        assert senaste == 103
        assert nya == 1  # Bara det vanliga mejlet diariefördes!
        assert markerade == ["101", "102", "103"]
        # Bara 1 ny handling i diariet (inte 3).
        assert conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == fore_handlingar + 1
        # 1 mejl i karantän (Nextcloud-mejlet), med original INTERNALDATE.
        kar = epost_filter.hamta_karantan(conn)
        assert len(kar) == 1
        assert kar[0]["avsandare"] == "nextcloud@skolan.se"
        assert kar[0]["inkom_at"].startswith("2026-12-16T08:20:00")
        # 1 mejl hoppades över via ignoreringsregel.
        assert epost_filter.ignorerade_statistik(conn)["antal"] == 1
    finally:
        conn.close()


def test_ef3_ef4_idag_flode_slang_ignorera_ta_in_och_behorighet(env):
    """T1 + T3 + T4 + EF3 + EF4: ADMIN och SYSADMIN ser och sköter karantän + regler direkt på Idag;
    släng/ignorera ger inget diarienummer och inga personuppgifter i loggen; Ta in bevarar inkom_at;
    REVISOR, BESLUTSFATTARE, EHT, HUVUDMAN och oinloggad nekas."""
    from diarium import epost_filter
    from diarium.db import connect
    from diarium.store import get_store

    client, db = env
    conn = connect(db)
    store = get_store()
    try:
        raw1, msg1 = _bygg_mejl(
            fran="Nextcloud <nextcloud@skolan.se>",
            amne="Nytt konto för elev",
            text="Konto skapat i Nextcloud.",
            extra={"Auto-Submitted": "auto-generated"},
            message_id="<k1@skolan.se>",
        )
        raw2, msg2 = _bygg_mejl(
            fran="noreply@skolinspektionen.se",
            amne="Bekräftelse på inskickat ärende",
            text="Ert yttrande har tagits emot av Skolinspektionen.",
            extra={"Auto-Submitted": "auto-generated"},
            message_id="<k2@skolinspektionen.se>",
        )
        k1 = epost_filter.lagg_i_karantan(conn, store, raw1, msg1, "Automatiskt systemmejl", "2026-12-16T09:00:00+01:00")
        k2 = epost_filter.lagg_i_karantan(conn, store, raw2, msg2, "Automatisk avsändaradress", "2026-12-16T09:10:00+01:00")
        fore_handlingar = conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    finally:
        conn.close()

    # T3: Oinloggad nekas (401).
    assert client.post(f"/api/epost-filter/karantan/{k1}/slang").status_code == 401

    # T3: BESLUTSFATTARE, REVISOR, EHT och HUVUDMAN ser INTE kortet och får 403 på API:t.
    for roll in ("BESLUTSFATTARE", "REVISOR", "EHT", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.post(f"/api/epost-filter/karantan/{k1}/slang", headers=_h(client)).status_code == 403
        assert client.post("/api/epost-filter/regler", data={"typ": "avsandare", "varde": "x@y.se"}, headers=_h(client)).status_code == 403
        if roll in ("BESLUTSFATTARE", "REVISOR"):
            s = BeautifulSoup(client.get("/").text, "html.parser")
            assert s.select_one("#epost-karantan") is None, roll

    # T4: SYSADMIN ser kortet på Idag och kan lägga till en regel direkt.
    logga_in(client, "SYSADMIN")
    s_sys = BeautifulSoup(client.get("/").text, "html.parser")
    kort_sys = s_sys.select_one("#epost-karantan")
    assert kort_sys is not None and kort_sys.has_attr("open")
    assert "nextcloud@skolan.se" in kort_sys.get_text()
    assert "bortsorterade mejl att kontrollera" in s_sys.select_one("#att-gora").get_text()
    r_reg = client.post("/api/epost-filter/regler", data={"typ": "mottagare", "varde": "alla@skolan.se"}, headers=_h(client))
    assert r_reg.status_code in (200, 204), r_reg.text

    # T1 + T4: ADMIN slänger k1 + ignorerar avsändaren i ett klick, och tar in k2 i diariet.
    logga_in(client, "ADMIN")
    r_si = client.post(f"/api/epost-filter/karantan/{k1}/slang-ignorera", headers=_h(client))
    assert r_si.status_code in (200, 204), r_si.text

    r_in = client.post(f"/api/epost-filter/karantan/{k2}/ta-in", headers=_h(client))
    assert r_in.status_code in (200, 204), r_in.text

    conn = connect(db)
    try:
        # Karantänen är nu tom.
        assert epost_filter.hamta_karantan(conn) == []
        # Avsändaren nextcloud@skolan.se finns nu i ignoreringslistan tillsammans med alla@skolan.se.
        regler = {(r["typ"], r["varde"]) for r in epost_filter.regler(conn)}
        assert ("avsandare", "nextcloud@skolan.se") in regler
        assert ("mottagare", "alla@skolan.se") in regler
        # Bara k2 blev en handling i diariet (inte k1!), med ursprunglig inkom_at.
        assert conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == fore_handlingar + 1
        ny_h = conn.execute("SELECT inkom_at, avsandare FROM handling ORDER BY id DESC LIMIT 1").fetchone()
        assert ny_h["inkom_at"] == "2026-12-16T09:10:00+01:00"
        assert "skolinspektionen.se" in (ny_h["avsandare"] or "")
        # EF4: Inga e-postadresser eller ämnesrader från slängda mejl i audit_logg.
        loggar = conn.execute("SELECT fore, efter, orsak FROM audit_logg WHERE tabell = 'epost_karantan'").fetchall()
        assert len(loggar) >= 2
        samlat = json.dumps([dict(r) for r in loggar], ensure_ascii=False)
        assert "nextcloud@skolan.se" not in samlat and "Nytt konto för elev" not in samlat
    finally:
        conn.close()

    # När karantänen är tom är kortet på Idag ihopfällt (inte open), men reglerna syns fortfarande där.
    s_tom = BeautifulSoup(client.get("/").text, "html.parser")
    kort_tom = s_tom.select_one("#epost-karantan")
    assert kort_tom is not None and not kort_tom.has_attr("open")
    assert "nextcloud@skolan.se" in kort_tom.get_text()

    # Ta bort regeln igen via HTTP och kontrollera att den försvinner.
    r_del = client.post("/api/epost-filter/regler/ta-bort", data={"typ": "avsandare", "varde": "nextcloud@skolan.se"}, headers=_h(client))
    assert r_del.status_code in (200, 204), r_del.text
    s_efter = BeautifulSoup(client.get("/").text, "html.parser")
    assert "nextcloud@skolan.se" not in s_efter.select_one("#epost-karantan").get_text()


def test_ef1_list_id_regel_matchar_och_loggar_inte_vardet(env):
    """Mottagarregel för e-postlista matchar List-Id utan To/Cc, accepterar domänform och loggar inte adressen."""
    from diarium import epost_filter
    from diarium.db import connect

    _client, db = env
    msg = email.message.EmailMessage()
    msg["From"] = "rektor@skolan.se"
    msg["Subject"] = "Information till alla"
    msg["Message-ID"] = "<lista-bara@example.invalid>"
    msg["List-Id"] = "Alla <alla.skolan.se>"
    msg.set_content("Information.")
    bara_lista = email.message_from_bytes(msg.as_bytes(), policy=email.policy.default)

    conn = connect(db)
    try:
        epost_filter.lagg_till_regel(conn, "mottagare", "<alla.skolan.se>")
        assert any(r["typ"] == "mottagare" and r["varde"] == "alla.skolan.se"
                   for r in epost_filter.regler(conn))
        utslag, orsak = epost_filter.bedom_mejl(conn, bara_lista)
        assert utslag == "IGNORERA"
        assert "skolan.se" not in orsak and "alla" not in orsak, "matchat värde ska inte ut i loggen"

        # Samma List-Id matchar även om regeln sparades som e-postadressformen alla@skolan.se.
        assert epost_filter._lista_matchar("alla@skolan.se", "alla.skolan.se")
        assert epost_filter._lista_matchar("skolan.se", "alla.skolan.se")
        assert not epost_filter._lista_matchar("annan.se", "alla.skolan.se")
        epost_filter.ta_bort_regel(conn, "mottagare", "alla.skolan.se")
        epost_filter.lagg_till_regel(conn, "mottagare", "alla@skolan.se")
        assert epost_filter.bedom_mejl(conn, bara_lista)[0] == "IGNORERA"

        with pytest.raises(ValueError):
            epost_filter.normalisera_regel("mottagare", "inte en giltig adress")
    finally:
        conn.close()
