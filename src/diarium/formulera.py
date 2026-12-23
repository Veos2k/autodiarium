"""AI-stödet formulerar om text som en person har skrivit, direkt i formuläret (användaren 2026-10-09).

Rubriker och beskrivningar blir korta och neutrala, i diariets stil, utan namn och känsliga uppgifter. Anteckningens
text och "Vad begärs?" behåller alla fakta. Personen kan alltid växla tillbaka till sin egen text (ikonen i fältet).
Det sker i formuläret, före sparandet: en sparad tjänsteanteckning är en PDF, och filer går inte att byta (append-only).
"""
import re

from .eht_anonym import utan_kon_ai

KORT = 80  # rubriker och beskrivningar i diariet

_DIARIET = ("Texten står i diariet, som vem som helst kan läsa. Skriv den kort och neutral, i diariets stil, till "
            "exempel \"Anmälan om kränkande behandling – åk 4\" eller \"Samtal med vårdnadshavare om skolskjuts\". "
            "Ta bort namn på elever, vårdnadshavare och andra privatpersoner, personnummer, adresser, telefonnummer, "
            "e-postadresser och känsliga uppgifter (till exempel hälsa, diagnoser, sociala förhållanden). Skriv i "
            "stället \"elev\", \"vårdnadshavare\", \"personal\" eller årskurs och klass. Myndigheters, skolors och "
            "företags namn får stå kvar. Börja med stor bokstav, ingen punkt på slutet, högst 80 tecken.")

FALT = {
    "beskrivning": ("beskrivningen av en handling", _DIARIET),
    "anteckning_rubrik": ("rubriken på en tjänsteanteckning", _DIARIET + " Använd anteckningens text (nedan) så att "
                          "rubriken säger vad samtalet eller mötet gällde."),
    "arende_rubrik": ("rubriken på ett ärende", _DIARIET),
    # Användaren 2026-10-24: rubriken på ett nytt elevärende renskrivs, så att registret blir snyggt och enhetligt och
    # går att läsa också för den i elevhälsoteamet som har svårt med svenska.
    "elevarende_rubrik": ("rubriken på ett elevärende i elevhälsans register", _DIARIET + " Skriv rubriken enhetligt: "
                          "först vad ärendet gäller, sedan ett tankstreck och årskurs eller klass om den står i texten, "
                          "till exempel \"Kränkande behandling i omklädningsrummet – 7A\", \"Hög frånvaro – åk 8\" eller "
                          "\"Oro för elevens mående – 9B\". Använd vanliga, enkla ord som är lätta att förstå också för den "
                          "som inte har svenska som modersmål: inga förkortningar, ingen slang, inga svåra fackord. "
                          "Behåll vad det gäller; lägg inte till något som inte står i texten."),
    "anteckning": ("texten i en tjänsteanteckning", "Skriv om till en saklig tjänsteanteckning på korrekt svenska: "
                   "kort, tydlig och opersonlig, det viktigaste först, i den ordning det hände. Behåll alla fakta: vem "
                   "som sade vad, namn, datum, tider och vad man kom överens om. Skriv ut talspråk och sms-förkortningar "
                   "(o = och, va = var, tbx = tillbaka). Ta inte bort och lägg inte till något. Står texten under rubriker "
                   "(rader som slutar med kolon), behåll rubrikerna och deras ordning, och ta bort en rubrik som inget "
                   "står under. "
                   "Inga värderingar eller gissningar."),
    "begaran": ("texten Vad begärs? i en begäran om allmän handling", "Skriv om till en tydlig och standardiserad "
                "formulering av vad personen begär: vilka handlingar, vilket ämne och vilken tid. Till exempel "
                "\"Kopior av styrelsens protokoll från januari–mars 2027\". Behåll alla uppgifter som behövs för att "
                "hitta handlingarna, också namn och datum. Lägg inte till något."),
    "overvaganden": ("skolans överväganden i ett beslut om att inte lämna ut eller att maska allmänna handlingar",
                     "Skriv i myndighetsstil, sakligt och kort: vilken skada eller vilket men som kan uppstå om "
                     "uppgifterna röjs, och varför maskning räcker eller varför ett delvis utlämnande inte räcker. "
                     "Behåll personens bedömning och alla lagrum. Inga namn eller uppgifter som omfattas av sekretess."),
    "makulering": ("förklaringen till varför en registrering makuleras", "Förklaringen står kvar i diariet. Skriv "
                   "en kort och saklig förklaring av vad som blev fel vid registreringen. Inga namn eller känsliga "
                   "uppgifter. Högst 500 tecken."),
}

SYSTEM = ("Du hjälper en skola att formulera texter i sitt diarium. Du svarar bara med JSON: {\"text\": \"...\"}. "
          "text är den omskrivna texten. Är texten redan bra, svara med samma text.")


def _lika(a, b):
    n = lambda s: re.sub(r"[\s.]+", " ", s or "").strip().lower()
    return n(a) == n(b)


VANTA = 45  # sekunder; fältet och Spara är låsta så länge, så hellre personens egen text än en lång väntan


async def _llm(prompt, system, schema, vanta=VANTA):
    """Ett anrop till AI-stödet som ger upp efter `vanta` sekunder (när den lokala modellen är upptagen, 2026-10-10)."""
    import asyncio
    from .agent import ask_llm
    return await asyncio.wait_for(ask_llm(prompt, system, schema, tank=False), vanta)


async def formulera(falt, text, sammanhang=""):
    """Föreslå en omskriven text. Returnerar den nya texten, eller None när den är bra som den är, när förslaget
    bryter mot reglerna eller när AI-stödet inte svarar."""
    from .service import validate_beskrivning
    text = (text or "").strip()
    sammanhang = (sammanhang or "").strip()
    # En tom rubrik på en anteckning skrivs utifrån anteckningens text (användaren 2026-10-10).
    ny_rubrik = falt == "anteckning_rubrik" and len(text) < 3 and len(sammanhang) >= 3
    if falt not in FALT or (len(text) < 3 and not ny_rubrik):
        return None
    vad, regler = FALT[falt]
    maxlangd = KORT if falt.endswith("rubrik") or falt == "beskrivning" else 4000
    if ny_rubrik:
        prompt = f"Skriv {vad}.\n\nRegler: {regler}\n\nAnteckningens text:\n{sammanhang[:3000]}"
    else:
        prompt = (f"Formulera om {vad}.\n\nRegler: {regler}\n\nTexten som personen skrev:\n{text[:4000]}"
                  + (f"\n\nSammanhang (skriv inte om det, använd det bara för att förstå):\n{sammanhang[:3000]}"
                     if sammanhang else ""))
    schema = {"type": "object", "properties": {"text": {"type": "string", "maxLength": maxlangd}}, "required": ["text"]}
    try:
        svar = await _llm(prompt, SYSTEM, schema)
    except Exception as e:  # AI-stödet är inte igång eller svarade fel: personens text gäller
        print("formulera misslyckades: " + str(e))
        return None
    ny = " ".join(str(svar.get("text") or "").split()) if maxlangd == KORT else str(svar.get("text") or "").strip()
    if maxlangd == KORT:
        ny = ny.rstrip(".")
    if falt != "begaran":  # begäran är den sökandes egna ord
        ny = utan_kon_ai(ny, text)
    if not ny or _lika(ny, text) or len(ny) > maxlangd:
        return None
    if maxlangd == KORT and validate_beskrivning(ny):
        return None
    return ny


async def overvaganden(conn, begaran_id):
    """Ett förslag till skolans överväganden i beslutet, utifrån prövningen av varje handling (användaren
    2026-10-09). None när allt lämnas ut, eller när AI-stödet inte svarar. Inget sparas."""
    from .katalog import LAGRUM
    rader = conn.execute("""
        SELECT h.beskrivning, bh.status, bh.lagrum, bh.motivering,
               (SELECT COUNT(*) FROM maskning m JOIN fil f ON f.id = m.fil_id
                WHERE f.handling_id = h.id AND m.status = 'FORSLAG' AND m.publik = 0) AS rutor
        FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id
        WHERE bh.begaran_id = ? ORDER BY h.id""", (begaran_id,)).fetchall()
    ej_ut = [r for r in rader if r["status"] in ("DELVIS", "SEKRETESS")]
    if not ej_ut:
        return None
    b = conn.execute("SELECT begaran_text FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    lista = "\n".join(
        f"- {r['beskrivning'] or 'Handling'}: "
        + ("lämnas ut med maskning" + (f" ({r['rutor']} maskade ställen)" if r["rutor"] else "") if r["status"] == "DELVIS"
           else "lämnas inte ut")
        + (f", {r['lagrum']} – skyddar {LAGRUM.get(r['lagrum'], {}).get('skyddar', '')}" if r["lagrum"] else "")
        + (f". Bedömning: {r['motivering']}" if r["motivering"] else "")
        for r in ej_ut)
    prompt = ("Skriv skolans överväganden i ett beslut om en begäran att få ta del av allmänna handlingar. Texten står "
              "i beslutet under rubriken Skolans överväganden. Lagrummen står redan under Skäl.\n\n"
              f"Det som begärs: {(b['begaran_text'] if b else '') or 'okänt'}\n\nPrövningen:\n{lista}\n\n"
              "Skriv 3–6 meningar i myndighetsstil: vilka slags uppgifter som döljs (allmänt, aldrig själva "
              "uppgifterna eller namn), vilken skada eller vilket men som kan uppstå om de röjs, och varför maskning "
              "räcker eller varför ett delvis utlämnande inte räcker. Ingen hälsning, ingen rubrik.")
    schema = {"type": "object", "properties": {"text": {"type": "string", "maxLength": 1500}}, "required": ["text"]}
    try:
        svar = await _llm(prompt, SYSTEM, schema, vanta=45)  # längre text; fältet är tomt, inget hindrar att spara
    except Exception as e:
        print("overvaganden misslyckades: " + str(e))
        return None
    text = str(svar.get("text") or "").strip()
    return text or None


_FORBEHALL_BEGRANSNING = re.compile(
    r"lämn|sprid|vidare|del[as]|offentlig|publicer|utnyttj|använd|kopier|förstör|avidentifier|obehörig",
    re.I,
)

_FORBEHALL_SYSTEM = (
    "Du hjälper en beslutsfattare på en skola att granska ett utkast till förbehåll enligt 10 kap. 14 § OSL. "
    "Svara bara med JSON: {\"bedomning\": \"OK\" eller \"VARNING\", \"kommentar\": \"...\", \"forslag\": \"...\"}. "
    "Var kort (2–4 enkla meningar på svenska). Hitta aldrig på lagrum utöver 10 kap. 14 § OSL och det lagrum som anges. "
    "Rådet ersätter aldrig beslutsfattarens egen prövning."
)


async def forbehall_kontroll(conn, begaran_id, text, lagrum="", motivering=""):
    """Rådgivande kontroll av ett förbehåll enligt 10 kap. 14 § OSL (beslut av användaren 2026-12-03).

    Kör alltid deterministiska kontroller först (anonym sökande, elevnamn, längd, saknad begränsning, lagrum)
    och ber sedan den lokala språkmodellen om en kort bedömning. Sparar inget i databasen.
    """
    from .katalog import LAGRUM
    from .service import ar_anonym_sokande, elevnamn_i_text

    text = (text or "").strip()
    lagrum = (lagrum or "").strip()
    motivering = (motivering or "").strip()
    beg = conn.execute("SELECT sokande, begaran_text FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    varningar = []

    if beg and ar_anonym_sokande(beg["sokande"]):
        varningar.append("Sökanden saknar angivet namn. Ett förbehåll kan inte ställas mot en anonym person.")
    if elevnamn_i_text(conn, text, bara_hela=True):
        varningar.append("Texten verkar innehålla en elevs namn. Beslutet är en allmän handling – ta bort namnet.")
    if len(text) < 25:
        varningar.append("Förbehållet är mycket kort. Ange konkret vad mottagaren får och inte får göra med uppgifterna.")
    if text and not _FORBEHALL_BEGRANSNING.search(text):
        varningar.append("Det framgår inte tydligt hur mottagarens rätt att lämna uppgifterna vidare eller använda dem begränsas.")
    if lagrum and lagrum not in LAGRUM:
        varningar.append("Det valda lagrummet finns inte i sekretesskatalogen.")
    elif not lagrum:
        finns_lagrum = conn.execute(
            "SELECT 1 FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
            "WHERE bh.begaran_id = ? AND (COALESCE(bh.lagrum, '') != '' OR COALESCE(h.sekretess_lagrum, '[]') NOT IN ('', '[]')) LIMIT 1",
            (begaran_id,),
        ).fetchone()
        if not finns_lagrum:
            varningar.append("Inget sekretesslagrum är valt.")

    lag_info = f"{lagrum} ({LAGRUM[lagrum]['skyddar']})" if lagrum in LAGRUM else (lagrum or "inte valt")
    prompt = (
        "Granska detta utkast till förbehåll enligt 10 kap. 14 § OSL inför ett beslut om utlämnande av allmän handling.\n\n"
        f"Sekretesslagrum: {lag_info}\n"
        f"Utkast till förbehåll:\n{text[:2000]}\n"
        + (f"\nSkolans överväganden:\n{motivering[:1500]}\n" if motivering else "")
        + "\nKontrollera särskilt:\n"
        "1. Är förbehållet konkret och tydligt (vad uppgifterna får användas till, förbud mot vidarelämnande/spridning, ev. förvaring/förstöring)?\n"
        "2. Innehåller texten några personnamn eller hemliga uppgifter som inte får stå i ett offentligt beslut?\n"
        "3. Verkar maskning vara säkrare än förbehåll, eller är formuleringen för vag?\n"
        "Om utkastet behöver skärpas, ge gärna ett kort förslag i \"forslag\" (utan personnamn). Annars lämna \"forslag\" tomt."
    )
    schema = {
        "type": "object",
        "properties": {
            "bedomning": {"type": "string", "enum": ["OK", "VARNING"]},
            "kommentar": {"type": "string", "maxLength": 700},
            "forslag": {"type": "string", "maxLength": 800},
        },
        "required": ["bedomning", "kommentar", "forslag"],
    }
    ai_svarade = False
    ai_ok = True
    kommentar = ""
    forslag = ""
    try:
        svar = await _llm(prompt, _FORBEHALL_SYSTEM, schema, vanta=30)
        ai_svarade = True
        ai_ok = svar.get("bedomning") == "OK"
        kommentar = str(svar.get("kommentar") or "").strip()
        forslag = str(svar.get("forslag") or "").strip()
    except Exception as e:
        print("forbehall_kontroll misslyckades: " + str(e))
        kommentar = (
            "AI-stödet svarar inte just nu, men den automatiska regelkontrollen kördes. "
            "Läs igenom förbehållet noga själv innan du beslutar."
        )

    ok = (not varningar) and (ai_ok if ai_svarade else True)
    return {
        "ok": ok,
        "varningar": varningar,
        "kommentar": kommentar,
        "forslag": forslag,
        "ai_svarade": ai_svarade,
    }


_ANMAL_OLYCKA_ORD = re.compile(
    r"\b(ramla\w*|föll|fall\w*|stuka\w*|slog sig|klätterställning\w*|olyck\w*|tillbud\w*|halka\w*|skrubbsår|blöd\w*)\b",
    re.I,
)
_ANMAL_KRANKNING_ORD = re.compile(
    r"\b(knuff\w*|slog|slå\w*|kalla\w*|hot\w*|kränk\w*|utfrys\w*|reta\w*|trakasser\w*|elak\w*|spark\w*|hån\w*|mobb\w*|öknamn)\b",
    re.I,
)
_ANMAL_OROS_ORD = re.compile(
    r"\b(far illa|misshandel\w*|våld hemma|alkohol\w*|droger|narkotika|självskad\w*|suicid\w*|självmord\w*|orosanmäl\w*|socialtjänst\w*)\b",
    re.I,
)
_ANMAL_SORT_TEXT = {
    "KRANKNING": "anmälan om kränkande behandling eller trakasserier (6 kap. 10 § skollagen)",
    "ORO": "anmälan om oro för barn eller elev till elevhälsan",
    "OLYCKA": "anmälan om olycksfall eller tillbud",
}
_ANMAL_SYSTEM = (
    "Du hjälper skolpersonal på en svensk skola att kontrollera och formulera en anmälan innan den skickas in som "
    "en allmän handling i skolans diarium. Svara bara med JSON: "
    "{\"bedomning\": \"OK\" eller \"VARNING\", \"varningar\": [...], \"kommentar\": \"...\", \"forslag\": \"...\"}. "
    "Var konkret, rimlig och kort på enkel svenska — aldrig petig eller byråkratisk. "
    "Ungefärlig tid (t.ex. '3 dec efter lunch', 'på rasten', 'vid händelsen och efteråt') räcker alltid: kräv ALDRIG exakt klockslag. "
    "En plats som redan står i texten (t.ex. 'i korridoren på högstadiet', 'skolgården', 'matsalen') räcker: påstå ALDRIG att plats saknas om en plats nämns. "
    "Behåll ALLA fakta, namn, klasser, datum, platser och citat från personens text — hitta aldrig på nya fakta eller namn. "
    "Rådet ersätter inte anmälarens egen bedömning."
)


async def anmalan_granska(text, sort="KRANKNING", samtal="", valda_namn=()):
    """Rådgivande granskning och förslag till saklig formulering i Personalingångens anmälningsformulär (PT3 + PT6,
    beslut av användaren 2026-12-04). Kör deterministiska kontroller först och därefter lokal språkmodell.
    Sparar ingenting och läser ingen databasinformation."""
    text = (text or "").strip()
    samtal = (samtal or "").strip()
    valda_lista = [str(n).strip() for n in (valda_namn or ()) if str(n).strip()]
    sort_kod = sort if sort in _ANMAL_SORT_TEXT else "KRANKNING"
    varningar = []

    if len(text) < 30:
        varningar.append(
            "Beskrivningen är mycket kort. Ange gärna mer konkret vad som hände, ungefär när och var det skedde samt vad vuxna gjorde."
        )
    if sort_kod == "KRANKNING" and _ANMAL_OLYCKA_ORD.search(text) and not _ANMAL_KRANKNING_ORD.search(text):
        varningar.append(
            "Texten låter som en olycka eller ett tillbud snarare än en kränkning. Kontrollera om vägen Olycksfall passar bättre."
        )
    if sort_kod in ("KRANKNING", "ORO") and _ANMAL_OROS_ORD.search(text):
        varningar.append(
            "Vid misstanke om att ett barn far illa har du en egen lagstadgad skyldighet att genast göra en orosanmälan till "
            "socialtjänsten (19 kap. 1 § SoL / 29 kap. 13 § skollagen) — vänta inte på elevhälsan."
        )

    person_rad = (
        "\nBerörda personer som redan valts i formuläret: " + ", ".join(valda_lista) + "\n"
        if valda_lista else ""
    )
    person_regel = (
        "Berörda personer är redan valda i formuläret ovan — klaga INTE på att elevnamn saknas. "
        "Om 2 eller fler personer är valda men texten inte gör det tydligt vem som gjorde vad, ge ett kort tips om att förtydliga det i texten."
        if valda_lista else
        "Om inga namn står i texten, påminn kort om att välja berörda personer i listan nedan eller skriva namnen i texten så att det framgår vem det gäller."
    )
    prompt = (
        f"Granska detta utkast till en {_ANMAL_SORT_TEXT[sort_kod]} innan personalen skickar in den.\n\n"
        f"Anmälarens text:\n{text[:4000]}\n"
        + (f"\nSamtal med eleverna:\n{samtal[:2000]}\n" if samtal else "")
        + person_rad
        + "\nKontrollera bara sådant som verkligen spelar roll:\n"
        "1. Saklighet: finns värdeord, gissningar, skuldbeläggande eller diagnoser i stället för vad som faktiskt sågs, hördes och sades?\n"
        "2. Väsentliga luckor: framgår vad som konkret hände, ungefär när (datum/del av dag räcker — kräv ALDRIG exakt klockslag för händelse eller samtal!), "
        "var det hände (om någon plats redan står i texten, t.ex. korridoren på högstadiet, påstå ALDRIG att plats saknas!), och vad vuxna gjorde? "
        + person_regel + "\n"
        "3. Föreslå en saklig, tydlig och opersonlig omformulering på korrekt svenska i \"forslag\" som behåller ALLA fakta, tider, platser, "
        "namn och citat som står i texten (lägg ALDRIG in hakparenteser som [datum]/[tid]/[plats] för uppgifter som redan står i texten, och hitta aldrig på något). "
        "Är texten redan saklig och tydlig, sätt \"bedomning\": \"OK\", tom lista \"varningar\" och lämna \"forslag\" tomt."
    )
    schema = {
        "type": "object",
        "properties": {
            "bedomning": {"type": "string", "enum": ["OK", "VARNING"]},
            "varningar": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 240}},
            "kommentar": {"type": "string", "maxLength": 600},
            "forslag": {"type": "string", "maxLength": 4000},
        },
        "required": ["bedomning", "varningar", "kommentar", "forslag"],
    }
    ai_svarade = False
    ai_ok = True
    ai_fel = ""
    kommentar = ""
    forslag = ""
    try:
        svar = await _llm(prompt, _ANMAL_SYSTEM, schema, vanta=75)
        ai_svarade = True
        ai_ok = svar.get("bedomning") == "OK"
        kommentar = str(svar.get("kommentar") or "").strip()
        forslag = utan_kon_ai(str(svar.get("forslag") or "").strip(), text)
        if _lika(forslag, text):
            forslag = ""
        for v in svar.get("varningar") or []:
            v_ren = str(v or "").strip()
            if v_ren and v_ren not in varningar:
                varningar.append(v_ren)
    except Exception as e:
        print(f"anmalan_granska misslyckades: {type(e).__name__}: {e}")
        ai_fel = "timeout" if isinstance(e, TimeoutError) else "fel"
        kommentar = (
            "AI-stödet stod i kö och hann inte svara just nu, men den automatiska grundkontrollen kördes. "
            "Du kan prova igen eller gå vidare med din egen text."
            if ai_fel == "timeout" else
            "AI-stödet svarar inte just nu, men den automatiska grundkontrollen kördes. "
            "Du kan prova igen eller gå vidare med din egen text."
        )

    ok = (not varningar) and (ai_ok if ai_svarade else True)
    return {
        "ok": ok,
        "varningar": varningar,
        "kommentar": kommentar,
        "forslag": forslag,
        "ai_svarade": ai_svarade,
        "ai_fel": ai_fel,
    }


_FOREMAL_POLIS_ORD = re.compile(
    r"\b(narkotik\w*|cannabis|thc|hasch|marijuana|amfetamin|kokain|droger|kniv\w*|skjutvapen|stickvapen|slagvapen|"
    r"pistol\w*|revolver\w*|gevär\w*|batong\w*|pepparspray|knogjärn|fyrverkeri\w*|smällare|spräng\w*|stöldgods|stulen|stulna)\b",
    re.I,
)
_FOREMAL_VAPEN_ORD = re.compile(r"\bvapen\b", re.I)
_FOREMAL_NIKOTIN_ORD = re.compile(
    r"\b(vape\w*|e-?cig\w*|snus\w*|nikotin\w*|cigarett\w*|tobak\w*|tändare)\b",
    re.I,
)
_FOREMAL_SYSTEM = (
    "Du hjälper skolpersonal på en svensk skola att dokumentera ett omhändertagande av föremål enligt 5 kap. 22–24 §§ "
    "skollagen så att rapporten blir saklig, korrekt och prydlig i skolans diarium.\n"
    "Svara bara med JSON: {\"rubrik\": \"...\", \"text\": \"...\", \"grund\": \"STORANDE\"|\"KRANKANDE\"|\"FARA\", "
    "\"aterlamnande\": \"SKOLDAGENS_SLUT\"|\"VARDNADSHAVARE\"|\"POLIS\", \"kommentar\": \"...\"}.\n"
    "Regler:\n"
    "1. rubrik: kort, neutral diarierubrik på högst 80 tecken, UTAN elevnamn, personnummer eller känsliga detaljer "
    "(t.ex. 'Omhändertagande av föremål – åk 8B' eller 'Omhändertagande av föremål').\n"
    "2. text: saklig, tydlig och opersonlig redogörelse på god svenska för 5 kap. 24 §-dokumentationen. Behåll ALLA "
    "fakta (vilket föremål, ungefär när/var, vad som hände, hur föremålet förvaras) och elevens namn om det angetts. "
    "Ta bort talspråk och värdeord; hitta aldrig på fakta eller klockslag som inte står i texten. "
    "Gäller det en vape: skriv alltid 'e-cigarett', 'e-cigaretten' eller 'vape-enheten' — skriv ALDRIG ordet 'vapen' "
    "(som kan förväxlas med skjutvapen eller kniv).\n"
    "3. grund: välj den mest träffande lagliga grunden i 5 kap. 22 §: STORANDE (störande för utbildningen), "
    "KRANKANDE (kränkande för elever/personal, t.ex. smygfilmning) eller FARA (fara för säkerheten, vapen, narkotika, eld).\n"
    "4. aterlamnande: SKOLDAGENS_SLUT (normala föremål t.ex. mobil), VARDNADSHAVARE (snus, vanlig vape/nikotin eller "
    "upprepade tillfällen — max 4 dagar efter kontakt med vårdnadshavare), eller POLIS (misstänkt narkotika/THC, kniv, vapen).\n"
    "5. kommentar: 1–2 korta, hjälpsamma meningar på enkel svenska."
)


_FOREMAL_ETIKETTER = (
    (re.compile(r"\b(?:engångs)?vape\w*|\be-?cigarett\w*|\becigg\w*|\bpuffbar\w*\b", re.I), "Vape"),
    (re.compile(r"\bsnus\w*|\bnikotinpås\w*\b", re.I), "Snus"),
    (re.compile(r"\bmobil(?:telefon\w*)?|\bsmartphone\w*|\biphone\w*|\btelefon\w*\b", re.I), "Mobiltelefon"),
    (re.compile(r"\benergidryck\w*|\bred\s*bull\b|\bnocco\b", re.I), "Energidryck"),
    (re.compile(r"\bhörlur\w*|\bairpod\w*\b", re.I), "Hörlurar"),
    (re.compile(r"\bhögtalare\w*\b", re.I), "Högtalare"),
    (re.compile(r"\blaserpekare\w*\b", re.I), "Laserpekare"),
    (re.compile(r"\btändare\w*|\btändstick\w*\b", re.I), "Tändare"),
    (re.compile(r"\bfickkniv\w*|\bmorakniv\w*|\bkniv\w*\b", re.I), "Kniv"),
    (re.compile(r"\bcigarett\w*|\bcigg\w*\b", re.I), "Cigaretter"),
    (re.compile(r"\bairsoft\w*|\bleksakspistol\w*\b", re.I), "Leksaksvapen"),
    (re.compile(r"\bsmartklock\w*|\bapple\s*watch\b", re.I), "Smartklocka"),
    (re.compile(r"\bchromebook\w*|\bipad\w*|\bsurfplatt\w*\b", re.I), "Surfplatta / dator"),
    (re.compile(r"\bfotboll\w*|\bbasketboll\w*|\bboll\w*\b", re.I), "Boll"),
)


def _hitta_foremal(beskrivning):
    """Deterministisk, PII-fri extraktion av kort föremålsetikett ur händelsebeskrivningen (PU9)."""
    txt = str(beskrivning or "")
    for monster, etikett in _FOREMAL_ETIKETTER:
        if monster.search(txt):
            return etikett
    return ""


def _saker_foremal_etikett(forslag, beskrivning="", elev_namn=""):
    """Säkerställ att en AI-extraherad föremålsetikett är kort, neutral och helt fri från personnamn."""
    ren = " ".join(str(forslag or "").split()).strip(" .,:;")
    if ren and len(ren) <= 40 and not re.search(r"\d{6}", ren):
        namn_delar = [d.lower() for d in re.findall(r"[^\W\d_]{2,}", elev_namn or "")]
        ren_low = ren.lower()
        if not any(re.search(r"\b" + re.escape(d) + r"\b", ren_low) for d in namn_delar):
            return ren[0].upper() + ren[1:] if ren else ""
    return _hitta_foremal(beskrivning)


def _saker_foremal_rubrik(forslag, klass="", elev_namn=""):
    """Säkerställ att rubriken för ett omhändertagande är kort, neutral och garanterat fri från elevnamn."""
    from .service import validate_beskrivning
    klass_ren = " ".join((klass or "").split())[:20]
    fallback = f"Omhändertagande av föremål – {klass_ren}" if klass_ren else "Omhändertagande av föremål"
    ren = " ".join(str(forslag or "").split()).rstrip(".")
    if not ren or len(ren) > KORT or validate_beskrivning(ren):
        return fallback
    namn_delar = [d.lower() for d in re.findall(r"[^\W\d_]{2,}", elev_namn or "")]
    ren_low = ren.lower()
    if any(re.search(r"\b" + re.escape(d) + r"\b", ren_low) for d in namn_delar):
        return fallback
    if not ren_low.startswith("omhändertagande"):
        return fallback
    return ren


async def foremal_utkast(beskrivning, foremal="", klass="", elev_namn="", vanta=75):
    """Förbered dokumentation av omhändertaget föremål med deterministiska lagkontroller + lokal AI (OF3,
    beslut av användaren 2026-12-06). Returnerar alltid ett komplett, tryggt resultat även om AI inte svarar."""
    beskrivning = (beskrivning or "").strip()
    foremal = " ".join((foremal or "").split())[:80]
    klass_ren = " ".join((klass or "").split())[:20]
    elev_ren = " ".join((elev_namn or "").split())[:120]
    samlat = f"{foremal} {beskrivning}"

    varningar = []
    ar_vape = bool(re.search(r"\bvape\w*\b", samlat, re.I))
    misstankt_polis = bool(_FOREMAL_POLIS_ORD.search(samlat)) or (bool(_FOREMAL_VAPEN_ORD.search(samlat)) and not ar_vape)
    ar_nikotin = bool(_FOREMAL_NIKOTIN_ORD.search(samlat)) and not misstankt_polis
    if misstankt_polis:
        varningar.append(
            "Kan föremålet antas bli förverkat (t.ex. misstänkt narkotika/THC, kniv eller vapen) ska rektorn skyndsamt "
            "anmäla omhändertagandet till Polismyndigheten (5 kap. 23 § 2 st. skollagen). Föremålet behålls tills polisen prövat beslag."
        )
    elif ar_nikotin:
        varningar.append(
            "Vanligt snus och nikotin-vapes omfattas normalt inte av polisanmälan och får inte kastas — informera "
            "vårdnadshavare och återlämna senast dag 4 (5 kap. 23 § 1 st. skollagen)."
        )
    if _ANMAL_OROS_ORD.search(beskrivning) or misstankt_polis:
        varningar.append(
            "Finns misstanke om att barnet/eleven far illa har du en egen skyldighet att genast göra en orosanmälan till "
            "socialtjänsten (19 kap. 1 § SoL / 29 kap. 13 § skollagen)."
        )

    grund = "FARA" if misstankt_polis else "STORANDE"
    aterlamnande = "POLIS" if misstankt_polis else ("VARDNADSHAVARE" if ar_nikotin else "SKOLDAGENS_SLUT")
    rubrik = _saker_foremal_rubrik("", klass_ren, elev_ren)
    text_ut = beskrivning
    kommentar = ""
    ai_svarade = False
    ai_fel = ""

    prompt = (
        "Förbered skriftlig dokumentation enligt 5 kap. 24 § skollagen utifrån personalens anteckning.\n\n"
        + (f"Föremål: {foremal}\n" if foremal else "")
        + (f"Elev: {elev_ren}" + (f" ({klass_ren})" if klass_ren else "") + "\n" if elev_ren else (f"Klass: {klass_ren}\n" if klass_ren else ""))
        + f"Personalens anteckning:\n{beskrivning[:2500]}\n"
    )
    schema = {
        "type": "object",
        "properties": {
            "foremal": {"type": "string", "maxLength": 40},
            "rubrik": {"type": "string", "maxLength": KORT},
            "text": {"type": "string", "maxLength": 3000},
            "grund": {"type": "string", "enum": ["STORANDE", "KRANKANDE", "FARA"]},
            "aterlamnande": {"type": "string", "enum": ["SKOLDAGENS_SLUT", "VARDNADSHAVARE", "POLIS"]},
            "kommentar": {"type": "string", "maxLength": 400},
        },
        "required": ["rubrik", "text", "grund", "aterlamnande", "kommentar"],
    }
    foremal_ut = foremal or _hitta_foremal(beskrivning)
    try:
        svar = await _llm(prompt, _FOREMAL_SYSTEM, schema, vanta=vanta)
        ai_svarade = True
        rubrik = _saker_foremal_rubrik(svar.get("rubrik"), klass_ren, elev_ren)
        if not foremal_ut:
            foremal_ut = _saker_foremal_etikett(svar.get("foremal"), beskrivning, elev_ren)
        ai_txt = utan_kon_ai(str(svar.get("text") or "").strip(), beskrivning)
        if ai_txt and len(ai_txt) >= 10:
            text_ut = ai_txt
        if svar.get("grund") in ("STORANDE", "KRANKANDE", "FARA"):
            grund = svar["grund"]
        if svar.get("aterlamnande") in ("SKOLDAGENS_SLUT", "VARDNADSHAVARE", "POLIS"):
            aterlamnande = svar["aterlamnande"]
        kommentar = str(svar.get("kommentar") or "").strip()
    except Exception as e:
        print(f"foremal_utkast misslyckades: {type(e).__name__}: {e}")
        ai_fel = "timeout" if isinstance(e, TimeoutError) else "fel"
        kommentar = (
            "AI-stödet stod i kö och hann inte svara just nu — dina egna ord och lagens standardval gäller. "
            "Du kan prova igen eller registrera direkt."
            if ai_fel == "timeout" else
            "AI-stödet svarar inte just nu — dina egna ord och lagens standardval gäller. Du kan prova igen eller registrera direkt."
        )

    # Deterministisk skyddsspärr: misstänkt förverkande/narkotika/vapen övertrumfar alltid mildare val.
    if misstankt_polis:
        aterlamnande = "POLIS"
        grund = "FARA"

    return {
        "foremal": foremal_ut,
        "rubrik": rubrik,
        "text": text_ut,
        "grund": grund,
        "aterlamnande": aterlamnande,
        "varningar": varningar,
        "kommentar": kommentar,
        "ai_svarade": ai_svarade,
        "ai_fel": ai_fel,
    }


_ANT_TELEFON_ORD = re.compile(
    r"\b(telefonsamtal\w*|telefon\w*|ringde|ringt|uppringd\w*|motring\w*|per\s+tel\w*)\b",
    re.I,
)
_ANT_MOTE_ORD = re.compile(
    r"\b(möte\w*|sammanträde\w*|träffades|eht-möte\w*|evk|utvecklingssamtal\w*|elevhälsomöte\w*|uppföljningsmöte\w*)\b",
    re.I,
)
_ANT_BESOK_ORD = re.compile(
    r"\b(besök\w*|kom\s+förbi|kom\s+in\s+på|på\s+expeditionen|hembesök\w*)\b",
    re.I,
)
_ANT_HALSA_ORD = re.compile(
    r"\b(allergi\w*|nötallergi\w*|medicin\w*|diagnos\w*|läkarintyg\w*|sjukdom\w*|epipen|diabetes|epilepsi|astma|"
    r"psykisk\w*|skolskötersk\w*|skolläkar\w*|sjukhus\w*|recept\w*|bup|adhd|autism|terapi\w*|sjukvård\w*|"
    r"självskad\w*|suicid\w*|självmord\w*)\b",
    re.I,
)
_SV_MANADER = {
    "jan": 1, "januari": 1, "feb": 2, "februari": 2, "mar": 3, "mars": 3,
    "apr": 4, "april": 4, "maj": 5, "jun": 6, "juni": 6, "jul": 7, "juli": 7,
    "aug": 8, "augusti": 8, "sep": 9, "sept": 9, "september": 9,
    "okt": 10, "oktober": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_SV_DATUM_RE = re.compile(
    r"\b(\d{1,2})\s+(januari|jan|februari|feb|mars|mar|april|apr|maj|juni|jun|juli|jul|"
    r"augusti|aug|september|sept|sep|oktober|okt|november|nov|december|dec)(?:\s+(\d{4}))?\b",
    re.I,
)
_ISO_DATUM_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_KLOCKSLAG_KL_RE = re.compile(r"\bkl\.?\s*(\d{1,2})[:.](\d{2})\b", re.I)
_KLOCKSLAG_KLOCKAN_RE = re.compile(r"\bklockan\s+(\d{1,2})(?:[:.](\d{2}))?\b", re.I)
_KLOCKSLAG_TIDEN_RE = re.compile(r"\bvid\s+(\d{1,2})-tiden\b", re.I)
_KLOCKSLAG_FRIST_RE = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")

_ANTECKNING_SYSTEM = (
    "Du hjälper skolpersonal på en svensk skola att göra en fullständig tjänsteanteckning i diariet utifrån "
    "personalens råa anteckning. En bra tjänsteanteckning innehåller alltid datum, klockslag, vem som skrivit "
    "anteckningen (sparas automatiskt), vilka som deltog, en kortfattad redogörelse för sakuppgifterna samt vad "
    "man kom överens om (nästa steg).\n"
    "Svara bara med JSON: {\"text\": \"...\", \"med_vem\": \"...\", \"nasta_steg\": \"...\", "
    "\"typ\": \"TELEFON\"|\"MOTE\"|\"BESOK\"|\"ANNAT\"|\"\", \"datum\": \"ÅÅÅÅ-MM-DD\" eller \"\", "
    "\"klockslag\": \"TT:MM\" eller \"\", \"rubrik\": \"...\", \"process_kod\": \"...\", \"kommentar\": \"...\"}.\n"
    "VIKTIGASTE REGELN — skilj på själva handlingen (text, med_vem, nasta_steg) och diarierubriken (rubrik):\n"
    "1. text (sakuppgifter/redogörelse i PDF-handlingen — INTE det offentliga diariet): "
    "Skriv om till en kortfattad, saklig och tydlig redogörelse på korrekt svenska. "
    "BEHÅLL ALLTID ALLA PERSONNAMN på elever, vårdnadshavare, personal och andra personer, samt klasser, relationer, "
    "datum, klockslag, telefonnummer, citat och överenskommelser från personalens anteckning. "
    "TA ALDRIG BORT personnamn och ersätt ALDRIG namn med 'elev', 'vårdnadshavare' eller '[namn]' i text! "
    "Om 'Markerade elever' anges nedan och elevens namn inte redan står i anteckningen, väv gärna in elevens namn "
    "och klass naturligt i text (t.ex. 'gällande eleven Alma Asp (4B)') om det tillför tydlighet. "
    "Är texten redan saklig, tydlig och innehåller namnen, svara med tom sträng \"\".\n"
    "2. med_vem (Deltagare — står bara inne i PDF-handlingen): vilka som deltog i samtalet/mötet/händelsen, "
    "med BEVARADE personnamn och roller om de står i texten (t.ex. 'Karin Lind, vårdnadshavare till Alma Asp'). "
    "Framgår det inte vilka som deltog, svara med tom sträng \"\". Gissa aldrig.\n"
    "3. nasta_steg (Överenskommelse / nästa steg — står bara inne i PDF-handlingen): vad man kom överens om eller "
    "vad som ska hända härnäst (med bevarade namn/tider om de står i texten, t.ex. 'Köket får uppdaterad allergilista "
    "senast torsdag'). Framgår ingen överenskommelse eller nästa steg i anteckningen, svara med tom sträng \"\" — "
    "hitta ALDRIG på ett nästa steg!\n"
    "4. typ: välj TELEFON (telefonsamtal), MOTE (möte), BESOK (besök) eller ANNAT BARA om det framgår av texten. "
    "Framgår det inte (t.ex. bara 'pratade med'), svara med tom sträng \"\".\n"
    "5. datum: ange ÅÅÅÅ-MM-DD (aldrig senare än dagens datum) BARA om datum eller relativ dag ('i dag', 'igår', "
    "'i fredags', '3 dec') nämns i texten. Nämns inget datum, svara med tom sträng \"\". Gissa aldrig datum.\n"
    "6. klockslag: ange TT:MM i 24-timmarsformat (t.ex. '14:15') BARA om klockslag eller tidpunkt på dagen står i "
    "texten (t.ex. 'kl 14.15', 'klockan 9'). Nämns inget klockslag, svara med tom sträng \"\". Gissa aldrig klockslag.\n"
    "7. rubrik (DET ENDA FÄLTET som syns i det offentliga diariet): kort, neutral diarierubrik på högst 80 tecken, "
    "HELT UTAN personnamn på elever/vårdnadshavare/privatpersoner, personnummer, telefonnummer, e-post eller "
    "känsliga diagnoser (t.ex. 'Telefonsamtal med vårdnadshavare om utflykt – 4B'). Ingen punkt på slutet. "
    "Är texten för vag för rubrik, lämna \"\".\n"
    "8. process_kod: om en processlista anges och en process passar tydligt, ange dess kod; annars \"\".\n"
    "9. kommentar: 1–2 korta, hjälpsamma meningar på enkel svenska."
)


_EJ_NAMN_ORD = {
    "ringde", "ringt", "pratade", "talade", "träffade", "träffades", "mötte", "skrev", "mejlade", "skickade",
    "idag", "igår", "förrgår", "imorgon", "måndag", "tisdag", "onsdag", "torsdag", "fredag", "lördag", "söndag",
    "januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober", "november", "december",
    "telefonsamtal", "samtal", "möte", "besök", "anteckning", "tjänsteanteckning", "vårdnadshavare", "förälder",
    "föräldrar", "elev", "eleven", "elever", "skolan", "skola", "förskola", "förskolan", "fritids", "fritidshem",
    "fritidshemmet", "rektor", "rektorn", "mentor", "lärare", "skolsköterska", "skolsköterskan", "elevhälsan",
    "socialtjänsten", "polisen", "skolinspektionen", "kommunen", "klass", "årskurs", "efter", "under", "inför",
    "med", "till", "från", "vid", "på", "om", "den", "det", "en", "ett", "vi", "jag", "hon", "han", "hen", "de",
    "här", "där", "när", "men", "och", "att", "som", "har", "hade", "ska", "skulle", "kan", "kunde", "fick",
    "får", "kom", "gick", "var", "blev", "blir", "inte", "också", "sedan", "överenskommelse", "nationella",
}
_NAMN_PAR_RE = re.compile(r"\b([A-ZÅÄÖ][a-zåäöéèü\-]{1,24})\s+([A-ZÅÄÖ][a-zåäöéèü\-]{1,24})\b")
_MASK_PLATSHÅLLARE_RE = re.compile(r"\[(?:namn|elev|vårdnadshavare|person|anonym\w*)\]", re.I)


def _namn_tappades(original_text, forslag_text, valda_elever=()):
    """Deterministisk spärr (TA9): returnerar True om AI-förslaget tvättade bort personnamn ur originaltexten."""
    if not forslag_text:
        return False
    orig = str(original_text or "")
    fors = str(forslag_text or "")
    fors_low = fors.lower()
    if _MASK_PLATSHÅLLARE_RE.search(fors) and not _MASK_PLATSHÅLLARE_RE.search(orig):
        return True

    # 1. Varje flerspråkigt/tvåordigt personnamn i originaltexten (t.ex. "Karin Lind", "Alma Asp") måste finnas kvar.
    for w1, w2 in _NAMN_PAR_RE.findall(orig):
        if w1.lower() in _EJ_NAMN_ORD or w2.lower() in _EJ_NAMN_ORD:
            continue
        if not (re.search(r"\b" + re.escape(w1.lower()) + r"\b", fors_low)
                and re.search(r"\b" + re.escape(w2.lower()) + r"\b", fors_low)):
            return True

    # 2. Markerade elever som redan stod med namn i originaltexten får aldrig försvinna i förslaget.
    orig_low = orig.lower()
    for ev in (valda_elever or ()):
        namn_del = re.sub(r"\s*\([^)]*\)\s*$", "", str(ev or "")).strip()
        delar = [d.lower() for d in re.findall(r"[^\W\d_]{2,}", namn_del) if d.lower() not in _EJ_NAMN_ORD]
        if delar and all(re.search(r"\b" + re.escape(d) + r"\b", orig_low) for d in delar):
            if not all(re.search(r"\b" + re.escape(d) + r"\b", fors_low) for d in delar):
                return True
    return False


def _hitta_anteckning_typ(text):
    """Deterministisk tolkning av anteckningstyp enbart när nyckelord tydligt anger sorten."""
    txt = str(text or "")
    if _ANT_TELEFON_ORD.search(txt):
        return "TELEFON"
    if _ANT_MOTE_ORD.search(txt):
        return "MOTE"
    if _ANT_BESOK_ORD.search(txt):
        return "BESOK"
    return ""


def _hitta_anteckning_datum(text, idag_d):
    """Deterministisk tolkning av explicit eller relativt datum (aldrig i framtiden)."""
    from datetime import date, timedelta

    txt = str(text or "")
    m_iso = _ISO_DATUM_RE.search(txt)
    if m_iso:
        try:
            d = date.fromisoformat(m_iso.group(1))
            if date(2000, 1, 1) <= d <= idag_d:
                return d.isoformat()
        except ValueError:
            pass
    m_sv = _SV_DATUM_RE.search(txt)
    if m_sv:
        dag = int(m_sv.group(1))
        man = _SV_MANADER.get(m_sv.group(2).lower())
        ar = int(m_sv.group(3)) if m_sv.group(3) else idag_d.year
        if man:
            try:
                d = date(ar, man, dag)
                if not m_sv.group(3) and d > idag_d:
                    d = date(ar - 1, man, dag)
                if date(2000, 1, 1) <= d <= idag_d:
                    return d.isoformat()
            except ValueError:
                pass
    if re.search(r"\bi\s*förrgår\b|\bförrgår\b", txt, re.I):
        return (idag_d - timedelta(days=2)).isoformat()
    if re.search(r"\bi\s*går\b|\bigår\b", txt, re.I):
        return (idag_d - timedelta(days=1)).isoformat()
    if re.search(r"\bi\s*dag\b|\bidag\b", txt, re.I):
        return idag_d.isoformat()
    return ""


def _hitta_anteckning_klockslag(text):
    """Deterministisk tolkning av klockslag i anteckningstext (TA10), normaliserat till TT:MM."""
    txt = str(text or "")
    for pat in (_KLOCKSLAG_KL_RE, _KLOCKSLAG_KLOCKAN_RE, _KLOCKSLAG_TIDEN_RE, _KLOCKSLAG_FRIST_RE):
        m = pat.search(txt)
        if m:
            tim = int(m.group(1))
            min_ = int(m.group(2)) if m.lastindex and m.lastindex >= 2 and m.group(2) is not None else 0
            if 0 <= tim <= 23 and 0 <= min_ <= 59:
                return f"{tim:02d}:{min_:02d}"
    return ""


def _saker_anteckning_klockslag(varde):
    """Validera och normalisera ett föreslaget klockslag ('14.15' / '9:30' / 'kl 14:15') till 'TT:MM', annars ''."""
    ren = re.sub(r"^(?:kl\.?|klockan)\s*", "", str(varde or "").strip(), flags=re.I)
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", ren)
    if not m:
        return ""
    tim, min_ = int(m.group(1)), int(m.group(2))
    return f"{tim:02d}:{min_:02d}" if (0 <= tim <= 23 and 0 <= min_ <= 59) else ""


def _saker_anteckning_datum(varde, idag_d):
    """Validera att ett föreslaget datum är ett riktigt ISO-datum som inte ligger i framtiden."""
    from datetime import date

    ren = str(varde or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ren):
        return ""
    try:
        d = date.fromisoformat(ren)
    except ValueError:
        return ""
    return d.isoformat() if date(2000, 1, 1) <= d <= idag_d else ""


def _saker_anteckning_rubrik(forslag, valda_elever=(), original_text=""):
    """Säkerställ att en föreslagen rubrik för tjänsteanteckning är kort, neutral och helt fri från personnamn."""
    from .service import validate_beskrivning

    ren = " ".join(str(forslag or "").split()).rstrip(".")
    if not ren or len(ren) > KORT or validate_beskrivning(ren):
        return ""
    ren_low = ren.lower()
    for ev in (valda_elever or ()):
        namn_del = re.sub(r"\s*\([^)]*\)\s*$", "", str(ev or "")).strip()
        for d in re.findall(r"[^\W\d_]{2,}", namn_del):
            dl = d.lower()
            if dl not in _EJ_NAMN_ORD and re.search(r"\b" + re.escape(dl) + r"\b", ren_low):
                return ""
    for w1, w2 in _NAMN_PAR_RE.findall(str(original_text or "")):
        if w1.lower() in _EJ_NAMN_ORD or w2.lower() in _EJ_NAMN_ORD:
            continue
        if (re.search(r"\b" + re.escape(w1.lower()) + r"\b", ren_low)
                or re.search(r"\b" + re.escape(w2.lower()) + r"\b", ren_low)):
            return ""
    return ren


async def anteckning_utkast(text, idag=None, processer=(), valda_elever=(), personalingang=False, vanta=45):
    """Lokal AI-analys av en tjänsteanteckning (TA3 + TA9, beslut av användaren 2026-12-07).
    Föreslår saklig formulering med BEVARADE personnamn (och väver vid behov in markerade elever), fyller i fält som
    framgår av texten, skriver en strikt namnfri diarierubrik och markerar obligatoriska fält som saknas.
    Sparar ingenting i databasen."""
    from datetime import date
    from .service import stockholm_now

    text = (text or "").strip()
    idag_d = date.fromisoformat(idag) if idag else stockholm_now().date()
    giltiga_processer = [(str(k).strip(), str(n).strip()) for k, n in (processer or ()) if str(k).strip()]
    process_koder = {k for k, _ in giltiga_processer}
    elever_lista = [" ".join(str(e or "").split())[:120] for e in (valda_elever or ()) if str(e or "").strip()]

    varningar = []
    if _ANT_HALSA_ORD.search(text):
        if personalingang:
            varningar.append(
                "Anteckningen verkar innehålla hälsouppgifter. Skriv bara det skolan behöver för skoldagen — ren vård- "
                "eller journalinformation hör hemma hos skolsköterskan (patientdatalagen). Registratorn sekretessmarkerar handlingen."
            )
        else:
            varningar.append(
                "Anteckningen verkar innehålla uppgifter om hälsa — kontrollera sekretessmarkering (t.ex. OSL 21:1 eller 23:2) efter registrering."
            )
    if _ANMAL_OROS_ORD.search(text):
        varningar.append(
            "Vid misstanke om att ett barn far illa har du en egen lagstadgad skyldighet att genast göra en orosanmälan till "
            "socialtjänsten (19 kap. 1 § SoL / 29 kap. 13 § skollagen)."
        )

    det_typ = _hitta_anteckning_typ(text)
    det_datum = _hitta_anteckning_datum(text, idag_d)
    det_klockslag = _hitta_anteckning_klockslag(text)
    typ = det_typ
    datum = det_datum
    klockslag = det_klockslag
    rubrik = ""
    med_vem = ""
    nasta_steg = ""
    process_kod = ""
    forslag_text = ""
    kommentar = ""
    ai_svarade = False
    ai_fel = ""

    proc_rad = (
        "\nTillgängliga processer (ange exakt kod i process_kod om tydlig, annars \"\"):\n"
        + "\n".join(f"- {k}: {n}" for k, n in giltiga_processer[:40])
        + "\n"
        if giltiga_processer else "\nLämna process_kod som tom sträng \"\".\n"
    )
    elev_rad = (
        "\nMarkerade elever i formuläret (följer med i handlingen — väv gärna in namn och klass i text om det inte redan står där, men ALDRIG i rubrik): "
        + ", ".join(elever_lista) + "\n"
        if elever_lista else ""
    )
    prompt = (
        f"Dagens datum: {idag_d.isoformat()}\n"
        + elev_rad
        + proc_rad
        + f"\nPersonalens anteckning:\n{text[:4000]}\n"
    )
    schema = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "maxLength": 4000},
            "med_vem": {"type": "string", "maxLength": 200},
            "nasta_steg": {"type": "string", "maxLength": 1000},
            "typ": {"type": "string", "enum": ["TELEFON", "MOTE", "BESOK", "ANNAT", ""]},
            "datum": {"type": "string", "maxLength": 10},
            "klockslag": {"type": "string", "maxLength": 10},
            "rubrik": {"type": "string", "maxLength": KORT},
            "process_kod": {"type": "string", "maxLength": 20},
            "kommentar": {"type": "string", "maxLength": 400},
        },
        "required": ["text", "med_vem", "nasta_steg", "typ", "datum", "klockslag", "rubrik", "process_kod", "kommentar"],
    }

    try:
        svar = await _llm(prompt, _ANTECKNING_SYSTEM, schema, vanta=vanta)
        svar.update(utan_kon_ai({k: svar.get(k) for k in ("text", "med_vem", "nasta_steg", "rubrik")}, text))
        ai_svarade = True
        ai_typ = str(svar.get("typ") or "").strip().upper()
        typ = ai_typ if ai_typ in ("TELEFON", "MOTE", "BESOK", "ANNAT") else det_typ
        rubrik = _saker_anteckning_rubrik(svar.get("rubrik"), valda_elever=elever_lista, original_text=text)
        datum = _saker_anteckning_datum(svar.get("datum"), idag_d) or det_datum
        klockslag = _saker_anteckning_klockslag(svar.get("klockslag")) or det_klockslag
        med_vem = " ".join(str(svar.get("med_vem") or "").split())[:200]
        nasta_steg = " ".join(str(svar.get("nasta_steg") or "").split())[:1000]
        ai_proc = str(svar.get("process_kod") or "").strip()
        process_kod = ai_proc if ai_proc in process_koder else ""
        ai_txt = str(svar.get("text") or "").strip()
        if ai_txt and len(ai_txt) >= 5 and not _lika(ai_txt, text):
            if not _namn_tappades(text, ai_txt, valda_elever=elever_lista):
                forslag_text = ai_txt
        kommentar = str(svar.get("kommentar") or "").strip()
    except Exception as e:
        print(f"anteckning_utkast misslyckades: {type(e).__name__}: {e}")
        ai_fel = "timeout" if isinstance(e, TimeoutError) else "fel"
        kommentar = (
            "AI-stödet stod i kö och hann inte svara just nu. Fyll i de markerade obligatoriska fälten manuellt så kan du spara direkt."
            if ai_fel == "timeout" else
            "AI-stödet svarar inte just nu. Fyll i de markerade obligatoriska fälten manuellt så kan du spara direkt."
        )

    saknade = [
        falt for falt, varde in (
            ("typ", typ),
            ("datum", datum),
            ("klockslag", klockslag),
            ("rubrik", rubrik),
            ("med_vem", med_vem),
            ("nasta_steg", nasta_steg),
        )
        if not varde
    ]
    return {
        "typ": typ,
        "rubrik": rubrik,
        "datum": datum,
        "klockslag": klockslag,
        "med_vem": med_vem,
        "nasta_steg": nasta_steg,
        "process_kod": process_kod,
        "text": forslag_text,
        "saknade": saknade,
        "varningar": varningar,
        "kommentar": kommentar,
        "ai_svarade": ai_svarade,
        "ai_fel": ai_fel,
    }
