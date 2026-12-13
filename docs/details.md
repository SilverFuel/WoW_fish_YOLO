# Details

For the curious. You do not need any of this to use it.

## How it works

It looks at a picture of the game window a few times a second. When it spots a bite it right-clicks the
bobber, and the game's Auto Loot does the rest. Then it casts again with your fishing key.

It spots a bite in two ways, and acts on whichever comes first. Once the bobber has been found by its
movement, a splash that the vision model sees anywhere else is not clicked: it is somebody else's.

- **By its look.** A small vision model recognises the spray. The original author trained it on 2800
  screenshots from the Cataclysm version of the game, in first-person view with the interface hidden, which is
  why the page asks you to set the game up that way. In versions where the water looks different, such as
  Classic, it often does not recognise a bite.
- **By movement.** It takes a few pictures of the water just before the cast. After the cast, the bobber is the
  one thing that was not there before and stays, so that is how it is found; colour helps to tell it from
  ripples. Then it watches that one spot. Floating, a bobber hardly moves; a bite is a short, strong burst of
  movement there and nowhere else. A bobber that vanishes instead was pulled in, and the cast is over. None
  of this depends on what a bobber or a splash looks like.

The page is served by the bot itself, on your own computer only (`127.0.0.1`). Nothing is sent to the internet.

## Without the page

Use the Python that the starter set up, in place of `python` below: `.venv\Scripts\python` on Windows,
`.venv/bin/python` on a Mac.

```
python bot.py --console --fishing-key f       fish from the text window; CTRL+C stops
python bot.py --console --practice            only watch
python bot.py --demo                          the page with a pretend game
python bot.py --help                          everything else
```

The pretend game presses nothing, clicks nothing and does not look at your screen. Its "splash" is a made-up
picture that triggers the model, not a real screenshot.

## How light it is

It uses ONNX Runtime instead of PyTorch, and looks five times a second instead of as fast as it can. Measured on
a 4-core Linux machine against the original version:

| | Original | This fork |
|---|---|---|
| Memory | about 1025 MB | about 300 MB |
| Processor while waiting for a bite | about 3.0 cores | about 1.3 cores (whole game), 0.9 (the middle), 0.5 (a small middle) |
| Loading the model | 8 s | 0.3 s |
| Install size | 1.8 GB (per the original README) | about 320 MB |
| Model file | 99 MB | 50 MB |

That machine has a slow server processor; a desktop does each look faster. The comparison was made when
the fork was new, and the original was not measured again since.

Version 2.1.0 was measured against 2.0.0 on a machine of the same kind. At 1920 x 1080 it holds about
315 MB with the vision model, as before, and about 100 MB spotting by movement alone, where 2.0.0 held
about 117 MB. A 3840 x 2160 game window adds about 90 to 110 MB to either. One look by movement takes
7.8 ms instead of 17.3 ms. The whole table is in [performance-results.md](performance-results.md).

The vision model is only loaded when a session first spots bites by their look, and is then kept for the
next session that does. Spotting by movement alone never loads it, and lets go of it if an earlier session
had. (Letting go of it after every session was tried and measured: it made every later Start slower and
left the app holding more memory after a dozen sessions, not less.)
It runs on the processor: the app asks ONNX Runtime for `CPUExecutionProvider` and nothing else. A graphics
card is not used. **Measure speed**, under **Settings**, **Performance**, says what one look costs on your
computer and which ways of running the model your copy of ONNX Runtime offers.

What one look costs at different window sizes, and how that was measured: [How fast it is](performance.md).

## The settings file

`%APPDATA%\WoWFishYOLO\settings.json` on Windows and `~/Library/Application Support/WoWFishYOLO/settings.json`
on a Mac. Beside it:

| File | What it is |
|---|---|
| `settings.json` | Your settings and your profiles. It says which version of the layout it is in (now 2). |
| `settings.backup.json` | The file as it was before your last save. **Undo the last save** puts it back. |
| `settings.v1.backup.json` | Your file from version 2.0, kept untouched when it was brought up to date. |
| `settings.unreadable-<date>.json` | A file that could not be used: damaged, or from a newer version. It is put aside, never deleted. |
| `running.lock` | Held while the app runs, so that only one copy does. |

A file from version 2.0 is brought up to date the first time this version reads it. Every choice is carried
over; "stop after this many catches" becomes "stop after this many clicks on the bobber", with the same
number. **Export** writes your settings to a file of your choosing, without your profiles; **Import** shows
what a file would change before anything is changed, and never takes over permission to send to another
computer.

## What has and has not been tested

### Version 2.1.0, as it stands

**Version 2.1.0 has run on Linux and on GitHub's Windows and Mac machines. It has not run on a computer of
your own, and not in the game.** The checks on Windows and macOS described below ran when the version was
published to GitHub. Their first run failed on both systems; what it found was corrected, and
[the review of this version](review-2.1.0.md) lists it, together with the three tests that still failed
now and then on those machines afterwards. What a build machine cannot show is still open: a
double-click on a starter, closing the text window on Windows while it fishes, your own screens, and the game.

What was run for 2.1.0, on Linux with Python 3.13:

- **The test suite**: every test in `tests/`, against the pretend game and stand-ins. The count, and the
  output of every check named here, are in [the review of this version](review-2.1.0.md) and in `docs/results/`.
- **The page** in a real browser against the pretend game (`tools/check_page.py`): about 140 checks.
- **The starter** from a command line with the pretend game (`tools/check_launcher.py`), including set-ups
  that fail, are cut off, or are started twice.
- **The review checks** (`tools/review_checks.py`): the ten defects found in 2.0.0 are reproduced on 2.0.0 and
  not on 2.1.0.

### Checked for every published change

On machines provided by GitHub. If any of these fails, the change is marked as failed:

- **The starter**, on Windows, a Mac with an Apple chip and an Intel Mac. `tools/check_launcher.py` runs the
  starter file from a command line with the pretend game: the one-time set-up, the page coming up, a second
  start finding the first, and Quit. With a pretend Python it also checks what the starter says when there is
  no Python, or only one that is too new.
- **How long starting takes and how fast it looks**, on the same three, with `tools/start_timing.py` and
  `tools/benchmark.py --quick`. These only report. They do not pass or fail.
- **The parts that touch your system**, on the same three. `tools/desktop_probe.py` runs the bot's own code
  against a test window: finding the window, bringing it to the front, taking its picture, seeing the splash,
  pressing a key and right-clicking, and a whole cast with the real fishing loop. It also checks that moving
  the mouse pauses it, and that the front is handed back to the window you were in. It gets one more try if it fails, because a shared machine's desktop is sometimes slow.
- **The page**, on Linux, with `tools/check_page.py`.
- **The test suite** on Windows, Mac and Linux, with Python 3.11 and 3.13.

Checked once, by hand: the ONNX model gives the same answers as the original PyTorch model (scores within
0.00002).

### Not tested

- **Spotting a bite by movement in the real game.** It was built and tested against a moving scene made from
  the one real screenshot (`fishbot/lake.py`): rippling water, a bobber that lands, bobs, dips and sprays, other
  anglers, a bobber pulled in with no fish. That movement is made up. Nobody has measured the real game's.
  `tools/evaluate.py` can measure it on your own recordings: see [Measuring how well it spots bites](evaluation.md).
- **The two changes to the movement watcher in 2.1.0**, for screens wider than 16:9 and for dark scenes. They
  were measured on the made-up scenes only (446 of 510 bites spotted before, 493 after, no false alarm either
  time). A real 21:9 or 32:9 screen and a real night in the game have not been tried.
- **Two cases the made-up scenes show it still misses**: a bite within about two seconds of the cast, and a
  new bobber that lands right beside the last one while that is still floating.
- **The game itself.** It cannot run on a build machine, so every check uses a test window or the pretend game.
  Do the three set-up steps on the page first, then a short run while you watch.
- **How accurate it is.** No labelled recordings of the real game come with this project, so there is no
  honest number for how many bites it spots or how often it is wrong. The evaluation tool measures that on
  recordings you make.
- **High dynamic range (HDR) screens.** A capture of an HDR screen can come out washed out or too bright. The
  evaluation tool can compare a recording made with HDR on against one made with it off; nobody has done so.
- **A graphics card.** The model runs on the processor. Running it on a graphics card is not built in.
- **Double-clicking a downloaded copy.** The checks run the starter from a command line. The warnings Windows
  and macOS show for downloaded files, and the browser opening by itself, are not covered.
- **Python 3.12 and 3.14.** The parts this needs are published for them, but the tests run on 3.11 and 3.13.
- **A real language model.** The assistant is tested against a stand-in that speaks the same language.
- **How accurate the smaller watch areas are**, because no real splash screenshots come with this repository.

Two things the Mac tests found are worth knowing. When a program presses a function key, macOS treats the next
letter as an `fn` shortcut, so function keys are not offered for fishing or the lure there. And in one early run
on an Apple Silicon Mac the splash scored 0.77 during the cast, just under the 0.80 needed, where it scored 0.90
moments before; later runs passed and the cause was not found.

## Running the checks yourself

With the Python that the starter set up (`.venv\Scripts\python` on Windows, `.venv/bin/python` on a Mac):

```
python bot.py --check                  is everything it needs installed and working?
python -m pip install pytest
python -m pytest tests                 the test suite; a few minutes
python tools/review_checks.py          the ten defects found in 2.0.0: none should be reproduced
python tools/check_launcher.py         the starter; works in a throwaway copy and downloads about 100 MB
python tools/check_page.py             the page; needs Node.js with Playwright
python tools/benchmark.py --quick      what one look costs on this computer
python tools/start_timing.py           how long each part of starting takes on this computer
python tools/evaluate.py --help        how well bites are spotted, on made-up scenes or your own recordings
```

None of these touches the game, your keyboard or your mouse, except the self-test described further down.

### Looking into a report

`python tools/replay_report.py report.zip` runs the detector again over the pictures in a report, and prints the
score it gave each one then and now. The report has to have been saved with **Also include pictures of my
game** ticked; a text-only report has nothing to look at again.

### The self-test for your own computer

`python tools/desktop_probe.py` names the part that is not working when it cannot see, press or click on your
system. Save your work first and leave the keyboard and mouse alone: for about half a minute it presses keys,
right-clicks, and opens and then closes Notepad (Windows) or TextEdit (Mac). If TextEdit is already open it
leaves it alone and skips that check.

## What is where

| Path | What it is |
|---|---|
| `Start on Windows.bat`, `Start on Mac.command` | The starters |
| `bot.py` | Where it begins |
| `fishbot/install.py`, `fishbot/selfcheck.py` | Setting up and updating, and the check a set-up has to pass |
| `fishbot/instance.py` | Makes sure only one copy runs |
| `fishbot/engine.py` | The fishing loop and its safeguards |
| `fishbot/detector.py`, `fishbot/motion.py`, `fishbot/vision.py` | Spotting a bite: by its look, by movement, and the two together |
| `fishbot/pictures.py` | Turning a captured screen into a picture, and shrinking pictures |
| `fishbot/platforms/` | The Windows, Mac and pretend-game parts |
| `fishbot/service.py`, `fishbot/server.py`, `fishbot/web/` | The page |
| `fishbot/settings.py` | Your settings, their file and its versions, profiles |
| `fishbot/report.py` | The report: what is kept for it, and taking names out |
| `fishbot/assistant.py` | The optional assistant |
| `fishbot/benchmark.py`, `fishbot/resources.py` | The speed check |
| `fishbot/evaluation.py`, `fishbot/lake.py` | Measuring how well bites are spotted, and the made-up fishing scene |
| `models/splash.onnx` | The vision model |
| `requirements.in`, `requirements.txt`, `requirements-setup.txt` | What it needs, each at one exact version |
| `tools/` | The checks described above, the self-test, and scripts that rebuild the model from the original `best.pt` |
| `docs/review-2.1.0.md` | What the review of 2.0.0 found, what was changed, and what is still open |
| `docs/results/` | The output of the checks, and the results files behind the before-and-after tables |

## What changed from the original

- It runs on Windows and Mac, from a page in your browser, with two starters you double-click.
- About a third of the memory, under a fifth of the install size and less than half the processor use.
- It no longer crashes after 333 casts.
- `F8` pauses and `F9` stops from inside the game. Before, the only way out was CTRL+C in the text window.
- It never presses keys or clicks in another program, and no longer pulls the game to the front on every cast.
- Maximized, windowed and moved game windows all work.
- It stops by itself when things go wrong, and shows you what it clicked. See [How it keeps you safe](safeguards.md).
- Your choices are checked and remembered between runs.
- An optional assistant that runs on your own computer.

What changed in each version since: [What changed](../CHANGELOG.md).

## Ideas for later

In the order they would help most:

1. **Real recordings.** A few minutes of recorded fishing in each version of the game, with the bites marked,
   would turn "tested against a made-up scene" into measured accuracy. The evaluation tool is ready for them.
2. **A run on Windows and a Mac for every release**, which only needs this version to be published.
3. **Catching a bite in the first two seconds after the cast** by movement, which is missed today.
4. **A graphics card for the model**, as an option. On a fast desktop the processor is quick enough for five
   looks a second; a graphics card would make more looks a second affordable at very wide windows.
5. **A smaller model** trained on the same data would be a few MB and several times faster.
6. **More training pictures** from other regions and game versions, so that spotting by look works in Classic.
7. **A single download per system**, so Python does not have to be installed first.
8. **Shrinking each picture once** and sharing it between the model, the movement watcher, the report and the
   page, which each shrink it for themselves today.
