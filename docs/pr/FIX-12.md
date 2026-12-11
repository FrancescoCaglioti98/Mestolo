## Task
FIX-12 — I pasti già fatti contano con la ricetta com'era quando sono stati cucinati (origine: T31 · Dispensa, PIANO.md §4.8; decisione D11 (a) di §0)

## Cosa
- **Schema**: nuova tabella `meal_dose` (migrazione `0003_meal_dose`): per un pasto (`slot_id`, CASCADE) la versione di una ricetta (`recipe_id`, `recipe_servings`, `lines` JSON con i campi di `ParsedLine`) conservata prima di un cambio, con `certain`. `EXPECTED_COLUMNS` di `test_db.py` aggiornato; i test generici di `test_migrations.py` coprono la 0003 (upgrade/downgrade/upgrade, modelli = migrazioni).
- **Dominio** (`app/domain/pantry_uses.py`, puro): `PastDose`, `past_dose_certainty(on, cooked, change_day)` (quali pasti tengono la versione vecchia), `dose_versions(meal, doses)` (quali versioni può aver usato un pasto fatto, secondo `DONE_MEAL_DOSE_RULE`), `join_uses` (più versioni possibili → per prodotto conta quella che usa di più). `meal_uses(..., past_doses=...)`. La costante `DONE_MEAL_DOSE_RULE = "as_cooked"` (D11 a; `lowest_estimate` = b, `current` = c) sta in `app/domain/pantry.py`: un solo punto.
- **Le tre vie** (prima del cambio si conserva la versione vecchia, `services.recipe_lines.keep_past_doses`):
  - `PUT /api/recipes/{id}?today=` (`services.recipes.update_recipe`): solo se righe o porzioni cambiano;
  - `PUT /api/ingredients/aliases?today=` (`save_alias` → `reanalyze_lines(change_day=today)`): solo le ricette le cui righe cambiano dose;
  - rianalisi all'avvio (hook `recipes.reparse` → `reanalyze_lines(change_day=None)`): giorno ignoto → versione incerta per ogni pasto delle ricette cambiate.
- **Lettura** (`services.pantry._read`): legge le versioni conservate (`recipe_lines.past_doses`, solo se il pasto ha ancora quella ricetta) e le passa al dominio. Il fabbisogno fino a domenica usa sempre la ricetta attuale. Nessuna regola di stima nel servizio.
- **Contratto**: `PUT /api/ingredients/aliases` richiede `?today=` (`422` senza); `docs/API.md` (Ricette, alias, Dispensa "Usi", servizio `recipe_lines`). Frontend: `useSaveAlias` manda `today=localToday()` (l'editor salvava già con `today`).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Conservare le versioni al momento del cambio** invece di una cronologia di tutte le ricette o di uno stato "fatto" salvato: "fatto" resta derivato dal `today` del client (CLAUDE.md, Date); la tabella si riempie solo quando una ricetta già cucinata cambia; nessuna seconda copia da tenere allineata.
- **Quali pasti** (`past_dose_certainty`): data < `today` della modifica o già cucinato → versione **sicura** (la ricetta attuale non conta più per quel pasto); pasto dello stesso giorno non cucinato → **incerta** (cucinato prima o dopo la modifica?); rianalisi all'avvio → incerta per tutti (nessun client dà il giorno, e `date.today()` del server è vietato). I pasti saltati tengono la versione ("saltato" si può togliere). Un pasto con già una versione sicura non ne riceve altre.
- **Dubbio → la versione che usa di più** (`join_uses`, per prodotto: quantità nota massima, più un uso senza quantità o "q.b." se una versione lo ha): mai una stima più alta di quella sicura, qualunque versione il pasto abbia usato (proprietà Hypothesis `test_joined_uses_never_use_less_than_any_version`).
- **Porzioni del pasto**: la versione è per porzione della ricetta di allora (`recipe_servings` + righe) e si scala alle `servings` attuali del pasto: cambiare le porzioni di un pasto passato resta valido.
- **Ricette eliminate** (FIX-8): niente di speciale, le versioni conservate e le righe restano.
- Decisioni tecniche in `docs/DECISIONI.md` (FIX-12, tre righe). `parsed_line` è passato da `services.recipes` a `services.recipe_lines` per evitare un import circolare.

## Come testare (comandi ed esito)
- `make lint` → verde (ruff, mypy, mypy --strict su `app/domain`, eslint, tsc).
- `make test` → pytest **1272 passed** (nessun xfail rimasto per FIX-12), Vitest **191 passed**.
- `MESTOLO_E2E_PORT=18100 MESTOLO_E2E_FIXTURE_PORT=18101 make e2e` → **35 passed, 1 skipped** (lo stesso saltato motivato di prima: trascinamento solo desktop).
- Test del verificatore: `test_verify_ondata6.py::test_editing_the_recipe_of_a_done_meal_does_not_raise_the_estimate[smaller-dose|more-servings]` — tolto solo il marcatore `xfail`, test invariato, verde.
- Test nuovi:
  - `tests/test_pantry_done_meal_doses.py` (API vera): correzione di un alias dopo il pasto; alias senza `today` → 422; rianalisi all'avvio con un parser nuovo (riga salvata da un parser "vecchio" a 400 g, rianalizzata a 200 g); la modifica vale per i pasti dopo (dose minore e maggiore); modifica nel giorno del pasto → conta la dose più grande (minore e maggiore); ricetta modificata e poi eliminata; porzioni del pasto passato cambiate dopo una modifica; una modifica che non cambia la dose non conserva nulla.
  - `tests/test_pantry_uses.py`: `past_dose_certainty` (tabella), versione sicura, scala alle porzioni del pasto, versione incerta (minore/maggiore), cambio di ingrediente incerto conta entrambi, pasti futuri e fabbisogno non toccati, D11 in una costante (a/b/c), proprietà Hypothesis su `join_uses`.
  - E2E `frontend/e2e/pantry-dose.spec.ts` (`@flow`, solo navigazione lato client): dispensa 540 g → ricettario → scheda → editor, dose dimezzata, salva → dispensa ancora 540 g. Dati registrati in `data-registry.ts` (settimana `2027-07-05`, `quinoa`).
  - Controprova: con `DONE_MEAL_DOSE_RULE = "current"` (comportamento di T31) i test nuovi dell'API e i due del verificatore falliscono (10 falliti).

## Cosa NON ho verificato
- `scripts/flow_check`: nessun passo nuovo (il file della dispensa `t31_pantry.py` è di FIX-13 in parallelo); `make ci` contro il container non eseguito.
- La rianalisi all'avvio è provata chiamando `reanalyze_if_needed` con uno stato "vecchio", non riavviando un container con un `PARSER_VERSION` nuovo.
- Il caso "pasto cucinato con la modalità cottura e ricetta modificata lo stesso giorno" (T52 non esiste): coperto solo dal test di dominio di `past_dose_certainty`.

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
Nessuna UI nuova (solo `?today=` in una chiamata).

## Rischi / debiti tecnici
- Dopo un aggiornamento del parser o del catalogo che cambia la dose di una riga, **tutti** i pasti di quella ricetta (anche quelli futuri al momento del riavvio) contano la dose più grande tra vecchia e nuova: più prudente del necessario, mai più alta.
- Più modifiche della stessa ricetta nel giorno di un pasto accumulano versioni incerte per quel pasto (una per modifica che cambia la dose): conta la più grande. Righe in più, poche.
- Se un pasto passato cambia ricetta (A → B → di nuovo A), le versioni conservate di A tornano a valere.
- T52 (cottura fuori piano) dovrà salvare la dose cucinata con la sessione: nota in `docs/STATO.md`.
