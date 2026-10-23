"""Versionerade statiska filer cachas länge; sidor och handlingar aldrig (snabbhet 2026-10-23)."""
import re

from test_ui_flows import env, logga_in  # noqa: F401


def test_versionerad_statisk_fil_cachas_men_inte_sidan(env):
    client, _ = env
    logga_in(client, "ADMIN")
    html = client.get("/").text
    for fil in ("app.css", "app.js", "htmx.min.js"):
        url = re.search(r'/static/' + re.escape(fil) + r'\?v=[0-9a-f]+', html)
        assert url, f"{fil} länkas med version"
        r = client.get(url.group(0))
        assert r.status_code == 200 and r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert "immutable" not in client.get("/static/app.css").headers.get("cache-control", "")
    assert client.get("/").headers["cache-control"] == "no-store"
