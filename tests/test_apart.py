"""The processes the server draws in, and what becomes of them without it."""

import os
import socket
import subprocess
import sys
from pathlib import Path

SERVER = '''
import socket, sys, time
from sheeets.server import render

kept = []

def hold(port):
    """Keep a line open to the test for as long as this process lives."""
    kept.append(socket.create_connection(("127.0.0.1", port)))
    time.sleep(1)           # so that the next one goes to the other process

if __name__ == "__main__":
    apart = render.Apart()
    apart.start(2)
    for _ in range(2):
        apart._executor().submit(hold, int(sys.argv[1]))
    time.sleep(120)
'''


def test_the_drawing_processes_end_when_their_server_is_killed(tmp_path):
    """Measured 2027-01-01 on Windows: every killed test server left five
    behind, each holding half a gigabyte, for hours."""
    script = tmp_path / "server.py"
    script.write_text(SERVER, encoding="utf-8")
    source = str(Path(__file__).parent.parent / "src")
    with socket.create_server(("127.0.0.1", 0)) as listening:
        listening.settimeout(60)
        server = subprocess.Popen([sys.executable, str(script), str(listening.getsockname()[1])],
                                  env={**os.environ, "PYTHONPATH": source})
        try:
            lines = [listening.accept()[0] for _ in range(2)]
        finally:
            _kill(server)
    for line in lines:
        line.settimeout(20)
        try:
            assert line.recv(1) == b""          # closed: the process has ended
        except ConnectionResetError:
            pass
        line.close()


def _kill(server: subprocess.Popen) -> None:
    """At once, and the server itself: in a Windows venv `python.exe` is a
    launcher with the real one under it, and only that one is the parent."""
    if os.name == "nt":
        found = subprocess.run(["powershell", "-NoProfile", "-Command",
                                f"(Get-CimInstance Win32_Process -Filter 'ParentProcessId={server.pid}').ProcessId"],
                               capture_output=True, text=True).stdout.split()
        for pid in found:
            subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)
    server.kill()
    server.wait()
