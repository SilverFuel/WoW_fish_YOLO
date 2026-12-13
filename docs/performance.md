# How fast it is, and how to measure that

For the curious, and for anyone changing the code. You do not need any of this to fish.

The app looks at the game a few times a second. This page is about what one look costs on a computer, and how
to find out for yours without starting the game.

## The speed check

**The quick way, on the page:** open **Settings**, then **Performance**, and press **Measure speed**. It takes
up to half a minute, works with the fishing stopped, and tells you in a few plain sentences what one look
costs at your game window's size and whether your computer keeps up with the looks a second you have chosen.

**The thorough way, from a command window:** `tools/benchmark.py` measures the app's own code on made-up pictures. **Nothing is captured, pressed or
clicked**, and no game is needed. The pictures are the one real game screenshot that comes with the project
(`example.png`), enlarged to the size of the game window you ask about, with a little grain and ripple added so
that no two are the same. They go through the very code the app runs for every look.

Use the Python that the starter set up: `.venv\Scripts\python` on Windows, `.venv/bin/python` on a Mac.

```
python tools/benchmark.py --quick                              a first impression in about a minute
python tools/benchmark.py --size 3840x2160                     your own game window's size, all three ways of spotting a bite
python tools/benchmark.py --size 3840x2160 --mode movement     one way only: both, movement or look
python tools/benchmark.py                                      four sizes, three ways each; takes several minutes
python tools/benchmark.py --sustained 300                      one long run: do memory or threads grow?
python tools/benchmark.py --cycles 10                          start and stop the pretend game ten times: does anything pile up?
python tools/benchmark.py --out mine.json                      keep the numbers in a file
```

Other things you can set: `--scan-area center75` or `center50` (how much of the game is watched),
`--looks-per-second`, `--threads` (processor threads for the model), `--seconds` (how long each paced run
lasts) and `--rounds` (measure everything several times and take the middle value).

The sizes it measures unless told otherwise are 1920x1080, 2560x1440, 3840x2160 and 7680x2160.

## What it measures

Each of these is timed many times over, after a warm-up. The tables give the usual value (the median) and, for
a whole look, the time that 19 looks in 20 stay within.

| In the tables | What it is |
|---|---|
| Capture processing | What the app does with a captured screen: a picture with four values for each dot becomes one with three, in new memory. The operating system's own capture is **not** included, because nothing is captured. |
| Black-picture check | Checking that the picture is not all black, which is how a blocked capture shows. |
| Preprocessing | Shrinking and padding the picture to the size the vision model takes. |
| Inference | The vision model looking at it. This is the big one when bites are spotted by their look. |
| Postprocessing | Turning the model's answer into candidate boxes. |
| Movement: finding the bobber | One look of the movement watcher while it is still searching for the bobber after a cast. |
| Movement: watching the bobber | One look of the movement watcher once it has found the bobber. |
| Keeping the look for a report | Making the small picture that **Save a report** would include. The fishing loop does this for every look. |
| Drawing the preview | Making the picture under **What it sees**. Done when the page asks for it, not for every look. |
| One look | Everything from the captured screen to the decision, through the same `Vision.find_splash` the fishing loop calls. |

Then it fishes "on paper" for a while at the asked number of looks a second, paced the way the fishing loop
paces itself, with a new cast every 20 seconds:

| In the tables | What it is |
|---|---|
| Looks a second made | How many looks a second it really made (the actual frame rate), next to the number asked for. |
| Looks dropped | Looks that should have happened in that time at the asked rate, and did not. Either looks took too long, or the computer woke the program late after the waits between them; the summary says which. |
| Late | Looks that took longer than their share of a second. |
| Woke late | How much longer each wait between two looks lasted than was asked for, on average. That is the computer's timing, not the app's work. In the saved numbers: `woke_late_ms`, and `looks_lost_to_waking_late` for how many looks that cost. |
| Processor | Processor time used by the whole program during that run, as a share of one core. With two model threads it can be above 100%. The summary also gives it as a share of all cores. |
| Memory | What the program held at the end, without the test pictures themselves. |
| Over time | About once a second: memory, processor share and the number of threads. From the later half of the run it works out how fast memory grows per minute; a leak shows as steady growth. It needs at least ten seconds of that later half, so a short run says it is too short to tell. |

And about the model:

| In the tables | What it is |
|---|---|
| Model loaded | Whether the vision model was loaded at all. Spotting bites by movement alone does not need it. |
| Model ready after | From nothing to the model's first answer. |
| Memory the model added | How much more memory the program held once the model was ready. |
| Graphics card | Which ways of running the model this copy of ONNX Runtime offers, and which one the app uses. The app asks for the processor explicitly, so a graphics card is reported but not used. |

`--cycles` goes one level up: it starts a session with the pretend game through the same service the page
uses, waits for the first cast, stops it, and does that again and again. It reports how long **Start** took
to reach the first cast, and the memory and number of threads after every session. If either keeps climbing
from the second session on, something is not being let go.

## Reading the results

- **These numbers are a floor, not a promise.** The capture itself and a game using the same processor are
  not in them. A real session is somewhat slower.
- **The size that counts is the game window's**, and with **The middle** or **A small middle** chosen under **Performance**, only that part of it.
- **The vision model costs about the same at every 16:9 size**, because the picture is shrunk to the same
  model size first (640 wide for the whole window). A window wider than 16:9 gets a wider model picture in
  proportion, so the model takes longer there. Everything else in a look grows with the size of the window.
- **If looks are dropped**, read the sentence after it. If looks ran over their time, it could not keep up:
  fewer looks a second, a smaller watch area, or spotting bites by movement alone all make a look cheaper.
  If no look ran over and looks are still missing, the computer woke the program late after each wait.
  The fishing loop waits the same way, so it then also looks a little less often than asked. This was seen
  on shared Mac build machines (a look of 21 ms, and 4 looks a second where 5 were asked for); a computer
  of your own with nothing else pressing normally wakes a program within a millisecond or two.
- **Two runs of the very same code never give exactly the same number.** Use `--rounds 3` to see how far
  apart they come out on your computer; a difference smaller than that means nothing.

## Comparing two copies of the project

This is how a before-and-after table is made. The same measuring code is pointed at both copies, each
measurement runs in a process of its own, and the two copies take turns, so that a busy moment on the
computer hits both alike.

```
python tools/benchmark.py --before ../old-copy --rounds 3 --out results --markdown docs/performance-results.md
```

That measures `../old-copy` and this copy, saves `results/before.json` and `results/after.json`, prints the
table and writes it to the file named. It also does five starts and stops of the pretend game for each, once
spotting bites both ways and once by movement alone. The old copy is only read, never changed.
The steps can be done one at a time as well:

```
python tools/benchmark.py --project ../old-copy --out before.json
python tools/benchmark.py --out after.json
python tools/benchmark.py --compare before.json after.json --markdown table.md
```

Add `--note "quiet machine, game closed"` to have the conditions written at the top of the table in your own
words.

The latest table is in [performance-results.md](performance-results.md). It says when and on what machine it
was made, and how busy that machine was with other work at the time. Read that before the numbers: a table
made on a busy machine shows mostly noise.

## From Python

```python
from fishbot import benchmark

result = benchmark.run(3840, 2160, mode='both', seconds=10)   # a dict; json.dumps(result) works
for line in benchmark.summary(result):
    print(line)
```

`fishbot/resources.py` has the small helpers behind the memory, processor and thread numbers. They use the
standard library only, and `psutil` where it is installed. On a Mac without `psutil`, the thread count covers
Python's own threads only, and memory in use is asked of the system's `ps`.

## What the speed check cannot tell you

- How long your system takes to capture the screen. That needs a real capture, which this never makes.
- How much slower things are while the game is running and using the processor and the graphics card.
- Whether a bite is spotted. This is about time and memory only; accuracy is measured separately.
