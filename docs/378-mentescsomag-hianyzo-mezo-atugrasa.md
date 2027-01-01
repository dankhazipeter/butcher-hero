# Mentéscsomag: nem létező mező átugrása

2026-12-02. A felhasználó élesben futtatta a 377-es `make save-batch`-et (napi-procok), és az
elbukott:

```
HIBA: semmi nem íródott: nincs 'weapon_pierce_mythic_ability_1' a(z) daily_procs.counts alatt
```

A `daily_procs.counts` csak azokat a számlálókat tartalmazza, amelyeket a játék éppen tárol;
a pierce-fegyver számlálója ekkor hiányzott (a 377-es próbafuttatáskor még megvolt, 3316-tal).
Kérés: „ha egy érték nem létezik, azt ugorjuk át és ne legyen hiba. Akkor ahhoz nem kell
nyúlni!”

## Változás (`scripts/butcher-save-edit.py`)

- Új `MissingPath` kivétel (a `ValueError` alosztálya). A `resolve_node_pos` ezt dobja, ha
  egy map-kulcs (a mező vagy bármelyik szülője), egy tárgykulcs vagy egy tömbindex nem
  létezik. A „skalár nem bontható tovább” hiba marad sima `ValueError`, mert az elírt vagy
  rossz útvonalat jelez, nem hiányzó számlálót.
- `apply_field_edits(buf, edits, skipped=None)`: ha a `skipped` lista meg van adva, a
  hiányzó mezőt beleírja (útvonal, ok), és a mezőhöz nem nyúl. A többi mező ugyanúgy egy
  írással, egy backuppal módosul. `skipped` nélkül (más hívók) a hiány továbbra is hiba.
- `--batch` kimenete: `Csomag: … — 5 mező, 1 átugorva`, majd mezőnként `régi -> új`, és a
  hiányzóknál `átugorva — nincs '…' a(z) … alatt`.
- Más hiba (nem szám mező, tört érték egész mezőn, érvénytelen érték) továbbra is az egész
  csomagot megállítja, semmi nem íródik.
- Ha egyik mező sem változna (minden hiányzik, vagy már a célértéken áll), a parancs ezt
  kiírja, és nem ír és nem készít backupot.
- A `make save-field` (egyetlen mező) viselkedése nem változott: ott a nem létező mező hiba.

## Ellenőrzés

- Új teszt (`test_missing_fields_are_skipped_and_left_alone`): hiányzó kulcs, hiányzó
  szekció, ismeretlen tárgykulcs és indexhatár mind átugorva, a létező mező íródik, a
  mentés érvényes, más mező érintetlen. `skipped` nélkül `MissingPath`. Nem szám cél és
  rossz típusú érték a csomagban is hiba.
- Élő próba (`make save-batch DRY=1`, csak olvasás): 5 mező íródna (4 napi proc → 0,
  Jar 0 → 2000), `weapon_pierce_mythic_ability_1` átugorva. A mentésbe nem írtunk.

## Bővítés: gemek (2026-12-02, user-kérés)

A napi-procok csomag új sora: `player.gems +4000` (= `make save-field FIELD=player.gems
COUNT=+4000`). A mező tört (float, 5405.0 a próbakor); a `+4000` relatív, ezért a csomag
**minden futáskor** 4000-rel növeli. Próba: 5405.0 → 9405.0; a többi hat mező már a
célértéken állt (a user közben lefuttatta a csomagot; a pierce-számláló ekkor már létezett,
0-val).

## Bővítés: mitikus fegyverek példányszáma (2026-12-22, user-kérés)

Három új sor a napi-procok csomagban: `player.items.mythic_axe.copies`,
`player.items.mythic_hammer.copies` és `player.items.mythic_knife.copies`, mind `0`
(= `make save-field FIELD=player.items.<tárgy>.copies COUNT=0`). Próba: axe 0 → 0, hammer
0 → 0, knife 1 → 0; a csomag így 10 mezőt kezel. A mentésbe nem írtunk.

## Bővítés: kristály-mezők (2026-12-30, user-kérés)

Két új sor a napi-procok csomagban: `crystals.guarantee_enchant_progress 99` és
`currency.balances.crystal.geodes 200` (mindkettő fix érték). Próba: a
`guarantee_enchant_progress` 102 → 99 (a próbakor a célérték fölött állt, tehát csökkenne),
a geodék 200.0 → 200.0. A csomag 12 sort kezel; négy napi proc ekkor nem létezett a
mentésben, ezeket átugorta. A mentésbe nem írtunk.

## Bővítés: enchantment stone-ok (2027-01-01, user-kérés)

Új sor a napi-procok csomagban: `currency.balances.crystal.enchantment_stones +5`
(= `make save-field FIELD=currency.balances.crystal.enchantment_stones COUNT=+5`). Relatív
érték, ezért a csomag **minden futáskor** 5-tel növeli. Próba: 0.0 → 5.0; mind a 13 mező
létezett, átugrott nem volt. A `guarantee_enchant_progress` fix 99 marad akkor is, ha ez
csökkentés (a user megerősítette). A mentésbe nem írtunk.
