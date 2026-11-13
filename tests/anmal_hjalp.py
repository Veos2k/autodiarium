"""Anmälan i två steg i testerna (användaren 2026-11-01): /anmal sparar ett utkast och mejlar en länk; anmälan blir en
handling först när anmälaren skickar från länken (eht_utkast). skicka_anmalan gör båda stegen över HTTP och fångar
länken ur mejlet. Andra mejl går vidare till det som eht._mejla är i testet."""
import re


def skicka_anmalan(client, data, andra=None):
    """POST /anmal, sedan POST till länken i mejlet med samma fält (och andra: ändringar, person_id). Returnerar svaret
    på det sista steget, eller på /anmal om det inte gick (400, 503)."""
    from diarium import eht
    from diarium.eht_utkast import BEKRAFTA_AMNE
    orig, lankar = eht._mejla, []

    def fang(till, amne, text, *a, **k):
        if amne == BEKRAFTA_AMNE:
            lankar.append(re.search(r"/anmal/bekrafta/[\w-]+", text).group(0))
            return None
        return orig(till, amne, text, *a, **k)
    eht._mejla = fang
    try:
        r = client.post("/anmal", data=data)
        # I demon utan e-postserver står länken på sidan i stället för i mejlet (S6, docs/plan/2026-11-13_sex_beslut.md).
        m = re.search(r'id="anmal-demo-lank" href="(/anmal/bekrafta/[\w-]+)"', r.text) if r.status_code == 200 else None
        if m and not lankar:
            lankar.append(m.group(1))
        if r.status_code != 200 or not lankar:
            return r
        return client.post(lankar[-1], data={**data, **(andra or {})})
    finally:
        eht._mejla = orig


def bekrafta_lank(client, data):
    """Bara första steget: returnerar (svaret, länken ur mejlet)."""
    from diarium import eht
    from diarium.eht_utkast import BEKRAFTA_AMNE
    orig, lankar = eht._mejla, []

    def fang(till, amne, text, *a, **k):
        if amne == BEKRAFTA_AMNE:
            lankar.append((till, re.search(r"/anmal/bekrafta/[\w-]+", text).group(0), text))
            return None
        return orig(till, amne, text, *a, **k)
    eht._mejla = fang
    try:
        r = client.post("/anmal", data=data)
    finally:
        eht._mejla = orig
    return r, (lankar[-1] if lankar else None)


def falsk_post(monkeypatch):
    """E-posten i testerna: epost.skicka lyckas och sparar (till, amne, text). Utan e-post kan ingen anmälan skickas
    (länken måste fram), så testerna av /anmal behöver den. Ett test kan lägga sin egen falska skicka över den här."""
    mejl = []
    monkeypatch.setattr("diarium.epost.installd", lambda: True)
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, avsandare=None: mejl.append((till, amne, text)))
    return mejl
