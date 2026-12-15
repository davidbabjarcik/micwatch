<div align="center">

<img src="assets/micwatch.png" alt="Logo MicWatch" width="128">

# MicWatch

Sledovanie a testovanie mikrofónov v nahrávacom štúdiu Rádia 9

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/radio9-dark.svg">
  <img src="docs/radio9-light.svg" alt="Rádio 9" width="180">
</picture>

</div>

Mikrofóny idú cez jeden alebo viac interfejsov Focusrite do počítača. MicWatch priebežne analyzuje každý vstup a upozorní na poruchu. Pri bežnom sledovaní zvuk len počúva: do reťazca nezasahuje a na výstupy Focusritu nič neposiela. Výnimkou je skúška slučky, ktorú spúšťaš sám.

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

Skúška slučky pošle zo zvukovej karty skúšobný signál cez krabičku a kompresor späť na vstup a nájde brum, vysoký tón, presluch, skreslenie, výpadky, praskanie a stratu výšok. Opakovaním s kratším reťazcom sa ukáže, ktorý článok robí chybu.

K tomu test mikrofónu s verdiktom, ring-out pri ladení zostavy, presety relácií, CSV log udalostí a voliteľné pípnutie na slúchadlá alebo reproduktor počítača.

## Snímky

### Test mikrofónu
![Test mikrofónu](docs/screenshots/test-mikrofonu.png)

### Ring-out
![Ring-out](docs/screenshots/ring-out.png)

### Skúška slučky
![Skúška slučky](docs/screenshots/slucka.png)

### Udalosti
![Zoznam udalostí](docs/screenshots/udalosti.png)

### Nastavenia
![Nastavenia](docs/screenshots/nastavenia.png)

Snímky sú z demo režimu s umelým zvukom a umelým reťazcom s chybami.

## Inštalácia

Hotové balíky sú vo [vydaniach](https://github.com/davidbabjarcik/micwatch/releases). Python netreba.

| Systém | Súbor | Postup |
|---|---|---|
| Windows 10 a 11 | `MicWatch-windows.zip` | rozbaliť celý priečinok a spustiť `MicWatch.exe` |
| macOS na Apple Silicon (M1 a novšie) | `MicWatch-macos-arm64.zip` | rozbaliť, presunúť `MicWatch.app` do Aplikácií a otvoriť |
| macOS s procesorom Intel | `MicWatch-macos-intel.zip` | rozbaliť, presunúť `MicWatch.app` do Aplikácií a otvoriť |

Balíky nie sú podpísané certifikátom, preto systém pri prvom spustení varuje:

- **Windows:** v okne SmartScreen zvoliť „Ďalšie informácie“ a potom „Napriek tomu spustiť“.
- **macOS:** po prvom pokuse o otvorenie ísť do Systémové nastavenia, Súkromie a bezpečnosť, a zvoliť „Napriek tomu otvoriť“. Potom povoliť prístup k mikrofónu.

Mac balík prešiel len automatickou skúškou bez zvukovej karty, na skutočnom Macu vyskúšaný nie je.

## Spustenie zo zdrojového kódu

Potrebný je Python 3.11 alebo novší.

Windows:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m micwatch
```

macOS a Linux (na Linuxe nevyskúšané):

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
.venv\Scripts\pyinstaller packaging/micwatch.spec
```

Posledný príkaz zostaví balík pre systém, na ktorom beží. Oba balíky naraz zostaví akcia „Balíky“ na GitHube.

Detekcia je overená na umelých signáloch. S Focusritom v štúdiu ešte vyskúšaná nie je a prahy sa budú dolaďovať.

---

Made by DejvoLD © 2026
