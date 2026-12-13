# WoW Fish YOLO

A fishing helper for World of Warcraft. It watches your bobber for a bite and clicks it for you.
You run it from one page in your browser, on Windows or Mac. Everything stays on your own computer.

> Using a bot is against Blizzard's rules and can get an account closed. Use it at your own risk.

![The page](docs/control-page.png)

## Install

1. **Get Python 3.13** (it is free) from [python.org](https://www.python.org/downloads/). Choose version
   **3.13**, not the very newest one, which is too new for this. On Windows, tick **Add python.exe to PATH**
   in the installer. On a Mac it needs macOS 15 or newer.
2. **Get this folder** and unzip it somewhere you can find it again.
3. **Double-click the starter** inside the folder:
   - Windows: `Start on Windows.bat`
   - Mac: `Start on Mac.command`

The first time, it sets itself up. That takes a few minutes and needs the internet once. Then the page opens
in your browser. Leave the small text window open while you fish. Only one copy runs at a time:
double-clicking the starter again brings the same page back.

Every part it needs is installed at one exact, tested version, in a folder of its own inside this one. When a
new version of the app needs other parts, the set-up you have is kept until the new one has been checked.
More: [Setting up and updating](docs/install.md).

## First use

The **Set-up** card on the page walks you through three steps. Each one is a single button:

1. **Pick your fishing key.** Press the key you cast with in the game.
2. **Check your game.** Get the game ready the way the page shows, then press **Check my game**. It shows you
   what it sees, and you say whether that looks right.
3. **Try one cast.** Press **Do one test cast**. It casts exactly once. If a bite is spotted it clicks the
   bobber and shows you what it clicked. If the cast is interrupted, or no bite is seen, it says so and does
   not try again by itself.

Then press **Start**.

## The bar at the top

The bar stays in view however far you scroll. Its buttons are always there; the ones that do nothing right
now are greyed out.

| Button or key | What it does |
|---|---|
| **Start** | Fishes: casts, watches for a bite, clicks the bobber, casts again |
| **Practice** | Only watches. You cast yourself, and it shows where it would have clicked. It presses and clicks nothing |
| **Pause** / `F8` in the game | Lets go until you resume. Moving the mouse clearly does the same |
| **Stop** / `F9` in the game | Stops for good. Nothing is pressed or clicked after a stop |
| **Quit** | Closes the app |

`F9` works from the moment you press **Start**, including while it is still loading. The bar shows the stop key
and whether it is being listened for. It only presses keys and clicks while the game is the window in front.

## What the numbers mean

| On the page | Meaning |
|---|---|
| **Casts** | Times it pressed your fishing key |
| **Clicks on the bobber** | Times it saw a bite and right-clicked the bobber |
| **No bite seen** | Casts that ended without a bite being spotted |
| **Interrupted** | Casts cut short: you paused, moved the mouse, or the game stopped being the window in front |

**A click is not a catch.** The app cannot see your bags, so it never says how many fish you caught.
Under **What it clicked**, each click says how the bite was spotted: by its look, with the score the vision
model gave it, or by movement, as "so many times what a bite takes". Neither is a chance of being right.

**Practice** always goes by the look of a bite, whatever you chose under Detection, because spotting by
movement needs the app's own cast to find the bobber.

## Settings

Everything else is under **Settings**, in six sections that open when you click them: General, Detection,
Performance, Session limits, Diagnostics and AI assistant.

- Changes are collected first. Nothing changes until you press **Save changes**; **Discard** drops them.
  The bar at the bottom lists what is not saved yet.
- A value that is out of range is marked where you typed it, and nothing is saved until it is put right.
- While a session runs, saved changes apply from the next start. The page says so.
- **Profiles** keep whole sets of settings under a name. **Export** and **Import** copy them to and from a
  file. **Restore defaults** and **Undo the last save** do what they say.
- **A time limit counts from the moment you press Start**, through loading, waiting and pauses. Paused time
  counts. When the time is up, nothing more is pressed or clicked.

## Your privacy

- **A report is text only** unless you tick **Also include pictures of my game** in the report window. The
  window shows the text before anything is saved, and the text leaves out your user name, computer name
  and home folder.
- Pictures of the game are only kept while the game is checked to be the window in front, before and after
  each picture is taken. If that cannot be checked, no picture is kept.
- Each report covers one session. **Erase diagnostic history** removes the kept pictures and activity lines.
- **The assistant is optional and off** until you switch it on. It never gets a picture. If you point it at
  another computer, nothing is sent there until you allow it, and **See what is shared** shows the exact
  text first. It can only suggest settings; it cannot change the stop key, the pause key, the mouse
  safeguard or its own permissions, and it cannot switch a limit off.

## If it stops by itself

It stops when things no longer look like fishing: no bite is seen for several casts, the screen goes black, or
it keeps clicking the same spot. The page says why. Then:

1. Look at the game. If a window popped up, close it with `Esc`.
2. If it clicked anything, open **What it clicked** on the page to see what it took for a bite.
3. Press **Practice** before you fish again.

## More

- [Setting up and updating](docs/install.md): what the starter does, updating, going back, starting over
- [Help](docs/help.md): when something is not working, Mac permissions, the optional assistant
- [How it keeps you safe](docs/safeguards.md): what it checks before it clicks, and what it cannot do
- [Measuring how well it spots bites](docs/evaluation.md): with recordings and screenshots, away from the game
- [Measuring its speed](docs/performance.md): what one look costs on your computer
- [Details](docs/details.md): how it works, what has been tested, and what has not
- [What changed](CHANGELOG.md)
- [The review of version 2.0](docs/review-2.1.0.md): every defect found, what was corrected, and what is still open

This is a fork of [Hester60/WoW_fish_YOLO](https://github.com/Hester60/WoW_fish_YOLO).
