## Task
FIX-6 e FIX-7 (origine T40, con `needs_check` di T30) — scorte dubbie senza pasti; righe non riconosciute consumate (verifica dell'ondata 4)

## Cosa
- **FIX-6** (`app/domain/pantry.py`, `needs_check`): una **scorta** senza fabbisogno (`need = 0`) va in "Controlla" anche quando lo stato è dubbio (`basso`/`incerto`/`sconosciuto`) o la fiducia è `low` (stima a zero, regola 10; tempo, regola 7), non solo con il ritmo superato. Un prodotto che non è una scorta e che nessun pasto usa resta fuori. Le scorte con stato affidabile restano fuori.
- **FIX-7** (`app/domain/shopping.py`): nuova decisione di prodotto **D10** in fondo a `PIANO.md` §0, implementata in un solo punto (`UNRECOGNIZED_RULE`, raccomandazione (c) `until_used_check`). Una riga non riconosciuta con uno stato di dispensa segue lo stato finché un **pasto fatto** che la usa non cade nel giorno dell'ultimo allineamento (acquisto o "ce l'ho") o dopo; da lì va in "Controlla" (che senza risposta conta da comprare). Un allineamento più vecchio della finestra di piano letta conta come consumato.
  - Funzioni nuove: `plan_window(today)` (slot che T41 deve passare: da `today − UNRECOGNIZED_LOOKBACK_DAYS` = `MEDIUM_DAYS` a domenica), `last_unrecognized_uses(meals, today, catalog)` (regola del pasto fatto = `recipes.is_done`, riusata), `is_used_up(state, last_use, window_start)`; `decide(..., *, used_up=False)`.
  - Nessun ingresso nuovo per `build_list` (i pasti fatti arrivano già in `plan_needs`); nessun uso tracciato in dispensa (§4.3 resta vero).
- Test del verificatore senza `xfail`: `test_a_stock_estimated_at_zero_goes_to_check_even_without_a_meal`, `test_an_unrecognized_item_used_up_by_a_done_meal_is_not_trusted_as_at_home[fresh|long_life]` (non adattati: (c) soddisfa "check o buy").
- Test nuovi in `tests/test_shopping_list.py`: `test_a_doubtful_stock_goes_to_check_even_without_meals` (fiducia `low` per il tempo, scorta mai allineata, non-scorta fuori, scorta recente fuori), `test_d10_an_unrecognized_item_goes_back_to_check_once_a_done_meal_used_it` (stesso giorno, cucinato oggi, pasto prima dell'acquisto, saltato, non ancora fatto, "ce l'ho" dopo il pasto), `test_d10_an_unrecognized_item_aligned_before_the_plan_window_is_checked`, `test_d10_is_changed_in_one_place`.
- Documenti: `PIANO.md` §0 riga D10; `docs/DECISIONI.md` (riga di T40 con rimando a D10, aggiunto in coda; righe FIX-6 e FIX-7); `docs/API.md` ("Stima della dispensa": `needs_check` con `0`; "Lista della spesa: dominio": `plan_needs` = `plan_window`, regola D10, scorte, costanti); `docs/STATO.md` (righe FIX-6/FIX-7, note per T31/T41/T51).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- D10 (c) invece di (b) "torna da comprare": la regola 11 di §4.8 vuole `buy` solo con una risposta esplicita; "Controlla" senza risposta va comunque in Bring! e in "Ho fatto la spesa", quindi non costa tocchi, e permette "ce l'ho" se ne è avanzata. (a) farebbe ricomparire una voce il giorno dopo l'acquisto.
- Pasto nello stesso giorno dell'allineamento = consumato (non si conoscono le ore): nel dubbio si controlla; il caso opposto (spesa dopo pranzo) costa al massimo un "ce l'ho".
- Finestra di 35 giorni (`MEDIUM_DAYS`): oltre, la dispensa non si fida comunque di una stima a lunga conservazione; T41 legge circa 70 slot.
- Una scorta `sconosciuto` (confermata ma mai comprata) senza pasti va in "Controlla": è dubbia; la nota per T31 dice come evitarlo se serve (evento `have` alla conferma).

## Come testare (comandi ed esito)
- `make lint test` → verde: pytest **861 passed, 2 xfailed** (i 2 xfail sono di FIX-9, prima del merge di `main`), Vitest 128. Dopo `git merge main`: vedi il commit di merge e l'esito riportato all'orchestratore.
- Copertura: `cd backend && uv run --locked coverage run --branch -m pytest -q tests/test_shopping_list.py tests/test_shopping_quantities.py tests/test_pantry.py tests/test_pantry_properties.py tests/test_verify_ondata4.py tests/test_verify_ondata3_pantry.py && uv run --locked coverage report -m --include=app/domain/shopping.py,app/domain/pantry.py` → `pantry.py` **100%**, `shopping.py` **99%** (488 istruzioni, 0 mancanti; un solo ramo parziale `510->513` in `indicative_quantity` di T08, non toccato).

## Cosa NON ho verificato
- Il servizio di T41 non esiste ancora: che legga davvero gli slot di `plan_window(today)` lo dovrà verificare T41 (nota in `docs/STATO.md`).

## Rischi / debiti tecnici
- Se T41 passa solo la settimana di oggi, una voce non riconosciuta comprata e consumata la settimana prima resta "in casa" (il dominio lo vede solo se l'acquisto è prima della finestra).
