# Makefile: a sima `make` a súgó, kötelező COUNT, csak main ág

2026-12-01. A felhasználó kérte a gyökér-Makefile átnézését, majd a talált pontok
javítását. Ugyanebben a körben a `native-app` ágat a mainbe olvasztottuk, és
mostantól csak a main ág él.

## Ág-összevonás

- A `main` a `native-app` őse volt (a main nem tartalmazott attól eltérő commitot), így
  **fast-forward** merge történt: a main = a korábbi `native-app` csúcsa (`db8e564`), majd
  erre jött ez a kör. A `native-app` és a már teljesen beolvasztott `design-refresh` távoli
  ág törölve; a helyi `native-app` is. **Új commitok mostantól közvetlenül a mainre mennek.**
- A munkapéldányban lévő, nem verziózott `web-design-guidelines` skill (`.claude/skills/…`
  és `skills-lock.json`) a felhasználó szerint nem kell: nem került commitba, a Kukába
  (`~/.Trash/butcher-hero-design-skill/`) mozgattuk, így szükség esetén visszaállítható.

## Makefile-változások

- **A sima `make` a súgót mutatja** (`.DEFAULT_GOAL := help`). Ez kifejezett felhasználói
  kérés, és **felülírja a 326/367-es „a sima make csak setup” szabályt**. A súgó csak
  `printf`/`awk` sorokból áll: gyűjtést, mentésszerkesztést vagy hook-telepítést nem futtat.
  A `make setup` kifejezett cél maradt, a `make test` továbbra is magában foglalja; a súgó
  alja emlékeztet rá klónozás után.
- **Kötelező COUNT az írási célokon.** A `COUNT ?= +1` alapérték megszűnt, így egy
  paraméter nélküli `make save-copies`, `make save-jar` vagy `make save-field` nem ír
  csendben +1-et, hanem a make a recept előtt megáll („Hiányzik: COUNT=…”). Ugyanígy a
  `save-field` a FIELD-et, a `save-section` a SECTION-t követeli (eddig a szkript adott
  hibát, most már a make is, érthetőbb üzenettel). Az őr `make -n` alatt is jelez.
- **`[ír]` jelölés** a súgóban minden mentést módosító célnál (save-field, save-copies,
  save-jar, save-revert). A `save-revert` paraméter nélkül a legutóbbi backupot állítja
  vissza — ez változatlan, de most a súgó kimondja, hogy írás.
- `save-field` leírása: „Szám-mező (egész vagy tört)” — a 369 óta tört mezőt is kezel.
- **A `vip.points` példa kikerült** a Makefile-ból és a `butcher-save-edit.py` súgójából és
  hibaüzeneteiből. A valódi mentésben a `vip` szekció csak két időbélyeget tartalmaz
  (`daily_chest_cooldown_timestamp`, `auto_farm_cooldown_timestamp`); a `points` a 368-as
  szintetikus tesztmentés feltételezése volt. Az új példa a valódi mentésben ellenőrzött
  (csak olvasva) statisztikai számláló: `crystals.geodes_opened_count` (akkor 20). A
  szintetikus tesztmentés `vip.points` mezője megmaradt, mert az tesztadat.
- A súgó „Változók” blokkja mind a nyolc változót mutatja (PORT, ITEM, COUNT, SECRET,
  FIELD, SECTION, DEPTH, BACKUP), az üreseknél „–”/alapérték felirattal.
- „lelk-számláló” → „lélekszámláló”.
- A változók megjegyzése a változó fölé került: a sor végi megjegyzés előtti szóközök a
  make-ben az érték részévé váltak (pl. `"+1          "`), ami a súgót széthúzta.

## Mellékfelismerés (nem javítva)

A `currency.balances` kulcsai maguk is pontot tartalmaznak (`soul.common`,
`crystal.geodes`, …), a `--set-field` viszont minden pontnál szint-határt lát. Ezek a
mezők tehát jelenleg a `save-field`-del nem érhetők el. Ha kell, külön körben kezelendő
(pl. leghosszabb egyező kulcs keresése).

## Ellenőrzés

- `make`, `make help`, valamint az összes cél `make -n` kimenete átnézve; az őrök
  hiányzó COUNT/FIELD/SECTION esetén megállnak, kitöltve a korábbival azonos parancs fut.
- `tests/test_local_app.py`: a `test_plain_make_still_only_sets_up_hooks…` helyett
  `test_plain_make_only_prints_help_never_starts_collection` (a sima make = `make help`,
  csak printf/awk, nincs butcher-hero.py/butcher-save-edit.py/hook), új
  `test_save_writers_require_explicit_count`. Teljes kapu a commit előtt.
- Konténerbe nem írtunk (csak a `--sections`/`--section` olvasás futott a példamezőhöz);
  gyűjtőt nem indítottunk és nem állítottunk le.
