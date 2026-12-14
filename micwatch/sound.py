"""Voliteľné zvukové upozornenie na zvolený výstup.

Výstupy Focusritu sa vôbec neponúkajú: apka do štúdiového reťazca nič neposiela.
Zoznam aj prehratie bežia v samostatnom procese, aby bol zoznam vždy aktuálny.
"""

from __future__ import annotations

import multiprocessing as mp

from .engine import devices

BLOCKED = ("focusrite", "scarlett", "clarett", "saffire")


def allowed(name: str) -> bool:
    return not any(word in name.lower() for word in BLOCKED)


def _outputs() -> list[tuple[str, int, int]]:
    import sounddevice as sd

    apis = sd.query_hostapis()
    return [
        (d["name"], i, int(d["default_samplerate"]))
        for i, d in enumerate(sd.query_devices())
        if apis[d["hostapi"]]["name"] in devices.host_apis() and d["max_output_channels"] > 0 and allowed(d["name"])
    ]


def _list(pipe) -> None:
    try:
        pipe.send([name for name, _, _ in _outputs()])
    except Exception:
        pipe.send([])


def list_outputs() -> list[str]:
    context = mp.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_list, args=(sender,), daemon=True)
    process.start()
    sender.close()
    result = receiver.recv() if receiver.poll(10.0) else []
    process.join(1.0)
    return result


def _beep(name: str) -> None:
    import numpy as np
    import sounddevice as sd

    for output, index, rate in _outputs():
        if output == name:
            # dve krátke pípnutia, kratšie ako hranica „zvoní“, ak by ich zachytil mikrofón
            t = np.arange(int(rate * 0.12)) / rate
            tone = 0.3 * np.sin(2 * np.pi * 880 * t) * np.minimum(1, np.minimum(t, t[::-1]) * 200)
            signal = np.concatenate((tone, np.zeros(int(rate * 0.08)), tone)).astype("float32")
            sd.play(np.column_stack((signal, signal)), rate, device=index, blocking=True)
            return


def beep(name: str) -> None:
    if name and allowed(name):
        mp.get_context("spawn").Process(target=_beep, args=(name,), daemon=True).start()
