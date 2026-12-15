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


def query_outputs() -> list[dict]:
    """Všetky výstupy vrátane Focusritu: potrebné len pre skúšku slučky."""
    import sounddevice as sd

    apis = list(sd.query_hostapis())
    return [
        {
            "name": d["name"],
            "index": index,
            "channels": d["max_output_channels"],
            "sample_rate": int(d["default_samplerate"]),
        }
        for index, d in enumerate(sd.query_devices())
        if apis[d["hostapi"]]["name"] in host_apis() and d["max_output_channels"] > 0
    ]


def guess_output(input_key: str, outputs: list[str]) -> str:
    """Výstup tej istej karty: zhoduje sa text v zátvorke, napr. „(Focusrite USB Audio)“."""
    name, _, number = input_key.partition(" #")
    base = name[name.find("(") + 1 : name.rfind(")")] if "(" in name else name
    matches = [o for o in outputs if base and base.lower() in o.lower()]
    position = int(number) - 1 if number.isdigit() else 0
    return matches[position] if position < len(matches) else ""


def _scan(pipe) -> None:
    try:
        pipe.send(query_inputs())
    except Exception as error:  # chyba sa má dostať k rodičovi, nie zmiznúť s procesom
        pipe.send(str(error))
    finally:
        pipe.close()


def _scan_outputs(pipe) -> None:
    try:
        pipe.send(query_outputs())
    except Exception as error:
        pipe.send(str(error))
    finally:
        pipe.close()


def scan_outputs(timeout: float = 10.0) -> list[dict]:
    return scan(timeout, _scan_outputs)


def scan(timeout: float = 10.0, target=_scan) -> list[dict]:
    context = mp.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=target, args=(sender,), daemon=True)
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
