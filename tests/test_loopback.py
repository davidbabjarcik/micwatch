"""Skúška slučky na umelom reťazci s chybami."""

from __future__ import annotations

import pytest

from micwatch import loopback, loopsim
from micwatch.loopsim import Fault

RATE = 48000
NAMES = {0: "Moderátor 1", 1: "Moderátor 2"}


@pytest.fixture(scope="module")
def probe():
    return loopback.build_probe(RATE, -20.0)


def run(probe, faults: dict[int, Fault]) -> dict[int, dict]:
    passes = [loopback.analyze_pass(probe, loopsim.simulate(probe.signal, RATE, c, faults), c) for c in sorted(faults)]
    results = loopback.merge(passes)
    loopback.evaluate(results, {c: f"Kanál {c + 1}" for c in faults})
    return results


def codes(result: dict) -> set[str]:
    return {f["code"] for f in result["findings"]}


def test_clean_chain_has_no_findings(probe):
    results = run(probe, {0: Fault(), 1: Fault()})
    for result in results.values():
        assert result["findings"] == [], result["findings"]
        assert result["state"] == "ok"
    assert results[0]["gain_db"] == pytest.approx(-6.0, abs=0.3)
    assert results[0]["delay_ms"] == pytest.approx(504.0, abs=1.0)
    assert results[0]["thd_percent"] < 0.1
    assert all(abs(v) < 1.0 for _, v in results[0]["response"])


def test_detects_hum(probe):
    results = run(probe, {0: Fault(hum_dbfs=-60.0), 1: Fault()})
    assert "hum" in codes(results[0])
    assert "hum" not in codes(results[1])
    assert results[0]["hum"]["hz"] in (50.0, 100.0, 150.0)


def test_detects_high_whine(probe):
    results = run(probe, {0: Fault(), 1: Fault(whine_hz=19000.0, whine_dbfs=-58.0)})
    assert "whine" in codes(results[1])
    assert results[1]["whine"]["hz"] == pytest.approx(19000.0, abs=50.0)
    assert "whine" not in codes(results[0])


def test_detects_crosstalk_and_names_the_source(probe):
    results = run(probe, {0: Fault(), 1: Fault(crosstalk={0: 35.0})})
    assert "crosstalk" in codes(results[1])
    assert "crosstalk" not in codes(results[0])
    message = next(f["message"] for f in results[1]["findings"] if f["code"] == "crosstalk")
    assert "Kanál 1" in message


def test_clean_chain_reports_no_crosstalk_even_with_noise(probe):
    results = run(probe, {0: Fault(noise_dbfs=-70.0), 1: Fault(noise_dbfs=-70.0)})
    assert "crosstalk" not in codes(results[0]) | codes(results[1])


def test_detects_lost_highs_against_other_channel(probe):
    results = run(probe, {0: Fault(), 1: Fault(lowpass_hz=5000.0)})
    assert "response" in codes(results[1])
    assert "response" not in codes(results[0])  # druhý kanál je v poriadku, len sa líši od chybného
    message = next(f["message"] for f in results[1]["findings"] if f["code"] == "response")
    assert "výšky" in message


def test_detects_distortion(probe):
    results = run(probe, {0: Fault(drive=15.0), 1: Fault()})
    assert "thd" in codes(results[0])
    assert "thd" not in codes(results[1])


def test_detects_dropout(probe):
    start = probe.spans["low"][0] / RATE + 1.0
    results = run(probe, {0: Fault(dropout=(start, 0.08)), 1: Fault()})
    assert "dropout" in codes(results[0])
    assert "dropout" not in codes(results[1])


def test_detects_crackle(probe):
    base = probe.spans["low"][0] / RATE
    results = run(probe, {0: Fault(crackle_times=(base + 0.9, base + 1.4, base + 1.9)), 1: Fault()})
    assert "crackle" in codes(results[0])
    assert "crackle" not in codes(results[1])


def test_detects_gain_difference(probe):
    results = run(probe, {0: Fault(gain_db=-4.0), 1: Fault(gain_db=-12.0)})
    assert "gain" in codes(results[0]) | codes(results[1])


def test_missing_signal_is_an_error(probe):
    faults = {0: Fault(gain_db=-200.0), 1: Fault()}
    results = run(probe, faults)
    assert results[0]["state"] == "chyba"
    assert "no_signal" in codes(results[0])


def test_swapped_cables_are_named(probe):
    results = run(probe, {0: Fault(swap_to=1), 1: Fault()})
    assert "swapped" in codes(results[0])
    assert "Kanál 2" in results[0]["findings"][0]["message"]


def test_clipping_is_reported(probe):
    results = run(probe, {0: Fault(gain_db=24.0), 1: Fault()})
    assert "clipping" in codes(results[0])


def test_works_at_other_sample_rates():
    for rate in (44100, 96000):
        probe = loopback.build_probe(rate, -20.0)
        faults = {0: Fault(hum_dbfs=-60.0), 1: Fault()}
        passes = [loopback.analyze_pass(probe, loopsim.simulate(probe.signal, rate, c, faults), c) for c in (0, 1)]
        results = loopback.merge(passes)
        loopback.evaluate(results, {})
        assert "hum" in codes(results[0]), rate
        assert results[1]["findings"] == [], (rate, results[1]["findings"])


def test_compare_with_earlier_measurement(probe):
    before = run(probe, {0: Fault(), 1: Fault(crosstalk={0: 70.0})})
    after = run(probe, {0: Fault(), 1: Fault(crosstalk={0: 40.0})})
    changes = loopback.compare(after, before, {1: "Moderátor 2"})
    assert any("presluch sa zhoršil" in c for c in changes), changes


def test_measure_stops_after_clipping(probe):
    faults = {0: Fault(gain_db=24.0), 1: Fault()}
    calls = []

    def io(signal, channel):
        calls.append(channel)
        return loopsim.simulate(signal, RATE, channel, faults)

    passes = loopback.measure({"rate": RATE, "level_dbfs": -20.0, "channels": [0, 1]}, io, lambda *a: None)
    assert calls == [0] and len(passes) == 1


def test_hum_is_not_reported_twice_as_noise(probe):
    results = run(probe, {0: Fault(hum_dbfs=-58.0), 1: Fault(whine_hz=18500.0, whine_dbfs=-58.0)})
    assert codes(results[0]) == {"hum"}
    assert codes(results[1]) == {"whine"}
