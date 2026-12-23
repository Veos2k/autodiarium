"""Elevärendena som väntar på någon, ett kort per ärende. Samma kort på /eht och i fliken Elevärenden & personal på Idag
(beslut av användaren 2026-12-22, NS9 i docs/plan/2026-12-22_granskning_design.md: Idag blandade en länk och en tabell)."""

from . import eht_mallar as M


def grupper(conn, user, dag_kvar):
    """Korten: det personen har att göra, och det hen ansvarar för. Ett ärende där allt är gjort står först (avsluta).
    dag_kvar gör en bricka av en dag."""
    from . import semesterlage
    from .eht import att_anmala_huvudman
    from .service import ELEVARENDE_TYPER, huvudman_ord, uppgift_vantar_pa
    ersatter = {e["id"]: e["namn"] for e in semesterlage.ersatter_lista(conn, user["id"])}
    mina = (user["id"], *ersatter)
    ph, typer = ",".join("?" * len(mina)), ",".join("?" * len(ELEVARENDE_TYPER))
    arende = ("a.id, a.arende_nr, a.rubrik, a.typ, a.tilldelad_id, "
              "a.oppnad_at, (SELECT COUNT(*) FROM arende_uppgift x WHERE x.arende_id = a.id) AS alla, "
              "(SELECT COUNT(*) FROM arende_uppgift x WHERE x.arende_id = a.id AND x.klar_at IS NOT NULL) AS klara")
    ut = {}

    def kort(r):
        return ut.setdefault(r["id"], {**{k: r[k] for k in ("id", "arende_nr", "rubrik", "typ", "tilldelad_id", "oppnad_at", "alla", "klara")},
                                       "uppgifter": [], "uppgift_id": [], "elever": []})

    for u in conn.execute(
            f"SELECT u.id AS uid, u.text, u.tidsmal_at, u.mall, u.ansvarig, {arende} FROM arende_uppgift u "
            f"JOIN arende a ON a.id = u.arende_id WHERE u.ansvarig IN ({ph}) AND u.klar_at IS NULL "
            # Huvudmans begäran besvaras också i ett avslutat ärende (G46).
            f"AND (a.status = 'OPPEN' OR u.mall = 'SVAR_HUVUDMAN') AND a.typ IN ({typer}) ORDER BY u.tidsmal_at, u.id", (*mina, *ELEVARENDE_TYPER)):
        sort, sort_text, titel, forklaring = M.uppgift_rad(huvudman_ord(u["text"]), u["mall"])
        # Rektorn läser anmälan till huvudman i ärendets ruta innan den skickas (beslut av användaren 2026-12-16).
        lank = (f"/eht/arenden/{u['id']}#huvudman-ruta" if u["mall"] == "ANMAL_HUVUDMAN" and user["roll"] == "BESLUTSFATTARE"
                else f"/eht/arenden/{u['id']}/uppgifter/{u['uid']}" if u["mall"] else f"/eht/arenden/{u['id']}#uppgifter")
        kort(u)["uppgifter"].append({
            "id": u["uid"], "mall": u["mall"], "sort": sort, "sort_text": sort_text, "titel": titel, "forklaring": forklaring,
            "kvar": dag_kvar(u["tidsmal_at"]), "lank": lank, "ersatter": ersatter.get(u["ansvarig"])})
    # Bara det som går att göra nu (D2): ett steg som väntar på ett tidigare räknas som "kvar efter detta". Det som är
    # försenat eller ska göras i dag visas alltid.
    for g in ut.values():
        g["uppgift_id"] = [v["id"] for v in g["uppgifter"]]
        nu = [v for v in g["uppgifter"] if (v["kvar"] and v["kvar"]["niva"] in ("fel", "idag"))
              or not uppgift_vantar_pa(conn, g["id"], v["id"])] or g["uppgifter"][:1]
        g["kvar_efter"], g["uppgifter"] = len(g["uppgifter"]) - len(nu), nu
    # Ett ärende personen ansvarar för står här också utan någon egen uppgift (användaren 2026-11-02).
    for r in conn.execute(f"SELECT {arende} FROM arende a WHERE a.tilldelad_id IN ({ph}) AND a.status = 'OPPEN' "
                          f"AND a.typ IN ({typer}) ORDER BY a.id", (*mina, *ELEVARENDE_TYPER)):
        kort(r)
    # Alla uppgifter är gjorda: kvar är att avsluta, med ett förslag till texten (användaren 2026-11-02).
    for g in ut.values():
        if not g["uppgifter"] and g["alla"] and g["klara"] == g["alla"]:
            g["avsluta"] = True
            g["forslag"] = M.sammanfattning([dict(r) for r in conn.execute(
                "SELECT mall, data FROM arende_uppgift WHERE arende_id = ? ORDER BY id", (g["id"],))])[:500]
    if user["roll"] == "BESLUTSFATTARE":
        # Anmälan till huvudman får varje rektor göra, också innan någon har tagit ärendet och steget finns.
        for h in att_anmala_huvudman(conn):
            g = kort(conn.execute(f"SELECT {arende} FROM arende a WHERE a.id = ?", (h["arende_id"],)).fetchone())
            if not any((v["mall"] or "").startswith("ANMAL_HUVUDMAN") for v in g["uppgifter"]):
                sort, sort_text = M.SORT["ANMAL_HUVUDMAN"]
                g["uppgifter"].insert(0, {"id": None, "mall": "ANMAL_HUVUDMAN", "sort": sort, "sort_text": sort_text,
                                          "titel": "Anmäl till huvudman", "forklaring": h["sort"], "kvar": dag_kvar(h["tidsmal_at"]),
                                          "lank": h["lank"], "ersatter": None})
                g.pop("avsluta", None)
    lagg_till_elever(conn, ut.values())
    return sorted(ut.values(), key=lambda g: not g.get("avsluta"))


def lagg_till_elever(conn, kort):
    """Eleverna som ärendet gäller, med klass."""
    from .skolregister import klass_da
    per_id = {g["id"]: g for g in kort}
    for r in conn.execute(
            "SELECT d.arende_id, d.namn, d.enhet AS klass, a.oppnad_at FROM arende_deltagare d "
            "JOIN arende a ON a.id = d.arende_id WHERE d.roll = 'ELEV' AND COALESCE(d.del_roll, 'UTSATT') IN ('UTSATT', 'MED') "
            f"AND d.arende_id IN ({','.join('?' * len(per_id))}) ORDER BY d.id", list(per_id)):
        per_id[r["arende_id"]].setdefault("elever", []).append({"namn": r["namn"], "klass": klass_da(r["klass"], r["oppnad_at"])})


def for_idag(conn, user, punkter, dag_kvar):
    """Fliken Elevärenden & personal på Idag: (kort, övriga rader). punkter är raderna med fasen eht ur guide.att_gora. Ett
    ärende som ingen har tagit får knappen Jag tar ärendet. En punkt utan kort blir en egen rad, så att inget försvinner."""
    from . import semesterlage
    if user["roll"] != "BESLUTSFATTARE" or semesterlage.aktiv_ersattare(conn, user["id"]):
        return [], punkter
    kort = grupper(conn, user, dag_kvar)
    per_id, med = {g["id"]: g for g in kort}, {i for g in kort for i in g["uppgift_id"]}
    nya, rader = [], []
    for p in punkter:
        sort, nr = p["id"][:1], p["id"][1:]
        if sort == "a" and nr.isdigit():
            if int(nr) not in per_id:
                r = conn.execute("SELECT id, arende_nr, rubrik, typ, tilldelad_id, oppnad_at FROM arende WHERE id = ?", (int(nr),)).fetchone()
                per_id[r["id"]] = {**dict(r), "uppgifter": [], "elever": []}
                nya.append(per_id[r["id"]])
            per_id[int(nr)]["tid"] = p["tid"]
        elif not (sort == "u" and nr.isdigit() and int(nr) in med) and not p["id"].startswith("huvudman"):
            rader.append(p)
    lagg_till_elever(conn, nya)
    kort += nya
    for g in kort:
        g["ta"] = g["tilldelad_id"] is None
        nivaer = [v["kvar"]["niva"] for v in g["uppgifter"] if v["kvar"]]
        g["sen"] = "fel" in nivaer or "idag" in nivaer or (g["ta"] and (g.get("tid") or "").startswith(("Försenad", "Senast")))
    return sorted(kort, key=lambda g: not g["sen"]), rader


def antal(kort, rader):
    """Hur många saker fliken visar: raderna i korten, eller kortet självt när det inte har någon rad."""
    return sum(max(1, len(g["uppgifter"])) for g in kort) + len(rader)
