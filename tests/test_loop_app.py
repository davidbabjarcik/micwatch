"""Skúška slučky v demo režime: ovládač, samostatný proces a obnovenie sledovania."""

from __future__ import annotations

import time

import pytest

from micwatch import loopback
from micwatch.controller import Controller
from micwatch.engine import devices


def wait_for(condition, seconds=90.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.2)
    return False


@pytest.fixture
def demo(tmp_path):
    controller = Controller(tmp_path, demo=True)
    controller.start()
    assert wait_for(lambda: len(controller.state()["channels"]) == 4 and all(c["online"] for c in controller.state()["channels"]))
    yield controller
    controller.stop()


def test_loop_finds_the_demo_faults_and_monitoring_resumes(demo):
    demo.commands.put({"cmd": "refresh"})
    assert wait_for(lambda: demo.state()["loop"]["outputs"])
    cards = demo.state()["loop"]["cards"]
    assert all(card["output"] for card in cards)  # výstup sa uhádne podľa názvu karty

    demo.commands.put({"cmd": "start_loop", "devices": ["Demo karta A"], "label": "Celý reťazec", "level": -20})
    assert wait_for(lambda: demo.state()["loop"]["running"], 10)
    assert wait_for(lambda: any(c["measuring"] for c in demo.state()["channels"]), 10)
    assert wait_for(lambda: not demo.state()["loop"]["running"], 120)

    loop = demo.state()["loop"]
    assert loop["message"] == ""
    rows = {r["name"]: r for r in loop["results"]}
    assert {f["code"] for f in rows["Moderátor 1"]["findings"]} >= {"hum"}
    assert {f["code"] for f in rows["Moderátor 2"]["findings"]} >= {"crosstalk", "response"}
    assert rows["Moderátor 2"]["state"] == "chyba"
    assert rows["Moderátor 2"]["isolation"]["source"] == "Moderátor 1"
    assert wait_for(lambda: not any(c["measuring"] for c in demo.state()["channels"]), 10)
    assert wait_for(lambda: all(c["online"] for c in demo.state()["channels"]), 30)


def test_second_run_reports_changes(demo):
    for _ in range(2):
        demo.commands.put({"cmd": "start_loop", "devices": ["Demo karta A"]})
        assert wait_for(lambda: demo.state()["loop"]["running"], 10)
        assert wait_for(lambda: not demo.state()["loop"]["running"], 120)
    assert len(demo.loop_history) == 2
    assert demo.state()["loop"]["changes"] == []  # nič sa nezmenilo


def test_cancel_stops_the_measurement(demo):
    demo.commands.put({"cmd": "start_loop", "devices": ["Demo karta A"]})
    assert wait_for(lambda: demo.state()["loop"]["running"], 10)
    demo.commands.put({"cmd": "cancel_loop"})
    assert wait_for(lambda: not demo.state()["loop"]["running"], 20)
    assert "zrušená" in demo.state()["loop"]["message"]
    assert wait_for(lambda: all(c["online"] for c in demo.state()["channels"]), 30)


def test_bad_requests_are_rejected(demo):
    with pytest.raises(ValueError):
        demo.start_loop({"devices": ["Demo karta A"], "level": 0})
    with pytest.raises(ValueError):
        demo.start_loop({"devices": ["Neexistuje"]})


def test_output_is_matched_to_the_same_card():
    outputs = ["Speakers (Realtek(R) Audio)", "Speakers (Focusrite USB Audio)", "Headphones (Focusrite USB Audio)"]
    assert devices.guess_output("Microphone (Focusrite USB Audio)", outputs) == "Speakers (Focusrite USB Audio)"
    assert devices.guess_output("Microphone (Focusrite USB Audio) #2", outputs) == "Headphones (Focusrite USB Audio)"
    assert devices.guess_output("Microphone (Realtek(R) Audio)", outputs) == "Speakers (Realtek(R) Audio)"
    assert devices.guess_output("Mic (Neznáma karta)", outputs) == ""
