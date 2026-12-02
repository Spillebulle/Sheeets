"""Drive an older Sheeets on a connected Android device through its own update.

    python3 tools/android_update.py old.apk shots

Installs the APK, opens it, presses Update in the notice, says yes to
Android's two questions (may Sheeets install apps; install this update) and
ends well only if another version of the app is then installed and starts.
Everything is found by its words on the screen, as a person finds it.  A
picture of every step is kept.  Run by `.github/workflows/android-update.yml`.
"""

import re
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree as ET

APP = "io.github.spillebulle.sheeets"
APK, SHOTS = sys.argv[1], Path(sys.argv[2])


def adb(*words: str, binary: bool = False):
    done = subprocess.run(["adb", *words], capture_output=True, timeout=120)
    return done.stdout if binary else (done.stdout + done.stderr).decode(errors="replace")


def shot(name: str) -> None:
    SHOTS.mkdir(exist_ok=True)
    (SHOTS / f"{shot.n:02d}-{name}.png").write_bytes(adb("exec-out", "screencap", "-p", binary=True))
    shot.n += 1


shot.n = 1


def screen() -> list[tuple[str, tuple[int, int]]]:
    """Every word on the screen and the middle of where it is."""
    adb("shell", "uiautomator", "dump", "/sdcard/w.xml")
    text = adb("exec-out", "cat", "/sdcard/w.xml")
    try:
        root = ET.fromstring(text[text.index("<?xml"):])
    except (ValueError, ET.ParseError):
        return []
    out = []
    for node in root.iter("node"):
        box = [int(n) for n in re.findall(r"\d+", node.get("bounds", ""))]
        for said in {node.get("text", ""), node.get("content-desc", "")} - {""}:
            out.append((said, ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)))
    # A slow emulator's own home screen stops answering, and Android says so
    # on top of everything.
    if any("isn't responding" in said for said, _ in out):
        print("Android:", [said for said, _ in out])
        for said, where in out:
            if said == "Wait":
                tap(where)
        time.sleep(5)
        start()                     # it may not have come up behind that
        return []
    return out


def find(pattern: str, wait: float = 60):
    """(which words, where) of the first thing on the screen that matches."""
    end, seen = time.time() + wait, []
    while time.time() < end:
        seen = screen()
        for said, where in seen:
            if re.search(pattern, said):
                return said, where
        time.sleep(1)
    shot("not-found")
    log = adb("logcat", "-d", "-v", "brief")
    print(*[row for row in log.splitlines() if re.search(
        r"chromium|Tauri|RustStdout|^E/AndroidRuntime|sheeets", row)][-60:], sep="\n")
    sys.exit(f"nothing on the screen matches {pattern!r}; there is: {[s for s, _ in seen]}")


def start() -> None:
    adb("shell", "monkey", "-p", APP, "-c", "android.intent.category.LAUNCHER", "1")


def tap(where) -> None:
    adb("shell", "input", "tap", str(where[0]), str(where[1]))


def version() -> str:
    found = re.search(r"versionName=(\S+)", adb("shell", "dumpsys", "package", APP))
    return found.group(1) if found else ""


print(adb("install", "-r", APK).strip())
print("WebView:", re.findall(r"Current WebView package.*", adb("shell", "dumpsys", "webviewupdate")),
      "runs:", adb("shell", "getprop", "ro.product.cpu.abilist").strip())
old = version()
print("installed:", old)
assert old
start()

said, _ = find(r"is available", 300)
print("the notice:", said)
shot("offered")
tap(find(r"^Update$")[1])

# From here the order is Android's own: it asks whether Sheeets may install apps
# and then to install this one, and it may close the app in between, which is
# then opened again and starts over.  So each screen is answered as it comes.
ANSWERS = [                         # what it says, the button, a name for its picture
    (r"Do you want to (install|update)", r"^(Install|INSTALL|Update|UPDATE)$", "the-installer"),
    (r"Allow from this source", r"^Allow from this source$", "may-it-install"),
    (r"allowed to install unknown apps", r"^(Settings|SETTINGS)$", "android-asks"),
    (r"is downloaded$", r"^Install$", "downloaded"),
    (r"is available$", r"^Update$", "offered-again"),
]
end, allowed, before = time.time() + 240, False, ""
while version() in (old, ""):
    seen = screen()
    if time.time() > end:
        find("the update to be installed", 1)
    for says, button, name in ANSWERS:
        if not any(re.search(says, said) for said, _ in seen):
            continue
        if name != before:
            print("then:", name)
            shot(name)
            before = name
        if name == "may-it-install" and allowed:
            button = r"^Navigate up$"
        where = next((where for said, where in seen if re.search(button, said)), None)
        if where:
            tap(where)
            allowed = allowed or name == "may-it-install"
        if name == "the-installer":
            time.sleep(20)          # it is installing; a second press would be on something else
        break
    time.sleep(2)

new = version()
print("updated to:", new)
if not new:
    sys.exit("the app is gone")

adb("shell", "input", "keyevent", "HOME")
start()
print("the new one says:", find(r"[Ss]erver|Sheeets", 120)[0])
shot("the-new-one")
