"""P7 (docs/plan/2026-12-22_granskning_design.md): styrelsens listor går snabbt med många ärenden, och ger exakt samma
tvättade rubriker som förut."""
import random
import sqlite3

from diarium import eht_anonym as E
from test_ui_flows import env  # noqa: F401

FORNAMN = ["Anna", "Bo", "Hans", "Max", "Anna-Karin", "Elin", "Åsa", "Lars", "Linda", "Klara", "My"]
EFTERNAMN = ["Berg", "Rask", "Lind", "von Essen", "Öberg", "Strands", "Al-Hassan", "Berg Lind"]
MALLAR = ["{0} knuffade {1}", "{0}s mobil", "KRÄNKNING {2}", "Samtal med {0}:s mamma", "Klass 7A: {1}", "0701234567{0}",
          "{0}/{1}", "({0}) {1}'s väska", "Bråk på rasten", "hans väska och klara besked", "{0}.{1}@skolan.se", "Elev {0}", ""]


def test_indexet_ger_samma_text_som_hela_kartan():
    slump = random.Random(7)
    register = {}
    for f in FORNAMN:
        for e in EFTERNAMN:
            for x in (f"{f} {e}", f, e, *e.replace("-", " ").split()):
                if len(x) >= 2 and x[:1].isupper():
                    register.setdefault(x, "[namn]")
    register["Förskola Ekorren"] = E.KLASS
    register = E._langst_forst(register)
    index = E.namnindex(register)
    bytta = 0
    for _ in range(4000):
        a, b = (f"{slump.choice(FORNAMN)} {slump.choice(EFTERNAMN)}" if slump.random() < .6 else slump.choice(FORNAMN + EFTERNAMN)
                for _ in range(2))
        text = slump.choice(MALLAR).format(a, b, a.upper()) + slump.choice(["", " i Förskola Ekorren", " och " + b.lower()])
        egna = {slump.choice(FORNAMN): "Elev A", slump.choice(EFTERNAMN): "Elev B"} if slump.random() < .5 else {}
        hela = E.tvatta(text, E._langst_forst({**register, **egna}))
        assert E.tvatta(text, E._langst_forst({**E._kan_finnas(E._ord_i(text), register, index), **egna})) == hela, text
        bytta += hela != text
    assert bytta > 2000, "testet ska byta namn på riktigt"


def test_listan_ger_samma_rubriker_som_en_tvatt_i_taget(env):
    """Hela listan, med elevernas namn i rubrikerna, mot den långsamma vägen: ärendets egen karta och hela registret."""
    _, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    from diarium.service import arende_skapa
    personer = c.execute("SELECT id, namn FROM person WHERE typ = 'ELEV' ORDER BY id LIMIT 8").fetchall()
    assert len(personer) > 3
    for i, p in enumerate(personer):  # varannan rubrik har ärendets egen elev, varannan en annan elev
        namn = personer[i - i % 2]["namn"]
        aid = arende_skapa(c, f"Samtal med {namn}s klass 7A", typ="KRANKNING")
        c.execute("INSERT INTO arende_deltagare (arende_id, roll, namn, person_id, tillagd_at) VALUES (?, 'ELEV', ?, ?, '2026-12-22')",
                  (aid, p["namn"], p["id"]))
    c.commit()
    klara, ovriga = E.lista(c, alias=True)
    assert ovriga and any("Elev A" in o["rubrik"] for o in ovriga) and any("[namn]" in o["rubrik"] for o in ovriga)
    register = E.pseudonymer(c, 0)
    for o in ovriga:
        rubrik = c.execute("SELECT rubrik FROM arende WHERE id = ?", (o["id"],)).fetchone()[0]
        langsam = E.tvatta(rubrik, E._langst_forst({**register, **E._deltagar_karta(c, o["id"])}))
        assert o["rubrik"] == E.visa_rubrik(langsam)
    c.close()
