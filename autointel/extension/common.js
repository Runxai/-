// Shared helpers for isolated-world content scripts.
var AI = window.AI || (window.AI = {
  sourceOf(host) {
    host = host || location.hostname;
    for (const [k, v] of [['copart', 'copart'], ['iaai', 'iaai'], ['manheim', 'manheim'], ['ove.com', 'manheim'], ['acvauctions', 'acv'],
                          ['openlane', 'openlane'], ['cargurus', 'cargurus'], ['cars.com', 'cars_com'], ['autotrader', 'autotrader'],
                          ['offerup', 'offerup'], ['facebook', 'fb'], ['craigslist', 'craigslist']]) if (host.includes(k)) return v;
    return 'web';
  },
  send(items) { if (items.length) chrome.runtime.sendMessage({ type: 'capture', items }).catch?.(() => {}); },
  api(path, opts = {}) { return chrome.runtime.sendMessage({ type: 'api', path, opts }); },
  money(v) { return v == null ? '—' : '$' + Math.round(v).toLocaleString('en-US'); },
  panel(id, html) {
    let el = document.getElementById(id);
    if (!el) {
      el = document.createElement('div'); el.id = id;
      el.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:2147483647;max-width:340px;background:#0f172a;color:#e2e8f0;' +
        'font:13px/1.45 system-ui,sans-serif;border-radius:12px;box-shadow:0 8px 30px rgba(0,0,0,.35);padding:12px 14px';
      document.documentElement.appendChild(el);
    }
    el.innerHTML = html; return el;
  },
  // Set a value on React-controlled inputs so the site registers it.
  setValue(el, value) {
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
    el.focus(); setter ? setter.call(el, value) : (el.value = value);
    el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true }));
  },
  blocked() {  // login wall or captcha → crawler must stop, never bypass
    const t = document.body?.innerText?.slice(0, 4000).toLowerCase() || '';
    return /captcha|verify you are human|are you a robot|access denied|unusual traffic/.test(t) ||
      !!document.querySelector('iframe[src*="captcha"], iframe[src*="challenge"], #px-captcha') ||
      /\/login|\/signin/.test(location.pathname);
  }
});
