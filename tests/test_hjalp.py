"""Tests for help pages (WP2)."""
import os
import re

import diarium.katalog as katalog
import diarium.service as service

CONTENT_DIR = katalog.CONTENT_DIR

def test_markdown_escapes_html():
    """Raw HTML is escaped."""
    result = service.render_markdown("<script>alert('xss')</script>")
    assert "&lt;script&gt;" in result, f"Expected escaped HTML, got: {result}"
    assert "<script>" not in result, f"Raw HTML not escaped: {result}"

def test_markdown_renders_heading():
    """Headings render correctly."""
    result = service.render_markdown("# Title")
    assert "<h1>Title</h1>" in result

def test_markdown_renders_list():
    """Lists render correctly."""
    result = service.render_markdown("- Item 1\n- Item 2")
    assert "<li>Item 1</li>" in result
    assert "<li>Item 2</li>" in result

def test_content_dirs_exist():
    """Content directories exist with placeholder files."""
    for mapp in ["handbok", "externa", "dokument"]:
        path = os.path.join(CONTENT_DIR, mapp)
        assert os.path.exists(path), f"Missing dir: {path}"
        files = os.listdir(path)
        assert len(files) >= 1, f"Empty dir: {path}"

def test_onboarding_exists():
    """Onboarding file exists."""
    path = os.path.join(CONTENT_DIR, "onboarding.md")
    assert os.path.exists(path), f"Missing file: {path}"

def test_all_md_files_have_heading():
    """Every .md file has exactly one "# " heading."""
    for mapp in ["handbok", "externa", "dokument"]:
        mapp_path = os.path.join(CONTENT_DIR, mapp)
        for f in os.listdir(mapp_path):
            if f.endswith('.md'):
                full_path = os.path.join(mapp_path, f)
                with open(full_path, 'r') as fh:
                    content = fh.read()
                # Count "# " headings
                headings = [line for line in content.split('\n') if line.startswith('# ')]
                assert len(headings) == 1, f"{full_path}: expected 1 heading, got {len(headings)}"

def test_onboarding_has_heading():
    """Onboarding file has exactly one heading."""
    path = os.path.join(CONTENT_DIR, "onboarding.md")
    with open(path, 'r') as fh:
        content = fh.read()
    headings = [line for line in content.split('\n') if line.startswith('# ')]
    assert len(headings) == 1, f"onboarding.md: expected 1 heading, got {len(headings)}"

def test_all_md_files_render():
    """Every .md file renders without error."""
    import markdown
    for mapp in ["handbok", "externa", "dokument"]:
        mapp_path = os.path.join(CONTENT_DIR, mapp)
        for f in os.listdir(mapp_path):
            if f.endswith('.md'):
                full_path = os.path.join(mapp_path, f)
                with open(full_path, 'r') as fh:
                    content = fh.read()
                try:
                    service.render_markdown(content)
                except Exception as e:
                    assert False, f"{full_path}: render failed: {e}"

def test_dokument_frontmatter():
    """Every dokument has valid front matter."""
    from diarium.katalog import las_frontmatter
    dokument_path = os.path.join(CONTENT_DIR, "dokument")
    for f in os.listdir(dokument_path):
        if f.endswith('.md'):
            full_path = os.path.join(dokument_path, f)
            with open(full_path, 'r') as fh:
                content = fh.read()
            try:
                front, body = las_frontmatter(content)
                # Check that every {{var}} in body is in frontmatter
                import re
                vars_in_body = set(re.findall(r'\{\{([^}]+)\}\}', body))
                vars_in_fm = set(front.get("variabler", []))
                for v in vars_in_body:
                    assert v in vars_in_fm, f"{f}: {{{{{v}}}}} in body but not in frontmatter"
                for v in vars_in_fm:
                    assert v in vars_in_body, f"{f}: {{{{{v}}}}} in frontmatter but not in body"
            except Exception as e:
                assert False, f"{f}: frontmatter error: {e}"
