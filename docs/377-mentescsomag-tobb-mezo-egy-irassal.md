# Mentéscsomag: több mező egy írással (`make save-batch`)

2026-12-01. User-kérés: néhány, rendszeresen futtatott `save-field` parancsot (napi mitikus
képesség-procok nullázása) egyetlen make parancs alá, később bővíthetően.

## Megoldás

- **Csomagfájl:** `save-batches/<név>.txt`. Soronként `útvonal érték`, vagy az app
  Mentésfájából kimásolt teljes `make -C … save-field FIELD=… COUNT=…` sor (idézőjelekkel
  együtt is). `#` után megjegyzés. Ugyanaz a mező kétszer: hiba.
- **Első csomag:** `save-batches/napi-procok.txt` — a user öt sora
  (`daily_procs.counts.{helmet_universal_mythical,shield_universal_mythical,
  weapon_smash_mythic,weapon_cut_mythic,weapon_pierce_mythic}_ability_1` → 0).
- **Futtatás:** `make save-batch` (alap: `BATCH=napi-procok`), más csomag:
  `make save-batch BATCH=<név>`. Próba írás nélkül (a játék futhat közben):
  `make save-batch DRY=1` — kiírja a régi → új értékeket. A súgó listázza a meglévő csomagokat.
- **Egy írás:** `--batch` (`butcher-save-edit.py`) az összes mezőt egy lépésben módosítja
  (`apply_field_edits`): mezőnként újraolvas (egy kódolásváltás eltolhatja a későbbi
  pozíciókat), a végén egyszer számol hash-t, típus- és értékellenőrzést végez, majd egy
  backup és egy írás + PlayerPrefs-összehangolás következik. Öt külön `save-field` helyett
  így nincs öt backup és öt írás, és **ha bármelyik sor hibás, semmi nem íródik**.
- Ugyanazok a sínek, mint a `save-field`-nél: játék nem futhat (élesben), érvényes hash,
  backup, kockázatos mezőre figyelmeztetés, a fa útvonalai (374/375).

## Ellenőrzés

- Valódi mentésen próba (`make save-batch DRY=1`): mind az öt mező megvan, egész típusú;
  aktuális értékek 420, 417, 143, 1216, 3316 → 0. Írás nem történt.
- Új tesztek: `BatchEditTests` (4: mindkét sorformátum, megjegyzés, idézőjel; hibás sorok,
  ismétlődés, üres csomag; egy írásban több mező kódolásváltással, tört mező tört marad,
  érintetlen mezők változatlanok; bármely hibás tétel → kivétel kimenet előtt), Makefile-teszt
  a cél alakjára és a `DRY=1` / `BATCH=` változókra.

## Kiegészítés: Crystal Jar a csomagban

User kérésére a csomag 6. sora: `player.items.crystal_jar.ability_counters.
accessory_crystal_jar_ability_1  2000` — ez pontosan a `make save-jar COUNT=2000` mezője
(ellenőrizve: a `find_jar_counter` és a fa-útvonal ugyanarra a bájttartományra mutat).
Próba (`DRY=1`) a valódi mentésen: 6 mező, a Jar 0 → 2000; írás nem történt.
