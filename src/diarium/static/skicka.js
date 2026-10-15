// Formulär som skickar ett mejl eller väntar på servern: knappen visar en snurra och säger vad som händer,
// så att ingen trycker två gånger eller tror att inget hände (användaren 2026-10-15). Gäller form[data-skickar].
document.addEventListener('submit', e => {
    const f = e.target;
    if (!f.matches || !f.matches('form[data-skickar]') || e.defaultPrevented) return;
    const knapp = e.submitter || f.querySelector('button[type=submit], button:not([type])');
    if (!knapp) return;
    // Stäng av först efter att formuläret har skickats, annars följer knappens namn och värde inte med.
    setTimeout(() => {
        knapp.disabled = true;
        knapp.classList.add('arbetar');
        knapp.textContent = '';
        const s = document.createElement('span'); s.className = 'snurra'; s.setAttribute('aria-hidden', 'true');
        knapp.append(s, document.createTextNode(' ' + (knapp.dataset.skickar || f.dataset.skickar)));
    }, 0);
});
