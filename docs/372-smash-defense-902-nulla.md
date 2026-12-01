# Smash Defense 902: a 0 bizonytalan volt

2026-12-01. A felhasználó jelezte, hogy egy Smash Defense jutalom „bizonytalan” (az
appban „?” összeg) lett.

## Tények

- Claim `6E311B45`, 15:35:21Z, 636×881-es ablak. A típus helyes (`smash_defense`), az
  összeg `nil`. A kártyán vizuálisan: Smash Defense **902**. Az utóképen a kártya eltűnt.
- Glyphenkénti pontszám (régi modell): 9 = 0,081 (8 = 0,109; az eltérés kisebb a
  0,035-ös margónál, de a 8/9 zárt-üreg döntés a 9-et adja), **0 = 0,134, 9 = 0,167,
  margó 0,033 < 0,035**, 2 = 0,114 (8 = 0,216). Az olvasó tehát a 0-nál helyesen nem
  tippelt, és az egész összeg ismeretlen lett.
- A korábbi napokon a 901/904/905/907 összegeket jól olvasta; ezen az ablakméreten ez a
  0 rajzolata kicsit eltér.

## Javítás

- A `tools/build-reward-digit-templates.swift` új mintát kap:
  `docs/references/2026-12-01/smashdef902-zero-calibration.png`, ebből **csak a 0**. A
  modell 63 → 64 glyph; az első 63 bájtra azonos. A kézzel hozzáfűzött és a
  kalibrálóval újragenerált fájl bájtra egyezik.
- Küszöb, margó, vágás és szegmentálás nem változott.

## Ellenőrzés

- Visszajátszás 19 237 képen (az app összes Free-bizonyítékképe, `docs/references`,
  tesztképek): a régi és az új modell csak 3 képen ad eltérő eredményt, mind ennek a
  claimnek a képe, `nil` → `902`. Más eredmény nem változott.
- Új teszt (`testSmashDefense902ZeroOn636Window`): a régi modellen piros, az újon zöld.
  A claim előképe (`smashdef902-same-claim-before.png`) ugyanaz a kártya, ezért nem
  független ellenőrzés. A korpuszba is bekerült, és a teszt kizárja, hogy kalibrációs
  bemenet legyen.
- Teljes tesztkapu PASS.

## Utólagos javítás (353)

- `reconcile --dry-run`: 1 javítható (6E311B45 ?→902, 2 egyező kép), 352 nem javítható.
  Utóbbiaknak a 24 órás megőrzés miatt már nincs képük (köztük 14 Smash Defense
  2026-11-06-ról). Ezek ismeretlenek maradnak, nem találunk ki számot.
- Éles futás: 1 `reward_corrected` sor, az eredeti napló bájtra változatlan előtag,
  ismételt dry-run 0 javítható.
