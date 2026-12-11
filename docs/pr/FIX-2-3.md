## Task
FIX-2 e FIX-3 — origine T30 · Stima della dispensa: dominio (PIANO.md §8). Riporto nel riacquisto di una stima che era solo un tetto: dopo usi "q.b." (FIX-2) e dopo "sta finendo" (FIX-3).

## Cosa
- `backend/app/domain/pantry.py`: nuovo flag privato `_Fold.bound_only` ("la stima è solo un limite superiore"), acceso da un uso senza quantità (in particolare "q.b.", D9 (b)) e da `running_low`, spento da ogni allineamento. Al `purchase` con quantità `carried` vale la stima precedente solo se la fiducia era `high` **e** `bound_only` è falso; altrimenti la stima è esattamente la quantità comprata.
- `backend/tests/test_verify_ondata3_pantry.py`: tolti i due `xfail(strict=True)` (i test ora passano) e aggiornata la docstring del modulo. Nessun altro test toccato.
- `docs/DECISIONI.md`: una riga (FIX-2, FIX-3).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- Lettura più prudente di §4.8 regola 1 e D9: un uso di quantità sconosciuta o il tetto di "sta finendo" non sono quantità e non sopravvivono a un ciclo di confezione. Con la correzione la frase di D9 "non alza mai la stima" è vera (la stima con (b) non supera mai quella con (a)).
- Flag esplicito invece di "fiducia al massimo `medium`": la fiducia mostrata non cambia (D9 (b): un solo uso "q.b." lascia `high`, `medium` solo dopo 4 usi; `test_unconvertible_use_lowers_confidence_but_to_taste_use_does_not` resta invariato). Nessuna costante nuova; `PIANO.md` §0 non toccato.
- Riproduzioni del verificatore, dopo la correzione: sale 1000 g + 2 usi q.b. + 1000 g → **1000 g** (era 2000); olio 1000 ml + "sta finendo" + 1000 ml → **1000 ml** (era 1200).

## Come testare (comandi ed esito)
- `make lint test` (dopo `git merge main`, main = `3fbe0fc`): verde — ruff, mypy, mypy --strict su `app/domain`, eslint, tsc; pytest **623 passed**, Vitest **128 passed**, nessun xfail.
- Proprietà P1–P8 (`tests/test_pantry_properties.py`) e i 4 test del verificatore: tutti PASSED.
- Copertura: `cd backend && uv run --locked coverage run --branch --include=app/domain/pantry.py -m pytest tests/test_pantry.py tests/test_pantry_properties.py tests/test_verify_ondata3_pantry.py -q && uv run --locked coverage report` → **100%** (351 istruzioni, 136 rami, 0 mancanti).

## Cosa NON ho verificato
`make e2e`: il FIX tocca solo il dominio, non la UI né le API.

## Rischi / debiti tecnici
Dopo usi "q.b." un riacquisto "dimentica" la scorta residua: la stima può essere più bassa del reale (sale e olio), che è il lato sicuro. Il ritmo d'acquisto e "sta finendo" continuano a governare questi prodotti.
