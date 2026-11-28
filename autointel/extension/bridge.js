// Isolated world on every page: (1) relays XHR captures from hook.js,
// (2) extracts schema.org Vehicle JSON-LD (dealer sites, CarGurus, Cars.com, Autotrader…),
// (3) tells the crawler when the page is ready or blocked.
(() => {
  const source = AI.sourceOf();
  const buf = []; let t;
  const flush = () => { AI.send(buf.splice(0)); };
  window.addEventListener('message', (e) => {
    if (e.source !== window || !e.data || e.data.__autointel !== 'xhr') return;
    try { buf.push({ source, kind: 'xhr', url: e.data.url, payload: JSON.parse(e.data.body) }); } catch (_) { return; }
    clearTimeout(t); t = setTimeout(flush, 1500);
  });
  const ld = [];
  document.querySelectorAll('script[type="application/ld+json"]').forEach(s => {
    try {
      const j = JSON.parse(s.textContent);
      if (/"@type"\s*:\s*"?(Car|Vehicle|Motorcycle)/.test(JSON.stringify(j).slice(0, 200000))) ld.push(j);
    } catch (_) {}
  });
  if (ld.length) AI.send([{ source: 'jsonld', kind: 'jsonld', url: location.href, payload: { items: ld } }]);
  setTimeout(() => chrome.runtime.sendMessage({ type: 'page_ready', url: location.href, blocked: AI.blocked() }).catch?.(() => {}), 4000);
})();
