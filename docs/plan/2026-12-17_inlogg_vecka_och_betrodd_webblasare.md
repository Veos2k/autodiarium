# Inloggning: stanna inloggad i 7 dagar och betrodd webbläsare för 2FA

Beslut av användaren 2026-12-17.

## Mål

1. **Håll mig inloggad i 7 dagar** (`kom_ihag`): användaren kan vid inloggning välja att sessionen gäller i 7 dygn i stället för 2 timmar inaktivitet / 12 timmar max.
2. **Kom ihåg den här webbläsaren** (`lita_pa`, kaka `betrodd_webb`): användaren kan vid inloggning (eller på steg 2) välja att webbläsaren ska kommas ihåg för tvåfaktorverifiering, så att denna webbläsare inte frågar efter e-postkod igen — även efter att 7-dagarssessionen har löpt ut eller efter vanlig utloggning.

## Regler

- **R1 – Urkryssat som standard:** Båda valen är alltid urkryssade från start, med tydlig text om att bara använda dem på sin egen dator.
- **R2 – Lång session (7 dagar):** `session.utgar_at` sätts till `skapad_at + 7 dagar` (`auth.LANG_DAGAR = 7`). Då gäller `utgar_at` utan 2-timmars inaktivitetsgräns (`INAKTIV_MINUTER`), och kakorna `token` och `csrf` får `max_age = 7 * 86400`. Utan valet behålls dagens regler (2 h inaktivitet, 12 h max, sessionskakor utan `max_age`). Städraderingen i `auth.skapa` raderar bara utgångna korta och utgångna långa sessioner.
- **R3 – Betrodd webbläsare (hashede i DB):** Ny tabell `betrodd_webblasare (id_hash, anvandare_id, skapad_at, senast_anvand_at)`. Kakan `betrodd_webb` innehåller 256 bitar slump (`secrets.token_urlsafe(32)`), sätts med `httponly=True`, `samesite="lax"`, `secure` under HTTPS, `path="/inlogg"`, `max_age = 400 * 86400` (webbläsarnas maxgräns enligt RFC 6265bis). Endast SHA-256-hashen sparas i databasen.
- **R4 – Automatisk förnyelse:** Vid varje lyckad inloggning med en giltig `betrodd_webb`-kaka uppdateras `senast_anvand_at` och kakan förnyas med nya 400 dagar — så webbläsaren förblir i praktiken permanent betrodd så länge den används.
- **R5 – Bunden till konto och lösenord:** En betrodd webbläsare hoppar bara över steg 2 (mejl-koden) för samma `anvandare_id`. Rätt e-post + lösenord krävs alltid vid ny inloggning, och en annan användare i samma webbläsare måste fortfarande gå igenom 2FA.
- **R6 – Vanlig utloggning vs återkallning:**
  - `GET /loggut` avslutar bara sessionen (`token` + `csrf`) och behåller `betrodd_webb`.
  - `"Logga ut på alla enheter"` (`POST /api/konto/loggut-overallt`), lösenordsbyte (`konto.byt_losenord`), `"Glömt lösenordet?"`-återställning (`konto.visa_losenord`), admin-återställning (`konto.starta`), inaktivering och borttagning rensar alla `betrodd_webblasare` för kontot (via `auth.avsluta_alla` respektive `anvandare_ta_bort`), och `loggut-overallt` raderar även `betrodd_webb`-kakan.
- **R7 – Export och logg:** `betrodd_webblasare` ingår i `export.HOPPA_OVER` (exporteras aldrig). Ny betrodd webbläsare loggas som `BETRODD_WEBBLASARE_NY` och inloggning via betrodd webbläsare som `INLOGG_BETRODD_WEBBLASARE` (utan kakvärde eller personnamn).
- **R8 – Både steg 1 och steg 2:** Båda kryssrutorna finns på `/inlogg` och följer med i `inlogg_steg2` (`kom_ihag`, `lita_pa`, även vid "Skicka en ny kod"). På steg 2 (`/inlogg/kod` och `/inlogg/lank/{varde}`) visas även kryssrutan för betrodd webbläsare (förifylld om den kryssades i på steg 1). På `Mitt konto` under *Inloggningar* visas antal betrodda webbläsare och att *"Logga ut på alla enheter"* även nollställer dem.

## Status

| Del | Status | Test |
|---|---|---|
| Schema & migrering (`session.utgar_at`, `inlogg_steg2.kom_ihag/lita_pa`, `betrodd_webblasare`) | Klar | `tests/test_inlogg_vecka_och_betrodd.py` |
| `auth.py` (7-dagarssession, rensning, `avsluta_alla`) | Klar | `tests/test_inlogg_vecka_och_betrodd.py` |
| `konto.py` (betrodd webbläsare, `starta_inlogg` med val) | Klar | `tests/test_inlogg_vecka_och_betrodd.py` |
| `ui.py`, `api.py`, `export.py`, mallar & CSS | Klar | `tests/test_inlogg_vecka_och_betrodd.py` |
| Dokumentation (`data-model.md`, `http-api.md`, `security.md`) | Klar | `tests/test_docs.py` |
| Full testsvit & demo | Klar (`1947 passed`, verifierad på demon) | `/tmp/natt/full.log` |
