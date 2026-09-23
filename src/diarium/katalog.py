"""Sekretesskatalog och informationshanteringsplan som data.

ponytail: in-memory dict, ladda från JSON-fil om katalogen växer eller
behöver ändras utan code-deploy.
"""

# Sekretesskatalog enligt design doc "Sekretesskatalog"
# Varje lagrum har skyddar (skyddsintresse) och skaderekvisit (omvänt/rakt)
LAGRUM = {
    "OSL 23:1": {"skyddar": "elevs personliga förhållanden", "skaderekvisit": "omvänt"},
    "OSL 23:2": {"skyddar": "elevs hälsa", "skaderekvisit": "omvänt"},
    "OSL 23:2 st.2": {"skyddar": "elevs hälsa (rättsfall)", "skaderekvisit": "rakt"},
    "OSL 25:1": {"skyddar": "personuppgiftsintegritet", "skaderekvisit": "omvänt"},
    "OSL 21:1": {"skyddar": "offentlig verksamhet", "skaderekvisit": "omvänt"},
    "OSL 21:3": {"skyddar": "offentlig verksamhet (rättsfall)", "skaderekvisit": "rakt"},
    "OSL 39:1": {"skyddar": "barns intressen", "skaderekvisit": "omvänt"},
    "OSL 39:3": {"skyddar": "barns intressen (rättsfall)", "skaderekvisit": "rakt"},
    "OSL 19:1": {"skyddar": "offentlig ordning/säkerhet", "skaderekvisit": "omvänt"},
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
