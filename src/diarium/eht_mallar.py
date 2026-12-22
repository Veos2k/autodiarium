"""Formulär (mallar) för uppgifterna i elevärenden (användaren 2026-10-21).

Varje fast uppgift (service.UPPGIFTSMALLAR) har en mall: fält med val där det går och fritext med Formulera om där
människan måste skriva (samtal, möten, mejl). AI-stödet fyller i ett utkast (eht_ai.py); människan granskar och
klickar på knappen. Det som fylls i sparas som en upprättad handling (PDF) i ärendet och som JSON på uppgiften
(arende_uppgift.data), och knappen gör det som uppgiften kräver: meddelar rektorn, skickar anmälan till
huvudmannen, lägger åtgärderna som uppgifter eller öppnar en ny runda åtgärder.

Fälttyper: datum, rad (en rad text), text (flera rader, Formulera om med AI-stödet), val (en i listan), flerval, deltagare (flera av
ärendets deltagare), rader (en tabell med underfält; man lägger till och tar bort rader, högst RADER_MAX; `antal` är hur många AI-stödet
högst föreslår; tomma rader hoppas över).
"""
import json
from datetime import datetime

PLATSER = ("Klassrummet", "Korridoren", "Skolgården", "Fritidshemmet", "Matsalen", "Omklädningsrummet", "Toaletten",
           "Idrottshallen", "På nätet eller i mobilen", "På väg till eller från skolan", "Utflykt eller resa", "Annan plats")
FORSKOLA_PLATSER = ("Avdelningen", "Förskolegården", "Tamburen", "Vilorummet")
FORMER = ("Ord (verbalt)", "Fysiskt (slag, sparkar, knuffar)", "Utfrysning", "På nätet eller i mobilen", "Hot",
          "Sexuella trakasserier", "Förstörd eller tagen egendom", "Annat")
GRUNDER = ("Nej, ingen diskrimineringsgrund", "Kön", "Könsöverskridande identitet eller uttryck", "Etnisk tillhörighet",
           "Religion eller annan trosuppfattning", "Funktionsnedsättning", "Sexuell läggning", "Ålder")
ALLVAR = ("Eleven upplever sig kränkt", "Allvarlig kränkning", "Upprepad kränkning",
          "Kränkning av någon i personalen")
BEDOMNING = ("Ja, eleven har blivit kränkt", "Ja, eleven har blivit trakasserad (diskrimineringslagen)",
             "Nej, det var inte en kränkning", "Det går inte att avgöra")
ATGARDER = ("Samtal med eleven som kränkt", "Samtal med vårdnadshavare", "Ökad vuxennärvaro på platsen",
            "Ändrad placering eller ändrade grupper", "Kontakt med elevhälsan (kurator)", "Arbete i klassen om bemötande",
            "Uppföljningssamtal med den utsatta eleven", "Utvecklingssamtal om studiero och trygghet",
            "Disciplinär åtgärd (skollagen 5 kap.)", "Anmälan till socialtjänsten", "Polisanmälan", "Egen åtgärd")
# Användaren 2026-10-26: tillsägelsen och samtalet direkt vid händelsen är en åtgärd som redan är gjord. Den står bland
# åtgärderna och blir en uppgift som redan är klar (eht.verkan), inte en uppgift som blir försenad.
ATGARD_LAGE = ("Ska göras", "Redan gjord")
SATT = ("Samtal", "Möte", "Mejl", "Telefon", "Brev")
JA_NEJ = ("Ja", "Nej")
FUNGERAR = ("Ja, det har slutat", "Delvis", "Nej, det fortsätter")
NASTA = ("Avsluta ärendet", "Nya åtgärder behövs")
FRANVARO_OMFATTNING = ("Under 10 procent", "10–20 procent", "Över 20 procent", "Lång sammanhängande frånvaro")
FRANVARO_ORSAKER = ("Hälsa", "Skolsituationen (studier, stöd)", "Relationer med andra elever", "Hemförhållanden",
                    "Ingen känd orsak", "Annat")
HEMKOMMUN_SATT = ("E-tjänst", "Rekommenderat brev", "Säker e-post", "Telefon eller möte", "Annat")
# Skadegörelse (användaren 2026-10-23). Skollagen 5 kap. 9 § (lag 2025:729): vid en allvarligare förseelse ska rektorn
# se till att saken utreds, i samråd med vårdnadshavarna; 10 §: åtgärder så att eleven ändrar sitt beteende.
SKADA_PLATSER = ("Klassrummet", "Korridoren", "Skolgården", "Fritidshemmet", "Matsalen", "Toaletten", "Omklädningsrummet",
                 "Idrottshallen", "Skolans fasad eller utemiljö", "Annan elevs eller personals saker", "Annan plats")
VET_INTE = ("Ja", "Nej", "Inte bestämt än")
SARSKILT_STOD = ("Nej", "Ja, en utredning om särskilt stöd inleds")
SKADA_ATGARDER = ("Samtal med eleven", "Samtal med vårdnadshavare", "Kontakt med elevhälsan (kurator)",
                  "Ökad vuxennärvaro på platsen", "Disciplinär åtgärd (skollagen 5 kap.)", "Krav på ersättning för skadan",
                  "Utredning om särskilt stöd (3 kap. 7 §)", "Anmälan till socialtjänsten", "Polisanmälan", "Egen åtgärd")

# Rader (samtal, frågor, åtgärder) går att lägga till och ta bort, så många som behövs (användaren 2026-10-24 kväll).
# RADER_MAX är bara ett tak mot fel; "antal" är hur många rader AI-stödet högst föreslår.
RADER_MAX = 30

_SAMTAL = {"namn": "samtal", "typ": "rader", "etikett": "Samtal och möten", "antal": 4, "rad": "Samtal",
           "lagg_till": "Lägg till samtal",
           "hjalp": "En rad per samtal. Skriv det viktigaste som sades; Formulera om med AI-stödet gör texten saklig.",
           "falt": [{"namn": "med", "typ": "rad", "etikett": "Med vem", "lista": "deltagare"},
                    {"namn": "datum", "typ": "datum", "etikett": "Datum"},
                    {"namn": "satt", "typ": "val", "etikett": "Hur", "val": SATT},
                    {"namn": "text", "typ": "text", "etikett": "Vad sades", "renskriv": True}]}

# Frågorna i utredningen (användaren 2026-10-23): en fråga per rad, med vem den ställs till och ett svar, så att det är
# lätt att ta dem en i taget. AI-stödet föreslår vem och fråga ("ai": False: svaret skriver bara människan).
_FRAGOR = {"namn": "fragor", "typ": "rader", "etikett": "Frågor att ställa", "antal": 8, "rad": "Fråga", "lagg_till": "Lägg till fråga",
           "vem": "AI-stödet föreslår frågorna, du skriver svaren",
           "hjalp": "Frågor som hjälper er att förstå varför det hände och vad som skulle göra det bättre för eleverna. "
                    "Ändra, ta bort eller lägg till frågor. Skriv svaret under varje fråga; stödord räcker. Frågorna "
                    "skickas inte till någon. Vill ni fråga anmälaren, använd Be anmälaren om mer information på "
                    "ärendets sida.",
           "falt": [{"namn": "till", "typ": "rad", "etikett": "Till vem", "lista": "deltagare"},
                    {"namn": "fraga", "typ": "rad", "etikett": "Fråga"},
                    {"namn": "svar", "typ": "text", "etikett": "Svar", "renskriv": True, "ai": False}]}

# Vilken sorts uppgift det är, för märket i listan Väntar på dig (användaren 2026-10-24: "någon typ av markering om
# det är en uppföljning, något att bestämma, utreda, informera"). (nyckel för färgen, text på märket).
SORT = {
    "INFORMERA_REKTOR": ("informera", "Dokumentera"), "DOKUMENTERA_SKADA": ("informera", "Dokumentera"),
    "ANMAL_HUVUDMAN": ("anmala", "Anmäla"), "ANMAL_HUVUDMAN_FRANVARO": ("anmala", "Anmäla"),
    "UNDERRATTA_HEMKOMMUN": ("anmala", "Hemkommun"),
    "UTRED": ("utreda", "Utreda"), "UTRED_KLAGOMAL": ("utreda", "Utreda"), "UTRED_FRANVARO": ("utreda", "Utreda"),
    "UTRED_SKADA": ("utreda", "Utreda"),
    "ATGARDER": ("besluta", "Besluta åtgärder"), "ATGARDER_SKADA": ("besluta", "Besluta åtgärder"),
    "FOLJ_UPP": ("folja", "Följa upp"), "FOLJ_UPP_FRANVARO": ("folja", "Följa upp"), "FOLJ_UPP_SKADA": ("folja", "Följa upp"),
    "BEKRAFTA": ("svara", "Bekräfta"), "SVARA": ("svara", "Svara"), "SVAR_HUVUDMAN": ("anmala", "Svara huvudman"),
    "KARTLAGG_STOD": ("utreda", "Utreda"), "ATGARDSPROGRAM": ("besluta", "Åtgärdsprogram"),
    "FOLJ_UPP_STOD": ("folja", "Följa upp"),
}
ANNAN_SORT = ("annan", "Uppgift")


def uppgift_rad(text, mall):
    """En uppgift i listan: (sort, märkets text, rubrik, förklaring). Rubriken är formulärets korta titel; förklaringen
    är resten av uppgiftens text (det efter kolon, eller lagrummet inom parentes). None när den inte säger mer."""
    import re
    sort, etikett = SORT.get(mall or "", ANNAN_SORT)
    text = (text or "").strip()
    if mall not in MALLAR:
        # En fri uppgift står en gång (G42: "Åtgärd: Samtal …" stod förut också utan "Åtgärd:" under). Ett ord före
        # kolon blir märket.
        huvud, kolon, rest = text.partition(":")
        if kolon and rest.strip() and " " not in huvud.strip():
            return sort, huvud.strip(), rest.strip()[:1].upper() + rest.strip()[1:], None
        return sort, etikett, text, None
    rubrik = MALLAR[mall]["titel"]
    utan_lag = re.sub(r"\s*\([^)]*\)\s*$", "", text)
    if ":" in text:
        rest = text.split(":", 1)[1].strip()
    elif utan_lag.rstrip(".") != rubrik:
        rest = text  # uppgiftens hela text säger mer än rubriken
    else:
        m = re.search(r"\(([^)]*)\)\s*$", text)
        rest = m.group(1).strip() if m else ""
    rest = rest[:1].upper() + rest[1:] if rest else ""
    return sort, etikett, rubrik, (rest if rest and rest.rstrip(".") != rubrik else None)


MALLAR = {
    "INFORMERA_REKTOR": {
        # Förut "Informera rektorn" med en knapp som mejlade rektorn. Användaren 2026-10-24: rektorn får en kort notis
        # automatiskt när kränkningen anmäls (eht.meddela_rektor_krankning), så steget skickar inget. Fälten finns kvar:
        # statistiken (var och hur) och anmälan till huvudmannen bygger på dem.
        "titel": "Dokumentera vad som hände", "knapp": "Spara", "dokument": "Dokumentation av kränkande behandling",
        "hjalp": "Skriv ner vad som hände medan det är färskt. Det här steget skickar inget. Är kränkningen allvarlig, "
                 "upprepad eller gjord av någon i personalen får rektorn en kort notis med länk (skollagen 6 kap. 10 §).",
        "falt": [
            {"namn": "datum", "typ": "datum", "etikett": "När hände det?", "krav": True},
            {"namn": "allvar", "typ": "val", "etikett": "Vad gäller det?", "val": ALLVAR, "krav": True},
            {"namn": "plats", "typ": "val", "etikett": "Var hände det?", "val": PLATSER},
            {"namn": "former", "typ": "flerval", "etikett": "Hur?", "val": FORMER},
            {"namn": "inblandade", "typ": "deltagare", "etikett": "Vilka är inblandade?"},
            {"namn": "vad", "typ": "text", "etikett": "Vad har hänt?", "renskriv": True, "krav": True},
            {"namn": "direkt", "typ": "text", "etikett": "Vad gjorde personalen direkt?", "renskriv": True},
        ]},
    "ANMAL_HUVUDMAN": {
        "titel": "Anmäl till huvudman", "knapp": "Skicka anmälan till huvudman",
        "dokument": "Anmälan till huvudman om kränkande behandling",
        "hjalp": "Anmälan sparas i ärendet och huvudmannen får ett mejl med länk (adressen står under Inställningar).",
        "falt": [
            {"namn": "datum", "typ": "datum", "etikett": "När hände det?", "krav": True},
            {"namn": "plats", "typ": "val", "etikett": "Var hände det?", "val": PLATSER},
            {"namn": "former", "typ": "flerval", "etikett": "Hur?", "val": FORMER},
            {"namn": "allvar", "typ": "val", "etikett": "Vad gäller det?", "val": ALLVAR, "krav": True},
            {"namn": "sammanfattning", "typ": "text", "etikett": "Kort om vad som hänt", "renskriv": True, "krav": True},
            {"namn": "atgarder", "typ": "text", "etikett": "Vad skolan har gjort hittills", "renskriv": True},
            {"namn": "utredning_startad", "typ": "val", "etikett": "Har utredningen börjat?", "val": JA_NEJ},
        ]},
    # Styrelsen begär en redovisning (huvudman_ansvar.py, docs/plan/2026-11-15_huvudmannens_ansvar.md). Rektorn svarar
    # här; styrelsen läser svaret tvättat, utan namn (regel H5).
    "SVAR_HUVUDMAN": {
        "titel": "Svara huvudman", "knapp": "Skicka svaret till huvudman", "dokument": "Redovisning till huvudman",
        "hjalp": "Huvudmannen har bett om en redovisning. Svaret sparas som en handling i ärendet, och huvudmannen får ett "
                 "mejl med länk. Huvudmannen ser svaret utan namn och klasser: AI-stödet tar bort dem först.",
        "falt": [
            {"namn": "svar", "typ": "text", "etikett": "Svar till huvudman", "renskriv": True, "krav": True},
            {"namn": "atgarder", "typ": "text", "etikett": "Åtgärder och uppföljning", "renskriv": True},
        ]},
    "UTRED": {
        "titel": "Utred vad som har hänt", "knapp": "Spara utredningen", "dokument": "Utredning om kränkande behandling",
        "hjalp": "Prata med eleven, de inblandade och vårdnadshavarna. AI-stödet föreslår frågor och fyller i det som "
                 "står i ärendet; skriv in det som sades.",
        "falt": [
            _FRAGOR,
            _SAMTAL,
            {"namn": "plats", "typ": "val", "etikett": "Var hände det?", "val": PLATSER},
            {"namn": "former", "typ": "flerval", "etikett": "Hur?", "val": FORMER},
            {"namn": "grund", "typ": "val", "etikett": "Har det samband med en diskrimineringsgrund?", "val": GRUNDER},
            {"namn": "vad", "typ": "text", "etikett": "Vad har hänt, enligt utredningen?", "renskriv": True, "krav": True},
            {"namn": "bedomning", "typ": "val", "etikett": "Skolans bedömning", "val": BEDOMNING, "krav": True},
            {"namn": "motivering", "typ": "text", "etikett": "Varför bedömer skolan så?", "renskriv": True, "krav": True},
            {"namn": "vardnadshavare", "typ": "val", "etikett": "Har vårdnadshavarna fått veta?", "val": JA_NEJ, "krav": True},
        ]},
    "ATGARDER": {
        "titel": "Bestäm åtgärder", "knapp": "Spara åtgärderna", "dokument": "Beslut om åtgärder mot kränkande behandling",
        "hjalp": "Varje åtgärd blir en uppgift med datum. Vem som gör den kan vara vem som helst i personalen.",
        "falt": [
            {"namn": "atgarder", "typ": "rader", "etikett": "Åtgärder", "antal": 5, "rad": "Åtgärd", "lagg_till": "Lägg till åtgärd",
             "hjalp": "En åtgärd som redan är gjord, till exempel en tillsägelse och ett samtal direkt vid händelsen, "
                      "skrivs med Läge Redan gjord och datumet då den gjordes. Den blir en uppgift som redan är klar. "
                      "Ansvarig: den som ser till att åtgärden blir gjord. Det kan vara en annan än den som gör den, "
                      "till exempel rektorn när en lärare ska be en elev om ursäkt.",
             "falt": [{"namn": "atgard", "typ": "val", "etikett": "Åtgärd", "val": ATGARDER},
                      {"namn": "egen", "typ": "rad", "etikett": "Beskriv (vid egen åtgärd)"},
                      {"namn": "vem", "typ": "rad", "etikett": "Ansvarig", "lista": "personal"},
                      {"namn": "gjord", "typ": "val", "etikett": "Läge", "val": ATGARD_LAGE},
                      {"namn": "senast", "typ": "datum", "etikett": "Klart senast, eller när den gjordes"}]},
            {"namn": "inga", "typ": "text", "etikett": "Om inga fler åtgärder behövs: varför?", "renskriv": True},
        ]},
    "FOLJ_UPP": {
        "titel": "Följ upp", "knapp": "Spara uppföljningen", "dokument": "Uppföljning av åtgärder mot kränkande behandling",
        "hjalp": "Fråga eleven hur det är nu. Behövs mer görs en ny runda åtgärder; annars är ärendet klart att avsluta.",
        "falt": [
            _SAMTAL,
            {"namn": "fungerar", "typ": "val", "etikett": "Har kränkningarna upphört?", "val": FUNGERAR, "krav": True},
            {"namn": "eleven", "typ": "text", "etikett": "Hur upplever eleven det nu?", "renskriv": True, "krav": True},
            {"namn": "nasta", "typ": "val", "etikett": "Hur går vi vidare?", "val": NASTA, "krav": True},
        ]},
    "BEKRAFTA": {
        "titel": "Bekräfta att klagomålet kommit in", "knapp": "Spara bekräftelsen", "dokument": "Bekräftelse av klagomål",
        "falt": [
            {"namn": "datum", "typ": "datum", "etikett": "När bekräftades det?", "krav": True},
            {"namn": "satt", "typ": "val", "etikett": "Hur?", "val": SATT, "krav": True},
            {"namn": "text", "typ": "text", "etikett": "Vad skrev eller sade skolan?", "renskriv": True},
        ]},
    "UTRED_KLAGOMAL": {
        "titel": "Utred klagomålet", "knapp": "Spara utredningen", "dokument": "Utredning av klagomål",
        "falt": [
            _SAMTAL,
            {"namn": "vad", "typ": "text", "etikett": "Vad gäller klagomålet, och vad visar utredningen?", "renskriv": True, "krav": True},
            {"namn": "bedomning", "typ": "text", "etikett": "Skolans bedömning", "renskriv": True, "krav": True},
        ]},
    "SVARA": {
        "titel": "Svara den som klagade", "knapp": "Spara svaret", "dokument": "Svar på klagomål",
        "falt": [
            {"namn": "svar", "typ": "text", "etikett": "Svaret", "renskriv": True, "krav": True},
            {"namn": "satt", "typ": "val", "etikett": "Hur skickades svaret?", "val": SATT, "krav": True},
            {"namn": "datum", "typ": "datum", "etikett": "Datum", "krav": True},
        ]},
    "UTRED_FRANVARO": {
        "titel": "Utred frånvaron", "knapp": "Spara utredningen", "dokument": "Utredning av frånvaro",
        "falt": [
            {"namn": "omfattning", "typ": "val", "etikett": "Hur stor är frånvaron?", "val": FRANVARO_OMFATTNING, "krav": True},
            {"namn": "orsaker", "typ": "flerval", "etikett": "Möjliga orsaker", "val": FRANVARO_ORSAKER},
            _SAMTAL,
            {"namn": "plan", "typ": "text", "etikett": "Vad gör skolan nu?", "renskriv": True, "krav": True},
        ]},
    "ANMAL_HUVUDMAN_FRANVARO": {
        "titel": "Anmäl till huvudman", "knapp": "Skicka anmälan till huvudman",
        "dokument": "Anmälan till huvudman om utredning av frånvaro",
        "hjalp": "Huvudmannen läser det du skriver under Kort om läget. Skriv inga namn och ingen klass, skriv till exempel eleven.",
        "falt": [
            {"namn": "omfattning", "typ": "val", "etikett": "Hur stor är frånvaron?", "val": FRANVARO_OMFATTNING, "krav": True},
            {"namn": "sammanfattning", "typ": "text", "etikett": "Kort om läget", "renskriv": True, "krav": True},
        ]},
    "UNDERRATTA_HEMKOMMUN": {
        "titel": "Underrätta hemkommunen", "knapp": "Spara underrättelsen",
        "dokument": "Underrättelse till hemkommunen om frånvaroutredning",
        "hjalp": "Skollagen 7 kap. 22 §: när en utredning om en skolpliktig elevs frånvaro har inletts ska huvudmannen "
                 "snarast lämna uppgift om det till elevens hemkommun. Lämna uppgiften via kommunens säkra väg "
                 "(aldrig vanlig e-post med elevens namn) och dokumentera här när och hur det gjordes.",
        "falt": [
            {"namn": "hemkommun", "typ": "rad", "etikett": "Elevens hemkommun", "krav": True},
            {"namn": "datum", "typ": "datum", "etikett": "När underrättades hemkommunen?", "krav": True},
            {"namn": "satt", "typ": "val", "etikett": "Hur lämnades uppgiften?", "val": HEMKOMMUN_SATT, "krav": True},
            {"namn": "referens", "typ": "rad", "etikett": "Mottagare eller diarienummer hos hemkommunen (frivilligt)"},
            {"namn": "anteckning", "typ": "text", "etikett": "Anteckning (frivilligt)", "renskriv": True},
        ]},
    "FOLJ_UPP_FRANVARO": {
        "titel": "Följ upp frånvaron", "knapp": "Spara uppföljningen", "dokument": "Uppföljning av frånvaro",
        "falt": [
            {"namn": "fungerar", "typ": "val", "etikett": "Är eleven i skolan igen?", "val": FUNGERAR, "krav": True},
            {"namn": "text", "typ": "text", "etikett": "Hur ser det ut nu?", "renskriv": True, "krav": True},
            {"namn": "nasta", "typ": "val", "etikett": "Hur går vi vidare?", "val": NASTA, "krav": True},
        ]},
    "DOKUMENTERA_SKADA": {
        "titel": "Dokumentera skadan och informera rektorn", "knapp": "Informera rektorn nu",
        "dokument": "Dokumentation av skadegörelse och information till rektorn",
        "hjalp": "Skriv ner vad som har skadats medan det är färskt. Rektorn får en notis i diariet med länk till ärendet "
                 "(inget mejl: mejl till rektorn bara om kränkning).",
        "falt": [
            {"namn": "datum", "typ": "datum", "etikett": "När hände det?", "krav": True},
            {"namn": "plats", "typ": "val", "etikett": "Var hände det?", "val": SKADA_PLATSER},
            {"namn": "skadat", "typ": "text", "etikett": "Vad har skadats eller förstörts?", "renskriv": True, "krav": True},
            {"namn": "inblandade", "typ": "deltagare", "etikett": "Vilka är inblandade?"},
            {"namn": "vad", "typ": "text", "etikett": "Hur gick det till, enligt det ni vet nu?", "renskriv": True},
            {"namn": "kostnad", "typ": "rad", "etikett": "Ungefärlig kostnad, om den är känd"},
            {"namn": "direkt", "typ": "text", "etikett": "Vad gjorde personalen direkt?", "renskriv": True},
        ]},
    "UTRED_SKADA": {
        "titel": "Utred skadegörelsen", "knapp": "Spara utredningen", "dokument": "Utredning om skadegörelse",
        "hjalp": "Skollagen 5 kap. 9 §: rektorn ser till att saken utreds, i samråd med elevens vårdnadshavare. Låt eleven "
                 "berätta sin version. AI-stödet föreslår frågor; skriv in det som sades.",
        "falt": [
            _FRAGOR,
            _SAMTAL,
            {"namn": "vad", "typ": "text", "etikett": "Vad har hänt, enligt utredningen?", "renskriv": True, "krav": True},
            {"namn": "vardnadshavare", "typ": "val", "etikett": "Har ni haft samråd med vårdnadshavarna?", "val": JA_NEJ, "krav": True},
            {"namn": "sarskilt_stod", "typ": "val", "etikett": "Behövs en utredning om särskilt stöd?", "val": SARSKILT_STOD,
             "hjalp": "Skollagen 5 kap. 9 §: finns det tecken på att eleven kan behöva särskilt stöd (3 kap. 7 §) inleds "
                      "också en sådan utredning."},
            {"namn": "ersattning", "typ": "val", "etikett": "Begär skolan ersättning för skadan?", "val": VET_INTE,
             "hjalp": "Vårdnadshavare kan bli skyldiga att ersätta en skada som barnet orsakar genom ett brott "
                      "(skadeståndslagen 3 kap. 5 §). Det är huvudmannen som begär ersättningen."},
            {"namn": "polis", "typ": "val", "etikett": "Polisanmäler skolan?", "val": VET_INTE},
            {"namn": "bedomning", "typ": "text", "etikett": "Skolans bedömning", "renskriv": True, "krav": True},
        ]},
    "ATGARDER_SKADA": {
        "titel": "Bestäm åtgärder", "knapp": "Spara åtgärderna", "dokument": "Beslut om åtgärder efter skadegörelse",
        "hjalp": "Skollagen 5 kap. 10 §: utifrån utredningen ser rektorn till att åtgärder görs så att eleven ändrar sitt "
                 "beteende. Varje åtgärd blir en uppgift med datum.",
        "falt": [
            {"namn": "atgarder", "typ": "rader", "etikett": "Åtgärder", "antal": 5, "rad": "Åtgärd", "lagg_till": "Lägg till åtgärd",
             "hjalp": "En åtgärd som redan är gjord, till exempel en tillsägelse och ett samtal direkt vid händelsen, "
                      "skrivs med Läge Redan gjord och datumet då den gjordes. Den blir en uppgift som redan är klar. "
                      "Ansvarig: den som ser till att åtgärden blir gjord. Det kan vara en annan än den som gör den, "
                      "till exempel rektorn när en lärare ska be en elev om ursäkt.",
             "falt": [{"namn": "atgard", "typ": "val", "etikett": "Åtgärd", "val": SKADA_ATGARDER},
                      {"namn": "egen", "typ": "rad", "etikett": "Beskriv (vid egen åtgärd)"},
                      {"namn": "vem", "typ": "rad", "etikett": "Ansvarig", "lista": "personal"},
                      {"namn": "gjord", "typ": "val", "etikett": "Läge", "val": ATGARD_LAGE},
                      {"namn": "senast", "typ": "datum", "etikett": "Klart senast, eller när den gjordes"}]},
            {"namn": "inga", "typ": "text", "etikett": "Om inga fler åtgärder behövs: varför?", "renskriv": True},
        ]},
    "FOLJ_UPP_SKADA": {
        "titel": "Följ upp", "knapp": "Spara uppföljningen", "dokument": "Uppföljning av åtgärder efter skadegörelse",
        "hjalp": "Har åtgärderna hjälpt? Behövs mer görs en ny runda åtgärder; annars är ärendet klart att avsluta.",
        "falt": [
            _SAMTAL,
            {"namn": "fungerar", "typ": "val", "etikett": "Har beteendet ändrats?", "val": FUNGERAR, "krav": True},
            {"namn": "text", "typ": "text", "etikett": "Hur ser det ut nu?", "renskriv": True, "krav": True},
            {"namn": "nasta", "typ": "val", "etikett": "Hur går vi vidare?", "val": NASTA, "krav": True},
        ]},
    "KARTLAGG_STOD": {
        "titel": "Utred behovet av särskilt stöd", "knapp": "Spara utredningen",
        "dokument": "Utredning om särskilt stöd (skollagen 3 kap. 7 §)",
        "hjalp": "Skollagen 3 kap. 7 §: kartlägg elevens skolsituation och gör en pedagogisk bedömning av om eleven har "
                 "behov av särskilt stöd.",
        "falt": [
            {"namn": "utredning_datum", "typ": "datum", "etikett": "När började utredningen?", "krav": True},
            _SAMTAL,
            {"namn": "kartlaggning", "typ": "text", "etikett": "Kartläggning av elevens skolsituation",
             "renskriv": True, "krav": True},
            {"namn": "pedagogisk_bedomning", "typ": "val", "etikett": "Pedagogisk bedömning", "krav": True,
             "val": ("Behov av särskilt stöd finns", "Behov av särskilt stöd finns inte (extra anpassningar räcker)")},
            {"namn": "motivering", "typ": "text", "etikett": "Skäl för bedömningen", "renskriv": True, "krav": True},
        ]},
    "ATGARDSPROGRAM": {
        "titel": "Besluta om åtgärdsprogram", "knapp": "Spara åtgärdsprogrammet",
        "dokument": "Åtgärdsprogram (skollagen 3 kap. 9 §)",
        "hjalp": "Skollagen 3 kap. 9 §: ange vilka behov som ska tillgodoses, vilka åtgärder som vidtas, vem som ansvarar "
                 "och när programmet ska följas upp.",
        "falt": [
            {"namn": "mal", "typ": "text", "etikett": "Mål och vilka behov som ska tillgodoses",
             "renskriv": True, "krav": True},
            {"namn": "atgarder", "typ": "text", "etikett": "Åtgärder, ansvarig och när de ska följas upp",
             "renskriv": True, "krav": True},
            {"namn": "samrad", "typ": "val", "etikett": "Har elev och vårdnadshavare getts möjlighet att delta?",
             "val": JA_NEJ, "krav": True},
            {"namn": "ansvarig_uppfoljning", "typ": "rad", "etikett": "Ansvarig för uppföljning", "lista": "personal"},
        ]},
    "FOLJ_UPP_STOD": {
        "titel": "Följ upp åtgärdsprogrammet", "knapp": "Spara uppföljningen",
        "dokument": "Uppföljning av åtgärdsprogram (skollagen 3 kap. 9 §)",
        "hjalp": "Har åtgärderna hjälpt eleven? Behövs nya åtgärder görs en ny runda; annars är ärendet klart att avsluta.",
        "falt": [
            {"namn": "fungerar", "typ": "val", "etikett": "Har åtgärderna hjälpt eleven?", "val": FUNGERAR, "krav": True},
            {"namn": "text", "typ": "text", "etikett": "Resultat och elevens/vårdnadshavarnas syn",
             "renskriv": True, "krav": True},
            {"namn": "nasta", "typ": "val", "etikett": "Hur går vi vidare?", "val": NASTA, "krav": True},
        ]},
}
# Fälten som AI-stödet får fylla i: bara det som går att hämta ur ärendet (anmälan, mejl, anteckningar, tidigare
# formulär). Det som är ny information (vad som sades i ett samtal, hur det är nu, skolans bedömning) skriver
# människan själv; där fanns inget för AI-stödet att tillägga, bara att upprepa ärendet (användaren 2026-10-23).
# En mall som inte står här, eller har en tom lista, har ingen knapp "Fyll i med AI-stödet".
AI_FALT = {
    "INFORMERA_REKTOR": ("datum", "allvar", "plats", "former", "inblandade", "vad", "direkt"),
    # Samtal och "inga": det som personalen redan gjorde direkt vid händelsen, när det står i ärendet (användaren
    # 2026-10-25: "om det kan tolkas ifrån beskrivning osv att ett samtal ägt rum ... så ska det plockas upp av AI").
    "UTRED": ("fragor", "samtal", "plats", "former", "grund"),
    "ATGARDER": ("atgarder", "inga"),
    "SVARA": ("svar",),
    "UTRED_FRANVARO": ("omfattning", "orsaker"),
    "ANMAL_HUVUDMAN_FRANVARO": ("omfattning", "sammanfattning"),
    "DOKUMENTERA_SKADA": ("datum", "plats", "skadat", "inblandade", "vad", "kostnad", "direkt"),
    "UTRED_SKADA": ("fragor",),
    "ATGARDER_SKADA": ("atgarder",),
    "KARTLAGG_STOD": ("kartlaggning",),
}

# Rubriker i ett tomt textfält där människan skriver själv (knappen "Använd mallen"). Sedan formulerar AI-stödet om
# texten och behåller rubrikerna (användaren 2026-10-23: en mall med sektioner, sedan Formulera om).
MALLTEXTER = {
    ("UTRED", "vad"): "Vad eleven berättar:\n\nVad de inblandade berättar:\n\nVad personalen har sett:\n",
    ("UTRED", "motivering"): "Det som talar för:\n\nDet som talar emot:\n\nSkolans slutsats:\n",
    ("FOLJ_UPP", "eleven"): "Hur eleven har det nu:\n\nHar något hänt sedan åtgärderna?\n\nVad eleven själv vill ska hända:\n",
    ("UTRED_KLAGOMAL", "vad"): "Klagomålet gäller:\n\nVad utredningen visar:\n",
    ("UTRED_KLAGOMAL", "bedomning"): "Skolans bedömning:\n\nVad skolan gör nu:\n",
    ("UTRED_FRANVARO", "plan"): "Vad eleven och vårdnadshavarna säger:\n\nStöd och anpassningar som skolan sätter in:\n\n"
                                "När det följs upp:\n",
    ("UTRED_SKADA", "vad"): "Vad eleven berättar:\n\nVad andra berättar:\n\nVad personalen har sett:\n",
    ("UTRED_SKADA", "bedomning"): "Vad som har hänt:\n\nVarför det hände, så långt skolan vet:\n\nVad skolan gör nu:\n",
    ("FOLJ_UPP_SKADA", "text"): "Hur det har gått sedan åtgärderna:\n\nVad eleven och vårdnadshavarna säger:\n",
    ("FOLJ_UPP_FRANVARO", "text"): "Närvaron nu:\n\nVad eleven och vårdnadshavarna säger:\n\nVad som har hjälpt, och vad som inte har det:\n",
}


# Vad varje textfält är till för. AI-stödet läser det när det formulerar om texten eller skriver en mall, så att
# texten blir rätt för fältet och inte en allmän anteckning (användaren 2026-10-23: "Den skriver inte om korrekt").
SYFTE = {
    "vad": "vad som har hänt: när, var, vilka som var med och vad var och en säger. Skilj på vad olika personer "
           "berättar och vad personalen själv har sett.",
    "motivering": "skolans skäl för bedömningen. Kränkande behandling är ett uppträdande som, utan att vara "
                  "diskriminering, kränker en elevs värdighet (skollagen 6 kap. 3 §). Elevens upplevelse är "
                  "utgångspunkten, men skolan gör en egen bedömning utifrån det som har kommit fram. Här står skälen: vad "
                  "som talar för och emot, och skolans slutsats, inte vad som hände.",
    "bedomning": "skolans bedömning utifrån utredningen och vad skolan gör nu.",
    "eleven": "hur eleven själv upplever situationen nu, med elevens egna ord så långt det går.",
    "text": "hur läget är nu jämfört med när åtgärderna sattes in.",
    "plan": "vad skolan gör nu: stöd, anpassningar, vem som gör vad och när det följs upp.",
    "inga": "varför inga åtgärder behövs.",
    "skadat": "vad som har skadats eller förstörts, hur mycket, och vems det är (skolans eller en persons).",
    "direkt": "vad personalen gjorde på plats direkt efteråt.",
    "fragor.svar": "svaret på en fråga i utredningen, med den tillfrågades egna ord så långt det går.",
    "svar": "svaret till den som klagade: vad som utreddes, vad skolan kom fram till och vad skolan gör.",
    "sammanfattning": "en kort sammanfattning av vad som har hänt, till huvudmannen.",
    "atgarder": "vad skolan har gjort hittills.",
}
SAMTAL_SYFTE = "en anteckning om ett samtal{med}: vad som sades och av vem, i den ordning det sades, och vad ni kom överens om."


def textfalt(mall, namn):
    """Ett textfält i formuläret, med etikett och syfte. namn är fältets namn i formuläret, också i en rad
    ("samtal-0-text"). None om det inte är ett textfält med Formulera om."""
    for f in MALLAR.get(mall, {}).get("falt", []):
        if f["typ"] == "rader":
            for i in range(RADER_MAX):
                for u in f["falt"]:
                    if f"{f['namn']}-{i}-{u['namn']}" == namn and u["typ"] == "text" and u.get("renskriv"):
                        syfte = SAMTAL_SYFTE if f["namn"] == "samtal" else SYFTE.get(f"{f['namn']}.{u['namn']}", u["etikett"].lower() + ".")
                        return {"etikett": u["etikett"], "syfte": syfte, "rad": (f["namn"], i), "mall_fran_ai": f["namn"] == "samtal"}
        elif f["namn"] == namn and f["typ"] == "text" and f.get("renskriv"):
            return {"etikett": f["etikett"], "syfte": SYFTE.get(namn, f["etikett"].rstrip("?").lower() + "."),
                    "rad": None, "mall_fran_ai": namn not in AI_FALT.get(mall, ())}
    return None


def skriv_sjalv(mall):
    """Namnen på textfälten som människan skriver själv (med en mall från AI-stödet), i formulärets ordning,
    också raderna i en tabell ("samtal-0-text")."""
    ut = []
    for f in MALLAR.get(mall, {}).get("falt", []):
        namn = ([f"{f['namn']}-{i}-{u['namn']}" for i in range(RADER_MAX) for u in f["falt"]] if f["typ"] == "rader"
                else [f["namn"]])
        ut += [n for n in namn if (t := textfalt(mall, n)) and t["mall_fran_ai"]]
    return ut


# Mallar med fasta rubriker där AI-stödet bara skriver in vad skolan ska ta ställning till ({fraga}).
FRAGEMALLAR = {
    ("UTRED", "motivering"): "Det som talar för {fraga}:\n\nDet som talar emot {fraga}:\n\nSkolans slutsats:\n",
}


# Steg 2 i en utredning (användaren 2026-10-24: "när man fyllt i svaren på frågorna så bör AI fylla i vad har hänt,
# bedömning och motivering utifrån svaren och samtalen"). Svaren och samtalen som människan har skrivit är underlaget,
# så AI-stödet fyller bara i de här fälten när det finns svar (har_svar).
SVAR_FALT = {
    "UTRED": ("vad", "bedomning", "motivering"),
    "UTRED_SKADA": ("vad", "bedomning"),
    "UTRED_KLAGOMAL": ("vad", "bedomning"),
}


def svar_falt(mall):
    """Fälten som AI-stödet fyller i utifrån svaren och samtalen (SVAR_FALT), i formulärets ordning."""
    namn = SVAR_FALT.get(mall, ())
    return [f for f in MALLAR.get(mall, {}).get("falt", []) if f["namn"] in namn]


def grund_falt(mall):
    """Fälten som AI-stödet fyller i direkt, utifrån anmälan och de tidigare stegen (användaren 2026-10-24: "initialt
    ska bara allt annat fyllas i med information från tidigare steg"). I en utredning: allt AI-stödet får fylla i utom
    frågorna, som står under Utökad utredning. Annars samma som ai_falt."""
    if not SVAR_FALT.get(mall):
        return ai_falt(mall)
    namn = (set(AI_FALT.get(mall, ())) | set(SVAR_FALT[mall])) - {"fragor"}
    return [f for f in MALLAR.get(mall, {}).get("falt", []) if f["namn"] in namn]


def fragor_falt(mall):
    """Frågorna i en utredning (Utökad utredning), som en lista med ett fält, eller tom."""
    return [f for f in MALLAR.get(mall, {}).get("falt", []) if f["namn"] == "fragor"]


# Steg som bara rektorn gör (användaren 2026-10-24: "Steget där det står att det ska anmälas till huvudmannen är inte
# EHT:s uppgift utan det måste göras av rektorn. Den kan stå kvar i Uppgifter, men kan enbart godkännas från rektorns
# login.")
REKTORNS = {"ANMAL_HUVUDMAN", "ANMAL_HUVUDMAN_FRANVARO", "UNDERRATTA_HEMKOMMUN", "SVAR_HUVUDMAN",  # svaret till styrelsen: rektorn (2026-11-15)
            "ATGARDSPROGRAM",  # skollagen 3 kap. 9 §: rektorns beslut om åtgärdsprogram
            "SKOLA_BEKRAFTA", "SKOLA_SVARA"}  # klagomål till skolan: bara rektorn (KR1, användaren 2026-11-21)


def bara_rektorn(mall, user):
    """Får användaren inte göra steget, för att det är rektorns?"""
    return mall in REKTORNS and (user or {}).get("roll") != "BESLUTSFATTARE"


def har_svar(ifyllt):
    """Har människan skrivit något svar på en fråga eller något om ett samtal? Det är underlaget för steg 2."""
    return any(str(r.get("svar") or "").strip() for r in ifyllt.get("fragor") or [] if isinstance(r, dict)) or \
        any(str(r.get("text") or "").strip() for r in ifyllt.get("samtal") or [] if isinstance(r, dict))


def ai_falt(mall):
    """Fälten (i formulärets ordning) som AI-stödet får fylla i för mallen. Tom lista: ingen AI-knapp."""
    namn = AI_FALT.get(mall, ())
    return [f for f in MALLAR.get(mall, {}).get("falt", []) if f["namn"] in namn]


# Mallar vars knapp gör mer än att spara (eht.py utför det).
VERKAN = {"ANMAL_HUVUDMAN_FRANVARO": "anmal_huvudman", "ATGARDER": "atgarder", "FOLJ_UPP": "folj_upp",
          "DOKUMENTERA_SKADA": "informera_rektor", "ATGARDER_SKADA": "atgarder", "FOLJ_UPP_SKADA": "folj_upp",
          "FOLJ_UPP_FRANVARO": "folj_upp", "FOLJ_UPP_STOD": "folj_upp", "SVAR_HUVUDMAN": "svar_huvudman"}


def _idag():
    from .service import stockholm_now
    return stockholm_now().date().isoformat()


def _datum(v):
    v = str(v or "").strip()
    if not v:
        return ""
    datetime.strptime(v, "%Y-%m-%d")
    return v


_FORSKOLA_ATGARD_ERSATT = {
    "Samtal med eleven som kränkt": "Samtal med barnet (åldersanpassat)",
    "Arbete i klassen om bemötande": "Anpassning på avdelningen",
    "Uppföljningssamtal med den utsatta eleven": "Uppföljning med barnet och vårdnadshavare",
    "Utvecklingssamtal om studiero och trygghet": "Samtal om trygghet i barngruppen",
    "Samtal med eleven": "Samtal med barnet",
    "Utredning om särskilt stöd (3 kap. 7 §)": "Kartläggning av särskilt stöd i förskolan (8 kap. 9 §)",
}
_FORSKOLA_DOLDA_ATGARDER = ("Disciplinär åtgärd (skollagen 5 kap.)",)


def _forskola_text(text: str) -> str:
    """Anpassa en fältetikett eller hjälptext till förskolan (barn/barnet/avdelningen)."""
    if not text:
        return text
    for g, n in (
        ("elevens skolsituation", "barnets situation på förskolan"),
        ("elevens/vårdnadshavarnas", "barnets och vårdnadshavarnas"),
        ("elev och vårdnadshavare", "vårdnadshavare och barn"),
        ("eleverna", "barnen"),
        ("eleven", "barnet"),
        ("Eleven", "Barnet"),
        ("skolans bedömning", "förskolans bedömning"),
        ("Skolans bedömning", "Förskolans bedömning"),
        ("bedömer skolan", "bedömer förskolan"),
        ("skolan har gjort", "förskolan har gjort"),
        ("klassen", "avdelningen"),
    ):
        text = text.replace(g, n)
    return text


def mall_for_arende(mall_namn: str, forskola: bool = False, sparade_varden: dict | None = None) -> dict:
    """Returnera en kopia av mallen anpassad för ärendet (P3-IMP-06 + P3-EXT-01).

    För förskoleärenden:
    - Döljer 'Disciplinär åtgärd (skollagen 5 kap.)' (om den inte redan är sparad i sparade_varden).
    - Lägger förskoleplatser (Avdelningen, Förskolegården, Tamburen, Vilorummet) först i platslistan.
    - Anpassar etiketter och texter från elev/klass/skola till barn/avdelning/förskola, och 8 kap. 9 § för stöd.
    """
    import copy
    m = copy.deepcopy(MALLAR[mall_namn])
    if not forskola:
        return m
    sparade_atg = {
        r.get("atgard") for r in (sparade_varden or {}).get("atgarder") or [] if isinstance(r, dict) and r.get("atgard")
    }
    if mall_namn == "KARTLAGG_STOD":
        m["titel"] = "Kartlägg och utforma särskilt stöd i förskolan"
        m["dokument"] = "Kartläggning och utformning av särskilt stöd i förskolan (skollagen 8 kap. 9 §)"
        m["hjalp"] = ("Skollagen 8 kap. 9 §: barn som av fysiska, psykiska eller andra skäl behöver särskilt stöd i "
                      "sin utveckling ska ges det stöd som deras speciella behov kräver. Rektorn ansvarar för att "
                      "stödet utformas tillsammans med barnets vårdnadshavare.")
    elif mall_namn == "FOLJ_UPP_STOD":
        m["titel"] = "Följ upp stödet i förskolan"
        m["dokument"] = "Uppföljning av särskilt stöd i förskolan (skollagen 8 kap. 9 §)"
        m["hjalp"] = "Har stödet hjälpt barnet? Följ upp tillsammans med vårdnadshavarna."
    if m.get("hjalp"):
        m["hjalp"] = _forskola_text(m["hjalp"])

    def _anpassa_falt(f):
        if f.get("etikett"):
            f["etikett"] = _forskola_text(f["etikett"])
        if f.get("hjalp"):
            f["hjalp"] = _forskola_text(f["hjalp"])
        if f.get("namn") == "plats" and f.get("val"):
            f["val"] = tuple(dict.fromkeys((*FORSKOLA_PLATSER, *f["val"])))
        if f.get("namn") == "atgard" and f.get("val"):
            nya = []
            for v in f["val"]:
                if v in _FORSKOLA_DOLDA_ATGARDER:
                    if v in sparade_atg:
                        nya.append(v)
                    continue
                ny_v = _FORSKOLA_ATGARD_ERSATT.get(v, v)
                if v in sparade_atg and v != ny_v and v not in nya:
                    nya.append(v)
                if ny_v not in nya:
                    nya.append(ny_v)
            f["val"] = tuple(nya)
        if f.get("typ") == "rader":
            for uf in f.get("falt", []):
                _anpassa_falt(uf)

    for f in m.get("falt", []):
        _anpassa_falt(f)
    return m


def las_formular(mall, form, forskola=False, sparade_varden=None):
    """Läs och kontrollera ett postat formulär (form.getlist för flerval). Returnerar (data, fel), där fel är
    {fältnamn: text}. Värden som inte står i listan för ett val-fält vägras."""
    m = mall_for_arende(mall, forskola=forskola, sparade_varden=sparade_varden) if forskola else MALLAR[mall]
    data, fel = {}, {}
    getlist = getattr(form, "getlist", lambda k: [form[k]] if k in form else [])

    def ett(f, nyckel):
        v = " ".join(str(form.get(nyckel, "") or "").split()) if f["typ"] in ("rad", "val") else str(form.get(nyckel, "") or "").strip()
        if f["typ"] == "datum":
            try:
                return _datum(v)
            except ValueError:
                fel[nyckel] = "Skriv datumet som ÅÅÅÅ-MM-DD."
                return ""
        if f["typ"] == "val" and v and v not in f["val"]:
            fel[nyckel] = "Välj i listan."
            return ""
        return v[:8000]

    for f in m["falt"]:
        n = f["namn"]
        if f["typ"] in ("flerval", "deltagare"):
            v = [str(x) for x in getlist(n) if str(x).strip()]
            if f["typ"] == "flerval":
                v = [x for x in v if x in f["val"]]
        elif f["typ"] == "rader":
            v = []
            for i in range(RADER_MAX):
                rad = {u["namn"]: ett(u, f"{n}-{i}-{u['namn']}") for u in f["falt"]}
                if any(rad.values()):
                    v.append(rad)
        else:
            v = ett(f, n)
        if f.get("krav") and not v:
            fel.setdefault(n, "Fyll i det här.")
        data[n] = v
    if mall in ("ATGARDER", "ATGARDER_SKADA"):
        for i, r in enumerate(data["atgarder"]):
            if r.get("atgard") == "Egen åtgärd" and not r.get("egen"):
                fel[f"atgarder-{i}-egen"] = "Beskriv åtgärden."
            if not r.get("senast"):
                fel[f"atgarder-{i}-senast"] = ("Ange när åtgärden gjordes." if r.get("gjord") == "Redan gjord"
                                               else "Ange när åtgärden ska vara klar.")
            elif r.get("gjord") == "Redan gjord" and r["senast"] > _idag():
                fel[f"atgarder-{i}-senast"] = "En åtgärd som redan är gjord kan inte ha ett datum framåt."
        if not data["atgarder"] and not data["inga"]:
            fel["inga"] = "Lägg till minst en åtgärd, eller skriv varför inga behövs."
    return data, fel


def atgard_text(r):
    """Texten för en åtgärd som blir en uppgift."""
    t = r.get("egen") if r.get("atgard") in ("", "Egen åtgärd", None) else r["atgard"] + (f": {r['egen']}" if r.get("egen") else "")
    # Fältet heter Ansvarig, inte "Vem gör det" (användaren 2026-11-15, ärende 2026-0012).
    return f"Åtgärd: {t}" + (f" (ansvarig: {r['vem']})" if r.get("vem") else "")


def markdown(mall, data, deltagare_namn=None, arende=None, forskola=False):
    """Det ifyllda formuläret som text till handlingen (PDF). deltagare_namn: id -> namn."""
    m = mall_for_arende(mall, forskola=forskola, sparade_varden=data) if forskola else MALLAR[mall]
    rader = [f"# {m['dokument']}", ""]
    if arende:
        rader += [f"Ärende: {arende['arende_nr']} – {arende['rubrik']}", ""]
    for f in m["falt"]:
        v = data.get(f["namn"])
        if not v:
            continue
        if f["typ"] == "rader":
            rader += [f"## {f['etikett']}", ""]
            for r in v:
                delar = [f"{u['etikett']}: {r[u['namn']]}" for u in f["falt"] if r.get(u["namn"]) and u["typ"] != "text"]
                rader.append("- " + "; ".join(delar))
                for u in f["falt"]:
                    if u["typ"] == "text" and r.get(u["namn"]):
                        rader += ["", "  " + r[u["namn"]].replace("\n", "\n  ")]
            rader.append("")
        elif f["typ"] == "text":
            rader += [f"## {f['etikett']}", "", v, ""]
        elif f["typ"] in ("flerval", "deltagare"):
            namn = [deltagare_namn.get(x, x) if deltagare_namn else x for x in v] if f["typ"] == "deltagare" else v
            rader += [f"**{f['etikett']}** {', '.join(namn)}", ""]
        else:
            rader += [f"**{f['etikett']}** {v}", ""]
    return "\n".join(rader).strip() + "\n"


def sammanfattning(uppgifter):
    """Förslag till avslutstexten: det viktigaste ur utredningen, åtgärderna och uppföljningen. Utan namn (R5)."""
    delar = []
    for u in uppgifter:
        if not u.get("data") or not u.get("mall"):
            continue
        d = json.loads(u["data"]) if isinstance(u["data"], str) else u["data"]
        d = d.get("varden") or {}
        if u["mall"] == "UTRED":
            delar.append(f"Utredningen: {d.get('bedomning', '')}.")
        elif u["mall"] in ("ATGARDER", "ATGARDER_SKADA"):
            # Den egna åtgärden är fritext och kan ha namn: den behåller stor bokstav, så att tvätten hittar namnen
            # (C4, genomgången 2026-11-15: "samtal med vera" syntes för styrelsen).
            at = [(r.get("atgard") or "").lower() if r.get("atgard") != "Egen åtgärd" else r.get("egen")
                  for r in d.get("atgarder", [])]
            if any(at):
                delar.append("Åtgärder: " + "; ".join(a for a in at if a) + ".")
            elif d.get("inga"):
                delar.append("Inga åtgärder behövdes.")
        elif u["mall"] == "UTRED_SKADA":  # bedömningen är fritext (kan ha namn): bara valen
            delar.append("Skadegörelsen utreddes." + (f" Ersättning begärs: {d['ersattning'].lower()}." if d.get("ersattning") else "")
                         + (f" Polisanmälan: {d['polis'].lower()}." if d.get("polis") else ""))
        elif u["mall"] in ("FOLJ_UPP", "FOLJ_UPP_FRANVARO", "FOLJ_UPP_SKADA", "FOLJ_UPP_STOD"):
            delar.append(f"Uppföljningen: {d.get('fungerar', '').lower()}.")
        elif u["mall"] == "KARTLAGG_STOD":
            delar.append(f"Utredning om särskilt stöd: {d.get('pedagogisk_bedomning', '').lower()}.")
        elif u["mall"] == "ATGARDSPROGRAM":
            delar.append("Åtgärdsprogram beslutat.")
        elif u["mall"] == "UTRED_FRANVARO":
            delar.append(f"Frånvaron utreddes ({d.get('omfattning', '').lower()}).")
        elif u["mall"] == "SVARA":
            delar.append("Den som klagade har fått svar.")
    return " ".join(x for x in delar if len(x) > 3)


def normalisera(mall, varden):
    """Äldre sparade värden i nya fältformer: "Frågor att ställa" var en text och är rader sedan 2026-10-23 (en fråga
    per rad, uppdelad vid radbrytning och frågetecken)."""
    import re
    ut = dict(varden or {})
    for f in MALLAR.get(mall, {}).get("falt", []):
        v = ut.get(f["namn"])
        if f["typ"] == "rader" and isinstance(v, str):
            delar = [d.strip(" -•\t") for d in re.split(r"(?<=\?)\s+|\n+", v) if d.strip(" -•\t")]
            ut[f["namn"]] = [{"till": "", "fraga": d[:200], "svar": ""} for d in delar][:f["antal"]] if f["namn"] == "fragor" else []
    return ut


def tomma_varden(mall):
    return {f["namn"]: ([] if f["typ"] in ("flerval", "deltagare", "rader") else "") for f in MALLAR[mall]["falt"]}
