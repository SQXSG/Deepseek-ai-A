const $ = (id) => document.getElementById(id);
const send = (m) => chrome.runtime.sendMessage(m);
const plain = (s) => (s || '').replace(/( - YouTube|_哔哩哔哩_bilibili)$/, '');
let tab, link, adding = false, note = '', shown = '', sure = false;

function row(x, s, same) {
  const li = document.createElement('li'), box = document.createElement('div'), name = document.createElement('b'), about = document.createElement('span'), del = document.createElement('button');
  const now = x.now || (x.key && x.key === s.run);
  li.className = x.error ? 'bad' : now ? 'now' : '';
  name.textContent = name.title = x.title || (x.url || '').replace('https://www.', '');
  about.textContent = [same ? '重複' : '', x.error || (x.id ? (now ? '整理中' : '等大肥魚整理') : now ? '正在看' : '等待播放')].filter(Boolean).join('・');
  del.textContent = '刪除';
  del.className = 'line';
  del.setAttribute('aria-label', `刪除 ${name.textContent}`);
  del.onclick = async () => { del.disabled = true; await send(x.id ? { do: 'forget', with: x.id } : { do: 'drop', with: x.key }); refresh(); };
  box.append(name, about);
  li.append(box, del);
  return li;
}

function show(s) {
  if (!s?.queue) { // 更新了檔案，但 Chrome 還在執行舊版
    $('title').textContent = '擴充功能有新版本';
    $('state').textContent = '按下按鈕後，再打開一次就會使用新版。';
    $('go').textContent = '使用新版';
    $('go').disabled = false;
    $('go').onclick = () => chrome.runtime.reload();
    for (const id of ['many', 'how', 'queue', 'hold']) $(id).hidden = true;
    return;
  }
  const app = s.app || {}, left = s.queue.filter((x) => !x.error).length, total = left + (app.got || []).length;
  const bad = s.offline || (s.hold && left ? s.hold : '');
  const study = app.busy || app.last || '';
  $('state').className = s.offline ? 'bad' : '';
  $('state').textContent = note || bad || (s.run && s.step ? s.step : s.step || (s.run ? '準備中' : '')) || study || s.last;
  $('count').textContent = total ? `排隊 ${total} 支` : s.queue.length ? `${s.queue.length} 支沒看成` : '沒有排隊的影片';
  $('hold').hidden = !left;
  $('hold').textContent = s.hold ? '繼續' : '暫停';
  $('hold').onclick = async () => { await send({ do: 'hold', with: !s.hold }); refresh(); };
  $('stop').hidden = !s.run;
  $('retry').hidden = !s.queue.some((x) => x.error);
  if (!$('hidden').matches(':focus')) $('hidden').checked = s.hidden;
  const all = [...(app.got || []), ...s.queue], name = (x) => x.title || x.url;
  const look = JSON.stringify([all, s.run]);
  $('clear').hidden = all.length < 2;
  if (look !== shown) { // 內容有變才重畫，按鈕才不會按到一半消失
    shown = look;
    $('queue').replaceChildren(...all.map((x, i) => row(x, s, all.findIndex((y) => name(y) === name(x)) < i)));
  }
  const inside = s.queue.some((x) => x.url === link);
  $('go').disabled = !link || adding;
  $('go').textContent = adding ? '讀取字幕中…' : inside ? '再加一次（已經在排隊）' : '加入排隊';
}

async function refresh() {
  show(await send({ ask: true }).catch(() => null));
}

async function add(urls, from) {
  adding = true;
  note = '';
  refresh();
  const r = await send({ add: { urls, tab: from, mode: document.querySelector('[name=mode]:checked').value, rate: Number($('rate').value) } });
  adding = false;
  note = r.error || (r.full ? '排隊最多 50 支，等看完一些再加' : from ? '' : `加入 ${r.added} 支`);
  setTimeout(() => { note = ''; }, 4000);
  refresh();
}

$('go').onclick = () => add([link], tab);
$('paste').onclick = async () => {
  const urls = videoLinks($('links').value);
  if (urls.length) {
    await add(urls);
    $('links').value = '';
  } else {
    note = '沒有找到 YouTube 或 Bilibili 影片網址';
    setTimeout(() => { note = ''; }, 4000);
    refresh();
  }
};
$('hidden').onchange = () => send({ do: 'hidden', with: $('hidden').checked });
$('clear').onclick = async () => { // 按兩次才刪，避免誤按
  if (!sure) {
    sure = true;
    $('clear').textContent = '再按一次，全部刪除';
    setTimeout(() => { sure = false; $('clear').textContent = '全部刪除'; }, 4000);
    return;
  }
  sure = false;
  $('clear').textContent = '全部刪除';
  await send({ do: 'clear' });
  refresh();
};
$('stop').onclick = () => send({ do: 'stop' });
$('retry').onclick = async () => { await send({ do: 'retry' }); refresh(); };

(async () => {
  const given = Number(new URLSearchParams(location.search).get('tab'));
  const found = given ? await chrome.tabs.get(given) : (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
  link = videoLink(found?.url || '');
  tab = found?.id;
  $('title').textContent = link ? plain(found.title) : '打開 YouTube 或 Bilibili 影片，或在下面貼上網址';
  if (!link) $('many').open = true;
  await refresh();
  setInterval(refresh, 1000);
})();
