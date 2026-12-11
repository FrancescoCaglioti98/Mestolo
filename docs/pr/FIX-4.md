## Task
FIX-4 — Un solo massimo delle porzioni (origine: T08 · Porzioni e quantità, PIANO.md §8)

## Cosa
- `backend/app/domain/scaling.py`: tolte `SERVINGS_MIN, SERVINGS_MAX = 1, 100` (non usate da nessuno). Un commento rimanda a `MAX_SERVINGS` di `app/domain/limits.py` (99), che resta l'unico massimo del backend, già allineato al frontend (`src/lib/limits.ts`).
- `backend/tests/test_limits.py`: nuovo `test_no_other_backend_module_defines_a_servings_limit`, che fallisce se un modulo di `backend/app/` diverso da `limits.py` definisce una costante `*SERVINGS*` (verificato: fallisce sul vecchio `scaling.py`).
- `docs/STATO.md`: la nota di T08 in "Note per gli agenti" ora dice di usare `MAX_SERVINGS` (99) per `?servings=N`; riga FIX-4 → consegnato.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
Nessun `MIN_SERVINGS` comune: il minimo 1 di `scale_factor` è un vincolo matematico (fattore positivo), non un limite di prodotto, e il frontend non ha una costante del minimo. `docs/API.md` non citava 100: nessuna modifica.

## Come testare (comandi ed esito)
`make lint test`: verde (pytest 621 passed, 2 xfailed; vitest 128 passed).

## Cosa NON ho verificato
`make e2e`: nessuna modifica alla UI.

## Rischi / debiti tecnici
Il test controlla i nomi con un'espressione regolare: una costante con un nome senza `SERVINGS` sfuggirebbe.
