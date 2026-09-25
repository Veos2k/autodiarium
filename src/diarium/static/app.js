// Taggväljare: filtrera taggarna medan man skriver och visa valda taggar som knappar.
(function () {
    function valda(box) {
        var ut = box.querySelector(".taggval-valda");
        ut.textContent = "";
        box.querySelectorAll("input[type=checkbox]:checked").forEach(function (cb) {
            var b = document.createElement("button");
            b.type = "button"; b.className = "tagg tagg-ta-bort";
            b.textContent = cb.dataset.namn + " \u00d7";
            b.setAttribute("aria-label", "Ta bort taggen " + cb.dataset.namn);
            b.addEventListener("click", function () { cb.checked = false; valda(box); });
            ut.appendChild(b); ut.appendChild(document.createTextNode(" "));
        });
    }
    function filtrera(box) {
        // Exakt textmatchning, mellanslag räknas: "ans" hittar "Anställning" men inte "Annan skola".
        var q = box.querySelector(".taggval-sok").value.toLowerCase();
        if (!q.trim()) q = "";
        var meny = box.querySelector(".taggval-meny"), synliga = 0;
        if (q) meny.open = true;
        box.querySelectorAll("fieldset").forEach(function (fs) {
            var n = 0;
            fs.querySelectorAll("label").forEach(function (l) {
                var ok = !q || l.querySelector("input").dataset.namn.toLowerCase().indexOf(q) >= 0;
                l.hidden = !ok; if (ok) n++;
            });
            fs.hidden = n === 0; synliga += n;
        });
        box.querySelector(".taggval-inga").hidden = synliga > 0;
        return synliga;
    }
    function init(box) {
        if (box.dataset.klar) return; box.dataset.klar = "1";
        var sok = box.querySelector(".taggval-sok");
        sok.addEventListener("input", function () { filtrera(box); });
        sok.addEventListener("keydown", function (e) {
            if (e.key === "Escape") { sok.value = ""; filtrera(box); box.querySelector(".taggval-meny").open = false; }
            if (e.key !== "Enter") return;
            e.preventDefault();  // Enter i tagg-sökningen ska inte skicka formuläret.
            var syns = Array.prototype.filter.call(box.querySelectorAll("label"), function (l) {
                return !l.hidden && !l.closest("fieldset").hidden; });
            if (syns.length === 1) { var cb = syns[0].querySelector("input"); cb.checked = true; sok.value = ""; filtrera(box); valda(box); }
        });
        box.addEventListener("change", function (e) { if (e.target.type === "checkbox") valda(box); });
        valda(box);
    }
    function alla() { document.querySelectorAll("[data-taggval]").forEach(init); }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", alla); else alla();
})();

// Filväljare på svenska. Webbläsarens egen knapp har webbläsarens språk ("Choose File").
(function () {
    document.querySelectorAll("input[type=file]").forEach(function (inp) {
        var knapp = document.createElement("label");
        knapp.htmlFor = inp.id; knapp.className = "knapp sekundar filval-knapp";
        knapp.textContent = inp.multiple ? "Välj filer" : "Välj fil";
        var namn = document.createElement("span");
        namn.className = "filval-namn"; namn.textContent = "Ingen fil vald";
        var box = document.createElement("div");
        box.className = "filval";
        inp.classList.add("filval-input");
        inp.after(box); box.append(inp, knapp, namn);
        inp.addEventListener("change", function () {
            var n = Array.prototype.map.call(inp.files, function (f) { return f.name; });
            namn.textContent = n.length ? n.join(", ") : "Ingen fil vald";
        });
    });
})();

// Alla htmx-anrop skickar CSRF-koden från cookien.
document.body.addEventListener('htmx:configRequest', e => {
    const m = document.cookie.match(/(?:^|; )csrf=([^;]+)/);
    if (m) e.detail.headers['X-CSRF'] = m[1];
});
// Svaren från API:t är JSON. Klistra aldrig in dem i sidan:
// vid lyckat anrop laddas sidan om (eller följer HX-Redirect), vid fel visas felet vid formuläret.
document.body.addEventListener('htmx:beforeSwap', e => { e.detail.shouldSwap = false; });
document.body.addEventListener('htmx:afterRequest', e => {
    const x = e.detail.xhr, el = e.detail.elt;
    if (!x) return;
    if (x.status > 0 && x.status < 400) { if (!x.getResponseHeader('HX-Redirect')) location.reload(); return; }
    let text = x.status === 0 ? 'Ingen kontakt med servern, eller filen gick inte att läsa. Försök igen.' : 'Något gick fel (' + x.status + ').';
    try { const d = JSON.parse(x.responseText).detail; if (d) text = typeof d === 'string' ? d : JSON.stringify(d); } catch (_) {}
    // En knapp kan inte innehålla felrutan: lägg den före knappraden (eller först i tabellcellen).
    const rad = el.matches('button, a, input') ? (el.closest('.knapprad') || el) : null;
    const inuti = !rad || rad.tagName === 'TD';
    const bas = inuti ? (rad || el) : rad;
    let ruta = inuti ? bas.querySelector(':scope > .fel') : (bas.previousElementSibling?.matches('.fel') ? bas.previousElementSibling : null);
    if (!ruta) {
        ruta = document.createElement('p'); ruta.className = 'fel'; ruta.setAttribute('role', 'alert');
        inuti ? bas.prepend(ruta) : bas.before(ruta);
    }
    ruta.textContent = text;
    ruta.scrollIntoView({block: 'nearest'});
});
// Hjälpchatten. Samtalet finns bara i webbläsaren och sparas aldrig på servern. Det gäller för en inloggning:
// alla flikar delar det, och det tas bort vid utloggning eller när någon annan inloggning börjar.
(() => {
    const inlogg = document.body.dataset.inlogg || '', FORE = 'diarium-chatt-logg-';
    const lager = inlogg ? localStorage : sessionStorage, LOGG = FORE + (inlogg || 'flik');
    try {
        for (const k of Object.keys(localStorage)) if (k.startsWith(FORE) && k !== LOGG) localStorage.removeItem(k);
    } catch (_) {}
    document.querySelector('a.loggut')?.addEventListener('click', () => { try { lager.removeItem(LOGG); } catch (_) {} });
    const form = document.getElementById('chatt-form');
    if (!form) return;
    const logg = document.getElementById('chatt-logg'), KEY = 'diarium-chatt', knapp = form.querySelector('button[type=submit]');
    const las = () => { try { return JSON.parse(lager.getItem(LOGG)) || []; } catch (_) { return []; } };
    const skriv = h => { try { lager.setItem(LOGG, JSON.stringify(h.slice(-40))); } catch (_) {} };
    const visa = () => {
        logg.replaceChildren();
        for (const t of las()) {
            const d = document.createElement('div');
            d.className = t.roll === 'user' ? 'chatt-fraga' : 'chatt-svar';
            if (t.roll === 'user') d.textContent = t.text; else d.innerHTML = t.html;
            d.dataset.i = logg.children.length;
            logg.append(d);
        }
        logg.scrollTop = logg.scrollHeight;
    };
    // Medan AI:n tänker: frågan syns direkt och en rörlig "tänker"-bubbla visar att arbetet pågår.
    let tanker = null, tid = null;
    const borja = fraga => {
        const f = document.createElement('div');
        f.className = 'chatt-fraga'; f.textContent = fraga;
        tanker = document.createElement('div');
        tanker.className = 'chatt-svar chatt-tanker'; tanker.setAttribute('role', 'status');
        const prickar = document.createElement('span');
        prickar.className = 'prickar'; prickar.setAttribute('aria-hidden', 'true');
        prickar.append(...[0, 1, 2].map(() => document.createElement('span')));
        const text = document.createElement('span');
        text.className = 'tanker-text'; text.textContent = 'Tänker';
        tanker.append(prickar, text);
        logg.append(f, tanker);
        logg.scrollTop = logg.scrollHeight;
        const start = Date.now();
        tid = setInterval(() => {
            const s = Math.round((Date.now() - start) / 1000);
            if (s >= 8) text.textContent = 'Tänker och slår upp saker, ' + s + ' s. En svår fråga kan ta en stund.';
        }, 1000);
        knapp.disabled = true; knapp.classList.add('upptagen'); knapp.setAttribute('aria-busy', 'true');
    };
    const klar = () => {
        clearInterval(tid); tanker?.remove(); tanker = null;
        knapp.disabled = false; knapp.classList.remove('upptagen'); knapp.removeAttribute('aria-busy');
    };
    visa();
    // En annan flik har skrivit i samtalet: visa det här också.
    window.addEventListener('storage', e => { if (e.key === LOGG) visa(); });
    if (sessionStorage.getItem(KEY + '-oppen')) {
        sessionStorage.removeItem(KEY + '-oppen');
        document.getElementById('chatt').open = true;
        logg.scrollTop = logg.scrollHeight;
    }
    form.addEventListener('submit', async e => {
        e.preventDefault();
        const fraga = form.fraga.value.trim();
        if (!fraga) return;
        const hist = las(), fd = new FormData();
        fd.append('fraga', fraga);
        fd.append('historik', JSON.stringify(hist.map(t => ({roll: t.roll, text: t.text}))));
        fd.append('sida', location.pathname + location.search);
        const m = document.cookie.match(/(?:^|; )csrf=([^;]+)/);
        borja(fraga);
        form.fraga.value = '';
        try {
            const r = await fetch('/api/chat', {method: 'POST', body: fd, headers: m ? {'X-CSRF': m[1]} : {}});
            if (!r.ok) {
                let d = 'Något gick fel (' + r.status + ').';
                try { d = (await r.json()).detail || d; } catch (_) {}
                throw new Error(d);
            }
            const html = await r.text(), tmp = document.createElement('div');
            tmp.innerHTML = html;
            tmp.querySelector('.ai-markering')?.remove();
            hist.push({roll: 'user', text: fraga}, {roll: 'assistant', text: tmp.textContent.trim(), html});
            skriv(hist);
            form.fraga.value = '';
            klar();
            visa();
            // Chatten visar träffarna i sidans lista, inte i chatten. Chatten öppnas igen på den nya sidan.
            const dit = tmp.querySelector('[data-visa]')?.dataset.visa;
            if (dit && dit.startsWith('/') && !dit.startsWith('//') && dit !== location.pathname + location.search) {
                sessionStorage.setItem(KEY + '-oppen', '1');
                location.assign(dit);
                return;
            }
            if (tmp.querySelector('[data-ladda-om]')) {
                sessionStorage.setItem(KEY + '-oppen', '1');
                location.reload();
                return;
            }
        } catch (err) {
            const p = document.createElement('p');
            p.className = 'fel'; p.setAttribute('role', 'alert');
            p.textContent = err instanceof TypeError ? 'Ingen kontakt med servern. Försök igen.' : err.message;
            if (!form.fraga.value) form.fraga.value = fraga;
            klar();
            logg.append(p);
        }
        klar();
    });
    // Frågor med Ja och Nej från chatten. Inget görs förrän personen klickar Ja.
    const spara = (svar, text) => {
        const div = svar.closest('.chatt-svar'), hist = las(), t = hist[+div.dataset.i];
        const p = document.createElement('p'); p.className = 'chatt-klar'; p.textContent = text;
        svar.replaceWith(p);
        if (t) { t.html = div.innerHTML; skriv(hist); }
    };
    logg.addEventListener('click', e => {
        const nej = e.target.closest('.chatt-nej');
        if (nej) spara(nej.closest('form'), 'Du svarade nej. Inget har ändrats.');
    });
    logg.addEventListener('submit', async e => {
        const f = e.target.closest('form.chatt-bekrafta');
        if (!f) return;
        e.preventDefault();
        f.querySelectorAll('button').forEach(b => { b.disabled = true; });
        const m = document.cookie.match(/(?:^|; )csrf=([^;]+)/);
        try {
            const r = await fetch(f.getAttribute('action'), {method: 'POST', body: new FormData(f),
                headers: Object.assign({'HX-Request': 'true'}, m ? {'X-CSRF': m[1]} : {})});
            if (!r.ok) {
                let d = 'Något gick fel (' + r.status + ').';
                try { d = (await r.json()).detail || d; } catch (_) {}
                throw new Error(d);
            }
            const dit = r.headers.get('HX-Redirect');
            spara(f, 'Klart. Du svarade ja.');
            sessionStorage.setItem(KEY + '-oppen', '1');
            if (dit && dit.startsWith('/') && !dit.startsWith('//')) location.assign(dit); else location.reload();
        } catch (err) {
            f.querySelectorAll('button').forEach(b => { b.disabled = false; });
            const p = document.createElement('p');
            p.className = 'fel'; p.setAttribute('role', 'alert');
            p.textContent = err instanceof TypeError ? 'Ingen kontakt med servern. Försök igen.' : err.message;
            f.append(p);
        }
    });
    form.fraga.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
    document.getElementById('chatt-rensa').addEventListener('click', () => { lager.removeItem(LOGG); visa(); });
})();

// Beslut: rita en egen maskningsruta på en sida. Koordinaterna blir PDF-punkter och fylls i formuläret under sidorna.
(() => {
    document.querySelectorAll('figure.sidram[data-w]').forEach(fig => {
        const art = fig.closest('article'), form = art && art.querySelector('.rita-form');
        if (!form) return;
        fig.classList.add('ritbar');
        fig.querySelector('img')?.setAttribute('draggable', 'false');
        let start = null, ruta = null;
        const pos = e => { const r = fig.getBoundingClientRect();
            return {x: Math.min(100, Math.max(0, (e.clientX - r.left) / r.width * 100)),
                    y: Math.min(100, Math.max(0, (e.clientY - r.top) / r.height * 100))}; };
        const bort = () => { art.querySelectorAll('.maskruta.ritad').forEach(d => d.remove()); };
        fig.addEventListener('pointerdown', e => {
            if (e.button !== 0 || e.target.closest('.maskruta:not(.ritad)')) return;
            e.preventDefault(); bort(); fig.setPointerCapture(e.pointerId);
            start = pos(e); ruta = document.createElement('div'); ruta.className = 'maskruta ritad'; fig.append(ruta);
        });
        fig.addEventListener('pointermove', e => {
            if (!start) return;
            const p = pos(e);
            Object.assign(ruta.style, {left: Math.min(start.x, p.x) + '%', top: Math.min(start.y, p.y) + '%',
                width: Math.abs(p.x - start.x) + '%', height: Math.abs(p.y - start.y) + '%'});
        });
        fig.addEventListener('pointerup', e => {
            if (!start) return;
            const p = pos(e), x0 = Math.min(start.x, p.x), x1 = Math.max(start.x, p.x),
                  y0 = Math.min(start.y, p.y), y1 = Math.max(start.y, p.y);
            start = null;
            if (x1 - x0 < 1 || y1 - y0 < 0.5) { bort(); return; }
            const w = parseFloat(fig.dataset.w), h = parseFloat(fig.dataset.h), f = form.elements;
            f.sida.value = fig.dataset.sida;
            f.x0.value = (x0 * w / 100).toFixed(1); f.x1.value = (x1 * w / 100).toFixed(1);
            f.y0.value = (y0 * h / 100).toFixed(1); f.y1.value = (y1 * h / 100).toFixed(1);
            form.hidden = false; form.querySelector('select').focus();
        });
        form.querySelector('.rita-avbryt').addEventListener('click', () => { bort(); form.hidden = true; });
    });
})();
