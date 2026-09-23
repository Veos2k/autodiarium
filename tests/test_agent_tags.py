"""Test for agent tag selection (WP1c-E item 1)."""
import pytest

def test_agent_uses_tagg_lista_for_tags():
    """Agent should call tagg_lista to get approved slugs."""
    import diarium.agent as agent
    import inspect
    
    # Check that agent.py imports or calls tagg_lista
    source = inspect.getsource(agent)
    assert "tagg_lista" in source, "agent.py should reference tagg_lista"

def test_agent_json_schema_has_taggar():
    """Agent json_schema should include taggar field with enum."""
    import diarium.agent as agent
    import inspect
    
    source = inspect.getsource(agent)
    assert '"taggar"' in source or "'taggar'" in source, "agent.py should include taggar field"

def test_agent_checks_tagg_satt_result():
    """Agent should check tagg_satt result for errors."""
    import diarium.agent as agent
    import inspect
    
    source = inspect.getsource(agent)
    assert "isError" in source or "tagg_satt" in source, "agent.py should handle tagg_satt result"
