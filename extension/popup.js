const $ = (id) => document.getElementById(id);
const OK = /^https:\/\/(www\.youtube\.com\/(watch\?|shorts\/)|www\.bilibili\.com\/(.*\/)?video\/BV)/;
let tab;

function show(s) {
  const app = s.app || {};
  const mine = s.busy || s.tab === tab; // 別支影片的結果不顯示在這裡
  const bad = (mine && s.error) || s.offline;
  $('state').className = bad ? 'bad' : mine && s.step && !s.busy && !app.busy ? 'ok' : '';
  $('state').textContent = bad || (s.busy ? `${s.step}…` : app.busy ? app.busy : mine && s.step ? app.last || s.step : '');
  $('go').disabled = !tab || s.busy || Boolean(s.offline);
  $('go').hidden = s.busy;
  $('stop').hidden = !s.busy;
}

async function refresh() {
  show(await chrome.runtime.sendMessage({ ask: true }));
}

(async () => {
  const given = Number(new URLSearchParams(location.search).get('tab'));
  const found = given ? await chrome.tabs.get(given) : (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
  tab = OK.test(found?.url || '') ? found.id : 0;
  $('title').textContent = tab ? found.title.replace(/( - YouTube|_哔哩哔哩_bilibili)$/, '') : '請先打開一支 YouTube 或 Bilibili 影片';
  await refresh();
  setInterval(refresh, 1000);
})();

$('go').onclick = () => {
  $('go').disabled = true;
  chrome.runtime.sendMessage({ send: tab, mode: document.querySelector('[name=mode]:checked').value, rate: Number($('rate').value) });
};

$('stop').onclick = () => chrome.runtime.sendMessage({ stop: true });
