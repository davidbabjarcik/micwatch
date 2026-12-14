"""Vstupný bod zabalenej aplikácie."""

import multiprocessing

from micwatch.__main__ import main

if __name__ == "__main__":
    # musí byť prvé: procesy zariadení spúšťajú ten istý súbor
    multiprocessing.freeze_support()
    raise SystemExit(main())
