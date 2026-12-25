// Enter som bara bekräftar ett ord i en inmatningsmetod (IME, till exempel japanska eller kinesiska) ska inte skicka
// något (Modern Web Guidance: ime-safe-enter-submit, 2026-11-14). Safari skickar keyCode 229 i stället för isComposing.
function komponerar(e) { return e.isComposing || e.keyCode === 229; }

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
            if (komponerar(e)) return;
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

// KAMERA_SKANNA_START
// Filväljare på svenska + direkt kameraskanning i webbläsaren (KS1–KS5, beslut av användaren 2026-12-04).
// Bilden fångas bara i arbetsminnet (getUserMedia -> canvas -> File via DataTransfer) och sparas aldrig
// i telefonens bildbibliotek (Google Foto / iCloud), för att undvika personuppgiftsincidenter enligt GDPR.
(function () {
    var KAMERA_IKON = '<svg class="ikon-svg" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" ' +
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' +
        '<path d="M4 8.5A2.5 2.5 0 0 1 6.5 6H8l1.6-2h4.8L16 6h1.5A2.5 2.5 0 0 1 20 8.5v9A2.5 2.5 0 0 1 17.5 20h-11A2.5 2.5 0 0 1 4 17.5z"/>' +
        '<circle cx="12" cy="12.5" r="3.5"/></svg>';
    var MAX_SIDOR = 20;      // matchar ocr.py max_sidor=20
    var MAX_DIMENSION = 2000;
    var JPEG_KVALITET = 0.85;

    function kanSkanna(inp) {
        if (!inp || (inp.dataset && inp.dataset.ingenKamera === "1")) return false;
        var acc = String(inp.accept || "").trim().toLowerCase();
        if (!acc) return true;
        return /(^|[\s,])(image\/|\.(jpg|jpeg|png|pdf)\b|\*\/\*)/.test(acc);
    }

    function accepterarPdf(inp) {
        var acc = String((inp && inp.accept) || "").trim().toLowerCase();
        if (!acc) return true;
        return /(^|[\s,])(application\/pdf|\.pdf\b|\*\/\*)/.test(acc);
    }

    function filnamn(ext, nu) {
        var d = nu || new Date();
        function p(n) { return String(n).padStart(2, "0"); }
        return "skannat_" + d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) +
            "_" + p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds()) + "." + ext;
    }

    // Bygg en giltig flersidig PDF 1.4 i ren klient-JS med inbäddad JPEG (DCTDecode) per sida.
    function byggPdfAvJpeg(sidor) {
        if (!sidor || !sidor.length) throw new Error("Inga sidor att skapa PDF av.");
        var enc = new TextEncoder();
        var delar = [];
        var langd = 0;
        function laggText(s) { var b = enc.encode(s); delar.push(b); langd += b.length; }
        function laggBytes(b) { delar.push(b); langd += b.length; }

        laggText("%PDF-1.4\n");
        laggBytes(new Uint8Array([0x25, 0xE2, 0xE3, 0xCF, 0xD3, 0x0A]));

        var n = sidor.length;
        var totalObj = 2 + n * 3;
        var offsets = new Array(totalObj + 1);

        var kids = [];
        for (var i = 0; i < n; i++) kids.push((3 + i * 3) + " 0 R");

        offsets[1] = langd;
        laggText("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n");

        offsets[2] = langd;
        laggText("2 0 obj\n<< /Type /Pages /Kids [" + kids.join(" ") + "] /Count " + n + " >>\nendobj\n");

        for (var j = 0; j < n; j++) {
            var s = sidor[j];
            var w = Math.max(1, Math.round(s.w || 1));
            var h = Math.max(1, Math.round(s.h || 1));
            var pw = h >= w ? 595.28 : +(595.28 * w / h).toFixed(2);
            var ph = h >= w ? +(595.28 * h / w).toFixed(2) : 595.28;
            var pageId = 3 + j * 3;
            var imgId = 4 + j * 3;
            var cntId = 5 + j * 3;
            var innehall = "q\n" + pw + " 0 0 " + ph + " 0 0 cm\n/Im0 Do\nQ\n";
            var innehallBytes = enc.encode(innehall);

            offsets[pageId] = langd;
            laggText(pageId + " 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 " + pw + " " + ph +
                "] /Resources << /XObject << /Im0 " + imgId + " 0 R >> >> /Contents " + cntId + " 0 R >>\nendobj\n");

            offsets[imgId] = langd;
            laggText(imgId + " 0 obj\n<< /Type /XObject /Subtype /Image /Width " + w + " /Height " + h +
                " /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length " + s.bytes.length +
                " >>\nstream\n");
            laggBytes(s.bytes);
            laggText("\nendstream\nendobj\n");

            offsets[cntId] = langd;
            laggText(cntId + " 0 obj\n<< /Length " + innehallBytes.length + " >>\nstream\n");
            laggBytes(innehallBytes);
            laggText("endstream\nendobj\n");
        }

        var xrefStart = langd;
        laggText("xref\n0 " + (totalObj + 1) + "\n0000000000 65535 f \n");
        for (var k = 1; k <= totalObj; k++) {
            laggText(String(offsets[k]).padStart(10, "0") + " 00000 n \n");
        }
        laggText("trailer\n<< /Size " + (totalObj + 1) + " /Root 1 0 R >>\nstartxref\n" + xrefStart + "\n%%EOF\n");

        var ut = new Uint8Array(langd);
        var pos = 0;
        for (var c = 0; c < delar.length; c++) { ut.set(delar[c], pos); pos += delar[c].length; }
        return ut;
    }

    function fogaInFil(inp, fil) {
        var dt = new DataTransfer();
        var arSkapa = inp.id === "skapa-filer" && !!document.getElementById("slapp");
        // Skapa-listan behåller egna valda filer i sin change-lyssnare; övriga multiple-fält bevarar befintliga här.
        if (inp.multiple && !arSkapa && inp.files) {
            Array.prototype.forEach.call(inp.files, function (f) { dt.items.add(f); });
        }
        dt.items.add(fil);
        inp.files = dt.files;
        inp.dispatchEvent(new Event("input", { bubbles: true }));
        inp.dispatchEvent(new Event("change", { bubbles: true }));
    }

    // === Perspektivbeskärning och efterbehandling (KS7–KS8) ===
    // Ren JavaScript utan externa bibliotek, WASM eller CPU-belastande live-kantdetektering (KS6, beslut 2026-12-04).
    function ordnaHorn(pts) {
        var cx = 0, cy = 0;
        for (var i = 0; i < 4; i++) { cx += pts[i].x; cy += pts[i].y; }
        cx /= 4; cy /= 4;
        var ordnad = pts.slice().sort(function (a, b) {
            return Math.atan2(a.y - cy, a.x - cx) - Math.atan2(b.y - cy, b.x - cx);
        });
        var tlIdx = 0, minSum = Infinity;
        for (var j = 0; j < 4; j++) {
            var s = ordnad[j].x + ordnad[j].y;
            if (s < minSum) { minSum = s; tlIdx = j; }
        }
        return [
            ordnad[tlIdx],
            ordnad[(tlIdx + 1) % 4],
            ordnad[(tlIdx + 2) % 4],
            ordnad[(tlIdx + 3) % 4],
        ];
    }

    // Exakt projektiv 3x3-homografi (Heckberts slutna formel) + bilinjär interpolering (KS7).
    function perspektivBeskar(srcRgba, srcW, srcH, horn, maxDim) {
        var x0 = horn[0].x * srcW, y0 = horn[0].y * srcH;
        var x1 = horn[1].x * srcW, y1 = horn[1].y * srcH;
        var x2 = horn[2].x * srcW, y2 = horn[2].y * srcH;
        var x3 = horn[3].x * srcW, y3 = horn[3].y * srcH;

        var rawW = Math.max(Math.hypot(x1 - x0, y1 - y0), Math.hypot(x2 - x3, y2 - y3));
        var rawH = Math.max(Math.hypot(x3 - x0, y3 - y0), Math.hypot(x2 - x1, y2 - y1));
        var tak = maxDim || MAX_DIMENSION;
        var skala = Math.min(1, tak / Math.max(rawW, rawH, 1));
        var outW = Math.max(32, Math.round(rawW * skala));
        var outH = Math.max(32, Math.round(rawH * skala));

        var dx1 = x1 - x2, dx2 = x3 - x2, sx = x0 - x1 + x2 - x3;
        var dy1 = y1 - y2, dy2 = y3 - y2, sy = y0 - y1 + y2 - y3;
        var det = dx1 * dy2 - dx2 * dy1;
        var g = 0, hCoef = 0;
        if (Math.abs(det) > 1e-6) {
            g = (sx * dy2 - sy * dx2) / det;
            hCoef = (dx1 * sy - dy1 * sx) / det;
        }
        var a = x1 - x0 + g * x1;
        var b = x3 - x0 + hCoef * x3;
        var c = x0;
        var d = y1 - y0 + g * y1;
        var e = y3 - y0 + hCoef * y3;
        var f = y0;

        var ut = new Uint8ClampedArray(outW * outH * 4);
        var maxX = srcW - 1, maxY = srcH - 1;
        for (var oy = 0; oy < outH; oy++) {
            var v = (oy + 0.5) / outH;
            var bvC = b * v + c, evF = e * v + f, hv1 = hCoef * v + 1;
            var rad = oy * outW;
            for (var ox = 0; ox < outW; ox++) {
                var u = (ox + 0.5) / outW;
                var den = g * u + hv1;
                var fx = (a * u + bvC) / den - 0.5;
                var fy = (d * u + evF) / den - 0.5;
                if (fx < 0) fx = 0; else if (fx > maxX) fx = maxX;
                if (fy < 0) fy = 0; else if (fy > maxY) fy = maxY;
                var ix = fx | 0, iy = fy | 0;
                var ix1 = ix < maxX ? ix + 1 : maxX;
                var iy1 = iy < maxY ? iy + 1 : maxY;
                var wx = fx - ix, wy = fy - iy;
                var w00 = (1 - wx) * (1 - wy), w10 = wx * (1 - wy), w01 = (1 - wx) * wy, w11 = wx * wy;
                var i00 = (iy * srcW + ix) * 4;
                var i10 = (iy * srcW + ix1) * 4;
                var i01 = (iy1 * srcW + ix) * 4;
                var i11 = (iy1 * srcW + ix1) * 4;
                var oi = (rad + ox) * 4;
                ut[oi] = srcRgba[i00] * w00 + srcRgba[i10] * w10 + srcRgba[i01] * w01 + srcRgba[i11] * w11 + 0.5;
                ut[oi + 1] = srcRgba[i00 + 1] * w00 + srcRgba[i10 + 1] * w10 + srcRgba[i01 + 1] * w01 + srcRgba[i11 + 1] * w11 + 0.5;
                ut[oi + 2] = srcRgba[i00 + 2] * w00 + srcRgba[i10 + 2] * w10 + srcRgba[i01 + 2] * w01 + srcRgba[i11 + 2] * w11 + 0.5;
                ut[oi + 3] = 255;
            }
        }
        return { data: ut, w: outW, h: outH };
    }

    // Lokal belysningsnormalisering + kontrast + lätt skärpning för rena pappersskanningar (KS8).
    var DOK_LUT = (function () {
        var lut = new Uint8Array(256);
        for (var i = 0; i < 256; i++) {
            if (i >= 238) lut[i] = 255;
            else if (i <= 18) lut[i] = 0;
            else {
                var t = (i - 18) / (238 - 18);
                lut[i] = Math.round(255 * Math.pow(t, 1.05));
            }
        }
        return lut;
    })();

    function maxOchSuddaKanal(k, w, h, maxR, suddR) {
        // Morfologisk stängning (dilate -> erode) + lätt utjämning: tar bort text utan att överskatta skuggade hörn.
        var n = w * h;
        var tmp = new Float32Array(n), ut = new Float32Array(n);
        var x, y, i, rad, m, s, antal;
        for (y = 0; y < h; y++) {
            rad = y * w;
            for (x = 0; x < w; x++) {
                m = 0;
                for (i = Math.max(0, x - maxR); i <= Math.min(w - 1, x + maxR); i++) if (k[rad + i] > m) m = k[rad + i];
                tmp[rad + x] = m;
            }
        }
        for (y = 0; y < h; y++) {
            rad = y * w;
            for (x = 0; x < w; x++) {
                m = 0;
                for (i = Math.max(0, y - maxR); i <= Math.min(h - 1, y + maxR); i++) if (tmp[i * w + x] > m) m = tmp[i * w + x];
                ut[rad + x] = m;
            }
        }
        for (y = 0; y < h; y++) {
            rad = y * w;
            for (x = 0; x < w; x++) {
                m = 255;
                for (i = Math.max(0, x - maxR); i <= Math.min(w - 1, x + maxR); i++) if (ut[rad + i] < m) m = ut[rad + i];
                tmp[rad + x] = m;
            }
        }
        for (y = 0; y < h; y++) {
            rad = y * w;
            for (x = 0; x < w; x++) {
                m = 255;
                for (i = Math.max(0, y - maxR); i <= Math.min(h - 1, y + maxR); i++) if (tmp[i * w + x] < m) m = tmp[i * w + x];
                ut[rad + x] = m;
            }
        }
        for (var pass = 0; pass < 2; pass++) {
            for (y = 0; y < h; y++) {
                rad = y * w;
                for (x = 0; x < w; x++) {
                    s = 0; antal = 0;
                    for (i = Math.max(0, x - suddR); i <= Math.min(w - 1, x + suddR); i++) { s += ut[rad + i]; antal++; }
                    tmp[rad + x] = s / antal;
                }
            }
            for (y = 0; y < h; y++) {
                rad = y * w;
                for (x = 0; x < w; x++) {
                    s = 0; antal = 0;
                    for (i = Math.max(0, y - suddR); i <= Math.min(h - 1, y + suddR); i++) { s += tmp[i * w + x]; antal++; }
                    ut[rad + x] = s / antal;
                }
            }
        }
        return ut;
    }

    function forbattraDokument(rgba, w, h, filterLage) {
        if (!rgba || filterLage === "original") return new Uint8ClampedArray(rgba);
        var sw = Math.max(12, Math.round(w / 16));
        var sh = Math.max(12, Math.round(h / 16));
        var sn = sw * sh;
        var bgR = new Float32Array(sn), bgG = new Float32Array(sn), bgB = new Float32Array(sn);
        var sx, sy, x0, x1, y0, y1, x, y, i, mr, mg, mb, stegX, stegY;
        for (sy = 0; sy < sh; sy++) {
            y0 = Math.floor(sy * h / sh);
            y1 = Math.max(y0 + 1, Math.floor((sy + 1) * h / sh));
            stegY = y1 - y0 > 4 ? 2 : 1;
            for (sx = 0; sx < sw; sx++) {
                x0 = Math.floor(sx * w / sw);
                x1 = Math.max(x0 + 1, Math.floor((sx + 1) * w / sw));
                stegX = x1 - x0 > 4 ? 2 : 1;
                mr = 0; mg = 0; mb = 0;
                for (y = y0; y < y1; y += stegY) {
                    for (x = x0; x < x1; x += stegX) {
                        i = (y * w + x) * 4;
                        if (rgba[i] > mr) mr = rgba[i];
                        if (rgba[i + 1] > mg) mg = rgba[i + 1];
                        if (rgba[i + 2] > mb) mb = rgba[i + 2];
                    }
                }
                var si = sy * sw + sx;
                bgR[si] = mr; bgG[si] = mg; bgB[si] = mb;
            }
        }
        var maxR = Math.max(2, Math.round(Math.max(sw, sh) / 22));
        var suddR = Math.max(2, Math.round(Math.max(sw, sh) / 18));
        bgR = maxOchSuddaKanal(bgR, sw, sh, maxR, suddR);
        bgG = maxOchSuddaKanal(bgG, sw, sh, maxR, suddR);
        bgB = maxOchSuddaKanal(bgB, sw, sh, maxR, suddR);

        var ut = new Uint8ClampedArray(w * h * 4);
        var arSvartvit = filterLage === "svartvit";
        var maxSx = sw - 1, maxSy = sh - 1;
        for (y = 0; y < h; y++) {
            var fy = (y + 0.5) * sh / h - 0.5;
            if (fy < 0) fy = 0; else if (fy > maxSy) fy = maxSy;
            var iy = fy | 0, iy1 = iy < maxSy ? iy + 1 : maxSy, wy = fy - iy;
            var rad = y * w;
            for (x = 0; x < w; x++) {
                var fx = (x + 0.5) * sw / w - 0.5;
                if (fx < 0) fx = 0; else if (fx > maxSx) fx = maxSx;
                var ix = fx | 0, ix1 = ix < maxSx ? ix + 1 : maxSx, wx = fx - ix;
                var w00 = (1 - wx) * (1 - wy), w10 = wx * (1 - wy), w01 = (1 - wx) * wy, w11 = wx * wy;
                var b00 = iy * sw + ix, b10 = iy * sw + ix1, b01 = iy1 * sw + ix, b11 = iy1 * sw + ix1;
                var br = bgR[b00] * w00 + bgR[b10] * w10 + bgR[b01] * w01 + bgR[b11] * w11;
                var bg = bgG[b00] * w00 + bgG[b10] * w10 + bgG[b01] * w01 + bgG[b11] * w11;
                var bb = bgB[b00] * w00 + bgB[b10] * w10 + bgB[b01] * w01 + bgB[b11] * w11;
                if (br < 56) br = 56;
                if (bg < 56) bg = 56;
                if (bb < 56) bb = 56;

                var pi = (rad + x) * 4;
                var r = rgba[pi], g = rgba[pi + 1], b = rgba[pi + 2];
                if (arSvartvit) {
                    var normY = ((77 * r + 150 * g + 29 * b) / (77 * br + 150 * bg + 29 * bb)) * 255;
                    var v;
                    if (normY <= 130) v = 0;
                    else if (normY >= 220) v = 255;
                    else {
                        var u = (normY - 130) / (220 - 130);
                        v = Math.round(255 * u * u * (3 - 2 * u));
                    }
                    ut[pi] = v; ut[pi + 1] = v; ut[pi + 2] = v; ut[pi + 3] = 255;
                } else {
                    var nr = Math.min(255, Math.round(r * 255 / br));
                    var ng = Math.min(255, Math.round(g * 255 / bg));
                    var nb = Math.min(255, Math.round(b * 255 / bb));
                    ut[pi] = DOK_LUT[nr];
                    ut[pi + 1] = DOK_LUT[ng];
                    ut[pi + 2] = DOK_LUT[nb];
                    ut[pi + 3] = 255;
                }
            }
        }

        // Lätt oskarp mask (3x3) i Dokument-läge för skarpare text inför OCR och läsning.
        if (!arSvartvit && w >= 6 && h >= 6) {
            var skarp = new Uint8ClampedArray(ut);
            for (y = 1; y < h - 1; y++) {
                var r0 = (y - 1) * w, r1 = y * w, r2 = (y + 1) * w;
                for (x = 1; x < w - 1; x++) {
                    var c0 = (r1 + x) * 4;
                    var yc = 77 * ut[c0] + 150 * ut[c0 + 1] + 29 * ut[c0 + 2];
                    var ym = (
                        (77 * ut[(r0 + x) * 4] + 150 * ut[(r0 + x) * 4 + 1] + 29 * ut[(r0 + x) * 4 + 2]) +
                        (77 * ut[(r2 + x) * 4] + 150 * ut[(r2 + x) * 4 + 1] + 29 * ut[(r2 + x) * 4 + 2]) +
                        (77 * ut[(r1 + x - 1) * 4] + 150 * ut[(r1 + x - 1) * 4 + 1] + 29 * ut[(r1 + x - 1) * 4 + 2]) +
                        (77 * ut[(r1 + x + 1) * 4] + 150 * ut[(r1 + x + 1) * 4 + 1] + 29 * ut[(r1 + x + 1) * 4 + 2])
                    ) * 0.25;
                    var delta = ((yc - ym) / 256) * 0.28;
                    skarp[c0] = ut[c0] + delta;
                    skarp[c0 + 1] = ut[c0 + 1] + delta;
                    skarp[c0 + 2] = ut[c0 + 2] + delta;
                }
            }
            return skarp;
        }
        return ut;
    }

    var FULL_HORN = [{ x: 0, y: 0 }, { x: 1, y: 0 }, { x: 1, y: 1 }, { x: 0, y: 1 }];
    var INDRAGNA_HORN = [{ x: 0.04, y: 0.04 }, { x: 0.96, y: 0.04 }, { x: 0.96, y: 0.96 }, { x: 0.04, y: 0.96 }];
    function klonaHorn(h) { return h.map(function (p) { return { x: p.x, y: p.y }; }); }
    function arFullRam(h) {
        return h[0].x <= 0.005 && h[0].y <= 0.005 && h[1].x >= 0.995 && h[1].y <= 0.005 &&
            h[2].x >= 0.995 && h[2].y >= 0.995 && h[3].x <= 0.005 && h[3].y >= 0.995;
    }

    var kameraDlg = null, scenEl = null, video = null, felEl = null, statusEl = null, blixtEl = null,
        kameraVy = null, granskaVy = null, granskaCanvas = null, hornYta = null, hornPoly = null, handtag = [],
        justeraBtn = null, helaBtn = null, roteraGranskaBtn = null, filterBtns = {},
        fotaOmBtn = null, sparaFlerBtn = null, anvandGranskaBtn = null,
        sidorBox = null, sidorLista = null, fotaBtn = null, bytBtn = null, anvandBtn = null, fotEl = null;
    var aktivStrom = null, malInput = null, lage = "environment", startId = 0, sidor = [], arbetar = false;
    var iGranska = false, justerarHorn = false, filterLage = "dokument";
    var rawCanvas = null, rawRgba = null, granskaHorn = null, granskaWarp = null, granskaKlar = null;

    function stoppaStrom() {
        startId++;
        if (aktivStrom) {
            aktivStrom.getTracks().forEach(function (t) { try { t.stop(); } catch (_) {} });
            aktivStrom = null;
        }
        if (video) video.srcObject = null;
    }

    function rensaGranska() {
        iGranska = false;
        justerarHorn = false;
        rawCanvas = null;
        rawRgba = null;
        granskaHorn = null;
        granskaWarp = null;
        granskaKlar = null;
        if (granskaCanvas) {
            var gctx = granskaCanvas.getContext("2d");
            if (gctx) gctx.clearRect(0, 0, granskaCanvas.width, granskaCanvas.height);
            granskaCanvas.width = 1; granskaCanvas.height = 1;
        }
        if (kameraVy) kameraVy.hidden = false;
        if (granskaVy) granskaVy.hidden = true;
        if (fotEl) fotEl.hidden = false;
    }

    function rensaMinne() {
        rensaGranska();
        sidor.length = 0;
        if (sidorLista) sidorLista.replaceChildren();
        if (sidorBox) sidorBox.hidden = true;
    }

    function visaKameraFel(text) {
        if (!felEl) return;
        felEl.textContent = text || "";
        felEl.hidden = !text;
        if (scenEl && !iGranska) scenEl.hidden = !!text && !aktivStrom;
    }

    function uppdateraKnappar() {
        var n = sidor.length;
        var flersidig = malInput ? accepterarPdf(malInput) : true;
        if (fotaBtn) {
            fotaBtn.disabled = arbetar || !aktivStrom || (flersidig && n >= MAX_SIDOR);
            if (!flersidig) fotaBtn.textContent = n ? "Fota igen" : "Fota bild";
            else fotaBtn.textContent = n ? "Fota en sida till (" + n + "/" + MAX_SIDOR + ")" : "Fota sida";
        }
        if (anvandBtn) {
            anvandBtn.disabled = arbetar || n === 0;
            if (n === 0) anvandBtn.textContent = "Använd";
            else if (n === 1) anvandBtn.textContent = "Använd bilden";
            else anvandBtn.textContent = "Använd som PDF (" + n + " sidor)";
        }
        if (sidorBox) sidorBox.hidden = iGranska || n === 0;
        if (iGranska) {
            var totalt = flersidig ? n + 1 : 1;
            if (sparaFlerBtn) {
                sparaFlerBtn.hidden = !flersidig || totalt >= MAX_SIDOR;
                sparaFlerBtn.disabled = arbetar;
            }
            if (anvandGranskaBtn) {
                anvandGranskaBtn.disabled = arbetar;
                anvandGranskaBtn.textContent = totalt === 1 ? "Använd bilden" : "Använd som PDF (" + totalt + " sidor)";
            }
            if (justeraBtn) justeraBtn.textContent = justerarHorn ? "Beskär" : "Justera hörn";
            if (helaBtn) helaBtn.hidden = !justerarHorn;
            if (hornYta) hornYta.hidden = !justerarHorn;
            ["dokument", "svartvit", "original"].forEach(function (k) {
                if (filterBtns[k]) {
                    filterBtns[k].setAttribute("aria-pressed", filterLage === k ? "true" : "false");
                    filterBtns[k].classList.toggle("aktiv", filterLage === k);
                }
            });
        }
    }

    function ritaHornHandtag() {
        if (!hornPoly || !granskaHorn) return;
        var pts = granskaHorn.map(function (p) { return Math.round(p.x * 1000) + "," + Math.round(p.y * 1000); }).join(" ");
        hornPoly.setAttribute("points", pts);
        for (var i = 0; i < 4; i++) {
            if (!handtag[i]) continue;
            handtag[i].style.left = (granskaHorn[i].x * 100).toFixed(2) + "%";
            handtag[i].style.top = (granskaHorn[i].y * 100).toFixed(2) + "%";
        }
    }

    function uppdateraGranskaBild(omBeskar) {
        if (!rawCanvas || !rawRgba || !granskaCanvas) return;
        if (justerarHorn) {
            granskaCanvas.width = rawCanvas.width;
            granskaCanvas.height = rawCanvas.height;
            granskaCanvas.getContext("2d").drawImage(rawCanvas, 0, 0);
            ritaHornHandtag();
            uppdateraKnappar();
            return;
        }
        if (omBeskar || !granskaWarp) {
            granskaWarp = arFullRam(granskaHorn)
                ? { data: new Uint8ClampedArray(rawRgba), w: rawCanvas.width, h: rawCanvas.height }
                : perspektivBeskar(rawRgba, rawCanvas.width, rawCanvas.height, granskaHorn, MAX_DIMENSION);
        }
        granskaKlar = forbattraDokument(granskaWarp.data, granskaWarp.w, granskaWarp.h, filterLage);
        granskaCanvas.width = granskaWarp.w;
        granskaCanvas.height = granskaWarp.h;
        var gctx = granskaCanvas.getContext("2d");
        gctx.putImageData(new ImageData(granskaKlar, granskaWarp.w, granskaWarp.h), 0, 0);
        uppdateraKnappar();
    }

    function roteraGranska90() {
        if (!rawCanvas || arbetar) return;
        var ny = document.createElement("canvas");
        ny.width = rawCanvas.height;
        ny.height = rawCanvas.width;
        var ctx = ny.getContext("2d");
        ctx.translate(ny.width / 2, ny.height / 2);
        ctx.rotate(Math.PI / 2);
        ctx.drawImage(rawCanvas, -rawCanvas.width / 2, -rawCanvas.height / 2);
        rawCanvas = ny;
        rawRgba = ctx.getImageData(0, 0, ny.width, ny.height).data;
        if (granskaHorn) {
            // (x, y) -> (1 - y, x) vid 90° medurs rotation; ordna om till [TL, TR, BR, BL].
            granskaHorn = ordnaHorn(granskaHorn.map(function (p) { return { x: 1 - p.y, y: p.x }; }));
        }
        granskaWarp = null;
        uppdateraGranskaBild(true);
        if (statusEl) statusEl.textContent = "Sidan roterad 90 grader.";
    }

    function bekraftaGranska(slutaDirekt) {
        if (!rawCanvas || arbetar) return;
        if (justerarHorn) {
            justerarHorn = false;
            uppdateraGranskaBild(true);
        }
        arbetar = true;
        uppdateraKnappar();
        var flersidig = malInput ? accepterarPdf(malInput) : true;
        canvasTillSida(granskaCanvas).then(function (sida) {
            if (!flersidig) sidor = [sida];
            else sidor.push(sida);
            arbetar = false;
            rensaGranska();
            ritaSidor();
            if (slutaDirekt) {
                anvandSkanning();
            } else {
                if (statusEl) statusEl.textContent = "Sida " + sidor.length + " sparad. Fota nästa sida eller klicka på Använd.";
            }
        }).catch(function () {
            arbetar = false;
            uppdateraKnappar();
            visaKameraFel("Kunde inte spara den skannade sidan. Försök igen.");
        });
    }

    function ritaMiniatyr(kalla, w, h) {
        var skala = Math.min(1, 240 / Math.max(w, h, 1));
        var mc = document.createElement("canvas");
        mc.width = Math.max(1, Math.round(w * skala));
        mc.height = Math.max(1, Math.round(h * skala));
        mc.getContext("2d").drawImage(kalla, 0, 0, mc.width, mc.height);
        return mc.toDataURL("image/jpeg", 0.72);
    }

    function canvasTillSida(c) {
        return new Promise(function (resolve, reject) {
            c.toBlob(function (blob) {
                if (!blob) { reject(new Error("Kunde inte skapa bilden.")); return; }
                blob.arrayBuffer().then(function (buf) {
                    resolve({ bytes: new Uint8Array(buf), w: c.width, h: c.height, mini: ritaMiniatyr(c, c.width, c.height) });
                }, reject);
            }, "image/jpeg", JPEG_KVALITET);
        });
    }

    function roteraSida(idx) {
        var s = sidor[idx];
        if (!s || arbetar) return;
        arbetar = true; uppdateraKnappar();
        var blob = new Blob([s.bytes], { type: "image/jpeg" });
        var ladda = typeof createImageBitmap === "function"
            ? createImageBitmap(blob).then(function (bmp) { return { img: bmp, stang: function () { bmp.close(); } }; })
            : new Promise(function (res, rej) {
                var r = new FileReader();
                r.onload = function () {
                    var im = new Image();
                    im.onload = function () { res({ img: im, stang: function () {} }); };
                    im.onerror = rej;
                    im.src = r.result;
                };
                r.onerror = rej;
                r.readAsDataURL(blob);
            });
        ladda.then(function (k) {
            try {
                var c = document.createElement("canvas");
                c.width = s.h; c.height = s.w;
                var ctx = c.getContext("2d");
                ctx.translate(c.width / 2, c.height / 2);
                ctx.rotate(Math.PI / 2);
                ctx.drawImage(k.img, -s.w / 2, -s.h / 2, s.w, s.h);
                k.stang();
                return canvasTillSida(c);
            } catch (err) {
                k.stang();
                throw err;
            }
        }).then(function (ny) {
            sidor[idx] = ny;
            arbetar = false;
            ritaSidor();
            if (statusEl) statusEl.textContent = "Sida " + (idx + 1) + " roterad.";
        }).catch(function () {
            arbetar = false;
            uppdateraKnappar();
            visaKameraFel("Kunde inte rotera sidan.");
        });
    }

    function ritaSidor() {
        if (!sidorLista) return;
        sidorLista.replaceChildren();
        sidor.forEach(function (s, i) {
            var li = document.createElement("li");
            li.className = "kamera-sida";
            var img = document.createElement("img");
            img.className = "kamera-mini";
            img.src = s.mini;
            img.alt = "Skannad sida " + (i + 1);
            var rad = document.createElement("div");
            rad.className = "kamera-sida-rad";
            var nr = document.createElement("span");
            nr.textContent = "Sida " + (i + 1);
            var rot = document.createElement("button");
            rot.type = "button"; rot.className = "sekundar kamera-sida-knapp";
            rot.textContent = "Rotera";
            rot.setAttribute("aria-label", "Rotera sida " + (i + 1) + " 90 grader");
            rot.addEventListener("click", function () { roteraSida(i); });
            var bort = document.createElement("button");
            bort.type = "button"; bort.className = "sekundar kamera-sida-knapp";
            bort.textContent = "Ta bort";
            bort.setAttribute("aria-label", "Ta bort sida " + (i + 1));
            bort.addEventListener("click", function () {
                sidor.splice(i, 1);
                ritaSidor();
                if (statusEl) statusEl.textContent = sidor.length ? "Sidan borttagen. " + sidor.length + " kvar." : "Alla sidor borttagna.";
            });
            rad.append(nr, rot, bort);
            li.append(img, rad);
            sidorLista.append(li);
        });
        uppdateraKnappar();
    }

    function fotaSida() {
        if (!video || !aktivStrom || arbetar) return;
        var vw = video.videoWidth, vh = video.videoHeight;
        if (!vw || !vh) { visaKameraFel("Kameran är inte redo ännu. Vänta ett ögonblick och försök igen."); return; }
        var flersidig = malInput ? accepterarPdf(malInput) : true;
        if (flersidig && sidor.length >= MAX_SIDOR) return;

        arbetar = true; visaKameraFel(""); uppdateraKnappar();
        if (blixtEl) {
            blixtEl.classList.add("aktiv");
            setTimeout(function () { blixtEl.classList.remove("aktiv"); }, 140);
        }
        var skala = Math.min(1, MAX_DIMENSION / Math.max(vw, vh));
        var c = document.createElement("canvas");
        c.width = Math.max(1, Math.round(vw * skala));
        c.height = Math.max(1, Math.round(vh * skala));
        var ctx = c.getContext("2d", { willReadFrequently: true });
        ctx.drawImage(video, 0, 0, c.width, c.height);

        rawCanvas = c;
        rawRgba = ctx.getImageData(0, 0, c.width, c.height).data;
        granskaHorn = klonaHorn(FULL_HORN);
        granskaWarp = null;
        filterLage = flersidig ? "dokument" : "original";
        iGranska = true;
        justerarHorn = false;
        if (kameraVy) kameraVy.hidden = true;
        if (granskaVy) granskaVy.hidden = false;
        if (fotEl) fotEl.hidden = true;
        arbetar = false;
        uppdateraGranskaBild(true);
        if (statusEl) {
            statusEl.textContent = "Kontrollera bilden. Klicka Justera hörn om du vill beskära eller räta upp den.";
        }
    }

    function startaKamera(onskatLage) {
        stoppaStrom();
        visaKameraFel("");
        if (scenEl && !iGranska) scenEl.hidden = false;
        uppdateraKnappar();
        var harKameraApi = !!(navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === "function");
        if (bytBtn) bytBtn.hidden = !harKameraApi;
        if (!harKameraApi) {
            visaKameraFel("Kameran kräver en säker anslutning (HTTPS) och en webbläsare med kamerastöd. Använd Välj fil i stället.");
            return;
        }
        var mittId = ++startId;
        if (statusEl) statusEl.textContent = "Startar kameran…";
        var krav = { video: { facingMode: { ideal: onskatLage }, width: { ideal: 2048 }, height: { ideal: 1536 } }, audio: false };
        navigator.mediaDevices.getUserMedia(krav).catch(function (err) {
            if (err && (err.name === "OverconstrainedError" || err.name === "ConstraintNotSatisfiedError")) {
                return navigator.mediaDevices.getUserMedia({ video: true, audio: false });
            }
            throw err;
        }).then(function (strom) {
            if (mittId !== startId || !kameraDlg || !kameraDlg.open) {
                strom.getTracks().forEach(function (t) { try { t.stop(); } catch (_) {} });
                return;
            }
            aktivStrom = strom;
            video.srcObject = strom;
            if (typeof video.play === "function") video.play().catch(function () {});
            if (statusEl) statusEl.textContent = "Rikta kameran mot handlingen och klicka på Fota sida.";
            uppdateraKnappar();
        }).catch(function (err) {
            if (mittId !== startId) return;
            var n = (err && err.name) || "";
            if (n === "NotAllowedError" || n === "PermissionDeniedError" || n === "SecurityError") {
                visaKameraFel("Webbläsaren fick inte tillgång till kameran. Tillåt kamera i webbläsarens inställningar och försök igen.");
            } else if (n === "NotFoundError" || n === "DevicesNotFoundError") {
                visaKameraFel("Hittade ingen kamera på den här enheten. Använd Välj fil i stället.");
            } else if (n === "NotReadableError" || n === "TrackStartError") {
                visaKameraFel("Kameran används redan av en annan app eller flik. Stäng den och försök igen.");
            } else {
                visaKameraFel("Kunde inte starta kameran. Kontrollera att sidan körs över HTTPS eller använd Välj fil.");
            }
            if (statusEl) statusEl.textContent = "";
            uppdateraKnappar();
        });
    }

    function anvandSkanning() {
        if (!malInput || !sidor.length || arbetar) return;
        try {
            var fil;
            if (sidor.length === 1 || !accepterarPdf(malInput)) {
                fil = new File([sidor[0].bytes], filnamn("jpg"), { type: "image/jpeg", lastModified: Date.now() });
            } else {
                var pdfBytes = byggPdfAvJpeg(sidor);
                fil = new File([pdfBytes], filnamn("pdf"), { type: "application/pdf", lastModified: Date.now() });
            }
            var mal = malInput;
            kameraDlg.close();
            fogaInFil(mal, fil);
        } catch (_) {
            visaKameraFel("Kunde inte sätta ihop den skannade filen. Försök igen.");
        }
    }

    function skapaDialog() {
        if (kameraDlg) return kameraDlg;
        kameraDlg = document.createElement("dialog");
        kameraDlg.id = "kamera-skanna";
        kameraDlg.className = "kamera-dialog";
        kameraDlg.setAttribute("closedby", "any");
        kameraDlg.setAttribute("aria-labelledby", "kamera-rubrik");

        // Stäng och Avbryt skickar <form method="dialog"> så webbläsaren stänger dialogen själv (W1).
        var form = document.createElement("form");
        form.method = "dialog";

        var huvud = document.createElement("div");
        huvud.className = "kamera-huvud";
        var h3 = document.createElement("h3");
        h3.id = "kamera-rubrik";
        h3.innerHTML = KAMERA_IKON + "<span>Skanna handling med kameran</span>";
        var stang = document.createElement("button");
        stang.className = "mv-stang";
        stang.setAttribute("aria-label", "Stäng"); stang.textContent = "\u00d7";
        huvud.append(h3, stang);

        var integritet = document.createElement("p");
        integritet.className = "kamera-integritet";
        integritet.textContent = "Bilden sparas inte på telefonen eller i molnet \u2014 den skickas bara direkt till diariet.";

        var kropp = document.createElement("div");
        kropp.className = "kamera-kropp";

        felEl = document.createElement("p");
        felEl.className = "fel kamera-fel";
        felEl.setAttribute("role", "alert");
        felEl.hidden = true;

        kameraVy = document.createElement("div");
        kameraVy.className = "kamera-vy";

        scenEl = document.createElement("div");
        scenEl.className = "kamera-scen";
        video = document.createElement("video");
        video.className = "kamera-video";
        video.autoplay = true;
        video.muted = true;
        video.playsInline = true;
        video.setAttribute("playsinline", "");
        video.setAttribute("muted", "");
        var ram = document.createElement("div");
        ram.className = "kamera-ram";
        ram.setAttribute("aria-hidden", "true");
        blixtEl = document.createElement("div");
        blixtEl.className = "kamera-blixt";
        blixtEl.setAttribute("aria-hidden", "true");
        scenEl.append(video, ram, blixtEl);

        var kontroller = document.createElement("div");
        kontroller.className = "kamera-kontroller";
        fotaBtn = document.createElement("button");
        fotaBtn.type = "button"; fotaBtn.className = "kamera-fota";
        fotaBtn.textContent = "Fota sida";
        fotaBtn.addEventListener("click", fotaSida);
        bytBtn = document.createElement("button");
        bytBtn.type = "button"; bytBtn.className = "sekundar kamera-byt";
        bytBtn.textContent = "Byt kamera";
        bytBtn.addEventListener("click", function () {
            lage = lage === "environment" ? "user" : "environment";
            startaKamera(lage);
        });
        kontroller.append(fotaBtn, bytBtn);
        kameraVy.append(scenEl, kontroller);

        // Granskningsvy efter fotot: beskuren och upprensad handling + filterval + hörnjustering (KS7–KS8).
        granskaVy = document.createElement("div");
        granskaVy.className = "kamera-granska";
        granskaVy.hidden = true;

        var granskaScen = document.createElement("div");
        granskaScen.className = "kamera-granska-scen";
        granskaCanvas = document.createElement("canvas");
        granskaCanvas.className = "kamera-granska-canvas";

        hornYta = document.createElement("div");
        hornYta.className = "kamera-horn-yta";
        hornYta.hidden = true;
        var svgNs = "http://www.w3.org/2000/svg";
        var hornSvg = document.createElementNS(svgNs, "svg");
        hornSvg.setAttribute("class", "kamera-horn-svg");
        hornSvg.setAttribute("viewBox", "0 0 1000 1000");
        hornSvg.setAttribute("preserveAspectRatio", "none");
        hornPoly = document.createElementNS(svgNs, "polygon");
        hornPoly.setAttribute("class", "kamera-horn-poly");
        hornSvg.appendChild(hornPoly);
        hornYta.appendChild(hornSvg);

        var hornNamn = ["övre vänstra hörnet", "övre högra hörnet", "nedre högra hörnet", "nedre vänstra hörnet"];
        handtag = [];
        for (var hi = 0; hi < 4; hi++) {
            (function (idx) {
                var hb = document.createElement("button");
                hb.type = "button";
                hb.className = "kamera-handtag";
                hb.dataset.horn = String(idx);
                hb.setAttribute("aria-label", "Flytta " + hornNamn[idx]);
                var drar = false;
                function flyttaTill(cx, cy) {
                    var r = granskaCanvas.getBoundingClientRect();
                    if (!r.width || !r.height || !granskaHorn) return;
                    granskaHorn[idx] = {
                        x: Math.max(0, Math.min(1, (cx - r.left) / r.width)),
                        y: Math.max(0, Math.min(1, (cy - r.top) / r.height)),
                    };
                    granskaWarp = null;
                    ritaHornHandtag();
                }
                hb.addEventListener("pointerdown", function (e) {
                    e.preventDefault();
                    drar = true;
                    if (hb.setPointerCapture) hb.setPointerCapture(e.pointerId);
                    flyttaTill(e.clientX, e.clientY);
                });
                hb.addEventListener("pointermove", function (e) {
                    if (!drar) return;
                    e.preventDefault();
                    flyttaTill(e.clientX, e.clientY);
                });
                hb.addEventListener("pointerup", function () { drar = false; });
                hb.addEventListener("pointercancel", function () { drar = false; });
                hb.addEventListener("keydown", function (e) {
                    if (!granskaHorn) return;
                    var steg = e.shiftKey ? 0.05 : 0.01;
                    var dx = 0, dy = 0;
                    if (e.key === "ArrowLeft") dx = -steg;
                    else if (e.key === "ArrowRight") dx = steg;
                    else if (e.key === "ArrowUp") dy = -steg;
                    else if (e.key === "ArrowDown") dy = steg;
                    else return;
                    e.preventDefault();
                    granskaHorn[idx] = {
                        x: Math.max(0, Math.min(1, granskaHorn[idx].x + dx)),
                        y: Math.max(0, Math.min(1, granskaHorn[idx].y + dy)),
                    };
                    granskaWarp = null;
                    ritaHornHandtag();
                });
                handtag.push(hb);
                hornYta.appendChild(hb);
            })(hi);
        }
        var granskaRam = document.createElement("div");
        granskaRam.className = "kamera-granska-ram";
        granskaRam.append(granskaCanvas, hornYta);
        granskaScen.append(granskaRam);

        var filterRad = document.createElement("div");
        filterRad.className = "kamera-filter";
        filterRad.setAttribute("role", "group");
        filterRad.setAttribute("aria-label", "Skanningsläge");
        filterBtns = {};
        [["dokument", "Dokument"], ["svartvit", "Svartvit"], ["original", "Original"]].forEach(function (par) {
            var fb = document.createElement("button");
            fb.type = "button";
            fb.className = "sekundar kamera-filter-knapp";
            fb.textContent = par[1];
            fb.setAttribute("aria-pressed", "false");
            fb.addEventListener("click", function () {
                filterLage = par[0];
                if (justerarHorn) justerarHorn = false;
                uppdateraGranskaBild(false);
            });
            filterBtns[par[0]] = fb;
            filterRad.append(fb);
        });

        var verktyg = document.createElement("div");
        verktyg.className = "kamera-granska-verktyg";
        justeraBtn = document.createElement("button");
        justeraBtn.type = "button"; justeraBtn.className = "sekundar";
        justeraBtn.textContent = "Justera hörn";
        justeraBtn.addEventListener("click", function () {
            justerarHorn = !justerarHorn;
            // Dra in hörnen en aning vid start från hel bild så de går lätt att ta tag i utan Androids kantgest.
            if (justerarHorn && granskaHorn && arFullRam(granskaHorn)) {
                granskaHorn = klonaHorn(INDRAGNA_HORN);
                granskaWarp = null;
            }
            uppdateraGranskaBild(!justerarHorn);
            if (statusEl) statusEl.textContent = justerarHorn
                ? "Dra i de fyra hörnen runt handlingen och klicka sedan på Beskär."
                : "Dokumentet beskuret.";
        });
        helaBtn = document.createElement("button");
        helaBtn.type = "button"; helaBtn.className = "sekundar";
        helaBtn.textContent = "Hela bilden";
        helaBtn.hidden = true;
        helaBtn.addEventListener("click", function () {
            granskaHorn = klonaHorn(FULL_HORN);
            granskaWarp = null;
            ritaHornHandtag();
        });
        roteraGranskaBtn = document.createElement("button");
        roteraGranskaBtn.type = "button"; roteraGranskaBtn.className = "sekundar";
        roteraGranskaBtn.textContent = "Rotera 90°";
        roteraGranskaBtn.addEventListener("click", roteraGranska90);
        verktyg.append(justeraBtn, helaBtn, roteraGranskaBtn);

        var granskaFot = document.createElement("div");
        granskaFot.className = "kamera-granska-fot";
        fotaOmBtn = document.createElement("button");
        fotaOmBtn.type = "button"; fotaOmBtn.className = "sekundar";
        fotaOmBtn.textContent = "Fota om";
        fotaOmBtn.addEventListener("click", function () {
            rensaGranska();
            uppdateraKnappar();
            if (statusEl) statusEl.textContent = "Rikta kameran mot handlingen och klicka på Fota sida.";
        });
        sparaFlerBtn = document.createElement("button");
        sparaFlerBtn.type = "button"; sparaFlerBtn.className = "sekundar";
        sparaFlerBtn.textContent = "Spara och fota fler";
        sparaFlerBtn.addEventListener("click", function () { bekraftaGranska(false); });
        anvandGranskaBtn = document.createElement("button");
        anvandGranskaBtn.type = "button";
        anvandGranskaBtn.textContent = "Använd bilden";
        anvandGranskaBtn.addEventListener("click", function () { bekraftaGranska(true); });
        granskaFot.append(fotaOmBtn, sparaFlerBtn, anvandGranskaBtn);

        granskaVy.append(granskaScen, filterRad, verktyg, granskaFot);

        statusEl = document.createElement("p");
        statusEl.className = "kamera-status";
        statusEl.setAttribute("role", "status");
        statusEl.setAttribute("aria-live", "polite");

        sidorBox = document.createElement("div");
        sidorBox.className = "kamera-sidor-box";
        sidorBox.hidden = true;
        sidorLista = document.createElement("ul");
        sidorLista.className = "kamera-sidor";
        sidorBox.append(sidorLista);

        kropp.append(felEl, kameraVy, granskaVy, statusEl, sidorBox);

        fotEl = document.createElement("div");
        fotEl.className = "kamera-fot";
        var avbryt = document.createElement("button");
        avbryt.className = "sekundar";
        avbryt.textContent = "Avbryt";
        anvandBtn = document.createElement("button");
        anvandBtn.type = "button"; anvandBtn.className = "kamera-anvand";
        anvandBtn.textContent = "Använd";
        anvandBtn.disabled = true;
        anvandBtn.addEventListener("click", anvandSkanning);
        fotEl.append(avbryt, anvandBtn);

        form.append(huvud, integritet, kropp, fotEl);
        kameraDlg.append(form);
        kameraDlg.addEventListener("close", function () {
            stoppaStrom();
            rensaMinne();
            arbetar = false;
            malInput = null;
        });
        if (typeof HTMLDialogElement !== "undefined" && !("closedBy" in HTMLDialogElement.prototype)) {
            var utanfor = function (e) {
                var r = kameraDlg.getBoundingClientRect();
                return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
            };
            var ute = false;
            kameraDlg.addEventListener("pointerdown", function (e) { ute = utanfor(e); });
            kameraDlg.addEventListener("pointerup", function (e) { if (ute && utanfor(e)) kameraDlg.close(); ute = false; });
        }
        document.body.appendChild(kameraDlg);
        return kameraDlg;
    }

    function oppnaKamera(inp) {
        skapaDialog();
        malInput = inp;
        lage = "environment";
        rensaMinne();
        visaKameraFel("");
        uppdateraKnappar();
        if (!kameraDlg.open) kameraDlg.showModal();
        startaKamera(lage);
    }

    function initFilval(root) {
        if (!root || typeof root.querySelectorAll !== "function") return;
        root.querySelectorAll("input[type=file]").forEach(function (inp) {
            if (inp.dataset && inp.dataset.filvalKlar === "1") return;
            if (inp.dataset) inp.dataset.filvalKlar = "1";
            var knapp = document.createElement("label");
            knapp.htmlFor = inp.id; knapp.className = "knapp sekundar filval-knapp";
            knapp.textContent = inp.multiple ? "Välj filer" : "Välj fil";
            var namn = document.createElement("span");
            namn.className = "filval-namn"; namn.textContent = "Ingen fil vald";
            var box = document.createElement("div");
            box.className = "filval";
            inp.classList.add("filval-input");
            inp.after(box);
            box.append(inp, knapp);
            if (kanSkanna(inp)) {
                var kam = document.createElement("button");
                kam.type = "button";
                kam.className = "knapp sekundar filval-kamera";
                kam.dataset.kameraSkanna = "1";
                kam.innerHTML = KAMERA_IKON + "<span>Skanna med kamera</span>";
                kam.addEventListener("click", function (e) {
                    e.preventDefault();
                    e.stopPropagation();
                    oppnaKamera(inp);
                });
                box.append(kam);
            }
            box.append(namn);
            inp.addEventListener("change", function () {
                var n = Array.prototype.map.call(inp.files || [], function (f) { return f.name; });
                namn.textContent = n.length ? n.join(", ") : "Ingen fil vald";
            });
        });
    }

    initFilval(document);
    if (document.body && typeof document.body.addEventListener === "function") {
        document.body.addEventListener("htmx:afterSwap", function (e) {
            initFilval((e.detail && e.detail.elt) || e.target || document);
        });
    }
    if (typeof window.addEventListener === "function") {
        window.addEventListener("pagehide", stoppaStrom);
    }

    window.diariumKamera = {
        kanSkanna: kanSkanna,
        accepterarPdf: accepterarPdf,
        filnamn: filnamn,
        byggPdfAvJpeg: byggPdfAvJpeg,
        perspektivBeskar: perspektivBeskar,
        forbattraDokument: forbattraDokument,
        fogaInFil: fogaInFil,
        initFilval: initFilval,
        oppnaKamera: oppnaKamera,
        stoppaStrom: stoppaStrom,
    };
})();
// KAMERA_SKANNA_SLUT

// Alla htmx-anrop skickar CSRF-koden från cookien.
document.body.addEventListener('htmx:configRequest', e => {
    const m = document.cookie.match(/(?:^|; )csrf=([^;]+)/);
    if (m) e.detail.headers['X-CSRF'] = m[1];
});
// Svaren från API:t är JSON. Klistra aldrig in dem i sidan:
// vid lyckat anrop laddas sidan om (eller följer HX-Redirect), vid fel visas felet vid formuläret.
// Undantag: formulär med data-autospara sparar direkt. Svaret är en kort text ("Sparat kl. 14.05.") som visas
// i formulärets statusrad, och sidan laddas inte om.
const autospara = el => el && el.closest && el.closest('form[data-autospara]');
document.body.addEventListener('htmx:beforeSwap', e => {
    // En GET byter bara ut sin egen del av sidan (till exempel ett jobb eller AI-stödets läge som frågar om och om igen).
    const get = (e.detail.requestConfig || {}).verb === 'get';
    // Ett svar med X-Ingen-Omladdning visar något en gång (ett nytt lösenord, S5b): det ska in i sidan.
    const visa = !!e.detail.xhr.getResponseHeader('X-Ingen-Omladdning');
    e.detail.shouldSwap = (!!autospara(e.detail.elt) || get || visa) && e.detail.xhr.status < 400;
});

// AI-stödet har föreslagit uppgifterna i en handling (se _ai_lage.html). Visa dem direkt, om man inte redan har
// börjat skriva i formuläret: då skulle det man har skrivit försvinna. Då får man välja själv.
document.addEventListener('input', e => {
    const f = e.target.closest && e.target.closest('form#uppgifter, form#ordna, form#eht-formular, form#ihp-form, form#lagwiki-form');
    if (f && !e.target.dataset?.aiSatter) f.dataset.andrad = '1';
});
document.body.addEventListener('ai-klar', e => {
    const ruta = e.target.closest ? e.target.closest('.ai-lage') : null;
    if (!ruta || ruta.classList.contains('liten')) return;
    const form = document.querySelector('form#' + (ruta.dataset.form || 'uppgifter'));
    // Utan ?klart=… i adressen: sidans gamla kvittoruta (till exempel "Handlingarna ligger nu i ärendet") ska inte
    // visas igen, utan kvittot om förslagen.
    // Samma adress (bara #ankaret kvar) laddas inte om av location.replace: då location.reload() (fel hittat
    // 2026-09-28: förslaget på ärende på Skapa visades inte förrän man laddade om själv).
    const utan = () => {
        const u = new URL(location.href); u.searchParams.delete('klart');
        if (u.pathname + u.search === location.pathname + location.search) location.reload(); else location.replace(u.toString());
    };
    if (!form || !form.dataset.andrad) { utan(); return; }
    glomKvitto();
    const knapp = document.createElement('button');
    knapp.type = 'button'; knapp.className = 'sekundar'; knapp.textContent = 'Visa förslagen';
    knapp.addEventListener('click', utan);
    const p = document.createElement('p');
    p.textContent = 'Du har ändrat i fälten. Spara först om du vill behålla det. Förslagen visas när sidan laddas om: ';
    p.append(knapp);
    ruta.append(p);
});

// Kvitto överst på skärmen efter varje lyckad åtgärd (beslut av användaren 2026-09-27). Ett fel visas i stället vid
// fältet som ska rättas (visaFel nedan): sidan rullar dit och markerar fältet.
// Rutan finns från början och har ett namn, så att skärmläsaren hör kvittot (persistent-toast-notifications,
// 2026-11-14). Läser webbläsaren upp med ariaNotify gör den det; annars är rutan själv en artig live-region.
const TALAR_SJALV = 'ariaNotify' in document;
const meddelanden = (() => {
    let ruta = null;
    const skapa = () => {
        if (ruta || !document.body) return;
        ruta = document.createElement('div');
        ruta.className = 'meddelanden';
        ruta.setAttribute('role', 'region');
        ruta.setAttribute('aria-label', 'Meddelanden');
        if (!TALAR_SJALV) ruta.setAttribute('aria-live', 'polite');
        document.body.append(ruta);
    };
    if (document.body) skapa(); else document.addEventListener('DOMContentLoaded', skapa);
    return () => {
        skapa();
        // Under sidhuvudet, som är högre på en mobil (menyn får en egen rad): kvittot får inte dölja menyn.
        const huvud = document.querySelector('header');
        if (huvud) {
            const b = huvud.getBoundingClientRect().bottom;
            ruta.style.top = Math.max(8, (getComputedStyle(huvud).position === 'sticky' || getComputedStyle(huvud).position === 'fixed' ? b : 0) + 8) + 'px';
        }
        return ruta;
    };
})();
const glomMeddelanden = () => document.querySelectorAll('.meddelanden .meddelande').forEach(m => m.remove());
const meddela = (text, typ) => {
    const lista = meddelanden();
    glomMeddelanden();  // ett gammalt kvitto eller fel är inaktuellt när något nytt har hänt
    const m = document.createElement('div');
    m.className = 'meddelande ' + (typ === 'ok' ? 'ok-meddelande' : 'fel-meddelande');
    if (typ !== 'ok') m.setAttribute('role', 'alert');  // ett fel läses upp direkt; ett kvitto artigt (rutan)
    const p = document.createElement('p');
    p.textContent = text;
    m.append(p);
    const stang = document.createElement('button');
    stang.type = 'button'; stang.className = 'meddelande-stang'; stang.setAttribute('aria-label', 'Stäng meddelandet'); stang.textContent = '×';
    stang.addEventListener('click', () => m.remove());
    m.append(stang);
    lista.append(m);
    if (typ === 'ok' && TALAR_SJALV) document.ariaNotify(text);
    // Ett kvitto går bort efter 8 s, men inte medan man står på dess stängknapp. Ett fel står kvar tills man stänger det.
    const bort = () => { if (!m.isConnected) return; if (m.contains(document.activeElement)) setTimeout(bort, 2000); else m.remove(); };
    if (typ === 'ok') setTimeout(bort, 8000);
};
const lasKaka = namn => { const k = document.cookie.match(new RegExp('(?:^|; )' + namn + '=([^;]*)')); return k ? k[1] : null; };
const glomKvitto = () => { document.cookie = 'klart=; Max-Age=0; Path=/; SameSite=Strict'; };
// Kvittot från förra åtgärden, när sidan har laddats om eller bytts. En sida som redan har ett eget kvitto
// (rutan överst, till exempel "Beslutet är fattat …") visar inte ett till.
(() => {
    const k = lasKaka('klart');
    if (k) glomKvitto();
    // ?klart=… har gjort sitt när sidan visar rutan. Ta bort det ur adressen, annars kommer samma ruta tillbaka
    // när sidan laddas om efter nästa åtgärd (hittat 2026-09-28: "Handlingarna ligger nu i ärendet" efter Spara).
    if (new URLSearchParams(location.search).has('klart')) {
        const u = new URL(location.href); u.searchParams.delete('klart');
        history.replaceState(history.state, '', u.toString());
    }
    // Sidans egen kvittoruta ("Beslutet är fattat …") kan hamna utanför skärmen när sidan hoppar till nästa steg.
    // Visa den som meddelande överst i stället för det allmänna kvittot.
    // Bara om rutan inte syns: två likadana kvitton på skärmen är ett för mycket.
    // Bara kvittorutan (data-kvitto), inte en ruta som säger hur något står till, till exempel "Du läste anmälan …":
    // den tog förut kvittots plats, och kvittot för det man just gjorde syntes inte (genomgången 2026-11-15).
    const egen = document.querySelector('.notis.klar[data-kvitto]');
    if (egen) {
        // Rutan hör till sidan själv (till exempel efter Fatta beslut): den står kvar på sidan, men ska inte visas en
        // gång till som pop-up när sidan har hoppat förbi den (A3).
        if (egen.dataset.kvitto === 'sida') return;
        setTimeout(() => {  // efter hoppet till #ankaret
            const r = egen.getBoundingClientRect();
            if (r.bottom < 60 || r.top > innerHeight) meddela(egen.textContent.trim(), 'ok');
        }, 150);
        return;
    }
    if (k) { try { meddela(decodeURIComponent(k), 'ok'); } catch (_) {} }
})();

// Rörelse (användaren 2026-10-23): när sidan flyttas, en meny öppnas eller en del fälls ut syns hela rörelsen, så att
// ögat hinner följa med. Snabbt, men inte direkt, och långsammare på slutet innan den stannar (kurvan "ease").
// Den som har bett om mindre rörelse i systemet (prefers-reduced-motion) får det direkt, som förut.
const LUGN = window.matchMedia('(prefers-reduced-motion: reduce)');
const KURVA = 'cubic-bezier(.25,.1,.25,1)';
function kurva(x) {
    const B = (t, a, b) => 3 * a * t * (1 - t) * (1 - t) + 3 * b * t * t * (1 - t) + t * t * t;
    let lo = 0, hi = 1, t = x;
    for (let i = 0; i < 18; i++) { t = (lo + hi) / 2; if (B(t, .25, .25) < x) lo = t; else hi = t; }
    return B(t, .1, 1);
}
let rullning = null;
// Rulla sidan så att elementet syns: block "center", "start" (under menyraden) eller "nearest" (bara om det behövs).
function rulla(el, block) {
    if (!el || !el.getBoundingClientRect) return;
    const r = el.getBoundingClientRect(), vh = window.innerHeight, y0 = window.scrollY;
    const topp = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
    let mal;
    if (block === 'center') mal = y0 + r.top + r.height / 2 - vh / 2;
    else if (block === 'start') mal = y0 + r.top - topp;
    else {
        if (r.top >= topp && r.bottom <= vh) return;
        mal = r.top < topp || r.height > vh - topp ? y0 + r.top - topp : y0 + r.bottom - vh + 16;
    }
    mal = Math.max(0, Math.min(mal, document.documentElement.scrollHeight - vh));
    const vag = mal - y0;
    if (Math.abs(vag) < 2) return;
    if (rullning) cancelAnimationFrame(rullning.id);
    if (LUGN.matches) { window.scrollTo({top: mal, behavior: 'instant'}); return; }
    const tid = Math.min(700, 260 + Math.sqrt(Math.abs(vag)) * 11), start = performance.now();
    const steg = nu => {
        const x = Math.min(1, (nu - start) / tid);
        window.scrollTo({top: y0 + vag * kurva(x), behavior: 'instant'});
        if (x < 1) rullning.id = requestAnimationFrame(steg); else rullning = null;
    };
    rullning = {id: requestAnimationFrame(steg)};
}
// Personen rullar själv: släpp rörelsen direkt.
['wheel', 'touchstart', 'keydown', 'mousedown'].forEach(h => window.addEventListener(h, () => {
    if (rullning) { cancelAnimationFrame(rullning.id); rullning = null; }
}, {passive: true}));

// Fäll ut eller ihop en <details>. En meny som ligger ovanpå sidan (kontomenyn, ?-förklaringar, taggvalet) rullas ut
// uppifrån; en del i sidan växer på höjden, och sidan följer med om det nya hamnar nedanför skärmen.
function vik(d, oppna) {
    if (oppna === d.open && !d._vik) return;
    if (d._vik) { d._vik.cancel(); d._vik = null; }
    if (LUGN.matches || !d.animate) { d.open = oppna; return; }
    const s = d.querySelector(':scope > summary');
    const panel = [...d.children].find(c => c !== s && /absolute|fixed/.test(getComputedStyle(c).position));
    if (panel || (oppna ? false : [...d.children].some(c => c !== s && /absolute|fixed/.test(getComputedStyle(c).position)))) {
        if (oppna) d.open = true;
        const p = panel || [...d.children].find(c => c !== s);
        const dold = 'inset(0 0 100% 0)', hel = 'inset(-2rem -2rem -2rem -2rem)';
        const a = p.animate([{clipPath: oppna ? dold : hel, transform: oppna ? 'translateY(-.3rem)' : 'none', opacity: oppna ? .4 : 1},
                             {clipPath: oppna ? hel : dold, transform: oppna ? 'none' : 'translateY(-.3rem)', opacity: oppna ? 1 : .4}],
                            {duration: oppna ? 230 : 170, easing: KURVA});
        d._vik = a;
        a.onfinish = () => { d._vik = null; if (!oppna) d.open = false; };
        return;
    }
    const fore = d.getBoundingClientRect().height;
    d.open = !d.open;
    const efter = d.getBoundingClientRect().height;
    d.open = true;  // öppen medan den ändrar höjd; stängs när den har krympt
    const tid = Math.min(480, 200 + Math.abs(efter - fore) * .35);
    d.style.overflow = 'hidden';
    const a = d.animate([{height: fore + 'px', boxSizing: 'border-box'}, {height: efter + 'px', boxSizing: 'border-box'}],
                        {duration: tid, easing: KURVA});
    d._vik = a;
    a.onfinish = () => {
        d._vik = null; d.style.overflow = '';
        if (!oppna) d.open = false;
        else rulla(d, 'nearest');
    };
}
document.addEventListener('click', e => {
    if (e.defaultPrevented || e.button !== 0) return;
    const s = e.target.closest && e.target.closest('summary');
    const d = s && s.parentElement;
    if (!d || d.tagName !== 'DETAILS' || d.id === 'chatt' || d.querySelector(':scope > summary') !== s) return;
    if (LUGN.matches || !d.animate) return;
    e.preventDefault();
    vik(d, !d.open);
});
// En länk till ett ställe på samma sida (#deltagare): rulla dit, och fäll ut delen den pekar på.
document.addEventListener('click', e => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest && e.target.closest('a[href*="#"]');
    if (!a || a.target || a.hasAttribute('download')) return;
    const u = new URL(a.href, location.href);
    if (u.pathname !== location.pathname || u.search !== location.search || u.hash.length < 2) return;
    let el;
    try { el = document.getElementById(decodeURIComponent(u.hash.slice(1))); } catch (_) { return; }
    if (!el) return;
    e.preventDefault();
    const d = el.tagName === 'DETAILS' ? el : el.closest('details');
    if (d && !d.open) d.open = true;
    history.pushState(null, '', u.hash);
    rulla(el, 'start');
    if (!el.matches('a, button, input, select, textarea, summary, [tabindex]')) el.setAttribute('tabindex', '-1');
    el.focus({preventScroll: true});
});

// Fältet som felet gäller: servern säger det (X-Fel-Falt), eller så går det att förstå av texten.
const FELORD = [[/kod|lösenord/i, 'input[type=password]'], [/rubrik/i, '[name=rubrik]'], [/lagrum/i, '[name=lagrum]'],
                [/motivering/i, '[name=motivering]'], [/beskrivning/i, '[name=beskrivning]'], [/datum/i, '[name=datum], [type=date]'],
                [/e-post|epost/i, '[type=email], [name*=epost]'], [/text/i, 'textarea, [name=text]']];
const synligtFalt = (f) => (f && f.classList && f.classList.contains('datum-dold')
    ? (f.closest('.datum-ram')?.querySelector('.datum-text') || f) : f);
const felFalt = (form, namn, text) => {
    if (!form || !form.querySelector) return null;
    if (namn) {
        const f = form.querySelector('[name="' + CSS.escape(namn) + '"]');
        if (f) return f.type === 'hidden' ? (f.closest('fieldset') || f.parentElement) : synligtFalt(f);
    }
    for (const [ord, sel] of FELORD) {
        if (!ord.test(text)) continue;
        const f = [...form.querySelectorAll(sel)].find(x => x.type !== 'hidden' && !x.disabled);
        if (f) return synligtFalt(f);
    }
    return null;
};
// Felets id läggs till bland fältets beskrivningar och tas bort igen. Förut ersatte det fältets hjälptext, som då var
// borta för skärmläsaren tills sidan laddades om (Modern Web Guidance: accessible-error-announcement, 2026-11-14).
const lankaFel = (f, id, med) => {
    const ids = (f.getAttribute('aria-describedby') || '').split(/\s+/).filter(x => x && x !== id);
    if (med) ids.push(id);
    if (ids.length) f.setAttribute('aria-describedby', ids.join(' ')); else f.removeAttribute('aria-describedby');
};
const rensaFalt = f => {
    f.removeAttribute('aria-invalid');
    const id = f.dataset.felId;
    if (id) { document.getElementById(id)?.remove(); lankaFel(f, id, false); delete f.dataset.felId; }
};
// Visa felet vid fältet (eller vid knappen som man klickade på) och ett meddelande överst som inte går att missa.
const visaFel = (el, text, faltnamn, knapp) => {
    const form = el.closest ? (el.closest('form') || el) : el;
    const falt = felFalt(form, faltnamn, text);
    if (form.querySelectorAll) {
        form.querySelectorAll(':scope .fel[data-vid-falt], :scope > .fel').forEach(r => r.remove());
        form.querySelectorAll('[aria-invalid]').forEach(rensaFalt);
    }
    if (form.matches && form.matches('button, input, select, textarea, a') && form.previousElementSibling?.matches?.('.fel[data-vid-falt]')) {
        form.previousElementSibling.remove();
    }
    const ruta = document.createElement('p');
    ruta.className = 'fel'; ruta.setAttribute('role', 'alert'); ruta.dataset.vidFalt = '1';
    ruta.id = 'fel-' + Math.random().toString(36).slice(2);
    ruta.textContent = text;
    if (falt) {
        const plats = (falt.type === 'radio' && falt.closest('fieldset')) || falt.closest('.form-row, label, fieldset') || falt;
        const foralder = plats.parentElement;
        if (foralder && /grid/.test(getComputedStyle(foralder).display) && plats.matches('.form-row')) {
            // Fälten står i ett rutnät (till exempel Nytt elevärende): felet står under fältet, i samma ruta. Som en
            // egen rad i rutnätet ändrade det kolumnernas bredd (användaren 2026-10-23).
            plats.append(ruta);
        } else if (foralder && /flex|grid/.test(getComputedStyle(foralder).display)) {
            // Fälten står på en rad (till exempel Maska en text): felet får en egen rad under, annars hoppar fälten.
            const pa_raden = [...foralder.children].filter(c => c.matches('.form-row, button, .knapprad, label'));
            ruta.classList.add('fel-hel-rad');
            (pa_raden[pa_raden.length - 1] || plats).after(ruta);
        } else plats.after(ruta);
        if (falt.matches && falt.matches('input, select, textarea')) {
            falt.setAttribute('aria-invalid', 'true');
            lankaFel(falt, ruta.id, true);
            falt.dataset.felId = ruta.id;
            falt.addEventListener('input', () => rensaFalt(falt), {once: true});
            falt.addEventListener('change', () => rensaFalt(falt), {once: true});
        }
    } else {
        // Inget särskilt fält: lägg felet precis före knappen man klickade på (eller knappraden).
        const k = knapp || (form.querySelector && form.querySelector('button[type=submit], button:not([type])')) || el;
        const rad = k.closest ? (k.closest('.knapprad') || k) : k;
        const kanInne = !['BUTTON', 'INPUT', 'SELECT', 'TEXTAREA', 'A'].includes(rad.tagName);
        if ((rad.tagName === 'TD' || rad === form) && kanInne) rad.prepend(ruta); else rad.before(ruta);
    }
    // Felet står vid fältet, och sidan visar det. Ett meddelande överst skulle bara säga samma sak en gång till.
    // Ett gammalt kvitto ("Klart ...") tas bort, så att det inte ser ut som om det gick.
    glomMeddelanden();
    const synlig = el => el && el.offsetWidth > 2 && el.offsetHeight > 2 && getComputedStyle(el).opacity !== '0';
    const mal = synlig(falt) ? falt : (falt && falt.closest('label, .form-row, fieldset')) || ruta;
    for (let d = mal.closest('details:not([open])'); d; d = d.parentElement && d.parentElement.closest('details:not([open])')) d.open = true;
    rulla(mal, 'center');
    if (falt && falt.focus) falt.focus({preventScroll: true});
};

// Lagrumsvalet på sidan Beslut: raden under valet förklarar det lagrum som är valt (texten finns i alternativet).
document.body.addEventListener('change', e => {
    const val = e.target;
    if (!val.matches || !val.matches('select[name=lagrum]')) return;
    const rad = val.form && val.form.querySelector('.lagrum-forklaring');
    if (!rad) return;
    const o = val.selectedOptions[0];
    rad.textContent = '';
    if (!o || !o.dataset.skyddar) return;
    const kod = document.createElement('strong'); kod.textContent = o.value;
    const prov = document.createElement('span'); prov.className = 'lagrum-provning'; prov.textContent = o.dataset.provning + '.';
    rad.append(kod, ' skyddar: ' + o.dataset.skyddar + '. ', prov);
    if (o.dataset.lank) {
        const a = document.createElement('a'); a.href = o.dataset.lank; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'Läs mer i lagwikin';
        rad.append(' ', a);
    }
});

// Skolregistret: frågorna om elever med samma namn gäller filen som var vald (skolregister_import.BehoverSvar).
document.getElementById('skolregister-import-fil')?.addEventListener('change', () => document.getElementById('import-fragor')?.remove());

// Ett formulär som sparar direkt: visa varför det inte sparades, och ta bort ett gammalt fel när det väl sparas.
const autosparaStatus = form => form.querySelector('[role=status]') || document.querySelector(form.getAttribute('hx-target') || '#saknas');
const autosparaFel = (form, text, faltnamn) => {
    if (!text) {
        form.querySelectorAll(':scope > .fel, .fel[data-vid-falt]').forEach(r => r.remove());
        form.querySelectorAll('[aria-invalid]').forEach(rensaFalt);
        return;
    }
    const status = autosparaStatus(form);
    if (status) status.textContent = '';  // ett gammalt "Sparat kl." får inte stå kvar när något inte sparades
    // Vid fältet som inte sparades (hittat i genomgången 2026-09-27: felet hamnade överst i formuläret, utanför skärmen).
    visaFel(form, text, faltnamn);
};
// Webbläsarens egen kontroll (ett fält som måste fyllas i, minsta antal dagar ...) stoppar anropet. Säg det på
// svenska, vid fältet, som alla andra fel. Webbläsarens egen pratbubbla visas inte: den är på webbläsarens språk och
// hamnar fel när fältet är gömt (till exempel filväljaren på Skapa, hittat av användaren 2026-09-27).
const valideringsText = (form, fel) => {
    if (!fel) return (autospara(form) ? 'Inte sparat: ' : 'Kontrollera fälten: ') + 'något fält är inte ifyllt.';
    const v = fel.validity;
    if (fel.type === 'file' && v.valueMissing) return 'Välj filerna först: dra dem hit, eller klicka och välj dem.';
    const orsak = v.valueMissing ? (fel.tagName === 'SELECT' || fel.type === 'radio' ? 'välj ett alternativ.' :
                                    fel.type === 'checkbox' ? 'kryssa i rutan.' : 'fyll i fältet.') :
                  v.rangeUnderflow ? 'minst ' + fel.min + '.' : v.rangeOverflow ? 'högst ' + fel.max + '.' :
                  v.tooShort ? 'minst ' + fel.minLength + ' tecken.' : v.tooLong ? 'högst ' + fel.maxLength + ' tecken.' :
                  v.typeMismatch || v.patternMismatch || v.badInput ? 'fel format.' :
                  v.stepMismatch ? 'ange ett heltal.' : fel.validationMessage;
    let etikett = fel.id ? (form.querySelector('label[for="' + fel.id + '"]')?.textContent || '') : '';
    if (!etikett && fel.type === 'radio') etikett = fel.closest('fieldset')?.querySelector('legend')?.textContent || '';
    if (!etikett && fel.type === 'checkbox') etikett = fel.closest('label')?.textContent || '';
    // Stjärnan som visar att fältet krävs hör inte till namnet (2026-11-02: ”Berätta med egna ord *”).
    etikett = etikett.trim().replace(/\s+/g, ' ').replace(/\s*\*$/, '');
    // En lång etikett kortas vid ett ord, så att felet ändå säger vilket fält det gäller (nattestet 2026-10-03).
    if (etikett.length > 60) etikett = etikett.slice(0, 57).replace(/\s+\S*$/, '') + ' …';
    return (autospara(form) ? 'Inte sparat' : 'Kontrollera fältet') + (etikett ? ' ”' + etikett + '”' : '') + ': ' + orsak;
};
const visaValideringsfel = (form, fel) => {
    const text = valideringsText(form, fel);
    if (autospara(form)) autosparaFel(form, text, fel ? fel.name : null);
    else visaFel(form, text, fel ? fel.name : null);
};
document.addEventListener('invalid', e => {
    const fel = e.target, form = fel.form;
    if (!form) return;
    e.preventDefault();
    // Webbläsaren säger till om varje felaktigt fält. Visa det första, en gång per försök.
    if (form._valideringsfel && performance.now() - form._valideringsfel < 300) return;
    form._valideringsfel = performance.now();
    visaValideringsfel(form, fel);
}, true);
document.body.addEventListener('htmx:validation:halted', e => {
    const form = e.detail.elt.closest ? (e.detail.elt.closest('form') || e.detail.elt) : e.detail.elt;
    if (form._valideringsfel && performance.now() - form._valideringsfel < 300) return;  // redan visat
    visaValideringsfel(form, [...(form.elements || [])].find(f => !f.validity.valid));
});
document.body.addEventListener('htmx:beforeRequest', e => {
    const el = e.detail.elt;
    const mal = el && el.closest ? (el.closest('[data-ai-knapp]') || (el.hasAttribute && el.hasAttribute('data-ai-knapp') ? el : null)) : null;
    if (!mal || !window.diariumAiChatt) return;
    try {
        const cfg = JSON.parse(mal.dataset.aiKnapp);
        if (cfg && cfg.id) {
            el._aiKnappCfg = cfg;
            window.diariumAiChatt.starta(cfg);
            if (cfg.bevaka) window.diariumAiChatt.bevaka([cfg], false);
        }
    } catch (_) {}
});
document.body.addEventListener('htmx:afterRequest', e => {
    const x = e.detail.xhr, el = e.detail.elt;
    if (!x) return;
    if (autospara(el)) {
        glomKvitto();  // "Sparat kl." räcker som kvitto här
        if (x.status > 0 && x.status < 400) autosparaFel(autospara(el), '');
        else { const s = autosparaStatus(autospara(el)); if (s) s.textContent = ''; }
    }
    const aiKnappCfg = el && el._aiKnappCfg;
    if (el && el._aiKnappCfg) delete el._aiKnappCfg;
    if (x.status > 0 && x.status < 400) {
        if (window.diariumAiChatt) {
            const jobbHdr = x.getResponseHeader('X-Ai-Jobb');
            if (jobbHdr) {
                try {
                    const lista = JSON.parse(jobbHdr);
                    window.diariumAiChatt.bevaka(lista, true);
                } catch (_) {}
            }
            // Ett jobb som bevakas är inte klart när svaret kommer: det körs vidare på servern, och bevakningen
            // säger till när det är klart. Annars kom "Klart!" två gånger, och för tidigt (eva-V3 i genomgången 2026-12-05).
            if (aiKnappCfg && !aiKnappCfg.bevaka) {
                let klarTxt = aiKnappCfg.klar_text || 'Klart!';
                const srvKlar = x.getResponseHeader('X-Ai-Klar-Text');
                if (srvKlar) {
                    try { klarTxt = decodeURIComponent(srvKlar); } catch (_) { klarTxt = srvKlar; }
                }
                window.diariumAiChatt.klar(aiKnappCfg.id, klarTxt, {
                    url: aiKnappCfg.url, lankText: aiKnappCfg.lank_text
                });
            }
        }
        // En GET (till exempel jobbet som frågar efter sitt läge var 2:a sekund) byter bara ut sin del av sidan.
        // Sidan laddas om först när svaret ber om det (HX-Refresh), annars skulle den blinka och fälla ihop allt.
        if ((e.detail.requestConfig || {}).verb === 'get' && !x.getResponseHeader('HX-Refresh')) return;
        if (autospara(el) && !x.getResponseHeader('HX-Refresh')) return;
        // Svaret visar något som bara visas en gång (ett nytt lösenord, S5b): en omladdning skulle sudda ut det.
        if (x.getResponseHeader('X-Ingen-Omladdning')) return;
        const dit = x.getResponseHeader('HX-Redirect');
        if (dit) {
            // Samma sida med bara ett nytt #ankare laddas inte om av webbläsaren. Då blev sidan stående med
            // gamla uppgifter (hittat i genomgången av sidan Säkerhetskopia): ladda om den.
            const u = new URL(dit, location.href);
            // Ankaret följer med, så att delen man arbetade i är öppen efter omladdningen (2026-10-15).
            if (u.pathname === location.pathname && u.search === location.search) {
                if (u.hash) history.replaceState(null, '', u.hash);
                location.reload();
            }
            return;
        }
        location.reload();
        return;
    }
    let text = x.status === 0 ? 'Ingen kontakt med servern, eller filen gick inte att läsa. Försök igen.' : 'Något gick fel (' + x.status + ').';
    try { const d = JSON.parse(x.responseText).detail; if (d) text = typeof d === 'string' ? d : JSON.stringify(d); } catch (_) {}
    if (aiKnappCfg && window.diariumAiChatt) {
        window.diariumAiChatt.fel(aiKnappCfg.id, text);
    }
    if (autospara(el)) { autosparaFel(autospara(el), text, x.getResponseHeader('X-Fel-Falt')); return; }
    const knapp = (e.detail.requestConfig && e.detail.requestConfig.triggeringEvent && e.detail.requestConfig.triggeringEvent.submitter) || null;
    visaFel(el, text, x.getResponseHeader('X-Fel-Falt'), knapp);
});
// Hjälpchatten. Samtalet finns bara i webbläsaren och sparas aldrig i databasen. Det gäller för hela inloggningen
// över alla sidor och flikar, även om man klickar vidare medan AI:n tänker, och rensas först vid utloggning
// (beslut av användaren 2026-11-25).
(() => {
    const inlogg = document.body.dataset.inlogg || '';
    // Personalingången (G54): samma chatt utan konto. Samtalet finns i fliken och hör till sessionen.
    const portenId = document.getElementById('chatt')?.dataset.porten || '';
    const FORE = 'diarium-chatt-logg-', FRAGA_FORE = 'diarium-chatt-fraga-',
        PAGAR_FORE = 'diarium-chatt-pagar-', OPPEN_FORE = 'diarium-chatt-oppen-',
        JOBB_FORE = 'diarium-chatt-jobb-', NYTT_FORE = 'diarium-chatt-nytt-',
        AUTO_FORE = 'diarium-chatt-auto-', STANGDA_FORE = 'diarium-chatt-stangda-',
        LAS_FORE = 'diarium-chatt-las-';
    const ALLA_FORE = [FORE, FRAGA_FORE, PAGAR_FORE, OPPEN_FORE, JOBB_FORE, NYTT_FORE, AUTO_FORE, STANGDA_FORE, LAS_FORE];
    const lager = inlogg ? localStorage : sessionStorage;
    const nyckelSuffix = inlogg || (portenId ? 'porten-' + portenId : 'flik');
    const LOGG = FORE + nyckelSuffix, FRAGA_KEY = FRAGA_FORE + nyckelSuffix,
        PAGAR_KEY = PAGAR_FORE + nyckelSuffix, OPPEN_KEY = OPPEN_FORE + nyckelSuffix,
        JOBB_KEY = JOBB_FORE + nyckelSuffix, NYTT_KEY = NYTT_FORE + nyckelSuffix,
        AUTO_KEY = AUTO_FORE + nyckelSuffix, STANGDA_KEY = STANGDA_FORE + nyckelSuffix,
        LAS_KEY = LAS_FORE + nyckelSuffix;
    const rensaAllt = () => {
        for (const st of [localStorage, sessionStorage]) {
            try {
                for (const k of Object.keys(st)) if (ALLA_FORE.some(p => k.startsWith(p))) st.removeItem(k);
            } catch (_) {}
        }
    };
    // Rensa aldrig en inloggad användares chatt på publika sidor utan data-inlogg (t.ex. /oppet eller /hjalp i en annan
    // flik). Rensa bara äldre inloggningar när man är inloggad, samt allt på /inlogg efter utloggning.
    if (inlogg) {
        for (const st of [localStorage, sessionStorage]) {
            try {
                for (const k of Object.keys(st)) {
                    const p = ALLA_FORE.find(x => k.startsWith(x));
                    if (p && k !== p + inlogg) st.removeItem(k);
                }
            } catch (_) {}
        }
    } else if (portenId) {
        // Bara fliken: en inloggning i en annan flik får vara kvar.
        const rensaPorten = alla => {
            try {
                for (const k of Object.keys(sessionStorage)) {
                    const p = ALLA_FORE.find(x => k.startsWith(x));
                    if (p && (alla || k !== p + nyckelSuffix)) sessionStorage.removeItem(k);
                }
                if (alla) sessionStorage.removeItem('diarium-chatt-las-porten');
            } catch (_) {}
        };
        rensaPorten(false);
        document.getElementById('li-porten')?.addEventListener('submit', () => rensaPorten(true));
    } else if (location.pathname === '/inlogg') {
        rensaAllt();
    }
    document.querySelector('a.loggut')?.addEventListener('click', rensaAllt);
    document.querySelectorAll('[hx-post="/api/konto/loggut-overallt"]').forEach(el => {
        el.addEventListener('click', rensaAllt);
    });
    // Horisontell tänk-indikator i chatten: Aurora Glass Hairline i aktuellt temas färger (beslut av användaren 2026-12-03).
    const byggAuroraVisir = (extraKlass = '') => {
        const wrap = document.createElement('div');
        wrap.className = 'ai-aurora-wrap' + (extraKlass ? ' ' + extraKlass : '');
        wrap.setAttribute('aria-hidden', 'true');
        const glow = document.createElement('div');
        glow.className = 'ai-aurora-glow';
        const bar = document.createElement('div');
        bar.className = 'ai-aurora-bar';
        const plasma = document.createElement('div');
        plasma.className = 'ai-aurora-plasma';
        const flare = document.createElement('div');
        flare.className = 'ai-aurora-flare';
        bar.append(plasma, flare);
        wrap.append(glow, bar);
        return wrap;
    };
    const form = document.getElementById('chatt-form');
    const chattEl = document.getElementById('chatt');
    const logg = document.getElementById('chatt-logg');
    if (!chattEl || !logg) return;
    const KEY = 'diarium-chatt', knapp = form ? form.querySelector('button[type=submit]') : null;
    const STEG_URL = chattEl.dataset.steg || '/api/chat/steg';
    const aktivPrick = chattEl.querySelector('.chatt-aktiv-prick');
    const las = () => { try { return JSON.parse(lager.getItem(LOGG)) || []; } catch (_) { return []; } };
    const skriv = h => { try { lager.setItem(LOGG, JSON.stringify(h.slice(-40))); } catch (_) {} };
    const lasPagar = () => { try { return JSON.parse(lager.getItem(PAGAR_KEY) || 'null'); } catch (_) { return null; } };
    const skrivPagar = p => { try { if (p) lager.setItem(PAGAR_KEY, JSON.stringify(p)); else lager.removeItem(PAGAR_KEY); } catch (_) {} };
    const lasJobb = () => { try { return JSON.parse(lager.getItem(JOBB_KEY) || '{}') || {}; } catch (_) { return {}; } };
    const skrivJobb = j => { try { if (j && Object.keys(j).length) lager.setItem(JOBB_KEY, JSON.stringify(j)); else lager.removeItem(JOBB_KEY); } catch (_) {} };
    const lasAuto = () => { try { return JSON.parse(lager.getItem(AUTO_KEY) || 'null'); } catch (_) { return null; } };
    const skrivAuto = a => { try { if (a) lager.setItem(AUTO_KEY, JSON.stringify(a)); else lager.removeItem(AUTO_KEY); } catch (_) {} };
    const lasStangda = () => { try { const a = JSON.parse(lager.getItem(STANGDA_KEY) || '[]'); return new Set(Array.isArray(a) ? a : []); } catch (_) { return new Set(); } };
    const skrivStangda = s => { try { const a = [...s].slice(-40); if (a.length) lager.setItem(STANGDA_KEY, JSON.stringify(a)); else lager.removeItem(STANGDA_KEY); } catch (_) {} };
    const rensaStangtJobb = id => { if (!id) return; const s = lasStangda(); if (s.delete(id)) skrivStangda(s); };
    const harNytt = () => { try { return lager.getItem(NYTT_KEY) === '1'; } catch (_) { return false; } };
    const lokalaAktiva = new Set();  // snabba klientjobb på aktuell sida (t.ex. formulera, sekretess-kontroll)
    const harAktivtArbete = () => lokalaAktiva.size > 0 || !!lasPagar() || Object.values(lasJobb()).some(j => j && j.status === 'pagar');
    const harOppnandeArbete = () => {
        const st = lasStangda();
        for (const id of lokalaAktiva) if (!st.has(id)) return true;
        const p = lasPagar();
        if (p && p.id && !st.has('chat:' + p.id)) return true;
        for (const [id, j] of Object.entries(lasJobb())) {
            if (j && j.status === 'pagar' && !j.passiv && !st.has(id)) return true;
        }
        return false;
    };
    // Pricken på den stängda chattknappen: grön och lugnt pulserande medan AI-stödet arbetar, fast när ett nytt
    // meddelande väntar.
    const summaryTitel = chattEl.querySelector(':scope > summary')?.title || '';
    const synkPrick = () => {
        if (!aktivPrick) return;
        const aktiv = harAktivtArbete(), nytt = harNytt() && !chattEl.open;
        aktivPrick.hidden = !(aktiv || nytt) || chattEl.open;
        aktivPrick.classList.toggle('nytt', nytt && !aktiv);
        chattEl.classList.toggle('chatt-arbetar', aktiv);
        const s = chattEl.querySelector(':scope > summary');
        if (s) s.title = summaryTitel + (nytt ? ' – nytt meddelande' : '');
    };
    const markeraNytt = () => {
        if (chattEl.open) return;
        try { lager.setItem(NYTT_KEY, '1'); } catch (_) {}
        synkPrick();
    };
    // Låset (G53, användaren 2026-12-06; utökad tillståndsmaskin A9, beslut av användaren 2026-12-07):
    // låst står chatten alltid öppen på varje sida och stängs aldrig automatiskt. Speglas också i webbläsarlagret
    // så att snabba sidbyten och bakåt/framåt (pageshow) aldrig tappar låset.
    const lasKnapp = document.getElementById('chatt-las'), LAS_PORTEN = 'diarium-chatt-las-porten';
    const arLast = () => lasKnapp?.getAttribute('aria-pressed') === 'true';
    const VISAS_MS = 8000;
    let vikTid = null, pekarPaChatt = false;
    const avbrytStangning = () => { clearTimeout(vikTid); vikTid = null; };
    const arAnvandarOppen = () => {
        if (arLast()) return true;
        try {
            const v = lager.getItem(OPPEN_KEY);
            if (v === '1') return true;
            if (v === '0') return false;
        } catch (_) {}
        return chattEl.open && !lasAuto();
    };
    const synkLas = () => {
        if (lasKnapp) {
            try {
                const lagrad = lager.getItem(LAS_KEY);
                if (lagrad === '1' || lagrad === '0') {
                    lasKnapp.setAttribute('aria-pressed', lagrad === '1' ? 'true' : 'false');
                } else if (portenId && sessionStorage.getItem(LAS_PORTEN) === '1') {
                    lasKnapp.setAttribute('aria-pressed', 'true');
                }
            } catch (_) {}
        }
        chattEl.classList.toggle('chatt-last', arLast());
        if (arLast()) {
            avbrytStangning();
            skrivAuto(null);
            if (!chattEl.open) { chattEl.dataset.tyst = '1'; chattEl.open = true; }
        }
    };
    lasKnapp?.addEventListener('click', () => {
        const pa = !arLast();
        lasKnapp.setAttribute('aria-pressed', String(pa));
        try {
            lager.setItem(LAS_KEY, pa ? '1' : '0');
            if (portenId) sessionStorage.setItem(LAS_PORTEN, pa ? '1' : '0');
        } catch (_) {}
        if (!portenId) {
            fetch('/api/konto/oppna-delar', {method: 'POST', keepalive: true,
                body: new URLSearchParams({nyckel: 'chatt-las', oppen: pa ? '1' : '0'}),
                headers: {'X-CSRF': (document.cookie.match(/(?:^|; )csrf=([^;]+)/) || [])[1] || ''}}).catch(() => {});
        }
        if (pa) { avbrytStangning(); skrivAuto(null); }
        else if (!arAnvandarOppen() && harOppnandeArbete()) { skrivAuto({lage: 'jobbar', stangVid: 0}); }
        synkLas();
        synkPrick();
    });
    chattEl.querySelector(':scope > summary')?.addEventListener('click', e => { if (arLast() && chattEl.open) e.preventDefault(); });
    // Fråga AI håller sig öppen så länge AI-arbete pågår (A9, beslut av användaren 2026-12-07) och stänger sig
    // automatiskt först VISAS_MS efter att allt arbete är klart och svaret kommit. Om nytt arbete startar innan
    // stängningen avbryts nedräkningen; om chatten redan var öppen eller låst förblir den öppen. Allt tillstånd
    // (öppet/stängt, låst, auto-läge med kvarvarande tid, samt manuellt minimerade jobb) följer med över sidbyten.
    const sjalvVik = oppen => {
        if (chattEl.open === oppen || (!oppen && arLast())) return;
        if (chattEl._vik) { chattEl._vik.cancel(); chattEl._vik = null; }
        chattEl.dataset.tyst = '1';
        chattEl.open = oppen;
    };
    const fallIhop = () => {
        avbrytStangning();
        if (arLast() || arAnvandarOppen()) { skrivAuto(null); return; }
        if (harOppnandeArbete()) {
            skrivAuto({lage: 'jobbar', stangVid: 0});
            sjalvVik(true);
            return;
        }
        if (!lasAuto()) return;
        skrivAuto(null);
        sjalvVik(false);
        try { lager.setItem(NYTT_KEY, '1'); } catch (_) {}
        synkPrick();
    };
    const schemalaggStangning = kvarMs => {
        avbrytStangning();
        if (arLast() || arAnvandarOppen() || harOppnandeArbete() || pekarPaChatt) return;
        const ms = Math.max(0, kvarMs);
        if (ms === 0) { fallIhop(); return; }
        vikTid = setTimeout(fallIhop, ms);
    };
    const behallOppen = () => {
        if (!lasAuto()) return;
        avbrytStangning();
        skrivAuto(null);
        try { lager.setItem(OPPEN_KEY, '1'); } catch (_) {}
        if (chattEl.dataset.minns) {
            fetch('/api/konto/oppna-delar', {method: 'POST', keepalive: true,
                body: new URLSearchParams({nyckel: chattEl.dataset.minns, oppen: '1'}),
                headers: {'X-CSRF': (document.cookie.match(/(?:^|; )csrf=([^;]+)/) || [])[1] || ''}}).catch(() => {});
        }
    };
    const vidArbeteStart = jobbId => {
        if (jobbId && lasStangda().has(jobbId)) return;
        avbrytStangning();
        if (arLast() || arAnvandarOppen()) { skrivAuto(null); synkPrick(); return; }
        skrivAuto({lage: 'jobbar', stangVid: 0});
        sjalvVik(true);
        try { lager.removeItem(NYTT_KEY); } catch (_) {}
        synkPrick();
    };
    const vidArbeteSlut = jobbId => {
        if (jobbId) rensaStangtJobb(jobbId);
        avbrytStangning();
        if (arLast() || arAnvandarOppen()) { skrivAuto(null); synkPrick(); return; }
        if (harOppnandeArbete()) {
            skrivAuto({lage: 'jobbar', stangVid: 0});
            sjalvVik(true);
            try { lager.removeItem(NYTT_KEY); } catch (_) {}
            synkPrick();
            return;
        }
        const stangVid = Date.now() + VISAS_MS;
        skrivAuto({lage: 'klar', stangVid});
        sjalvVik(true);
        try { lager.removeItem(NYTT_KEY); } catch (_) {}
        synkPrick();
        schemalaggStangning(VISAS_MS);
    };
    // Interaktion inne i chattens formulär/knappar gör en auto-öppnad chatt användaröppnad så den inte stängs.
    for (const typ of ['pointerdown', 'focusin']) {
        chattEl.addEventListener(typ, e => {
            if (!lasAuto()) return;
            if (e.target?.closest?.('#chatt-form, #chatt-rensa, #chatt-sidhjalp, .chatt-bekrafta, .chatt-fyll')) {
                behallOppen();
            }
        });
    }
    chattEl.addEventListener('pointerenter', () => { pekarPaChatt = true; avbrytStangning(); });
    chattEl.addEventListener('pointerleave', () => {
        pekarPaChatt = false;
        const auto = lasAuto();
        if (auto && auto.lage === 'klar' && !arLast() && !arAnvandarOppen() && !harOppnandeArbete()) {
            const stangVid = Date.now() + VISAS_MS;
            skrivAuto({lage: 'klar', stangVid});
            schemalaggStangning(VISAS_MS);
        }
    });
    // Kvittot överst när ett AI-jobb blir klart och sidan laddas om strax: det visas efter omladdningen.
    const kvitto = text => { if (text) document.cookie = 'klart=' + encodeURIComponent(text) + '; Path=/; SameSite=Strict'; };
    // Synka öppet/stängt, låst och pågående auto-tillstånd (A9) vid sidladdning, omladdning, pageshow och mellan flikar.
    const synkOppen = () => {
        if (!chattEl) return;
        if (arLast()) {
            avbrytStangning();
            skrivAuto(null);
            sjalvVik(true);
            synkPrick();
            return;
        }
        let oppenVal = null;
        try { oppenVal = lager.getItem(OPPEN_KEY); } catch (_) {}
        const smalSkarm = window.matchMedia && window.matchMedia('(max-width: 640px)').matches;
        if (smalSkarm) {
            // På smala mobilskärmar (<= 640 px) ska chatten inte täcka nästa sida automatiskt vid sidbyte.
            if (chattEl.open) sjalvVik(false);
            synkPrick();
            return;
        }
        if (oppenVal === '1') {
            avbrytStangning();
            skrivAuto(null);
            sjalvVik(true);
            synkPrick();
            return;
        }
        const auto = lasAuto();
        if (oppenVal === null && chattEl.open && !auto) {
            // Servern öppnade chatten åt användaren (minns("chatt")): låt den stå öppen.
            avbrytStangning();
            synkPrick();
            return;
        }
        if (harOppnandeArbete()) {
            if (auto) {
                avbrytStangning();
                if (auto.lage !== 'jobbar') skrivAuto({lage: 'jobbar', stangVid: 0});
                sjalvVik(true);
            } else if (oppenVal === '0' && chattEl.open) {
                sjalvVik(false);
            }
            synkPrick();
            return;
        }
        if (auto && auto.lage === 'klar') {
            const kvar = (auto.stangVid || 0) - Date.now();
            if (kvar > 0) {
                sjalvVik(true);
                schemalaggStangning(kvar);
            } else {
                skrivAuto(null);
                sjalvVik(false);
            }
            synkPrick();
            return;
        }
        if (auto && auto.lage === 'jobbar') {
            // Inget öppnande arbete kvar (t.ex. avbrutet lokalt anrop vid sidbyte): stäng rent.
            avbrytStangning();
            skrivAuto(null);
            sjalvVik(false);
            synkPrick();
            return;
        }
        if (oppenVal === '0' && chattEl.open) sjalvVik(false);
        synkPrick();
    };
    chattEl.addEventListener('toggle', () => {
        if (!chattEl.open && arLast()) { chattEl.dataset.tyst = '1'; chattEl.open = true; return; }  // låst: inget fäller ihop den
        const egetVal = !chattEl.dataset.tyst;  // data-minns tar bort flaggan efter oss
        if (!chattEl.dataset.minns) delete chattEl.dataset.tyst;  // Personalingången: ingen data-minns
        try {
            if (egetVal) lager.setItem(OPPEN_KEY, chattEl.open ? '1' : '0');
            if (chattEl.open) lager.removeItem(NYTT_KEY);
        } catch (_) {}
        if (egetVal) {
            avbrytStangning();
            skrivAuto(null);
            if (!chattEl.open) {
                const st = lasStangda();
                for (const [id, j] of Object.entries(lasJobb())) if (j && j.status === 'pagar') st.add(id);
                for (const id of lokalaAktiva) st.add(id);
                const p = lasPagar(); if (p && p.id) st.add('chat:' + p.id);
                skrivStangda(st);
            }
        }
        synkPrick();
    });
    // Spara frågan i textfältet så att den finns kvar vid omladdning och sidbyte under hela inloggningen.
    const fragaFalt = document.getElementById('chatt-fraga');
    if (fragaFalt) {
        try { fragaFalt.value = lager.getItem(FRAGA_KEY) || ''; } catch (_) {}
        fragaFalt.addEventListener('input', () => { try { lager.setItem(FRAGA_KEY, fragaFalt.value); } catch (_) {} });
    }
    let tanker = null, liveEl = null, tid = null, stegText = null, stegTimer = null, svarTimer = null, jobbTimer = null;
    let aktivStromId = null, navigerar = false;
    window.addEventListener('pagehide', () => { navigerar = true; });
    window.addEventListener('beforeunload', () => { navigerar = true; });
    const RELOAD_KEY = KEY + '-ladda-om';
    const farLaddaOm = jobbIds => {
        try {
            const nu = Date.now();
            const nyckel = location.pathname + '|' + (jobbIds || []).slice().sort().join(',');
            const forra = JSON.parse(sessionStorage.getItem(RELOAD_KEY) || 'null');
            if (forra && (nu - forra.ts) < 15000 && (forra.nyckel === nyckel || (nu - forra.ts) < 3000)) {
                return false;
            }
            sessionStorage.setItem(RELOAD_KEY, JSON.stringify({nyckel, ts: nu}));
        } catch (_) {}
        return true;
    };
    const laddaOmUtanKlart = () => {
        const u = new URL(location.href); u.searchParams.delete('klart');
        if (u.pathname + u.search === location.pathname + location.search) location.reload();
        else location.replace(u.toString());
    };
    const sammaSida = url => {
        if (!url || !url.startsWith('/') || url.startsWith('//')) return false;
        const p = url.split('?')[0].split('#')[0];
        return p === location.pathname;
    };
    const postNyckel = t => t.typ === 'status'
        ? ('s:' + (t.jobbId || ''))
        : (t.roll + ':' + (t.roll === 'user' ? (t.text || '') : (t.html || '')));
    const statusLika = (a, b) => !!(a && b &&
        (a.status || '') === (b.status || '') &&
        (a.text || '') === (b.text || '') &&
        (a.koNotis || '') === (b.koNotis || '') &&
        (a.url || '') === (b.url || '') &&
        (a.lankText || '') === (b.lankText || '') &&
        !!a.visaKnapp === !!b.visaKnapp);
    const statusAtgarder = new Map();  // lokala Försök igen-callbacks per jobbId (OF9, sparas inte i storage)
    const uppdateraStatusNod = (d, t) => {
        d.className = 'chatt-svar chatt-status chatt-status-' + (t.status || 'klar');
        if (t.jobbId) d.dataset.jobbId = t.jobbId;
        let p = d.querySelector(':scope > p.chatt-status-text');
        if (!p) {
            p = document.createElement('p');
            p.className = 'chatt-status-text';
            d.prepend(p);
        }
        const nyText = t.text || '';
        if (p.textContent !== nyText) p.textContent = nyText;
        let ko = d.querySelector(':scope > p.chatt-status-meta');
        if (t.koNotis) {
            if (!ko) {
                ko = document.createElement('p');
                ko.className = 'chatt-status-meta';
                p.after(ko);
            }
            if (ko.textContent !== t.koNotis) ko.textContent = t.koNotis;
        } else if (ko) {
            ko.remove();
        }
        let ind = d.querySelector(':scope > .chatt-status-visir');
        if (t.status === 'pagar') {
            // Rör aldrig ett befintligt .chatt-status-visir så att CSS-animationen fortsätter utan hopp.
            if (!ind) {
                ind = byggAuroraVisir('chatt-status-visir');
                (ko || p).after(ind);
            }
        } else if (ind) {
            ind.remove();
        }
        const forsokFn = (t.status === 'fel' && t.jobbId) ? statusAtgarder.get(t.jobbId) : null;
        const atgTyp = forsokFn ? 'forsok'
            : (t.visaKnapp && sammaSida(t.url)) ? 'knapp'
            : (t.url && t.url.startsWith('/') && !t.url.startsWith('//') && !sammaSida(t.url)) ? ('lank:' + t.url + ':' + (t.lankText || '')) : '';
        let rad = d.querySelector(':scope > p.chatt-status-atgard');
        if (!atgTyp) {
            if (rad) rad.remove();
        } else if (!rad || rad.dataset.atg !== atgTyp) {
            if (rad) rad.remove();
            rad = document.createElement('p');
            rad.className = 'chatt-status-atgard';
            rad.dataset.atg = atgTyp;
            if (atgTyp === 'forsok') {
                const b = document.createElement('button');
                b.type = 'button'; b.className = 'sekundar liten'; b.textContent = 'Försök igen';
                b.addEventListener('click', () => {
                    const fn = statusAtgarder.get(t.jobbId);
                    if (typeof fn === 'function') fn();
                });
                rad.append(b);
            } else if (atgTyp === 'knapp') {
                rad.append('Du har ändrat i fälten. Spara först om du vill behålla det. ');
                const b = document.createElement('button');
                b.type = 'button'; b.className = 'sekundar liten'; b.textContent = 'Visa förslagen';
                b.addEventListener('click', laddaOmUtanKlart);
                rad.append(b);
            } else {
                const a = document.createElement('a');
                a.href = t.url;
                a.textContent = 'Öppna ' + (t.lankText || 'sidan');
                rad.append(a);
            }
            d.append(rad);
        }
        return d;
    };
    const byggStatusNod = t => uppdateraStatusNod(document.createElement('div'), t);
    const visa = () => {
        // Behåll befintliga noder (särskilt pågående visir och tanker) i DOM så deras animationer aldrig startar om.
        const ankar = (liveEl && liveEl.parentNode === logg) ? liveEl
            : ((tanker && tanker.parentNode === logg) ? tanker : null);
        const hist = las();
        let cur = logg.firstElementChild, andrat = false;
        for (let idx = 0; idx < hist.length; idx++) {
            const t = hist[idx], key = postNyckel(t);
            let match = cur;
            while (match && match !== liveEl && match !== tanker && match.dataset.nyckel !== key) {
                match = match.nextElementSibling;
            }
            if (match && match !== liveEl && match !== tanker && match.dataset.nyckel === key) {
                while (cur && cur !== match) {
                    const nasta = cur.nextElementSibling;
                    cur.remove();
                    cur = nasta;
                }
                if (t.typ === 'status') uppdateraStatusNod(cur, t);
                cur.dataset.i = idx;
                cur = cur.nextElementSibling;
            } else {
                let d;
                if (t.typ === 'status') {
                    d = byggStatusNod(t);
                } else {
                    d = document.createElement('div');
                    d.className = t.roll === 'user' ? 'chatt-fraga' : 'chatt-svar';
                    if (t.roll === 'user') d.textContent = t.text; else d.innerHTML = t.html;
                }
                d.dataset.nyckel = key;
                d.dataset.i = idx;
                logg.insertBefore(d, cur && cur !== liveEl && cur !== tanker ? cur : ankar);
                andrat = true;
            }
        }
        while (cur && cur !== liveEl && cur !== tanker) {
            const nasta = cur.nextElementSibling;
            cur.remove();
            cur = nasta;
        }
        if (andrat) {
            // Visa början av det senaste svaret (med frågan ovanför), inte slutet. Långa svar läses uppifrån.
            const svar = logg.lastElementChild, fraga = svar?.previousElementSibling;
            const topp = fraga && fraga.classList.contains('chatt-fraga') ? fraga : svar;
            if (topp) logg.scrollTop += topp.getBoundingClientRect().top - logg.getBoundingClientRect().top - 8;
        }
        synkPrick();
    };
    // nytt: något personen ska få veta (ett jobb startar, byter steg, blir klart eller misslyckas). Panelen säger
    // till (G51), och ett klart jobb eller ett fel ger pricken tills personen har sett det.
    const sattStatus = (jobbId, falt, nytt = false) => {
        const hist = las();
        const idx = hist.findIndex(t => t.typ === 'status' && t.jobbId === jobbId);
        const ny = Object.assign({}, idx >= 0 ? hist[idx] : {roll: 'assistant', fast: true, typ: 'status', jobbId}, falt);
        const bef = [...logg.children].find(n => n.dataset?.jobbId === jobbId);
        const sag = () => {
            if (!nytt) return;
            if (ny.status === 'pagar') {
                vidArbeteStart(jobbId);
            } else {
                if (!chattEl.open) markeraNytt();
                vidArbeteSlut(jobbId);
            }
        };
        if (idx >= 0 && statusLika(hist[idx], ny)) {
            if (!bef) visa();
            else { uppdateraStatusNod(bef, ny); synkPrick(); }
            sag();
            return;
        }
        if (idx >= 0 && hist[idx].status === 'pagar' && ny.status === 'pagar') {
            hist[idx] = ny;
            skriv(hist);
            if (bef) { uppdateraStatusNod(bef, ny); synkPrick(); }
            else visa();
        } else {
            if (idx >= 0) hist.splice(idx, 1);
            hist.push(ny);  // flytta ny eller avslutad bubbla längst ner så man direkt ser vad som hänt
            skriv(hist);
            visa();
        }
        sag();
    };
    const kontrolleraJobb = async () => {
        const jobb = lasJobb();
        const aktiva = Object.keys(jobb).filter(k => jobb[k] && jobb[k].status === 'pagar');
        if (!aktiva.length) {
            clearInterval(jobbTimer); jobbTimer = null;
            synkPrick();
            return;
        }
        try {
            const r = await fetch('/api/ai/aktivitet?bevaka=' + encodeURIComponent(aktiva.join(',')), {credentials: 'same-origin'});
            if (!r.ok) {
                if (r.status === 401 || r.status === 403) { clearInterval(jobbTimer); jobbTimer = null; }
                return;
            }
            const data = await r.json();
            const nyJobb = lasJobb();
            const hittade = new Set();
            const laddaOmJobb = [], klara = [], andringar = [];
            for (const j of (data.jobb || [])) {
                hittade.add(j.id);
                const fore = nyJobb[j.id];
                const koNotis = (j.status === 'pagar' && data.ko_steg && !(j.text || '').includes(data.ko_steg))
                    ? ('Pågår på servern just nu: ' + data.ko_steg + '.') : '';
                if (j.status === 'pagar') {
                    const stegBytt = fore && fore.steg === 1 && j.steg === 2;
                    nyJobb[j.id] = (fore && fore.passiv) ? {...j, passiv: true} : j;
                    andringar.push([j.id, {status: 'pagar', text: j.text, url: j.url, lankText: j.lank_text, koNotis, visaKnapp: false}, stegBytt]);
                    if (stegBytt && sammaSida(j.url)) {
                        const f = j.form ? document.querySelector('form#' + j.form) : null;
                        if (!f || !f.dataset.andrad) laddaOmJobb.push(j.id);
                    }
                } else {
                    delete nyJobb[j.id];
                    klara.push(j);
                    let visaKnapp = false;
                    if (j.status === 'klar' && sammaSida(j.url)) {
                        const f = j.form ? document.querySelector('form#' + j.form) : null;
                        if (f && f.dataset.andrad) visaKnapp = true;
                        else laddaOmJobb.push(j.id);
                    }
                    andringar.push([j.id, {
                        status: j.status || 'klar',
                        text: j.text,
                        url: j.url,
                        lankText: j.lank_text,
                        koNotis: '',
                        visaKnapp,
                    }, true]);
                }
            }
            for (const id of aktiva) if (!hittade.has(id)) delete nyJobb[id];
            if (JSON.stringify(nyJobb) !== JSON.stringify(jobb)) skrivJobb(nyJobb);
            for (const [id, falt, nytt] of andringar) sattStatus(id, falt, nytt);
            if (!Object.values(nyJobb).some(j => j && j.status === 'pagar')) {
                clearInterval(jobbTimer); jobbTimer = null;
            }
            if (!klara.length && lasAuto()?.lage === 'jobbar' && !harOppnandeArbete()) fallIhop();
            synkPrick();
            const laddasOm = laddaOmJobb.length && !navigerar && farLaddaOm(laddaOmJobb);
            const sist = klara[klara.length - 1];
            if (sist && laddasOm && sist.status !== 'fel') kvitto(sist.text);
            if (laddasOm) laddaOmUtanKlart();
        } catch (_) {}
    };
    const startaJobbPoll = () => {
        const jobb = lasJobb();
        const har = Object.values(jobb).some(j => j && j.status === 'pagar');
        if (!har) { clearInterval(jobbTimer); jobbTimer = null; synkPrick(); return; }
        synkPrick();
        if (!jobbTimer) jobbTimer = setInterval(kontrolleraJobb, 3000);
    };
    const aiChatt = {
        starta(cfg) {
            if (!cfg || !cfg.id) return;
            statusAtgarder.delete(cfg.id);
            lokalaAktiva.add(cfg.id);
            rensaStangtJobb(cfg.id);
            sattStatus(cfg.id, {
                status: 'pagar',
                text: cfg.text || 'Jag arbetar med det nu — vänta en stund…',
                url: cfg.url || '',
                lankText: cfg.lank_text || cfg.lankText || '',
                koNotis: '',
                visaKnapp: false,
            }, true);
        },
        klar(id, text, opts = {}) {
            if (!id) return;
            statusAtgarder.delete(id);
            lokalaAktiva.delete(id);
            const nyJobb = lasJobb(); if (nyJobb[id]) { delete nyJobb[id]; skrivJobb(nyJobb); }
            sattStatus(id, {
                status: 'klar',
                text: text || 'Klart!',
                url: opts.url || '',
                lankText: opts.lankText || opts.lank_text || '',
                koNotis: '',
                visaKnapp: !!opts.visaKnapp,
            }, true);
            startaJobbPoll();
        },
        fel(id, text, opts = {}) {
            if (!id) return;
            if (typeof opts.forsokIgen === 'function') statusAtgarder.set(id, opts.forsokIgen);
            else statusAtgarder.delete(id);
            lokalaAktiva.delete(id);
            const nyJobb = lasJobb(); if (nyJobb[id]) { delete nyJobb[id]; skrivJobb(nyJobb); }
            sattStatus(id, {
                status: 'fel',
                text: text || 'Något gick fel. Försök gärna igen.',
                url: opts.url || '',
                lankText: opts.lankText || opts.lank_text || '',
                koNotis: '',
                visaKnapp: false,
            }, true);
            startaJobbPoll();
        },
        bevaka(lista, nyssStartad = false) {
            if (!Array.isArray(lista) || !lista.length) return;
            const jobb = lasJobb();
            let andrat = false;
            const andringar = [];
            for (const j of lista) {
                if (!j || !j.id) continue;
                if (j.status === 'pagar') {
                    // Säg till om ett jobb som personen just startade, och om ett nytt jobb som inte är passivt.
                    const sag = nyssStartad || (!j.passiv && !jobb[j.id]);
                    if (nyssStartad) rensaStangtJobb(j.id);
                    jobb[j.id] = j;
                    andrat = true;
                    andringar.push([j.id, {
                        status: 'pagar', text: j.text, url: j.url, lankText: j.lank_text, koNotis: '', visaKnapp: false
                    }, sag]);
                } else if (j.status === 'av') {
                    // Samla alla "AI är inte igång"-notiser i en enda bubbla så att bläddring mellan handlingar
                    // inte skapar dubbletter eller öppnar chatten av sig själv.
                    const avId = 'ai:av';
                    const finns = las().some(t => t.typ === 'status' && t.jobbId === avId && t.status === 'av');
                    if (nyssStartad || !finns) {
                        sattStatus(avId, {status: 'av', text: j.text, url: j.url, lankText: j.lank_text}, nyssStartad);
                    }
                } else if (j.status === 'fel' && nyssStartad) {
                    andringar.push([j.id, {status: 'fel', text: j.text, url: j.url, lankText: j.lank_text}, true]);
                }
            }
            if (andrat) skrivJobb(jobb);
            for (const [id, falt, nytt] of andringar) sattStatus(id, falt, nytt);
            startaJobbPoll();
        },
        skannaSida(rot = document) {
            const samlade = [];
            rot.querySelectorAll('[data-ai-jobb]').forEach(el => {
                try {
                    const d = JSON.parse(el.dataset.aiJobb || '[]');
                    if (Array.isArray(d)) samlade.push(...d);
                    else if (d && d.id) samlade.push(d);
                } catch (_) {}
            });
            if (samlade.length) aiChatt.bevaka(samlade, false);
        },
    };
    window.diariumAiChatt = aiChatt;
    // Medan AI:n tänker: frågan syns direkt (redan sparad i historiken) och visiret visar att arbetet pågår.
    const folj = id => {
        clearInterval(stegTimer);
        stegTimer = setInterval(async () => {
            try {
                const r = await fetch(STEG_URL + '?id=' + encodeURIComponent(id));
                const t = r.ok ? (await r.json()).text : '';
                if (t && stegText) { stegText.className = 'tanker-text'; stegText.textContent = t; }
            } catch (_) {}
        }, 2000);
    };
    // Säker live-rendering av strömmad markdown som rena DOM-noder (createElement/textContent, aldrig innerHTML).
    // Samma struktur och AI-markering som det färdiga svaret så att texten aldrig flimrar eller hoppar vid klar
    // (beslut av användaren 2026-12-03, docs/plan/2026-11-14_chatt_strom.md).
    const byggInline = (rot, text, strommar) => {
        let s = text;
        if (strommar) {
            // Dölj ofullständig avslutande länk eller markör medan nästa token är på väg.
            s = s.replace(/\[([^\]]+)\]\([^)\s]*$/, '$1');
            s = s.replace(/(?:^|\s)(?:\*\*|\*|`)$/, m => m.replace(/[\*`]+$/, ''));
        }
        const re = /`([^`\n]+)`|\[([^\]]+)\]\(([^)\s]+)\)|\*\*([^*\n]+)\*\*|\*([^*\n]+)\*/g;
        let sist = 0, m;
        while ((m = re.exec(s)) !== null) {
            if (m.index > sist) rot.append(document.createTextNode(s.slice(sist, m.index)));
            if (m[1] !== undefined) {
                const c = document.createElement('code'); c.textContent = m[1]; rot.append(c);
            } else if (m[2] !== undefined) {
                const url = m[3];
                // Bara sidor i diariet: "/\\evil.example" läses av webbläsaren som en annan webbplats (pass 03).
                if (url.startsWith('/') && !url.startsWith('//') && !url.includes('\\')) {
                    const a = document.createElement('a'); a.href = url; a.textContent = m[2]; rot.append(a);
                } else {
                    rot.append(document.createTextNode(m[2]));
                }
            } else if (m[4] !== undefined) {
                const st = document.createElement('strong');
                byggInline(st, m[4], false);
                rot.append(st);
            } else if (m[5] !== undefined) {
                const em = document.createElement('em');
                byggInline(em, m[5], false);
                rot.append(em);
            }
            sist = re.lastIndex;
        }
        const rest = s.slice(sist);
        if (!rest) return;
        if (strommar) {
            // Öppnad men ännu inte avslutad **fet**, *kursiv* eller `kod` längst bak i strömmen.
            let mm;
            if ((mm = rest.match(/^([\s\S]*?)\*\*([^*\n]+)$/))) {
                if (mm[1]) rot.append(document.createTextNode(mm[1]));
                const st = document.createElement('strong'); st.textContent = mm[2]; rot.append(st);
                return;
            }
            if ((mm = rest.match(/^([\s\S]*?)`([^`\n]+)$/))) {
                if (mm[1]) rot.append(document.createTextNode(mm[1]));
                const c = document.createElement('code'); c.textContent = mm[2]; rot.append(c);
                return;
            }
            if ((mm = rest.match(/^([\s\S]*?)(^|[\s(])\*([^*\s][^*\n]*)$/))) {
                if (mm[1] + mm[2]) rot.append(document.createTextNode(mm[1] + mm[2]));
                const em = document.createElement('em'); em.textContent = mm[3]; rot.append(em);
                return;
            }
        }
        rot.append(document.createTextNode(rest));
    };
    const renderaChattMarkdown = (raw, strommar = true) => {
        const frag = document.createDocumentFragment();
        const rader = String(raw || '').replace(/\r\n?/g, '\n').split('\n');
        let i = 0;
        const arTabellStart = idx => rader[idx].includes('|') && idx + 1 < rader.length && /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$/.test(rader[idx + 1]);
        const arBlockStart = idx => /^(?:```|#{1,4}\s+|>\s?|[-*•]\s+|\d+\.\s+|\s*(?:---+|\*\*\*+|___+)\s*$)/.test(rader[idx]) || arTabellStart(idx);
        while (i < rader.length) {
            const rad = rader[i];
            if (!rad.trim()) { i++; continue; }
            // Horisontell linje (---, ***, ___)
            if (/^\s*(?:---+|\*\*\*+|___+)\s*$/.test(rad)) {
                frag.append(document.createElement('hr')); i++; continue;
            }
            // Markdown-tabell (| kol | kol | följd av |---|---|)
            if (arTabellStart(i)) {
                const dela = r => r.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim());
                const tbl = document.createElement('table');
                const thead = document.createElement('thead'), trH = document.createElement('tr');
                for (const cell of dela(rad)) { const th = document.createElement('th'); byggInline(th, cell, false); trH.append(th); }
                thead.append(trH); tbl.append(thead);
                const tbody = document.createElement('tbody');
                i += 2;
                while (i < rader.length && rader[i].includes('|') && rader[i].trim()) {
                    const tr = document.createElement('tr');
                    for (const cell of dela(rader[i])) {
                        const td = document.createElement('td');
                        byggInline(td, cell, strommar && i === rader.length - 1);
                        tr.append(td);
                    }
                    tbody.append(tr); i++;
                }
                tbl.append(tbody); frag.append(tbl); continue;
            }
            // Kodblock ```
            if (rad.trimStart().startsWith('```')) {
                i++;
                const kod = [];
                while (i < rader.length && !rader[i].trimStart().startsWith('```')) { kod.push(rader[i]); i++; }
                if (i < rader.length) i++;
                const pre = document.createElement('pre'), code = document.createElement('code');
                code.textContent = kod.join('\n');
                pre.append(code); frag.append(pre);
                continue;
            }
            // Rubrik
            const rub = rad.match(/^(#{1,4})\s+(.+)$/);
            if (rub) {
                const h = document.createElement('h' + Math.min(4, Math.max(2, rub[1].length)));
                byggInline(h, rub[2], strommar && i === rader.length - 1);
                frag.append(h); i++; continue;
            }
            // Citatblock
            if (/^>\s?/.test(rad)) {
                const bq = document.createElement('blockquote'), p = document.createElement('p');
                let forsta = true;
                while (i < rader.length && /^>\s?/.test(rader[i])) {
                    if (!forsta) p.append(document.createElement('br'));
                    byggInline(p, rader[i].replace(/^>\s?/, ''), strommar && i === rader.length - 1);
                    forsta = false; i++;
                }
                bq.append(p); frag.append(bq); continue;
            }
            // Punktlista
            if (/^[-*•]\s+/.test(rad)) {
                const ul = document.createElement('ul');
                while (i < rader.length && /^[-*•]\s+/.test(rader[i])) {
                    const li = document.createElement('li');
                    byggInline(li, rader[i].replace(/^[-*•]\s+/, ''), strommar && i === rader.length - 1);
                    ul.append(li); i++;
                }
                frag.append(ul); continue;
            }
            // Numrerad lista
            if (/^\d+\.\s+/.test(rad)) {
                const ol = document.createElement('ol');
                while (i < rader.length && /^\d+\.\s+/.test(rader[i])) {
                    const li = document.createElement('li');
                    byggInline(li, rader[i].replace(/^\d+\.\s+/, ''), strommar && i === rader.length - 1);
                    ol.append(li); i++;
                }
                frag.append(ol); continue;
            }
            // Dölj ensam påbörjad listmarkör längst bak medan den strömmas ("-" eller "*").
            if (strommar && i === rader.length - 1 && /^[-*•#]{1,4}\s*$/.test(rad.trim())) { i++; continue; }
            // Stycke (med <br> vid enkla radbrytningar, som serverns nl2br)
            const p = document.createElement('p');
            let forsta = true;
            while (i < rader.length && rader[i].trim() && !arBlockStart(i)) {
                if (strommar && i === rader.length - 1 && /^[-*•#]{1,4}\s*$/.test(rader[i].trim())) { i++; break; }
                if (!forsta) p.append(document.createElement('br'));
                byggInline(p, rader[i], strommar && i === rader.length - 1);
                forsta = false; i++;
            }
            if (p.childNodes.length) frag.append(p);
        }
        return frag;
    };
    const skapaLiveNod = () => {
        const el = document.createElement('div');
        el.className = 'chatt-svar chatt-strom';
        el.setAttribute('aria-busy', 'true');
        const inre = document.createElement('div');
        inre.className = 'chatt-svar-inre';
        const mark = document.createElement('p');
        mark.className = 'ai-markering';
        mark.textContent = 'AI-svar – kontrollera källan';
        const textBox = document.createElement('div');
        textBox.className = 'chatt-strom-text';
        inre.append(mark, textBox);
        el.append(inre);
        return el;
    };
    const uppdateraLive = (text, strommar = true) => {
        if (!text || !text.trim()) {
            liveEl?.remove(); liveEl = null;
            if (tanker) tanker.hidden = false;
            return;
        }
        if (!liveEl) {
            liveEl = skapaLiveNod();
            if (tanker && tanker.parentNode === logg) logg.insertBefore(liveEl, tanker);
            else logg.append(liveEl);
        }
        if (tanker) tanker.hidden = true;
        const box = liveEl.querySelector('.chatt-strom-text');
        if (box) box.replaceChildren(renderaChattMarkdown(text, strommar));
    };
    const visaTanker = (initialSteg = '', initialText = '') => {
        clearTimeout(tid);
        tanker?.remove(); liveEl?.remove(); liveEl = null;
        tanker = document.createElement('div');
        tanker.className = 'chatt-tanker'; tanker.setAttribute('role', 'status');
        const visir = byggAuroraVisir('visir');
        const text = document.createElement('span');
        text.className = initialSteg ? 'tanker-text' : 'visually-hidden';
        text.textContent = initialSteg || 'Tänker';
        stegText = text;
        tanker.append(visir, text);
        logg.append(tanker);
        if (initialText && initialText.trim()) uppdateraLive(initialText, true);
        logg.scrollTop = logg.scrollHeight;
        // Efter 10 s: en kort förklaring. Den försvinner med visiret när svaret kommer.
        tid = setTimeout(() => {
            if (!text || text.className === 'tanker-text') return;  // steget visas redan
            text.className = 'tanker-text';
            text.textContent = 'AI:n letar i diariet och i lagtexterna. En svår fråga kan ta en stund.';
            logg.scrollTop = logg.scrollHeight;
        }, 10000);
        if (knapp) { knapp.disabled = true; knapp.classList.add('upptagen'); knapp.setAttribute('aria-busy', 'true'); }
        synkPrick();
    };
    const klar = () => {
        clearTimeout(tid); clearInterval(stegTimer); clearInterval(svarTimer);
        stegTimer = null; svarTimer = null; aktivStromId = null;
        tanker?.remove(); tanker = null; liveEl?.remove(); liveEl = null; stegText = null;
        if (knapp) { knapp.disabled = false; knapp.classList.remove('upptagen'); knapp.removeAttribute('aria-busy'); }
        synkPrick();
    };
    const slutaPagaende = (stegId, html, gaVidare = true) => {
        // Läs svaret i ett eget dokument: inget i det laddas eller körs här (security, 2026-11-14).
        const tmp = new DOMParser().parseFromString(html, 'text/html').body;
        tmp.querySelector('.ai-markering')?.remove();
        const svarText = tmp.textContent.trim();
        const hist = las();
        const redan = hist.some(t => t.roll === 'assistant' && t.forId === stegId);
        let nyPost = null;
        if (!redan) {
            for (const t of hist) if (t.pendingId === stegId) delete t.pendingId;
            nyPost = {roll: 'assistant', text: svarText, html, forId: stegId};
            hist.push(nyPost);
            skriv(hist);
        }
        const ner = logg.scrollHeight - logg.scrollTop - logg.clientHeight < 80;
        // Byt ut den pågående live-bubblan på plats så svaret aldrig försvinner eller hoppar när det blir klart.
        let byttPaPlats = false;
        if (nyPost && liveEl && liveEl.parentNode === logg) {
            const nod = liveEl;
            liveEl = null;
            nod.className = 'chatt-svar';
            nod.removeAttribute('aria-busy');
            nod.innerHTML = html;
            nod.dataset.nyckel = postNyckel(nyPost);
            nod.dataset.i = hist.length - 1;
            byttPaPlats = true;
        }
        if (lasPagar()?.id === stegId) skrivPagar(null);
        klar();
        visa();
        vidArbeteSlut('chat:' + stegId);
        if (byttPaPlats && ner) logg.scrollTop = logg.scrollHeight;
        if (!gaVidare) return;
        // Chatten visar träffarna i sidans lista, inte i chatten. Chatten öppnas igen på den nya sidan.
        const dit = tmp.querySelector('[data-visa]')?.dataset.visa;
        if (dit && dit.startsWith('/') && !dit.startsWith('//')) {
            const [ditVag, ditHash] = dit.split('#');
            if (ditVag === location.pathname + location.search && ditHash) {
                const mal = document.getElementById(ditHash);
                if (mal) {
                    for (let p = mal; p; p = p.parentElement) if (p.tagName === 'DETAILS') p.open = true;
                    rulla(mal, 'start');
                }
                if (location.hash !== '#' + ditHash) history.replaceState(null, '', dit);
                return;
            }
            if (dit !== location.pathname + location.search + location.hash) {
                sessionStorage.setItem(KEY + '-oppen', '1');
                location.assign(dit);
                return;
            }
        }
        if (tmp.querySelector('[data-ladda-om]')) {
            sessionStorage.setItem(KEY + '-oppen', '1');
            location.reload();
        }
    };
    const sparaFel = (stegId, msg) => {
        const hist = las();
        for (const t of hist) if (t.pendingId === stegId) delete t.pendingId;
        const p = document.createElement('p');
        p.className = 'fel'; p.setAttribute('role', 'alert'); p.textContent = msg;
        hist.push({roll: 'assistant', text: msg, html: p.outerHTML, fast: true, forId: stegId});
        skriv(hist);
        if (lasPagar()?.id === stegId) skrivPagar(null);
        klar();
        visa();
        vidArbeteSlut('chat:' + stegId);
    };
    const aterupptaPagaende = () => {
        const p = lasPagar();
        if (!p || !p.id) {
            if (svarTimer) { klar(); visa(); }
            return;
        }
        if (aktivStromId === p.id) return;
        const hist = las();
        if (hist.some(t => t.roll === 'assistant' && t.forId === p.id)) {
            skrivPagar(null);
            klar();
            visa();
            return;
        }
        if (!hist.some(t => t.roll === 'user' && (t.pendingId === p.id || t.text === p.fraga))) {
            hist.push({roll: 'user', text: p.fraga, pendingId: p.id});
            skriv(hist);
            visa();
        }
        if (!tanker) visaTanker(p.steg || '', p.text || '');
        const hamta = async () => {
            const cur = lasPagar();
            if (!cur || cur.id !== p.id) { klar(); visa(); return; }
            try {
                const r = await fetch(STEG_URL + '?id=' + encodeURIComponent(p.id) + '&svar=1');
                if (!r.ok) return;
                const d = await r.json();
                if (d.status === 'klar' && d.html) {
                    slutaPagaende(p.id, d.html, false);
                } else if (d.status === 'fel') {
                    sparaFel(p.id, d.detail || 'Något gick fel. Försök igen.');
                } else if (d.status === 'saknas') {
                    const h2 = las();
                    for (const t of h2) if (t.pendingId === p.id) delete t.pendingId;
                    skriv(h2);
                    skrivPagar(null);
                    klar();
                    visa();
                } else if (d.status === 'pagar') {
                    if (d.steg && stegText) { stegText.className = 'tanker-text'; stegText.textContent = d.steg; }
                    if (d.text) {
                        const ner = logg.scrollHeight - logg.scrollTop - logg.clientHeight < 80;
                        uppdateraLive(d.text, true);
                        if (ner) logg.scrollTop = logg.scrollHeight;
                    } else if (liveEl) {
                        uppdateraLive('', true);
                    }
                    skrivPagar({...cur, steg: d.steg || cur.steg || '', text: d.text || ''});
                }
            } catch (_) {}
        };
        clearInterval(svarTimer);
        hamta();
        svarTimer = setInterval(hamta, 800);
    };
    synkLas();
    visa();
    if (form) aterupptaPagaende();
    aiChatt.skannaSida();
    synkOppen();
    startaJobbPoll();
    if (Object.values(lasJobb()).some(j => j && j.status === 'pagar')) kontrolleraJobb();
    document.body.addEventListener('htmx:afterSwap', e => aiChatt.skannaSida(e.detail?.elt || document));
    // Återställ ur lagret även vid bakåt/framåt (bfcache) så samtalet aldrig visar en gammal, tom vy.
    window.addEventListener('pageshow', () => {
        navigerar = false;
        synkLas();
        if (fragaFalt) { try { const v = lager.getItem(FRAGA_KEY) || ''; if (fragaFalt.value !== v) fragaFalt.value = v; } catch (_) {} }
        visa();
        if (form) aterupptaPagaende();
        aiChatt.skannaSida();
        synkOppen();
        startaJobbPoll();
    });
    // En annan flik har skrivit i samtalet: visa det här också.
    window.addEventListener('storage', e => {
        if (e.key === LOGG) visa();
        else if (e.key === PAGAR_KEY && form) aterupptaPagaende();
        else if (e.key === JOBB_KEY) { startaJobbPoll(); synkOppen(); }
        else if (e.key === FRAGA_KEY && fragaFalt) { try { const v = lager.getItem(FRAGA_KEY) || ''; if (fragaFalt.value !== v) fragaFalt.value = v; } catch (_) {} }
        else if (e.key === OPPEN_KEY || e.key === AUTO_KEY || e.key === LAS_KEY || e.key === STANGDA_KEY) { synkLas(); synkOppen(); }
    });
    if (sessionStorage.getItem(KEY + '-oppen')) {
        sessionStorage.removeItem(KEY + '-oppen');
        avbrytStangning();
        skrivAuto(null);
        if (chattEl) { chattEl.open = true; try { lager.setItem(OPPEN_KEY, '1'); } catch (_) {} }
        logg.scrollTop = logg.scrollHeight;
        synkPrick();
    }
    // Strömmen från /api/chat: steg, text, nollstall, klar och fel (plan docs/plan/2026-11-14_chatt_strom.md).
    // Texten renderas löpande via säkra DOM-noder på requestAnimationFrame (noll flimmer, ingen rå markdown).
    // När svaret är klart byter serverns färdiga, säkra HTML ut samma bubbla på plats.
    const lasStrom = async (r, stegId) => {
        clearInterval(stegTimer); stegTimer = null;  // SSE ger steg direkt: ingen extra poll behövs
        const lasare = r.body.getReader(), avkod = new TextDecoder();
        let buf = '', svar = null, sparatText = '', rafId = 0, sistSkriv = 0;
        const nara = () => logg.scrollHeight - logg.scrollTop - logg.clientHeight < 80;
        const rita = () => {
            rafId = 0;
            if (!sparatText.trim()) return;
            const ner = nara();
            uppdateraLive(sparatText, true);
            if (ner) logg.scrollTop = logg.scrollHeight;
        };
        const hantera = (typ, data) => {
            if (typ === 'steg' && stegText && data) {
                stegText.className = 'tanker-text'; stegText.textContent = data;
                const p = lasPagar(); if (p && p.id === stegId) skrivPagar({...p, steg: data});
            } else if (typ === 'text' && data) {
                sparatText += data;
                if (!rafId) rafId = requestAnimationFrame(rita);
                const nu = Date.now();
                if (nu - sistSkriv > 400) {
                    sistSkriv = nu;
                    const p = lasPagar(); if (p && p.id === stegId) skrivPagar({...p, text: sparatText});
                }
            } else if (typ === 'nollstall') {
                if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
                liveEl?.remove(); liveEl = null;
                if (tanker) tanker.hidden = false;
                sparatText = '';
                sistSkriv = Date.now();
                const p = lasPagar(); if (p && p.id === stegId) skrivPagar({...p, text: ''});
            } else if (typ === 'klar') {
                if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
                svar = data.html;
            } else if (typ === 'fel') throw new Error(data.detail || 'Något gick fel.');
        };
        try {
            for (;;) {
                const {done, value} = await lasare.read();
                buf += avkod.decode(value || new Uint8Array(), {stream: !done});
                let i;
                while ((i = buf.indexOf('\n\n')) >= 0) {
                    const block = buf.slice(0, i); buf = buf.slice(i + 2);
                    let typ = null, data = '';
                    for (const rad of block.split('\n')) {
                        if (rad.startsWith('event: ')) typ = rad.slice(7);
                        else if (rad.startsWith('data: ')) data += rad.slice(6);
                    }
                    if (typ) hantera(typ, data ? JSON.parse(data) : null);
                }
                if (done) break;
            }
        } catch (err) {
            if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
            liveEl?.remove(); liveEl = null;
            throw err;
        } finally {
            if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
        }
        if (svar === null) {
            liveEl?.remove(); liveEl = null;
            throw new Error('Svaret kom inte fram. Försök igen.');
        }
        return svar;
    };
    // Personalingången (G54): fälten i formuläret på sidan, med namn och etikett men aldrig innehållet, så att AI:n kan
    // föreslå en text i ett av dem (fyll_i_falt).
    const faltPaSidan = () => [...document.querySelectorAll('form textarea[name], form input[name]')]
        .filter(el => !el.closest('#chatt') && !el.disabled && !el.readOnly && el.getClientRects().length
            && (el.tagName === 'TEXTAREA' || ['text', 'date', 'time', 'number'].includes(el.type)))
        .slice(0, 30)
        .map(el => ({namn: el.name, etikett: (el.labels?.[0]?.textContent || el.getAttribute('aria-label') || '').trim().slice(0, 120)}));
    if (form) form.addEventListener('submit', async e => {
        e.preventDefault();
        const fraga = form.fraga.value.trim();
        if (!fraga) return;
        const hist = las(), fd = new FormData();
        fd.append('fraga', fraga);
        fd.append('historik', JSON.stringify(hist.filter(t => !t.fast && !t.pendingId).map(t => ({roll: t.roll, text: t.text}))));
        fd.append('sida', location.pathname + location.search);
        const stegId = window.crypto?.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2);
        fd.append('steg', stegId);
        if (portenId) fd.append('falt', JSON.stringify(faltPaSidan()));
        const m = document.cookie.match(/(?:^|; )csrf=([^;]+)/);
        // Spara frågan och pågående-status direkt i webbläsaren så inget försvinner om personen klickar vidare.
        hist.push({roll: 'user', text: fraga, pendingId: stegId});
        skriv(hist);
        skrivPagar({id: stegId, fraga, steg: '', text: ''});
        aktivStromId = stegId;
        form.fraga.value = '';
        try { lager.removeItem(FRAGA_KEY); } catch (_) {}
        visa();
        visaTanker();
        folj(stegId);
        try {
            // Svaret strömmas (användaren 2026-11-14): bara svarstexten, aldrig modellens tankar (servern tar bort dem).
            const r = await fetch(form.getAttribute('action') || '/api/chat', {method: 'POST', body: fd,
                headers: Object.assign({'Accept': 'text/event-stream'}, m ? {'X-CSRF': m[1]} : {})});
            if (!r.ok) {
                let d = 'Något gick fel (' + r.status + ').';
                try { d = (await r.json()).detail || d; } catch (_) {}
                throw new Error(d);
            }
            const strom = (r.headers.get('content-type') || '').startsWith('text/event-stream');
            const html = strom ? await lasStrom(r, stegId) : await r.text();
            slutaPagaende(stegId, html, true);
            return;
        } catch (err) {
            if (navigerar) return;  // sidbyte pågår: nästa sida återupptar PAGAR_KEY och hämtar svaret
            const msg = err instanceof TypeError ? 'Ingen kontakt med servern. Försök igen.' : err.message;
            sparaFel(stegId, msg);
            return;
        }
    });
    // Frågor med Ja och Nej från chatten. Inget görs förrän personen klickar Ja.
    const spara = (svar, text) => {
        const div = svar.closest('.chatt-svar'), hist = las(), t = hist[+div.dataset.i];
        const p = document.createElement('p'); p.className = 'chatt-klar'; p.textContent = text;
        svar.replaceWith(p);
        if (t) { t.html = div.innerHTML; div.dataset.nyckel = postNyckel(t); skriv(hist); }
    };
    logg.addEventListener('click', e => {
        const nej = e.target.closest('.chatt-nej');
        if (nej) spara(nej.closest('form'), 'Du svarade nej. Inget har ändrats.');
    });
    logg.addEventListener('submit', async e => {
        // Personalingången: Ja skriver förslaget i fältet på sidan. Inget skickas; personen läser och skickar själv.
        const fy = e.target.closest('form.chatt-fyll');
        if (fy) {
            e.preventDefault();
            const el = [...document.querySelectorAll('form [name]')].find(x => x.name === fy.dataset.falt && !x.closest('#chatt'));
            if (!el) { spara(fy, 'Fältet finns inte på den här sidan. Inget är ifyllt.'); return; }
            el.value = fy.querySelector('.chatt-fyll-text')?.textContent || '';
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.dispatchEvent(new Event('change', {bubbles: true}));
            spara(fy, 'Klart. Texten står i fältet. Läs den och skicka formuläret själv.');
            rulla(el, 'center');
            return;
        }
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
            // Samma fråga kan stå två gånger i samtalet (användaren 2026-11-02): den är gjord nu, också där.
            const lika = g => g.getAttribute('action') === f.getAttribute('action') &&
                new URLSearchParams(new FormData(g)).toString() === new URLSearchParams(new FormData(f)).toString();
            [...logg.querySelectorAll('form.chatt-bekrafta')].filter(g => g !== f && lika(g)).forEach(g => spara(g, 'Klart. Det är redan gjort.'));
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
    if (form && form.fraga) form.fraga.addEventListener('keydown', e => {
        if (e.key !== 'Enter' || e.shiftKey) return;
        e.preventDefault();
        if (!komponerar(e)) form.requestSubmit();
    });
    document.getElementById('chatt-rensa')?.addEventListener('click', () => {
        lager.removeItem(LOGG);
        skrivPagar(null);
        klar();
        visa();
    });
    // En ?-ikon svarar här (GD2, användarens idé 2026-12-22): den färdiga texten visas direkt, utan AI. Den följer med som
    // historik, så att AI:n vet vad personen läste när hen frågar vidare. Samma ikon en gång till stänger chatten igen
    // om det var ikonen som öppnade den. Anropas av hjalp.js.
    if (form) {
        let oppnadAv = null;
        window.diariumForklara = (ikonen, namn, kropp) => {
            if (chattEl.open && oppnadAv === ikonen && !arLast()) { oppnadAv = null; chattEl.open = false; return; }
            const div = kropp.cloneNode(true), hist = las(), fraga = '? ' + namn;
            div.querySelectorAll('[id]').forEach(e => e.removeAttribute('id'));
            div.querySelectorAll('.hjalp-fraga').forEach(e => e.remove());
            if (hist.length < 2 || hist[hist.length - 2].text !== fraga || hist[hist.length - 2].roll !== 'user') {
                hist.push({roll: 'user', text: fraga});
                hist.push({roll: 'assistant', text: div.textContent.replace(/\s+/g, ' ').trim(), html: div.innerHTML});
                skriv(hist); visa();
            }
            if (!chattEl.open) { oppnadAv = ikonen; chattEl.open = true; }
            behallOppen();
            document.getElementById('chatt-fraga').placeholder = 'Undrar du något mer om det här?';
        };
    }
    // Hjälp med den här sidan: fast text från servern, ingen AI. Följer inte med som historik till AI:n.
    document.getElementById('chatt-sidhjalp')?.addEventListener('click', async () => {
        const r = await fetch('/api/sidhjalp?' + new URLSearchParams({sida: location.pathname + location.search}));
        if (!r.ok) return;
        const s = (await r.json()).sida, div = document.createElement('div'), p = document.createElement('p');
        if (s && s.fas) {
            const chip = document.createElement('span');
            chip.className = 'fas fas-' + s.fas; chip.textContent = s.fas_namn || '';
            p.append(chip, ' ', s.text || '');
        } else {
            p.textContent = (s && s.text) || 'Det finns ingen fast sidhjälp för den här sidan än. Skriv din fråga här nedanför.';
        }
        const tips = document.createElement('p');
        tips.className = 'chatt-tips'; tips.textContent = 'Skriv en fråga om du undrar något mer.';
        div.append(p, tips);
        const hist = las();
        hist.push({roll: 'user', text: 'Hjälp med den här sidan', fast: true});
        hist.push({roll: 'assistant', text: div.textContent, html: div.innerHTML, fast: true});
        skriv(hist); visa();
    });
})();

// Beslut: rita en egen maskningsruta på en sida. Koordinaterna blir PDF-punkter i formuläret Maska mer, som
// då visar "Ritad ruta på sida N" i stället för textfältet. Papperskorgen tar bort den ritade rutan.
(() => {
    document.querySelectorAll('figure.sidram[data-w]').forEach(fig => {
        // Mejlet och varje bilaga har en egen yta med ett eget formulär. I det öppna diariet är det en article.
        const art = fig.closest('.granska-yta, article'), form = art && art.querySelector('.maska-form');
        if (!form) return;
        fig.classList.add('ritbar');
        fig.querySelector('img')?.setAttribute('draggable', 'false');
        const f = form.elements, text = f.text, ritad = form.querySelector('.maska-ritad');
        let start = null, ruta = null;
        const pos = e => { const r = fig.getBoundingClientRect();
            return {x: Math.min(100, Math.max(0, (e.clientX - r.left) / r.width * 100)),
                    y: Math.min(100, Math.max(0, (e.clientY - r.top) / r.height * 100))}; };
        const bort = () => { art.querySelectorAll('.maskruta.ritad').forEach(d => d.remove()); };
        const textlage = () => {
            bort();
            ['sida', 'x0', 'y0', 'x1', 'y1'].forEach(n => { f[n].value = ''; });
            ritad.hidden = true; text.hidden = false;
        };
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
            const w = parseFloat(fig.dataset.w), h = parseFloat(fig.dataset.h);
            f.sida.value = fig.dataset.sida;
            f.x0.value = (x0 * w / 100).toFixed(1); f.x1.value = (x1 * w / 100).toFixed(1);
            f.y0.value = (y0 * h / 100).toFixed(1); f.y1.value = (y1 * h / 100).toFixed(1);
            text.value = ''; text.hidden = true;
            if (text.dataset.felId) rensaFalt(text);
            form.querySelectorAll('.fel[data-vid-falt]').forEach(r => r.remove());
            ritad.querySelector('.maska-sida').textContent = parseInt(fig.dataset.sida, 10) + 1;
            ritad.hidden = false;
            const mer = form.closest('details.maska-mer'); if (mer) mer.open = true;  // Maska mer är hopfälld
            fig.dispatchEvent(new Event('ruta-ritad', {bubbles: true}));
            rulla(form, 'nearest');
            f.lagrum.focus({preventScroll: true});
        });
        fig.addEventListener('pointercancel', () => { if (!start) return; start = null; bort(); });
        ritad.querySelector('button').addEventListener('click', () => { textlage(); text.focus(); });
    });
})();

// En ritad ruta eller en text som inte är sparad är inte maskad. Då går det inte att godkänna kopian i det öppna diariet
// eller att fatta beslutet.
document.body.addEventListener('htmx:confirm', e => {
    const yta = e.detail.elt.matches('#oppet-godkann, form.beslut') && e.detail.elt.closest('#oppet-kopia, .beslut-arende');
    if (!yta) return;
    const form = [...yta.querySelectorAll('.maska-form')].find(f => f.elements.x0.value || f.elements.text.value.trim());
    if (!form) return;
    e.preventDefault();
    for (let d = form.closest('details'); d; d = d.parentElement.closest('details')) d.open = true;
    meddela('Maskningen är inte sparad. Spara den eller ta bort den först.', 'fel');
    rulla(form, 'center');
    form.querySelector('button[type=submit]:not(.maska-ritad *)').focus({preventScroll: true});
});


// Skapa: dra in filer, visa listan med valda filer, och göm "Hur kom de in?" för det skolan har skrivit.
// Listan kan ändras innan filerna registreras: nya filer läggs till, och papperskorgen tar bort en fil
// (fel hittat av användaren 2026-09-27: två protokoll med olika datum gick inte att dela upp).
(function () {
    var ruta = document.getElementById("slapp"), inp = document.getElementById("skapa-filer");
    if (!ruta || !inp) return;
    var lista = document.getElementById("skapa-fillista");
    var valda = [];
    var PAPPERSKORG = '<svg class="ikon-svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.9" ' +
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M4 7h16"/><path d="M10 11v6"/>' +
        '<path d="M14 11v6"/><path d="M6 7l1 12.2A2 2 0 0 0 9 21h6a2 2 0 0 0 2-1.8L18 7"/><path d="M9 7V4.5A1.5 1.5 0 0 1 10.5 3h3A1.5 1.5 0 0 1 15 4.5V7"/></svg>';
    function nyckel(f) { return f.name + "|" + f.size + "|" + f.lastModified; }
    function satt() {
        var dt = new DataTransfer();
        valda.forEach(function (f) { dt.items.add(f); });
        inp.files = dt.files;
        var fn = inp.parentElement && inp.parentElement.querySelector(".filval-namn");
        if (fn) fn.textContent = valda.length ? valda.map(function (f) { return f.name; }).join(", ") : "Ingen fil vald";
    }
    function lagg(filer) {
        var finns = {};
        valda.forEach(function (f) { finns[nyckel(f)] = 1; });
        Array.prototype.forEach.call(filer, function (f) { if (!finns[nyckel(f)]) { valda.push(f); finns[nyckel(f)] = 1; } });
        satt(); visa();
    }
    function uppdateraFilVarning(files, mal) {
        if (!mal) return;
        mal.textContent = "";
        var okanda = [];
        Array.prototype.forEach.call(files || [], function (f) {
            var m = (f.name || "").toLowerCase().match(/(\.[a-z0-9]+)$/);
            var ext = m ? m[1] : "";
            if ([".msg", ".heic", ".heif", ".zip", ".pages", ".numbers", ".key"].indexOf(ext) >= 0) {
                okanda.push(f.name + " (" + ext + ")");
            }
        });
        if (!okanda.length) return;
        var p = document.createElement("p");
        p.className = "notis varning";
        p.setAttribute("role", "status");
        p.textContent = "Observera för " + okanda.join(", ") + ": Outlook-mejl (.msg) och iPhone-bilder (.heic) kan inte läsas automatiskt. Spara mejlet som .eml eller PDF och bilden som JPG/PNG om du vill att texten ska gå att läsa direkt — annars granskar registratorn filen manuellt.";
        mal.appendChild(p);
    }
    var liFilVarning = document.getElementById("skapa-filvarning");
    function visa() {
        lista.textContent = "";
        valda.forEach(function (f, i) {
            var li = document.createElement("li"), s = document.createElement("small"), namn = document.createElement("span");
            namn.textContent = f.name + " ";
            s.textContent = "(" + (f.size < 1e6 ? Math.max(1, Math.round(f.size / 1e3)) + " kB" : (f.size / 1e6).toFixed(1).replace(".", ",") + " MB") + ")";
            namn.appendChild(s);
            var bort = document.createElement("button");
            bort.type = "button"; bort.className = "ikonknapp tabort";
            bort.setAttribute("aria-label", "Ta bort " + f.name + " ur listan"); bort.title = "Ta bort " + f.name + " ur listan";
            bort.innerHTML = PAPPERSKORG;
            bort.addEventListener("click", function () {
                valda.splice(i, 1); satt(); visa();
                if (klagomalAi && !valda.length) {
                    if (aiKontroll) aiKontroll.abort();
                    if (aiStatus) aiStatus.hidden = true;
                }
                (lista.querySelector("button") || inp).focus();
            });
            li.appendChild(namn); li.appendChild(bort); lista.appendChild(li);
        });
        uppdateraFilVarning(valda, liFilVarning);
    }
    // Klagomål till huvudman: när filer släpps eller väljs analyserar det lokala AI-stödet dem och fyller i förslag.
    var klForm = inp.form, klagomalAi = klForm && klForm.dataset ? klForm.dataset.klagomalAi : "";
    var aiStatus = document.getElementById("klagomal-ai-status"),
        aiText = document.getElementById("klagomal-ai-text"),
        aiKnapp = document.getElementById("klagomal-ai-knapp");
    var aiFalt = klagomalAi ? {
        rubrik: klForm.querySelector('[name="rubrik"]'),
        omrade: klForm.querySelector('[name="omrade"]'),
        kanal: klForm.querySelector('[name="kanal"]'),
        inkom_at: klForm.querySelector('[name="inkom_at"]'),
        vad: klForm.querySelector('[name="vad"]'),
        kontakt: klForm.querySelector('[name="kontakt"]')
    } : null;
    var aiKontroll = null;
    if (aiFalt) {
        Object.keys(aiFalt).forEach(function (k) {
            var el = aiFalt[k];
            if (!el) return;
            ["input", "change"].forEach(function (ev) {
                el.addEventListener(ev, function () {
                    if (!el.dataset.aiSatter) el.dataset.andradAv = "person";
                });
            });
        });
    }
    function fyllFalt(el, varde, skrivOver) {
        if (!el || !varde) return;
        if (!skrivOver && el.dataset.andradAv === "person" && el.value && el.value.trim()) return;
        el.dataset.aiSatter = "1";
        el.value = varde;
        el.dataset.andradAv = "ai";
        el.dispatchEvent(new Event("input", { bubbles: true }));
        el.dispatchEvent(new Event("change", { bubbles: true }));
        delete el.dataset.aiSatter;
    }
    function lasKlagomalTextfalt(pa) {
        ["rubrik", "vad", "kontakt"].forEach(function (k) {
            var el = aiFalt && aiFalt[k];
            if (!el) return;
            el.readOnly = !!pa;
            if (pa) el.setAttribute("aria-busy", "true"); else el.removeAttribute("aria-busy");
        });
    }
    function analyseraKlagomal(skrivOver) {
        if (!klagomalAi || !valda.length) return;
        if (aiKontroll) aiKontroll.abort();
        aiKontroll = typeof AbortController !== "undefined" ? new AbortController() : null;
        lasKlagomalTextfalt(true);
        var chatt = window.diariumAiChatt;
        var jid = "klagomal-analysera";
        if (chatt) {
            chatt.starta({
                id: jid, tid: "kort",
                text: "Jag läser filerna du lade till och föreslår uppgifter i formuläret. Jag låser textfälten en kort stund medan jag arbetar — vänta några sekunder…"
            });
            if (aiStatus) aiStatus.hidden = true;
        } else {
            if (aiStatus) { aiStatus.hidden = false; aiStatus.classList.add("pagar"); }
            if (aiText) aiText.textContent = "AI-stödet läser filerna och föreslår uppgifter…";
        }
        if (aiKnapp) { aiKnapp.hidden = true; aiKnapp.disabled = true; }
        var fd = new FormData();
        valda.forEach(function (f) { fd.append("filer", f); });
        var m = document.cookie.match(/(?:^|;\s*)csrf=([^;]+)/);
        var hdrs = m ? { "X-CSRF": decodeURIComponent(m[1]) } : {};
        fetch(klagomalAi, { method: "POST", body: fd, headers: hdrs, credentials: "same-origin",
                            signal: aiKontroll ? aiKontroll.signal : undefined })
            .then(function (r) {
                return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, data: d }; });
            })
            .then(function (res) {
                lasKlagomalTextfalt(false);
                if (aiStatus) aiStatus.classList.remove("pagar");
                if (!res.ok) {
                    var felMsg = (res.data && res.data.detail) || "Kunde inte läsa filerna. Fälten är upplåsta igen — fyll i dem själv.";
                    if (chatt) {
                        chatt.fel(jid, felMsg);
                        if (aiStatus) aiStatus.hidden = false;
                        if (aiText) aiText.textContent = "";
                    } else if (aiText) {
                        aiText.textContent = felMsg;
                    }
                    if (aiKnapp) { aiKnapp.hidden = false; aiKnapp.disabled = false; }
                    return;
                }
                var forslag = (res.data && res.data.forslag) || {};
                Object.keys(aiFalt).forEach(function (k) { fyllFalt(aiFalt[k], forslag[k], skrivOver); });
                var klarMsg = (res.data && res.data.meddelande) || "Klart! Jag har fyllt i förslag utifrån filerna och låst upp textfälten. Kontrollera och ändra det som inte stämmer.";
                if (chatt) {
                    chatt.klar(jid, klarMsg);
                    if (aiStatus) aiStatus.hidden = false;
                    if (aiText) aiText.textContent = "";
                } else if (aiText) {
                    aiText.textContent = klarMsg;
                }
                if (aiKnapp) { aiKnapp.hidden = false; aiKnapp.disabled = false; }
            })
            .catch(function (err) {
                lasKlagomalTextfalt(false);
                if (err && err.name === "AbortError") return;
                if (aiStatus) aiStatus.classList.remove("pagar");
                var felMsg = "Jag fick inget svar just nu. Fälten är upplåsta igen — fyll i själv eller försök igen.";
                if (chatt) {
                    chatt.fel(jid, felMsg);
                    if (aiStatus) aiStatus.hidden = false;
                    if (aiText) aiText.textContent = "";
                } else if (aiText) {
                    aiText.textContent = felMsg;
                }
                if (aiKnapp) { aiKnapp.hidden = false; aiKnapp.disabled = false; }
            });
    }
    if (aiKnapp) aiKnapp.addEventListener("click", function () { analyseraKlagomal(true); });
    ["dragenter", "dragover"].forEach(function (t) {
        ruta.addEventListener(t, function (e) { e.preventDefault(); ruta.classList.add("over"); });
    });
    ["dragleave", "drop"].forEach(function (t) {
        ruta.addEventListener(t, function () { ruta.classList.remove("over"); });
    });
    ruta.addEventListener("drop", function (e) {
        e.preventDefault();
        if (e.dataTransfer && e.dataTransfer.files.length) {
            lagg(e.dataTransfer.files);
            analyseraKlagomal(false);
        }
    });
    var rad = document.getElementById("skapa-kanal-rad"), kanal = document.getElementById("skapa-kanal");
    // Är alla filer mejl (.eml, .msg) väljer vi E-post. Annars väljer personen själv (fältet är obligatoriskt).
    function gissaKanal() {
        var f = Array.prototype.slice.call(inp.files || []);
        if (kanal && !kanal.dataset.valdAv && f.length && f.every(function (x) { return /\.(eml|msg)$/i.test(x.name); })) {
            kanal.value = "MEJL";
        }
    }
    if (kanal) kanal.addEventListener("change", function () { kanal.dataset.valdAv = "person"; });
    // Filväljaren ger bara de filer man valde nu: lägg dem till dem som redan finns i listan.
    inp.addEventListener("change", function () {
        var nya = Array.prototype.slice.call(inp.files || []);
        satt();  // återställ listan först, sedan läggs de nya till
        lagg(nya); gissaKanal();
        if (nya.length) analyseraKlagomal(false);
    });
    ruta.addEventListener("drop", gissaKanal);
    document.querySelectorAll("input[name=riktning]").forEach(function (r) {
        r.addEventListener("change", function () {
            var egen = r.value === "UPPRATTAD" && r.checked;
            if (rad) rad.hidden = egen;
            if (kanal) kanal.required = !egen;
        });
    });
})();

// Skapa, steg 3: Lägg i ärendet går först när de valda handlingarna är granskade och godkända (en handling som
// inte ska med går att bocka ur).
document.addEventListener('change', e => {
    if (!e.target.matches || !e.target.matches('#nya-handlingar input[name=handling_ids]')) return;
    const valda = [...document.querySelectorAll('#nya-handlingar input[name=handling_ids]:checked')];
    const knapp = document.getElementById('ordna-knapp'), vanta = document.getElementById('ordna-vanta');
    const klar = valda.length > 0 && valda.every(v => v.dataset.granskad === '1');
    slappKnapp(knapp, !klar);
    if (vanta) vanta.hidden = klar;
});

// Skapa, steg 3: ett öppet ärende eller ett nytt, inte båda. Väljer man ett ärende töms rubriken, och tvärtom
// (annars vann rubriken tyst, till exempel när AI-stödet hade föreslagit ett nytt ärende).
document.addEventListener('change', e => {
    if (e.target.id === 'ordna-arende' && e.target.value) { const r = document.getElementById('ordna-rubrik'); if (r) r.value = ''; }
});
document.addEventListener('input', e => {
    if (e.target.id === 'ordna-rubrik' && e.target.value.trim()) { const s = document.getElementById('ordna-arende'); if (s) s.value = ''; }
});

// Öppna en <details> (inkl. överordnade hopfällda delar som #avancerat) som adressen pekar på, t.ex. /installningar#utseende.
(function () {
    function oppna() {
        var el = location.hash && document.getElementById(location.hash.slice(1));
        if (!el) return;
        var hittad = false;
        for (var p = el; p; p = p.parentElement) {
            if (p.tagName === "DETAILS") { p.open = true; hittad = true; }
        }
        if (hittad) rulla(el, 'start');
    }
    oppna();
    window.addEventListener("hashchange", oppna);
})();

// Klockslag på samma sätt: ett textfält tt:mm (alltid 24 timmar) med en klockknapp i fältet. Webbläsarens eget
// fält visade 02:00 AM med engelska inställningar och såg inte ut som de andra fälten (användaren 2026-11-03).
(() => {
    const tva = n => String(n).padStart(2, '0');
    const tolkaTid = (s) => {
        s = (s || '').trim();
        if (!s) return '';
        const m = s.match(/^(\d{1,2})(?:[:.]?(\d{2}))?$/);
        if (!m || +m[1] > 23 || +(m[2] || 0) > 59) return null;
        return tva(m[1]) + ':' + (m[2] || '00');
    };
    const byggTid = (nat) => {
        if (nat.dataset.datumKlar) return;
        nat.dataset.datumKlar = '1';
        const text = document.createElement('input');
        text.type = 'text';
        text.inputMode = 'numeric';
        text.autocomplete = 'off';
        text.className = 'datum-text tid-text';
        text.placeholder = 'tt:mm';
        text.title = 'Skriv klockslaget som tt:mm, till exempel 02:00, eller välj med klockan.';
        if (nat.id) { text.id = nat.id; nat.id = nat.id + '-iso'; }
        if (nat.required) { text.required = true; nat.required = false; }
        for (const a of ['aria-describedby', 'aria-invalid', 'aria-label']) {
            if (nat.hasAttribute(a)) { text.setAttribute(a, nat.getAttribute(a)); nat.removeAttribute(a); }
        }
        text.value = nat.value ? nat.value.slice(0, 5) : '';
        const knapp = document.createElement('button');
        knapp.type = 'button';
        knapp.className = 'sekundar datum-kalender';
        knapp.innerHTML = '<svg class="ikon-svg" viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>';
        knapp.setAttribute('aria-label', 'Välj klockslag');
        const ram = document.createElement('span');
        ram.className = 'datum-ram tid-ram';
        nat.replaceWith(ram);
        nat.classList.add('datum-dold');
        nat.tabIndex = -1;
        nat.setAttribute('aria-hidden', 'true');
        ram.append(text, knapp, nat);
        const kontrollera = () => {
            const v = tolkaTid(text.value);
            if (v === null) { text.setCustomValidity('Skriv klockslaget som tt:mm, till exempel 02:00.'); return; }
            text.setCustomValidity('');
            nat.value = v;
        };
        text.addEventListener('input', kontrollera);
        const snygga = () => { kontrollera(); if (!text.validationMessage && nat.value) text.value = nat.value.slice(0, 5); };
        text.addEventListener('change', snygga);
        text.addEventListener('blur', snygga);
        nat.addEventListener('change', () => { text.value = nat.value.slice(0, 5); text.setCustomValidity(''); text.dispatchEvent(new Event('change', {bubbles: true})); });
        knapp.addEventListener('click', () => { try { nat.showPicker(); } catch (_) { text.focus(); } });
    };
    const alla = (rot) => {
        rot.querySelectorAll('input[type=time]').forEach(byggTid);
    };
    alla(document);
    document.body.addEventListener('htmx:afterSettle', e => alla(e.target));
})();


// Byt tema direkt när man klickar på en temaradio.
(() => {
    // Den nya stilmallen laddas först och ersätter sedan den gamla, så att sidan inte blinkar.
    function bytTema(href) {
        const gammal = document.getElementById("tema-css");
        if (!gammal) return;
        const ny = gammal.cloneNode();
        ny.href = href;
        ny.addEventListener("load", () => { gammal.remove(); ny.id = "tema-css"; });
        ny.removeAttribute("id");
        gammal.after(ny);
    }
    document.querySelectorAll("form[hx-post]").forEach(form => {
        const url = form.getAttribute("hx-post");
        if (url === "/api/konto/rorelse") {
            form.addEventListener("htmx:afterRequest", () => bytTema("/tema.css?v=" + Date.now()));
            return;
        }
        if (url !== "/api/installningar/tema" && url !== "/api/konto/tema") return;
        form.addEventListener("change", e => {
            if (!e.target || e.target.name !== "tema" || e.target.type !== "radio") return;
            const v = e.target.value;
            if (v === "" && url === "/api/konto/tema") {
                // "Följ systemtemat": vänta tills valet är sparat, sedan ger /tema.css systemets tema.
                form.addEventListener("htmx:afterRequest", () => bytTema("/tema.css?v=" + Date.now()), {once: true});
            } else {
                const eget = form.getAttribute("data-eget-tema");
                if (url === "/api/installningar/tema" && eget === "1") return;
                bytTema("/tema.css?tema=" + encodeURIComponent(v) + "&v=" + Date.now());
            }
        });
    });
})();

// Öppna <details> som adressen pekar på (till exempel #beslutsratt).
(() => {
    function oppnaDetails() {
        if (!location.hash) return;
        const el = document.getElementById(location.hash.slice(1));
        if (!el) return;
        const det = el.closest ? el.closest("details") : null;
        if (det && !det.open) det.open = true;
    }
    oppnaDetails();
    window.addEventListener("hashchange", oppnaDetails);
})();


// Chatten fälls ut och ihop mjukt. Den som vill ha mindre rörelse får ingen animation.
(() => {
    const d = document.getElementById('chatt');
    if (!d || !d.animate) return;
    const s = d.querySelector(':scope > summary');
    const lugn = window.matchMedia('(prefers-reduced-motion: reduce)');
    let pagar = false;
    s.addEventListener('click', e => {
        if (e.defaultPrevented || lugn.matches) return;
        e.preventDefault();
        if (pagar) return;
        pagar = true;
        const oppnas = !d.open;
        const fore = d.getBoundingClientRect();
        if (!oppnas) d.dataset.tyst = '1';  // mätning under stängning får inte spara OPPEN_KEY='1'
        d.open = !d.open;
        const efter = d.getBoundingClientRect();
        if (!oppnas) d.open = true;   // håll panelen öppen tills den har krympt
        d.classList.add('animerar');
        const inre = d.querySelector('.chatt-inre');
        const tid = 280, kurva = 'cubic-bezier(.2,.8,.2,1)';
        const a = d.animate([
            { width: fore.width + 'px', height: fore.height + 'px' },
            { width: efter.width + 'px', height: efter.height + 'px' }
        ], { duration: tid, easing: kurva });
        d._vik = a;
        if (inre) inre.animate([{ opacity: oppnas ? 0 : 1 }, { opacity: oppnas ? 1 : 0 }], { duration: tid, easing: 'ease' });
        a.oncancel = () => {
            d._vik = null;
            d.classList.remove('animerar');
            delete d.dataset.tyst;
            pagar = false;
        };
        a.onfinish = () => {
            d._vik = null;
            d.classList.remove('animerar');
            if (!oppnas) { delete d.dataset.tyst; d.open = false; }
            pagar = false;
            if (oppnas) { const t = document.getElementById('chatt-fraga'); if (t) t.focus({ preventScroll: true }); }
        };
    });
})();

// Kopiera text ur en ruta, till exempel en svarsmall.
// Knappen står still (texten byts inte, så att den inte ändrar storlek). Ett kvitto överst säger att det gick, och ett
// fel säger det när det inte gick (Modern Web Guidance: copy-button, 2026-11-14). Förut stod det "kopierad" ändå.
document.addEventListener('click', async (e) => {
    const k = e.target.closest('[data-kopiera]');
    if (!k) return;
    const ruta = document.getElementById(k.dataset.kopiera);
    if (!ruta) return;
    const falt = ruta.matches('input, textarea');
    const text = falt ? ruta.value : ruta.innerText.trim();
    // Utan säker anslutning (http) finns inte navigator.clipboard: då kastar anropet, och den gamla vägen prövas.
    const gammal = () => { if (!falt) return false; ruta.select(); return document.execCommand('copy'); };
    try { await navigator.clipboard.writeText(text); }
    catch {
        if (!gammal()) { meddela(falt ? 'Det gick inte att kopiera. Texten är markerad: tryck Ctrl+C.'
                                      : 'Det gick inte att kopiera. Markera texten och kopiera den själv.', 'fel'); return; }
    }
    meddela(k.dataset.kopierat || 'Klart. Texten är kopierad.', 'ok');
});

// Svaret med länk: texten följer valet av hur många gånger länken fungerar.
document.addEventListener("change", function (e) {
    if (!e.target.matches || !e.target.matches("#max-antal")) return;
    var t = document.getElementById("svar-text");
    var ord = {"1": "en gång", "2": "två gånger", "3": "tre gånger"}[e.target.value];
    if (t && ord) t.value = t.value.replace(/fungerar (en gång|två gånger|tre gånger)/, "fungerar " + ord);
});


// P4-IMP-03: Filtrera Typ av handling (#f-typ) efter vald Process (#f-process) på handlingssidan.
(() => {
    const proc = document.getElementById('f-process');
    const typ = document.getElementById('f-typ');
    if (!proc || !typ) return;
    const grupper = Array.from(typ.querySelectorAll('optgroup')).map(g => ({
        el: g,
        kod: (g.getAttribute('label') || '').trim().split(/\s+/)[0] || '',
    }));
    if (!grupper.length) return;
    const filtrera = (rensaOmAnnan) => {
        const vald = (proc.value || '').trim();
        const nuOpt = typ.selectedOptions && typ.selectedOptions[0];
        const nuVal = typ.value;
        grupper.forEach(({ el }) => { if (el.parentNode === typ) typ.removeChild(el); });
        let hittad = !nuVal;
        grupper.forEach(({ el, kod }) => {
            if (!vald || kod === vald) {
                typ.appendChild(el);
                if (nuVal && Array.from(el.querySelectorAll('option')).some(o => o.value === nuVal)) hittad = true;
            }
        });
        if (hittad && nuVal) {
            if (nuOpt && typ.contains(nuOpt)) nuOpt.selected = true;
            else typ.value = nuVal;
        } else if (rensaOmAnnan && !hittad) {
            typ.value = '';
        }
    };
    filtrera(false);
    proc.addEventListener('change', () => filtrera(true));
})();


// Formulär som redan är sparade (ärendets uppgifter, en granskad handling): Spara går att klicka först när man har
// ändrat något, och raden bredvid säger om allt är sparat (fel hittat av användaren 2026-09-28: Spara utan ändring
// gav "Inget ändrades", och det var oklart om något hade sparats).
(() => {
    const lage = (form, andrat) => {
        form.dataset.formAndrat = andrat ? '1' : '';
        const knapp = form.querySelector('button[type=submit]');
        const rad = form.querySelector('.sparlage');
        slappKnapp(knapp, !andrat || form.dataset.sekretessLast === '1');
        if (rad) rad.textContent = andrat ? 'Inte sparat än.' : 'Allt är sparat. Ändra något för att spara igen.';
    };
    // Jämför med hur formuläret såg ut från början: skriver man tillbaka samma värde är inget ändrat.
    const las = form => new URLSearchParams(new FormData(form)).toString();
    document.querySelectorAll('form[data-spara-vid-andring]').forEach(form => {
        const start = las(form);
        lage(form, false);
        const andrat = () => lage(form, las(form) !== start);
        form.addEventListener('input', andrat);
        form.addEventListener('change', andrat);
    });
})();


// Ett val som visar listan direkt (till exempel Status bland ärendena på Sök).
document.addEventListener('change', e => { if (e.target.matches && e.target.matches('[data-skicka-direkt]')) e.target.form.requestSubmit(); });


// En knapp som ska vara grå förblir grå (fel hittat av användaren 2026-09-28: Lägg i ärendet blev klickbar medan
// AI-stödet arbetade). htmx gör knappar grå under ett anrop och tar sedan bort disabled från dem, också från knappar
// som var grå från början. data-last betyder: grå tills sidans skript själv släpper den.
document.querySelectorAll('button[disabled]').forEach(b => { b.dataset.last = '1'; });
const lasKnappar = () => document.querySelectorAll('button[data-last]').forEach(b => { b.disabled = true; });
document.body.addEventListener('htmx:afterRequest', () => setTimeout(lasKnappar, 0));
document.body.addEventListener('htmx:afterSettle', () => setTimeout(lasKnappar, 0));
function slappKnapp(b, las) { if (!b) return; b.disabled = las; if (las) b.dataset.last = '1'; else delete b.dataset.last; }


// Handlingens formulär: kom ihåg vilka fält man själv har ändrat. Servern behöver veta det om AI-stödet fyller i
// förslag medan man arbetar: då sparas bara det man ändrade, och inget godkänns utan att man har sett förslagen.
(() => {
    const form = document.querySelector('form#uppgifter');
    const falt = form && form.querySelector('input[name=andrade]');
    if (!falt) return;
    const namn = new Set();
    const markera = e => { if (e.target.name && e.target.name !== 'andrade') { namn.add(e.target.name); falt.value = [...namn].join(','); } };
    form.addEventListener('input', markera);
    form.addEventListener('change', markera);
})();


// Sökfältet: krysset i fältet tömmer det. Då visas hela listan direkt, som om man hade sökt på inget
// (fel hittat av användaren 2026-09-28: ordet försvann men listan visade fortfarande träffarna).
document.addEventListener('search', e => {
    const f = e.target;
    if (f.matches && f.matches('input[type=search]') && !f.value && f.form && f.form.method.toLowerCase() === 'get') f.form.requestSubmit();
}, true);


// Sökformulär (GET): tomma fält följer inte med, så att adressen blir kort och läsbar (…/sok i stället för
// …/sok?q=&fran=&till=&…).
document.addEventListener('submit', e => {
    const f = e.target;
    if (!f.method || f.method.toLowerCase() !== 'get') return;
    [...f.elements].forEach(el => { if (el.name && !el.disabled && el.value === '' && el.type !== 'checkbox' && el.type !== 'radio') el.disabled = true; });
    setTimeout(() => [...f.elements].forEach(el => { if (el.disabled && el.value === '') el.disabled = false; }), 0);
});


// Beslutssidan: var och en av handlingarna kan öppnas och stängas var för sig.
// Vilka som är öppna sparas i sessionStorage så att de är öppna igen efter laddning.
(function () {
    var NYCKEL = "beslut-handlingar-oppna";
    function alla() { return Array.from(document.querySelectorAll("details.handling")); }
    function ladda() {
        try { return JSON.parse(sessionStorage.getItem(NYCKEL)) || []; } catch (e) { return []; }
    }
    function spara() {
        var oppna = [];
        alla().forEach(function (h) { if (h.open) oppna.push(h.id); });
        sessionStorage.setItem(NYCKEL, JSON.stringify(oppna));
    }
    document.addEventListener("toggle", function (e) {
        if (e.target.tagName === "DETAILS" && e.target.classList.contains("handling")) spara();
    }, true);
    function aterstall() {
        var oppna = ladda();
        if (!oppna.length) return;
        oppna.forEach(function (id) {
            var h = document.getElementById(id);
            if (h) h.open = true;
        });
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", aterstall); else aterstall();
    document.addEventListener("htmx:afterSettle", aterstall);
})();

// Inställningar: de sektioner som var öppna är öppna igen när sidan laddas om efter en åtgärd (nattestet 2026-10-03).
(() => {
    const sektioner = [...document.querySelectorAll('details.installning')];
    if (!sektioner.length) return;
    const NYCKEL = 'oppna-sektioner:' + location.pathname;
    const namn = d => d.querySelector('summary')?.textContent.trim() || '';
    const sparade = JSON.parse(sessionStorage.getItem(NYCKEL) || '[]');
    sektioner.forEach(d => {
        if (sparade.includes(namn(d))) d.open = true;
        d.addEventListener('toggle', () => sessionStorage.setItem(NYCKEL,
            JSON.stringify(sektioner.filter(x => x.open).map(namn))));
    });
})();

// Toppmenyn: ryms inte allt på en rad, får menyvalen en egen rad under märket i stället för att delas på flera rader.
(() => {
    const topp = document.querySelector('.topp-inre');
    if (!topp) return;
    const nav = topp.querySelector('.nav:not(.ikoner)');
    const uppdateraRull = () => {
        if (!nav) return;
        nav.classList.toggle('rullar-hoger', nav.scrollWidth - nav.clientWidth - nav.scrollLeft > 2);
    };
    const anpassa = () => {
        topp.classList.remove('tva-rader');
        topp.classList.toggle('tva-rader', topp.scrollWidth > topp.clientWidth);
        uppdateraRull();
    };
    anpassa();
    addEventListener('resize', anpassa);
    document.fonts?.ready.then(anpassa);
    nav?.addEventListener('scroll', uppdateraRull, {passive: true});
})();

// Fråga AI på mobil: knappen glider undan medan sidan rullas och kommer tillbaka ~0,7 s efter att rullningen har stannat, eller direkt
// längst ned. Aldrig när chatten är öppen eller har fokus. Själva rörelsen (och prefers-reduced-motion) finns i app.css (#chatt.gomd).
(() => {
    const d = document.getElementById('chatt');
    if (!d) return;
    const smal = window.matchMedia('(max-width: 640px)');
    let tid = 0, ram = 0;
    const visa = () => { clearTimeout(tid); tid = 0; d.classList.remove('gomd'); };
    const kolla = () => {
        ram = 0;
        if (!smal.matches || d.open || d.contains(document.activeElement)) return visa();
        const de = document.documentElement;
        if (window.scrollY + window.innerHeight >= de.scrollHeight - 2) return visa();   // längst ned: tillbaka direkt
        d.classList.add('gomd');
        clearTimeout(tid); tid = setTimeout(visa, 700);
    };
    window.addEventListener('scroll', () => { if (!ram && smal.matches) ram = requestAnimationFrame(kolla); }, { passive: true });
    d.addEventListener('toggle', visa);
    d.addEventListener('focusin', visa);
    smal.addEventListener('change', visa);
})();

// Sekretessen ändras av en människa: skriv varför, AI-stödet kontrollerar, sedan sparar man (användaren 2026-10-08).
(() => {
    const form = document.querySelector('form#uppgifter');
    const rad = document.getElementById('sekretess-kontroll-rad');
    if (!form || !rad) return;
    const svar = document.getElementById('sekretess-kontroll-svar');
    const knapp = document.getElementById('btn-sekretess-kontroll');
    const skal = document.getElementById('f-sekretess-skal');
    const las = () => [...form.querySelectorAll('[name=sekretess_lagrum]:checked, [name=sekretess_falt]:checked')]
        .map(b => b.name + '=' + b.value).sort().join();
    const start = las();
    // Spara-knapparna är låsta tills AI-stödet har kontrollerat ändringen (användaren 2026-10-20).
    let kontrollerad = false;
    // "Spara och godkänn" kan inte bara kontrollen: den är låst så länge ändringen inte är sparad.
    // Knappen i AI-svaret ("Spara ändringen") har kontroll-id:t och är den som gäller (användaren 2026-10-20).
    const lasSpara = () => {
        form.dataset.sekretessLast = !rad.hidden ? '1' : '';
        const sparLast = form.hasAttribute('data-spara-vid-andring') && form.dataset.formAndrat !== '1';
        form.querySelectorAll('button[type=submit]').forEach(b => {
            const bar = b.name !== 'sekretess_kontroll_id';
            const last = (!rad.hidden && (bar || !kontrollerad)) || (bar && sparLast);
            slappKnapp(b, last);
            // G34 (rita-U2): Spara ändringen finns först när AI-stödet har svarat.
            b.title = !rad.hidden && last ? (bar && kontrollerad ? 'Klicka Spara ändringen i AI-stödets svar först'
                : 'Låt AI-stödet kontrollera först') : '';
        });
    };
    form.addEventListener('change', e => {
        if (!/^sekretess_(lagrum|falt)$/.test(e.target.name || '')) return;
        rad.hidden = las() === start;
        // En kontroll gäller bara exakt de värden som kontrollerades.
        svar.hidden = true; svar.replaceChildren(); knapp.hidden = false; knapp.disabled = false;
        kontrollerad = false; lasSpara();
    });
    // Svaret visas vid formuläret, också om Ändra uppgifter har stängts medan AI-stödet arbetade (G34, rita-U2).
    const visaSvar = () => {
        svar.hidden = false;
        const ruta = form.closest('details');
        if (ruta) ruta.open = true;
        rulla(svar, 'nearest');
    };
    const kontrollera = async () => {
        if (!skal.value.trim()) {
            // Servern svarar "Skriv varför du ändrar sekretessen." (api.py), men förfrågan skickas inte med tom
            // anledning. Visa samma ord här i stället för att ingenting hände (hittat 2026-10-21).
            meddela('Skriv varför du ändrar sekretessen.', 'fel');
            skal.focus();
            return;
        }
        knapp.disabled = true;
        // Fältet låses medan AI:n kontrollerar, och Fråga AI berättar vad som pågår (beslut 2026-12-02).
        const yta = skal.closest('.formulera-falt');
        const klar = () => { if (yta) yta.classList.remove('arbetar'); skal.readOnly = false; skal.removeAttribute('aria-busy'); };
        if (yta) yta.classList.add('arbetar');
        skal.readOnly = true; skal.setAttribute('aria-busy', 'true');
        svar.hidden = true;
        svar.replaceChildren();
        const chatt = window.diariumAiChatt;
        const jid = 'sekretess-kontroll';
        if (chatt) {
            chatt.starta({
                id: jid, tid: 'kort',
                text: 'Jag låser anledningsfältet en kort stund medan jag kontrollerar din ändring av sekretessen — vänta några sekunder…'
            });
        }
        const m = document.cookie.match(/(?:^|; )csrf=([^;]+)/);
        try {
            const r = await fetch(form.getAttribute('hx-post') + '/sekretess-kontroll', {method: 'POST', body: new FormData(form),
                headers: Object.assign({'HX-Request': 'true'}, m ? {'X-CSRF': m[1]} : {})});
            if (!r.ok) {
                let d = 'Något gick fel (' + r.status + ').';
                try { d = (await r.json()).detail || d; } catch (_) {}
                throw new Error(d);
            }
            const htmlSvar = await r.text();
            svar.innerHTML = htmlSvar;
            klar(); visaSvar();
            knapp.hidden = true;
            kontrollerad = true; lasSpara();
            if (chatt) {
                const forsta = svar.querySelector('p')?.textContent?.trim() || 'Kontrollen är klar.';
                chatt.klar(jid, forsta + ' Svaret står under anledningen i formuläret. Klicka Spara ändringen där om du vill spara.');
            }
        } catch (err) {
            klar(); visaSvar();
            svar.replaceChildren();
            const felText = err.message || 'Något gick fel. Försök igen.';
            const p = document.createElement('p'); p.className = 'fel'; p.textContent = felText;
            svar.appendChild(p);
            if (chatt) chatt.fel(jid, 'Jag kunde inte kontrollera ändringen just nu: ' + felText + ' Felet står också under anledningen i formuläret. Fältet är upplåst igen.');
            knapp.disabled = false;
        }
    };
    knapp.addEventListener('click', kontrollera);
    // Ett skrivet skäl och tappat fokus = AI-stödet kontrollerar direkt (användaren 2026-10-20).
    skal.addEventListener('blur', () => { if (!rad.hidden && !knapp.hidden && skal.value.trim()) kontrollera(); });
    // Meddelandet om tom anledning försvinner när anledningen är skriven.
    skal.addEventListener('input', () => { if (skal.value.trim()) glomMeddelanden(); });
})();

// Utlämnande med förbehåll (10 kap. 14 § OSL, beslut av användaren 2026-12-03):
// hopfälld panel på /beslut/{id}, startfraser och rådgivande AI-kontroll kopplad till Fråga AI.
(() => {
    const krysser = document.querySelectorAll('input[data-forbehall-toggle]');
    if (!krysser.length) return;
    const mallTexter = new Set(
        [...document.querySelectorAll('button[data-forbehall-mall]')].map(b => b.dataset.forbehallMall || '')
    );

    krysser.forEach(cb => {
        const box = document.getElementById(cb.dataset.forbehallToggle);
        const bid = cb.dataset.begaranId;
        const form = cb.form;
        if (!box || !form) return;
        const motivering = document.getElementById('motivering' + bid);
        const sekSelect = document.getElementById('utlamning-sekretess' + bid);
        const formSelect = document.getElementById('utlamning-form' + bid);
        const synka = () => {
            const pa = cb.checked;
            box.hidden = !pa;
            box.querySelectorAll('[data-forbehall-krav]').forEach(el => {
                el.required = pa;
            });
            if (motivering) motivering.required = pa;
            if (pa) {
                if (sekSelect) sekSelect.value = '1';
                // F6: förbehåll kräver säker leverans med identitetskontroll – byt bort e-post/vanligt brev och visa valet.
                if (formSelect && (formSelect.value === 'EPOST' || formSelect.value === 'PAPPER')) {
                    formSelect.value = 'HAMTAS';
                    const det = formSelect.closest('details.utlamning-val');
                    if (det) det.open = true;
                }
                const avslag = form.querySelector('input[name=typ][value=AVSLAG]');
                if (avslag && avslag.checked) {
                    const harMask = form.querySelector('input[name=maskning_ids]:checked');
                    const mal = form.querySelector('input[name=typ][value=' + (harMask ? 'DELVIS_AVSLAG' : 'UTLAMNANDE') + ']');
                    if (mal) mal.checked = true;
                }
            }
        };
        cb.addEventListener('change', synka);
        // Byter beslutsfattaren till Helt avslag avmarkeras förbehållet automatiskt (F2).
        form.querySelectorAll('input[name=typ]').forEach(rad => {
            rad.addEventListener('change', () => {
                if (rad.checked && rad.value === 'AVSLAG' && cb.checked) {
                    cb.checked = false;
                    synka();
                }
            });
        });
        synka();
    });

    document.querySelectorAll('button[data-forbehall-mall]').forEach(btn => {
        btn.addEventListener('click', () => {
            const falt = document.getElementById(btn.dataset.target);
            if (!falt || falt.readOnly) return;
            const fras = btn.dataset.forbehallMall || '';
            const nu = falt.value.trim();
            if (!nu || mallTexter.has(nu)) {
                falt.value = fras;
            } else if (!nu.includes(fras)) {
                falt.value = nu + '\n\n' + fras;
            }
            falt.focus();
            falt.dispatchEvent(new Event('input', {bubbles: true}));
        });
    });

    document.querySelectorAll('button[data-forbehall-kontroll]').forEach(knapp => {
        knapp.addEventListener('click', async () => {
            const bid = knapp.dataset.forbehallId;
            const falt = document.getElementById('forbehall-' + bid);
            const lagrum = document.getElementById('forbehall-lagrum-' + bid);
            const motivering = document.getElementById('motivering' + bid);
            const svar = document.getElementById('forbehall-kontroll-svar-' + bid);
            if (!falt || !svar) return;
            if (!falt.value.trim()) {
                meddela('Skriv ett förbehåll först innan AI-stödet kontrollerar det.', 'fel');
                falt.focus();
                return;
            }
            knapp.disabled = true;
            const yta = falt.closest('.formulera-falt');
            const klar = () => {
                if (yta) yta.classList.remove('arbetar');
                falt.readOnly = false;
                falt.removeAttribute('aria-busy');
                knapp.disabled = false;
            };
            if (yta) yta.classList.add('arbetar');
            falt.readOnly = true;
            falt.setAttribute('aria-busy', 'true');
            svar.hidden = true;
            svar.replaceChildren();
            const chatt = window.diariumAiChatt;
            const jid = 'forbehall-kontroll-' + bid;
            if (chatt) {
                chatt.starta({
                    id: jid, tid: 'kort',
                    text: 'Jag låser förbehållsfältet en kort stund medan jag kontrollerar formuleringen mot 10 kap. 14 § OSL — vänta några sekunder…'
                });
            }
            const fd = new FormData();
            fd.append('forbehall', falt.value);
            if (lagrum && lagrum.value) fd.append('forbehall_lagrum', lagrum.value);
            if (motivering && motivering.value) fd.append('motivering', motivering.value);
            const m = document.cookie.match(/(?:^|; )csrf=([^;]+)/);
            try {
                const r = await fetch(knapp.dataset.forbehallKontroll, {
                    method: 'POST',
                    body: fd,
                    headers: Object.assign({'HX-Request': 'true'}, m ? {'X-CSRF': m[1]} : {})
                });
                if (!r.ok) {
                    let d = 'Något gick fel (' + r.status + ').';
                    try { d = (await r.json()).detail || d; } catch (_) {}
                    throw new Error(d);
                }
                const data = await r.json();
                klar();
                svar.className = 'forbehall-kontroll-svar notis ' + (data.ok ? 'info' : 'varning');
                const rubrik = document.createElement('p');
                const st = document.createElement('strong');
                st.textContent = data.ok
                    ? (data.ai_svarade ? 'AI-stödet: ser bra ut.' : 'Regelkontrollen: inga automatiska varningar.')
                    : 'Kontrollera formuleringen innan du beslutar.';
                rubrik.appendChild(st);
                svar.appendChild(rubrik);
                if (Array.isArray(data.varningar) && data.varningar.length) {
                    const ul = document.createElement('ul');
                    data.varningar.forEach(v => {
                        const li = document.createElement('li');
                        li.textContent = v;
                        ul.appendChild(li);
                    });
                    svar.appendChild(ul);
                }
                if (data.kommentar) {
                    const kp = document.createElement('p');
                    kp.textContent = data.kommentar;
                    svar.appendChild(kp);
                }
                if (data.forslag) {
                    const fp = document.createElement('p');
                    fp.className = 'forbehall-forslag';
                    const etikett = document.createElement('strong');
                    etikett.textContent = 'Förslag: ';
                    fp.appendChild(etikett);
                    fp.appendChild(document.createTextNode(data.forslag));
                    svar.appendChild(fp);
                    const anvand = document.createElement('button');
                    anvand.type = 'button';
                    anvand.className = 'sekundar liten';
                    anvand.textContent = 'Använd förslaget';
                    anvand.addEventListener('click', () => {
                        falt.value = data.forslag;
                        falt.focus();
                    });
                    svar.appendChild(anvand);
                }
                const fot = document.createElement('p');
                const sm = document.createElement('small');
                sm.textContent = 'Rådet ersätter inte din egen prövning – du bestämmer som beslutsfattare.';
                fot.appendChild(sm);
                svar.appendChild(fot);
                svar.hidden = false;
                if (chatt) {
                    const msg = data.ok
                        ? 'Kontrollen av förbehållet är klar och inga brister hittades. Fältet är upplåst igen.'
                        : 'Kontrollen av förbehållet hittade synpunkter att granska i formuläret. Fältet är upplåst igen.';
                    chatt.klar(jid, msg);
                }
            } catch (err) {
                klar();
                svar.className = 'forbehall-kontroll-svar notis fel';
                const p = document.createElement('p');
                p.textContent = err.message || 'Något gick fel. Försök igen.';
                svar.appendChild(p);
                svar.hidden = false;
                if (chatt) chatt.fel(jid, 'Jag kunde inte kontrollera förbehållet just nu: ' + (err.message || 'fel') + ' Fältet är upplåst igen.');
            }
        });
    });
})();

// Ingen sekretess: en ruta som visar att handlingen är prövad och inte har sekretess. Den skickas inte: inget lagrum
// valt betyder ingen sekretess. Kryssar man i den tas lagrum och Dölj bort, väljer man ett lagrum försvinner krysset.
(() => {
    const ingen = document.getElementById('ingen-sekretess');
    const form = ingen && ingen.form;
    if (!form) return;
    const lagrum = () => [...form.querySelectorAll('[name=sekretess_lagrum]')];
    const falt = () => [...form.querySelectorAll('[name=sekretess_falt]')];
    const harSekretess = () => lagrum().some(b => b.checked) || falt().some(b => b.checked);
    ingen.addEventListener('change', () => {
        if (!ingen.checked) { if (!harSekretess()) ingen.checked = true; return; }
        const valda = [...form.querySelectorAll('[name=sekretess_lagrum]:checked, [name=sekretess_falt]:checked')];
        valda.forEach(b => { b.checked = false; });
        valda.forEach(b => b.dispatchEvent(new Event('change', {bubbles: true})));
    });
    form.addEventListener('change', e => {
        if (e.target.name === 'sekretess_lagrum' || e.target.name === 'sekretess_falt') {
            ingen.checked = !harSekretess();
        }
    });
})();

// ?-förklaringar hanteras av den delade static/hjalp.js (laddas i både base.html och inloggningssidor).
window._vikStang = d => vik(d, false);

// Sökbar handling- och protokollväljare på IHP och styrdokument ([data-sok-valjare], beslut av användaren 2026-12-17).
(function () {
    function sattVal(wrap, ref, etikett, url) {
        const sel = document.getElementById(wrap.dataset.selectId);
        if (!sel) return;
        if (ref) {
            let opt = [...sel.options].find(o => o.value === String(ref));
            if (!opt) {
                opt = document.createElement('option');
                opt.value = String(ref);
                opt.textContent = etikett || String(ref);
                sel.appendChild(opt);
            } else if (etikett) {
                opt.textContent = etikett;
            }
            sel.value = String(ref);
        } else {
            sel.value = '';
        }
        sel.dispatchEvent(new Event('change', {bubbles: true}));
        uppdateraVald(wrap, url);
    }

    function uppdateraVald(wrap, url) {
        const sel = document.getElementById(wrap.dataset.selectId);
        const pill = wrap.querySelector('.sd-vald-rad');
        if (!sel || !pill) return;
        const val = sel.value;
        pill.textContent = '';
        if (!val) {
            pill.hidden = true;
            return;
        }
        const opt = sel.selectedOptions[0];
        const text = opt ? opt.textContent : val;
        const etikett = document.createElement('span');
        etikett.className = 'sd-vald-text';
        const b = document.createElement('strong');
        b.textContent = 'Vald: ';
        etikett.append(b, document.createTextNode(text));
        pill.appendChild(etikett);
        let lankUrl = url || '';
        if (!lankUrl) {
            if (val.startsWith('h:')) lankUrl = '/handlingar/' + val.slice(2);
            else if (val.startsWith('a:')) lankUrl = '/arenden/' + val.slice(2);
            else if (/^\d+$/.test(val)) lankUrl = '/handlingar/' + val;
        }
        if (lankUrl) {
            const a = document.createElement('a');
            a.href = lankUrl; a.target = '_blank'; a.rel = 'noopener';
            a.textContent = 'Öppna';
            a.className = 'sd-vald-lank';
            pill.appendChild(a);
        }
        const rensa = document.createElement('button');
        rensa.type = 'button'; rensa.className = 'lank-knapp sd-vald-rensa';
        rensa.textContent = 'Rensa';
        rensa.addEventListener('click', () => sattVal(wrap, '', '', ''));
        pill.appendChild(rensa);
        pill.hidden = false;
    }

    function initValjare(wrap) {
        if (wrap._sdInit) return;
        wrap._sdInit = true;
        const inp = wrap.querySelector('.sd-sok-input');
        const btn = wrap.querySelector('.sd-sok-knapp');
        const box = wrap.querySelector('.sd-sok-traffar');
        const sel = document.getElementById(wrap.dataset.selectId);
        if (!inp || !box || !sel) return;
        let timer = null, sek = 0;

        uppdateraVald(wrap);
        sel.addEventListener('change', () => uppdateraVald(wrap));

        async function sok() {
            const nr = ++sek;
            const bas = wrap.dataset.sokUrl || '';
            const sep = bas.includes('?') ? '&' : '?';
            box.hidden = false;
            box.textContent = '';
            const ladd = document.createElement('p');
            ladd.className = 'sd-sok-status';
            ladd.textContent = 'Söker i diariet …';
            box.appendChild(ladd);
            try {
                const r = await fetch(bas + sep + 'q=' + encodeURIComponent(inp.value.trim()), {
                    headers: {'Accept': 'application/json'}
                });
                if (nr !== sek) return;
                if (!r.ok) throw new Error('HTTP ' + r.status);
                const data = await r.json();
                rita(data);
            } catch (_) {
                if (nr !== sek) return;
                box.textContent = '';
                const f = document.createElement('p');
                f.className = 'sd-sok-status';
                f.textContent = 'Sökningen misslyckades. Välj ur listan nedan eller försök igen.';
                box.appendChild(f);
            }
        }

        function rita(data) {
            box.textContent = '';
            const valbara = data.valbara || [];
            const ej = data.ej_valbara || [];
            if (!valbara.length && !ej.length) {
                const tom = document.createElement('p');
                tom.className = 'sd-sok-status';
                tom.textContent = 'Inga matchande handlingar eller ärenden hittades.';
                box.appendChild(tom);
                return;
            }
            if (valbara.length) {
                const ul = document.createElement('ul');
                ul.className = 'eht-personval sd-sok-lista';
                valbara.forEach(item => {
                    const li = document.createElement('li');
                    const valjRad = () => {
                        const valText = item.fore_2027 && !item.etikett.includes('Från före 2027')
                            ? item.etikett + ' [Från före 2027]' : item.etikett;
                        sattVal(wrap, item.ref, valText, item.url || '');
                        box.hidden = true;
                        inp.value = '';
                    };
                    const info = document.createElement('span');
                    info.className = 'sd-sok-rad-info';
                    const rubRad = document.createElement('span');
                    rubRad.className = 'sd-sok-rad-rubrik';
                    const titel = document.createElement('strong');
                    titel.textContent = item.etikett;
                    rubRad.appendChild(titel);
                    if (item.fore_2027) {
                        const b = document.createElement('span');
                        b.className = 'badge badge-varning';
                        b.textContent = 'Från före 2027';
                        rubRad.appendChild(b);
                    }
                    info.appendChild(rubRad);
                    const meta = [item.datum, item.process_kod ? 'Process ' + item.process_kod : ''].filter(Boolean).join(' · ');
                    if (meta) {
                        const sm = document.createElement('small');
                        sm.textContent = meta;
                        info.appendChild(sm);
                    }
                    info.addEventListener('click', valjRad);
                    li.appendChild(info);
                    const knappar = document.createElement('span');
                    knappar.className = 'sd-sok-rad-knappar';
                    if (item.url) {
                        const a = document.createElement('a');
                        a.href = item.url; a.target = '_blank'; a.rel = 'noopener';
                        a.className = 'knapp sekundar liten'; a.textContent = 'Öppna';
                        knappar.appendChild(a);
                    }
                    const k = document.createElement('button');
                    k.type = 'button'; k.className = 'liten sd-sok-val';
                    k.textContent = 'Välj';
                    k.addEventListener('click', valjRad);
                    knappar.appendChild(k);
                    li.appendChild(knappar);
                    ul.appendChild(li);
                });
                box.appendChild(ul);
            }
            if (ej.length) {
                const rub = document.createElement('p');
                rub.className = 'sd-sok-ej-rubrik';
                rub.textContent = valbara.length
                    ? 'Hittades också i diariet men kan inte väljas än:'
                    : 'Inga godkända träffar att välja än. Följande handlingar matchar men måste granskas/åtgärdas först:';
                box.appendChild(rub);
                const ul = document.createElement('ul');
                ul.className = 'sd-sok-ej-lista';
                ej.forEach(item => {
                    const li = document.createElement('li');
                    const info = document.createElement('span');
                    info.className = 'sd-sok-ej-info';
                    const namn = document.createElement('strong');
                    namn.textContent = item.etikett;
                    const badge = document.createElement('span');
                    badge.className = 'badge badge-varning';
                    badge.textContent = item.orsak_text;
                    info.append(namn, document.createTextNode(' '), badge);
                    li.appendChild(info);
                    if (item.url) {
                        const a = document.createElement('a');
                        a.href = item.url; a.target = '_blank'; a.rel = 'noopener';
                        a.className = 'knapp sekundar liten';
                        a.textContent = item.orsak === 'ogranskad' ? 'Öppna och granska' : 'Öppna handlingen';
                        li.appendChild(a);
                    }
                    ul.appendChild(li);
                });
                box.appendChild(ul);
            }
        }

        inp.addEventListener('input', () => {
            clearTimeout(timer);
            timer = setTimeout(sok, 200);
        });
        inp.addEventListener('keydown', e => {
            if (e.key === 'Enter') { e.preventDefault(); clearTimeout(timer); sok(); }
            if (e.key === 'Escape') { box.hidden = true; }
        });
        if (btn) btn.addEventListener('click', () => { clearTimeout(timer); sok(); });
        document.addEventListener('click', e => { if (!wrap.contains(e.target)) box.hidden = true; });
    }

    function initAlla(rot) {
        (rot || document).querySelectorAll('[data-sok-valjare]').forEach(initValjare);
    }
    initAlla(document);
    document.body.addEventListener('htmx:afterSwap', e => initAlla(e.detail.elt));

    document.addEventListener('click', e => {
        const b = e.target.closest && e.target.closest('[data-valj-handling]');
        if (!b) return;
        const malId = b.dataset.valjMal;
        const sel = malId && document.getElementById(malId);
        const wrap = sel && sel.closest('[data-sok-valjare]');
        if (wrap) {
            sattVal(wrap, b.dataset.valjHandling, b.dataset.valjEtikett, b.dataset.valjUrl || '');
            sel.focus();
        }
    });
})();

// Idag: flikar i Väntar på dig (beslut av användaren 2026-12-21) och sparad 'Visa alla'-kryssruta.
document.querySelectorAll('[data-idag-flikar]').forEach(rad => {
    const sektion = rad.closest('#att-gora');
    if (!sektion) return;
    const flikar = [...rad.querySelectorAll('a[role="tab"][data-fas]')];
    const paneler = [...sektion.querySelectorAll('[data-fas-panel]')];
    const tom = sektion.querySelector('#fas-tom-flik');
    const visaAllaCb = sektion.querySelector('[data-idag-visa-alla]');

    const aktivFlik = () => flikar.find(f => f.getAttribute('aria-selected') === 'true')
        || flikar.find(f => f.parentElement && f.parentElement.classList.contains('har'))
        || flikar[0];

    const aktivera = (fas, uppdateraUrl) => {
        if (sektion.classList.contains('visa-alla')) {
            const mal = paneler.find(p => p.dataset.fasPanel === fas && p.dataset.tom !== '1');
            if (mal) rulla(mal, 'nearest');
            return;
        }
        let hittad = false;
        flikar.forEach(f => {
            const ar = f.dataset.fas === fas;
            f.setAttribute('aria-selected', String(ar));
            if (f.parentElement) f.parentElement.classList.toggle('aktiv', ar);
        });
        paneler.forEach(p => {
            const ar = p.dataset.fasPanel === fas;
            p.hidden = !ar;
            if (ar) hittad = true;
        });
        if (tom) tom.hidden = hittad || paneler.length === 0;
        if (uppdateraUrl && history.replaceState) {
            try {
                const u = new URL(location.href);
                u.searchParams.set('fas', fas);
                history.replaceState(null, '', u.pathname + u.search);
            } catch (_) {}
        }
    };

    const oppnaAnkare = () => {
        const h = (location.hash || '').slice(1);
        if (!h) return;
        const mal = document.getElementById(h);
        if (!mal || !sektion.contains(mal)) return;
        const panel = mal.closest('[data-fas-panel]');
        if (panel && !sektion.classList.contains('visa-alla')) {
            aktivera(panel.dataset.fasPanel, false);
        }
        const det = mal.tagName === 'DETAILS' ? mal : mal.closest('details.underkort');
        if (det) det.open = true;
    };
    oppnaAnkare();
    window.addEventListener('hashchange', oppnaAnkare);

    flikar.forEach((f, idx) => {
        f.addEventListener('click', e => {
            e.preventDefault();
            aktivera(f.dataset.fas, true);
        });
        f.addEventListener('keydown', e => {
            let n = null;
            if (e.key === 'ArrowRight') n = (idx + 1) % flikar.length;
            else if (e.key === 'ArrowLeft') n = (idx - 1 + flikar.length) % flikar.length;
            else if (e.key === 'Home') n = 0;
            else if (e.key === 'End') n = flikar.length - 1;
            if (n !== null) {
                e.preventDefault();
                flikar[n].focus();
                aktivera(flikar[n].dataset.fas, true);
            }
        });
    });

    if (visaAllaCb) {
        visaAllaCb.addEventListener('change', () => {
            const alla = visaAllaCb.checked;
            sektion.classList.toggle('visa-alla', alla);
            if (alla) {
                flikar.forEach(f => {
                    f.setAttribute('aria-selected', 'false');
                    if (f.parentElement) f.parentElement.classList.remove('aktiv');
                });
                paneler.forEach(p => { p.hidden = p.dataset.tom === '1'; });
                if (tom) tom.hidden = true;
            } else {
                const f = aktivFlik();
                if (f) aktivera(f.dataset.fas, false);
            }
            const fd = new FormData();
            fd.append('visa_alla', alla ? '1' : '0');
            const csrf = (document.cookie.match(/(?:^|;\s*)csrf=([^;]+)/) || [])[1] || '';
            fetch('/api/konto/idag-visa-alla', {
                method: 'POST',
                headers: {'X-CSRF': decodeURIComponent(csrf)},
                body: fd,
                credentials: 'same-origin',
            }).catch(() => {});
        });
    }
});

// Flikar (handlingens Ärende, Begäran, Makulera): knapparna står still, en panel i taget fälls ut under raden.
document.querySelectorAll('[data-flikar]').forEach(rad => {
    const knappar = [...rad.querySelectorAll('[aria-controls]')];
    const panel = k => document.getElementById(k.getAttribute('aria-controls'));
    const visa = (k, oppen, mjukt) => {
        k.setAttribute('aria-expanded', String(oppen)); const p = panel(k); if (!p) return;
        p.hidden = !oppen;
        // Panelen fälls ut, inte fram direkt (användaren 2026-10-23).
        if (oppen && mjukt && !LUGN.matches && p.animate) {
            const h = p.getBoundingClientRect().height;
            p.style.overflow = 'hidden';
            p.animate([{height: '0px', opacity: .3}, {height: h + 'px', opacity: 1}], {duration: Math.min(420, 200 + h * .3), easing: KURVA})
             .onfinish = () => { p.style.overflow = ''; rulla(p, 'nearest'); };
        }
    };
    knappar.forEach(k => k.addEventListener('click', () => {
        const oppna = k.getAttribute('aria-expanded') !== 'true';
        knappar.forEach(x => visa(x, false));
        if (oppna) visa(k, true, true);
    }));
    const fran_lank = knappar.find(k => '#' + k.getAttribute('aria-controls') === location.hash);
    if (fran_lank) visa(fran_lank, true);
});


// AI-stödet formulerar om text som personen har skrivit: rubriker och beskrivningar blir neutrala, utan namn och
// känsliga uppgifter, och anteckningar och "Vad begärs?" får en tydligare formulering (användaren 2026-10-09).
// Ikonen i fältet (där ögat sitter på inloggningssidan) växlar mellan AI-stödets text och personens egen.
(function () {
    const PIL = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>';
    // AI-ikonen: AI-stödet har skrivit förslaget i ett tomt fält. Pilen syns bara när AI-stödet har formulerat om
    // en text som personen själv skrev (användaren 2026-10-17).
    const AI = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M10 3.5 11.6 8.4 16.5 10 11.6 11.6 10 16.5 8.4 11.6 3.5 10 8.4 8.4Z"/><path d="M17.5 14 18.3 16.2 20.5 17 18.3 17.8 17.5 20 16.7 17.8 14.5 17 16.7 16.2Z"/></svg>';
    const csrf = () => (document.cookie.match(/(?:^|; )csrf=([^;]+)/) || [])[1] || '';

    const FALT_NAMN = {
        beskrivning: 'Beskrivning', anteckning_rubrik: 'Rubrik', anteckning: 'Anteckning',
        arende_rubrik: 'Rubrik', elevarende_rubrik: 'Rubrik', begaran: 'Vad begärs',
        overvaganden: 'Skolans överväganden', makulering: 'Anledning',
    };
    function faltNamn(f) {
        let t = '';
        if (f.id) {
            const lbl = document.querySelector('label[for="' + CSS.escape(f.id) + '"]');
            if (lbl) {
                const klon = lbl.cloneNode(true);
                klon.querySelectorAll('details, button, .hjalp, small').forEach(x => x.remove());
                t = klon.textContent.trim().replace(/\s*\([^)]*\)\s*/g, ' ').replace(/\s+/g, ' ').replace(/\s*\*$/, '').trim();
            }
        }
        if (t && t.length <= 50) return t;
        return FALT_NAMN[f.dataset.formulera] || 'textfältet';
    }
    const jobbIdFor = (prefix, f) => prefix + ':' + (f.id || f.name || f.dataset.formulera || 'falt');

    function delar(f) {
        let ram = f.closest('.formulera-falt');
        if (!ram) {
            ram = document.createElement('span');
            ram.className = 'formulera-falt' + (f.tagName === 'TEXTAREA' ? ' flera-rader' : '');
            ram.style.maxWidth = getComputedStyle(f).maxWidth;  // ytan och pilen hålls inne i fältet
            f.parentNode.insertBefore(ram, f);
            ram.appendChild(f);
            const knapp = document.createElement('button');
            knapp.type = 'button'; knapp.className = 'formulera-vaxla'; knapp.hidden = true;
            knapp.setAttribute('aria-controls', f.id);
            knapp.addEventListener('click', () => vaxla(f));
            ram.appendChild(knapp);
            const notis = document.createElement('small');
            notis.className = 'formulera-notis'; notis.setAttribute('role', 'status'); notis.setAttribute('aria-live', 'polite');
            ram.after(notis);
        }
        return {ram, knapp: ram.querySelector('.formulera-vaxla'), notis: notisFor(ram)};
    }
    // Notisen står direkt efter fältet, eller i raden med knappen Formulera om med AI-stödet (användaren 2026-10-23: knappen ska stå
    // kvar och texten stå bredvid den, inte i den).
    function notisFor(ram) {
        const n = ram.nextElementSibling;
        if (n && n.classList.contains('renskriv-rad')) return n.querySelector('.formulera-notis');
        return n;
    }

    // Medan AI-stödet skriver i ett fält går formuläret inte att spara (användaren 2026-10-10: Spara med tom rubrik
    // gav ett fel, och strax efter fyllde AI-stödet i rubriken). Knappen öppnas igen när förslagen är klara, så att
    // personen hinner läsa dem först.
    function vantaPaAi(form) {
        if (!form) return;
        const upptagen = !!form.querySelector('[data-formulera][data-arbetar]');
        form.querySelectorAll('button[type=submit], button:not([type])').forEach(b => {
            if (upptagen && !b.disabled) {
                b.disabled = true; b.dataset.aiVantar = '1'; b.dataset.aiTitel = b.title || '';
                b.title = 'Vänta tills AI-stödet har skrivit klart.';
            } else if (!upptagen && b.dataset.aiVantar) {
                b.disabled = false; b.title = b.dataset.aiTitel; delete b.dataset.aiVantar; delete b.dataset.aiTitel;
            }
        });
    }
    document.addEventListener('submit', e => {
        if (e.target.querySelector && e.target.querySelector('[data-formulera][data-arbetar]')) {
            e.preventDefault(); e.stopImmediatePropagation();
        }
    }, true);

    // Låst medan AI-stödet skriver: ingen kan skriva i fältet samtidigt.
    function las(f, ram, pa) {
        ram.classList.toggle('arbetar', pa);
        vantaPaAi(f.form);
        const n = notisFor(ram);
        if (n && n.classList.contains('formulera-notis')) n.hidden = pa;
        if (pa) { if (!f.readOnly) f.dataset.lastAvAi = '1'; f.readOnly = true; f.setAttribute('aria-busy', 'true'); }
        else { if (f.dataset.lastAvAi) { f.readOnly = false; delete f.dataset.lastAvAi; } f.removeAttribute('aria-busy'); }
    }

    // Textrutor växer nedåt med texten i stället för att dras större för hand (användaren 2026-10-10).
    // Där webbläsaren kan (field-sizing: content i app.css) växer rutan av sig själv; skriptet behövs bara annars, och
    // dess höjd i style skulle då gå före CSS:en (Modern Web Guidance: form-fields-automatically-fit-contents).
    const VAXER_SJALV = CSS.supports('field-sizing', 'content');
    function vaxt(t) {
        if (VAXER_SJALV || !t || t.tagName !== 'TEXTAREA' || !t.offsetParent) return;
        t.style.height = 'auto';
        t.style.height = (t.scrollHeight + t.offsetHeight - t.clientHeight) + 'px';
    }

    function satt(f, text) {
        f.dataset.aiSatter = '1';
        f.value = text;
        vaxt(f);
        f.dispatchEvent(new Event('input', {bubbles: true}));
        delete f.dataset.aiSatter;
    }

    function visa(f, lage) {
        const {knapp, notis} = delar(f);
        f.dataset.lage = lage;
        satt(f, lage === 'ai' ? f.dataset.aiText : f.dataset.egenText);
        knapp.hidden = false; knapp.classList.remove('nytt');
        const forslag = !f.dataset.egenText;  // AI-stödet skrev i ett tomt fält: ingen egen text att gå tillbaka till
        knapp.innerHTML = forslag ? AI : PIL;  // pilen vänds när din egen text visas (användaren 2026-10-09)
        knapp.classList.toggle('ai', forslag);
        const etikett = forslag ? (lage === 'ai' ? 'Förslaget är skrivet av AI-stödet. Klicka för att tömma fältet'
                                                 : 'Visa AI-stödets förslag igen')
                      : lage === 'ai' ? 'Byt tillbaka till din egen text' : 'Använd AI-stödets formulering';
        // Etiketten säger vad knappen gör. Då ingen aria-pressed: "tryckt" på en etikett som byts blir fel (motion).
        knapp.setAttribute('aria-label', etikett); knapp.title = etikett;
        knapp.dataset.lage = lage;  // för CSS: pilen och notisen
        // När Fråga AI finns tar den över beskedet; annars visas reservnotisen vid fältet (beslut 2026-12-02).
        if (window.diariumAiChatt) {
            notis.textContent = '';
        } else {
            notis.textContent = lage === 'ai' && !f.dataset.egenText ? 'Förslag från AI-stödet. Läs och ändra det innan du fattar beslutet. AI-ikonen i fältet tömmer fältet.'
                              : lage === 'ai' ? 'AI-stödet har formulerat om din text. Pilen i fältet tar tillbaka din egen.'
                                              : f.dataset.egenText ? 'Din egen text. Pilen i fältet visar AI-stödets formulering igen.'
                                              : 'AI-ikonen i fältet visar AI-stödets förslag igen.';
        }
    }

    // Pilen (användaren 2026-10-09): orörd AI-text -> din egen text, orörd egen text -> AI-texten igen.
    // Har du ändrat texten formulerar AI-stödet om det du har skrivit.
    function andrad(f) { return f.value !== (f.dataset.lage === 'ai' ? f.dataset.aiText : f.dataset.egenText); }
    function vaxla(f) {
        if (f.dataset.arbetar) return;
        if (andrad(f)) return formulera(f, f.value, true);
        visa(f, f.dataset.lage === 'ai' ? 'egen' : 'ai');
    }
    function markera(f) {
        const {knapp, notis} = delar(f);
        const nytt = andrad(f);
        const etikett = nytt ? 'Låt AI-stödet formulera om det du har skrivit'
            : f.dataset.lage === 'ai' ? 'Byt tillbaka till din egen text' : 'Använd AI-stödets formulering';
        knapp.setAttribute('aria-label', etikett); knapp.title = etikett;
        knapp.classList.toggle('nytt', nytt);
        if (nytt) notis.textContent = window.diariumAiChatt ? '' : 'Du har ändrat texten. Pilen i fältet låter AI-stödet formulera om den.';
        else visa(f, f.dataset.lage);
    }

    function glom(f) {
        if (!f.dataset.lage && !f.dataset.arbetar) return;
        const {knapp, notis, ram} = delar(f);
        delete f.dataset.lage; delete f.dataset.aiText; delete f.dataset.egenText;
        knapp.hidden = true; notis.textContent = ''; las(f, ram, false);
    }

    // Fält som följer ett annat (anteckningens rubrik följer anteckningen): de formuleras bara samtidigt med det,
    // aldrig själva, och en tom rubrik skrivs utifrån texten (användaren 2026-10-10).
    const foljare = f => f.id ? [...document.querySelectorAll(`[data-sammanhang="#${f.id}"]`)] : [];
    function folj(f, text) {
        foljare(f).forEach(r => {
            if (r.dataset.arbetar) return;
            if (r.dataset.lage && andrad(r)) return;  // personen har ändrat rubriken: den gäller
            formulera(r, r.dataset.lage ? r.dataset.egenText : r.value, false, text);
        });
    }

    async function formulera(f, egen, tvinga, samText) {
        egen = (egen || '').trim();
        const kanTom = f.dataset.sammanhang && (samText || '').trim().length >= 3;
        if (egen.length < 3 && !kanTom) { if (tvinga && f.dataset.lage) { f.dataset.egenText = f.value; visa(f, 'egen'); } return; }
        if (!f.dataset.sammanhang) folj(f, egen);
        const start = f.value;
        const {ram, notis} = delar(f);
        const nr = (Number(f.dataset.arbetar) || 0) + 1;
        f.dataset.arbetar = nr;
        las(f, ram, true);
        if (!f.dataset.lage) notis.textContent = '';
        const chatt = window.diariumAiChatt;
        const namn = faltNamn(f);
        const jid = jobbIdFor('formulera', f);
        if (chatt) {
            chatt.starta({
                id: jid, tid: 'kort',
                text: kanTom && !egen
                    ? ('Jag låser fältet ”' + namn + '” en kort stund medan jag tar fram en rubrik utifrån din text — vänta några sekunder…')
                    : ('Jag låser fältet ”' + namn + '” en kort stund medan jag formulerar om din text så att den blir saklig och utan namn — vänta några sekunder…')
            });
        }
        // Elevärendenas formulär (data-formulera-url): AI-stödet får veta vilket fält det är, resten av formuläret och
        // ärendet, och formulerar om efter det (användaren 2026-10-23).
        const egetFalt = !!f.dataset.formuleraUrl;
        const body = egetFalt ? new URLSearchParams(f.form ? new FormData(f.form) : undefined)
                              : new URLSearchParams({falt: f.dataset.formulera, text: egen});
        if (egetFalt) { body.set('_falt', f.name); body.set('_text', egen); }
        const sam = f.dataset.sammanhang && document.querySelector(f.dataset.sammanhang);
        if (samText !== undefined) body.set('sammanhang', samText);
        else if (sam) body.set('sammanhang', sam.dataset.egenText || sam.value);
        if (f.dataset.handling) body.set('handling_id', f.dataset.handling);
        let ny = null, gickBra = false;
        try {
            const r = await fetch(f.dataset.formuleraUrl || '/api/formulera', {method: 'POST', body, headers: {'X-CSRF': csrf()}});
            if (r.ok) { gickBra = true; ny = (await r.json()).text; }
        } catch (e) { ny = null; }
        if (String(f.dataset.arbetar) !== String(nr)) return;  // ett nyare anrop gäller
        delete f.dataset.arbetar;
        las(f, ram, false);
        if (f.value !== start) { if (!f.dataset.lage) notis.textContent = ''; return; }  // texten har bytts under tiden
        if (!ny) {
            if (f.dataset.lage) {
                f.dataset.egenText = start; visa(f, 'egen');
                if (!chatt) notis.textContent = 'AI-stödet kunde inte formulera om texten. Din text står kvar.';
            } else {
                notis.textContent = '';
            }
            if (chatt) {
                if (gickBra) chatt.klar(jid, 'Klart! Jag har låst upp ”' + namn + '” — din egen text ser redan bra ut, så jag lämnade den som den är.');
                else chatt.fel(jid, 'Jag kunde inte formulera om texten i ”' + namn + '” just nu. Fältet är upplåst igen och din egen text står kvar.');
            }
            return;
        }
        f.dataset.egenText = egen; f.dataset.aiText = ny;
        visa(f, 'ai');
        if (chatt) {
            chatt.klar(jid, egen
                ? ('Klart! Jag har låst upp ”' + namn + '” och lagt in mitt förslag. Klicka på pilen i fältet om du hellre vill ha din egen text.')
                : ('Klart! Jag har låst upp ”' + namn + '” och lagt in ett förslag som du kan ändra vid behov.'));
        }
    }

    // Ett tomt fält som AI-stödet fyller i av sig självt när personen klickar på knappen (t.ex. skolans överväganden).
    const fyll = async f => {
        const {ram, notis} = delar(f);
        const chatt = window.diariumAiChatt;
        const namn = faltNamn(f);
        const jid = jobbIdFor('forslag', f);
        f.dataset.arbetar = '1';
        las(f, ram, true);
        if (chatt) {
            chatt.starta({
                id: jid, tid: 'kort',
                text: 'Jag låser fältet ”' + namn + '” en kort stund medan jag skriver ett förslag utifrån handlingarna — vänta några sekunder…'
            });
        }
        let ny = null, gickBra = false;
        try {
            const r = await fetch(f.dataset.aiForslag, {method: 'POST', headers: {'X-CSRF': csrf()}});
            if (r.ok) { gickBra = true; ny = (await r.json()).text; }
        } catch (e) { ny = null; }
        delete f.dataset.arbetar; las(f, ram, false);
        if (!ny || f.value.trim()) {
            if (!f.dataset.lage) notis.textContent = '';
            if (chatt) {
                if (gickBra) chatt.klar(jid, 'Fältet ”' + namn + '” är upplåst igen. Allt lämnas ut, så det behövdes ingen särskild motivering.');
                else chatt.fel(jid, 'Jag kunde inte skriva ett förslag till ”' + namn + '” just nu. Fältet är upplåst igen.');
            }
            return;
        }
        f.dataset.egenText = ''; f.dataset.aiText = ny;
        visa(f, 'ai');
        if (chatt) {
            chatt.klar(jid, 'Klart! Jag har låst upp ”' + namn + '” och lagt in ett förslag. Läs och ändra det innan du fattar beslutet.');
        }
    };
    // Fält med data-ai-forslag fylls bara när användaren klickar på knappen (inte automatiskt via IntersectionObserver),
    // så att en ensam GPU (--parallel 1) inte låses utan att användaren har bett om ett förslag.
    document.querySelectorAll('[data-ai-forslag]').forEach(f => {
        const {ram} = delar(f);
        const rad = document.createElement('div');
        rad.className = 'renskriv-rad';
        const btn = document.createElement('button');
        btn.type = 'button'; btn.className = 'sekundar liten';
        btn.textContent = 'Föreslå motivering med AI-stödet';
        btn.addEventListener('click', async () => {
            if (f.dataset.arbetar || f.value.trim()) return;
            btn.disabled = true;
            try { await fyll(f); }
            finally { btn.disabled = false; }
        });
        rad.append(btn);
        ram.after(rad);
    });

    document.addEventListener('change', e => {
        const f = e.target.closest && e.target.closest('[data-formulera]');
        if (!f || f.dataset.aiSatter || 'renskriv' in f.dataset || f.closest('[data-ant-stegvis]')) return;
        // Första gången formulerar AI-stödet av sig självt. Sedan gör pilen det, när personen vill.
        // En rubrik som följer en text (anteckningens rubrik) formuleras aldrig själv, bara med texten.
        // Beslutsfattarens överväganden skrivs aldrig om av sig själva: de är skälen i ett beslut (B11 i genomgången
        // 2026-11-15, AI-stödet tog bort vem som begär). Pilen finns kvar.
        if (!f.dataset.lage && !f.dataset.sammanhang && f.dataset.formulera !== 'overvaganden') formulera(f, f.value);
    });
    document.querySelectorAll('[data-formulera]').forEach(f => { delar(f); vaxt(f); });
    // Renskriv (elevärendenas formulär, användaren 2026-10-21): en knapp under fältet. AI-stödet gör texten saklig och
    // rättar språket, med alla fakta kvar. Pilen i fältet tar tillbaka din egen text, som för andra fält.
    // Fråga AI berättar medan fältet är låst; knappen hålls bara avaktiverad (beslut 2026-12-02).
    document.querySelectorAll('[data-renskriv]').forEach(f => {
        const {ram, notis} = delar(f);
        const rad = document.createElement('div');
        rad.className = 'renskriv-rad';
        const k = document.createElement('button');
        const NAMN = 'Formulera om med AI-stödet';
        k.type = 'button'; k.className = 'sekundar liten renskriv'; k.textContent = NAMN;
        k.title = 'AI-stödet gör texten saklig och rättar språket. Alla fakta står kvar, och pilen i fältet tar tillbaka din egen text.';
        k.addEventListener('click', async () => {
            if (f.dataset.arbetar) return;
            if (f.value.trim().length < 3) {
                if (window.diariumAiChatt) window.diariumAiChatt.klar(jobbIdFor('formulera', f), 'Skriv något i ”' + faltNamn(f) + '” först, så formulerar jag om det åt dig.');
                else notis.textContent = 'Skriv något först, så formulerar AI-stödet om det.';
                return;
            }
            k.disabled = true;
            try { await formulera(f, f.value, true); }
            finally { k.disabled = false; }
        });
        ram.after(rad);
        // Mallen: rubriker att skriva under. Med data-mall-url skriver AI-stödet rubrikerna utifrån det som står i
        // ärendet (användaren 2026-10-23). Knappen syns bara när fältet är tomt.
        if (f.dataset.mall || f.dataset.mallUrl) {
            const m = document.createElement('button');
            const MNAMN = f.dataset.mallUrl ? 'Föreslå rubriker med AI-stödet' : 'Använd mallen';
            m.type = 'button'; m.className = 'sekundar liten anvand-mall'; m.textContent = MNAMN;
            m.title = f.dataset.mallUrl ? 'AI-stödet skriver rubriker som passar ärendet. Du skriver under dem, stödord räcker.'
                                        : 'Fyller fältet med rubriker som du skriver under.';
            const visaMall = () => { m.hidden = !!f.value.trim(); };
            const sattMall = text => {
                if (f.value.trim() || !text) return;
                f.value = text; vaxt(f); visaMall();
                f.focus(); const slut = f.value.indexOf('\n'); f.setSelectionRange(slut, slut);
            };
            m.addEventListener('click', async () => {
                if (!f.dataset.mallUrl) { sattMall(f.dataset.mall); return; }
                if (f.dataset.arbetar) return;
                const body = new URLSearchParams(f.form ? new FormData(f.form) : undefined);
                body.set('_falt', f.name);
                const chatt = window.diariumAiChatt;
                const namn = faltNamn(f);
                const jid = jobbIdFor('mall', f);
                m.disabled = true;
                f.dataset.arbetar = '1'; las(f, ram, true); notis.textContent = '';
                if (chatt) {
                    chatt.starta({
                        id: jid, tid: 'kort',
                        text: 'Jag låser fältet ”' + namn + '” en kort stund medan jag tar fram rubriker som passar ärendet — vänta några sekunder…'
                    });
                }
                let svar = null;
                try {
                    const r = await fetch(f.dataset.mallUrl, {method: 'POST', body, headers: {'X-CSRF': csrf()}});
                    if (r.ok) svar = await r.json();
                } catch (e) { svar = null; }
                delete f.dataset.arbetar; las(f, ram, false);
                m.disabled = false;
                const text = (svar && svar.text) || f.dataset.mall || '';
                sattMall(text);
                if (chatt) {
                    if (svar && svar.ai) chatt.klar(jid, 'Klart! Jag har låst upp ”' + namn + '” och lagt in rubriker utifrån ärendet så att du kan skriva under dem.');
                    else chatt.klar(jid, text
                        ? ('Jag fick inget svar just nu, så jag lade in den vanliga mallen i ”' + namn + '” i stället. Fältet är upplåst.')
                        : ('Jag fick inget svar just nu. Fältet ”' + namn + '” är upplåst så att du kan skriva direkt.'));
                } else if (!(svar && svar.ai)) {
                    notis.textContent = text ? 'AI-stödet svarade inte, så här är den vanliga mallen.'
                                             : 'AI-stödet svarade inte. Skriv direkt i fältet.';
                }
            });
            f.addEventListener('input', visaMall); visaMall();
            rad.append(m);
        }
        rad.append(k, notis);
    });
    document.querySelectorAll('.formulera-falt > textarea').forEach(vaxt);
    document.addEventListener('input', e => { if (e.target.closest && e.target.closest('.formulera-falt')) vaxt(e.target); });
    // En textruta i en stängd del har ingen höjd förrän delen öppnas.
    document.addEventListener('toggle', e => e.target.querySelectorAll && e.target.querySelectorAll('.formulera-falt > textarea').forEach(vaxt), true);
    // Skriver personen i fältet står texten kvar, och pilen visar att den nu formulerar om.
    document.addEventListener('input', e => {
        const f = e.target.closest && e.target.closest('[data-formulera]');
        if (!f || f.dataset.aiSatter || !f.dataset.lage) return;
        markera(f);
    });
    // Ett formulär som töms efter att det har sparats (till exempel en ny anteckning).
    document.addEventListener('reset', e => e.target.querySelectorAll && e.target.querySelectorAll('[data-formulera]').forEach(f => setTimeout(() => { if (!f.value) glom(f); })));
    document.body.addEventListener('htmx:afterRequest', e => {
        const form = e.target.closest && e.target.closest('form');
        if (form) setTimeout(() => form.querySelectorAll('[data-formulera]').forEach(f => { if (!f.value) glom(f); }), 50);
    });
})();


// Upprättad av visas bara för en upprättad handling (användaren 2026-10-10).
document.addEventListener('change', e => {
    if (e.target.id !== 'f-riktning') return;
    document.querySelectorAll('.bara-upprattad').forEach(r => { r.hidden = e.target.value !== 'UPPRATTAD'; });
});



// <details data-minns>: öppet eller stängt följer med mellan besöken, per sida (användaren 2026-10-15).
// data-minns="nyckel" (användaren 2026-11-02): servern minns valet för personen, också nästa gång hen loggar in
// (POST /api/konto/oppna-delar); sidan kommer redan rätt öppen eller stängd. Utan nyckel: i webbläsaren som förut.
(() => {
    const csrf = () => (document.cookie.match(/(?:^|; )csrf=([^;]+)/) || [])[1] || '';
    for (const d of document.querySelectorAll('details[data-minns]')) {
        const nyckel = d.dataset.minns;
        if (nyckel) {
            d.addEventListener('toggle', () => {
                if (d.dataset.tyst) { delete d.dataset.tyst; return; }  // öppnad av sidan själv, inte av personen
                const body = new URLSearchParams({nyckel, oppen: d.open ? '1' : '0'});
                // keepalive: valet sparas också när personen går till en annan sida direkt efteråt.
                fetch('/api/konto/oppna-delar', {method: 'POST', body, keepalive: true, headers: {'X-CSRF': csrf()}}).catch(() => {});
            });
            continue;
        }
        if (!d.id) continue;
        const k = 'diarium-oppen-' + location.pathname + '#' + d.id;
        try { const v = localStorage.getItem(k); if (v !== null) d.open = v === '1'; } catch (_) {}
        d.addEventListener('toggle', () => { try { localStorage.setItem(k, d.open ? '1' : '0'); } catch (_) {} });
    }
})();


// "Jag tar ärendet" på /eht (användaren 2026-11-02): kortet flyttar upp till Väntar på dig och får sina uppgifter.
// Sidan laddas om (HX-Refresh); kortets plats sparas innan, och efteråt glider det nya kortet från den platsen till
// sin nya (FLIP). Med mindre rörelse i systemet (prefers-reduced-motion) lyser kortet bara upp.
(() => {
    const NYCKEL = 'diarium-ta-kort';
    document.body.addEventListener('htmx:beforeRequest', e => {
        const f = e.target.closest && e.target.closest('form[data-ta-kort]');
        if (!f) return;
        const r = f.closest('.ta-kort').getBoundingClientRect();
        try { sessionStorage.setItem(NYCKEL, JSON.stringify({id: f.dataset.taKort, x: r.left, y: r.top, h: r.height, s: window.scrollY})); } catch (_) {}
    });
    let fore = null;
    try { fore = JSON.parse(sessionStorage.getItem(NYCKEL) || 'null'); sessionStorage.removeItem(NYCKEL); } catch (_) {}
    if (!fore) return;
    const kort = document.getElementById('kort-' + fore.id);
    if (!kort || kort.classList.contains('ta-kort')) return;
    const del = kort.closest('details');
    if (del && !del.open) { del.dataset.tyst = '1'; del.open = true; }
    const flytta = () => {
        // Samma läge på sidan som när personen klickade, så att kortet börjar där det var.
        window.scrollTo({top: fore.s, behavior: 'instant'});
        kort.classList.add('nyss-tagen');
        let klar = Promise.resolve();
        if (!LUGN.matches && kort.animate) {
            const r = kort.getBoundingClientRect();
            klar = kort.animate([
                {transform: `translate(${fore.x - r.left}px, ${fore.y - r.top}px)`,
                 clipPath: `inset(0 0 ${Math.max(0, r.height - fore.h)}px 0 round 12px)`},
                {transform: 'translate(0, 0)', clipPath: 'inset(0 0 0 0 round 12px)'}
            ], {duration: 650, easing: KURVA}).finished.catch(() => {});
        }
        klar.then(() => rulla(kort, 'center'));
    };
    if (document.readyState === 'complete') requestAnimationFrame(flytta);
    else window.addEventListener('load', () => requestAnimationFrame(flytta), {once: true});
})();


// Välj mapp på servern för en inlämningsmapp (användaren 2026-10-19). Webbläsarens egen fildialog kan inte ge
// sökvägen på servern, så dialogen visar serverns mappar. Bara systemadminen ser den.
(() => {
    const dlg = document.getElementById('mappvaljare');
    if (!dlg) return;
    let falt = null, nu = '';
    const NS = 'http://www.w3.org/2000/svg';
    const ikon = (d) => {
        const s = document.createElementNS(NS, 'svg');
        s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('class', 'ikon-svg'); s.setAttribute('aria-hidden', 'true');
        s.setAttribute('fill', 'none'); s.setAttribute('stroke', 'currentColor'); s.setAttribute('stroke-width', '1.9');
        s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round');
        const p = document.createElementNS(NS, 'path'); p.setAttribute('d', d); s.append(p); return s;
    };
    const MAPP = 'M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z';
    const UPP = 'M12 19V5M5 12l7-7 7 7';
    const csrf = () => (document.cookie.match(/(?:^|; )csrf=([^;]+)/) || [])[1] || '';
    const fel = t => { const p = dlg.querySelector('.mv-fel'); p.textContent = t || ''; p.hidden = !t; };
    const knapp = (text, mal, d, klass) => {
        const b = document.createElement('button');
        b.type = 'button'; if (klass) b.className = klass;
        if (d) b.append(ikon(d));
        b.append(document.createTextNode(text));
        b.addEventListener('click', () => visa(mal));
        return b;
    };
    const visa = async sokvag => {
        fel('');
        const r = await fetch('/api/installningar/inlamningsmappar/bladdra?sokvag=' + encodeURIComponent(sokvag || ''));
        const d = await r.json().catch(() => ({}));
        if (!r.ok) { fel(d.detail || 'Mappen går inte att öppna.'); return; }
        nu = d.sokvag;
        // Stigen: varje del går att klicka på.
        const stig = dlg.querySelector('.mv-stig');
        stig.replaceChildren(knapp('Servern', '/'));
        let vag = '';
        d.sokvag.split('/').filter(Boolean).forEach(del => {
            vag += '/' + del;
            const sep = document.createElement('span'); sep.className = 'mv-sep'; sep.textContent = '/';
            stig.append(sep, knapp(del, vag));
        });
        const ul = dlg.querySelector('.mv-lista');
        ul.replaceChildren();
        const li = el => { const x = document.createElement('li'); x.append(el); ul.append(x); };
        if (d.foralder) li(knapp('Upp en nivå', d.foralder, UPP, 'mv-upp'));
        d.mappar.forEach(n => li(knapp(n, (d.sokvag === '/' ? '' : d.sokvag) + '/' + n, MAPP)));
        if (!d.mappar.length) { const x = document.createElement('li'); x.className = 'mv-tom'; x.textContent = 'Inga mappar här. Skapa en nedan, eller välj den här mappen.'; ul.append(x); }
        const vald = dlg.querySelector('.mv-vald');
        vald.replaceChildren();
        if (d.kan_valjas) { const c = document.createElement('code'); c.textContent = d.sokvag; vald.append('Vald: ', c); }
        else vald.textContent = 'Systemmappar går inte att välja. Öppna en mapp längre ner.';
        dlg.querySelector('.mv-valj').disabled = !d.kan_valjas;
        const forsta = ul.querySelector('button'); if (forsta) forsta.focus({focusVisible: false});
    };
    document.addEventListener('click', e => {
        const k = e.target.closest && e.target.closest('[data-valj-mapp]');
        if (!k) return;
        falt = document.getElementById(k.dataset.valjMapp);
        dlg.showModal();
        visa(falt && falt.value.startsWith('/') ? falt.value : '');
    });
    dlg.querySelector('.mv-valj').addEventListener('click', () => {
        // change också: inställningarna på Säkerhetskopia sparas när ett fält ändras (data-autospara, 2026-11-03).
        if (falt) { falt.value = nu; ['input', 'change'].forEach(t => falt.dispatchEvent(new Event(t, {bubbles: true}))); }
        dlg.close();
        const b = document.getElementById('mapp-beskrivning'); if (b) b.focus();
    });
    // Stäng och Avbryt är knappar i <form method="dialog">: webbläsaren stänger själv. Klick utanför stänger med
    // closedby="any". Webbläsare utan closedby (Safari): bara när både tryck och släpp är utanför rutan, så att en
    // markering av texten som slutar utanför inte stänger (Modern Web Guidance: dialog, 2026-11-14).
    if (!('closedBy' in HTMLDialogElement.prototype)) {
        const utanfor = e => { const r = dlg.getBoundingClientRect();
            return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom; };
        let ute = false;
        dlg.addEventListener('pointerdown', e => { ute = utanfor(e); });
        dlg.addEventListener('pointerup', e => { if (ute && utanfor(e)) dlg.close(); ute = false; });
    }
    const skapa = async () => {
        const namn = dlg.querySelector('#mv-ny');
        const r = await fetch('/api/installningar/inlamningsmappar/ny-mapp', {method: 'POST',
            headers: {'X-CSRF': csrf(), 'Content-Type': 'application/x-www-form-urlencoded'},
            body: new URLSearchParams({foralder: nu, namn: namn.value})});
        const d = await r.json().catch(() => ({}));
        if (!r.ok) { fel(d.detail || 'Mappen gick inte att skapa.'); return; }
        namn.value = '';
        visa(d.sokvag);
    };
    dlg.querySelector('.mv-skapa').addEventListener('click', skapa);
    dlg.querySelector('#mv-ny').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); if (!komponerar(e)) skapa(); } });
})();

// Kommer man till sidan med en ankarlänk, öppna detaljen som ankaret pekar på.
(() => {
    if (!location.hash) return;
    const d = document.getElementById(location.hash.slice(1));
    if (d && d.tagName === "DETAILS") d.open = true;
})();

// Tidväljare för inlämningsmapparna: timme och minut i en ruta som passar sidan (användaren 2026-10-19).
(() => {
    const ruta = document.getElementById('tidvaljare');
    if (!ruta || !ruta.showPopover) return;
    let falt = null, tim = '', min = '';
    const rutnat = (el, varden, satt) => varden.forEach(v => {
        const b = document.createElement('button');
        b.type = 'button'; b.textContent = v; b.dataset.v = v;
        b.addEventListener('click', () => { satt(v); markera(); });
        el.append(b);
    });
    const tva = n => String(n).padStart(2, '0');
    rutnat(ruta.querySelector('.tv-timmar'), [...Array(24).keys()].map(tva), v => { tim = v; if (!min) min = '00'; });
    rutnat(ruta.querySelector('.tv-minuter'), [...Array(12).keys()].map(i => tva(i * 5)), v => { min = v; if (!tim) tim = '08'; });
    const markera = () => {
        ruta.querySelectorAll('.tv-timmar button').forEach(b => b.setAttribute('aria-pressed', b.dataset.v === tim));
        ruta.querySelectorAll('.tv-minuter button').forEach(b => b.setAttribute('aria-pressed', b.dataset.v === min));
    };
    const satt = v => {
        if (!falt) return;
        falt.value = v;
        falt.dispatchEvent(new Event('input', {bubbles: true}));
        falt.dispatchEvent(new Event('change', {bubbles: true}));
        ruta.hidePopover();
    };
    document.addEventListener('click', e => {
        const k = e.target.closest && e.target.closest('[data-tidvaljare]');
        if (!k) return;
        falt = document.getElementById(k.dataset.tidvaljare);
        const m = /^(\d\d):(\d\d)$/.exec(falt.value || '');
        tim = m ? m[1] : ''; min = m ? m[2] : '';
        markera();
        k.scrollIntoView({ block: "center", behavior: "instant" });
        ruta.showPopover();
        const r = k.getBoundingClientRect(), b = ruta.offsetWidth, h = ruta.offsetHeight;
        ruta.style.left = Math.max(8, Math.min(r.right - b, innerWidth - b - 8)) + 'px';
        const tak = Math.max(70, innerHeight - h - 8);  // inte upp under sidhuvudet
        ruta.style.top = (r.bottom + h + 8 < innerHeight ? r.bottom + 6 : Math.max(tak, r.top - h - 6)) + 'px';
    });
    ruta.querySelector('.tv-klar').addEventListener('click', () => satt(tim ? tim + ':' + (min || '00') : ''));
    ruta.querySelector('.tv-tom').addEventListener('click', () => satt(''));
})();

// "Var har du letat?" och svaret (användaren 2026-10-20): när någon skriver var hen har letat,
// skrivs raden "Vi har sökt i: ..." om i svaret. Bara den raden ändras, resten av svaret står kvar.
(() => {
    const skrivOm = (text, prefix, nya) => {
        const rader = text.split('\n');
        for (let i = 0; i < rader.length; i++) {
            const p = rader[i].indexOf(prefix);
            if (p < 0) continue;
            const rest = rader[i].slice(p + prefix.length);
            const m = rest.match(/^(\s*)([\s\S]*)(\.)(\s*)$/);   // raden slutar med punkten efter ställena
            rader[i] = rader[i].slice(0, p + prefix.length) + ' ' + nya + (m ? '.' + m[4] : '');
            break;
        }
        return rader.join('\n');
    };
    const uppdatera = falt => {
        const nytt = (falt.value || '').trim();
        if (!nytt) return;                       // tomt fält: svaret står som det var
        const box = falt.closest('details') || document;
        const svar = box.querySelector('[data-svar-linje]');
        if (!svar) return;
        const prefix = svar.dataset.svarLinje;
        if (!prefix) return;
        svar.value = skrivOm(svar.value, prefix, nytt);
    };
    document.addEventListener('input', e => {
        const falt = e.target.closest && e.target.closest('[data-sok-plats]');
        if (falt) uppdatera(falt);
    });
})();

// ===== Läsaren: läsa och zooma ett dokument (B4, användaren 2026-10-22; GD1 2026-12-22) =====
// "Nu blir det väldigt smått och svårt att se." och "make it much easier to read/zoom/view even for older people".
// Zoomen ändrar sidornas BREDD (variabeln --zoom på dokumentrutan), inte en transform: scale.
// Då stämmer getBoundingClientRect() fortfarande, så maskningsrutorna (i procent av sidan) ligger kvar
// där de låg, och muskoordinaterna när man ritar en ny maskningsruta stämmer.
(() => {
    const MIN = 0.5, MAX = 3, STEG = 0.25;   // 50–300 procent, i steg om 25
    const SMAL = 900;                          // en smalare ruta börjar utan sidans tomma marginaler
    const avrunda = z => Math.round(z * 100) / 100;

    // Sidbilden hämtas i högre upplösning när den visas större än den är: annars blir den suddig.
    function skarp_bilder(yta) {
        yta.querySelectorAll('img').forEach(img => {
            const grund = img.dataset.zoomSrc || (img.dataset.zoomSrc = img.getAttribute('src') || '');
            if (!img.naturalWidth || !/\/sida\/\d+\.png$/.test(grund.split('?')[0])) return;   // bara PDF-sidor
            const bredd1 = Number(img.dataset.bredd1) || (img.dataset.bredd1 = img.naturalWidth);
            const skala = Math.min(4, Math.ceil(img.clientWidth * window.devicePixelRatio / bredd1 - 0.15));
            if (skala <= (Number(img.dataset.skala) || 1)) return;
            img.dataset.skala = skala;
            const ny = new Image();             // byts först när den är hämtad, så att sidan inte blinkar
            ny.onload = () => { if (Number(img.dataset.skala) === skala) img.src = ny.src; };
            ny.src = grund + (grund.includes('?') ? '&' : '?') + 'skala=' + skala;
        });
    }

    // Var texten börjar och slutar i sidled, som delar av sidans bredd (0–1). Läses ur en liten kopia av bilden.
    function textkanter(img) {
        const c = document.createElement('canvas');
        c.width = 200; c.height = Math.round(200 * img.naturalHeight / img.naturalWidth);
        const x = c.getContext('2d', {willReadFrequently: true});
        x.drawImage(img, 0, 0, c.width, c.height);
        const p = x.getImageData(0, 0, c.width, c.height).data;
        let v = c.width, h = 0;
        for (let i = 0; i < p.length; i += 4) {
            if (p[i] + p[i + 1] + p[i + 2] > 600) continue;
            const kol = (i / 4) % c.width;
            v = Math.min(v, kol); h = Math.max(h, kol + 1);
        }
        return h > v ? [v / c.width, h / c.width] : [0, 1];
    }

    document.querySelectorAll('[data-zoom-bar]').forEach(bar => {
        const yta = document.getElementById(bar.dataset.zoomFor);
        if (!yta || yta.dataset.zoomKlar) return;
        yta.dataset.zoomKlar = '1';
        const ram = bar.parentElement, procent = bar.querySelector('[data-zoom-niva]');
        const sidor = () => [...yta.querySelectorAll('figure.sidram, :scope > img')];
        yta.dataset.zoom = '1';
        const nuvarande = () => Number(yta.dataset.zoom) || 1;
        const ar_stor = () => ram.classList.contains('stor');
        // Storleken som personen valde gäller också nästa dokument. Det stora fönstret har sin egen.
        const nyckel = () => 'diarium-lasare-' + (ar_stor() ? 'stor' : yta.clientWidth < SMAL ? 'smal' : 'bred');

        // Radernas början ska synas: är texten bredare än rutan ställs sidan där raderna börjar.
        let kant = [0, 1];
        function i_sidled() {
            const bild = yta.querySelector('img');
            if (!bild) return;
            const marg = 14, vanster = kant[0] * bild.clientWidth, bredd = (kant[1] - kant[0]) * bild.clientWidth;
            const luft = parseFloat(getComputedStyle(yta).paddingLeft) + bild.offsetLeft - (sidor()[0]?.offsetLeft || 0);
            yta.scrollLeft = luft + vanster - Math.max(marg, (yta.clientWidth - bredd) / 2);
        }

        // satt(z) rundar till närmaste steg (50, 75, 100 ...) och klampar till 50–300 procent.
        // satt(z, true) sätter ett exakt värde utan stegrundning.
        function satt(z, exakt) {
            if (!exakt) z = Math.round(z / STEG) * STEG;
            z = Math.min(MAX, Math.max(MIN, avrunda(z)));
            const gammalt = nuvarande();
            if (z !== gammalt) {
                // Samma punkt i dokumentet ska ligga mitt i vyn efteråt (om man redan skrollat).
                const cy = yta.scrollTop + yta.clientHeight / 2, rorY = yta.scrollTop > 0, faktor = z / gammalt;
                yta.style.setProperty('--zoom', z);
                yta.dataset.zoom = z;
                i_sidled();
                yta.scrollTop = rorY ? cy * faktor - yta.clientHeight / 2 : 0;
                const text = Math.round(z * 100) + ' %';
                procent.textContent = text;
                procent.setAttribute('aria-label', 'Zoomnivå ' + text + ', klicka för att återställa');
            }
            yta.classList.toggle('kan-dras', yta.scrollWidth > yta.clientWidth + 1 || yta.scrollHeight > yta.clientHeight + 1);
            skarp_bilder(yta);
        }
        const valj = (z, exakt) => { satt(z, exakt); try { localStorage.setItem(nyckel(), nuvarande()); } catch (_) {} };

        // "Hela sidan": hela sidans höjd får plats i rutan. Aldrig mer än 100 procent, aldrig mindre än 50.
        function hela_sidan() {
            const sida = sidor()[0];
            const m = sida && sida.getBoundingClientRect();
            if (!m || !m.height) return nuvarande();
            const cs = getComputedStyle(yta);
            const plats = yta.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
            return Math.min(1, Math.max(MIN, (plats - 4) / (m.height / nuvarande())));
        }

        // Från början: storleken personen valde förut, annars så att texten (inte marginalerna) fyller en smal ruta.
        function borja() {
            if (!yta.clientWidth) return;
            const sparad = Number((() => { try { return localStorage.getItem(nyckel()); } catch (_) { return 0; } })());
            const bild = yta.querySelector('img');
            if (bild && bild.naturalWidth) kant = textkanter(bild);
            satt(sparad || (yta.clientWidth < SMAL ? Math.min(1.6, 1 / Math.min(1, kant[1] - kant[0] + 0.05)) : 1), true);
            i_sidled();
        }
        const forsta = yta.querySelector('img');
        if (forsta && !forsta.complete) forsta.addEventListener('load', borja, {once: true}); else borja();
        yta.addEventListener('load', () => skarp_bilder(yta), true);
        yta.closest('details')?.addEventListener('toggle', e => { if (e.target.open) borja(); });

        bar.querySelector('[data-zoom-in]').addEventListener('click', () => valj(nuvarande() + STEG));
        bar.querySelector('[data-zoom-ut]').addEventListener('click', () => valj(nuvarande() - STEG));
        procent.addEventListener('click', () => valj(1));
        bar.querySelector('[data-zoom-hela]').addEventListener('click', () => {
            const s = sida_nu(); valj(hela_sidan(), true); till_sida(s);
        });

        // Vilken sida syns, och hoppa mellan sidorna.
        const siffra = bar.querySelector('[data-sida-nu]');
        const topp = el => el.getBoundingClientRect().top - yta.getBoundingClientRect().top;
        const sida_nu = () => Math.max(0, sidor().findLastIndex(s => topp(s) < yta.clientHeight * 0.4));
        function till_sida(n) {
            const s = sidor()[Math.min(sidor().length - 1, Math.max(0, n))];
            if (s) yta.scrollTop += topp(s) - parseFloat(getComputedStyle(yta).paddingTop);
        }
        if (siffra) {
            const antal = sidor().length;
            const visa = () => {
                const text = 'Sida ' + (sida_nu() + 1) + ' av ' + antal;
                if (siffra.textContent !== text) siffra.textContent = text;
            };
            yta.addEventListener('scroll', visa, {passive: true});
            bar.querySelector('[data-sida-bak]').addEventListener('click', () => till_sida(sida_nu() - 1));
            bar.querySelector('[data-sida-fram]').addEventListener('click', () => till_sida(sida_nu() + 1));
        }

        // Stort fönster: ramen läggs över hela skärmen där den står (popover = överst), så att maskningen fungerar som förut.
        const stor_knapp = bar.querySelector('[data-stor]');
        function stor(pa) {
            if (pa === ar_stor()) return;
            const s = sida_nu(), y = window.scrollY;
            ram.parentElement.style.minHeight = pa ? ram.parentElement.offsetHeight + 'px' : '';
            ram.classList.toggle('stor', pa);
            document.documentElement.classList.toggle('lasare-oppen', pa);
            if (pa) {
                ram.setAttribute('popover', 'manual'); ram.setAttribute('role', 'dialog');
                ram.setAttribute('aria-modal', 'true'); ram.setAttribute('aria-label', 'Dokumentet i stort fönster');
                ram.showPopover();
            } else {
                ram.hidePopover();
                ['popover', 'role', 'aria-modal', 'aria-label'].forEach(a => ram.removeAttribute(a));
            }
            stor_knapp.textContent = pa ? 'Stäng fönstret' : 'Stort fönster';
            stor_knapp.setAttribute('aria-label', stor_knapp.textContent);
            stor_knapp.setAttribute('aria-pressed', pa);
            borja(); till_sida(s);
            if (pa) yta.focus({preventScroll: true});
            else { window.scrollTo(0, y); stor_knapp.focus({preventScroll: true}); }
        }
        stor_knapp.addEventListener('click', () => stor(!ar_stor()));
        ram.addEventListener('ruta-ritad', () => stor(false));  // lagrummet väljs i formuläret, som ligger på sidan
        ram.addEventListener('keydown', e => {
            if (!ar_stor()) return;
            if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); stor(false); return; }
            if (e.key !== 'Tab') return;
            const nabara = [...ram.querySelectorAll('button, a[href], [tabindex="0"]')].filter(k => k.getClientRects().length);
            const kant = e.shiftKey ? nabara[0] : nabara[nabara.length - 1];
            if (document.activeElement === kant) { e.preventDefault(); (e.shiftKey ? nabara[nabara.length - 1] : nabara[0]).focus(); }
        });

        // Bredvid uppgifterna eller under dem. Valet sparas för personen, så att nästa handling ser likadan ut.
        const plats = bar.querySelector('[data-forhand-plats]');
        plats?.addEventListener('click', () => {
            const vy = ram.closest('.handling-vy'), bredvid = vy.classList.toggle('bredvid');
            plats.textContent = bredvid ? 'Visa under' : 'Visa bredvid';
            plats.setAttribute('aria-label', plats.textContent);
            fetch('/api/konto/oppna-delar', {method: 'POST', 
                headers: {'X-CSRF': (document.cookie.match(/(?:^|; )csrf=([^;]+)/) || [])[1] || ''},
                body: new URLSearchParams({nyckel: 'forhand-under', oppen: bredvid ? '0' : '1'})}).catch(() => {});
            borja();
            rulla(ram, 'nearest');
        });

        // Dra med musen för att flytta sidan, som på en karta. Inte där man ritar maskningsrutor, och inte i ren text.
        let drag = null;
        yta.addEventListener('dragstart', e => { if (e.target.tagName === 'IMG') e.preventDefault(); });
        yta.addEventListener('pointerdown', e => {
            if (e.button !== 0 || e.pointerType !== 'mouse' || e.target.tagName !== 'IMG' || e.target.closest('.ritbar')) return;
            drag = {x: e.clientX, y: e.clientY, l: yta.scrollLeft, t: yta.scrollTop};
            yta.setPointerCapture(e.pointerId); yta.classList.add('dras');
        });
        yta.addEventListener('pointermove', e => {
            if (!drag) return;
            yta.scrollLeft = drag.l - (e.clientX - drag.x); yta.scrollTop = drag.t - (e.clientY - drag.y);
        });
        ['pointerup', 'pointercancel'].forEach(t => yta.addEventListener(t, () => { drag = null; yta.classList.remove('dras'); }));

        // Ctrl/⌘ + mushjul över dokumentet zoomar (annars scrollar man som vanligt).
        yta.addEventListener('wheel', e => {
            if (!e.ctrlKey && !e.metaKey) return;
            e.preventDefault();
            valj(nuvarande() + (e.deltaY < 0 ? STEG : -STEG));
        }, {passive: false});

        // Kortkommandon när dokumentytan (eller en knapp i zoommenyn) har fokus: plus, minus, noll och h.
        const tangent = e => {
            if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest('input, textarea, select, [contenteditable]')) return;
            const k = e.key;
            if (k === '+' || k === '=') valj(nuvarande() + STEG);
            else if (k === '-' || k === '_') valj(nuvarande() - STEG);
            else if (k === '0') valj(1);
            else if (k === 'h' || k === 'H') valj(hela_sidan(), true);
            else return;
            e.preventDefault();
        };
        yta.addEventListener('keydown', tangent);
        bar.addEventListener('keydown', tangent);
    });
})();


// Kontomenyn (namnet uppe till höger): stängs vid klick utanför och med Esc (användaren 2026-10-23).
document.addEventListener('click', e => {
    document.querySelectorAll('details.kontomeny[open]').forEach(d => { if (!d.contains(e.target)) vik(d, false); });
});
document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    document.querySelectorAll('details.kontomeny[open]').forEach(d => { vik(d, false); d.querySelector('summary').focus(); });
});
// Systemadministratören ser Autodiarium som en annan användare: inget kan ändras. Knappar och fält som ändrar något
// stängs av med en förklaring, i stället för att servern svarar 403 (användaren 2026-10-23: "ett 403 säger inget").
(() => {
    const namn = document.body.dataset.visaSom;
    if (!namn) return;
    const varfor = 'Du ser Autodiarium som ' + namn + '. Inget kan ändras. Gå tillbaka till dig själv i menyn uppe till höger.';
    const andrar = '[hx-post], [hx-put], [hx-patch], [hx-delete], form[method=post] button, form[method=post] input, '
        + 'form[hx-post] button, form[hx-post] input, form[hx-post] select, form[hx-post] textarea';
    const stang = rot => rot.querySelectorAll(andrar).forEach(el => {
        if (el.closest('.kontomeny')) return;
        el.setAttribute('disabled', ''); el.setAttribute('aria-disabled', 'true'); el.title = varfor;
        if (el.matches('[hx-post], [hx-put], [hx-patch], [hx-delete]') && !el.matches('button, input, select, textarea')) {
            el.removeAttribute('hx-trigger'); el.classList.add('visa-som-av');
        }
    });
    stang(document);
    document.body.addEventListener('htmx:afterSwap', e => stang(e.target));
    document.body.addEventListener('htmx:confirm', e => {
        const el = e.detail.elt;
        if (el && !el.closest('.kontomeny') && (e.detail.verb || '').toLowerCase() !== 'get') { e.preventDefault(); meddela(varfor, 'fel'); }
    });
})();


// Nytt elevärende, anmälan (PT8) och tjänsteanteckning (TA8): eleverna väljs där rubriken eller anteckningen skrivs.
// Välj lägger eleven i listan; på anmälans steg 1 och tjänsteanteckning finns också "+ i texten" för att sätta in
// namn (och ev. klass) i textfältet. Enter i sökrutan söker, den skickar inte formuläret.
(() => {
    document.querySelectorAll('[data-elevval]').forEach(ruta => {
        const sok = ruta.querySelector('input[type=search]');
        const valda = ruta.querySelector('.valda-elever');
        const traffar = ruta.querySelector('[data-elevval-traffar], #ny-elevval');
        if (!sok || !valda || !traffar) return;
        const malSel = ruta.dataset.elevvalMal || '';
        const kanInfoga = !!ruta.closest('[data-steg="vad"]') || !!malSel;
        const medKlass = ruta.dataset.elevvalMedKlass === '1';
        const ejSkicka = ruta.dataset.elevvalEjSkicka === '1';
        const infogaIText = namn => {
            const vad = malSel ? document.querySelector(malSel) : document.getElementById('anmal-vad');
            if (!vad || !namn) return;
            const start = typeof vad.selectionStart === 'number' ? vad.selectionStart : vad.value.length;
            const slut = typeof vad.selectionEnd === 'number' ? vad.selectionEnd : start;
            const fore = vad.value.slice(0, start), efter = vad.value.slice(slut);
            const mellFore = fore && !/[\s(\["']$/.test(fore) ? ' ' : '';
            const mellEfter = efter && !/^[\s.,;:!?)}\]"']/.test(efter) ? ' ' : '';
            const ny = fore + mellFore + namn + mellEfter + efter;
            const pos = fore.length + mellFore.length + namn.length;
            vad.value = ny;
            vad.focus();
            if (vad.setSelectionRange) vad.setSelectionRange(pos, pos);
            vad.dispatchEvent(new Event('input', {bubbles: true}));
        };
        const laggTill = (id, pNamn, klass) => {
            if (!id || valda.querySelector('[data-person-id="' + CSS.escape(id) + '"], input[value="' + CSS.escape(id) + '"]')) return;
            const li = document.createElement('li');
            li.dataset.personId = id;
            const namn = document.createElement('span');
            namn.textContent = pNamn + (klass ? ' ' + klass : '');
            const bort = document.createElement('button');
            bort.type = 'button'; bort.className = 'ta-bort-elev'; bort.textContent = '×';
            bort.setAttribute('aria-label', 'Ta bort ' + pNamn); bort.title = 'Ta bort';
            if (!ejSkicka) {
                const dolt = document.createElement('input');
                dolt.type = 'hidden'; dolt.name = 'person_id'; dolt.value = id;
                li.append(dolt);
            }
            li.append(namn);
            if (kanInfoga) {
                const infText = (medKlass && klass) ? (pNamn + ' (' + klass + ')') : pNamn;
                const inf = document.createElement('button');
                inf.type = 'button'; inf.className = 'lankknapp liten infoga-namn';
                inf.dataset.infogaNamn = infText; inf.textContent = '+ i texten';
                inf.title = 'Sätt in ' + infText + ' i texten';
                li.append(inf);
            }
            li.append(bort);
            valda.append(li);
        };
        sok.addEventListener('keydown', e => { if (e.key === 'Enter') e.preventDefault(); });
        ruta.addEventListener('click', e => {
            const inf = e.target.closest('.infoga-namn');
            if (inf) { infogaIText(inf.dataset.infogaNamn); return; }
            const v = e.target.closest('[data-valj-elev]');
            if (v) {
                laggTill(v.dataset.valjElev, v.dataset.namn, v.dataset.klass || '');
                sok.value = ''; traffar.textContent = ''; sok.focus();
                return;
            }
            const b = e.target.closest('.ta-bort-elev');
            if (b) { b.closest('li').remove(); sok.focus(); }
        });
        ruta.addEventListener('elevval:lagg-till', e => {
            const d = e.detail || {};
            if (d.id && d.namn) laggTill(String(d.id), d.namn, d.klass || '');
        });
        const f = ruta.closest('form');
        if (f) f.addEventListener('reset', () => { valda.textContent = ''; traffar.textContent = ''; });
    });
})();

// Ett formulär i steg (form[data-stegvis], anmal.html; användaren 2026-11-02: "så lite information på en gång som
// möjligt"). En fråga i taget med Nästa och Tillbaka; Nästa kontrollerar bara stegets obligatoriska fält. Steg med
// data-extra nås bara med Ändra (data-ga-till) från sammanfattningen. Utan JavaScript syns alla stegen.
(() => {
    const form = document.querySelector('form[data-stegvis]');
    if (!form) return;
    const steg = [...form.querySelectorAll('[data-steg]')];
    const huvud = steg.filter(s => !s.hasAttribute('data-extra')).map(s => s.dataset.steg);
    const rad = document.querySelector('[data-stegrad]');
    document.querySelectorAll('[data-bara-js]').forEach(e => { e.hidden = false; });
    form.classList.add('stegvis-pa');
    let nu = null;
    const text = el => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');
    const sammanfatta = () => {
        const s = (k, v) => { const dd = form.querySelector('[data-sammanfatta="' + k + '"]'); if (dd) dd.textContent = v || '–'; };
        const vad = form.querySelector('[name=vad]');
        s('vad', vad && vad.value.trim().length > 220 ? vad.value.trim().slice(0, 220) + ' …' : vad && vad.value.trim());
        const vald = n => form.querySelector('input[name="' + n + '"]:checked');
        const av = vald('allvar'), avLab = av && av.closest('label');
        s('allvar', avLab && text(avLab.querySelector('strong') || avLab));
        const lost = vald('lost'), dag = form.querySelector('[name=uppfoljning]');
        s('lost', lost ? text(lost.closest('label')) + (lost.hasAttribute('data-upphort') || !dag || !dag.value ? '' : '. Du följer upp ' + dag.value + '.') : '');
        const personer = [...form.querySelectorAll('.valda-elever li')].map(li => text(li.querySelector('span')));
        s('personer', personer.length ? personer.join(', ') + ' (skrivs med i handlingen)' : 'Ingen vald ur registret — kontrollera att namnen står i texten eller klicka Ändra.');
    };
    const visa = (namn, fokus = true) => {
        nu = namn;
        steg.forEach(s => s.classList.toggle('aktiv', s.dataset.steg === namn));
        if (rad) {
            const alla = [...rad.querySelectorAll('li')], i = alla.findIndex(li => li.dataset.for === namn);
            alla.forEach((li, j) => {
                li.classList.toggle('klar', j < i);
                if (li.dataset.for === namn) li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current');
            });
        }
        if (form.querySelector('[data-sammanfatta]') && namn === 'granska') sammanfatta();
        if (fokus) {
            const r = form.querySelector('[data-steg="' + namn + '"] .stegvis-rubrik');
            if (r) { r.focus({preventScroll: true}); }
            // Som all annan rullning: under menyraden (scroll-padding-top) och direkt för den som vill ha mindre rörelse.
            const mal = form.closest('section.kort') || rad || form, sp = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
            if (mal.getBoundingClientRect().top < sp) rulla(mal, 'start');
        }
    };
    // Stegets obligatoriska fält som syns; det första som saknas eller är för kort visar webbläsarens egen ruta direkt.
    form.addEventListener('input', e => { if (e.target && e.target.setCustomValidity) e.target.setCustomValidity(''); });
    const giltigt = namn => {
        for (const el of form.querySelectorAll('[data-steg="' + namn + '"] [required]')) {
            if (el.disabled || (el.type !== 'radio' && !el.offsetParent)) continue;
            if (el.setCustomValidity) {
                el.setCustomValidity('');
                if (el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && !['radio', 'checkbox', 'date', 'file'].includes(el.type))) {
                    const txt = el.value.trim();
                    const min = parseInt(el.getAttribute('minlength') || '0', 10);
                    if (!txt) el.setCustomValidity('Berätta vad som har hänt.');
                    else if (min > 0 && txt.length < min) el.setCustomValidity('Skriv minst ' + min + ' tecken om vad som har hänt.');
                }
            }
            if (!el.checkValidity()) { el.reportValidity(); return false; }
        }
        return true;
    };
    form.addEventListener('click', e => {
        const fram = e.target.closest('[data-steg-fram]'), bak = e.target.closest('[data-steg-bak]'), till = e.target.closest('[data-ga-till]');
        if (fram) {
            if (!giltigt(nu)) return;
            const nasta = () => visa(huvud[Math.min(huvud.indexOf(nu) + 1, huvud.length - 1)]);
            if (nu === 'vad' && typeof form._anmalKontrolleraVidare === 'function' && !form._anmalKontrolleraVidare(nasta)) return;
            nasta();
        }
        else if (bak) visa(huvud[Math.max(huvud.indexOf(nu) - 1, 0)]);
        else if (till) {
            if (!huvud.includes(nu) && !giltigt(nu)) return;
            const ga = () => visa(till.dataset.gaTill);
            if (nu === 'vad' && typeof form._anmalKontrolleraVidare === 'function' && !form._anmalKontrolleraVidare(ga)) return;
            ga();
        }
    });
    // Sista steget skickar direkt: pröva dess obligatoriska fält innan POST, utom vid Avbryt (formnovalidate).
    form.addEventListener('submit', e => {
        if (e.submitter && e.submitter.hasAttribute('formnovalidate')) return;
        if (nu && !giltigt(nu)) { e.preventDefault(); return; }
        if (nu === 'vad' && typeof form._anmalKontrolleraVidare === 'function') {
            const skicka = () => { if (form.requestSubmit) form.requestSubmit(); else form.submit(); };
            if (!form._anmalKontrolleraVidare(skicka)) e.preventDefault();
        }
    });
    // Enter i ett sökfält eller enradsfält ska inte skicka formuläret för tidigt.
    form.addEventListener('keydown', e => {
        if (e.key !== 'Enter' || komponerar(e) || e.target.tagName !== 'INPUT') return;
        if (e.target.type === 'search') { e.preventDefault(); return; }
        if (e.target.type === 'email') return;
        if (e.target.closest('[data-steg]') && nu !== huvud[huvud.length - 1]) { e.preventDefault(); form.querySelector('.aktiv [data-steg-fram], .aktiv [data-ga-till]')?.click(); }
    });
    // Fel från servern: börja i steget med felet.
    const fel = form.querySelector('[aria-invalid=true], .fel');
    visa(fel ? fel.closest('[data-steg]').dataset.steg : huvud[0], !!fel);
})();

// AI-granskning och förslag till saklig formulering på Personalingångens anmälningsformulär (PT3, PT7, PT8, beslut av användaren 2026-12-04).
(() => {
    const knapp = document.getElementById('btn-anmal-granska');
    const vad = document.getElementById('anmal-vad');
    const svar = document.getElementById('anmal-granska-svar');
    const aterstall = document.getElementById('btn-anmal-aterstall');
    if (!knapp || !vad || !svar) return;
    const form = vad.closest('form');
    const samtal = document.getElementById('anmal-samtal');
    const andradNotis = document.getElementById('anmal-andrad-notis');
    const knappIgen = document.getElementById('btn-anmal-granska-igen');
    const stegFraga = document.getElementById('anmal-steg-fraga');
    const fragaGranska = document.getElementById('btn-anmal-fraga-granska');
    const fragaVidare = document.getElementById('btn-anmal-fraga-vidare');
    const grundText = knapp.textContent;

    // PT7: håll reda på exakt vilken text som senast granskats så gamla AI-förslag aldrig kan skriva över nya ändringar.
    let harGranskat = false;
    let granskadeNycklar = new Set();
    let hoppaOver = false;
    let internAndring = false;
    let fortsattCallback = null;
    const aktuellNyckel = () => vad.value + '\n---\n' + (samtal ? samtal.value : '');
    const arInaktuell = () => harGranskat && !granskadeNycklar.has(aktuellNyckel());

    const uppdateraInaktuell = () => {
        const gammal = arInaktuell();
        svar.classList.toggle('inaktuell', gammal);
        const anvandBtn = svar.querySelector('[data-anvand-forslag]');
        if (anvandBtn) {
            anvandBtn.disabled = gammal;
            anvandBtn.title = gammal ? 'Texten har ändrats — kontrollera igen innan du använder förslaget.' : '';
        }
        if (andradNotis) andradNotis.hidden = !gammal;
        if (!gammal && stegFraga) stegFraga.hidden = true;
    };

    const vidTextAndring = () => {
        if (internAndring) return;
        hoppaOver = false;
        uppdateraInaktuell();
    };
    vad.addEventListener('input', vidTextAndring);
    if (samtal) samtal.addEventListener('input', vidTextAndring);

    if (form) {
        form._anmalKontrolleraVidare = fortsatt => {
            if (!arInaktuell() || hoppaOver) return true;
            fortsattCallback = fortsatt;
            if (stegFraga) {
                stegFraga.hidden = false;
                if (fragaGranska) fragaGranska.focus();
            }
            return false;
        };
    }

    const visaFel = (msg, kanForsokaIgen = false) => {
        svar.className = 'anmal-granska-svar notis fel';
        svar.replaceChildren();
        const p = document.createElement('p');
        p.textContent = msg;
        svar.appendChild(p);
        if (kanForsokaIgen) {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'sekundar liten';
            b.textContent = 'Försök igen (AI)';
            b.addEventListener('click', korGranskning);
            svar.appendChild(b);
        }
        svar.hidden = false;
    };

    if (aterstall) {
        aterstall.addEventListener('click', () => {
            if (typeof vad.dataset.egenText === 'string') {
                vad.value = vad.dataset.egenText;
                delete vad.dataset.egenText;
                vad.dispatchEvent(new Event('input', {bubbles: true}));
                vad.focus();
            }
            aterstall.hidden = true;
        });
    }

    const korGranskning = async () => {
        const text = vad.value.trim();
        if (text.length < 10) {
            visaFel('Skriv minst 10 tecken om vad som har hänt innan du kontrollerar texten.');
            vad.focus();
            return;
        }
        if (andradNotis) andradNotis.hidden = true;
        if (stegFraga) stegFraga.hidden = true;
        svar.classList.remove('inaktuell');
        knapp.disabled = true;
        knapp.textContent = 'Kontrollerar texten…';
        const yta = vad.closest('.formulera-falt');
        const klar = () => {
            if (yta) yta.classList.remove('arbetar');
            vad.readOnly = false;
            vad.removeAttribute('aria-busy');
            knapp.disabled = false;
            knapp.textContent = grundText;
        };
        if (yta) yta.classList.add('arbetar');
        vad.readOnly = true;
        vad.setAttribute('aria-busy', 'true');
        svar.hidden = true;
        svar.replaceChildren();
        const chatt = window.diariumAiChatt;
        const jid = 'anmal:granska';
        if (chatt) {
            chatt.starta({
                id: jid, tid: 'kort',
                text: 'Jag låser beskrivningen en kort stund medan jag granskar texten och tar fram ett sakligt förslag — vänta några sekunder…',
            });
        }

        const granskadNyckel = aktuellNyckel();
        const fd = new FormData();
        fd.append('vad', vad.value);
        fd.append('sort', knapp.dataset.anmalSort || 'KRANKNING');
        if (samtal && samtal.value.trim()) fd.append('samtal', samtal.value);
        if (knapp.dataset.anmalToken) fd.append('token', knapp.dataset.anmalToken);
        if (form) {
            form.querySelectorAll('input[name="person_id"]').forEach(inp => {
                if (inp.value) fd.append('person_id', inp.value);
            });
        }

        try {
            const r = await fetch(knapp.dataset.anmalGranska, {method: 'POST', body: fd});
            if (!r.ok) {
                let d = 'Kunde inte kontrollera texten just nu (' + r.status + ').';
                try { d = (await r.json()).detail || d; } catch (_) {}
                throw new Error(d);
            }
            const data = await r.json();
            klar();
            harGranskat = true;
            hoppaOver = false;
            granskadeNycklar = new Set([granskadNyckel]);
            svar.className = 'anmal-granska-svar notis ' + (data.ok ? 'info' : 'varning');
            const rubrik = document.createElement('p');
            const st = document.createElement('strong');
            st.textContent = data.ok
                ? (data.ai_svarade ? 'AI-granskning: texten ser saklig och tydlig ut.' : 'Grundkontrollen hittade inga anmärkningar.')
                : 'AI-granskning: kontrollera formuleringen innan du går vidare.';
            rubrik.appendChild(st);
            svar.appendChild(rubrik);
            if (Array.isArray(data.varningar) && data.varningar.length) {
                const ul = document.createElement('ul');
                data.varningar.forEach(v => {
                    const li = document.createElement('li');
                    li.textContent = v;
                    ul.appendChild(li);
                });
                svar.appendChild(ul);
            }
            if (data.kommentar) {
                const kp = document.createElement('p');
                kp.textContent = data.kommentar;
                svar.appendChild(kp);
            }
            // PT8: föreslå matchade personer ur skolregistret som snabbval, eller fäll ut listan direkt.
            if (Array.isArray(data.matchade_personer) && data.matchade_personer.length) {
                const elevRuta = document.querySelector('[data-elevval]');
                const mRuta = document.createElement('div');
                mRuta.className = 'anmal-matchade';
                const mLab = document.createElement('span');
                mLab.textContent = 'Hittade i skolans register:';
                mRuta.appendChild(mLab);
                data.matchade_personer.forEach(p => {
                    const etikett = p.namn + (p.klass ? ' ' + p.klass : '');
                    const b = document.createElement('button');
                    b.type = 'button';
                    b.className = 'sekundar liten anmal-match-knapp';
                    const redan = elevRuta && elevRuta.querySelector('input[name="person_id"][value="' + CSS.escape(String(p.id)) + '"]');
                    b.textContent = redan ? ('Vald: ' + etikett) : ('Välj ' + etikett);
                    b.disabled = !!redan;
                    b.addEventListener('click', () => {
                        if (elevRuta) {
                            elevRuta.dispatchEvent(new CustomEvent('elevval:lagg-till', {detail: p}));
                            const det = document.getElementById('anmal-person-ruta');
                            if (det) det.open = true;
                        }
                        b.textContent = 'Vald: ' + etikett;
                        b.disabled = true;
                    });
                    mRuta.appendChild(b);
                });
                svar.appendChild(mRuta);
            }
            if (data.saknar_personer) {
                const personRuta = document.getElementById('anmal-person-ruta');
                if (personRuta) {
                    personRuta.open = true;
                    const pTips = document.createElement('p');
                    pTips.textContent = 'Hitta personerna i listan under ”Vilka gäller det?” nedan — klicka Välj och sedan + i texten för att lägga in namnen i beskrivningen.';
                    svar.appendChild(pTips);
                }
            }
            if (data.forslag) {
                const rub = document.createElement('p');
                const rubSt = document.createElement('strong');
                rubSt.textContent = 'Förslag till saklig formulering:';
                rub.appendChild(rubSt);
                svar.appendChild(rub);
                const fp = document.createElement('p');
                fp.className = 'anmal-granska-forslag';
                fp.textContent = data.forslag;
                svar.appendChild(fp);
                const anvand = document.createElement('button');
                anvand.type = 'button';
                anvand.className = 'sekundar liten';
                anvand.dataset.anvandForslag = '1';
                anvand.textContent = 'Använd förslaget';
                anvand.addEventListener('click', () => {
                    if (arInaktuell()) return;
                    internAndring = true;
                    if (typeof vad.dataset.egenText !== 'string') vad.dataset.egenText = vad.value;
                    vad.value = data.forslag;
                    granskadeNycklar.add(aktuellNyckel());
                    if (aterstall) aterstall.hidden = false;
                    vad.dispatchEvent(new Event('input', {bubbles: true}));
                    internAndring = false;
                    uppdateraInaktuell();
                    vad.focus();
                });
                svar.appendChild(anvand);
            }
            if (!data.ai_svarade) {
                const retry = document.createElement('button');
                retry.type = 'button';
                retry.className = 'sekundar liten';
                retry.textContent = 'Försök igen (AI)';
                retry.addEventListener('click', korGranskning);
                svar.appendChild(retry);
            }
            const fot = document.createElement('p');
            const sm = document.createElement('small');
            sm.textContent = 'AI-granskningen är ett stöd – du avgör själv vad som skickas in. Din text sparas ordagrant.';
            fot.appendChild(sm);
            svar.appendChild(fot);
            svar.hidden = false;
            uppdateraInaktuell();
            if (chatt) {
                if (data.ai_svarade) {
                    chatt.klar(
                        jid,
                        data.ok
                            ? 'Klart! Jag har låst upp beskrivningen — texten ser saklig och tydlig ut.'
                            : 'Klart! Jag har låst upp beskrivningen och lagt in tips och förslag under textfältet.',
                    );
                } else {
                    chatt.fel(
                        jid,
                        data.ai_fel === 'timeout'
                            ? 'AI-stödet stod i kö och hann inte svara i tid — beskrivningen är upplåst. Vill du prova igen?'
                            : 'AI-stödet svarade inte just nu — beskrivningen är upplåst. Vill du prova igen?',
                        {forsokIgen: korGranskning},
                    );
                }
            }
        } catch (err) {
            klar();
            const felText = err.message || 'Kunde inte kontrollera texten just nu. Du kan prova igen eller fortsätta ändå.';
            visaFel(felText, true);
            if (chatt) chatt.fel(jid, felText, {forsokIgen: korGranskning});
        }
    };

    knapp.addEventListener('click', korGranskning);
    if (knappIgen) knappIgen.addEventListener('click', korGranskning);
    if (fragaGranska) fragaGranska.addEventListener('click', korGranskning);
    if (fragaVidare) {
        fragaVidare.addEventListener('click', () => {
            if (stegFraga) stegFraga.hidden = true;
            hoppaOver = true;
            const cb = fortsattCallback;
            fortsattCallback = null;
            if (typeof cb === 'function') cb();
        });
    }
})();

// Omhändertagande av föremål (5 kap. 22–24 §§ skollagen, OF2–OF3, beslut av användaren 2026-12-06/07):
// lokal AI-kontroll/formulering av rubrik, rapporttext och laglig grund samt spärr mot inaktuella förslag.
(() => {
    const form = document.getElementById('foremal-form');
    if (!form) return;
    form.querySelectorAll('[data-bara-js]').forEach(e => { e.hidden = false; });
    const besk = document.getElementById('foremal-beskrivning');
    const aiBtn = document.getElementById('btn-foremal-ai');
    const aterstall = document.getElementById('btn-foremal-aterstall');
    const svar = document.getElementById('foremal-ai-svar');
    const doldRubrik = document.getElementById('foremal-ai-rubrik');
    const doldText = document.getElementById('foremal-ai-text');
    const rektorRad = document.getElementById('foremal-rektor-rad');
    const uppdateraRektorVal = () => {
        if (!rektorRad) return;
        const valt = form.querySelector('input[name="aterlamnande"]:checked');
        // Synlig för både SKOLDAGENS_SLUT och VARDNADSHAVARE; vid POLIS går ärendet alltid direkt till rektor.
        const visa = !valt || valt.value !== 'POLIS';
        rektorRad.hidden = !visa;
        if (!visa) {
            const cb = rektorRad.querySelector('input[type="checkbox"]');
            if (cb) cb.checked = false;
        }
    };
    form.querySelectorAll('input[name="aterlamnande"]').forEach(r => r.addEventListener('change', uppdateraRektorVal));
    uppdateraRektorVal();
    const grundText = aiBtn ? aiBtn.textContent : '';
    let internAndring = false;

    const valjRadio = (namn, varde) => {
        const r = form.querySelector('input[name="' + namn + '"][value="' + CSS.escape(varde) + '"]');
        if (r) r.checked = true;
    };

    if (besk) {
        besk.addEventListener('input', () => {
            if (internAndring) return;
            if (doldRubrik) doldRubrik.value = '';
            if (doldText) doldText.value = '';
            if (svar && !svar.hidden) {
                svar.classList.add('inaktuell');
                const anv = svar.querySelector('[data-anvand-foremal-ai]');
                if (anv) {
                    anv.disabled = true;
                    anv.title = 'Texten har ändrats — klicka Kontrollera och föreslå formulering (AI) igen.';
                }
            }
        });
    }

    if (aterstall && besk) {
        aterstall.addEventListener('click', () => {
            if (typeof besk.dataset.egenText === 'string') {
                besk.value = besk.dataset.egenText;
                delete besk.dataset.egenText;
                if (doldRubrik) doldRubrik.value = '';
                if (doldText) doldText.value = '';
                besk.dispatchEvent(new Event('input', {bubbles: true}));
                besk.focus();
            }
            aterstall.hidden = true;
        });
    }

    if (!aiBtn || !besk || !svar) return;
    const visaFel = (msg, kanForsokaIgen = false) => {
        svar.className = 'anmal-granska-svar notis fel';
        svar.replaceChildren();
        const p = document.createElement('p');
        p.textContent = msg;
        svar.appendChild(p);
        if (kanForsokaIgen) {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'sekundar liten';
            b.textContent = 'Försök igen (AI)';
            b.addEventListener('click', () => aiBtn.click());
            svar.appendChild(b);
        }
        svar.hidden = false;
    };

    aiBtn.addEventListener('click', async () => {
        if (besk.value.trim().length < 10) {
            visaFel('Skriv minst 10 tecken om vad som hände innan du kontrollerar texten.');
            besk.focus();
            return;
        }
        aiBtn.disabled = true;
        aiBtn.textContent = 'Kontrollerar texten…';
        const yta = besk.closest('.formulera-falt');
        const klar = () => {
            if (yta) yta.classList.remove('arbetar');
            besk.readOnly = false;
            besk.removeAttribute('aria-busy');
            aiBtn.disabled = false;
            aiBtn.textContent = grundText;
        };
        if (yta) yta.classList.add('arbetar');
        besk.readOnly = true;
        besk.setAttribute('aria-busy', 'true');
        svar.hidden = true;
        svar.classList.remove('inaktuell');
        svar.replaceChildren();
        const chatt = window.diariumAiChatt;
        const jid = 'foremal:ai';
        if (chatt) {
            chatt.starta({
                id: jid, tid: 'kort',
                text: 'Jag låser beskrivningen en kort stund medan jag granskar texten och tar fram ett sakligt förslag — vänta några sekunder…',
            });
        }

        const fd = new FormData();
        fd.append('beskrivning', besk.value);
        const elevF = document.getElementById('foremal-elev-namn');
        if (elevF && elevF.value.trim()) fd.append('elev_namn', elevF.value.trim());
        form.querySelectorAll('input[name="person_id"]').forEach(inp => {
            if (inp.value) fd.append('person_id', inp.value);
        });

        try {
            const r = await fetch(aiBtn.dataset.foremalAi, {method: 'POST', body: fd});
            if (!r.ok) {
                let d = 'Kunde inte förbereda dokumentationen just nu (' + r.status + ').';
                try { d = (await r.json()).detail || d; } catch (_) {}
                throw new Error(d);
            }
            const data = await r.json();
            klar();
            const harVarning = Array.isArray(data.varningar) && data.varningar.length > 0;
            svar.className = 'anmal-granska-svar notis ' + (data.aterlamnande === 'POLIS' ? 'varning' : 'info');
            const rubP = document.createElement('p');
            const st = document.createElement('strong');
            st.textContent = data.ai_svarade ? 'AI-förslag till dokumentation' : 'Automatisk lagkontroll';
            rubP.appendChild(st);
            svar.appendChild(rubP);

            if (harVarning) {
                const ul = document.createElement('ul');
                data.varningar.forEach(w => {
                    const li = document.createElement('li');
                    li.textContent = w;
                    ul.appendChild(li);
                });
                svar.appendChild(ul);
            }
            if (data.kommentar) {
                const kp = document.createElement('p');
                kp.textContent = data.kommentar;
                svar.appendChild(kp);
            }
            if (data.rubrik) {
                const dp = document.createElement('p');
                dp.className = 'foremal-ai-rubrik';
                const s1 = document.createElement('strong');
                s1.textContent = 'Diarierubrik (neutral): ';
                dp.append(s1, document.createTextNode(data.rubrik));
                svar.appendChild(dp);
            }
            if (data.text) {
                const fp = document.createElement('p');
                fp.className = 'anmal-granska-forslag';
                fp.textContent = data.text;
                svar.appendChild(fp);
            }
            const anvand = document.createElement('button');
            anvand.type = 'button';
            anvand.className = 'sekundar liten';
            anvand.dataset.anvandForemalAi = '1';
            anvand.textContent = 'Använd förslaget';
            anvand.addEventListener('click', () => {
                if (svar.classList.contains('inaktuell')) return;
                internAndring = true;
                if (typeof besk.dataset.egenText !== 'string') besk.dataset.egenText = besk.value;
                if (data.text) besk.value = data.text;
                if (doldRubrik) doldRubrik.value = data.rubrik || '';
                if (doldText) doldText.value = data.text || '';
                if (data.grund) valjRadio('grund', data.grund);
                if (data.aterlamnande) {
                    valjRadio('aterlamnande', data.aterlamnande);
                    uppdateraRektorVal();
                }
                if (aterstall) aterstall.hidden = false;
                internAndring = false;
                besk.focus();
            });
            const knRad = document.createElement('div');
            knRad.className = 'knapprad';
            if (data.ai_svarade) {
                knRad.appendChild(anvand);
            } else {
                const retry = document.createElement('button');
                retry.type = 'button';
                retry.className = 'sekundar liten';
                retry.dataset.forsokForemalAi = '1';
                retry.textContent = 'Försök igen (AI)';
                retry.addEventListener('click', () => aiBtn.click());
                knRad.appendChild(retry);
                knRad.appendChild(anvand);
            }
            svar.appendChild(knRad);
            svar.hidden = false;
            if (chatt) {
                if (data.ai_svarade) {
                    chatt.klar(
                        jid,
                        'Klart! Jag har låst upp beskrivningen och lagt in förslag på neutral diarierubrik, saklig rapporttext och laglig grund under rutan. Klicka ”Använd AI:ns förslag” om det ser bra ut.',
                    );
                } else {
                    chatt.fel(
                        jid,
                        data.ai_fel === 'timeout'
                            ? 'AI-stödet stod i kö och hann inte svara i tid — beskrivningen är upplåst och lagpåminnelserna visas under rutan. Vill du prova igen?'
                            : 'AI-stödet svarade inte just nu — beskrivningen är upplåst och lagpåminnelserna visas under rutan. Vill du prova igen?',
                        {forsokIgen: () => aiBtn.click()},
                    );
                }
            }
        } catch (err) {
            klar();
            const felText = err.message || 'Kunde inte nå AI-stödet just nu — du kan prova igen eller registrera direkt ändå.';
            visaFel(felText, true);
            if (chatt) chatt.fel(jid, felText, {forsokIgen: () => aiBtn.click()});
        }
    });
})();

// Bekräftelseruta som skickar användaren vidare till startsidan efter några sekunder (beslut av användaren 2026-11-23).
(() => {
    const el = document.querySelector('[data-vidare-till]');
    if (!el) return;
    const till = el.dataset.vidareTill;
    let kvar = Math.max(1, parseInt(el.dataset.vidareSek || '5', 10));
    const sektion = el.closest('section') || document;
    sektion.querySelectorAll('[data-bara-js]').forEach(n => { n.hidden = false; });
    const raknare = sektion.querySelector('[data-vidare-raknare]');
    const info = sektion.querySelector('.vidare-info');
    const stopp = sektion.querySelector('[data-vidare-stopp]');
    if (raknare) raknare.textContent = String(kvar);
    let timer = setInterval(() => {
        kvar -= 1;
        if (raknare && kvar >= 0) raknare.textContent = String(kvar);
        if (kvar <= 0) {
            clearInterval(timer);
            timer = null;
            location.assign(till);
        }
    }, 1000);
    if (stopp) stopp.addEventListener('click', () => {
        if (timer) { clearInterval(timer); timer = null; }
        if (info) info.textContent = 'Du stannar kvar på sidan.';
    });
})();

// Bekräftelseruta för Avbryt m.fl. samt snabb varning för oläsbara filtyper på anmälan + 0 ms "Ska detta lämnas in?".
document.addEventListener('click', e => {
    const knapp = e.target.closest && e.target.closest('[data-bekrafta]');
    if (!knapp) return;
    if (!window.confirm(knapp.dataset.bekrafta)) e.preventDefault();
});

(() => {
    const anmalInp = document.getElementById('anmal-filer');
    const anmalVarn = document.getElementById('anmal-filvarning');
    if (anmalInp && anmalVarn) {
        anmalInp.addEventListener('change', () => {
            anmalVarn.textContent = '';
            const okanda = [];
            for (const f of anmalInp.files || []) {
                const m = (f.name || '').toLowerCase().match(/(\.[a-z0-9]+)$/);
                if (m && ['.msg', '.heic', '.heif', '.zip', '.pages', '.numbers', '.key'].includes(m[1])) {
                    okanda.push(f.name + ' (' + m[1] + ')');
                }
            }
            if (okanda.length) {
                const p = document.createElement('p');
                p.className = 'notis varning';
                p.setAttribute('role', 'status');
                p.textContent = 'Observera för ' + okanda.join(', ') + ': .msg och .heic kan inte visas som sidor i efterhand. Spara gärna mejl som .eml/PDF och bilder som JPG/PNG.';
                anmalVarn.appendChild(p);
            }
        });
    }
    const sk = document.querySelector('[data-snabbkoll]');
    if (!sk) return;
    const valYta = sk.querySelector('[data-snabbkoll-val]');
    const svarYta = sk.querySelector('[data-snabbkoll-svar]');
    if (!valYta || !svarYta) return;
    const harAnmal = sk.dataset.anmal === '1';
    const harLi = sk.dataset.li === '1';
    const ritaKnapp = (label, fn) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'sekundar';
        b.textContent = label;
        b.addEventListener('click', fn);
        return b;
    };
    const visaSvar = (klass, bricka, rubrik, text, lankUrl, lankText) => {
        svarYta.replaceChildren();
        const box = document.createElement('div');
        box.className = 'snabbkoll-resultat';
        const pHead = document.createElement('p');
        const sp = document.createElement('span');
        sp.className = 'sakerhet ' + klass;
        sp.textContent = bricka;
        const st = document.createElement('strong');
        st.textContent = ' ' + rubrik;
        pHead.append(sp, st);
        const pText = document.createElement('p');
        pText.textContent = text;
        box.append(pHead, pText);
        const rad = document.createElement('p');
        rad.className = 'knapprad';
        if (lankUrl && lankText) {
            const a = document.createElement('a');
            a.className = 'knapp';
            a.href = lankUrl;
            a.textContent = lankText;
            rad.append(a);
        }
        rad.append(ritaKnapp('Börja om', ritaStart));
        box.append(rad);
        svarYta.append(box);
    };
    const fragaDokument = () => {
        valYta.replaceChildren();
        svarYta.replaceChildren();
        const p = document.createElement('p');
        p.className = 'hjalp';
        p.textContent = 'Vad handlar mejlet, dokumentet eller bilden om?';
        valYta.append(p);
        valYta.append(ritaKnapp('Vardag: läxor, kort frånvaro, borttappade kläder på förskola/fritids, eget utkast, nyhetsbrev', () =>
            visaSvar('sakerhet-GRON', 'Grönt', 'Behöver inte lämnas in.', 'Vardagsmeddelanden (även hämtning/lämning och borttappade vantar) och eget arbetsmaterial hanteras på plats och raderas när frågan är klar.')
        ));
        valYta.append(ritaKnapp('Klagomål, beslut, protokoll, avtal, myndighet eller särskilt stöd (förskola/skola)', () =>
            visaSvar('sakerhet-ROD', 'Rött', 'Ska sparas i diariet.', 'Lämna in som .eml, PDF eller bild under Handling. Känsliga mejl ska aldrig skickas vidare med e-post.', harLi ? '/lamna-in?val=fil' : '', 'Gå till Handling')
        ));
        valYta.append(ritaKnapp('Osäker eller oklart om det behöver sparas', () =>
            visaSvar('sakerhet-GUL', 'Gult', 'Lämna in för bedömning.', 'Registratorn avgör om handlingen ska sparas i diariet. Du får besked med e-post.', harLi ? '/lamna-in?val=fil' : '', 'Gå till Handling')
        ));
        valYta.append(ritaKnapp('Tillbaka', ritaStart));
    };
    const fragaKrankning = () => {
        valYta.replaceChildren();
        svarYta.replaceChildren();
        const p = document.createElement('p');
        p.className = 'hjalp';
        p.textContent = 'Är händelsen allvarlig, upprepad (fler än en gång), eller handlar det om personal mot barn eller elev?';
        valYta.append(p);
        valYta.append(ritaKnapp('Ja — allvarlig, upprepad eller personal mot barn eller elev', () =>
            visaSvar('sakerhet-ROD', 'Rött', 'Måste anmälas (6 kap. 10 § skollagen).', 'Anmäl under Kränkning så att elevhälsan och rektorn får veta direkt. Gäller förskola, fritidshem och skola.', harAnmal ? '/lamna-in?val=elev' : '', 'Gå till Kränkning')
        ));
        valYta.append(ritaKnapp('Nej — enklare enstaka händelse eller vanlig småbarnskonflikt som löses på plats', () =>
            visaSvar('sakerhet-GRON', 'Grönt', 'Hanteras på plats (6 kap. 10 § 1 st.).', 'Enklare enstaka händelser och vanliga konflikter mellan små barn som du reder ut direkt behöver inte anmälas. Vill du att skolan ser om det händer igen: välj Kränkning och sedan Enstaka. Ingen får ett meddelande. Vid återkommande oro, använd Oro för barn eller elev.', harAnmal ? '/lamna-in?val=elev' : '', 'Gå till Kränkning')
        ));
        valYta.append(ritaKnapp('Tillbaka', ritaStart));
    };
    function ritaStart() {
        valYta.replaceChildren();
        svarYta.replaceChildren();
        if (harAnmal) {
            valYta.append(ritaKnapp('Kränkning eller trakasserier mot barn eller elev', fragaKrankning));
            valYta.append(ritaKnapp('Oro för barn eller elev (frånvaro, hälsa, hemmet, stöd)', () =>
                visaSvar('sakerhet-ROD', 'Rött', 'Anmäl till elevhälsan.', 'Misstänker du att ett barn far illa måste du också genast anmäla till socialtjänsten (29 kap. 13 § skollagen).', '/lamna-in?val=oro', 'Gå till Oro för barn eller elev')
            ));
            valYta.append(ritaKnapp('Olycksfall eller tillbud (skolgård, förskolegård, fritidshem, idrott)', () =>
                visaSvar('sakerhet-ROD', 'Rött', 'Registrera som Olycksfall.', 'Anmäl olyckan eller tillbudet i diariet.', '/lamna-in?val=olycka', 'Gå till Olycksfall')
            ));
        }
        if (harLi) {
            valYta.append(ritaKnapp('Mejl, SMS, bild, avtal eller protokoll', fragaDokument));
        }
        valYta.append(ritaKnapp('Jag behöver hämta uppgifter ur diariet för mitt arbete', () =>
            visaSvar('sakerhet-GUL', 'Behörighet', 'Begär uppgifter för ditt arbete.', 'Registratorn, rektorn eller elevhälsan prövar vad du behöver för ditt uppdrag.', '/lamna-in?val=tjanst', 'Gå till Hämta uppgifter')
        ));
    }
    ritaStart();
})();

// Snabbvalschips som fyller i en kort platsfras i ett textfält (P1-IMP-04, olycksfall; ingen inline-JS).
document.addEventListener('click', e => {
    const knapp = e.target.closest && e.target.closest('[data-fyll-text]');
    if (!knapp) return;
    const grupp = knapp.closest('[data-fyll-mal]');
    if (!grupp) return;
    const falt = document.getElementById(grupp.dataset.fyllMal);
    if (!falt) return;
    const text = knapp.dataset.fyllText || '';
    if (!text) return;
    const nu = falt.value || '';
    if (!nu.trim()) {
        falt.value = text;
    } else if (!nu.includes(text.trim())) {
        falt.value = text + nu;
    }
    falt.focus();
    falt.setSelectionRange(falt.value.length, falt.value.length);
});

// Bläddra per klass: den valda klassen är markerad (aria-pressed).
document.addEventListener('click', e => {
    const k = e.target.closest && e.target.closest('[data-klassknapp]');
    if (!k) return;
    k.parentElement.querySelectorAll('[data-klassknapp]').forEach(b => b.setAttribute('aria-pressed', String(b === k)));
});

// Huvudmans uppgifter från Skolverkets register (användaren 2026-10-23): de valda förslagen fylls i formuläret,
// som sparar sig självt (data-autospara lyssnar på input och change).
document.addEventListener('click', e => {
    const k = e.target.closest && e.target.closest('[data-hamta-fyll]');
    if (!k) return;
    const ruta = k.closest('.hamta-svar');
    // Bara de ibockade fälten ändras. Alla fylls i först, sedan sparar formuläret en gång: en sparning per fält
    // kunde skicka de gamla värdena för fälten som inte var ifyllda än, och komma fram sist (2026-10-24).
    const ifyllt = [];
    let sista = null;
    ruta.querySelectorAll('[data-hamta-falt]:checked').forEach(c => {
        const f = document.getElementById(c.dataset.hamtaFalt);
        if (!f || f.value === c.value) return;
        const etikett = (ruta.querySelector(`label[for="${c.id}"]`) || {}).textContent || c.dataset.hamtaFalt;
        ifyllt.push([etikett, c.value]);
        f.value = c.value; sista = f;
    });
    if (sista) sista.dispatchEvent(new Event('change', {bubbles: true}));
    ruta.replaceChildren();
    const p = document.createElement('div'); p.className = 'notis klar'; p.setAttribute('role', 'status');
    const n = ifyllt.length;
    const rub = document.createElement('p');
    rub.textContent = n ? `${n} ${n === 1 ? 'uppgift är ifylld' : 'uppgifter är ifyllda'} och sparas nu:` : 'Inget ändrades.';
    p.append(rub);
    if (n) {
        const ul = document.createElement('ul');
        for (const [e, v] of ifyllt) { const li = document.createElement('li'); const b = document.createElement('strong'); b.textContent = e + ': '; li.append(b, v); ul.append(li); }
        p.append(ul);
    }
    ruta.append(p);
});

// Rundturen (introduktionen, användaren 2026-10-23): en ruta som visar en sak i taget, med den delen av sidan upplyst.
// Stegen kommer från servern (tur.py, GET /api/tur) och kan gå över flera sidor: steget sparas i sessionStorage, och
// sidan dit steget hör laddas. Startar av sig själv första gången (body data-tur-auto), och med [data-tur-start].
// Tangentbord: pilarna och Enter går framåt och bakåt, Esc avslutar. Fokus stannar i rutan (aria-modal).
// 2026-10-24: menyvalet för sidan man är på lyses också upp ("Du är här"). En hög del rullas så att rubriken syns
// överst under menyraden, och det upplysta slutar vid menyradens underkant: menyn lyses inte upp av misstag.
(function () {
    const NYCKEL = 'autodiarium-tur';
    const SVG = 'http://www.w3.org/2000/svg';
    const csrf = () => (document.cookie.match(/(?:^|; )csrf=([^;]+)/) || [])[1] || '';
    const lagrat = () => { try { return JSON.parse(sessionStorage.getItem(NYCKEL)); } catch (_) { return null; } };
    const spara = s => { try { if (s) sessionStorage.setItem(NYCKEL, JSON.stringify(s)); else sessionStorage.removeItem(NYCKEL); } catch (_) {} };
    let steg = null, nr = 0, d = null, mal = null, forraFokus = null, ram = 0, nuHal = {}, tween = 0;

    async function hamta() {
        try {
            const r = await fetch('/api/tur', {headers: {'Accept': 'application/json'}});
            return r.ok ? (await r.json()).steg : null;
        } catch (_) { return null; }
    }
    function bygg() {
        const o = document.createElement('div');
        o.className = 'tur';
        const svg = document.createElementNS(SVG, 'svg');
        svg.setAttribute('class', 'tur-skugga'); svg.setAttribute('aria-hidden', 'true');
        const path = document.createElementNS(SVG, 'path');
        path.setAttribute('fill-rule', 'evenodd');
        svg.append(path);
        o.append(svg);
        o.insertAdjacentHTML('beforeend', '<div class="tur-ljus" aria-hidden="true"></div>' +
            '<div class="tur-har" aria-hidden="true"><span>Du är här</span></div>' +
            '<div class="tur-ruta" role="dialog" aria-modal="true" aria-labelledby="tur-rubrik" aria-describedby="tur-text">' +
            '<div class="tur-topp"><span class="tur-raknare"></span>' +
            '<button type="button" class="tur-stang">Avsluta rundturen</button></div>' +
            '<div class="tur-framsteg" aria-hidden="true"><span></span></div>' +
            '<h2 id="tur-rubrik" tabindex="-1"></h2><div id="tur-text" class="tur-text"></div>' +
            '<div class="tur-knappar"><button type="button" class="sekundar tur-tillbaka">Tillbaka</button>' +
            '<button type="button" class="tur-nasta">Nästa</button></div></div>');
        document.body.append(o);
        // Resten av sidan går inte att nå medan rutan är öppen (aria-modal räcker inte i alla skärmläsare).
        for (const c of document.body.children) if (c !== o && !c.inert) { c.inert = true; c.dataset.turInert = '1'; }
        const q = s => o.querySelector(s);
        const delar = {o, path, svg, ljus: q('.tur-ljus'), har: q('.tur-har'), ruta: q('.tur-ruta'), rubrik: q('#tur-rubrik'),
                       text: q('#tur-text'), raknare: q('.tur-raknare'), framsteg: q('.tur-framsteg span'),
                       tillbaka: q('.tur-tillbaka'), nasta: q('.tur-nasta'), stang: q('.tur-stang')};
        delar.nasta.addEventListener('click', () => ga(1));
        delar.tillbaka.addEventListener('click', () => ga(-1));
        delar.stang.addEventListener('click', () => avsluta());
        return delar;
    }
    const synlig = el => el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
    const huvud = () => document.querySelector('header.topp');
    // Menyvalet för sidan man är på (huvudmenyn eller ikonerna till höger).
    const aktivtVal = () => document.querySelector('header .nav a[aria-current="page"]');
    // Var menyraden slutar: det upplysta börjar inte ovanför den, utom när det som visas ligger i menyraden.
    function toppKant() {
        const h = huvud();
        if (!h) return 0;
        const p = getComputedStyle(h).position;
        return p === 'sticky' || p === 'fixed' ? Math.max(0, h.getBoundingClientRect().bottom) : 0;
    }
    function hal() {
        const vh = innerHeight, luft = 8, ut = [];
        let malRuta = null;
        if (mal && synlig(mal)) {
            const R = mal.getBoundingClientRect();
            const topp = mal.closest('header') ? 0 : toppKant();
            const top = Math.max(R.top, topp + 2), bottom = Math.min(R.bottom, vh - 2);
            if (bottom > top) malRuta = {top: top - luft, left: R.left - luft, right: R.right + luft, bottom: bottom + luft, r: 12};
        }
        const val = aktivtVal();
        let valRuta = null;
        if (mal && val && synlig(val) && !(mal.contains(val) || val.contains(mal))) {
            const R = val.getBoundingClientRect();
            const nav = val.closest('.nav');
            const navR = nav ? nav.getBoundingClientRect() : {left: 0, right: innerWidth};
            const vanster = Math.max(0, navR.left - 1), hoger = Math.min(innerWidth, navR.right + 1);
            if (R.left >= vanster && R.right <= hoger) {
                valRuta = {top: R.top - 4, left: R.left - 4, right: R.right + 4, bottom: R.bottom + 4, r: 10};
            }
        }
        if (malRuta) ut.push(malRuta);
        if (valRuta) ut.push(valRuta);
        return {malRuta, valRuta, ut};
    }
    function hal_d(h) {  // en rundad rektangel som hål i skuggan
        const {left: x0, top: y0, right: x1, bottom: y1} = h, r = Math.min(h.r, (x1 - x0) / 2, (y1 - y0) / 2);
        return `M${x0 + r} ${y0}H${x1 - r}A${r} ${r} 0 0 1 ${x1} ${y0 + r}V${y1 - r}A${r} ${r} 0 0 1 ${x1 - r} ${y1}` +
               `H${x0 + r}A${r} ${r} 0 0 1 ${x0} ${y1 - r}V${y0 + r}A${r} ${r} 0 0 1 ${x0 + r} ${y0}Z`;
    }
    function rita(lista, malRuta, valRuta) {
        const vw = innerWidth, vh = innerHeight;
        d.svg.setAttribute('width', vw); d.svg.setAttribute('height', vh);
        d.path.setAttribute('d', `M0 0H${vw}V${vh}H0Z` + lista.map(hal_d).join(''));
        const satt = (el, h) => {
            if (!h) { el.style.display = 'none'; return; }
            Object.assign(el.style, {display: 'block', top: h.top + 'px', left: h.left + 'px',
                                     width: (h.right - h.left) + 'px', height: (h.bottom - h.top) + 'px'});
        };
        satt(d.ljus, malRuta); satt(d.har, valRuta);
        const harText = d.har.querySelector('span');
        if (harText && valRuta) {
            harText.style.transform = '';
            const hr = harText.getBoundingClientRect();
            const dx = hr.right > vw - 8 ? (vw - 8 - hr.right) : (hr.left < 8 ? 8 - hr.left : 0);
            if (dx) harText.style.transform = `translateX(${Math.round(dx)}px)`;
        }
    }
    function placera(mjukt) {
        if (!d) return;
        const vw = innerWidth, vh = innerHeight;
        const {malRuta, valRuta, ut} = hal();
        cancelAnimationFrame(tween);
        // Mellan stegen glider det upplysta till sin nya plats; när sidan rullas följer det med direkt.
        const fran = nuHal;
        if (mjukt && !LUGN.matches && (fran.m || fran.v)) {
            const start = performance.now(), tid = 320;
            const mellan = (a, b, x) => a && b ? {top: a.top + (b.top - a.top) * x, left: a.left + (b.left - a.left) * x,
                right: a.right + (b.right - a.right) * x, bottom: a.bottom + (b.bottom - a.bottom) * x, r: b.r} : b;
            const steg_ = t => {
                const x = kurva(Math.min(1, (t - start) / tid));
                const m = mellan(fran.m, malRuta, x), v = mellan(fran.v, valRuta, x);
                rita([m, v].filter(Boolean), m, v);
                if (x < 1) tween = requestAnimationFrame(steg_);
            };
            tween = requestAnimationFrame(steg_);
        } else rita(ut, malRuta, valRuta);
        nuHal = {m: malRuta, v: valRuta};
        // Rutan: bredvid det upplysta på en bred skärm, annars längst ner (eller längst upp när det upplysta är nere).
        if (malRuta) {
            const r = malRuta;
            if (vw <= 640) {
                d.ruta.removeAttribute('style');
                const hog = r.bottom - r.top > vh * .5;
                d.ruta.dataset.lage = !hog && (r.top + r.bottom) / 2 > vh * .55 ? 'topp' : 'botten';
                return;
            }
            const h = d.ruta.offsetHeight, b = d.ruta.offsetWidth;
            let top;
            if (vh - r.bottom > h + 24) top = r.bottom + 12;
            else if (r.top - toppKant() > h + 24) top = r.top - 12 - h;
            else top = Math.max(16, vh - h - 16);
            // Får rutan inte plats över eller under, står den till höger: rubriker och tal står till vänster.
            const left = top === r.bottom + 12 || top === r.top - 12 - h ? Math.max(16, Math.min(r.left, vw - b - 16))
                : Math.max(16, vw - b - 16);
            d.ruta.dataset.lage = 'vid';
            Object.assign(d.ruta.style, {top: top + 'px', left: left + 'px'});
        } else {
            d.ruta.removeAttribute('style');
            d.ruta.dataset.lage = vw <= 640 ? 'botten' : 'mitt';
        }
    }
    const folj = () => { cancelAnimationFrame(ram); ram = requestAnimationFrame(() => placera(false)); };
    // Delen rullas så att rubriken står överst under menyraden. Då får rutan plats under den. Mitt på skärmen
    // hamnade rutan ofta ovanpå delen den förklarar (rita-V1, G32 i genomgången 2026-12-05).
    function visaDel(el) {
        rulla(el, 'start');
    }
    function visa(i) {
        const s = steg[i];
        nr = i; spara({nr: i});
        if (s.sida && s.sida !== location.pathname) { location.assign(s.sida); return; }
        if (!d) {
            forraFokus = document.activeElement;
            d = bygg();
            addEventListener('scroll', folj, {passive: true}); addEventListener('resize', folj);
            document.addEventListener('keydown', tangent, true);
        }
        d.raknare.textContent = `Steg ${i + 1} av ${steg.length}`;
        d.framsteg.style.width = Math.round((i + 1) / steg.length * 100) + '%';
        d.rubrik.textContent = s.rubrik;
        d.text.replaceChildren(...s.text.split('\n').map(t => { const p = document.createElement('p'); p.textContent = t; return p; }));
        d.tillbaka.hidden = i === 0;
        d.nasta.textContent = i === steg.length - 1 ? 'Klart' : (i === 0 ? 'Börja' : 'Nästa');
        stangUtfallda();
        mal = s.mal ? document.querySelector(s.mal) : null;
        if (mal && !synlig(mal)) {
            const fall = mal.closest('details:not([open])');  // delen ligger i en hopfälld del: fäll ut den
            if (fall && fall !== mal) { fall.dataset.tyst = '1'; fall.open = true; utfallda.push(fall); }
            if (!synlig(mal)) mal = null;
        }
        d.ruta.classList.remove('syns'); void d.ruta.offsetWidth; d.ruta.classList.add('syns');
        if (mal && !mal.closest('header') && getComputedStyle(mal).position !== 'fixed') visaDel(mal);
        else if (!mal) rulla(document.body, 'start');
        placera(true);
        setTimeout(() => placera(false), LUGN.matches ? 0 : 750);
        d.rubrik.focus({preventScroll: true});
    }
    function ga(steg_) {
        const i = nr + steg_;
        if (i < 0) return;
        if (i >= steg.length) { avsluta(); return; }
        visa(i);
    }
    // Det rundturen fällde ut fälls ihop igen, så att till exempel Fråga AI inte står öppen efteråt (G27).
    let utfallda = [];
    // tyst: rundturen öppnar och stänger, inte personen, så servern minns inget (data-minns, G27).
    const stangUtfallda = () => { for (const f of utfallda) if (f.open) { f.dataset.tyst = '1'; f.open = false; } utfallda = []; };
    function avsluta() {
        spara(null);
        stangUtfallda();
        cancelAnimationFrame(tween);
        if (d) { d.o.remove(); d = null; }
        nuHal = {};
        for (const c of document.querySelectorAll('[data-tur-inert]')) { c.inert = false; delete c.dataset.turInert; }
        removeEventListener('scroll', folj); removeEventListener('resize', folj);
        document.removeEventListener('keydown', tangent, true);
        delete document.body.dataset.turAuto;
        fetch('/api/tur/klar', {method: 'POST', headers: {'X-CSRF': csrf()}}).catch(() => {});
        if (forraFokus && forraFokus.focus) forraFokus.focus({preventScroll: true});
    }
    function tangent(e) {
        if (!d) return;
        // stopPropagation: sidans egen lyssnare stoppar rullningen vid varje tangent (rulla), och då stannade
        // sidan när man gick vidare med piltangenten.
        const klar = () => { e.preventDefault(); e.stopPropagation(); };
        if (e.key === 'Escape') { klar(); avsluta(); return; }
        if (e.key === 'ArrowRight' || (e.key === 'Enter' && e.target === d.rubrik)) { klar(); ga(1); return; }
        if (e.key === 'ArrowLeft') { klar(); ga(-1); return; }
        if (e.key === 'Tab') {  // fokus stannar i rutan
            const f = [...d.ruta.querySelectorAll('button:not([hidden])')];
            const forsta = f[0], sista = f[f.length - 1];
            if (!forsta) return;  // rutan är borta (till exempel borttagen ur sidan)
            if (!d.ruta.contains(document.activeElement)) { e.preventDefault(); forsta.focus(); }
            else if (e.shiftKey && document.activeElement === forsta) { e.preventDefault(); sista.focus(); }
            else if (!e.shiftKey && document.activeElement === sista) { e.preventDefault(); forsta.focus(); }
        }
    }
    async function starta(i) {
        steg = steg || await hamta();
        if (!steg || !steg.length) { spara(null); return; }
        visa(Math.min(Math.max(0, i || 0), steg.length - 1));
    }
    document.addEventListener('click', e => {
        const k = e.target.closest && e.target.closest('[data-tur-start]');
        if (!k) return;
        e.preventDefault();
        const meny = k.closest('details'); if (meny) meny.open = false;
        spara({nr: 0}); starta(0);
    });
    const pagaende = lagrat();
    if (pagaende) starta(pagaende.nr);
    else if (document.body.dataset.turAuto === '1') starta(0);
})();


// Rader i elevhälsans formulär (samtal, frågor, åtgärder): "Lägg till samtal" lägger till en rad ur en <template>,
// "Ta bort" tar bort raden, så många som behövs (användaren 2026-10-24 kväll). Raderna numreras om så att namnen
// alltid är samtal-0-, samtal-1-, ... utan hål, och rubrikerna "Samtal 1", "Samtal 2".
(function () {
    const numrera = fs => {
        const namn = fs.dataset.rader;
        const re = new RegExp('^(f-)?(rad-)?' + namn + '-(\\d+|__I__)');
        fs.querySelectorAll(':scope > .eht-rad').forEach((rad, i) => {
            rad.querySelectorAll('[name], [id], [for], [aria-labelledby]').forEach(el => {
                ['name', 'id', 'for', 'aria-labelledby'].forEach(a => {
                    const v = el.getAttribute(a);
                    if (v) el.setAttribute(a, v.replace(re, (m, f, r) => (f || '') + (r || '') + namn + '-' + i));
                });
            });
            const v = rad.getAttribute('aria-labelledby');
            if (v) rad.setAttribute('aria-labelledby', v.replace(re, 'rad-' + namn + '-' + i));
            const nr = rad.querySelector('.eht-rad-nr');
            if (nr) nr.textContent = i + 1;
        });
        const max = +fs.dataset.raderMax || 30;
        const ny = fs.querySelector('[data-rad-ny]');
        if (ny) ny.hidden = fs.querySelectorAll(':scope > .eht-rad').length >= max;
    };
    document.addEventListener('click', e => {
        const ny = e.target.closest && e.target.closest('[data-rad-ny]');
        if (ny) {
            const fs = ny.closest('fieldset[data-rader]');
            const mall = document.getElementById('rad-mall-' + fs.dataset.rader);
            const rad = mall.content.firstElementChild.cloneNode(true);
            fs.insertBefore(rad, mall);
            numrera(fs);
            const f = rad.querySelector('input, select, textarea');
            if (f) f.focus();
            return;
        }
        const bort = e.target.closest && e.target.closest('[data-rad-bort]');
        if (bort) {
            const fs = bort.closest('fieldset[data-rader]');
            const rad = bort.closest('.eht-rad');
            const nasta = rad.nextElementSibling;
            rad.remove();
            numrera(fs);
            const fokus = (nasta && nasta.classList.contains('eht-rad') ? nasta.querySelector('input, select, textarea') : null)
                || fs.querySelector('[data-rad-ny]');
            if (fokus) fokus.focus();
        }
    });
})();

// Fält som bara gäller en ärendetyp (användaren 2026-10-25: Vad gäller kränkningen? vid registreringen). Fältet syns
// och krävs bara när typen är vald; annars skickas det inte.
document.addEventListener('change', (e) => {
    const sel = e.target.closest('select[name=typ]');
    if (!sel || !sel.form) return;
    sel.form.querySelectorAll('[data-bara-typ]').forEach((rad) => {
        const visa = rad.dataset.baraTyp === sel.value;
        rad.hidden = !visa;
        rad.querySelectorAll('select, input').forEach((f) => {
            f.disabled = !visa;
            if (f.hasAttribute('data-krav-om-synlig')) f.required = visa;
        });
    });
});

/* Markdown-redigeraren (användaren 2026-11-03): en enkel WYSIWYG-yta i stället för textrutan för markdown. Textrutan
   (textarea[data-mkd]) finns kvar som formulärets fält: redigeraren skriver markdown till den vid varje ändring, och
   knappen Markdown visar den igen. Bara det som styrdokumenten använder: rubriker, stycken, fet och kursiv text,
   listor, tabeller, länkar, linjer. */
var MKD = (function () {
    // Markdown-redigeraren (användaren 2026-11-03: "minimalistisk och snabb wysiwyg", sedan "betydligt snyggare med
    // ikoner och även stöd för tabeller och allt annat som mkd stödjer"). Textrutan är kvar som formulärets fält och får
    // markdown vid varje ändring. Knappen Markdown visar och ändrar källtexten.
    function esc(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
    function saker(u) { return /^(https?:|mailto:|\/|#)/i.test(u); }
    function inline(s) {
        var sparat = [];
        function spara(html) { sparat.push(html); return "\u0001" + (sparat.length - 1) + "\u0002"; }
        s = s.replace(/\\([\\`*_{}\[\]()#+\-.!|~>])/g, function (_, c) { return spara(esc(c)); });
        s = s.replace(/`([^`]+)`/g, function (_, k) { return spara("<code>" + esc(k) + "</code>"); });
        s = esc(s);
        s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, function (m, t, u) { return saker(u) ? spara('<img src="' + u + '" alt="' + t + '">') : m; });
        s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, function (_, t, u) { return saker(u) ? '<a href="' + u + '">' + t + "</a>" : t; });
        s = s.replace(/\{\{\s*\w+\s*\}\}/g, '<mark class="mkd-lucka">$&</mark>');  // det som ska fyllas i syns
        s = s.replace(/\*\*([^*]+)\*\*|__([^_]+)__/g, function (_, a, b) { return "<strong>" + (a || b) + "</strong>"; });
        s = s.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?![*\w])/g, "$1<em>$2</em>");
        s = s.replace(/(^|[^_\w])_([^_\s][^_]*?)_(?![_\w])/g, "$1<em>$2</em>");
        s = s.replace(/~~([^~]+)~~/g, "<del>$1</del>");
        s = s.replace(/ *\n/g, "<br>");  // en radbrytning står kvar: PDF:en har samma rader som texten
        return s.replace(/\u0001(\d+)\u0002/g, function (_, n) { return sparat[+n]; });
    }
    function celler(rad) {
        return rad.trim().replace(/^\|/, "").replace(/(^|[^\\])\|$/, "$1").split(/(?<!\\)\|/).map(function (c) { return c.trim(); });
    }
    var SKILJE = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
    function lista(rader) {
        // rader: [{nivå, ordnad, text}] -> nästlade listor
        var html = "", stack = [];
        rader.forEach(function (r) {
            while (stack.length && stack[stack.length - 1].niva > r.niva) { html += "</li></" + stack.pop().tag + ">"; }
            var topp = stack[stack.length - 1];
            if (!topp || topp.niva < r.niva) {
                var tag = r.ordnad ? "ol" : "ul";
                html += "<" + tag + ">"; stack.push({ niva: r.niva, tag: tag });
            } else { html += "</li>"; }
            html += "<li>" + inline(r.text);
        });
        while (stack.length) { html += "</li></" + stack.pop().tag + ">"; }
        return html;
    }
    var BLOCKSTART = /^(#{1,6}\s|\s*\||\s*([-*+]|\d+[.)])\s+|\s*(-{3,}|\*{3,}|_{3,})\s*$|\s*>|\s*```)/;
    function tillHtml(md) {
        var rader = md.replace(/\r\n?/g, "\n").split("\n"), ut = [], i = 0;
        while (i < rader.length) {
            var l = rader[i];
            if (!l.trim()) { i++; continue; }
            var h = /^(#{1,6})\s+(.*?)(?:\s+#+)?\s*$/.exec(l);
            if (h) { ut.push("<h" + h[1].length + ">" + inline(h[2]) + "</h" + h[1].length + ">"); i++; continue; }
            if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(l)) { ut.push("<hr>"); i++; continue; }
            if (/^\s*```/.test(l)) {
                var kod = []; i++;
                while (i < rader.length && !/^\s*```\s*$/.test(rader[i])) { kod.push(rader[i]); i++; }
                i++;
                ut.push("<pre><code>" + esc(kod.join("\n")) + "</code></pre>"); continue;
            }
            if (/^\s*>/.test(l)) {
                var citat = [];
                while (i < rader.length && /^\s*>/.test(rader[i])) { citat.push(rader[i].replace(/^\s*> ?/, "")); i++; }
                ut.push("<blockquote>" + tillHtml(citat.join("\n")) + "</blockquote>"); continue;
            }
            if (/^\s*\|/.test(l)) {
                var t = [];
                while (i < rader.length && /^\s*\|/.test(rader[i])) { t.push(rader[i]); i++; }
                var rubrik = t.length > 1 && SKILJE.test(t[1]), just = rubrik ? celler(t[1]).map(function (c) {
                    return /^:-+:$/.test(c) ? "center" : /-:$/.test(c) ? "right" : /^:-/.test(c) ? "left" : "";
                }) : [];
                var tab = "<table>";
                t.forEach(function (r, n) {
                    if (rubrik && n === 1) return;
                    var tg = rubrik && n === 0 ? "th" : "td";
                    tab += "<tr>" + celler(r).map(function (c, k) {
                        return "<" + tg + (just[k] ? ' data-just="' + just[k] + '"' : "") + ">" + (inline(c.replace(/\\\|/g, "|")) || "<br>") + "</" + tg + ">";
                    }).join("") + "</tr>";
                });
                ut.push(tab + "</table>"); continue;
            }
            if (/^\s*([-*+]|\d+[.)])\s+/.test(l)) {
                var poster = [];
                while (i < rader.length && rader[i].trim()) {
                    var m = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(rader[i]);
                    if (m) poster.push({ niva: m[1].replace(/\t/g, "    ").length, ordnad: /\d/.test(m[2]), text: m[3] });
                    else if (poster.length && !BLOCKSTART.test(rader[i])) poster[poster.length - 1].text += " " + rader[i].trim();
                    else break;
                    i++;
                }
                ut.push(lista(poster)); continue;
            }
            var st = [];
            while (i < rader.length && rader[i].trim() && !BLOCKSTART.test(rader[i])) { st.push(rader[i]); i++; }
            // En lång rad som fortsätter på nästa är samma mening (texten är radbruten i mallen): ett mellanslag. En kort
            // rad är en egen rad, till exempel namnet under strecket för underskriften.
            var p = st[0].trim();
            for (var j = 1; j < st.length; j++) p += (st[j - 1].trim().length >= 80 && !/ {2}$/.test(st[j - 1]) ? " " : "\n") + st[j].trim();
            ut.push("<p>" + inline(p) + "</p>");
        }
        return ut.join("\n");
    }
    function rak(n) {  // texten i ett kodblock: <br> och <div> blir radbrytningar
        var s = "";
        n.childNodes.forEach(function (c) {
            if (c.nodeType === 3) s += c.nodeValue;
            else if (c.nodeType === 1 && c.tagName === "BR") s += "\n";
            else if (c.nodeType === 1) s += (c.tagName === "DIV" && s && !/\n$/.test(s) ? "\n" : "") + rak(c);
        });
        return s;
    }
    function omge(x, m) {  // **fet** med mellanslagen utanför markeringen
        var t = x.trim();
        if (!t) return x;
        return (/^\s/.test(x) ? " " : "") + m + t + m + (/\s$/.test(x) ? " " : "");
    }
    function inl(n) {
        var s = "";
        n.childNodes.forEach(function (c) {
            if (c.nodeType === 3) { s += c.nodeValue.replace(/\s+/g, " "); return; }
            if (c.nodeType !== 1) return;
            var t = c.tagName;
            if (t === "BR") { s += "\n"; return; }
            if (t === "IMG") { s += "![" + (c.getAttribute("alt") || "") + "](" + c.getAttribute("src") + ")"; return; }
            if (t === "CODE") { s += "`" + c.textContent + "`"; return; }
            if (/^(UL|OL|TABLE|H\d|P|HR|PRE|BLOCKQUOTE)$/.test(t)) return;
            var x = inl(c);
            if (t === "STRONG" || t === "B") s += omge(x, "**");
            else if (t === "EM" || t === "I") s += omge(x, "*");
            else if (t === "DEL" || t === "S" || t === "STRIKE") s += omge(x, "~~");
            else if (t === "A") s += c.getAttribute("href") ? "[" + x + "](" + c.getAttribute("href") + ")" : x;
            else s += x;
        });
        return s;
    }
    function listMd(n, djup) {
        var ut = [], nr = 1;
        n.childNodes.forEach(function (li) {
            if (li.nodeType !== 1) return;
            if (li.tagName === "UL" || li.tagName === "OL") { ut = ut.concat(listMd(li, djup + 1)); return; }  // indrag i Chrome
            if (li.tagName !== "LI") return;
            var markor = n.tagName === "OL" ? (nr++) + ". " : "- ";
            var text = inl(li).replace(/\s*\n\s*/g, " ").trim(), under = [];
            li.childNodes.forEach(function (c) {
                if (c.nodeType === 1 && (c.tagName === "UL" || c.tagName === "OL")) under = under.concat(listMd(c, djup + 1));
                else if (c.nodeType === 1 && /^(P|DIV)$/.test(c.tagName)) text = (text + " " + inl(c).trim()).trim();
            });
            ut.push("  ".repeat(djup) + markor + text);
            ut = ut.concat(under);
        });
        return ut;
    }
    function cell(td) { return inl(td).replace(/\s*\n\s*/g, " ").trim().replace(/\|/g, "\\|"); }
    function tabellMd(tab) {
        var trs = Array.prototype.slice.call(tab.querySelectorAll("tr"));
        if (!trs.length) return "";
        var n = Math.max.apply(null, trs.map(function (tr) { return tr.children.length; }));
        var rader = trs.map(function (tr) {
            var c = Array.prototype.map.call(tr.children, cell);
            while (c.length < n) c.push("");
            return "| " + c.join(" | ") + " |";
        });
        var forsta = trs[0].children, sk = [];
        for (var k = 0; k < n; k++) {
            var j = forsta[k] && forsta[k].dataset.just;
            sk.push(j === "center" ? ":---:" : j === "right" ? "---:" : j === "left" ? ":---" : "---");
        }
        rader.splice(1, 0, "| " + sk.join(" | ") + " |");
        return rader.join("\n");
    }
    function tillMd(rot) {
        var block = [];
        rot.childNodes.forEach(function (c) {
            if (c.nodeType === 3) { if (c.nodeValue.trim()) block.push(c.nodeValue.trim()); return; }
            if (c.nodeType !== 1) return;
            var t = c.tagName, h = /^H([1-6])$/.exec(t);
            if (h) { var x = inl(c).replace(/\s*\n\s*/g, " ").trim(); if (x) block.push("#".repeat(+h[1]) + " " + x); }
            else if (t === "UL" || t === "OL") { var l = listMd(c, 0); if (l.length) block.push(l.join("\n")); }
            else if (t === "HR") block.push("---");
            else if (t === "PRE") block.push("```\n" + rak(c).replace(/\n+$/, "") + "\n```");
            else if (t === "BLOCKQUOTE") {
                var inre = c.querySelector("p,h1,h2,h3,h4,h5,h6,ul,ol,table,pre,blockquote,hr") ? tillMd(c) : inl(c).trim();
                if (inre.trim()) block.push(inre.trim().split("\n").map(function (r) { return r ? "> " + r : ">"; }).join("\n"));
            }
            else if (t === "TABLE") { var tm = tabellMd(c); if (tm) block.push(tm); }
            else if (t === "BR") return;
            // Webbläsaren lägger ibland en lista i ett stycke (<p><ul>…</ul></p>): då är stycket bara ett skal.
            else if (c.querySelector(":scope > ul, :scope > ol, :scope > p, :scope > table, :scope > pre, :scope > blockquote, :scope > h1, :scope > h2, :scope > h3, :scope > h4, :scope > div")) {
                var inre2 = tillMd(c).trim(); if (inre2) block.push(inre2);
            }
            else {
                var p = inl(c).replace(/[ \t]*\n[ \t]*/g, "\n").trim();
                // Ett stycke som börjar som markdown för ett block (# , > , - , 1. , |) ska stå kvar som text.
                if (p) block.push(p.replace(/^(#{1,6}\s|>|[-*+]\s|\|)/, "\\$1").replace(/^(\d+)([.)]\s)/, "$1\\$2"));
            }
        });
        return block.join("\n\n") + "\n";
    }

    // Ikonerna: samma linjer som de andra ikonerna i diariet (_ikoner.html), i textens färg.
    var IKON = {
        bold: '<path d="M7 5h5.5a3.5 3.5 0 0 1 0 7H7z"/><path d="M7 12h6.5a3.5 3.5 0 0 1 0 7H7z"/>',
        italic: '<path d="M10 5h8"/><path d="M6 19h8"/><path d="M14 5l-4 14"/>',
        strike: '<path d="M4 12h16"/><path d="M16.5 7.5C16 6 14.3 5 12 5c-2.6 0-4.5 1.3-4.5 3.3 0 1.5 1 2.4 2.8 3"/><path d="M8 16.5c.5 1.5 2.2 2.5 4.3 2.5 2.6 0 4.5-1.3 4.5-3.3 0-.7-.2-1.3-.6-1.7"/>',
        kod: '<path d="M9 8l-4 4 4 4"/><path d="M15 8l4 4-4 4"/>',
        lank: '<path d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1"/><path d="M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1"/>',
        ul: '<path d="M9 6h11"/><path d="M9 12h11"/><path d="M9 18h11"/><circle cx="4.5" cy="6" r=".9"/><circle cx="4.5" cy="12" r=".9"/><circle cx="4.5" cy="18" r=".9"/>',
        ol: '<path d="M10 6h10"/><path d="M10 12h10"/><path d="M10 18h10"/><path d="M4 4.5h1.2V9"/><path d="M3.8 13.2a1.3 1.3 0 0 1 2.4.6c0 .9-2.4 1.6-2.4 2.9h2.6"/>',
        indrag: '<path d="M4 5h16"/><path d="M11 10h9"/><path d="M11 14h9"/><path d="M4 19h16"/><path d="M4 9.5l3 2.5-3 2.5"/>',
        utdrag: '<path d="M4 5h16"/><path d="M11 10h9"/><path d="M11 14h9"/><path d="M4 19h16"/><path d="M7 9.5L4 12l3 2.5"/>',
        citat: '<path d="M5 18c2.5-.8 4-2.8 4-5.5V7H5v5h4"/><path d="M15 18c2.5-.8 4-2.8 4-5.5V7h-4v5h4"/>',
        kodblock: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M10 10l-2 2 2 2"/><path d="M14 10l2 2-2 2"/>',
        linje: '<path d="M3 12h18"/><path d="M8 7h8" opacity=".45"/><path d="M8 17h8" opacity=".45"/>',
        tabell: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17"/><path d="M3.5 14.5h17"/><path d="M9.5 9.5v10"/><path d="M15 9.5v10"/>',
        angra: '<path d="M9 14L4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
        gorom: '<path d="M15 14l5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
        markdown: '<rect x="2.5" y="5.5" width="19" height="13" rx="2"/><path d="M6 15V9l2.5 3L11 9v6"/><path d="M16.5 9v6"/><path d="M14.5 13l2 2 2-2"/>',
        radUnder: '<rect x="3.5" y="4.5" width="17" height="9" rx="1.5"/><path d="M12 16.5v5"/><path d="M9.5 19h5"/>',
        kolHoger: '<rect x="3.5" y="3.5" width="9" height="17" rx="1.5"/><path d="M16.5 12h5"/><path d="M19 9.5v5"/>',
        radBort: '<rect x="3.5" y="4.5" width="17" height="9" rx="1.5"/><path d="M9.5 19h5"/>',
        kolBort: '<rect x="3.5" y="3.5" width="9" height="17" rx="1.5"/><path d="M16.5 12h5"/>',
        tabellBort: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M9 10l6 6"/><path d="M15 10l-6 6"/>'
    };
    function svg(namn) {
        return '<svg class="ikon-svg" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" ' +
               'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + IKON[namn] + "</svg>";
    }
    // [kommando, namn på knappen, ikon, kortkommando]. null: ett avstånd mellan grupperna.
    var KNAPPAR = [
        ["bold", "Fet", "bold", "Ctrl+B"], ["italic", "Kursiv", "italic", "Ctrl+I"], ["strike", "Genomstruken", "strike"],
        ["kod", "Kod i texten", "kod"], ["lank", "Länk", "lank", "Ctrl+K"], null,
        ["ul", "Punktlista", "ul"], ["ol", "Numrerad lista", "ol"], ["utdrag", "Minska indraget", "utdrag", "Shift+Tab"],
        ["indrag", "Öka indraget", "indrag", "Tab"], null,
        ["citat", "Citat", "citat"], ["kodblock", "Kodblock", "kodblock"], ["linje", "Avdelare", "linje"], ["tabell", "Tabell", "tabell"], null,
        ["undo", "Ångra", "angra", "Ctrl+Z"], ["redo", "Gör om", "gorom", "Ctrl+Y"]
    ];
    var STILAR = [["p", "Text"], ["h1", "Rubrik"], ["h2", "Mellanrubrik"], ["h3", "Underrubrik"], ["h4", "Rubrik 4"]];
    var TABELLKNAPPAR = [["radUnder", "Ny rad under", "Ny rad"], ["kolHoger", "Ny kolumn till höger", "Ny kolumn"],
                         ["radBort", "Ta bort raden", "Ta bort rad"], ["kolBort", "Ta bort kolumnen", "Ta bort kolumn"],
                         ["tabellBort", "Ta bort tabellen", "Ta bort tabell"]];

    function knapp(namn, ikon, kort, klass) {
        var b = document.createElement("button"); b.type = "button"; b.className = "mkd-knapp" + (klass ? " " + klass : "");
        b.innerHTML = svg(ikon); b.setAttribute("aria-label", namn); b.title = namn + (kort ? " (" + kort + ")" : "");
        b.addEventListener("mousedown", function (e) { e.preventDefault(); });  // markeringen i ytan står kvar
        return b;
    }
    function starta(ta) {
        if (ta.dataset.mkdKlar) return;
        ta.dataset.mkdKlar = "1";
        var ram = document.createElement("div"); ram.className = "mkd";
        var rad = document.createElement("div"); rad.className = "mkd-verktyg"; rad.setAttribute("role", "toolbar");
        rad.setAttribute("aria-label", "Formatera texten");
        var yta = document.createElement("div"); yta.className = "mkd-yta"; yta.contentEditable = "true";
        yta.setAttribute("role", "textbox"); yta.setAttribute("aria-multiline", "true"); yta.spellcheck = true;
        var etikett = ta.id && document.querySelector('label[for="' + ta.id + '"]');
        if (etikett) { etikett.id = etikett.id || ta.id + "-etikett"; yta.setAttribute("aria-labelledby", etikett.id); }
        yta.innerHTML = tillHtml(ta.value);
        var fot = document.createElement("div"); fot.className = "mkd-fot";
        function rakna() { fot.textContent = (yta.textContent.match(/\S+/g) || []).length + " ord"; }
        function synka() { ta.value = tillMd(yta); ta.dispatchEvent(new Event("input", { bubbles: true })); rakna(); }
        function kor(c, v) { yta.focus(); document.execCommand(c, false, v === undefined ? null : v); }
        function blockFor(n) {
            while (n && n !== yta) { if (n.nodeType === 1 && /^(P|H[1-6]|PRE|BLOCKQUOTE|LI|DIV|TD|TH)$/.test(n.tagName)) return n; n = n.parentNode; }
            return null;
        }
        function inne(tag) {
            var s = window.getSelection(); if (!s.rangeCount) return null;
            var n = s.getRangeAt(0).startContainer;
            while (n && n !== yta) { if (n.nodeType === 1 && n.tagName === tag) return n; n = n.parentNode; }
            return null;
        }
        function cellNu() { return inne("TD") || inne("TH"); }
        function iCell(td) {
            var r = document.createRange(); r.selectNodeContents(td); r.collapse(false);
            var s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
        }

        // Stil: Text, Rubrik, Mellanrubrik, Underrubrik.
        var stil = document.createElement("select"); stil.className = "mkd-stil"; stil.setAttribute("aria-label", "Stil");
        STILAR.forEach(function (s) { var o = document.createElement("option"); o.value = s[0]; o.textContent = s[1]; stil.appendChild(o); });
        stil.addEventListener("change", function () {
            if (sparad) { var s = window.getSelection(); s.removeAllRanges(); s.addRange(sparad); }
            kor("formatBlock", "<" + stil.value + ">"); synka(); lage();
        });
        rad.appendChild(stil);
        var avst = document.createElement("span"); avst.className = "mkd-avstand"; rad.appendChild(avst);

        // Länken: en liten ruta under verktygsraden, i stället för en ruta från webbläsaren.
        var lankRuta = document.createElement("div"); lankRuta.className = "mkd-lankruta"; lankRuta.hidden = true;
        lankRuta.innerHTML = '<label>Adress <input type="url" placeholder="https://…" autocomplete="off"></label>' +
            '<button type="button" class="liten mkd-lank-ok">Lägg till länken</button>' +
            '<button type="button" class="liten sekundar mkd-lank-bort">Ta bort länken</button>' +
            '<button type="button" class="liten sekundar mkd-lank-avbryt">Avbryt</button>';
        var lankFalt = lankRuta.querySelector("input"), sparad = null;
        function oppnaLank() {
            var s = window.getSelection(); sparad = s.rangeCount ? s.getRangeAt(0).cloneRange() : null;
            var a = inne("A"); lankFalt.value = a ? a.getAttribute("href") : "";
            lankRuta.querySelector(".mkd-lank-bort").hidden = !a;
            lankRuta.hidden = false; lankFalt.focus(); lankFalt.select();
        }
        function stangLank() { lankRuta.hidden = true; if (sparad) { yta.focus(); var s = window.getSelection(); s.removeAllRanges(); s.addRange(sparad); } }
        function laggLank() {
            var u = lankFalt.value.trim();
            if (u && !saker(u) && !/^[\w.-]+\.[a-z]{2,}/i.test(u)) { lankFalt.setCustomValidity("Skriv en adress som börjar med https://"); lankFalt.reportValidity(); return; }
            if (u && !saker(u)) u = "https://" + u;
            stangLank();
            if (!u) return;
            if (sparad && sparad.collapsed && !inne("A")) document.execCommand("insertHTML", false, '<a href="' + esc(u) + '">' + esc(u) + "</a>");
            else kor("createLink", u);
            synka();
        }
        lankFalt.addEventListener("input", function () { lankFalt.setCustomValidity(""); });
        lankFalt.addEventListener("keydown", function (e) {
            if (e.key === "Enter") { e.preventDefault(); if (!komponerar(e)) laggLank(); }
            if (e.key === "Escape") { e.preventDefault(); stangLank(); }
        });
        lankRuta.querySelector(".mkd-lank-ok").addEventListener("click", laggLank);
        lankRuta.querySelector(".mkd-lank-avbryt").addEventListener("click", stangLank);
        lankRuta.querySelector(".mkd-lank-bort").addEventListener("click", function () { stangLank(); kor("unlink"); synka(); });

        function vaxla(tag) {  // citat och kodblock: på och av
            var b = inne(tag.toUpperCase());
            if (!b) { kor("formatBlock", "<" + tag + ">"); return; }
            var p;
            if (tag === "pre") { p = document.createElement("p"); p.innerHTML = esc(rak(b)).replace(/\n/g, "<br>") || "<br>"; b.replaceWith(p); }
            else if (b.querySelector("p,h1,h2,h3,h4,h5,h6,ul,ol,table,pre")) { p = b.firstElementChild; b.replaceWith.apply(b, Array.prototype.slice.call(b.childNodes)); }
            else { p = document.createElement("p"); while (b.firstChild) p.appendChild(b.firstChild); if (!p.firstChild) p.innerHTML = "<br>"; b.replaceWith(p); }
            if (p) iCell(p);
        }
        function kodITexten() {
            var c = inne("CODE");
            if (c && c.parentNode.tagName !== "PRE") { c.replaceWith(document.createTextNode(c.textContent)); return; }
            var t = window.getSelection().toString();
            document.execCommand("insertHTML", false, "<code>" + esc(t || "kod") + "</code>&#8203;");
        }
        function nyTabell() {
            var td = "<td><br></td>";
            kor("insertHTML", '<table data-ny="1"><tr><th><br></th><th><br></th><th><br></th></tr><tr>' + td + td + td + "</tr><tr>" +
                td + td + td + "</tr></table><p><br></p>");
            var ny = yta.querySelector("table[data-ny]");
            if (ny) { ny.removeAttribute("data-ny"); iCell(ny.querySelector("th")); }
        }
        var GOR = {
            bold: function () { kor("bold"); }, italic: function () { kor("italic"); }, strike: function () { kor("strikeThrough"); },
            kod: kodITexten, lank: oppnaLank,
            ul: function () { kor("insertUnorderedList"); }, ol: function () { kor("insertOrderedList"); },
            // Indrag bara i listor: utanför en lista gör webbläsaren ett citat av det.
            indrag: function () { if (inne("LI")) kor("indent"); }, utdrag: function () { if (inne("LI")) kor("outdent"); },
            citat: function () { vaxla("blockquote"); }, kodblock: function () { vaxla("pre"); },
            linje: function () { kor("insertHorizontalRule"); }, tabell: nyTabell,
            undo: function () { kor("undo"); }, redo: function () { kor("redo"); }
        };
        KNAPPAR.forEach(function (k) {
            if (!k) { var a = document.createElement("span"); a.className = "mkd-avstand"; rad.appendChild(a); return; }
            var b = knapp(k[1], k[2], k[3], "mkd-" + k[0]); b.dataset.mkd = k[0];
            if (!/^(undo|redo|lank|linje|tabell|indrag|utdrag)$/.test(k[0])) b.setAttribute("aria-pressed", "false");
            b.addEventListener("click", function () { GOR[k[0]](); if (k[0] !== "lank") { synka(); lage(); } });
            rad.appendChild(b);
        });
        var kalla = knapp("Markdown", "markdown", null, "mkd-kalla");
        kalla.insertAdjacentHTML("beforeend", '<span class="mkd-kalla-namn">Markdown</span>');
        kalla.title = "Visa och ändra texten som markdown"; kalla.setAttribute("aria-pressed", "false");
        kalla.addEventListener("click", function () {
            var visa = ram.classList.toggle("visar-kalla");
            kalla.setAttribute("aria-pressed", visa ? "true" : "false");
            if (visa) { synka(); ta.focus(); } else { yta.innerHTML = tillHtml(ta.value); synka(); yta.focus(); }
        });
        rad.appendChild(kalla);

        // Tabellens verktyg syns när markören står i en tabell.
        var tabRad = document.createElement("div"); tabRad.className = "mkd-tabellrad"; tabRad.hidden = true;
        tabRad.setAttribute("role", "toolbar"); tabRad.setAttribute("aria-label", "Tabellen");
        tabRad.insertAdjacentHTML("beforeend", '<span class="mkd-tabellrad-namn">Tabellen</span>');
        var TAB = {
            radUnder: function (td) {
                var tr = td.parentNode, ny = document.createElement("tr");
                for (var k = 0; k < tr.children.length; k++) { var c = document.createElement("td"); c.innerHTML = "<br>"; ny.appendChild(c); }
                tr.after(ny); iCell(ny.children[Math.min(td.cellIndex, ny.children.length - 1)]);
            },
            kolHoger: function (td) {
                var i = td.cellIndex;
                td.closest("table").querySelectorAll("tr").forEach(function (tr) {
                    var c = document.createElement(tr.children[0] && tr.children[0].tagName === "TH" ? "th" : "td"); c.innerHTML = "<br>";
                    if (tr.children[i]) tr.children[i].after(c); else tr.appendChild(c);
                });
                iCell(td.nextElementSibling);
            },
            radBort: function (td) {
                var tr = td.parentNode, tab = tr.closest("table");
                if (tab.querySelectorAll("tr").length < 2) { TAB.tabellBort(td); return; }
                var ny = tr.nextElementSibling || tr.previousElementSibling; tr.remove();
                if (ny) iCell(ny.children[Math.min(td.cellIndex, ny.children.length - 1)] || ny.children[0]);
            },
            kolBort: function (td) {
                var i = td.cellIndex, tab = td.closest("table");
                if (td.parentNode.children.length < 2) { TAB.tabellBort(td); return; }
                tab.querySelectorAll("tr").forEach(function (tr) { if (tr.children[i]) tr.children[i].remove(); });
                var forsta = tab.querySelector("tr").children[Math.max(0, i - 1)]; if (forsta) iCell(forsta);
            },
            tabellBort: function (td) {
                var tab = td.closest("table"), p = document.createElement("p"); p.innerHTML = "<br>";
                tab.replaceWith(p); iCell(p);
            }
        };
        TABELLKNAPPAR.forEach(function (k) {
            var b = knapp(k[1], k[0], null, "mkd-" + k[0]);
            b.insertAdjacentHTML("beforeend", "<span>" + k[2] + "</span>");
            b.addEventListener("click", function () { var td = cellNu(); if (td) { TAB[k[0]](td); synka(); lage(); } });
            tabRad.appendChild(b);
        });

        function lage() {
            var s = window.getSelection();
            if (!s.rangeCount || !yta.contains(s.anchorNode)) return;
            sparad = s.getRangeAt(0).cloneRange();
            rad.querySelectorAll("[aria-pressed][data-mkd]").forEach(function (b) {
                var k = b.dataset.mkd, pa = false;
                try {
                    if (k === "bold" || k === "italic") pa = document.queryCommandState(k);
                    else if (k === "strike") pa = document.queryCommandState("strikeThrough");
                    else if (k === "ul") pa = document.queryCommandState("insertUnorderedList");
                    else if (k === "ol") pa = document.queryCommandState("insertOrderedList");
                    else if (k === "kod") pa = !!inne("CODE") && !inne("PRE");
                    else if (k === "citat") pa = !!inne("BLOCKQUOTE");
                    else if (k === "kodblock") pa = !!inne("PRE");
                } catch (e) { pa = false; }
                b.setAttribute("aria-pressed", pa ? "true" : "false");
            });
            var b = blockFor(s.anchorNode), v = b && /^H[1-4]$/.test(b.tagName) ? b.tagName.toLowerCase() : "p";
            stil.value = v; stil.disabled = !!cellNu() || !!inne("PRE");
            tabRad.hidden = !cellNu();
        }
        // Markdown medan man skriver: "## " blir en mellanrubrik, "- " en punktlista, "1. " en numrerad lista, "> " ett citat.
        function genvag() {
            var s = window.getSelection(); if (!s.rangeCount || !s.isCollapsed) return false;
            var b = blockFor(s.anchorNode); if (!b || /^(LI|TD|TH|PRE)$/.test(b.tagName)) return false;
            var t = b.textContent.replace(/\u00a0/g, " "), m = /^(#{1,4}|[-*+]|1[.)]|>|```)$/.exec(t);
            if (!m) return false;
            b.innerHTML = "<br>"; iCell(b);
            var g = m[1];
            if (g[0] === "#") kor("formatBlock", "<h" + g.length + ">");
            else if (g === ">") kor("formatBlock", "<blockquote>");
            else if (g === "```") kor("formatBlock", "<pre>");
            else if (/\d/.test(g)) kor("insertOrderedList"); else kor("insertUnorderedList");
            return true;
        }
        yta.addEventListener("keydown", function (e) {
            var mod = e.ctrlKey || e.metaKey;
            if (mod && e.key.toLowerCase() === "k") { e.preventDefault(); oppnaLank(); return; }
            if (mod && e.altKey && /^[0-4]$/.test(e.key)) {
                e.preventDefault(); kor("formatBlock", e.key === "0" ? "<p>" : "<h" + e.key + ">"); synka(); lage(); return;
            }
            if (e.key === " " && !mod && genvag()) { e.preventDefault(); synka(); lage(); return; }
            if (e.key === "Tab") {
                var td = cellNu();
                if (td) {
                    e.preventDefault();
                    var alla = Array.prototype.slice.call(td.closest("table").querySelectorAll("th,td")), i = alla.indexOf(td);
                    if (e.shiftKey) { if (i > 0) iCell(alla[i - 1]); }
                    else if (i < alla.length - 1) iCell(alla[i + 1]); else { TAB.radUnder(td); synka(); }
                    lage(); return;
                }
                if (inne("LI")) { e.preventDefault(); kor(e.shiftKey ? "outdent" : "indent"); synka(); lage(); }
            }
        });
        yta.addEventListener("input", synka);
        document.addEventListener("selectionchange", lage);
        // Klistras något in blir det vanlig text: ingen formatering eller kod från andra program följer med.
        yta.addEventListener("paste", function (e) {
            e.preventDefault();
            document.execCommand("insertText", false, (e.clipboardData || window.clipboardData).getData("text/plain"));
        });
        try { document.execCommand("defaultParagraphSeparator", false, "p"); } catch (e) { /* äldre webbläsare */ }
        ta.parentNode.insertBefore(ram, ta);
        ram.appendChild(rad); ram.appendChild(lankRuta); ram.appendChild(tabRad); ram.appendChild(yta); ram.appendChild(ta); ram.appendChild(fot);
        ta.classList.add("mkd-kalla-text");
        ta.removeAttribute("required");  // en dold ruta kan inte visa felet; servern säger till om texten är tom
        rakna();
        var form = ta.closest("form");
        if (form) form.addEventListener("submit", function () { if (!ram.classList.contains("visar-kalla")) synka(); }, true);
    }
    function alla(rot) { (rot || document).querySelectorAll("textarea[data-mkd]").forEach(starta); }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { alla(); }); else alla();
    document.addEventListener("htmx:load", function (e) { alla(e.target); });
    return { tillHtml: tillHtml, tillMd: tillMd };
})();

// Fält som bara gäller en viss typ av ärende (personuppgiftsincident: när skolan fick veta, användaren 2026-11-04).
document.querySelectorAll('select[data-visa-for-typ]').forEach(sel => {
    const form = sel.closest('form');
    const rubrik = form && form.querySelector('input[name="rubrik"]');
    const STANDARD_GDPR = 'Begäran om radering enligt GDPR';
    const visa = () => {
        form.querySelectorAll('[data-bara-for-typ]').forEach(el => {
            el.hidden = !el.dataset.baraForTyp.split(' ').includes(sel.value);  // flera typer med mellanslag (K8)
        });
        if (rubrik) {
            if (sel.value === 'GDPR_RADERING' && !rubrik.value.trim()) {
                rubrik.value = STANDARD_GDPR;
                rubrik.dataset.autoRubrik = '1';
            } else if (sel.value !== 'GDPR_RADERING' && rubrik.dataset.autoRubrik === '1' && rubrik.value === STANDARD_GDPR) {
                rubrik.value = '';
                delete rubrik.dataset.autoRubrik;
            }
        }
    };
    sel.addEventListener('change', visa);
    visa();
});

// Stänger en ruta som inte längre gäller, till exempel AI-stödets läge när AI-stödet har varit nere länge
// (användaren 2026-11-09). data-dolj-narmaste är väljaren för rutan som ska bort.
document.addEventListener('click', e => {
    const k = e.target.closest && e.target.closest('[data-dolj-narmaste]');
    if (!k) return;
    const ruta = k.closest(k.dataset.doljNarmaste);
    if (ruta) ruta.remove();
});

// ===== Kommentarer på en begäran: knappen säger att den också flyttar begäran (användaren 2026-11-12) =====
// Väljer man en person sparas kommentaren OCH begäran flyttas, men knappen sade bara "Spara kommentaren".
// Ingen inline-JS i mallen (CSP): texten byts här.
document.addEventListener('change', e => {
    const val = e.target.closest && e.target.closest('#k-tilldela');
    if (!val) return;
    const knapp = document.querySelector('[data-tilldela-knapp]');
    if (!knapp) return;
    const standard = knapp.dataset.standard || knapp.textContent;
    const opt = val.options[val.selectedIndex];
    const namn = opt && opt.value ? opt.text.split(' (')[0].trim() : '';
    knapp.textContent = namn ? `Spara kommentaren och be ${namn} ta hand om begäran` : standard;
});

// Tabeller som är bredare än sin ruta (oftast på en mobil): rutan går att nå med Tab och rulla med piltangenterna, och
// skärmläsaren hör vad den innehåller. Rutor som inte rullar får inget extra tabbstopp (responsive-table, 2026-11-14).
(function () {
    const rubrikFore = el => {
        let namn = '';
        document.querySelectorAll('main h1, main h2, main h3').forEach(h => {
            if (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) namn = h.textContent;
        });
        return namn.replace(/\s+/g, ' ').trim();
    };
    const kolla = r => {
        if (!r) return;
        const rullar = r.clientWidth > 0 && r.scrollWidth > r.clientWidth;
        if (rullar && !r.dataset.rullbar) {
            r.dataset.rullbar = '1';
            r.tabIndex = 0;
            r.setAttribute('role', 'region');
            const t = r.querySelector('caption')?.textContent.trim() || rubrikFore(r);
            r.setAttribute('aria-label', (t ? t + '. ' : '') + 'Tabellen går att rulla i sidled.');
        } else if (!rullar && r.dataset.rullbar) {
            delete r.dataset.rullbar;
            ['tabindex', 'role', 'aria-label'].forEach(a => r.removeAttribute(a));
        }
    };
    // Både rutan och tabellen bevakas: rutan ändras med fönstret, tabellen när innehållet ändras.
    const vakt = 'ResizeObserver' in window ? new ResizeObserver(poster => poster.forEach(p =>
        kolla(p.target.closest('.tabellram, .tabellrull')))) : null;
    const leta = () => document.querySelectorAll('.tabellram, .tabellrull').forEach(r => {
        kolla(r);
        if (!vakt || r.dataset.vaktad) return;
        r.dataset.vaktad = '1';
        vakt.observe(r);
        if (r.firstElementChild) vakt.observe(r.firstElementChild);
    });
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', leta); else leta();
    window.addEventListener('load', leta);
    document.addEventListener('toggle', e => {
        if (e.target && e.target.tagName === 'DETAILS' && e.target.open) leta();
    }, true);
    document.addEventListener('htmx:afterSettle', leta);
})();


// U10 (användaren 2026-11-14): efter Spara och godkänn står handlingen kvar en stund i listan Att granska med en bock,
// glider sedan ut och försvinner. Nästa handling lyser upp och får fokus, så att man ser var man fortsätter.
// Med minskad rörelse: ingen glidning, bara en kort toning. Kvittot ("Klart. …") läses upp som förut.
(() => {
    const rad = document.querySelector('tr[data-nyss-godkand]');
    const u = new URL(location.href);
    if (u.searchParams.has('nyss')) { u.searchParams.delete('nyss'); history.replaceState(history.state, '', u.toString()); }
    if (!rad) return;
    const lugn = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const nasta = document.querySelector('tr[data-nasta]');
    setTimeout(() => {
        rad.classList.add('bort');
        setTimeout(() => {
            rad.remove();
            if (!nasta) return;
            nasta.classList.add('nasta-markerad');
            const lank = nasta.querySelector('td.k-rubrik a');
            if (lank) lank.focus({ preventScroll: true });
            setTimeout(() => nasta.classList.remove('nasta-markerad'), 2600);
        }, lugn ? 250 : 520);
    }, lugn ? 1400 : 1100);
})();

// P2-EXT-03: massmarkering i /sok (markera alla + räkna valda). Fungerar även utan skript.
(() => {
    const uppdatera = () => {
        const form = document.getElementById('massa-form');
        if (!form) return;
        const rutor = Array.from(form.querySelectorAll('input.massa-check'));
        const valda = rutor.filter(el => el.checked).length;
        const alla = document.getElementById('massa-alla');
        if (alla) {
            alla.checked = rutor.length > 0 && valda === rutor.length;
            alla.indeterminate = valda > 0 && valda < rutor.length;
        }
        const etikett = document.getElementById('massa-vald-antal');
        if (etikett) {
            etikett.textContent = valda
                ? `${valda} ${valda === 1 ? 'handling markerad' : 'handlingar markerade'}`
                : 'Markera handlingar nedan för massåtgärd';
        }
        const rad = document.getElementById('massa-rad');
        if (rad) rad.classList.toggle('har-val', valda > 0);
    };
    document.addEventListener('change', ev => {
        const t = ev.target;
        if (!t) return;
        if (t.id === 'massa-alla') {
            const form = document.getElementById('massa-form');
            if (!form) return;
            form.querySelectorAll('input.massa-check').forEach(el => { el.checked = t.checked; });
            uppdatera();
        } else if (t.classList && t.classList.contains('massa-check')) {
            uppdatera();
        }
    });
    document.addEventListener('htmx:afterSettle', uppdatera);
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', uppdatera); else uppdatera();
})();

// Idag -> Att granska ("Godkänn markerade") och /tjanst/{id} ("Lämna ut de valda"):
// håll knappen inaktiv när 0 rader är ikryssade och visa löpande antal. Fungerar även utan skript.
(() => {
    const synkaKnapp = (formId, btnId, checkSel, basText, tomTitel, vaxlaSekundar = false) => {
        const form = document.getElementById(formId);
        const btn = document.getElementById(btnId);
        if (!form || !btn) return;
        const valda = form.querySelectorAll(checkSel + ':checked').length;
        btn.disabled = valda === 0;
        btn.textContent = valda > 0 ? `${basText} (${valda})` : basText;
        if (valda === 0) btn.title = tomTitel; else btn.removeAttribute('title');
        if (vaxlaSekundar) btn.classList.toggle('sekundar', valda === 0);
    };
    // G33 (rita-U1, 2026-12-05): en grön rad som man kryssade ur ska vara urkryssad också efter en omladdning.
    // Servern kryssar i de gröna; de som man kryssade ur sparas i sessionStorage och kryssas ur igen.
    const URKRYSSADE = 'granska-urkryssade';
    const urkryssade = () => {
        try { return new Set(JSON.parse(sessionStorage.getItem(URKRYSSADE) || '[]')); } catch (e) { return new Set(); }
    };
    const spara = (s) => { try { sessionStorage.setItem(URKRYSSADE, JSON.stringify([...s])); } catch (e) { /* privat läge */ } };
    const uppdatera = () => {
        const ur = urkryssade();
        document.querySelectorAll('#granska-form input.granska-check').forEach(el => { if (ur.has(el.value)) el.checked = false; });
        synkaKnapp('granska-form', 'btn-godkann-markerade', 'input.granska-check',
            'Godkänn markerade', 'Kryssa i minst en handling i listan ovan', false);
        synkaKnapp('tjanst-lamna', 'btn-tjanst-lamna', '#tjanst-urval input[type=checkbox][name=handling_id]',
            'Lämna ut de valda', 'Välj minst en handling i urvalet ovan', true);
    };
    document.addEventListener('change', ev => {
        const t = ev.target;
        if (t && t.matches && t.matches('input.granska-check')) {
            const ur = urkryssade();
            if (t.checked) ur.delete(t.value); else ur.add(t.value);
            spara(ur);
        }
        if (t && t.matches && (t.matches('input.granska-check') || t.matches('#tjanst-urval input[type=checkbox][name=handling_id]'))) {
            uppdatera();
        }
    });
    document.addEventListener('htmx:afterSettle', uppdatera);
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', uppdatera); else uppdatera();
})();


// Tvåstegsformulär för tjänsteanteckning (TA2–TA4, beslut av användaren 2026-12-07):
// Från start syns bara Anteckning. Vid Fortsätt analyserar lokalt AI-stöd texten, visar föreslagen formulering,
// fyller i fält som framgår och markerar tydligt alla obligatoriska fält som saknar uppgifter.
(() => {
    const OBLIG = ['typ', 'datum', 'klockslag', 'rubrik', 'med_vem', 'nasta_steg'];
    const ETIKETT = {
        typ: 'Vad gäller det?',
        datum: 'Datum',
        klockslag: 'Klockslag',
        rubrik: 'Rubrik',
        med_vem: 'Deltagare',
        nasta_steg: 'Överenskommelse / nästa steg',
    };
    const normaliseraTid = (v) => {
        const m = String(v || '').trim().match(/^(\d{1,2})[:.](\d{2})$/);
        if (!m) return null;
        const h = parseInt(m[1], 10), min = parseInt(m[2], 10);
        if (h < 0 || h > 23 || min < 0 || min > 59) return null;
        return String(h).padStart(2, '0') + ':' + String(min).padStart(2, '0');
    };
    const csrf = () => (document.cookie.match(/(?:^|; )csrf=([^;]*)/) || [])[1] || '';

    const bindForm = (form) => {
        if (!form || form.dataset.antBunden === '1') return;
        form.dataset.antBunden = '1';

        const textEl = form.querySelector('#ant-text');
        const steg1Rad = form.querySelector('[data-ant-steg1]');
        const steg1Btn = form.querySelector('[data-ant-steg1-knapp]');
        const steg1Fel = form.querySelector('[data-ant-steg1-fel]');
        const steg2 = form.querySelector('[data-ant-steg2]');
        const stegInput = form.querySelector('[data-ant-steg-input]');
        const saknadeNotis = form.querySelector('[data-ant-saknade-notis]');
        const aiRuta = form.querySelector('[data-ant-ai-ruta]');
        const omkorRad = form.querySelector('[data-ant-omkor-rad]');
        const falt = {
            typ: form.querySelector('#ant-typ'),
            datum: form.querySelector('#ant-datum'),
            klockslag: form.querySelector('#ant-klockslag'),
            rubrik: form.querySelector('#ant-rubrik'),
            med_vem: form.querySelector('#ant-med'),
            nasta_steg: form.querySelector('#ant-nasta-steg'),
            process_kod: form.querySelector('#ant-process'),
        };
        if (!textEl || !steg1Btn || !steg2) return;

        const grundBtnText = steg1Btn.textContent.trim();
        let internAndring = false;

        const radFor = (namn) => form.querySelector('[data-ant-falt="' + namn + '"]');
        const statusFor = (namn) => form.querySelector('[data-ant-status="' + namn + '"]');

        const sattFaltLage = (namn, lage, text) => {
            const rad = radFor(namn);
            const el = falt[namn];
            const st = statusFor(namn);
            if (rad) {
                rad.classList.toggle('ant-saknas', lage === 'saknas');
                rad.classList.toggle('ant-ai-fylld', lage === 'ai');
            }
            if (el) {
                if (lage === 'saknas') el.setAttribute('aria-invalid', 'true');
                else el.removeAttribute('aria-invalid');
            }
            if (st) st.textContent = text || '';
        };

        const uppdateraSaknade = (markeraTomma = false) => {
            const saknade = [];
            OBLIG.forEach(namn => {
                const el = falt[namn];
                if (!el) return;
                const val = String(el.value || '').trim();
                const ogiltigTid = namn === 'klockslag' && val && !normaliseraTid(val);
                if (!val || ogiltigTid) {
                    saknade.push(namn);
                    if (markeraTomma) {
                        sattFaltLage(namn, 'saknas', ogiltigTid
                            ? 'Skriv klockslaget som tt:mm, till exempel 13:30.'
                            : 'Saknas — behöver fyllas i.');
                    }
                } else if (radFor(namn) && radFor(namn).classList.contains('ant-saknas')) {
                    sattFaltLage(namn, '', '');
                }
            });
            if (!saknadeNotis) return saknade;
            if (saknade.length > 0) {
                saknadeNotis.replaceChildren();
                const p = document.createElement('p');
                const st = document.createElement('strong');
                st.textContent = 'Obligatoriska uppgifter saknas i din anteckning och behöver fyllas i: ';
                p.append(st, document.createTextNode(saknade.map(n => ETIKETT[n] || n).join(', ') + '.'));
                saknadeNotis.appendChild(p);
                saknadeNotis.hidden = false;
            } else {
                saknadeNotis.hidden = true;
                saknadeNotis.replaceChildren();
            }
            return saknade;
        };

        const kopplaForslagKnappar = (forslagText, anvandBtn, aterstallBtn) => {
            if (!anvandBtn || !forslagText) return;
            anvandBtn.addEventListener('click', () => {
                if (aiRuta && aiRuta.classList.contains('inaktuell')) return;
                if (typeof textEl.dataset.antEgenText !== 'string') textEl.dataset.antEgenText = textEl.value;
                internAndring = true;
                textEl.value = forslagText;
                internAndring = false;
                anvandBtn.disabled = true;
                anvandBtn.textContent = 'Förslaget används';
                if (aterstallBtn) aterstallBtn.hidden = false;
                textEl.focus();
            });
            if (aterstallBtn) {
                aterstallBtn.addEventListener('click', () => {
                    if (typeof textEl.dataset.antEgenText === 'string') {
                        internAndring = true;
                        textEl.value = textEl.dataset.antEgenText;
                        internAndring = false;
                        delete textEl.dataset.antEgenText;
                    }
                    aterstallBtn.hidden = true;
                    anvandBtn.disabled = false;
                    anvandBtn.textContent = 'Använd förslaget';
                    textEl.focus();
                });
            }
        };

        // Koppla eventuella server-renderade förslagsknappar (vid steg 2 utan tidigare JS-klick).
        const ssrForslag = aiRuta && aiRuta.querySelector('[data-ant-forslag-text]');
        if (ssrForslag) {
            kopplaForslagKnappar(
                ssrForslag.textContent,
                aiRuta.querySelector('[data-ant-anvand]'),
                aiRuta.querySelector('[data-ant-aterstall]')
            );
        }

        const visaOmkorKnapp = () => {
            if (!omkorRad) return;
            omkorRad.replaceChildren();
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'lankknapp liten';
            b.dataset.antOmkor = '1';
            b.textContent = 'Analysera om anteckningen med AI';
            b.addEventListener('click', () => korAi(true));
            omkorRad.appendChild(b);
            omkorRad.hidden = false;
        };
        if (form.dataset.antSteg === '2') visaOmkorKnapp();

        // Snabbknapp "I dag" bredvid datumfältet.
        const idagBtn = form.querySelector('[data-ant-idag-knapp]');
        if (idagBtn && falt.datum) {
            idagBtn.addEventListener('click', () => {
                falt.datum.value = idagBtn.dataset.antIdagKnapp || form.dataset.antIdag || '';
                delete falt.datum.dataset.antAiFylld;
                sattFaltLage('datum', '', '');
                uppdateraSaknade(false);
                falt.datum.dispatchEvent(new Event('change', {bubbles: true}));
            });
        }

        // Snabbknapp "Nu" bredvid klockslagsfältet (TA10).
        const nuBtn = form.querySelector('[data-ant-nu-knapp]');
        if (nuBtn && falt.klockslag) {
            nuBtn.addEventListener('click', () => {
                const d = new Date();
                const lokalTid = String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
                falt.klockslag.value = lokalTid || nuBtn.dataset.antNuKnapp || form.dataset.antNu || '';
                delete falt.klockslag.dataset.antAiFylld;
                sattFaltLage('klockslag', '', '');
                uppdateraSaknade(false);
                falt.klockslag.dispatchEvent(new Event('change', {bubbles: true}));
            });
        }

        // Normalisera t.ex. "9.30" -> "09:30" när användaren lämnar klockslagsfältet.
        if (falt.klockslag) {
            falt.klockslag.addEventListener('blur', () => {
                const norm = normaliseraTid(falt.klockslag.value);
                if (norm && falt.klockslag.value !== norm) {
                    internAndring = true;
                    falt.klockslag.value = norm;
                    internAndring = false;
                }
                if (String(falt.klockslag.value || '').trim() && !norm) {
                    sattFaltLage('klockslag', 'saknas', 'Skriv klockslaget som tt:mm, till exempel 13:30.');
                    uppdateraSaknade(false);
                }
            });
        }

        // Snabbknapp "Ingen särskild överenskommelse" på nästa steg (TA10).
        const ingenBtn = form.querySelector('[data-ant-ingen-overenskommelse]');
        if (ingenBtn && falt.nasta_steg) {
            ingenBtn.addEventListener('click', () => {
                falt.nasta_steg.value = 'Ingen särskild överenskommelse (enbart information).';
                delete falt.nasta_steg.dataset.antAiFylld;
                sattFaltLage('nasta_steg', '', '');
                uppdateraSaknade(false);
                falt.nasta_steg.dispatchEvent(new Event('change', {bubbles: true}));
                falt.nasta_steg.focus();
            });
        }

        // När användaren redigerar ett fält: ta bort ev. AI-etikett eller saknas-markering direkt.
        Object.entries(falt).forEach(([namn, el]) => {
            if (!el) return;
            const vidAndring = () => {
                if (internAndring) return;
                delete el.dataset.antAiFylld;
                const val = String(el.value || '').trim();
                if (namn === 'klockslag' && val) {
                    const norm = normaliseraTid(val);
                    if (norm) sattFaltLage(namn, '', '');
                } else if (val) {
                    sattFaltLage(namn, '', '');
                } else if (OBLIG.includes(namn)) {
                    sattFaltLage(namn, 'saknas', 'Saknas — behöver fyllas i.');
                } else {
                    sattFaltLage(namn, '', '');
                }
                uppdateraSaknade(false);
            };
            el.addEventListener('input', vidAndring);
            el.addEventListener('change', vidAndring);
        });

        // Om texten ändras efter AI-analys: markera förslag som inaktuellt så användaren kan analysera om.
        textEl.addEventListener('input', () => {
            if (internAndring) return;
            if (steg1Fel && !steg1Fel.hidden) steg1Fel.hidden = true;
            if (aiRuta && !aiRuta.hidden) {
                aiRuta.classList.add('inaktuell');
                const anv = aiRuta.querySelector('[data-ant-anvand]');
                if (anv) {
                    anv.disabled = true;
                    anv.title = 'Texten har ändrats — klicka Analysera om anteckningen med AI.';
                }
            }
        });

        const oppnaSteg2 = () => {
            form.dataset.antSteg = '2';
            if (stegInput) stegInput.value = '2';
            if (steg1Rad) steg1Rad.hidden = true;
            steg2.hidden = false;
            visaOmkorKnapp();
        };

        const ritaAiRuta = (data) => {
            if (!aiRuta) return;
            aiRuta.className = 'ant-ai-ruta notis ' + ((data.varningar && data.varningar.length) ? 'varning' : 'info');
            aiRuta.classList.remove('inaktuell');
            aiRuta.replaceChildren();

            const rub = document.createElement('p');
            const st = document.createElement('strong');
            st.textContent = data.ai_svarade ? 'AI-förslag och ifyllda uppgifter' : 'Automatisk kontroll';
            rub.appendChild(st);
            aiRuta.appendChild(rub);

            if (Array.isArray(data.varningar) && data.varningar.length) {
                const ul = document.createElement('ul');
                data.varningar.forEach(w => {
                    const li = document.createElement('li');
                    li.textContent = w;
                    ul.appendChild(li);
                });
                aiRuta.appendChild(ul);
            }

            const kommentar = data.kommentar || (
                data.ai_svarade && (!data.saknade || !data.saknade.length)
                    ? 'Alla obligatoriska fält fylldes i utifrån din anteckning — kontrollera dem innan du sparar.'
                    : ''
            );
            if (kommentar) {
                const kp = document.createElement('p');
                kp.textContent = kommentar;
                aiRuta.appendChild(kp);
            }

            if (data.text) {
                const fl = document.createElement('p');
                fl.className = 'ant-forslag-etikett';
                const fls = document.createElement('strong');
                fls.textContent = 'Föreslagen formulering av anteckningen:';
                fl.appendChild(fls);
                aiRuta.appendChild(fl);

                const fp = document.createElement('p');
                fp.className = 'anmal-granska-forslag';
                fp.dataset.antForslagText = '1';
                fp.textContent = data.text;
                aiRuta.appendChild(fp);

                const rad = document.createElement('div');
                rad.className = 'knapprad ant-ai-knappar';
                const anv = document.createElement('button');
                anv.type = 'button';
                anv.className = 'sekundar liten';
                anv.dataset.antAnvand = '1';
                anv.textContent = 'Använd förslaget';
                const ater = document.createElement('button');
                ater.type = 'button';
                ater.className = 'lankknapp liten';
                ater.dataset.antAterstall = '1';
                ater.textContent = 'Återställ min originaltext';
                ater.hidden = true;
                kopplaForslagKnappar(data.text, anv, ater);
                rad.append(anv, ater);
                aiRuta.appendChild(rad);
            }
            aiRuta.hidden = false;
        };

        const korAi = async (tvingaFyll = false) => {
            if (textEl.value.trim().length < 5) {
                if (steg1Fel) {
                    steg1Fel.textContent = 'Skriv minst 5 tecken i anteckningen innan du går vidare.';
                    steg1Fel.hidden = false;
                }
                textEl.focus();
                return;
            }
            if (steg1Fel) steg1Fel.hidden = true;
            const omkorBtn = omkorRad && omkorRad.querySelector('[data-ant-omkor]');
            const yta = textEl.closest('.formulera-falt');
            const las = (pa) => {
                if (yta) yta.classList.toggle('arbetar', pa);
                textEl.readOnly = pa;
                if (pa) textEl.setAttribute('aria-busy', 'true'); else textEl.removeAttribute('aria-busy');
                steg1Btn.disabled = pa;
                steg1Btn.textContent = pa ? 'Analyserar och fyller i…' : grundBtnText;
                if (omkorBtn) {
                    omkorBtn.disabled = pa;
                    omkorBtn.textContent = pa ? 'Analyserar om…' : 'Analysera om anteckningen med AI';
                }
            };
            las(true);
            const chatt = window.diariumAiChatt;
            const jid = 'anteckning:ai';
            if (chatt) {
                chatt.starta({
                    id: jid, tid: 'kort',
                    text: 'Jag läser din anteckning, föreslår en saklig formulering och fyller i de fält som framgår — vänta några sekunder…',
                });
            }

            const fd = new FormData();
            fd.append('text', textEl.value);
            if (form.dataset.antMedProcess === '1') fd.append('med_process', '1');
            form.querySelectorAll('input[name="person_id"]').forEach(inp => {
                if (inp.value) fd.append('person_id', inp.value);
            });
            const headers = {};
            const tok = csrf();
            if (tok && form.dataset.antPersonalingang !== '1') headers['X-CSRF'] = tok;

            try {
                const r = await fetch(form.dataset.antForslag, {method: 'POST', body: fd, headers});
                if (!r.ok) {
                    let msg = 'Kunde inte analysera anteckningen just nu (' + r.status + ').';
                    try { msg = (await r.json()).detail || msg; } catch (_) {}
                    throw new Error(msg);
                }
                const data = await r.json();
                const forstaSteg2 = form.dataset.antSteg !== '2';
                const saknadeSet = new Set(Array.isArray(data.saknade) ? data.saknade : []);
                las(false);
                oppnaSteg2();

                internAndring = true;
                Object.entries(falt).forEach(([namn, el]) => {
                    if (!el) return;
                    const varde = String(data[namn] || '').trim();
                    if (forstaSteg2 && saknadeSet.has(namn)) {
                        // Rensa eventuella SSR-grundvärden så att obligatoriska fält som saknas i anteckningen blir tydligt tomma.
                        el.value = '';
                        delete el.dataset.antAiFylld;
                        sattFaltLage(namn, 'saknas', 'Saknas — behöver fyllas i.');
                        return;
                    }
                    const skaFylla = varde && (forstaSteg2 || !String(el.value || '').trim() || tvingaFyll || el.dataset.antAiFylld === '1');
                    if (skaFylla) {
                        el.value = varde;
                        el.dataset.antAiFylld = '1';
                        sattFaltLage(namn, '', '');
                    } else if (OBLIG.includes(namn) && !String(el.value || '').trim()) {
                        sattFaltLage(namn, 'saknas', 'Saknas — behöver fyllas i.');
                    }
                });
                internAndring = false;

                ritaAiRuta(data);
                const kvar = uppdateraSaknade(true);
                if (chatt) {
                    const txt = kvar.length
                        ? 'Jag fyllde i de uppgifter som framgick. Komplettera ' + kvar.map(n => ETIKETT[n] || n).join(', ') + ' innan du sparar.'
                        : 'Klart — jag har föreslagit en formulering och fyllt i fälten. Kontrollera och spara när du är nöjd.';
                    chatt.klar(jid, txt);
                }
                if (kvar.length && falt[kvar[0]]) falt[kvar[0]].focus();
            } catch (e) {
                const forstaSteg2 = form.dataset.antSteg !== '2';
                las(false);
                oppnaSteg2();
                if (forstaSteg2) {
                    internAndring = true;
                    OBLIG.forEach(namn => {
                        if (falt[namn]) {
                            falt[namn].value = '';
                            delete falt[namn].dataset.antAiFylld;
                        }
                    });
                    internAndring = false;
                }
                ritaAiRuta({
                    ai_svarade: false,
                    kommentar: (e && e.message) ? e.message + ' Du kan fylla i fälten manuellt och spara direkt.' : 'AI-stödet svarar inte just nu. Fyll i de markerade fälten manuellt så kan du spara direkt.',
                    varningar: [],
                    text: '',
                });
                const kvar = uppdateraSaknade(true);
                if (chatt) chatt.fel(jid, 'Jag kunde inte analysera anteckningen just nu. Fyll i de markerade fälten manuellt så kan du spara direkt.');
                if (kvar.length && falt[kvar[0]]) falt[kvar[0]].focus();
            }
        };

        steg1Btn.addEventListener('click', () => korAi(false));

        // Hindra att formuläret skickas innan steg 2 visats, eller medan obligatoriska fält saknas.
        form.addEventListener('submit', (e) => {
            if (form.dataset.antSteg !== '2') {
                e.preventDefault();
                korAi(false);
                return;
            }
            const kvar = uppdateraSaknade(true);
            if (kvar.length > 0) {
                e.preventDefault();
                if (falt[kvar[0]]) falt[kvar[0]].focus();
            }
        });
    };

    const init = () => document.querySelectorAll('form[data-ant-stegvis]').forEach(bindForm);
    document.addEventListener('htmx:afterSettle', init);
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();

// Förhandsgranskning av anmälan till huvudman (beslut av användaren 2026-12-16): ändrar rektorn ett fält i
// "Ändra uppgifterna innan du skickar" uppdateras förhandsgranskningen direkt och kryssrutan bockas ur så att
// de nya värdena bekräftas.
(() => {
    const bind = () => {
        const form = document.getElementById('huvudman-form');
        const box = document.getElementById('huvudman-forhand');
        if (!form || !box || form.dataset.hmBund === '1') return;
        form.dataset.hmBund = '1';
        const kryss = document.getElementById('huvudman-granskad');
        const uppdatera = (el) => {
            const nyckel = el.dataset.hmKalla;
            if (!nyckel) return;
            const mal = box.querySelector('[data-hm-forhand="' + nyckel + '"]');
            if (!mal) return;
            const v = el.type === 'checkbox'
                ? [...form.querySelectorAll('[data-hm-kalla="' + nyckel + '"]:checked')].map(k => k.value).join(', ')
                : (el.value || '').trim();
            mal.replaceChildren();
            if (v) {
                mal.textContent = v;
            } else {
                const sp = document.createElement('span');
                sp.className = 'varning-text';
                sp.textContent = 'Saknas';
                mal.appendChild(sp);
            }
            if (kryss && kryss.checked) kryss.checked = false;
        };
        form.querySelectorAll('[data-hm-kalla]').forEach(el => {
            el.addEventListener('input', () => uppdatera(el));
            el.addEventListener('change', () => uppdatera(el));
        });
    };
    document.addEventListener('htmx:afterSettle', bind);
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind); else bind();
})();

// A2 (2026-12-22): en länk som pekar på ett fält (till exempel "Bekräfta sökningen" till kryssrutan) sätter
// markören i fältet och rullar fram det, i stället för att bara hoppa till ankaret.
document.addEventListener('click', (e) => {
    const lank = e.target.closest && e.target.closest('a[href^="#"]');
    if (!lank) return;
    const id = lank.getAttribute('href').slice(1);
    if (!id) return;
    const mal = document.getElementById(id);
    if (!mal || !mal.matches('input, textarea, select')) return;
    e.preventDefault();
    mal.scrollIntoView({ block: 'center' });
    mal.focus({ preventScroll: true });
    try { history.replaceState(null, '', '#' + id); } catch (_) { /* äldre webbläsare */ }
});

// Knappen för det som ska göras nu lyser till när man rullar till den (användaren 2026-12-22, NS6).
(function () {
    const knappar = document.querySelectorAll('[data-lys]');
    if (!knappar.length || !window.IntersectionObserver) return;
    const vakt = new IntersectionObserver(poster => poster.forEach(p => p.target.classList.toggle('lys', p.isIntersecting)), {threshold: 1});
    knappar.forEach(k => vakt.observe(k));
})();

// Påminnelsen om hen (användaren 2026-12-22): han, hon, son eller flicka i en text om en elev avslöjar vem det gäller och
// är svårt att maska i en begäran. Texten ändras aldrig, och går att spara. Orden kommer från eht_anonym.KON_ORD.
(() => {
    const lista = document.querySelector('script[data-kon-ord]')?.dataset.konOrd;
    if (!lista) return;
    const monster = new RegExp('(?<![\\p{L}\\p{N}])(?:' + lista + ')s?(?![\\p{L}\\p{N}])', 'giu');
    const tipsFor = f => {
        const rad = f.closest('.form-row') || f.parentElement;
        let p = rad.querySelector(':scope > .hen-tips');
        if (!p) {
            p = document.createElement('small');
            p.className = 'hen-tips'; p.setAttribute('role', 'status');
            rad.append(p);
        }
        return p;
    };
    const kolla = (f, skriver) => {
        // Medan personen skriver räknas bara avslutade ord: annars blinkar tipset till vid "han" i "handen".
        const text = skriver && f.selectionEnd === f.value.length ? f.value.replace(/\p{L}+$/u, '') : f.value;
        const ord = [...new Set((text.match(monster) || []).filter(o => o !== 'Hans').map(o => o.toLowerCase()))].slice(0, 3);
        const ny = ord.length ? 'Här står ' + ord.map(o => '”' + o + '”').join(', ')
            + '. Skriv gärna hen eller eleven: annars kan det synas vem det gäller om texten lämnas ut.' : '';
        const p = tipsFor(f);
        if (p.textContent !== ny) p.textContent = ny;
    };
    document.addEventListener('input', e => { if (e.target.matches?.('[data-hen]')) kolla(e.target, true); });
    document.addEventListener('focusout', e => { if (e.target.matches?.('[data-hen]')) kolla(e.target); });
    const alla = () => document.querySelectorAll('[data-hen]').forEach(f => kolla(f));
    document.addEventListener('htmx:afterSettle', alla);
    alla();
})();
