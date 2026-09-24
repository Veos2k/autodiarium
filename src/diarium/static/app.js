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
