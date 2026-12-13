# Review of version 2.0.0, and what version 2.1.0 does about it

This is the record of the review: what was found, what was changed, how each change was checked, and what is
still open. It is written to be read without the code.

## In short

- **Ten defects that had been reported were reproduced on 2.0.0 before anything was changed.** None of them
  can be reproduced on 2.1.0. `tools/review_checks.py` does both, on any copy of the project.
- **Twenty-three more were found during the review**, by reading the code, by trying things, and by
  measuring. All but two are corrected. The two that are left are limits of spotting a bite by movement,
  and they are written down below with their numbers.
- **Every correction is guarded by a test.** For the ten reported defects, the three faults in spotting a
  bite and the missed running copy, the same check was also run against the code as it was, and fails there.
- **The whole suite passes: 806 tests**, with 3 more skipped because they need Windows or macOS. Version
  2.0.0 had 323.
- **Nothing here was run on Windows, on a Mac or in the game.** The work was done on Linux against the
  pretend game and stand-ins, and it has not been published, so the automatic checks on Windows and macOS
  have not run. Everything specific to those systems is untested until they do.
- **Nothing was pushed or published.** The work is on the local branch `review/2.1.0`. Version 2.0.0 is kept
  as the tag `backup/2.0.0-before-review`, and it is what your fork still has on the branch
  `feature/cross-platform-app`.

## How it was checked

| Check | What it is | Result |
|---|---|---|
| The test suite (`tests/`) | Every part of the app against the pretend game and stand-ins | 806 passed, 3 skipped (they need Windows or macOS) |
| The same suite on 2.0.0, before any change | The starting point | 323 passed, 3 skipped |
| The page in a real browser (`tools/check_page.py`) | The whole page, clicked through against the pretend game | 139 of 139 passed |
| The starter (`tools/check_launcher.py`) | The Mac starter run by a shell on Linux: first set-up, a second start, updates that fail, are cut off, and work | 22 of 22 passed |
| The review checks (`tools/review_checks.py`) | Tries to reproduce the ten reported defects | 2.0.0: 10 of 10 reproduced. 2.1.0: 0 of 10 |
| The set-up check (`python bot.py --check`) | Every part is there, at its version, and the model answers | Passed |
| Bite spotting on made-up scenes (`tools/evaluate.py`) | 660 casts in 44 situations, before and after | See [part 4](#4-bite-spotting-before-and-after) |
| The speed check (`tools/benchmark.py`) | 2.0.0 and 2.1.0 measured in turn on the same machine | See [part 3](#3-speed-before-and-after) |

The complete output of the test suite, the page check, the starter check, the review checks and the set-up
check is in `docs/results/`. All of them were run once more, one after the other, on the code exactly as it
is handed over.

None of these checks looked at a real screen, pressed a real key or touched a running game.

## 1. Every defect that was found

"Measured" means a tool counted it on 2.0.0 and again on 2.1.0. "Review" means it was found by reading the
code or trying the app during the review, and is now covered by a test.

### Reported, and reproduced before any change

| # | Defect in 2.0.0 | What was seen | Now |
|---|---|---|---|
| 1 | The stop key was ignored while the app was starting up | `F9` during loading did nothing; a cast followed | Corrected |
| 2 | "Check my game" took a picture although the game was not in front | The picture of whatever was in front was kept and went into the report | Corrected |
| 3 | A test cast could cast twice | After losing the front for a moment it pressed the fishing key a second time | Corrected |
| 4a | The time limit did not hold back input | With a 1 minute limit, the mouse was moved and a click sent after 61 s | Corrected |
| 4b | The time limit did not end a session that was waiting for the game | Still alive at 90 s with a 1 minute limit | Corrected |
| 4c | The time limit did not end a paused session | Still alive at 90 s with a 1 minute limit | Corrected |
| 5 | Two sessions were mixed in one report | Both called their first cast "cast 1"; the first session's pictures and click were still there after the second | Corrected |
| 6 | A bite spotted by movement was shown as "0% sure" | The click was recorded with a score of 0 | Corrected |
| 6b | Spotting by movement alone still loaded the vision model | The model was in memory although nothing used it | Corrected |
| 7 | "Caught" counted clicks | The app cannot see whether a fish was caught | Corrected |

### Found during the review

| # | Defect in 2.0.0 | How it was found | Now |
|---|---|---|---|
| 8 | A key press or click could still follow a stop, because each part of the loop checked for itself | Review | Corrected: one gate for all input |
| 9 | When the stop key could not be read, that was only said in the log | Review | Corrected: said in the bar at the top |
| 10 | Every report included pictures of the game; there was no report without them | Review | Corrected: text only unless you ask |
| 11 | A report held the user name, the computer's name, the home folder and the titles of other windows | Review | Corrected: taken out |
| 12 | The last picture of one session stayed on show in the next | Review | Corrected |
| 13 | Practice did not say that it goes by look only | Review | Corrected: said on the page and in the documents |
| 14 | A settings file that could not be read was replaced by the usual values without a word, and lost at the next save | Review | Corrected: put aside, never deleted, and said at start-up |
| 15 | The settings file had no version, and no copy was kept before a change | Review | Corrected: version 2, a copy before every save |
| 16 | The assistant could suggest changing the stop key, the pause key and the mouse safeguard, and switching a limit off | Review | Corrected: it cannot |
| 17 | With the assistant on another computer, settings and activity lines were sent there with only a note afterwards | Review | Corrected: nothing is sent until that address is allowed, and the exact text can be seen first |
| 18 | Activity lines sent to the assistant could hold the user's name | Review | Corrected: taken out |
| 19 | A browser that went away in the middle of a request left an error trace in the text window | Review | Corrected |
| 20 | Every set-up brought the newest version of every part, and rebuilt the one set-up in place | Review | Corrected: exact versions; a new set-up is built beside the old one and has to pass a check first |
| 21 | Two copies could run at once, both pressing keys and writing the same settings file | Review | Corrected: one copy at a time |
| 22 | Closing the text window, logging off or shutting down ended the app in the middle of whatever it was doing | Review | Corrected: fishing is stopped first |
| 23 | A part that was missing, or a Python that was too old, showed as an error trace | Review | Corrected: one plain sentence, and what to do |
| 24 | Turning the captured screen into a picture took 20 to 60 times longer than it had to | Measured: 42 ms of every look at 3840 x 2160 | Corrected, with the identical result: 0.8 ms |
| 25 | By movement, the bobber was lost in a picture wider than 16:9 | Measured: 0 of 15 bites at 32:9 | Corrected, on made-up scenes |
| 26 | By movement, no bite was spotted at night | Measured: 0 of 15 bites | Corrected, on made-up scenes |
| 27 | By movement, a bite within about two seconds of the cast is missed | Measured: 0 of 15 at 2.0 s | **Not corrected**, see part 5 |
| 28 | By movement, a new bobber landing right beside the last one, still floating, can be missed | Measured: 2 of 15 | **Not corrected**, see part 5 |
| 29 | With both ways together, another angler's bite was clicked as if it were ours | Measured: 12 of 12 casts where theirs came first | Corrected, on made-up scenes |
| 30 | A second start could miss the copy that was already running, when the port next to the usual one was held by something that was not listening on it. In 2.0.0 a second copy then started | A test from 2.0.0 that failed in one of three complete runs | Corrected |

Two things in the documents were also wrong and are put right: the junk-deleting macro, which had never been
tried in the game and deletes items for good, is removed; and the help page said very wide screens were
"handled", which defect 25 shows they were not.

### Faults in the new work itself, caught before it was handed over

The same checks were turned on the changes made during this review. Four things they caught are worth
knowing about, because they show what the checks are good for, and where they were wrong themselves:

- **Letting go of the vision model after every session made things worse.** That was the first way defect 6b
  was corrected. The speed check then showed memory creeping from 184 MB to about 392 MB over a dozen
  sessions, where keeping the model holds a level 314 MB, and every later Start taking about 0.16 s longer.
  The model is now kept between sessions that need it and let go only for a session by movement alone.
- **The new set-up mistook a current Mac for an old one** when Python reported the system as "10.16", which
  some builds of Python do for every newer macOS. Found while the set-up was being tested, and corrected.
- **A first draft of the help page said a test cast gives up when no bite is seen within 30 seconds.** The 30
  seconds are for the game to come to the front; the wait for a bite is the usual one. Corrected.
- **Two of the ten review checks did not give the same answer every time.** Found on the last run before
  hand-over. Check 5 compared how many pictures two sessions kept, which differs by one now and then, so it
  once reported the defect on 2.1.0 where there was none. Check 4a depended on the short random waits
  between casts, so it once failed to show the defect on 2.0.0. Both now test the defect itself: check 5
  looks for the first session's pictures after the second, and check 4a arranges for a cast to be in flight
  when the minute is up. Run 40 times each with different random waits, the three time-limit checks were
  reproduced 40 of 40 times on 2.0.0 and 0 of 40 times on 2.1.0; check 5 was run 3 times on 2.0.0 and 8
  times on 2.1.0 with the same result.

## 2. Every defect that was corrected, and the test that guards it

| # | Guarded by |
|---|---|
| 1 | `tests/test_reliability.py`: the stop key during loading (six tests), and `tools/review_checks.py` |
| 2 | `tests/test_reliability.py`: no picture unless the game is in front before and after (nine tests) |
| 3 | `tests/test_reliability.py`: one attempt means one press of the fishing key at most (four tests) |
| 4a, 4b, 4c | `tests/test_reliability.py`: the limit in every state, between the bite and the click, while paused, in practice (nine tests) |
| 5, 12 | `tests/test_reliability.py`: sessions have their own names; a new session does not show the last one's picture |
| 6, 7, 13 | `tests/test_engine.py`, `tests/test_service.py`, `tests/test_server.py`: what is counted and how a click is described; `tools/page_test.js` for the page |
| 6b | `tests/test_reliability.py`: a movement-only session never loads the model, and lets go of one an earlier session had loaded; the model is loaded once and kept for the next session that needs it; it is let go of when the app closes. `tests/test_endurance.py` for many sessions in a row |
| 8, 9 | `tests/test_reliability.py`: nothing is sent after a stop whatever the loop was doing; a stop waits for input already on its way; keys that cannot be read are said on the page |
| 10, 11 | `tests/test_report.py`: text only by default; names taken out |
| 14, 15 | `tests/test_settings_file.py`: versions, bringing a 2.0 file up to date, copies, files that cannot be used |
| 16, 17, 18 | `tests/test_assistant.py`: what it may change, permission for another computer, what is shared |
| 19 | `tests/test_server_settings.py`: a browser that goes away mid-request; the session carries on without the page |
| 20, 23 | `tests/test_install.py`, `tests/test_selfcheck.py`, `tests/test_bot.py`, and `tools/check_launcher.py` |
| 21, 22 | `tests/test_instance.py`, `tests/test_bot.py`: two starts at the same moment give one running copy; it ends cleanly when the system asks |
| 24 | `tests/test_pictures.py`: the same picture, value for value; `tools/benchmark.py` for the time |
| 25, 26 | `tests/test_motion.py`: wide pictures, a bite at night, no false alarm in a dim scene (seven tests); `tools/evaluate.py` for the numbers |
| 29 | `tests/test_vision.py`: another angler's bite is left alone and ours is still clicked (four tests); `tools/evaluate.py scenarios --methods both` for the numbers |
| 30 | `tests/test_server.py`: a copy is still found past a port that is taken without anything listening on it. It fails every time on the code as it was |

Defect 30 is worth a word, because it shows why a test that fails only now and then is not waved through.
The last complete run before hand-over had one failure, in a test that had passed in every run before. The
cause was in the app, not in the test: the search for a running copy stopped at the first port that did not
answer, while the page itself moves past any port it cannot have. The two disagree when a port is held by
something that does not listen on it, such as a connection going out. In 2.1.0 the one-copy lock would have
refused the second copy all the same, but the search is now right by itself. The test was left as it was.

No test was deleted: all 246 test functions of 2.0.0 are still there under the same names. Where a test
checked something that was itself the defect (the count that was called "caught", for example), what it
expects was changed to the corrected behaviour. No test was loosened to make it pass.

## 3. Speed, before and after

Measured with `tools/benchmark.py --before OLD_COPY --rounds 3`: version 2.0.0 and version 2.1.0 in turn, on
the same machine, each measurement in a process of its own, three times, middle value shown. The pictures
are the one real screenshot enlarged to each size. Nothing was captured, pressed or clicked.

**These are the numbers of a small shared cloud machine with four slow processors. They say what changed,
not how fast it is on your computer.** **Measure speed** on the page gives you your own.

| | 2.0.0 | 2.1.0 |
|---|---|---|
| One look by movement, 1920 x 1080 | 17.3 ms | 7.8 ms |
| One look by movement, 3840 x 2160 | 68.3 ms | 25.3 ms |
| One look by movement, 7680 x 2160 | 141.3 ms | 24.2 ms |
| One look both ways, 1920 x 1080 | 206.0 ms | 193.1 ms |
| One look both ways, 3840 x 2160 | 266.7 ms | 216.5 ms |
| One look both ways, 7680 x 2160 | 525.5 ms | 397.8 ms |
| Looks made of the 5 a second asked for, both ways, 3840 x 2160 | 3.5 | 4.5 |
| Turning the captured screen into a picture, 3840 x 2160 | 42.3 ms | 0.8 ms |
| The vision model's own work, 1920 x 1080 | 182.6 ms | 182.9 ms |
| Memory by movement, 1920 x 1080 | 117 MB | 99 MB |
| Memory both ways, 1920 x 1080 | 315 MB | 314 MB |
| Whole app after five sessions by movement (pretend game) | 294 MB, model loaded | 62 MB, model never loaded |
| Whole app after five sessions both ways (pretend game) | 294 MB | 314 MB |
| First Start to first cast, both ways | 1403 ms | 1454 ms |
| Later Starts to first cast, both ways | 1169 ms | 1168 ms |
| Threads after the first and after the last session | 11 and 11 | 11 and 11 (10 and 10 by movement) |

**What got better**

- **Spotting by movement is two to six times quicker per look**, and no longer loads the vision model or
  ONNX Runtime at all. Most of that is one step: turning the captured screen into a picture was about 60
  times slower than it had to be up to 3840 x 2160, and about 20 times at 7680 x 2160 (defect 24). The
  picture that comes out is the same, value for value.
- **With the vision model, a look is 6% to 24% quicker**, more at the larger sizes, and more of the looks
  that were asked for are made. The gain is small in percent because the model's own work is most of a look,
  and that did not change.
- **At 7680 x 2160 the watcher's own work dropped from about 48 ms to about 17 ms.** That comes with the
  correction for wide pictures (defect 25): it now measures a wide picture by its height.

**What did not change**

- **The vision model's own work.** It is the same model file with the same settings.
- **Threads.** The same number after every session, in both versions.

**What got worse, or looks worse**

- **After a session with the vision model, the app holds about 20 MB more on this machine** (314 MB against
  294 MB). The cause was looked for and found: ONNX Runtime is now loaded when the model is first needed, in
  the session's own thread, where 2.0.0 loaded it at start-up, and on Linux the C library keeps a separate
  pool of memory for each thread. With the library told to use one pool, 2.1.0 holds 299 MB whichever way
  ONNX Runtime is loaded. So it is the same work counted in a different place, not something the app keeps.
  It does not grow: over 30 sessions in a row it stayed at 313 to 314 MB from the second to the last.
  Whether Windows and macOS show the same difference was not measured.
- **The first Start with the vision model takes about 0.05 s longer** (1454 ms against 1403 ms), because
  ONNX Runtime is loaded then and no longer when the app starts. Later Starts are the same. The lines
  "Model ready after" and "Memory the model added" in the full table are higher for the same reason.
- **At 7680 x 2160 with the vision model, memory is 14 MB higher** (542 MB against 528 MB going both ways).
  The cause was not looked for.
- **With the vision model it uses a little more of the processor at the larger sizes** (184% of one core
  against 166% at 3840 x 2160), while making more of the looks it was asked for.
- **At 2560 x 1440 going both ways, the gain (17 ms) is not much more than the difference between two runs
  of the same code (12 ms).** Read that row as "no slower".

**What the numbers also show**

- With the vision model, this machine made all 5 looks a second only at 1920 x 1080. Going both ways it made
  4.7 at 2560 x 1440, 4.5 at 3840 x 2160 and 2.4 at 7680 x 2160. A desktop processor is several times
  quicker; how many it makes on yours is what **Measure speed** tells you.
- The time the operating system needs to capture the screen is not in any of these numbers, and neither is
  a game using the processor at the same time.

The full table, with every size and every way of spotting a bite, is in
[performance-results.md](performance-results.md). How to read it and how to repeat it is in
[How fast it is](performance.md). The complete measurements are in `docs/results/speed-2.0.0.json` and
`speed-2.1.0.json`; `python tools/benchmark.py --compare` with those two files prints the table again.

## 4. Bite spotting, before and after

Measured with `tools/evaluate.py` on made-up scenes: a moving lake built from the one real screenshot, and the
app's pretend game. **None of this is a measurement of the real game.**

Spotting by movement, 660 casts in 44 situations (510 with a bite, 150 without):

| | 2.0.0 | 2.1.0 |
|---|---|---|
| Bites spotted | 446 of 510 (87%, range 84 to 90) | 493 of 510 (97%, range 95 to 98) |
| False alarms | 0 in 660 casts | 0 in 660 casts |
| 32:9 picture (5120 x 1440 and 7680 x 2160) | 0 of 15 each | 15 of 15 each |
| 21:9 picture (3440 x 1440) | 13 of 15 | 15 of 15 |
| Night | 0 of 15 | 15 of 15 |
| Dusk, fog, washed-out capture: how late (median) | 0.69, 0.68, 0.37 s | 0.19, 0.20, 0.17 s |
| A bite 2.0 s after the cast | 0 of 15 | 0 of 15 |
| An old bobber right beside the new one | 13 of 15 | 13 of 15 |

38 of the 47 rows of the comparison are exactly the same before and after, down to how late each bite was
spotted. The changed rows are the ones the two corrections were aimed at, so they prove less than they seem
to: a fix always looks good on the cases that showed the fault. What the run does show is that nothing else
got worse and that there is still no false alarm.

With the setting the app starts with, movement and look together, on the shorter list (164 casts in 41
situations, 4 casts each, so the ranges are wide):

| | Before the change | After |
|---|---|---|
| Bites spotted | 124 of 132 | 132 of 132 |
| False alarms | 12 in 164 casts | 0 in 164 casts |
| Where another angler's bite came first (12 casts) | Theirs clicked in all 12 | Theirs left alone in all 12 |
| A bite 2.0 s after the cast | 4 of 4, by its look | 4 of 4, by its look |

38 of the 44 rows are exactly the same before and after. The 12 false alarms were also there with the code
of version 2.0.0. The hits "by its look" say little about the real game: the made-up lake's splash is
invented, and the model happens to answer to it.

The full tables, what each number means and how to repeat the runs are in
[Measuring how well it spots bites](evaluation.md). Both results files are in `docs/results/`.

## 5. What is still limited

**Spotting a bite**

- **A bite in the first two seconds after the cast is missed by movement** (defect 27). The watcher needs
  about that long to find the bobber and learn how it floats. With **Both ways**, the vision model can still
  spot such a bite by its look, where the model works for your version of the game.
- **A new bobber that lands right beside the last one, while that is still floating, can be missed**
  (defect 28). In ordinary fishing the last bobber is gone before the next cast.
- **Other people fishing in view.** With **Both ways** or **By movement**, a bite away from your own bobber
  is left alone once your bobber has been found. Not in the second or two before that. And if another
  bobber lands in the very moment yours does, the app can take theirs for yours; the white box on the page
  shows which one it has. **By its look** alone it cannot tell whose bite it is at all.
- **The trained vision model was made from one version of the game.** In earlier work on this project it
  often did not answer in Classic. Spotting by movement was added for that reason.
- **How well it works in the real game is not known.** There are no recordings of the real game with the
  bites marked. The tool to measure that is ready; the recordings have to be made by someone who plays.
- **HDR screens.** The three "HDR" scenes are curves applied to an ordinary picture. No capture of a real HDR
  screen was available.

**Speed**

- **The vision model runs on the processor only.** A graphics card is reported by the speed check but not
  used. See the roadmap.
- **With the vision model, the test machine made all 5 looks a second only at 1920 x 1080**: 4.5 at
  3840 x 2160 and 2.4 at 7680 x 2160, going both ways. That machine has four slow shared processors and is
  no guide to yours. **Measure speed** on the page tells you for your computer.
- **After a session with the vision model it holds about 20 MB more than 2.0.0 did**, on Linux. See part 3
  for the cause.

**The system it runs on**

- **A Mac needs macOS 15 or newer.** One of the pinned parts (OpenCV 5.1.0.95) is only published for
  macOS 15 and newer. An older Mac is told so before anything is downloaded. See part 7.
- **Python 3.11 to 3.14**, 64-bit. The tests ran on 3.13 only this time.

**By design**

- **It cannot see your bags, your catch or the fish.** It counts what it did, never what you got.
- **Short random waits around the click are inherited from the original** and were left exactly as they
  were. Nothing was added to make the app harder for the game to notice, and nothing reads the game's memory,
  its files or its network traffic.
- **Using a bot is against Blizzard's rules** and can get an account closed. The page and the README say so.

## 6. What could not be verified

| What | Why not | What would verify it |
|---|---|---|
| Anything on Windows 11 | The work was done on Linux and not published | Publishing runs the checks on Windows automatically |
| Anything on macOS, on an Apple chip or Intel | The same | The same |
| The two starters by double-click | Only a command line was available; the Windows starter was not run at all | A double-click on each system |
| One copy at a time, finding the copy that is already running, and stopping when the text window is closed, on Windows and macOS | These use different system calls on each system; only the Linux ones ran | The published checks, and closing the window once by hand |
| The report's facts about screens and windows on Windows | Written without a Windows machine | Saving one report and reading it |
| The real game, in any version | No game here, and the instructions for this review rule out touching a running one | A test cast, then a short session while you watch |
| A real 21:9 or 32:9 screen, and a real night in the game | Made-up pictures only | A test cast on such a screen |
| A real HDR capture | None was available | A recording with HDR on and one with it off, compared with `tools/evaluate.py` |
| A real language model (LM Studio, Ollama) | The assistant was tested against a stand-in that speaks the same protocol | **Test connection** on the page, then one question |
| A graphics card | None here; not used by the app | See the roadmap |
| The speed on your computer | The numbers here are from a small shared machine | **Measure speed** on the page, or `tools/benchmark.py` |
| Python 3.11, 3.12 and 3.14 | Only 3.13 was used here | The published checks cover 3.11 and 3.13 |
| A session of many hours | The longest run here was two minutes | `python tools/benchmark.py --sustained 3600` |

## 7. Decisions that are yours

1. **Publishing.** Nothing was pushed. Pushing the branch `review/2.1.0` to your fork starts the checks on
   Windows and macOS, which is the quickest way to close most of part 6. `master` is untouched either way.
2. **The Mac needs macOS 15.** This comes from keeping OpenCV at the one version the tests ran with. The other
   choice is an older OpenCV for Macs, which would run on older systems but is a version nothing here was
   tested with. It is one line in `requirements.in`; [Setting up](install.md) says how the pinned versions
   are changed.
3. **The default way of spotting a bite** stays **Both ways**, as it was. If the vision model does not answer
   in your version of the game, **By movement** is lighter and does not load the model at all.

## 8. Recommended roadmap

In the order they would help most:

1. **Publish, and let the Windows and macOS checks run.** Then remove the "not yet run on Windows or a Mac"
   notes from the changelog and the details page, or fix what the checks find.
2. **Record real fishing and mark the bites.** Twenty to thirty minutes gives 60 to 90 casts. That turns
   "tested on made-up scenes" into a measured number for your game, your screen and your settings, and it
   becomes the test set for every later change.
3. **Catch a bite in the first two seconds** by letting the watcher start judging sooner when the bobber is
   found quickly. Measure it on the "early bites" scenes first.
4. **A graphics card for the vision model, as an option.** On a fast desktop the processor is quick enough
   for five looks a second, so this matters most for very wide windows and for more looks a second. It needs
   a different build of ONNX Runtime on Windows and a machine with the card to test on.
5. **A smaller vision model** trained on the same pictures would be a few MB and several times faster.
6. **More training pictures** from other regions and versions of the game, so that spotting by look works
   in Classic.
7. **One download per system**, so that Python does not have to be installed first.
8. **Shrink each picture once** and share it between the model, the watcher, the report and the page.

## 9. Where everything is

| Asked for | Where |
|---|---|
| The updated source | The branch `review/2.1.0`, and the ZIP file that came with this review |
| The Windows starter | `Start on Windows.bat` |
| The macOS starter | `Start on Mac.command` |
| The README | `README.md` |
| Installation instructions | `docs/install.md` |
| Troubleshooting | `docs/help.md` |
| The changelog | `CHANGELOG.md` |
| The test results | In `docs/results/`: `tests.txt`, `page-check.txt`, `starter-check.txt`, `setup-check.txt`, `review-checks-2.0.0.txt`, `review-checks-2.1.0.txt` |
| Speed before and after | `docs/performance-results.md`, with `docs/results/speed-2.0.0.json` and `speed-2.1.0.json` |
| Bite spotting before and after | `docs/evaluation.md`, with `docs/results/scenarios-2.0.0.json` and `scenarios-2.1.0.json` |
| Defects found, defects corrected, limits, what was not verified, roadmap | This page |
| Version 2.0.0 as it was | The tag `backup/2.0.0-before-review` |
