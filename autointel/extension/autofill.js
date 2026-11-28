// Listing-form autofill for FB Marketplace (vehicle), Craigslist, OfferUp.
// Fills title/price/year/make/model/mileage/description and attaches photos; YOU press Publish.
(() => {
  const platform = AI.sourceOf();
  const isForm = () => (platform === 'fb' && /\/marketplace\/create\/vehicle/.test(location.href)) ||
                       (platform === 'craigslist' && /post\.craigslist\.org/.test(location.host)) ||
                       (platform === 'offerup' && /\/post/.test(location.pathname));
  let shown = false;
  setInterval(async () => {
    if (!isForm() || shown) return; shown = true;
    const ch = platform === 'fb' ? 'fb_marketplace' : platform;
    const kits = await AI.api(`/api/ext/kits?channel=${ch}`).catch(() => []);
    if (!kits?.length) return AI.panel('autointel-fill', '<b>AutoIntel</b><div>Немає авто зі статусом «listed».</div>');
    const el = AI.panel('autointel-fill', `<b>Заповнити оголошення</b>
      <select id="ai-kit" style="width:100%;margin:6px 0;padding:5px;border-radius:6px">${kits.map((k, i) => `<option value="${i}">${k.title}</option>`).join('')}</select>
      <button id="ai-go" style="width:100%;background:#2563eb;color:#fff;border:0;border-radius:8px;padding:7px">Заповнити поля</button>
      <div style="opacity:.6;font-size:11px;margin-top:4px">Перевірте і натисніть Publish самі.</div>`);
    el.querySelector('#ai-go').onclick = () => fill(kits[+el.querySelector('#ai-kit').value]);
  }, 2000);

  function byLabel(rx) {
    const els = [...document.querySelectorAll('input, textarea, [contenteditable="true"]')].filter(e => e.offsetParent);
    return els.find(e => rx.test([e.name, e.id, e.placeholder, e.getAttribute('aria-label'),
      e.closest('label')?.innerText, document.querySelector(`label[for="${e.id}"]`)?.innerText].join(' ')));
  }
  function put(rx, v) {
    if (v == null || v === '') return; const e = byLabel(rx); if (!e) return;
    if (e.isContentEditable) { e.focus(); document.execCommand('selectAll'); document.execCommand('insertText', false, String(v)); }
    else AI.setValue(e, String(v));
  }
  async function attachPhotos(urls) {
    const input = document.querySelector('input[type="file"][accept*="image"], input[type="file"]');
    if (!input || !urls?.length) return;
    const dt = new DataTransfer();
    for (const [i, u] of urls.slice(0, 20).entries()) {
      try { const b = await (await fetch(u)).blob(); dt.items.add(new File([b], `car_${i + 1}.jpg`, { type: b.type || 'image/jpeg' })); } catch (_) {}
    }
    input.files = dt.files; input.dispatchEvent(new Event('change', { bubbles: true }));
  }
  async function fill(k) {
    put(/title|posting title/i, k.title);
    put(/price/i, k.price);
    put(/year/i, k.year); put(/make/i, k.make); put(/model/i, k.model);
    put(/mileage|odometer/i, k.mileage);
    put(/vin/i, k.vin);
    put(/description|posting body|describe/i, k.body);
    await attachPhotos(k.photos);
  }
})();
