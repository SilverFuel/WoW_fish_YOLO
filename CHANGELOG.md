# What changed

## 2.1.0

A review of version 2.0.0 for reliability, privacy and honesty about what the app knows. Ten defects were
reproduced before anything was changed, with `tools/review_checks.py`, which you can run yourself. None of
them can be reproduced in this version.

**Run on Windows and Mac build machines; not yet on a computer of your own, and not in the game.** This
version was prepared on Linux against the pretend game and stand-ins. GitHub's Windows and Mac machines then
ran the tests, the starters, and the real window, capture, key and click code against a test window. Their
first run failed on both systems. What it found is corrected and listed under
[Found on Windows and macOS](#found-on-windows-and-macos) below.
See [Details](docs/details.md#what-has-and-has-not-been-tested).

### Fixed: stopping

- **The stop key was ignored while it was starting up.** `F9` pressed while the model and the controls were
  loading did nothing, and a cast followed. The keys are now listened for before anything is loaded, and a
  stop asked for at any moment is kept until it is acted on.
- **Input could follow a stop.** Every key press and click now goes through one gate that checks for a stop
  first. A stop waits, for up to a second, for a key press that is already under way.
- **A stop key that cannot be read was silent.** The bar at the top now says so and points at the Stop button.

### Fixed: time limits

- **The time limit was only looked at between casts.** With a one-minute limit, a click was still sent a
  second or two after the minute was up, and a session that was paused or waiting for the game ran on for
  ever. The limit is now one fixed moment, counted from when you press Start, and it is checked in every
  state and before every key press and click. **Paused time counts.**

### Fixed: the test cast

- **A test cast could cast twice.** If the game lost the front during the one cast, it cast again. A test
  cast now presses the fishing key once at most. Its result is one of: clicked, no bite seen, interrupted
  (with the reason), or stopped. It never tries again by itself.

### Fixed: privacy

- **A picture was taken although the game was not in front**, and it went into the report. A picture is now
  only taken while the game is checked to be the window in front, and checked again right after; a picture
  that fails either check is thrown away without being shown or kept.
- **Reports always included pictures.** A report is now text only unless you tick **Also include pictures of
  my game**. The report window shows the text before it is saved.
- **Reports named you.** The text of a report now leaves out your user name, your computer's name and your
  home folder, and the titles of other windows.
- **Two sessions were mixed in one report.** Every session has its own identifier, and a report covers one
  session. A picture left from an earlier session is cleared when a new one starts.
- **New:** Erase diagnostic history, under Diagnostics.

### Fixed: what the numbers say

- **"Caught" counted clicks.** The app cannot see whether a fish was caught, so it no longer says so. It
  counts casts, clicks on the bobber, casts with no bite seen, and interrupted casts. The setting "Stop after
  this many catches" is now "Stop after this many clicks on the bobber"; your saved value is carried over.
- **A bite spotted by movement was shown as "0% sure".** Each click now says how it was spotted: by its look,
  with the vision model's score, or by movement, as so many times what a bite takes. Neither is presented as
  a chance of being right.
- **Practice did not say that it goes by look only.** It does now, on the page and in the documents.

### Fixed: spotting a bite

All three were found by measuring on made-up scenes with the new `tools/evaluate.py`. None has been tried in
the real game.

- **With both ways together, another angler's bite was clicked as if it were yours**, in every cast where
  theirs came first (12 of 12). Once your own bobber has been found, a bite anywhere else is now left alone,
  and the activity list says so. All 12 are left alone now, and the other scenes give the same results as
  before. By its look alone it still cannot tell whose bite it is.
- **On a screen wider than 16:9 the bobber was lost.** In a 32:9 picture no bite was spotted in 15 casts, and
  in a 21:9 picture 13 of 15. All 15 are spotted now, at both shapes.
- **At night no bite was spotted** (0 of 15). All 15 are spotted now. At dusk, in fog and with a washed-out
  capture every bite was spotted before as well, but later: a median of 0.37 to 0.69 s after the bite, against
  0.17 to 0.20 s now.
- Over the whole list of scenes: 446 of 510 bites spotted before, 493 after, and no false alarm in 660 casts
  either time. The other scenes give exactly the same results as before. The numbers and how to repeat them
  are in [Measuring how well it spots bites](docs/evaluation.md#what-version-210-changed-in-the-watcher-measured).

### Faster and lighter

- **The vision model is only loaded when a session first needs it**, and is then kept for the next session
  that does. Spotting bites by movement alone no longer loads it, or ONNX Runtime, at all: the whole app
  then held 62 MB after five sessions where 2.0.0 held 294 MB.
- **Turning a captured screen into a picture is about 60 times faster** up to 3840 x 2160, and about 20
  times at 7680 x 2160, with the identical result. At 3840 x 2160 that was 42 ms of every look and is now
  under 1 ms.
- **One look by movement takes 7.8 ms instead of 17.3 ms** at 1920 x 1080, and 25.3 ms instead of 68.3 ms
  at 3840 x 2160. With the vision model a look is 6% to 24% quicker; the model's own work is most of such a
  look and did not change.
- The small pictures kept for a report and drawn for the page are made faster.
- **Not better:** after a session with the vision model the app holds about 20 MB more than 2.0.0 did on
  Linux (314 MB against 294 MB), and the first Start with the model takes about 0.05 s longer, because ONNX
  Runtime is now loaded when it is first needed and no longer at start-up.
- These numbers are from a small shared Linux machine and say what changed, not how fast your computer is.
- **New:** Measure speed, under Performance, and `tools/benchmark.py`: what one look costs on your computer,
  measured on made-up pictures without the game. See [How fast it is](docs/performance.md), with the
  before-and-after table in [performance-results.md](docs/performance-results.md).

### The page

- A new dark page that shows at a glance: the status, the game, the mode, how bites are spotted, the session
  time and time left, and the four counts. Start, Practice, Pause and Stop stay in view, with the stop key.
- Settings in six sections: General, Detection, Performance, Session limits, Diagnostics, AI assistant.
- Changes are collected and saved together, or not at all. Unsaved changes are listed. A value out of range
  is marked where you typed it.
- Profiles, export and import, restore defaults, and undo the last save.
- Closing the browser no longer stops or disturbs a session. The keys and the limits keep working.

### The assistant

- It cannot change the stop key, the pause key, the mouse safeguard or its own settings, and it cannot switch
  a limit off.
- Nothing is sent to another computer until you allow that address. The page shows whether the assistant is
  on this computer or another one, and **See what is shared** shows the exact text.
- It is never sent a picture. Activity lines have your names taken out before they are sent.
- Its suggestions are checked like your own typing, and applied only when you press the button.

### Setting up

- **Every part is installed at one exact, tested version.** Before, each start could bring newer versions
  of everything.
- **An update is built beside the set-up you have** and only takes its place once it has passed a check.
  If it fails, the old set-up is kept and used.
- The starters refuse, before downloading, a Python that is too old or 32-bit, and a Mac older than macOS 15.
- **Only one copy runs at a time.** A second start opens the page of the first.
- **A second start could miss the copy that was already running** when the port next to the usual one was
  held by something that was not listening on it. It now looks past such a port, as the page itself does.
- Closing the text window, logging off or shutting down stops fishing first.
- `bot.py --check` checks a set-up without starting anything.
- `tools/start_timing.py` shows how long each part of starting takes on your computer.
- **The settings file has a version.** A file from 2.0 is brought up to date and the original is kept beside
  it. A file that cannot be used is put aside, never deleted.

### Found on Windows and macOS

Found when the automatic checks first ran on GitHub's Windows and Mac machines. None of it showed on Linux.

- **The page could take 35 seconds longer to come up than it had to**, at every start. Python's own page
  server asks the system for the computer's name when it starts, and on both Mac build machines that question
  took 35 seconds (5 ms on the Windows one). The page never uses the name, so it is no longer asked. A start
  on those Macs now takes under a second. 2.0.0 used the same page server.
- **A second start gave up on a first copy that was still starting.** It waited 15 seconds for that copy's
  page and then said the copy was "in a text window without a page", which was not true. It now waits for as
  long as the first copy is starting, up to two minutes, takes its place if that copy ends, and says that it
  is still starting if the page never comes.
- **What the app says is shown line by line**, also when it is sent to a file or to another program. Before,
  "WoW Fish YOLO is running" only showed there when the app ended. This was in 2.0.0 as well.
- **A report kept the home folder when it was written with the other kind of slash**, which happens on
  Windows (`C:/Users/you`). Your name itself was already taken out; now the folder is too.
- **The warning that the pause and stop keys cannot be read** is in the log from the same moment it is on
  the bar at the top. The log line could be a moment behind.
- **The speed check tells looks that ran long from waits that ran long.** A computer can wake a program late
  after each wait between two looks. On the Mac build machines that cost one look in five, and the speed
  check blamed the looks and advised a smaller watch area. It now measures how late it is woken and says so.
- On a Mac, memory and the number of threads are asked of macOS directly. No other program is started for it.

### Measuring

- **New:** `tools/evaluate.py` measures how well bites are spotted, away from the game: on recorded videos,
  your own screenshots, labelled pictures and repeatable made-up scenes. See
  [Measuring how well it spots bites](docs/evaluation.md).
- `tools/review_checks.py` tries to reproduce the ten defects above against any copy of the project.
- The whole record of the review, with every result, what is still limited and what could not be
  verified, is in [docs/review-2.1.0.md](docs/review-2.1.0.md).

### Removed

- **The junk-deleting macro** is gone from the documents. It was never tested in the game, and it deletes
  items for good.

### Needs a newer system than before

- On a Mac, macOS 15 or newer. One of the pinned parts is not made for older ones. A set-up you already have
  keeps working.

## 2.0.0

The version this review started from: Windows and Mac, a page in the browser, the ONNX model, safeguards,
guided set-up, and spotting a bite by movement as well as by its look.
