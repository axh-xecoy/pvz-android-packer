"""Template-verified navigation to the already observed PvZHE 1-1 dialogue.
No install/config edits. Uses only reference images and coordinates inspected in this session.
Capture is stopped on reaching the scene so performance measurements can run separately.
"""
import argparse
import atexit
import io
import json
import pathlib
import subprocess
import time
from PIL import Image, ImageChops, ImageStat


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--serial', required=True)
    p.add_argument('--output-dir', required=True)
    p.add_argument('--reference-dir', required=True)
    p.add_argument('--launch', action='store_true')
    p.add_argument('--duration', type=float, default=120)
    args = p.parse_args()
    out = pathlib.Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=False)
    refs = pathlib.Path(args.reference_dir)

    def adb(*argv, optional=False):
        result = subprocess.run(['adb', '-s', args.serial, *argv], capture_output=True, timeout=30)
        if result.returncode and not optional:
            raise RuntimeError(f'adb failed: {argv}: {result.stderr!r}')
        return result.stdout

    specifications = [
        ('consent', 'trial-private-csmt0-20261203/shot-00030.0.png', (1040, 420, 1720, 920), (1195, 890)),
        ('title', 'fix-private-after-agree.png', (1080, 1165, 1690, 1220), (1395, 1185)),
        ('menu', 'fix-baseline-20261203.png', (1600, 250, 2180, 850), (1870, 340)),
        ('chapter', 'fix-private-adventure.png', (990, 350, 1820, 860), (1415, 650)),
        ('level_select', 'fix-private-chapter1.png', (680, 310, 870, 520), (790, 420)),
        ('level_dialogue', 'fix-private-level1-current.png', (890, 60, 1430, 355), None),
    ]
    templates = []
    for label, filename, box, tap in specifications:
        template = Image.open(refs / filename).convert('RGB').crop(box).resize((120, 90))
        templates.append((label, template, box, tap))
    if args.launch:
        adb('shell', 'am', 'force-stop', 'com.winlator')
        stale = adb('shell', 'pidof', 'PlantsVsZombies.exe', optional=True).decode().strip()
        if stale:
            if not all(x.isdigit() for x in stale.split()):
                raise RuntimeError(stale)
            adb('shell', 'run-as', 'com.winlator', 'kill', '-TERM', *stale.split())
    log_file = (out / 'logcat.txt').open('wb')
    log_process = subprocess.Popen(['adb', '-s', args.serial, 'logcat', '-v', 'threadtime',
                                    'PVZHE:V', 'System.out:V', '*:S'],
                                   stdout=log_file, stderr=subprocess.STDOUT)
    def stop_log():
        if log_process.poll() is None:
            log_process.terminate()
            try:
                log_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                log_process.kill()
                log_process.wait()
        log_file.close()
    atexit.register(stop_log)
    start = time.monotonic()
    if args.launch:
        adb('shell', 'am', 'start', '-S', '-n', 'com.winlator/com.pvzhe.hybrid.BootActivity')
    events = []
    last_action = -1
    candidate = None
    candidate_count = 0
    odd_frames = 0
    success = False
    while time.monotonic() - start < args.duration:
        raw = adb('exec-out', 'screencap', '-p')
        image = Image.open(io.BytesIO(raw)).convert('RGB')
        if image.size != (2800, 1272):
            # 启动瞬间/旋转过渡会出现竖屏帧；跳过而不是直接失败（连续异常才报错）。
            odd_frames += 1
            if odd_frames > 30:
                raise RuntimeError(f'Unexpected screenshot dimensions {image.size}')
            time.sleep(2)
            continue
        odd_frames = 0
        matches = []
        for index, (label, template, box, tap) in enumerate(templates):
            patch = image.crop(box).resize(template.size)
            mae = sum(ImageStat.Stat(ImageChops.difference(template, patch)).mean) / 3
            if mae < 10:
                matches.append((mae, index))
        current = min(matches)[1] if matches else None
        elapsed = time.monotonic() - start
        # Android can briefly retain the previous surface across force-stop/start.
        # A launched trial must observe and act through the fresh navigation path;
        # never accept the old dialogue/menu frame as a completed new launch.
        if args.launch and current is not None:
            if elapsed < 5 or (current >= 2 and last_action < current - 1):
                current = None
        candidate_count = candidate_count + 1 if current == candidate else 1
        candidate = current
        filename = f'shot-{elapsed:07.2f}.png'
        (out / filename).write_bytes(raw)
        if current is not None:
            label, _, _, tap = templates[current]
            event = {'seconds': round(elapsed, 3), 'state': label, 'mae': round(min(matches)[0], 3), 'image': filename}
            events.append(event)
            print(json.dumps(event), flush=True)
            if current == len(templates) - 1:
                success = True
                break
            if candidate_count >= 2 and current > last_action:
                adb('shell', 'input', 'tap', str(tap[0]), str(tap[1]))
                last_action = current
                event['tap'] = tap
        (out / 'events.json').write_text(json.dumps(events, indent=2), encoding='utf8')
        time.sleep(2)
    adb('pull', '/sdcard/PvZHE/perf.txt', str(out / 'perf.txt'), optional=True)
    (out / 'events.json').write_text(json.dumps(events, indent=2), encoding='utf8')
    (out / 'result.json').write_text(json.dumps({'scene_reached': success,
        'seconds': time.monotonic() - start}, indent=2), encoding='utf8')
    if not success:
        raise RuntimeError('Target scene not observed before deadline; no further inputs sent')


if __name__ == '__main__':
    main()
