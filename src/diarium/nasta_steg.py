"""Rutan Gör det här nu, överst på ett ärende: en sak i taget, med knappen bredvid texten (NS1-NS6 i
docs/plan/2026-12-22_granskning_design.md). Fasta texter och uppgifter ur diariet, ingen AI.

Den som öppnar ärendet från Idag ska inte behöva leta efter vad som är försenat eller vilken knapp som gäller."""
from datetime import date

_MANADER = ("januari februari mars april maj juni juli augusti september oktober november december").split()
FOREMAL = ("FOREMAL_VH", "FOREMAL_ATERLAMNA", "FOREMAL_POLIS")

# mall: (frågan, vad man gör om svaret är nej, knappen). {i_tid} blir "i dag" när det är bråttom, annars "i tid".
_TEXTER = {
    "FOREMAL_VH": ("Vet vårdnadshavaren att föremålet är omhändertaget?",
                   "Om nej: ring vårdnadshavaren {i_tid}.", "Ja, vårdnadshavaren vet"),
    "FOREMAL_ATERLAMNA": ("Har föremålet lämnats tillbaka?",
                          "Om nej: se till att det lämnas tillbaka {i_tid}.", "Ja, det är tillbaka"),
    "FOREMAL_POLIS": ("Ska föremålet anmälas till polisen?",
                      "Misstänkt narkotika, kniv eller vapen ska du skyndsamt anmäla (5 kap. 23 § skollagen).",
                      "Ja, jag har prövat det"),
}
# Bara hur man gör: frågan är uppgiftens egen text.
_HUR = {
    "SKOLA_BEKRAFTA": "Skriv eller ring till den som klagade och säg att klagomålet har kommit in. "
                      "Läs handlingen: där står vem det är, om hen har lämnat sitt namn.",
    "SKOLA_SVARA": "Ta reda på vad som har hänt. Svara sedan den som klagade, och lägg in svaret i ärendet.",
    "IMY_72H": "Anmäl på imy.se, eller skriv i ärendet varför det inte behövs. Klicka sedan på det som stämmer.",
}
_TEXTER["FOREMAL_ESKALERAD"] = _TEXTER["FOREMAL_ATERLAMNA"]

# Raden på Idag säger vad som ska göras, inte bara vilket ärende det gäller.
IDAG = {
    "FOREMAL_VH": "se till att vårdnadshavaren vet att föremålet är omhändertaget",
    "FOREMAL_ATERLAMNA": "se till att det omhändertagna föremålet lämnas tillbaka",
    "FOREMAL_ESKALERAD": "se till att det omhändertagna föremålet lämnas tillbaka",
    "FOREMAL_POLIS": "pröva om föremålet ska anmälas till polisen",
}


def _dag(varde):
    try:
        return date.fromisoformat(str(varde)[:10])
    except ValueError:
        return None


def tid_text(varde, idag):
    """(text, försenat) med datumet i ord: "Försenad 2 arbetsdagar" sa inte vad som var försenat."""
    d = _dag(varde)
    if d is None:
        return "", False
    if d == idag:
        return "Det ska vara klart i dag.", False
    dag = f"{d.day} {_MANADER[d.month - 1]}"
    return (f"Det skulle ha varit klart {dag}.", True) if d < idag else (f"Det ska vara klart senast {dag}.", False)


def _nyss(uppgifter, mina, idag):
    """Det användaren själv senast markerade som gjort i dag, så att ett felklick går att ångra i rutan (NS7)."""
    from .service import uppgift_kan_angras
    # Den lyfta uppgiften blir klar i samma klick som återlämnandet: ångra det senare ångrar båda.
    val = [u for u in uppgifter if uppgift_kan_angras(u) and u["klar_av"] in mina and _dag(u["klar_at"]) == idag
           and u["mall"] != "FOREMAL_ESKALERAD"]
    if not val:
        return None
    u = max(val, key=lambda x: x["klar_at"])
    # Frågan står med: bara svaret lästes som ett svar på frågan ovanför (användaren 2026-12-22).
    if u["mall"] in _TEXTER:
        fraga, _, svar = _TEXTER[u["mall"]]
        return {"id": u["id"], "etikett": "Förra frågan", "text": fraga, "svar": f"Du svarade: {svar}."}
    return {"id": u["id"], "etikett": "Förra uppgiften", "text": u["text"], "svar": "Du markerade den som gjord."}


def nasta_steg(conn, user, arende_id, now=None):
    """Som _nasta, med det användaren nyss gjorde (nyss) så att det går att ångra."""
    ut = _nasta(conn, user, arende_id, now)
    if ut and ut["lage"] != "klar":
        from .service import stockholm_now, uppgift_lista
        ut["nyss"] = _nyss(uppgift_lista(conn, arende_id), {user["id"]}, (now or stockholm_now()).date())
    return ut


def _nasta(conn, user, arende_id, now=None):
    """Det användaren ska göra nu i ärendet, eller None. Elevärenden, begäranden, radering och klagomål till huvudmannen
    har egna steg på sina sidor."""
    from . import klagomal, semesterlage
    from .eht_mallar import bara_rektorn
    from .service import (BEGARAN_TYPER, ELEVARENDE_TYPER, arende_faser, stockholm_now, uppgift_lista, uppgift_vantar_pa)
    if (user or {}).get("roll") not in ("ADMIN", "BESLUTSFATTARE"):
        return None
    a = conn.execute("SELECT typ, status, tilldelad_id, tidsmal_at FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not a or a["typ"] in (*ELEVARENDE_TYPER, *BEGARAN_TYPER, "GDPR_RADERING", klagomal.TYP):
        return None
    idag = (now or stockholm_now()).date()
    mina = {user["id"]} | {e["id"] for e in semesterlage.ersatter_lista(conn, user["id"], idag)}
    ansvarar = a["tilldelad_id"] in mina
    if a["status"] == "AVSLUTAD":
        return {"lage": "klar"} if ansvarar else None
    oppna = [u for u in uppgift_lista(conn, arende_id) if not u["klar_at"]]
    egna = [u for u in oppna if u["ansvarig"] in mina]
    if not oppna:
        if not ansvarar:
            return None
        tid, sen = tid_text(a["tidsmal_at"], idag)
        fas = arende_faser(conn, [arende_id])[arende_id]
        if fas == 1:
            return {"lage": "tomt", "fraga": "Lägg in det som hör till ärendet", "tid": tid, "sen": sen,
                    "gor": "Ärendet är tomt. Lägg till en fil eller en anteckning."}
        return {"lage": "avsluta", "tid": tid, "sen": sen,
                "fraga": "Allt är gjort. Avsluta ärendet" if fas == 3 else "Är allt klart i ärendet?",
                "gor": "" if fas == 3 else "Om nej: lägg till det som saknas längre ner på sidan."}
    lyft = any(u["mall"] == "FOREMAL_ESKALERAD" for u in egna)
    if lyft:  # rektorn tar över lärarens två frågor; den lyfta uppgiften blir klar med dem (service.uppgift_klar)
        val = [u for u in oppna if u["mall"] in FOREMAL] or egna
    elif egna:
        val = egna
    elif ansvarar:
        val = [u for u in oppna if u["eskalerad_at"] or ((d := _dag(u["tidsmal_at"])) and d <= idag)]
    else:
        return None
    namn = {r[0]: r[1] for r in conn.execute("SELECT id, namn FROM anvandare")}
    vem = lambda u: u["ansvarig_namn"] or u["ansvarig_epost"] or namn.get(u["ansvarig"]) or ""  # noqa: E731
    u = next((x for x in val if not bara_rektorn(x["mall"], user) and not uppgift_vantar_pa(conn, arende_id, x["id"])), None)
    if u is None:
        u = (val or oppna)[0]
        return {"lage": "vanta", "vem": vem(u), "text": u["text"], "tid": tid_text(u["tidsmal_at"], idag)[0]}
    tid, sen = tid_text(u["tidsmal_at"], idag)
    annan = "" if u["ansvarig"] in mina else vem(u)
    if u["mall"] in _TEXTER:
        fraga, gor, knapp = _TEXTER[u["mall"]]
        brattom = sen or _dag(u["tidsmal_at"]) == idag
        gor = (f"Fråga {annan}. " if annan else "") + gor.format(i_tid="i dag" if brattom else "i tid")
    elif annan:
        fraga, gor, knapp = u["text"], f"{annan} skulle göra det. Fråga om det är gjort.", "Ja, det är gjort"
    else:
        fraga, gor, knapp = u["text"], u["instruktion"] or _HUR.get(u["mall"]) or "", "Markera som gjord"
        if u["mall"] != "IMY_72H":
            gor = (gor.rstrip(". ") + ". " if gor else "") + "Klicka på knappen när du har gjort det."
    kvar = len([x for x in oppna if x["id"] != u["id"] and not (lyft and x["mall"] == "FOREMAL_ESKALERAD")])
    return {"lage": "uppgift", "uppgift": u["id"], "mall": u["mall"], "fraga": fraga, "gor": gor, "knapp": knapp,
            "tid": tid, "sen": sen, "kvar": kvar, "ansvarar": ansvarar}
