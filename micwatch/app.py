"""Spustenie aplikácie v natívnom okne."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from .controller import Controller
from .paths import data_dir
from .server import Server

ICON = Path(__file__).resolve().parents[1] / "assets" / "micwatch.ico"


def run(demo: bool = False, window: bool = True, port: int = 0, token: str | None = None) -> int:
    controller = Controller(data_dir(demo), demo=demo)
    server = Server(controller, port=port, token=token)
    worker = controller.start()
    server.start()
    try:
        if window:
            import webview

            if sys.platform == "win32":
                import ctypes

                # bez toho by lišta úloh ukazovala ikonu Pythonu
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DejvoLD.MicWatch")

            webview.create_window(
                "MicWatch (demo)" if demo else "MicWatch",
                server.url,
                width=1280,
                height=820,
                min_size=(760, 560),
                background_color="#101215",
            )
            webview.start(icon=str(ICON) if ICON.exists() else None)
        else:
            print(server.url, flush=True)
            while True:
                time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        controller.stop()
        worker.join(5.0)
    return 0
