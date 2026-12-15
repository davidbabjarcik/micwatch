# MicWatch: návod na používanie

MicWatch je robený pre nahrávacie štúdio Rádia 9. Mikrofóny len počúva a hlási problémy, do zvuku nezasahuje a nič neposiela na výstupy Focusritu.

## Spustenie

Na počítači v štúdiu sa spúšťa z odkazu **MicWatch** na ploche. To isté sa dá spraviť z PowerShellu.

Skúšobný režim bez mikrofónov (umelý zvuk):

```powershell
cd E:\CLAUDE\micwatch; .venv\Scripts\python -m micwatch --demo
```

Ostrá prevádzka:

```powershell
cd E:\CLAUDE\micwatch; .venv\Scripts\python -m micwatch
```

## Prvé spustenie v štúdiu

1. Pripoj obe zvukové karty a zapni fantómové napájanie tam, kde ho mikrofón potrebuje.
2. V **Nastaveniach** zaškrtni obe karty a pri každej vstupy, na ktorých je mikrofón.
3. Na hlavnej obrazovke klikni na názov kanála a prepíš ho, napríklad na „Moderátor 1“.
4. Pri mikrofónoch, ktoré sa práve používajú, zaškrtni **Má byť živý**. Bez toho sa ticho nehlási.
5. Nechaj v štúdiu ticho a pri každom mikrofóne stlač **Naučiť šum** (5 sekúnd).
6. Otestuj každý mikrofón a potom v Nastaveniach ulož preset.

## Pred každou reláciou

1. Spusti MicWatch. Vybrané karty a nastavenia si pamätá.
2. Skontroluj, že hore svieti „Všetko v poriadku“.
3. Pri každom mikrofóne stlač **Test mikrofónu**: 4 sekundy buď ticho, potom 8 sekúnd hovor normálnym hlasom.
4. Ak test nájde chybu, oprav ju a spusti test znova. Výsledok sa porovnáva s posledným úspešným testom.

## Stavy

| Stav | Význam | Čo spraviť |
|---|---|---|
| V poriadku | mikrofón je bez problémov | nie je potrebné nič robiť |
| Ticho | nič neprichádza a mikrofón nemusí byť živý | ak má ísť, zaškrtni „Má byť živý“ |
| Zvoní | tón sa začína držať | uber gain alebo stiahni uvedené pásmo na EQ |
| Píska | spätná väzba | hneď uber hlasitosť a stiahni uvedené pásmo |
| Výpadok | živý mikrofón stíchol | kábel, prijímač, batérie, gain |
| Praská | krátke ostré skoky v signáli | kábel a konektor |
| Brum | bručanie zo siete na 50 Hz | kábel a uzemnenie |
| Vysoký tón | stále pískanie 14 až 22 kHz, nemusí byť počuť | napájacie zdroje, prevodník, kabeláž |
| Presluch | počuť signál z iného vstupu tej istej karty | krabička, konektory, kábel |
| Clipping | vstup je prebudený | uber gain na zvukovej karte |
| Odpojené | karta zmizla z počítača | USB kábel, apka sa potom napojí sama |

Dlhý držaný tón (flauta, syntezátor) môže ukázať „Zvoní“, aj keď nejde o pískanie.

## Hľadanie porúch

- **Uvoľnený kontakt:** pohýb krabičkou a káblami a sleduj, či naskočí „Praská“ alebo „Výpadok“.
- **Presluch:** hovor vždy len do jedného mikrofónu a sleduj ostatné. Zistí sa medzi vstupmi tej istej karty.
- **Občasný výpadok:** zaškrtni „Má byť živý“, nauč šum a nechaj apku bežať. V Udalostiach ostane čas každého výpadku.
- **Čo apka nevidí:** apka počuje len to, čo príde na vstup Focusritu. Poruchu v slúchadlovom odposluchu, na CD prehrávači alebo na ceste za kartou nezachytí.

## Skúška slučky

Slúži na hľadanie porúch v reťazci mikrofón, krabička, kompresor. Apka pošle zo zvukovej karty skúšobný signál, ten prejde reťazcom a vráti sa na vstup karty. Porovná ho s pôvodným a nájde brum, vysoký tón, presluch, skreslenie, výpadky, praskanie a stratu výšok alebo hĺbok. Pri bežnom sledovaní apka na výstupy nič neposiela, tu to robí len na tvoj pokyn.

Zapojenie:

1. Výstup kompresora pripoj na vstup karty namiesto mixu. Mix a vysielanie tak signál nepočujú.
2. Odpoj slúchadlá a monitory od výstupov karty.
3. Výstup 1 karty ide do krabičky pre mikrofón 1, výstup 2 do krabičky pre mikrofón 2. Každý kanál sa vráti na vstup s rovnakým číslom.

Postup:

1. Otvor záložku **Slučka**, zaškrtni karty a skontroluj výstup pri každej. Apka ho uhádne podľa názvu karty.
2. Úroveň nechaj na -20 dBFS. Ak sa do krabičky hodí len mikrofónová úroveň, daj -40 alebo menej. Ak apka hlási clipping, úroveň zníž.
3. Do poľa „Popis merania“ napíš, čo meriaš, napríklad „Celý reťazec“. Popis sa uloží k výsledku.
4. Stlač **Spustiť skúšku**. Meranie jednej karty trvá asi 15 sekúnd na každý kanál. Počas merania sa sledovanie tej karty na chvíľu pozastaví.
5. Pri každom kanáli uvidíš „V poriadku“, „Vystraha“ alebo „Chyba“, nálezy s radou, čo skontrolovať, hlavné čísla a krivku odozvy.

Ako zistiť, kde je chyba: zopakuj meranie s kratším reťazcom a porovnaj.

| Meranie | Zapojenie | Čo to ukáže |
|---|---|---|
| Celý reťazec | karta, krabička, kompresor, karta | či chyba v reťazci vôbec je |
| Bez kompresora | karta, krabička, karta | chyba zmizla: robí ju kompresor |
| Len kábel | výstup karty rovno na jej vstup | chyba ostala aj tu: je v karte, napájaní alebo počítači |

Apka pri každom ďalšom meraní tej istej karty vypíše, čo sa zmenilo oproti minulému (hlasitosť, šum, presluch, skreslenie, odozva), aj s popisom minulého merania.

Čo meranie nepokryje: samotný mikrofón a jeho kábel, lebo signál sa do reťazca dostane až cez výstup karty. Pri meraní, ktoré mení kábel, hýb káblami a konektormi, aby sa ukázali zlé kontakty.

## Ďalšie funkcie

- **Ring-out:** pri ladení reproduktorov v miestnosti zbiera všetky frekvencie, ktoré zazvonili, aj s pásmom 31-pásmového EQ.
- **Udalosti:** zoznam toho, čo sa stalo. To isté sa ukladá do CSV, jeden súbor na deň. Otvoríš ho tlačidlom „Otvoriť priečinok s logmi“.
- **Presety:** názvy kanálov, „má byť živý“, naučený šum a prahy. Ulož si jeden pre každý typ relácie.
- **Zvukové upozornenie:** predvolene vypnuté. V Nastaveniach ho zapni a vyber slúchadlá alebo reproduktor počítača.
- **Prahy:** meň ich len vtedy, keď apka hlási niečo zbytočne alebo naopak nehlási. „Obnoviť predvolené prahy“ vráti pôvodné hodnoty.

## Keď niečo nefunguje

- **Karta nie je v zozname:** skontroluj USB a ovládač Focusritu, potom stlač „Obnoviť zoznam zariadení“.
- **Vstup stále ukazuje „bez signálu“:** pozri v nastaveniach systému, či má počítač povolený prístup k mikrofónu pre desktopové aplikácie.
- **Falošné „Zvoní“:** zapíš si čas a frekvenciu, pomôže to pri ladení prahov.
