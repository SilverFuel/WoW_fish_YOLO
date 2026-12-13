# Measuring how well it spots a bite

`tools/evaluate.py` measures bite spotting on pictures that already exist: a made-up scene, a video you
recorded, a folder of screenshots, or the pictures in a saved report. It does not look at the screen, it does
not press or click anything, and the game does not have to be running. The pictures are shown to the same code
the app looks with, at the pace the app looks, so the numbers are what the app would have done with them.

It answers questions like: how many bites does it miss? How often does it "see" one that is not there? How long
after the bite does it notice? Did a change to the detector make it better, or was that luck?

**Read this first.** The project has no recordings of real fishing with the truth written down. So the numbers
further down are from made-up scenes. They show how the detector behaves in those scenes, where it has room to
spare and where it breaks. They do not show how well it works in your game. To find that out, record your own
fishing and measure it: [the last part of this page](#measuring-your-own-game) says how.

## The commands

Use the Python that the starter set up (`.venv\Scripts\python` on Windows, `.venv/bin/python` on a Mac).

```
python tools/evaluate.py scenarios                              the made-up scenes (about 4 minutes)
python tools/evaluate.py scenarios --full                       more casts each, and the largest pictures
python tools/evaluate.py video fishing.mp4 --labels fishing.json     a recording of yours
python tools/evaluate.py images shots/                          labelled screenshots
python tools/evaluate.py report report.zip --bite 3=11.2        the pictures in a saved report
python tools/evaluate.py compare before.json after.json         two saved results side by side
python tools/evaluate.py synthetic-video tryout.avi             a made-up video and labels, to try "video" on
python tools/evaluate.py synthetic-set tryout/                  made-up screenshots and labels, to try "images" on
```

Add `--json results.json` to any of the first five to keep the numbers in a file. `--help` after a command
lists its options.

Bites can be spotted in three ways, as in the app's settings, and `--methods` chooses which are measured:
`movement` (the bobber watcher), `look` (the trained model) and `both` (the app's own setting). `scenarios`
measures `movement` unless told otherwise, because that needs no model and is quick; `video` and `report`
measure all three.

## What the numbers mean

Every cast ends in one of these ways:

| Outcome | What happened | Counted as |
|---|---|---|
| hit | The fish bit, and it spotted the bite in time and at the bobber | a hit |
| miss | The fish bit, and it spotted nothing | a miss |
| early | It "spotted" a bite before the fish bit | a false alarm and a miss |
| wrong place | It spotted something in time, but not at the bobber | a false alarm and a miss |
| late | It spotted the bite only after it was over | a false alarm and a miss |
| false alarm | No fish bit, and it "spotted" a bite anyway | a false alarm |
| quiet | No fish bit, and it stayed quiet | neither |

Early, wrong place and late count twice on purpose. The app would have clicked, which pulls the bobber in, so
the click was wrong and the real bite was lost as well.

"In time" means from the bite's start until 2 seconds after it (`--bite-window` changes that for a video). A
look that began up to 0.05 s before the written bite time still counts, because the look and the bite can
fall in the same instant. "At the bobber" means within 5% of the picture's height of where the bobber really
was. Where nobody wrote down the bobber's place, the place is not checked.

From those counts:

- **Precision** is the hits out of everything it spotted: hits / (hits + false alarms). Low precision means it
  clicks on things that are not bites.
- **Recall** is the hits out of every bite there was: hits / (hits + misses). Low recall means fish get away.
- **False alarms, no fish** is the share of casts with no fish at all that set it off anyway.
- **The range** in brackets after each share is where the true figure probably lies (95%, by Wilson's
  method). It is there because a few casts prove little. Four hits out of four is "100%", and the range says
  51 to 100: the true figure could be as low as one in two. The table below shows how many casts it takes.
- **Late** is the time from the start of the bite to the look that spotted it, for the hits: the middle
  value (median), the value nine in ten stay under (p90) and the worst. A bite can only be spotted at a look,
  so at 5 looks a second up to 0.2 s of this is waiting for the next look.
- **Bobber found** is in how many casts the movement watcher found the bobber where it really was. "(2
  wrong)" means that in two casts it took something else for the bobber.
- **Calm max** is the strongest movement the watcher measured at the floating bobber, and **bite min** is the
  weakest bite it spotted. Both are in the watcher's own unit, where 1.0 is exactly enough to count as a bite.
  So calm max should stay well under 1.0 and bite min well over it. The distance between them is the room for
  error. As in the app's own figure, a look only counts towards calm max once the next look finds the bobber
  still there, so the jolt of a bobber being pulled in is not in it.
- **Time per look** is kept in the results file (`ms_per_look`): how long one look took on the computer that
  made the measurement, without the time it took to make or decode the picture.

How wide the range is, by how many casts there were:

| Casts | All of them right | Nine in ten right | No false alarm in any |
|---|---|---|---|
| 10 | 72 to 100% | 60 to 98% | 0 to 28% |
| 20 | 84 to 100% | 70 to 97% | 0 to 16% |
| 50 | 93 to 100% | 79 to 96% | 0 to 7% |
| 100 | 96 to 100% | 83 to 94% | 0 to 4% |
| 200 | 98 to 100% | 85 to 93% | 0 to 2% |

So "it never raised a false alarm in 20 casts" still allows one false alarm in every six casts. Plan for a
hundred casts or more before trusting a figure.

### The pace of the looks

Each cast is shown the way the fishing loop does it: three pictures just before the cast, 0.15 s apart; a
pause of 1 second while the bobber flies; then a look every fifth of a second (or whatever
`--looks-per-second` says) until a bite is spotted, the bobber is seen to be pulled in, or the time is up.
These numbers are read from the fishing loop's own code, so if it changes, the measurement follows.

## 1. The made-up scenes

```
python tools/evaluate.py scenarios
python tools/evaluate.py scenarios --list
python tools/evaluate.py scenarios --only "lighting,SDR and HDR" --methods movement,both --json light.json
python tools/evaluate.py scenarios --match night --seeds 5 --casts 4
```

The scene is the simulated lake in `fishbot/lake.py`: the one real screenshot in this project
(`example.png`) with its bobber cut out, rippling water, a bobber that lands, floats and dips with a spray of
water when a fish bites. The movement is invented; nobody measured the game's. Two more scenes use the app's
pretend game (`python bot.py --demo`), whose splash is a picture made to set the model off.

Every scenario differs from the first one, the baseline, in one thing, so the effect of that one thing can be
read off. The same seed and cast number always give the same pictures, so a run can be repeated exactly, here
or on another computer. The quick run plays each scenario 4 times (2 lakes, 2 casts each); `--full` plays it
15 times (5 lakes, 3 casts each) and adds the scenarios marked "full only".

| Group | Scenarios | What is changed |
|---|---|---|
| baseline | 1918 x 1080, calm water, 5 looks a second | Nothing. A fish bites 4.5 to 7.5 s after the cast. |
| resolution | 1280 x 720, 2560 x 1440, 3840 x 2160 | The picture is resized. |
| | 3440 x 1440, 5120 x 1440, 7680 x 2160 (full only) | The 16:9 scene sits in the middle of a wider picture, with more water mirrored on to each side. |
| looks per second | 3.5 and 10 | How often it looks. |
| water | three and six times as rough | The ripples are that much stronger. |
| | green swamp, red like lava, grey and murky | The scene is recoloured before the bobber is drawn, so the bobber keeps its own colours. |
| lighting | dusk | Every picture is darkened to a little over half its brightness and tinted towards blue. |
| | night | Every picture is darkened to under a third of its brightness. |
| | bright noon | Brightened by about a third; bright parts burn out to white. |
| | fog | Contrast is halved and everything is lifted towards light grey. |
| SDR and HDR | washed out, too bright, too dark | Three curves that imitate what a plain screen capture of an HDR desktop often looks like. **They are simulated. No HDR screen was captured.** |
| distraction | another angler bites first; another angler lands and bites meanwhile | Somebody else's bobber and splash, 420 pixels to the side. |
| | someone walks along the shore; the whole picture flashes | Movement elsewhere, and a jump in brightness everywhere. |
| | the last bobber is still out at the cast | The bobber of the cast before floats 420 pixels away until the new cast is made. |
| | the last bobber is still out, right beside where the new one lands | The same, but 40 to 110 pixels to the side and up to 60 up or down: within about one bobber's width. |
| | the bobber goes right under | During the bite the bobber cannot be seen at all. |
| no bite | no fish comes; the bobber is pulled in at once; fades out; another angler bites; someone walks by; a flash; rough water; night and washed-out HDR (full only) | No fish bites in 12 seconds of watching. These are what the false-alarm rate is counted on. |
| early bites | the fish bites 2.0, 2.5, 3.0, 3.5, 4.0 s after the cast | How soon after the cast a bite can be spotted. |
| pretend game | a fish bites; no fish comes | The app's own pretend game at 640 x 360. |

Distances are in the screenshot's own pixels (1918 x 1080), where the bobber is about 112 wide.

## 2. A video you recorded

```
python tools/evaluate.py video fishing.mp4 --labels fishing.json
python tools/evaluate.py video fishing.mkv --labels fishing.json --crop 320,180,1920,1080 --json mine.json
```

Record yourself fishing (by hand is best, so that nothing depends on the app) with any screen recorder: OBS,
the Xbox Game Bar (Win+Alt+R) or QuickTime on a Mac. MP4, MKV and AVI files work. The video should show the
game window and nothing else; if it shows the whole screen, give the window's place in it with
`--crop LEFT,TOP,WIDTH,HEIGHT`. A steady 30 or 60 frames a second is best. Some recorders do not keep a
steady frame rate (the Game Bar is known for it). Their videos work too, because each frame is taken at the
time the file itself gives it.

Then write down what happened, in a small file beside it:

```json
{"casts": [
  {"cast_at": 12.4, "bite_at": 21.9, "bobber": [1010, 640]},
  {"cast_at": 30.1, "bite_at": null},
  {"cast_at": 55.0, "bite_at": 63.2, "until": 66.0}
]}
```

- `cast_at`: the second in the video at which you pressed the fishing key. Needed.
- `bite_at`: the second at which the splash begins, or `null` if no fish bit on that cast.
- `bobber`: where the bobber floats, as `[x, y]` in the video's own pixels. May be left out; then only the
  time of a spotted bite is checked, not its place.
- `until`: stop looking at this second. May be left out; then it looks until a little after the bite, or for
  as long as the app would have waited, and never into the next cast.

Step through the video frame by frame to read off the times (in VLC the `E` key goes one frame forward).
Being off by a tenth of a second matters little. Being off by a second turns a hit into an early or a late.

The three pictures before each cast are taken from the 0.45 s before `cast_at`, so leave at least half a
second of calm water before each cast, with the old bobber gone.

The result is one line per way of spotting a bite, and then every cast on a line of its own: when the bite was,
when it was spotted and by what, when the bobber was found, and the model's best score in the cast.

To see the format at work first: `python tools/evaluate.py synthetic-video tryout.avi` writes a 38-second
made-up video (about 20 MB) with its labels in `tryout.json`.

## 3. Labelled screenshots

```
python tools/evaluate.py images dataset/
python tools/evaluate.py images shots/ --labels shots.json
python tools/evaluate.py images ordinary-play/ --no-bites
```

This measures the trained model (spotting a bite by its look) on still pictures. Movement cannot be judged
from a still. There are three ways to say what is in the pictures:

1. **A YOLO data set.** For `dataset/images/shot1.png` the label is `dataset/labels/shot1.txt` (or
   `shot1.txt` beside the picture). Each line is `class cx cy w h`, in shares of the picture, as labelling
   tools write it. An outline (`class x y x y ...`) works too. Every labelled box is taken to be a bite
   splash. A picture with an empty label file, or none, shows no bite.
2. **One file**, with boxes in pixels as `[left, top, right, bottom]`:
   `{"images": {"shot1.png": [[980, 600, 1060, 680]], "shot2.png": []}}`
3. **`--no-bites`**: none of the pictures shows a bite. Hundreds of screenshots of ordinary play, with no
   labelling at all, give an honest false-alarm figure.

Each picture is looked at the way the app looks, including its rules about the edge of the window and the
size of a splash. A picture with a splash is a hit if the app would click inside the labelled box (a tenth
of the box's size is allowed around it). The model runs once per picture, and the outcome is counted for
every setting of "how sure it must be" from 50% to 95%, with the app's own setting marked. That shows what
moving the setting would gain and cost.

**Does the score mean what it says?** The last table takes the surest thing the model saw in each picture and
groups the pictures by that score. If scores meant what they say, the things scored around 80% would be real
splashes about 80% of the time. The table shows the mean score and the share that really was a splash for
each group, and one figure for how far apart the two are on average. With fewer than 30 pictures in which
the surest thing really is a splash, it says the table is an illustration and not a measurement, and it
means it.

To see the format at work first: `python tools/evaluate.py synthetic-set tryout/` writes 40 made-up
pictures with YOLO labels.

## 4. A saved report

```
python tools/evaluate.py report wow-fish-yolo-report.zip
python tools/evaluate.py report wow-fish-yolo-report.zip --bite 3=11.2 --no-bite 4
```

A report saved from the page holds the last casts as small pictures, if it was saved with its pictures. This
looks at them again, by each way of spotting a bite, and prints for every cast what the app made of it when
it happened ("then") beside what this version makes of the same pictures ("now"). That is the quickest way
to check whether a change would have caught a bite that got away.

The report does not know what really happened. Say it where you know: `--bite 3=11.2` means that on cast 3
the fish bit 11.2 s after the cast, and `--no-bite 4` that on cast 4 no fish came. Those casts are then
counted like any others.

Two limits. The pictures in a report are 512 wide, smaller than the game was, so the model may see less in
them than it did live. And a report keeps the last two casts only, which is far too few for a figure; it is
for looking into one cast, not for measuring. `tools/replay_report.py` prints the same pictures look by look.

## 5. Comparing two results

```
python tools/evaluate.py scenarios --json before.json
    ... change the detector ...
python tools/evaluate.py scenarios --json after.json
python tools/evaluate.py compare before.json after.json
```

Rows with the same name and the same way of spotting are put side by side: false alarms, misses, precision,
recall and lateness, before and after. The last column says whether the change is **more than chance**: it
names recall or precision only when the two ranges do not overlap. "Within chance" means the difference
could be luck with this few casts. This is a strict test. Use `--full`, or more seeds, when a smaller change
has to be shown.

The made-up scenes repeat exactly, so the same command also checks that a change which should alter nothing
really alters nothing. Under the table it says how many rows are **exactly the same** (the same hits, false
alarms and misses, the bobber found as often, and every bite spotted just as late), and "Nothing changed
between the two runs" when that is all of them. A row reads "same counts, not as late" when the counts match
but a bite was spotted sooner or later than before.

Two recordings can be compared the same way, for example the same fishing spot recorded with HDR off and
with HDR on: give both the same `--name`, keep each result with `--json`, and compare the two files.

## The results file

`--json` writes everything that was printed, and more, as one JSON file:

| Key | What it holds |
|---|---|
| `kind`, `schema` | `"wow-fish-yolo evaluation"` and the format's number (1) |
| `app_version`, `command`, `made_at` | Which version made it, with which command, and when |
| `settings` | Everything the run was given: seeds, casts, methods, thresholds, file names |
| `environment` | Python, the operating system, processors, and the versions of numpy, OpenCV and ONNX Runtime |
| `notes` | Warnings that were printed, such as "simulated scenes only" |
| `rows` | One entry per line of the tables: the counts (`tp`, `fp`, `fn`, `tn`), `precision`, `recall`, `false_alarm_rate`, each with its `_range`, `outcomes`, `latency_sec`, what spotted the hits (`spotted_by`), `ms_per_look`, and with `--details` every single cast in `cast_details` |
| `calibration` | For `images`: the table of scores against how often they were right |

## What was measured here

Everything in this part was run on a 4-processor Linux machine (Python 3.13.18, OpenCV 5.1.0, ONNX Runtime
1.32.0), on 2026-12-13. Other work was running on the same machine at the time, so the times per
look are rough. All counts repeat exactly.

**All of it is simulated.** None of these numbers is a measurement of the real game.

### The made-up scenes, spotting by movement

`python tools/evaluate.py scenarios --full` (5 lakes, 3 casts each; 15 casts per scenario; it took 14 min 48 s),
with the bobber watcher as it is in version 2.1.0:

| Scenario | Casts | Bites | Hit | False | Missed | Recall (range) | False alarms, no fish (range) | Late: median / p90 / max (s) | Bobber found | Calm max | Bite min |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1918 x 1080, calm water, 5 looks a second (the baseline) | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.34 | 1.6 |
| 1280 x 720 | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.34 | 1.6 |
| 2560 x 1440 | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.33 | 1.6 |
| 3840 x 2160 | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.33 | 1.6 |
| 3440 x 1440 (21:9, wider than the scene) | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.33 | 1.6 |
| 5120 x 1440 (32:9, twice as wide as the scene) | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.33 | 1.6 |
| 7680 x 2160 (32:9, two 4K screens wide) | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.34 | 1.6 |
| 3.5 looks a second | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.27 / 0.47 / 0.91 | 15/15 | 0.33 | 1.1 |
| 10 looks a second | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.07 / 0.09 / 0.10 | 15/15 | 0.26 | 2.6 |
| water three times as rough | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.34 | 1.6 |
| water six times as rough | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.35 | 1.4 |
| green swamp | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.33 | 1.5 |
| red, like lava | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.08 / 0.18 / 0.20 | 15/15 | 0.35 | 2.6 |
| grey and murky | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.31 | 1.5 |
| dusk | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.19 / 0.27 / 0.37 | 15/15 | 0.26 | 1.0 |
| night | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.25 / 0.34 / 0.37 | 15/15 | 0.23 | 1.1 |
| bright noon | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.09 / 0.20 / 0.21 | 15/15 | 0.44 | 1.8 |
| fog | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.20 / 0.28 / 0.37 | 15/15 | 0.26 | 1.2 |
| HDR capture, washed out (simulated) | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.17 / 0.25 / 0.28 | 15/15 | 0.25 | 1.3 |
| HDR capture, too bright (simulated) | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.17 / 0.21 / 0.28 | 15/15 | 0.29 | 1.2 |
| HDR capture, too dark (simulated) | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.29 | 1.5 |
| another angler bites first | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.34 | 1.5 |
| another angler lands and bites meanwhile | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.34 | 1.5 |
| someone walks along the shore | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.34 | 1.6 |
| the whole picture flashes | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.21 / 0.66 / 0.68 | 15/15 | 0.99 | 1.1 |
| the last bobber is still out at the cast | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.14 / 0.21 / 0.22 | 15/15 | 0.34 | 1.6 |
| the last bobber is still out, right beside where the new one lands | 15 | 15 | 13 | 0 | 2 | 87% (62-96) | - | 0.14 / 0.21 / 0.22 | 13/15 | 0.34 | 1.6 |
| the bobber goes right under | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.34 / 0.41 / 0.42 | 15/15 | 0.34 | 1.6 |
| the bobber floats and no fish comes | 15 | 0 | 0 | 0 | 0 | - | 0% (0-20) | - | 15/15 | 0.34 | - |
| no fish, and the bobber is pulled in at once | 15 | 0 | 0 | 0 | 0 | - | 0% (0-20) | - | 15/15 | 0.33 | - |
| no fish, and the bobber fades out | 15 | 0 | 0 | 0 | 0 | - | 0% (0-20) | - | 15/15 | 0.79 | - |
| no fish for us, and another angler gets a bite | 15 | 0 | 0 | 0 | 0 | - | 0% (0-20) | - | 15/15 | 0.34 | - |
| no fish, and someone walks along the shore | 15 | 0 | 0 | 0 | 0 | - | 0% (0-20) | - | 15/15 | 0.34 | - |
| no fish, and the whole picture flashes | 15 | 0 | 0 | 0 | 0 | - | 0% (0-20) | - | 15/15 | 0.99 | - |
| no fish, rough water (x3) | 15 | 0 | 0 | 0 | 0 | - | 0% (0-20) | - | 15/15 | 0.34 | - |
| no fish, night | 15 | 0 | 0 | 0 | 0 | - | 0% (0-20) | - | 15/15 | 0.25 | - |
| no fish, HDR capture washed out (simulated) | 15 | 0 | 0 | 0 | 0 | - | 0% (0-20) | - | 15/15 | 0.25 | - |
| the fish bites 2.0 s after the cast | 15 | 15 | 0 | 0 | 15 | 0% (0-20) | - | - | 15/15 | 0.00 | - |
| the fish bites 2.5 s after the cast | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.70 / 0.90 / 0.90 | 15/15 | 0.00 | 1.2 |
| the fish bites 3.0 s after the cast | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.00 / 0.00 / 0.00 | 15/15 | 0.01 | 2.7 |
| the fish bites 3.5 s after the cast | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.30 / 0.70 / 0.70 | 15/15 | 0.33 | 1.0 |
| the fish bites 4.0 s after the cast | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.20 / 0.20 / 0.20 | 15/15 | 0.33 | 1.1 |
| pretend game, a fish bites | 15 | 15 | 15 | 0 | 0 | 100% (80-100) | - | 0.11 / 0.17 / 0.18 | 15/15 | 0.00 | 17.6 |
| pretend game, no fish comes | 15 | 0 | 0 | 0 | 0 | - | 0% (0-20) | - | 15/15 | 0.00 | - |
| all scenarios where a fish bites | 510 | 510 | 493 | 0 | 17 | 97% (95-98) | - | 0.17 / 0.30 / 0.91 | - | - | - |
| all scenarios where no fish bites | 150 | 0 | 0 | 0 | 0 | - | 0% (0-2) | - | - | - | - |
| everything | 660 | 510 | 493 | 0 | 17 | 97% (95-98) | 0% (0-2) | 0.17 / 0.30 / 0.91 | - | - | - |

What this run says about the simulated scene:

- **Size and shape made no difference.** From 1280 x 720 to 7680 x 2160, and from 16:9 to 32:9, the results
  are the same.
- **Every bite was spotted in every kind of light that was tried**, night included. In the dim scenes (dusk,
  night, fog, the washed-out capture) there is less to spare than in daylight: the weakest bite that was
  spotted measured 1.0 to 1.3 times what a bite takes, against 1.6 in the baseline, and it was spotted a
  little later (a median of 0.17 to 0.25 s, against 0.14 s).
- **A bite 2.0 s after the cast was missed every time.** The watcher is still finding the bobber and learning
  how it floats. From 2.5 s on every bite was spotted; at 2.5 s that took 0.7 s.
- **A bobber left floating next to the new one hid it.** With the previous bobber still out within about a
  bobber's width of where the new one landed, the new bobber was not found in 2 casts of 15.
- Rough water, other colours of water, another angler's bite, somebody walking by, a flash, and a bobber
  that goes right under cost no bite and raised no false alarm.
- **No false alarm** in any of the 150 casts with no fish. The range says the true rate in scenes like these
  is probably under 2%.

The totals at the bottom add up a list of cases that were chosen to be hard. They are for comparing two
versions of the detector on the same list. They are not "how often it works".

### What version 2.1.0 changed in the watcher, measured

The same run was first made with the watcher of version 2.0.0. It showed two things that reading the code
had not:

- **In a picture wider than 16:9 the watcher lost the bobber.** At 32:9 it took something else for the
  bobber in every cast and spotted no bite at all. The reason: it worked out its sizes from the picture's
  width, but a wider screen shows more water to the sides, not a bigger bobber.
- **At night no bite was spotted**, although the bobber was found every time. The reason: a bite had to
  change the picture by a fixed amount, and in a dark picture a bite changes less. One bite measured 5.9
  against the 6.0 it needed.

Both were then changed in `fishbot/motion.py`: sizes go by the picture's height when it is wider than 16:9,
and the least change that counts as a bite follows how much the bobber itself stands out from the water
(in ordinary light it is the same as before). The run was made again. These are the rows that differ; the
other 38 of 47 are exactly the same, down to how late every bite was spotted:

| Scenario | Bites spotted, 2.0.0 | Bites spotted, 2.1.0 | False alarms, 2.0.0 | 2.1.0 | Late, median (s), 2.0.0 | 2.1.0 | Bobber found, 2.0.0 | 2.1.0 |
|---|---|---|---|---|---|---|---|---|
| 3440 x 1440 (21:9, wider than the scene) | 13 of 15 | 15 of 15 | 0 | 0 | 0.68 | 0.14 | 13/15 | 15/15 |
| 5120 x 1440 (32:9, twice as wide as the scene) | 0 of 15 | 15 of 15 | 0 | 0 | - | 0.14 | 0/15 | 15/15 |
| 7680 x 2160 (32:9, two 4K screens wide) | 0 of 15 | 15 of 15 | 0 | 0 | - | 0.14 | 0/15 | 15/15 |
| dusk | 15 of 15 | 15 of 15 | 0 | 0 | 0.69 | 0.19 | 15/15 | 15/15 |
| night | 0 of 15 | 15 of 15 | 0 | 0 | - | 0.25 | 15/15 | 15/15 |
| fog | 15 of 15 | 15 of 15 | 0 | 0 | 0.68 | 0.20 | 15/15 | 15/15 |
| HDR capture, washed out (simulated) | 15 of 15 | 15 of 15 | 0 | 0 | 0.37 | 0.17 | 15/15 | 15/15 |
| all scenarios where a fish bites | 446 of 510 | 493 of 510 | 0 | 0 | 0.17 | 0.17 | - | - |
| everything | 446 of 510 | 493 of 510 | 0 | 0 | 0.17 | 0.17 | - | - |

In words: 446 of 510 bites were spotted before and 493 after
(87% (84-90) and 97% (95-98)), with no false alarm in 660 casts either time. The 17 bites
still missed are the 15 that come 2.0 s after the cast and the 2 hidden by an old bobber.

Two things to keep in mind:

- **This is the scene the changes were made on.** A fix that is tried on the very cases that showed the
  fault will look good on them. What the numbers do show is that nothing else in the list got worse, and
  that a floating bobber in the dim scenes is still as far from being taken for a bite as in daylight
  (calm max 0.23 at night and 0.25 with no fish at night, against 0.34 in the baseline; a bite is 1.0).
- **The wide pictures are made up too.** They are the 16:9 scene with more water added on each side, which
  is how the game is understood to fill a wider screen. That was not checked in the game, and nobody has yet
  tried this version on a real 21:9 or 32:9 screen.

Both results files are kept in `docs/results/`, so the comparison can be made again:

```
python tools/evaluate.py compare docs/results/scenarios-2.0.0.json docs/results/scenarios-2.1.0.json
```

### The made-up scenes, with the app's own setting

When it is first installed the app spots bites by movement and by look together. This run takes much longer
than by movement alone, because the model then studies every look, so it was made on the shorter list:

`python tools/evaluate.py scenarios --methods both` (2 lakes, 2 casts each; 4 casts per scenario; 41 scenarios;
it took 20 min 51 s). With version 2.1.0 as it is now:

| Scenario | Casts | Bites | Hit | False | Missed | Recall (range) | False alarms, no fish (range) | Late: median / p90 / max (s) | Bobber found | Calm max | Bite min |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1918 x 1080, calm water, 5 looks a second (the baseline) | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.4 |
| 1280 x 720 | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.3 |
| 2560 x 1440 | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.4 |
| 3840 x 2160 | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.4 |
| 3440 x 1440 (21:9, wider than the scene) | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.4 |
| 5120 x 1440 (32:9, twice as wide as the scene) | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.4 |
| 3.5 looks a second | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.22 / 0.33 / 0.38 | 4/4 | 0.33 | 1.2 |
| 10 looks a second | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.04 / 0.06 / 0.06 | 4/4 | 0.25 | 2.8 |
| water three times as rough | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.34 | 3.3 |
| water six times as rough | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.35 | 3.2 |
| green swamp | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.31 | 3.4 |
| red, like lava | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.06 / 0.11 / 0.14 | 4/4 | 0.35 | 2.8 |
| grey and murky | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.31 | 3.3 |
| dusk | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.26 | 2.7 |
| night | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.26 / 0.31 / 0.34 | 4/4 | 0.23 | 1.2 |
| bright noon | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.06 / 0.11 / 0.14 | 4/4 | 0.43 | 2.5 |
| fog | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.25 | 1.4 |
| HDR capture, washed out (simulated) | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.24 | 2.7 |
| HDR capture, too bright (simulated) | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.29 | 2.8 |
| HDR capture, too dark (simulated) | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.27 | 3.0 |
| another angler bites first | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.3 |
| another angler lands and bites meanwhile | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.3 |
| someone walks along the shore | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.4 |
| the whole picture flashes | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.17 / 0.24 / 0.25 | 4/4 | 0.99 | 3.4 |
| the last bobber is still out at the cast | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.4 |
| the last bobber is still out, right beside where the new one lands | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.18 / 0.20 | 4/4 | 0.33 | 3.4 |
| the bobber goes right under | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.30 / 0.38 / 0.41 | 4/4 | 0.33 | 1.7 |
| the bobber floats and no fish comes | 4 | 0 | 0 | 0 | 0 | - | 0% (0-49) | - | 4/4 | 0.33 | - |
| no fish, and the bobber is pulled in at once | 4 | 0 | 0 | 0 | 0 | - | 0% (0-49) | - | 4/4 | 0.33 | - |
| no fish, and the bobber fades out | 4 | 0 | 0 | 0 | 0 | - | 0% (0-49) | - | 4/4 | 0.77 | - |
| no fish for us, and another angler gets a bite | 4 | 0 | 0 | 0 | 0 | - | 0% (0-49) | - | 4/4 | 0.33 | - |
| no fish, and someone walks along the shore | 4 | 0 | 0 | 0 | 0 | - | 0% (0-49) | - | 4/4 | 0.33 | - |
| no fish, and the whole picture flashes | 4 | 0 | 0 | 0 | 0 | - | 0% (0-49) | - | 4/4 | 0.99 | - |
| no fish, rough water (x3) | 4 | 0 | 0 | 0 | 0 | - | 0% (0-49) | - | 4/4 | 0.34 | - |
| the fish bites 2.0 s after the cast | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.30 / 0.40 / 0.40 | 4/4 | 0.00 | - |
| the fish bites 2.5 s after the cast | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.20 / 0.44 / 0.50 | 4/4 | 0.00 | - |
| the fish bites 3.0 s after the cast | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.00 / 0.00 / 0.00 | 4/4 | 0.00 | 2.7 |
| the fish bites 3.5 s after the cast | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.24 / 0.30 | 4/4 | 0.33 | 3.0 |
| the fish bites 4.0 s after the cast | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.20 / 0.20 / 0.20 | 4/4 | 0.33 | 1.3 |
| pretend game, a fish bites | 4 | 4 | 4 | 0 | 0 | 100% (51-100) | - | 0.10 / 0.17 / 0.18 | 4/4 | 0.00 | - |
| pretend game, no fish comes | 4 | 0 | 0 | 0 | 0 | - | 0% (0-49) | - | 4/4 | 0.00 | - |
| all scenarios where a fish bites | 132 | 132 | 132 | 0 | 0 | 100% (97-100) | - | 0.14 / 0.25 / 0.50 | - | - | - |
| all scenarios where no fish bites | 32 | 0 | 0 | 0 | 0 | - | 0% (0-11) | - | - | - | - |
| everything | 164 | 132 | 132 | 0 | 0 | 100% (97-100) | 0% (0-11) | 0.14 / 0.25 / 0.50 | - | - | - |

**Four casts per scenario is very few.** Read the ranges: "100% (51-100)" means that all four were right, and
that the true share could still be anywhere from about half upwards.

What this run says about the simulated scene:

- **Every bite was spotted, and nothing set off a false alarm**, in 164 casts.
- **A bite 2.0 s after the cast was spotted here**, by its look. By movement alone it is missed (see above).
  The two ways cover for each other in that case, as far as the model answers to the splash it is shown.
- Of the 132 bites spotted, 65 were spotted by their look first and 67 by movement first.

**Keep in mind what this can show.** The model has never seen the real game through this scene: the lake's
splash is invented, and the model happens to answer to it. So the hits by look say little about bites in the
real game. The useful part is the false alarms.

### What version 2.1.0 changed in "both ways", measured

The first run with both ways together showed something that the runs by movement could not: **another
angler's bite was clicked as if it were ours**, in every cast where theirs came first. The model's splash
counted wherever it was in the picture, even while the watcher knew exactly where our own bobber floated.
The same three scenes run against the code of version 2.0.0 gave the same 12 false alarms in 12 casts.

It was changed in `fishbot/vision.py`: while the watcher is watching our bobber, a splash the model sees
outside the watched square is held back, and the activity list says why. These are the rows that differ
between the run before that change and the run after it; the other 38 of 44 are exactly the same:

| Scenario | Bites spotted, before | after | False alarms, before | after |
|---|---|---|---|---|
| another angler bites first | 0 of 4 | 4 of 4 | 4 | 0 |
| another angler lands and bites meanwhile | 0 of 4 | 4 of 4 | 4 | 0 |
| no fish for us, and another angler gets a bite | 0 of 0 | 0 of 0 | 4 | 0 |
| all scenarios where a fish bites | 124 of 132 | 132 of 132 | 8 | 0 |
| all scenarios where no fish bites | 0 of 0 | 0 of 0 | 4 | 0 |
| everything | 124 of 132 | 132 of 132 | 12 | 0 |

In words: 12 false alarms in 164 casts before, 0 after; 124 of 132 bites spotted before, 132 after.

What it does not cover:

- **Spotting by look alone** has no watched bobber to go by, and still takes a bite anywhere in the picture.
- **The second or two before the bobber has been found.** A splash anywhere still counts then.
- **A wrong bobber.** The watcher taking another angler's bobber for ours was seen once, by accident, while
  a test for this change was being written: their bobber appeared just as ours was cast. That case is not in
  the list of scenes. What follows from it is reasoning from the code, not a measurement: our own bite would
  then be the one that is held back, where before the change the model would still have clicked it.

The results files are `docs/results/scenarios-both-before.json` and `scenarios-both-after.json`.

By its look alone (`--methods look`) the scenarios were not run: there are no numbers for that here. One
test in `tests/test_vision.py` shows what to expect where another angler bites first: by look alone, their
bite is clicked.

### A made-up video

`python tools/evaluate.py synthetic-video tryout.avi`, then
`python tools/evaluate.py video tryout.avi --labels tryout.json`: three casts on the simulated lake at
960 x 540, two with a bite.

| By | Casts | Bites | Hit | False | Missed | Late: median (s) | Bobber found |
|---|---|---|---|---|---|---|---|
| movement | 3 | 2 | 2 | 0 | 0 | 0.10 | 3/3 |
| look | 3 | 2 | 2 | 0 | 0 | 0.20 | - |
| both | 3 | 2 | 2 | 0 | 0 | 0.10 | 3/3 |

The same video turned into an H.264 MP4 file gave the same outcomes for every cast. Reading by time stamps
was checked separately on H.264 files in MP4 and MKV whose frames carry their own number, at a steady frame
rate and with 13 of every 30 frames dropped: every one of 625 requests, forwards and jumping
about, gave the frame that was on screen at that time.

### Made-up screenshots

`python tools/evaluate.py synthetic-set tryout/`, then `python tools/evaluate.py images tryout/`: 40
pictures, 20 with the pretend game's splash, 10 of the pretend game with its bobber floating and 10 of the
simulated lake with its bobber floating.

| How sure it must be | Hit | False | Missed | Precision (range) | Recall (range) | False alarms on the 20 without (range) |
|---|---|---|---|---|---|---|
| 50% | 20 | 0 | 0 | 100% (84-100) | 100% (84-100) | 0/20  0% (0-16) |
| 55% | 20 | 0 | 0 | 100% (84-100) | 100% (84-100) | 0/20  0% (0-16) |
| 60% | 20 | 0 | 0 | 100% (84-100) | 100% (84-100) | 0/20  0% (0-16) |
| 65% | 20 | 0 | 0 | 100% (84-100) | 100% (84-100) | 0/20  0% (0-16) |
| 70% | 20 | 0 | 0 | 100% (84-100) | 100% (84-100) | 0/20  0% (0-16) |
| 75% | 20 | 0 | 0 | 100% (84-100) | 100% (84-100) | 0/20  0% (0-16) |
| 80% (the app) | 20 | 0 | 0 | 100% (84-100) | 100% (84-100) | 0/20  0% (0-16) |
| 85% | 20 | 0 | 0 | 100% (84-100) | 100% (84-100) | 0/20  0% (0-16) |
| 90% | 19 | 0 | 1 | 100% (83-100) | 95% (76-99) | 0/20  0% (0-16) |
| 95% | 0 | 0 | 20 | - | 0% (0-16) | 0/20  0% (0-16) |

Reading it: on these 40 made-up pictures the model found every splash and called none where there was
none, at every setting from 50% to 85%, which includes the app's own 80%. At 90% it missed 1 of the 20, and
at 95% all 20: its scores for the pretend game's splash sit close to 90% (19 of the 20 between 90% and 100%,
91% on average), and its scores for the 20 pictures without a splash sit near 3%. The check of whether the
scores can be trusted as chances is marked "too few pictures" by the tool, because 20 pictures with a splash
is fewer than the 30 it asks for. The pretend game's splash is the picture the model was made to find, so
this shows the tool working. It does not show how the model does on screenshots of the real game.

### A saved report

A report with two casts of the pretend game, recorded the way the app records them and replayed with
`python tools/evaluate.py report report.zip --bite 1=4.44 --bite 2=5.9`: both bites were spotted again by
each of the three ways, 0.13 s (median) after the bite. The same report with its pictures taken out was
refused with "This report was saved without its pictures".

## What these results do and do not show

They show:

- That the measuring itself works: scenes with a known truth are scored as expected, the same run gives the
  same counts every time, and the video, screenshot and report formats all go through.
- Where the bobber watcher has room to spare in the simulated scene, and where it breaks. In version 2.0.0
  that was pictures wider than 16:9 and dark pictures, both changed in 2.1.0 and measured again. Still
  open: a bite in the first two seconds after the cast, and an old bobber floating right beside the new one.
- That nothing in the simulated scene set off a false alarm. The range beside that zero says how much, or
  how little, that proves.

They do not show:

- How well bites are spotted in the real game. The bobber and water come from one real screenshot; the
  ripples, the bob and the splash are invented. Real water, weather, spell effects, other players and the
  camera moving are not in it.
- Anything about real HDR. The three "HDR" scenarios are curves applied to an ordinary picture.
- How good the trained model is. On the made-up lake it answers to an invented splash, and in the pretend
  game to a picture that was built to set it off. Neither is the game's splash.
- Whether the model's scores can be trusted. That needs dozens of real, labelled bites.
- Speed on your computer. Times per look here were taken on a busy shared machine.

## Measuring your own game

This is the measurement that counts, and only you can make it.

1. **Record.** Fish by hand for 20 to 30 minutes with a screen recorder running, in the place and at the
   settings you normally use. That is roughly 60 to 90 casts.
2. **Write down the casts**, as in [part 2](#2-a-video-you-recorded). This is the slow part: about half a
   minute per cast.
3. **Measure**: `python tools/evaluate.py video fishing.mp4 --labels fishing.json --json mine.json`
4. **Look at the "early" casts.** In the game nearly every cast ends in a bite, so there are few casts
   with no fish to count false alarms on. A false alarm shows up as an early instead: a bite "spotted"
   while the bobber was still just floating.
5. **Read the ranges, not the percentages.** With 80 casts and every bite spotted, recall is "95 to 100%".
   That is a result worth having. With 10 casts it is "72 to 100%", which is not.
6. **Keep the video and the labels.** They are your test set. After any update, run the same command again
   and `compare` the two files.

For false alarms alone there is a quicker way that needs no labels: take a few hundred screenshots of
ordinary play with no bite in them (questing, standing in town, fishing with the bobber just floating), and
run `python tools/evaluate.py images folder/ --no-bites`.

To compare HDR on with HDR off, or day with night, or one fishing spot with another: record each one, label
each one, give them the same `--name`, and `compare` the results.

## Limits of the measuring itself

- A video is replayed at the pace the app looks, with looks spaced exactly. The live app's looks are spaced
  by how long each look takes on your computer, so live timing can be a little worse than measured.
- Screen recorders compress the picture. The app sees the screen uncompressed, so a heavily compressed
  recording is a slightly harder test than the real thing.
- The place of a spotted bite is checked against one bobber position per cast. If the camera moves during a
  cast, leave `bobber` out for that cast.
- The pictures of a cast must not hold the previous cast's bobber. In a recording of normal fishing they do
  not, because the bobber goes when the fish is taken.
- Only what the detector sees is measured. Whether the click then lands and the fish is caught depends on
  the game, the mouse and the timing, and is not part of this.
