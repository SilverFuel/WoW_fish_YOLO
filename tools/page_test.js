// Uses the page in a real browser the way a person would, against the pretend game.
// Run it through tools/check_page.py, which starts the app and a stand-in model server first.
//
//   node tools/page_test.js <page address> <model server address> [folder for screenshots]
//
// Needs Playwright: npm install playwright, then npx playwright install chromium.
const { chromium } = require('playwright');
const URL = process.argv[2], LLM = process.argv[3], OUT = process.argv[4];
const picture = (page, name, whole = true) => (OUT ? page.screenshot({ path: `${OUT}/${name}`, fullPage: whole }) : null);
let failed = 0;
const check = (ok, label, extra = '') => { console.log(`${ok ? 'PASS' : 'FAIL'}  ${label}${extra ? '  [' + extra + ']' : ''}`); if (!ok) failed++; };
const text = (page, sel) => page.locator(sel).first().innerText();
const waitText = async (page, sel, want, ms = 20000) => { try { await page.waitForFunction(([s, w]) => document.querySelector(s).innerText.trim() === w, [sel, want], { timeout: ms }); return true; } catch { return false; } };
const waitFor = async (page, fn, arg, ms = 8000) => { try { await page.waitForFunction(fn, arg, { timeout: ms }); return true; } catch { return false; } };
const saved = (page) => page.evaluate(async () => (await (await fetch('/api/state', { headers: { 'X-Fishbot-Token': document.querySelector('meta[name="fishbot-token"]').content } })).json()));
const errorFor = (page, name) => waitFor(page, (n) => document.querySelector(`[data-error-for="${n}"]`).innerText.length > 0, name, 5000);
const said = (page, start, ms = 8000) => waitFor(page, (s) => document.querySelector('#settings-message').innerText.startsWith(s), start, ms);
const open = async (page, id) => { if (!(await page.locator(`#section-${id}`).evaluate((d) => d.open))) await page.click(`#section-${id} > summary`); };
const save = async (page) => { await page.click('#save'); return said(page, 'Saved.'); };
const top = (page) => page.evaluate(() => window.scrollTo(0, 0));

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2, acceptDownloads: true });
  const page = await context.newPage();
  const problems = [];
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') problems.push(`${m.type()}: ${m.text()}`); });
  page.on('pageerror', e => problems.push('pageerror: ' + e.message));
  page.on('dialog', d => d.accept());

  // ---- first visit: the dashboard ----
  await page.goto(URL);
  check(await waitText(page, '#status-title', 'Ready'), 'the page opens and says Ready');
  check((await text(page, '#status-detail')) === 'Three quick steps under Set-up, then press Start.', 'a newcomer is pointed at the three steps', await text(page, '#status-detail'));
  check(await page.locator('#demo-banner').isVisible(), 'the demo says it is a pretend game');
  check((await text(page, '#game-status')) === 'Pretend game' && (await text(page, '#mode')) === 'Not running' && (await text(page, '#method')) === 'Both ways' && (await text(page, '#stat-time')) === '0:00', 'the dashboard shows the game, the mode, how a bite is spotted and the session time');
  const buttons = await page.evaluate(() => ['start', 'practice', 'pause', 'stop'].map((id) => { const b = document.getElementById(id); return [id, b.offsetParent !== null, b.disabled]; }));
  check(JSON.stringify(buttons) === JSON.stringify([['start', true, false], ['practice', true, false], ['pause', true, true], ['stop', true, true]]), 'Start, Practice, Pause and Stop are all in view; only what can be done is enabled', JSON.stringify(buttons));
  check(await page.locator('#stop-key').isVisible() && (await text(page, '#stop-key')).includes('Emergency stop'), 'how to stop it in an emergency is always in view', (await text(page, '#stop-key')).replace(/\n/g, ' | '));
  const visibleControls = await page.evaluate(() => [...document.querySelectorAll('main [data-setting], main [data-key-setting]')].filter((e) => e.offsetParent !== null && e.checkVisibility()).map((e) => e.dataset.setting || e.dataset.keySetting));
  check(JSON.stringify(visibleControls) === JSON.stringify(['fishing_key']), 'only one choice is in view: the fishing key', visibleControls.join(', '));
  check(await page.evaluate(() => document.querySelector('#step-look').classList.contains('later') && document.querySelector('#look-body').hidden && document.querySelector('#cast-body').hidden), 'the later steps wait their turn');
  check(await page.evaluate(() => [...document.querySelectorAll('details')].every((d) => !d.open)) && await page.locator('#clicks-block').isHidden() && await page.locator('#save-bar').isHidden(), 'the advanced settings start folded away, with nothing pending');
  const sections = await page.locator('details.section > summary').allInnerTexts();
  check(JSON.stringify(sections.map((s) => s.replace(' optional', '').trim())) === JSON.stringify(['General', 'Detection', 'Performance', 'Session limits', 'Diagnostics', 'AI assistant']), 'the settings come in six sections', sections.join(' / '));
  const words = await page.evaluate(() => document.body.innerText + ' ' + [...document.querySelectorAll('details, dialog')].map((d) => d.textContent).join(' '));
  const jargon = ['CPU', 'thread', 'onfidence', 'scan', 'afeguard', 'inference', 'detector', 'threshold', 'splash', 'fail-safe', 'hotkey'].filter((w) => words.includes(w));
  check(jargon.length === 0, 'no technical words anywhere on the page', jargon.join(', '));
  check(!/\p{Extended_Pictographic}/u.test(words.replace(/[→·–]/g, '')), 'no emojis anywhere on the page');
  check(!/[Cc]aught|[Cc]atches|[Ll]ooted/.test(words.replace('cannot see whether a fish was caught', '')), 'nothing on the page claims a catch');
  const labels = await page.evaluate(() => [...document.querySelectorAll('button')].map((b) => b.textContent.trim()).filter((t) => t));
  const twice = labels.filter((t, i) => labels.indexOf(t) !== i && !['Close', 'Choose a key'].includes(t));
  check(twice.length === 0, 'no button appears twice', twice.join(', '));
  const moving = await page.evaluate(() => [...document.querySelectorAll('*')].filter((e) => { const s = getComputedStyle(e); return s.animationName !== 'none' || parseFloat(s.transitionDuration) > 0; }).length);
  check(moving === 0, 'nothing on the page is animated', `${moving} elements`);
  await picture(page, '01-first-visit.png');

  // ---- it can be used with the keyboard alone ----
  await page.keyboard.press('Tab');
  const first = await page.evaluate(() => document.activeElement.className);
  await page.keyboard.press('Tab'); const second = await page.evaluate(() => document.activeElement.id);
  await page.keyboard.press('Tab'); const third = await page.evaluate(() => document.activeElement.id);
  await page.keyboard.press('Tab'); const fourth = await page.evaluate(() => document.activeElement.id);
  check(first === 'skip' && second === 'start' && third === 'practice' && fourth === 'quit', 'Tab goes to the controls first, and skips what cannot be pressed', [first, second, third, fourth].join(' > '));
  const outline = await page.evaluate(() => getComputedStyle(document.activeElement).outlineStyle);
  check(outline !== 'none', 'the control that has the keyboard is outlined', outline);
  await page.focus('#section-detection > summary');
  await page.keyboard.press('Enter');
  check(await page.locator('#section-detection').evaluate((d) => d.open), 'a section opens with Enter');
  await page.focus('input[name="spot_bites_by"][value="both"]');
  await page.keyboard.press('ArrowRight');
  check(await page.locator('input[name="spot_bites_by"][value="movement"]').isChecked() && (await text(page, '#save-summary')) === '1 unsaved change: How it spots a bite.', 'a choice is made with the arrow keys, and shows as unsaved', await text(page, '#save-summary'));
  await page.click('#discard');
  check(await page.locator('input[name="spot_bites_by"][value="both"]').isChecked() && await page.locator('#save-bar').isHidden(), 'Discard puts it back and nothing is pending');
  await page.keyboard.press('Enter'); // on nothing in particular
  await page.click('#section-detection > summary');

  // ---- practice presses nothing, so it works before any key is chosen ----
  await top(page);
  await page.click('#practice');
  check(await waitText(page, '#status-title', 'Practice', 15000), 'Practice works before a key is chosen');
  check((await text(page, '#stat-casts')) === '–' && (await text(page, '#stat-missed')) === '–' && (await text(page, '#stat-clicks-label')) === 'Bites it would have clicked', 'practice does not count casts it cannot see');
  check((await text(page, '#mode')) === 'Practice (watching only)' && (await text(page, '#method')) === 'By its look (practice always does)' && await page.locator('#practice-note').isVisible(), 'the page says that practice goes by look, whatever is chosen', await text(page, '#practice-note'));
  check(await page.evaluate(() => document.getElementById('start').disabled && document.getElementById('practice').disabled && !document.getElementById('stop').disabled), 'while it runs, Stop is the button that can be pressed');
  await page.click('#stop');
  check(await waitText(page, '#status-title', 'Ready', 8000), 'and stops again');

  // ---- pressing Start too early takes you to what is missing ----
  await page.click('#start');
  check(await waitText(page, '#start-problem', 'Pick your fishing key first.', 5000), 'Start without a key says what to do first');
  check(await page.evaluate(() => document.activeElement && document.activeElement.dataset.keySetting === 'fishing_key'), 'and puts you on the key button');

  // ---- choose the key by pressing it ----
  await page.click('[data-key-setting="fishing_key"]');
  check((await text(page, '[data-key-setting="fishing_key"]')) === 'Press the key now', 'the key button waits for a key press');
  await page.keyboard.press('F8');
  await errorFor(page, 'fishing_key');
  check((await text(page, '[data-error-for="fishing_key"]')).includes('reserved'), 'a key that is already in use is refused, with the reason', await text(page, '[data-error-for="fishing_key"]'));
  await page.click('[data-key-setting="fishing_key"]');
  await page.keyboard.press('Escape');
  check((await text(page, '[data-key-setting="fishing_key"]')) === 'Choose a key', 'Escape backs out');
  await page.click('[data-key-setting="fishing_key"]');
  await page.keyboard.press('Digit1');
  check(await waitText(page, '[data-key-setting="fishing_key"]', '1', 5000) && (await saved(page)).settings.fishing_key === '1' && await page.locator('#save-bar').isHidden(), 'pressing 1 picks 1, and the fishing key is saved at once');
  check(await page.locator('#start-problem').isHidden() && (await text(page, '#status-detail')) === 'Finish the steps under Set-up, then press Start.', 'the page points at the remaining steps');
  check(await page.evaluate(() => document.querySelector('#step-key').classList.contains('done') && !document.querySelector('#look-body').hidden && document.querySelector('#cast-body').hidden), 'the key step is ticked and the next step opens');

  // ---- settings: typed first, saved together ----
  await open(page, 'general');
  await page.check('#lure_enabled');
  await page.waitForSelector('#lure-options', { state: 'visible' });
  check((await text(page, '#save-summary')) === '1 unsaved change: Use a lure.' && (await saved(page)).settings.lure_enabled === false, 'a change is shown as unsaved and is not in use yet', await text(page, '#save-summary'));
  check((await text(page, '#section-general [data-section-mark]')) === '1 unsaved' && await page.evaluate(() => document.getElementById('lure_enabled').closest('.row').classList.contains('changed')), 'the section and the field are marked');
  check(await page.evaluate(() => ['profile-save', 'export', 'restore'].every((id) => document.getElementById(id).disabled)) && await page.locator('#needs-saved').isVisible(), 'profiles, export and undo wait until nothing is pending');
  await page.click('[data-key-setting="lure_key"]');
  await page.keyboard.press('Digit1');
  await page.click('#save');
  check(await said(page, 'Nothing was saved.') && (await text(page, '[data-error-for="lure_key"]')).includes('different keys'), 'the lure cannot share the fishing key, and the reason is under the field', await text(page, '[data-error-for="lure_key"]'));
  check((await saved(page)).settings.lure_enabled === false, 'and because one change was wrong, none of them was saved');
  await page.click('[data-key-setting="lure_key"]');
  await page.keyboard.press('Digit2');
  await page.fill('#lure_minutes', '999');
  await errorFor(page, 'lure_minutes');
  check((await text(page, '[data-error-for="lure_minutes"]')) === 'Must be between 1 and 240.' && await page.locator('#save').isDisabled() && (await text(page, '#save-summary')).endsWith('Fix what is marked to save.'), 'a number that is out of range is explained as it is typed, and cannot be saved', await text(page, '[data-error-for="lure_minutes"]'));
  await page.fill('#lure_minutes', '');
  check(await waitFor(page, () => document.querySelector('[data-error-for="lure_minutes"]').innerText === 'Enter a number.'), 'an empty number is explained too');
  await page.fill('#lure_minutes', '15');
  check(await waitFor(page, () => document.querySelector('[data-error-for="lure_minutes"]').innerText === '') && await page.locator('#save').isEnabled(), 'and the message goes away once it is fine');
  check(await save(page) && await page.locator('#save-bar').isHidden(), 'Save changes saves them together and says so', await text(page, '#settings-message'));
  let now = (await saved(page)).settings;
  check(now.lure_enabled === true && now.lure_key === '2' && now.lure_minutes === 15 && now.fishing_key === '1', 'what was saved is what was typed', JSON.stringify({ lure: now.lure_enabled, key: now.lure_key, minutes: now.lure_minutes }));
  await picture(page, '02-settings.png');

  // ---- restore defaults, and undo ----
  await page.click('#defaults');
  check(await said(page, 'The usual values are filled in.') && (await text(page, '#save-summary')).startsWith('3 unsaved changes') && (await saved(page)).settings.lure_enabled === true, 'Restore defaults fills in the usual values and waits for Save', await text(page, '#save-summary'));
  await save(page);
  now = (await saved(page)).settings;
  check(now.lure_enabled === false && now.lure_minutes === 10 && now.fishing_key === '1', 'saved, the usual values are in use; the fishing key from set-up is kept');
  await page.click('#restore');
  check(await said(page, 'Your settings are back to how they were before the last save.') && (await saved(page)).settings.lure_minutes === 15, 'Undo the last save brings the earlier settings back', await text(page, '#settings-message'));
  await page.uncheck('#lure_enabled');
  await save(page);

  // ---- profiles ----
  await page.fill('#profile-name', 'Lake');
  await page.click('#profile-save');
  check(await said(page, 'Your saved settings are kept as the profile "Lake".') && (await page.locator('#profile-list').inputValue()) === 'Lake', 'the settings can be kept as a named profile', await text(page, '#settings-message'));
  await page.fill('#cast_seconds', '44');
  await save(page);
  await page.click('#profile-load');
  check(await said(page, 'The profile "Lake" is loaded.') && (await saved(page)).settings.cast_seconds === 20 && (await page.locator('#cast_seconds').inputValue()) === '20', 'loading a profile brings its settings back');
  await page.click('#profile-save');
  check(await said(page, 'Give the profile a name.'), 'a profile needs a name');
  await page.click('#profile-delete');
  check(await said(page, 'The profile "Lake" was deleted.') && (await saved(page)).profiles.length === 0 && await page.locator('#profile-load').isDisabled(), 'and a profile can be deleted');

  // ---- export and import ----
  const [exported] = await Promise.all([page.waitForEvent('download', { timeout: 20000 }), page.click('#export')]);
  check(/^wow-fish-yolo-settings-\d{4}-\d{2}-\d{2}\.json$/.test(exported.suggestedFilename()), 'Export hands you one file', exported.suggestedFilename());
  await page.setInputFiles('#import-file', { name: 'old.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({ cast_seconds: 25, stop_after_catches: 3, cast_seconds_typo: 1 })) });
  check(await said(page, 'That file would change 2 settings. Nothing is saved yet') && (await text(page, '#settings-message')).includes('Left out: cast_seconds_typo (is not a setting).'), 'a file from the previous version is read, and what it would change waits for Save', await text(page, '#settings-message'));
  check((await text(page, '#save-summary')) === '2 unsaved changes: Wait for a bite, Stop after this many clicks on the bobber.' && (await saved(page)).settings.cast_seconds === 20, 'importing saves nothing by itself', await text(page, '#save-summary'));
  await page.click('#discard');
  await page.setInputFiles('#import-file', { name: 'other.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({ app: 'something-else', schema: 2, settings: {} })) });
  check(await said(page, 'That file cannot be used: it was made by a different program.'), 'a file from another program is refused, with the reason');
  await page.setInputFiles('#import-file', { name: 'broken.json', mimeType: 'application/json', buffer: Buffer.from('{not json') });
  check(await said(page, 'That file cannot be used: it is not a settings file.') && await page.locator('#save-bar').isHidden(), 'and so is a damaged file');
  await page.click('#section-general > summary');

  // ---- detection and performance ----
  await open(page, 'detection'); await open(page, 'performance');
  check(await page.locator('input[name="spot_bites_by"][value="both"]').isChecked(), 'a bite is spotted both ways unless you choose otherwise');
  await page.locator('input[name="spot_bites_by"][value="movement"]').check({ force: true });   // the test cast below goes by movement alone
  await page.locator('input[name="scan_area"][value="center75"]').check({ force: true });
  await save(page);
  now = (await saved(page)).settings;
  check(now.scan_area === 'center75' && now.spot_bites_by === 'movement', 'choices in two sections are saved together', JSON.stringify({ watch: now.scan_area, by: now.spot_bites_by }));
  await page.click('#section-detection > summary'); await page.click('#section-performance > summary');

  // ---- step 2: check my game ----
  await page.click('#check');
  check(await waitFor(page, () => !document.querySelector('#look-result').hidden && document.querySelector('#look-picture').naturalWidth === 640, null, 20000), 'Check my game shows what it sees, on this page');
  check((await text(page, '#look-caption')) === 'This is what it sees. The bobber has to land inside the blue box.', 'and says what to look for', await text(page, '#look-caption'));
  check(await waitFor(page, () => !document.querySelector('#preview').hidden && document.querySelector('#preview').naturalWidth > 0 && document.querySelector('#preview-caption').innerText === 'The last picture it took.'), 'What it sees shows that picture');
  await page.click('#look-no');
  check(await page.locator('#look-help').isVisible(), 'Not yet says what to fix');
  await page.click('#look-yes');
  check(await page.evaluate(() => document.querySelector('#step-look').classList.contains('done') && document.querySelector('#look-body').hidden && !document.querySelector('#cast-body').hidden), 'Yes ticks the step and opens the last one');

  // ---- step 3: one test cast ----
  await page.click('#test-cast');
  check(await waitText(page, '#status-title', 'Test cast', 15000) && (await text(page, '#mode')) === 'Test cast (one cast)', 'Do one test cast starts a test cast');
  check(await waitFor(page, () => !document.querySelector('#cast-result').hidden && document.querySelector('#cast-picture').naturalWidth > 0, null, 40000), 'it comes back with a picture of what it clicked');
  const afterTest = await saved(page);
  check(afterTest.stats.casts === 1 && afterTest.stats.clicks === 1 && afterTest.test_result === 'clicked' && afterTest.running === false && afterTest.settings.stop_after_clicks === 0, 'it was exactly one cast, and your own limits are untouched', JSON.stringify({ casts: afterTest.stats.casts, clicks: afterTest.stats.clicks, result: afterTest.test_result }));
  const tested = afterTest.clicks[0];
  check(afterTest.settings.spot_bites_by === 'movement' && tested.by === 'movement' && tested.score === null && tested.strength >= 1, 'by movement alone it found the bobber and the bite, and reports movement in its own measure', JSON.stringify({ by: tested.by, score: tested.score, strength: tested.strength }));
  check((await text(page, '#status-detail')) === 'The test cast is done.' && await page.locator('#recovery').isHidden(), 'the page says the test cast is done, without an alarm');
  check((await text(page, '#stat-clicks')) === '1' && (await text(page, '#stat-how')) === 'Spotted by its look: 0. By movement: 1.' && await page.locator('#stat-note').isVisible(), 'the numbers say what was done and how the bite was spotted, not what was caught', await text(page, '#stat-how'));
  await page.click('#clicks-block > summary');
  await page.click('#clicks li button');
  const movementCaption = await text(page, '#click-caption');
  check(/^Clicked here at .* Spotted by movement: \d+\.\d times what a bite takes\.$/.test(movementCaption) && !movementCaption.includes('%'), 'a bite spotted by movement is not given a percentage', movementCaption);
  await page.click('#click-dialog button');
  await page.click('#clicks-block > summary');
  await picture(page, '03-test-cast.png');
  await page.click('#cast-no');
  check(await page.locator('#cast-help').isVisible(), 'No says what to check');
  await page.click('#cast-yes');
  check(await page.locator('#guide-done').isVisible() && (await text(page, '#guide-done')).includes('Start'), 'Yes finishes set-up and points at Start');
  await page.reload();
  check(await waitText(page, '#status-title', 'Ready') && await waitFor(page, () => !document.querySelector('#guide-done').hidden && document.querySelector('#look-body').hidden), 'set-up stays finished when the page is opened again');
  await open(page, 'detection');
  await page.locator('input[name="spot_bites_by"][value="both"]').check({ force: true });        // back to both ways for the rest
  await save(page);
  await page.click('#section-detection > summary');

  // ---- fishing ----
  await top(page);
  await page.click('#start');
  check(await waitText(page, '#status-title', 'Fishing', 15000) && (await text(page, '#bar-state')) === 'Fishing', 'Start leads to Fishing, and the bar says so too');
  check(await waitFor(page, () => /^Cast \d+\. Waiting for a bite/.test(document.querySelector('#status-detail').innerText), null, 10000), 'the main card says what it is doing right now', await text(page, '#status-detail'));
  check(await page.evaluate(() => !document.getElementById('stop').disabled && !document.getElementById('pause').disabled && document.getElementById('start').disabled && document.getElementById('practice').disabled), 'Pause and Stop can be pressed; Start and Practice cannot');
  check(await page.evaluate(() => document.querySelector('#setup').disabled) && await page.locator('#setup-locked').isVisible() && await page.locator('#settings-running').isVisible(), 'set-up is locked while it fishes, and the settings say when a change would apply');
  check(await waitFor(page, () => !document.querySelector('#preview').hidden && document.querySelector('#preview').naturalWidth > 0 && document.querySelector('#preview-caption').innerText === 'Live, about once a second.', null, 15000), 'What it sees shows the live picture while it fishes');
  check(await waitFor(page, () => Number(document.querySelector('#stat-clicks').innerText) >= 1, null, 40000), 'it clicks a bobber in the pretend game', `clicks ${await text(page, '#stat-clicks')}`);
  check(Number(await text(page, '#stat-casts')) >= 1 && /^\d+:\d\d$/.test(await text(page, '#stat-time')) && (await text(page, '#stat-how')).includes('One look by the vision model takes about'), 'casts, time and the cost of one look are shown', await text(page, '#stat-how'));
  await page.waitForTimeout(1600);
  await top(page);
  await picture(page, '04-fishing.png', false);
  await open(page, 'limits');
  await page.fill('#stop_after_minutes', '30');
  await page.click('#save');
  check(await said(page, 'Saved. A running session keeps its settings; these apply from the next start.') && await page.locator('#time-left-fact').isHidden(), 'a change saved while it runs applies from the next start, and the page says so', await text(page, '#settings-message'));
  await page.fill('#stop_after_minutes', '0');
  await page.click('#save'); await said(page, 'Saved.');
  await page.click('#section-limits > summary');
  await page.click('#activity > summary');
  const lines = await page.locator('#log li span').allInnerTexts();
  check(lines.some((l) => /^Saw a bite by (its look \(score \d+%\)|movement \(\d+\.\d times what a bite takes\)) and clicked the bobber/.test(l)) && !lines.some((l) => /x:|y:|\d{3},|[Cc]aught/.test(l)), 'the activity list says how each bite was spotted, in plain sentences', lines.filter((l) => l.startsWith('Saw')).slice(0, 1).join(' | '));
  await page.click('#activity > summary');

  check(await waitFor(page, () => !document.querySelector('#clicks-block').hidden && document.querySelectorAll('#clicks li img').length >= 1 && document.querySelector('#clicks li img').naturalWidth > 0), 'What it clicked appears once it has clicked', await text(page, '#clicks-block > summary'));
  await page.click('#clicks-block > summary');
  await page.click('#clicks li button');
  check(await page.locator('#click-dialog').evaluate((d) => d.open) && /^Clicked here at .* Spotted by (its look: the vision model scored it \d+%|movement: \d+\.\d times what a bite takes)\.$/.test(await text(page, '#click-caption')), 'a click opens bigger with a plain caption', await text(page, '#click-caption'));
  await page.keyboard.press('Escape');
  check(!(await page.locator('#click-dialog').evaluate((d) => d.open)), 'and closes with Escape');
  await page.click('#clicks-block > summary');

  await top(page);
  await page.click('#pause');
  check(await waitText(page, '#status-title', 'Paused', 8000) && (await text(page, '#pause')) === 'Resume', 'Pause leads to Paused and offers Resume');
  await page.click('#pause');
  check(await waitText(page, '#status-title', 'Fishing', 8000), 'Resume carries on');
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  check(await page.evaluate(() => { const r = document.getElementById('stop').getBoundingClientRect(); const k = document.getElementById('stop-key').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight && k.top >= 0 && k.bottom <= innerHeight; }), 'scrolled to the bottom of the page, Stop and the emergency stop are still in view');
  await page.click('#stop');
  check(await waitText(page, '#status-title', 'Ready', 8000) && (await text(page, '#status-detail')) === 'Open the game, then press Start.', 'Stop leads back to Ready and says what to do next');
  check(await page.locator('#recovery').isHidden() && await page.evaluate(() => !document.querySelector('#setup').disabled) && await page.locator('#settings-running').isHidden(), 'no alarm after stopping it yourself, and set-up unlocks');

  // ---- a time limit shows how long is left ----
  await open(page, 'limits');
  await page.fill('#stop_after_minutes', '2');
  await save(page);
  await top(page);
  await page.click('#start');
  check(await waitFor(page, () => !document.querySelector('#time-left-fact').hidden && /^1:[0-5]\d$/.test(document.querySelector('#time-left').innerText), null, 15000), 'with a time limit, the dashboard counts down what is left', await text(page, '#time-left'));
  await page.click('#stop');
  await waitText(page, '#status-title', 'Ready', 8000);
  check(await page.locator('#time-left-fact').isHidden(), 'and shows nothing to count down once it is stopped');

  // ---- a limit you set yourself is a calm stop, not an alarm ----
  await page.fill('#stop_after_minutes', '0');
  await page.fill('#stop_after_clicks', '1');
  await save(page);
  await top(page);
  await page.click('#start');
  check(await waitFor(page, () => document.querySelector('#status-detail').innerText === 'Stopped: you reached your limit of 1 click on the bobber.', null, 40000), 'a click limit stops it after that many clicks', await text(page, '#status-detail'));
  check((await text(page, '#status-title')) === 'Ready' && await page.locator('#recovery').isHidden(), 'and that is a calm stop: Ready, no alarm');
  await page.fill('#stop_after_clicks', '0');
  await save(page);

  // ---- it stops on its own and says what to do ----
  await open(page, 'detection'); await open(page, 'general');
  // By its look alone and needing 95%, nothing counts: the pretend bite only scores about 90%.
  await page.locator('input[name="spot_bites_by"][value="look"]').check({ force: true });
  await page.fill('#confidence', '95');
  await page.fill('#cast_seconds', '5');
  await page.fill('#stop_after_misses', '1');
  await save(page);
  await page.click('[data-reopen="cast"]');
  await page.click('#test-cast');
  check(await waitFor(page, () => document.querySelector('#cast-message').innerText.startsWith('It did not see a bite on that cast.'), null, 40000), 'a test cast with no bite says so and what to check', await text(page, '#cast-message'));
  check(await page.locator('#recovery').isHidden() && (await text(page, '#status-title')) === 'Ready' && (await saved(page)).stats.casts === 1, 'that is not an alarm, and it was still exactly one cast');
  await top(page);
  await page.click('#start');
  check(await waitFor(page, () => !document.querySelector('#recovery').hidden, null, 40000) && (await text(page, '#status-detail')).startsWith('No bite seen on the last cast.'), 'it stops by itself when no bite is seen', await text(page, '#status-detail'));
  check((await text(page, '#recovery')).includes('Practice') && (await page.title()).startsWith('Stopped'), 'and shows three plain steps; the tab title says Stopped', await page.title());
  check((await text(page, '#status-title')) === 'Stopped' && await page.evaluate(() => document.querySelector('#status-dot').classList.contains('stopped-itself') && document.querySelector('#bar-dot').classList.contains('stopped-itself')), 'the heading says Stopped, not Ready, with a red dot', await text(page, '#status-title'));
  check((await text(page, '#stat-missed')) === '1' && (await text(page, '#stat-clicks')) === '0', 'the cast is counted as one with no bite seen');
  await picture(page, '05-stopped-itself.png', false);
  await page.fill('#confidence', '80');
  await page.locator('input[name="spot_bites_by"][value="both"]').check({ force: true });
  await page.fill('#cast_seconds', '20');
  await page.fill('#stop_after_misses', '5');
  await save(page);
  await page.click('#section-detection > summary'); await page.click('#section-general > summary'); await page.click('#section-limits > summary');

  // ---- practice only watches ----
  await top(page);
  await page.click('#activity > summary');
  const before = await page.locator('#log li').count();
  await page.click('#practice');
  check(await waitText(page, '#status-title', 'Practice', 15000) && (await text(page, '#status-detail')).includes('Nothing is pressed or clicked'), 'Practice starts watching only', await text(page, '#status-detail'));
  check(await page.locator('#recovery').isHidden(), 'starting again clears the alarm');
  check(await waitFor(page, () => Number(document.querySelector('#stat-clicks').innerText) >= 1, null, 40000) && (await text(page, '#stat-clicks-label')) === 'Bites it would have clicked', 'it counts what it would have clicked', `${await text(page, '#stat-clicks-label')}: ${await text(page, '#stat-clicks')}`);
  const practiceLines = (await page.locator('#log li span').allInnerTexts()).slice(before);
  check(practiceLines.some((l) => l.startsWith('Practice: it would have clicked the bobber now')) && !practiceLines.some((l) => /^Cast \d|Saw a bite/.test(l)), 'and never casts or clicks', practiceLines.slice(0, 2).join(' | '));
  await page.click('#stop');
  await waitText(page, '#status-title', 'Ready', 8000);
  await page.click('#activity > summary');
  await page.click('#start');
  check(await waitText(page, '#status-title', 'Fishing', 15000) && (await text(page, '#stat-clicks-label')) === 'Clicks on the bobber', 'the next normal start is a normal session again');
  check(await waitFor(page, () => Number(document.querySelector('#stat-clicks').innerText) >= 1, null, 40000), 'and it clicks again');
  await page.click('#stop');
  await waitText(page, '#status-title', 'Ready', 8000);

  // ---- a report: read first, pictures only if chosen ----
  await open(page, 'diagnostics');
  await page.click('#report');
  check(await waitFor(page, () => document.getElementById('report-dialog').open && document.getElementById('report-text').textContent.startsWith('WoW Fish YOLO')), 'Save a report first shows what the report holds');
  check(!(await page.locator('#report-pictures').isChecked()) && /^\(\d+ pictures, about \d+ KB\)$/.test(await text(page, '#report-pictures-count')) && (await text(page, '#report-pictures-what')).startsWith('Pictures show your game window'), 'pictures are not included unless chosen, and the page says what they would show', await text(page, '#report-pictures-count'));
  await picture(page, '06-report.png', false);
  const [plain] = await Promise.all([page.waitForEvent('download', { timeout: 20000 }), page.click('#report-save')]);
  check(/^wow-fish-yolo-report-\d{4}-\d{2}-\d{2}-\d{4}\.zip$/.test(plain.suggestedFilename()) && await waitFor(page, () => document.querySelector('#report-message').innerText.endsWith('No pictures.')), 'the report is one file, and the page says it holds no pictures', await text(page, '#report-message'));
  await page.click('#report');
  await page.waitForFunction(() => document.getElementById('report-dialog').open);
  check(!(await page.locator('#report-pictures').isChecked()), 'the choice is not remembered: pictures are off again the next time');
  await page.check('#report-pictures');
  const [full] = await Promise.all([page.waitForEvent('download', { timeout: 20000 }), page.click('#report-save')]);
  const sizes = [require('fs').statSync(await plain.path()).size, require('fs').statSync(await full.path()).size];
  check(sizes[1] > sizes[0] * 3 && await waitFor(page, () => /and \d+ pictures of your game\.$/.test(document.querySelector('#report-message').innerText)), 'with the box ticked the pictures are in it, and the page says so', `${sizes[0]} bytes without, ${sizes[1]} with`);
  await page.click('#report');
  await page.waitForFunction(() => document.getElementById('report-dialog').open);
  await page.click('#report-cancel');
  check(!(await page.locator('#report-dialog').evaluate((d) => d.open)), 'Cancel saves nothing');

  // ---- measuring the speed, with made-up pictures ----
  await open(page, 'performance');
  await page.click('#measure');
  check(await page.locator('#measure').isDisabled() && (await text(page, '#measure')).startsWith('Measuring'), 'Measure speed says it is measuring, and cannot be pressed twice');
  const measured = await waitFor(page, () => document.querySelectorAll('#measure-result li').length >= 5, undefined, 90000);
  const speed = await page.$$eval('#measure-result li', (items) => items.map((item) => item.innerText));
  check(measured && /^Measured for your game window as it is now: \d+ x \d+\.$/.test(speed[0]) && speed.some((line) => line.startsWith('One look usually takes')) && speed[speed.length - 1].startsWith('Nothing was captured, pressed or clicked.'), 'Measure speed shows what one look costs on this computer, and says nothing was captured', speed.slice(0, 3).join(' | '));
  check(await page.locator('#measure').isEnabled() && (await text(page, '#measure')) === 'Measure speed', 'and the button is ready again');
  await page.click('#section-performance > summary');

  // ---- erasing the diagnostic history ----
  await page.click('#erase');
  check(await waitFor(page, () => document.querySelector('#erase-message').innerText === 'The diagnostic history was erased.'), 'Erase diagnostic history says it is done');
  check(await waitFor(page, () => document.querySelector('#clicks-block').hidden && document.querySelector('#preview').hidden && !document.querySelector('#preview-empty').hidden && document.querySelectorAll('#log li').length === 1), 'the pictures, the clicks and the activity list are gone from the page');
  await page.click('#report');
  await page.waitForFunction(() => document.getElementById('report-dialog').open);
  check((await text(page, '#report-pictures-count')) === '(there are none to add)' && await page.locator('#report-pictures').isDisabled(), 'and there is no picture left to put in a report');
  await page.click('#report-cancel');
  await page.click('#section-diagnostics > summary');

  // ---- the assistant: off until switched on, local unless you say otherwise ----
  await open(page, 'assistant');
  check(await page.locator('#assistant-body').isHidden() && await page.locator('#assistant-settings').isHidden(), 'the assistant is off until switched on');
  await page.check('#assistant_enabled');
  await page.waitForSelector('#assistant-settings', { state: 'visible' });
  await page.fill('#assistant_url', 'not a url');
  await page.click('#save');
  check(await said(page, 'Nothing was saved.') && (await text(page, '[data-error-for="assistant_url"]')).includes('web address'), 'a wrong address is refused');
  await page.fill('#assistant_url', LLM);
  await save(page);
  check(await page.locator('#assistant-body').isVisible() && (await text(page, '#assistant-where')) === 'On this computer' && await page.locator('#assistant-consent').isHidden(), 'a server on this computer is marked as such and needs no permission', await text(page, '#assistant-where-text'));
  await page.click('#assistant-test');
  check(await waitText(page, '#assistant-test-result', 'Connected. qwen3:8b is ready.', 10000), 'checking the connection finds qwen3:8b');
  await page.click('#assistant-shared');
  check(await waitFor(page, () => document.getElementById('shared-dialog').open && document.getElementById('shared-text').textContent.startsWith('Current settings: {')) && (await text(page, '#shared-never')).includes('never sent a picture') && (await text(page, '#shared-where')).includes('Nothing leaves this computer.'), 'See what is shared shows, word for word, what goes with a question', await text(page, '#shared-where'));
  await picture(page, '07-what-is-shared.png', false);
  await page.click('#shared-dialog button');
  await page.click('#suggestions .chip-button:nth-child(3)');
  await page.waitForSelector('.proposal', { timeout: 15000 });
  const proposal = await text(page, '.proposal');
  check(/How much of the game it watches: the middle → a small middle/.test(proposal) && /Left out –/.test(proposal), 'a suggestion lists each change in plain words, before and after', proposal.replace(/\n/g, ' | '));
  check((await saved(page)).settings.scan_area === 'center75', 'nothing changes until you say so');
  await page.click('.proposal .button.primary');
  await page.waitForSelector('.proposal .done', { timeout: 5000 });
  now = (await saved(page)).settings;
  check(now.scan_area === 'center50' && now.checks_per_second === 4 && now.cpu_threads === 2 && (await text(page, '.proposal .done')) === 'Applied.', 'Apply these changes applies only what is allowed', await text(page, '.proposal .done'));
  await page.fill('#chat-input', 'It keeps missing bites'); await page.press('#chat-input', 'Enter');
  check(await waitFor(page, () => document.querySelectorAll('#chat li.assistant').length === 2, null, 15000) && (await page.locator('.proposal').count()) === 1, 'a plain answer comes without a suggestion box');

  // ---- another computer: nothing is sent until you allow it ----
  await page.fill('#assistant_url', 'http://far.example:1234/v1');
  await save(page);
  check((await text(page, '#assistant-where')) === 'Another computer: far.example:1234' && await page.locator('#assistant-consent').isVisible() && (await text(page, '#assistant-where-text')) === 'Nothing is sent there until you allow it.', 'a server elsewhere is marked as another computer', await text(page, '#assistant-consent-text'));
  check(await page.locator('#chat-input').isDisabled() && (await saved(page)).assistant.allowed === false, 'and no question can be sent to it');
  await picture(page, '08-another-computer.png', false);
  await page.click('#assistant-allow');
  check(await waitFor(page, () => !document.getElementById('assistant-withdraw').hidden && document.getElementById('assistant-allow').hidden && !document.getElementById('chat-input').disabled) && (await saved(page)).assistant.allowed === true, 'allowing it is a separate, deliberate step');
  await page.click('#assistant-withdraw');
  check(await waitFor(page, () => document.getElementById('chat-input').disabled) && (await saved(page)).assistant.allowed === false, 'and the permission can be withdrawn');
  await page.click('#assistant-allow');
  await page.waitForFunction(() => !document.getElementById('assistant-withdraw').hidden);
  await page.fill('#assistant_url', 'http://elsewhere.example:1234/v1');
  await save(page);
  check((await saved(page)).assistant.allowed === false && (await text(page, '#assistant-where')) === 'Another computer: elsewhere.example:1234', 'permission given for one address does not carry over to another');
  await page.fill('#assistant_url', LLM);
  await save(page);
  await page.click('#section-assistant > summary');

  // ---- keys are named the way each system presses them; a repeated line shows once ----
  const names = await page.evaluate(() => {
    const real = state.platform.system; const out = {};
    state.platform.system = 'macos';
    out.mac = [keyName({ code: 'KeyY', key: 'z' }), keyName({ code: 'Digit1', key: '&' }), keyName({ code: 'IntlBackslash', key: '<' })];
    state.platform.system = 'windows';
    out.win = [keyName({ code: 'KeyY', key: 'z' }), keyName({ code: 'Numpad4', key: '4' }), keyName({ code: 'Space', key: ' ' })];
    state.platform.system = real;
    return out;
  });
  check(JSON.stringify(names) === JSON.stringify({ mac: ['y', '1', null], win: ['z', 'num4', 'space'] }), 'keys are named by position on a Mac and by letter on Windows', JSON.stringify(names));
  const added = await page.evaluate(() => { const b = document.querySelectorAll('#log li').length; const line = { id: lastLogId + 1, time: Date.now() / 1000, level: 'info', message: 'only once' }; addToLog([line]); addToLog([line]); return document.querySelectorAll('#log li').length - b; });
  check(added === 1, 'a line that arrives twice is shown once');

  // ---- what the page says when the keys cannot be read, and on a real system ----
  const indicator = await page.evaluate(() => {
    const out = {};
    const real = { system: state.platform.system, problem: state.hotkeys_problem, running: state.running };
    state.platform.system = 'windows'; showStopKey(); out.idle = document.getElementById('stop-key-text').innerText;
    state.running = true; showStopKey(); out.armed = document.getElementById('stop-key').classList.contains('armed');
    state.hotkeys_problem = 'The pause and stop keys are not working here (no keyboard access). Use the Pause and Stop buttons on the page.';
    showStopKey(); out.broken = document.getElementById('stop-key-text').innerText; out.banner = !document.getElementById('keys-problem').hidden;
    Object.assign(state.platform, { system: real.system }); state.hotkeys_problem = real.problem; state.running = real.running; showStopKey();
    return out;
  });
  check(indicator.idle === 'F9 in the game, or Stop' && indicator.armed && indicator.broken === 'Key not working: use Stop' && indicator.banner, 'the emergency stop names its key, and says so loudly when the key cannot be read', JSON.stringify(indicator));

  // ---- other screens ----
  await top(page);
  await picture(page, '09-dashboard.png', false);
  const overflowWide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const big = await browser.newContext({ viewport: { width: 3840, height: 2160 }, deviceScaleFactor: 1 });
  const bigPage = await big.newPage();
  await bigPage.goto(URL); await bigPage.waitForFunction(() => document.querySelector('#status-title').innerText === 'Ready');
  const bigLayout = await bigPage.evaluate(() => ({ overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth, width: document.querySelector('.layout').getBoundingClientRect().width, columns: getComputedStyle(document.querySelector('.layout')).gridTemplateColumns.split(' ').length }));
  check(bigLayout.overflow <= 0 && overflowWide <= 0 && bigLayout.columns === 2 && bigLayout.width <= 1360, 'on a 4K screen it stays two readable columns instead of stretching', JSON.stringify(bigLayout));
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  const phonePage = await phone.newPage();
  await phonePage.goto(URL); await phonePage.waitForFunction(() => document.querySelector('#status-title').innerText === 'Ready');
  for (const id of ['general', 'detection', 'performance', 'limits', 'diagnostics', 'assistant']) await phonePage.click(`#section-${id} > summary`);
  const overflow = await phonePage.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const phoneColumns = await phonePage.evaluate(() => getComputedStyle(document.querySelector('.layout')).gridTemplateColumns.split(' ').length);
  check(overflow <= 0 && phoneColumns === 1, 'on a narrow window it becomes one column and nothing runs off the side', `overflow ${overflow}px`);
  await picture(phonePage, '10-narrow.png');

  // ---- a stranger cannot use it; Quit quits ----
  const stranger = await context.newPage();
  await stranger.goto(URL);
  const status = await stranger.evaluate(async () => (await fetch('/api/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).status);
  check(status === 403, 'a request without the page\'s key is refused', `status ${status}`);
  await page.click('#quit');
  check(await waitFor(page, () => !document.querySelector('#offline').hidden, null, 5000) && (await text(page, '#offline')).includes('has quit'), 'Quit quits and says so');

  check(problems.length === 0, 'no errors in the browser', problems.slice(0, 5).join(' || '));
  console.log(failed ? `\n${failed} FAILED` : '\nALL PASSED');
  await browser.close();
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error('SCRIPT ERROR', e); process.exit(2); });
