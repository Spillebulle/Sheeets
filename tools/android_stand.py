"""A piece on the stand on a connected Android device: does it get the screen?

    python tools/android_stand.py app.apk http://127.0.0.1:8431 name password "Piece title" shots

Installs the app afresh, signs in, opens the piece and asks Android whether its
two bars are gone and the page has every edge of the screen; then the editor,
and the bars have to be back.  The screen is given a camera hole first: without
one a black band where the status bar had been was seen by nobody here.
Pictures are kept of each.  The server is one on this computer (its port is passed through
with `adb reverse`): the app takes plain http only from its own device.
"""

import re
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree as ET

APP = "io.github.spillebulle.sheeets"


def adb(*words: str, binary: bool = False):
    done = subprocess.run(["adb", *words], capture_output=True, timeout=180)
    return done.stdout if binary else (done.stdout + done.stderr).decode(errors="replace")


shots = Path("shots")


def shot(name: str) -> None:
    shots.mkdir(parents=True, exist_ok=True)
    (shots / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p", binary=True))


def screen() -> list[tuple[str, str, tuple[int, int]]]:
    """What is said, what it is, and the middle of where it is."""
    adb("shell", "uiautomator", "dump", "/sdcard/w.xml")
    text = adb("exec-out", "cat", "/sdcard/w.xml")
    try:
        root = ET.fromstring(text[text.index("<?xml"):])
    except (ValueError, ET.ParseError):
        return []
    out = []
    for node in root.iter("node"):
        box = [int(n) for n in re.findall(r"\d+", node.get("bounds", ""))]
        kind = node.get("class", "").rsplit(".", 1)[-1]
        for said in {node.get("text", ""), node.get("content-desc", ""), node.get("hint", "")}:
            out.append((said, kind, ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)))
    return out


def find(pattern: str, kind: str = "", wait: float = 60):
    end, seen = time.time() + wait, []
    while time.time() < end:
        seen = screen()
        for said, what, where in seen:
            if re.search(pattern, said) and (not kind or what == kind):
                return where
        time.sleep(1)
    shot("not-found")
    sys.exit(f"nothing on the screen matches {pattern!r}; there is: {[s[:2] for s in seen if s[0]]}")


def tap(where) -> None:
    adb("shell", "input", "tap", str(where[0]), str(where[1]))
    time.sleep(1)


def write(where, text: str) -> None:
    tap(where)
    adb("shell", "input", "text", text.replace(" ", "%s"))
    time.sleep(0.5)


def bars() -> dict[str, bool]:
    """Whether Android shows each of its two bars, as Android says it."""
    said = adb("shell", "dumpsys", "window", "displays") + adb("shell", "dumpsys", "window", "insets")
    out = {}
    for name in ("statusBars", "navigationBars"):
        found = re.findall(rf"type={name}[^\n]*?visible=(true|false)", said)
        out[name] = bool(found) and found[-1] == "true"
    return out


def expect(what: str, shown: bool) -> None:
    for _ in range(20):
        now = bars()
        if all(v == shown for v in now.values()):
            print("ok ", what, now)
            return
        time.sleep(0.5)
    print("BAD", what, now)
    expect.bad += 1


expect.bad = 0


def whole_screen(what: str) -> None:
    """The page itself, not only the bars: from edge to edge."""
    for _ in range(10):
        wide, high = [int(n) for n in re.findall(r"cur=(\d+)x(\d+)", adb("shell", "dumpsys", "window", "displays"))[0]]
        adb("shell", "uiautomator", "dump", "/sdcard/w.xml")
        found = re.search(r'class="android.webkit.WebView"[^>]*bounds="([^"]*)"', adb("exec-out", "cat", "/sdcard/w.xml"))
        box = [int(n) for n in re.findall(r"\d+", found[1])] if found else None
        if box == [0, 0, wide, high]:
            print("ok ", what, box)
            return
        time.sleep(0.5)
    print("BAD", what, box, "of", (wide, high))
    expect.bad += 1


def sign_in(url: str, name: str, password: str) -> None:
    port = url.rsplit(":", 1)[-1].strip("/")
    adb("reverse", f"tcp:{port}", f"tcp:{port}")
    adb("shell", "monkey", "-p", APP, "-c", "android.intent.category.LAUNCHER", "1")
    write(find("", "EditText", 120), url)
    adb("shell", "input", "keyevent", "ENTER")
    find(r"^Sign in$", wait=60)
    fields = [w for _, kind, w in screen() if kind == "EditText"]
    fields = sorted(set(fields), key=lambda w: w[1])
    write(fields[0], name)
    adb("shell", "input", "keyevent", "TAB")        # the keyboard has moved the next field
    adb("shell", "input", "text", password.replace(" ", "%s"))
    adb("shell", "input", "keyevent", "ENTER")
    find(r"^Library$", wait=60)


if __name__ == "__main__":
    apk, url, name, password, title, shots = *sys.argv[1:6], Path(sys.argv[6])
    adb("shell", "cmd", "overlay", "enable", "com.android.internal.display.cutout.emulation.tall")
    time.sleep(5)
    adb("uninstall", APP)
    print(adb("install", "-r", apk).strip())
    sign_in(url, name, password)
    shot("library")
    expect("the library has both bars", True)
    tap(find(r"^Open$"))
    time.sleep(6)
    for said, _, where in screen():
        if said == "Got it":                        # what Android says the first time
            shot("androids-own-word")
            tap(where)
    shot("stand")
    expect("a piece on the stand has the screen to itself", False)
    whole_screen("and the page is on all of it")
    adb("shell", "settings", "put", "system", "user_rotation", "1")
    adb("shell", "settings", "put", "system", "accelerometer_rotation", "0")
    time.sleep(6)
    shot("stand-turned")
    expect("turned round, too", False)
    whole_screen("and all of it again")
    adb("shell", "settings", "put", "system", "user_rotation", "0")
    time.sleep(4)
    adb("shell", "input", "keyevent", "HOME")
    time.sleep(2)
    adb("shell", "monkey", "-p", APP, "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(3)
    expect("and after being away", False)
    size = [int(n) for n in re.findall(r"(\d+)x(\d+)", adb("shell", "wm", "size"))[-1]]
    tap((size[0] // 2, size[1] // 2))
    if not any(s == "Close the viewer" for s, _, _ in screen()):
        tap((size[0] // 2, size[1] // 2))
    tap(find(r"^Close the viewer$"))
    time.sleep(2)
    expect("closed, the bars are back", True)
    shot("closed")
    tap(find(r"^Edit$"))
    time.sleep(8)
    shot("editor")
    sys.exit(1 if expect.bad else 0)
