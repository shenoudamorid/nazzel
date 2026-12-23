'use strict';
const $ = id => document.getElementById(id);
const HOME = new URL('./', location.href).href;
const SCRIPT = '2'; // raise it with every change to nazzel.py, so phones fetch the new one
const STALE = 10 * 864e5; // sites change often, so the downloader refreshes itself every 10 days
const PACKAGES = 'certifi yt-dlp yt-dlp-ejs yt-dlp-apple-webkit-jsi';

const store = {
  get(k) { try { return localStorage.getItem('nazzel.' + k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem('nazzel.' + k, v); } catch {} },
};

/* Commands that a-Shell runs. It splits them at line breaks. */
const start = ['clear', 'hideKeyboard', 'cd ~/Documents'];
const fetchScript = `curl -fsSL ${HOME}nazzel.py -o nazzel.py`;
const install = [
  'echo Installing, please wait...',
  fetchScript,
  `pip install --quiet --disable-pip-version-check --upgrade ${PACKAGES}`,
];
const setupCommand = () => [...start, ...install, 'python3 nazzel.py ready'].join('\n');
const cleanCommand = () => [...start, 'python3 nazzel.py clean'].join('\n');
function downloadCommand(link) {
  const lines = [...start];
  if (!link) lines.push('pbpaste > .nazzel-link'); // first, before anything else can change the clipboard
  if (Date.now() - Number(store.get('updated') || 0) > STALE) { lines.push(...install); markUpdated(); }
  else if (store.get('script') !== SCRIPT) { lines.push(fetchScript); store.set('script', SCRIPT); }
  lines.push(link ? `python3 nazzel.py get ${encodeLink(link)} ${mode()}` : `python3 nazzel.py paste ${mode()}`);
  return lines.join('\n');
}
const markUpdated = () => { store.set('updated', Date.now()); store.set('script', SCRIPT); };
const encodeLink = link => btoa(String.fromCharCode(...new TextEncoder().encode(link))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const mode = () => store.get('mode') || 'best';
const findLink = text => (String(text).match(/https?:\/\/[^\s"'<>\\`\u0600-\u06ff]+/i) || [''])[0];

let leftApp = false;
function run(command) {
  leftApp = false;
  $('circle').classList.add('go');
  location.href = 'ashell:' + encodeURIComponent(command);
  setTimeout(() => $('circle').classList.remove('go'), 2200);
}

/* The circle is always the next thing to do. */
const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const installed = navigator.standalone === true || matchMedia('(display-mode: standalone)').matches;

const screens = {
  home: {
    word: 'Install', say: 'In Safari tap Share, then Add to Home Screen. Open Nazzel from there.',
    tap: () => $('say').animate?.([{ transform: 'scale(1)' }, { transform: 'scale(1.06)' }, { transform: 'scale(1)' }], 350),
    alt: ['Continue in the browser', () => show('app')],
  },
  app: {
    word: 'a-Shell', say: 'First time only: get the free a-Shell mini app from the App Store, then come back.',
    tap: () => { store.set('step', 'setup'); location.href = 'itms-apps://apps.apple.com/app/id1543537943'; setTimeout(() => show('setup'), 1500); },
    alt: ['I already have it', () => show('setup')],
  },
  setup: {
    word: 'Set up', say: 'Tap the circle and choose Open. Wait for a green READY, then come back.',
    tap: () => { markUpdated(); store.set('step', 'confirm'); run(setupCommand()); setTimeout(() => show('confirm'), 1800); },
    alt: ['I don’t have a-Shell yet', () => show('app')],
  },
  confirm: {
    word: 'Start', say: 'Did you see a green READY? Tap the circle to start.',
    tap: () => show('ready'),
    alt: ['No, set up again', () => show('setup')],
  },
  ready: {
    word: 'Download', say: 'Copy a video link and tap the circle. When it finishes, choose Save Video.',
    tap: () => { store.set('used', '1'); run(downloadCommand()); },
  },
  retry: {
    word: 'Download', say: 'Copy a video link and tap the circle. When it finishes, choose Save Video.',
    tap: () => run(downloadCommand()),
    alt: ['Didn’t start? Try another way', pasteHere],
  },
};
let current;
function show(name) {
  const s = screens[name];
  current = name;
  if (name !== 'home') store.set('step', name === 'retry' ? 'ready' : name);
  $('word').textContent = s.word;
  $('word').classList.toggle('long', s.word.length > 7);
  $('say').textContent = s.say;
  $('alt').hidden = !s.alt;
  if (s.alt) $('alt').textContent = s.alt[0];
  $('gear').hidden = !['ready', 'retry'].includes(name);
}
$('circle').onclick = () => screens[current].tap();
$('alt').onclick = () => screens[current].alt[1]();

/* Second way: read the clipboard here and send the link itself. */
async function pasteHere() {
  let text = '';
  try { text = await navigator.clipboard.readText(); } catch {}
  const link = findLink(text);
  if (!link) { $('say').textContent = 'No link is copied. Copy the video link and try again.'; return; }
  run(downloadCommand(link));
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden) { leftApp = true; return; }
  $('circle').classList.remove('go');
  if (current === 'ready' && leftApp && store.get('used')) show('retry');
});

/* Settings */
$('gear').onclick = () => $('sheet').showModal();
$('close').onclick = () => $('sheet').close();
$('sheet').onclick = e => { if (e.target === $('sheet')) $('sheet').close(); };
document.querySelectorAll('[name=mode]').forEach(input => {
  input.checked = input.value === mode();
  input.onchange = () => store.set('mode', input.value);
});
$('update').onclick = () => { $('sheet').close(); markUpdated(); run(setupCommand()); };
document.querySelectorAll('[data-login]').forEach(button => {
  button.onclick = () => { $('sheet').close(); run([...start, 'internalbrowser ' + button.dataset.login].join('\n')); };
});
$('clean').onclick = () => { if (confirm('Delete all temporary copies from a-Shell?')) { $('sheet').close(); run(cleanCommand()); } };
$('copy').onclick = async () => {
  const label = $('copy').firstChild;
  try { await navigator.clipboard.writeText(setupCommand()); label.data = 'Copied'; } catch { label.data = 'Could not copy'; }
  setTimeout(() => { label.data = 'Copy setup command'; }, 2000);
};

const step = store.get('step');
show(ios && !installed && !step ? 'home' : screens[step] ? step : 'app');
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
