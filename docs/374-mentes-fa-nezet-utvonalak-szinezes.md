# Mentés fa-nézete: útvonalak, teljes mélység, színezés

2026-12-01. A felhasználó a `make save-section SECTION=player` kimenetében csak
`items: array(65) [map, map, …]` sort látott, a `SECTION=player.items` pedig hibát adott
(„nincs 'player.items' szekció”). Kérés: teljes kiírás minden mélységben, behúzva,
színezve, áttekinthetően.

## Új képességek (`scripts/butcher-save-edit.py`, csak olvasás)

- **Útvonalas kibontás** a `--section` és az új `--tree` módban (`Save.resolve_node`):
  - szekció és mélyebb map-mező: `player`, `player.items`, `crystals.upgrade_levels`;
  - tömbindex: `player.items.0`, `player.items.-1` vagy `player.items[0]`
    (zsh-ban a `[0]`-t idézni kell: `SECTION='player.items[0]'`; a `.0` alak idézés nélkül jó);
  - map-elemű tömbben a `key` mező értéke szerint: `player.items.crystal_jar`;
  - **pontot tartalmazó map-kulcs**: a leghosszabb egyező kulcsot választja, így a
    `currency.balances.soul.common` is elérhető (ez olvasásra a 373-as mellékfelismerés
    megoldása; a `--set-field` írási útja változatlan, ott ez továbbra is nyitott).
  - Konkrét hibaüzenet: nem létező kulcs, indexhatár, ismeretlen tárgykulcs, skalár
    továbbbontása, lezáratlan `[`.
- **Mélység:** `--depth N` tetszőleges pozitív szám vagy `all` (a 368-as 1..4 korlát
  megszűnt). `--section` alapja 2 szint, `--tree` alapja a teljes mélység.
- **Olvashatóbb fa:**
  - a tömbelemek `[i]` indexszel, map-elemnél a tárgy nevével (`[0] knife: …`);
  - rövid, csak skalárokat tartalmazó tömb egy sorban, csonkítás nélkül
    (pl. `last_position: [-29.97…, 0.12…, -86.13…]`);
  - összecsukott tömb előnézete a tárgykulcsokat mutatja (`array(65) [knife, minisaw, …]`);
  - üres map/tömb: `üres`.
- **Színezés:** kulcs (félkövér cián), tárgynév (félkövér lila), szöveg (zöld), szám
  (sárga), igaz/hamis (lila), `None` és szerkezeti jelölők (halvány). Alapból csak
  terminálba színez (`NO_COLOR` környezeti változó kikapcsolja); `--color` kényszeríti
  (lapozóhoz), `--no-color` tiltja.
- `--tree` útvonal nélkül a teljes mentést fáként írja ki (élő mentésen kb. 6 800 sor; a
  `player` kb. 2 300 sor) — ezért a súgó a lapozót ajánlja.

## Makefile

- Új cél: `make save-tree [SECTION=útvonal] [DEPTH=N|all] [COLOR=1|0]` — teljes, színes fa.
- `save-section` is útvonalat fogad, és `DEPTH=all`-t is.
- Új `COLOR` változó: `1` → `--color` (pl. `make save-tree SECTION=player COLOR=1 | less -R`),
  `0` → `--no-color`, üresen automatikus.
- A `SECTION` a receptben idézve megy át a shellnek, így a `[0]` a shellben sem glob.
- Súgópéldák: `save-section SECTION=player.items`, `save-tree SECTION=player.items.crystal_jar`,
  `save-tree SECTION=player COLOR=1 | less -R`.

## Viselkedésváltozás

A `--section player` (2 szint) most a `player.items` 65 elemét egy-egy sorban, névvel
mutatja (`[0] knife: map(9) …`) a korábbi egysoros `array(65) [map, …]` helyett —
így a tárgykulcsok rögtön láthatók.

## Ellenőrzés

- Élő mentésen (csak olvasva): `player`, `player.items --depth 1`,
  `player.items.crystal_jar`, `player.items[0]`, `player.items.0`,
  `currency.balances.soul.common`, `player.loadout`, hibás útvonal, színkódok `cat -v`-vel.
- Új `TreeViewTests` (6 teszt) a szintetikus mentésen: index/negatív index/tárgykulcs
  szerinti feloldás, pontos kulcs (`events.soul.common` — a szintetikus `events` map új
  mezője), konkrét hibák, teljes mélységben nincs összecsukott csomópont és a behúzás
  nő, 1 és 2 szintes összecsukás, teljes mentés elérhető, színkód csak kérésre és a
  színtelenített szöveg azonos a sima kimenettel. Makefile-teszt: `save-tree` útvonal
  nélkül is fut, az útvonal idézve és a `COLOR=1` `--color`-ként megy át.
- Konténerbe nem írtunk; gyűjtőt nem érintettünk.
