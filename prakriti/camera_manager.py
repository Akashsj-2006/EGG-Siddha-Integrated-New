import logging
import threading
import time

import cv2

from config import (
    CAMERA_FORMAT,
    CAMERA_HEIGHT,
    CAMERA_WIDTH,
    CAPTURE_JPEG_QUALITY,
    DEFAULT_CAMERA_ZOOM,
    MAX_CAMERA_ZOOM,
    MIN_CAMERA_ZOOM,
    PREVIEW_JPEG_QUALITY,
    PREVIEW_WIDTH,
)

log = logging.getLogger("prakriti.camera")


class PiCamera:
    """Single Picamera2 controller shared by every UI served by this backend."""

    def __init__(self):
        self.cam = None
        self.lock = threading.Lock()
        self.error = None
        self.zoom = DEFAULT_CAMERA_ZOOM

    def start(self):
        if self.cam is not None:
            return

        with self.lock:
            if self.cam is not None:
                return
            try:
                from picamera2 import Picamera2

                cam = Picamera2()
                cam.configure(
                    cam.create_video_configuration(
                        main={
                            "size": (CAMERA_WIDTH, CAMERA_HEIGHT),
                            "format": CAMERA_FORMAT,
                        }
                    )
                )
                cam.start()
                time.sleep(1)
                self.cam = cam
                self.error = None
            except Exception as exc:
                self.error = str(exc)
                log.warning("Picamera2 startup failed: %s", exc)
                raise RuntimeError(self.error) from exc

    def set_zoom(self, level):
        level = float(level)
        if not MIN_CAMERA_ZOOM <= level <= MAX_CAMERA_ZOOM:
            raise ValueError(
                f"Zoom must be between {MIN_CAMERA_ZOOM:.1f}x and {MAX_CAMERA_ZOOM:.1f}x"
            )
        with self.lock:
            self.zoom = level
        log.info("Camera zoom set to %.1fx", level)

    def grab(self):
        """Capture one frame and apply centred software zoom."""
        self.start()

        with self.lock:
            frame = self.cam.capture_array()
            zoom = self.zoom

        if zoom > 1.0:
            height, width = frame.shape[:2]
            crop_width = int(width / zoom)
            crop_height = int(height / zoom)
            x1 = (width - crop_width) // 2
            y1 = (height - crop_height) // 2
            frame = frame[y1:y1 + crop_height, x1:x1 + crop_width]
            frame = cv2.resize(
                frame, (width, height), interpolation=cv2.INTER_LINEAR
            )

        return frame

    def preview_jpeg(self, width=PREVIEW_WIDTH, quality=PREVIEW_JPEG_QUALITY):
        frame = self.grab()
        if frame.shape[1] > width:
            frame = cv2.resize(
                frame,
                (width, int(frame.shape[0] * width / frame.shape[1])),
                interpolation=cv2.INTER_AREA,
            )

        ok, encoded = cv2.imencode(
            ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality]
        )
        if not ok:
            raise RuntimeError("JPEG encoding failed")
        return encoded.tobytes()

    def save(self, path):
        if not cv2.imwrite(
            str(path),
            self.grab(),
            [cv2.IMWRITE_JPEG_QUALITY, CAPTURE_JPEG_QUALITY],
        ):
            raise RuntimeError("Could not save camera frame")

    def stop(self):
        """Release the camera cleanly when the backend shuts down."""
        with self.lock:
            if self.cam is not None:
                try:
                    self.cam.stop()
                    self.cam.close()
                finally:
                    self.cam = None
