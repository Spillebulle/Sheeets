"""The published app with a whole library and a stroke not sent, updated in place to the new one with no server in reach (a loss after it: android_loss.mjs).  The real, signed APKs, found by their words on the screen; an emulator with root.

    python tools/qa/android_over.py <old.apk> <new.apk> <http://127.0.0.1:port> <name> <password> <token-file> <shots> <https://127.0.0.1:port>
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import android_stand as stand  # noqa: E402
from android_offline import press, start, strokes  # noqa: E402
from android_stand import APP, adb, find, screen, shot, sign_in, tap  # noqa: E402

old, new, url, name, password = sys.argv[1:6]
token, stand.shots = Path(sys.argv[6]).read_text().strip(), Path(sys.argv[7])
seen = sys.argv[8]                              # the same server as the app is told of it: a released app takes https only
port, bad = seen.rsplit(":", 1)[-1], 0
STORE, KEEP = f"/data/data/{APP}/app_webview/Default/IndexedDB", f"/data/data/{APP}"
kept = lambda: int(adb("shell", f"find {KEEP} -path '*/keep/*' -type f | wc -l").split()[0])
held = lambda: adb("shell", f"du -s {STORE} | cut -f1").strip()
signer = lambda apk: next((line for line in adb("shell", f"dumpsys package {APP}").splitlines() if "signatures" in line), "").strip()


def check(what, ok, more=""):
    global bad
    bad += not ok
    print("ok " if ok else "BAD", what, more, flush=True)


adb("root"); time.sleep(3); adb("wait-for-device")
adb("shell", "echo '_ --ignore-certificate-errors' > /data/local/tmp/webview-command-line; chmod 644 /data/local/tmp/webview-command-line")
adb("shell", "settings", "put", "secure", "immersive_mode_confirmations", "confirmed")
adb("shell", "pm disable-user --user 0 com.google.android.gms; settings put global heads_up_notifications_enabled 0"); time.sleep(5)   # (they die on a fresh emulator, and Android ends the app with them)
adb("uninstall", APP); print(adb("install", "-r", old).strip())
sign_in(seen, name, password); press(r"^Settings$"); press(r"^This device$"); time.sleep(5)
for k in range(8):
    if any(s.upper() == "WITHOUT A NETWORK" for s, _, _ in screen()): break
    print("the old app started without its offline copy, as it does now and then: started again", flush=True); start(); time.sleep(6); press(r"^Settings$"); press(r"^This device$"); time.sleep(5)
find(r"Everything was here|Some of it could not be fetched", wait=600)   # (a test server has no recordings); shot("old-all-here")
before = strokes(url, token)
adb("reverse", "--remove", f"tcp:{port}"); start(); find(r"^Offline", wait=60); press(r"^Open$"); time.sleep(8)
for said, _, where in screen():
    if said == "Got it": tap(where)
size = [int(n) for n in stand.re.findall(r"(\d+)x(\d+)", adb("shell", "wm", "size"))[-1]]
if not any(s == "Write on the page" for s, _, _ in screen()): tap((size[1] // 2, size[0] // 2))
press(r"^Write on the page$"); time.sleep(2); adb("shell", "input", "swipe", "1100", "700", "1500", "760", "400"); time.sleep(2); shot("old-drawn")
start(); find(r"^Offline · \d+ to send$", wait=60); time.sleep(5)
print("on the old app:", held(), "KB in the databases,", kept(), "files beside them,", signer(old))

said = adb("install", "-r", new).strip(); print(said); check("the new app installs over the published one", "Success" in said)
start(); find(r"^Offline · \d+ to send$", wait=90); check("still signed in, the stroke still waits, with no server", True); find(r"^Library$", wait=30); shot("new-offline")
last, end = -1, time.time() + 240
while time.time() < end and (kept() != last or last < 20): last = kept(); time.sleep(15)
check("the second copy is made of what the old app left", last > 20, f"{last} files; {held()} KB in the databases")

press(r"^Open$"); time.sleep(8); shot("new-piece-offline")
adb("reverse", f"tcp:{port}", f"tcp:{port}"); began = time.time()
while strokes(url, token) == before and time.time() - began < 120: time.sleep(1)
took = time.time() - began; time.sleep(20); n = strokes(url, token) - before
check("the stroke drawn on the old app reached the server once", n == 1, f"{n}, after {took:.0f} s"); shot("end")
print(f"{bad} BAD" if bad else "all right"); sys.exit(1 if bad else 0)
