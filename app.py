import os
import sys
import math
import time
import subprocess
import importlib
import urllib.request

# ---- দরকারি প্যাকেজ নিজে ইনস্টল করে নেবে ----
if sys.platform == "win32":
    for _mod, _pkg in [("comtypes", "comtypes"), ("pycaw", "pycaw"), ("winocr", "winocr")]:
        try:
            importlib.import_module(_mod)
        except ImportError:
            print(f"{_pkg} ইনস্টল হচ্ছে...")
            subprocess.call([sys.executable, "-m", "pip", "install", _pkg])

import cv2
import numpy as np
import mediapipe as mp
import pyautogui
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

try:
    import winocr
except Exception as _e:
    winocr = None
    print("OCR চালু হয়নি:", _e)

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/"
             "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task")
MODEL_PATH = os.path.join(BASE_DIR, "hand_landmarker.task")

CAM_W, CAM_H = 640, 480

# ---- সেটিং ----
VOL_GAIN = 2.0            # বাড়ালে অল্প সরালেই ভলিউম বেশি বদলাবে
PLAY_HOLD_SEC = 0.51      # পাঁচ আঙুল এতক্ষণ খোলা রাখলে প্লে/পজ
SKIP_HOLD_SEC = 0.6
SKIP_COOLDOWN = 2.0
STABLE_FRAMES = 3
PLAY_KEY = "playpause"    # কাজ না করলে "k" দিন

CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15),
    (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
]


def ensure_model():
    if not os.path.exists(MODEL_PATH):
        print("মডেল ফাইল ডাউনলোড হচ্ছে...")
        urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
        print("ডাউনলোড শেষ।")


class OneEuro:
    def __init__(self, min_cutoff=1.0, beta=8.0, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.reset()

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def reset(self):
        self.x_prev = None
        self.t_prev = None
        self.dx_prev = 0.0

    def __call__(self, x, t):
        if self.x_prev is None:
            self.x_prev, self.t_prev = x, t
            return x
        dt = max(t - self.t_prev, 1e-3)
        dx = (x - self.x_prev) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        dx_hat = a_d * dx + (1 - a_d) * self.dx_prev
        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        a = self._alpha(cutoff, dt)
        x_hat = a * x + (1 - a) * self.x_prev
        self.x_prev, self.dx_prev, self.t_prev = x_hat, dx_hat, t
        return x_hat


class Volume:
    def __init__(self):
        self.ep = None
        try:
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            dev = AudioUtilities.GetSpeakers()
            if hasattr(dev, "EndpointVolume"):
                self.ep = dev.EndpointVolume
            else:
                itf = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                self.ep = cast(itf, POINTER(IAudioEndpointVolume))
        except Exception as e:
            print("pycaw চালু হয়নি, কী-প্রেস ব্যবহার হবে:", e)
        self._fallback_level = 0.5

    def get(self):
        if self.ep:
            return float(self.ep.GetMasterVolumeLevelScalar())
        return self._fallback_level

    def set(self, v):
        v = min(1.0, max(0.0, v))
        if self.ep:
            self.ep.SetMasterVolumeLevelScalar(v, None)
        else:
            steps = int(round((v - self._fallback_level) / 0.02))
            key = "volumeup" if steps > 0 else "volumedown"
            for _ in range(abs(steps)):
                pyautogui.press(key)
            self._fallback_level += steps * 0.02


# ---------------- অ্যাড স্কিপ (স্ক্রিনের লেখা পড়ে) ----------------
def find_skip_with_ocr(img):
    result = winocr.recognize_pil_sync(img, "en")
    found = []
    for line in result.get("lines", []):
        for w in line.get("words", []):
            text = w.get("text", "").strip().lower()
            if text.startswith("skip"):
                r = w["bounding_rect"]
                found.append((r["x"] + r["width"] / 2, r["y"] + r["height"] / 2))
    if not found:
        return None
    found.sort(key=lambda p: p[1], reverse=True)
    return found[0]


def click_skip_button():
    if winocr is None:
        print("OCR নেই, তাই স্কিপ করা গেল না।")
        return False
    shot = pyautogui.screenshot()
    try:
        pos = find_skip_with_ocr(shot)
    except Exception as e:
        print("OCR এরর:", e)
        return False
    if pos is None:
        print("স্ক্রিনে 'Skip' লেখা পাওয়া যায়নি।")
        return False
    sw, sh = pyautogui.size()
    cx = pos[0] * sw / shot.width
    cy = pos[1] * sh / shot.height
    old = pyautogui.position()
    pyautogui.click(cx, cy)
    pyautogui.moveTo(old.x, old.y)
    print(f"Skip ক্লিক হয়েছে ({int(cx)}, {int(cy)})")
    return True


# ---------------- ভঙ্গি চেনা ----------------
def fingers_up(lm):
    tips, pips = [8, 12, 16, 20], [6, 10, 14, 18]
    return [lm[t].y < lm[p].y for t, p in zip(tips, pips)]


def classify(lm):
    idx, mid, ring, pinky = fingers_up(lm)
    if idx and mid and ring and pinky:
        return "PALM"      # পাঁচ আঙুল -> প্লে/পজ
    if idx and mid and ring and not pinky:
        return "THREE"     # তিন আঙুল -> অ্যাড স্কিপ
    if idx and not ring and not pinky:
        return "VOL"       # এক বা দুই আঙুল -> ভলিউম (ডানে/বামে)
    return "NONE"


def draw_hand(frame, lm):
    h, w = frame.shape[:2]
    pts = [(int(p.x * w), int(p.y * h)) for p in lm]
    for a, b in CONNECTIONS:
        cv2.line(frame, pts[a], pts[b], (255, 200, 0), 2)
    for p in pts:
        cv2.circle(frame, p, 3, (0, 0, 255), -1)


def draw_progress(frame, frac, color):
    cv2.ellipse(frame, (CAM_W - 50, 50), (25, 25), 0, 0,
                int(360 * min(frac, 1)), color, 4)


def main():
    ensure_model()
    options = vision.HandLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=MODEL_PATH),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1,
        min_hand_detection_confidence=0.6,
        min_hand_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )
    landmarker = vision.HandLandmarker.create_from_options(options)

    WIN = "Hand Control (q = quit)"
    cap = cv2.VideoCapture(0)
    cap.set(3, CAM_W)
    cap.set(4, CAM_H)

    fvol = OneEuro(min_cutoff=1.5, beta=3.0)
    volume = Volume()

    start = time.time()
    last_ts = -1
    mode, cand, cand_n = "NONE", "NONE", 0
    ref_x = ref_v = None
    hold_since = None
    fired = False
    last_skip = 0
    flash, flash_until = "", 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame = cv2.flip(frame, 1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

        now = time.time()
        ts = int((now - start) * 1000)
        if ts <= last_ts:
            ts = last_ts + 1
        last_ts = ts
        res = landmarker.detect_for_video(mp_image, ts)

        raw_mode = "NONE"
        lm = None
        if res.hand_landmarks:
            lm = res.hand_landmarks[0]
            draw_hand(frame, lm)
            raw_mode = classify(lm)

        if raw_mode == cand:
            cand_n += 1
        else:
            cand, cand_n = raw_mode, 1
        if cand_n >= STABLE_FRAMES and cand != mode:
            mode = cand
            fvol.reset()
            ref_x = ref_v = None
            hold_since = None
            fired = False

        if lm is not None:
            if mode == "VOL":
                # শুধু ডানে = বাড়বে, বামে = কমবে (শাহাদত ও মধ্যমার মাঝামাঝি বিন্দু)
                x = fvol((lm[8].x + lm[12].x) / 2, now)
                if ref_x is None:
                    ref_x, ref_v = x, volume.get()
                volume.set(ref_v + (x - ref_x) * VOL_GAIN)

            elif mode == "PALM":
                if hold_since is None:
                    hold_since = now
                held = now - hold_since
                if not fired:
                    draw_progress(frame, held / PLAY_HOLD_SEC, (0, 255, 255))
                    if held >= PLAY_HOLD_SEC:
                        pyautogui.press(PLAY_KEY)
                        fired = True
                        flash, flash_until = "PLAY / PAUSE", now + 0.8

            elif mode == "THREE":
                if hold_since is None:
                    hold_since = now
                held = now - hold_since
                if not fired:
                    draw_progress(frame, held / SKIP_HOLD_SEC, (255, 0, 255))
                    if held >= SKIP_HOLD_SEC and now - last_skip > SKIP_COOLDOWN:
                        fired = True
                        last_skip = now
                        cv2.moveWindow(WIN, -2000, 0)
                        cv2.waitKey(150)
                        ok_skip = click_skip_button()
                        cv2.moveWindow(WIN, 60, 60)
                        if ok_skip:
                            flash, flash_until = "AD SKIPPED", now + 1.5
                        else:
                            flash, flash_until = "SKIP NOT FOUND", now + 2.0
        else:
            fvol.reset()

        cv2.putText(frame, f"Mode: {mode}", (20, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2)
        if mode == "VOL":
            v = volume.get()
            cv2.rectangle(frame, (20, 90), (40, 290), (255, 255, 255), 2)
            cv2.rectangle(frame, (20, 290 - int(200 * v)), (40, 290), (0, 200, 0), -1)
            cv2.putText(frame, f"{int(v * 100)}%", (50, 285), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        if now < flash_until:
            cv2.putText(frame, flash, (20, CAM_H - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 3)

        cv2.imshow(WIN, frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    cap.release()
    landmarker.close()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()