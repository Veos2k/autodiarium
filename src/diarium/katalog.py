"""Sekretesskatalog och informationshanteringsplan som data.

ponytail: in-memory dict, ladda från JSON-fil om katalogen växer eller
behöver ändras utan code-deploy.
"""

# Kända lagrum för sekretessmarkering
LAGRUM = {
    "OSL 23:2": {"skyddsintresse": "elevhälsa"},
    "OSL 23:3": {"skyddsintresse": "elevs personliga förhållanden"},
    "OSL 25:1": {"skyddsintresse": "personuppgiftsintegritet"},
    "OSL 25:2": {"skyddsintresse": "personuppgiftsintegritet"},
}

# Informationshanteringsplan: processer med bevarandetider (år)
# Minst 7 år för allmänna handlingar (16 f § skollagen)
IHP = {
    "3.1": {"namn": "Undervisning", "hantering": "REGISTRERAS", "bevarandetid_ar": 7},
    "3.2": {"namn": "Växande och lärande", "hantering": "REGISTRERAS", "bevarandetid_ar": 7},
    "3.3": {"namn": "Elevhälsa", "hantering": "REGISTRERAS", "bevarandetid_ar": 10},
    "3.4": {"namn": "Personal", "hantering": "REGISTRERAS", "bevarandetid_ar": 7},
    "3.5": {"namn": "Ekonomi", "hantering": "REGISTRERAS", "bevarandetid_ar": 10},
    "9.9": {"namn": "Övrigt", "hantering": "ORDNAS", "bevarandetid_ar": 7},
}
