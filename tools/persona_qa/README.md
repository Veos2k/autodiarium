# Autonom Persona-QA (Gemini Computer Use + Playwright)

Kör riktiga webbläsarsessioner för alla 8 roller i Autodiarium (`public`, `personal`, `rita`, `bo`, `eva`, `hugo`, `rut`, `sam`) med dina egna Gemini API-krediter — utan att använda Antigravity-kvot.

## 1. Lägg in din Gemini API-nyckel (en gång, utanför git)

```bash
mkdir -p ~/.config/autodiarium
printf 'GEMINI_API_KEY=din-nyckel-här\n' > ~/.config/autodiarium/gemini.env
chmod 600 ~/.config/autodiarium/gemini.env
```

*(Eller exportera `GEMINI_API_KEY` i skalet före körning.)*

## 2. Vanliga kommandon

```bash
# Gratis röktest ($0): startar lokal nysådd demo, loggar in alla 8 roller och validerar SDK-payloads
tools/persona_qa/.venv/bin/python tools/persona_qa/kor.py --dry-run

# Kör 3 nyckelpersonas lokalt med gemini-4-hydrogen (standard, halva priset mot neon)
tools/persona_qa/.venv/bin/python tools/persona_qa/kor.py --personas public,personal,bo

# Djupgranskning med gemini-4-neon och hård kostnadsspärr ($0.75)
tools/persona_qa/.venv/bin/python tools/persona_qa/kor.py --model gemini-4-neon --max-usd 0.75

# Titta på webbläsaren medan agenten klickar, eller kör mobilvy (390×844)
tools/persona_qa/.venv/bin/python tools/persona_qa/kor.py --personas personal --headed
tools/persona_qa/.venv/bin/python tools/persona_qa/kor.py --personas public,personal --mobile

# Kör mot live-demon efter deploy (obs: skapar testdata i live-demon)
tools/persona_qa/.venv/bin/python tools/persona_qa/kor.py --url https://alien.1-up.se --personas public,bo,rut
```

## 3. Rapport och fel

Varje körning sparar `rapport.md`, `resultat.json` och eventuella felskärmbilder under `tmp/persona_qa/<tid>/` (gitignorerad). Utöver agentens egna fynd fångar Playwright automatiskt `console.error`, `pageerror`, `HTTP 5xx`, trasiga bilder och horisontell overflow.

När körningen är klar pekar du bara på `tmp/persona_qa/<tid>/rapport.md` i Antigravity så lagar vi de verifierade felen direkt.
