## Task
FIX-8 — Eliminare una ricetta svuota solo i pasti futuri (origine: T10 · API ricette, PIANO.md §4.1)

## Cosa
- `DELETE /api/recipes/{id}?today=…` (ora `today` obbligatorio) svuota **solo** gli slot `is_upcoming` secondo il `today` del client: gli stessi contati da `future_meals` nella conferma. I pasti passati, saltati, cucinati (anche oggi) e gli slot di avanzi conservano la ricetta.
- Eliminazione **logica**: nuova colonna `recipe.deleted_at` (migrazione `0002_recipe_deleted_at`). Righe, passaggi e valutazioni restano, così statistiche storiche e usi passati della dispensa (§4.8) restano calcolabili; la foto (file) si cancella.
- La ricetta eliminata sparisce da lista, ricerca (nome e ingrediente), tag; scheda, `PUT`, `PATCH`, foto e un secondo `DELETE` → `404 recipe_not_found` (`services.recipes.active_recipes()` / `load_recipe()`).
- Bozze di Proponimi e `draft_rejected` puliti come prima.
- `docs/API.md` (contratto di `DELETE`), `docs/DECISIONI.md`, `scripts/flow_check/flow_steps/t10_recipes.py` (passa `today` al `DELETE`).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- §4.1 svuota solo "i pasti del piano futuro"; svuotare anche i passati cancellava in silenzio storico e usi, e la stima della lunga conservazione poteva salire (contro "nel dubbio stimare meno").
- Logica invece di fisica: le righe della ricetta servono a derivare gli usi dei pasti fatti; una copia delle righe negli slot sarebbe stata più codice e un secondo punto di verità.
- Slot svuotati = esattamente `is_upcoming` (non saltati): conferma e effetto coincidono. Gli avanzi non si toccano (§4.5): annotato per T20 in "Da fare scoperti".
- Downgrade con `ALTER TABLE recipe DROP COLUMN` nativo (SQLite 3.50): niente ricostruzione batch, lo schema torna identico a quello della 0001 (con il batch il `CREATE TABLE` cambiava testo e il test upgrade/downgrade falliva), quindi niente `recipe_fts_triggers_suspended`.

## Come testare (comandi ed esito)
- `uv run pytest tests/test_recipes_api.py tests/test_recipe_photos.py tests/test_db.py tests/test_migrations.py` → 87 passed (compreso `test_each_migration_upgrade_downgrade_upgrade[0002]`).
- `make lint test` → lint verde; pytest 856 passed, 5 xfailed (xfail strict del verificatore per FIX-6/7/9); vitest 128 passed.
- `MESTOLO_E2E_PORT=18200 MESTOLO_E2E_FIXTURE_PORT=18201 make e2e` → 24 passed.
- Test nuovi/corretti: `test_delete_empties_only_the_upcoming_meals_and_the_drafts` (sostituisce `test_delete_empties_the_plan_meals_and_drafts`), `test_deleted_recipe_leaves_the_book_but_keeps_what_the_past_meals_need`.

## Cosa NON ho verificato
- La UI (T11 non c'è ancora): nessuna conferma di eliminazione da provare.
- `flow_check` contro il container (il `DELETE` di pulizia ora passa `today`).

## Rischi / debiti tecnici
- Chi legge il ricettario deve usare `active_recipes()`/`load_recipe()` (nota in `docs/STATO.md` per T12, T23, T25); chi mostra lo storico (T20, T50) legge la ricetta anche se eliminata.
- Le ricette eliminate restano nell'indice FTS (filtrate dal servizio) e nella ri-analisi delle righe (voluto: gli usi passati seguono il catalogo).
