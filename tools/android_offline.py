"""The app on a connected Android device with its server out of reach.

    python tools/android_offline.py app.apk http://127.0.0.1:8431 name password token-file shots

Installs the app afresh, signs in, waits until it says the whole library is on
the device, cuts the way to the server, kills the app and starts it again.  It
opens a piece and draws on it, is killed once more, and is given the server
back: the stroke has to arrive.  `app/tools/offline-walk.mjs` goes through the
rest of what can be done meanwhile, in a browser.
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

import android_stand as stand
from android_stand import APP, adb, find, screen, shot, sign_in, tap


def strokes(url: str, token: str) -> int:
    def get(path):
        asked = urllib.request.Request(url + path, headers={"Authorization": f"Bearer {token}"})
        return json.load(urllib.request.urlopen(asked))
    return sum(1 for p in get("/api/pieces")
               for m in get(f"/api/pieces/{p['id']}/annotations?after=0&history=0")["added"] if m["kind"] == "ink")


def start() -> None:
    adb("shell", "am", "force-stop", APP)
    time.sleep(1)
    adb("shell", "monkey", "-p", APP, "-c", "android.intent.category.LAUNCHER", "1")


def press(pattern: str) -> None:
    tap(find(pattern))


if __name__ == "__main__":
    apk, url, name, password = sys.argv[1:5]
    token, stand.shots = Path(sys.argv[5]).read_text().strip(), Path(sys.argv[6])
    port = url.rsplit(":", 1)[-1]
    adb("uninstall", APP)
    print(adb("install", "-r", apk).strip())
    sign_in(url, name, password)
    press(r"^Settings$")
    find(r"Everything was here", wait=600)
    shot("all-here")
    before = strokes(url, token)

    adb("reverse", "--remove", f"tcp:{port}")
    start()
    find(r"^Offline", wait=60)
    press(r"^Open$")
    time.sleep(5)
    for said, _, where in screen():
        if said == "Got it":
            tap(where)
    shot("stand-offline")
    if not any(s == "Write on the page" for s, _, _ in screen()):
        size = [int(n) for n in stand.re.findall(r"(\d+)x(\d+)", adb("shell", "wm", "size"))[-1]]
        tap((size[1] // 2, size[0] // 2))
    press(r"^Write on the page$")
    time.sleep(2)
    adb("shell", "input", "swipe", "1100", "700", "1500", "760", "400")
    time.sleep(2)
    shot("drawn-offline")
    assert strokes(url, token) == before, "the server was not out of reach"
    start()
    find(r"^Offline · 2 to send$", wait=60)     # the stroke and its row of the history
    shot("waiting")

    adb("reverse", f"tcp:{port}", f"tcp:{port}")
    began = time.time()
    while strokes(url, token) != before + 1:
        if time.time() - began > 90:
            shot("not-sent")
            sys.exit("the stroke never reached the server")
        time.sleep(1)
    print(f"ok  opened and drawn on with no server; sent {time.time() - began:.0f} s after it was back")
    find(r"^Idle$")
    shot("after")
