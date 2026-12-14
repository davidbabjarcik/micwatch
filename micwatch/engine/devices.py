"""Zoznam vstupných zariadení.

PortAudio si zariadenia prečíta len pri štarte, preto sa nový zoznam získava
v samostatnom krátkom procese. Bežiace streamy tým nič neruší.
"""

from __future__ import annotations

import multiprocessing as mp
import sys

# Každé zariadenie sa berie len z jedného rozhrania, inak by bolo v zozname viackrát.
HOST_APIS = {"win32": ("Windows WASAPI",), "darwin": ("Core Audio",)}
LINUX_HOST_APIS = ("ALSA", "JACK Audio Connection Kit")


def host_apis() -> tuple[str, ...]:
    return HOST_APIS.get(sys.platform, LINUX_HOST_APIS)


def make_inputs(devices: list[dict], apis: list[dict], wanted: tuple[str, ...]) -> list[dict]:
    """Zoznam vstupov s kľúčom, ktorý prežije odpojenie a pripojenie."""
    seen: dict[str, int] = {}
    result = []
    for index, device in enumerate(devices):
        api = apis[device["hostapi"]]["name"]
        if api not in wanted or device["max_input_channels"] < 1:
            continue
        name = device["name"]
        if api == "ALSA":
            name = name.split(" (hw:")[0]  # číslo karty sa po pripojení môže zmeniť
        seen[name] = seen.get(name, 0) + 1
        key = name if seen[name] == 1 else f"{name} #{seen[name]}"
        result.append(
            {
                "key": key,
                "name": device["name"],
                "index": index,
                "channels": device["max_input_channels"],
                "sample_rate": int(device["default_samplerate"]),
            }
        )
    return result


def query_inputs() -> list[dict]:
    import sounddevice as sd

    return make_inputs(list(sd.query_devices()), list(sd.query_hostapis()), host_apis())


def _scan(pipe) -> None:
    try:
        pipe.send(query_inputs())
    except Exception as error:  # chyba sa má dostať k rodičovi, nie zmiznúť s procesom
        pipe.send(str(error))
    finally:
        pipe.close()


def scan(timeout: float = 10.0) -> list[dict]:
    context = mp.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_scan, args=(sender,), daemon=True)
    process.start()
    sender.close()
    try:
        if not receiver.poll(timeout):
            raise RuntimeError("Zoznam zvukových zariadení neodpovedá")
        result = receiver.recv()
    finally:
        process.join(1.0)
        if process.is_alive():
            process.terminate()
    if isinstance(result, str):
        raise RuntimeError(result)
    return result
