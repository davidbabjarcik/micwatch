"""Spustenie aplikácie a príkazový riadok na skúšanie bez okna.

python -m micwatch [--demo]
python -m micwatch devices
python -m micwatch monitor --device "časť názvu" [--live 1,2] [--seconds 30]
python -m micwatch record --device "časť názvu" [--seconds 60]
python -m micwatch analyze nahravka.wav [--live 1,2]
"""

from __future__ import annotations

import argparse
import multiprocessing
import sys
import time
from pathlib import Path

from .config import Preset
from .engine import devices
from .engine.manager import Manager
from .paths import data_dir
from .eventlog import EventLog


def channel_numbers(text: str) -> set[int]:
    return {int(n) - 1 for n in text.split(",") if n.strip()}


def print_analysis(path: Path, live: str) -> int:
    from .recording import analyze

    result = analyze(path, channel_numbers(live))
    print(f"{path.name}: {result['seconds']:.0f} s")
    for level in result["levels"]:
        print(f"  vstup {level['channel'] + 1}: ticho {level['quiet']} dB, hlasno {level['loud']} dB, špička {level['peak']} dB")
    for event in result["events"]:
        minutes, seconds = divmod(event["time"], 60)
        print(f"  {int(minutes):02}:{seconds:04.1f}  vstup {event['channel'] + 1}  {event['message']}")
    return 0


def start_log() -> None:
    """Aplikácia spustená z odkazu nemá konzolu, chyby idú do súboru."""
    if sys.stderr is None:
        folder = data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        sys.stderr = (folder / "chyby.txt").open("w", encoding="utf-8", buffering=1)


def main() -> int:
    start_log()
    if sys.stdout:  # v zabalenej aplikácii bez konzoly stdout chýba
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="micwatch")
    parser.add_argument("--demo", action="store_true", help="umelé signály namiesto mikrofónov")
    parser.add_argument("--no-window", action="store_true", help="len server, adresa sa vypíše")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--token", help="pevný token pre vývoj")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("devices", help="zoznam vstupných zariadení")
    monitor = sub.add_parser("monitor", help="sledovanie bez okna")
    monitor.add_argument("--device", action="append", required=True, help="časť názvu, dá sa zopakovať")
    monitor.add_argument("--live", default="", help="kanály, ktoré majú byť živé, napr. 1,2")
    monitor.add_argument("--seconds", type=float, default=0, help="0 = do Ctrl+C")
    monitor.add_argument("--log", type=Path, default=Path("logs"))
    rec = sub.add_parser("record", help="nahratie vstupov do WAV")
    rec.add_argument("--device", action="append", required=True)
    rec.add_argument("--seconds", type=float, default=60)
    rec.add_argument("--out", type=Path, default=Path("nahravky"))
    analyze = sub.add_parser("analyze", help="rozbor nahrávky")
    analyze.add_argument("file", type=Path)
    analyze.add_argument("--live", default="")
    args = parser.parse_args()

    if args.command is None:
        from .app import run

        return run(demo=args.demo, window=not args.no_window, port=args.port, token=args.token)

    if args.command == "analyze":
        return print_analysis(args.file, args.live)

    found = devices.scan()
    if args.command == "devices":
        for device in found:
            print(f"{device['key']}  ({device['channels']} kan., {device['sample_rate']} Hz)")
        return 0

    keys = []
    for part in args.device:
        matches = [d["key"] for d in found if part.lower() in d["key"].lower()]
        if not matches:
            print(f"Zariadenie „{part}“ nie je pripojené.")
            return 1
        keys += matches
    keys = list(dict.fromkeys(keys))

    if args.command == "record":
        from .recording import record

        chosen = [d for d in found if d["key"] in keys]
        print(f"Nahrávam {args.seconds:.0f} s, Ctrl+C skončí skôr.")
        for path in record(chosen, args.seconds, args.out):
            print(f"Uložené: {path}")
        return 0

    preset = Preset()
    live = channel_numbers(args.live)
    for device in found:
        if device["key"] in keys:
            for index in range(device["channels"]):
                preset.channel(device["key"], index).expect_live = index in live

    manager = Manager(preset)
    manager.select(keys)
    log = EventLog(args.log)
    started = last_line = time.monotonic()
    try:
        while not args.seconds or time.monotonic() - started < args.seconds:
            for message in manager.poll(timeout=0.1):
                if message["type"] == "opened":
                    print(f"Sledujem {message['device']} ({message['channel_count']} kan.)")
                elif message["type"] == "event":
                    channel = message["channel"]
                    name = "" if channel is None else preset.channel(message["device"], channel).name
                    log.write(message["event"], message["device"], channel, name)
                    print(f"{time.strftime('%H:%M:%S')}  {name or message['device']}: {message['event']['message']}")
                elif message["type"] == "status" and time.monotonic() - last_line >= 1.0:
                    last_line = time.monotonic()
                    print("  ".join(f"{i + 1}: {c['rms']:.0f} dB {c['state']}" for i, c in message["channels"].items()))
    except KeyboardInterrupt:
        pass
    finally:
        manager.stop()
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
