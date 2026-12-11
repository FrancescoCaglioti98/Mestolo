## Task
FIX-1 — origine T06 · Catalogo ingredienti v3 (PIANO.md §8): una voce `stock_candidate: true` con `usual_package: null` passava la validazione.

## Cosa
- `backend/app/domain/catalog.py` (`_parse_entry`): la regola "ogni `stock_candidate` ha un `usual_package`" controlla il **valore** (`raw.get("usual_package") is None`), non solo la presenza della chiave. `usual_package: ~` nel YAML ora fa fallire l'avvio con `a 'stock_candidate' needs a 'usual_package'`.
- `backend/tests/test_catalog_validation.py`: nuovo caso in `test_invalid_entry_is_rejected` (`stock_candidate: True`, `usual_package` null esplicito). Per esprimere il null esplicito l'helper `entry` accetta il segnaposto `NULL` (con `None` la chiave viene tolta, come prima).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
Si usa `raw.get(...) is None` e non il valore già letto da `r.usual_package(...)`: se `usual_package` è presente ma malformato, l'errore specifico c'è già e non se ne aggiunge un secondo.

## Come testare (comandi ed esito)
- Prima della correzione: `uv run pytest tests/test_catalog_validation.py -k test_invalid_entry_is_rejected` → 1 failed (`DID NOT RAISE CatalogError`), 34 passed.
- Dopo: `make lint test` verde (ruff, mypy, mypy --strict su `app/domain`, eslint, tsc; pytest 212 passed, Vitest 46 passed).
- La riproduzione del verificatore ora solleva `CatalogError: - rice: a 'stock_candidate' needs a 'usual_package'`.

## Cosa NON ho verificato
`make e2e`: il FIX non tocca la UI.

## Rischi / debiti tecnici
Nessuno: il catalogo reale non ha voci con `usual_package` nullo (i test di `test_catalog_data.py` passano).
