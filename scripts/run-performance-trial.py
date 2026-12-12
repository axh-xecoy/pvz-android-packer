"""Launch one bounded PvZHE trial and preserve screenshots/perf/logcat evidence.
Does not install, change environment or tap the screen. Each output directory must be new.
"""
import argparse
import datetime
import io
import json
import pathlib
import subprocess
import time

from PIL import Image, ImageChops, ImageStat


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--menu-reference', required=True)
    parser.add_argument('--duration', type=float, default=300)
    parser.add_argument('--interval', type=float, default=15)
    args = parser.parse_args()
    if args.duration <= 0 or args.interval < 2:
        parser.error('duration > 0 and interval >= 2 required')
    out = pathlib.Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=False)
    events = []

    def adb(*argv, binary=False, optional=False):
        result = subprocess.run(['adb', '-s', args.serial, *argv], capture_output=True,
                                timeout=40)
        if result.returncode and not optional:
            raise RuntimeError(f'adb {argv!r}: {result.stderr!r} {result.stdout!r}')
        return result.stdout if binary else result.stdout.decode('utf8', errors='replace')

    # Coordinate crop is from the already inspected 2800x1272 baseline menu screenshot.
    box = (1600, 250, 2180, 850)
    reference = Image.open(args.menu_reference).convert('RGB').crop(box).resize((116, 120))
    adb('shell', 'am', 'force-stop', 'com.winlator')
    # Installing/force-stopping must not leave an old game process contaminating this trial.
    stale = adb('shell', 'pidof', 'PlantsVsZombies.exe', optional=True).strip()
    if stale:
        if not all(p.isdigit() for p in stale.split()):
            raise RuntimeError(f'Unexpected stale PID output: {stale!r}')
        adb('shell', 'run-as', 'com.winlator', 'kill', '-TERM', *stale.split())
    start = time.monotonic()
    launch = adb('shell', 'am', 'start', '-S', '-n', 'com.winlator/com.pvzhe.hybrid.BootActivity')
    (out / 'launch.txt').write_text(launch, encoding='utf8')
    started = datetime.datetime.now().astimezone().isoformat()
    print(f'Trial launched: {out}', flush=True)
    next_sample = start
    menu_seen = None
    try:
        while time.monotonic() - start < args.duration:
            time.sleep(max(0, next_sample - time.monotonic()))
            elapsed = time.monotonic() - start
            raw = adb('exec-out', 'screencap', '-p', binary=True)
            image = Image.open(io.BytesIO(raw)).convert('RGB')
            filename = f'shot-{elapsed:07.1f}.png'
            (out / filename).write_bytes(raw)
            patch = image.crop(box).resize((116, 120))
            distance = sum(ImageStat.Stat(ImageChops.difference(reference, patch)).mean) / 3
            event = {'elapsed': round(elapsed, 3), 'image': filename,
                     'menu_patch_mae': round(distance, 3), 'dimensions': image.size}
            events.append(event)
            print(json.dumps(event), flush=True)
            (out / 'events.json').write_text(json.dumps({'started': started, 'samples': events}, indent=2), encoding='utf8')
            adb('pull', '/sdcard/PvZHE/perf.txt', str(out / 'perf.txt'), optional=True)
            # Image matching is only a candidate; human image inspection is still required.
            if distance < 15 and image.size == (2800, 1272):
                if menu_seen is None:
                    menu_seen = elapsed
                elif elapsed - menu_seen >= 20:
                    print('Stable menu candidate observed; ending bounded trial for inspection.', flush=True)
                    break
            next_sample += args.interval
    finally:
        log = adb('logcat', '-d', '-t', '6000', optional=True)
        (out / 'logcat.txt').write_text(log, encoding='utf8')
        (out / 'result.json').write_text(json.dumps({'started': started,
            'elapsed': time.monotonic() - start, 'menu_candidate_seconds': menu_seen,
            'samples': len(events)}, indent=2), encoding='utf8')


if __name__ == '__main__':
    main()
