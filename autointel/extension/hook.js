// Runs in the PAGE context (world: MAIN). Wraps fetch/XHR and forwards JSON
// responses the page itself already received — no extra requests are made.
(() => {
  if (window.__autointelHooked) return; window.__autointelHooked = true;
  const RX = /(lot|search|vehicle|inventory|stock|listing|auction|detail|watchlist|results)/i;
  const MAX = 3_000_000;
  const send = (url, text) => {
    try {
      if (!text || text.length > MAX || !RX.test(url)) return;
      const c = text.trim()[0]; if (c !== '{' && c !== '[') return;
      window.postMessage({ __autointel: 'xhr', url: String(url), body: text }, '*');
    } catch (_) {}
  };
  const of = window.fetch;
  window.fetch = async function (...args) {
    const res = await of.apply(this, args);
    try {
      const ct = res.headers.get('content-type') || '';
      if (ct.includes('json')) res.clone().text().then(t => send(res.url || args[0], t)).catch(() => {});
    } catch (_) {}
    return res;
  };
  const oo = XMLHttpRequest.prototype.open, os = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (m, u, ...r) { this.__aiUrl = u; return oo.call(this, m, u, ...r); };
  XMLHttpRequest.prototype.send = function (...a) {
    this.addEventListener('load', () => {
      try {
        const ct = this.getResponseHeader('content-type') || '';
        if (ct.includes('json') && (this.responseType === '' || this.responseType === 'text')) send(this.responseURL || this.__aiUrl, this.responseText);
      } catch (_) {}
    });
    return os.apply(this, a);
  };
})();
