<div align="center">

<img src="assets/micwatch.png" alt="Logo MicWatch" width="128">

# MicWatch

Sledovanie a testovanie mikrofónov v nahrávacom štúdiu Rádia 9

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/radio9-dark.svg">
  <img src="docs/radio9-light.svg" alt="Rádio 9" width="180">
</picture>

</div>

Mikrofóny idú cez jeden alebo viac interfejsov Focusrite do počítača. MicWatch priebežne analyzuje každý vstup a upozorní na poruchu. Zvuk len počúva: do reťazca nezasahuje a na výstupy Focusritu nič neposiela.

![Hlavná obrazovka so štyrmi mikrofónmi](docs/screenshots/hlavna-obrazovka.png)

## Čo sleduje

| Hlásenie | Čo znamená |
|---|---|
| Zvoní a Píska | spätná väzba, s frekvenciou a pásmom 31-pásmového EQ |
| Výpadok | živý mikrofón stíchol alebo ide digitálne ticho |
| Praská | zlý kontakt v kábli, konektore alebo krabičke |
| Brum | 50 Hz zo siete a jeho harmonické |
| Vysoký tón | stále pískanie 14 až 22 kHz zo zdroja alebo kabeláže |
| Presluch | signál jedného vstupu počuť na inom vstupe tej istej karty |
| Clipping | prebudený vstup |
| Odpojené | karta zmizla z počítača, po pripojení sa napojí sama |

K tomu test mikrofónu s verdiktom, ring-out pri ladení zostavy, presety relácií, CSV log udalostí a voliteľné pípnutie na slúchadlá alebo reproduktor počítača.

## Snímky

### Test mikrofónu
![Test mikrofónu](docs/screenshots/test-mikrofonu.png)

### Ring-out
![Ring-out](docs/screenshots/ring-out.png)

### Udalosti
![Zoznam udalostí](docs/screenshots/udalosti.png)

### Nastavenia
![Nastavenia](docs/screenshots/nastavenia.png)

Snímky sú z demo režimu s umelým zvukom.

## Spustenie

Potrebný je Python 3.11 alebo novší. Inštalačné balíky zatiaľ nie sú, apka sa spúšťa zo zdrojového kódu.

Windows:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m micwatch
```

macOS a Linux (na týchto systémoch zatiaľ nevyskúšané):

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m micwatch
```

Na Linuxe potrebuje okno ešte balíky GTK alebo Qt podľa [návodu pywebview](https://pywebview.flowrl.com/guide/installation.html). Bez mikrofónov sa dá apka vyskúšať s prepínačom `--demo`.

## Návody

- [Ako apku používať](docs/NAVOD.md)
- [Test s Focusritom v štúdiu](docs/TEST-V-STUDIU.md)

## Vývoj

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

Detekcia je overená na umelých signáloch. S Focusritom v štúdiu ešte vyskúšaná nie je a prahy sa budú dolaďovať.

---

Made by DejvoLD © 2026
