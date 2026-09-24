"""Gate (senior): uppladdning från webbsidan leder till den nya handlingen, och dubbletter syns."""
from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_uppladdning_gar_till_handlingen_och_visar_dubblett(env):
    client, db = env
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"}
    fil = ("brev.pdf", b"%PDF-1.4 samma innehall", "application/pdf")
    r1 = client.post("/api/upload", files={"file": fil}, headers=h)
    r2 = client.post("/api/upload", files={"file": fil}, headers=h)
    a, b = r1.json()["handling_id"], r2.json()["handling_id"]
    assert r2.headers["hx-redirect"] == f"/handlingar/{b}"
    sida = client.get(f"/handlingar/{b}").text
    assert f'href="/handlingar/{a}"' in sida and "Samma fil finns också" in sida
    assert "Samma fil finns också" not in client.get("/handlingar/1").text
    # Utan htmx (API-klient): bara JSON.
    r3 = client.post("/api/upload", files={"file": ("x.pdf", b"%PDF-1.4 annat", "application/pdf")},
                     headers={"X-CSRF": client.cookies.get("csrf")})
    assert "hx-redirect" not in r3.headers
