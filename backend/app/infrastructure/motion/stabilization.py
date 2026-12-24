import cv2 as cv
import numpy as np


class TrackingLost(ValueError):
    pass


def compensate(points, origin):
    # Map current frame back to the initial coordinate system, avoiding summed drift.
    transform, inliers = cv.estimateAffinePartial2D(
        points, origin, method=cv.RANSAC, ransacReprojThreshold=1.5)
    if transform is None or inliers.mean() < 0.65 or inliers.sum() < 10:
        raise TrackingLost('Нет согласованного движения опорных точек')
    matrix, offset = transform[:, :2], transform[:, 2]
    if not 0.5 < np.linalg.det(matrix) < 2:
        raise TrackingLost('Слишком большое изменение масштаба')
    return matrix, offset, float(inliers.mean())
