"""Test mikrofónu, presety, log, ring-out a dohľad nad zariadeniami."""

import csv
import queue

import numpy as np
import pytest

from micwatch import signals as s
from micwatch.analyzer import ChannelAnalyzer
from micwatch.config import ChannelConfig, Preset, Thresholds
from micwatch.dsp import band_label, iso_band
from micwatch.engine.devices import make_inputs
from micwatch.engine.manager import Manager
from micwatch.engine.session import DeviceSession
from micwatch.eventlog import EventLog
from micwatch.recording import analyze, open_wav, write_wav
from micwatch.ringout import RingOut


def mic_test(signal, channel=None):
    analyzer = ChannelAnalyzer(s.RATE, Thresholds(), channel or ChannelConfig())
    analyzer.start_test()
    events = analyzer.feed(signal)
    [result] = [e for e in events if e.kind == "test"]
    return analyzer, result.message


def good_take(speech_db=-20, noise_db=-70):
    return np.concatenate((s.noise(4, noise_db), s.speech(9, speech_db)))


def test_good_microphone_passes_and_saves_reference():
    analyzer, message = mic_test(good_take())
    assert message == "Test: mikrofón je v poriadku"
    assert analyzer.channel.reference["noise"] == pytest.approx(-70, abs=1)
    assert analyzer.channel.noise_floor_dbfs == pytest.approx(-70, abs=1)


@pytest.mark.parametrize(
    "signal, expected",
    [
        (s.silence(13), "nejde signál"),
        (good_take(speech_db=-50), "príliš tichá"),
        (good_take(noise_db=-45), "veľa šumu"),
        (good_take() + s.hum(13), "Brum"),
        (s.crackle(good_take(), (1.0, 2.0), height=0.6), "Praskanie"),
    ],
)
def test_faults_are_named(signal, expected):
    assert expected in mic_test(signal)[1]


def test_comparison_with_last_good_test():
    channel = ChannelConfig(reference={"noise": -70.0, "speech": -16.0})
    _, message = mic_test(good_take(speech_db=-30, noise_db=-60), channel)
    assert "vyšší" in message and "tichší" in message
    assert channel.reference == {"noise": -70.0, "speech": -16.0}


def test_iso_band():
    assert [iso_band(f) for f in (1003, 2720, 45, 70)] == [1000, 2500, 50, 63]
    assert band_label(2500) == "2,5 kHz"
    assert band_label(31.5) == "31,5 Hz"


def test_preset_roundtrip(tmp_path):
    preset = Preset(name="Ranná relácia")
    preset.channel("Scarlett", 1).name = "Moderátor 1"
    preset.channel("Scarlett", 1).expect_live = True
    preset.thresholds.fb_prominence_db = 18.0
    path = tmp_path / "presety" / "ranna.json"
    preset.save(path)
    assert Preset.load(path).to_dict() == preset.to_dict()


def test_csv_log(tmp_path):
    log = EventLog(tmp_path)
    event = {"kind": "feedback", "severity": "alarm", "message": "Píska 1003 Hz", "freq": 1003.2, "band": 1000}
    log.write(event, "Scarlett", 0, "Moderátor 1")
    path = log.write(event, "Scarlett", 0, "Moderátor 1")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle, delimiter=";"))
    assert len(rows) == 3 and rows[0][0] == "čas"
    assert rows[1][2:7] == ["1", "Moderátor 1", "feedback", "alarm", "1003,2"]


def test_ringout_merges_same_frequency():
    ring = RingOut()
    for kind, freq, name in (("ringing", 1000, "A"), ("feedback", 1008, "B"), ("ringing", 2500, "A")):
        ring.add({"kind": kind, "freq": freq, "active": True}, name)
    assert [(i["freq"], i["kind"], i["channels"]) for i in ring.items] == [
        (1000, "feedback", ["A", "B"]),
        (2500, "ringing", ["A"]),
    ]


def test_device_keys_are_stable_and_unique():
    apis = [{"name": "MME"}, {"name": "Windows WASAPI"}]
    devices = [
        {"name": "Scarlett", "hostapi": 0, "max_input_channels": 2, "default_samplerate": 44100},
        {"name": "Scarlett", "hostapi": 1, "max_input_channels": 2, "default_samplerate": 48000},
        {"name": "Scarlett", "hostapi": 1, "max_input_channels": 2, "default_samplerate": 48000},
        {"name": "Repro", "hostapi": 1, "max_input_channels": 0, "default_samplerate": 48000},
    ]
    found = make_inputs(devices, apis, ("Windows WASAPI",))
    assert [(d["key"], d["index"]) for d in found] == [("Scarlett", 1), ("Scarlett #2", 2)]


def test_session_routes_channels_and_commands():
    channels = {0: {"name": "A"}, 1: {"name": "B", "expect_live": True}, 2: {"enabled": False}}
    session = DeviceSession(s.RATE, {}, channels)
    block = np.stack((s.noise(3), s.silence(3), s.noise(3)), axis=1)
    messages = session.feed(block)
    assert [(m["channel"], m["event"]["kind"]) for m in messages] == [(1, "silence")]
    session.command({"cmd": "start_test", "channel": 0})
    status = session.status()["channels"]
    assert set(status) == {0, 1} and status[0]["test"]["phase"] == "silence"


def crosstalk_events(block):
    session = DeviceSession(s.RATE, {}, {0: {"name": "Mic 1"}, 1: {"name": "Mic 2"}})
    messages = []
    for start in range(0, len(block), 480):
        messages += session.feed(block[start : start + 480])
    return [(m["channel"], m["event"]["message"]) for m in messages if m["event"]["kind"] == "crosstalk"]


def test_electric_crosstalk_is_found():
    voice = s.speech(8, seed=5)
    leak = 0.05 * voice + s.noise(8, -75, seed=9)
    [(channel, message)] = crosstalk_events(np.stack((voice, leak), axis=1))
    assert channel == 1 and "Mic 1" in message


@pytest.mark.parametrize("delay, gain", [(140, 0.1), (0, 0.8)])
def test_acoustic_pickup_is_not_crosstalk(delay, gain):
    """Zvuk vzduchom mešká; rečník medzi mikrofónmi je v oboch podobne hlasný."""
    voice = s.speech(8, seed=5)
    other = gain * np.roll(voice, delay) + s.noise(8, -75, seed=9)
    assert not crosstalk_events(np.stack((voice, other), axis=1))


def test_recording_is_analyzed_like_live_input(tmp_path):
    signal = np.stack((np.concatenate((s.noise(3), s.silence(3))), s.noise(6) + s.sine(6, 19000, -60)), axis=1)
    path = tmp_path / "take.wav"
    handle = open_wav(path, 2, s.RATE)
    write_wav(handle, signal.astype("float32"))
    handle.close()
    result = analyze(path, {0})
    assert result["seconds"] == 6
    found = {(e["channel"], e["kind"]) for e in result["events"] if e["active"]}
    assert found == {(0, "silence"), (1, "whine")}
    assert result["levels"][0]["peak"] < -50


class FakeProcess:
    def __init__(self, target, args, daemon):
        self.args, self.alive = args, False

    def start(self):
        self.alive = True

    def is_alive(self):
        return self.alive

    def join(self, timeout=None):
        self.alive = False

    def terminate(self):
        self.alive = False


class FakeContext:
    Queue = queue.Queue
    Process = FakeProcess


def test_manager_reconnects_after_unplug(monkeypatch):
    present = [{"key": "A", "channels": 2}, {"key": "B", "channels": 1}]
    manager = Manager(Preset(), scan=lambda: list(present), context=FakeContext)
    manager.select(["A", "B"])
    manager.poll()
    assert set(manager.workers) == {"A", "B"}

    other = manager.workers["B"][0]
    present.pop(0)
    manager.output.put({"type": "lost", "device": "A", "reason": "USB"})
    [message] = manager.poll()
    assert message["event"]["severity"] == "alarm"
    assert set(manager.workers) == {"B"} and manager.workers["B"][0] is other

    manager.next_try = 0
    assert manager.poll() == [] and set(manager.workers) == {"B"}

    present.append({"key": "A", "channels": 2})
    manager.next_try = 0
    manager.poll()
    manager.output.put({"type": "opened", "device": "A", "channel_count": 2, "sample_rate": 48000})
    messages = manager.poll()
    assert messages[-1]["event"]["message"] == "Zariadenie je znova pripojené"


def test_manager_keeps_learned_values():
    manager = Manager(Preset(), scan=lambda: [{"key": "A", "channels": 1}], context=FakeContext)
    manager.select(["A"])
    manager.poll()
    manager.output.put({"type": "event", "device": "A", "channel": 0, "event": {}, "config": {"noise_floor_dbfs": -66.0}})
    manager.poll()
    assert manager.preset.devices["A"][0].noise_floor_dbfs == -66.0
