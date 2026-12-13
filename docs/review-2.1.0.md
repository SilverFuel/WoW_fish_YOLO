# Review of version 2.0.0, and what version 2.1.0 does about it

This is the record of the review: what was found, what was changed, how each change was checked, and what is
still open. It is written to be read without the code.

## In short

- **Ten defects that had been reported were reproduced on 2.0.0 before anything was changed.** None of them
  can be reproduced on 2.1.0. `tools/review_checks.py` does both, on any copy of the project.
- **Twenty-five more were found during the review**, by reading the code, by trying things, by measuring,
  and, for the last two, by running the checks on Windows and macOS. All but two are corrected. The two that
  are left are limits of spotting a bite by movement, and they are written down below with their numbers.
- **Every correction is guarded by a test.** For the ten reported defects, the three faults in spotting a
  bite, the missed running copy and the slow start on a Mac, the same check was also run against the code as
  it was, and fails there.
- **The whole suite passes: 817 tests on Linux**, with 4 more skipped because they need Windows or macOS.
  On GitHub's machines: 818 on Windows, 820 on a Mac. Version 2.0.0 had 323.
- **It has now run on Windows and Mac build machines. It has still not run on a computer of your own, or in
  the game.** When you said to, the branch was pushed to your fork, and GitHub ran the tests, the starters
  and the desktop check on Windows, on a Mac with an Apple chip and on an Intel Mac. **The first run failed
  on both systems**, in six of its twelve parts. What it found is in part 1 and is corrected. The fifth run
  passed in all twelve. A sixth and a seventh run then failed in three tests that had passed on the same
  machines before. Each of them allowed a fixed length of time for something a busy machine did more
  slowly. Those three are corrected, and so are three more of the same kind, found here by running the
  tests on a machine slowed down on purpose and by reading them. The app was not at fault in any of the six.
  The eighth run, with those corrections, passed in all twelve. One run that passes does not prove that no
  such test is left. The state of the latest run is on the **Actions** page of the branch on GitHub.
- **The branch `review/2.1.0` is on your fork, and nothing else was published.** No pull request was opened,
  and `master` is untouched. After the first push, each correction below was pushed to the same branch, so
  that the Windows and macOS checks could run on it. Version 2.0.0 is kept as the tag
  `backup/2.0.0-before-review`, and it is what your fork still has on the branch `feature/cross-platform-app`.

## How it was checked

| Check | What it is | Result |
|---|---|---|
| The test suite (`tests/`) | Every part of the app against the pretend game and stand-ins | 817 passed, 4 skipped (they need Windows or macOS) |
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

None of the checks above looked at a real screen, pressed a real key or touched a running game.

Then, on machines provided by GitHub ([this run](https://github.com/SilverFuel/WoW_fish_YOLO/actions/runs/49147084311), the eighth; only these documents were changed after it):

| Check | Where | Result |
|---|---|---|
| The test suite | Windows Server 2025, with Python 3.11 and with 3.13 | 818 passed, 3 skipped, both times |
| The test suite | macOS 26 on an Apple chip, Python 3.13 | 820 passed, 1 skipped |
| The test suite | Linux, with Python 3.11 and with 3.13 | 817 passed, 4 skipped, both times |
| The starter (`tools/check_launcher.py`) | The Windows starter on Windows; the Mac starter on macOS 26 (Apple chip) and macOS 15 (Intel) | 22 of 22 on each of the three |
| The desktop check (`tools/desktop_probe.py`) | The same three | 18 of 18 on Windows, 20 of 20 on each Mac |
| The page in a real browser | Linux | Passed |

The desktop check is the one check that uses a real desktop: it opens a test window of its own on the build
machine, and runs the app's real code for finding a window, taking its picture, pressing a key and
right-clicking against it, including one whole cast with the real fishing loop. It still is not the game.
What these runs said, part by part, is in `docs/results/github-checks.txt`.

## 1. Every defect that was found

"Measured" means a tool counted it on 2.0.0 and again on 2.1.0. "Review" means it was found by reading the
code or trying the app during the review, and is now covered by a test. "Windows and macOS checks" means it
showed when the automatic checks first ran on GitHub's Windows and Mac machines.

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
| 31 | The page could take 35 seconds longer to come up than it had to, at every start. Python's own page server asks the system for the computer's name when it starts, and the page never uses it | Windows and macOS checks. Measured with `tools/start_timing.py` on 2.1.0 before the correction: 35.0 s on both Mac build machines, every time, and 5 ms on the Windows one. 2.0.0 uses the same page server; it was not timed there. A Mac of your own was not measured | Corrected: it is not asked. A whole start on those two Macs now takes 0.2 to 0.5 s and 0.5 to 0.7 s |
| 32 | What the app says was held back when it was not said to a window. Sent to a file or to another program, "WoW Fish YOLO is running" only showed when the app ended, or not at all | Windows and macOS checks: the starter check on Windows read the file while the app ran. Then tried on 2.0.0: the file was still empty after the app had been ended | Corrected: every line shows as it is said |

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

### What the first run on Windows and macOS found

Everything up to here was done on Linux. When the branch was pushed, GitHub ran the checks on Windows and
macOS for the first time, and six of the twelve parts failed. None of this had shown on Linux. It took five
runs to get from six failures to none: three, then one, then one, then none. Then the tests themselves
turned out to be the weak point. A sixth run, of the same code with only these documents changed, failed in
one test on the Mac. A seventh failed in two others, one on Windows and one on the Mac. All three had passed
on the same machines before. They are the last three in the list of tests below. What was done so that the
next one is not found the same way comes after that list. The eighth run passed in all twelve parts.

Two of the findings were in 2.0.0 as well and are numbered above: the 35 seconds (31) and the lines that
were held back (32). The rest were faults in the new work:

- **A second start gave up on a first copy that was still starting.** The one-copy lock is new in 2.1.0. A
  second start waited 15 seconds for the first copy's page and then said that copy was "in a text window
  without a page". That was not true, and on the Mac machines the first copy needed 35 seconds (defect 31).
  A second start now waits for as long as the first is starting, up to two minutes. If the first copy ends,
  the second takes its place. If the page never comes, it says that the app is still starting in another
  window. A copy in the text window writes down that it has no page, so that case is still answered at once.
- **A report kept the home folder when it was written with the other kind of slash.** Taking names out of
  a report is new in 2.1.0. On Windows the same folder is written `C:\Users\you` by one program and
  `C:/Users/you` by another. The name itself was taken out either way; the folder only in the first spelling.
- **The warning that the stop key cannot be read could be on the bar a moment before it was in the log.**
  A test on Windows looked in between the two. The log line is now written first.
- **The speed check blamed the app for the machine's timing, and the first explanation for it was wrong.**
  On the Mac machines the speed check dropped between a sixth and a third of its looks, although a look by
  movement took about 20 ms or less there. This was first taken for the cost of starting the system's `ps` once a
  second to read the memory in use, which is how a Mac was asked. That was replaced by asking macOS
  directly, which is right in itself, because no other program is started for it any more. The looks were
  still dropped. Measuring the waits showed the cause: after each wait between two looks, the machine woke
  the program 24 to 45 ms late, depending on the machine and the run. The speed check now measures that and
  says which of the two it was, instead of advising a smaller watch area. The fishing loop waits the same
  way, so this is also a limit of the app: see part 5.
- **A system dialog on the Mac's screen, once.** In the one run where the timing tool asked the system for
  the computer's name just before the desktop check, a window of macOS's own (260 x 250, from its
  notification service) was on the screen, covered part of the test window, and the desktop check failed on
  its picture. In the runs before and after, where nothing asked that question, there was no such window.
  What the dialog said cannot be read from a build machine. So this is a likely connection and not a proven
  one, and one more reason the question is no longer asked.

**Six tests failed on those machines and were wrong, not the app.** Each tested something beside the thing
it was named for, and that showed on a different machine:

- The endurance test expected the system's count of threads to be exactly the same before and after.
  Windows ended one of its own threads during the run. It now expects that the app has started no thread of
  its own that is still there, and that the system's count has not climbed.
  The same test also expected at most two looks to be dropped, whatever the cause. It now expects no look
  to run over its time, and no looks missing but the ones the computer took by waking the program late. On
  a machine that keeps time that is the same check as before. On one that does not, it asks less than before.
- The test that two sessions do not share pictures compared how many pictures and clicks each one had. On
  the slowest Windows machine one pretend cast saw no bite and ran its full length, which made the counts
  differ. It now looks for the first session's pictures among the second's, which is the defect itself. Why
  that pretend cast saw no bite there was not found out.
- The test that Quit still works when the page has gone hung up in a way that makes Windows throw the request
  away before the app has read it. For this one case it now hangs up the ordinary way. The abrupt way is
  still used by the tests it was written for.
- The test that a short tap of the stop key during start-up is enough held the key for 0.12 seconds. In one
  of six runs, the Mac machine did not let the part of the app that listens for the keys run for that long,
  and the tap was missed. The test now holds the key until the app has looked at it twice, and lets go long
  before loading ends, which tests what it is named for: a tap that was seen is not forgotten. With the old
  defect put back in either of two ways (the keys listened for only after loading; a stop asked during
  loading forgotten), the corrected test fails, as it should. Because this is the stop key, it was also
  checked whether loading the real vision model can hold the listener up in the same way on any computer.
  Measured here three times: the longest gap between two looks at the keys was 50 ms while the model loaded,
  where 30 ms is usual. See part 5 for what follows from reading the keys this way.
- The test that erasing the history during a session keeps the session going looked for the picture of the
  next click at the moment that click was counted. The app counts a click first and stores its picture a
  few thousandths of a second later. On Windows the test looked in between. It now waits for the picture.
  Tried here: with the storing made slow, the test as it was fails and the corrected one passes; and the
  corrected one fails if nothing is kept after an erase, or if the erase stops the session.
- The test that a test cast which loses the front does not cast again took the game from the front for 0.6
  seconds and expected the app to notice. The app asks whether the game is in front before and after each
  look, so a loss that begins and ends within one look is not seen. That was reproduced here by making one
  look last 1.1 seconds or more: the test then fails just as it did on the Mac machine, with the cast going
  on to its bite and the fishing key pressed once. That a look took that long on the Mac machine in that run
  was not measured; a look by the vision model takes about half a second there. The test now keeps the game
  from the front until the app has noticed, and then checks what it is named for, that the fishing key is
  not pressed a second time. With the old behaviour put back, where an interrupted test cast is cast again,
  it fails. Part 5 has the limit this shows.

One more test, written during this very work for the late waking, expected the test machine to keep time.
The Mac machine did not, and measured 99.8 ms where the test allowed 80. It now expects at least what it
adds itself.

**After the seventh run the tests were put under load here, instead of waiting for GitHub to find the next
one.** The last three failures have one thing in common: a test allowed a fixed length of time for
something the app does beside its main work, and a busy machine took longer. Two things were done about it.

- The whole suite was run on a machine slowed down on purpose: held to two of its processor cores, and those
  shared with busy programs. Shared with two, 816 of the 817 tests passed. The one that failed was of the
  same kind: the test that processor time goes up with work did 0.2 seconds of work by the clock, which on
  the shared machine came to just under 0.1 seconds of processor time. It now works until the processor
  time shows. After that, shared with four busy programs, which left the tests about a quarter of one core,
  all 817 passed. Both runs are in `docs/results/slowed-machine.txt`. A slowed Linux machine is not one of
  GitHub's Windows or Mac machines, so this does not prove that no such test is left.
- Every fixed wait in the tests was read. Two more made the same kind of assumption and were corrected
  before they failed anywhere. The test of the pause key waited half a second for the app to see the key
  come up; it now counts how often the app has asked about the key. The test that the time limit counts
  from the moment Start was pressed allowed 0.3 seconds for Start to answer; it now checks that the moment
  was taken before Start answered, which is the thing itself.

Each of these corrected tests was run with its defect put back, and fails then. None of them needed a
change to the app.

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
| 31 | `tests/test_server.py`: the page comes up without asking the system for the name of this computer. It fails on the code as it was. `tools/start_timing.py` for the time |
| 32 | `tests/test_bot.py`: what it says shows at once even when it is not said to a window. Tried by hand on the code as it was, and on 2.0.0: the file stayed empty while the app ran |

The faults in the new work that the Windows and macOS checks found are guarded as well: a second start that
waits, finds the page without a written address, does not wait for ever, and takes over (`tests/test_bot.py`,
five tests); the home folder in either spelling (`tests/test_report.py`); a Mac asked directly for memory and
threads (`tests/test_resources.py`, three tests, one of which runs only on a Mac); late waking measured and
said in words (`tests/test_benchmark.py`, two tests).

Defect 30 is worth a word, because it shows why a test that fails only now and then is not waved through.
The last complete run before hand-over had one failure, in a test that had passed in every run before. The
cause was in the app, not in the test: the search for a running copy stopped at the first port that did not
answer, while the page itself moves past any port it cannot have. The two disagree when a port is held by
something that does not listen on it, such as a connection going out. In 2.1.0 the one-copy lock would have
refused the second copy all the same, but the search is now right by itself. The test was left as it was.

No test was deleted: all 246 test functions of 2.0.0 are still there under the same names. Where a test
checked something that was itself the defect (the count that was called "caught", for example), what it
expects was changed to the corrected behaviour. Nine tests were corrected after the runs on Windows and
macOS without the app being at fault; part 1 says how and why for each. One of them, the endurance test, now
asks less than before on a computer that wakes programs late, and the same as before on any other. Two no
longer put a number of seconds on something: how short a tap of the stop key may be, and how short a loss of
the front is still noticed. Part 5 says what those are instead. No other test was loosened.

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
  The comparison with 2.0.0 was not made on Windows or macOS.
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

**On GitHub's Windows and Mac machines**

One quick run on each (`tools/benchmark.py --quick`: a 1920 x 1080 window, five seconds), version 2.1.0 only.
These are shared machines too, and one short run is a rough number.

| | Windows (4 processors) | Mac, Apple chip (3 processors) | Mac, Intel (4 processors) |
|---|---|---|---|
| One look by movement | 10 ms | 21 ms | 8.6 ms |
| One look both ways | 271 ms | 462 ms | 643 ms |
| Looks a second made by movement, of 5 asked for | 5 | 4.04 | 4.42 |
| Woken late after each wait | too little to cost a look | 45 ms | 24 ms |
| Memory after the run both ways | 213 MB | 344 MB | 220 MB |
| A start, from nothing to the page, with the pretend game | 0.3 to 0.4 s | 0.3 to 0.7 s | 0.4 to 0.5 s |

These are from the eighth run, the one in `docs/results/github-checks.txt`. By movement the Windows machine
made all five looks a second. Both Macs did not, though a look took them 21 ms and 8.6 ms: they woke the
program late after each wait. With the vision model none of the three made five looks a second in this run.
These numbers move a good deal from run to run on such machines. In earlier runs of the same check a look
both ways took the Windows machine 147 ms and 296 ms, the Mac with an Apple chip 624 ms and the Intel Mac
523 ms; at 147 ms the Windows machine did make all five. In one earlier run a start on Windows took 1.8 s.
It was one of two starts made at the same moment, and it waited a second and a half for an answer from the
port the other one was just trying. Whether a computer of your own is like any of this was not measured.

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
- **On a computer that wakes programs late, it looks less often than you asked for.** The fishing loop waits
  out the rest of each look's share of a second, and does not hurry afterwards to catch up. GitHub's Mac
  machines woke it 24 ms to 45 ms late after each wait, which gave 4.04 to 4.42 looks a
  second where 5 were asked for. Those are shared, virtual machines. A Mac of your own was not measured;
  **Measure speed** on the page now says so when your computer does this and it costs looks.

**The system it runs on**

- **A Mac needs macOS 15 or newer.** One of the pinned parts (OpenCV 5.1.0.95) is only published for
  macOS 15 and newer. An older Mac is told so before anything is downloaded. See part 7.
- **Python 3.11 to 3.14**, 64-bit. The tests ran on 3.11 and 3.13.

**By design**

- **The pause and stop keys are read by looking at them about 33 times a second.** No keyboard hook is
  used. A tap that begins and ends between two looks is not seen. On a computer that keeps time that gap is
  0.03 seconds, shorter than a key can be tapped. On one of GitHub's Mac machines the gap was once longer
  than 0.12 seconds, and a tap of that length was missed. If a tap of `F9` does nothing, hold it a moment
  longer. The **Stop** button on the page does not depend on any of this.
- **Whether the game is in front is asked before and after each look, and again right before every key
  press and click.** If another window comes to the front and goes again within a single look, the app
  does not notice, and the cast carries on. Nothing is pressed or clicked in that time. A look takes between
  a hundredth of a second and about 0.6 seconds, depending on how bites are spotted and on the computer
  (part 3).
- **It cannot see your bags, your catch or the fish.** It counts what it did, never what you got.
- **Short random waits around the click are inherited from the original** and were left exactly as they
  were. Nothing was added to make the app harder for the game to notice, and nothing reads the game's memory,
  its files or its network traffic.
- **Using a bot is against Blizzard's rules** and can get an account closed. The page and the README say so.

## 6. What could not be verified

| What | Why not | What would verify it |
|---|---|---|
| Windows 11 itself, and your PC | GitHub's Windows machine runs Windows Server 2025. It is close to Windows 11, and it is not your computer | Starting it on your PC |
| Your Mac | GitHub's Macs ran macOS 26 on an Apple chip and macOS 15 on Intel, as shared virtual machines | Starting it on your Mac |
| The two starters by double-click | The checks run the starter files from a command line, on all three systems | A double-click on each system |
| Stopping when the text window is closed, on Windows | It is written for Windows, but no check closes a real text window. Ending when the system asks was checked on Linux and on a Mac | Closing the window once by hand while it fishes in the pretend game |
| The report's facts about screens and windows on your PC | The desktop check prints them on GitHub's Windows machine, which has one small screen. Two 4K screens with scaling are another matter | Saving one report on your PC and reading it |
| Whether your own computer wakes the app late between looks | Measured on build machines only | **Measure speed** on the page says so when it costs looks |
| The real game, in any version | No game here, and the instructions for this review rule out touching a running one | A test cast, then a short session while you watch |
| A real 21:9 or 32:9 screen, and a real night in the game | Made-up pictures only | A test cast on such a screen |
| A real HDR capture | None was available | A recording with HDR on and one with it off, compared with `tools/evaluate.py` |
| A real language model (LM Studio, Ollama) | The assistant was tested against a stand-in that speaks the same protocol | **Test connection** on the page, then one question |
| A graphics card | None here; not used by the app | See the roadmap |
| The speed on your computer | The numbers here are from a small shared machine | **Measure speed** on the page, or `tools/benchmark.py` |
| Python 3.12 and 3.14 | The checks ran with 3.11 and 3.13 | Running the tests with them |
| A session of many hours | The longest run here was two minutes | `python tools/benchmark.py --sustained 3600` |

## 7. Decisions that are yours

1. **A pull request, or merging.** The branch `review/2.1.0` is on your fork and its checks pass. Nothing
   was opened or merged, and `master` and `feature/cross-platform-app` are as they were. Whether 2.1.0
   replaces what is there, and when, is yours to say.
2. **The Mac needs macOS 15.** This comes from keeping OpenCV at the one version the tests ran with. The other
   choice is an older OpenCV for Macs, which would run on older systems but is a version nothing here was
   tested with. It is one line in `requirements.in`; [Setting up](install.md) says how the pinned versions
   are changed.
3. **The default way of spotting a bite** stays **Both ways**, as it was. If the vision model does not answer
   in your version of the game, **By movement** is lighter and does not load the model at all.

## 8. Recommended roadmap

In the order they would help most:

1. **Start it on your own PC and your own Mac.** A double-click on each starter, the three set-up steps on
   the page, a test cast, then a short session while you watch. On Windows, close the text window once while
   it fishes in the pretend game. That closes most of what is left in part 6.
2. **Record real fishing and mark the bites.** Twenty to thirty minutes gives 60 to 90 casts. That turns
   "tested on made-up scenes" into a measured number for your game, your screen and your settings, and it
   becomes the test set for every later change.
3. **Catch a bite in the first two seconds** by letting the watcher start judging sooner when the bobber is
   found quickly. Measure it on the "early bites" scenes first.
4. **A graphics card for the vision model, as an option.** On a fast desktop the processor is probably quick
   enough for five looks a second (not measured here), so this matters most for very wide windows and for
   more looks a second. It needs
   a different build of ONNX Runtime on Windows and a machine with the card to test on.
5. **A smaller vision model** trained on the same pictures would be a few MB and several times faster.
6. **More training pictures** from other regions and versions of the game, so that spotting by look works
   in Classic.
7. **One download per system**, so that Python does not have to be installed first.
8. **Shrink each picture once** and share it between the model, the watcher, the report and the page.
9. **Keep to the asked number of looks on a computer that wakes programs late**, by pacing against the clock
   instead of waiting out a fixed rest. Only worth doing if **Measure speed** shows it on a real computer.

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
| The test results | In `docs/results/`: `tests.txt`, `page-check.txt`, `starter-check.txt`, `setup-check.txt`, `review-checks-2.0.0.txt`, `review-checks-2.1.0.txt`, `slowed-machine.txt`, and `github-checks.txt` for the runs on Windows and macOS |
| Speed before and after | `docs/performance-results.md`, with `docs/results/speed-2.0.0.json` and `speed-2.1.0.json` |
| Bite spotting before and after | `docs/evaluation.md`, with `docs/results/scenarios-2.0.0.json` and `scenarios-2.1.0.json` |
| Defects found, defects corrected, limits, what was not verified, roadmap | This page |
| Version 2.0.0 as it was | The tag `backup/2.0.0-before-review` |
