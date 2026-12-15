"""Skúška slučky: známy signál z výstupu karty cez krabičku a kompresor späť na vstup.

Apka pošle z výstupu Focusritu skúšobný signál (ticho, tón 1 kHz, tón 10 kHz,
rozmietaný tón), ten prejde štúdiovým reťazcom a vráti sa na vstup. Z rozdielu
medzi odoslaným a prijatým signálom sa dá nájsť brum, pískanie, presluch,
skreslenie, výpadky, praskanie a stratu výšok alebo hĺbok.

Meranie sa spúšťa len na pokyn používateľa. Výstup sa nikdy nevyberie sám
a signál sa nesmie dostať do mixu ani do vysielania.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from .dsp import ISO_BANDS, Spectrum, band_label, db, rms_dbfs

TONE_LOW_HZ = 1000.0
TONE_HIGH_HZ = 10000.0
SWEEP_FROM_HZ = 20.0
FADE_SECONDS = 0.02
MIN_CORRELATION = 0.3
MAX_DB = 120.0
MAD_TO_SIGMA = 1.4826

# trvanie úsekov skúšobného signálu v sekundách
LEAD, LOW, GAP, HIGH, SWEEP, TAIL = 1.5, 2.5, 0.3, 1.5, 6.0, 1.0
EXTRA_RECORD_SECONDS = 3.0
INPUT_HEAD_START = 0.5
MAINS_BASES = (50.0, 60.0)


@dataclass(frozen=True)
class Limits:
    """Hranice, od ktorých sa nález hlási ako vystraha alebo chyba."""

    min_snr_db: float = 40.0
    max_noise_dbfs: float = -60.0
    hum_prominence_db: float = 15.0
    hum_min_dbfs: float = -85.0
    whine_prominence_db: float = 20.0
    whine_min_dbfs: float = -85.0
    loud_fault_dbfs: float = -55.0  # nad touto úrovňou je brum alebo pískanie chyba, nie vystraha
    thd_warn_percent: float = 1.0
    thd_bad_percent: float = 5.0
    crackle_events: int = 3
    crackle_sigma: float = 10.0
    crackle_min_dbfs: float = -80.0
    dropout_ratio: float = 0.5
    isolation_warn_db: float = 60.0
    isolation_bad_db: float = 45.0
    response_warn_db: float = 3.0
    response_bad_db: float = 6.0
    gain_spread_db: float = 3.0
    clip_level: float = 0.99


OK, WARNING, ERROR = "ok", "vystraha", "chyba"
RANK = {OK: 0, WARNING: 1, ERROR: 2}


@dataclass
class Probe:
    signal: np.ndarray
    rate: int
    level_dbfs: float
    spans: dict[str, tuple[int, int]] = field(default_factory=dict)

    @property
    def seconds(self) -> float:
        return len(self.signal) / self.rate


def _fade(length: int, rate: int) -> np.ndarray:
    n = min(int(rate * FADE_SECONDS), length // 2)
    ramp = np.ones(length)
    edge = 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / max(n, 1))
    ramp[:n] = edge
    ramp[length - n :] = edge[::-1]
    return ramp


def build_probe(rate: int, level_dbfs: float = -20.0) -> Probe:
    amplitude = 10.0 ** (level_dbfs / 20.0)
    parts: dict[str, np.ndarray] = {}

    def tone(freq: float, seconds: float) -> np.ndarray:
        n = int(rate * seconds)
        return np.sin(2 * np.pi * freq * np.arange(n) / rate) * _fade(n, rate)

    n = int(rate * SWEEP)
    top = min(20000.0, 0.45 * rate)
    k = np.log(top / SWEEP_FROM_HZ)
    t = np.arange(n) / rate
    sweep = np.sin(2 * np.pi * SWEEP_FROM_HZ * SWEEP / k * (np.exp(k * t / SWEEP) - 1.0)) * _fade(n, rate)

    parts["lead"] = np.zeros(int(rate * LEAD))
    parts["low"] = tone(TONE_LOW_HZ, LOW)
    parts["gap1"] = np.zeros(int(rate * GAP))
    parts["high"] = tone(TONE_HIGH_HZ, HIGH)
    parts["gap2"] = np.zeros(int(rate * GAP))
    parts["sweep"] = sweep
    parts["tail"] = np.zeros(int(rate * TAIL))

    spans, position = {}, 0
    for name, part in parts.items():
        spans[name] = (position, position + len(part))
        position += len(part)
    signal = (np.concatenate(list(parts.values())) * amplitude).astype(np.float32)
    return Probe(signal, rate, level_dbfs, spans)


# --- pomocné výpočty --------------------------------------------------------


def correlate(received: np.ndarray, reference: np.ndarray) -> tuple[int, float]:
    """Kde v `received` začína `reference` a aká silná je zhoda (0 až 1)."""
    n = len(received) - len(reference) + 1
    if n < 1 or not np.any(received):
        return 0, 0.0
    size = 1 << int(np.ceil(np.log2(len(received) + len(reference))))
    spectrum = np.fft.rfft(received, size) * np.conj(np.fft.rfft(reference, size))
    corr = np.fft.irfft(spectrum, size)[:n]
    lag = int(np.argmax(corr))
    segment = received[lag : lag + len(reference)]
    norm = float(np.linalg.norm(reference) * np.linalg.norm(segment))
    return lag, float(corr[lag] / norm) if norm > 1e-12 else 0.0


def sine_fit(x: np.ndarray, rate: int, freq: float, harmonics: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Amplitúdy základu a harmonických a zvyšok po odpočítaní tónu."""
    x = np.asarray(x, dtype=np.float64)
    x = x - x.mean()
    t = np.arange(len(x)) / rate
    limit = max(1, min(harmonics, int((0.45 * rate) // freq)))
    columns = []
    for k in range(1, limit + 1):
        columns += [np.cos(2 * np.pi * k * freq * t), np.sin(2 * np.pi * k * freq * t)]
    matrix = np.stack(columns, axis=1)
    coef = np.linalg.solve(matrix.T @ matrix, matrix.T @ x)
    amplitudes = np.hypot(coef[0::2], coef[1::2])
    return amplitudes, x - matrix @ coef


def _window(rx: np.ndarray, start: int, end: int) -> np.ndarray:
    return rx[max(start, 0) : max(end, 0)]


def _count_runs(mask: np.ndarray, gap: int = 1) -> int:
    """Počet súvislých úsekov v logickom poli; medzery do `gap` vzoriek sa spájajú."""
    index = np.flatnonzero(mask)
    if index.size == 0:
        return 0
    return int(1 + np.count_nonzero(np.diff(index) > gap))


def _dropouts(x: np.ndarray, rate: int, ratio: float) -> int:
    block = max(int(rate * 0.01), 1)
    count = len(x) // block
    if count < 10:
        return 0
    levels = np.sqrt(np.mean(np.square(x[: count * block].reshape(count, block)), axis=1))
    return _count_runs(levels < np.median(levels) * ratio)


def _crackles(residual: np.ndarray, rate: int, limits: Limits) -> int:
    centre = np.median(residual)
    sigma = MAD_TO_SIGMA * np.median(np.abs(residual - centre))
    threshold = max(limits.crackle_sigma * sigma, 10.0 ** (limits.crackle_min_dbfs / 20.0))
    return _count_runs(np.abs(residual - centre) > threshold, gap=max(int(rate * 0.001), 1))


def _hum(window: np.ndarray, rate: int, limits: Limits) -> dict | None:
    spectrum = Spectrum(32768, rate)
    if len(window) < spectrum.size:
        return None
    levels = spectrum.levels(window[: spectrum.size] - window[: spectrum.size].mean())
    best = None
    for base in MAINS_BASES:
        for harmonic in range(1, 7):
            freq = base * harmonic
            centre = int(round(freq / spectrum.bin_hz))
            peak_index = centre - 2 + int(np.argmax(levels[centre - 2 : centre + 3]))
            near, far = int(10 / spectrum.bin_hz), int(30 / spectrum.bin_hz)
            ring = np.r_[levels[centre + near : centre + far], levels[centre - far : centre - near]]
            if ring.size == 0:
                continue
            prominence = float(levels[peak_index] - np.median(ring))
            if prominence >= limits.hum_prominence_db and levels[peak_index] >= limits.hum_min_dbfs:
                if best is None or prominence > best["prominence_db"]:
                    best = {"hz": freq, "dbfs": float(levels[peak_index]), "prominence_db": prominence}
    return best


def _whine(window: np.ndarray, rate: int, limits: Limits) -> dict | None:
    spectrum = Spectrum(32768, rate)
    if len(window) < spectrum.size:
        return None
    levels = spectrum.levels(window[: spectrum.size] - window[: spectrum.size].mean())
    low, high = int(14000 / spectrum.bin_hz), int(0.45 * rate / spectrum.bin_hz)
    band = levels[low:high]
    if band.size < 100:
        return None
    index = int(np.argmax(band)) + low
    around = levels[max(index - int(300 / spectrum.bin_hz), low) : index - 3]
    around = np.r_[around, levels[index + 4 : min(index + int(300 / spectrum.bin_hz), high)]]
    if around.size == 0:
        return None
    prominence = float(levels[index] - np.median(around))
    if prominence >= limits.whine_prominence_db and levels[index] >= limits.whine_min_dbfs:
        return {"hz": float(index * spectrum.bin_hz), "dbfs": float(levels[index]), "prominence_db": prominence}
    return None


def response_curve(sweep: np.ndarray, received: np.ndarray, rate: int) -> list[list[float]]:
    """Zosilnenie v pásmach EQ vzhľadom na 1 kHz."""
    size = 1 << int(np.ceil(np.log2(max(len(received), len(sweep)))))
    sent_power = np.abs(np.fft.rfft(sweep, size)) ** 2
    got_power = np.abs(np.fft.rfft(received, size)) ** 2
    freqs = np.fft.rfftfreq(size, 1.0 / rate)
    curve = []
    for band in ISO_BANDS:
        if band < 50 or band > min(16000, 0.45 * rate):
            continue
        mask = (freqs >= band / 2 ** (1 / 6)) & (freqs < band * 2 ** (1 / 6))
        if not mask.any() or sent_power[mask].sum() <= 0:
            continue
        curve.append([band, 10.0 * np.log10(max(got_power[mask].sum() / sent_power[mask].sum(), 1e-20))])
    reference = next((v for f, v in curve if f == 1000), 0.0)
    return [[f, round(v - reference, 2)] for f, v in curve]


# --- vyhodnotenie jedného prechodu ------------------------------------------


def analyze_pass(probe: Probe, rx: np.ndarray, out_channel: int, limits: Limits = Limits()) -> dict:
    """Jeden prechod: signál išiel na výstup `out_channel`, nahrali sa všetky vstupy."""
    rate = probe.rate
    rx = np.atleast_2d(np.asarray(rx, dtype=np.float32).T).T if rx.ndim == 1 else np.asarray(rx, dtype=np.float32)
    sweep_start, sweep_end = probe.spans["sweep"]
    reference = probe.signal[sweep_start:sweep_end].astype(np.float64)

    lags, quality = [], []
    for channel in range(rx.shape[1]):
        lag, q = correlate(rx[:, channel].astype(np.float64), reference)
        lags.append(lag)
        quality.append(q)
    best = int(np.argmax(quality))
    result: dict = {"expected": out_channel, "channels": {}, "correlation": [round(q, 3) for q in quality]}

    expected_ok = out_channel < rx.shape[1] and quality[out_channel] >= MIN_CORRELATION
    if not expected_ok:
        result["signal"] = False
        result["found_on"] = best if quality[best] >= MIN_CORRELATION else None
        if quality[best] < MIN_CORRELATION:
            return result
        delay = lags[best] - sweep_start
    else:
        result["signal"] = True
        result["found_on"] = out_channel
        delay = lags[out_channel] - sweep_start
    result["delay_ms"] = round(1000.0 * delay / rate, 2)

    def span(name: str, begin: float = 0.0, end: float = 0.0) -> tuple[int, int]:
        start, stop = probe.spans[name]
        return start + delay + int(rate * begin), stop + delay - int(rate * end)

    needed = probe.spans["sweep"][1] + delay
    if delay < 0 or needed > rx.shape[0]:
        raise RuntimeError("Nahrávka je kratšia než skúšobný signál")

    lead = span("lead", 0.15, 0.1)
    low = span("low", 0.6, 0.1)
    high = span("high", 0.4, 0.1)
    tone_amp = {}
    fit_floor = {}
    for channel in range(rx.shape[1]):
        x = rx[:, channel].astype(np.float64)
        noise_window = _window(x, *lead)
        noise = rms_dbfs(noise_window - noise_window.mean()) if noise_window.size else -200.0
        info: dict = {
            "noise_dbfs": round(noise, 2),
            "peak_dbfs": round(db(float(np.max(np.abs(x[delay:needed])))), 2),
            "hum": _hum(_window(x, lead[0] + int(rate * 0.35), lead[1]), rate, limits),
            "whine": _whine(_window(x, lead[0] + int(rate * 0.35), lead[1]), rate, limits),
        }
        low_window, high_window = _window(x, *low), _window(x, *high)
        a_low, residual_low = sine_fit(low_window, rate, TONE_LOW_HZ, 6)
        a_high, residual_high = sine_fit(high_window, rate, TONE_HIGH_HZ, 1)
        info["tone_low_dbfs"] = round(db(a_low[0]), 2)
        info["tone_high_dbfs"] = round(db(a_high[0]), 2)
        # najmenšia amplitúda tónu, ktorú sa dá od šumu odlíšiť
        noise_rms = 10.0 ** (noise / 20.0)
        fit_floor[channel] = (noise_rms * 2.0 / np.sqrt(len(low_window)), noise_rms * 2.0 / np.sqrt(len(high_window)))
        tone_amp[channel] = (float(a_low[0]), float(a_high[0]))
        if channel == out_channel:
            info.update(
                {
                    "thd_percent": round(float(np.sqrt(np.sum(a_low[1:] ** 2)) / max(a_low[0], 1e-12) * 100.0), 4),
                    "dropouts": _dropouts(low_window, rate, limits.dropout_ratio)
                    + _dropouts(high_window, rate, limits.dropout_ratio),
                    "crackles": _crackles(residual_low, rate, limits) + _crackles(residual_high, rate, limits),
                    "clipped": bool(np.max(np.abs(x[delay:needed])) >= limits.clip_level),
                    "gain_db": round(db(a_low[0]) - probe.level_dbfs, 2),
                    "snr_db": round(db(a_low[0]) - 3.01 - noise, 2),
                    "response": response_curve(
                        reference, x[sweep_start + delay : sweep_end + delay + int(rate * 0.3)], rate
                    ),
                }
            )
        else:
            # presluch z výstupu `out_channel` do tohto vstupu
            info["_pending"] = True
        result["channels"][channel] = info

    if out_channel in tone_amp:
        for channel, info in result["channels"].items():
            if channel == out_channel:
                continue
            info.pop("_pending", None)
            crosstalk = {}
            for number, key in enumerate(("1k", "10k")):
                own = tone_amp[out_channel][number]
                other = tone_amp[channel][number]
                floor = fit_floor[channel][number]
                bounded = other < 3.0 * floor
                value = db(own) - db(max(other, floor))
                crosstalk[key] = {"db": round(min(value, MAX_DB), 1), "bounded": bool(bounded)}
            info["crosstalk_from"] = {str(out_channel): crosstalk}
    return result


# --- spojenie prechodov a hľadanie chýb -------------------------------------


def _finding(severity: str, code: str, message: str, hint: str) -> dict:
    return {"severity": severity, "code": code, "message": message, "hint": hint}


def merge(passes: list[dict]) -> dict[int, dict]:
    """Jeden výsledok na vstup: vlastný prechod plus presluchy z ostatných prechodov."""
    merged: dict[int, dict] = {}
    for one in passes:
        expected = one["expected"]
        entry = merged.setdefault(expected, {"index": expected, "output": expected + 1})
        entry["signal"] = one.get("signal", False)
        entry["found_on"] = one.get("found_on")
        if "delay_ms" in one:
            entry["delay_ms"] = one["delay_ms"]
        own = one["channels"].get(expected) or one["channels"].get(str(expected))
        if own:
            entry.update({k: v for k, v in own.items() if not k.startswith("_")})
    for one in passes:
        for channel, info in one["channels"].items():
            channel = int(channel)
            if "crosstalk_from" in info and channel in merged:
                merged[channel].setdefault("crosstalk_from", {}).update(info["crosstalk_from"])
    return merged


def worst_isolation(entry: dict) -> tuple[float, str, str, bool] | None:
    """Najhorší presluch: (dB, zdroj, kmitočet, obmedzené šumom)."""
    worst = None
    for source, tones in entry.get("crosstalk_from", {}).items():
        for key, value in tones.items():
            if worst is None or value["db"] < worst[0]:
                worst = (value["db"], source, key, value["bounded"])
    return worst


def evaluate(results: dict[int, dict], names: dict[int, str], limits: Limits = Limits()) -> None:
    """Doplní nálezy a stav každého vstupu; porovná vstupy medzi sebou."""
    with_signal = {i: r for i, r in results.items() if r.get("signal") and "gain_db" in r}
    gains = [r["gain_db"] for r in with_signal.values()]
    gain_median = float(np.median(gains)) if gains else 0.0
    curves = {i: {f: v for f, v in r["response"]} for i, r in with_signal.items()}
    median_curve = {}
    if len(curves) >= 2:
        for freq in next(iter(curves.values())):
            median_curve[freq] = float(np.median([c[freq] for c in curves.values() if freq in c]))

    for index, r in results.items():
        found: list[dict] = []
        who = names.get(index, f"Vstup {index + 1}")
        if not r.get("signal"):
            if r.get("found_on") is not None:
                other = names.get(r["found_on"], f"vstup {r['found_on'] + 1}")
                found.append(
                    _finding(
                        ERROR,
                        "swapped",
                        f"Signál z výstupu {r.get('output', index + 1)} prišiel na iný vstup: {other}",
                        "Káble sú zapojené krížom. Skontroluj, ktorý výstup ide do ktorej krabičky a kam sa vracia.",
                    )
                )
            else:
                found.append(
                    _finding(
                        ERROR,
                        "no_signal",
                        "Signál sa nevrátil",
                        "Skontroluj zapojenie: výstup karty, vstup krabičky, kompresor a návrat na vstup karty. Skús aj zvýšiť úroveň.",
                    )
                )
            r["findings"], r["state"] = found, ERROR
            continue

        if r["clipped"]:
            found.append(_finding(ERROR, "clipping", "Vstup je prebudený", "Zníž úroveň skúšobného signálu alebo gain na karte."))
        tonal_noise = bool(r.get("hum") or r.get("whine"))  # šum je potom len ich dôsledok
        if tonal_noise:
            pass
        elif r["noise_dbfs"] > limits.max_noise_dbfs:
            found.append(
                _finding(WARNING, "noise", f"Vysoký šum: {r['noise_dbfs']:.0f} dBFS", "Skús reťazec postupne odpájať a sleduj, kde šum zmizne.")
            )
        elif r["snr_db"] < limits.min_snr_db:
            found.append(
                _finding(WARNING, "snr", f"Malý odstup od šumu: {r['snr_db']:.0f} dB", "Zvýš úroveň skúšobného signálu alebo skontroluj zosilnenie v reťazci.")
            )
        if r.get("hum"):
            hum = r["hum"]
            severity = ERROR if hum["dbfs"] >= limits.loud_fault_dbfs else WARNING
            found.append(
                _finding(
                    severity,
                    "hum",
                    f"Brum {hum['hz']:g} Hz, {hum['dbfs']:.0f} dBFS",
                    "Skontroluj uzemnenie, napájanie na jednej fáze a kábel s nahnutým tienením.",
                )
            )
        if r.get("whine"):
            whine = r["whine"]
            severity = ERROR if whine["dbfs"] >= limits.loud_fault_dbfs else WARNING
            found.append(
                _finding(
                    severity,
                    "whine",
                    f"Vysoký tón {whine['hz'] / 1000:.1f} kHz, {whine['dbfs']:.0f} dBFS".replace(".", ","),
                    "Typicky napájací zdroj, spínaný adaptér alebo kompresor. Skús ich po jednom odpojiť.",
                )
            )
        if r["thd_percent"] >= limits.thd_warn_percent:
            severity = ERROR if r["thd_percent"] >= limits.thd_bad_percent else WARNING
            found.append(
                _finding(severity, "thd", f"Skreslenie {r['thd_percent']:.1f} %".replace(".", ","), "Skontroluj nastavenie kompresora a úroveň vstupu do krabičky.")
            )
        if r["dropouts"]:
            found.append(_finding(ERROR, "dropout", f"Výpadok signálu ({r['dropouts']}×)", "Skontroluj konektory a kábel, hýb nimi počas merania."))
        if r["crackles"] >= limits.crackle_events:
            found.append(_finding(ERROR, "crackle", f"Praskanie ({r['crackles']}×)", "Zlý kontakt v kábli alebo konektore. Pohýb káblom počas merania a sleduj, kde sa zhorší."))

        isolation = worst_isolation(r)
        if isolation:
            value, source, tone, bounded = isolation
            label = "10 kHz" if tone == "10k" else "1 kHz"
            origin = names.get(int(source), f"vstup {int(source) + 1}")
            text = f"Presluch z kanála {origin} pri {label}: {value:.0f} dB"
            hint = "Skontroluj krabičku: vnútorné prepojenia, tienenie a konektory. Zopakuj meranie s odpojeným kompresorom."
            if value < limits.isolation_bad_db:
                found.append(_finding(ERROR, "crosstalk", text, hint))
            elif value < limits.isolation_warn_db:
                found.append(_finding(WARNING, "crosstalk", text, hint))

        if median_curve and len(curves) == 2:
            # dva kanály sa dajú porovnať len navzájom: chybu hlási ten, ktorý je menej rovný
            other = next(i for i in curves if i != index)
            flatness = lambda curve: max((abs(v) for f, v in curve.items() if 100 <= f <= 16000), default=0.0)  # noqa: E731
            judged = flatness(curves[index]) + 1.0 >= flatness(curves[other])
        else:
            judged = True
        if median_curve and judged:
            deviation = max(
                ((f, v - median_curve[f]) for f, v in r["response"] if f in median_curve and 100 <= f <= 16000),
                key=lambda item: abs(item[1]),
                default=None,
            )
            if deviation and abs(deviation[1]) >= limits.response_warn_db:
                freq, delta = deviation
                what = "chýbajú výšky" if delta < 0 and freq >= 4000 else "chýbajú hĺbky" if delta < 0 and freq <= 400 else "odlišná farba zvuku"
                severity = ERROR if abs(delta) >= limits.response_bad_db else WARNING
                found.append(
                    _finding(
                        severity,
                        "response",
                        f"Odozva sa líši od ostatných kanálov: {delta:+.0f} dB pri {band_label(freq)} ({what})",
                        "Skontroluj kábel a konektory tohto kanála, prípadne ich vymeň za kanál, ktorý je v poriadku.",
                    )
                )
        elif not median_curve:
            worst = max(((f, v) for f, v in r["response"] if 200 <= f <= 12500), key=lambda item: abs(item[1]), default=None)
            if worst and abs(worst[1]) >= limits.response_warn_db + 1:
                found.append(
                    _finding(WARNING, "response", f"Nerovná odozva: {worst[1]:+.0f} dB pri {band_label(worst[0])}", "Porovnaj s druhým kanálom alebo s minulým meraním.")
                )

        if len(with_signal) >= 2 and abs(r["gain_db"] - gain_median) >= limits.gain_spread_db:
            found.append(
                _finding(
                    WARNING,
                    "gain",
                    f"Iná hlasitosť než ostatné kanály: {r['gain_db'] - gain_median:+.1f} dB".replace(".", ","),
                    "Skontroluj gain na kompresore a krabičke.",
                )
            )
        r["findings"] = found
        r["state"] = max((f["severity"] for f in found), key=RANK.get, default=OK)
        r["name"] = who


def compare(now: dict, before: dict, names: dict[int, str]) -> list[str]:
    """Čo sa zmenilo oproti minulému meraniu tej istej karty."""
    changes = []
    for index, r in now.items():
        old = before.get(index) or before.get(str(index))
        if not old or not r.get("signal") or not old.get("signal"):
            continue
        who = names.get(index, f"Vstup {index + 1}")
        if abs(r["gain_db"] - old["gain_db"]) >= 2:
            changes.append(f"{who}: hlasitosť {r['gain_db'] - old['gain_db']:+.1f} dB".replace(".", ","))
        if r["noise_dbfs"] - old["noise_dbfs"] >= 6:
            changes.append(f"{who}: šum je vyšší o {r['noise_dbfs'] - old['noise_dbfs']:.0f} dB")
        elif old["noise_dbfs"] - r["noise_dbfs"] >= 6:
            changes.append(f"{who}: šum je nižší o {old['noise_dbfs'] - r['noise_dbfs']:.0f} dB")
        a, b = worst_isolation(r), worst_isolation(old)
        if a and b and abs(a[0] - b[0]) >= 6:
            direction = "zhoršil" if a[0] < b[0] else "zlepšil"
            changes.append(f"{who}: presluch sa {direction} z {b[0]:.0f} na {a[0]:.0f} dB")
        if abs(r["thd_percent"] - old["thd_percent"]) >= 0.3 and (
            r["thd_percent"] > 2 * old["thd_percent"] or old["thd_percent"] > 2 * r["thd_percent"]
        ):
            changes.append(f"{who}: skreslenie z {old['thd_percent']:.1f} % na {r['thd_percent']:.1f} %".replace(".", ","))
        old_curve = {f: v for f, v in old.get("response", [])}
        shifts = [(f, v - old_curve[f]) for f, v in r["response"] if f in old_curve and 100 <= f <= 16000]
        if shifts:
            f, delta = max(shifts, key=lambda item: abs(item[1]))
            if abs(delta) >= 2:
                changes.append(f"{who}: odozva sa zmenila o {delta:+.0f} dB pri {band_label(f)}")
    return changes


# --- meranie so zvukovou kartou ---------------------------------------------


def play_record(input_index: int, output_index: int, rate: int, signal: np.ndarray, out_channel: int,
                input_channels: int, output_channels: int) -> np.ndarray:
    """Prehrá signál na jeden výstupný kanál a nahrá všetky vstupy karty."""
    import sounddevice as sd

    if out_channel >= output_channels:
        raise RuntimeError(f"Výstup nemá kanál {out_channel + 1}")
    total = len(signal) + int(rate * EXTRA_RECORD_SECONDS)
    recorded = np.zeros((total, input_channels), dtype=np.float32)
    state = {"in": 0, "out": 0}

    def on_input(indata, frames, info, status):
        n = min(frames, total - state["in"])
        if n > 0:
            recorded[state["in"] : state["in"] + n] = indata[:n]
            state["in"] += n

    def on_output(outdata, frames, info, status):
        outdata.fill(0)
        n = min(frames, len(signal) - state["out"])
        if n > 0:
            outdata[:n, out_channel] = signal[state["out"] : state["out"] + n]
            state["out"] += n

    with sd.InputStream(device=input_index, channels=input_channels, samplerate=rate, dtype="float32", callback=on_input):
        time.sleep(INPUT_HEAD_START)
        with sd.OutputStream(device=output_index, channels=output_channels, samplerate=rate, dtype="float32", callback=on_output):
            deadline = time.monotonic() + total / rate + 5.0
            while state["in"] < total and time.monotonic() < deadline:
                time.sleep(0.05)
    if state["in"] < total:
        raise RuntimeError("Zvuková karta neodovzdala celú nahrávku")
    return recorded


def measure(request: dict, io, progress) -> list[dict]:
    """Pre každý kanál jeden prechod: pošli signál, nahraj, vyhodnoť."""
    probe = build_probe(int(request["rate"]), float(request["level_dbfs"]))
    passes = []
    channels = list(request["channels"])
    for step, channel in enumerate(channels):
        progress(step, len(channels), f"Meriam výstup {channel + 1}")
        rx = io(probe.signal, channel)
        passes.append(analyze_pass(probe, rx, channel))
        if passes[-1]["channels"].get(channel, {}).get("clipped"):
            break  # ďalšie meranie by mierilo na rovnaký problém
    progress(len(channels), len(channels), "Hotovo")
    return passes


def process_main(request: dict, output) -> None:
    """Beh v samostatnom procese, aby zvuk neblokoval aplikáciu."""
    try:
        if request.get("demo"):
            from . import loopsim

            io = loopsim.demo_io(request["rate"], request["channels"], request["device"])
        else:
            from .engine import devices

            inputs = {d["key"]: d for d in devices.query_inputs()}
            outputs = {d["name"]: d for d in devices.query_outputs()}
            source, sink = inputs.get(request["device"]), outputs.get(request["output"])
            if source is None:
                raise RuntimeError("Vstupná karta nie je pripojená")
            if sink is None:
                raise RuntimeError("Zvolený výstup nie je pripojený")
            if source["sample_rate"] != sink["sample_rate"]:
                raise RuntimeError(
                    f"Vstup beží na {source['sample_rate']} Hz a výstup na {sink['sample_rate']} Hz. "
                    "Nastav rovnakú frekvenciu v ovládači karty."
                )
            request = {**request, "rate": source["sample_rate"]}

            def io(signal, channel):
                return play_record(source["index"], sink["index"], source["sample_rate"], signal, channel,
                                   source["channels"], sink["channels"])

        passes = measure(request, io, lambda step, total, text: output.put({"type": "progress", "step": step, "total": total, "text": text}))
        output.put({"type": "done", "passes": passes})
    except Exception as error:
        output.put({"type": "error", "message": str(error) or type(error).__name__})
