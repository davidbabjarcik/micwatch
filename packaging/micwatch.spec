# Balík pre Windows a macOS: pyinstaller packaging/micwatch.spec
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))

from micwatch import __version__  # noqa: E402

ICON = str(ROOT / "assets" / ("micwatch.png" if sys.platform == "darwin" else "micwatch.ico"))

a = Analysis(
    [str(ROOT / "packaging" / "start.py")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "micwatch" / "ui"), "micwatch/ui"),
        (str(ROOT / "assets" / "micwatch.ico"), "assets"),
    ],
    # nástroje na vývoj do balíka nepatria
    excludes=["tkinter", "PIL", "playwright", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MicWatch", icon=ICON, console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="MicWatch")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="MicWatch.app",
        icon=ICON,
        bundle_identifier="sk.dejvold.micwatch",
        version=__version__,
        info_plist={
            "NSMicrophoneUsageDescription": "MicWatch počúva mikrofóny, aby nahlásil pískanie, výpadky a iné poruchy.",
            "NSHighResolutionCapable": True,
        },
    )
