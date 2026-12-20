"""What Jarvis sees: one sharp picture from the webcam, for questions about things held up to it.

The picture stays in memory, goes to Gemini with the question (the user's own key) and is never saved.
"""
import threading
import time

import camera

WIDTH, HEIGHT, QUALITY = 1280, 720, 85
_lock = threading.Lock()


class Dark(RuntimeError):
    """The camera works but shows only black."""


def _sharp(cv2, img) -> float:
    return float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


def finish(cv2, img) -> bytes:
    """Lighten a dark picture, then pack it as JPEG."""
    import numpy as np
    light = float(img[::8, ::8].mean())
    if light < 8 and float(img[::8, ::8].std()) < 8:
        raise Dark("The camera picture is black: its cover is closed or the room is dark.")
    if light < 70:
        x = np.arange(256) / 255 * min(95 / light, 8.0)
        img = cv2.LUT(cv2.GaussianBlur(img, (3, 3), 0), (255 * (1 - np.exp(-1.25 * x))).clip(0, 255).astype(np.uint8))
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])[1].tobytes()


def _from_webcam() -> bytes:
    import cv2
    from actions.screen_processor import _get_camera_index
    cap = cv2.VideoCapture(_get_camera_index(), cv2.CAP_DSHOW)
    try:
        if not cap.isOpened():
            raise RuntimeError("The webcam is not available. Another program may be using it.")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
        # The first pictures are too dark or too bright: wait until the light has settled, then keep the sharpest of a few.
        end, was, good = time.time() + 5, None, []
        while time.time() < end and len(good) < 4:
            ok, img = cap.read()
            if not ok:
                time.sleep(0.03)
                continue
            light = float(img[::8, ::8].mean())
            if good or (was is not None and abs(light - was) < 2 + was * 0.04):
                good.append(img)
            was, last = light, img
        if was is None:
            raise RuntimeError("The webcam gave no picture. Another program may be using it.")
        return finish(cv2, max(good or [last], key=lambda i: _sharp(cv2, i)))
    finally:
        cap.release()


def picture() -> bytes:
    """A JPEG of what the webcam sees now. Finger control, if it is on, hands over its own picture and stays on."""
    with _lock:
        if not camera.running():
            return _from_webcam()
        data = camera.picture()
        if data:
            return data
        camera.stop()  # it did not answer: borrow the webcam from it for a moment
        try:
            return _from_webcam()
        finally:
            threading.Thread(target=camera.start, daemon=True).start()
