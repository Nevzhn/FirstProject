import cv2 as cv
import numpy as np

from .stabilization import TrackingLost, compensate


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
        matrix, offset, ratio = compensate(points[is_ref], origin[is_ref])
        delta = points[~is_ref] @ matrix.T + offset - origin[~is_ref]
        shift = np.median(delta, axis=0)
        if (np.linalg.norm(delta-shift, axis=1) < 2).mean() < 0.65:
            raise TrackingLost('Точки детали движутся несогласованно')
        camera = np.linalg.solve(matrix, center-offset) - center
        yield dict(seconds=round(start+index/fps, 4), dx=float(shift[0]), dy=float(shift[1]),
                   reference_px=float(np.linalg.norm(camera)), points=int((~is_ref).sum()),
                   inlier_ratio=ratio)
        prev = gray
