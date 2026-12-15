"""Provfall för AI-stödets sökning efter handlingarna i en begäran (BV1–BV9, docs/plan/2026-12-02_begaran_ai_soker_i_varv.md).

Facit är handlingarnas beskrivning (och ärendets rubrik när beskrivningen inte räcker) i demon, så att det håller när
id ändras. Fall 1 är fallet från demon 2026-12-02: orosanmälan om alkohol finns bara i en kopia av demons databas från
den dagen, inte i seed_demo. En kopia av demons databas är alltså underlaget, aldrig den levande. I en kopia av
seeden 2026-12-14 handlar ingen handling om alkohol (snus och vape är inte alkohol), så där är rätt svar ingen handling.
"""

# (text i begäran, facit: lista med (beskrivning, ärendets rubrik eller None))
FALL = [
    ("Kopior av skolans sparade handlingar som rör alkohol.",
     [("Anmälan om oro för elev – årskurs 9", "Anmälan om oro för alkohol eller droger, 9A")]),
    # Händelserapporten från rasten (en elev föll och skrapade knät) är också en rapport om en olycka (seeden 2026-12-14).
    ("Jag vill ta del av rapporterna om olyckor och tillbud på skolan.",
     [("Tillbudsrapport – förskolegård", None), ("Tillbudsrapport – halkolycka i idrottshallen – åk 6", None),
      ("Händelserapport från rasten – åk 4B", None)]),
    # Avtalet heter "Avtal – städtjänster" sedan seeden 2026-12-14 (förut "Avtal – städtjänster 2026–2028").
    ("Jag begär kopior av skolans avtal och offerter om städning och fönsterputs.",
     [("Avtal – städtjänster", None), ("Offert – fönsterrengöring – Klar Fönsterservice AB", None)]),
    ("Kan jag få se fakturorna för läromedel?",
     [("Faktura – läromedel matematik", None), ("Faktura – läromedel – Bokhandeln Kunskapen AB", None)]),
    # Seeden 2026-12-14 har bara protokollet från elevrådets möte i december: rätt svar är då ingen handling.
    ("Jag vill ha protokollet från elevrådets möte i oktober.",
     [("Protokoll – elevrådets möte – 2026-10-13", None)]),
    # Begäran om yttrande kom från Skolinspektionen 2026-12-11 (seeden 2026-12-14).
    ("Vad har Skolinspektionen skickat till skolan i höst?",
     [("Underrättelse om regelbunden tillsyn – Exempelskolan F–9", None),
      ("Begäran om yttrande – klagomål – grundskola", None)]),
    ("Jag vill ta del av handlingarna om kränkningen i omklädningsrummet i åk 8.",
     [("Dokumentation av kränkande behandling", "Kränkande behandling, åk 8, omklädningsrummet"),
      ("Anmälan till huvudman om kränkande behandling", "Kränkande behandling, åk 8, omklädningsrummet")]),
    ("Skicka skolans handlingar om specialkost och allergier.",
     [("Specialkost – allergi – elev åk 2", None)]),
]
