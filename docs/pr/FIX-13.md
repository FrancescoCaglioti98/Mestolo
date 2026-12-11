## Task
FIX-13 — costante della stima ricopiata in `flow_check` (origine: T31 · Dispensa; verificatore dell'ondata 6)

## Cosa
- `scripts/flow_check/flow_steps/t31_pantry.py` non ridefinisce più `MARGIN_MAX = 2.0`: la importa da `app.domain.pantry`, dove è definita una sola volta. L'asserzione dei passi 8 e 9 è identica (stima di martedì tra `2000 − dose × MARGIN_MAX` e `2000 − dose`, mai "finito"; "saltato" → 2000; "annulla" → di nuovo nell'intervallo). Il passo 11 non cambia.
- `scripts/flow_check/__main__.py` aggiunge `backend/` **in fondo** a `sys.path` (dopo la libreria standard, non la oscura). In pytest `app` è già importabile (`pythonpath = ["."]`), mypy lo vede da `backend/`.
- Ricerca di altre copie (`scripts/`, `frontend/src`, `frontend/e2e`, test non del dominio): `frontend/src` e `scripts/` sono puliti. Nei **test della dispensa** restano dei valori scritti a mano che derivano da costanti (`'540 g'` = 1000 − 400 × `INITIAL_MARGIN` in `frontend/e2e/pantry.spec.ts:151,161` e `frontend/e2e/verify-ondata6.spec.ts:66,82`; `50` = `LOW_FRACTION` × 250 in `backend/tests/test_pantry_api.py:364`). Non li ho toccati perché i test della dispensa sono in mano a FIX-12: sono annotati in `docs/STATO.md` → "Da fare scoperti". La tabella dei valori di §4.8 in `backend/tests/test_pantry.py` è il test del dominio stesso e va bene così.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- `flow_check` gira sempre dal repository (`python3 scripts/flow_check`, anche in `make ci` tramite `scripts/ci_container.py`, che lo lancia come cartella) e `app/domain/pantry.py` importa solo la libreria standard: importare la costante è la via più semplice e lascia `flow_check` senza dipendenze.
- L'API non espone il margine (`PantryItem` non ha `margin`), quindi non si può leggere da lì senza toccare `backend/app/` (in mano a FIX-12).
- Un'asserzione senza il limite superiore sarebbe più debole: lascerebbe passare un uso contato due volte (1,15 × 2 > 2).
- Registrata in `docs/DECISIONI.md` (riga FIX-13), con il rischio: se il dominio importasse una libreria esterna, `flow_check` fallirebbe all'import, in modo visibile.

## Come testare (comandi ed esito)
- `MESTOLO_E2E_PORT=18200 MESTOLO_E2E_FIXTURE_PORT=18201 MESTOLO_HOST_PORT=18204 make lint test` → verde: ruff ok, mypy ok (107 file + 14), pytest **1243 passed, 2 xfailed** (gli xfail strict del verificatore dell'ondata 6 = FIX-12), Vitest **191 passed**.
- `uv run pytest tests/test_flow_check.py` (da `backend/`) → 13 passed (`test_green_against_the_real_backend` esegue `flow_check` contro il backend vero).
- `python3 -I scripts/flow_check --only 8` lanciato da una cartella esterna con il Python di sistema (3.14): i moduli si importano (fallisce solo il preflight, nessun server su 18200, come atteso); `flow_steps.t31_pantry.MARGIN_MAX is app.domain.pantry.MARGIN_MAX` → `True`.
- **Il passo fallisce ancora se la stima è sbagliata** (modifiche temporanee a `backend/app/domain/pantry.py`, ripristinate con `git checkout`, mai committate), `pytest tests/test_flow_check.py -k real_backend`:
  - uso contato due volte (`* margin * 2` in `_apply_use`) → `FALLITO [T31] … martedì: 1310.0 g, attesi tra 1400.0 e 1700.0` (e `dopo annulla` nel passo 9);
  - uso non scalato (`- 0.0 * margin`) → `FALLITO [T31] … martedì: 2000.0 g, attesi tra 1400.0 e 1700.0`;
  - `MARGIN_MAX = 1.1` → verde: il limite segue la definizione unica (la stima tronca 1,15 a 1,1 e il controllo usa 1,1).
  - Ripristinato: verde.

## Cosa NON ho verificato
- `make ci` (immagine Docker + `flow_check` contro il container): non lanciato; il percorso è lo stesso (`ci_container.py` esegue `scripts/flow_check` come cartella dal repository, quindi passa per `__main__.py`).
- `make e2e`: non serve (nessun cambio alla UI né agli E2E).

## Rischi / debiti tecnici
- `flow_check` dipende ora dalla presenza di `backend/` accanto a `scripts/` (vero in ogni modo in cui si lancia oggi) e dal fatto che `app.domain.pantry` resti solo libreria standard (lo è per la regola "funzioni pure, senza I/O").
- I valori derivati da costanti nei test della dispensa (sopra) restano: vedi "Da fare scoperti".
