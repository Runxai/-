const $ = id => document.getElementById(id);
async function load() {
  const c = await chrome.storage.local.get(null);
  $('server').value = c.server || 'http://127.0.0.1:8000'; $('token').value = c.token || ''; $('crawl').checked = !!c.crawlEnabled;
  const s = c.stats || { sent: 0, rows: 0, errors: 0 };
  $('stats').textContent = `Надіслано: ${s.sent} · записів: ${s.rows} · помилок: ${s.errors}`;
  $('crawlStatus').textContent = 'Обхід: ' + (c.crawlStatus || 'не запускався') + (c.lastCrawl ? ` (${new Date(c.lastCrawl).toLocaleString()})` : '');
}
$('save').onclick = async () => { await chrome.storage.local.set({ server: $('server').value.replace(/\/$/, ''), token: $('token').value, crawlEnabled: $('crawl').checked }); load(); };
$('run').onclick = () => chrome.runtime.sendMessage({ type: 'crawl_now' }).then(load);
$('stop').onclick = () => chrome.runtime.sendMessage({ type: 'crawl_stop' }).then(load);
$('dash').onclick = async () => { const c = await chrome.storage.local.get('server'); chrome.tabs.create({ url: c.server || 'http://127.0.0.1:8000' }); };
load(); setInterval(load, 3000);
