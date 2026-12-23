'use strict';
const $ = id => document.getElementById(id);
const HOME = new URL('./', location.href).href;
const STALE = 10 * 864e5; // sites change often, so the downloader refreshes itself every 10 days
const PACKAGES = 'certifi yt-dlp yt-dlp-ejs yt-dlp-apple-webkit-jsi';

const store = {
  get(k) { try { return localStorage.getItem('nazzel.' + k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem('nazzel.' + k, v); } catch {} },
};

/* Commands that a-Shell runs. It splits them at line breaks. */
const start = ['clear', 'hideKeyboard', 'cd ~/Documents'];
const install = [
  'echo Installing, please wait...',
  `curl -fsSL ${HOME}nazzel.py -o nazzel.py`,
  `pip install --quiet --disable-pip-version-check --upgrade ${PACKAGES}`,
];
const setupCommand = () => [...start, ...install, 'python3 nazzel.py ready'].join('\n');
const cleanCommand = () => [...start, 'python3 nazzel.py clean'].join('\n');
function downloadCommand(link) {
  const lines = [...start];
  if (!link) lines.push('pbpaste > .nazzel-link'); // first, before anything else can change the clipboard
  if (Date.now() - Number(store.get('updated') || 0) > STALE) { lines.push(...install); store.set('updated', Date.now()); }
  lines.push(link ? `python3 nazzel.py get ${encodeLink(link)} ${mode()}` : `python3 nazzel.py paste ${mode()}`);
  return lines.join('\n');
}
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
    word: 'ثبّته', say: 'من زرار المشاركة في سفاري اختار «إضافة إلى الشاشة الرئيسية»، وافتحه من الهوم.',
    tap: () => $('say').animate?.([{ transform: 'scale(1)' }, { transform: 'scale(1.06)' }, { transform: 'scale(1)' }], 350),
    alt: ['كمّل من المتصفح', () => show('app')],
  },
  app: {
    word: 'a-Shell', say: 'أول مرة بس: نزّل a-Shell mini المجاني من الآب ستور، وارجع هنا.',
    tap: () => { store.set('step', 'setup'); location.href = 'itms-apps://apps.apple.com/app/id1543537943'; setTimeout(() => show('setup'), 1500); },
    alt: ['نزّلته خلاص', () => show('setup')],
  },
  setup: {
    word: 'جهّز', say: 'دوس على الدايرة واختار «فتح». استنى لحد ما تشوف كلمة READY خضرا، وارجع هنا.',
    tap: () => { store.set('updated', Date.now()); store.set('step', 'confirm'); run(setupCommand()); setTimeout(() => show('confirm'), 1800); },
    alt: ['لسه منزّلتش a-Shell', () => show('app')],
  },
  confirm: {
    word: 'ابدأ', say: 'شفت كلمة READY خضرا؟ دوس على الدايرة وابدأ.',
    tap: () => show('ready'),
    alt: ['لأ، جهّز تاني', () => show('setup')],
  },
  ready: {
    word: 'نزّل', say: 'انسخ رابط الفيديو ودوس على الدايرة. لما يخلص اختار «حفظ الفيديو».',
    tap: () => { store.set('used', '1'); run(downloadCommand()); },
  },
  retry: {
    word: 'نزّل', say: 'انسخ رابط الفيديو ودوس على الدايرة. لما يخلص اختار «حفظ الفيديو».',
    tap: () => run(downloadCommand()),
    alt: ['التحميل مبدأش؟ جرّب طريقة تانية', pasteHere],
  },
};
let current;
function show(name) {
  const s = screens[name];
  current = name;
  if (name !== 'home') store.set('step', name === 'retry' ? 'ready' : name);
  $('word').textContent = s.word;
  $('word').classList.toggle('long', s.word.length > 5);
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
  if (!link) { $('say').textContent = 'مفيش رابط منسوخ. انسخ رابط الفيديو وجرّب تاني.'; return; }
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
$('update').onclick = () => { $('sheet').close(); store.set('updated', Date.now()); run(setupCommand()); };
$('clean').onclick = () => { if (confirm('تمسح كل النسخ المؤقتة من a-Shell؟')) { $('sheet').close(); run(cleanCommand()); } };
$('copy').onclick = async () => {
  const label = $('copy').firstChild;
  try { await navigator.clipboard.writeText(setupCommand()); label.data = 'اتنسخ'; } catch { label.data = 'النسخ مشتغلش'; }
  setTimeout(() => { label.data = 'انسخ أمر التجهيز'; }, 2000);
};

const step = store.get('step');
show(ios && !installed && !step ? 'home' : screens[step] ? step : 'app');
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
