"""Lämna in i testerna. Porten (P1–P5, docs/plan/2026-11-19_porten.md): personen bekräftar sin e-postadress med en länk
och kommer sedan direkt till sidan där hen kontrollerar och skickar. porten() gör det över HTTP och fångar länken ur
mejlet. skicka_anmalan gör hela anmälan över HTTP. Andra mejl går vidare till det som eht._mejla är i testet.
Ändrat medvetet (2026-11-19, P5): förut kom en länk i ett mejl för varje anmälan; nu bekräftar porten adressen en gång."""
import re


def porten(client, epost="lisa.larare@skolan.se"):
    """Bekräfta adressen i porten, som personen gör det: adressen, länken i mejlet och knappen. Är klienten redan inne
    med samma adress händer inget; med en annan adress byter den först."""
    from diarium import porten as p
    if getattr(client, "_porten", None) == epost.lower() and "lamna_in" in client.cookies:
        return None
    if "lamna_in" in client.cookies:
        client.post("/lamna-in/byt")
    orig, lankar = p._mejla, []

    def fang(till, amne, text):
        lankar.append(re.search(r"/lamna-in/oppna/[\w-]+", text).group(0))
    p._mejla = fang
    try:
        r = client.post("/lamna-in/porten", data={"epost": epost})
    finally:
        p._mejla = orig
    if not lankar:  # demon utan e-postserver (S6): länken står på sidan i stället, som för personen
        a = re.search(r'id="porten-demo-lank" href="(/lamna-in/oppna/[\w-]+)"', r.text) or re.search(
            r'href="(/lamna-in/oppna/[\w-]+)"[^>]*id="porten-demo-lank"', r.text)
        lankar = [a.group(1)] if a else []
    assert r.status_code == 200 and lankar, (r.status_code, r.text[:300])
    r = client.post(lankar[-1], follow_redirects=False)
    assert r.status_code == 303, r.status_code
    client._porten = epost.lower()
    return r


def skicka_anmalan(client, data, andra=None):
    """Porten med anmälarens adress, POST /anmal och sedan POST till sidan där anmälaren kontrollerar och skickar,
    med samma fält (och andra: ändringar, person_id). Returnerar svaret på det sista steget, eller på /anmal om det
    inte gick (400, 503)."""
    r, lank = bekrafta_lank(client, data)
    if not lank:
        return r
    return client.post(lank[1], data={**data, **(andra or {})})


def bekrafta_lank(client, data):
    """Bara första steget: returnerar (svaret, (adressen, sidan där anmälaren skickar, "")), eller (svaret, None)."""
    if data.get("epost"):
        porten(client, data["epost"])
    r = client.post("/anmal", data=data, follow_redirects=False)
    if r.status_code != 303:
        return r, None
    return r, (client._porten, r.headers["location"], "")


def falsk_post(monkeypatch):
    """E-posten i testerna: epost.skicka lyckas och sparar (till, amne, text). Ett test kan lägga sin egen falska skicka
    över den här."""
    mejl = []
    monkeypatch.setattr("diarium.epost.installd", lambda: True)
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, avsandare=None: mejl.append((till, amne, text)))
    return mejl
