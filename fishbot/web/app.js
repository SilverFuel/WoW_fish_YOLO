'use strict';

// All text from the app, the log and the assistant is inserted with textContent, never as HTML.

const token = document.querySelector('meta[name="fishbot-token"]').content;
const $ = (id) => document.getElementById(id);

// What the big line at the top says, and the sentence under it.
const STATUS = {
  idle: ['Ready', 'Open the game, then press Start.'],
  checking: ['Checking your game', 'The game comes to the front for a moment. The stop key and the Stop button cancel it.'],
  starting: ['Getting ready', 'Loading. The stop key already works.'],
  waiting: ['Waiting for the game', 'Click on the game so it is the window in front. Nothing is pressed until it is.'],
  waitingForMouse: ['Waiting for the mouse', 'Let go of the mouse for a moment. It carries on once the mouse is still.'],
  fishing: ['Fishing', 'Watching for a bite.'],
  test: ['Test cast', 'One cast, then it stops and this page comes back.'],
  practice: ['Practice', 'Watching only. Cast in the game yourself. Nothing is pressed or clicked.'],
  paused: ['Paused', 'Press Resume when you are ready. The time limit keeps counting.'],
  stopped: ['Stopping', ''],
};
const WATCH_NAMES = { full: 'the whole game', center75: 'the middle', center50: 'a small middle' };
const SPOT_NAMES = { both: 'both ways', movement: 'by movement', look: 'by its look' };
const GAME_DOTS = { front: 'fishing', open: 'waiting', closed: 'idle', unknown: 'idle' };
const LIVE_PICTURE_MS = 1400;
const MAX_LOG_LINES = 200;
const CHAT_MESSAGES_SENT = 12;
const CHAT_MESSAGE_CHARS = 4000;
const MAX_IMPORT_BYTES = 60000;
// Settings that are not edited in the Settings card. The fishing key belongs to set-up and is saved
// as it is picked; permission to send to another computer is given with its own button.
const NOT_IN_DEFAULTS = ['fishing_key', 'assistant_remote_consent'];

let state = null;
let cursor = 0;
let lastLogId = 0;
let lastLogLine = '';
let listening = null;
let startProblems = [];
let pictureTag = '';
let pictureUrl = null;
let pictureAt = 0;
let closed = false;
let clicksShown = null;
let profilesShown = null;
let noticesDismissed = '';
// Changes made in the Settings card that have not been saved yet: name -> value.
let draft = {};
// What is wrong with a field, by name: found here while typing, or by the app when saving.
let fieldErrors = {};
// The three set-up steps. Which ones are finished is remembered by this browser.
const GUIDE_STORE = 'wow-fish-yolo.setup';
const guide = { look: false, cast: false };
let reopened = null;      // a finished step the person asked to do again: 'look' or 'cast'
let castProblem = '';     // why the last test cast could not start
let castPictureId = null; // the click whose picture is shown as the test cast's result
const clickPictures = new Map(); // click id -> object URL of its picture
const chat = [];

async function api(path, body) {
  const options = { headers: { 'X-Fishbot-Token': token } };
  if (body !== undefined) {
    options.method = 'POST';
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  let data = {};
  try {
    data = await response.json();
  } catch (error) {
    // an empty or non-JSON answer; the status code below decides
  }
  if (!response.ok) {
    throw new Error(data.error || `Something went wrong (${response.status}).`);
  }
  return data;
}

// ----- small helpers -----

function keyLabel(name) {
  if (name === 'space') return 'Space';
  if (name === 'tab') return 'Tab';
  if (/^num\d$/.test(name)) return `Num ${name.slice(3)}`;
  return name.toUpperCase();
}

function clock(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = String(seconds % 60).padStart(2, '0');
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`;
}

function timeOfDay(seconds) {
  return new Date(seconds * 1000).toLocaleTimeString([], { hour12: false });
}

function dateStamp(withTime) {
  const now = new Date();
  const two = (number) => String(number).padStart(2, '0');
  const day = `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
  return withTime ? `${day}-${two(now.getHours())}${two(now.getMinutes())}` : day;
}

function capital(text) {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : '';
}

function settingText(name, value) {
  if (typeof value === 'boolean') return value ? 'on' : 'off';
  if (name === 'confidence') return `${Math.round(value * 100)}%`;
  if (name === 'scan_area') return WATCH_NAMES[value] || value;
  if (name === 'spot_bites_by') return SPOT_NAMES[value] || value;
  if (name.endsWith('_key') || name.endsWith('_hotkey')) return value ? keyLabel(value) : 'not chosen';
  return String(value);
}

function labelOf(name) {
  return (state && state.labels[name]) || name;
}

function listOf(texts) {
  return texts.map((text) => {
    const item = document.createElement('li');
    item.textContent = text;
    return item;
  });
}

function say(id, text, bad) {
  const target = $(id);
  target.textContent = text;
  target.hidden = text === '';
  target.classList.toggle('bad', Boolean(bad));
}

function download(blob, name) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
}

async function fetchBlob(path) {
  const response = await fetch(path, { headers: { 'X-Fishbot-Token': token } });
  return response.ok ? response.blob() : null;
}

// ----- drawing the page -----

function setUp(first) {
  $('demo-banner').hidden = first.platform.system !== 'demo';
  $('version').textContent = `Version ${first.version}`;
  $('platform-notes').replaceChildren(...listOf(first.platform.notes));
  $('platform-notes').hidden = first.platform.notes.length === 0;

  for (const select of document.querySelectorAll('[data-keys]')) {
    for (const name of first.hotkeys) {
      const option = document.createElement('option');
      option.value = name;
      option.textContent = keyLabel(name);
      select.append(option);
    }
  }
  // The limits come from the app, so the page and the app cannot disagree about them.
  for (const input of document.querySelectorAll('input[type="number"][data-setting]')) {
    const range = first.ranges[input.dataset.setting];
    if (!range) continue;
    const scale = 'percent' in input.dataset ? 100 : 1;
    input.min = Math.round(range[0] * scale);
    input.max = Math.round(range[1] * scale);
  }
}

// The value a setting has on the page: what was typed and not saved yet, or else what is saved.
function current(name) {
  return name in draft ? draft[name] : state.settings[name];
}

function showSettings() {
  for (const element of document.querySelectorAll('[data-setting]')) {
    const name = element.dataset.setting;
    const row = element.closest('.row, .choices');
    if (row) row.classList.toggle('changed', name in draft);
    if (element === document.activeElement && element.type !== 'checkbox' && element.type !== 'radio') continue; // do not fight typing
    const value = current(name);
    if (element.type === 'checkbox') element.checked = value;
    else if (element.type === 'radio') element.checked = element.value === value;
    else if (typeof value !== 'number') element.value = value;
    else if (!(name in fieldErrors)) element.value = 'percent' in element.dataset ? Math.round(value * 100) : value;
  }

  for (const button of document.querySelectorAll('[data-key-setting]')) {
    if (listening && listening.button === button) continue;
    const name = button.dataset.keySetting;
    const key = 'immediate' in button.dataset ? state.settings[name] : current(name);
    button.textContent = key ? keyLabel(key) : 'Choose a key';
    button.classList.toggle('unset', !key);
    const row = button.closest('.row');
    if (row && !('immediate' in button.dataset)) row.classList.toggle('changed', name in draft);
  }

  for (const target of document.querySelectorAll('[data-error-for]')) {
    const message = fieldErrors[target.dataset.errorFor] || '';
    target.textContent = message ? `${capital(message)}${/[.!?]$/.test(message) ? '' : '.'}` : '';
  }

  $('lure-options').hidden = !current('lure_enabled');
  $('assistant-settings').hidden = !current('assistant_enabled');
  showDraft();
  showAssistant();
}

function showDraft() {
  const names = Object.keys(draft);
  const invalid = names.filter((name) => name in fieldErrors);
  $('save-bar').hidden = names.length === 0;
  const what = names.map(labelOf).join(', ');
  $('save-summary').textContent = names.length === 0 ? ''
    : `${names.length === 1 ? '1 unsaved change' : `${names.length} unsaved changes`}: ${what}.`
      + (invalid.length ? ' Fix what is marked to save.' : '');
  $('save').disabled = invalid.length > 0;

  for (const section of document.querySelectorAll('details.section')) {
    const mark = section.querySelector('[data-section-mark]');
    if (!mark) continue;
    const inside = new Set([...section.querySelectorAll('[data-setting], [data-key-setting]')]
      .map((element) => element.dataset.setting || element.dataset.keySetting));
    const changed = names.filter((name) => inside.has(name)).length;
    mark.textContent = changed ? `${changed} unsaved` : '';
  }

  // Profiles, export and undo work on what is saved, so they wait until nothing is pending.
  for (const control of document.querySelectorAll('[data-needs-saved]')) control.disabled = names.length > 0;
  $('needs-saved').hidden = names.length === 0;
  if (names.length === 0) {
    $('profile-load').disabled = $('profile-delete').disabled = state.profiles.length === 0;
    $('profile-list').disabled = state.profiles.length === 0;
    $('restore').disabled = !state.has_backup;
  }
  $('settings-running').hidden = !state.running;
}

function showProfiles() {
  const names = JSON.stringify(state.profiles);
  if (names === profilesShown) return;
  profilesShown = names;
  const list = $('profile-list');
  const chosen = list.value;
  list.replaceChildren(...(state.profiles.length ? state.profiles : ['No profiles yet']).map((name) => {
    const option = document.createElement('option');
    option.value = state.profiles.length ? name : '';
    option.textContent = name;
    return option;
  }));
  if (state.profiles.includes(chosen)) list.value = chosen;
}

function showStatus() {
  const running = state.running;
  const checking = state.checking && !running;
  const waitingForMouse = state.state === 'waiting' && state.waiting_for === 'mouse';
  const testing = state.test && state.state === 'fishing';
  const [title, hint] = (checking ? STATUS.checking : waitingForMouse ? STATUS.waitingForMouse
    : testing ? STATUS.test : STATUS[state.state]) || STATUS.idle;
  const stoppedItself = !running && state.stopped_by_safeguard;
  let detail = hint;
  // While it fishes, say what just happened: the last cast's outcome is what people want to know.
  if (state.state === 'fishing' && !testing && lastLogLine) detail = lastLogLine;
  if (state.state === 'idle' && !checking) {
    // A plain "Stopped." after you pressed Stop says nothing new; what to do next is more useful.
    if (state.message && state.message !== 'Stopped.') detail = state.message;
    else if (!state.settings.fishing_key) detail = 'Three quick steps under Set-up, then press Start.';
    else if (!guide.look || !guide.cast) detail = 'Finish the steps under Set-up, then press Start.';
  }

  // When it stops itself the page says so in the title, rather than a calm "Ready".
  const shownTitle = stoppedItself ? 'Stopped' : title;
  if (stoppedItself && detail.startsWith('Stopped: ')) {
    detail = capital(detail.slice(9)); // the heading already says Stopped
  }
  const dot = stoppedItself ? 'stopped-itself' : checking ? 'starting' : state.state;
  $('status-title').textContent = shownTitle;
  $('status-detail').textContent = detail;
  $('status-dot').className = `dot big ${dot}`;
  $('bar-dot').className = `dot ${dot}`;
  $('bar-state').textContent = shownTitle;
  $('recovery').hidden = !stoppedItself;
  $('recovery-clicks').hidden = (state.clicks || []).length === 0;
  document.title = `${shownTitle} – WoW Fish YOLO`;

  // The four buttons stay where they are; only what can be pressed changes.
  $('start').disabled = running || checking || closed;
  $('practice').disabled = running || checking || closed;
  $('pause').disabled = !running || state.test || state.state === 'starting';
  $('pause').textContent = state.state === 'paused' ? 'Resume' : 'Pause';
  $('stop').disabled = !(running || checking);

  const problem = $('start-problem');
  problem.textContent = running ? '' : startProblems.join(' ');
  problem.hidden = problem.textContent === '';

  // The fishing key is what a session starts with, so set-up is locked while one runs.
  $('setup').disabled = running || checking;
  $('setup-locked').hidden = !running || state.test; // during a test cast the step itself says what is happening

  showStopKey();
  showFacts();
}

function showStopKey() {
  const box = $('stop-key');
  const text = $('stop-key-text');
  box.className = 'stop-key';
  if (state.hotkeys_problem) {
    box.classList.add('bad');
    text.textContent = 'Key not working: use Stop';
  } else if (state.platform.system === 'demo') {
    text.textContent = 'Stop button (no keys in the demo)';
  } else {
    text.textContent = `${keyLabel(state.keys_in_use.stop)} in the game, or Stop`;
    if (state.running) box.classList.add('armed');
  }
  $('keys-problem').textContent = state.hotkeys_problem;
  $('keys-problem').hidden = !state.hotkeys_problem;
}

function showFacts() {
  const stats = state.stats;
  const practice = state.practice; // the current or last session only watched

  $('game-status').textContent = state.game.label;
  $('game-dot').className = `dot ${GAME_DOTS[state.game.state] || 'idle'}`;
  $('mode').textContent = !state.running ? 'Not running'
    : state.test ? 'Test cast (one cast)' : practice ? 'Practice (watching only)' : 'Fishing';
  // A running session goes by what it started with; otherwise this is what the next one will use.
  const method = state.running ? state.session.method : state.settings.spot_bites_by;
  $('method').textContent = state.running && practice ? 'By its look (practice always does)' : capital(SPOT_NAMES[method] || '');
  $('stat-time').textContent = clock(stats.elapsed_seconds);
  const left = state.session.seconds_left;
  $('time-left-fact').hidden = left === null || left === undefined;
  if (left !== null && left !== undefined) $('time-left').textContent = clock(left);

  // What it did, counted. Practice cannot see your casts, so it only counts what it would have clicked.
  $('stat-clicks-label').textContent = practice ? 'Bites it would have clicked' : 'Clicks on the bobber';
  $('stat-casts').textContent = practice ? '–' : stats.casts;
  $('stat-clicks').textContent = practice ? stats.practice_detections : stats.clicks;
  $('stat-missed').textContent = practice ? '–' : stats.missed;
  $('stat-interrupted').textContent = practice ? '–' : stats.interrupted;

  const how = [];
  if (!practice && stats.clicks > 0) how.push(`Spotted by its look: ${stats.by_look}. By movement: ${stats.by_movement}.`);
  if (stats.inference_ms > 0 && method !== 'movement') how.push(`One look by the vision model takes about ${stats.inference_ms} ms.`);
  $('stat-how').textContent = how.join(' ');
  $('stat-how').hidden = how.length === 0;
  $('stat-note').hidden = practice;
  $('practice-note').hidden = !(state.running && state.practice);
  $('session-line').textContent = state.session.id ? `This session: ${state.session.id}. A report holds this session only.` : '';
}

function showNotices() {
  const shown = JSON.stringify(state.notices);
  $('notices').hidden = state.notices.length === 0 || shown === noticesDismissed;
  $('notice-list').replaceChildren(...listOf(state.notices));
}

function addToLog(entries) {
  const list = $('log');
  const atBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 30;

  for (const entry of entries) {
    if (entry.id <= lastLogId) continue; // two refreshes can overlap and carry the same lines
    lastLogId = entry.id;
    lastLogLine = entry.message;
    const item = document.createElement('li');
    item.className = entry.level;
    const time = document.createElement('time');
    time.textContent = timeOfDay(entry.time);
    const text = document.createElement('span');
    text.textContent = entry.message;
    item.append(time, text);
    list.append(item);
  }
  while (list.children.length > MAX_LOG_LINES) list.firstElementChild.remove();
  if (atBottom) list.scrollTop = list.scrollHeight;
}

function showNoPicture() {
  $('preview').hidden = true;
  $('preview-empty').hidden = false;
  $('preview-caption').textContent = '';
  if (pictureUrl) URL.revokeObjectURL(pictureUrl);
  pictureUrl = null;
}

async function loadPicture() {
  pictureAt = Date.now();
  const tag = pictureTag;
  try {
    const blob = await fetchBlob('/api/preview.jpg');
    if (tag !== pictureTag) return; // the picture was replaced or erased while this one was on its way
    if (blob === null) return showNoPicture();
    const url = URL.createObjectURL(blob);
    $('preview').src = url;
    $('preview').hidden = false;
    $('preview-empty').hidden = true;
    if (pictureUrl) URL.revokeObjectURL(pictureUrl);
    pictureUrl = url;
  } catch (error) {
    // the next refresh tries again
  }
  return undefined;
}

function showPreview() {
  const tag = state.preview; // '', 'live-N' while it runs, 'still-N' for the last picture kept
  if (!tag) {
    pictureTag = '';
    return showNoPicture();
  }
  $('preview-caption').textContent = tag.startsWith('live-') ? 'Live, about once a second.' : 'The last picture it took.';
  if (tag !== pictureTag && (tag.startsWith('still-') || Date.now() - pictureAt >= LIVE_PICTURE_MS)) {
    pictureTag = tag;
    loadPicture();
  }
  return undefined;
}

async function clickPicture(id) {
  if (!clickPictures.has(id)) {
    const blob = await fetchBlob(`/api/click.jpg?id=${id}`);
    if (blob === null) return null;
    clickPictures.set(id, URL.createObjectURL(blob));
  }
  return clickPictures.get(id);
}

// How a bite was spotted, in its own measure. Movement has no percentage: it is a size, not a chance.
function howSpotted(click) {
  if (click.by === 'movement' && click.strength !== null) {
    return `Spotted by movement: ${click.strength.toFixed(1)} times what a bite takes.`;
  }
  if (click.score !== null) return `Spotted by its look: the vision model scored it ${Math.round(click.score * 100)}%.`;
  return '';
}

function clickCaption(click) {
  const what = click.practice ? 'Would have clicked here' : 'Clicked here';
  return `${what} at ${timeOfDay(click.time)}. ${howSpotted(click)}`.trim();
}

async function showClicks(clicks) {
  const shown = clicks.map((click) => click.id).join(',');
  if (shown === clicksShown) return;
  clicksShown = shown;

  $('clicks-block').hidden = clicks.length === 0;
  $('clicks-count').textContent = clicks.length ? `(${clicks.length})` : '';

  const items = [];
  for (const click of clicks) {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'click';
    const image = document.createElement('img');
    image.alt = clickCaption(click);
    const url = await clickPicture(click.id);
    if (url) image.src = url;
    const label = document.createElement('span');
    label.textContent = `${timeOfDay(click.time)}${click.practice ? ' · practice' : ''}`;
    button.append(image, label);
    button.addEventListener('click', () => {
      $('click-picture').src = image.src;
      $('click-caption').textContent = clickCaption(click);
      $('click-dialog').showModal();
    });
    item.append(button);
    items.push(item);
  }
  if (shown !== clicksShown) return; // a newer list arrived while the pictures loaded
  $('clicks').replaceChildren(...items);

  // Let go of pictures the app no longer keeps.
  const kept = new Set(clicks.map((click) => click.id));
  for (const [id, url] of clickPictures) {
    if (!kept.has(id)) {
      URL.revokeObjectURL(url);
      clickPictures.delete(id);
    }
  }
}

function show(next) {
  const first = state === null;
  state = next;
  if (first) setUp(next);

  // A change that has been saved meanwhile, here or by a profile or the assistant, is no longer pending.
  for (const name of Object.keys(draft)) {
    if (same(draft[name], next.settings[name]) && !(name in fieldErrors)) delete draft[name];
  }
  addToLog(next.log); // first, so the main card can say what just happened
  cursor = Math.max(cursor, next.log_cursor);
  showProfiles();
  showSettings();
  showStatus();
  showNotices();
  showGuide();
  showClicks(next.clicks);
  showPreview();
}

// ----- the three set-up steps -----

function loadGuide() {
  try {
    const saved = JSON.parse(localStorage.getItem(GUIDE_STORE)) || {};
    guide.look = saved.look === true;
    guide.cast = saved.cast === true;
  } catch (error) {
    // without storage the steps simply show again next time
  }
}

function saveGuide() {
  try {
    localStorage.setItem(GUIDE_STORE, JSON.stringify(guide));
  } catch (error) {
    // see loadGuide
  }
}

function showGuide() {
  const done = { key: Boolean(state.settings.fishing_key), look: guide.look, cast: guide.cast };
  const steps = ['key', 'look', 'cast'];
  const next = steps.find((name) => !done[name]) || null;

  for (const name of steps) {
    const open = name === next || name === reopened;
    const item = $(`step-${name}`);
    item.classList.toggle('done', done[name] && !open);
    item.classList.toggle('later', !done[name] && !open);
    const body = $(`${name}-body`);
    if (body) body.hidden = !open;
    const again = item.querySelector('[data-reopen]');
    if (again) again.hidden = !done[name] || open;
  }
  $('guide-done').hidden = next !== null || reopened !== null;
  showTestCast();
}

function showTestCast() {
  const testing = state.running && state.test;
  $('test-cast').textContent = testing ? 'Casting' : 'Do one test cast';

  let text = castProblem;
  let clicked = null;
  if (testing) {
    text = 'Watch the game. It casts once and clicks the bobber if it sees a bite. This page comes back by itself.';
  } else if (!state.running && state.test && !castProblem) {
    if (state.test_result === 'clicked') {
      clicked = state.clicks.find((click) => !click.practice) || null;
    } else if (state.test_result === 'no_bite') {
      // The app's own sentence says how close it came, which tells you what to change.
      const why = state.message.replace('The test cast saw no bite.', '').trim();
      text = `It did not see a bite on that cast. ${why} Check that your fishing key is right and that the game looks like the picture in step 2, then try again.`.replace('  ', ' ');
    } else if (state.test_result === 'interrupted') {
      // Said as it is: the one attempt was used up or never made, and nothing was tried a second time.
      text = `${state.message} Press Do one test cast when you are ready to try again.`;
    } else if (state.test_result === 'stopped') {
      text = state.message === 'Stopped.' ? 'The test cast was stopped before it finished.' : state.message;
    }
  }

  const message = $('cast-message');
  message.textContent = text;
  message.hidden = text === '';
  message.classList.toggle('bad', Boolean(castProblem));
  $('cast-result').hidden = clicked === null;
  if (clicked !== null && clicked.id !== castPictureId) {
    castPictureId = clicked.id;
    $('cast-help').hidden = true;
    clickPicture(clicked.id).then((url) => {
      if (url && castPictureId === clicked.id) $('cast-picture').src = url;
    });
  }
}

function finishStep(name) {
  guide[name] = true;
  if (reopened === name) reopened = null;
  saveGuide();
  showGuide();
}

async function refresh() {
  if (closed) return;
  try {
    show(await api(`/api/state?since=${cursor}`));
    $('offline').hidden = true;
  } catch (error) {
    $('offline').hidden = false;
  }
}

// ----- changing settings: typed first, saved together -----

function same(one, other) {
  return typeof one === 'number' && typeof other === 'number' ? Math.abs(one - other) < 1e-9 : one === other;
}

// What is wrong with a value as typed, or '' if it can be saved. The app checks again when saving.
function problemWith(name, value) {
  if (typeof state.settings[name] !== 'number') return '';
  if (value === '' || Number.isNaN(value)) return 'enter a number';
  const range = state.ranges[name];
  const percent = name === 'confidence';
  const shown = percent ? value * 100 : value;
  if (Math.abs(shown - Math.round(shown)) > 1e-6) return 'must be a whole number';
  if (range && (value < range[0] - 1e-9 || value > range[1] + 1e-9)) {
    return percent ? `must be between ${Math.round(range[0] * 100)}% and ${Math.round(range[1] * 100)}%`
      : `must be between ${range[0]} and ${range[1]}`;
  }
  return '';
}

function stage(name, value) {
  const problem = problemWith(name, value);
  if (problem) fieldErrors[name] = problem;
  else delete fieldErrors[name];
  if (!problem && same(value, state.settings[name])) delete draft[name];
  else draft[name] = value;
  say('settings-message', '');
  showSettings();
}

function valueOf(element) {
  const name = element.dataset.setting;
  if (element.type === 'checkbox') return element.checked;
  if (typeof state.settings[name] !== 'number') return element.value.trim();
  if (element.value.trim() === '') return '';
  const number = Number(element.value);
  return 'percent' in element.dataset ? number / 100 : number;
}

function staged(event) {
  const element = event.target.closest('[data-setting]');
  if (!element || !state) return;
  if (element.type === 'radio' && !element.checked) return;
  stage(element.dataset.setting, valueOf(element));
}
document.addEventListener('change', staged);
document.addEventListener('input', staged);

function discard() {
  draft = {};
  fieldErrors = {};
  showSettings();
}

// Open the sections that hold a marked field, so what has to be fixed is in view.
function showWhereItIsWrong() {
  for (const name of Object.keys(fieldErrors)) {
    const target = document.querySelector(`[data-error-for="${name}"]`);
    const section = target && target.closest('details');
    if (section) section.open = true;
  }
}

async function saveDraft() {
  if (!Object.keys(draft).length) return;
  $('save').disabled = true;
  let message = '';
  let bad = true;
  try {
    const result = await api('/api/settings/save', { changes: draft });
    if (result.saved) {
      draft = {};
      fieldErrors = {};
      bad = false;
    } else {
      fieldErrors = { ...result.errors };
      // A problem with something that has no field of its own on this card is said here.
      const elsewhere = Object.keys(result.errors).filter((name) => !document.querySelector(`[data-error-for="${name}"]`))
        .map((name) => `${labelOf(name)}: ${result.errors[name]}`);
      message = `Nothing was saved. Fix what is marked, then save again.${elsewhere.length ? ` ${elsewhere.join('. ')}.` : ''}`;
    }
  } catch (error) {
    message = error.message;
  }
  // The page is brought up to date first, so that what it says is already true of what it shows.
  await refresh();
  if (!bad) message = state.running ? 'Saved. A running session keeps its settings; these apply from the next start.' : 'Saved.';
  else showWhereItIsWrong();
  showSettings();
  say('settings-message', message, bad);
}

$('save').addEventListener('click', saveDraft);
$('discard').addEventListener('click', () => {
  discard();
  say('settings-message', 'Your changes were discarded. Nothing was saved.');
});

$('defaults').addEventListener('click', () => {
  for (const [name, value] of Object.entries(state.defaults)) {
    if (!NOT_IN_DEFAULTS.includes(name)) stage(name, value);
  }
  say('settings-message', Object.keys(draft).length
    ? 'The usual values are filled in. Nothing is saved yet: press Save changes to keep them, or Discard.'
    : 'Everything here already has its usual value.');
});

window.addEventListener('beforeunload', (event) => {
  if (Object.keys(draft).length && !closed) event.preventDefault();
});

// The fishing key in set-up is saved the moment it is picked.
async function saveNow(changes) {
  startProblems = [];
  try {
    const result = await api('/api/settings', changes);
    for (const name of Object.keys(changes)) {
      if (result.errors[name]) fieldErrors[name] = result.errors[name];
      else delete fieldErrors[name];
    }
    await refresh();
    return result;
  } catch (error) {
    for (const name of Object.keys(changes)) fieldErrors[name] = error.message;
    showSettings();
    return null;
  }
}

// ----- profiles, export, import, undo -----

async function settingsAction(path, body, done) {
  let message = '';
  let bad = true;
  try {
    const result = await api(path, body);
    bad = Boolean(result.problem);
    message = result.problem || done;
  } catch (error) {
    message = error.message;
  }
  await refresh(); // first, so that what is said is already true of what the page shows
  say('settings-message', typeof message === 'function' ? message() : message, bad);
}

const nextStart = () => (state.running ? ' It applies from the next start.' : '');

$('profile-save').addEventListener('click', async () => {
  const name = $('profile-name').value.trim();
  await settingsAction('/api/profiles/save', { name }, () => {
    $('profile-name').value = '';
    return `Your saved settings are kept as the profile "${name}".`;
  });
  if (state.profiles.includes(name)) $('profile-list').value = name;
});

$('profile-load').addEventListener('click', () => {
  const name = $('profile-list').value;
  if (name) settingsAction('/api/profiles/load', { name }, () => `The profile "${name}" is loaded.${nextStart()}`);
});

$('profile-delete').addEventListener('click', () => {
  const name = $('profile-list').value;
  if (name && window.confirm(`Delete the profile "${name}"? Your current settings stay as they are.`)) {
    settingsAction('/api/profiles/delete', { name }, () => `The profile "${name}" was deleted.`);
  }
});

$('restore').addEventListener('click', () => {
  if (window.confirm('Go back to your settings as they were before the last save?')) {
    settingsAction('/api/settings/restore', {}, () => `Your settings are back to how they were before the last save.${nextStart()}`);
  }
});

$('export').addEventListener('click', async () => {
  try {
    const exported = await api('/api/settings/export');
    const name = `wow-fish-yolo-settings-${dateStamp(false)}.json`;
    download(new Blob([JSON.stringify(exported, null, 2)], { type: 'application/json' }), name);
    say('settings-message', `Saved as ${name}, normally in your Downloads folder. It holds your settings and nothing else.`);
  } catch (error) {
    say('settings-message', error.message, true);
  }
});

$('import').addEventListener('click', () => $('import-file').click());
$('import-file').addEventListener('change', async () => {
  const file = $('import-file').files[0];
  $('import-file').value = ''; // so the same file can be chosen again
  if (!file) return;
  let parsed;
  try {
    if (file.size > MAX_IMPORT_BYTES) throw new Error('too large');
    parsed = JSON.parse(await file.text());
  } catch (error) {
    return say('settings-message', 'That file cannot be used: it is not a settings file.', true);
  }
  try {
    const result = await api('/api/settings/import', { document: parsed });
    if (result.problem) return say('settings-message', result.problem, true);
    for (const [name, value] of Object.entries(result.changes)) stage(name, value);
    const left = Object.keys(result.errors).map((name) => `${result.labels[name] || name} (${result.errors[name]})`);
    const count = Object.keys(result.changes).length;
    say('settings-message', (count
      ? `That file would change ${count === 1 ? '1 setting' : `${count} settings`}. Nothing is saved yet: look them over, then press Save changes.`
      : 'That file holds the settings you already have.')
      + (left.length ? ` Left out: ${left.join(', ')}.` : ''), count === 0 && left.length > 0);
  } catch (error) {
    say('settings-message', error.message, true);
  }
  return undefined;
});

// ----- choosing a key by pressing it -----

const US_POSITIONS = {
  Minus: '-', Equal: '=', BracketLeft: '[', BracketRight: ']', Backslash: '\\', Semicolon: ';',
  Quote: "'", Comma: ',', Period: '.', Slash: '/', Backquote: '`',
};

function keyName(event) {
  const code = event.code;
  if (/^F([1-9]|1[0-2])$/.test(code)) return code.toLowerCase();
  if (code === 'Space') return 'space';
  if (code === 'Tab') return 'tab';
  if (/^Numpad\d$/.test(code)) return `num${code.slice(6)}`;

  if (state.platform.system === 'macos') {
    // On macOS the bot presses a key by its position, so the key is named by where it sits
    // (as on a US keyboard). Naming it by its character would press the wrong key on other layouts.
    if (/^Key[A-Z]$/.test(code)) return code.slice(3).toLowerCase();
    if (/^Digit\d$/.test(code)) return code.slice(5);
    return US_POSITIONS[code] || null;
  }
  // On Windows the bot looks the character up in the current layout, so the character is the name.
  return event.key && event.key.length === 1 ? event.key.toLowerCase() : null;
}

function stopListening() {
  if (!listening) return;
  listening.button.classList.remove('listening');
  listening = null;
  if (state) showSettings();
}

function startListening(button) {
  stopListening();
  listening = { button, name: button.dataset.keySetting, immediate: 'immediate' in button.dataset };
  delete fieldErrors[listening.name];
  showSettings();
  button.classList.remove('unset');
  button.classList.add('listening');
  button.textContent = 'Press the key now';
}

document.addEventListener('keydown', (event) => {
  if (!listening) return undefined;
  event.preventDefault();
  event.stopPropagation();
  if (event.key === 'Escape') return stopListening();
  if (['Shift', 'Control', 'Alt', 'Meta', 'CapsLock'].includes(event.key)) return undefined;

  const { name: field, immediate } = listening;
  const name = keyName(event);
  listening.button.blur(); // otherwise the key's release can click the button again
  stopListening();
  if (!name || !state.keys.includes(name)) {
    fieldErrors[field] = 'that key cannot be used. Try a letter or a number';
    return showSettings();
  }
  return immediate ? saveNow({ [field]: name }) : stage(field, name);
}, true);

document.addEventListener('pointerdown', (event) => {
  if (listening && !event.target.closest('[data-key-setting]')) stopListening();
});

document.addEventListener('click', (event) => {
  const keyButton = event.target.closest('[data-key-setting]');
  if (keyButton) startListening(keyButton);
});

// ----- the main buttons -----

async function start(practice) {
  startProblems = [];
  const result = await api('/api/start', { practice }).catch((error) => ({ problems: [error.message] }));
  startProblems = result.problems;
  await refresh();
  // Take the person to what is missing, rather than leaving them to look for it.
  if (practice || !startProblems.length) return;
  let missing = null;
  if (!state.settings.fishing_key) missing = 'fishing_key';
  else if (state.settings.lure_enabled && !state.settings.lure_key) missing = 'lure_key';
  if (missing) {
    if (missing === 'lure_key') $('section-general').open = true;
    const key = document.querySelector(`[data-key-setting="${missing}"]`);
    key.scrollIntoView({ block: 'center' });
    key.focus();
  }
}

async function testCast() {
  castProblem = '';
  startProblems = [];
  const result = await api('/api/start', { test: true }).catch((error) => ({ problems: [error.message] }));
  castProblem = result.problems.join(' ');
  await refresh();
}

async function act(path, body) {
  try {
    await api(path, body);
  } catch (error) {
    startProblems = [error.message];
  }
  await refresh();
}

$('start').addEventListener('click', () => start(false));
$('practice').addEventListener('click', () => start(true));
$('pause').addEventListener('click', () => act('/api/pause', { paused: state.state !== 'paused' }));
$('stop').addEventListener('click', () => act('/api/stop', {}));

$('quit').addEventListener('click', async () => {
  if (!window.confirm('Quit WoW Fish YOLO? Fishing stops.')) return;
  closed = true;
  await api('/api/quit', {}).catch(() => null);
  $('offline').textContent = 'WoW Fish YOLO has quit. You can close this tab.';
  $('offline').hidden = false;
  for (const id of ['start', 'practice', 'pause', 'stop']) $(id).disabled = true;
});

$('notices-close').addEventListener('click', () => {
  noticesDismissed = JSON.stringify(state.notices);
  showNotices();
});

$('check').addEventListener('click', async () => {
  const button = $('check');
  button.disabled = true;
  button.textContent = 'Checking';
  say('check-message', '');
  $('look-result').hidden = true;
  $('look-help').hidden = true;
  try {
    const result = await api('/api/check', {});
    if (result.ok && result.in_front) {
      const blob = await fetchBlob('/api/preview.jpg');
      if (blob === null) throw new Error('The picture could not be loaded. Try again.');
      const picture = $('look-picture');
      if (picture.src) URL.revokeObjectURL(picture.src);
      picture.src = URL.createObjectURL(blob);
      $('look-caption').textContent = result.message;
      $('look-result').hidden = false;
    } else {
      say('check-message', result.message, true);
    }
  } catch (error) {
    say('check-message', error.message, true);
  }
  button.disabled = false;
  button.textContent = 'Check my game';
  await refresh();
});

$('look-yes').addEventListener('click', () => {
  $('look-result').hidden = true;
  finishStep('look');
});
$('look-no').addEventListener('click', () => { $('look-help').hidden = false; });
$('test-cast').addEventListener('click', testCast);
$('cast-yes').addEventListener('click', () => finishStep('cast'));
$('cast-no').addEventListener('click', () => { $('cast-help').hidden = false; });
document.addEventListener('click', (event) => {
  const again = event.target.closest('[data-reopen]');
  if (!again || !state) return;
  reopened = again.dataset.reopen;
  showGuide();
});

// ----- measuring the speed, without the game -----

$('measure').addEventListener('click', async () => {
  const button = $('measure');
  button.disabled = true;
  button.textContent = 'Measuring, up to half a minute';
  $('measure-result').replaceChildren();
  try {
    const result = await api('/api/benchmark', {});
    $('measure-result').replaceChildren(...listOf(result.lines));
  } catch (error) {
    $('measure-result').replaceChildren(...listOf([error.message]));
  }
  button.disabled = false;
  button.textContent = 'Measure speed';
});

// ----- the assistant -----

function showAssistant() {
  const where = state.assistant;
  const pending = Object.keys(draft).some((name) => name.startsWith('assistant_'));
  $('assistant-body').hidden = !state.settings.assistant_enabled;

  const badge = $('assistant-where');
  badge.textContent = where.this_computer ? 'On this computer' : `Another computer: ${where.other_computer}`;
  badge.className = `badge ${where.this_computer ? 'good' : 'warn'}`;
  $('assistant-where-text').textContent = pending ? 'Save your changes first. Until then the assistant uses the saved address.'
    : where.this_computer ? 'Your questions stay on this computer.'
      : where.allowed ? 'You have allowed your questions, settings and activity lines to be sent there.'
        : 'Nothing is sent there until you allow it.';

  $('assistant-consent').hidden = where.this_computer;
  if (!where.this_computer) {
    const open = state.settings.assistant_url.toLowerCase().startsWith('https://') ? '' : ' The connection is not encrypted.';
    $('assistant-consent-text').textContent = `The assistant is set to another computer (${where.other_computer}). `
      + 'With your permission, each question is sent there together with your fishing settings and the last lines of the '
      + `activity list. Pictures are never sent.${open}`;
    $('assistant-allow').hidden = where.allowed;
    $('assistant-withdraw').hidden = !where.allowed;
  }
  const blocked = !where.this_computer && !where.allowed;
  $('chat-input').disabled = blocked;
  $('chat-input').placeholder = blocked ? 'Allow sending to the other computer first' : 'Ask a question, or say how you want to fish';
  for (const button of document.querySelectorAll('#suggestions .chip-button')) button.disabled = blocked;
}

$('assistant-allow').addEventListener('click', () => saveNow({ assistant_remote_consent: state.assistant.other_computer }));
$('assistant-withdraw').addEventListener('click', () => saveNow({ assistant_remote_consent: '' }));

$('assistant-shared').addEventListener('click', async () => {
  try {
    const shared = await api('/api/assistant/preview');
    $('shared-where').textContent = shared.this_computer
      ? `It goes to the model ${shared.model} on this computer (${shared.address}). Nothing leaves this computer.`
      : `It goes to the model ${shared.model} on another computer (${shared.other_computer})${shared.encrypted ? '' : ', without encryption'}. `
        + (shared.allowed ? 'You have allowed that.' : 'You have not allowed that, so nothing is sent.');
    $('shared-sent').replaceChildren(...listOf(shared.sent));
    $('shared-never').replaceChildren(...listOf(shared.never_sent));
    $('shared-text').textContent = shared.context;
    $('shared-also').textContent = shared.also;
    $('shared-dialog').showModal();
  } catch (error) {
    $('assistant-test-result').className = 'bad';
    $('assistant-test-result').textContent = error.message;
  }
});

function chatItem(role, text) {
  const item = document.createElement('li');
  item.className = role;
  item.textContent = text;
  $('chat').append(item);
  $('chat').scrollTop = $('chat').scrollHeight;
  return item;
}

function suggestionBox(answer) {
  const box = document.createElement('div');
  box.className = 'proposal';
  const title = document.createElement('strong');
  title.textContent = 'It suggests these changes. Nothing changes unless you apply them.';
  const list = document.createElement('ul');

  for (const [name, value] of Object.entries(answer.changes)) {
    const item = document.createElement('li');
    const before = settingText(name, state.settings[name]);
    item.textContent = `${answer.labels[name] || name}: ${before} → ${settingText(name, value)}`;
    list.append(item);
  }
  for (const [name, reason] of Object.entries(answer.rejected)) {
    const item = document.createElement('li');
    item.className = 'rejected';
    item.textContent = `Left out – ${answer.labels[name] || name}: ${reason}`;
    list.append(item);
  }
  box.append(title, list);

  if (Object.keys(answer.changes).length) {
    const buttons = document.createElement('div');
    buttons.className = 'buttons';
    const apply = document.createElement('button');
    apply.type = 'button';
    apply.className = 'button primary small';
    apply.textContent = 'Apply these changes';
    const dismiss = document.createElement('button');
    dismiss.type = 'button';
    dismiss.className = 'button small';
    dismiss.textContent = 'No thanks';

    const finish = (text) => {
      const done = document.createElement('span');
      done.className = 'done';
      done.textContent = text;
      buttons.replaceWith(done);
    };
    apply.addEventListener('click', async () => {
      apply.disabled = true;
      try {
        // The app checks them once more before it changes anything.
        const result = await api('/api/assistant/apply', { changes: answer.changes });
        if (result.applied) {
          for (const name of Object.keys(answer.changes)) {
            delete draft[name];
            delete fieldErrors[name];
          }
          finish(state.running ? 'Applied. They count from the next start.' : 'Applied.');
        } else {
          const why = Object.entries(result.rejected).map(([name, reason]) => `${result.labels[name] || name}: ${reason}`);
          finish(`Nothing was changed. ${why.join('. ')}.`);
        }
      } catch (error) {
        finish(`Nothing was changed. ${error.message}`);
      }
      await refresh();
    });
    dismiss.addEventListener('click', () => finish('Left as it was.'));
    buttons.append(apply, dismiss);
    box.append(buttons);
  }
  return box;
}

async function ask(text) {
  const question = text.trim();
  if (!question || $('chat-send').disabled) return;

  $('suggestions').hidden = true;
  $('chat-send').disabled = true;
  $('chat-input').value = '';
  chat.push({ role: 'user', content: question });
  chatItem('user', question);
  const waiting = chatItem('thinking', 'Thinking. This can take a little while.');

  try {
    const answer = await api('/api/assistant/chat', { messages: chat.slice(-CHAT_MESSAGES_SENT) });
    waiting.remove();
    chat.push({ role: 'assistant', content: answer.reply.slice(0, CHAT_MESSAGE_CHARS) });
    const item = chatItem('assistant', answer.reply);
    if (Object.keys(answer.changes).length || Object.keys(answer.rejected).length) {
      item.append(suggestionBox(answer));
    }
  } catch (error) {
    waiting.remove();
    chat.pop();
    chatItem('failed', error.message);
  }
  $('chat-send').disabled = false;
  $('chat').scrollTop = $('chat').scrollHeight;
}

$('chat-form').addEventListener('submit', (event) => {
  event.preventDefault();
  ask($('chat-input').value);
});

$('chat-input').addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    ask($('chat-input').value);
  }
});

$('suggestions').addEventListener('click', (event) => {
  const button = event.target.closest('.chip-button');
  if (button) ask(button.textContent);
});

$('assistant-test').addEventListener('click', async () => {
  const button = $('assistant-test');
  const result = $('assistant-test-result');
  button.disabled = true;
  result.className = 'quiet';
  result.textContent = 'Checking';
  try {
    const answer = await api('/api/assistant/test', {});
    result.className = answer.ok ? 'good' : 'bad';
    result.textContent = answer.message;
    $('assistant-models').replaceChildren(...(answer.models || []).map((name) => {
      const option = document.createElement('option');
      option.value = name;
      return option;
    }));
  } catch (error) {
    result.className = 'bad';
    result.textContent = error.message;
  }
  button.disabled = false;
});

// ----- a report to send for help: read first, pictures only if chosen -----

let reportPictures = 0;

$('report').addEventListener('click', async () => {
  try {
    const preview = await api('/api/report/preview');
    const pictures = preview.pictures;
    reportPictures = pictures.casts + pictures.clicks + (pictures.last ? 1 : 0);
    $('report-text').textContent = preview.text;
    $('report-pictures').checked = false; // every time: pictures are never included by habit
    $('report-pictures').disabled = reportPictures === 0;
    $('report-pictures-count').textContent = reportPictures === 0 ? '(there are none to add)'
      : `(${reportPictures === 1 ? '1 picture' : `${reportPictures} pictures`}, about ${Math.max(1, Math.round(pictures.bytes / 1024))} KB)`;
    $('report-pictures-what').textContent = preview.what_pictures_show;
    $('report-dialog').showModal();
    $('report-text').scrollTop = 0;
  } catch (error) {
    say('report-message', error.message, true);
  }
});

$('report-cancel').addEventListener('click', () => $('report-dialog').close());

$('report-save').addEventListener('click', async () => {
  const withPictures = $('report-pictures').checked;
  $('report-dialog').close();
  try {
    const blob = await fetchBlob(`/api/report.zip${withPictures ? '?pictures=1' : ''}`);
    if (blob === null) throw new Error('The report could not be made. Try again.');
    const name = `wow-fish-yolo-report-${dateStamp(true)}.zip`;
    download(blob, name);
    say('report-message', `Saved as ${name}, normally in your Downloads folder. `
      + (withPictures ? `It holds the text you just read and ${reportPictures === 1 ? '1 picture' : `${reportPictures} pictures`} of your game.`
        : 'It holds the text you just read and the numbers behind it. No pictures.'));
  } catch (error) {
    say('report-message', error.message, true);
  }
});

$('erase').addEventListener('click', async () => {
  if (!window.confirm('Erase the recorded casts, the pictures of clicks, the last picture and the activity list? This cannot be undone.')) return;
  try {
    await api('/api/diagnostics/erase', {});
    $('log').replaceChildren();
    lastLogLine = '';
    say('erase-message', 'The diagnostic history was erased.');
  } catch (error) {
    say('erase-message', error.message, true);
  }
  await refresh();
});

// ----- go -----

loadGuide();
refresh();
setInterval(() => { if (!document.hidden) refresh(); }, 1000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
