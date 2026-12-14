## Task
FIX-14 — Annullare il "finito" di un fresco dalla card non deve cancellare la scadenza (origine: T50 · Card dei pasti, effetto sulla dispensa T31; PIANO.md §4.8, §4.9)

## Cosa
- **Schema**: `pantry_event` ha due colonne nullable, `margin_before` e `expires_on_before` (migrazione `0004_pantry_event_before`: solo `ADD COLUMN`; downgrade con `ALTER TABLE … DROP COLUMN` come la 0002, schema identico alla 0003). `EXPECTED_COLUMNS` di `test_db.py` aggiornato; i test generici di `test_migrations.py` coprono la 0004 (upgrade/downgrade/upgrade, modelli = migrazioni).
- **`services.pantry.record_event`**: gli eventi che cambiano la riga del prodotto (`CALIBRATING`: taratura del margine; `FINISHED_ANSWERS`: scadenza tolta) salvano margine e scadenza di prima. Gli altri eventi (acquisti, `manual_set`, `running_low`) li lasciano `NULL`.
- **`services.pantry.undo_event(session, event)`** (nuovo, l'unico modo di annullare un evento): cancella l'evento e rimette
  - la scadenza, se nel frattempo non ne è stata scritta un'altra (la data scritta dopo dall'utente vince);
  - il margine, se nessun evento del prodotto è venuto dopo (un "finito" lo alza soltanto: tenerlo fa stimare meno);
  - toglie la riga del prodotto se resta senza eventi e con i campi di un prodotto nuovo (la creava la spunta di una voce mai vista).
- **Usato da**: `services.cards.undo_fresh` ("Annulla" del chip, `DELETE /api/cards/{id}/fresh/finished`) e `services.shopping.undo_tick` ("Annulla" della spunta, `DELETE /api/shopping/cart/{id}`).
- **Contratto**: nessun campo nuovo nelle risposte; `docs/API.md` aggiornato (eventi della dispensa, `DELETE` della card, `DELETE` del carrello). `docs/DECISIONI.md`: riga FIX-14, che sostituisce quella di T50 "il margine tarato resta".

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Salvare lo stato di prima nell'evento** invece di ricavare "finito → nessuna scadenza attiva" in lettura: per la lettura bisognerebbe sapere se la scadenza è stata scritta prima o dopo il "finito" (un acquisto dopo un "finito" non deve ereditare la scadenza vecchia), quindi servirebbe comunque una colonna nuova, e l'annulla della spunta avrebbe avuto lo stesso problema. Con l'evento che porta i valori di prima, ogni annulla presente e futuro passa da `undo_event`.
- **Margine ripristinato** (prima restava tarato): il brief del FIX chiede la dispensa *esattamente* come prima del tocco. È sicuro perché l'annulla della card è possibile solo finché il "finito" è la risposta in vigore; se un evento del prodotto è venuto dopo, il margine resta (direzione prudente).
- **La pagina Dispensa** ("Finito" senza annulla) continua a togliere la scadenza: è una risposta esplicita (accettabile per il brief); la scadenza di prima resta comunque salvata nell'evento.

### Altri annullamenti controllati
- **Spunta della spesa → "Annulla"** (T41): l'acquisto non tocca margine né scadenza, ma la spunta di una voce **mai vista** creava una riga `pantry_product` che dopo l'annulla restava (`GET /api/pantry/product` 200 `sconosciuto` invece di 404; per un prodotto a testo l'unità restava fissata a `piece`). Corretto in `undo_event`; test `test_shopping_api.py::test_an_undone_tick_leaves_the_pantry_and_the_list_as_they_were` (prima falliva sulla riga di `zucchini`).
- **"Saltato" e il suo annulla** (T20/T31): nessun evento, gli usi si ricavano dal piano a ogni lettura; `update_slot` cambia solo `skipped`. Stato identico (già coperto da `test_pantry_api.py::test_a_meal_marked_skipped_restores_the_estimate`).
- **Pagina Dispensa**: nessuna rotta che annulli o cancelli eventi. **"Controlla"** (`have`/`to_buy`): senza annulla per decisione di T41. **Modifica della quantità nel carrello** (`PATCH /api/shopping/cart/{id}`): cambia solo `amount` dell'acquisto, nessuna riga del prodotto.

## Come testare (comandi ed esito)
- `make lint` → verde (ruff, mypy --strict su `app/domain`, eslint, tsc).
- `make test` → pytest **1381 passed**, Vitest **219 passed**.
- `MESTOLO_E2E_PORT=18100 MESTOLO_E2E_FIXTURE_PORT=18101 make e2e` → **40 passed, 1 skipped** (il saltato motivato di sempre).
- Test nuovi o cambiati:
  - `test_verify_ondata7.py::test_a_card_finished_tap_undone_keeps_the_expiry_date`: tolto solo l'`xfail(strict=True)`, ora verde; `test_without_the_tap_…` resta verde.
  - `test_cards_api.py::test_an_undone_tap_leaves_the_product_exactly_as_it_was` [con/senza quantità × con/senza scadenza]: margine e scadenza salvati identici e `GET /api/pantry/product` identico martedì, mercoledì e venerdì; con la ricotta (stima > 0) il tocco alza davvero il margine.
  - `test_cards_api.py::test_an_expiry_written_after_the_tap_is_kept_by_the_undo`.
  - `test_shopping_api.py::test_an_undone_tick_leaves_the_pantry_and_the_list_as_they_were`: righe della dispensa, stima del riso (con scadenza) e lista intera identiche su tre giorni; la voce mai vista torna 404.
  - Controprova: senza il ripristino del margine falliscono i 2 casi con quantità; senza quello della scadenza falliscono i 2 casi con scadenza e il test del verificatore.
- Proprietà Hypothesis di dispensa, lista e card: invariate e verdi.

## Cosa NON ho verificato
- Nessun E2E nuovo: la UI non cambia (stesse rotte, stesse risposte); l'annulla della card è già coperto dagli E2E di T50 e il comportamento nuovo è tutto lato server, provato via API.
- `make ci` / `flow_check` contro il container non eseguiti.

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
Nessuna modifica della UI.

## Rischi / debiti tecnici
- `add_product` scrive la scadenza **prima** di `record_event` (commit separato): l'evento `purchase` di "Aggiungi" non la conserva. Oggi "Aggiungi" non ha annulla; chi lo aggiunge deve spostare la scadenza dentro lo snapshot (nota per gli agenti).
- Gli eventi scritti prima della 0004 hanno le colonne `NULL`: un loro annulla si comporta come prima (cancella solo l'evento).
