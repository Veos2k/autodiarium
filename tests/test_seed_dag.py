"""Test att seed_dag lägger till 100 nya oklassade handlingar med realistisk fördelning."""
import os
import pytest
import seed_demo


@pytest.fixture
def demo_katalog(tmp_path):
    """Skapa ett demodiarium med seed_demo."""
    katalog = str(tmp_path / "demo")
    seed_demo.seed(katalog)
    return katalog


def test_seed_dag_lagger_till_100_handlar(demo_katalog):
    """Kontrollera att seed_dag lägger till exakt 103 nya oklassade handlingar."""
    from diarium.db import connect
    from seed_dag import seed_dag

    db_path = os.path.join(demo_katalog, "d.db")

    # Räkna handlingar före
    conn = connect(db_path)
    fore = conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    conn.close()

    # Kör seed_dag
    kanal_antal = seed_dag(demo_katalog)

    # Räkna handlingar efter
    conn = connect(db_path)
    efter = conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    nya = efter - fore
    assert nya == 103, f"Förväntade 103 nya handlingar, fick {nya}"

    # Kontrollera att MEJL är vanligast
    mejl_antal = conn.execute(
        "SELECT COUNT(*) FROM handling WHERE kanal = 'MEJL'"
    ).fetchone()[0]
    total_antal = conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    assert mejl_antal > total_antal / 2, f"MEJL ska vara vanligast: {mejl_antal}/{total_antal}"

    # Kontrollera att flera kanaler förekommer
    kanaler = set()
    rows = conn.execute("SELECT kanal FROM handling GROUP BY kanal").fetchall()
    for row in rows:
        kanaler.add(row[0])
    assert len(kanaler) >= 5, f"Förväntade minst 5 kanaler, fick {len(kanaler)}"

    # Kontrollera att de nya handlingarna är oklassade
    # (de ska ha process_kod IS NULL)
    oklassade = conn.execute(
        "SELECT COUNT(*) FROM handling WHERE process_kod IS NULL"
    ).fetchone()[0]
    assert oklassade >= 100, f"Förväntade minst 100 oklassade, fick {oklassade}"

    conn.close()
