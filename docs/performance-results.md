# Before and after: measured results

This page is written by `tools/benchmark.py`. Do not edit it by hand: run the tool again instead. [How to read it](performance.md).

Note from whoever measured: Made with: python tools/benchmark.py --before OLD_COPY --rounds 3, on a shared 4-core cloud machine. Before is version 2.0.0 as it was; after is version 2.1.0. Nothing else was started on the machine while it measured, and the line below shows the load that was there all the same. These are the numbers of that small machine, not of yours: run Measure speed on the page for your own.

Before: **before** (version 2.0.0, commit ab153db, measured 2026-12-13 06:52:55)

After: **after** (version 2.1.0, commit ed8d550, measured 2026-12-13 06:52:55)

Machine: Linux-6.18.44-fc-v1607-x86_64-with-glibc2.39, x86_64, 4 cores; Python 3.13.18, ONNX Runtime 1.32.0, OpenCV 5.1.0, NumPy 2.5.5.

Pictures: example.png, enlarged to each size. Nothing was captured, pressed or clicked; the operating system's own capture is not in these numbers.

Other work on the machine while measuring (jobs waiting, 1-minute average; 0 is an idle machine): before 0.3 to 2.1, after 0.4 to 2.0.

### One look, start to finish

Middle value of 3 runs each. "Spread" is how far apart runs of the very same code were: a change smaller than that is noise.

| Game window | Bites spotted | One look, usual (ms) | Change | 19 in 20 within (ms) | Looks a second made | Looks dropped | Processor (% of one core) | Memory (MB) | Spread (ms) |
|---|---|---|---|---|---|---|---|---|---|
| 1920 x 1080 | both ways | 206.0 → 193.1 | -6% | 216.9 → 201.2 | 4.7 → 5.0 of 5 | 3 → 0 | 182 → 187 | 315 → 314 | 3.1 → 0.8 |
| 1920 x 1080 | by movement | 17.3 → 7.8 | -55% | 18.9 → 8.8 | 5.0 → 5.0 of 5 | 0 → 0 | 15 → 10 | 117 → 99 | 0.9 → 1.4 |
| 1920 x 1080 | by its look | 197.1 → 185.3 | -6% | 205.8 → 190.2 | 4.9 → 5.0 of 5 | 1 → 0 | 185 → 182 | 321 → 312 | 18.2 → 4.8 |
| 2560 x 1440 | both ways | 225.5 → 208.9 | -7% | 245.8 → 217.2 | 4.2 → 4.7 of 5 | 7 → 3 | 177 → 186 | 350 → 339 | 6.6 → 12.4 |
| 2560 x 1440 | by movement | 31.2 → 12.1 | -61% | 33.9 → 13.7 | 5.0 → 5.0 of 5 | 0 → 0 | 20 → 12 | 139 → 121 | 2.3 → 0.3 |
| 2560 x 1440 | by its look | 209.3 → 186.2 | -11% | 220.8 → 199.6 | 4.6 → 5.0 of 5 | 4 → 0 | 182 → 184 | 330 → 326 | 11.8 → 1.8 |
| 3840 x 2160 | both ways | 266.7 → 216.5 | -19% | 279.7 → 239.8 | 3.5 → 4.5 of 5 | 14 → 4 | 166 → 184 | 439 → 422 | 8.2 → 4.9 |
| 3840 x 2160 | by movement | 68.3 → 25.3 | -63% | 75.6 → 26.7 | 4.9 → 5.0 of 5 | 1 → 0 | 48 → 24 | 205 → 187 | 4.3 → 2.2 |
| 3840 x 2160 | by its look | 234.0 → 192.1 | -18% | 254.7 → 208.7 | 4.0 → 4.9 of 5 | 10 → 0 | 174 → 191 | 413 → 397 | 10.2 → 4.7 |
| 7680 x 2160 | both ways | 525.5 → 397.8 | -24% | 564.9 → 417.4 | 1.8 → 2.4 of 5 | 33 → 26 | 161 → 195 | 528 → 542 | 21.6 → 5.8 |
| 7680 x 2160 | by movement | 141.3 → 24.2 | -83% | 152.1 → 30.1 | 4.8 → 5.0 of 5 | 2 → 0 | 79 → 50 | 292 → 275 | 7.7 → 1.4 |
| 7680 x 2160 | by its look | 491.2 → 387.2 | -21% | 523.8 → 414.4 | 2.0 → 2.5 of 5 | 30 → 25 | 170 → 190 | 486 → 490 | 25.5 → 31.0 |

### Where the time of a look goes (ms, usual value)

| Game window | Bites spotted | Capture processing | Black-picture check | Preprocessing | Inference | Postprocessing | Movement: finding the bobber | Movement: watching the bobber | Keeping the look for a report | Drawing the preview |
|---|---|---|---|---|---|---|---|---|---|---|
| 1920 x 1080 | both ways | 9.86 → 0.16 | 0.23 → 0.14 | 1.02 → 1.00 | 182.6 → 182.9 | 0.87 → 0.87 | 7.07 → 7.47 | 7.50 → 7.18 | 3.90 → 2.18 | 2.77 → 1.82 |
| 1920 x 1080 | by movement | 9.97 → 0.16 | 0.23 → 0.14 | – | – | – | 7.04 → 6.85 | 7.31 → 7.29 | 3.77 → 2.21 | 2.79 → 1.80 |
| 1920 x 1080 | by its look | 9.70 → 0.16 | 0.23 → 0.14 | 0.98 → 0.99 | 186.9 → 183.8 | 0.87 → 0.87 | – | – | 3.89 → 2.15 | 2.85 → 1.79 |
| 2560 x 1440 | both ways | 17.1 → 0.3 | 0.42 → 0.25 | 0.96 → 0.98 | 183.9 → 182.7 | 0.86 → 0.87 | 11.2 → 11.2 | 11.4 → 11.4 | 2.86 → 2.83 | 4.23 → 3.86 |
| 2560 x 1440 | by movement | 17.3 → 0.3 | 0.41 → 0.26 | – | – | – | 10.9 → 11.3 | 11.4 → 11.2 | 2.78 → 2.81 | 4.16 → 3.85 |
| 2560 x 1440 | by its look | 18.1 → 0.3 | 0.42 → 0.26 | 0.99 → 1.02 | 186.2 → 185.1 | 0.87 → 0.86 | – | – | 2.84 → 2.85 | 4.23 → 3.81 |
| 3840 x 2160 | both ways | 42.3 → 0.8 | 0.92 → 0.59 | 1.02 → 1.01 | 187.4 → 188.7 | 0.87 → 0.87 | 24.2 → 23.6 | 24.0 → 24.1 | 12.1 → 4.3 | 7.40 → 6.06 |
| 3840 x 2160 | by movement | 46.0 → 0.7 | 0.94 → 0.58 | – | – | – | 22.9 → 23.2 | 24.2 → 23.0 | 11.3 → 4.3 | 7.88 → 6.05 |
| 3840 x 2160 | by its look | 44.0 → 0.7 | 0.92 → 0.56 | 1.01 → 1.00 | 186.4 → 186.9 | 0.86 → 0.86 | – | – | 10.8 → 4.3 | 8.27 → 5.79 |
| 7680 x 2160 | both ways | 95.6 → 4.9 | 1.81 → 1.15 | 1.93 → 1.96 | 372.7 → 364.4 | 1.75 → 1.75 | 49.0 → 17.2 | 47.1 → 17.5 | 14.0 → 14.1 | 23.0 → 6.5 |
| 7680 x 2160 | by movement | 92.1 → 3.8 | 1.87 → 1.13 | – | – | – | 45.5 → 16.4 | 44.0 → 17.1 | 14.4 → 14.3 | 22.3 → 6.6 |
| 7680 x 2160 | by its look | 90.8 → 4.9 | 1.78 → 1.15 | 1.97 → 1.95 | 382.8 → 367.4 | 1.74 → 1.74 | – | – | 14.1 → 13.9 | 22.8 → 6.5 |

### The model and the memory

| Game window | Bites spotted | Model loaded | ONNX Runtime loaded | Model ready after (ms) | Memory the model added (MB) | Threads at the end |
|---|---|---|---|---|---|---|
| 1920 x 1080 | both ways | yes → yes | yes → yes | 203 → 231 | 216 → 235 | 11 → 11 |
| 1920 x 1080 | by movement | no → no | yes → no | n/a → n/a | n/a → n/a | 10 → 10 |
| 1920 x 1080 | by its look | yes → yes | yes → yes | 206 → 233 | 216 → 236 | 11 → 11 |
| 2560 x 1440 | both ways | yes → yes | yes → yes | 207 → 236 | 221 → 247 | 11 → 11 |
| 2560 x 1440 | by movement | no → no | yes → no | n/a → n/a | n/a → n/a | 10 → 10 |
| 2560 x 1440 | by its look | yes → yes | yes → yes | 222 → 250 | 221 → 245 | 11 → 11 |
| 3840 x 2160 | both ways | yes → yes | yes → yes | 207 → 237 | 204 → 229 | 11 → 11 |
| 3840 x 2160 | by movement | no → no | yes → no | n/a → n/a | n/a → n/a | 10 → 10 |
| 3840 x 2160 | by its look | yes → yes | yes → yes | 207 → 239 | 204 → 230 | 11 → 11 |
| 7680 x 2160 | both ways | yes → yes | yes → yes | 251 → 297 | 220 → 246 | 11 → 11 |
| 7680 x 2160 | by movement | no → no | yes → no | n/a → n/a | n/a → n/a | 10 → 10 |
| 7680 x 2160 | by its look | yes → yes | yes → yes | 232 → 285 | 217 → 243 | 11 → 11 |

### Starting and stopping a session, over and over (pretend game)

| Bites spotted | Sessions | Model loaded | First Start to first cast (ms) | Later Starts to first cast (ms, usual) | Memory after the first session (MB) | Memory after the last (MB) | Threads after the first → last |
|---|---|---|---|---|---|---|---|
| both ways | 5 → 5 | yes → yes | 1403 → 1454 | 1169 → 1168 | 286 → 305 | 294 → 314 | before 11 → 11; after 11 → 11 |
| by movement | 5 → 5 | yes → no | 1416 → 1177 | 1168 → 1170 | 286 → 57 | 294 → 62 | before 11 → 11; after 10 → 10 |
