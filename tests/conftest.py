import os

os.environ["DIARIUM_SCHEMA"] = "0"  # schemat i webbservern startar aldrig i testerna
os.environ["DIARIUM_JOBB_SYNKRONT"] = "1"  # jobb som startas från webbsidan körs klart innan svaret (bara i testerna)

import pytest


@pytest.fixture(autouse=True)
def _nollstall_inloggningssparr():
    """Spärren mot gissade koder finns i minnet. Varje test börjar utan tidigare fel."""
    from diarium.auth import SPARR
    SPARR._fel.clear()
    yield
