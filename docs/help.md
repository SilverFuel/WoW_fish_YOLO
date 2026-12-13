# Help

Short answers for when something is not working. The page itself tells you most of this at the moment you
need it.

## It will not start

**Windows says it protected your PC.** Choose **More info**, then **Run anyway**.

**My Mac will not open the starter.** Right-click `Start on Mac.command` and choose **Open**. If that does not
offer to open it, go to System Settings > Privacy & Security, scroll down, and press **Open Anyway**.

**It says it needs Python.** Install Python 3.13 from [python.org](https://www.python.org/downloads/). The big
button there gives you the very newest Python, which is too new for this, so pick 3.13 from the list of
versions. On Windows, tick **Add python.exe to PATH** in the installer. Then double-click the starter again.

**Setting up does not finish.** The text window says why in one sentence, and `setup-log.txt` in the app's
folder has the details. Most often it is the internet connection: check it and double-click the starter
again. If you already had a set-up that worked, it is left as it was and the app starts with it. If the
window says your Python may be too new, install Python 3.13 as well. You do not have to remove the one you
have: the starter picks the one that works. Every message is explained in
[Setting up and updating](install.md).

**It says an update is waiting, but the app is still running.** Press **Quit** on the page, then double-click
the starter again.

**It says a part it needs is missing or broken.** Double-click the starter again. It builds a fresh set-up
and keeps the old one until the new one works.

**I want to check the set-up myself.** In the app's folder: `.venv\Scripts\python.exe bot.py --check` on
Windows, `.venv/bin/python bot.py --check` on a Mac.

Which Pythons work: 3.13 is the one this is tested with, along with 3.11. Python 3.12 should work the same, and
so should 3.14 on Windows and on Macs with an Apple chip: the parts this needs are published for them, but
those two are not part of the automatic tests. Anything newer has to wait until the parts this needs catch up.
On a Mac with an Intel chip it has to be 3.11, 3.12 or 3.13, and any Mac needs macOS 15 or newer; the
starter says so before it downloads anything.

**My Mac asks to install "command line developer tools".** Press Cancel. That is your Mac looking for Python.
Install Python 3.13 from python.org instead, then double-click the starter again.

**The page did not open.** The text window shows its address, normally `http://127.0.0.1:8765/`. Type that into
your browser.

## On a Mac

The first time you press Start, your Mac has to allow two things. Both are under System Settings > Privacy &
Security, and you give them to **Terminal**, because that is what runs the starter. After Screen Recording,
your Mac asks to quit Terminal: let it, then double-click the starter again.

- **Screen Recording**, so it can see the game.
- **Accessibility**, so it can press your fishing key and click.

The page tells you which one is missing.

A few things are different on a Mac:

- Pick a letter or a number for fishing, not an F-key.
- On a Mac laptop, hold `fn` when you press `F8` or `F9`. If they still do nothing, allow **Input Monitoring**
  for Terminal as well. The buttons on the page always work, and so does moving the mouse unless you
  switched that off.
- Keys are named by where they sit on a US keyboard.

## On Windows

- Run the game in **Windowed** or **Windowed (Fullscreen)** mode.
- If you start the game as administrator, start this the same way: right-click `Start on Windows.bat` and
  choose **Run as administrator**. Otherwise Windows will not let it press keys in the game.
- `F8` and `F9` only count when pressed on their own. `Alt`+`F9`, which the NVIDIA overlay uses, does not stop it.
- If `Alt`+`Z` opens the NVIDIA overlay instead of hiding the buttons and bars, the two share that shortcut.
  In the game, open Options > Keybindings, find **Toggle User Interface** and give it another key. Or change
  the overlay's shortcut in the NVIDIA app's settings.

## While fishing

**It casts, but it never clicks the bobber.** Look at the line under the status at the top of the page, or
at **Activity** lower down. After each cast it says why it did not click:

- *"It could not find your bobber after the cast"*: the bobber has to land inside the picture, on open water.
  Press **Check my game**: it has to show your game zoomed all the way in, with no buttons or bars. If you chose
  **The middle** or **A small middle** under **Performance**, go back to **The whole game**.
- *"It watched your bobber, and the most it moved was 40% of what a bite takes"*: it found the bobber and saw
  it move, but not enough to call it a bite. Send a report (below), which shows exactly how it moved.
- *"The closest thing it saw scored 64%, and it needs 80%"*: by its look, it sees the spray, but the score is
  too low. Open **Settings**, **Detection**, and lower **Score needed to count as a bite** to just under the
  number it reports.
- *"Ignored something that looked like a bite"*: it was sure, but one of its safety rules held it back, and it
  says which.

If none of that explains it, open **Settings**, **Diagnostics**, and press **Save a report**. See
[Reports](#reports) below for what is in it.

**I play Classic.** The part that recognises a bite by its look learnt from the Cataclysm version, where the
water and the spray look different, and it often does not recognise a Classic bite. That is why it also
spots a bite by movement: after each cast it finds your bobber, shown as a white box under **What it sees**,
and watches it for the jolt of a bite. Both ways run together unless you choose otherwise under **Settings**,
**Detection**, **How it spots a bite**. A cast lasts longer in Classic, and it waits for as long as it can still
see your bobber floating. By movement it needs to see the bobber float for a moment first, so a bite in the
first two or three seconds after the cast is missed.

**The page did not come back after a check or a test cast.** Your computer did not allow it that time. Switch
back to your browser yourself; the result is waiting there.

**It says it is waiting for the game.** Click on the game so it is the window in front.

**It says it is waiting for the mouse.** Let go of the mouse for a moment. It carries on once the mouse is still.

**It never clicks.** While it runs, **What it sees** shows the picture it is looking at. You should see your
game, zoomed all the way in, with no buttons or bars. If that looks right and it still misses bites, stop it,
open **Settings**, **Detection**, and lower **Score needed to count as a bite** a little.

**It gets confused when other people are fishing nearby.** With **Both ways** or **By movement** it finds
your own bobber after the cast, shown as a white box under **What it sees**, and from then on a bite
anywhere else is left alone. The activity list then says "Ignored something that looked like a bite (away
from your bobber, so probably someone else's)". Three things can still go wrong. In the second or two before
it has found your bobber, **Both ways** takes a bite anywhere. If another bobber lands in the very moment
yours does, it can pick the wrong one, and the white box shows that. And with **By its look** alone it has
no bobber to go by, so it takes a bite anywhere in the part of the game it watches. Turning so that no other
bobbers are in view helps in every case.

**It paused and I did not touch the mouse.** It lets go when the mouse pointer moves clearly, or when the
pointer does not end up where it put it. If something on your computer moves or holds the pointer, open
**Settings**, **General**, and switch off **Let go when I move the mouse**. After a pause, **Resume** brings the game back to the
front by itself.

**It stopped with "no bite seen".** Usually the fishing key is wrong, or the game is not zoomed all the way in with
the buttons and bars hidden. It can only tell that no bite appeared. It cannot tell whether a fish reached your
bags, so full bags or Auto Loot being off never cause this stop.

**My bags filled up.** It cannot see your bags, and it does nothing with what is in them. When the bags are
full it keeps casting and clicking, but nothing more is kept, and the count of clicks keeps going up. Make
room before you start, and set a limit on time or on clicks under **Settings**, **Session limits**.

**I have a very wide screen.** On a screen wider than 16:9 it looks at a wider picture, so the bobber keeps
the size it knows. It uses a little more of your computer for that. Version 2.0 lost the bobber on such
screens when it went by movement; that was found by measuring and is changed in 2.1. The change has only
been tried on made-up wide pictures, not on a real wide screen, so start with **Practice** or a **Test cast**
and watch the white box under **What it sees**. It should sit on your bobber. If it is somewhere else, save a report.

**It makes my computer slow.** Open **Settings**, **Performance**. **Measure speed** shows what one look
costs on your computer, without the game. Choosing **The middle** makes each look lighter; the bobber then
has to land in the middle of the screen, and **Check my game** shows the area as a blue box. Choosing
**By movement** under **Detection** is the lightest of all: the vision model is then not loaded.

**It says it is fishing, but nothing happens in the game.** Its key presses are not reaching the game.

- On Windows, the game is probably running as administrator. See [On Windows](#on-windows) above.
- On a Mac, check that **Accessibility** is switched on for Terminal.
- On both, close the chat box in the game. While it is open, key presses are typed into it.

## The test cast

**It said the test cast was interrupted.** A test cast presses your fishing key once and never tries again by
itself. If you paused, moved the mouse, or the game stopped being the window in front, it ends and says
which. If the game does not come to the front within 30 seconds, it gives up without pressing anything.
Get the game ready and press **Try again**.

**It said the test cast saw no bite.** It waited for as long as a cast lasts and saw nothing it would click. The line on the page says what it did see. Check the game the way step 2 shows,
then try again.

**It says "Clicked", but did it catch a fish?** It cannot tell. It shows you the picture and the spot it
clicked; you say whether that was your bobber.

## Limits and time

**It stopped sooner than I expected.** A time limit counts from the moment you press **Start**: loading,
waiting for the game and pauses all count. With a limit of 30 minutes it stops 30 minutes after you pressed
Start, however long it was paused. The page shows the time left.

**It stopped after a number of clicks.** That is the limit under **Session limits**. It counts clicks on the
bobber, not fish: it cannot see whether a click caught one.

## Settings

**I changed something and nothing happened.** Changes wait until you press **Save changes** in the bar at the
bottom of the page. While it is fishing, saved changes apply from the next start.

**Save changes does nothing.** One of the values is out of range. It is marked in red where you typed it, with
the range it accepts. Nothing is saved until every value is valid, so you never end up with half your changes.

**It says my settings file could not be used.** The file was damaged, or made by a newer version. It is never
thrown away: it is kept next to the settings file under a name the page shows, and the usual settings are
used meanwhile.

**I saved something I regret.** **Undo the last save**, under **Settings**, **General**, puts back the
settings as they were before your last save.

**Where the file is.** `%APPDATA%\WoWFishYOLO\settings.json` on Windows and
`~/Library/Application Support/WoWFishYOLO/settings.json` on a Mac. The copy from before your last save,
and any file that was put aside, sit in the same folder.

## Reports

A report is one file you can send to whoever is helping you. Press **Save a report** under **Settings**,
**Diagnostics**. A window shows the report's text before anything is saved.

- **It is text only** unless you tick **Also include pictures of my game**. The pictures are small pictures of
  the game around the last clicks and casts, so tick the box only if you are happy to share them.
- The text holds the version, your settings, the counts, the last activity lines and facts about your
  system. Your user name, your computer's name and your home folder are replaced by `<user>`, `<computer>`
  and `~`. Titles of other windows are left out.
- Pictures are only ever kept while the game was checked to be the window in front, before and after each
  one is taken. A picture that fails the check is thrown away without being shown or kept.
- A report covers one session: the one running, or the last one. Pictures from an earlier session are not
  mixed in.
- **Erase diagnostic history** removes the kept pictures, clicks and activity lines at once.

## The keys and the page

**F9 does nothing.** The bar at the top shows whether the stop key is being listened for. If it says the keys
are not working, use the **Stop** button. On a Mac, see [On a Mac](#on-a-mac) above. If the keys are being
listened for and a quick tap did nothing, hold the key a moment longer: the keys are looked at about 33 times
a second, and a busy computer can miss a very short tap.

**I closed the browser.** It keeps going, and `F8`, `F9` and your limits still work. Double-click the starter
to bring the page back. To close the app, press **Quit** on the page, or close the text window.

**It says it is already running.** Only one copy runs at a time. Double-clicking the starter again brings back
the page of the copy that is running. If it says the copy runs in a text window without a page, that copy
was started with `--console`: close it first. If it says it is already starting in another window, the first
copy has not got its page up yet: it waits up to two minutes for it, and after that asks you to start it
again in a moment.

**The page takes a long time to come up.** `python tools/start_timing.py` shows how long each part of
starting takes on your computer, with the pretend game.

## The assistant (optional)

The page can include a helper you can ask questions in plain words, such as "fishing is on 1, my lure is on 2 and
lasts 10 minutes". It is switched off unless you turn it on, and everything else works without it.

1. Install [Ollama](https://ollama.com) and get a model: `ollama pull qwen3:8b` (about 5 GB).
2. On the page, open **Settings**, **AI assistant**, switch it on, save, and press **Check the connection**.

LM Studio works too: use `http://localhost:1234/v1` and the name of the model you loaded. A smaller model such
as `qwen3:4b` answers faster on a modest computer.

What it is sent, and what it is not:

- With each question it is sent your question, your settings, the session's counts, and the last lines of
  **Activity** with your user name and computer name taken out. **See what is shared** shows the exact text.
- It is never sent a picture, and it cannot see your screen.
- **On this computer** (an address such as `localhost`), nothing leaves your computer. The page shows a
  badge saying so.
- **On another computer**, the page says so, and nothing is sent until you press **Allow sending to this
  computer**. That permission is for that one address: change the address and it has to be given again.
  **Withdraw permission** takes it back. Checking the connection to another computer sends none of your
  information.

What it can and cannot do:

- It can only suggest. Nothing changes until you press **Apply these changes**, and what it suggests is
  checked the same way as what you type.
- It cannot change the stop key, the pause key, **Let go when I move the mouse**, or anything about the
  assistant itself, and it cannot switch a limit off. Change those yourself.
- It has no part in the fishing itself.

**It says it cannot reach the assistant.** Ollama or LM Studio is not running, or the address is wrong. Start
it and press **Check the connection**. Fishing is not affected.

**It says the model is not there.** Get it first (`ollama pull` with the model's name), or type the name of a
model you have.
