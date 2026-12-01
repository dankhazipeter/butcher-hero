# Butcher Hero Autoplayer

Helyi macOS app, amely a Macen futó Butcher Hero (iPad-verzió) jutalmait gyűjti, és
statisztikát mutat róluk. **A gyűjtő kizárólag ez az app** (`Sources/ButcherHeroApp`); a
régi parancssoros gyűjtő, a felügyelő és a http://127.0.0.1:8765 webes dashboard 2026-12-01
óta (375) nincs a repóban.

```sh
make app      # = scripts/build-app.sh: fordít, aláír, telepít: ~/Applications/Butcher Hero Autoplayer.app
make          # minden parancs listája (súgó)
```

Telepítés után az appot újra kell indítani, hogy az új verzió töltődjön be. A gyűjtés a
kapcsolóval indul/áll; az app megjegyzi, és indításkor folytatja.

## Mit csinál

- **Free-jutalmak:** másodpercenként figyeli a bal oldali event alatti FREE kártyát, átveszi,
  és csak akkor könyveli, ha két friss játékképen eltűnt. Nyolc típus (Health, Health Regen,
  Pierce/Cut/Smash Damage, Pierce/Cut/Smash Defense) összeggel. A FREE feladatokhoz a
  játékbeli **No Ads** vásárlás kell (a karbantartó tapasztalata szerint).
- **Kristályok (geode):** a kék kristályikon piros pöttyére megnyitja az inventoryt → x1 →
  feltörés → Continue → bezárás. Minden kinyitott kristályt naplóz (ritkaság, szín, szint, stat).
- **Eseményzárás:** a lejárt Diamond League ajánlatot (NO, THANKS) és összesítőt (CONTINUE)
  zárja be; áras ajánlatra soha nem kattint.
- **Háttérkattintás:** a valódi egér nem mozdul, a játékablak takarva is lehet
  (`Sources/ButcherHeroApp/BackgroundInput.swift`).
- **Oldalak:** Áttekintés, Napló, Kristályok, **Mentésfa** (a játék mentése kinyitható fában,
  mezőnként kész módosító paranccsal), Diagnosztika.

Engedélyek (egyszer): Kisegítő lehetőségek + Képernyőfelvétel; a Mentésfához Teljes
lemezhozzáférés kellhet. Adatok: `~/Library/Application Support/Butcher Hero/`
(`free-rewards/`, `crystal-rewards/`, `event-dismissals/`; bizonyítékképek 1 napig).

## Mentés-eszközök (Terminál)

A `scripts/butcher-save-edit.py` olvassa és — kifejezett paranccsal — módosítja a játék
mentését (hash-újraszámolás, automatikus backup, visszavonás). A Makefile-on át:

```sh
make save-tree SECTION=player.items.crystal_jar          # fa, minden mélység, színesen
make save-field FIELD=player.items.gem_ring.copies COUNT=+1   # bármely szám-mező
make save-batch DRY=1                                    # csomag próba (save-batches/napi-procok.txt)
make save-batch                                          # csomag: több mező egy írással
make save-diff                                           # mi változott a backuphoz képest
make save-revert                                         # visszavonás a legutóbbi backupból
```

A játéknak zárva kell lennie, a Terminálnak Teljes lemezhozzáférés kell. A pontos
parancsot az app Mentésfa oldala mezőnként kiírja. Háttér: [361–374](docs/README.md).

## Offline eszközök az app naplóihoz

`swift build -c release --product ButcherHeroAutomation`, majd
`.build/release/ButcherHeroAutomation` (alapból az app naplómappáját használja):
`reconcile` („?” jutalmak utólagos javítása mentett képekből, [353](docs/353-lila-padlo-633-591-szamolvasas.md)),
`stats`, `crystal-results`, `inspect`/`inspect-crystal`/`inspect-event` (egy képen).
Ezek nem rögzítenek képet és nem kattintanak.

## Fejlesztés és tesztek

```sh
make setup    # klónozás után egyszer: commit/push előtti tesztkapu
make test     # teljes offline teszt (macOS 14+, Swift 5.9+, Python 3.10+, Tesseract 5 + eng)
```

A kapu lefordítja az appot és az offline eszközt, futtatja a képi regressziós korpuszt
([`tests/reward-reading-corpus.json`](tests/reward-reading-corpus.json)), a kristály- és
eseményteszteket, valamint a mentésszerkesztő és a Makefile tesztjeit. Ugyanez fut
minden pushra és PR-ra GitHubon (`Reward tests (macOS)`). [Közreműködés](CONTRIBUTING.md).

## Verziókezelés

GitHub: [dankhazipeter/butcher-hero](https://github.com/dankhazipeter/butcher-hero),
egyetlen ág: `main`. Minden lezárt kör után commit és `git push origin main`.

## Tudásbázis

- [Aktív projektutasítások](AGENTS.md)
- [Tudásbázis (docs)](docs/README.md)
- A régi játékbot (`ButcherHeroBot`) kódja és jegyzetei történetiek, nem aktívak.
