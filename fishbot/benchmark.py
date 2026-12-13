"""A speed check that needs no game: how long one look takes on this computer, and what it costs.

Nothing is captured, pressed or clicked. The pictures are made up: the project's one real game
screenshot, enlarged to the size of the game window being asked about, with a little grain and
ripple so that no two are the same. They go through the very code the app runs for a look.

    from fishbot import benchmark
    result = benchmark.run(3840, 2160, mode='both')     # a dict that can be saved as JSON
    for line in benchmark.summary(result):
        print(line)

What is not in these numbers: the operating system's own screen capture (nothing is captured here),
and a game using the processor at the same time. A real session is somewhat slower than this.

``tools/benchmark.py`` is the command line for it, and can run the same measurements on another
copy of the project to compare the two.
"""
from __future__ import annotations

import importlib.util
import inspect
import os
import platform as host
import statistics
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

try:
    from fishbot import resources
except ImportError:  # measuring an older copy of the project, which has no such module: use the one beside this file
    _spec = importlib.util.spec_from_file_location('_benchmark_resources', Path(__file__).with_name('resources.py'))
    resources = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(resources)

SCHEMA = 1
SIZES = ((1920, 1080), (2560, 1440), (3840, 2160), (7680, 2160))
MODES = ('both', 'movement', 'look')
REPEATS = 30            # how often each step is timed, after the warm-up
WARM_UP = 3
CALM_PICTURES = 3       # the water before the cast, as the fishing loop takes them
FLOATING_PICTURES = 4   # the same water with a bobber on it, cycled through while "fishing"
CAST_SECONDS = 20       # in the paced run a new cast is made this often, as in a real session
SAMPLE_EVERY_SEC = 1.0
CONFIDENCE = 0.8
MEBIBYTE = 1024 * 1024

# Where the bobber and its line are in example.png (1918 x 1080); painted out for the water before a cast.
_BOBBER_BOX = (1058, 606, 1170, 690)
_LINE = ((1032, 0), (1127, 640))


# ----- the made-up pictures -----

def _source_picture():
    """The picture everything is made from, and what to call it in the results."""
    here = Path(__file__).resolve().parent
    for path in (here.parent / 'example.png', here / 'assets' / 'demo_calm.jpg'):
        picture = cv2.imread(str(path))
        if picture is not None:
            return picture, path.name
    raise FileNotFoundError('Neither example.png nor fishbot/assets/demo_calm.jpg could be read.')


def make_pictures(width, height, seed=7):
    """Pictures the size of a game window, as a screen capture delivers them (four values per dot).

    Returns {'calm': [...], 'floating': [...], 'made_from': words, 'bytes': how much memory they take}.
    """
    picture, name = _source_picture()
    floating = picture
    if name == 'example.png' and picture.shape[:2] == (1080, 1918):
        # The real screenshot has a bobber in it. Without it and its line, it is the water before a cast.
        left, top, right, bottom = _BOBBER_BOX
        mask = np.zeros(picture.shape[:2], dtype=np.uint8)
        mask[top:bottom, left:right] = 255
        cv2.line(mask, _LINE[0], _LINE[1], 255, 7)
        calm = cv2.inpaint(picture, mask, 5, cv2.INPAINT_TELEA)
    else:
        calm = picture
        floating = picture.copy()
        spot = (int(picture.shape[1] * 0.55), int(picture.shape[0] * 0.6))
        size = max(3, picture.shape[1] // 60)
        cv2.ellipse(floating, spot, (size, size // 2), -20, 0, 360, (40, 50, 190), -1, cv2.LINE_AA)

    random = np.random.default_rng(seed)

    def enlarged(base):
        frame = cv2.resize(base, (width, height), interpolation=cv2.INTER_CUBIC)
        # Fine grain, so the enlarged picture is not smoother than a real one of that size...
        frame = cv2.add(frame, random.integers(0, 7, frame.shape, dtype=np.uint8))
        # ...and a slow ripple, so that the water differs from one picture to the next.
        ripple = random.integers(0, 13, (height // 40 + 2, width // 40 + 2), dtype=np.uint8)
        ripple = cv2.resize(ripple, (width, height), interpolation=cv2.INTER_CUBIC)
        frame = cv2.subtract(cv2.add(frame, cv2.merge([ripple, ripple, ripple])), (6, 6, 6, 0))
        return cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA)

    pictures = {'calm': [enlarged(calm) for _ in range(CALM_PICTURES)],
                'floating': [enlarged(floating) for _ in range(FLOATING_PICTURES)]}
    pictures['made_from'] = (f'{name} enlarged to {width} x {height}, with fine grain and a slow ripple added; '
                             f'{CALM_PICTURES} pictures of the water before the cast, {FLOATING_PICTURES} with a bobber on it')
    pictures['bytes'] = sum(frame.nbytes for kind in ('calm', 'floating') for frame in pictures[kind])
    return pictures


class _Screen:
    """Stands in for the screen capture: hands out the made-up pictures, one after the other. Captures nothing."""

    def __init__(self, pictures):
        self.pictures = pictures
        self._turn = 0

    def grab(self, region):
        self._turn += 1
        picture = self.pictures[self._turn % len(self.pictures)]
        return picture[region['top']:region['top'] + region['height'], region['left']:region['left'] + region['width']]

    def close(self):
        pass


class _ToolGrabber:
    """Turns a "captured" picture into what the detector takes, with a function given to it."""

    def __init__(self, screen, convert):
        self._screen = screen
        self._convert = convert

    def grab(self, region):
        return self._convert(self._screen.grab(region))


def _grabber(screen):
    """Something with grab(region) that does to our pictures what the app does to a captured screen.

    The app's own code is used whenever that can be done without any chance of a real capture.
    Returns (grabber, words saying which code was measured).
    """
    from fishbot import vision

    convert = getattr(vision, 'screen_to_bgr', None)
    if callable(convert):
        return _ToolGrabber(screen, convert), "the app's own conversion (fishbot.vision.screen_to_bgr)"

    try:
        grabber = vision.ScreenGrabber()
        # Only when it demonstrably takes its capture handle from here; otherwise it would open the real screen.
        if "getattr(self._local, 'screen', None)" in inspect.getsource(vision.ScreenGrabber.grab):
            grabber._local.screen = screen
            return grabber, "the app's own conversion (fishbot.vision.ScreenGrabber.grab)"
    except Exception:
        pass
    return (_ToolGrabber(screen, lambda shot: np.ascontiguousarray(np.asarray(shot)[:, :, :3])),
            "the tool's copy of the 2.0.0 conversion, because this copy of the app's grabber could not be borrowed safely")


# ----- timing -----

def _spread(times):
    """What a list of times (in milliseconds) comes to: the usual one, the slow end and the worst."""
    if not times:
        return None
    ordered = sorted(times)
    return {'median': round(statistics.median(ordered), 3),
            'p95': round(ordered[min(len(ordered) - 1, max(0, -(-len(ordered) * 95 // 100) - 1))], 3),
            'max': round(ordered[-1], 3), 'n': len(ordered)}


def _timed(action, repeats, warm_up=WARM_UP, stop=None):
    for _ in range(warm_up):
        action()
    times = []
    for _ in range(repeats):
        if stop is not None and stop():
            break
        started = time.perf_counter()
        action()
        times.append((time.perf_counter() - started) * 1000)
    return times


def growth(samples, value='memory_bytes'):
    """How fast ``value`` grows over the later half of a run, per minute (a straight line through
    the samples), or None when there is too little to tell. A leak shows as steady growth."""
    points = [(sample['t'], sample[value]) for sample in samples if sample.get(value) is not None]
    points = points[len(points) // 2:]
    if len(points) < 5 or points[-1][0] - points[0][0] < 10:
        return None
    mean_t = sum(t for t, _ in points) / len(points)
    mean_v = sum(v for _, v in points) / len(points)
    spread = sum((t - mean_t) ** 2 for t, _ in points)
    if not spread:
        return None
    return sum((t - mean_t) * (v - mean_v) for t, v in points) / spread * 60


def _busy():
    """How busy the computer was with other work when this started (waiting jobs per minute), where the system says."""
    try:
        return round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):  # Windows does not keep this number
        return None


def _versions():
    found = {'python': sys.version.split()[0], 'numpy': np.__version__, 'opencv': cv2.__version__}
    runtime = sys.modules.get('onnxruntime')
    found['onnxruntime'] = getattr(runtime, '__version__', 'not loaded') if runtime else 'not loaded'
    try:
        import fishbot
        found['app'] = getattr(fishbot, '__version__', 'unknown')
    except Exception:
        found['app'] = 'unknown'
    return found


def _graphics(detector):
    """What could run the model here, and what the app actually runs it on. Never loads anything itself."""
    runtime = sys.modules.get('onnxruntime')
    if runtime is None:
        return {'checked': False, 'available_providers': [], 'providers_in_use': [],
                'note': 'Not looked at: ONNX Runtime is not loaded in a run that spots bites by movement only.'}
    try:
        available = list(runtime.get_available_providers())
    except Exception as error:
        return {'checked': False, 'available_providers': [], 'providers_in_use': [],
                'note': f'ONNX Runtime would not say ({type(error).__name__}: {error}).'}
    session = getattr(detector, '_session', None)
    try:
        in_use = list(session.get_providers()) if session is not None else []
    except Exception:
        in_use = []
    return {'checked': True, 'available_providers': available, 'providers_in_use': in_use, 'note': ''}


# ----- the measurements -----

def run(width=1920, height=1080, mode='both', seconds=10, looks_per_second=5, threads=2, scan_area='full',
        model_path=None, repeats=REPEATS, stop=None):
    """Measure looking at a game window of ``width`` x ``height``. Returns a dict that can be saved as JSON.

    ``mode`` is how bites are spotted: 'both', 'movement' or 'look'. ``seconds`` is how long the paced
    run lasts, the one that fishes at ``looks_per_second`` the way a session does; a long one shows
    whether memory or threads grow. ``stop`` may be a function that returns True to end early.
    """
    if mode not in MODES:
        raise ValueError(f'mode must be one of {", ".join(MODES)}')
    width, height = int(width), int(height)
    if not (160 <= width <= 16384 and 120 <= height <= 16384):
        raise ValueError('the size must be between 160 x 120 and 16384 x 16384')
    seconds = max(1.0, float(seconds))
    looks_per_second = max(1, int(looks_per_second))
    repeats = max(3, int(repeats))
    stop = stop or (lambda: False)

    from fishbot import vision as vision_module
    from fishbot.settings import SCAN_AREAS

    by_look, by_movement = mode in ('look', 'both'), mode in ('movement', 'both')
    region = {'left': 0, 'top': 0, 'width': width, 'height': height}
    fraction, model_size = SCAN_AREAS[scan_area]
    scan = vision_module.scan_region(region, fraction)

    started_at = time.strftime('%Y-%m-%d %H:%M:%S')
    load_at_start = _busy()
    memory_at_start = resources.memory_bytes()
    pictures = make_pictures(width, height)
    screen = _Screen(pictures['floating'])
    grabber, conversion = _grabber(screen)
    memory_with_pictures = resources.memory_bytes()

    # The model, only when bites are spotted by their look. "Ready" is from nothing to a first answer.
    detector, model = None, {'loaded': False, 'ready_ms': None, 'memory_added_bytes': None}
    if by_look:
        before, begun = resources.memory_bytes(), time.perf_counter()
        from fishbot.detector import DEFAULT_MODEL, SplashDetector
        detector = SplashDetector(model_path or DEFAULT_MODEL, threads)
        detector.detect_all(np.zeros((64, 64, 3), dtype=np.uint8), 64, CONFIDENCE)
        after = resources.memory_bytes()
        model.update(loaded=True, ready_ms=round((time.perf_counter() - begun) * 1000, 1),
                     memory_added_bytes=None if None in (before, after) else after - before)

    clock = {'now': 0.0}

    def new_vision(timer):
        return vision_module.Vision(detector, grabber, CONFIDENCE, scan_area, spot_bites_by=mode, clock=timer)

    def cast(vision):
        """What the fishing loop does around a cast: a few pictures of the water before it, then the cast."""
        screen.pictures = pictures['calm']
        for _ in range(CALM_PICTURES):
            vision.before_cast(region)
        vision.cast_started()
        screen.pictures = pictures['floating']

    stages, notes = {}, []

    # 1. What the app does with a captured screen: four values per dot become three, in a new picture.
    stages['capture_processing'] = _spread(_timed(lambda: grabber.grab(scan), repeats, stop=stop))
    frame = grabber.grab(scan)
    stages['blank_check'] = _spread(_timed(lambda: vision_module.looks_blank(frame), repeats, stop=stop))

    # 2. Spotting a bite by its look, step by step.
    if by_look:
        from fishbot import detector as detector_module
        size_for = getattr(new_vision(lambda: 0.0), '_input_size', None)
        size = size_for(frame.shape[1], frame.shape[0]) if callable(size_for) else model_size
        tensor, scale, padding = detector_module.letterbox(frame, size)
        stages['preprocessing'] = _spread(_timed(lambda: detector_module.letterbox(frame, size), repeats, stop=stop))
        stages['model_input'] = f'{tensor.shape[3]} x {tensor.shape[2]}'
        session, input_name = getattr(detector, '_session', None), getattr(detector, '_input_name', None)
        if session is not None and input_name is not None:
            output = session.run(None, {input_name: tensor})[0]
            stages['inference'] = _spread(_timed(lambda: session.run(None, {input_name: tensor}), repeats, stop=stop))
            stages['postprocessing'] = _spread(_timed(
                lambda: (detector_module.best_detection(output, scale, padding),
                         detector_module.detections(output, scale, padding, CONFIDENCE)), repeats, stop=stop))
        else:
            # This copy keeps its model session somewhere else, so the three steps are timed as one.
            whole = _timed(lambda: detector.detect_all(frame, size, CONFIDENCE), repeats, stop=stop)
            usual = statistics.median(whole) - stages['preprocessing']['median'] if whole else None
            stages['inference'] = None
            stages['postprocessing'] = None
            stages['detect_all'] = _spread(whole)
            notes.append('Inference and postprocessing could not be timed apart in this copy; "detect_all" is '
                         f'preprocessing, inference and postprocessing together (about {round(usual or 0, 1)} ms without preprocessing).')

    # 3. Spotting a bite by movement: one cast's worth of looks, from the cast to watching the bobber.
    if by_movement:
        from fishbot.motion import BobberWatcher
        watcher = BobberWatcher()
        screen.pictures = pictures['calm']
        stages['movement_before_cast'] = _spread(_timed(lambda: watcher.before_cast(grabber.grab(scan)), CALM_PICTURES, warm_up=0))
        watcher.cast_started()
        screen.pictures = pictures['floating']
        by_phase, moment = {}, 0.0
        for _ in range(looks_per_second + 6 + repeats):  # the first second nothing is looked for, then it finds, then it watches
            if stop():
                break
            moment += 1 / looks_per_second
            picture = grabber.grab(scan)
            begun = time.perf_counter()
            movement = watcher.look(picture, moment)
            by_phase.setdefault(movement.phase, []).append((time.perf_counter() - begun) * 1000)
        stages['movement_finding'] = _spread(by_phase.get('looking', []))
        stages['movement_watching'] = _spread(by_phase.get('watching', []))
        stages['movement_phases_seen'] = {phase: len(times) for phase, times in by_phase.items()}
        if 'watching' not in by_phase:
            notes.append('The bobber in the made-up pictures was not found, so "watching the bobber" was not timed.')

    # 4. One whole look, the way the fishing loop makes it: capture processing, then the decision.
    vision = new_vision(lambda: clock['now'])
    cast(vision)
    clock['now'] = 1.0

    def one_look():
        clock['now'] += 1 / looks_per_second
        vision.find_splash(region)

    look = _timed(one_look, repeats, stop=stop)
    sighting = vision.last

    # 5. What is done with a look besides deciding: keeping it for the report, and drawing it for the page.
    recorder, moment = None, {'now': 0.0}
    try:
        from fishbot.report import CastRecorder
        recorder = CastRecorder()
        begin = getattr(recorder, 'start_session', None)
        if callable(begin):
            try:
                begin('benchmark')
            except TypeError:
                begin()

        def record():
            moment['now'] += 1.0  # far enough apart that every look is kept
            recorder.look(1, moment['now'], sighting)

        stages['recording'] = _spread(_timed(record, repeats, stop=stop))
    except Exception as error:
        recorder = None
        stages['recording'] = None
        notes.append(f'Keeping a look for the report could not be timed in this copy ({type(error).__name__}: {error}).')
    try:
        stages['preview'] = _spread(_timed(lambda: vision_module.render_preview(sighting), repeats, stop=stop))
    except Exception as error:
        stages['preview'] = None
        notes.append(f'Drawing the preview could not be timed in this copy ({type(error).__name__}: {error}).')

    # 6. A paced run on the real clock: fish at the asked rate, as a session does, and watch what it costs.
    vision = new_vision(time.monotonic)
    interval = 1 / looks_per_second
    looks, late, longest, samples, durations = 0, 0, 0.0, [], []
    woke_late = 0.0  # how much longer the waits between looks lasted than was asked for, in all
    cpu_begun, begun = resources.cpu_seconds(), time.monotonic()
    cast_at = sample_at = begun
    sample_cpu = cpu_begun
    cast(vision)
    while not stop():
        frame_started = time.monotonic()
        if frame_started - begun >= seconds:
            break
        if frame_started - cast_at >= CAST_SECONDS:
            cast(vision)
            cast_at = frame_started
        vision.find_splash(region)
        if recorder is not None:
            try:
                recorder.look(1 + looks // (CAST_SECONDS * looks_per_second), frame_started - cast_at, vision.last)
            except Exception:
                recorder = None
        took = time.monotonic() - frame_started
        looks += 1
        durations.append(took * 1000)
        longest = max(longest, took)
        late += took > interval
        now = time.monotonic()
        if now - sample_at >= SAMPLE_EVERY_SEC:
            cpu_now = resources.cpu_seconds()
            share = None if None in (cpu_now, sample_cpu) else round((cpu_now - sample_cpu) / (now - sample_at) * 100, 1)
            samples.append({'t': round(now - begun, 2), 'memory_bytes': resources.memory_bytes(),
                            'cpu_percent_of_one_core': share, 'threads': resources.thread_count()})
            sample_at, sample_cpu = now, cpu_now
        # The same pacing as the fishing loop: wait out the rest of the interval, and never try to catch up.
        # How late the system wakes the program after each wait is written down, because looks lost
        # that way are the computer's doing and not the app's.
        wait = max(0.0, interval - (time.monotonic() - frame_started))
        waiting_since = time.monotonic()
        time.sleep(wait)
        woke_late += max(0.0, time.monotonic() - waiting_since - wait)
    lasted = time.monotonic() - begun
    cpu_ended = resources.cpu_seconds()
    cores = resources.cpu_cores()
    cpu_share = None if None in (cpu_begun, cpu_ended) or lasted <= 0 else (cpu_ended - cpu_begun) / lasted * 100
    expected = int(lasted * looks_per_second + 1e-6)
    memory_growth = growth(samples)
    threads_seen = [sample['threads'] for sample in samples if sample['threads'] is not None]

    memory_at_end = resources.memory_bytes()
    result = {
        'schema': SCHEMA,
        'made': started_at,
        'conditions': {'width': width, 'height': height, 'mode': mode, 'scan_area': scan_area,
                       'looks_per_second': looks_per_second, 'threads': threads, 'seconds': seconds, 'repeats': repeats,
                       'pictures': pictures['made_from'], 'capture_processing_measured_with': conversion,
                       'system': host.platform(), 'machine': host.machine(), 'cpu_cores': cores,
                       'load_average_at_start': load_at_start, **_versions()},
        'graphics': _graphics(detector),
        'model': dict(model, onnxruntime_loaded='onnxruntime' in sys.modules),
        'stages_ms': stages,
        'look_ms': _spread(look),
        'paced': {'requested_looks_per_second': looks_per_second,
                  'actual_looks_per_second': round(looks / lasted, 2) if lasted > 0 else None,
                  'lasted_seconds': round(lasted, 2), 'looks': looks, 'looks_expected': expected,
                  'dropped': max(0, expected - looks), 'late': int(late),
                  'woke_late_ms': round(woke_late / looks * 1000, 1) if looks else None,
                  'looks_lost_to_waking_late': round(woke_late / interval, 1),
                  'look_with_recording_ms': _spread(durations), 'longest_look_ms': round(longest * 1000, 1),
                  'cpu_percent_of_one_core': None if cpu_share is None else round(cpu_share, 1),
                  'cpu_percent_of_all_cores': None if cpu_share is None else round(cpu_share / cores, 1)},
        'memory': {'at_start_bytes': memory_at_start, 'at_end_bytes': memory_at_end,
                   'peak_bytes': resources.peak_memory_bytes(), 'test_pictures_bytes': pictures['bytes'],
                   # What the app itself would hold: everything but the made-up pictures.
                   'without_test_pictures_bytes': None if memory_at_end is None else memory_at_end - pictures['bytes'],
                   'added_by_test_pictures_bytes': None if None in (memory_at_start, memory_with_pictures)
                   else memory_with_pictures - memory_at_start},
        'over_time': {'samples': samples,
                      'memory_growth_bytes_per_minute': None if memory_growth is None else round(memory_growth),
                      'threads_first': threads_seen[0] if threads_seen else None,
                      'threads_last': threads_seen[-1] if threads_seen else None},
        'notes': notes + ['Nothing was captured, pressed or clicked. The time the operating system needs to capture '
                          'the screen is not included, and neither is a game using the processor at the same time.'],
        'stopped_early': bool(stop()),
    }
    return result


# ----- in words -----

_STAGE_WORDS = (('capture_processing', 'turning the captured screen into a picture'),
                ('preprocessing', 'shrinking it for the model'),
                ('inference', 'the model looking at it'),
                ('postprocessing', 'reading the model\'s answer'),
                ('movement_watching', 'watching the bobber for movement'),
                ('blank_check', 'checking that the picture is not black'),
                ('recording', 'keeping the look for a report'))


def _ms(value):
    return 'unknown' if value is None else f'{value:.0f} ms' if value >= 10 else f'{value:.1f} ms'


def summary(result):
    """The result as a few plain sentences."""
    conditions, paced, memory = result['conditions'], result['paced'], result['memory']
    how = {'both': 'both ways', 'movement': 'by movement only', 'look': 'by its look only'}[conditions['mode']]
    lines = [f'A game window of {conditions["width"]} x {conditions["height"]}, spotting bites {how}, '
             f'{conditions["looks_per_second"]} looks a second, {conditions["threads"]} processor threads for the model.']

    look = result['look_ms']
    if look:
        lines.append(f'One look usually takes {_ms(look["median"])}; 19 in 20 are done within {_ms(look["p95"])}.')

    asked, actual = paced['requested_looks_per_second'], paced['actual_looks_per_second']
    if paced['dropped'] == 0 and paced['late'] == 0:
        lines.append(f'It kept up with {asked} looks a second: {paced["looks"]} looks in {paced["lasted_seconds"]:.0f} seconds, none late.')
    elif paced['dropped'] == 0:
        lines.append(f'It kept up with {asked} looks a second, though {paced["late"]} of {paced["looks"]} looks ran over their time.')
    elif paced['late'] == 0 and paced.get('woke_late_ms'):
        # No look ran over its time, so the looks that are missing went to the waits between them.
        lines.append(f'It made {actual} looks a second where {asked} were asked for, so {paced["dropped"]} of '
                     f'{paced["looks_expected"]} looks {"was" if paced["dropped"] == 1 else "were"} dropped. The looks '
                     f'themselves were quick enough: after each wait this computer woke the program about '
                     f'{_ms(paced["woke_late_ms"])} late. That is the computer\'s timing; a smaller watch area would not change it.')
    else:
        lines.append(f'It could not keep up with {asked} looks a second: it managed {actual}, so {paced["dropped"]} of '
                     f'{paced["looks_expected"]} looks {"was" if paced["dropped"] == 1 else "were"} dropped. '
                     'Fewer looks a second, or a smaller watch area, would fit.')
        if (paced.get('looks_lost_to_waking_late') or 0) >= 1:
            lines.append(f'About {paced["looks_lost_to_waking_late"]:.0f} of those went to this computer waking the '
                         f'program late after each wait (about {_ms(paced["woke_late_ms"])} each time), not to the looks.')

    parts = [(result['stages_ms'].get(name), words) for name, words in _STAGE_WORDS]
    parts = sorted(((stage['median'], words) for stage, words in parts if stage), reverse=True)
    if parts:
        lines.append('Where the time goes: ' + ', '.join(f'{words} {_ms(median)}' for median, words in parts) + '.')

    if paced['cpu_percent_of_one_core'] is not None:
        lines.append(f'Processor: {paced["cpu_percent_of_one_core"]:.0f}% of one core on average, which is '
                     f'{paced["cpu_percent_of_all_cores"]:.0f}% of this computer\'s {conditions["cpu_cores"]} cores.')
    else:
        lines.append('Processor: unknown on this system.')

    model = result['model']
    in_use = resources.megabytes(memory['without_test_pictures_bytes'])
    if model['loaded'] and model['memory_added_bytes'] is not None:
        lines.append(f'Memory: {in_use} without the test pictures; loading the model added '
                     f'{resources.megabytes(model["memory_added_bytes"])} and took {_ms(model["ready_ms"])}.')
    elif model['loaded']:
        lines.append(f'Memory: {in_use} without the test pictures. The model was ready in {_ms(model["ready_ms"])}.')
    else:
        lines.append(f'Memory: {in_use} without the test pictures. The model was not needed and was not loaded.')

    grows = result['over_time']['memory_growth_bytes_per_minute']
    if grows is None:
        lines.append('Too short a run to tell whether memory grows over time. Run it for a few minutes to see.')
    elif abs(grows) < MEBIBYTE:
        lines.append('Memory stayed level over the run.')
    else:
        lines.append(f'Memory {"grew" if grows > 0 else "shrank"} by about {abs(grows) / MEBIBYTE:.1f} MB a minute over the later half of the run.')
    first, last = result['over_time']['threads_first'], result['over_time']['threads_last']
    if first is not None and last != first:
        lines.append(f'The number of threads went from {first} to {last} during the run.')

    graphics = result['graphics']
    if not graphics['checked']:
        lines.append(f'Graphics card: {graphics["note"]}')
    else:
        others = [name for name in graphics['available_providers'] if name not in ('CPUExecutionProvider', 'AzureExecutionProvider')]
        if not model['loaded']:
            using = 'the model was not used in this run.'
        elif graphics['providers_in_use']:
            using = f'the model runs on {", ".join(graphics["providers_in_use"])}.'
        else:
            using = 'this copy of the app does not say what the model runs on.'
        lines.append(f'Graphics card: {using} '
                     + (f'This copy of ONNX Runtime could also use {", ".join(others)}, which the app does not use.'
                        if others else 'This copy of ONNX Runtime has no way to use a graphics card.'))
    lines.extend(result['notes'])
    return lines


# ----- starting and stopping, over and over -----

class _PretendGame:
    """The app's own pretend game, with a game of its own so that nothing is shared with a running app."""

    def __init__(self):
        from fishbot.platforms import demo
        self._demo = demo
        self.game = demo.DemoGame(bite_after=(2.1, 2.3))

    def __getattr__(self, name):
        return getattr(self._demo, name)

    def create_controls(self):
        return self._demo.DemoControls(self.game)

    def create_grabber(self):
        return self._demo.DemoGrabber(self.game)


def service_cycles(cycles=5, mode='both', wait_seconds=60.0):
    """Start a session with the pretend game, let it cast once, stop it, and again: does anything pile up?

    Goes through the same BotService the page uses. Nothing real is pressed, clicked or captured.
    Returns memory and thread counts after every cycle, and how long Start took to reach the first cast.
    """
    from fishbot.service import BotService
    from fishbot.settings import SettingsStore

    platform = _PretendGame()
    rounds, model_loaded, model_kept, load_at_start = [], None, None, _busy()
    with tempfile.TemporaryDirectory() as folder:
        store = SettingsStore(Path(folder) / 'settings.json', 'demo')
        store.update({'fishing_key': 'f', 'spot_bites_by': mode})
        memory_before = resources.memory_bytes()
        service = BotService(platform, store)
        try:
            for number in range(1, max(1, int(cycles)) + 1):
                presses = sum(1 for event in platform.game.events if event[0] == 'press')
                begun = time.monotonic()
                problems = service.start()
                if problems:
                    raise RuntimeError(f'It would not start: {" ".join(problems)}')
                deadline = begun + wait_seconds
                while time.monotonic() < deadline and sum(1 for event in platform.game.events if event[0] == 'press') == presses:
                    time.sleep(0.01)
                to_first_cast = time.monotonic() - begun
                reached = sum(1 for event in platform.game.events if event[0] == 'press') > presses
                time.sleep(0.5)  # a few looks at the water after the cast
                if hasattr(service, '_detector'):
                    # Whether the model is held while it fishes: movement alone does not need it.
                    model_loaded = bool(model_loaded) or service._detector is not None
                stop_begun = time.monotonic()
                service.stop()
                service.wait(wait_seconds)
                rounds.append({'cycle': number, 'reached_first_cast': reached,
                               'start_to_first_cast_ms': round(to_first_cast * 1000) if reached else None,
                               'stop_ms': round((time.monotonic() - stop_begun) * 1000),
                               'still_running': bool(service.running),
                               'memory_bytes': resources.memory_bytes(), 'threads': resources.thread_count()})
            # Whether the model is still held once the session has stopped. It is, for the next session
            # that goes by look; a session by movement alone lets go of it.
            model_kept = service._detector is not None if hasattr(service, '_detector') else None
        finally:
            service.shutdown()

    def settled(name):
        """How much ``name`` moved from the second cycle to the last; the first one pays for loading."""
        values = [entry[name] for entry in rounds[1:] if entry[name] is not None]
        return values[-1] - values[0] if len(values) >= 2 else None

    return {'schema': SCHEMA, 'made': time.strftime('%Y-%m-%d %H:%M:%S'),
            'conditions': {'mode': mode, 'cycles': len(rounds), 'system': host.platform(), 'machine': host.machine(),
                           'cpu_cores': resources.cpu_cores(), 'load_average_at_start': load_at_start, **_versions()},
            'memory_before_bytes': memory_before, 'model_loaded': model_loaded, 'model_kept_after_stop': model_kept,
            'onnxruntime_loaded': 'onnxruntime' in sys.modules, 'cycles': rounds,
            'memory_change_after_first_cycle_bytes': settled('memory_bytes'),
            'threads_change_after_first_cycle': settled('threads')}


def cycles_summary(result):
    rounds = result['cycles']
    how = {'both': 'both ways', 'movement': 'by movement only', 'look': 'by its look only'}[result['conditions']['mode']]
    lines = [f'{len(rounds)} sessions with the pretend game, one after the other, spotting bites {how}.']
    first = rounds[0]
    lines.append(f'The first Start reached its first cast after {_ms(first["start_to_first_cast_ms"])}; '
                 f'memory was then {resources.megabytes(first["memory_bytes"])}, up from {resources.megabytes(result["memory_before_bytes"])}.')
    if result['model_loaded'] is not None:
        kept = result.get('model_kept_after_stop')
        lines.append('The vision model was not loaded.' if not result['model_loaded'] else
                     'The vision model was loaded while it fished' + (', and let go when it stopped.' if kept is False else
                                                                       ', and kept after it stopped.' if kept else '.'))
    change, threads = result['memory_change_after_first_cycle_bytes'], result['threads_change_after_first_cycle']
    if change is not None:
        lines.append(f'From the second session to the last, memory changed by {change / MEBIBYTE:+.1f} MB '
                     f'and the number of threads by {threads:+d}.' if threads is not None else
                     f'From the second session to the last, memory changed by {change / MEBIBYTE:+.1f} MB.')
    if any(entry['still_running'] for entry in rounds):
        lines.append('At least one session did not stop when asked.')
    return lines
