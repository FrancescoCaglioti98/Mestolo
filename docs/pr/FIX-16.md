## Task
FIX-16 — Pausa della domanda sul ritmo d'acquisto dopo "Abbastanza" / "ce l'ho" (origine: T51 · Home "Oggi", con la regola 12 di T30; applica D15 (b), decisa dal proprietario il 2026-12-14; PIANO.md §0 D15, §4.7, §4.8 regole 6, 10, 11, 12)

## Cosa
- **Dominio** (`backend/app/domain/pantry.py`):
  - costante `RHYTHM_QUESTION_PAUSE_DAYS = 7`, definita una sola volta in testa al modulo (subito dopo le costanti di §4.8), con il commento che rimanda a D15;
  - `PantryState.confirmed_on`: il giorno dell'ultimo `have`/`enough` ("ce l'ho" / "Abbastanza", **da qualunque `source`**: home, "Controlla prima di uscire", dispensa) **se è l'ultimo evento del prodotto**. Si ricava dagli eventi che `estimate` già rilegge: **nessuna migrazione**, nessun campo nuovo nelle risposte API;
  - `rhythm_question_paused(state, today)`: funzione pura, vera per `RHYTHM_QUESTION_PAUSE_DAYS` giorni dal giorno della risposta compreso (risposta il giorno d → nessuna domanda da d+1 a d+6, torna il giorno d+7 se il ritmo è ancora superato);
  - `urgent_questions`: la domanda `rhythm_due` di una scorta si salta durante la pausa. Nient'altro cambia.
- **Invariati**: `is_rhythm_due` (il ritmo conta dall'ultimo acquisto), la stima, la fiducia, lo stato, `needs_check` (la scorta resta in "Controlla prima di uscire" fino al prossimo acquisto), le domande `needed_soon`, il limite di 2 domande. Servizio, router, home (`app/domain/home.py`) e UI **non cambiano**.
- **`docs/API.md`**: "Home Oggi (T51)" (descrizione delle domande urgenti: la pausa D15) e "Dispensa: dominio" (`confirmed_on`, `rhythm_question_paused`). Il contratto JSON non cambia.
- **`docs/DECISIONI.md`**: una riga (perché la pausa vale solo per `rhythm_due`; quando finisce).
- `PIANO.md` non toccato.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Solo `rhythm_due`, non `estimate_zero`**: D15 parla della "domanda su una scorta con il ritmo d'acquisto superato", l'unica che si ripeteva ogni giorno (il ritmo si misura dall'ultimo acquisto e un "ce l'ho" non lo azzera). `estimate_zero` non si ripete da solo: "ce l'ho"/"Abbastanza" riallineano la stima (regola 5, il prodotto è "presente"), quindi lo stato `basso` torna solo dopo un uso che riporta la stima a zero — informazione nuova, che le regole 10 e 12 vogliono chiedere. Se durante la pausa la scorta è anche `basso`, la domanda torna come `estimate_zero`. Le domande `needed_soon` (pasti di oggi e domani) non sono toccate.
- **La pausa finisce con qualunque evento successivo** del prodotto (acquisto, "sta finendo", "finito", "da comprare", quantità a mano, card ignorata): ogni evento dopo la conferma è un'informazione più recente; nel dubbio si torna a chiedere. In pratica: un acquisto fa ripartire il ritmo (comportamento normale); "sta finendo"/"finito"/"da comprare" mandano già la scorta tra quelle da comprare, e nessuna domanda.
- **"Sta finendo" e "Finito" non sono "Abbastanza"**: non impostano `confirmed_on`.
- **Test esistente adattato**: `tests/test_pantry.py::test_urgent_questions_at_most_once_a_day_per_product` controllava che, dopo "Abbastanza", la domanda sul ritmo tornasse il giorno dopo: è esattamente il comportamento che D15 (b) cambia. Tolte le ultime 4 righe (il "giorno dopo"); la parte "una volta al giorno" resta; il nuovo comportamento è coperto da `tests/test_pantry_rhythm_pause.py`. `EXPECTED_CONSTANTS` dello stesso file ha la nuova costante (valore 7, definita una volta, nell'ordine delle costanti in testa al modulo).
- **Test del verificatore**: in `tests/test_verify_ondata9.py` tolto solo il marcatore `xfail(strict=True)` (e quindi l'`import pytest`, rimasto inutilizzato e segnalato da ruff); il corpo del test è invariato e passa.

## Come testare (comandi ed esito)
- `git merge main` → già aggiornato (`main` = `6954bf3`).
- `make lint` → verde (ruff check + format, mypy, mypy --strict su `app/domain`, eslint, tsc).
- `make test` → pytest **1596 passed**, Vitest **279 passed** (log completo: exit 0).
- `MESTOLO_E2E_PORT=18100 MESTOLO_E2E_FIXTURE_PORT=18101 make e2e` → **55 passed, 2 skipped** (i due test "computer: … trascinat…" saltati sul progetto mobile, come sempre).
- Test nuovi, `backend/tests/test_pantry_rhythm_pause.py` (15):
  - `test_rhythm_question_does_not_come_back_for_six_days_and_returns_on_the_seventh` ×3 (`enough` dalla home, `have` da "Controlla", `have` dalla dispensa): `rhythm_due` resta vero, nessuna domanda nei 6 giorni dopo, la domanda torna il 7°;
  - `test_pause_counts_from_the_day_of_the_answer`;
  - `test_running_low_or_finished_do_not_start_the_pause` ×3 (`running_low`, `finished`, `to_buy`: nessuna pausa, la scorta va in `buy`);
  - `test_running_low_after_enough_ends_the_pause`;
  - `test_purchase_during_the_pause_restarts_the_rhythm_normally`;
  - `test_stock_stays_in_controlla_during_the_pause_and_the_estimate_does_not_rise` (`needs_check(stato, 0) == "check"` ogni giorno della pausa; stima e fiducia non salgono);
  - `test_needed_soon_questions_are_not_paused`; `test_estimate_zero_question_is_not_paused`;
  - `test_paused_products_leave_room_but_never_more_than_two_questions`;
  - proprietà Hypothesis `test_pause_never_raises_the_estimate_nor_the_confidence` (storie casuali di `test_pantry_properties.py`: con e senza pausa stima, fiducia, stato e `needs_check` sono identici; una scorta in pausa con il ritmo superato non è mai "basta");
  - API (backend vero, ottobre 2028): `test_have_from_controlla_pauses_the_home_question_and_keeps_the_stock_in_controlla` ("ce l'ho" con `POST /api/shopping/check` → nessuna domanda in home per 6 giorni, la scorta resta in `check` ogni giorno, la domanda torna il 7°; poi "Sta finendo" non lascia domande).
- **Controprova** (non committata): ripristinando in `urgent_questions` la condizione `if state.rhythm_due:` (senza pausa) falliscono **7** test: il test del verificatore `test_enough_on_a_rhythm_question_does_not_come_back_the_next_day`, i 3 casi del test "sei giorni / settimo", `test_estimate_zero_question_is_not_paused`, `test_paused_products_leave_room_but_never_more_than_two_questions` e il test API.

## Cosa NON ho verificato
- Nessun E2E nuovo né passo nuovo del test di accettazione: la UI non cambia (stessa sezione delle domande, stessi pulsanti), e il comportamento è coperto dal test API contro il backend vero e dal test del verificatore. Gli E2E esistenti della home sono verdi.
- Nessuno screenshot: nessuna modifica visibile oltre all'assenza della domanda nei giorni di pausa.

## Rischi / debiti tecnici
- Una scorta con un ritmo molto breve (≤ 7 giorni) dopo un "ce l'ho" non viene richiesta in home per tutta la pausa; resta comunque in "Controlla prima di uscire" e, senza risposta, conta tra le voci da comprare (§4.7): nessuna stima più alta.
- `docs/API.md` alla voce `POST /api/shopping/check` dice "ce l'ho toglie la voce": per una scorta con il ritmo superato la voce resta in "Controlla" fino all'acquisto (già così prima di FIX-16, ora detto esplicitamente da D15 e nella sezione della home).
