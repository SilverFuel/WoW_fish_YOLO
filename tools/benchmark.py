"""Measure how fast this computer can look at the game, without a game: python tools/benchmark.py

Nothing is captured, pressed or clicked. Made-up pictures the size of a game window go through
the code the app runs for every look, and the time, processor and memory that takes are written
down. See docs/performance.md for how to read the numbers.

    python tools/benchmark.py                           every size and every way of spotting a bite
    python tools/benchmark.py --quick                   one size, shorter: a first impression in a minute
    python tools/benchmark.py --size 3840x2160 --mode both --seconds 30
    python tools/benchmark.py --sustained 300           one long run, to see whether memory or threads grow
    python tools/benchmark.py --cycles 10               start and stop the pretend game ten times: does anything pile up?
    python tools/benchmark.py --out mine.json           keep the numbers in a file

Comparing two copies of the project (this is how before-and-after tables are made):

    python tools/benchmark.py --project ../old-copy --out before.json
    python tools/benchmark.py --out after.json
    python tools/benchmark.py --compare before.json after.json --markdown table.md

    python tools/benchmark.py --before ../old-copy --markdown docs/performance-results.md      all three in one go

Add --note "quiet machine, game closed" to write down the conditions with the table.

Every measurement runs in a process of its own, so that one does not leave memory behind for the next.
"""
import argparse
import importlib.util
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIBRARY = ROOT / 'fishbot' / 'benchmark.py'
CHILD_TIMEOUT_SEC = 3600
MEBIBYTE = 1024 * 1024
MODE_WORDS = {'both': 'both ways', 'movement': 'by movement', 'look': 'by its look'}
STAGES = (('capture_processing', 'Capture processing'), ('blank_check', 'Black-picture check'),
          ('preprocessing', 'Preprocessing'), ('inference', 'Inference'), ('postprocessing', 'Postprocessing'),
          ('movement_finding', 'Movement: finding the bobber'), ('movement_watching', 'Movement: watching the bobber'),
          ('recording', 'Keeping the look for a report'), ('preview', 'Drawing the preview'))


_library = None


def load_library(project):
    """This tool's own measuring code, pointed at ``project``: its ``fishbot`` is the one that gets measured.

    Loaded once for each process; a process measures one copy of the project only.
    """
    global _library
    if _library is None:
        sys.path.insert(0, str(project))
        spec = importlib.util.spec_from_file_location('wow_fish_yolo_benchmark', LIBRARY)
        _library = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_library)
    return _library


# ----- one measurement, in a process of its own -----

def child(project, request_file, result_file):
    request = json.loads(Path(request_file).read_text(encoding='utf-8'))
    library = load_library(Path(project))
    if request['kind'] == 'cycles':
        result = library.service_cycles(**request['options'])
    else:
        result = library.run(**request['options'])
    Path(result_file).write_text(json.dumps(result), encoding='utf-8')
    return 0


def measure(project, kind, options):
    """Run one measurement against ``project`` in a new process. Returns its result, or {'failed': why}."""
    with tempfile.TemporaryDirectory() as folder:
        request, result = Path(folder) / 'request.json', Path(folder) / 'result.json'
        request.write_text(json.dumps({'kind': kind, 'options': options}), encoding='utf-8')
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')  # leave no files behind in the copy being measured
        try:
            done = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--child', str(project), str(request), str(result)],
                                  capture_output=True, text=True, timeout=CHILD_TIMEOUT_SEC, cwd=str(project), env=environment)
        except subprocess.TimeoutExpired:
            return {'failed': f'It did not finish within {CHILD_TIMEOUT_SEC // 60} minutes.'}
        if done.returncode != 0 or not result.exists():
            lines = (done.stderr or done.stdout or '').strip().splitlines()
            return {'failed': lines[-1] if lines else f'It ended with code {done.returncode}.'}
        return json.loads(result.read_text(encoding='utf-8'))


def describe(project):
    """Which copy of the project this is, without saying where on the disk it sits."""
    version = 'unknown'
    try:
        for line in (Path(project) / 'fishbot' / '__init__.py').read_text(encoding='utf-8').splitlines():
            if line.startswith('__version__'):
                version = line.split('=', 1)[1].strip().strip('\'"')
    except OSError:
        pass
    commit = ''
    try:
        commit = subprocess.run(['git', '-C', str(project), 'rev-parse', '--short', 'HEAD'],
                                capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return {'version': version, 'commit': commit}


def plan(args, everything=False):
    """The list of measurements asked for, as (kind, options).

    Without --sustained or --cycles that is the table of sizes and ways of spotting a bite. With
    one of them it is only that, unless ``everything`` is set or sizes were named as well.
    """
    library = load_library(ROOT)
    sizes = list(args.size or [])
    modes = args.mode or []
    seconds, repeats = args.seconds, args.repeats
    if args.quick:
        sizes, seconds, repeats = sizes or [(1920, 1080)], seconds or 5, repeats or 10
    common = dict(looks_per_second=args.looks_per_second, threads=args.threads, scan_area=args.scan_area)

    todo = []
    if args.sustained:
        width, height = (sizes or [(1920, 1080)])[0]
        todo.append(('run', dict(common, width=width, height=height, mode=(modes or ['both'])[0],
                                 seconds=args.sustained, repeats=repeats or 10)))
    elif everything or not args.cycles or sizes:
        for width, height in sizes or library.SIZES:
            for mode in modes or library.MODES:
                todo.append(('run', dict(common, width=width, height=height, mode=mode, seconds=seconds or 10,
                                         repeats=repeats or library.REPEATS)))
    if args.cycles:
        for mode in modes or ['both', 'movement']:
            todo.append(('cycles', dict(cycles=args.cycles, mode=mode)))
    return todo


def collect(projects, todo, rounds, say=print):
    """Run every measurement for every project, taking turns so that a busy moment on the machine hits both alike.

    ``projects`` is {label: path}. Returns {label: the document to save}.
    """
    library = load_library(ROOT)
    documents = {label: {'tool': 'WoW Fish YOLO benchmark', 'schema': library.SCHEMA, 'label': label,
                         'project': describe(path), 'made': time.strftime('%Y-%m-%d %H:%M:%S'),
                         'rounds': rounds, 'runs': [], 'cycles': []}
                 for label, path in projects.items()}
    total, step = len(todo) * rounds * len(projects), 0
    for kind, options in todo:
        for turn in range(rounds):
            for label, path in projects.items():
                step += 1
                what = (f'{options["width"]} x {options["height"]}, {MODE_WORDS[options["mode"]]}' if kind == 'run'
                        else f'{options["cycles"]} starts and stops, {MODE_WORDS[options["mode"]]}')
                say(f'[{step}/{total}] {label}: {what}...')
                result = measure(path, kind, options)
                if 'failed' in result:
                    say(f'    could not be measured: {result["failed"]}')
                    result = {'failed': result['failed'], 'conditions': options}
                elif kind == 'run':
                    for line in library.summary(result)[1:4]:
                        say(f'    {line}')
                else:
                    for line in library.cycles_summary(result)[1:]:
                        say(f'    {line}')
                result['round'] = turn + 1
                documents[label]['runs' if kind == 'run' else 'cycles'].append(result)
    return documents


# ----- comparing two files -----

def _key(run):
    conditions = run['conditions']
    return tuple(conditions.get(name) for name in ('width', 'height', 'mode', 'scan_area', 'looks_per_second', 'threads'))


def _middle(values):
    values = [value for value in values if value is not None]
    return statistics.median(values) if values else None


def _noise(values):
    values = [value for value in values if value is not None]
    return max(values) - min(values) if len(values) > 1 else None


def _grouped(document):
    groups = {}
    for run in document.get('runs', []):
        if 'failed' not in run:
            groups.setdefault(_key(run), []).append(run)
    return groups


def _number(value, digits=0):
    if value is None:
        return 'n/a'
    return f'{value:.{digits}f}'


def _pair(before, after, digits=0):
    return f'{_number(before, digits)} → {_number(after, digits)}'


def _change(before, after):
    if before in (None, 0) or after is None:
        return 'n/a'
    return f'{(after - before) / before * 100:+.0f}%'


def _megabytes(count):
    return None if count is None else count / MEBIBYTE


def compare(before, after):
    """The two documents side by side, as lines of Markdown."""
    def who(document):
        project = document.get('project', {})
        commit = f', commit {project["commit"]}' if project.get('commit') else ''
        return f'**{document.get("label", "?")}** (version {project.get("version", "unknown")}{commit}, measured {document.get("made", "?")})'

    lines = [f'Before: {who(before)}', '', f'After: {who(after)}', '']
    first = next((run for run in after.get('runs', []) + before.get('runs', []) if 'failed' not in run), None)
    if first:
        conditions = first['conditions']
        lines += [f'Machine: {conditions["system"]}, {conditions["machine"]}, {conditions["cpu_cores"]} cores; '
                  f'Python {conditions["python"]}, ONNX Runtime {conditions["onnxruntime"]}, OpenCV {conditions["opencv"]}, '
                  f'NumPy {conditions["numpy"]}.', '',
                  f'Pictures: {conditions["pictures"].split(";")[0].split(" enlarged")[0]}, enlarged to each size. '
                  'Nothing was captured, pressed or clicked; the operating system\'s own capture is not in these numbers.', '']

    def busy(document):
        loads = [run['conditions'].get('load_average_at_start') for run in document.get('runs', []) + document.get('cycles', [])
                 if 'failed' not in run]
        loads = [load for load in loads if load is not None]
        return None if not loads else (min(loads), max(loads))

    busy_before, busy_after = busy(before), busy(after)
    if busy_before or busy_after:
        def words(loads):
            return 'unknown' if loads is None else f'{loads[0]:.1f} to {loads[1]:.1f}'
        lines += [f'Other work on the machine while measuring (jobs waiting, 1-minute average; 0 is an idle machine): '
                  f'before {words(busy_before)}, after {words(busy_after)}.', '']

    one, two = _grouped(before), _grouped(after)
    keys = [key for key in two if key in one] or list(two) or list(one)
    rounds = max([len(group) for group in list(one.values()) + list(two.values())] or [1])
    lines += ['### One look, start to finish', '',
              f'Middle value of {rounds} run{"s" if rounds != 1 else ""} each. "Spread" is how far apart runs of the very same code were: '
              'a change smaller than that is noise.' if rounds > 1 else
              'One run each. Small differences between two runs of the very same code are normal: measure more rounds to see how large.',
              '',
              '| Game window | Bites spotted | One look, usual (ms) | Change | 19 in 20 within (ms) | Looks a second made | Looks dropped | Processor (% of one core) | Memory (MB) |'
              + (' Spread (ms) |' if rounds > 1 else ''),
              '|---|---|---|---|---|---|---|---|---|' + ('---|' if rounds > 1 else '')]

    def of(group, *path):
        values = []
        for run in group or []:
            value = run
            for name in path:
                value = value.get(name) if isinstance(value, dict) else None
            values.append(value)
        return values

    for key in keys:
        a, b = one.get(key), two.get(key)
        width, height, mode, scan_area, asked, _ = key
        look_a, look_b = _middle(of(a, 'look_ms', 'median')), _middle(of(b, 'look_ms', 'median'))
        row = [f'{width} x {height}' + ('' if scan_area == 'full' else f' ({scan_area})'), MODE_WORDS.get(mode, mode),
               _pair(look_a, look_b, 1), _change(look_a, look_b),
               _pair(_middle(of(a, 'look_ms', 'p95')), _middle(of(b, 'look_ms', 'p95')), 1),
               f'{_pair(_middle(of(a, "paced", "actual_looks_per_second")), _middle(of(b, "paced", "actual_looks_per_second")), 1)} of {asked}',
               _pair(_middle(of(a, 'paced', 'dropped')), _middle(of(b, 'paced', 'dropped'))),
               _pair(_middle(of(a, 'paced', 'cpu_percent_of_one_core')), _middle(of(b, 'paced', 'cpu_percent_of_one_core'))),
               _pair(_megabytes(_middle(of(a, 'memory', 'without_test_pictures_bytes'))),
                     _megabytes(_middle(of(b, 'memory', 'without_test_pictures_bytes'))))]
        if rounds > 1:
            row.append(_pair(_noise(of(a, 'look_ms', 'median')), _noise(of(b, 'look_ms', 'median')), 1))
        lines.append('| ' + ' | '.join(row) + ' |')

    lines += ['', '### Where the time of a look goes (ms, usual value)', '',
              '| Game window | Bites spotted | ' + ' | '.join(words for _, words in STAGES) + ' |',
              '|---|---|' + '---|' * len(STAGES)]
    for key in keys:
        a, b = one.get(key), two.get(key)
        width, height, mode = key[:3]
        cells = []
        for name, _ in STAGES:
            x, y = _middle(of(a, 'stages_ms', name, 'median')), _middle(of(b, 'stages_ms', name, 'median'))
            cells.append('–' if x is None and y is None else _pair(x, y, 2 if max(x or 0, y or 0) < 10 else 1))
        lines.append(f'| {width} x {height} | {MODE_WORDS.get(mode, mode)} | ' + ' | '.join(cells) + ' |')

    lines += ['', '### The model and the memory', '',
              '| Game window | Bites spotted | Model loaded | ONNX Runtime loaded | Model ready after (ms) | Memory the model added (MB) | Threads at the end |',
              '|---|---|---|---|---|---|---|']

    def yes_no(values):
        values = [value for value in values if value is not None]
        return 'n/a' if not values else 'yes' if all(values) else 'no' if not any(values) else 'mixed'

    for key in keys:
        a, b = one.get(key), two.get(key)
        width, height, mode = key[:3]
        lines.append(f'| {width} x {height} | {MODE_WORDS.get(mode, mode)} | '
                     f'{yes_no(of(a, "model", "loaded"))} → {yes_no(of(b, "model", "loaded"))} | '
                     f'{yes_no(of(a, "model", "onnxruntime_loaded"))} → {yes_no(of(b, "model", "onnxruntime_loaded"))} | '
                     f'{_pair(_middle(of(a, "model", "ready_ms")), _middle(of(b, "model", "ready_ms")))} | '
                     f'{_pair(_megabytes(_middle(of(a, "model", "memory_added_bytes"))), _megabytes(_middle(of(b, "model", "memory_added_bytes"))))} | '
                     f'{_pair(_middle(of(a, "over_time", "threads_last")), _middle(of(b, "over_time", "threads_last")))} |')

    cycles_before = {run['conditions']['mode']: run for run in before.get('cycles', []) if 'failed' not in run}
    cycles_after = {run['conditions']['mode']: run for run in after.get('cycles', []) if 'failed' not in run}
    if cycles_before or cycles_after:
        lines += ['', '### Starting and stopping a session, over and over (pretend game)', '',
                  '| Bites spotted | Sessions | Model loaded | First Start to first cast (ms) | Later Starts to first cast (ms, usual) | '
                  'Memory after the first session (MB) | Memory after the last (MB) | Threads after the first → last |',
                  '|---|---|---|---|---|---|---|---|']
        for mode in [mode for mode in MODE_WORDS if mode in cycles_before or mode in cycles_after]:
            cells = []
            for run in (cycles_before.get(mode), cycles_after.get(mode)):
                if run is None:
                    cells.append(None)
                    continue
                rounds_made = run['cycles']
                later = [entry['start_to_first_cast_ms'] for entry in rounds_made[1:] if entry['start_to_first_cast_ms'] is not None]
                cells.append({'sessions': len(rounds_made),
                              'model': {True: 'yes', False: 'no', None: 'n/a'}[run.get('model_loaded')],
                              'first': rounds_made[0]['start_to_first_cast_ms'],
                              'later': statistics.median(later) if later else None,
                              'memory_first': _megabytes(rounds_made[0]['memory_bytes']),
                              'memory_last': _megabytes(rounds_made[-1]['memory_bytes']),
                              'threads': f'{rounds_made[0]["threads"]} → {rounds_made[-1]["threads"]}'})
            x, y = cells

            def cell(name, digits=0, text=False):
                left, right = (x or {}).get(name), (y or {}).get(name)
                if text:
                    return f'{left if left is not None else "n/a"} → {right if right is not None else "n/a"}'
                return _pair(left, right, digits)

            lines.append(f'| {MODE_WORDS[mode]} | {cell("sessions")} | {cell("model", text=True)} | {cell("first")} | {cell("later")} | '
                         f'{cell("memory_first")} | {cell("memory_last")} | before {(x or {}).get("threads", "n/a")}; after {(y or {}).get("threads", "n/a")} |')

    failed = [(document.get('label', '?'), run) for document in (before, after)
              for run in document.get('runs', []) + document.get('cycles', []) if 'failed' in run]
    if failed:
        lines += ['', '### Could not be measured', '']
        lines += [f'- {label}: {json.dumps(run.get("conditions", {}))}: {run["failed"]}' for label, run in failed]
    return lines


def show(document, say=print):
    """Print one document's results in words."""
    library = load_library(ROOT)
    for run in document['runs']:
        say('')
        if 'failed' in run:
            say(f'Could not be measured ({json.dumps(run.get("conditions", {}))}): {run["failed"]}')
            continue
        for line in library.summary(run):
            say(line)
    for run in document['cycles']:
        say('')
        if 'failed' in run:
            say(f'Could not be measured ({json.dumps(run.get("conditions", {}))}): {run["failed"]}')
            continue
        for line in library.cycles_summary(run):
            say(line)


def a_size(text):
    """'3840x2160' as (3840, 2160)."""
    try:
        width, height = (int(part) for part in text.lower().split('x'))
    except ValueError:
        raise argparse.ArgumentTypeError(f'"{text}" is not a size. Write it like 3840x2160.') from None
    if not (160 <= width <= 16384 and 120 <= height <= 16384):
        raise argparse.ArgumentTypeError('a size must be between 160x120 and 16384x16384')
    return width, height


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ['--child']:
        return child(*argv[1:4])

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--size', action='append', type=a_size, metavar='WIDTHxHEIGHT', help='a game window size, e.g. 3840x2160; may be given more than once')
    parser.add_argument('--mode', action='append', choices=list(MODE_WORDS), help='how bites are spotted; may be given more than once')
    parser.add_argument('--scan-area', default='full', choices=['full', 'center75', 'center50'], help='how much of the game is watched')
    parser.add_argument('--looks-per-second', type=int, default=5)
    parser.add_argument('--threads', type=int, default=2, help='processor threads for the model')
    parser.add_argument('--seconds', type=float, help='how long each paced run lasts (default 10)')
    parser.add_argument('--repeats', type=int, help='how often each step is timed (default 30)')
    parser.add_argument('--quick', action='store_true', help='one size and shorter runs')
    parser.add_argument('--sustained', type=float, metavar='SECONDS', help='one long run that shows whether memory or threads grow')
    parser.add_argument('--cycles', type=int, default=0, help='start and stop the pretend game this many times')
    parser.add_argument('--rounds', type=int, default=1, help='measure everything this many times and take the middle value')
    parser.add_argument('--project', help='measure another copy of the project instead of this one')
    parser.add_argument('--label', help='what to call this copy in the results')
    parser.add_argument('--out', help='save the results to this JSON file; with --before, the folder for before.json and after.json')
    parser.add_argument('--compare', nargs=2, metavar=('BEFORE.json', 'AFTER.json'), help='print two saved results side by side')
    parser.add_argument('--before', metavar='OLD_COPY', help='measure that copy and this one in turn, and compare them')
    parser.add_argument('--markdown', help='also write the comparison to this file')
    parser.add_argument('--note', help='a line of your own for the comparison, e.g. "quiet machine, game closed"')
    args = parser.parse_args(argv)

    if args.compare:
        before, after = (json.loads(Path(name).read_text(encoding='utf-8')) for name in args.compare)
        table = compare(before, after)
    elif args.before:
        if not args.cycles and not args.sustained:
            args.cycles = 5
        old = Path(args.before).resolve()
        if not (old / 'fishbot' / '__init__.py').exists():
            print(f'{old} is not a copy of the project.')
            return 2
        documents = collect({'before': old, 'after': ROOT}, plan(args, everything=True), max(1, args.rounds))
        folder = Path(args.out).resolve() if args.out else Path.cwd()
        folder.mkdir(parents=True, exist_ok=True)
        for label, document in documents.items():
            (folder / f'{label}.json').write_text(json.dumps(document, indent=1), encoding='utf-8')
        print(f'\nSaved {folder / "before.json"} and {folder / "after.json"}.\n')
        table = compare(documents['before'], documents['after'])
    else:
        project = Path(args.project).resolve() if args.project else ROOT
        if not (project / 'fishbot' / '__init__.py').exists():
            print(f'{project} is not a copy of the project.')
            return 2
        label = args.label or ('this copy' if project == ROOT else project.name)
        document = collect({label: project}, plan(args), max(1, args.rounds))[label]
        show(document)
        if args.out:
            Path(args.out).write_text(json.dumps(document, indent=1), encoding='utf-8')
            print(f'\nSaved {args.out}.')
        return 1 if any('failed' in run for run in document['runs'] + document['cycles']) else 0

    if args.note:
        table = [f'Note from whoever measured: {" ".join(args.note.split())}', ''] + table
    print('\n'.join(table))
    if args.markdown:
        heading = ['# Before and after: measured results', '',
                   'This page is written by `tools/benchmark.py`. Do not edit it by hand: run the tool again instead. '
                   '[How to read it](performance.md).', '']
        Path(args.markdown).write_text('\n'.join(heading + table) + '\n', encoding='utf-8')
        print(f'\nWritten to {args.markdown}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
