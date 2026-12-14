"""Skúška zabalenej aplikácie: spustí ju bez okna a overí, že beží analýza.

python tools/smoke.py cesta/k/MicWatch
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time

from websockets.sync.client import connect

PORT, TOKEN = 8793, "smoke"


def state() -> dict:
    with connect(f"ws://127.0.0.1:{PORT}/ws?token={TOKEN}", max_size=None) as socket:
        return json.loads(socket.recv(timeout=5))


def check(binary: str, demo: bool) -> None:
    env = {**os.environ, "MICWATCH_DATA": tempfile.mkdtemp()}
    command = [binary, "--no-window", "--port", str(PORT), "--token", TOKEN] + (["--demo"] if demo else [])
    process = subprocess.Popen(command, env=env)
    try:
        deadline = time.monotonic() + 90
        last: dict = {}
        while time.monotonic() < deadline:
            time.sleep(1)
            try:
                last = state()
            except (OSError, TimeoutError):
                continue
            if demo:
                channels = last.get("channels", [])
                if len(channels) == 4 and all(c["online"] for c in channels):
                    print("demo: 4 kanály sa analyzujú")
                    return
            elif last.get("version"):
                # bez vybraného zariadenia sa nič nepočúva, stačí že server žije
                print(f"ostrý režim: {len(last['devices'])} vstupných zariadení, chyba: {last['error'] or 'žiadna'}")
                if last["error"]:
                    raise SystemExit(1)
                return
        raise SystemExit(f"Aplikácia neodpovedala správne: {str(last)[:400]}")
    finally:
        process.terminate()
        process.wait(10)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    check(sys.argv[1], demo=True)
    time.sleep(2)
    check(sys.argv[1], demo=False)
