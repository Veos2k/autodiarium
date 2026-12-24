"""Den påhittade skolan i demon: inställningar, personal, elever och vårdnadshavare (docs/plan/2026-12-24_ny_demo.md).

Allt är påhittat. Telefonnumren är ur PTS nummerserier för film och böcker (070-174 06 05 till 99, 08-465 004 xx)."""

SKOLA = "Åsmyrans Friskola AB"
DOMAN = "asmyran.example"
REGISTRATOR = f"registrator@{DOMAN}"

INSTALLNINGAR = {
    "huvudman_namn": SKOLA, "huvudman_orgnr": "559900-0010", "huvudman_postadress": "Box 41, 199 41 Åsmyra",
    "huvudman_besoksadress": "Smedjevägen 8, Åsmyra", "huvudman_epost": REGISTRATOR, "huvudman_telefon": "08-465 004 10",
    "huvudman_oppettider": "vardagar 8–12 och 13–16", "huvudman_dso": f"Dataskyddsombudet, dso@{DOMAN}",
    "huvudman_kommuner": "Åsmyra kommun och Hedlunda kommun",
    "huvudman_enheter": "Förskolan Kotten, Åsmyraskolan F–9, Fritidshemmet Grenen", "huvudman_storlek": "STOR",
    "kontaktperson": f"registratorn Rita Registrator, {REGISTRATOR}", "swish_nummer": "123 900 41 41",
    "eht_anmal_doman": DOMAN, "lamna_in": "1", "portal": "pa", "ovningslage": "pa",
}

# (namn, titel, klass eller avdelning som personen är mentor för)
PERSONAL = [
    ("Bo Beslutsfattare", "Rektor", ""), ("Rita Registrator", "Registrator", ""), ("Eva Elevhälsa", "Kurator", ""),
    ("Gunilla Ros", "Skolsköterska", ""), ("Pontus Ahl", "Specialpedagog", ""), ("Leif Granat", "Vaktmästare", ""),
    ("Sofia Tegner", "Förskollärare", "Igelkotten"), ("Yusuf Demir", "Barnskötare", "Ekorren"),
    ("Camilla Bohlin", "Lärare F–3", "FA"), ("Henrik Palm", "Lärare F–3", "1A"), ("Ingrid Falk", "Lärare F–3", "2A"),
    ("Mattias Rönn", "Lärare F–3", "3A"), ("Lena Sandin", "Lärare 4–6", "4A"), ("Jonas Ek", "Lärare 4–6", "5A"),
    ("Farida Rahimi", "Lärare 4–6", "6A"), ("Patrik Holst", "Lärare i matematik och NO", "7A"),
    ("Marie Dahlgren", "Lärare i svenska och engelska", "8A"), ("Stefan Brink", "Lärare i idrott och hälsa", "9A"),
    ("Emil Kvist", "Fritidslärare", ""),
]

# Klass: "Namn (kön) | vårdnadshavare, telefon | vårdnadshavare, telefon". Efternamnet pekar ofta ut familjen, som i
# en riktig skola. Elsa Lindqvist finns i två klasser: då måste man välja rätt elev.
KLASSER = {
    "Igelkotten": ["Sigge Löfgren P|Karolina Löfgren, 070-174 06 05|Anders Löfgren, 070-174 06 06", "Maja Nordin F|Sara Nordin, 070-174 06 07",
                   "Ali Hassan P|Leyla Hassan, 070-174 06 08", "Tyra Berglund F|Johan Berglund, 070-174 06 09"],
    "Ekorren": ["Vilgot Sjölund P|Emma Sjölund, 070-174 06 10", "Stella Åberg F|Petra Åberg, 070-174 06 11",
                "Omar Farah P|Hodan Farah, 070-174 06 12"],
    "FA": ["Alma Persson F|Kristin Persson, 070-174 06 13", "Hugo Lind P|Daniel Lind, 070-174 06 14",
           "Saga Nyberg F|Therese Nyberg, 070-174 06 15", "Elis Mohlin P|Fredrik Mohlin, 070-174 06 16"],
    "1A": ["Astrid Wallin F|Maria Wallin, 070-174 06 17", "Noel Carlsson P|Jenny Carlsson, 070-174 06 18",
           "Leah Tesfaye F|Selam Tesfaye, 070-174 06 19", "Viggo Hedström P|Oskar Hedström, 070-174 06 20"],
    "2A": ["Elsa Lindqvist F|Anna Lindqvist, 070-174 06 21", "Alve Björk P|Jenny Björk, 070-174 06 22|Martin Björk, 070-174 06 23",
           "Ines Moreno F|Carla Moreno, 070-174 06 24", "Folke Strand P|Ulrika Strand, 070-174 06 25"],
    "3A": ["Melvin Åkesson P|Linda Åkesson, 070-174 06 26|Peter Åkesson, 070-174 06 27", "Freja Holmgren F|Karin Holmgren, 070-174 06 28",
           "Adam Yilmaz P|Elif Yilmaz, 070-174 06 29", "Lova Sundin F|Mikael Sundin, 070-174 06 30"],
    "4A": ["Nora Wikander F|Helena Wikander, 070-174 06 31", "Theo Engström P|Malin Engström, 070-174 06 32",
           "Selma Karlberg F|Niklas Karlberg, 070-174 06 33", "Ibrahim Osman P|Fatima Osman, 070-174 06 34"],
    "5A": ["Elsa Lindqvist F|Robert Lindqvist, 070-174 06 35", "Milo Forsberg P|Annika Forsberg, 070-174 06 36",
           "Juni Söderlund F|Erika Söderlund, 070-174 06 37", "Wilmer Dahl P|Susanne Dahl, 070-174 06 38"],
    "6A": ["Tilde Hammar F|Johan Hammar, 070-174 06 39|Cecilia Hammar, 070-174 06 40", "Vera Lundin F|Pia Lundin, 070-174 06 41",
           "Klara Mattsson F|Lotta Mattsson, 070-174 06 42", "Axel Berg P|Henrik Berg, 070-174 06 43"],
    "7A": ["Liam Sandberg P|Eva Sandberg, 070-174 06 44", "Meja Fransson F|Tobias Fransson, 070-174 06 45",
           "Hamza Aziz P|Nadia Aziz, 070-174 06 46", "Smilla Norén F|Gustaf Norén, 070-174 06 47"],
    "8A": ["Ludvig Ström P|Ann Ström, 070-174 06 48", "Casper Nyqvist P|Marie Nyqvist, 070-174 06 49",
           "Ronja Eklöf F|Björn Eklöf, 070-174 06 50", "Isak Wester P|Lisbeth Wester, 070-174 06 51"],
    "9A": ["Amira Haddad F|Rana Haddad, 070-174 06 52", "Oliver Lundgren P|Kent Lundgren, 070-174 06 53",
           "Tuva Kjellberg F|Åsa Kjellberg, 070-174 06 54", "Anton Vikström P|Lars Vikström, 070-174 06 55"],
}
FORSKOLA = ("Igelkotten", "Ekorren")
SKYDD = "Nora Wikander"  # skyddade personuppgifter


def adress(namn, doman=DOMAN):
    tabell = str.maketrans("åäöéüÅÄÖ", "aaoeuAAO")
    return namn.translate(tabell).lower().replace(" ", ".").replace("–", "-") + "@" + doman


def personal_csv():
    rader = ["Namn;Titel;E-post;Enhet;Avdelning"]
    for namn, titel, klass in PERSONAL:
        rader.append(";".join([namn, titel, adress(namn), "Förskola" if klass in FORSKOLA else "Grundskola",
                               klass if klass in FORSKOLA else ""]))
    return "\r\n".join(rader).encode()


def elever_csv(forskola):
    mentor = {k: adress(n) for n, _, k in PERSONAL if k}
    rader = [("Barn;Avdelning" if forskola else "Elev;Klass") +
             ";Enhet;Kön;E-post;Vårdnadshavare 1;Telefon 1;E-post 1;Vårdnadshavare 2;Telefon 2;E-post 2;Mentor"]
    sedda = {}
    for klass, elever in KLASSER.items():
        if (klass in FORSKOLA) != forskola:
            continue
        for rad in elever:
            elev, *vh = rad.split("|")
            namn, kon = elev[:-2], {"F": "Flicka", "P": "Pojke"}[elev[-1]]
            sedda[namn] = sedda.get(namn, 0) + 1
            post = "" if forskola else adress(namn).replace("@", ("2" if sedda[namn] > 1 else "") + "@elev.")
            v = [f"{n};{t};{adress(n, 'post.example')}" for n, t in (x.split(", ") for x in vh)] + [";;"]
            rader.append(";".join([namn, klass, "Förskola" if forskola else "Grundskola", kon, post, v[0], v[1], mentor[klass]]))
    return "\r\n".join(rader).encode()
