"""Gate (senior): en makulerad felregistrering går att hitta i Sök, med numret, beskrivningen och etiketten Makulerad.
Filens text går inte att söka fram. Gallrade handlingar visas fortfarande inte (användaren 2026-10-02)."""
import sqlite3

from test_makulera import _h, _ny
from test_ui_flows import env, logga_in  # noqa: F401


def test_makulerad_syns_i_sok_men_inte_innehallet(env, tmp_path, monkeypatch):
    client, db = env
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(tmp_path / "j.jsonl"))
    logga_in(client, "ADMIN")
    hid = _ny(client, "Hemligt innehåll om giraffhuset").json()["nya"][0]
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET beskrivning = 'Protokoll om zebrapassagen' WHERE id = ?", (hid,))
    assert f'href="/handlingar/{hid}"' in client.get("/sok", params={"q": "giraffhuset"}).text, "före makulering hittas texten"
    r = client.post(f"/api/handlingar/{hid}/makulera", data={"skal": "TEST", "text": "Provregistrering i testet."},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    sida = client.get("/sok", params={"q": "zebrapassagen"}).text
    assert f'href="/handlingar/{hid}"' in sida and ">Makulerad<" in sida, "beskrivningen och numret hittas, märkt Makulerad"
    assert sida.count(">Makulerad<") == 1, "etiketten visas en gång"
    assert f'href="/handlingar/{hid}"' not in client.get("/sok", params={"q": "giraffhuset"}).text, "filens text är borta"
    assert f'href="/handlingar/{hid}"' in client.get("/sok", params={"q": str(hid)}).text, "numret hittas"
    with c:
        c.execute("UPDATE handling SET gallrad_at = '2026-10-02T00:00:00', makulerad_at = NULL WHERE id = ?", (hid,))
    assert f'href="/handlingar/{hid}"' not in client.get("/sok", params={"q": "zebrapassagen"}).text, "gallrad visas inte"
