# Mentésfa: automatikus frissítés és állapot-összevetés

2026-12-01. User-kérés: (1) a Mentésfa frissüljön magától; (2) legyen „Állapot mentése”
gomb, utána a játékban történik valami, és egy összevetés az egész fában csak azokat a
mezőket mutassa, amelyek az állapot mentése óta módosultak.

## Megfigyelés

A játék nagyon sűrűn írja a `game_data.bin`-t: a fájl ellenőrzéskor 4 másodperce módosult.
A Mentésfa így pár másodperces késéssel követni tudja a játékot (csak olvasva).

## Automatikus frissítés

- „Automatikus frissítés” kapcsoló (alapból be, megjegyzi). Csak amíg a Mentésfa oldal
  látszik: 2 másodpercenként a fájl módosítási idejét nézi; ha változott és legalább 0,7 s
  régi (a játék befejezte az írást), háttérszálon újraolvas.
- Ha egy automatikus olvasás félig írt fájlt talál, a régi fa marad, és a következő
  ütemben újrapróbál (nem villan hibaüzenet). Kézi Újraolvasásnál a hiba látszik.
- Kinyitott csoportok és a kijelölés frissítéskor megmaradnak (útvonal az azonosító).
- A gyűjtőhöz nem kapcsolódik; az oldal elhagyásakor a figyelés leáll.

## Állapot mentése és Változások nézet

- **Állapot mentése:** friss beolvasás után megjegyzi minden levélmező értékét (memóriában;
  app-újraindításkor elvész). Utána a gomb neve „Új állapot” (új alap), mellette
  „Teljes fa / Változások (n)” váltó és „Állapot törlése”.
- **Változások nézet:** csak a módosult, új és eltűnt mezők, a hozzájuk vezető csoportokkal,
  mind kinyitva. Soronként: régi érték áthúzva → új érték, számoknál különbség „(+12)”;
  új mezőnél „új” jelölés; eltűnt mezők külön szakaszban a régi értékkel. A keresés a
  változásokon belül szűr. Az automatikus frissítéssel a lista élőben bővül, ahogy a játék ment.
- A jobb panel a kijelölt változott mezőnél az állapotmentéskori értéket is mutatja, és
  ugyanúgy kiadja a módosító parancsot.
- Súgó kiegészítve.

## Ellenőrzés

- Az összevetés logikáját egy próbaszkript a valódi mentésen vs. a játék saját
  `game_data_backup.bin`-jén futtatta: Swift 58 módosult + 90 új mező — pontosan ugyanaz,
  mint a Python `Save.diff` (58 „változott”, 90 „csak_új”).
- App telepítve, rövid újraindítás 19:59:59Z → `watcher_resumed` 20:00:15Z → első igazolt
  átvétel 20:00:24Z. A felületet a user nézi meg először.
