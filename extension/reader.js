// 在影片頁面執行：讀標題、說明、字幕；沒有字幕時慢速播放，錄下聲音並擷取畫面。
// 只看使用者加入排隊的影片，內容只送到本機的大肥魚。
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
  let stopping = false, running = false, key = '', quieted = null;
  const tell = (step, more) => chrome.runtime.sendMessage({ key, step, ...more }).catch(() => {});
  const clock = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
  const advert = () => Boolean(document.querySelector('.ad-showing'));
  const biggest = () => [...document.querySelectorAll('video')].sort((a, b) => b.clientWidth - a.clientWidth)[0];

  // 沒有人點過這個分頁時，Chrome 只准靜音播放；靜音不影響錄下來的聲音
  async function play(video) {
    try {
      await Promise.race([video.play(), wait(5000)]);
    } catch (e) {
      if (e.name !== 'NotAllowedError') return;
      if (!video.muted) { video.muted = true; quieted = video; }
      await Promise.race([video.play(), wait(5000)]).catch(() => {});
    }
  }

  // 等影片載入、廣告播完
  async function player() {
    const end = Date.now() + 40000, last = Date.now() + 240000;
    let video;
    for (;;) {
      video = biggest();
      if (video && !advert() && Number.isFinite(video.duration) && video.videoWidth) break;
      if (stopping || Date.now() > (advert() ? last : end)) throw new Error('影片沒有載入，可能需要登入或無法播放');
      tell(advert() ? '廣告播放中，等它結束' : '等影片載入');
      if (video?.paused) await play(video);
      await wait(1000);
    }
    const canvas = document.createElement('canvas'), scale = Math.min(1, 1280 / video.videoWidth);
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    const pen = canvas.getContext('2d', { willReadFrequently: true });
    const shoot = () => {
      pen.drawImage(video, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL('image/jpeg', 0.75).split(',')[1];
    };
    return { video, pen, shoot };
  }

  // 把聲音換算成 16 kHz 單聲道，先濾掉太高的聲音
  function shrink(rate) {
    const ratio = rate / 16000, half = Math.ceil(8 * ratio), kernels = new Map();
    let rest = new Float32Array(half), at = half;
    const kernel = (f) => {
      const id = Math.round(f * 256);
      if (!kernels.has(id)) {
        const k = new Float32Array(2 * half + 1);
        let sum = 0;
        for (let i = -half; i <= half; i++) {
          const x = (i - id / 256) / ratio, w = Math.abs(x) < 8 ? 0.5 + 0.5 * Math.cos((Math.PI * x) / 8) : 0;
          sum += k[i + half] = w * (x ? Math.sin(Math.PI * x) / (Math.PI * x) : 1);
        }
        for (let i = 0; i < k.length; i++) k[i] /= sum;
        kernels.set(id, k);
      }
      return kernels.get(id);
    };
    return (x) => {
      const all = new Float32Array(rest.length + x.length), out = [];
      all.set(rest);
      all.set(x, rest.length);
      for (; at + half + 1 < all.length; at += ratio) {
        const c = Math.floor(at), k = kernel(at - c);
        let v = 0;
        for (let i = -half; i <= half; i++) v += all[c + i] * k[i + half];
        out.push(Math.max(-1, Math.min(1, v)) * 32767);
      }
      const cut = Math.max(0, Math.floor(at) - half);
      rest = all.slice(cut);
      at -= cut;
      return Int16Array.from(out);
    };
  }

  // 快速：平均跳到各個時間點擷取畫面，不聽聲音
  async function glance(id) {
    const { video, shoot } = await player();
    const count = Math.round(Math.min(45, Math.max(8, video.duration / 8)));
    video.pause();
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
  }

  // 完整：從頭慢速播放，同時錄下聲音給大肥魚聽寫，畫面有變化時擷取一張
  async function watch(id, here, rate) {
    const { video, pen, shoot } = await player();
    const length = video.duration, sending = [];
    let buffer = [], held = 0, from = 0, failed = null, track = null, ears = null, wake = () => {};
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
    const hear = async (source) => {
      let small = null, kind = 0, heard = 0;
      for (;;) {
        const { value, done } = await source.read();
        if (done) return;
        const n = value.numberOfFrames, seconds = n / value.sampleRate;
        if (!advert() && !video.paused && !video.seeking) {
          const mix = new Float32Array(n), one = new Float32Array(n);
          for (let c = 0; c < value.numberOfChannels; c++) {
            value.copyTo(one, { planeIndex: c, format: 'f32-planar' });
            for (let i = 0; i < n; i++) mix[i] += one[i] / value.numberOfChannels;
          }
          if (kind !== value.sampleRate) small = shrink(kind = value.sampleRate);
          if (!held) from = Math.max(0, video.currentTime - seconds * rate);
          const out = small(mix);
          buffer.push(out);
          held += out.length;
          if (held >= 160000) flush(); // 每 10 秒送一段
        }
        value.close();
        heard += seconds;
        if (heard > 0.5) { heard = 0; wake(); }
      }
    };
    // 分頁在背景時，Chrome 會把計時器放慢；有聲音進來就提早醒來
    const pause = () => Promise.race([wait(500), new Promise((r) => { wake = r; })]);
    const stream = video.captureStream();
    let last = null, shots = 0, next = 0;
    try {
      video.currentTime = 0;
      video.playbackRate = rate;
      await play(video);
      while (!stopping && !failed && where()?.url === here && !video.ended && video.currentTime < length - 0.7) {
        const now = stream.getAudioTracks().find((t) => t.readyState === 'live');
        if (now && now !== track) { // 廣告結束或換畫質時，聲音來源會換新的
          ears?.cancel().catch(() => {});
          ears = new MediaStreamTrackProcessor({ track: now }).readable.getReader();
          hear(ears).catch(() => {});
          track = now;
        }
        if (video.paused) await play(video);
        if (!advert()) {
          if (video.playbackRate !== rate) video.playbackRate = rate;
          if (!video.paused && shots < 180 && Date.now() >= next) {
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
          if (!video.paused) {
            const left = Math.ceil((length - video.currentTime) / rate / 60);
            tell(`播放 ${clock(video.currentTime)} / ${clock(length)}，約還要 ${left} 分鐘`);
          }
        } else tell('廣告播放中，等它結束');
        await pause();
      }
      flush();
      await Promise.all(sending);
      if (failed) throw failed;
    } finally {
      ears?.cancel().catch(() => {});
      video.playbackRate = 1;
      video.pause();
    }
  }

  const words = (v) => (v.site === 'youtube' ? youtube() : bilibili(v));

  // 加入排隊時，在使用者正在看的分頁先讀好標題和字幕
  async function peek() {
    const v = where();
    return v && { url: v.url, info: await words(v) };
  }

  async function read(mode, rate, speech, known) {
    const v = where();
    if (!v) throw new Error('打不開這支影片，可能需要登入或已經下架');
    tell('讀取字幕');
    if (!known && v.site === 'youtube') { // 剛打開的頁面，等標題出來
      for (let i = 0; i < 40 && !text('ytd-watch-metadata h1'); i++) await wait(250);
    }
    const info = known || await words(v);
    tell('讀取影片', { title: info.title });
    const full = mode === 'full' || (mode === 'auto' && !info.subs.length);
    if (full && !speech && !info.subs.length) throw new Error(`${info.note}，需要用聽的。請在大肥魚的「進階」按「下載語音模型」，或改選「快速」`);
    const { id } = await ask({ post: '/open', data: { url: v.url, title: info.title, desc: info.desc, subs: info.subs } });
    if (full) await watch(id, v.url, rate);
    else if (!info.subs.length || mode === 'quick') await glance(id);
    tell('交給大肥魚');
    await ask({ post: '/close', data: { id } });
  }

  async function run(id, ...how) {
    if (running) return;
    running = true;
    stopping = false;
    key = id;
    try {
      await read(...how);
      chrome.runtime.sendMessage({ key, done: true }).catch(() => {});
    } catch (e) {
      chrome.runtime.sendMessage({ key, fail: e.message }).catch(() => {});
    } finally {
      if (quieted) quieted.muted = false; // 不要影響使用者之後看影片
      running = false;
    }
  }
  return { where, peek, run, stop: () => { stopping = true; } };
})();
