import pytest


@pytest.fixture(autouse=True)
def _nollstall_inloggningssparr():
    """Spärren mot gissade koder finns i minnet. Varje test börjar utan tidigare fel."""
    from diarium.auth import SPARR
    SPARR._fel.clear()
    yield
