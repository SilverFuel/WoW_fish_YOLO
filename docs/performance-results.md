# Before and after: measured results

This page is written by `tools/benchmark.py`. Do not edit it by hand: run the tool again instead. [How to read it](performance.md).

Note from whoever measured: A check that the tool works, not a verdict. Made with: python tools/benchmark.py --before OLD_COPY --rounds 2, on a shared 4-core cloud machine that was busy with other jobs the whole time. Both copies hold the same application code (the newer one only adds this tool), so every difference between before and after on this page is noise. Measure again on a quiet computer before drawing any conclusion.

Before: **before** (version 2.0.0, commit ab153db, measured 2026-12-13 04:01:53)

After: **after** (version 2.0.0, commit 0bc7db6, measured 2026-12-13 04:01:53)

Machine: Linux-6.18.44-fc-v1607-x86_64-with-glibc2.39, x86_64, 4 cores; Python 3.13.18, ONNX Runtime 1.32.0, OpenCV 5.1.0, NumPy 2.5.5.

Pictures: example.png, enlarged to each size. Nothing was captured, pressed or clicked; the operating system's own capture is not in these numbers.

Other work on the machine while measuring (jobs waiting, 1-minute average; 0 is an idle machine): before 1.3 to 8.2, after 1.3 to 8.1.

### One look, start to finish

Middle value of 2 runs each. "Spread" is how far apart runs of the very same code were: a change smaller than that is noise.

| Game window | Bites spotted | One look, usual (ms) | Change | 19 in 20 within (ms) | Looks a second made | Looks dropped | Processor (% of one core) | Memory (MB) | Spread (ms) |
|---|---|---|---|---|---|---|---|---|---|
| 1920 x 1080 | both ways | 269.1 → 211.2 | -22% | 419.5 → 310.8 | 3.7 → 3.8 of 5 | 12 → 11 | 156 → 164 | 311 → 322 | 116.6 → 7.1 |
| 1920 x 1080 | by movement | 18.4 → 19.6 | +6% | 20.7 → 22.9 | 5.0 → 5.0 of 5 | 0 → 0 | 15 → 16 | 116 → 116 | 0.2 → 1.5 |
| 1920 x 1080 | by its look | 214.6 → 210.2 | -2% | 354.7 → 241.6 | 4.0 → 4.6 of 5 | 10 → 3 | 167 → 184 | 313 → 315 | 16.4 → 13.1 |
| 2560 x 1440 | both ways | 238.4 → 237.4 | -0% | 256.8 → 252.8 | 4.1 → 4.1 of 5 | 8 → 9 | 177 → 177 | 361 → 343 | 10.7 → 2.9 |
| 2560 x 1440 | by movement | 30.3 → 31.8 | +5% | 33.4 → 35.3 | 5.0 → 4.9 of 5 | 0 → 0 | 21 → 20 | 138 → 138 | 1.2 → 1.6 |
| 2560 x 1440 | by its look | 227.7 → 220.2 | -3% | 257.2 → 308.8 | 3.9 → 4.2 of 5 | 11 → 8 | 169 → 173 | 351 → 327 | 15.5 → 18.9 |
| 3840 x 2160 | both ways | 299.2 → 269.0 | -10% | 415.7 → 295.4 | 3.1 → 3.3 of 5 | 19 → 16 | 156 → 161 | 437 → 426 | 5.3 → 7.3 |
| 3840 x 2160 | by movement | 74.1 → 73.8 | -0% | 88.5 → 82.9 | 4.9 → 4.9 of 5 | 1 → 1 | 52 → 53 | 204 → 204 | 0.0 → 3.2 |
| 3840 x 2160 | by its look | 247.0 → 237.7 | -4% | 276.0 → 253.5 | 3.5 → 3.8 of 5 | 14 → 12 | 171 → 172 | 412 → 413 | 12.0 → 2.1 |
| 7680 x 2160 | both ways | 741.4 → 643.2 | -13% | 780.0 → 823.0 | 1.5 → 1.4 of 5 | 36 → 37 | 154 → 146 | 527 → 527 | 393.4 → 111.3 |
| 7680 x 2160 | by movement | 152.4 → 153.5 | +1% | 170.2 → 168.6 | 4.7 → 4.7 of 5 | 2 → 2 | 88 → 88 | 292 → 292 | 4.6 → 5.1 |
| 7680 x 2160 | by its look | 576.1 → 605.1 | +5% | 695.4 → 924.0 | 1.5 → 1.2 of 5 | 34 → 38 | 143 → 110 | 479 → 481 | 156.8 → 123.7 |

### Where the time of a look goes (ms, usual value)

| Game window | Bites spotted | Capture processing | Black-picture check | Preprocessing | Inference | Postprocessing | Movement: finding the bobber | Movement: watching the bobber | Keeping the look for a report | Drawing the preview |
|---|---|---|---|---|---|---|---|---|---|---|
| 1920 x 1080 | both ways | 11.1 → 10.3 | 0.23 → 0.23 | 1.18 → 1.02 | 190.8 → 205.8 | 0.88 → 0.88 | 7.65 → 7.36 | 7.86 → 7.70 | 4.23 → 4.68 | 3.81 → 3.82 |
| 1920 x 1080 | by movement | 9.8 → 10.8 | 0.23 → 0.24 | – | – | – | 8.16 → 9.29 | 7.44 → 8.42 | 5.27 → 4.21 | 4.80 → 5.57 |
| 1920 x 1080 | by its look | 10.9 → 11.2 | 0.23 → 0.24 | 1.03 → 1.18 | 232.2 → 205.3 | 0.88 → 0.88 | – | – | 4.08 → 4.12 | 4.97 → 4.79 |
| 2560 x 1440 | both ways | 19.6 → 20.0 | 0.42 → 0.42 | 1.05 → 1.12 | 197.6 → 186.6 | 0.88 → 0.85 | 13.8 → 11.7 | 13.0 → 12.1 | 2.99 → 2.87 | 8.05 → 5.93 |
| 2560 x 1440 | by movement | 19.0 → 19.1 | 0.43 → 0.43 | – | – | – | 12.5 → 11.4 | 11.9 → 11.7 | 2.85 → 2.80 | 4.12 → 5.90 |
| 2560 x 1440 | by its look | 19.0 → 18.6 | 0.43 → 0.43 | 1.08 → 1.09 | 189.8 → 191.5 | 0.87 → 0.87 | – | – | 2.82 → 2.88 | 6.10 → 7.71 |
| 3840 x 2160 | both ways | 49.1 → 45.8 | 0.93 → 0.92 | 1.06 → 1.08 | 196.4 → 191.9 | 0.87 → 0.87 | 29.3 → 30.0 | 27.1 → 25.7 | 12.6 → 11.4 | 13.1 → 9.6 |
| 3840 x 2160 | by movement | 44.8 → 46.3 | 0.92 → 0.92 | – | – | – | 28.4 → 24.8 | 27.6 → 26.9 | 12.3 → 12.2 | 12.8 → 10.5 |
| 3840 x 2160 | by its look | 46.9 → 45.2 | 0.95 → 0.90 | 1.09 → 1.07 | 195.6 → 188.5 | 0.88 → 0.87 | – | – | 12.6 → 13.3 | 14.6 → 12.5 |
| 7680 x 2160 | both ways | 89.6 → 95.7 | 1.79 → 1.88 | 2.18 → 2.18 | 413.2 → 428.1 | 1.76 → 1.75 | 53.3 → 48.2 | 46.3 → 50.0 | 14.2 → 14.6 | 25.7 → 29.6 |
| 7680 x 2160 | by movement | 97.5 → 98.8 | 1.83 → 1.82 | – | – | – | 59.6 → 56.0 | 51.4 → 52.8 | 14.5 → 14.2 | 39.5 → 36.4 |
| 7680 x 2160 | by its look | 93.1 → 93.8 | 1.85 → 1.86 | 2.10 → 2.21 | 441.8 → 563.5 | 1.88 → 1.77 | – | – | 14.3 → 14.1 | 36.3 → 38.2 |

### The model and the memory

| Game window | Bites spotted | Model loaded | ONNX Runtime loaded | Model ready after (ms) | Memory the model added (MB) | Threads at the end |
|---|---|---|---|---|---|---|
| 1920 x 1080 | both ways | yes → yes | yes → yes | 271 → 210 | 215 → 215 | 11 → 11 |
| 1920 x 1080 | by movement | no → no | yes → yes | n/a → n/a | n/a → n/a | 10 → 10 |
| 1920 x 1080 | by its look | yes → yes | yes → yes | 233 → 225 | 214 → 216 | 11 → 11 |
| 2560 x 1440 | both ways | yes → yes | yes → yes | 217 → 212 | 221 → 220 | 11 → 11 |
| 2560 x 1440 | by movement | no → no | yes → yes | n/a → n/a | n/a → n/a | 10 → 10 |
| 2560 x 1440 | by its look | yes → yes | yes → yes | 222 → 222 | 221 → 221 | 11 → 11 |
| 3840 x 2160 | both ways | yes → yes | yes → yes | 263 → 219 | 202 → 203 | 11 → 11 |
| 3840 x 2160 | by movement | no → no | yes → yes | n/a → n/a | n/a → n/a | 10 → 10 |
| 3840 x 2160 | by its look | yes → yes | yes → yes | 221 → 214 | 204 → 204 | 11 → 11 |
| 7680 x 2160 | both ways | yes → yes | yes → yes | 226 → 248 | 219 → 219 | 11 → 11 |
| 7680 x 2160 | by movement | no → no | yes → yes | n/a → n/a | n/a → n/a | 10 → 10 |
| 7680 x 2160 | by its look | yes → yes | yes → yes | 245 → 259 | 218 → 218 | 11 → 11 |

### Starting and stopping a session, over and over (pretend game)

| Bites spotted | Sessions | Model loaded | First Start to first cast (ms) | Later Starts to first cast (ms, usual) | Memory after the first session (MB) | Memory after the last (MB) | Threads after the first → last |
|---|---|---|---|---|---|---|---|
| both ways | 5 → 5 | yes → yes | 1416 → 1411 | 1166 → 1170 | 287 → 282 | 295 → 290 | before 11 → 11; after 11 → 11 |
| by movement | 5 → 5 | yes → yes | 1501 → 1415 | 1177 → 1172 | 285 → 286 | 294 → 294 | before 11 → 11; after 11 → 11 |
