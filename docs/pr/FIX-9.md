## Task
FIX-9 — Voglie: stessa ricerca di §4.1 (origine T24 · Proponimi: dominio; PIANO.md §4.4)

## Cosa
- `backend/app/domain/proposals.py`, `_found`: le parole delle voglie e gli ingredienti da usare scritti a testo passano per `search_prefixes` di `app/domain/recipes.py` (importata, non duplicata), cioè la stessa normalizzazione della ricerca delle ricette di T10 (dopo 4 lettere via una `s` e poi una vocale finali). Il testo delle ricette si spezza come prima (`_words`). Restano le altre regole di T24: tutte le parole della voglia richieste, voglia tra i tag solo sui tag, ingredienti a testo solo nelle righe.
- `backend/tests/test_verify_ondata4.py`: tolto lo `xfail` da `test_a_word_wish_finds_what_the_recipe_search_finds` (2 casi, ora passano).
- `backend/tests/test_proposals.py`: il caso "pesce" / "2 pesche" passa da "non trovato" a "trovato" (vedi sotto); nessun altro test toccato.
- `docs/API.md` ("Ricerca delle voglie") e `docs/DECISIONI.md` (riga FIX-9) aggiornati.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
§4.4 chiede "stessa ricerca di §4.1". La ricerca di §4.1 (T10) confonde "pesce" e "pesca" (`pesc*`, falso positivo accettato in DECISIONI T10). Come da indicazione, le voglie seguono la ricerca di §4.1: "pesce" dà ora il bonus voglia anche a una ricetta con "pesche". La distinzione di Lezioni §6.1 resta dove conta (parser: `test_pesce_is_not_singularized_into_pesca`). Conseguenza annotata in `docs/DECISIONI.md`.

## Come testare (comandi ed esito)
- `cd backend && uv run --locked coverage run --branch --source=app.domain.proposals -m pytest tests/test_proposals.py tests/test_proposals_properties.py tests/test_verify_ondata4.py && uv run --locked coverage report -m` → 78 passed, 3 xfailed (quelli di FIX-6/7); **`proposals.py` 100%** (362 istruzioni, 96 rami).
- `make lint test` (dopo `git merge main`, già aggiornato) → verde: ruff, mypy, eslint, tsc ok; pytest 856 passed, 3 xfailed (FIX-6/7); Vitest 128 passed.

## Cosa NON ho verificato
- Nessun E2E (nessuna modifica di UI).

## Rischi / debiti tecnici
- "pesce" come voglia a parole premia anche ricette con pesche (stesso comportamento del ricettario). Chi vuole solo il pesce può usare il tag.
