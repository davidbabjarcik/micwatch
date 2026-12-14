"""Detektory na syntetických signáloch vrátane falošných poplachov."""

import numpy as np
import pytest

from micwatch import signals as s
from micwatch.analyzer import ChannelAnalyzer
from micwatch.config import ChannelConfig, Thresholds


def run(samples, channel=None, rate=s.RATE, chunk=480):
    analyzer = ChannelAnalyzer(rate, Thresholds(), channel or ChannelConfig())
    events = []
    for start in range(0, len(samples), chunk):
        events += analyzer.feed(samples[start : start + chunk])
    return analyzer, events


def started(events, kind=None):
    return [e for e in events if e.active and (kind is None or e.kind == kind)]


def live(**extra):
    return ChannelConfig(expect_live=True, **extra)


@pytest.mark.parametrize("freq", [160, 630, 1000, 2500, 3150, 8000])
def test_feedback_is_reported_with_frequency(freq):
    _, events = run(s.noise(4) + s.feedback(4, freq * 1.003))
    ringing, alarm = started(events, "ringing"), started(events, "feedback")
    assert ringing and alarm, events
    assert alarm[0].freq == pytest.approx(freq * 1.003, abs=3)
    assert alarm[0].band == freq
    assert ringing[0].time < alarm[0].time < 2.5


def test_two_feedbacks_at_once():
    _, events = run(s.noise(4) + s.feedback(4, 1003) + s.feedback(4, 2711))
    assert {round(e.freq, -1) for e in started(events, "feedback")} == {1000, 2710}


def test_saturated_feedback_without_growth_is_alarm():
    _, events = run(s.noise(3) + s.sine(3, 1870, -3))
    assert started(events, "feedback")


def test_held_flat_tone_only_rings():
    _, events = run(s.noise(5) + s.sine(5, 880, -25))
    assert started(events, "ringing")
    assert not started(events, "feedback")


def test_end_of_tone_is_reported():
    _, events = run(np.concatenate((s.sine(2, 1234, -25), s.noise(2))))
    assert [e for e in events if e.kind == "ringing" and not e.active]


@pytest.mark.parametrize("seed", [3, 4, 5, 6, 7])
def test_speech_raises_nothing(seed):
    _, events = run(s.speech(20, seed=seed), live())
    assert not started(events), started(events)


def test_singing_raises_nothing():
    _, events = run(s.singing(15), live())
    assert not started(events), started(events)


def test_long_note_without_vibrato_is_not_alarm():
    """Držaný tón s harmonickými (flauta, synth) nesmie byť alarm."""
    tone = sum(s.sine(4, 440 * n, -20 - 8 * n) for n in range(1, 5))
    _, events = run(s.noise(4) + tone)
    assert not started(events, "feedback")


@pytest.mark.parametrize("bpm", [100, 120, 128])
def test_music_raises_nothing(bpm):
    _, events = run(s.music(16, bpm), live())
    assert not started(events), started(events)


def test_quiet_noise_raises_nothing():
    _, events = run(s.noise(10, -65), live(noise_floor_dbfs=-65.0))
    assert not started(events)


def test_digital_silence_only_on_live_channel():
    signal = np.concatenate((s.noise(2), s.silence(2), s.noise(2)))
    _, events = run(signal, live())
    assert [(e.kind, e.active) for e in events] == [("silence", True), ("silence", False)]
    assert events[0].time == pytest.approx(2.5, abs=0.1)
    assert not run(signal)[1]


def test_zeros_right_after_opening_are_not_dropout():
    signal = np.concatenate((s.silence(1.2), s.noise(3)))
    assert not run(signal, live())[1]


def test_dead_microphone_from_start_is_reported():
    _, events = run(s.silence(4), live())
    assert started(events, "silence")[0].time == pytest.approx(2.0, abs=0.1)


def test_drop_below_learned_floor():
    signal = np.concatenate((s.noise(2, -60), s.noise(5, -80)))
    _, events = run(signal, live(noise_floor_dbfs=-60.0))
    assert started(events, "drop")[0].time == pytest.approx(3.0, abs=0.2)


def test_noise_floor_is_learned():
    analyzer = ChannelAnalyzer(s.RATE, Thresholds(), ChannelConfig())
    analyzer.learn_noise()
    events = analyzer.feed(s.noise(6, -62))
    assert [e.kind for e in events] == ["noise"]
    assert analyzer.channel.noise_floor_dbfs == pytest.approx(-62, abs=1)


def test_crackle_is_reported():
    _, events = run(s.crackle(s.noise(6), (1.0, 2.5, 4.0)))
    assert started(events, "crackle")


def test_crackle_during_speech():
    _, events = run(s.crackle(s.speech(10), (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0), height=0.9))
    assert started(events, "crackle")


def test_single_click_is_ignored():
    _, events = run(s.crackle(s.noise(5), (2.0,)))
    assert not started(events)


def test_lost_blocks_are_not_crackle():
    analyzer = ChannelAnalyzer(s.RATE, Thresholds(), ChannelConfig())
    events = []
    for second in range(6):
        analyzer.mark_discontinuity()
        events += analyzer.feed(s.crackle(s.noise(1), (0.01,)))
    assert not started(events)


def test_mains_hum():
    _, events = run(s.noise(8) + s.hum(8))
    assert started(events, "hum")
    assert not started(events, "feedback") and not started(events, "ringing")


def test_hum_appearing_after_speech_is_not_feedback():
    signal = np.concatenate((s.speech(4, seed=13), s.noise(8, -68) + s.hum(8, -42), s.speech(4, seed=13)))
    _, events = run(signal, live())
    assert not started(events, "feedback") and not started(events, "ringing"), started(events)


@pytest.mark.parametrize("freq, dbfs", [(17000, -60), (19000, -75), (20000, -50)])
def test_high_whine_is_reported(freq, dbfs):
    _, events = run(s.noise(6) + s.sine(6, freq, dbfs))
    assert started(events, "whine")[0].freq == pytest.approx(freq, abs=3)
    assert not started(events, "feedback")


def test_short_dropout_is_reported():
    signal = np.concatenate((s.noise(3, -60), s.noise(1.5, -85), s.noise(3, -60)))
    _, events = run(signal, live(noise_floor_dbfs=-60.0))
    assert [(e.kind, e.active) for e in events] == [("drop", True), ("drop", False)]


def test_clipping():
    loud = np.clip(s.speech(4, dbfs=-3), -1, 1)
    _, events = run(loud)
    assert started(events, "clipping")


def test_44100_hz():
    rate = 44100
    _, events = run(s.noise(4, rate=rate) + s.feedback(4, 2000, rate=rate), rate=rate, chunk=441)
    assert started(events, "feedback")[0].freq == pytest.approx(2000, abs=3)


def test_chunk_size_does_not_change_result():
    signal = s.noise(3) + s.feedback(3, 1500)
    _, a = run(signal, chunk=137)
    _, b = run(signal, chunk=4096)
    assert [e.to_dict() for e in a] == [e.to_dict() for e in b]
