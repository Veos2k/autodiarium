"""Tester för juridiska rättelser i mallar, styrdokument, IHP, wiki och E-ARK-export (PR #10)."""
import json
import os
import sqlite3
from pathlib import Path

from lxml import etree

from test_ui_flows import env  # noqa: F401


def test_besvarshanvisning_och_delegationsordning_och_pub_avtal():
    """Besvärshänvisning ska ange 3 § FPL, delegationsordning ska inte delegera driftbeslut till DSO,
    PUB-avtal ska täcka artikel 28.3/28.4, och wiki/mallar ska inte ha tomma frågor eller motsägelser."""
    root = Path(__file__).resolve().parent.parent / "src" / "diarium" / "content"

    besvar = (root / "mallar" / "besvarshanvisning.md").read_text(encoding="utf-8")
    assert "förvaltningsprocesslagen" in besvar
    assert "behöver inte uppge ditt namn" not in besvar

    avgift = (root / "mallar" / "beslut_avgift.md").read_text(encoding="utf-8")
    assert "Om och hur ett avgiftsbeslut kan överklagas." not in avgift
    # Ändrat (2026-12-03, regel T2): enligt 4 § förordning (2026:1760) överklagas ett särskilt beslut
    # om avgift till Skatteverket (inte kammarrätten via {{besvarshanvisning}}), och Skatteverkets
    # beslut får inte överklagas.
    assert "{{besvarshanvisning}}" not in avgift and "kammarrätt" not in avgift.lower()
    assert "Skatteverket" in avgift and "2026:1760" in avgift and "får inte överklagas" in avgift

    forbehall = (root / "mallar" / "beslut_utlamnande_forbehall.md").read_text(encoding="utf-8")
    for krav in ("10 kap. 14 §", "13 kap. 5 §", "20 kap. 3 § brottsbalken", "{{forbehall}}", "{{besvarshanvisning}}"):
        assert krav in forbehall, krav

    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    assert "GNU General Public License v3.0" in readme
    assert "all rights are reserved" not in readme.lower() and "no licence" not in readme.lower()

    deleg = (root / "dokument" / "delegationsordning.md").read_text(encoding="utf-8")
    assert "| Svar på GDPR-begäran | Dataskyddsombudet |" not in deleg
    assert "| Anmälan av personuppgiftsincident till IMY | Dataskyddsombudet |" not in deleg

    pub = (root / "dokument" / "personuppgiftsbitradesavtal.md").read_text(encoding="utf-8")
    for krav in ("artikel 28.4", "artikel 28.3 f", "artikel 28.3 sista stycket", "kapitel V"):
        assert krav in pub, krav

    gdpr = (root / "wiki" / "gdpr.md").read_text(encoding="utf-8")
    assert "en månad" in gdpr and "samma tidsmål" not in gdpr
    assert "servern har ingen utgående trafik" not in gdpr

    osl6 = (root / "wiki" / "osl-6.md").read_text(encoding="utf-8")
    efter_fraga = osl6.split("**Kan ett beslut om avgift överklagas?**", 1)[1].strip()
    assert len(efter_fraga) > 40 and "Skatteverket" in efter_fraga and "2026:1760" in efter_fraga


def test_ihp_handlingstyper_korrekt_sekretess_for_hr():
    """Offentliga personalhandlingar (anställningsavtal, löneuppgifter, lärarlegitimation, anteckning om belastningsutdrag)
    ska inte vara schablonmärkta med 39 kap. 2 § OSL."""
    p = Path(__file__).resolve().parent.parent / "src" / "diarium" / "content" / "ihp_handlingstyper.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    hr = {x["namn"]: x for x in data["3.4"]}
    for namn in ("Anställningsavtal", "Löneuppgifter", "Kopia av lärarlegitimation",
                 "Anteckning om uppvisat utdrag ur belastningsregistret"):
        assert hr[namn]["sekretess"] == "", (namn, hr[namn]["sekretess"])


def test_earkiv_och_forteckning_utesluter_fore_2027_och_beraknar_disposable(env, tmp_path):
    """E-ARK SIP och arkivförteckningen ska utesluta FORE_2027/EJ_ALLMAN; disposable ska bli false när allt ska bevaras."""
    from diarium import earkiv, styrdokument
    from diarium.db import connect

    _, db = env
    c = sqlite3.connect(db)
    pkod = c.execute("SELECT kod FROM process ORDER BY kod LIMIT 1").fetchone()[0]
    with c:
        c.execute(
            "INSERT INTO handling (lopnr, riktning, beskrivning, inkom_at, process_kod, allman_status) "
            "VALUES (9950, 'INKOMMEN', 'Före 2027 handling', '2026-05-01T10:00:00Z', ?, 'FORE_2027')",
            (pkod,),
        )
        # Sätt bevaras_till = NULL på alla handlingar för att verifiera disposable="false"
        c.execute("UPDATE handling SET bevaras_till = NULL")
    c.close()

    paket = earkiv.skapa_sip(db, os.environ["DIARIUM_STORE"], str(tmp_path / "sip"))
    erms = (Path(paket) / "representations" / "rep_1" / "data" / "ERMS.xml").read_text(encoding="utf-8")
    assert "Före 2027 handling" not in erms

    ap = etree.parse(str(Path(paket) / "documentation" / "additionalPackageInfo.xml"))
    disp = ap.xpath("//*[local-name()='disposal']")[0]
    assert disp.get("disposable") == "false"

    conn = connect(db)
    try:
        antal_allman = conn.execute(
            "SELECT COUNT(*) FROM handling WHERE process_kod = ? AND gallrad_at IS NULL "
            "AND makulerad_at IS NULL AND COALESCE(allman_status, 'ALLMAN') NOT IN ('EJ_ALLMAN', 'FORE_2027')",
            (pkod,),
        ).fetchone()[0]
        fort = styrdokument._forteckning(conn)
        rad = next(r for r in fort.splitlines() if r.startswith(f"| {pkod} |"))
        assert f"| {antal_allman} |" in rad
    finally:
        conn.close()
