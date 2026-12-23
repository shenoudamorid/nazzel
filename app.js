'use strict';
const $ = id => document.getElementById(id);
const DEFAULT_SERVER = 'https://nazzel-shenouda.onrender.com';
const DEPLOY = 'https://render.com/deploy?repo=https://github.com/shenoudamorid/nazzel';
const LIBRARY_MAX = 30;

const store = {
  get(k) { try { return localStorage.getItem('nazzel.' + k); } catch { return null; } },
  set(k, v) { try { v == null ? localStorage.removeItem('nazzel.' + k) : localStorage.setItem('nazzel.' + k, v); } catch {} },
};
const mode = () => store.get('mode') || 'best';
const server = () => store.get('server') || DEFAULT_SERVER;
const pause = ms => new Promise(done => setTimeout(done, ms));
const size = n => n >= 1048576 ? (n / 1048576).toFixed(n > 1e8 ? 0 : 1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';
const findLink = text => (String(text).match(/https?:\/\/[^\s"'<>\\`\u0600-\u06ff]+/i) || [''])[0];

/* ---- the circle: always the next thing to do ---- */
const ICONS = {
  down: 'M22 7v26M11 23l11 11 11-11',
  up: 'M22 29V7M13 16l9-9 9 9M8 26v9a3 3 0 0 0 3 3h22a3 3 0 0 0 3-3v-9',
  add: 'M22 9v26M9 22h26',
  again: 'M35 22a13 13 0 1 1-4-9.4M35 6v8h-8',
};
let onTap = () => {}, onAlt = () => {};
function show({ look = '', icon, big, small, say, tap = () => {}, alt }) {
  document.body.className = look;
  $('icon').style.display = icon ? '' : 'none';
  if (icon) $('icon').firstElementChild.setAttribute('d', ICONS[icon]);
  $('big').hidden = big == null; if (big != null) $('big').textContent = big;
  $('small').hidden = !small; if (small) $('small').textContent = small;
  $('say').textContent = say;
  $('alt').hidden = !alt; if (alt) [$('alt').textContent, onAlt] = alt;
  $('circle').setAttribute('aria-label', small || say);
  onTap = tap;
}
const gauge = part => { $('gauge').firstElementChild.style.strokeDashoffset = 100 - 100 * part; };
$('circle').onclick = () => onTap();
$('alt').onclick = () => onAlt();

const idle = (say = 'Copy a video link, then tap the circle.') => { gauge(0); show({ icon: 'down', say, tap: start }); };
const failed = (say, link) => { gauge(0); show({ icon: 'again', say, tap: () => link ? download(link) : start(), alt: ['Use another link', () => idle()] }); };
const counting = (part, say) => { gauge(part); show({ look: 'count', big: Math.round(part * 100), small: 'PERCENT', say, alt: ['Cancel', cancel] }); };
const waiting = say => show({ look: 'busy', icon: 'down', say, alt: ['Cancel', cancel] });

/* ---- the server ---- */
let awake = null;
async function ask(path, options = {}, limit = 30000) {
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), limit);
  try {
    const response = await fetch(server() + path, { ...options, signal: stop.signal, cache: 'no-store' });
    return { ok: response.ok, status: response.status, data: await response.json() };
  } finally { clearTimeout(timer); }
}
// A sleeping server takes a minute or more to get up. Until then requests hang or fail, so keep asking.
// A server that was never there says so at once, and is asked only once.
async function knock() {
  const began = Date.now();
  while (Date.now() - began < 170000) {
    const asked = Date.now();
    try {
      const r = await ask('/health', {}, 55000);
      if (r.ok && r.data.ok) { store.set('seen', '1'); return true; }
    } catch {}
    if (!navigator.onLine || (!store.get('seen') && Date.now() - asked < 8000)) return false;
    await pause(3000);
  }
  return false;
}
function wake() {
  if (!awake) {
    const mine = awake = knock().then(up => { if (!up && awake === mine) awake = null; return up; });
  }
  return awake;
}
async function setup() {
  if (store.get('seen')) return idle();
  if (store.get('building')) return building();
  show({ look: 'busy', icon: 'down', say: 'Looking for your server.' });
  if (await wake()) return idle();
  if (!navigator.onLine) return failed('You are offline. Connect and tap the circle.');
  if (current !== 'boot') return;
  show({
    icon: 'add', say: 'One last step, once only: make your own free server. Tap the circle, sign in, then approve it.',
    tap: () => { store.set('building', Date.now()); window.open(DEPLOY, '_blank'); setTimeout(building, 900); },
    alt: ['I already have one', () => { current = ''; $('settings').showModal(); checkServer(); }],
  });
}
async function building() {
  show({ look: 'busy', icon: 'down', say: 'Waiting for your server. The first build takes about 5 minutes.', alt: ['Open Render again', () => window.open(DEPLOY, '_blank')] });
  for (;;) {
    if (!document.hidden && await wake()) { store.set('building', null); return idle('Your server is ready. Copy a video link, then tap the circle.'); }
    await pause(8000);
  }
}

/* ---- one download ---- */
let run = 0, current = 'boot';
function cancel() { run++; store.set('job', null); idle(); }
async function start() {
  let text = '';
  try { text = await navigator.clipboard.readText(); } catch { return idle('Tap the circle, then tap Paste.'); }
  const link = findLink(text);
  if (!link) return idle('No link is copied. Copy the video link first, then tap the circle.');
  download(link);
}
async function download(link) {
  const mine = ++run;
  let screen;
  try { screen = await navigator.wakeLock?.request('screen'); } catch {}
  try {
    waiting('Finding the video.');
    const slow = setTimeout(() => { if (mine === run) waiting('Waking your server. This takes about a minute after a break.'); }, 4000);
    const up = await wake();
    clearTimeout(slow);
    if (mine !== run) return;
    if (!up) return failed(navigator.onLine ? 'Your server did not answer. Tap to try again.' : 'You are offline. Connect and tap the circle.', link);
    waiting('Finding the video.');
    const made = await ask('/jobs', { method: 'POST', body: JSON.stringify({ link, mode: mode() }) });
    if (mine !== run) return;
    if (!made.ok) return failed(made.data.error, link);
    store.set('job', JSON.stringify({ id: made.data.id, link, at: Date.now() }));
    await follow(made.data.id, link, mine);
  } catch {
    awake = null;
    if (mine === run) failed('The connection dropped. Tap to try again.', link);
  } finally { screen?.release().catch(() => {}); }
}
async function follow(id, link, mine) {
  let misses = 0, job;
  for (;;) {
    try { ({ data: job } = await ask('/jobs/' + id)); misses = 0; } catch { if (++misses > 8) throw 0; }
    if (mine !== run) return;
    if (job?.state === 'done') break;
    if (job && !['waiting', 'working'].includes(job.state)) { store.set('job', null); return failed(job.error || 'This did not work. Tap to try again.', link); }
    if (job?.progress) counting(job.progress * .6, `Getting it from ${job.site}.`);
    else waiting(job?.site ? `Finding it on ${job.site}.` : 'Finding the video.');
    await pause(900);
  }
  const total = job.files.reduce((sum, f) => sum + f.size, 0) || 1, files = [];
  let got = 0;
  for (const [n, file] of job.files.entries()) {
    const response = await fetch(`${server()}/files/${id}/${n}`, { cache: 'no-store' });
    if (!response.ok) throw 0;
    const type = file.kind === 'audio' ? 'audio/mp4' : 'video/mp4', parts = [];
    for (const reader = response.body.getReader(); ;) {
      const { done, value } = await reader.read();
      if (mine !== run) { reader.cancel().catch(() => {}); return; }
      if (done) break;
      parts.push(value); got += value.length;
      counting(.6 + .4 * Math.min(got / total, 1), 'Bringing it to your iPhone.');
    }
    files.push(new File(parts, file.name, { type }));
  }
  store.set('job', null);
  await keep(files, job.site).catch(() => {});
  if (mine === run) finished(files, total);
}
function finished(files, total) {
  gauge(1);
  const many = files.length > 1 ? `${files.length} videos, ` : '';
  show({ look: 'done', icon: 'up', small: 'SAVE', say: `Ready: ${many}${size(total)}. Tap, then choose ${files[0].type.startsWith('audio') ? 'Save to Files' : 'Save Video'}.`, tap: () => hand(files), alt: ['New download', () => idle()] });
}
async function hand(files) {
  try {
    if (navigator.canShare?.({ files })) { await navigator.share({ files }); if (current !== 'library') idle(); return; }
  } catch (error) { if (error.name === 'AbortError') return; }
  for (const file of files) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(file); a.download = file.name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  }
}

/* ---- the library, kept on this iPhone ---- */
let opened;
function base() {
  return opened ||= new Promise((done, fail) => {
    const r = indexedDB.open('nazzel', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('videos', { keyPath: 'id' });
    r.onsuccess = () => done(r.result);
    r.onerror = () => { opened = null; fail(r.error); };
  });
}
async function table(how, act) {
  const db = await base();
  return new Promise((done, fail) => {
    const t = db.transaction('videos', how), r = act(t.objectStore('videos'));
    t.oncomplete = () => done(r.result); t.onerror = t.onabort = () => fail(t.error);
  });
}
const all = async () => (await table('readonly', s => s.getAll())).sort((a, b) => b.id - a.id);
async function keep(files, site) {
  navigator.storage?.persist?.().catch(() => {});
  for (const [n, file] of files.entries()) {
    const shot = file.type.startsWith('video') ? await poster(file) : '';
    await table('readwrite', s => s.put({ id: Date.now() + n, name: file.name, type: file.type, size: file.size, site, shot, data: file }));
  }
  for (const old of (await all()).slice(LIBRARY_MAX)) await table('readwrite', s => s.delete(old.id));
  $('videos').hidden = false;
}
function poster(file) {
  return new Promise(done => {
    const video = document.createElement('video'), url = URL.createObjectURL(file);
    const end = shot => { clearTimeout(late); URL.revokeObjectURL(url); video.removeAttribute('src'); done(shot); };
    const late = setTimeout(end, 4000, '');
    video.muted = video.playsInline = true; video.preload = 'auto';
    video.onloadeddata = () => { video.currentTime = Math.min(1, video.duration / 3 || 0); };
    video.onseeked = () => {
      try {
        const c = document.createElement('canvas'), k = 228 / video.videoWidth;
        c.width = 228; c.height = Math.round(video.videoHeight * k);
        c.getContext('2d').drawImage(video, 0, 0, c.width, c.height);
        end(c.toDataURL('image/jpeg', .7));
      } catch { end(''); }
    };
    video.onerror = () => end('');
    video.src = url;
  });
}
async function library() {
  const items = await all().catch(() => []);
  $('empty').hidden = items.length > 0;
  $('list').replaceChildren(...items.map(item => {
    const li = document.createElement('li');
    li.innerHTML = '<button class="shot" aria-label="Play"><svg viewBox="0 0 20 20"><path d="M6 3.5v13l11-6.5z"/></svg></button><div><b></b><small></small><button class="drop">Delete</button></div><button class="save">Save</button>';
    if (/^data:image\/jpeg;base64,[\w+/=]+$/.test(item.shot)) li.querySelector('.shot').style.backgroundImage = `url(${item.shot})`;
    li.querySelector('b').textContent = item.name.replace(/\.\w+$/, '');
    li.querySelector('small').textContent = `${item.site}, ${size(item.size)}`;
    const file = () => new File([item.data], item.name, { type: item.type });
    li.querySelector('.shot').onclick = () => play(file());
    li.querySelector('.save').onclick = () => hand([file()]);
    li.querySelector('.drop').onclick = async () => { await table('readwrite', s => s.delete(item.id)); library(); };
    return li;
  }));
  $('videos').hidden = !items.length && !$('library').open;
}
function play(file) {
  const video = $('player').querySelector('video');
  video.src = URL.createObjectURL(file);
  $('player').showModal();
  video.play().catch(() => {});
}
$('player').onclose = () => { const video = $('player').querySelector('video'); video.pause(); URL.revokeObjectURL(video.src); video.removeAttribute('src'); };
$('videos').onclick = () => { current = 'library'; $('library').showModal(); library(); };
$('library').onclose = () => { current = ''; library(); };

/* ---- settings ---- */
async function checkServer() {
  $('address').value = server();
  $('health').textContent = 'Checking. A sleeping server takes about a minute.';
  $('health').textContent = await wake() ? 'Connected.' : 'Not answering. Check the address, or that the server is running on Render.';
}
$('gear').onclick = () => { $('settings').showModal(); checkServer(); };
$('address').onchange = () => {
  const typed = $('address').value.trim();
  try { const url = new URL(typed.includes('://') ? typed : 'https://' + typed); store.set('server', url.origin === DEFAULT_SERVER ? null : url.origin); } catch { store.set('server', null); }
  awake = null; checkServer();
};
$('settings').onclose = () => { if (!store.get('seen') && !store.get('building')) { current = 'boot'; setup(); } else if ($('circle').getAttribute('aria-label').startsWith('One last step')) idle(); };
document.querySelectorAll('[name=mode]').forEach(input => {
  input.checked = input.value === mode();
  input.onchange = () => store.set('mode', input.value);
});
document.querySelectorAll('[data-close]').forEach(b => { b.onclick = () => b.closest('dialog').close(); });
document.querySelectorAll('dialog').forEach(d => d.addEventListener('click', e => { if (e.target === d) d.close(); }));

/* ---- opening ---- */
document.addEventListener('visibilitychange', () => { if (!document.hidden && store.get('seen')) { awake = null; wake(); } });
(async () => {
  library();
  let left;
  try { left = JSON.parse(store.get('job')); } catch {}
  if (left && Date.now() - left.at < 15 * 60000) { // the app was closed during a download
    const mine = ++run;
    waiting('Picking up your last download.');
    try { if (await wake()) await follow(left.id, left.link, mine); else throw 0; } catch { if (mine === run) failed('Your last download stopped. Tap to try again.', left.link); }
    return;
  }
  setup();
  wake();
})();
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
