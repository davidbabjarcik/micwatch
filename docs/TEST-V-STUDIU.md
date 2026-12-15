# Test s Focusritom v štúdiu

Test nerob počas vysielania. Bude pri ňom pískať, praskať a bude sa odpájať.

## Pred testom

1. Pripoj obe karty a maj nainštalovaný ovládač Focusritu.
2. Vo Focusrite Control nastav vzorkovanie 48 kHz.
3. Vo Windows v nastaveniach súkromia povoľ desktopovým aplikáciám prístup k mikrofónu.
4. Zapíš si, odkiaľ ide signál do Focusritu: priamo z mikrofónu, z krabičky, za kompresorom alebo z pultu.

## Spustenie

Spusti MicWatch z odkazu na ploche. V Nastaveniach zaškrtni obe karty a vstupy s mikrofónmi, pomenuj ich, zaškrtni „Má byť živý“ a pri tichu stlač pri každom „Naučiť šum“.

Potom otvor PowerShell a zisti názvy kariet:

```powershell
cd E:\CLAUDE\micwatch; .venv\Scripts\python -m micwatch devices
```

Spusti desaťminútové nahrávanie oboch kariet (apka pri tom môže bežať):

```powershell
cd E:\CLAUDE\micwatch; .venv\Scripts\python -m micwatch record --device Focusrite --seconds 600
```

Ak sa karty vo výpise volajú inak, napíš namiesto `Focusrite` časť ich názvu. Nahrávanie skončíš skôr cez Ctrl+C.

## Čo robiť počas nahrávania

Ku každému kroku si zapíš čas z hodín.

| Krok | Čo spraviť | Čo má apka ukázať |
|---|---|---|
| 1 | 30 sekúnd úplné ticho | všade „Ticho“ alebo „V poriadku“ |
| 2 | do každého mikrofónu zvlášť 20 sekúnd hovor | „V poriadku“, na ostatných vstupoch nič |
| 3 | pohýb krabičkou a káblami | „Praská“ alebo „Výpadok“, ak je tam zlý kontakt |
| 4 | stíš mikrofón na pulte, odpoj jeho kábel na 5 sekúnd a zapoj späť | „Výpadok“ a po zapojení obnovenie |
| 5 | otvor mikrofón a reproduktor a pomaly pridávaj hlasitosť, kým nezazvoní, potom hneď uber | „Zvoní“, prípadne „Píska“ s frekvenciou |
| 6 | odpoj USB jednej karty na 10 sekúnd a zapoj späť | „Odpojené“, potom sa sama napojí |
| 7 | 3 minúty normálne hovorte, pustite hudbu a zvučky | žiadne hlásenia |

Pri kroku 5 nemaj na hlave slúchadlá a hlasitosť pridávaj po malých krokoch.

## Skúška slučky

Rob ju mimo vysielania. Postup a zapojenie sú v [návode](NAVOD.md#skúška-slučky). Pre štúdio Rádia 9:

1. Výstup kompresora presuň z mixu na vstup karty. Mix nechaj odpojený počas celého merania.
2. Spusti meranie „Celý reťazec“ na oboch kartách a zapíš, čo apka našla.
3. Odpoj kompresor a spusť meranie „Bez kompresora“: výstup krabičky rovno na vstup karty.
4. Spusti „Len kábel“: výstup karty káblom rovno na jej vstup. Toto meranie má vyjsť čisté, je to porovnanie.
5. Pri podozrení na zlý kontakt zopakuj meranie a pritom hýb krabičkou a káblami.

Pošli mi výsledky z jednotlivých meraní (obrazovka alebo zoznam nálezov), podľa nich doladím hranice.

## Po teste

Potrebné na doladenie:

- nahrávky z priečinka `E:\CLAUDE\micwatch\nahravky`,
- časy krokov,
- čo apka hlásila zle: kedy, na ktorom mikrofóne a čo sa v skutočnosti dialo,
- odkiaľ ide signál do Focusritu.

Nahrávky ostávajú v počítači a do repozitára sa neukladajú. Rozbor jednej nahrávky (vstupy 1 a 2 majú byť živé):

```powershell
cd E:\CLAUDE\micwatch; .venv\Scripts\python -m micwatch analyze nahravky\NAZOV.wav --live 1,2
```
