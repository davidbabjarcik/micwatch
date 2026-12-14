"""Stav aplikácie: spája engine, presety, log a príkazy z UI."""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from . import __version__, demo as demo_module, sound
from .config import Preset, Thresholds
from .engine import devices, worker
from .engine.manager import Manager
from .eventlog import EventLog
from .events import ALARM
from .ringout import RingOut

BEEP_PAUSE_SECONDS = 4.0

# kľúč, skupina, popis, jednotka, krok
THRESHOLD_FIELDS = (
    ("fb_prominence_db", "Pískanie", "Vrchol nad okolím", "dB", 1),
    ("fb_min_level_dbfs", "Pískanie", "Najnižšia sledovaná úroveň", "dBFS", 1),
    ("fb_ring_seconds", "Pískanie", "Zvoní po", "s", 0.1),
    ("fb_alarm_seconds", "Pískanie", "Píska po", "s", 0.1),
    ("fb_alarm_growth_db", "Pískanie", "Rast potrebný na alarm", "dB", 1),
    ("fb_hot_level_dbfs", "Pískanie", "Alarm aj bez rastu nad", "dBFS", 1),
    ("silence_dbfs", "Výpadok", "Digitálne ticho pod", "dBFS", 1),
    ("silence_seconds", "Výpadok", "Ticho hlásiť po", "s", 0.1),
    ("floor_drop_db", "Výpadok", "Pokles pod šumový prah o", "dB", 1),
    ("floor_drop_seconds", "Výpadok", "Pokles hlásiť po", "s", 0.5),
    ("clip_samples", "Clipping", "Vzorky po sebe na maxime", "", 1),
    ("crackle_ratio", "Praskanie", "Skok oproti okoliu", "×", 0.5),
    ("crackle_count", "Praskanie", "Počet prasknutí na hlásenie", "", 1),
    ("hum_prominence_db", "Brum", "Vrchol nad okolím", "dB", 1),
    ("hum_seconds", "Brum", "Hlásiť po", "s", 0.5),
    ("whine_prominence_db", "Vysoký tón a presluch", "Vysoký tón nad okolím", "dB", 1),
    ("whine_seconds", "Vysoký tón a presluch", "Vysoký tón hlásiť po", "s", 0.5),
    ("crosstalk_correlation", "Vysoký tón a presluch", "Zhoda signálov pri presluchu", "", 0.05),
    ("crosstalk_min_difference_db", "Vysoký tón a presluch", "Presluch je tichší aspoň o", "dB", 1),
    ("test_min_speech_dbfs", "Test mikrofónu", "Najtichšia prijateľná reč", "dBFS", 1),
    ("test_max_noise_dbfs", "Test mikrofónu", "Najvyšší prijateľný šum", "dBFS", 1),
    ("test_min_snr_db", "Test mikrofónu", "Najmenší odstup od šumu", "dB", 1),
)


def preset_filename(name: str) -> str:
    cleaned = re.sub(r"[^\w\- ]", "", name).strip()[:60]
    if not cleaned:
        raise ValueError("Zadaj názov presetu")
    return cleaned + ".json"


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class Controller:
    def __init__(self, folder: Path, demo: bool = False, manager: Manager | None = None):
        self.folder = folder
        self.demo = demo
        self.commands: queue.Queue = queue.Queue()
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.snapshot = "{}"

        settings = {} if demo else _read_json(folder / "settings.json")
        self.sound_enabled = bool(settings.get("sound_enabled", False))
        self.sound_output = settings.get("sound_output", "")
        self.outputs: list[str] = []
        self.last_beep = 0.0

        preset = demo_module.preset() if demo else self._current_preset()
        if manager is None:
            manager = (
                Manager(preset, scan=demo_module.scan, target=demo_module.run)
                if demo
                else Manager(preset, scan=devices.scan, target=worker.run)
            )
        self.manager = manager
        self.selected: list[str] = list(demo_module.DEVICES) if demo else list(settings.get("selected", []))

        self.log = EventLog(folder / "logy")
        self.ringout = RingOut()
        self.ringout_active = False
        self.events: deque = deque(maxlen=200)
        self.live: dict[tuple[str, int], dict] = {}
        self.last_event: dict[tuple[str, int], dict] = {}
        self.test_result: dict[tuple[str, int], dict] = {}
        self.offline: set[str] = set()
        self.error = ""

    # presety a nastavenia

    def _current_preset(self) -> Preset:
        try:
            return Preset.load(self.folder / "aktualny.json")
        except (OSError, ValueError, KeyError):
            return Preset()

    def preset_names(self) -> list[str]:
        return sorted(p.stem for p in (self.folder / "presety").glob("*.json"))

    def save_state(self) -> None:
        if self.demo:
            return
        self.manager.preset.save(self.folder / "aktualny.json")
        self.folder.mkdir(parents=True, exist_ok=True)
        data = {"selected": self.selected, "sound_enabled": self.sound_enabled, "sound_output": self.sound_output}
        (self.folder / "settings.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # beh

    def start(self) -> threading.Thread:
        thread = threading.Thread(target=self.run, daemon=True)
        thread.start()
        return thread

    def run(self) -> None:
        try:
            self.manager.refresh()
        except RuntimeError as error:
            self.error = str(error)
        self.manager.select(self.selected)
        published = 0.0
        while not self.stopping.is_set():
            self.step()
            if time.monotonic() - published >= 0.1:
                published = time.monotonic()
                self.publish()
            time.sleep(0.02)
        self.manager.stop()
        self.save_state()

    def stop(self) -> None:
        self.stopping.set()

    def step(self) -> None:
        try:
            while True:
                command = self.commands.get_nowait()
                try:
                    self.handle(command)
                    self.error = ""
                except (KeyError, ValueError, TypeError, OSError, RuntimeError) as error:
                    self.error = str(error)
        except queue.Empty:
            pass
        for message in self.manager.poll():
            self.receive(message)

    def receive(self, message: dict) -> None:
        device = message["device"]
        if message["type"] == "status":
            self.offline.discard(device)
            for index, data in message["channels"].items():
                self.live[(device, int(index))] = data
        elif message["type"] == "event":
            self._record(device, message["channel"], message["event"])
            if "config" in message:
                self.save_state()

    def _record(self, device: str, index: int | None, event: dict) -> None:
        name = "" if index is None else self.manager.preset.channel(device, index).name
        now = datetime.now()
        entry = {**event, "time": f"{now:%H:%M:%S}", "device": device, "channel": index, "name": name}
        self.events.appendleft(entry)
        try:
            self.log.write(event, device, index, name, now)
        except OSError as error:  # napr. CSV otvorené v Exceli
            self.error = f"Log sa nedá zapísať: {error}"

        if index is None:
            if event["severity"] == ALARM:
                self.offline.add(device)
                for key in [k for k in self.live if k[0] == device]:
                    del self.live[key]
            else:
                self.offline.discard(device)
        else:
            if event["active"]:
                self.last_event[(device, index)] = entry
            if event["kind"] == "test":
                self.test_result[(device, index)] = {"ok": event["severity"] != "vystraha", "message": event["message"]}
        if self.ringout_active:
            self.ringout.add(event, name)

        if event["severity"] == ALARM and event["active"] and self.sound_enabled:
            if time.monotonic() - self.last_beep >= BEEP_PAUSE_SECONDS:
                self.last_beep = time.monotonic()
                sound.beep(self.sound_output)

    # príkazy z UI

    def handle(self, command: dict) -> None:
        name = command["cmd"]
        preset = self.manager.preset
        if name in ("learn_noise", "start_test"):
            self.test_result.pop((command["device"], command["channel"]), None)
            self.manager.send(command["device"], {"cmd": name, "channel": command["channel"]})
        elif name == "set_channel":
            device, index = command["device"], int(command["channel"])
            channel = preset.channel(device, index)
            update = {}
            if "name" in command:
                channel.name = update["name"] = str(command["name"]).strip()[:40] or f"Kanál {index + 1}"
            if "expect_live" in command:
                channel.expect_live = update["expect_live"] = bool(command["expect_live"])
            if update:
                self.manager.send(device, {"cmd": "set_channel", "channel": index, **update})
            if "enabled" in command:
                channel.enabled = bool(command["enabled"])
                self.live.pop((device, index), None)
                self.manager.restart()
            self.save_state()
        elif name == "select_devices":
            self.selected = [str(k) for k in command["keys"]]
            self.offline &= set(self.selected)
            self.live = {k: v for k, v in self.live.items() if k[0] in self.selected}
            self.manager.select(self.selected)
            self.save_state()
        elif name == "refresh":
            self.manager.refresh()
            self.outputs = sound.list_outputs()
        elif name == "dismiss_test":
            self.test_result.pop((command["device"], command["channel"]), None)
        elif name == "set_threshold":
            key = command["key"]
            if key not in {f[0] for f in THRESHOLD_FIELDS}:
                raise ValueError("Neznámy prah")
            kind = type(getattr(Thresholds(), key))
            setattr(preset.thresholds, key, kind(command["value"]))
            self.manager.restart()
            self.save_state()
        elif name == "reset_thresholds":
            preset.thresholds = Thresholds()
            self.manager.restart()
            self.save_state()
        elif name == "ringout":
            if command["action"] == "clear":
                self.ringout.clear()
            else:
                self.ringout_active = command["action"] == "start"
        elif name == "save_preset":
            filename = preset_filename(command["name"])
            preset.name = filename[:-5]
            preset.save(self.folder / "presety" / filename)
            self.save_state()
        elif name == "load_preset":
            self.manager.preset = Preset.load(self.folder / "presety" / preset_filename(command["name"]))
            self.live, self.test_result, self.last_event = {}, {}, {}
            self.manager.restart()
            self.save_state()
        elif name == "sound":
            if "enabled" in command:
                self.sound_enabled = bool(command["enabled"])
            if "output" in command:
                output = str(command["output"])
                self.sound_output = output if sound.allowed(output) else ""
            if command.get("test"):
                sound.beep(self.sound_output)
            self.save_state()
        elif name == "open_logs":
            self.log.folder.mkdir(parents=True, exist_ok=True)
            open_folder(self.log.folder)
        else:
            raise ValueError(f"Neznámy príkaz: {name}")

    # stav pre UI

    def state(self) -> dict:
        preset = self.manager.preset
        available = {d["key"]: d for d in self.manager.available}
        channels = []
        for device in self.selected:
            for index, config in sorted(preset.devices.get(device, {}).items()):
                if not config.enabled or (device in available and index >= available[device]["channels"]):
                    continue
                live = self.live.get((device, index))
                channels.append(
                    {
                        "device": device,
                        "index": index,
                        "name": config.name,
                        "expect_live": config.expect_live,
                        "floor": config.noise_floor_dbfs,
                        "online": live is not None and device not in self.offline,
                        "live": live,
                        "last": self.last_event.get((device, index)),
                        "test_result": self.test_result.get((device, index)),
                    }
                )
        device_list = []
        for key in dict.fromkeys([*available, *self.selected]):
            count = available.get(key, {}).get("channels", len(preset.devices.get(key, {})))
            device_list.append(
                {
                    "key": key,
                    "selected": key in self.selected,
                    "present": key in available and key not in self.offline,
                    "channels": [{"index": i, **asdict(preset.channel(key, i))} for i in range(count)]
                    if key in self.selected
                    else [],
                }
            )
        thresholds = asdict(preset.thresholds)
        return {
            "version": __version__,
            "demo": self.demo,
            "error": self.error,
            "channels": channels,
            "waiting": [k for k in self.selected if k not in available or k in self.offline],
            "devices": device_list,
            "events": list(self.events),
            "ringout": {"active": self.ringout_active, "items": self.ringout.items},
            "thresholds": [
                {"key": k, "group": g, "label": label, "unit": unit, "step": step, "value": thresholds[k]}
                for k, g, label, unit, step in THRESHOLD_FIELDS
            ],
            "preset": preset.name,
            "presets": self.preset_names(),
            "sound": {"enabled": self.sound_enabled, "output": self.sound_output, "outputs": self.outputs},
        }

    def publish(self) -> None:
        data = json.dumps(self.state(), ensure_ascii=False)
        with self.lock:
            self.snapshot = data

    def latest(self) -> str:
        with self.lock:
            return self.snapshot


def open_folder(folder: Path) -> None:
    if sys.platform == "win32":
        os.startfile(folder)  # noqa: S606
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])
