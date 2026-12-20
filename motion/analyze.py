"""Estimate image-plane translation of a selected part relative to a reference."""
import argparse
import base64
import shlex
import json
import math
from pathlib import Path

import cv2 as cv
import numpy as np


class TrackingLost(ValueError):
    pass


def mask_for(shape, box):
    x, y, w, h = box
    if min(x, y) < 0 or min(w, h) < 12 or x+w > shape[1] or y+h > shape[0]:
        raise ValueError(f'Некорректная область {box}, размер кадра {shape[1]}×{shape[0]}')
    mask = np.zeros(shape, np.uint8)
    mask[y:y+h, x:x+w] = 255
    return mask


def corners(gray, mask, minimum):
    pts = cv.goodFeaturesToTrack(gray, 250, 0.015, 6, mask=mask, blockSize=5)
    if pts is None or len(pts) < minimum:
        raise TrackingLost('Недостаточно контрастных точек в выбранной области')
    return pts.reshape(-1, 2)


def flow(previous, current, points):
    options = dict(winSize=(21, 21), maxLevel=3)
    nxt, ok, error = cv.calcOpticalFlowPyrLK(previous, current, points, None, **options)
    back, reverse, _ = cv.calcOpticalFlowPyrLK(current, previous, nxt, None, **options)
    height, width = current.shape
    valid = (ok.ravel() == 1) & (reverse.ravel() == 1) & (error.ravel() < 30)
    valid &= np.linalg.norm(back-points, axis=1) < 1.0
    valid &= ((nxt >= 0) & (nxt < [width, height])).all(axis=1)
    return nxt, valid


def track(capture, first, target, reference, count, fps, start):
    prev = cv.cvtColor(first, cv.COLOR_BGR2GRAY)
    roi = mask_for(prev.shape, target)
    if reference:
        background = mask_for(prev.shape, reference)
        if np.any(roi & background):
            raise ValueError('Область детали пересекается с опорной областью')
    else:
        background = cv.bitwise_not(cv.dilate(roi, np.ones((41, 41), np.uint8)))
    bg = corners(prev, background, 12)
    obj = corners(prev, roi, 6)
    points = origin = np.vstack([bg, obj])
    is_ref = np.arange(len(points)) < len(bg)
    center = np.mean(obj, axis=0)
    for index in range(1, count):
        ok, image = capture.read()
        if not ok:
            raise TrackingLost('Запись закончилась до конца выбранного интервала')
        gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
        if gray.shape != prev.shape:
            raise TrackingLost('Размер кадра изменился')
        nxt, valid = flow(prev, gray, points)
        origin, points, is_ref = origin[valid], nxt[valid], is_ref[valid]
        if is_ref.sum() < max(12, len(bg)*0.4) or (~is_ref).sum() < max(6, len(obj)*0.4):
            raise TrackingLost('Потеряны точки детали или фона')
        # Map current frame back to the initial coordinate system, avoiding summed drift.
        transform, inliers = cv.estimateAffinePartial2D(
            points[is_ref], origin[is_ref], method=cv.RANSAC, ransacReprojThreshold=1.5)
        if transform is None or inliers.mean() < 0.65 or inliers.sum() < 10:
            raise TrackingLost('Нет согласованного движения опорных точек')
        matrix, offset = transform[:, :2], transform[:, 2]
        if not 0.5 < np.linalg.det(matrix) < 2:
            raise TrackingLost('Слишком большое изменение масштаба')
        delta = points[~is_ref] @ matrix.T + offset - origin[~is_ref]
        shift = np.median(delta, axis=0)
        if (np.linalg.norm(delta-shift, axis=1) < 2).mean() < 0.65:
            raise TrackingLost('Точки детали движутся несогласованно')
        camera = np.linalg.solve(matrix, center-offset) - center
        yield dict(seconds=round(start+index/fps, 4), dx=float(shift[0]), dy=float(shift[1]),
                   reference_px=float(np.linalg.norm(camera)), points=int((~is_ref).sum()),
                   inlier_ratio=float(inliers.mean()))
        prev = gray


def analyze(path, target, reference=None, start=0., seconds=5., threshold=2., preview=None):
    if not Path(path).is_file():
        raise ValueError('Видеофайл не найден')
    if not (math.isfinite(start) and start >= 0 and 0 < seconds <= 60 and
            math.isfinite(threshold) and threshold > 0):
        raise ValueError('Нужны начало ≥ 0, длительность до 60 секунд и положительный порог')
    cap = cv.VideoCapture(str(path))
    try:
        fps = cap.get(cv.CAP_PROP_FPS)
        if not cap.isOpened() or not 0 < fps <= 500:
            raise ValueError('Не удалось прочитать видео или определить FPS')
        begin = round(start*fps)
        if begin:
            cap.set(cv.CAP_PROP_POS_FRAMES, begin)
        ok, first = cap.read()
        if not ok:
            raise ValueError('Нет кадра в выбранной точке')
        if preview:
            if preview.suffix.lower() == '.html':
                template = Path(__file__).with_name('select.html').read_text()
                image = base64.b64encode(cv.imencode('.png', first)[1]).decode()
                command = shlex.join(['python', 'analyze.py', str(Path(path).resolve()),
                                      '--start', str(start), '--seconds', str(seconds),
                                      '--threshold', str(threshold)])
                literal = json.dumps(command).replace('<', r'\u003c')
                preview.write_text(template.replace('IMAGE_DATA', image).replace('COMMAND_PREFIX', literal))
            elif not cv.imwrite(str(preview), first):
                raise ValueError('Не удалось сохранить первый кадр')
            return {'width': first.shape[1], 'height': first.shape[0]}
        count = round(seconds*fps)
        length = int(cap.get(cv.CAP_PROP_FRAME_COUNT))
        if length > 0:
            count = min(count, length-begin)
        samples = []
        try:
            if count < 4:
                raise TrackingLost('Слишком короткий фрагмент')
            samples.extend(track(cap, first, target, reference, count, fps, begin/fps))
        except TrackingLost as error:
            return dict(status='uncertain', reason=str(error), frames=len(samples)+1, samples=samples)
    finally:
        cap.release()
    # Median over three successive frames suppresses single-frame spikes.
    xy = np.array([[s['dx'], s['dy']] for s in samples])
    filtered = np.median(np.lib.stride_tricks.sliding_window_view(xy, 3, axis=0), axis=-1)
    magnitudes = np.linalg.norm(filtered, axis=1)
    peak = int(magnitudes.argmax())
    dx, dy = filtered[peak]
    direction = 'still'
    if magnitudes[peak] >= threshold:
        direction = ('right' if dx > 0 else 'left') if abs(dx) >= abs(dy) else ('down' if dy > 0 else 'up')
    return dict(status='ok', frames=len(samples)+1, threshold_px=threshold, peak_direction=direction,
                peak_px=round(float(magnitudes[peak]), 3), peak_seconds=samples[peak+1]['seconds'],
                peak_dx=round(float(dx), 3), peak_dy=round(float(dy), 3),
                max_reference_px=round(max(s['reference_px'] for s in samples), 3), samples=samples)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('video', type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--target', type=int, nargs=4, metavar=('X','Y','W','H'))
    mode.add_argument('--preview', type=Path)
    parser.add_argument('--reference', type=int, nargs=4, metavar=('X','Y','W','H'))
    parser.add_argument('--start', type=float, default=0.)
    parser.add_argument('--seconds', type=float, default=5.)
    parser.add_argument('--threshold', type=float, default=2.)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    if args.preview and args.json and args.preview.resolve() == args.json.resolve():
        parser.error('Для отчёта и предпросмотра нужны разные пути')
    for dest in (args.preview, args.json):
        if dest and dest.exists():
            parser.error(f'Файл уже существует: {dest}')
    if args.preview and args.preview.suffix.lower() not in ('.png', '.jpg', '.html'):
        parser.error('Для кадра используйте .html, .png или .jpg')
    try:
        result = analyze(args.video, args.target, args.reference, args.start, args.seconds, args.threshold, args.preview)
        if args.json:
            args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        result.pop('samples', None)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, cv.error) as error:
        parser.error(str(error))
