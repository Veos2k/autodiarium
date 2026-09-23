"""Sekretesskatalog, informationshanteringsplan, manual och mallar som data.

ponytail: in-memory dict, ladda från JSON-fil om katalogen växer eller
behöver ändras utan code-deploy.
"""

MANUAL_VERSION = "v2.0.0"

# Manualens 9 punkter (manual://handbok)
MANUAL_TEXT = f"""# Diarium AI-manual {MANUAL_VERSION}

## 1. Roll och gränser
Du förbereder och ordnar. Du beslutar aldrig om utlämnande. Om du är osäker
markerar du sekretess och flaggar för en människa.

## 2. Allmän handling eller inte
Vad som räknas som inkommen och upprättad handling. Utkast och
minnesanteckningar. Privata mejl. Exempel på ringa betydelse.
Handlingar före 2027.

## 3. Beskrivningsregler
Mönstret "[Typ] – [ämne] – [enhet/årskurs]". Aldrig barns namn, hälsa,
diagnoser eller händelsedetaljer. Tio exempel på rätt och fel.

## 4. Sekretess
Hur katalogen används. Skillnaden mellan förskola (nästan allt är
sekretess) och skola (namn är oftast offentliga). Skyddade personuppgifter
maskas alltid och larmas.

## 5. Ärenden
Indelning efter informationshanteringsplanen och när samlingsärenden
används.

## 6. Begäran
Steg, tidsmål, efterforskningsförbudet, vårdnadshavares rätt till
uppgifter om sitt barn och listan över andra system.

## 7. Maskning
Maska så lite som möjligt, per uppgift, med lagrum på varje ruta.
Maska aldrig bara för att något är obekvämt.

## 8. Larmkriterier
Hot, våld, kränkning, oro för ett barn, skyddad identitet, tillsyn och
delgivning.

## 9. Förbjudet
Spåra källor, efterforska sökande, använda uppgifter för något annat
syfte och kontakta externa.
"""

# Sekretesskatalog enligt design doc "Sekretesskatalog"
LAGRUM = {
    "OSL 23:1": {"skyddar": "elevs personliga förhållanden", "skaderekvit": "omvänt"},
    "OSL 23:2": {"skyddar": "elevs hälsa", "skaderekvit": "omvänt"},
    "OSL 23:2 st.2": {"skyddar": "elevs hälsa (rättsfall)", "skaderekvit": "rakt"},
    "OSL 25:1": {"skyddar": "personuppgiftsintegritet", "skaderekvit": "omvänt"},
    "OSL 21:1": {"skyddar": "offentlig verksamhet", "skaderekvit": "omvänt"},
    "OSL 21:3": {"skyddar": "offentlig verksamhet (rättsfall)", "skaderekvit": "rakt"},
    "OSL 39:1": {"skyddar": "barns intressen", "skaderekvit": "omvänt"},
    "OSL 39:3": {"skyddar": "barns intressen (rättsfall)", "skaderekvit": "rakt"},
    "OSL 19:1": {"skyddar": "offentlig ordning/säkerhet", "skaderekvit": "omvänt"},
}

# Informationshanteringsplan: processer med bevarandetider (år)
IHP = {
    "3.1": {"namn": "Undervisning", "hantering": "REGISTRERAS", "bevarandetid_ar": 7},
    "3.2": {"namn": "Växande och lärande", "hantering": "REGISTRERAS", "bevarandetid_ar": 7},
    "3.3": {"namn": "Elevhälsa", "hantering": "REGISTRERAS", "bevarandetid_ar": 10},
    "3.4": {"namn": "Personal", "hantering": "REGISTRERAS", "bevarandetid_ar": 7},
    "3.5": {"namn": "Ekonomi", "hantering": "REGISTRERAS", "bevarandetid_ar": 10},
    "9.9": {"namn": "Övrigt", "hantering": "ORDNAS", "bevarandetid_ar": 7},
}

# Mallar (manual://mallar)
MALLAR = {
    "beslut": """Beslut om utlämnande av allmän handling

Sökande: [namn/anonym]
Datum: [datum]
Beslutsfattare: [namn]

Jag har prövat begäran och beslutar att lämna ut följande handlingar:
- [handling 1]
- [handling 2]

Lagrum: [lagrum]
Motivering: [motivering]
""",
    "besvarshanvisning": """Besvärshänvisning: Om du är missnöjd med detta beslut kan du överklaga till kammarrätten inom tre veckor från det att du fick beslutet.
""",
    "kvittens": """Kvittens på mottagen begäran

Din begäran har mottagits och registrerats.
""",
    "fraga_till_sokande": """Fråga till sökande

För att kunna pröva din begäran behöver vi veta mer.
""",
    "gdpr_utdrag": """Registerutdrag enligt GDPR artikel 15

Där föreligger följande personuppgifter om dig:
- [uppgift 1]
- [uppgift 2]
"""
}

# Config (config://lage)
# "lage" beräknas dynamiskt via service.effektivt_lage() -
# MINDRE före 2029-01-01 eller huvudman_storlek=MINDRE, annars FULL.
CONFIG = {
    "tidsmal_enkel_dagar": 1,
    "tidsmal_omfattande_dagar": 5,
    "avgift_kopia_kr": 5,
    "imap_server": "",
    "imap_user": "",
    "local_llm_url": "",
}


def _content_path(name):
    """Sökväg till content-fil."""
    import os
    return os.path.join(os.path.dirname(__file__), "content", name)


def ladda_taggar():
    """Ladda taggar från JSON-fil."""
    import json
    with open(_content_path("taggar.json"), "r") as f:
        return json.load(f)["taggar"]


def ladda_mallar():
    """Ladda alla mallar från filer."""
    import os
    import json
    mallar_dir = _content_path("mallar")
    mallar = {}
    for fname in os.listdir(mallar_dir):
        if not fname.endswith(".md"):
            continue
        with open(os.path.join(mallar_dir, fname), "r") as f:
            content = f.read()
        # Parse front matter
        if content.startswith("---"):
            parts = content.split("---", 2)
            fm = {}
            for line in parts[1].strip().split("\n"):
                if ":" in line:
                    key, val = line.split(":", 1)
                    fm[key.strip()] = val.strip()
            text = parts[2].strip()
            # Extract title (first # heading)
            title = ""
            for line in text.split("\n"):
                if line.startswith("# "):
                    title = line[2:].strip()
                    break
            mallar[fm.get("id", fname[:-3])] = {
                "id": fm.get("id", fname[:-3]),
                "kategori": fm.get("kategori", ""),
                "taggar": json.loads(fm.get("taggar", "[]")),
                "variabler": json.loads(fm.get("variabler", "[]")),
                "nar_anvands": fm.get("nar_anvands", ""),
                "titel": title,
                "text": text,
            }
    return mallar


def ladda_uppdrag():
    """Ladda alla uppdrag från filer."""
    import os
    uppdrag_dir = _content_path("uppdrag")
    uppdrag = {}
    for fname in os.listdir(uppdrag_dir):
        if not fname.endswith(".md"):
            continue
        with open(os.path.join(uppdrag_dir, fname), "r") as f:
            content = f.read()
        uppdrag[fname[:-3]] = content
    return uppdrag
