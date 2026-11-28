// Copart / IAA lot page: shows our analysis right on the page + "fill max bid" helper.
(() => {
  const source = AI.sourceOf();
  const lotFromUrl = () => {
    const m = source === 'copart' ? location.pathname.match(/\/lot\/(\d+)/) : location.href.match(/(?:VehicleDetail\/|itemId=|stock(?:Number)?=)(\d+)/i);
    return m && m[1];
  };
  let last = null;
  async function render() {
    const lot = lotFromUrl();
    if (!lot || lot === last) return; last = lot;
    AI.panel('autointel-lot', `<b>AutoIntel</b> · лот ${lot}<div style="opacity:.7">аналізую…</div>`);
    // give hook.js time to capture the lot JSON and the server time to score it
    for (let i = 0; i < 6; i++) {
      await new Promise(r => setTimeout(r, 2500));
      const r = await AI.api(`/api/ext/lot?source=${source}&lot=${lot}`).catch(() => null);
      if (r && r.found) return draw(lot, r);
    }
    AI.panel('autointel-lot', `<b>AutoIntel</b> · лот ${lot}<div style="opacity:.7">даних ще немає — перевірте, чи запущений сервер</div>`);
  }
  function draw(lot, r) {
    const color = { 'STRONG BUY': '#22c55e', CONSIDER: '#60a5fa', WATCH: '#facc15', PASS: '#f87171' }[r.verdict] || '#94a3b8';
    const b = r.brain ? `<div style="margin-top:6px"><b>Fable:</b> ${r.brain.decision} · ${(r.brain.red_flags || []).slice(0, 2).join('; ')}</div>` : '';
    const el = AI.panel('autointel-lot', `
      <div style="display:flex;justify-content:space-between;align-items:center"><b>AutoIntel</b>
        <span style="background:${color};color:#0f172a;border-radius:99px;padding:1px 8px;font-weight:700">${r.verdict || '—'}</span></div>
      <div style="font-size:22px;font-weight:800;margin:6px 0">Макс. ставка ${AI.money(r.max_bid)}</div>
      <div>Ринок ${AI.money(r.retail)} → продаж ${AI.money(r.resale)} · ризик ${r.risk} · скор ${r.score}</div>
      ${r.seen_before > 1 ? `<div style="color:#facc15">⚠ VIN вже був на аукціонах: ${r.seen_before} разів</div>` : ''}
      <ul style="margin:6px 0 0 16px;padding:0">${[...r.history_flags, ...r.risk_reasons].slice(0, 6).map(x => `<li>${x}</li>`).join('')}</ul>${b}
      <div style="display:flex;gap:6px;margin-top:8px">
        <button id="ai-fill" style="flex:1;background:#2563eb;color:#fff;border:0;border-radius:8px;padding:7px;cursor:pointer">Вписати макс. ставку</button>
        <a href="http://127.0.0.1:8000/lots/${r.id}" target="_blank" style="color:#93c5fd;align-self:center">деталі</a></div>
      <div style="opacity:.6;font-size:11px;margin-top:4px">Підтвердження ставки — ваш клік на сайті.</div>`);
    el.querySelector('#ai-fill').onclick = () => {
      const inp = [...document.querySelectorAll('input')].find(i => /bid|amount|max/i.test((i.name || '') + (i.id || '') + (i.placeholder || '') + (i.getAttribute('aria-label') || '')) && i.offsetParent);
      if (!inp) return alert('Поле ставки не знайдено. Відкрийте форму Pre-bid / Bid Now і натисніть ще раз.');
      AI.setValue(inp, String(Math.floor(r.max_bid || 0)));
      inp.scrollIntoView({ block: 'center' });
    };
  }
  render(); new MutationObserver(() => render()).observe(document.documentElement, { childList: true, subtree: true });
})();
