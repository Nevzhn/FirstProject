"""Generate reproducible synthetic videos and compare measured shifts with ground truth."""
import argparse
import json
from pathlib import Path
import tempfile

import cv2 as cv
import numpy as np

from app.infrastructure.motion.analyzer import analyze

TARGET = (200, 125, 80, 70)
REFERENCE = (15, 20, 130, 275)
CASES = [
    ('static', 0, 0, False, 'still'),
    ('pan_rotate_zoom', 0, 0, True, 'still'),
    ('right', 12, 0, False, 'right'),
    ('left', -18, 0, False, 'left'),
    ('up', 0, -9, False, 'up'),
    ('down', 0, 16, False, 'down'),
    ('right_camera', 12, 0, True, 'right'),
    ('left_camera', -18, 0, True, 'left'),
    ('up_camera', 0, -9, True, 'up'),
    ('down_camera', 0, 16, True, 'down'),
    ('return', 15, 0, True, 'right'),
    ('low_texture', 0, 0, False, 'uncertain'),
    ('occluded', 12, 0, False, 'uncertain'),
]


def generate(path, name, dx, dy, camera):
    rng = np.random.default_rng(42)
    bg = cv.resize(rng.integers(50, 180, (80, 120), dtype=np.uint8), (480, 320))
    part = cv.resize(rng.integers(10, 250, (25, 28), dtype=np.uint8), (112, 100))
    cv.circle(part, (56, 50), 24, 245, 3)
    writer = cv.VideoWriter(str(path), cv.VideoWriter_fourcc(*'MJPG'), 20, (480, 320))
    if not writer.isOpened():
        raise RuntimeError('MJPG encoder unavailable')
    try:
        for i in range(41):
            t = i / 40
            fraction = min(1., t*1.25) if name != 'return' else min(1., (1-abs(2*t-1))*1.2)
            x, y = 184+round(dx*fraction), 110+round(dy*fraction)
            image = bg.copy()
            image[y:y+100, x:x+112] = part
            if camera:
                matrix = cv.getRotationMatrix2D((240, 160), 4*t, 1+0.03*t)
                matrix[:, 2] += [20*t, -12*t]
                image = cv.warpAffine(image, matrix, (480, 320))
            if name == 'low_texture':
                image.fill(110)
            if name == 'occluded' and i > 18:
                image[75:245, 130:350] = 100
            writer.write(cv.cvtColor(image, cv.COLOR_GRAY2BGR))
    finally:
        writer.release()


def run(folder):
    cv.setNumThreads(1)
    results, errors = [], []
    for name, dx, dy, camera, expected in CASES:
        path = folder / (name+'.avi')
        generate(path, name, dx, dy, camera)
        result = analyze(path, TARGET)
        actual = result.get('peak_direction', 'uncertain')
        error = None
        if expected != 'uncertain' and actual != 'uncertain':
            error = abs(result['peak_px'] - float(np.hypot(dx, dy)))
            errors.append(error)
        passed = actual == expected and (error is None or error <= 1.)
        results.append(dict(case=name, expected=expected, actual=actual, passed=passed, error=error,
                            peak_px=result.get('peak_px'), reference_px=result.get('max_reference_px')))
        print(f"{name:18} {expected:10} {actual:10} {str(result.get('peak_px', '-')):8} {passed}")
    report = dict(opencv=cv.__version__, passed=sum(r['passed'] for r in results), total=len(results),
                  measured=len(errors), mae_px=float(np.mean(errors)) if errors else None, cases=results)
    (folder / 'results.json').write_text(json.dumps(report, indent=2))
    print({k:v for k,v in report.items() if k != 'cases'})
    return report['passed'] == report['total']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='New directory for example AVI files and results')
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        success = run(args.output)
    else:
        with tempfile.TemporaryDirectory() as temp:
            success = run(Path(temp))
    raise SystemExit(0 if success else 1)
