"""Tester för standarddokumentet Beslut om avgifter för kopior och nyinstallationsstandard (2026-11-23)."""
from diarium.db import connect
from diarium import service, styrdokument as sd


def test_nyinstallation_har_statens_och_kommunernas_avgift_och_standardforslag(tmp_path):
    """En ny databas får statens/kommunernas avgift som standard och beslut_avgifter följer alltid den taxan."""
    db_path = str(tmp_path / "ny.db")
    conn = connect(db_path)
    try:
        satta = {
            r[0]: r[1]
            for r in conn.execute("SELECT nyckel, varde FROM installning WHERE nyckel IN ('avgift_fri_sidor', 'avgift_grund_kr', 'avgift_kopia_kr_per_sida')")
        }
        assert satta == service.STATENS_AVGIFTER

        # Standardförslaget för Beslut om avgifter för kopior speglar automatiskt kommuner och statliga myndigheter
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_namn', 'Nyskolan AB')")
        conn.commit()
        text = sd.mall_text(conn, "beslut_avgifter")
        assert "{{" not in text and "}}" not in text
        assert "kommuner och statliga myndigheter" in text
        assert "avgiftsförordningen (1992:191)" in text
        assert "utan nytt styrelsebeslut" in text
        assert "Upp till 9 sidor är gratis. 10 sidor kostar 50 kr, och varje sida därutöver 2 kr" in text
    finally:
        conn.close()
