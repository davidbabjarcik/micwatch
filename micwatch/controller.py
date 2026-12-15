"""Stav aplikácie: spája engine, presety, log a príkazy z UI."""

from __future__ import annotations

import json
import multiprocessing as mp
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

from . import __version__, demo as demo_module, loopback, sound
from .config import Preset, Thresholds
from .engine import devices, worker
from .engine.manager import Manager
from .eventlog import EventLog
from .events import ALARM
from .ringout import RingOut

BEEP_PAUSE_SECONDS = 4.0
LOOP_HISTORY = 30
LOOP_TIMEOUT_SECONDS = 240
LOOP_KEEP = ("signal", "gain_db", "noise_dbfs", "thd_percent", "crosstalk_from", "response")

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

        self.loop_outputs: list[str] = []
        self.loop_choice: dict[str, str] = {}
        self.loop_cancel = threading.Event()
        self.loop = {"running": False, "progress": None, "message": "", "results": [], "changes": [], "time": "", "label": ""}
        self.loop_level = -20.0
        self.loop_history: list[dict] = [] if demo else _read_json(folder / "slucka.json").get("runs", [])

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
            self.outputs = [] if self.demo else sound.list_outputs()
            self.refresh_loop_outputs()
        elif name == "_call":
            try:
                command["fn"]()
            except Exception as error:  # chybu dostane vlákno, ktoré o volanie požiadalo
                command["box"].append(error)
            finally:
                command["done"].set()
        elif name == "loop_choose":
            self.loop_choice[str(command["device"])] = str(command["output"])
        elif name == "start_loop":
            self.start_loop(command)
        elif name == "cancel_loop":
            self.loop_cancel.set()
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

    # skúška slučky

    def refresh_loop_outputs(self) -> None:
        if self.demo:
            self.loop_outputs = [f"{name} (výstup)" for name in demo_module.DEVICES]
            return
        try:
            self.loop_outputs = sorted(d["name"] for d in devices.scan_outputs())
        except RuntimeError as error:
            self.loop_outputs = []
            self.error = str(error)

    def loop_output_for(self, key: str) -> str:
        return self.loop_choice.get(key) or devices.guess_output(key, self.loop_outputs)

    def _call(self, fn) -> None:
        """Spustí `fn` vo vlákne ovládača: manager nie je určený na volanie z viacerých vlákien."""
        done, box = threading.Event(), []
        self.commands.put({"cmd": "_call", "fn": fn, "done": done, "box": box})
        if not done.wait(20):
            raise RuntimeError("Aplikácia neodpovedá")
        if box:
            raise box[0]

    def start_loop(self, command: dict) -> None:
        if self.loop["running"]:
            raise ValueError("Skúška slučky už beží")
        level = float(command.get("level", self.loop_level))
        if not -60.0 <= level <= -6.0:
            raise ValueError("Úroveň signálu musí byť medzi -60 a -6 dBFS")
        self.loop_level = level
        if not self.loop_outputs:
            self.refresh_loop_outputs()
        available = {d["key"]: d for d in self.manager.available}
        plan = []
        for key in [str(k) for k in command["devices"]]:
            if key not in self.selected or key not in available or key in self.offline:
                raise ValueError(f"Karta {key} nie je pripojená alebo vybraná")
            output = str(command.get("outputs", {}).get(key) or self.loop_output_for(key))
            if not output:
                raise ValueError(f"Vyber výstup pre kartu {key}")
            self.loop_choice[key] = output
            channels = [i for i, c in sorted(self.manager.preset.devices.get(key, {}).items())
                        if c.enabled and i < available[key]["channels"]]
            if not channels:
                raise ValueError(f"Karta {key} nemá zapnutý žiadny vstup")
            plan.append((key, output, channels))
        if not plan:
            raise ValueError("Vyber aspoň jednu kartu")
        self.loop_cancel.clear()
        self.loop = {"running": True, "progress": {"step": 0, "total": 1, "text": "Pripravujem"}, "message": "",
                     "results": [], "changes": [], "time": "", "label": str(command.get("label", "")).strip()[:40]}
        threading.Thread(target=self._loop_job, args=(plan, level, self.loop["label"]), daemon=True).start()

    def _loop_run(self, key: str, output: str, channels: list[int], level: float, index: int, count: int) -> list[dict]:
        context = mp.get_context("spawn")
        results = context.Queue()
        request = {"demo": self.demo, "device": key, "output": output, "channels": channels,
                   "level_dbfs": level, "rate": 48000}
        process = context.Process(target=loopback.process_main, args=(request, results), daemon=True)
        process.start()
        deadline = time.monotonic() + LOOP_TIMEOUT_SECONDS
        try:
            while True:
                if self.loop_cancel.is_set():
                    raise RuntimeError("Skúška bola zrušená")
                if time.monotonic() > deadline:
                    raise RuntimeError("Skúška trvá príliš dlho")
                try:
                    message = results.get(timeout=0.2)
                except queue.Empty:
                    if not process.is_alive():
                        raise RuntimeError("Meranie neočakávane skončilo")
                    continue
                if message["type"] == "progress":
                    text = f"{key}: {message['text']}" if count > 1 else message["text"]
                    self.loop = {**self.loop, "progress": {"step": index, "total": count, "text": text,
                                                           "inner": message["step"], "inner_total": message["total"]}}
                elif message["type"] == "done":
                    return message["passes"]
                else:
                    raise RuntimeError(message["message"])
        finally:
            if process.is_alive():
                process.terminate()
            process.join(1.0)

    def _loop_job(self, plan: list, level: float, label: str) -> None:
        names: dict[int, str] = {}
        flat: dict[int, dict] = {}
        origin: dict[int, tuple[str, int]] = {}
        locals_: dict[str, dict] = {}
        message = ""
        try:
            for position, (key, output, channels) in enumerate(plan):
                self._call(lambda k=key: self._loop_pause(k))
                try:
                    passes = self._loop_run(key, output, channels, level, position, len(plan))
                finally:
                    self._call(lambda k=key: self.manager.resume(k))
                merged = loopback.merge(passes)
                locals_[key] = merged
                base = len(flat)
                for local, entry in merged.items():
                    gid = base + local
                    names[gid] = self.manager.preset.channel(key, local).name
                    origin[gid] = (key, local)
                    entry = dict(entry)
                    if entry.get("crosstalk_from"):
                        entry["crosstalk_from"] = {str(base + int(s)): v for s, v in entry["crosstalk_from"].items()}
                    if entry.get("found_on") is not None:
                        entry["found_on"] = base + entry["found_on"]
                    flat[gid] = entry
            loopback.evaluate(flat, names)
        except (RuntimeError, ValueError, OSError) as error:
            message = str(error)
        results, changes = self._loop_rows(flat, names, origin, locals_, label)
        self.loop = {"running": False, "progress": None, "message": message, "results": results,
                     "changes": changes, "time": f"{datetime.now():%H:%M:%S}", "label": label}

    def _loop_pause(self, key: str) -> None:
        self.manager.pause(key)
        for live in [k for k in self.live if k[0] == key]:
            del self.live[live]

    def _loop_rows(self, flat, names, origin, locals_, label) -> tuple[list[dict], list[str]]:
        rows, changes = [], []
        for gid, entry in sorted(flat.items()):
            key, local = origin[gid]
            isolation = loopback.worst_isolation(entry)
            rows.append(
                {
                    "device": key,
                    "index": local,
                    "name": names[gid],
                    "state": entry.get("state", "ok"),
                    "findings": entry.get("findings", []),
                    "signal": entry.get("signal", False),
                    "gain_db": entry.get("gain_db"),
                    "noise_dbfs": entry.get("noise_dbfs"),
                    "snr_db": entry.get("snr_db"),
                    "thd_percent": entry.get("thd_percent"),
                    "delay_ms": entry.get("delay_ms"),
                    "isolation": None if not isolation else {"db": isolation[0], "source": names.get(int(isolation[1]), ""), "bounded": isolation[3]},
                    "response": entry.get("response", []),
                }
            )
        stamp = datetime.now()
        for key, merged in locals_.items():
            local_names = {i: self.manager.preset.channel(key, i).name for i in merged}
            before = next((r for r in reversed(self.loop_history) if r["device"] == key), None)
            if before:
                found = loopback.compare(merged, before["results"], local_names)
                if found:
                    when = before["time"] + (f", {before['label']}" if before["label"] else "")
                    changes.append(f"Oproti meraniu z {when}:")
                    changes += found
            self.loop_history.append(
                {
                    "time": f"{stamp:%d. %m. %H:%M}",
                    "label": label,
                    "device": key,
                    "results": {str(i): {k: r[k] for k in LOOP_KEEP if k in r} for i, r in merged.items()},
                }
            )
        self.loop_history = self.loop_history[-LOOP_HISTORY:]
        if not self.demo:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / "slucka.json").write_text(
                    json.dumps({"runs": self.loop_history}, ensure_ascii=False), encoding="utf-8"
                )
            except OSError as error:
                self.error = f"História skúšok sa nedá uložiť: {error}"
        return rows, changes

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
                        "measuring": device in self.manager.paused,
                        "lost": device in self.offline or device not in available,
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
            "loop": {
                **self.loop,
                "level": self.loop_level,
                "outputs": self.loop_outputs,
                "cards": [
                    {
                        "key": key,
                        "present": key in available and key not in self.offline,
                        "output": self.loop_output_for(key),
                    }
                    for key in self.selected
                ],
                "history": [{"time": r["time"], "label": r["label"], "device": r["device"]} for r in self.loop_history[-5:]],
            },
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
