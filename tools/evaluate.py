"""Measure how well bites are spotted, from pictures that already exist. Nothing is pressed or clicked,
and the screen is not looked at.

    python tools/evaluate.py scenarios                    a made-up lake in many situations (about 4 minutes)
    python tools/evaluate.py scenarios --full             more casts and the largest pictures (much longer)
    python tools/evaluate.py video fishing.mp4 --labels fishing.json     a recording you made, with its casts written down
    python tools/evaluate.py images shots/                screenshots with labels (a YOLO data set, or --labels, or --no-bites)
    python tools/evaluate.py report report.zip --bite 3=11.2    the pictures in a saved report, looked at again
    python tools/evaluate.py synthetic-set tryout/        write a small made-up labelled set to try "images" on
    python tools/evaluate.py synthetic-video tryout.avi   write a short made-up video and its labels to try "video" on
    python tools/evaluate.py compare before.json after.json     two saved results side by side

Add --json results.json to keep the numbers. docs/evaluation.md explains every number and file format.
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fishbot import evaluation  # noqa: E402
from fishbot.evaluation import EvaluationError, cast_table, percent, table  # noqa: E402
from fishbot.settings import SCAN_AREAS, Settings  # noqa: E402

DEFAULTS = Settings()
QUICK = {'seeds': 2, 'casts': 2}
FULL = {'seeds': 5, 'casts': 3}


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)

    def common(command, methods='movement'):
        command.add_argument('--json', metavar='FILE', help='also write the results to this file, to compare later')
        command.add_argument('--threads', type=int, default=DEFAULTS.cpu_threads, help='processor threads for the model')
        command.add_argument('--confidence', type=float, default=DEFAULTS.confidence,
                             help=f'how sure the model must be, as in the app (default {DEFAULTS.confidence})')
        if methods:
            command.add_argument('--methods', default=methods,
                                 help=f'how bites are spotted, one or more of movement, look, both (default {methods})')

    command = commands.add_parser('scenarios', help='the simulated lake and the pretend game in many situations')
    common(command)
    command.add_argument('--full', action='store_true', help='every scenario, with more casts each')
    command.add_argument('--only', metavar='GROUPS', help='only these groups, e.g. "water,lighting" (see --list)')
    command.add_argument('--match', metavar='TEXT', help='only scenarios with this in their name')
    command.add_argument('--seeds', type=int, help='how many different lakes (default 2, or 5 with --full)')
    command.add_argument('--casts', type=int, help='casts on each lake (default 2, or 3 with --full)')
    command.add_argument('--details', action='store_true', help='keep every single cast in the JSON file')
    command.add_argument('--list', action='store_true', help='list the scenarios and stop')

    command = commands.add_parser('video', help='a recorded video with its casts written down')
    common(command, methods='movement,look,both')
    command.add_argument('video')
    command.add_argument('--labels', required=True, metavar='FILE', help='the JSON file that says when the casts and bites were')
    command.add_argument('--looks-per-second', type=float, default=DEFAULTS.checks_per_second)
    command.add_argument('--scan-area', choices=list(SCAN_AREAS), default='full')
    command.add_argument('--crop', metavar='LEFT,TOP,WIDTH,HEIGHT', help='the game window inside the video, if it is not all of it')
    command.add_argument('--bite-window', type=float, default=evaluation.BITE_WINDOW_SEC,
                         help='how long after a bite began spotting it still counts, in seconds')
    command.add_argument('--name', help='what to call this recording in the results (default: its file name); give two '
                                        'recordings the same name to line them up with "compare"')

    command = commands.add_parser('images', help='labelled screenshots, for the model that spots a bite by its look')
    common(command, methods=None)
    command.add_argument('folder')
    command.add_argument('--labels', metavar='FILE', help='a JSON file with the boxes, instead of YOLO label files')
    command.add_argument('--no-bites', action='store_true', help='none of the pictures shows a bite: count false alarms only')
    command.add_argument('--scan-area', choices=list(SCAN_AREAS), default='full')
    command.add_argument('--details', action='store_true', help='keep every single picture in the JSON file')

    command = commands.add_parser('report', help='the pictures in a report saved from the page')
    common(command, methods='movement,look,both')
    command.add_argument('report')
    command.add_argument('--bite', action='append', default=[], metavar='CAST=SECONDS',
                         help='on this cast the fish really bit this long after the cast; may be given several times')
    command.add_argument('--no-bite', action='append', default=[], metavar='CAST', help='on this cast no fish bit')

    command = commands.add_parser('synthetic-set', help='write a small made-up labelled set, to try "images" on')
    command.add_argument('folder')
    command.add_argument('--count', type=int, default=40)
    command.add_argument('--seed', type=int, default=1)

    command = commands.add_parser('synthetic-video', help='write a short made-up video and its labels, to try "video" on')
    command.add_argument('video', help='where to write it; the name has to end in .avi')
    command.add_argument('--seed', type=int, default=1)

    command = commands.add_parser('compare', help='two saved results side by side')
    command.add_argument('before')
    command.add_argument('after')

    return parser.parse_args(argv)


def chosen_methods(text):
    methods = [name.strip() for name in text.split(',') if name.strip()]
    wrong = [name for name in methods if name not in evaluation.METHODS]
    if wrong or not methods:
        raise EvaluationError(f'--methods takes movement, look and both, separated by commas; not "{text}".')
    return methods


def check(args):
    """Numbers that make no sense are said so, before anything is run."""
    limits = {'seeds': (1, 1000), 'casts': (1, 1000), 'count': (1, 100000), 'threads': (1, 64),
              'looks_per_second': (0.5, 60), 'bite_window': (0.1, 30), 'confidence': (0.01, 0.99)}
    for name, (least, most) in limits.items():
        value = getattr(args, name, None)
        if value is not None and not least <= value <= most:
            raise EvaluationError(f'--{name.replace("_", "-")} has to be between {least} and {most}, not {value}.')


def detector_for(methods, threads):
    """The model, only if a chosen method looks with it. Movement alone needs none."""
    if all(method == 'movement' for method in methods):
        return None
    try:
        return evaluation.load_detector(threads)
    except Exception as error:
        raise EvaluationError(f'The vision model could not be loaded ({type(error).__name__}: {error}). '
                              'Spotting by movement needs no model: add --methods movement.') from None


def keep(args, command, settings, rows, notes=(), **more):
    if args.json:
        evaluation.write_results(args.json, evaluation.results(command, settings, rows, notes, **more))
        print(f'\nThe numbers are in {args.json}.')
    else:
        print('\nAdd --json results.json to keep these numbers and compare them with a later run.')


def explain_columns():
    print('\nhit: spotted in time and at the bobber.  false: spotted when or where there was no bite.  missed: a bite not spotted.')
    print('false alarms, no fish: the share of casts with no fish that set it off anyway.')
    print('The ranges are where the true share probably lies (95%), given how few casts there are.')
    print('late: seconds from the start of the bite to the look that spotted it.  bobber found: casts in which the movement')
    print('watcher found the bobber where it really was.  calm max: the strongest movement of the floating bobber;')
    print('bite min: the weakest bite that was spotted (1.0 is the line between the two).')


# ----- scenarios -----

def run_scenarios(args):
    listed = evaluation.scenarios()
    if args.list:
        print(table(['scenario', 'group', 'in the quick run'],
                    [[scenario.name, scenario.group, 'no' if scenario.full_only else 'yes'] for scenario in listed]))
        return 0

    methods = chosen_methods(args.methods)
    groups = None if not args.only else {name.strip().lower() for name in args.only.split(',')}
    known = {scenario.group for scenario in listed}
    if groups is not None and not groups <= {name.lower() for name in known}:
        raise EvaluationError(f'--only takes these groups: {", ".join(sorted(known))}.')
    chosen = [scenario for scenario in listed
              if (args.full or not scenario.full_only or (args.match and args.match.lower() in scenario.name.lower()))
              and (groups is None or scenario.group.lower() in groups)
              and (not args.match or args.match.lower() in scenario.name.lower())]
    if not chosen:
        raise EvaluationError('No scenario matches that. Use --list to see them all.')

    size = FULL if args.full else QUICK
    seeds = list(range(1, (args.seeds or size['seeds']) + 1))
    casts = args.casts or size['casts']
    detector = detector_for(methods, args.threads)

    print(f'{len(chosen)} scenarios, {len(seeds) * casts} casts each, spotting bites by: {", ".join(methods)}.')
    print('All of it is simulated: a moving scene made from one real screenshot, and the app\'s pretend game.')
    print('It shows how the detector behaves there. It does not show how it does in the real game.\n')
    started, rows = time.monotonic(), []
    for number, scenario in enumerate(chosen, start=1):
        for method in methods:
            print(f'  {number}/{len(chosen)}  {scenario.name}  ({method})', file=sys.stderr, flush=True)
            rows.append(evaluation.run_scenario(scenario, method, seeds, casts, detector, args.confidence, args.details))

    played = list(rows)
    for method in methods:
        rows.append(evaluation.total('all scenarios where a fish bites', [row for row in played if row['bites']], method))
        rows.append(evaluation.total('all scenarios where no fish bites', [row for row in played if not row['bites']], method))
        rows.append(evaluation.total('everything', played, method))
    rows = [row for row in rows if row['casts']]

    group = None
    for row in rows:
        if row['group'] != group:
            group = row['group']
            print(f'\n== {group} ==')
            print(cast_table([line for line in rows if line['group'] == group]))
    explain_columns()
    print(f'\nThat took {time.monotonic() - started:.0f} seconds.')
    keep(args, 'scenarios', {'seeds': seeds, 'casts_per_seed': casts, 'methods': methods, 'confidence': args.confidence,
                             'full': args.full, 'only': args.only, 'match': args.match, 'threads': args.threads,
                             'bite_window_sec': evaluation.BITE_WINDOW_SEC, 'place_tolerance': evaluation.PLACE_TOLERANCE},
         rows, ['Simulated scenes only. Not a measurement of the real game.'])
    return 0


# ----- a video -----

def run_video(args):
    methods = chosen_methods(args.methods)
    crop = None
    if args.crop:
        try:
            crop = tuple(int(value) for value in args.crop.split(','))
            if len(crop) != 4:
                raise ValueError
        except ValueError:
            raise EvaluationError('--crop takes four whole numbers: LEFT,TOP,WIDTH,HEIGHT.') from None

    frames = evaluation.VideoFrames(args.video, crop)
    truths = evaluation.read_cast_labels(args.labels, frames.length, offset=frames.crop[:2])
    detector = detector_for(methods, args.threads)
    print(f'{frames.path.name}: {frames.size[0]} x {frames.size[1]}, {frames.length:.1f} s at {frames.frames_per_second:.1f} '
          f'frames a second. {len(truths)} casts written down, {sum(1 for truth in truths if truth.bite_at is not None)} with a bite.\n')

    rows = []
    for method in methods:
        print(f'  looking by {method}...', file=sys.stderr, flush=True)
        rows.append(evaluation.evaluate_recording(
            frames, truths, method, args.name or frames.path.name, detector, args.looks_per_second, args.confidence,
            args.scan_area, args.bite_window, length=frames.length))
    print(cast_table(rows))
    for row in rows:
        print(f'\nCast by cast, by {row["method"]}:')
        print(table(['cast', 'cast at', 'bite after', 'spotted after', 'by', 'outcome', 'bobber found after', 'calm max', 'best score'],
                    [[cast['cast'], f'{cast["cast_at"]:.1f}', _seconds(cast['bite_after']), _seconds(cast['spotted_after']),
                      cast['by'] or '-', cast['outcome'], _seconds(cast['bobber_found_after']), f'{cast["calm_strength"]:.2f}',
                      f'{cast["best_score"] * 100:.0f}%'] for cast in row['cast_details']]))
    explain_columns()

    notes = []
    if frames.longest_gap > 0.25:
        notes.append(f'This video stood still for up to {frames.longest_gap:.2f} s between two frames, so a bite can have been '
                     'seen that much later than it happened. A recording at a steady 30 or 60 frames a second avoids that.')
    if any(truth.bobber is None for truth in truths if truth.bite_at is not None):
        notes.append('Where no bobber position was written down, the place of a spotted bite was not checked.')
    for note in notes:
        print(f'\nNote: {note}')
    keep(args, 'video', {'video': frames.path.name, 'labels': str(args.labels), 'methods': methods, 'crop': list(frames.crop),
                         'looks_per_second': args.looks_per_second, 'confidence': args.confidence, 'scan_area': args.scan_area,
                         'bite_window_sec': args.bite_window, 'place_tolerance': evaluation.PLACE_TOLERANCE,
                         'threads': args.threads}, rows, notes)
    frames.close()
    return 0


def _seconds(value):
    return '-' if value is None else f'{value:.2f} s'


# ----- screenshots -----

def run_images(args):
    items, notes = evaluation.find_labelled(args.folder, args.labels, args.no_bites)
    detector = detector_for(['look'], args.threads)
    thresholds = sorted({*evaluation.DEFAULT_THRESHOLDS, args.confidence})
    print(f'{len(items)} pictures, {sum(1 for item in items if item.boxes)} of them labelled with a splash. '
          f'Looking at each one the way the app does...\n', flush=True)
    rows, calibration, details, unreadable, speed = evaluation.evaluate_images(items, detector, thresholds, args.scan_area)
    if not details:
        raise EvaluationError('None of the pictures could be read.')

    print(table(['how sure it must be', 'pictures', 'with a splash', 'hit', 'false', 'missed', 'precision (range)',
                 'recall (range)', 'false alarms on pictures without (range)'],
                [[f'{row["threshold"] * 100:.0f}%{"  <- the app" if abs(row["threshold"] - args.confidence) < 1e-9 else ""}',
                  row['pictures'], row['with_a_splash'], row['tp'], row['fp'], row['fn'],
                  percent(row['precision'], row['precision_range']), percent(row['recall'], row['recall_range']),
                  f'{row["false_alarms_on_pictures_without"]}/{row["without"]}'
                  + ('' if not row['without'] else f'  {percent(row["false_alarm_rate"], row["false_alarm_rate_range"])}')]
                 for row in rows]))
    at_the_app = next(row for row in rows if abs(row['threshold'] - args.confidence) < 1e-9)
    if at_the_app['held_back']:
        print('\nSure sightings the app would still not click, at its setting: '
              + '; '.join(f'{count} x {reason}' for reason, count in at_the_app['held_back'].items()) + '.')

    print('\nDoes the score mean what it says? The surest thing in each picture, by its score:')
    print(table(['score', 'pictures', 'mean score', 'share that was a splash'],
                [[f'{step["from"] * 100:.0f}-{step["to"] * 100:.0f}%', step['pictures'], f'{step["mean_score"] * 100:.1f}%',
                  f'{step["share_right"] * 100:.0f}%'] for step in calibration['steps']]))
    print(f'On average the score is off by {calibration["gap"] * 100:.0f} points '
          '(0 would mean a score of 80% is right 80% of the time).')
    if not calibration['enough_to_mean_something']:
        note = (f'Only {calibration["right"]} of these pictures have a splash that the model\'s surest box is on. That is too few '
                f'to say anything about the score: with fewer than {evaluation.MIN_POSITIVES_FOR_CALIBRATION}, the table above '
                'is an illustration, not a measurement.')
        notes.append(note)
    if unreadable:
        notes.append(f'{len(unreadable)} picture(s) could not be read and were left out: {", ".join(unreadable[:5])}'
                     f'{"..." if len(unreadable) > 5 else ""}')
    if speed:
        print(f'\nThe model took {speed["median"]:.0f} ms per picture on this computer (median; slowest {speed["max"]:.0f} ms).')
    for note in notes:
        print(f'\nNote: {note}')
    keep(args, 'images', {'folder': str(args.folder), 'labels': args.labels, 'no_bites': args.no_bites,
                          'confidence': args.confidence, 'scan_area': args.scan_area, 'threads': args.threads},
         rows, notes, calibration=calibration, model_ms_per_picture=speed,
         **({'pictures': details} if args.details else {}))
    return 0


# ----- a saved report -----

def run_report(args):
    methods = chosen_methods(args.methods)
    bites = {}
    for entry in args.bite:
        name, _, seconds = entry.partition('=')
        try:
            bites[name] = float(seconds)
        except ValueError:
            raise EvaluationError(f'--bite takes CAST=SECONDS, for example --bite 3=11.2; not "{entry}".') from None
    bites.update({name: None for name in args.no_bite})

    casts = evaluation.read_report(args.report)
    detector = detector_for(methods, args.threads)
    width, height = casts[0].size
    print(f'{len(casts)} casts with pictures, each picture {width} x {height} as kept in the report '
          '(smaller than the game was on screen, so the model may see less in them than it did live).\n')

    rows = []
    for method in methods:
        lines, summary = evaluation.evaluate_report(casts, method, detector, args.confidence, bites)
        print(f'Looked at again, by {method}:')
        print(table(['cast', 'pictures', 'then', 'now', 'bobber found after', 'calm max', 'best score', 'really', 'outcome'],
                    [[line['cast'], line['pictures'],
                      '-' if line['then'] is None else f'{line["then"][1]} at {line["then"][0]:.2f} s',
                      '-' if line['spotted_after'] is None else f'{line["by"]} at {line["spotted_after"]:.2f} s',
                      _seconds(line['bobber_found_after']), f'{line["calm_strength"]:.2f}', f'{line["best_score"] * 100:.0f}%',
                      'not said' if line['outcome'] == 'not labelled' else
                      ('no fish' if line['bite_after'] is None else f'bite at {line["bite_after"]:.2f} s'),
                      line['outcome']] for line in lines]))
        print()
        if summary is not None:
            rows.append({**summary, 'cast_details': lines})
        else:
            rows.append({'name': 'the casts in the report', 'group': 'report', 'method': method, 'cast_details': lines})
    scored = [row for row in rows if 'tp' in row]
    if scored:
        print(cast_table(scored))
        explain_columns()
    else:
        print('To have it counted, say what really happened: --bite 3=11.2 (on cast 3 the fish bit 11.2 s after the cast) '
              'or --no-bite 3.')
    print('\n"then" is what the app made of the cast when it happened; "now" is what this version makes of the same pictures.')
    keep(args, 'report', {'report': Path(args.report).name, 'methods': methods, 'confidence': args.confidence,
                          'bites': bites, 'threads': args.threads}, rows)
    return 0


# ----- comparing -----

def run_compare(args):
    before, after = evaluation.read_results(args.before), evaluation.read_results(args.after)
    result = evaluation.compare(before, after)
    print(f'before: {args.before}  ({before["command"]}, version {before["app_version"]}, made {before["made_at"]})')
    print(f'after:  {args.after}  ({after["command"]}, version {after["app_version"]}, made {after["made_at"]})\n')
    if before['settings'] != after['settings']:
        print('Note: the two runs did not use the same settings, so differences may come from that.\n')

    def change(old, new, form):
        if old is None and new is None:
            return '-'
        return f'{form(old)} -> {form(new)}'

    lines, unchanged = [], 0
    for pair in result['pairs']:
        old, new = pair['before'], pair['after']
        if 'tp' not in old or 'tp' not in new:
            continue
        old_late, new_late = (old.get('latency_sec') or {}).get('median'), (new.get('latency_sec') or {}).get('median')
        counted = [row.get('casts', row.get('pictures')) for row in (old, new)]     # casts, or pictures for screenshots
        same = (old['tp'], old['fp'], old['fn']) == (new['tp'], new['fp'], new['fn'])
        # "Exactly the same" also wants every cast to end the same way and every bite spotted just as late.
        exact = same and all(old.get(part) == new.get(part) for part in ('outcomes', 'latencies', 'bobber_found'))
        unchanged += exact
        lines.append([pair['name'], pair['method'], change(*counted, str),
                      change(old['fp'], new['fp'], str), change(old['fn'], new['fn'], str),
                      change(old['precision'], new['precision'], percent), change(old['recall'], new['recall'], percent),
                      change(old_late, new_late, lambda value: '-' if value is None else f'{value:.2f}'),
                      ', '.join(pair['beyond_chance'])
                      or ('same' if exact else 'same counts, not as late' if same else 'within chance')])
    print(table(['what', 'by', 'casts', 'false', 'missed', 'precision', 'recall', 'late: median s', 'more than chance?'], lines))
    for title, names in (('Only in the first file', result['only_before']), ('Only in the second file', result['only_after'])):
        if names:
            print(f'\n{title}: ' + '; '.join(f'{name} ({method})' for name, method in names))
    print(f'\n{unchanged} of {len(lines)} rows are exactly the same: the same hits, false alarms and misses, '
          'and every bite spotted just as late.')
    if unchanged == len(lines) and lines and not result['only_before'] and not result['only_after']:
        print('Nothing changed between the two runs.')
    print('"within chance" means the two ranges overlap: with this few casts, the difference could be luck.')
    return 0


def main(argv=None):
    args = parse_arguments(argv)
    try:
        check(args)
        if args.command == 'scenarios':
            return run_scenarios(args)
        if args.command == 'video':
            return run_video(args)
        if args.command == 'images':
            return run_images(args)
        if args.command == 'report':
            return run_report(args)
        if args.command == 'synthetic-set':
            count = evaluation.make_synthetic_set(args.folder, args.count, args.seed)
            print(f'Wrote {count} made-up pictures with their labels to {args.folder}. None of them is a real bite.')
            print(f'Try: python tools/evaluate.py images {args.folder}')
            return 0
        if args.command == 'synthetic-video':
            labels = evaluation.make_synthetic_video(args.video, args.seed)
            print(f'Wrote a made-up video to {args.video} and its labels to {labels}. It is not the real game.')
            print(f'Try: python tools/evaluate.py video {args.video} --labels {labels}')
            return 0
        return run_compare(args)
    except EvaluationError as error:
        print(f'\n{error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
