"""Fyll demodiariet med en realistisk arbetsdag: 100 inkomna oklassade handlingar.

Användning: uv run python tests/seed_dag.py <katalog>
Förutsätter att katalogen redan har ett demodiarium (d.db och obj) från seed_demo.py.
Alla handlingar är OKLASSADE (granskad_av IS NULL) och ligger i inkorgen.
Deterministiskt med random.Random(20261012). Inga LLM-anrop.

(användaren 2026-10-11)
"""
import os
import sys
import random
import hashlib
import io
import zipfile
from datetime import datetime, timedelta

SEED = 20261012


def stockholm_now():
    """Nuvarande tid i Europe/Stockholm."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Stockholm"))
    except Exception:
        return datetime.now()


def _pdf(text, img_mode=False):
    """Skapa en PDF från text. Om img_mode är True renderas texten till bild (skannad post)."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    if img_mode:
        # Skanna: rendera texten till en bild och sätt in den
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (1200, 1600), "white")
        draw = ImageDraw.Draw(img)
        y = 50
        for line in text.split("\n"):
            if y > 1500:
                break
            draw.text((50, y), line, fill="black")
            y += 30
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        img_bytes = buf.getvalue()
        doc.close()
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_image(pymupdf.Rect(30, 30, 555, 770), stream=img_bytes)
    else:
        page.insert_textbox(pymupdf.Rect(50, 50, 545, 792), text, fontsize=11)
    return doc.tobytes()


def _docx(text):
    """Skapa ett enkelt DOCX från text."""
    paras = "".join(
        f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in text.split("\n")
    )
    doc_xml = (
        "<w:document xmlns:w=\"http://schemas.openxmlformats.org/"
        "wordprocessingml/2006/main\"><w:body>" + paras + "</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            "<Types xmlns=\"http://schemas.openxmlformats.org/"
            "package/2006/content-types\">"
            "<Default Extension=\"xml\" ContentType=\"application/xml\"/>"
            "<Override PartName=\"/word/document.xml\" "
            "ContentType=\"application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document.main+xml\"/></Types>",
        )
        z.writestr(
            "word/_rels/document.xml.rels",
            "<Relationships xmlns=\"http://schemas.openxmlformats.org/"
            "package/2006/relationships\"></Relationships>",
        )
        z.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def _xlsx(rows):
    """Skapa ett enkelt XLSX från rader (lista av listor med strängar)."""
    sheet_rows = []
    for row in rows:
        cells = []
        for col_idx, val in enumerate(row):
            col_letter = chr(65 + col_idx)
            cells.append(f"<c r=\"{col_letter}1\"><v>{val}</v></c>")
        sheet_rows.append(f"<row>{"".join(cells)}</row>")
    sheet_xml = (
        "<worksheet xmlns=\"http://schemas.openxmlformats.org/"
        "spreadsheetml/2006/main\"><sheetData>"
        + " ".join(sheet_rows)
        + "</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            "<Types xmlns=\"http://schemas.openxmlformats.org/"
            "package/2006/content-types\">"
            "<Default Extension=\"xml\" ContentType=\"application/xml\"/>"
            "<Override PartName=\"/xl/workbook.xml\" "
            "ContentType=\"application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet.main+xml\"/>"
            "<Override PartName=\"/xl/worksheets/sheet1.xml\" "
            "ContentType=\"application/vnd.openxmlformats-officedocument."
            "spreadsheetml.worksheet+xml\"/></Types>",
        )
        z.writestr("xl/workbook.xml",
                   "<workbook xmlns=\"http://schemas.openxmlformats.org/"
                   "spreadsheetml/2006/main\"><sheets><sheet name=\"Ark1\" "
                   "sheetId=\"1\" r:id=\"rId1\"/></sheets></workbook>")
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def _jpg():
    """Skapa en enkel JPEG-bild (foto av papper)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (800, 1000), "white")
    draw = ImageDraw.Draw(img)
    draw.text((50, 50), "Faktura", fill="black")
    draw.text((50, 100), "Leverantör: Exempel AB", fill="black")
    draw.text((50, 150), "Belopp: 1 200 kr", fill="black")
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _png():
    """Skapa en enkel PNG (skärmbild)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1024, 768), "white")
    draw = ImageDraw.Draw(img)
    draw.text((50, 50), "Skärmbild", fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# --- Mallar för dokumentinnehåll ---
# Varje mall: (typ, avsändare, epost, ämne, text)
# Typ används för att välja filformat.

MEJL_MALLAR = [
    # Fakturor och leverantörer
    ("faktura", "Karin Ekström", "karin.ekstrom@bokhandel.example.se",
     "Faktura 2026-4521 – läromedel",
     "Hej!\n\nBifogat finner ni faktura 2026-4521 för leverans av läromedel i matematik för åk 7.\n"
     "Beloppet är 12 400 kr. Förfallodag: 2026-10-30.\n\nMed vänlig hälsning,\nKarin Ekström\nBokhandel AB"),
    ("faktura", "Lennart Sjöman", "lennart@el-service.example.se",
     "Faktura för elservice – skolan",
     "Hej,\n\nHär kommer fakturan för service av elcentralen på skolan som utfördes i går.\n"
     "Belopp: 8 700 kr inkl. moms.\n\nVänliga hälsningar,\nLennart Sjöman\nEl-Service Söder AB"),
    ("faktura", "Fakturaavdelningen", "faktura@renhals.example.com",
     "Faktura 889-2341 – städning",
     "Hej!\n\nFaktura för städtjänster oktober 2026. Belopp: 24 500 kr.\n"
     "Vänligen betala senast 2026-10-25.\n\nMed vänlig hälsning,\nFakturaavdelningen\nRenhållning AB"),
    ("faktura", "Anna Lind", "anna.lind@matlagning.example.se",
     "Faktura – skolmåltider oktober",
     "Hej!\n\nHär kommer fakturan för skolmåltider i oktober. Totalt 3 200 måltider.\n"
     "Belopp: 384 000 kr.\n\nVänliga hälsningar,\nAnna Lind\nSkolmatservice AB"),
    ("faktura", "Info", "info@tryck.example.se",
     "Faktura för tryckjobb",
     "Hej,\n\nFaktura för tryck av föräldrainformation och informationsskrivelser.\n"
     "Belopp: 4 800 kr.\n\nMed vänlig hälsning,\nTryckeriet AB"),
    ("faktura", "Kundservice", "kundservice@post.example.se",
     "Faktura – postavgifter",
     "Hej!\n\nHär kommer månadsfakturan för postavgifter. Belopp: 1 250 kr.\n"
     "Vänligen betala senast nästa måndag.\n\nKundservice\nPosten"),
    # Vårdnadshavare – frånvaro, ledighet, frågor
    ("vardnadshavare", "Sara Nilsson", "sara.nilsson@example.se",
     "Frånvaro – dotter åk 5",
     "Hej!\n\nMin dotter Elsa Nilsson i åk 5C är sjuk med öroninflammation i dag och troligen "
     "även i morgon.\nJag hör av mig igen om hon är frisk.\n\nVänliga hälsningar,\nSara Nilsson"),
    ("vardnadshavare", "Johan Andersson", "johan.a@example.com",
     "Sv: Frånvaro åk 3",
     "Tack för beskedet. Min son är också sjuk i morgon (måndag).\n\nMVH\nJohan Andersson"),
    ("vardnadshavare", "Maria Johansson", "maria.j@example.se",
     "Ledighetsansökan – son åk 7",
     "Hej rektor!\n\nJag ansöker om ledighet för min son Erik Johansson i åk 7A under vecka 45 "
     "för familjeresa.\nVi är medvetna om att det påverkar betyget.\n\nVänliga hälsningar,\n"
     "Maria Johansson"),
    ("vardnadshavare", "Omar Hassan", "omar.h@example.se",
     "Fråga om skolskjutsen",
     "Hej,\n\nMin dotter åker med skolskjutsen från Grankullsgatan. Bussen har varit för sent "
     "flera dagar i rad.\nKan ni titta på det?\n\nTack,\nOmar Hassan"),
    ("vardnadshavare", "Eva Berg", "eva.berg@example.com",
     "Klagomål – rastvakt",
     "Hej,\n\nJag vill klagomål på att det inte finns någon rastvakt på stora rasten på "
     "eftermiddagen.\nBarnen springer runt utan tillsyn.\n\nVänliga hälsningar,\nEva Berg\n"
     "(Mamma till åk 2)"),
    ("vardnadshavare", "Peter Svensson", "peter.s@example.se",
     "Fråga om fritidshem",
     "Hej,\n\nMin dotter börjar i åk 1 i augusti. Kan vi få plats på fritidshemmet?\n"
     "Här kommer våra preferenser för tid.\n\nVänligen,\nPeter Svensson"),
    ("vardnadshavare", "Lisa Karlsson", "lisa.k@example.se",
     "Sv: Sv: Möte med föräldrar",
     "Tack för mötet i går. Som vi pratade om så ska jag ta tag i saken.\n\nHälsningar,\nLisa"),
    ("vardnadshavare", "Nadia Abdi", "nadia.a@example.se",
     "Fråga om språkstöd",
     "Hej,\n\nMin son har kommit till Sverige i år. Kan han få språkstöd?\n"
     "Han pratar lite svenska men förstår inte allt.\n\nTack på förhand!\nNadia"),
    ("vardnadshavare", "Anders Wik", "anders.wik@example.com",
     "Sv: Skolskjuts – ändrad tid",
     "Tack för informationen. Jag har berättat för min son att bussen kommer "
     "kl 07:45 från nu och framöver.\n\nHälsningar,\nAnders"),
    # Myndigheter
    ("myndighet", "Skolverket", "info@skolverket.example",
     "Dnr 2026:5678 – Begäran om uppgifter",
     "Skolverket bedriver en utredning om elevhälsan och begär uppgifter om\n"
     "ert arbetssätt och resurser. Svar senast 2026-11-15.\n\nMed vänlig hälsning,\nSkolverket"),
    ("myndighet", "Skolinspektionen", "inspektion@skolinsp.example",
     "Tillsyn – anmälan om brister",
     "Hej,\n\nVi har mottagit anmälan om brister i skolskjutsen. Vi kan behöva\n"
     "komma för en tillsyn. Vi hör av oss med tid.\n\nSkolinspektionen"),
    ("myndighet", "Socialtjänsten", "soc@kommunen.example",
     "Uppgifter om elev – konfidentiellt",
     "Hej,\n\nVi utreder ett ärende som gäller en elev på er skola. Vi behöver\n"
     "uppgifter om närvaro och skolprestationer.\n\nMed vänlig hälsning,\n"
     "Socialtjänsten, Exempelstad kommun"),
    ("myndighet", "Försäkringskassan", "info@forsakring.example",
     "Sjukpenning – intyg behövs",
     "Hej,\n\nVi behöver ett intyg från er om att eleven är anmäld och går i skolan.\n"
     "Det gäller sjukpenning för elev i åk 9.\n\nFörsäkringskassan"),
    ("myndighet", "Polisen", "info@polisen.example",
     "Rutinuppföljning – säkerhet",
     "Hej,\n\nSom en del av rutinuppföljning vill vi ha en överblick över säkerhetsrutiner.\n"
     "Kan ni skicka er säkerhetspolicy?\n\nPolisen, Säkerhetsenheten"),
    ("myndighet", "Skolnämnden", "skolnamnden@kommunen.example",
     "Information – nya styrelseledamöter",
     "Hej,\n\nHärmed informerar vi om nya styrelseledamöter som valts.\n"
     "Ni hittar informationen i bilagan.\n\nSkolnämnden"),
    ("myndighet", "Försäkringskassan", "arbetsgivare@forsakring.example",
     "Rapportering – sjukfrånvaro personal",
     "Hej,\n\nHärmed påminner vi om rapporteringsskyldighet för personal som är sjukskriven "
     "mer än 14 dagar.\n\nFörsäkringskassan"),
    # Personal
    ("personal", "Fredrik Larsson", "fredrik.l@example.se",
     "Jobbansökan – lärare åk 4-6",
     "Hej!\n\nJag ansöker till tjänsten som lärare åk 4-6 som jag såg på er hemsida.\n"
     "Bifogar CV och personligt brev.\n\nVänliga hälsningar,\nFredrik Larsson"),
    ("personal", "Maria Svensson", "m.svensson@example.se",
     "Sjukintyg – vikarie",
     "Hej,\n\nBifogat finner ni mitt sjukintyg. Jag är frisk från 2026-10-20.\n\n"
     "Vänliga hälsningar,\nMaria Svensson\n(Vikarie)"),
    ("personal", "HR-avdelningen", "hr@skolan.example",
     "Schema – november",
     "Hej alla!\n\nHär kommer utkastet till schemat för november. Kommer med synpunkter "
     "senast fredag.\n\nHR-avdelningen"),
    ("personal", "Anna Björk", "anna.bjork@example.se",
     "Ledighetsansökan – egen",
     "Hej rektor,\n\nJag ansöker om semesterledighet under vecka 48. Kan du bekräfta?\n\n"
     "Vänliga hälsningar,\nAnna Björk"),
    ("personal", "Bengt-Olof Nilsson", "bo.nilsson@example.se",
     "Fråga om lön",
     "Hej HR,\n\nJag har en fråga om min lön. Jag har inte fått min lönebesked i detta.\n"
     "Kan ni kontrollera?\n\nTack,\nBengt-Olof"),
    # Anmälan om kränkande behandling
    ("krankande", "Ingrid Holm", "ingrid.h@example.se",
     "Anmälan om kränkande behandling",
     "Hej rektor!\n\nMin son i åk 6 har blivit utestängd från sin kompisgrupp i flera veckor.\n"
     "Han får inte med sig mat till lunchen och barnen fnissar åt honom.\n"
     "Jag vill anmäla detta som kränkande behandling.\n\nVänliga hälsningar,\nIngrid Holm"),
    ("krankande", "Thomas Ek", "thomas.ek@example.com",
     "Sv: Anmälan – kränkande ord",
     "Tack för att ni hörde av er. Jag vill tillägga att det har hänt flera gånger\n"
     "under de senaste månaderna. Jag har också pratat med andra föräldrar.\n\n"
     "Vänliga hälsningar,\nThomas Ek"),
    ("krankande", "Fatima Alí", "fatima.ali@example.se",
     "Anmälan – rasistiska ord",
     "Hej,\n\nMin dotter har blivit kallad rasistiska namn i korridoren i dag.\n"
     "Hon är jättebesviken och vill inte gå till skolan.\n"
     "Vad gör ni åt det?\n\nMed vänlig hälsning,\nFatima Alí"),
    # Begäran om allmän handling
    ("begaran", "Journalisten", "nyheter@lokalbladet.example",
     "Begäran om allmän handling",
     "Hej,\n\nJag begär att få ta del av skolans protokoll för styrelsemöten under 2026.\n"
     "Jag är journalist på Lokalt Blad.\n\nMed vänlig hälsning,\nJournalisten"),
    ("begaran", "Medborgare", "medborgare@example.se",
     "Begäran – kvalitetsrapport",
     "Hej,\n\nEnligt Offentlighets- och sekretesslagen begär jag att få ta del av\n"
     "era kvalitetsrapport för 2025.\n\nMed vänlig hälsning,\nMedborgaren"),
    ("begaran", "Forskaren", "forskare@universitet.example",
     "Begäran om data – forskningsprojekt",
     "Hej,\n\nJag bedriver en forskningsstudie om skolresultat och begär att få ta del av\n"
     "anonymiserad data om elevprestationer.\n\nMed vänlig hälsning,\nForskaren"),
    # Tillbud och olyckor
    ("olycka", "Skolsköterskan", "skolskoterskan@skolan.example",
     "Tillbud – elev fick i sig främmande föremål",
     "Hej,\n\nI dag fick en elev i åk 1 i sig en liten plastbit. Eleven är iordning men "
     "vi vill rapportera det.\n\nMed vänlig hälsning,\nSkolsköterskan"),
    ("olycka", "Rektorn", "rektor@skolan.example",
     "Olycka – elev skadad på rasten",
     "Hej,\n\nEn elev i åk 4 skadade sig på rasten i dag. Hennes mor har informerats.\n"
     "Vi kommer att utreda hur olyckan kunde hända.\n\nRektorn"),
    # Nyhetsbrev, reklam och skräppost
    ("skrap", "Skolmatservice", "info@skolmatservice.example",
     "Vårt nyhetsbrev – oktober",
     "Hej!\n\nHär kommer vårt nyhetsbrev för oktober. Vi har nya recept och information "
     "om maten vi serverar.\n\nVänliga hälsningar,\nSkolmatservice AB"),
    ("skrap", "Bokförlaget", "erbjudande@bokforlag.example",
     "Erbjudande – nya läroböcker",
     "Hej!\n\nVi har nya läroböcker i matte och svenska. Erbjudande: 20% rabatt i oktober!\n"
     "Kontakta oss för offert.\n\nBokförlaget AB"),
    ("skrap", "Reklam", "info@reklam.example.se",
     "Spar på er nästa faktura!",
     "Hej!\n\nVi kan erbjuda er bättre villkor för ert avtal. Kontakta oss idag!\n"
     "Detta är ett generellt erbjudande.\n\nVänliga hälsningar,\nReklam AB"),
    # Protokoll och interna dokument
    ("protokoll", "Sekreteraren", "sekreteraren@skolan.example",
     "Utkast – protokoll styrelsemöte",
     "Hej alla styrelseledamöter,\n\nHär kommer utkastet till protokoll för styrelsemötet "
     "som hölls den 8 oktober.\n\nSekreteraren"),
    ("protokoll", "Mötesskrivaren", "mote@skolan.example",
     "Protokoll – personalmöte",
     "Hej alla!\n\nHär kommer protokoll från personalmötet i fredags.\n\nMötesskrivaren"),
    # Övrigt
    ("ovrigt", "Fastighets AB", "service@fastighet.example.se",
     "Service – hissen",
     "Hej,\n\nHissen i hus B kommer att vara nere för service i morgon mellan 08:00 och 12:00.\n\n"
     "Fastighets AB"),
    ("ovrigt", "Kommunen", "info@kommunen.example",
     "Information – avfallssortering",
     "Hej!\n\nVi vill påminna om rätt avfallssortering. Bifogar informationsskrivelse.\n\n"
     "Kommunen"),
    ("ovrigt", "Lärosäte AB", "info@larosate.example",
     "Erbjudande – kurser för personal",
     "Hej!\n\nVi erbjuder kurser för er personal i digitala verktyg. Kontakta oss för mer info!\n\n"
     "Lärosäte AB"),
    ("ovrigt", "Vattentjänst AB", "kundservice@vatten.example.se",
     "Vattenkvalitet – information",
     "Hej,\n\nVi vill informera om att vattenkvaliteten i era ledningar har kontrollerats. "
     "Allt är iordning.\n\nVattentjänst AB"),
    ("ovrigt", "Bussbolaget", "info@buss.example.se",
     "Ändrad bussrutning",
     "Hej,\n\nFrån och med nästa måndag ändras bussrutten 45. Bussen kommer att passera "
     "skolan kl 07:45 istället för 07:30.\n\nBussbolaget"),
]


def skapa_dokument(rng, index, tidpunkt):
    """Skapa en enda dokument (fil + metadata). Returnerar (kanal, data, namn, mime)."""
    # Välj kanal baserat på proportioner:
    # MEJL ca 60, SKANNER ca 15, UPLOAD ca 10, EGEN ca 8, WEBB ca 3, INFOMENTOR ca 2, NEXTCLOUD ca 2
    roll = rng.random()
    if roll < 0.60:
        kanal = "MEJL"
    elif roll < 0.75:
        kanal = "SKANNER"
    elif roll < 0.85:
        kanal = "UPLOAD"
    elif roll < 0.93:
        kanal = "EGEN"
    elif roll < 0.96:
        kanal = "WEBB"
    elif roll < 0.98:
        kanal = "INFOMENTOR"
    else:
        kanal = "NEXTCLOUD"

    # Välj mall baserat på proportioner:
    # faktura 15, vardnadshavare 20, myndighet 12, personal 10, krankande 4,
    # begaran 4, olycka 4, skrap 10, protokoll 8, ovrigt 13
    roll2 = rng.random()
    if roll2 < 0.15:
        typ = "faktura"
    elif roll2 < 0.35:
        typ = "vardnadshavare"
    elif roll2 < 0.47:
        typ = "myndighet"
    elif roll2 < 0.57:
        typ = "personal"
    elif roll2 < 0.61:
        typ = "krankande"
    elif roll2 < 0.65:
        typ = "begaran"
    elif roll2 < 0.69:
        typ = "olycka"
    elif roll2 < 0.79:
        typ = "skrap"
    elif roll2 < 0.87:
        typ = "protokoll"
    else:
        typ = "ovrigt"

    # Välj en mall av rätt typ (cirkulärt)
    mallar = [m for m in MEJL_MALLAR if m[0] == typ]
    if not mallar:
        mallar = MEJL_MALLAR
    mall = mallar[rng.randint(0, len(mallar) - 1)]

    # Skapa innehåll
    if kanal == "MEJL":
        # Mejl – vissa med bilaga, vissa utan
        if rng.random() < 0.5:
            # Mejl utan bilaga – bara text
            eml = (
                f"From: {mall[2]}\n"
                f"To: arkiv@skolan.example\n"
                f"Subject: {mall[3]}\n"
                f"Date: {tidpunkt.strftime('%a, %d %b %Y %H:%M:%S +0100')}\n"
                f"Message-ID: <dag-{index}@skolan.example>\n"
                f"\n"
                f"{mall[4]}\n"
            )
            data = eml.encode("utf-8")
            namn = f"mejl_{index}.eml"
            mime = "application/eml"
        else:
            # Mejl med bilaga – välj format
            fmt_roll = rng.random()
            if fmt_roll < 0.6:
                data = _pdf(mall[4])
                namn = f"bilaga_{index}.pdf"
                mime = "application/pdf"
            elif fmt_roll < 0.75:
                data = _docx(mall[4])
                namn = f"bilaga_{index}.docx"
                mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            elif fmt_roll < 0.85:
                data = _xlsx([[mall[3]], [mall[4]]])
                namn = f"bilaga_{index}.xlsx"
                mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            elif fmt_roll < 0.92:
                data = _jpg()
                namn = f"foto_{index}.jpg"
                mime = "image/jpeg"
            elif fmt_roll < 0.97:
                data = _png()
                namn = f"screenshot_{index}.png"
                mime = "image/png"
            else:
                data = mall[4].encode("utf-8")
                namn = f"notering_{index}.txt"
                mime = "text/plain"
    elif kanal == "SKANNER":
        # Skannad post – alltid image-PDF
        data = _pdf(mall[4], img_mode=True)
        namn = f"skannad_{index}.pdf"
        mime = "application/pdf"
    elif kanal == "UPLOAD":
        # Personalladdade – PDF vanligast
        fmt_roll = rng.random()
        if fmt_roll < 0.7:
            data = _pdf(mall[4])
            namn = f"uppladdad_{index}.pdf"
            mime = "application/pdf"
        elif fmt_roll < 0.85:
            data = _docx(mall[4])
            namn = f"uppladdad_{index}.docx"
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            data = mall[4].encode("utf-8")
            namn = f"uppladdad_{index}.txt"
            mime = "text/plain"
    elif kanal == "EGEN":
        # Egen dokument – PDF
        data = _pdf(mall[4])
        namn = f"egen_{index}.pdf"
        mime = "application/pdf"
    else:
        # WEBB, INFOMENTOR, NEXTCLOUD – PDF eller text
        if rng.random() < 0.7:
            data = _pdf(mall[4])
            namn = f"{kanal.lower()}_{index}.pdf"
            mime = "application/pdf"
        else:
            data = mall[4].encode("utf-8")
            namn = f"{kanal.lower()}_{index}.txt"
            mime = "text/plain"

    return kanal, data, namn, mime


def seed_dag(katalog):
    """Fyll diariet med 100 inkomna oklassade handlingar för en dag."""
    os.makedirs(katalog, exist_ok=True)
    db_path = os.path.join(katalog, "d.db")
    obj_path = os.path.join(katalog, "obj")
    os.environ["DIARIUM_DB"] = db_path
    os.environ["DIARIUM_STORE"] = obj_path

    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import Store

    conn = connect(db_path)
    store = Store(obj_path)
    rng = random.Random(SEED)

    nu = stockholm_now()
    # Fokusera på dagens tid: 07:00–17:30
    start = nu.replace(hour=7, minute=0, second=0, microsecond=0)
    slut = nu.replace(hour=17, minute=30, second=0, microsecond=0)
    span = (slut - start).total_seconds()

    kanal_antal = {}
    for i in range(100):
        # Tid: tätast på förmiddagen (kvadratrot-fördelning)
        roll = rng.random()
        # Flera dokument på förmiddagen: sqrt(roll) skiftar mot morgonen
        roll_adj = roll * roll
        offset = roll_adj * span
        tidpunkt = start + timedelta(seconds=offset)

        kanal, data, namn, mime = skapa_dokument(rng, i, tidpunkt)

        # Inkom-tid
        inkom_str = tidpunkt.strftime("%Y-%m-%dT%H:%M:%S+01:00")

        # Ingest – OKLASSAD, ligger i inkorgen
        ingest(conn, store, data, namn, mime, kanal=kanal, inkom=inkom_str)

        kanal_antal[kanal] = kanal_antal.get(kanal, 0) + 1

    # Några mejl från kvällen innan (efter 17:30 föregående dag)
    for i in range(3):
        tidpunkt = nu - timedelta(days=1)
        tidpunkt = tidpunkt.replace(hour=18 + i, minute=rng.randint(0, 59), second=0, microsecond=0)
        kanal, data, namn, mime = skapa_dokument(rng, 100 + i, tidpunkt)
        # Tvinga till MEJL-kanal för kvällsmejl
        inkom_str = tidpunkt.strftime("%Y-%m-%dT%H:%M:%S+01:00")
        ingest(conn, store, data, namn, mime, kanal="MEJL", inkom=inkom_str)
        kanal_antal["MEJL"] = kanal_antal.get("MEJL", 0) + 1

    conn.commit()
    conn.close()

    print(f"Skapade 103 handlingar (100 + 3 kvällsmejl).")
    print(f"Fördelning per kanal: {kanal_antal}")
    return kanal_antal


def main(katalog=None):
    argv = [a for a in sys.argv[1:] if a != "--tom"]
    katalog = katalog or (argv[0] if argv else None)
    if not katalog:
        print("Användning: seed_dag.py <katalog>")
        return 1
    print("Databas:", os.path.join(katalog, "d.db"))
    seed_dag(katalog)
    return 0


if __name__ == "__main__":
    sys.exit(main())
