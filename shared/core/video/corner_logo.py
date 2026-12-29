"""Locate a persistent upper-right mark in source pixels, before channel compositing."""
from __future__ import annotations

import math

import cv2
import numpy as np


def source_box(rect, width, height):
    """Convert normalized x,y,w,h to an outward-rounded, even FFmpeg crop."""
    x, y, w, h = map(float, rect)
    if not (.55 <= x < 1 and 0 <= y < .3 and 0 < w <= .4 and 0 < h <= .25
            and x + w <= 1.000001 and y + h <= .35):
        raise ValueError("Invalid top-right logo rectangle")
    left = int(x * width) // 2 * 2
    top = int(y * height) // 2 * 2
    right = min(width // 2 * 2, math.ceil(round((x + w) * width / 2, 9)) * 2)
    bottom = min(height // 2 * 2, math.ceil(round((y + h) * height / 2, 9)) * 2)
    if min(right - left, bottom - top) < 6:
        raise ValueError("Logo rectangle too small")
    return left, top, right - left, bottom - top


def persistent_mark(samples):
    """Reject large static backgrounds and isolated edges in a 384px corner sample."""
    if len(samples) < 5:
        return None
    edges = [cv2.dilate(cv2.Canny(frame, 60, 135), np.ones((3, 3), np.uint8)) for frame in samples]
    mask = (np.mean(edges, axis=0) > 155).astype(np.uint8)
    zones = cv2.dilate(mask, np.ones((9, 13), np.uint8))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(zones)
    choices = []
    for i, (x, y, w, h, _) in enumerate(stats[1:].tolist(), 1):
        pixels = np.count_nonzero(mask[labels == i])
        if not (36 <= w <= 280 and 14 <= h <= min(172, len(mask)*.65)
                and 0.8 <= w/h <= 8 and pixels >= 160 and .06 < pixels/(w*h) < .74):
            continue
        choices.append((pixels, x, y, w, h))
    if not choices:
        return None
    _, x, y, w, h = max(choices)
    x0, y0 = max(0, x-6), max(0, y-6)
    return (.6+x0/960, .22*y0/len(mask), (min(384, x+w+6)-x0)/960,
            .22*(min(len(mask), y+h+6)-y0)/len(mask))


def locate_logo(path, ranges, setting=True):
    if setting is False:
        return None
    cap = cv2.VideoCapture(str(path))
    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if not cap.isOpened() or min(width, height) < 32:
            raise ValueError("Unable to inspect source video")
        if isinstance(setting, (list, tuple)):
            return source_box(setting, width, height)
        samples = []
        for i in range(9):
            pos = (i + .5) * len(ranges) / 9
            start, end = map(float, ranges[int(pos)])
            cap.set(cv2.CAP_PROP_POS_MSEC, (start + (pos % 1)*(end-start))*1000)
            ok, frame = cap.read()
            if ok:
                corner = frame[:round(height*.22), round(width*.6):]
                samples.append(cv2.resize(corner, (384, round(960*height/width*.22)),
                                          interpolation=cv2.INTER_AREA))
        if len(samples) < 5:
            raise ValueError("Insufficient decoded frames for logo check")
        rect = persistent_mark(samples)
        return source_box(rect, width, height) if rect else None
    finally:
        cap.release()


def blur_chain(chain, index, box):
    """Keep the blur branch confined to the source, even with a second channel overlay."""
    if not box:
        return chain
    x, y, w, h = box
    sigma = max(6, min(45, round(min(w, h)*.32)))
    return (chain + f"split=2[raw{index}][corner{index}];"
            f"[corner{index}]crop={w}:{h}:{x}:{y},gblur=sigma={sigma}:steps=3[soft{index}];"
            f"[raw{index}][soft{index}]overlay={x}:{y}:shortest=1,")
