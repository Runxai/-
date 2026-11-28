// Service worker: ships captures to the AutoIntel server and runs the background crawl
// (one inactive tab, one page at a time, random human-like pauses, stops on login/captcha).
const DEF = { server: 'http://127.0.0.1:8000', token: '', crawlEnabled: false, stats: { sent: 0, rows: 0, errors: 0 } };
const cfg = async () => ({ ...DEF, ...(await chrome.storage.local.get(null)) });

let queue = [], timer = null;
async function flush() {
  timer = null; if (!queue.length) return;
  const items = queue.splice(0, 50); const c = await cfg();
  try {
    const r = await fetch(c.server + '/api/ext/capture', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-AutoIntel-Token': c.token }, body: JSON.stringify({ items }) });
    const j = await r.json(); c.stats.sent += items.length; c.stats.rows += j.rows || 0;
  } catch (e) { c.stats.errors++; queue.unshift(...items.slice(0, 200)); }
  await chrome.storage.local.set({ stats: c.stats });
  if (queue.length) timer = setTimeout(flush, 3000);
}

async function api(path, opts = {}) {
  const c = await cfg(); const headers = { 'X-AutoIntel-Token': c.token };
  let body;
  if (opts.form) { headers['Content-Type'] = 'application/x-www-form-urlencoded'; body = opts.form; }
  else if (opts.body !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(opts.body); }
  const r = await fetch(c.server + path, { method: opts.method || 'GET', headers, body });
  return r.json();
}

// ── crawler ────────────────────────────────────────────────────────────────
let crawl = null; // {plan, i, tabId, pages}
const rand = (a, b) => (a + Math.random() * (b - a)) * 1000;

async function startCrawl(manual = false) {
  if (crawl) return;
  const c = await cfg(); if (!manual && !c.crawlEnabled) return;
  let plan; try { plan = await api('/api/ext/crawl-plan'); } catch (_) { return; }
  const h = new Date().getHours(); const [h0, h1] = plan.active_hours || [0, 24];
  if (!manual && (h < h0 || h >= h1)) return;
  const targets = (plan.targets || []).slice(0, plan.max_pages_per_run || 40);
  if (!targets.length) return;
  const tab = await chrome.tabs.create({ url: targets[0].url, active: false });
  crawl = { plan, targets, i: 0, tabId: tab.id, started: Date.now() };
  await chrome.storage.local.set({ crawlStatus: `йде: 1/${targets.length}` });
}

async function stopCrawl(reason) {
  if (!crawl) return; const id = crawl.tabId; crawl = null;
  chrome.tabs.remove(id).catch(() => {});
  await chrome.storage.local.set({ crawlStatus: reason, lastCrawl: new Date().toISOString() });
  if (/логін|капч/.test(reason)) chrome.notifications.create({ type: 'basic', iconUrl: 'icon.png', title: 'AutoIntel', message: reason });
}

async function onPageReady(tabId, msg) {
  if (!crawl || tabId !== crawl.tabId) return;
  if (msg.blocked) return stopCrawl('зупинено: сторінка логіну або капча — увійдіть вручну і запустіть знову');
  // scroll a bit so lazy lists load (their JSON gets captured by hook.js)
  await chrome.scripting?.executeScript?.({ target: { tabId }, func: () => window.scrollBy(0, 2500) }).catch(() => {});
  const [d0, d1] = crawl.plan.delay_seconds || [25, 60];
  await new Promise(r => setTimeout(r, rand(d0, d1)));
  if (!crawl) return;
  crawl.i++;
  if (crawl.i >= crawl.targets.length) return stopCrawl(`готово: ${crawl.targets.length} сторінок`);
  await chrome.storage.local.set({ crawlStatus: `йде: ${crawl.i + 1}/${crawl.targets.length}` });
  chrome.tabs.update(tabId, { url: crawl.targets[crawl.i].url });
}

chrome.tabs.onRemoved.addListener(id => { if (crawl && id === crawl.tabId) { crawl = null; chrome.storage.local.set({ crawlStatus: 'вкладку закрито' }); } });

chrome.alarms.create('crawl', { periodInMinutes: 15 });
chrome.alarms.onAlarm.addListener(async a => {
  if (a.name !== 'crawl') return;
  const c = await cfg(); if (!c.crawlEnabled || crawl) return;
  let plan; try { plan = await api('/api/ext/crawl-plan'); } catch (_) { return; }
  const every = (plan.run_every_minutes || 0) * 60000; if (!every) return;
  if (!c.lastCrawl || Date.now() - Date.parse(c.lastCrawl) >= every) startCrawl();
});

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.type === 'capture') { queue.push(...msg.items); if (!timer) timer = setTimeout(flush, 2000); reply({ ok: true }); return; }
  if (msg.type === 'api') { api(msg.path, msg.opts).then(reply).catch(e => reply({ error: String(e) })); return true; }
  if (msg.type === 'page_ready') { onPageReady(sender.tab?.id, msg); return; }
  if (msg.type === 'crawl_now') { startCrawl(true).then(() => reply({ ok: true })); return true; }
  if (msg.type === 'crawl_stop') { stopCrawl('зупинено вручну').then(() => reply({ ok: true })); return true; }
});
