// Facebook / Craigslist / OfferUp:
//  (1) listing pages → capture the car (price, miles, title, photos) into the market DB;
//  (2) groups & feeds → collect "looking for a car" posts → server matches our inventory
//      → panel with a ready reply; "Вставити" puts it into that post's comment box, you press Enter.
(() => {
  const platform = AI.sourceOf();
  const seen = new Set();

  function captureListing() {
    const url = location.href;
    let p = null;
    if (platform === 'fb' && /\/marketplace\/item\/(\d+)/.test(url)) {
      const id = url.match(/\/marketplace\/item\/(\d+)/)[1];
      const title = document.querySelector('h1')?.innerText || document.title;
      const all = document.body.innerText;
      p = { platform: 'fb_marketplace', external_id: id, title,
            price_text: (all.match(/\$\s?[\d,]{3,}/) || [''])[0],
            mileage_text: (all.match(/Driven\s+[\d,]+\s*miles/i) || [''])[0],
            description: (document.querySelector('[data-testid="marketplace-pdp-description"]') || {}).innerText || all.slice(0, 3000),
            photos: [...document.querySelectorAll('img[src*="scontent"]')].map(i => i.src).slice(0, 20) };
    } else if (platform === 'craigslist' && /\/(cto|ctd)\/d\//.test(url)) {
      p = { platform: 'craigslist', external_id: (url.match(/(\d{8,})\.html/) || [])[1] || url,
            title: document.querySelector('#titletextonly')?.innerText || document.title,
            price_text: document.querySelector('.price')?.innerText || '',
            mileage_text: [...document.querySelectorAll('.attrgroup span')].map(s => s.innerText).join(' '),
            description: document.querySelector('#postingbody')?.innerText || '',
            photos: [...document.querySelectorAll('#thumbs a')].map(a => a.href).slice(0, 20) };
    } else if (platform === 'offerup' && /\/item\/detail\//.test(url)) {
      p = { platform: 'offerup', external_id: url.split('/').pop(), title: document.querySelector('h1')?.innerText || '',
            price_text: (document.body.innerText.match(/\$\s?[\d,]{3,}/) || [''])[0], description: document.body.innerText.slice(0, 3000) };
    }
    if (p && !seen.has(url)) { seen.add(url); AI.send([{ source: p.platform, kind: 'dom', url, payload: p }]); }
  }

  async function scanPosts() {
    if (!(platform === 'fb' && /\/groups\/|\/marketplace\/?$|\/search\//.test(location.href)) && !(platform === 'craigslist' && /\/search\/wan/.test(location.href))) return;
    const posts = [];
    document.querySelectorAll('[role="article"], li.cl-search-result').forEach(a => {
      if (a.dataset.aiSeen) return;
      const text = a.innerText?.trim(); if (!text || text.length < 25) return;
      const link = [...a.querySelectorAll('a[href*="/posts/"], a[href*="/permalink/"], a[href*="story_fbid"], a[href$=".html"]')][0]?.href;
      a.dataset.aiSeen = '1'; a.dataset.aiKey = link || text.slice(0, 80);
      posts.push({ platform: platform === 'fb' ? 'fb_group' : 'craigslist_wanted', url: link || location.href + '#' + encodeURIComponent(text.slice(0, 60)),
                   text: text.slice(0, 3000), author: a.querySelector('h2, h3, strong a')?.innerText || null });
    });
    if (!posts.length) return;
    const leads = await AI.api('/api/ext/leads', { method: 'POST', body: posts }).catch(() => []);
    (leads || []).forEach(showLead);
  }

  const queue = [];
  function showLead(l) {
    queue.push(l);
    const html = queue.map((x, i) => `<div style="border-top:1px solid #334155;padding:6px 0">
        <div style="opacity:.75">Шукає: ${Object.entries(x.wants).map(([k, v]) => `${k}=${v}`).join(', ') || '?'}</div>
        <div>Наше: <b>${x.matches.map(m => `${m.title} ${AI.money(m.price)}`).join(' / ')}</b></div>
        <div style="background:#1e293b;border-radius:6px;padding:6px;margin:4px 0">${x.reply}</div>
        <button data-i="${i}" class="ai-ins" style="background:#2563eb;color:#fff;border:0;border-radius:6px;padding:4px 8px">Вставити відповідь</button>
        <button data-i="${i}" class="ai-skip" style="background:transparent;color:#94a3b8;border:1px solid #334155;border-radius:6px;padding:4px 8px">Пропустити</button></div>`).join('');
    const el = AI.panel('autointel-leads', `<b>Покупці (${queue.length})</b>${html}`);
    el.querySelectorAll('.ai-ins').forEach(b => b.onclick = () => insert(queue[+b.dataset.i]));
    el.querySelectorAll('.ai-skip').forEach(b => b.onclick = () => done(+b.dataset.i, 'skipped'));
  }
  function insert(l) {
    const art = [...document.querySelectorAll('[data-ai-key]')].find(a => l.url.startsWith(a.dataset.aiKey) || a.dataset.aiKey === l.url);
    (art || document).scrollIntoView?.({ block: 'center' });
    const box = (art || document).querySelector('[contenteditable="true"][role="textbox"]');
    if (!box) { navigator.clipboard.writeText(l.reply); alert('Відкрийте поле коментаря під постом — текст скопійовано, вставте Ctrl+V.'); return; }
    box.focus(); document.execCommand('insertText', false, l.reply);   // you review and press Enter
    done(queue.indexOf(l), 'replied');
  }
  function done(i, status) {
    const l = queue.splice(i, 1)[0]; if (!l) return;
    const fd = new URLSearchParams({ status });
    AI.api(`/api/ext/leads/${l.id}/status`, { method: 'POST', form: fd.toString() });
    if (queue.length) showLead(queue.pop()); else document.getElementById('autointel-leads')?.remove();
  }

  setInterval(() => { captureListing(); scanPosts(); }, 4000);
})();
