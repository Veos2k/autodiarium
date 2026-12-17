// Delad hantering av ?-förklaringar (<details class="hjalp">) på alla sidor — både inloggade (base.html)
// och fristående sidor som /inlogg och /inlogg/kod. Placerar rutan inom fönstret (och inom ev.
// container med backdrop-filter/overflow:hidden) samt stänger vid klick utanför eller Escape.
(function () {
    if (window._hjalpInit) return;
    window._hjalpInit = true;

    function stang(d) {
        if (typeof window._vikStang === 'function') {
            window._vikStang(d);
        } else {
            d.open = false;
        }
    }

    function hjalpPlacera(d) {
        const t = d.querySelector('.hjalp-text'), s = d.querySelector('summary');
        if (!t || !s) return;
        const r = s.getBoundingClientRect(), kant = 8;
        t.style.position = 'fixed';
        t.style.left = '0px';
        t.style.right = 'auto';
        t.style.top = '0px';
        t.style.maxHeight = Math.max(120, window.innerHeight - kant * 2) + 'px';
        // Om en förälder har backdrop-filter/transform blir den containing block för position:fixed.
        const bas = t.getBoundingClientRect();
        let minX = kant, maxX = window.innerWidth - kant, minY = kant, maxY = window.innerHeight - kant;
        if (Math.abs(bas.left) > 0.5 || Math.abs(bas.top) > 0.5) {
            let p = d.parentElement;
            while (p && p !== document.documentElement) {
                const cs = getComputedStyle(p);
                if ((cs.backdropFilter && cs.backdropFilter !== 'none')
                    || (cs.webkitBackdropFilter && cs.webkitBackdropFilter !== 'none')
                    || (cs.transform && cs.transform !== 'none')
                    || (cs.filter && cs.filter !== 'none')) {
                    const pr = p.getBoundingClientRect();
                    minX = Math.max(minX, pr.left + kant);
                    maxX = Math.min(maxX, pr.right - kant);
                    minY = Math.max(minY, pr.top + kant);
                    maxY = Math.min(maxY, pr.bottom - kant);
                    break;
                }
                p = p.parentElement;
            }
        }
        const w = t.offsetWidth, h = t.offsetHeight;
        const vx = Math.max(minX, Math.min(r.left, maxX - w));
        let vy = r.bottom + 5;
        if (vy + h > maxY) {
            const over = r.top - h - 5;
            vy = over >= minY ? over : Math.max(minY, maxY - h);
        }
        t.style.left = (vx - bas.left) + 'px';
        t.style.top = (vy - bas.top) + 'px';
    }

    document.addEventListener('toggle', e => {
        if (!e.target.matches || !e.target.matches('details.hjalp') || !e.target.open) return;
        document.querySelectorAll('details.hjalp[open]').forEach(d => { if (d !== e.target) stang(d); });
        hjalpPlacera(e.target);
    }, true);

    ['scroll', 'resize'].forEach(ev => window.addEventListener(ev, () => {
        document.querySelectorAll('details.hjalp[open]').forEach(hjalpPlacera);
    }, {passive: true, capture: true}));

    document.addEventListener('click', e => {
        document.querySelectorAll('details.hjalp[open]').forEach(d => {
            if (!d.contains(e.target)) stang(d);
        });
    });

    document.addEventListener('keydown', e => {
        if (e.key === 'Escape') {
            document.querySelectorAll('details.hjalp[open]').forEach(stang);
        }
    });
})();
