"""Run the detector again over the pictures in a report, to see what it makes of a cast.

    python tools/replay_report.py wow-fish-yolo-report-....zip [folder for marked-up pictures]

A report (the page's "Save a report") holds the last casts as small pictures. This prints, for
every picture, how sure the detector was when it happened and how sure it is now, and where it
looked. With a folder given, it also saves each cast's surest pictures with the box drawn in.

The report has to have been saved with its pictures. To have the casts counted as well (spotted in
time or not, by each way of spotting a bite), use: python tools/evaluate.py report <the same file>
"""
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from fishbot.detector import SplashDetector  # noqa: E402
from fishbot.motion import BobberWatcher  # noqa: E402

SUREST_SAVED = 6


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    try:
        archive = zipfile.ZipFile(sys.argv[1])
    except (OSError, zipfile.BadZipFile) as error:
        print(f'{sys.argv[1]} could not be opened as a report ({error}).', file=sys.stderr)
        return 2
    names = archive.namelist()
    if not any(name.startswith('casts/') and name.lower().endswith('.jpg') for name in names):
        # Nothing to run the detector on. Say so, rather than print empty tables.
        if 'report.txt' in names:
            print(archive.read('report.txt').decode('utf-8', 'replace').split('== What it has been doing ==')[0])
        print('This report holds no pictures of casts: it was saved without them, or no cast had been made yet.\n'
              'There is nothing to look at again. Save a report with the pictures included, and use that.', file=sys.stderr)
        return 2
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)

    words = archive.read('report.txt').decode('utf-8', 'replace')
    for heading in ('== Activity ==', '== What it has been doing =='):  # the second is from 2.0 and earlier
        words = words.split(heading)[0]
    print(words)
    casts = sorted({name.split('/')[1] for name in archive.namelist() if name.startswith('casts/') and name.count('/') == 2})
    if not casts:
        print('This report holds no pictures, so there is nothing to look at again. A report is text only unless\n'
              '"Also include pictures of my game" was ticked when it was saved.')
        return 0
    detector = SplashDetector(threads=2)

    for cast in casts:
        looks = json.loads(archive.read(f'casts/{cast}/looks.json'))
        pictures = sorted(name for name in archive.namelist() if name.startswith(f'casts/{cast}/') and name.endswith('.jpg'))
        if not pictures:
            print(f'\n{cast}: no pictures were kept for this cast.')
            continue
        print(f'\n{cast}: {len(pictures)} pictures')
        print('  seconds   look: then    now   box now (x1, y1, x2, y2)       | movement: then           now                 held back')
        replayed = []
        watcher, cast_made = BobberWatcher(), False
        for look, name in zip(looks, pictures):
            frame = cv2.imdecode(np.frombuffer(archive.read(name), dtype=np.uint8), cv2.IMREAD_COLOR)
            found = detector.detect(frame)
            replayed.append((found.score, look, name, frame, found))

            # The bobber watcher again, fed the same way: pictures from before the cast first.
            if look['seconds'] < 0:
                watcher.before_cast(frame)
                now = 'before the cast'
            else:
                if not cast_made:
                    watcher.cast_started()
                    cast_made = True
                movement = watcher.look(frame, look['seconds'])
                where = '' if movement.bobber is None else f' bobber at ({movement.bobber[0]:.0f}, {movement.bobber[1]:.0f})'
                now = f'{movement.phase} {movement.strength * 100:4.0f}%{" BITE" if movement.bite else ""}{where}'
            then = look.get('movement')
            then = '-' if then is None else f'{then["phase"]} {then["share_of_a_bite"] * 100:4.0f}%{" BITE" if then["bite"] else ""}'
            print(f'  {look["seconds"]:7.2f}  {look["score"] * 100:9.1f}%  {found.score * 100:5.1f}%  '
                  f'({found.x1:6.1f}, {found.y1:6.1f}, {found.x2:6.1f}, {found.y2:6.1f}) | {then:18s} {now:34s} {look["held_back_because"]}')

        if out is not None:
            for score, look, name, frame, found in sorted(replayed, key=lambda item: -item[0])[:SUREST_SAVED]:
                cv2.rectangle(frame, (int(found.x1), int(found.y1)), (int(found.x2), int(found.y2)), (40, 180, 255), 1)
                cv2.imwrite(str(out / f'{cast}-{look["seconds"]:05.2f}s-{round(score * 100):02d}pct.png'), frame)
    return 0


if __name__ == '__main__':
    sys.exit(main())
