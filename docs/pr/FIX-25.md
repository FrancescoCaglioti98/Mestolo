## Task
FIX-25 — Cambiare il tipo di un prodotto dalla scheda toglie il dubbio di una card ignorata (origine: T31, collaudo finale giro 2; PIANO.md §4.8 regole 1, 7, 8, 9, 10, 11)

## Cosa
**Causa trovata.** La stima conosce solo i campi **attuali** del prodotto (`pantry_product` non ha storico), e diversi dubbi dipendono dal tipo:
1. *Card ignorata*: gli eventi sintetici `fresh_uncertain` si calcolano a ogni lettura (`app/domain/cards.py` `ignored_card_events`) **solo per i freschi** (`product.kind != "fresh"` → niente evento; e `card_chip` → `shows_on_card` vuole un fresco). Con "Lunga conservazione" l'evento non nasce più: l'aglio passava da `incerto`/`low` a `ok`/`medium` ("C'è"). Non era `pantry.py:529–531` in sé: `fold.uncertain` abbassa già la fiducia per ogni tipo, ma l'evento spariva a monte.
2. *Durata tipica passata*: `_shelf_life_passed` vale solo per i freschi: stesso effetto.
3. *Senso inverso*: una lunga conservazione comprata senza quantità ha fiducia `medium` (confezione abituale o quantità sconosciuta, regola 1); da fresca diventa `in_casa` con fiducia `high` e, con quantità sconosciuta, esce da "Controlla".
4. *Altri campi della scheda* (gli unici modificabili sono tipo, scorta, scadenza; unità e confezione abituale non si cambiano dalla scheda): togliere o spostare in avanti la scadenza di un prodotto scaduto lo riportava a `medium`/`high`; "Scorta: no" su una scorta con il ritmo d'acquisto superato la toglieva da "Controlla".

**Correzione (un solo punto, `app/domain/pantry.py`).** `attribute_change_doubt(before, after, need, on)`, funzione pura: confronta la stima del giorno con i campi vecchi e con quelli nuovi (stessi eventi e usi); se i nuovi dicono **di più** (fiducia più alta, quantità più alta o diventata sconosciuta, non più in dubbio — `is_in_doubt`: fiducia `low` o stato `incerto`/`basso`/`sconosciuto` —, oppure fuori dalla spesa per `needs_check`) restituisce un evento `fresh_uncertain` (`source = "manual"`) da salvare con la modifica. L'evento esiste già (nessuna migrazione) e tiene il prodotto a fiducia `low` ("Da controllare"; `incerto` se fresco) e in "Controlla prima di uscire" **fino al prossimo allineamento** (acquisto, "ce l'ho", "Abbastanza", "finito"…). Una modifica che non alza nulla non scrive eventi.
- Nuovo motivo `Reason.DOUBT_KEPT` (`doubt_kept`) per un `fresh_uncertain` che non viene da una card (prima ogni `fresh_uncertain` diceva `card_ignored`); è in `LOWERING_DOUBTS` perché sta al posto di uno di quei dubbi (con D17 (a) non cambia nulla; con D17 (b) la voce resterebbe in "Controlla" come prima della modifica).
- `services/pantry.update_product` (ora riceve `today`) calcola la stima prima e dopo (rileggendo: gli eventi delle card ignorate dipendono dal tipo) e salva l'evento se il dominio lo chiede. `api/pantry.patch_product` passa `today`.
- `docs/API.md` (`PATCH /api/pantry/product`, codici `reasons`, `is_counted_shortage`), `docs/DECISIONI.md`.
- Nessun cambiamento a D9–D17, nessuna costante nuova, nessuna modifica alla UI.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Evento salvato invece di dubbi indipendenti dal tipo.** Rendere card ignorate e durata tipica valide per ogni tipo avrebbe tolto senso alla correzione dell'utente (un prodotto di solo testo, fresco per prudenza con 7 giorni, sarebbe rimasto "incerto" anche dopo "Lunga conservazione") e cambiato la stima di tutti i prodotti di lunga conservazione (conteggi della settimana tipo di FIX-17). Con l'evento il dubbio **di quel momento** resta finché non arriva una risposta; i dubbi nati dopo seguono i campi nuovi.
- **Confronto generico prima/dopo** invece di un caso per campo: copre tipo, scorta e scadenza con una sola regola, e la proprietà Hypothesis la mette alla prova su tutte le combinazioni.
- **Scadenza**: anche cambiarla è un campo, non una risposta su quanto ne resta; togliere la scadenza a un prodotto scaduto lo lascia "Da controllare" fino a "ce l'ho" o a un acquisto (un tocco in più, solo in questo caso).

## Come testare (comandi ed esito)
- `make lint test` (dopo `git merge main`, già aggiornato): lint ok; **pytest 1694 passed**; Vitest **286 passed**.
- Nuovi test:
  - `backend/tests/test_pantry_attribute_change.py` (dominio): `test_garlic_with_an_ignored_card_stays_to_check_after_becoming_long_life` (lo scenario del collaudo: resta `low` e in `check` nei giorni dopo, riportato a fresco è ancora `incerto`, un acquisto lo toglie), `test_fresh_past_its_shelf_life_stays_in_doubt_after_becoming_long_life` ("ce l'ho" lo toglie), `test_long_life_bought_without_quantity_does_not_gain_confidence_as_fresh`, `test_removing_the_expiry_of_an_expired_product_keeps_it_to_check`, `test_a_stock_with_the_rhythm_due_stays_to_check_when_it_is_no_longer_a_stock`, `test_a_change_without_a_doubt_stores_nothing`, e la proprietà Hypothesis `test_no_attribute_change_raises_the_estimate_or_clears_a_doubt_without_an_answer` (tipo, scorta e scadenza a caso, con o senza card ignorata, sulle storie di `test_pantry_properties.py`: nel giorno della modifica nessuna fiducia o stima più alta, nessun dubbio tolto, nessuna voce che esce dalla spesa; nei giorni dopo, con altri pasti e senza risposte, il dubbio resta).
  - `backend/tests/test_pantry_attribute_change_api.py` (API, `PATCH /api/pantry/product`): aglio con card ignorata → "Lunga conservazione" → fiducia `low`, motivo `doubt_kept`, in "Controlla" (`GET /api/shopping`) mercoledì e giovedì; di nuovo fresco → `incerto`, un solo evento salvato; "ce l'ho" → `in_casa`. Un cambio di tipo senza dubbi non salva eventi.
- **Controprova**: con `attribute_change_doubt` che restituisce sempre `None` (cioè il comportamento di prima) falliscono 6 dei 7 test di dominio (compresa la proprietà) e il test API dello scenario (`assert 'medium' == 'low'`: l'aglio "C'è" con fiducia media, come nel collaudo). Passano solo i due test "senza dubbi nessun evento", che controllano l'opposto.
- E2E non eseguiti: nessun file della UI o degli E2E toccato (il chip "Da controllare" deriva già da `confidence == "low"`, `features/pantry/format.ts`).

## Cosa NON ho verificato
- Il flusso nella UI con Playwright (nessun cambiamento lato frontend; la scheda chiama già `invalidateKitchen` dopo il PATCH, come prima).
- Un "Annulla" del cambio di tipo non esiste: riportare il tipo com'era lascia l'evento salvato (il dubbio resta fino a una risposta). È il comportamento voluto (nessun dubbio tolto senza risposta), ma costa un tocco se l'utente aveva toccato il tipo per sbaglio su un prodotto già in dubbio.

## Rischi / debiti tecnici
- L'evento salvato chiude la pausa di D15 (`confirmed_on`) se la modifica avviene dopo un "Abbastanza" su una scorta ancora in dubbio: caso raro, e più prudente.
- `PATCH /api/pantry/product` ora legge la dispensa due volte (prima e dopo): costo trascurabile per un tocco occasionale.
