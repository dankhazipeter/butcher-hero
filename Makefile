# Butcher Hero — Makefile. A sima `make` (vagy `make help`) a súgót mutatja:
# minden cél egy sor, a ##-megjegyzésekből épül (új eszköz = egy cél + egy ## sor).
# Paraméterezés: make <cél> VÁLTOZÓ=érték … (a változók listája a súgó alján).
#
# A változók megjegyzése a változó FÖLÖTT áll, nem mellette: a sor végi
# megjegyzés előtti szóközök a make-ben az érték részévé válnának.

# dashboard/listener port (start)
PORT    ?= 8765
# a save-check/save-copies cél-tárgya (kulcsok: make save-items)
ITEM    ?= crystal_jar
# save-copies/save-jar/save-field új értéke: N, +N vagy -N (tört is: +0.5).
# Szándékosan nincs alapértéke: írás csak kifejezett COUNT mellett történik.
COUNT   ?=
# hash-kulcs felülírása, csak ha egy új játékverzió más kulcsot használ
SECRET  ?=
# save-field pontozott útvonala (pl. crystals.geodes_opened_count)
FIELD   ?=
# save-section/save-tree útvonala: szekció (lista: make save-sections) vagy mélyebb,
# pl. player.items, player.items.0 (index), player.items.crystal_jar (tárgykulcs);
# a [0] alak is jó, de zsh-ban idézőjel kell: SECTION='player.items[0]'
SECTION ?=
# kibontási mélység: N vagy all (save-section alap 2, save-tree alap all)
DEPTH   ?=
# színezés: alapból terminálban van; COLOR=1 pipe-ba is (less -R), COLOR=0 kikapcsol
COLOR   ?=
# save-diff/save-revert cél-mentése (alap: a legutóbbi)
BACKUP  ?=

.DEFAULT_GOAL := help
.PHONY: help start stop status install-cli setup test test-vision \
        save-check save-items save-sections save-section save-tree save-field \
        save-diff save-copies save-jar save-revert

# Kötelező változó ellenőrzése a recept futása előtt (make -n is jelzi).
require = $(if $(strip $($(1))),,$(error Hiányzik: $(1)=… — $(2)))
# COLOR=1/0 → --color/--no-color (üresen: a szkript dönt, terminálban színez)
color_flag = $(if $(filter 1,$(COLOR)),--color)$(if $(filter 0,$(COLOR)),--no-color)

help: ## Ez a súgó (a sima `make` is ezt mutatja)
	@printf "Butcher Hero parancsok — make <cél> [VÁLTOZÓ=érték …]\n\n"
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_-]+:.*## / {printf "  \033[1;36m%-14s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@printf "\nVáltozók (jelenlegi érték):\n"
	@printf "  PORT=%s  ITEM=%s  COUNT=%s  SECRET=%s\n" "$(PORT)" "$(ITEM)" "$(or $(COUNT),–)" "$(if $(SECRET),adott,nincs)"
	@printf "  FIELD=%s  SECTION=%s  DEPTH=%s  BACKUP=%s  COLOR=%s\n" "$(or $(FIELD),–)" "$(or $(SECTION),–)" "$(or $(DEPTH),alap)" "$(or $(BACKUP),legutóbbi)" "$(or $(COLOR),auto)"
	@printf "\nPéldák:\n"
	@printf "  make start PORT=8766\n"
	@printf "  make save-items\n"
	@printf "  make save-copies ITEM=gem_ring COUNT=+1\n"
	@printf "  make save-sections\n"
	@printf "  make save-section SECTION=player.items\n"
	@printf "  make save-tree SECTION=player.items.crystal_jar\n"
	@printf "  make save-tree SECTION=player COLOR=1 | less -R   (hosszú kimenet lapozva)\n"
	@printf "  make save-field FIELD=crystals.geodes_opened_count COUNT=+1\n"
	@printf "  make save-diff\n"
	@printf "\n[ír] = a cél módosítja a mentést (előtte backup készül; vissza: make save-revert).\n"
	@printf "A save-* parancsokhoz Teljes lemezhozzáférésű terminál kell, a játék legyen zárva.\n"
	@printf "Klónozás után egyszer: make setup (a teszthookok telepítése).\n"

# ---------- Gyűjtő + dashboard (a meglévő belépési pontok) ----------

start: ## Gyűjtő + dashboard indítása az előtérben (PORT=8765)
	python3 scripts/butcher-hero.py start --port $(PORT)

stop: ## Gyűjtő + dashboard leállítása
	python3 scripts/butcher-hero.py stop

status: ## Gyűjtő + dashboard állapota
	python3 scripts/butcher-hero.py status

install-cli: ## ~/.local/bin/butcher-hero parancs telepítése
	python3 scripts/butcher-hero.py install

# ---------- Fejlesztés / tesztek ----------

setup: ## Teszthookok telepítése (klónozás után egyszer; a make test magában foglalja)
	./scripts/install-git-hooks.sh

test: setup ## Teljes offline tesztkapu (a commit/push előfeltétele)
	./scripts/check-rewards.sh

test-vision: setup ## Csak a képfelismerési (corpus) tesztek
	swift test --filter RewardCorpusTests

# ---------- Mentés-eszközök (Teljes lemezhozzáférés, játék zárva) ----------

save-check: ## Mentésállapot: hash érvényessége, ITEM adatai, PlayerPrefs
	python3 scripts/butcher-save-edit.py --check --item $(ITEM) $(if $(SECRET),--secret $(SECRET))

save-items: ## A mentés összes tárgya: key, level, copies
	python3 scripts/butcher-save-edit.py --items

save-sections: ## A mentés 32 adatszekciójának listája (név, típus, darab)
	python3 scripts/butcher-save-edit.py --sections

save-section: ## Szekció/útvonal áttekintése, 2 szintig (SECTION=player.items [DEPTH=N|all])
	$(call require,SECTION,pl. make save-section SECTION=player.items; lista: make save-sections)
	python3 scripts/butcher-save-edit.py --section '$(SECTION)' $(if $(DEPTH),--depth $(DEPTH)) $(color_flag)

save-tree: ## Teljes, színes fa minden mélységben ([SECTION=útvonal], alap: az egész mentés)
	python3 scripts/butcher-save-edit.py --tree '$(SECTION)' $(if $(DEPTH),--depth $(DEPTH)) $(color_flag)

save-field: ## [ír] Szám-mező (egész vagy tört) pontozott útvonalon (FIELD= COUNT=)
	$(call require,FIELD,pl. make save-field FIELD=crystals.geodes_opened_count COUNT=+1)
	$(call require,COUNT,az új érték: N vagy +N/-N (pl. COUNT=+1))
	python3 scripts/butcher-save-edit.py --set-field $(FIELD) $(COUNT) $(if $(SECRET),--secret $(SECRET))

save-diff: ## Mostani mentés vs. backup mezőszintű diffje (BACKUP=név, alap: legutóbbi)
	python3 scripts/butcher-save-edit.py --diff $(BACKUP)

save-copies: ## [ír] Az ITEM tárgy példányszáma COUNT-ra (N / +N / -N)
	$(call require,COUNT,az új példányszám: N vagy +N/-N (pl. COUNT=+1))
	python3 scripts/butcher-save-edit.py --item $(ITEM) --copies $(COUNT) $(if $(SECRET),--secret $(SECRET))

save-jar: ## [ír] Crystal Jar lélekszámláló COUNT-ra (N / +N / -N)
	$(call require,COUNT,az új számláló: N vagy +N/-N (pl. COUNT=+1))
	python3 scripts/butcher-save-edit.py --jar $(COUNT) $(if $(SECRET),--secret $(SECRET))

save-revert: ## [ír] Mentés visszaállítása backupból (BACKUP=név, alap: a legutóbbi)
	python3 scripts/butcher-save-edit.py --revert $(BACKUP)
