# Csak az app a gyűjtő; a régi rendszer törölve; Mentésfa az appban

2026-12-01. A felhasználó a Butcher Hero Autoplayer appot használja („nagyon jól működik”), a
régi, `make start`-tal indított rendszerre nincs szüksége: „takaríts ki mindent, ami azzal
kapcsolatos”. Ugyanakkor a `make save-tree` kimenete a `player` szekcióra is túl hosszú
volt a Terminálban, ezért az appba kért egy oldalt, ahol a mentés kinyitható/becsukható, és
súgó mutatja, milyen paranccsal módosítható egy érték.

## Törölt régi rendszer

- Indító: `scripts/butcher-hero.py`, `make start/stop/status/install-cli`, a `PORT` változó,
  a `~/.local/bin/butcher-hero` symlink (a 326-ban mi hoztuk létre; a cél már nem létezett).
- Felügyelő és szkriptek: `scripts/supervise-free-rewards.py`, `start-free-rewards.sh`,
  `stop-free-rewards.sh`, `start-reward-dashboard.sh`.
- Webes dashboard: a teljes `dashboard/` mappa (Python-szerver, JS, nyelvi fájlok, ikonok,
  CountUp), a hozzá tartozó Python- és Node-tesztek, a CI Node-telepítése.
- A `ButcherHeroAutomation` gyűjtő része: `watch-free`, `probe-background-free`, `game-status`,
  `snapshot`, a képrögzítés/egérkezelés/állapotírás, `GameStatus.swift`,
  `WindowInputGeometry.swift`, valamint a csak a háttérpróbát szolgáló
  `RewardBackgroundProbeGate` és tesztjei; a `scripts/probe-geode-click.swift` kísérlet.
- Az app „régi parancssoros gyűjtő fut” figyelmeztetése és folyamatkeresése.
- Nem futott a régi rendszerből semmi (nincs 8765-ös figyelő, nincs régi folyamat).

**Megmaradt:** a `ButcherHeroAutomation` mint **offline** eszköz (`reconcile`, `stats`,
`crystal-results`, `inspect`, `inspect-crystal`, `inspect-event`, `badge-signature`). Ezek
nem rögzítenek képet és nem kattintanak; az alapmappájuk mostantól az app naplómappája
(`~/Library/Application Support/Butcher Hero/…`), így a 353-as „?”-javítás `--root` nélkül is
az app adatain fut. Élőben ellenőrizve: `stats` 350 igazolt átvételt látott ma,
`reconcile --dry-run --current-run` hiba nélkül futott.

**A repó `data/` mappája** (a régi gyűjtő naplói és bizonyítékképei, 16 GB) a felhasználó
külön, kifejezett jóváhagyása után („Igen, töröld”) véglegesen törölve; nem volt gitben, és
semmi nem használta. Az app adatai (`~/Library/Application Support/Butcher Hero/`) érintetlenek. A régi harci bot (`ButcherHeroBot`)
forrása és a `docs/runs/` felvételek történetiek, nem ehhez a rendszerhez tartoznak.

Új Makefile-cél: `make app` (= `scripts/build-app.sh`). A tesztkapu (`check-rewards.sh`)
mostantól lefordítja az appot és az offline eszközt is, így egy törött app-build is megállítja
a commitot.

## Mentésfa az appban

Új oldal az oldalsávban: **Mentésfa** (`Sources/ButcherHeroApp/SaveTreeView.swift`).

- Saját, csak olvasó MessagePack-olvasó (Swift), a `game_data.bin` gyökér-map `data` mezője
  alatti 32 szekciót fává alakítja. Háttérszálon, csak az oldal megnyitásakor és az
  Újraolvasás gombra olvas; a gyűjtőhöz nem kapcsolódik, a mentést soha nem írja.
- Kinyitás/becsukás soronként (nyíl vagy dupla kattintás), „Mind ki” / „Mind be”, keresés
  kulcsra, útvonalra vagy értékre (a találatok és szüleik látszanak). Tömbelemek `[i]`
  indexszel és tárgynévvel; értékek színezve (szám narancs, szöveg zöld, igaz/hamis lila).
- Kijelölt mezőnél a jobb panel: útvonal, érték, és szám esetén „Új érték” mező
  (N / +N / -N, tört csak tört mezőn — a panel jelzi, ha a szkript elutasítaná), majd kész,
  másolható parancsok: `make -C '<repó>' save-field FIELD=… COUNT=…`, tárgyak `copies`
  mezőjénél a rövidebb `save-copies ITEM=…`, valamint `save-diff` és `save-revert`.
  Kockázatos mezőnél (VIP-mező, időbélyeg/verzió-szerű nevek) figyelmeztet, a Python-eszköz
  `RISKY_FIELDS`/heurisztikájával azonos szöveggel. Szöveg/igaz-hamis mezőnél jelzi, hogy
  csak szám írható. Súgó gomb: lépésről lépésre (játék bezárása, Teljes lemezhozzáférés,
  ellenőrzés, visszavonás, a játék saját mentése).
- A repó útját a `build-app.sh` írja az Info.plistbe (`ButcherHeroRepository`), ebből lesz a
  `make -C …` rész; hiányában `<projektmappa>` helyőrző áll ott.
- Olvasási hiba esetén (pl. hiányzó engedély) a Teljes lemezhozzáférés helyét írja ki.

## A --set-field a fa útvonalain

Hogy az app bármely szám-mezőhöz pontos parancsot adhasson, a `--set-field` (és a
`make save-field`) mostantól ugyanazt az útvonalat fogadja, mint a fa (374):
tárgykulcs (`player.items.gem_ring.copies`), index (`crystals.slots.0.…` vagy `[0]`),
pontot tartalmazó kulcs (`currency.balances.soul.common`). A `find_field_path` a
`resolve_node_pos`-ra épül (a pozíciókat a feloldás közben viszi); a nem szám célt írás előtt
elutasítja. A Makefile a `FIELD`-et idézve adja át (egyes kulcsokban `|` van).

## Ellenőrzés

- A Swift-olvasót egy próbaszkript a valódi mentésen a Python-eszközzel vetette össze:
  12 783 csomópont, 10 711 levélútvonal, mindegyik ugyanarra az értékre oldódott fel
  (0 eltérés).
- Új tesztek: `TreePathSetFieldTests` (4: tárgykulcs/index/[i] ugyanazt a mezőt írja,
  beágyazott számláló és pontos kulcs kódolásváltással, tört mező tört marad, nem szám
  elutasítva), `tests/test_makefile.py` (a régi `test_local_app.py` helyett: sima make =
  súgó, régi célok és fájlok nincsenek, kötelező COUNT, idézett útvonalak). Teljes kapu
  a commit előtt.
- Az app új verziója a telepítés után rövid újraindítással töltődik be (a gyűjtés
  automatikusan folytatódik); az élő ellenőrzés eredménye lent.

Élő betöltés: `make app` után az app szabályos kilépés + újranyitás (új PID); a gyűjtés
magától folytatódott, 18:55:04Z kattintás → 18:55:06Z `claim_confirmed_ui` az újraindítás
után. A Mentésfa oldal megjelenését és a játék konténerének olvasási engedélyét a
felhasználó nézi meg először (az app képernyőjét nem rögzítettük).

Tesztkapu-lelet: a `testCurrentRunReconcilePreservesHistoryAndExistingCorrections` a
`reconcile`-t `--root` nélkül, a régi munkakönyvtár-relatív alapmappára számítva hívta. Az új
alapmappával (az app naplója) a kapu elbukott — és az éles naplón futott le. Ellenőrizve: nem
írt bele (az utolsó `reward_corrected` 15:44:15Z, a 372-es körből; a mostani futásban nem volt
javítható tétel). Javítás: a teszt kifejezetten a saját ideiglenes mappáját adja `--root`-tal;
az elvárások nem változtak. A `stats`-teszt eleve `--log`-ot ad és csak olvas.

## Javítás: a sorokra kattintás ritkán jelölt ki (2026-12-01, user-jelzés)

User: a Mentésfában „20-ból egyszer” sikerült egy sorra kattintva kijelölni és a jobb oldali
súgót megnyitni. Ok: a sorokon `onTapGesture(count: 2)` (dupla kattintásra nyitás) és teljes
soros `contentShape` ült; macOS-en a dupla kattintás-felismerő elnyeli a sima kattintásokat,
így a `List` natív kijelölése csak néha kapta meg őket. Javítás: a sorokról minden
tap-felismerő lekerült; a nyitó nyíl külön, csak a saját 14 pontját kezelő sima `Button`; a
dupla kattintás (és Return) a `List` saját elsődleges műveletén
(`contextMenu(forSelectionType:primaryAction:)`) nyit/csuk, ami a kijelölést nem zavarja;
új billentyűk: → kinyit, ← becsuk (becsukott elemnél a szülőre lép). Telepítve, az app
újraindítva. A gyűjtés kapcsolója ekkor már ki volt kapcsolva (`watcher_stopped`
19:44:49Z, a telepítés előtt; csak kézi kapcsolás állítja) — visszakapcsolásáról a user dönt.
