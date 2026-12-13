# Setting up and updating

The starter (`Start on Windows.bat` or `Start on Mac.command`) does all of this for you. This page says what it
does, what it needs, and what to do when it does not finish.

## What it needs

- **Python 3.11, 3.12, 3.13 or 3.14, 64-bit.** 3.13 is the one to get. On a Mac with an Intel chip it has to be
  3.11, 3.12 or 3.13: one of the parts is no longer made for newer Pythons there.
- **On a Mac, macOS 15 or newer.** The parts it uses are not made for older ones.
- **An internet connection** the first time, and again when a new version of the app changes what it needs.
  It downloads about 100 MB from pypi.org. After that it needs no connection at all.
- **About 400 MB of disk space**, and as much again while an update is being installed.

If one of these is missing, the starter says which, before it downloads anything.

## The first start

The text window shows three steps:

```
Setting up WoW Fish YOLO. This happens once and takes a few minutes...
  1 of 3  Making a place for it...
  2 of 3  Downloading what it needs. This is the slow part...
  3 of 3  Checking that it works...
Done.
```

Everything goes into a folder named `.venv` inside the app's folder. Nothing is installed anywhere else on
your computer, and your own Python is left as it was.

Every part is installed at one exact version: the version the automatic tests passed with. The list is
`requirements.txt`. So setting up today and setting up next year give you the same thing, and a new release of
one of the parts cannot break the app overnight.

Step 3 is a real check: it loads every part, runs the model file once, and on Windows and Mac loads the parts
that see the game and press keys. A set-up that does not pass is not used.

## Updating

Download the new version and unzip it over the old folder (or into a new folder, if you would rather keep the
old one complete). Quit the app first. Then double-click the starter as always.

If the new version needs other parts, the starter says so and builds a **new** set-up beside the one you have.
Only when the new one has passed its check does it take the old one's place:

| Folder | What it is |
| --- | --- |
| `.venv` | The set-up in use. |
| `.venv-new` | A set-up being built. It is thrown away if building it fails or is cut off. |
| `.venv-previous` | The set-up from before the last update. It is kept until the app has started once with the new one, and cleared away at the start after that. |

Your settings are not in any of these folders. They live in your user profile and are not touched.

## When setting up or updating does not finish

**The set-up you had is left exactly as it was.** If it still fits the app, the app starts with it, and the
update is tried again at the next start. The text window says so:

```
Setting up did not finish. It could not download what it needs. Check your internet connection, ...
The details are in setup-log.txt in this folder.

Starting with the set-up that worked before. It tries the update again the next time you start.
```

What the first line can say, and what to do:

| It says | What to do |
| --- | --- |
| It could not download what it needs. | Check your internet connection and double-click the starter again. On a work network, a firewall may be blocking pypi.org. |
| There is not enough room on the disk. | Free about 800 MB, then start again. |
| It was not allowed to write its files. | Move the app's folder to a place of your own, such as Documents. |
| One of the parts it needs is not available for this Python on this system. | Install Python 3.13 as well. You do not have to remove the one you have: the starter picks the one that works. |
| It used Python 3.15, which may be too new. | The same: install Python 3.13 as well. |
| On a Mac it needs macOS 15 or newer. | Update macOS. Until then, a set-up you already have keeps being used. |
| What was installed did not pass its own check. | The line names the part. Start again; if it says the same, see **Starting afresh** below. |
| An update is waiting, but WoW Fish YOLO is still running. | Press Quit on the page, then double-click the starter again. |
| Another window is already setting up WoW Fish YOLO here. | Nothing: it waits for the other window, then carries on. |

`setup-log.txt`, in the app's folder, holds everything the installer printed. It is the thing to attach when
you ask for help.

Closing the window, or losing power, in the middle of setting up does no harm. The half-built set-up is thrown
away at the next start and built again; the one you had is not touched.

**Going back to the version before.** Put the earlier version of the app back in the folder (or use the old
folder, if you kept it) and double-click the starter. If `.venv-previous` is still there, it is switched back
in without downloading anything.

## Checking a set-up yourself

In a terminal in the app's folder:

- Windows: `.venv\Scripts\python.exe bot.py --check`
- Mac: `.venv/bin/python bot.py --check`

It prints one line for each thing it looked at: `OK`, `NOTE` (worth knowing, not in the way) or `PROBLEM`. It
presses nothing, captures nothing and changes nothing.

The app also looks when it starts. If a part has gone missing or is broken, it says which one instead of
printing a page of errors, and the next double-click of the starter builds a fresh set-up.

## Starting afresh

Delete the folders `.venv`, `.venv-new` and `.venv-previous` from the app's folder, whichever of them are
there, then double-click the starter. It sets everything up from the beginning. Your settings are kept.

- Windows: delete them in File Explorer.
- Mac: Finder hides names that start with a dot. Press Command + Shift + . (full stop) to see them. Or, in
  Terminal: drag the app's folder onto `cd ` and press Return, then run `rm -rf .venv .venv-new .venv-previous`.

## One copy at a time

Two copies would both press keys, so only one runs. Double-clicking the starter while it is running opens the
page of the copy that is already there. Started in a text window without the page (`--console`), a second copy
says that one is running and stops.

The running copy holds a lock file, `running.lock`, in the same folder as your settings. The operating system
lets go of it when the app ends, however it ends, so a crash never leaves the app locked out. The pretend game
(`--demo`) presses nothing and is kept apart: one copy for each port.

## Closing it

Press **Quit** on the page, or press CTRL+C in the text window. Either way fishing is stopped first, so no key
is left held down, then the page is closed, then the lock is let go.

Closing the text window, logging off and shutting down are meant to do the same. There is a test for it that
passes on Linux and on a Mac, by asking a running copy to end the way those systems do. On Windows the same
is written, but no check closes a real text window there. Try it once by hand with the pretend game.

## For whoever maintains this: changing a version

1. Change the version in `requirements.in`. That short file lists only what the app uses directly.
2. Make the full list again: `python tools/lock_requirements.py`. It needs [uv](https://docs.astral.sh/uv/)
   (`pip install uv`), which works out every part for Windows and macOS at once. Parts you did not change
   keep the version they had.
3. Read what changed in `requirements.txt`. Never edit that file by hand.
4. Run the tests and `python tools/check_launcher.py` on Windows and on macOS. The GitHub workflow does both.
5. Only then publish. Everyone's next start builds the new set-up beside their old one, as described above.

`python tools/lock_requirements.py --check` tells you whether the two files still agree.
`requirements-setup.txt` pins pip itself and the tools that build the few parts that come as source code.

The versions in the list are the ones the automatic tests installed on 23 November 2026, the last run where
everything passed on Windows and macOS: Python 3.11 and 3.13 on Windows, Python 3.13 on both kinds of Mac.
For Python 3.12 and 3.14 it was checked that every pinned part is published for them, but they are not part of
the automatic tests.
