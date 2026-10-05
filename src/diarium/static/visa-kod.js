// Visa/dölj inloggningskoden. Eget skript (inte inline) eftersom CSP bara tillåter script-src 'self'.
(() => {
  const falt = document.getElementById('token');
  const knapp = document.getElementById('visa-kod');
  if (!falt || !knapp) return;
  const ogon = knapp.querySelector('.kod-ikon-visa');
  const ogonSlutet = knapp.querySelector('.kod-ikon-dolj');

  const sattLage = (synlig) => {
    falt.type = synlig ? 'text' : 'password';
    knapp.setAttribute('aria-pressed', synlig ? 'true' : 'false');
    const text = synlig ? 'Dölj koden' : 'Visa koden';
    knapp.setAttribute('aria-label', text);
    knapp.title = text;
    // SVG-element har ingen .hidden-egenskap, så attributet sätts direkt.
    ogon.toggleAttribute('hidden', synlig);
    ogonSlutet.toggleAttribute('hidden', !synlig);
  };

  knapp.addEventListener('click', () => sattLage(falt.type === 'password'));

  // Tillbaka till lösenordsfält innan formuläret skickas, så att webbläsaren inte sparar koden som vanlig text.
  if (falt.form) falt.form.addEventListener('submit', () => sattLage(false));
  // Bakåt/framåt i historiken kan återställa sidan med fältet synligt.
  window.addEventListener('pageshow', () => sattLage(falt.type !== 'password'));
})();
