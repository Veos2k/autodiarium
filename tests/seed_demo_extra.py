"""Fler handlingar i demon: riktiga, fullt IHP-klassade dokument med aktuella datum (uppdaterad 2026-12-07).

Körs av seed_demo.py när demon återställs (inte i testerna, som använder seed_demo.seed direkt).
Användning: uv run python tests/seed_demo_extra.py <katalog>   (efter seed_demo.py och seed_demo_styrdok.py)
"""
import json
import os
import sys
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(__file__))
from seed_demo import _pdf  # noqa: E402

STHLM = ZoneInfo("Europe/Stockholm")

_MANAD_SV = (
    "", "januari", "februari", "mars", "april", "maj", "juni",
    "juli", "augusti", "september", "oktober", "november", "december",
)


def _docx(text):
    import io
    import zipfile
    from xml.sax.saxutils import escape
    stycken = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{escape(r)}</w:t></w:r></w:p>" for r in text.split("\n"))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2026/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + stycken + '</w:body></w:document>')
    return b.getvalue()


def _eml(nr, fran, amne, text, nar, bilaga=None):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = fran, "registrator@exempelskolan.se", amne
    m["Date"] = format_datetime(nar)
    m["Message-ID"] = f"<demo-extra-{nr}@example.se>"
    m.set_content(text)
    if bilaga:
        namn, data, mime = bilaga
        hu, under = mime.split("/")
        m.add_attachment(data, maintype=hu, subtype=under, filename=namn)
    return m.as_bytes()


def _datum_ctx(nar):
    """Aktuella relativa datum runt handlingens mottagningsdag så inga texter har föråldrade datum."""
    d = nar.date()
    forra_m = d.month - 1 if d.month > 1 else 12
    forra_ar = d.year if d.month > 1 else d.year - 1
    return {
        "dag": d.isoformat(),
        "forfall": (d + timedelta(days=14)).isoformat(),
        "frist": (d + timedelta(days=21)).isoformat(),
        "giltig": (d + timedelta(days=30)).isoformat(),
        "ledig_fran": (d + timedelta(days=10)).isoformat(),
        "ledig_till": (d + timedelta(days=14)).isoformat(),
        "service_dag": (d + timedelta(days=5)).isoformat(),
        "manad": _MANAD_SV[d.month],
        "forra_manad": _MANAD_SV[forra_m],
        "ar": str(d.year),
        "forra_ar": str(forra_ar),
        "nasta_ar": str(d.year + 1),
    }


# (typ, avsändare/skribent, ämne eller filnamn, text, bilaga-text, process, handlingstyp, riktning, beskrivning,
#  lagrum, dolda fält, taggar, larm, granskad, dagar sedan)
HANDLINGAR = [
    ("MEJL", "Exempelstad Energi AB <faktura@exempelstadenergi.example>", "Faktura 2026-8842 – el",
     "Hej!\n\nBifogat finns fakturan för elen till Skolvägen 1 för {forra_manad}. Fakturan betalas senast {forfall}.\n\n"
     "Frågor om fakturan besvaras på 0771-12 34 00, vardagar kl. 8–17.\n\nMed vänlig hälsning\nKundservice, Exempelstad Energi AB",
     """FAKTURA 2026-8842
Exempelstad Energi AB, org.nr 556123-4567, Kraftvägen 5, 123 40 Exempelstad
Kund: Exempelskolan AB, kundnr 30018, Skolvägen 1, 123 45 Exempelstad
Fakturadatum: {dag}        Förfallodatum: {forfall}
Anläggning: Skolvägen 1, hus A och B. Period: {forra_manad} {forra_ar}

Elenergi, 24 560 kWh à 0,98 kr                      24 068,80 kr
Elnät, abonnemang 63 A                                1 850,00 kr
Elnät, överföring 24 560 kWh à 0,31 kr                7 613,60 kr
Energiskatt 24 560 kWh à 0,439 kr                    10 781,84 kr
Summa exkl. moms                                     44 314,24 kr
Moms 25 %                                            11 078,56 kr
ATT BETALA                                           55 392,80 kr

Bankgiro 123-4567. OCR 3001888422.""",
     "3.5", "Leverantörsfakturor och kvitton", "INKOMMEN", "Faktura – el – Skolvägen 1", [], [],
     ["faktura", "leverantor", "ekonomi", "betalning", "ihp-3-5-ekonomi", "via-e-post"], None, True, 3),

    ("MEJL", "Sara Lindqvist <sara.lindqvist@example.se>", "Min son blir utfryst på rasterna",
     "Hej,\n\nJag skriver om min son Leo i 5A. De senaste tre veckorna har två klasskamrater stängt ute honom från "
     "leken på rasterna. De kallar honom öknamn, och i fredags slog en av dem honom hårt i ryggen vid cykelstället.\n\n"
     "Leo har börjat säga att han har ont i magen på morgnarna och vill inte gå till skolan. Han berättade det först i "
     "går kväll.\n\nJag vill att skolan utreder det här och berättar vad ni gör. Jag kan komma på ett möte nästa vecka.\n\n"
     "Med vänlig hälsning\nSara Lindqvist\n070-318 22 47",
     None, "3.3", "Kränkande behandling och trakasserier – anmälan, utredning och åtgärder (6 kap. skollagen)",
     "INKOMMEN", "Anmälan – kränkande behandling – åk 5", ["OSL 23:2 st.2"], ["avsandare"],
     ["e-postmeddelande", "anmalan", "krankande-behandling", "larm-krankning", "vardnadshavare", "grundskola-4-6",
      "utredning-kravs", "via-e-post"], "krankning", False, 1),

    ("SKANNER", "Skolinspektionen", "skolinspektionen_tillsyn.pdf",
     """SKOLINSPEKTIONEN
Box 2320, 403 15 Göteborg                          Dnr: 2026:7710
                                                   {dag}
Exempelskolan AB
Att: huvudmannen
Skolvägen 1
123 45 Exempelstad

Underrättelse om regelbunden tillsyn av Exempelskolan F–9

Skolinspektionen kommer att genomföra regelbunden tillsyn av Exempelskolan F–9.
Tillsynen omfattar huvudmannens och rektorns arbete med:
- trygghet och studiero, inklusive arbetet mot kränkande behandling,
- extra anpassningar och särskilt stöd,
- betygssättning och bedömning i åk 7–9.

Vi ber er skicka följande handlingar senast {frist}:
1. Skolans plan mot kränkande behandling för läsåret 2026/27.
2. Rutinen för anmälan och utredning av kränkande behandling.
3. Huvudmannens senaste kvalitetsrapport.
4. Schema för besöksveckan med uppgift om klasser och lärare.

Inspektörerna intervjuar rektorn, elevhälsan, lärare och elever.

Har ni frågor kan ni kontakta mig på 08-586 080 00.

Med vänlig hälsning
Johan Persson, utredare
Skolinspektionen""",
     None, "1.1", "Tillsynsärenden och tillsynsbeslut (Skolinspektionen m.fl.)", "INKOMMEN",
     "Underrättelse om regelbunden tillsyn – Exempelskolan F–9", [], [],
     ["skolinspektionen", "tillsyn-och-granskning", "larm-tillsyn", "frist", "brev", "via-skanner"], "tillsyn", True, 5),

    ("DOCX", "Erik Lund <erik.lund@example.se>", "Ansökan – lärare i matematik åk 7–9",
     "Hej,\n\nJag söker tjänsten som lärare i matematik och NO för åk 7–9 (annons på Platsbanken, ref. 2026/14). "
     "Mitt personliga brev och CV finns i den bifogade filen.\n\nJag kan komma på intervju alla dagar nästa vecka.\n\n"
     "Med vänlig hälsning\nErik Lund\n070-123 45 67",
     """Erik Lund – ansökan till tjänsten som lärare i matematik och NO, åk 7–9

Personligt brev
Jag har arbetat som lärare i matematik och NO i åtta år, de senaste tre i en fristående skola i Grannby. Jag tycker om
att planera undervisningen tillsammans med kollegor och har lett ämneslaget i matematik sedan 2024. I mina klasser har
andelen elever med godkänt betyg i matematik ökat från 82 till 90 procent.

Jag arbetar gärna med digitala verktyg men tror mest på tydliga genomgångar och mycket tid för eleverna att räkna
själva. Jag har läst specialpedagogik 15 hp och har erfarenhet av elever som behöver extra anpassningar.

CV
Arbetslivserfarenhet
2023–   Lärare i matematik och NO, åk 7–9, Grannbyskolan AB
2018–2023  Lärare i matematik och NO, åk 7–9, Exempelstads kommun

Utbildning
2018  Ämneslärarexamen, matematik och biologi, Uppsala universitet
2021  Specialpedagogik 1, 15 hp, Stockholms universitet

Legitimation: Lärarlegitimation, behörig i matematik, biologi, fysik och kemi i åk 7–9.
Referenser lämnas på begäran.""",
     "3.4", "Rekrytering och ansökningar", "INKOMMEN", "Ansökan – lärare i matematik åk 7–9", [], [],
     ["ansokan", "personal-och-anstallning", "ihp-3-4-personal", "grundskola-7-9", "via-e-post"], None, True, 6),

    ("MEJL", "Anders Nyberg <anders.nyberg@example.se>", "Begäran om allmän handling – protokoll och avtal",
     "Hej,\n\nJag begär att få ta del av följande allmänna handlingar:\n\n1. Protokollen från styrelsens möten i "
     "Exempelskolan AB under året.\n2. Skolans gällande avtal om städtjänster.\n\n"
     "Jag vill helst få handlingarna som PDF via e-post. Om ni tar ut en avgift vill jag veta beloppet först.\n\n"
     "Med vänlig hälsning\nAnders Nyberg",
     None, "1.2", "Begäran om allmän handling – bifall och rutinutlämnande", "INKOMMEN",
     "Begäran om allmän handling – protokoll och städavtal", [], [],
     ["e-postmeddelande", "begaran-om-allman-handling", "svar-kravs", "frist", "via-e-post"], None, True, 0),

    ("EGEN", "Anna Sjöberg, skolsköterska", "elevhalsan_manadsrapport.pdf",
     """ELEVHÄLSAN – MÅNADSRAPPORT ({forra_manad} {forra_ar})
Exempelskolan F–9. Till rektorn och elevhälsoteamet. Rapporten innehåller inga uppgifter om enskilda elever.

Närvaro
Antal elever: 409. Genomsnittlig frånvaro: 6,2 % (föregående månad: 4,9 %).
F–3: 5,1 %   4–6: 5,8 %   7–9: 7,9 %
Elever med mer än 15 % frånvaro: 21, varav 14 i åk 7–9.

Elevhälsans arbete
Hälsosamtal: 46 i förskoleklass och åk 4. Vaccinationer enligt programmet i åk 5 genomförda.
Kuratorn har haft 58 samtal med 31 elever. Elevhälsoteamet har haft fyra möten.
Anmälningar om kränkande behandling: 2. Båda utreds.
Orosanmälningar till socialtjänsten: 1.

Bedömning
Frånvaron har ökat mer än vanligt, främst i åk 7–9. Ökningen är störst på måndagar och fredagar.

Förslag
- Mentorerna i åk 7–9 kontaktar hemmet efter tre dagars frånvaro.
- Elevhälsan följer upp elever med mer än 15 % frånvaro på nästa EHT-möte.
- Rastaktiviteter för åk 7–9 på eftermiddagsrasten, i samarbete med fritidsledarna.

Anna Sjöberg, skolsköterska, och Per Lund, kurator""",
     None, "3.3", "Övriga löpande elevhälsohandlingar utan journalvärde", "UPPRATTAD",
     "Elevhälsans månadsrapport", [], [],
     ["rapport", "statistik", "elevhalsan", "franvaro", "ihp-3-3-elevhalsa"], None, True, 4),

    ("SKANNER", "Renhållning i Exempelstad AB", "avtal_stadtjanster.pdf",
     """AVTAL OM STÄDTJÄNSTER
Avtalsnummer: RH-2026-031

Parter
Beställare: Exempelskolan AB, org.nr 556000-0000, Skolvägen 1, 123 45 Exempelstad
Leverantör: Renhållning i Exempelstad AB, org.nr 556456-7890, Industrigatan 12, 123 50 Exempelstad

1. Uppdraget
Leverantören städar skolans lokaler i hus A och B (4 200 m²) enligt bilaga 1, städbeskrivning:
- klassrum, korridorer och trapphus varje vardag efter kl. 16,
- toaletter och omklädningsrum två gånger per dag,
- matsalen efter lunch varje dag,
- storstädning under sport-, sommar- och jullov.

2. Pris
Fast pris 24 500 kr per månad exklusive moms. Priset räknas om varje år den 1 januari enligt SCB:s index för
städtjänster. Extra beställningar debiteras med 495 kr per timme exklusive moms.

3. Avtalstid
Avtalet gäller i två år med ett års förlängning och tre månaders uppsägningstid.

4. Kvalitet
Parterna följer upp städningen varje månad. Brister åtgärdas inom en arbetsdag efter anmälan.

5. Tystnadsplikt
Leverantörens personal får inte föra vidare uppgifter om elever eller personal som de får del av i arbetet.

Exempelstad {dag}

För Exempelskolan AB                    För Renhållning i Exempelstad AB
Anna Ordförande                         Erik Renström
styrelsens ordförande                   vd""",
     None, "3.5", "Upphandling, anbud och leverantörsavtal", "INKOMMEN", "Avtal – städtjänster", [], [],
     ["avtal", "leverantor", "upphandling-och-inkop", "lokaler", "ihp-3-5-ekonomi", "via-skanner"], None, True, 8),

    ("MEJL", "Exempelstads kommun, socialtjänsten <barnochunga@exempelstad.example>", "Begäran om uppgifter – dnr SN 2026/1184",
     "Till rektorn på Exempelskolan F–9\n\nSocialtjänsten har inlett en utredning enligt 11 kap. 1 § socialtjänstlagen "
     "om en elev i åk 3. Vi begär med stöd av 14 kap. 1 § socialtjänstlagen att skolan lämnar uppgifter om:\n\n"
     "- elevens närvaro under läsåret,\n- hur eleven fungerar socialt och kunskapsmässigt,\n"
     "- om skolan har sett tecken på att eleven far illa.\n\nElevens namn och personnummer lämnas per telefon, "
     "inte i e-post. Ring mig på 010-123 40 56 så går vi igenom det.\n\nVi behöver svaret senast {forfall}.\n\n"
     "Med vänlig hälsning\nLinda Ahlström, socialsekreterare\nBarn och unga, Exempelstads kommun",
     None, "3.3", "Övriga löpande elevhälsohandlingar utan journalvärde", "INKOMMEN",
     "Begäran om uppgifter från socialtjänsten – elev åk 3", ["OSL 23:2 st.2"], [],
     ["e-postmeddelande", "socialtjansten", "frist", "svar-kravs", "ihp-3-3-elevhalsa", "via-e-post"], None, True, 2),

    ("MEJL", "Jenny Ek <jenny.ek@example.se>", "Jordnötsallergi – Alva i 2B",
     "Hej,\n\nMin dotter Alva i 2B har en svår allergi mot jordnötter. Om hon får i sig jordnötter kan hon få en "
     "allergisk chock. Hon har alltid en adrenalinpenna i ryggsäcken.\n\nKan ni se till att köket och fritids vet om "
     "det, och att hon inte får mat eller mellanmål som innehåller jordnötter? Jag fyller gärna i skolans blankett "
     "för specialkost.\n\nVänliga hälsningar\nJenny Ek",
     None, "2.1", "Skolskjuts och skolmåltider (ansökningar, specialkost och drift)", "INKOMMEN",
     "Specialkost – allergi – elev åk 2", ["OSL 23:2 st.2", "OSL 21:1"], ["avsandare"],
     ["e-postmeddelande", "skolmaltider", "vardnadshavare", "grundskola-f-3", "svar-kravs", "via-e-post"], None, True, 1),

    ("EGEN", "Maria Holm, rektor", "tjansteanteckning_vikarie_4b.pdf",
     """TJÄNSTEANTECKNING
Datum: {dag}
Upprättad av: Maria Holm, rektor
Ärende: Vikarie för mentorn i 4B under föräldraledighet

Bakgrund
Mentorn i 4B har beviljats föräldraledighet nästa termin. Klassen har 26 elever.

Alternativ
1. Visstidsanställning av en legitimerad lärare. Beräknad kostnad: 39 000 kr i månaden inklusive sociala avgifter.
2. Lärare från 5A tar över klassen och 5A får en vikarie. Det ger två byten för eleverna.

Bedömning
Alternativ 1 ger eleverna i 4B en lärare för resten av läsåret. Det är bäst för kontinuiteten.

Beslut
Jag anställer en vikarie enligt alternativ 1. Vårdnadshavarna i 4B informeras i veckobrevet.

Maria Holm""",
     None, "3.4", "Övriga löpande personalhandlingar", "UPPRATTAD", "Tjänsteanteckning – vikarie för mentor i åk 4", [], [],
     ["minnesanteckning", "personal-och-anstallning", "ihp-3-4-personal", "grundskola-4-6"], None, True, 3),

    ("SKANNER", "Föräldrar i åk 1–6", "namninsamling_rastvakter.pdf",
     """Till rektorn på Exempelskolan F–9

NAMNINSAMLING: FLER VUXNA UTE PÅ RASTERNA

Vi är vårdnadshavare till barn i åk 1–6. Våra barn berättar att det ofta bara finns en vuxen ute på den långa
rasten efter lunch, och att ingen vuxen syns vid fotbollsplanen och bakom gympasalen. Flera barn har blivit
knuffade eller utstängda från leken där.

Vi begär att skolan
1. har minst tre rastvakter ute på den långa rasten,
2. ser till att rastvakterna har gula västar så att barnen ser dem,
3. berättar för oss vilka platser rastvakterna ska hålla uppsikt över.

Vi vill gärna få ett skriftligt svar inom kort.

Kontaktperson: Omar Hassan, vårdnadshavare i 4B, omar.hassan@example.se

Underskrifter (31 namn med klass): Omar Hassan 4B, Sara Nilsson 5C, Johan Andersson 3A, Lena Ekström 1B,
Anna Karlsson 3B, Peter Svensson 6A, Mikael Sjöberg 5A och 24 namn till på sidorna 2–3.""",
     None, "3.2", "Klagomål och synpunkter – rutinmässiga (4 kap. 8 §)", "INKOMMEN",
     "Namninsamling – fler rastvakter", [], [],
     ["klagomal", "trygghet-och-studiero", "vardnadshavare", "svar-kravs", "via-skanner"], None, True, 6),

    ("EGEN", "Ola Idrott, idrottslärare", "tillbud_idrottshallen.pdf",
     """RAPPORT OM TILLBUD OCH OLYCKA
Exempelskolan F–9. Rapporten skickas till rektorn. Allvarliga tillbud anmäls till Arbetsmiljöverket.

Datum och tid: {dag} kl. 10.20
Plats: Idrottshallen, stora salen
Inblandade: En elev i åk 6. Elevens namn finns i elevhälsans journal.
Rapporterad av: Ola Idrott, idrottslärare

Vad hände?
Under lektionen i redskapsgymnastik halkade eleven på golvet vid hoppbocken. Golvet var vått efter
städningen på morgonen. Eleven slog i knät. Han kunde gå själv men hade ont.

Vad gjorde vi?
Jag kylde knät och ringde vårdnadshavaren, som hämtade eleven kl. 10.45 och åkte till vårdcentralen.
Vårdnadshavaren berättade senare att knät var stukat. Eleven var hemma i två dagar.

Orsak
Städningen gjordes för sent, och golvet hann inte torka innan lektionen började.

Åtgärder
- Städbolaget städar idrottshallen efter kl. 15 i stället för på morgonen.
- Jag kontrollerar golvet före varje lektion.
- Skadeanmälan till försäkringsbolaget är gjord.

Ola Idrott""",
     None, "3.2", "Tillbuds- och olycksfallsrapporter i skola och fritidshem – enklare", "UPPRATTAD",
     "Tillbudsrapport – halkolycka i idrottshallen – åk 6", [], [],
     ["rapport", "olycka-och-tillbud", "arbetsmiljo", "grundskola-4-6"], None, True, 4),

    ("SKANNER", "Exempelstads kommun", "kommunen_grundbelopp.pdf",
     """EXEMPELSTADS KOMMUN
Utbildningsnämnden                                  Dnr: UN 2026/402
                                                   {dag}
Exempelskolan AB
Skolvägen 1
123 45 Exempelstad

Beslut om grundbelopp för {nasta_ar}

Utbildningsnämnden har beslutat om grundbelopp för fristående förskoleklasser, grundskolor och fritidshem
för kalenderåret {nasta_ar} (10 kap. 37–39 §§ skollagen).

Grundbelopp per elev och år:
Förskoleklass        64 900 kr
Åk 1–3               94 200 kr
Åk 4–6               97 800 kr
Åk 7–9              112 300 kr
Fritidshem           41 600 kr
Förskola, per barn  148 500 kr

I beloppen ingår ett administrationspålägg på 3 % och momskompensation på 6 %.
Utbetalning sker månadsvis den 25:e, baserat på elevantalet den 15:e samma månad.

Hur man överklagar
Beslutet kan överklagas till förvaltningsrätten genom laglighetsprövning (13 kap. kommunallagen) inom tre veckor
från den dag beslutet anslogs på kommunens anslagstavla.

Karin Wahlström, ordförande i utbildningsnämnden""",
     None, "3.5", "Beslut om bidrag från hemkommunen", "INKOMMEN",
     "Beslut om grundbelopp {nasta_ar} – Exempelstads kommun", [], [],
     ["beslut", "kommunen", "ekonomi", "ihp-3-5-ekonomi", "endast-for-kannedom", "via-skanner"], None, True, 9),

    ("MEJL", "Jonas Lind <jonas.lind@example.se>", "Ansökan om ledighet – Viktor 6A",
     "Hej rektor,\n\nVi ansöker om ledighet för vår son Viktor i 6A den {ledig_fran}–{ledig_till}. Vi ska på min farmors "
     "90-årsdag i Gdańsk, och det är enda tillfället då hela släkten kan träffas.\n\nViktor har pratat med sina "
     "lärare och tar med sig skolarbete. Han missar inget prov enligt planeringen.\n\nVänliga hälsningar\nJonas Lind",
     None, "3.1", "Ledighetsansökningar och ledighetsbeslut (elev)", "INKOMMEN", "Ansökan om ledighet – elev åk 6", [], [],
     ["e-postmeddelande", "ansokan", "franvaro", "vardnadshavare", "grundskola-4-6", "beslut-kravs", "via-e-post"],
     None, False, 1),

    ("MEJL", "Elevrådet <elevradet@exempelskolan.se>", "Protokoll elevrådet",
     "Hej! Här kommer protokollet från elevrådets möte. Det ska diarieföras.\n\n/Ella, sekreterare",
     """PROTOKOLL – ELEVRÅDET, EXEMPELSKOLAN F–9
Datum: {dag}, kl. 12.30–13.10, i bibliotekets grupprum
Närvarande: elevrådsrepresentanter från åk 4–9 (14 av 18), Maria Holm (rektor) under punkt 3–4
Ordförande: Wilma, 9B. Sekreterare: Ella, 8A.

1. Mötet öppnas
Ordföranden öppnade mötet.

2. Förra mötets protokoll
Protokollet lades till handlingarna.

3. Skolmaten
Många tycker att den vegetariska rätten tar slut innan åk 7–9 äter. Rektorn tar upp det med köket
och svarar på nästa möte.

4. Rastaktiviteter
Elevrådet vill ha pingisbord och lånebollar för åk 7–9. Rektorn säger ja till två pingisbord om elevrådet
gör ett förslag på regler för utlåning.

5. Mobilförvaringen
Skåpen för mobiler i åk 7–9 räcker inte till. Elevrådet frågar om fler skåp. Rektorn kontrollerar kostnaden.

Vid protokollet: Ella, 8A        Justeras: Wilma, 9B""",
     "3.2", "Övriga löpande verksamhetshandlingar", "INKOMMEN", "Protokoll – elevrådets möte", [], [],
     ["e-postmeddelande", "protokoll", "trygghet-och-studiero", "skolmaltider", "via-e-post"], None, True, 4),

    ("SKANNER", "Bokhandeln Kunskapen AB", "faktura_bokhandel.pdf",
     """FAKTURA – LÄROMEDEL
Bokhandeln Kunskapen AB, org.nr 556732-1049, Bokgatan 3, 123 45 Exempelstad
Kund: Exempelskolan AB, kundnr 10428, Skolvägen 1, 123 45 Exempelstad
Fakturanummer: BK-2026-1089        Fakturadatum: {dag}
Förfallodag: {forfall}             Betalningsvillkor: 14 dagar netto

Beställning, läsåret 2026/27, åk 7–9:
  Matematik Origo 7, lärobok, 30 st à 450,00 kr        13 500,00 kr
  Svenska Direkt 8, lärobok, 25 st à 400,00 kr         10 000,00 kr
  Engelska Wings 7, arbetsbok, 28 st à 250,00 kr        7 000,00 kr
Summa exkl. moms                                     30 500,00 kr
Moms 6 % (böcker)                                     1 830,00 kr
ATT BETALA                                           32 330,00 kr

Bankgiro 5201-3344. OCR 104281089. Ange OCR-numret vid betalning.
Frågor om fakturan: kundtjanst@kunskapen.example, 010-234 56 00.""",
     None, "3.5", "Leverantörsfakturor och kvitton", "INKOMMEN", "Faktura – läromedel – Bokhandeln Kunskapen AB", [], [],
     ["faktura", "leverantor", "laromedel", "ekonomi", "ihp-3-5-ekonomi", "via-skanner"], None, True, 5),

    ("SKANNER", "Klar Fönsterservice AB", "offert_fonsterrengoring.pdf",
     """OFFERT – FÖNSTERRENGÖRING
Klar Fönsterservice AB, org.nr 556901-2277, Industrivägen 14, 123 50 Exempelstad
Offertnummer: FR-2026-889          Datum: {dag}
Giltig till: {giltig}              Kontakt: Niklas Rydberg, 073-512 40 18
Kund: Exempelskolan AB, Skolvägen 1, 123 45 Exempelstad

Uppdrag
Rengöring av samtliga fönster i hus A och B: klassrum, korridorer, entréer och personalrum.
Invändigt och utvändigt, inklusive karmar och fönsterbleck, två gånger per termin.

Pris
Rengöring per gång: 8 900,00 kr
Per termin (2 gånger): 17 800,00 kr exkl. moms
Moms 25 %: 4 450,00 kr
Att betala per termin: 22 250,00 kr

Fakturering sker efter utfört arbete, 30 dagar netto. Bankgiro 5432-8890.
Med vänlig hälsning
Klar Fönsterservice AB""",
     None, "3.5", "Upphandling, anbud och leverantörsavtal", "INKOMMEN",
     "Offert – fönsterrengöring – Klar Fönsterservice AB", [], [],
     ["offert-eller-anbud", "leverantor", "lokaler", "upphandling-och-inkop", "via-skanner"], None, True, 4),

    ("MEJL", "Skolstöd IT AB <offert@skolstod.example>", "Offert – digitalt elevhälsosystem",
     "Hej!\n\nTack för samtalet i förra veckan. Här kommer vårt anbud på ett digitalt elevhälsosystem "
     "som samlar elevhälsojournal, frånvaro och åtgärdsprogram i en och samma tjänst. Offerten ligger "
     "som PDF i bilagan.\n\nSammanfattning: Totalt 102 900 kr exkl. moms (införande, utbildning och årslicens).\n\n"
     "Med vänlig hälsning\nCecilia Malm, Skolstöd IT AB\n08-765 43 21, cecilia.malm@skolstod.example",
     """OFFERT – DIGITALT ELEVHÄLSOSYSTEM
Offertnummer: O-2026-2311          Datum: {dag}
Giltig till: {giltig}
Kund: Exempelskolan AB, Skolvägen 1, 123 45 Exempelstad
Leverantör: Skolstöd IT AB, org.nr 556345-6789, Södra Torget 2, 123 40 Exempelstad

1. Systemet
Ett digitalt elevhälsosystem med moduler för elevhälsojournal, närvaro, åtgärdsprogram och
uppföljning. Personuppgiftsbiträdesavtal, registerförteckning och stöd för GDPR ingår.

2. Priser
  Införande, konfiguration och migrering av befintliga uppgifter     45 000,00 kr
  Utbildning av elevhälsan och mentorer, två heldagar               18 000,00 kr
  Årslicens {nasta_ar}, 420 elevlicenser à 95,00 kr                 39 900,00 kr
Summa exkl. moms                                                  102 900,00 kr
Moms 25 %                                                          25 725,00 kr
Att betala                                                        128 625,00 kr

3. Betalvillkor: 30 dagar netto. Bankgiro 5090-1122.
Med vänlig hälsning, Cecilia Malm, Skolstöd IT AB""",
     "3.5", "Upphandling, anbud och leverantörsavtal", "INKOMMEN",
     "Offert – digitalt elevhälsosystem – Skolstöd IT AB", [], [],
     ["e-postmeddelande", "offert-eller-anbud", "it-och-system", "leverantor", "upphandling-och-inkop", "via-e-post"],
     None, True, 6),

    ("MEJL", "Datorpartner Nord AB <faktura@datorpartnernord.example>", "Faktura DT-2026-6677 – tio bärbara datorer",
     "Hej!\n\nBifogat finns fakturan för de tio bärbara datorer som levererades till åk 9. "
     "Fakturan betalas senast {forfall}.\n\n"
     "Datorerna är av modellen Dell Latitude 5450 med tre års garanti.\n\n"
     "Med vänlig hälsning\nKundtjänst, Datorpartner Nord AB",
     """FAKTURA
Datorpartner Nord AB, org.nr 556234-8901, Teknikvägen 7, 123 40 Exempelstad
Kund: Exempelskolan AB, kundnr 20514, Skolvägen 1, 123 45 Exempelstad
Fakturanummer: DT-2026-6677        Fakturadatum: {dag}
Förfallodag: {forfall}             Betalningsvillkor: 14 dagar netto

Order, er referens Maria Holm, rektor:
  Dell Latitude 5450, bärbar dator, 10 st à 12 500,00 kr      125 000,00 kr
Summa exkl. moms                                             125 000,00 kr
Moms 25 %                                                     31 250,00 kr
ATT BETALA                                                   156 250,00 kr

Bankgiro 5101-6677. OCR 205146677.""",
     "3.5", "Leverantörsfakturor och kvitton", "INKOMMEN", "Faktura – datorer – Datorpartner Nord AB", [], [],
     ["e-postmeddelande", "faktura", "it-och-system", "leverantor", "betalning", "via-e-post"], None, True, 2),

    ("MEJL", "Fastighets AB Kvarnen <drift@kvarnen.example>", "Hisservice i hus B",
     "Hej!\n\nVi vill informera om att hissen i hus B (hiss 2 vid B-entrén) ska servas och "
     "besiktigas den {service_dag}. Arbetet pågår kl. 07.00–16.00 och hissen står "
     "still under hela dagen.\n\n"
     "Hiss 1 i hus A fungerar som vanligt och kan användas av dem som har svårt att ta trappan.\n\n"
     "Med vänlig hälsning\nTomas Strand, driftansvarig\nFastighets AB Kvarnen\n"
     "drift@kvarnen.example, 08-556 12 30",
     None, "2.1", "Felanmälningar, drift och löpande lokalunderhåll", "INKOMMEN",
     "Information – hisservice hus B – Fastighets AB Kvarnen", [], [],
     ["e-postmeddelande", "lokaler", "endast-for-kannedom", "via-e-post"], None, True, 8),
]


# Rätt IHP-process och handlingstyp för grundhandlingarna ur seed_demo.seed() (bara i den fullsådda live-demon).
_GRUND_IHP = [
    ("Begäran om yttrande – klagomål", "1.1", "Tillsynsärenden och tillsynsbeslut (Skolinspektionen m.fl.)", None, None),
    ("Faktura – läromedel matematik", "3.5", "Leverantörsfakturor och kvitton", None, None),
    ("Frånvaroanmälan", "3.1", "Närvaro- och frånvarouppgifter", None, None),
    ("Elevhälsa – remiss", "3.3", "Övriga löpande elevhälsohandlingar utan journalvärde", ["OSL 23:2 st.2"], None),
    ("Begäran om allmän handling – kvalitetsrapport", "1.2", "Begäran om allmän handling – bifall och rutinutlämnande", None, None),
    ("Begäran om allmän handling – utredning", "1.2", "Avslag, maskningsbeslut och överklaganden (begäran om allmän handling)", None, None),
    ("Begäran om registerutdrag enligt GDPR", "1.2", "Registerutdrag och begäranden enligt GDPR", ["OSL 21:7"], None),
    ("Information – service ventilation", "2.1", "Felanmälningar, drift och löpande lokalunderhåll", None, None),
    ("Klagomål – skolskjuts", "2.1", "Skolskjuts och skolmåltider (ansökningar, specialkost och drift)", None, None),
    ("Begäran om uppgifter från socialtjänsten", "3.3", "Övriga löpande elevhälsohandlingar utan journalvärde", ["OSL 23:2 st.2"], None),
    ("Begäran om förhandling", "3.4", "MBL-protokoll och kollektivavtal", None, None),
    ("Tillbudsrapport – förskolegård", "3.2", "Tillbudsrapport i förskola", None, None),
    ("Information – ändrade kursplaner", "3.1", "Övriga löpande undervisningshandlingar", None, None),
    ("Protokoll – styrelsemöte", "1.1", "Protokoll och beslut (styrelse, utskott, arbetsgrupper)", None, "Rita Registrator (sekreterare)"),
    ("Kvalitetsrapport 2026", "1.1", "Systematiskt kvalitetsarbete – årsrapporter och sammanställningar", None, "Maria Holm, rektor"),
]


def normalisera_grund_demo(conn):
    """Rätta grundhandlingarna ur seed_demo.seed() i live-demon så att alla har giltig IHP-process,
    korrekt handlingstyp, aktuell bevaras_till, riktiga datum (inga 2027-framtidsdatum) och rena parter."""
    from diarium import service as s
    idag = datetime.now(STHLM).replace(hour=9, minute=0, second=0, microsecond=0)
    rader = conn.execute(
        "SELECT id, beskrivning, riktning, inkom_at, upprattad_at, process_kod, handlingstyp, "
        "sekretess_lagrum, avsandare, mottagare, upprattad_av, granskad_av FROM handling ORDER BY id"
    ).fetchall()
    for idx, r in enumerate(rader):
        beskr = r["beskrivning"] or ""
        # Byt ut framtida 2027-datum från enhetstest-fröet mot aktuella datum de senaste 2 veckorna.
        datum_kol = "upprattad_at" if r["riktning"] == "UPPRATTAD" else "inkom_at"
        nu_d = r[datum_kol] or r["inkom_at"] or r["upprattad_at"] or ""
        ny_d = nu_d
        if nu_d.startswith("2027-") or not nu_d:
            ny_d = (idag - timedelta(days=2 + (idx % 14))).isoformat(timespec="seconds")
            conn.execute(f"UPDATE handling SET {datum_kol} = ? WHERE id = ?", (ny_d, r["id"]))
        # Rensa tomma strängar och gammal 'Skolan' som avsändare på UPPRATTAD.
        if r["riktning"] == "UPPRATTAD":
            ny_uppr = r["upprattad_av"] or (r["avsandare"] if r["avsandare"] and r["avsandare"] != "Skolan" else None)
            conn.execute(
                "UPDATE handling SET avsandare = NULL, mottagare = NULL, upprattad_av = COALESCE(?, upprattad_av) WHERE id = ?",
                (ny_uppr, r["id"]),
            )
        else:
            if r["mottagare"] in ("", ":null", "null"):
                conn.execute("UPDATE handling SET mottagare = 'Exempelskolan AB' WHERE id = ?", (r["id"],))
        # Mappa IHP-process och handlingstyp.
        for prefix, proc, htyp, lagrum, uppr_av in _GRUND_IHP:
            if beskr.startswith(prefix):
                bevaras = s.berakna_bevaras_till(conn, proc, ny_d, htyp)
                conn.execute(
                    "UPDATE handling SET process_kod = ?, handlingstyp = ?, bevaras_till = ? WHERE id = ?",
                    (proc, htyp, bevaras, r["id"]),
                )
                if lagrum and (not r["sekretess_lagrum"] or r["sekretess_lagrum"] in ("[]", "null", "")):
                    conn.execute(
                        "UPDATE handling SET sekretess_lagrum = ? WHERE id = ?",
                        (json.dumps(lagrum, ensure_ascii=False), r["id"]),
                    )
                if uppr_av and r["riktning"] == "UPPRATTAD":
                    conn.execute("UPDATE handling SET upprattad_av = ? WHERE id = ?", (uppr_av, r["id"]))
                break
        # Rätta även eventuellt oklara AI-säkerhetsrader på granskade grundhandlingar.
        if not r["granskad_av"] and r["id"] <= 15:
            # Grundhandlingarna i live-demon ska inte ha motsägelsefulla gamla ogranskade 2027-rader;
            # de nya aktuella handlingarna från seed_demo_extra och seed_demo_nytt står i inkorgen.
            conn.execute(
                "UPDATE handling SET granskad_av = 'Rita Registrator', granskad_at = ?, "
                "ai_sakerhet = 'GRON', ai_sakerhet_skal = ? WHERE id = ?",
                (idag.isoformat(timespec="seconds"), json.dumps(["Tydlig handling, granskad."], ensure_ascii=False), r["id"]),
            )
    conn.commit()


def fyll(katalog):
    """Lägg till aktuella, IHP-korrekta handlingar i demodiariet i katalog (efter seed_demo.seed)."""
    os.environ["DIARIUM_DB"] = os.path.join(katalog, "d.db")
    os.environ["DIARIUM_STORE"] = os.path.join(katalog, "obj")
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import Store
    from diarium import service as s

    conn = connect(os.environ["DIARIUM_DB"])
    store = Store(os.environ["DIARIUM_STORE"])
    normalisera_grund_demo(conn)
    idag = datetime.now(STHLM).replace(hour=0, minute=0, second=0, microsecond=0)
    ids, granska = {}, []
    for nr, (typ, fran, amne, text, bilaga, proc, htyp, riktn, beskr, lagrum, falt, taggar, larm, granskad, dagar) in enumerate(HANDLINGAR):
        nar = idag - timedelta(days=dagar) + timedelta(hours=8, minutes=7 + nr * 23 % 50 + (nr % 5) * 60)
        ctx = _datum_ctx(nar)
        text_f = text.format(**ctx)
        bilaga_f = bilaga.format(**ctx) if bilaga else None
        beskr_f = beskr.format(**ctx)
        if typ == "MEJL":
            data = _eml(nr, fran, amne, text_f, nar, (amne.split(" – ")[0].lower().replace(" ", "_") + ".pdf", _pdf(bilaga_f),
                                                      "application/pdf") if bilaga_f else None)
            hid = ingest(conn, store, data, f"mejl_extra_{nr}.eml", "application/eml", inkom=nar.isoformat())
        elif typ == "DOCX":
            data = _eml(nr, fran, amne, text_f, nar, ("ansokan_erik_lund.docx", _docx(bilaga_f),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))
            hid = ingest(conn, store, data, f"mejl_extra_{nr}.eml", "application/eml", inkom=nar.isoformat())
        else:
            hid = ingest(conn, store, _pdf(text_f), amne, "application/pdf", kanal="SKANNER" if typ == "SKANNER" else "EGEN",
                         inkom=nar.isoformat())
        avs, mott = (fran, "Exempelskolan AB") if riktn == "INKOMMEN" else (None, None)
        if granskad:
            sak = {"niva": "GRON", "skal": ["Tydlig handling med klar process och handlingstyp."]}
        elif larm:
            sak = {"niva": "ROD", "skal": ["Larm utlöst — kontrollera sekretess, avsändare och åtgärd."]}
        else:
            sak = {"niva": "GRON", "skal": ["Tydlig handling, klar för snabb granskning."]}
        s.klassa(
            conn, hid, "inkommen_handling", "ALLMAN", proc, riktn, nar.isoformat(), avs, mott, beskr_f, lagrum, falt,
            "Innehållet kan omfattas av " + ", ".join(lagrum) + ". Markeringen är inget beslut." if lagrum
            else "Inga känsliga uppgifter. Inget döljs i diariet.",
            aktor=("AI", None), larm=larm, upprattad_av=fran if riktn == "UPPRATTAD" else None,
            sakerhet=sak, handlingstyp=htyp,
        )
        s.tagg_satt(conn, hid, taggar)
        ids[nr] = hid
        if granskad:
            granska.append(hid)
    s.granska(conn, granska, "Rita Registrator")
    # Anders Nybergs mejl är en begäran om allmän handling: den väntar på registratorn.
    s.begaran_skapa(conn, kalla_handling_id=ids[4], text=HANDLINGAR[4][3], kanal="MEJL", typ="TF", aktor=("AI", None))
    # Aktuella ärenden med korrekta processkoder.
    a1 = s.arende_skapa(conn, "Regelbunden tillsyn – Skolinspektionen", process_kod="1.1")
    s.handling_koppla(conn, ids[2], a1)
    a2 = s.arende_skapa(conn, "Rekrytering – lärare i matematik åk 7–9", process_kod="3.4")
    for nr in (3, 9):
        s.handling_koppla(conn, ids[nr], a2)
    a3 = s.arende_skapa(conn, "Halkolycka i idrottshallen – uppföljning av städning", process_kod="3.2")
    s.handling_koppla(conn, ids[11], a3)
    conn.commit()
    conn.close()
    return len(ids)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Användning: seed_demo_extra.py <katalog>")
        sys.exit(1)
    print(f"{fyll(sys.argv[1])} handlingar lagda till i {sys.argv[1]}")
