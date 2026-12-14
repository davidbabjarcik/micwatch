"""Ovládanie z UI a lokálny server."""

import json
import urllib.error
import urllib.request

import pytest
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from micwatch import sound
from micwatch.config import Preset
from micwatch.controller import Controller, preset_filename
from micwatch.engine.manager import Manager
from micwatch.server import Server

from test_app import FakeContext


def make(tmp_path):
    manager = Manager(Preset(), scan=lambda: [{"key": "A", "channels": 4}], context=FakeContext)
    controller = Controller(tmp_path, manager=manager)
    manager.preset = controller._current_preset()  # ako pri štarte aplikácie
    manager.refresh()
    controller.handle({"cmd": "select_devices", "keys": ["A"]})
    controller.step()
    return controller


def test_only_first_two_inputs_are_enabled(tmp_path):
    controller = make(tmp_path)
    assert [c["index"] for c in controller.state()["channels"]] == [0, 1]


def test_names_and_selection_survive_restart(tmp_path):
    controller = make(tmp_path)
    controller.handle({"cmd": "set_channel", "device": "A", "channel": 0, "name": "Moderátor 1", "expect_live": True})
    again = make(tmp_path)
    assert again.selected == ["A"]
    assert again.state()["channels"][0]["name"] == "Moderátor 1"
    assert again.state()["channels"][0]["expect_live"]


def test_presets(tmp_path):
    controller = make(tmp_path)
    controller.handle({"cmd": "set_channel", "device": "A", "channel": 0, "name": "Hosť"})
    controller.handle({"cmd": "save_preset", "name": "Ranná relácia"})
    controller.handle({"cmd": "set_channel", "device": "A", "channel": 0, "name": "Iné"})
    controller.handle({"cmd": "load_preset", "name": "Ranná relácia"})
    assert controller.state()["channels"][0]["name"] == "Hosť"
    assert controller.state()["presets"] == ["Ranná relácia"]


def test_preset_name_cannot_leave_folder():
    assert preset_filename("../../zle") == "zle.json"
    with pytest.raises(ValueError):
        preset_filename("..")


def test_events_reach_log_ringout_and_state(tmp_path):
    controller = make(tmp_path)
    controller.handle({"cmd": "ringout", "action": "start"})
    event = {"kind": "feedback", "severity": "alarm", "message": "Píska", "freq": 1000.0, "band": 1000, "active": True}
    controller.receive({"type": "event", "device": "A", "channel": 0, "event": event})
    state = controller.state()
    assert state["events"][0]["name"] == "Kanál 1"
    assert state["ringout"]["items"][0]["channels"] == ["Kanál 1"]
    assert list((tmp_path / "logy").glob("*.csv"))


def test_focusrite_is_never_a_sound_output(tmp_path):
    controller = make(tmp_path)
    controller.handle({"cmd": "sound", "output": "Speakers (Focusrite USB Audio)"})
    assert controller.sound_output == ""
    assert not sound.allowed("Scarlett 2i2")
    assert not controller.sound_enabled


def test_server_serves_ui_and_rejects_strangers(tmp_path):
    controller = make(tmp_path)
    controller.publish()
    server = Server(controller)
    server.start()
    base = f"127.0.0.1:{server.port}"

    with urllib.request.urlopen(f"http://{base}/", timeout=5) as response:
        assert "MicWatch" in response.read().decode("utf-8")
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(f"http://{base}/../config.py", timeout=5)

    with connect(f"ws://{base}/ws?token={server.token}", origin=f"http://{base}") as socket:
        assert json.loads(socket.recv(timeout=5))["channels"]
    for url, origin in ((f"ws://{base}/ws?token=zle", None), (f"ws://{base}/ws?token={server.token}", "http://example.com")):
        with pytest.raises(InvalidStatus):
            connect(url, origin=origin)
