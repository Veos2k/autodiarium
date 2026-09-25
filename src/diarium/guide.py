"""Guiden och listan Att göra. Allt här är fasta texter och uppgifter ur diariet: inget kommer från AI-modellen,
så guiden visar aldrig fel väg och ger aldrig juridiska råd. Modellen används bara när personen skriver en fråga.
"""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

# Arbetets faser. Samma färg och samma namn överallt (Idag, Skapa, Begäran, Beslut, Så arbetar vi, guiden).
FASER = {"in": "Ta emot", "samla": "Samla", "prova": "Pröva och besluta", "skicka": "Skicka", "klar": "Klart"}
LAGEN = ("PA", "AV")


def _tid(b, now):
    """Försenad, Snart eller I tid, för en begäran."""
    try:
        tm, mt = datetime.fromisoformat(b["tidsmal_at"]), datetime.fromisoformat(b["mottagen_at"])
        if tm.tzinfo is None:
            tm, mt = tm.replace(tzinfo=ZoneInfo("Europe/Stockholm")), mt.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
        andel = (now - mt).total_seconds() / max((tm - mt).total_seconds(), 1)
    except (TypeError, ValueError):
        return "", 1
    return ("Försenad", 0) if andel >= 1 else (("Snart", 1) if andel >= .5 else ("I tid", 2))


def att_gora(conn, user, now=None):
    """Det personen ska göra nu, i ordning: det som är försenat först. Varje punkt har ett id som guiden bockar av
    när punkten försvinner ur listan, en fas, en text och en länk."""
    from .service import stockholm_now
    from .delegation import kan_besluta
    now = now or stockholm_now()
    roll, uid = user["roll"], user["id"]
    if roll == "REVISOR":
        return []
    far = conn.execute("SELECT far_besluta FROM anvandare WHERE id = ?", (uid,)).fetchone()
    beslutar = kan_besluta(roll, far[0] if far else 0)
    namn = {str(r[0]): r[1] for r in conn.execute("SELECT id, namn FROM anvandare")}
    ut = []
    for b in conn.execute(
            "SELECT b.id, b.status, b.mottagen_at, b.tidsmal_at, b.tilldelad_id, a.arende_nr, a.typ, "
            "(SELECT COUNT(*) FROM begaran_handling bh WHERE bh.begaran_id = b.id) AS antal "
            "FROM begaran b LEFT JOIN arende a ON a.id = b.arende_id WHERE b.status IN ('NY', 'BESLUTAD') "
            "ORDER BY b.tidsmal_at"):
        tid, prio = _tid(b, now)
        vad = "Begäran " + (b["arende_nr"] or str(b["id"])) + (" (GDPR)" if b["typ"] == "GDPR" else "")
        mig = b["tilldelad_id"] == uid
        if b["status"] == "BESLUTAD":
            if roll == "ADMIN":
                ut.append(("skicka", f"{vad}: skicka beslutet och handlingarna, och markera som expedierad",
                           f"/begaran/{b['id']}", tid, prio, f"b{b['id']}-skicka"))
        elif b["antal"] == 0:
            if roll == "ADMIN":
                ut.append(("samla", f"{vad}: ta fram de handlingar som begärs", f"/begaran/{b['id']}", tid, prio,
                           f"b{b['id']}-samla"))
        elif beslutar and (mig or not b["tilldelad_id"] or roll == "BESLUTSFATTARE"):
            ut.append(("prova", f"{vad}: pröva handlingarna och besluta", f"/beslut#b{b['id']}", tid, prio,
                       f"b{b['id']}-prova"))
        elif roll == "ADMIN":
            vem = namn.get(str(b["tilldelad_id"])) if b["tilldelad_id"] else None
            ut.append(("prova", f"{vad}: väntar på beslut" + (f" av {vem}" if vem else ". Be någon med rätt att besluta pröva den"),
                       f"/begaran/{b['id']}", tid, prio + 3, f"b{b['id']}-vantar"))
    n = conn.execute("SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL AND allman_status IS NOT 'EJ_ALLMAN' "
                     "AND gallrad_at IS NULL").fetchone()[0]
    if n:
        ut.append(("in", f"Granska {n} {'ny handling' if n == 1 else 'nya handlingar'} som AI-stödet har föreslagit uppgifter för",
                   "/#att-granska-rubrik", "", 3, "granska"))
    if roll == "ADMIN":
        n = conn.execute("SELECT COUNT(*) FROM rattelse WHERE status = 'FORSLAG'").fetchone()[0]
        if n:
            ut.append(("in", f"Godkänn eller avslå {n} {'rättelse' if n == 1 else 'rättelser'}", "/#rattelser", "", 3, "rattelser"))
        n = conn.execute("SELECT COUNT(*) FROM tagg WHERE godkand = 0").fetchone()[0]
        if n:
            ut.append(("in", f"Godkänn eller avslå {n} {'ny tagg' if n == 1 else 'nya taggar'}", "/#taggar", "", 4, "taggar"))
    ut.sort(key=lambda x: x[4])
    return [{"id": i, "fas": f, "fas_namn": FASER[f], "text": t, "url": u, "tid": tid} for f, t, u, tid, _, i in ut]


# Guidens text för varje sida. (mönster, fas, text). Texten beskriver sidan och nästa steg, med knapparnas namn.
_SIDOR = [
    (r"/", "in", "Det här är Idag. Överst står det du ska göra, i ordning, med det mest bråttom först. "
               "Under Att granska ligger nya handlingar: öppna en, jämför AI-stödets förslag med filen, rätta det som är fel "
               "och klicka Godkänn."),
    (r"/skapa", "in", "Här lägger du in nya handlingar. Dra in filerna, välj om de kom in utifrån eller om skolan skrev dem, "
                      "och klicka Registrera filerna. Ett samtal eller ett möte skriver du som en tjänsteanteckning."),
    (r"/sok", "samla", "Här söker du i diariet. Skriv ett ord eller en fras, eller filtrera. Klicka på en rad för att öppna handlingen."),
    (r"/begaran", "in", "Här är alla begäran om handlingar. Den som ringer eller kommer på besök registrerar du med Registrera en begäran. "
                        "Klicka på en begäran för att ta fram handlingarna."),
    (r"/beslut", "prova", "Här prövar du begäran. Gå igenom varje handling: lämna ut, maska det som omfattas av sekretess, "
                          "eller avslå. Du beslutar, inte AI-stödet. Beslutet blir en PDF som skickas med handlingarna."),
    (r"/arenden/\d+", "samla", "Ett ärende samlar allt om en sak. Här ser du handlingarna och besluten i ordning. "
                               "Lägg till fler handlingar från Skapa eller från handlingens sida."),
    (r"/installningar", "klar", "Inställningar: användare, rätten att besluta, taggar och vägar in i diariet."),
    (r"/hjalp.*", "klar", "Hjälpen beskriver varje steg. Sidan Så arbetar vi visar hela flödet med färgerna."),
    (r"/sa-arbetar-vi", "klar", "Här är de tre flödena: en handling kommer in, någon begär handlingar, och ett ärende från början "
                                "till slut. Färgerna är desamma på alla sidor."),
    (r"/wiki.*", "klar", "Lagwikin förklarar reglerna i klarspråk, med länk till lagtexten."),
]


def sidtext(conn, user, sida):
    """Guidens kommentar till sidan: {fas, fas_namn, text}. Sidor med ett läge (handling, begäran) får en text för läget."""
    vag = (sida or "/").split("?")[0].split("#")[0] or "/"
    fraga = (sida or "").split("?")[1] if "?" in (sida or "") else ""
    fas, text = None, None
    m = re.fullmatch(r"/handlingar/(\d+)", vag)
    if m:
        h = conn.execute("SELECT granskad_av, arende_id, riktning FROM handling WHERE id = ?", (int(m.group(1)),)).fetchone()
        if h and not h["granskad_av"]:
            fas, text = "in", ("AI-stödet har föreslagit uppgifterna för handlingen. Jämför dem med filen. Rätta det som är fel "
                               "och klicka Godkänn. Hör den till en sak som redan har ett ärende? Koppla den till ärendet.")
        elif h:
            fas, text = "samla", ("Handlingen är granskad." + ("" if h["arende_id"] else " Den hör inte till något ärende än. "
                                  "Koppla den till ett ärende om den hör till en sak."))
    m = re.fullmatch(r"/begaran/(\d+)", vag)
    if m:
        b = conn.execute("SELECT status, (SELECT COUNT(*) FROM begaran_handling bh WHERE bh.begaran_id = b.id) AS antal "
                         "FROM begaran b WHERE id = ?", (int(m.group(1)),)).fetchone()
        if b and b["status"] == "EXPEDIERAD":
            fas, text = "klar", "Begäran är klar och expedierad. Inget mer att göra här."
        elif b and b["status"] == "BESLUTAD":
            fas, text = "skicka", ("Beslutet är fattat. Skicka beslutet och handlingarna till personen på det sätt hen vill, "
                                   "och klicka Markera som expedierad.")
        elif b and b["antal"] == 0:
            fas, text = "samla", ("Ta fram handlingarna som begärs: sök, och klicka Lägg till på varje handling som hör hit. "
                                  "Fråga aldrig vem personen är eller varför hen vill ha handlingarna.")
        elif b:
            fas, text = "prova", ("Handlingarna är samlade. Nu ska någon med rätt att besluta pröva dem på sidan Beslut. "
                                  "Välj vem som ska pröva, om det inte är du.")
    if vag == "/skapa" and "nya=" in fraga:
        fas, text = "samla", ("Här ser du det som kom in. Kontrollera att allt kom med. Lägg sedan handlingarna i ett ärende, "
                              "eller låt dem vänta på Idag tills någon har granskat dem.")
    if text is None:
        for monster, f, t in _SIDOR:
            if re.fullmatch(monster, vag):
                fas, text = f, t
                break
    if text is None:
        return None
    return {"fas": fas, "fas_namn": FASER[fas], "text": text}


# Det personen just gjorde (adressen till formuläret som lyckades) och vad som händer sedan.
_GJORT = [
    (r"/api/skapa/filer", "Filerna är registrerade och sparade som de är. AI-stödet föreslår uppgifterna om en stund."),
    (r"/api/skapa/anteckning", "Tjänsteanteckningen är sparad som en handling."),
    (r"/api/skapa/ordna|/api/arenden|/api/handlingar/\d+/arende", "Handlingarna ligger nu i ärendet."),
    (r"/api/handlingar/\d+/granska|/api/granska", "Bra, granskningen är sparad. Den försvann från listan Att granska."),
    (r"/api/begaran", "Begäran är registrerad. Nästa steg är att ta fram handlingarna."),
    (r"/api/begaran/\d+/beslut", "Beslutet är fattat och sparat som en PDF. Nästa steg är att skicka det."),
    (r"/api/begaran/\d+/expediera", "Begäran är expedierad. Den är klar."),
    (r"/api/rattelser/\d+/(godkann|avsla)", "Rättelsen är hanterad."),
    (r"/api/taggar/\d+/(godkann|avsla)", "Taggen är hanterad."),
]


def gjort_text(gjort):
    for monster, text in _GJORT:
        if re.fullmatch(monster, (gjort or "").split("?")[0]):
            return text
    return None


_AV = re.compile(r"\b(sluta|stäng|stanna|stoppa|pausa|avsluta|inaktivera|slå av|vill inte)\b.*\bguid|\bguid\w*\b.*\b(av|bort)\b|"
                 r"\bingen guid", re.I)
_PA = re.compile(r"\b(starta|börja|slå på|aktivera|sätt på|visa)\b.*\bguid|\bguida mig\b|\bguiden\b.*\bpå\b|"
                 r"\bvill\b.*\bguidas?\b|\bguidad\b|\bguida\b", re.I)


def lage_ur_fraga(fraga):
    """Vill personen starta eller stänga av guiden? PA, AV eller None. Fasta regler, ingen AI."""
    f = " ".join((fraga or "").split())
    if len(f) > 120:
        return None
    if _AV.search(f):
        return "AV"
    if _PA.search(f):
        return "PA"
    return None


def satt_lage(conn, user_id, lage):
    if lage not in LAGEN:
        raise ValueError("Ogiltigt läge.")
    with conn:
        conn.execute("UPDATE anvandare SET guide = ? WHERE id = ?", (lage, user_id))


# Sidan Så arbetar vi: de tre flödena. Samma faser som ovan.
FLODEN = [
    {"id": "handling", "rubrik": "En handling kommer in",
     "ingress": "Ett brev, ett mejl, en anmälan eller ett dokument som skolan själv har skrivit.",
     "steg": [
         {"fas": "in", "rubrik": "Registrera", "text": "Handlingen kommer in med e-post eller från skannern, eller så lägger du in den i Skapa. "
          "Den sparas som den är och får datum och nummer.", "vem": "registratorn, eller automatiskt", "lank": "/skapa", "var": "Skapa"},
         {"fas": "in", "rubrik": "AI-stödet föreslår", "text": "AI-stödet läser handlingen och föreslår beskrivning, avsändare, "
          "process och sekretessmarkering. Texten i bilder och skannade sidor blir sökbar.", "vem": "AI-stödet (bara förslag)",
          "lank": None, "var": ""},
         {"fas": "in", "rubrik": "Granska", "text": "Jämför förslaget med filen. Rätta det som är fel och klicka Godkänn.",
          "vem": "registratorn", "lank": "/#att-granska-rubrik", "var": "Idag, Att granska"},
         {"fas": "samla", "rubrik": "Lägg i ett ärende", "text": "Hör handlingen till en sak, till exempel en anmälan? Lägg den i "
          "ärendet, eller starta ett nytt.", "vem": "registratorn", "lank": "/skapa", "var": "Skapa, eller handlingens sida"},
         {"fas": "klar", "rubrik": "Bevara eller gallra", "text": "Handlingen sparas så länge informationshanteringsplanen säger.",
          "vem": "systemet, med beslut om gallring", "lank": None, "var": ""},
     ]},
    {"id": "begaran", "rubrik": "Någon vill ta del av handlingar",
     "ingress": "En begäran om allmän handling (TF) eller om egna personuppgifter (GDPR). Den ska hanteras skyndsamt. "
                "Fråga aldrig vem personen är eller varför hen vill ha handlingarna.",
     "steg": [
         {"fas": "in", "rubrik": "Registrera begäran", "text": "En begäran per mejl kommer in av sig själv. Den som ringer eller "
          "kommer på besök registrerar du. Tidsmålet börjar räknas.", "vem": "registratorn", "lank": "/begaran#ny", "var": "Begäran"},
         {"fas": "samla", "rubrik": "Ta fram handlingarna", "text": "Sök fram det som begärs och lägg till det. AI-stödet föreslår "
          "handlingar, men du väljer.", "vem": "registratorn", "lank": "/begaran", "var": "Begäran"},
         {"fas": "prova", "rubrik": "Pröva och besluta", "text": "Varje handling prövas: lämna ut, maska det som omfattas av "
          "sekretess, eller avslå. Beslutet blir en PDF med besvärshänvisning.", "vem": "den som har rätt att besluta",
          "lank": "/beslut", "var": "Beslut"},
         {"fas": "skicka", "rubrik": "Skicka", "text": "Skicka beslutet och handlingarna på det sätt personen vill, och markera "
          "begäran som expedierad.", "vem": "registratorn", "lank": "/begaran", "var": "begärans sida"},
         {"fas": "klar", "rubrik": "Klart", "text": "Begäran är avslutad. Allt finns kvar i ärendet.", "vem": "–",
          "lank": None, "var": ""},
     ]},
    {"id": "arende", "rubrik": "Ett ärende från början till slut",
     "ingress": "Till exempel en anmälan om kränkande behandling: allt som hör till saken samlas i ett ärende.",
     "steg": [
         {"fas": "in", "rubrik": "Det första kommer in", "text": "Anmälan, brevet eller mejlet registreras som en handling.",
          "vem": "registratorn", "lank": "/skapa", "var": "Skapa"},
         {"fas": "samla", "rubrik": "Starta ärendet och samla", "text": "Starta ett ärende. Lägg dit allt som hör till saken: mejl, "
          "tjänsteanteckningar från samtal och möten, och dokument som skolan skriver.", "vem": "registratorn",
          "lank": "/skapa", "var": "Skapa"},
         {"fas": "prova", "rubrik": "Besluta i saken", "text": "Beslutet fattas av den som har rätt enligt delegationsordningen, "
          "och läggs i ärendet som en handling.", "vem": "den som har rätt att besluta", "lank": None, "var": ""},
         {"fas": "skicka", "rubrik": "Skicka beslutet", "text": "När skolan skickar ett dokument till någon utanför skolan blir det "
          "en allmän handling (TF 2 kap. 10 §).", "vem": "registratorn", "lank": None, "var": ""},
         {"fas": "klar", "rubrik": "Avsluta ärendet", "text": "Skolans egna dokument som inte har skickats blir allmänna när "
          "ärendet är avslutat.", "vem": "registratorn", "lank": None, "var": ""},
     ]},
]
