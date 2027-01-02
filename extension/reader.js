// 在影片頁面執行：讀標題、說明、字幕；沒有字幕時慢速播放，錄下聲音並擷取畫面。
// 只在使用者按下按鈕後執行，內容只送到本機的大肥魚。
globalThis.fatfish ??= (() => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const text = (q) => clean(document.querySelector(q)?.textContent);

  function where() {
    const u = new URL(location.href);
    if (u.hostname === 'www.youtube.com') {
      const id = u.pathname === '/watch' ? u.searchParams.get('v') : (u.pathname.match(/^\/shorts\/([\w-]+)/) || [])[1];
      return id ? { site: 'youtube', id, url: `https://www.youtube.com/watch?v=${id}` } : null;
    }
    const id = (u.pathname.match(/\/video\/(BV\w+)/) || [])[1];
    const page = Number(u.searchParams.get('p')) || 1;
    return id ? { site: 'bilibili', id, page, url: `https://www.bilibili.com/video/${id}/${page > 1 ? `?p=${page}` : ''}` } : null;
  }

  // YouTube：打開頁面上的「轉錄稿」面板來讀，讀完關上
  const SEGMENT = 'transcript-segment-view-model, ytd-transcript-segment-renderer';
  const BUTTON = ['ytd-video-description-transcript-section-renderer button', 'button[aria-label="Show transcript"]',
    'button[aria-label="顯示轉錄稿"]', 'button[aria-label="显示转录稿"]', 'button[aria-label="Transcript"]'];
  const seconds = (s) => clean(s).split(':').reduce((a, n) => a * 60 + (Number(n) || 0), 0);

  async function youtube() {
    const info = {
      title: text('ytd-watch-metadata h1') || clean(document.title.replace(/ - YouTube$/, '')),
      desc: clean(document.querySelector('ytd-watch-metadata #description')?.innerText), subs: [], note: '',
    };
    const opened = !document.querySelector(SEGMENT);
    if (opened) {
      const button = BUTTON.map((q) => document.querySelector(q)).find(Boolean);
      if (!button) return { ...info, note: '這支影片沒有提供轉錄稿' };
      button.click();
      for (let i = 0; i < 40 && !document.querySelector(SEGMENT); i++) await wait(200);
      await wait(300);
    }
    const rows = [...document.querySelectorAll(SEGMENT)];
    info.subs = rows.map((r) => ({
      t: seconds(r.querySelector('.ytwTranscriptSegmentViewModelTimestamp, .segment-timestamp')?.textContent),
      text: clean(r.querySelector('span[role="text"], .segment-text')?.textContent),
    })).filter((s) => s.text);
    if (opened) {
      const panel = rows[0]?.closest('ytd-engagement-panel-section-list-renderer');
      panel?.querySelector('#visibility-button button')?.click();
    }
    if (!info.subs.length) info.note = '讀不到轉錄稿';
    return info;
  }

  // Bilibili：用目前瀏覽器的登入狀態，向它自己的播放器接口要字幕
  async function bilibili(v) {
    const get = async (url) => {
      const r = await (await fetch(url, { credentials: 'include' })).json();
      if (r.code !== 0) throw new Error(r.message || 'Bilibili 沒有回應');
      return r.data;
    };
    const video = await get(`https://api.bilibili.com/x/web-interface/view?bvid=${v.id}`);
    const part = video.pages?.find((p) => p.page === v.page) || { cid: video.cid, part: '' };
    const info = { title: clean(video.title + (video.pages?.length > 1 ? `・${part.part}` : '')), desc: clean(video.desc), subs: [], note: '' };
    const player = await get(`https://api.bilibili.com/x/player/v2?aid=${video.aid}&cid=${part.cid}`);
    const all = player.subtitle?.subtitles || [];
    // 自動字幕偶爾會給到別支影片的，網址裡的編號對不上就不用
    const good = all.filter((s) => s.subtitle_url && (!s.subtitle_url.includes('/ai_subtitle/') || s.subtitle_url.includes(`${video.aid}${part.cid}`)));
    const pick = good.find((s) => /^zh/.test(s.lan)) || good.find((s) => /zh/.test(s.lan)) || good[0];
    if (!pick) {
      info.note = player.need_login_subtitle ? '要先登入 Bilibili 才讀得到字幕' : '這支影片沒有字幕';
      return info;
    }
    const body = await (await fetch(pick.subtitle_url.replace(/^(https?:)?\/\//, 'https://'))).json();
    info.subs = (body.body || []).map((s) => ({ t: Math.round(s.from), text: clean(s.content) })).filter((s) => s.text);
    return info;
  }

  const ask = async (message) => {
    const r = await chrome.runtime.sendMessage(message);
    if (r?.error) throw new Error(r.error);
    return r;
  };
  const tell = (step) => chrome.runtime.sendMessage({ step }).catch(() => {});
  const clock = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
  const advert = () => Boolean(document.querySelector('.ad-showing'));
  let stopping = false, running = false;

  function player() {
    const video = [...document.querySelectorAll('video')].sort((a, b) => b.clientWidth - a.clientWidth)[0];
    if (!video || !Number.isFinite(video.duration) || !video.videoWidth) throw new Error('影片還沒載入，先播放一下再試');
    if (advert()) throw new Error('正在播放廣告，等廣告結束再按一次');
    const canvas = document.createElement('canvas'), scale = Math.min(1, 1280 / video.videoWidth);
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    const pen = canvas.getContext('2d', { willReadFrequently: true });
    const shoot = () => {
      pen.drawImage(video, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL('image/jpeg', 0.75).split(',')[1];
    };
    return { video, canvas, pen, shoot };
  }

  // 快速：平均跳到各個時間點擷取畫面，不聽聲音
  async function glance(id) {
    const { video, shoot } = player();
    const count = Math.round(Math.min(45, Math.max(8, video.duration / 8)));
    const back = video.currentTime, playing = !video.paused;
    video.pause();
    try {
      for (let i = 0; i < count && !stopping; i++) {
        const t = (video.duration * (i + 0.5)) / count;
        const ready = new Promise((r) => video.addEventListener('seeked', r, { once: true }));
        video.currentTime = t;
        await Promise.race([ready, wait(6000)]);
        for (let k = 0; k < 20 && video.readyState < 2; k++) await wait(150);
        await wait(80);
        await ask({ post: '/frame', data: { id, t, jpeg: shoot() } });
        tell(`讀取畫面 ${i + 1} / ${count}`);
      }
    } finally {
      video.currentTime = back;
      if (playing) video.play().catch(() => {});
    }
  }

  // 完整：從頭慢速播放，同時錄下聲音給大肥魚聽寫，畫面有變化時擷取一張
  async function watch(id, here, rate) {
    const { video, pen, canvas, shoot } = player();
    const length = video.duration, back = video.currentTime, speed = video.playbackRate, was = !video.paused;
    const sound = new AudioContext({ sampleRate: 16000 });
    if (sound.state !== 'running') await Promise.race([sound.resume(), wait(1500)]);
    if (sound.state !== 'running') {
      sound.close();
      throw new Error('Chrome 還不允許讀取聲音。請先在影片上點一下（例如暫停再播放），再按一次');
    }
    const sending = [];
    let buffer = [], held = 0, from = 0, failed = null, source = null, track = null;
    const flush = () => {
      if (!held) return;
      const all = new Int16Array(held);
      let at = 0;
      for (const b of buffer) { all.set(b, at); at += b.length; }
      buffer = []; held = 0;
      const bytes = new Uint8Array(all.buffer);
      let text = '';
      for (let i = 0; i < bytes.length; i += 32768) text += String.fromCharCode(...bytes.subarray(i, i + 32768));
      sending.push(ask({ post: '/part', data: { id, t: from, rate, pcm: btoa(text) } }).catch((e) => { failed ??= e; }));
    };
    const tap = sound.createScriptProcessor(4096, 1, 1), mute = sound.createGain();
    mute.gain.value = 0;
    tap.connect(mute).connect(sound.destination);
    tap.onaudioprocess = (e) => {
      if (advert() || video.paused || video.seeking) return;
      if (!held) from = Math.max(0, video.currentTime - (4096 / 16000) * rate);
      const x = e.inputBuffer.getChannelData(0), out = new Int16Array(x.length);
      for (let i = 0; i < x.length; i++) out[i] = Math.max(-1, Math.min(1, x[i])) * 32767;
      buffer.push(out);
      held += out.length;
      if (held >= 160000) flush(); // 每 10 秒送一段
    };
    const stream = video.captureStream();
    let last = null, shots = 0, next = 0;
    try {
      video.currentTime = 0;
      video.playbackRate = rate;
      await video.play();
      while (!stopping && !failed && where()?.url === here && !video.ended && video.currentTime < length - 0.7) {
        const now = stream.getAudioTracks().find((t) => t.readyState === 'live');
        if (now && now !== track) { // 廣告結束或換畫質時，聲音來源會換新的
          source?.disconnect();
          source = sound.createMediaStreamSource(new MediaStream([now]));
          source.connect(tap);
          track = now;
        }
        if (!advert()) {
          if (video.playbackRate !== rate) video.playbackRate = rate;
          if (!document.hidden && !video.paused && shots < 180 && Date.now() >= next) {
            pen.drawImage(video, 0, 0, 32, 18);
            const tiny = pen.getImageData(0, 0, 32, 18).data;
            let diff = last ? 0 : 255;
            if (last) { for (let i = 0; i < tiny.length; i += 4) diff += Math.abs(tiny[i] - last[i]); diff /= tiny.length / 4; }
            if (diff > 5) {
              const t = video.currentTime;
              last = tiny;
              shots++;
              next = Date.now() + 4000;
              await ask({ post: '/frame', data: { id, t, jpeg: shoot() } });
            }
          }
          const left = Math.ceil((length - video.currentTime) / rate / 60);
          tell(video.paused ? '影片暫停了，繼續播放就會接著學' : `慢速播放 ${clock(video.currentTime)} / ${clock(length)}，約還要 ${left} 分鐘`);
        } else tell('廣告播放中，等它結束');
        await wait(500);
      }
      flush();
      await Promise.all(sending);
      if (failed) throw failed;
    } finally {
      tap.onaudioprocess = null;
      source?.disconnect();
      sound.close();
      if (where()?.url === here) {
        video.playbackRate = speed;
        video.pause();
        video.currentTime = back;
        if (was && !stopping) video.play().catch(() => {});
      }
    }
  }

  async function read(mode, rate, speech) {
    const v = where();
    if (!v) throw new Error('請先打開一支 YouTube 或 Bilibili 影片');
    tell('讀取字幕');
    const info = await (v.site === 'youtube' ? youtube() : bilibili(v));
    const full = mode === 'full' || (mode === 'auto' && !info.subs.length);
    if (full && !speech && !info.subs.length) throw new Error(`${info.note}，需要用聽的。請在大肥魚的「進階」按「下載語音模型」，或改選「快速」`);
    const { id } = await ask({ post: '/open', data: { url: v.url, title: info.title, desc: info.desc, subs: info.subs } });
    if (full) await watch(id, v.url, rate);
    else if (!info.subs.length || mode === 'quick') await glance(id);
    tell('交給大肥魚');
    await ask({ post: '/close', data: { id } });
  }

  async function run(mode, rate, speech) {
    if (running) return;
    running = true;
    stopping = false;
    try {
      await read(mode, rate, speech);
      chrome.runtime.sendMessage({ done: '已交給大肥魚，它會在沒有操作遊戲時學習' }).catch(() => {});
    } catch (e) {
      chrome.runtime.sendMessage({ fail: e.message }).catch(() => {});
    } finally {
      running = false;
    }
  }
  return { where, run, stop: () => { stopping = true; } };
})();
