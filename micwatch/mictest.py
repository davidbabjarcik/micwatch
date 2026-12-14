"""Test mikrofónu: chvíľu ticho, potom reč, na konci verdikt."""

from __future__ import annotations

import numpy as np

from .config import Thresholds


class MicTest:
    def __init__(self, thresholds: Thresholds, reference: dict | None = None):
        self.t = thresholds
        self.reference = reference
        self.elapsed = 0.0
        self.noise: list[float] = []
        self.speech: list[float] = []
        self.peak = -200.0
        self.clipped = False
        self.crackles = 0
        self.hum = False
        self.result: dict | None = None

    @property
    def phase(self) -> str:
        if self.result:
            return "done"
        return "silence" if self.elapsed < self.t.test_silence_seconds else "speech"

    @property
    def remaining(self) -> float:
        total = self.t.test_silence_seconds + self.t.test_speech_seconds
        end = self.t.test_silence_seconds if self.phase == "silence" else total
        return max(0.0, end - self.elapsed)

    def add(self, seconds: float, rms_db: float, peak_db: float, clipped: bool, crackles: int, hum: bool) -> None:
        if self.result:
            return
        silence = self.phase == "silence"
        # prvé dve desatiny vynechávame, ešte môže doznievať reč
        if silence and self.elapsed >= 0.2:
            self.noise.append(rms_db)
            self.hum = self.hum or hum
        elif not silence:
            self.speech.append(rms_db)
        self.peak = max(self.peak, peak_db)
        self.clipped = self.clipped or clipped
        self.crackles += crackles
        self.elapsed += seconds
        if self.elapsed >= self.t.test_silence_seconds + self.t.test_speech_seconds - 1e-6:
            self.result = self._evaluate()

    def _evaluate(self) -> dict:
        noise = float(np.median(self.noise)) if self.noise else -200.0
        speech = float(np.percentile(self.speech, 90)) if self.speech else -200.0
        problems = []
        if self.peak < self.t.silence_dbfs:
            problems.append("Z mikrofónu nejde signál. Skontroluj kábel, gain a fantómové napájanie.")
        else:
            if speech < self.t.test_min_speech_dbfs:
                problems.append("Reč je príliš tichá. Pridaj gain alebo hovor bližšie.")
            elif speech - noise < self.t.test_min_snr_db:
                problems.append("Malý odstup reči od šumu.")
            if noise > self.t.test_max_noise_dbfs:
                problems.append("V tichu je veľa šumu.")
            if self.clipped:
                problems.append("Vstup sa prebudil (clipping). Uber gain na karte.")
            if self.crackles:
                problems.append(f"Praskanie ({self.crackles}×). Skontroluj kábel a konektor.")
            if self.hum:
                problems.append("Brum zo siete. Skontroluj kábel a zem.")
            if self.reference:
                tolerance = self.t.test_reference_tolerance_db
                if noise - self.reference["noise"] > tolerance:
                    problems.append(f"Šum je o {noise - self.reference['noise']:.0f} dB vyšší ako pri poslednom dobrom teste.")
                difference = speech - self.reference["speech"]
                if abs(difference) > tolerance:
                    word = "hlasnejší" if difference > 0 else "tichší"
                    problems.append(f"Signál je o {abs(difference):.0f} dB {word} ako pri poslednom dobrom teste.")
        return {
            "ok": not problems,
            "noise": round(noise, 1),
            "speech": round(speech, 1),
            "peak": round(self.peak, 1),
            "problems": problems,
        }
