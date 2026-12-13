# How it keeps you safe

It presses keys and clicks in a game it cannot really understand. So it only acts when that is safe, it only
clicks what plausibly is a bite, and it stops and says why as soon as things stop looking like fishing.

## What it does about each risk

| What could go wrong | What it does |
|---|---|
| Keys or clicks land in another program | It only presses and clicks while the game is the window in front. Otherwise it waits. |
| You need the mouse back | Move it clearly and it pauses at once, before its next key press or click. A hand just resting on the mouse does not count. `F8` pauses and `F9` stops, as do the buttons on the page and pushing the mouse into a corner of the screen. |
| You need it to stop now | `F9` and **Stop** work from the moment you press **Start**, including while it is still loading. Every key press and click goes through one gate that checks for a stop first, so nothing is pressed or clicked after a stop. If a key press was already under way, the stop waits for it to finish, for up to a second, before saying it has stopped. |
| The stop key cannot be read | The bar at the top says so, in red, and tells you to use the **Stop** button. |
| It mistakes something else for a bite | It ignores anything in the first second after casting, at the edge of the game window, or the wrong size for a splash. If the game window moved, it skips the click. |
| It keeps clicking the same wrong thing | It stops when 3 "bites" in a row come within 2 seconds of casting, or when 4 of its last 8 clicks land on the very same spot. A real bobber does neither. |
| Something keeps interrupting the cast | It stops after 8 casts in 20 seconds instead of hammering the key. |
| Nothing bites any more (wrong key, a window opened, a fight) | It stops after 5 casts in a row with no bite. |
| A loading screen or a disconnect | It stops after a few seconds of black screen. |
| It is left running, or the bags fill up | You can set a limit on time or on clicks under **Settings**, **Session limits**. A time limit counts from the moment you press **Start**, through loading, waiting and pauses, and is checked before every key press and click. |
| A test cast goes wrong | A test cast presses your fishing key once. If it is interrupted it says so and ends; it never casts a second time by itself. |
| A picture shows something other than the game | A picture is only taken while the game is checked to be the window in front, and it is checked again right after. If either check fails, the picture is thrown away without being shown or kept. |
| It fails | It stops and says so on the page. The page keeps working. |

**It never tries to fix things by pressing more keys.** In the game, `Esc` closes an open window but opens the
menu when nothing is open, so a blind attempt to recover could make things worse. When in doubt it stops,
presses nothing further, and leaves the game to you.

## When it stops by itself

The page says why and shows what to do:

1. Look at the game. If a window popped up, close it with `Esc`.
2. If it clicked anything, open **What it clicked**. It keeps the last six clicks, each with the picture it was
   looking at and a box around what it clicked.
3. Press **Practice** before fishing again. In practice it only watches: you cast yourself, and it shows
   each spot where it sees a bite, without pressing or clicking anything. It is also the safest first run.
   Practice cannot know when you cast, so it shows every bite it sees; a real run is stricter and also ignores
   bites that come too soon after a cast. Practice always goes by the look of a bite, because spotting by
   movement needs the app's own cast to find the bobber.

## What it cannot do

- It cannot see what a click actually hit. It stops on the patterns in the table above: bites that come too
  soon, or that keep landing on the very same spot. Something that looks like a bite, shows up more than two
  seconds after each cast and moves around would keep being clicked and counted as a click on the bobber.
  **What it clicked** is how you would notice, so look at it after your first runs.
- By its look alone, it cannot tell your bobber from someone else's: where other people fish in view, it can
  click their bite instead of yours. By movement, and with both ways together, it goes by the bobber it found
  after your cast, and a bite anywhere else is left alone. That keeps theirs out unless one lands in the same
  moment as yours, or bites in the second or two before yours has been found.
- Spotting a bite by movement has only been tried against a simulation, not the game. Until it has proved
  itself for you, look at **What it clicked** after your first casts.
- It cannot see your bags, or whether a fish reached them. That is why the page counts **clicks on the
  bobber** and never catches. With full bags, or with Auto Loot switched off, it keeps casting and clicking,
  but nothing is kept, and the clicks keep counting. Make room first and set a limit on clicks or time.
- The two ways of spotting a bite are measured differently, and neither is a chance of being right. By its
  look, the vision model gives a score from 0 to 100. By movement, the page shows how many times stronger the
  movement was than what a bite takes.
- If you leave the chat box open in the game, its key presses are typed into it.
- On Windows, bringing the game to the front, and bringing the page back after a check or a test cast, may
  tap `Alt`. Practice does not do even that.
- All of this is tested against a pretend game and a test window, not the game itself. Do a short run while
  you watch before you trust it.

## Your information

- Nothing is sent to the internet. The page is served to your own computer only.
- A report is text only unless you tick **Also include pictures of my game**, and its text is shown to you
  before it is saved. Your user name, your computer's name and your home folder are taken out.
- A report covers one session. **Erase diagnostic history** removes what has been kept.
- The assistant is optional. It is never sent a picture. Sending to another computer needs your permission
  for that one address, and **See what is shared** shows the exact text first.
- The assistant can only suggest settings, which you apply yourself. It cannot change the stop key, the
  pause key, **Let go when I move the mouse** or its own permissions, and it cannot switch a limit off.
