
import os
import math
import time
import urllib.request

import cv2
import mediapipe as mp
import pyautogui

from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision


# ---------------- BASIC SETTINGS ----------------

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
)

MODEL_PATH = os.path.join(BASE_DIR, "hand_landmarker.task")

CAM_W, CAM_H = 640, 480


# ---------------- SCROLL SETTINGS ----------------

HAND_SIDE = "right"

SCROLL_SPEED = 500
RAMP_SEC = 0.8

STABLE_FRAMES = 3

FINGER_MARGIN = 0.02

CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17)
]


# ---------------- MODEL DOWNLOAD ----------------

def ensure_model():

    if not os.path.exists(MODEL_PATH):

        print("MediaPipe model downloading...")

        urllib.request.urlretrieve(
            MODEL_URL,
            MODEL_PATH
        )

        print("Model downloaded successfully!")


# ---------------- HAND DRAWING ----------------

def draw_hand(frame, lm, color):

    h, w = frame.shape[:2]

    pts = [
        (int(p.x * w), int(p.y * h))
        for p in lm
    ]

    for a, b in CONNECTIONS:

        cv2.line(
            frame,
            pts[a],
            pts[b],
            color,
            2
        )

    for p in pts:

        cv2.circle(
            frame,
            p,
            3,
            (0, 0, 255),
            -1
        )


# ---------------- FINGER DETECTION ----------------

def finger_extended(lm, tip, pip):

    return lm[tip].y < lm[pip].y - FINGER_MARGIN


def classify(lm):

    index = finger_extended(lm, 8, 6)

    middle = finger_extended(lm, 12, 10)

    ring = finger_extended(lm, 16, 14)

    pinky = finger_extended(lm, 20, 18)

    # Only index finger = Scroll DOWN

    if index and not middle and not ring and not pinky:

        return "DOWN"

    # Index + middle finger = Scroll UP

    if index and middle and not ring and not pinky:

        return "UP"

    # Fist or any other combination = STOP

    return "STOP"


# ---------------- SELECT HAND ----------------

def pick_hand(hands, side):

    if not hands:
        return None

    if side == "right":

        return max(
            hands,
            key=lambda h: h[0].x
        )

    return min(
        hands,
        key=lambda h: h[0].x
    )


# ---------------- MAIN FUNCTION ----------------

def main():

    global HAND_SIDE

    ensure_model()

    options = vision.HandLandmarkerOptions(

        base_options=mp_python.BaseOptions(
            model_asset_path=MODEL_PATH
        ),

        running_mode=vision.RunningMode.VIDEO,

        num_hands=2,

        min_hand_detection_confidence=0.5,

        min_hand_presence_confidence=0.4,

        min_tracking_confidence=0.4
    )

    landmarker = vision.HandLandmarker.create_from_options(
        options
    )

    # Open Windows camera

    cap = cv2.VideoCapture(
        0,
        cv2.CAP_DSHOW
    )

    if not cap.isOpened():

        cap.release()

        cap = cv2.VideoCapture(0)

    if not cap.isOpened():

        landmarker.close()

        print("ERROR: Camera could not be opened!")

        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAM_W)

    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_H)

    WIN = "Two Finger Scroll Control"

    start = time.monotonic()

    last_ts = -1

    last_t = time.monotonic()

    mode = "STOP"

    cand = "STOP"

    cand_n = 0

    hold_since = None

    acc = 0.0

    print("Gesture Scroll Controller Started!")

    print("Index Finger       = Scroll DOWN")

    print("Index + Middle     = Scroll UP")

    print("Fist / Other       = STOP")

    print("Q = Quit | H = Switch Hand")

    try:

        while True:

            ok, frame = cap.read()

            if not ok:

                print("Camera frame not received!")

                break

            # Mirror camera

            frame = cv2.flip(frame, 1)

            rgb = cv2.cvtColor(
                frame,
                cv2.COLOR_BGR2RGB
            )

            mp_image = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=rgb
            )

            now = time.monotonic()

            dt = min(now - last_t, 0.2)

            last_t = now

            ts = int((now - start) * 1000)

            if ts <= last_ts:

                ts = last_ts + 1

            last_ts = ts

            res = landmarker.detect_for_video(
                mp_image,
                ts
            )

            hands = res.hand_landmarks or []

            for h in hands:

                draw_hand(
                    frame,
                    h,
                    (120, 120, 120)
                )

            lm = pick_hand(
                hands,
                HAND_SIDE
            )

            raw = "STOP"

            if lm is not None:

                draw_hand(
                    frame,
                    lm,
                    (255, 200, 0)
                )

                raw = classify(lm)

            # Gesture stabilization

            if raw == cand:

                cand_n += 1

            else:

                cand = raw

                cand_n = 1

            # Change mode only after stable frames

            if cand_n >= STABLE_FRAMES and cand != mode:

                mode = cand

                hold_since = (
                    now if mode in ("UP", "DOWN")
                    else None
                )

                acc = 0.0

            # ---------------- SCROLL CONTROL ----------------

            status = "SCROLL STOP"

            if mode in ("UP", "DOWN") and hold_since is not None:

                held = now - hold_since

                speed = SCROLL_SPEED * min(
                    1.0,
                    held / RAMP_SEC
                )

                # Positive = UP
                # Negative = DOWN

                if mode == "UP":

                    acc += speed * dt

                else:

                    acc -= speed * dt

                if abs(acc) >= 1:

                    amount = int(acc)

                    pyautogui.scroll(amount)

                    acc -= amount

                status = (
                    "SCROLL UP"
                    if mode == "UP"
                    else "SCROLL DOWN"
                )

            else:

                acc = 0.0

            # ---------------- DISPLAY ----------------

            cv2.putText(
                frame,
                f"Mode: {mode}",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 255, 0),
                2
            )

            cv2.putText(
                frame,
                status,
                (20, 75),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 0, 255) if mode != "STOP"
                else (0, 165, 255),
                2
            )

            cv2.putText(
                frame,
                f"Hand: {HAND_SIDE}",
                (20, 110),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (255, 255, 255),
                2
            )

            cv2.putText(
                frame,
                "Index = DOWN | Index+Middle = UP",
                (20, CAM_H - 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (255, 255, 255),
                1
            )

            cv2.imshow(WIN, frame)

            key = cv2.waitKey(1) & 0xFF

            if key == ord("q"):

                break

            if key == ord("h"):

                HAND_SIDE = (
                    "left"
                    if HAND_SIDE == "right"
                    else "right"
                )

                mode = "STOP"

                cand = "STOP"

                cand_n = 0

                hold_since = None

                acc = 0.0

    finally:

        cap.release()

        landmarker.close()

        cv2.destroyAllWindows()

        print("Scroll Controller Closed!")


if __name__ == "__main__":

    main()
