"""handlangningstid: p90 ska vara 90:e percentilen, inte största värdet (fynd 6, 2026-12-16)."""
from diarium import statistik


def test_p90_ar_nionde_av_tio(monkeypatch):
    rader = [{"mottagen_at": "2026-01-01T00:00:00+01:00",
              "klar": f"2026-01-{i + 1:02d}T00:00:00+01:00"} for i in range(1, 11)]
    monkeypatch.setattr(statistik, "_begaranden", lambda conn, fran, till: rader)
    assert statistik.handlangningstid(None, "2026-01-01", "2026-01-31")["p90"] == 9
