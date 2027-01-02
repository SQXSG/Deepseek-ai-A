// 影片排隊：只存網址，一次看一支，看完就刪掉。只和本機的大肥魚溝通（127.0.0.1），不會把資料傳到其他地方。
importScripts('links.js');
const APP = 'http://127.0.0.1:47831', OFFLINE = '連不到大肥魚', MOST = 50;
let step = '', beat = Date.now(), chain = Promise.resolve(), pumping = false, again = false;

async function post(path, data = {}) {
  let r;
  try {
    r = await fetch(APP + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
  } catch {
    throw new Error(`${OFFLINE}。請打開大肥魚，在「進階」分頁勾選「接收影片學習」`);
  }
  const out = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(out.error || `大肥魚沒有收下（${r.status}）`);
  return out;
}

// 狀態存在 Chrome 裡，背景程式被關掉或重新開啟 Chrome 都還在。修改一律排隊，避免互相蓋掉。
// queue 排隊的影片、run 正在看的、win 背景視窗、hold 暫停的原因、hidden 在背景看、last 上一支的結果
const load = async () => ({ queue: [], run: null, win: null, hold: '', hidden: true, last: '', ...await chrome.storage.local.get() });
function change(fn) {
  const job = chain.then(async () => {
    const s = await load(), out = await fn(s);
    await chrome.storage.local.set(s);
    chrome.action.setBadgeText({ text: s.queue.length ? String(s.queue.length) : '' });
    return out;
  });
  chain = job.catch(() => {});
  return job;
}

async function closeWindow() {
  const win = await change((s) => { const w = s.win; s.win = null; return w; });
  if (win) await chrome.windows.remove(win.window).catch(() => {});
}

// 一支影片結束。error 是空的就從排隊刪掉；連不到大肥魚時留著，之後再試。
async function finish(key, error = '') {
  const mine = await change((s) => {
    if (s.run?.key !== key) return false;
    const item = s.queue.find((x) => x.key === key);
    s.run = null;
    if (item && !error) {
      s.queue = s.queue.filter((x) => x !== item);
      s.last = `看完「${item.title || item.url}」，已交給大肥魚`;
    } else if (item && !error.startsWith(OFFLINE)) item.error = error;
    return true;
  });
  step = error.startsWith(OFFLINE) ? error : '';
  if (mine && !error.startsWith(OFFLINE)) pump();
}

async function pump() {
  if (pumping) { again = true; return; }
  pumping = true;
  try {
    do { again = false; } while (await next() || again);
  } catch (e) {
    step = e.message;
  } finally {
    pumping = false;
  }
}

// 開始下一支。回傳 true 代表不用播放就完成了，可以馬上再看下一支。
async function next() {
  const s = await load();
  if (s.run) return false;
  const item = s.hold ? null : s.queue.find((x) => !x.error);
  if (!item) {
    step = '';
    await closeWindow();
    if (!s.queue.some((x) => !x.error)) chrome.alarms.clear('look');
    return false;
  }
  chrome.alarms.create('look', { periodInMinutes: 1 });
  const app = await post('/status');
  if (app.waiting >= 10) {
    step = `大肥魚還有 ${app.waiting} 支要整理，整理完再繼續`;
    return false;
  }
  beat = Date.now();
  if (item.mode === 'auto' && item.info?.subs.length) { // 加入時已經讀到字幕，不用播放
    await change((n) => { n.run = { key: item.key }; });
    try {
      const { id } = await post('/open', { url: item.url, ...item.info });
      await post('/close', { id });
      await change((n) => { n.run = null; n.queue = n.queue.filter((x) => x.key !== item.key); n.last = `讀完「${item.title}」的字幕，已交給大肥魚`; });
      return true;
    } catch (e) {
      await finish(item.key, e.message);
      return false;
    }
  }
  step = '打開影片';
  let win = s.win;
  if (win && !await chrome.tabs.get(win.tab).catch(() => null)) win = null;
  if (!win) {
    const made = await chrome.windows.create({ url: 'about:blank', ...(s.hidden ? { state: 'minimized' } : { focused: false }) });
    win = { window: made.id, tab: made.tabs[0].id };
  }
  const go = await change((n) => {
    n.win = win;
    if (!n.queue.some((x) => x.key === item.key) || n.hold) return false; // 開視窗時被刪掉或暫停了
    n.run = { key: item.key, tab: win.tab, stage: 'load' };
    return true;
  });
  if (!go) return true;
  await chrome.tabs.update(win.tab, { muted: true, url: item.url });
  return false;
}

// 頁面載入後開始讀。Chrome 可能通知很多次，只做一次。
async function begin(tab, url) {
  const item = await change((s) => {
    if (s.run?.tab !== tab || s.run.stage !== 'load') return null;
    const item = s.queue.find((x) => x.key === s.run.key) || null;
    if (url !== undefined && item?.url !== videoLink(url)) return null; // 還停在空白頁或上一支
    s.run.stage = 'read';
    return item;
  });
  if (!item) return;
  beat = Date.now();
  try {
    const app = await post('/status');
    await chrome.scripting.executeScript({ target: { tabId: tab }, files: ['reader.js'] });
    await chrome.scripting.executeScript({ target: { tabId: tab }, args: [item.key, item.mode, item.rate, Boolean(app.speech), item.info || null],
      func: (...a) => { globalThis.fatfish.run(...a); } });
  } catch (e) {
    await finish(item.key, e.message);
  }
}

async function add(m) {
  const found = [];
  for (const url of m.urls.map(videoLink).filter(Boolean)) {
    const item = { key: crypto.randomUUID(), url, title: '', mode: m.mode, rate: m.rate };
    if (m.tab) { // 正在看的分頁：先把標題和字幕讀好
      try {
        await chrome.scripting.executeScript({ target: { tabId: m.tab }, files: ['reader.js'] });
        const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: m.tab }, func: () => globalThis.fatfish.peek() });
        if (result?.url === url) Object.assign(item, { info: result.info, title: result.info.title });
      } catch { /* 讀不到就等輪到它時再讀 */ }
    }
    found.push(item);
  }
  const added = await change((s) => {
    const fresh = found.slice(0, Math.max(0, MOST - s.queue.length)); // 同一支可以排很多次，要不要刪由使用者決定
    s.queue = s.queue.concat(fresh);
    return fresh.length;
  });
  pump();
  return { added, full: (await load()).queue.length >= MOST };
}

const act = {
  forget: (id) => post('/drop', { id }), // 已經交給大肥魚、還沒整理的
  clear: async () => {
    await change((s) => { s.queue = []; s.run = null; });
    const app = await post('/status').catch(() => ({}));
    for (const x of app.got || []) await post('/drop', { id: x.id }).catch(() => {});
  },
  drop: (key) => change((s) => { s.queue = s.queue.filter((x) => x.key !== key); if (s.run?.key === key) s.run = null; }),
  hold: async (on) => {
    const run = await change((s) => { const r = s.run; s.hold = on ? '已暫停' : ''; s.run = on ? null : s.run; return r; });
    if (on && run) step = '';
  },
  retry: () => change((s) => { for (const x of s.queue) delete x.error; }),
  hidden: (on) => change((s) => { s.hidden = Boolean(on); }),
  stop: async () => {
    const { run } = await load();
    if (run?.stage === 'read') await chrome.scripting.executeScript({ target: { tabId: run.tab }, func: () => globalThis.fatfish?.stop() });
  },
};

async function report() {
  const s = await load();
  const out = { queue: s.queue.map(({ key, url, title, error }) => ({ key, url, title, error })), run: s.run?.key || '', hold: s.hold, hidden: s.hidden, last: s.last, step };
  return post('/status').then((app) => ({ ...out, app }), (e) => ({ ...out, offline: e.message }));
}

chrome.runtime.onMessage.addListener((m, from, reply) => {
  const say = (job) => { job.then((x) => reply(x ?? {}), (e) => reply({ error: e.message })); return true; };
  if (m.post) { beat = Date.now(); return say(post(m.post, m.data)); }
  if (m.ask) return say(report());
  if (m.add) return say(add(m.add));
  if (m.do in act) return say(act[m.do](m.with).then(() => { if (m.do !== 'hidden') pump(); }));
  load().then(async (s) => {
    if (s.run?.key !== m.key) return; // 已經刪掉或換下一支了
    beat = Date.now();
    if (m.title) await change((n) => { const x = n.queue.find((q) => q.key === m.key); if (x) x.title = m.title; });
    if (m.step) step = m.step;
    if (m.done) await finish(m.key);
    if (m.fail) await finish(m.key, m.fail);
  });
  return false;
});

chrome.tabs.onUpdated.addListener((tab, info, now) => { if (info.status === 'complete') begin(tab, now.url || ''); });
chrome.tabs.onRemoved.addListener((tab) => change((s) => {
  if (s.win?.tab !== tab) return;
  s.win = null;
  if (s.run?.tab === tab) { s.run = null; s.hold = '你關掉了學習用的視窗，已暫停'; }
}));
chrome.alarms.onAlarm.addListener(async () => {
  const { run } = await load();
  if (!run) return pump(); // 大肥魚剛才沒開，再試一次
  if (run.stage === 'load' && Date.now() - beat > 50000) return begin(run.tab); // 頁面一直轉，但影片可能已經好了
  if (Date.now() - beat > 300000) return finish(run.key, '影片 5 分鐘沒有反應');
});
// 重新開啟 Chrome 或更新擴充功能後，從還沒看完的那支重新開始
const restart = async () => { await closeWindow(); await change((s) => { s.run = null; }); pump(); };
chrome.runtime.onStartup.addListener(async () => { await change((s) => { s.win = null; }); restart(); });
chrome.runtime.onInstalled.addListener(restart);
