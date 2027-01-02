// 只和本機的大肥魚溝通（127.0.0.1），不會把資料傳到其他地方。
const APP = 'http://127.0.0.1:47831';
let now = { busy: false, step: '', error: '' };

async function post(path, data = {}) {
  let r;
  try {
    r = await fetch(APP + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
  } catch {
    throw new Error('連不到大肥魚。請打開大肥魚，在「進階」分頁勾選「接收影片學習」');
  }
  const out = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(out.error || `大肥魚沒有收下（${r.status}）`);
  return out;
}

async function send(tab, mode, rate) {
  now = { busy: true, step: '準備中', error: '', tab };
  try {
    const app = await post('/status'); // 先確認大肥魚開著，免得白讀一次
    await chrome.scripting.executeScript({ target: { tabId: tab }, files: ['reader.js'] });
    await chrome.scripting.executeScript({ target: { tabId: tab }, args: [mode, rate, Boolean(app.speech)], func: (...a) => { globalThis.fatfish.run(...a); } });
  } catch (e) {
    now = { busy: false, step: '', error: e.message, tab };
  }
}

const stop = (tab) => chrome.scripting.executeScript({ target: { tabId: tab }, func: () => globalThis.fatfish?.stop() });
chrome.tabs.onRemoved.addListener((tab) => {
  if (now.busy && tab === now.tab) now = { busy: false, step: '', error: '影片分頁關掉了，這次沒有學完' };
});

chrome.runtime.onMessage.addListener((m, from, reply) => {
  const tab = from.tab?.id;
  if (m.post) post(m.post, m.data).then(reply, (e) => reply({ error: e.message }));
  else if (m.ask) post('/status').then((app) => reply({ ...now, app }), (e) => reply({ ...now, offline: e.message }));
  else {
    if (m.step) now = { busy: true, step: m.step, error: '', tab }; // 背景程式重新啟動後，也能從這裡接回來
    else if (m.done) now = { busy: false, step: m.done, error: '', tab };
    else if (m.fail) now = { busy: false, step: '', error: m.fail, tab };
    else if (m.send && !now.busy) send(m.send, m.mode, m.rate);
    else if (m.stop && now.busy) stop(now.tab);
    return false;
  }
  return true;
});
