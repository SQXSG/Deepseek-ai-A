// 從貼上的文字找出 YouTube 和 Bilibili 影片，整理成固定的網址。
function videoLink(text) {
  let u;
  try { u = new URL(text); } catch { return null; }
  const host = u.hostname.replace(/^(www|m)\./, '');
  if (host === 'youtube.com' || host === 'youtu.be') {
    const id = host === 'youtu.be' ? u.pathname.slice(1) : u.pathname === '/watch' ? u.searchParams.get('v') : (u.pathname.match(/^\/shorts\/([^/]+)/) || [])[1];
    return /^[\w-]{5,20}$/.test(id || '') ? `https://www.youtube.com/watch?v=${id}` : null;
  }
  if (host !== 'bilibili.com') return null;
  const id = (u.pathname.match(/\/video\/(BV\w{6,14})(\/|$)/) || [])[1], page = Number(u.searchParams.get('p')) || 1;
  return id ? `https://www.bilibili.com/video/${id}/${page > 1 ? `?p=${page}` : ''}` : null;
}
const videoLinks = (text) => [...new Set((text.match(/https?:\/\/[^\s"'<>，、。）)]+/g) || []).map(videoLink).filter(Boolean))];
